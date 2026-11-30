"""Closed optional table choices followed by one whole-hand discard and draw."""

from collections.abc import Mapping

from ..discard_result_model import (
    DISCARD_RESULT_CAPABILITY, ordered_selected_hand_discard_effect,
)
from ..replacement.immutable import FrozenMap


OPERATION = "offer_optional_whole_hand_redraw"
MECHANIC = "optional-whole-hand-fixed-redraw"
CAPABILITY = "choice.hand.optional_apnap_whole_hand_redraw"
DEPENDENCIES = (
    CAPABILITY, DISCARD_RESULT_CAPABILITY, "zone.discard.whole_hand", "zone.draw.library_to_hand",
    "zone.graveyard.ordered_simultaneous_arrival",
)
ACCEPT = "discard_and_draw"
DECLINE = "decline"
_STAGE_FIELDS = {"player", "ordered_players", "answers"}


def optional_whole_hand_redraw_effect(count, *, actor="$controller"):
    if type(count) is not int or count < 1:
        raise ValueError("A whole-hand redraw requires a fixed positive draw count")
    return {"op": OPERATION, "schema_version": 1, "actor": actor, "count": count}


def validate_optional_whole_hand_redraw_effect(effect, *, resolved=False):
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise ValueError("Expected a whole-hand redraw instruction")
    actor = effect.get("actor")
    count = effect.get("count")
    if (type(actor) is not str or not actor or type(effect.get("schema_version")) is not int
            or (not resolved and actor != "$controller") or (resolved and actor.startswith("$"))):
        raise ValueError("The whole-hand redraw requires its original controller")
    expected = optional_whole_hand_redraw_effect(count, actor=actor)
    value = {key: child for key, child in effect.items() if not resolved or key not in _STAGE_FIELDS}
    if FrozenMap(value) != FrozenMap(expected):
        raise ValueError("The whole-hand redraw instruction has unknown fields")
    if resolved and _STAGE_FIELDS.intersection(effect) and not _STAGE_FIELDS <= set(effect):
        raise ValueError("The whole-hand redraw choice is incomplete")
    return count


def optional_whole_hand_redraw_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    if target_schema is not None or len(effects) != 1 or MECHANIC not in mechanic_ids:
        return ()
    try:
        validate_optional_whole_hand_redraw_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def redraw_stage(effect, *, controller, order):
    count = validate_optional_whole_hand_redraw_effect(effect, resolved=True)
    if effect["actor"] != controller or controller not in order:
        raise ValueError("The whole-hand redraw lost its resolving controller")
    if "player" not in effect:
        return count, ()
    answers = effect["answers"]
    if (not isinstance(effect["ordered_players"], (list, tuple)) or tuple(effect["ordered_players"]) != order
            or not isinstance(answers, (list, tuple)) or len(answers) >= len(order)
            or any(type(answer) is not str or answer not in (ACCEPT, DECLINE) for answer in answers)
            or effect["player"] != order[len(answers)]):
        raise ValueError("The whole-hand redraw changed its ordered choices")
    return count, tuple(answers)


def redraw_followups(effect, *, order, answers, count):
    if len(answers) < len(order):
        return (FrozenMap({**effect, "player": order[len(answers)], "ordered_players": order, "answers": answers}),)
    accepted = tuple(seat for seat, answer in zip(order, answers, strict=True) if answer == ACCEPT)
    if not accepted:
        return ()
    discard = ordered_selected_hand_discard_effect(effect["actor"], accepted)
    draw = {"op": "draw_each_player", "players": accepted, "count": count, "private": True}
    return FrozenMap(discard), FrozenMap(draw)
