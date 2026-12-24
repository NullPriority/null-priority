from __future__ import annotations

"""Current-turn count of spells the resolving player cast from outside their hand."""

from collections.abc import Iterable, Mapping
from typing import Any

from ..public_history_query_model import (
    PublicHistoryQuerySpec,
    SPELL_ORIGIN_HISTORY_CAPABILITY,
    public_history_query_value,
)
from ..replacement.immutable import FrozenMap


NONHAND_CAST_DRAW_KIND = "nonhand_spells_cast_this_turn"
NONHAND_CAST_DRAW_MECHANIC = "nonhand-spells-cast-draw"
NONHAND_CAST_DRAW_TEMPLATE = "nonhand-spells-cast-draw-v1"
_ALL_CONTROLLER_CASTS = PublicHistoryQuerySpec("spell_cast", relation="controller")
_HAND_CONTROLLER_CASTS = PublicHistoryQuerySpec(
    "spell_cast", relation="controller", origin="hand", schema_version=2,
)
_CAPABILITIES = ("zone.draw.library_to_hand", SPELL_ORIGIN_HISTORY_CAPABILITY)


def nonhand_cast_draw_effect() -> dict[str, Any]:
    return {
        "op": "draw",
        "player": "$controller",
        "count": {"kind": NONHAND_CAST_DRAW_KIND, "schema_version": 1},
        "private": True,
    }


def is_nonhand_cast_draw(effect: Any) -> bool:
    if not isinstance(effect, Mapping) or effect.get("op") != "draw":
        return False
    count = effect.get("count")
    return isinstance(count, Mapping) and count.get("kind") == NONHAND_CAST_DRAW_KIND


def nonhand_cast_draw_payload_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    if not is_nonhand_cast_draw(effect):
        return ()
    count = effect.get("count")
    if (
        FrozenMap(effect) != FrozenMap(nonhand_cast_draw_effect())
        or type(count.get("schema_version")) is not int
        or effect.get("private") is not True
    ):
        return ()
    return _CAPABILITIES


def nonhand_cast_draw_capabilities(
    *,
    effects: Iterable[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    rows = tuple(effects)
    if (
        len(rows) != 1
        or target_schema is not None
        or NONHAND_CAST_DRAW_MECHANIC not in set(mechanic_ids)
    ):
        return ()
    return nonhand_cast_draw_payload_dependencies(rows[0])


def is_closed_nonhand_cast_draw_program(program: Any) -> bool:
    """Only the complete untargeted resolving spell may consume the turn ledger."""
    required = nonhand_cast_draw_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and (
        (program.event, program.active_zone) == ("resolve", "stack")
        and program.ability_id.startswith("spell:")
        and program.event_condition is None
        and not program.handlers
        and set(required).issubset(program.capability_dependencies)
    )


def bind_nonhand_cast_draw(state: Any, item: Any, effect: Mapping[str, Any]) -> dict[str, Any] | None:
    if not is_nonhand_cast_draw(effect):
        return effect
    if not nonhand_cast_draw_payload_dependencies(effect):
        raise ValueError("Nonhand-cast draw requires its exact closed effect payload")
    controller = getattr(item, "controller", None)
    if type(controller) is not str or controller not in state.players:
        raise ValueError("Nonhand-cast draw requires the resolving spell controller")
    if not state.players[controller].in_game:
        return None
    total = public_history_query_value(state, controller, _ALL_CONTROLLER_CASTS)
    from_hand = public_history_query_value(state, controller, _HAND_CONTROLLER_CASTS)
    if type(total) is not int or type(from_hand) is not int or total < from_hand:
        raise ValueError("Nonhand-cast draw requires sealed spell-origin turn history")
    count = total - from_hand
    if count == 0:
        return None
    return {**effect, "count": count}
