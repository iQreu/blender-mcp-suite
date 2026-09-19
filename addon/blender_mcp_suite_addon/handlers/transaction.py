"""Transaction handlers: snapshot -> mutate -> verify -> commit or rollback.

Rollback reloads a temp .blend written at begin, which survives anything the
edits did (deleted objects, applied modifiers, broken node trees) where undo
alone would not. The bridge survives the reload: the executor's pump timer is
registered persistent=True (bpy.app.timers keeps persistent timers running
across open_mainfile) and the socket server lives in plain daemon threads
that hold no bpy references. In --background mode timers don't fire; there
the bootstrap pumps the queue from its own Python loop, which a file reload
does not interrupt either.
"""

import os
import tempfile
import time
import uuid

import bpy

# The single active transaction. Deliberately self-contained plain data
# (paths, floats, JSON captures) — never bpy references: rollback's
# open_mainfile invalidates every bpy object held anywhere in the process.
_txn: dict = {}


def _vec(v):
    return [round(float(c), 6) for c in v]


def _capture_state():
    """One JSON-safe snapshot of scene state; diffed server-side."""
    objects = {}
    for obj in bpy.context.scene.objects:
        is_mesh = obj.type == "MESH"
        objects[obj.name] = {
            "type": obj.type,
            "location": _vec(obj.location),
            "rotation_euler": _vec(obj.rotation_euler),
            "scale": _vec(obj.scale),
            "dimensions": _vec(obj.dimensions),
            "parent": obj.parent.name if obj.parent else None,
            "visible": not obj.hide_viewport,
            "vert_count": len(obj.data.vertices) if is_mesh else 0,
            "face_count": len(obj.data.polygons) if is_mesh else 0,
            "materials": [s.material.name for s in obj.material_slots if s.material],
            "modifiers": [f"{m.type}:{m.name}" for m in obj.modifiers],
        }
    scene = bpy.context.scene
    return {
        "objects": objects,
        "scene": {
            "object_count": len(scene.objects),
            "material_count": len(bpy.data.materials),
            "frame_current": scene.frame_current,
        },
    }


def _try_remove(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def transaction_begin(params):
    if _txn:
        raise RuntimeError(
            f"transaction '{_txn['label'] or _txn['id']}' already open "
            f"({round(time.time() - _txn['began_at'], 1)} s); "
            "commit or roll it back first"
        )
    label = params.get("label", "")
    txn_id = uuid.uuid4().hex[:12]
    snapshot = os.path.join(tempfile.gettempdir(), f"mcp_txn_{txn_id}.blend")
    # copy=True writes the snapshot without retargeting the session's filepath.
    bpy.ops.wm.save_as_mainfile(filepath=snapshot, copy=True)
    if not os.path.exists(snapshot):
        raise RuntimeError(f"snapshot was not written: {snapshot}")
    undo_checkpoint = True
    try:
        # Belt and suspenders: an undo step too. Headless Blender may have no
        # undo stack — the .blend snapshot stays the authoritative rollback.
        bpy.ops.ed.undo_push(message=f"mcp transaction {label or txn_id}")
    except RuntimeError:
        undo_checkpoint = False
    state = _capture_state()
    _txn.update(
        {
            "id": txn_id,
            "label": label,
            "snapshot": snapshot,
            "began_at": time.time(),
            "before": state,
            "original_filepath": bpy.data.filepath,
            "undo_checkpoint": undo_checkpoint,
        }
    )
    return {
        "transaction_id": txn_id,
        "label": label,
        "undo_checkpoint": undo_checkpoint,
        "state_summary": state["scene"],
    }


def transaction_state(params):
    if not _txn:
        return {"open": False}
    result = {
        "open": True,
        "transaction_id": _txn["id"],
        "label": _txn["label"],
        "age_seconds": round(time.time() - _txn["began_at"], 1),
    }
    if params.get("include_captures", True):
        result["before"] = _txn["before"]
        result["current"] = _capture_state()
    return result


def _require_open():
    if not _txn:
        raise RuntimeError("no open transaction; use transaction op='begin' first")


def transaction_commit(params):
    _require_open()
    result = {
        "transaction_id": _txn["id"],
        "label": _txn["label"],
        "before": _txn["before"],
        "after": _capture_state(),
    }
    _try_remove(_txn["snapshot"])
    _txn.clear()
    return result


def transaction_rollback(params):
    _require_open()
    snapshot = _txn["snapshot"]
    if not os.path.exists(snapshot):
        # Keep the transaction open: its state stays inspectable via
        # transaction_state / transaction_commit even though restore failed.
        raise RuntimeError(f"snapshot file missing, cannot roll back: {snapshot}")
    expected = _txn["before"]["scene"]["object_count"]
    result = {
        "transaction_id": _txn["id"],
        "label": _txn["label"],
        "original_filepath": _txn["original_filepath"],
    }
    # Works in GUI and --background alike; load_ui=False keeps the workspace.
    # If this raises, the transaction stays open and rollback can be retried.
    bpy.ops.wm.open_mainfile(filepath=snapshot, load_ui=False)
    restored = _capture_state()
    _txn.clear()
    snapshot_removed = _try_remove(snapshot)
    result.update(
        {
            "rolled_back": True,
            "confirmed": restored["scene"]["object_count"] == expected,
            "object_count": restored["scene"]["object_count"],
            "expected_object_count": expected,
            "snapshot_removed": snapshot_removed,
            # open_mainfile pointed the session at the (now deleted) snapshot.
            "note": (
                "session filepath now points at the removed snapshot; save-as "
                f"'{result['original_filepath']}' to keep working on that file"
                if result["original_filepath"]
                else ""
            ),
        }
    )
    return result
