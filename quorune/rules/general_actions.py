"""CR 700.17. Count committed choices in the existing transaction journal."""

from ..model import GameState, StackItem


def _selected_modes(values):
    if not isinstance(values, (tuple, list)) or any(
        type(value) is not str or not value for value in values
    ):
        raise ValueError("Expected selected mode identifiers")
    return tuple(values)


def committed_trigger_modes(item: StackItem) -> dict:
    """Match the stack.cast and stack.activate receipt without aliasing the item."""
    modes = _selected_modes(item.modes)
    return {"modes": list(modes)} if modes else {}


def dilemmas_this_turn(state: GameState, seat: str) -> int:
    """A stack copy inherits choices. Only a new choice by this seat counts."""
    if seat not in state.players:
        raise ValueError("Unknown mode chooser")
    chosen = set()
    for event in reversed(state.events):
        if event.turn_sequence > state.turn_sequence:
            raise ValueError("Modal choice event is from a future turn")
        if event.turn_sequence < state.turn_sequence:
            break
        if event.actor != seat or event.code not in {"stack.cast", "stack.activate", "stack.trigger"}:
            continue
        if _selected_modes(event.details.get("modes", ())):
            ref = event.details.get("stack")
            if type(ref) is not str or not ref:
                raise ValueError("Missing modal stack identity")
            chosen.add(ref)
    return len(chosen)
