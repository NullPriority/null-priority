"""An unrestricted graveyard search followed by a type-dependent source counter."""

from ..errors import GameRuleError
from ..library_search_model import (
    FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, SEARCH_SOURCE_COUNTER_VERSION,
)
from ..replacement.immutable import FrozenMap

TEMPLATE = "graveyard-search-spell-source-counter-v1"
MECHANICS = (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, "cr-122-counters")
DEPENDENCIES = (
    "library.search.fixed_counted", "library.search.restriction.static",
    "zone.change.destination_replacement", "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
)


def search(player="$controller"):
    return {
        "op": "search", "schema_version": SEARCH_SOURCE_COUNTER_VERSION,
        "searching_player": player, "zone": "library", "selector": {},
        "count": {"minimum": 1, "maximum": 1}, "optional": False,
        "destination": "graveyard", "reveal": False, "shuffle_after": True,
    }


def template():
    return TEMPLATE, (search(),), None, MECHANICS


def matches(effect):
    return effect.get("op") == "search" and effect.get("schema_version") == SEARCH_SOURCE_COUNTER_VERSION


def validate(effect, player="$controller"):
    if (not player or type(player) is not str
            or FrozenMap(effect) != FrozenMap(search(player))
            or type(effect["schema_version"]) is not int
            or any(type(n) is not int for n in effect["count"].values())
            or any(type(effect[k]) is not bool for k in ("optional", "reveal", "shuffle_after"))):
        raise ValueError("Graveyard search needs its exact mandatory single-card descriptor")


def payload_dependencies(effect):
    if not matches(effect):
        return ()
    validate(effect)
    return DEPENDENCIES


def node_dependencies(effects, target_schema, mechanics):
    if len(effects) != 1 or target_schema is not None or not set(MECHANICS) <= set(mechanics):
        return ()
    return payload_dependencies(effects[0])


def runtime_dependencies(program):
    if not any(matches(effect) for effect in program.effects):
        return ()
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (not node_dependencies(program.effects, program.target_schema, MECHANICS)
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.handlers) != 1 or program.event_condition is not None
            or (program.cost_schema or {}).get("text") != "{T}"):
        raise ValueError("Search and source counter require a battlefield tap activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (not ability.compiled_cost or not ability.tap_source or ability.mana_ability
            or ability.builtin_semantic_key != program.key or ability.cost_text != "{T}"
            or ability.target_schema is not None):
        raise ValueError("The graveyard search changed its activation")
    return DEPENDENCIES


def followup(host, context, moved):
    item = context.item
    program = host.semantics.get(item.semantic_key)
    if (program is None or item.controller != context.seat or item.kind != "activated_ability"
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise GameRuleError("The search requires its original activation")
    source = host.state.cards.get(item.source_object_id)
    if (not moved or source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return []
    card, = moved
    if (card.zone not in {"graveyard", "exile", "command"} or card.face_down
            or not host._search_candidate_matches(card, {"types_any": ["instant", "sorcery"]})):
        return []
    return [{"op": "place_counters", "card": "$source.zone_object", "source": "$source",
             "counter": "+1/+1", "amount": 1}]
