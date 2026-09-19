"""E2E: transactional editing — dry-run diff, bulletproof rollback, commit.

Requires the 'transactions' wiring (COMMAND_REGISTRY entries for the
transaction_* commands) — do not run before the category is wired.
"""

import pytest

from blender_mcp_suite.connection import BlenderCommandError
from blender_mcp_suite.scenediff import diff_states

pytestmark = pytest.mark.e2e


def test_diff_and_rollback(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "TxnCube"})

    begin = conn.send_command("transaction_begin", {"label": "e2e-rollback"})
    assert begin["transaction_id"]
    count_at_begin = begin["state_summary"]["object_count"]

    # only one transaction at a time
    with pytest.raises(BlenderCommandError, match="already open"):
        conn.send_command("transaction_begin", {"label": "second"})

    conn.send_command("object_modify", {"names": ["TxnCube"], "location": [3, 0, 0]})
    conn.send_command("object_create", {"type": "sphere", "name": "TxnSphere"})

    # dry-run diff: capture now, diff vs begin, transaction stays open
    state = conn.send_command("transaction_state", {})
    assert state["open"]
    diff = diff_states(state["before"], state["current"])
    assert "TxnSphere" in diff["added"]
    assert "location" in diff["modified"]["TxnCube"]
    assert diff["modified"]["TxnCube"]["location"]["after"] == [3.0, 0.0, 0.0]

    result = conn.send_command("transaction_rollback", {})
    assert result["rolled_back"] and result["confirmed"]
    assert result["object_count"] == count_at_begin

    # the bridge must survive the file reload rollback performs
    assert conn.send_command("ping")["blender_version"]
    info = conn.send_command("scene_info", {"mode": "overview"})
    assert info["object_count"] == count_at_begin
    assert "TxnSphere" not in info["object_names"]
    assert "TxnCube" in info["object_names"]
    # and the move was rolled back too
    cube = conn.send_command("object_inspect", {"name": "TxnCube"})
    assert cube["location"] == [0.0, 0.0, 0.0]


def test_commit_returns_diff_with_removed(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "DoomedCube"})

    conn.send_command("transaction_begin", {"label": "e2e-commit"})
    conn.send_command("object_delete", {"names": ["DoomedCube"]})

    result = conn.send_command("transaction_commit", {})
    diff = diff_states(result["before"], result["after"])
    assert "DoomedCube" in diff["removed"]
    assert "removed" in diff["summary"] and "DoomedCube" in diff["summary"]

    # transaction is closed: state reports none, rollback refuses
    assert conn.send_command("transaction_state", {}) == {"open": False}
    with pytest.raises(BlenderCommandError, match="no open transaction"):
        conn.send_command("transaction_rollback", {})
    # and the delete stuck
    info = conn.send_command("scene_info", {"mode": "overview"})
    assert "DoomedCube" not in info["object_names"]
