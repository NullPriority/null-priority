"""A single current creature set for a temporary stat result and a keyword counter."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


OPERATION = "apply_other_creature_stat_counter_set"
STAT_MEMBERS_FIELD = "other_creature_stat_counter_members"
CAPABILITY = "resolution.effect.other_creature_stat_keyword_counter_set"
MECHANIC = "other-creature-stat-keyword-counter-set"
VERSION = 1
CAPABILITIES = (CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "counter.producer.fixed_effect", "counter.characteristic.keyword", "counter.placement.quantity_replacement",
                "trigger.placement.apnap")
_INSTRUCTION = FrozenMap({"op": OPERATION, "schema_version": VERSION, "power": 2, "toughness": 2,
                          "counter": "indestructible"})


def other_creature_stat_counter_effect():
    return dict(_INSTRUCTION)


def decode_stat_counter_set(effect):
    if (not isinstance(effect, Mapping) or FrozenMap(effect) != _INSTRUCTION
            or any(type(effect[name]) is not int for name in ("schema_version", "power", "toughness"))):
        raise ValueError("Other-creature stats and counters require the complete typed instruction")
    return _INSTRUCTION


def other_creature_stat_counter_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if len(effects) != 1 or target_schema is not None or cost_schema is not None or MECHANIC not in mechanic_ids:
        return ()
    try:
        decode_stat_counter_set(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return CAPABILITIES


def other_creature_stat_counter_runtime_dependencies(program):
    found = tuple(effect for effect in nested_effects((program.effects, program.handlers)) if effect.get("op") == OPERATION)
    if not found and CAPABILITY not in program.capability_dependencies:
        return ()
    owned = other_creature_stat_counter_node_capabilities(
        effects=found, target_schema=program.target_schema, mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    chapter = program.event.removeprefix("saga.chapter.")
    if (not owned or chapter == program.event or not chapter.isdigit() or not int(chapter) or program.active_zone != "battlefield"
            or tuple(program.effects) != found or program.handlers or program.trigger_limit is not None):
        raise ValueError("Other-creature stats and counters require their original Saga chapter")
    return owned


def affected_others(cards, source_id):
    return tuple(sorted((card for card in cards if card.logical_object_id != source_id), key=lambda card: card.ref))


def capture_other_controlled_creatures(rows, source_id):
    return tuple((card.ref, card.logical_object_id) for card in affected_others(rows, source_id) if "creature" in card.types)


def make_stat_counter_set_followups(effect, members, source_ref):
    recipe = decode_stat_counter_set(effect)
    if not members:
        return ()
    return (
        FrozenMap({"op": "modify_all_matching_permanents_until_end_of_turn", STAT_MEMBERS_FIELD: members,
                   "power": recipe["power"], "toughness": recipe["toughness"]}),
        FrozenMap({"op": "place_counters_on_targets", "cards": tuple(ref for ref, _ in members),
                   "maximum_targets": len(members), "amount": 1, "counter": recipe["counter"], "source": source_ref}),
    )
