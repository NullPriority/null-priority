"""Dispatch authority comes from the original phase journal under refresh.lock."""
import os
from pathlib import Path

import campaign_guard as guard


def authority(ledger):
    """A partial final record or an unknown transition must never reopen admission."""
    result = None
    with ledger.open("rb") as stream:
        for line in stream:
            guard.require(line.endswith(b"\n"), "partial controller record")
            if b'factory_transition' in line or b'controller_handover' in line:
                row = guard.decode(line)
                if row.get("phase") in ("controller_handover", "factory_transition"):
                    if row["phase"] == "factory_transition":
                        guard.require("factory_mode" in row, "missing factory mode")
                    if result and "factory_mode" in result:
                        guard.require(row.get("previous") == result["controller_id"] and
                                      "factory_mode" in row, "unreconciled controller change")
                    result = row
    return result


def permit(target, controller_id, *, factory_author=False, inspect_only=False):
    """Check at proposal and consumption. Never called to capture existing results."""
    row = authority(Path(target.campaign_root) / "phase.jsonl")
    mode = (row or {}).get("factory_mode", "legacy")
    guard.require(mode == ("active" if factory_author else "legacy"),
                  "new handoffs fenced by controller migration")
    if factory_author and row and not inspect_only:
        guard.require(row.get("intake_paused", False) is False, "factory intake paused")
    if row and "factory_mode" in row:
        guard.require(row["controller_id"] == controller_id == os.environ.get("CODEX_THREAD_ID")
                      and row["target_revision"] == target.revision,
                      "different factory controller or target revision")
    return row
