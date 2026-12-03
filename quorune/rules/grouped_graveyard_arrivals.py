from __future__ import annotations

"""One grouped trigger for committed physical cards reaching the controller's graveyard."""

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import thaw_value


GROUPED_ARRIVAL_EVENT = "card.enter_graveyard"
GROUPED_ARRIVAL_VARIANT = "controller_grouped_graveyard_arrival"
GROUPED_ARRIVAL_CAPABILITY = "trigger.event.grouped_owned_graveyard_arrival"
GROUPED_ARRIVAL_CARD_TYPES = ("creature", "land")
FIRST_LAND_ARRIVAL_FIELD = "first_owned_land_arrival_this_turn"
FIRST_LAND_ARRIVAL_CAPABILITY = "trigger.event.first_owned_land_graveyard_arrival"
_FIRST_LAND = {"field": FIRST_LAND_ARRIVAL_FIELD, "op": "eq", "value": True}


def first_land_arrival_dependencies():
    from ..public_history_query_model import GRAVEYARD_TYPE_HISTORY_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY

    return (FIRST_LAND_ARRIVAL_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY, GRAVEYARD_TYPE_HISTORY_CAPABILITY)


def grouped_graveyard_arrival_condition(
    card_type: str, *, own_turn: bool, first_land: bool = False, library_only: bool = False,
) -> dict[str, Any]:
    if (card_type not in GROUPED_ARRIVAL_CARD_TYPES or type(own_turn) is not bool or type(first_land) is not bool
            or type(library_only) is not bool or first_land and (card_type != "land" or own_turn)
            or library_only and (own_turn or first_land)):
        raise ValueError("Grouped graveyard arrival requires a supported card type and turn scope")
    conditions = [
        {"field": "token", "op": "eq", "value": False},
        {"field": "types", "op": "contains_any", "value": [card_type]},
        {"field": "owner", "op": "eq", "value": "$source.controller"},
    ]
    if library_only:
        conditions.append({"field": "from", "op": "eq", "value": "library"})
    if own_turn:
        conditions.append({"field": "source_controller_is_active_player", "op": "eq", "value": True})
    if first_land:
        conditions.append(dict(_FIRST_LAND))
    return {"all": conditions}


def first_owned_land_arrival_holds(state, controller, condition, context):
    from ..turn_history import current_turn_history_events

    incarnation = context.get("card_object_identity")
    if (thaw_value(condition) != _FIRST_LAND or condition.get("value") is not True
            or type(incarnation) is not str or not incarnation or context.get("owner") != controller
            or context.get("to") != "graveyard" or context.get("from") == "graveyard"
            or "land" not in context.get("types", ()) or context.get("token") is not False):
        raise ValueError("First owned land arrival requires its exact physical occurrence")
    history = state.turn_history
    if (getattr(history, "arrival_history_version", None) != 1
            or getattr(history, "graveyard_type_history_version", None) != 1):
        return False
    first = next((event for event in current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind="card_arrived_graveyard"
    ) if event.actor == controller and "land" in event.types), None)
    return first is not None and first.object_incarnation == incarnation


def grouped_graveyard_arrival_result(effects, target_schema) -> bool:
    """Admit a single fixed draw or token result that reads no group member."""
    if target_schema is not None or len(effects) != 1:
        return False
    effect = effects[0]
    if effect.get("op") == "draw":
        count = effect.get("count")
        return type(count) is int and count > 0 and thaw_value(effect) == {
            "op": "draw", "player": "$controller", "count": count, "private": True,
        }
    quantity = effect.get("quantity")
    fixed_token_fields = {"op", "controller", "name", "quantity", "characteristics"}
    return (
        effect.get("op") == "create_token"
        and effect.get("controller") == "$controller"
        and set(effect) in (fixed_token_fields, fixed_token_fields | {"tapped"})
        and type(quantity) is int and quantity > 0
    )


def _library_token_dependencies(program, coverage: set[str]) -> tuple[str, ...]:
    from ..fixed_token_production import FIXED_TOKEN_PRODUCTION_MECHANIC_ID, INVESTIGATE_MECHANIC_ID
    from .token_creation_capability_shapes import (
        fixed_token_creation_node_capabilities, token_creation_component_mechanics,
    )

    effects = program.effects
    if len(effects) != 1 or effects[0].get("op") != "create_token":
        return ()
    mechanics = token_creation_component_mechanics(effects, coverage)
    mechanics.update(coverage & {INVESTIGATE_MECHANIC_ID, FIXED_TOKEN_PRODUCTION_MECHANIC_ID})
    return fixed_token_creation_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=mechanics,
    )


def grouped_graveyard_arrival_dependencies(program) -> tuple[str, ...]:
    coverage = set(program.coverage)
    grouped_here = program.event == GROUPED_ARRIVAL_EVENT and "one_or_more_event_batch" in coverage
    declared = set(program.capability_dependencies)
    if not grouped_here and not declared.intersection({GROUPED_ARRIVAL_CAPABILITY, FIRST_LAND_ARRIVAL_CAPABILITY}):
        return ()
    condition = thaw_value(program.event_condition)
    first = condition == grouped_graveyard_arrival_condition("land", own_turn=False, first_land=True)
    conditions = tuple(grouped_graveyard_arrival_condition(card_type, own_turn=own_turn)
                       for card_type in GROUPED_ARRIVAL_CARD_TYPES for own_turn in (False, True))
    library_only = any(
        condition == grouped_graveyard_arrival_condition(card_type, own_turn=False, library_only=True)
        for card_type in GROUPED_ARRIVAL_CARD_TYPES
    )
    token_dependencies = _library_token_dependencies(program, coverage) if library_only else ()
    if (not grouped_here or program.active_zone != "battlefield"
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in coverage
            or not (first or library_only or condition in conditions)
            or library_only and (not program.ability_id.startswith("trigger:")
                                 or not token_dependencies or program.trigger_limit is not None)
            or first and program.trigger_limit is not None
            or FIRST_LAND_ARRIVAL_CAPABILITY in declared and not first
            or program.handlers or program.cost_schema is not None
            or not grouped_graveyard_arrival_result(program.effects, program.target_schema)):
        raise ValueError("Grouped graveyard arrival requires its sealed owner, card type, timing and fixed result")
    return (GROUPED_ARRIVAL_CAPABILITY, "trigger.event.normalized_anywhere_graveyard",
            *token_dependencies, *(first_land_arrival_dependencies() if first else ()))
