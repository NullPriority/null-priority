"""Prepare the canonical counter-placement result for a current commander target."""

from collections.abc import Mapping

from ..object_predicate import PermanentStatePredicateSpec
from ..replacement.immutable import FrozenMap
from ..selection.target_query import target_identity_matches_snapshot
from .effect_shape_walkers import nested_effects


FIELD = "commander_entry_counter_riders"
CAPABILITY = "counter.producer.commander_entry_type_riders"
MECHANIC = "commander-entry-counter-riders"
INSTRUCTION = FrozenMap({"op": "place_counter_batch", FIELD: 1, "card": "$target.0", "source": "$source"})
TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "commander": True,
    "state_predicate": PermanentStatePredicateSpec(entered_this_turn=True).to_dict(),
})
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_effect", "counter.producer.fixed_multikind_effect",
    "counter.placement.quantity_replacement", "state_query.commander.permanent_designation",
    "target.revalidate_resolution",
)


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    if (len(effects) == 1 and type(effects[0].get(FIELD)) is int and FrozenMap(effects[0]) == INSTRUCTION
            and isinstance(target_schema, Mapping) and FrozenMap(target_schema) == TARGET
            and active_zone == "battlefield" and MECHANIC in mechanics
            and plain_tap_activation_price_is_closed(cost_schema)):
        return DEPENDENCIES
    return ()


def program_dependencies(program):
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.destination is not None or len(program.handlers) != 1):
        raise ValueError("Commander entry counter placement needs its original sole tap activation and target")
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    ability, = activated_abilities_from_descriptors(program.handlers)
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))
            or not isinstance(ability.target_schema, Mapping) or FrozenMap(ability.target_schema) != TARGET):
        raise ValueError("Commander entry counter placement requires its authenticated activation catalog")
    return required


def bind_commander_entry_counter_riders(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program) or type(effect.get(FIELD)) is not int or FrozenMap(effect) != INSTRUCTION
        or item.kind != "activated_ability" or item.context.get("currently_resolving") is not True
    ):
        raise ValueError("Commander entry counter placement requires the original resolving activation")
    target = host._semantic_value("$target.0", item)
    snapshot = item.context.get("target_snapshots", {}).get(target, {})
    if (not isinstance(target, str) or not snapshot.get("object_id") or snapshot.get("zone_change_counter") is None
            or not target_identity_matches_snapshot(host, target, snapshot)):
        return None
    card = host.state.cards.get(snapshot["object_id"])
    if card is None or card.zone != "battlefield":
        return None

    from ..native_rules import native
    commander_entry_counter_riders = native.commander_entry_counter_riders

    types, _, _ = host._type_parts(host._target_snapshot(target)["type_line"])
    selected = commander_entry_counter_riders(
        card.is_commander, card.entered_battlefield_turn_sequence, host.state.turn_sequence,
        "creature" in types, "planeswalker" in types,
    )
    if not selected:
        return None
    subject = {"card": target, "source": host._semantic_value("$source", item)}
    placements = [{"counter": counter, "amount": 1} for counter in selected]
    if len(placements) == 1:
        return {"op": "place_counters", **subject, **placements[0]}
    return {"op": "place_counter_batch", **subject, "placements": placements}
