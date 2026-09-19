"""Transactional editing tools (lazy category 'transactions').

Diffs are computed here on the server from two JSON captures returned by the
addon (see scenediff), so the diff logic stays pure and unit-testable.
"""

import json

from ..registry import Category
from ..scenediff import diff_states

TOOLS = ["transaction"]


def register(mcp, conn) -> None:
    @mcp.tool()
    def transaction(op: str, label: str = "") -> str:
        """Undo-safe editing: snapshot the scene, edit, prove the result, then
        keep or discard it. Recommended flow: op='begin' -> make edits ->
        op='diff' plus scene_assert to verify -> op='commit' if correct,
        op='rollback' to restore the snapshot exactly.

        op:
        - 'begin': save a .blend snapshot and capture scene state (one
          transaction at a time; label optional)
        - 'diff': dry run — human-readable diff of the current scene vs
          begin; the transaction stays open
        - 'commit': close the transaction, delete the snapshot, return the
          final diff
        - 'rollback': reload the snapshot, restoring the exact begin state
        - 'status': report the open transaction and its age
        """
        if op == "begin":
            return json.dumps(conn.send_command("transaction_begin", {"label": label}))
        if op == "status":
            return json.dumps(
                conn.send_command("transaction_state", {"include_captures": False})
            )
        if op == "diff":
            state = conn.send_command("transaction_state", {})
            if not state.get("open"):
                return json.dumps(
                    {"open": False, "error": "no open transaction; use op='begin' first"}
                )
            return json.dumps(
                {
                    "transaction_id": state["transaction_id"],
                    "label": state["label"],
                    "diff": diff_states(state["before"], state["current"]),
                }
            )
        if op == "commit":
            result = conn.send_command("transaction_commit", {})
            return json.dumps(
                {
                    "transaction_id": result["transaction_id"],
                    "label": result["label"],
                    "committed": True,
                    "diff": diff_states(result["before"], result["after"]),
                }
            )
        if op == "rollback":
            return json.dumps(conn.send_command("transaction_rollback", {}))
        raise ValueError(
            f"unknown transaction op '{op}' (use begin, diff, commit, rollback, status)"
        )


def category() -> Category:
    return Category(
        name="transactions",
        description="Transactional editing: snapshot, dry-run diff, commit or bulletproof rollback",
        tool_names=TOOLS,
        register=register,
    )
