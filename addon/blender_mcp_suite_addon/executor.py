"""Main-thread task executor.

bpy is not thread-safe, so socket threads never touch it. They enqueue tasks
here; a persistent bpy.app.timers callback drains the queue on Blender's main
thread and signals completion through a threading.Event. A task whose client
timed out is marked abandoned and skipped (its late result is discarded), so
a slow command can never crash Blender or corrupt a later response.
"""

import queue
import threading
import traceback

import bpy

_task_queue: "queue.Queue[_Task]" = queue.Queue()
_timer_running = False


class _Task:
    __slots__ = ("handler", "params", "event", "result", "error", "abandoned")

    def __init__(self, handler, params):
        self.handler = handler
        self.params = params
        self.event = threading.Event()
        self.result = None
        self.error = None
        self.abandoned = False


class TaskTimeout(Exception):
    pass


class TaskError(Exception):
    def __init__(self, error_type: str, message: str, traceback_text: str):
        super().__init__(message)
        self.error_type = error_type
        self.traceback_text = traceback_text


def _pump():
    """Timer callback: run queued tasks on the main thread."""
    if not _timer_running:
        return None  # unregister
    while True:
        try:
            task = _task_queue.get_nowait()
        except queue.Empty:
            break
        if task.abandoned:
            continue
        try:
            task.result = task.handler(task.params)
        except Exception as exc:  # noqa: BLE001 - reported to the client
            task.error = (type(exc).__name__, str(exc), traceback.format_exc(limit=8))
        finally:
            task.event.set()
    return 0.05


def start():
    global _timer_running
    if _timer_running:
        return
    _timer_running = True
    bpy.app.timers.register(_pump, first_interval=0.05, persistent=True)


def stop():
    global _timer_running
    _timer_running = False  # _pump returns None on next tick and unregisters


def pump_once():
    """Manually process pending tasks. For headless scripts whose main loop
    blocks the Python thread (bpy.app.timers don't fire there) — call this
    from the main thread in a sleep loop instead."""
    _pump()


def run_on_main_thread(handler, params, timeout: float):
    """Called from socket threads. Blocks until the task ran or timed out."""
    task = _Task(handler, params)
    _task_queue.put(task)
    if not task.event.wait(timeout):
        task.abandoned = True
        raise TaskTimeout(f"command did not finish within {timeout} s")
    if task.error is not None:
        raise TaskError(*task.error)
    return task.result
