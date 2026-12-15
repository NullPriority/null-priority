"""Bind Explore to a current or departed original creature entry."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap


FIELD = "entry_explore_subject"
LKI_FIELD = "entry_explore_last_known"
TEMPLATE = "controlled-creature-entry-explore-v1"
DEPENDENCIES = (
    "keyword_action.explore.single", "resolution.event_object.fixed_result",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def entry_explore_condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def entry_explore_effect():
    return {"op": "explore", "player": "$controller", "card": "$context.card", FIELD: 1}


def entry_explore_node_capabilities(effects, target_schema):
    if (target_schema is None and len(effects) == 1 and FIELD in effects[0]
            and type(effects[0][FIELD]) is int and effects[0] == entry_explore_effect()):
        return DEPENDENCIES
    return ()


def entry_explore_program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))):
        return ()
    required = entry_explore_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.enter", "battlefield")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(entry_explore_condition())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The exploring object must be the original controlled creature entrant")
    return required


def _types(host, card):
    values = host._effective_card_data(card)
    return sorted(host._type_parts(str(values.get("type_line") or ""))[0])


def capture_entry_explorer_departure(host, program, context, card):
    if (program is None or not entry_explore_node_capabilities(program.effects, program.target_schema)
            or context.get("card_object_identity") != card.logical_object_id
            or context.get("card") != card.ref):
        return False
    context.setdefault(LKI_FIELD, {"player": card.controller, "types": _types(host, card)})
    return True


def bind_entry_explore(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "creature.enter" or program is None
            or not host.semantic_program_is_current_trusted(program) or not entry_explore_program_dependencies(program)
            or FrozenMap(effect) != FrozenMap(program.effects[0])):
        raise ValueError("Explore requires its original resolving creature entrance")
    context = item.context
    ref, logical = context.get("card"), context.get("card_object_identity")
    if type(ref) is not str or not ref or type(logical) is not str or not logical:
        raise ValueError("Explore lost the original entering incarnation")
    object_id, separator, zone_change = logical.rpartition("@")
    if not object_id or not separator or not zone_change.isascii() or not zone_change.isdecimal():
        raise ValueError("Explore requires an original physical entering object")
    card = host.state.cards.get(object_id)
    if card is not None and card.zone == "battlefield" and card.logical_object_id == logical and card.ref == ref:
        lki = {"player": card.controller, "types": _types(host, card)}
    else:
        lki = context.get(LKI_FIELD)
    if not isinstance(lki, Mapping) or set(lki) != {"player", "types"} or lki["player"] not in host.seats:
        raise ValueError("The departed explorer lacks its last battlefield controller and types")
    if lki["player"] not in host.active_seats:
        return None
    bound = {"reference": ref, "logical_object_id": logical, "types": lki["types"]}
    entry_explore_subject(bound)
    return {"op": "explore", "player": lki["player"], "card": ref, FIELD: bound}


def entry_explore_subject(value):
    if (not isinstance(value, Mapping) or set(value) != {"reference", "logical_object_id", "types"}
            or any(type(value[key]) is not str or not value[key] or value[key].startswith("$")
                   for key in ("reference", "logical_object_id"))
            or not isinstance(value["types"], (list, tuple))
            or any(type(name) is not str or not name for name in value["types"])
            or len(set(value["types"])) != len(value["types"])):
        raise ValueError("Explore requires its exact bound entering object and public types")
    return value["reference"], value["logical_object_id"], tuple(value["types"])
