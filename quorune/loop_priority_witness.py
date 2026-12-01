"""Verify explicit and empty auto-passed windows in a witnessed priority round."""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import Event, GameState


def _plain_pass(row: Mapping) -> bool:
    if row["kind"] != "priority" or row["action"] != "pass" or row["action_id"] != "pass":
        return False
    context = row["decision_context"]
    actions = (context.get("legal") or {}).get("actions") or context.get("legal_actions") or ()
    offer = next((action for action in actions if action.get("id") == "pass" and action.get("action") == "pass"), None)
    if offer is None:
        return not row["payload"]
    fields = {key: value for key, value in offer.items() if key not in {"id", "action", "search_cards"}}
    return row["payload"] == fields


def witnessed_pass_round(
    state: "GameState", order: tuple[str, ...], events: Sequence["Event"], commands: Sequence[Mapping],
    *, start: int, end: int,
) -> bool:
    opportunities = [row for row in state.action_opportunities[-100:] if start <= row["event_sequence"] < end]
    if (tuple(row["seat"] for row in opportunities) != order
            or len({row["priority_epoch"] for row in opportunities}) != 1
            or any((row["turn_sequence"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                   for row in opportunities)):
        return False
    explicit = []
    for row in opportunities:
        if row["outcome"] == "pilot_task_issued":
            explicit.append((row.get("decision_id"), row["seat"]))
        elif row["outcome"] != "pass_only_auto_pass" or row["meaningful_actions_exist"]:
            return False
    return (
        all(_plain_pass(row) for row in commands)
        and explicit == [(row["decision_id"], row["actor"]) for row in commands]
        and tuple(event.actor for event in events if event.code == "priority.pass" and start <= event.event_id < end)
        == tuple(actor for _, actor in explicit)
    )
