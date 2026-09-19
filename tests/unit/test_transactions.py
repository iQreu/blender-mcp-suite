"""Transaction tool: op routing and server-side diff computation (mock conn)."""

import json

import pytest

from blender_mcp_suite.tools import transactions


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator


class FakeConn:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def send_command(self, command, params=None, timeout=None):
        self.calls.append((command, params))
        return self.responses[command]


def _tool(responses=None):
    mcp = FakeMCP()
    conn = FakeConn(responses)
    transactions.register(mcp, conn)
    return mcp.tools["transaction"], conn


def _capture(objects, **scene_overrides):
    scene = {"object_count": len(objects), "material_count": 0, "frame_current": 1}
    scene.update(scene_overrides)
    return {"objects": objects, "scene": scene}


_CUBE = {"type": "MESH", "location": [0.0, 0.0, 0.0]}
_CUBE_MOVED = {"type": "MESH", "location": [5.0, 0.0, 0.0]}


def test_begin_routes_with_label():
    tool, conn = _tool({"transaction_begin": {"transaction_id": "abc", "label": "x"}})
    result = json.loads(tool(op="begin", label="x"))
    assert result["transaction_id"] == "abc"
    assert conn.calls == [("transaction_begin", {"label": "x"})]


def test_status_skips_captures():
    tool, conn = _tool(
        {"transaction_state": {"open": True, "transaction_id": "abc",
                               "label": "", "age_seconds": 3.0}}
    )
    result = json.loads(tool(op="status"))
    assert result["open"] and result["age_seconds"] == 3.0
    assert conn.calls == [("transaction_state", {"include_captures": False})]


def test_diff_computes_from_captures_without_closing():
    tool, conn = _tool(
        {
            "transaction_state": {
                "open": True,
                "transaction_id": "abc",
                "label": "move",
                "age_seconds": 1.0,
                "before": _capture({"Cube": _CUBE}),
                "current": _capture({"Cube": _CUBE_MOVED, "Sphere": _CUBE}),
            }
        }
    )
    result = json.loads(tool(op="diff"))
    assert result["transaction_id"] == "abc"
    assert result["diff"]["added"] == ["Sphere"]
    assert result["diff"]["modified"]["Cube"]["location"]["after"] == [5.0, 0.0, 0.0]
    # only the state command was sent — no commit, transaction stays open
    assert [c for c, _ in conn.calls] == ["transaction_state"]


def test_diff_without_open_transaction_reports_error():
    tool, _ = _tool({"transaction_state": {"open": False}})
    result = json.loads(tool(op="diff"))
    assert result["open"] is False and "no open transaction" in result["error"]


def test_commit_computes_diff_from_returned_captures():
    tool, conn = _tool(
        {
            "transaction_commit": {
                "transaction_id": "abc",
                "label": "cleanup",
                "before": _capture({"Cube": _CUBE, "Lamp": {"type": "LIGHT"}}),
                "after": _capture({"Cube": _CUBE}),
            }
        }
    )
    result = json.loads(tool(op="commit"))
    assert result["committed"] is True
    assert result["diff"]["removed"] == ["Lamp"]
    assert "Lamp" in result["diff"]["summary"]
    assert conn.calls == [("transaction_commit", {})]


def test_rollback_passes_through():
    tool, conn = _tool(
        {"transaction_rollback": {"rolled_back": True, "confirmed": True}}
    )
    result = json.loads(tool(op="rollback"))
    assert result["rolled_back"] and result["confirmed"]
    assert conn.calls == [("transaction_rollback", {})]


def test_unknown_op_raises():
    tool, conn = _tool()
    with pytest.raises(ValueError, match="unknown transaction op 'abort'"):
        tool(op="abort")
    assert conn.calls == []  # nothing was sent to Blender


def test_category_metadata():
    category = transactions.category()
    assert category.name == "transactions"
    assert category.tool_names == ["transaction"]
    assert category.enabled is False
    assert category.register is transactions.register
