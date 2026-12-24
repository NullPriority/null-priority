"""Strict target and occurrence roles for copying a departing permanent's counters."""

from collections.abc import Mapping

from ..counter_snapshot import permanent_counter_snapshot
from ..keyword_counters import keyword_counter_abilities
from ..counter_names import _SIGNED_COUNTER, power_toughness_counter_modifier
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


DEPARTURE_COUNTER_TRANSFER_CAPABILITY = "counter.producer.departure_snapshot_transfer"
DEPARTURE_COUNTER_TRANSFER_OPERATION = "place_departure_counters"
DEPARTURE_COUNTER_TRANSFER_COVERAGE = "departure_counter_transfer"
DEPARTURE_COUNTER_SNAPSHOT_FIELD = "departure_counter_snapshot"
DEPARTURE_COUNTER_EVENT = "permanent.leave"
DEPARTURE_COUNTER_MECHANICS = (DEPARTURE_COUNTER_TRANSFER_COVERAGE, "cr-122-counters", "cr-115-targets")
DEPARTURE_COUNTER_DEPENDENCIES = (
    DEPARTURE_COUNTER_TRANSFER_CAPABILITY, "counter.placement.quantity_replacement",
    "target.revalidate_resolution", "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)


def departure_counter_condition():
    return {"all": [
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": DEPARTURE_COUNTER_SNAPSHOT_FIELD, "op": "truthy"},
    ]}


def source_departure_counter_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": DEPARTURE_COUNTER_SNAPSHOT_FIELD, "op": "truthy"},
    ]}


def departure_counter_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "controller_relation": "you"}


def source_departure_counter_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "count": 1, "controller_relation": "you",
    }


DEPARTURE_PREFIX = "whenever a permanent you control leaves the battlefield, if it had counters on it, "
_DEPARTURE_BODY = "put those counters on target permanent you control."


def departure_transfer_kinds(line):
    text = line.casefold()
    if text == DEPARTURE_PREFIX + _DEPARTURE_BODY:
        return ()
    prefix = DEPARTURE_PREFIX + "put its "
    suffix = " counters on target permanent you control."
    if not text.startswith(prefix) or not text.endswith(suffix):
        return None
    selection = text[len(prefix):-len(suffix)]
    if ", " in selection:
        initial, separator, last = selection.rpartition(", and ")
        if not separator or ", " not in initial:
            return None
        names = [*initial.split(", "), last]
    else:
        names = selection.split(" and ")
    try:
        return departure_counter_kinds(names)
    except ValueError:
        return None


def printed_counter_kind(name):
    if type(name) is not str:
        return False
    if keyword_counter_abilities({name: 1}) or name in {
        "charge", "hour", "lore", "shield", "stun", "time", "loyalty", "defense",
        "oil", "finality", "age", "fade", "level", "quest", "ice", "storage",
    }:
        return True
    # The characteristic fold returns zero for unrelated text. Require a
    # match before checking that both signed magnitudes are representable.
    return (name.isascii() and _SIGNED_COUNTER.fullmatch(name) is not None
            and all(power_toughness_counter_modifier({name: 1}, axis) is not None
                    for axis in ("power", "toughness")))


def departure_counter_kinds(value):
    """Only exact ordered, nonrepeating selectors from the printed transfer grammar."""
    if (not isinstance(value, (list, tuple)) or not value
            or any(not printed_counter_kind(name) for name in value) or len(set(value)) != len(value)):
        raise ValueError("Invalid departure counter kinds")
    return tuple(value)


def departure_counter_effect(kinds=None):
    return {
        "op": DEPARTURE_COUNTER_TRANSFER_OPERATION, "player": "$controller", "card": "$target.0",
        "counters": f"$context.{DEPARTURE_COUNTER_SNAPSHOT_FIELD}",
        **({"counter_kinds": list(departure_counter_kinds(kinds))} if kinds is not None else {}),
    }


def departure_counter_snapshot(value: Mapping[str, int]) -> FrozenMap:
    snapshot = permanent_counter_snapshot(value)
    if snapshot != value:
        raise ValueError("A departure transfer requires exact positive canonical counter amounts")
    return snapshot


def departure_counter_transfer_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    kinds = effects[0].get("counter_kinds") if len(effects) == 1 and isinstance(effects[0], Mapping) else None
    if (cost_schema is None and isinstance(target_schema, Mapping)
            and len(effects) == 1 and FrozenMap(effects[0]) == FrozenMap(departure_counter_effect(kinds))
            and FrozenMap(target_schema) in (
                FrozenMap(departure_counter_target_schema()),
                FrozenMap(source_departure_counter_target_schema()),
            )
            and set(DEPARTURE_COUNTER_MECHANICS) <= set(mechanic_ids)):
        return DEPARTURE_COUNTER_DEPENDENCIES
    return ()


def departure_counter_transfer_program_dependencies(program):
    effects = tuple(program.effects)
    marked = tuple(effect for effect in nested_effects((*effects, *program.handlers))
                   if effect.get("op") == DEPARTURE_COUNTER_TRANSFER_OPERATION)
    if (not marked and DEPARTURE_COUNTER_TRANSFER_CAPABILITY not in program.capability_dependencies
            and DEPARTURE_COUNTER_TRANSFER_COVERAGE not in program.coverage):
        return ()
    expected = departure_counter_transfer_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    condition_map = FrozenMap(program.event_condition or {})
    source_leave = (
        condition_map == FrozenMap(source_departure_counter_condition())
        and FrozenMap(program.target_schema or {}) == FrozenMap(source_departure_counter_target_schema())
    )
    generic_leave = (
        condition_map == FrozenMap(departure_counter_condition())
        and FrozenMap(program.target_schema or {}) == FrozenMap(departure_counter_target_schema())
    )
    if (not expected or effects != marked or (program.event, program.active_zone) != (DEPARTURE_COUNTER_EVENT, "battlefield")
            or program.handlers or not (source_leave or generic_leave)
            or (generic_leave and "intervening_condition" not in program.coverage)):
        raise ValueError("A departure transfer must keep its original controlled departure and exact targeted result")
    if generic_leave:
        printed = departure_transfer_kinds(getattr(program, "label", "").rsplit(" — ", 1)[-1])
        if printed or "counter_kinds" in effects[0]:
            if printed != tuple(effects[0].get("counter_kinds", ())):
                raise ValueError("Departure selector differs from its printed source")
    elif "counter_kinds" in effects[0]:
        raise ValueError("Source departure counter transfer moves all counters")
    return expected


def is_closed_departure_counter_transfer_program(program):
    try:
        required = departure_counter_transfer_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def departure_counter_condition_holds(context, controller):
    return (context.get("event") == DEPARTURE_COUNTER_EVENT
            and controller is not None and context.get("previous_controller") == controller
            and bool(departure_counter_snapshot(context.get(DEPARTURE_COUNTER_SNAPSHOT_FIELD))))
