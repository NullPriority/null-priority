"""Typed result shapes for controlled flying and subtype entry occurrences."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..creature_subtypes import canonical_creature_subtype
from ..event_counter_reference import EVENT_ENTRY_OBJECT
from ..event_damage_source_model import EVENT_DAMAGE_SOURCE_CAPABILITY, EventDamageSourceReference
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec
from ..replacement.immutable import thaw_value

ENTRY_FLYING_HASTE_VARIANT = "controlled_flying_entry_haste"
ENTRY_COUNTER_HASTE_VARIANT = "other_controlled_nontoken_entry_counter_haste"
ENTRY_SUBTYPE_DAMAGE_VARIANT = "controlled_subtype_entry_count_damage"
ZOMBIE_ENTRY_SHRINK_VARIANT = "source_or_any_zombie_entry_shrink"
ZOMBIE_ENTRY_SHRINK_TEMPLATE = "source-or-zombie-entry-non-zombie-shrink-v1"
ENTRY_FLYING_HASTE_CAPABILITY = "trigger.effect.controlled_flying_entry_haste"
ENTRY_COUNTER_HASTE_CAPABILITY = "trigger.effect.other_controlled_nontoken_entry_counter_haste"
ENTRY_COUNTER_HASTE_TEMPLATE = "other-controlled-nontoken-entry-counter-and-haste-v1"
ENTRY_SUBTYPE_DAMAGE_CAPABILITY = "trigger.effect.controlled_subtype_entry_count_damage"
SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY = "trigger.effect.source_or_controlled_subtype_entry_count_damage"
ENTRY_SUBTYPE_DAMAGE_TEMPLATE = "controlled-subtype-entry-count-damage-v1"
SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE = "source-or-controlled-subtype-entry-count-damage-v1"
_ENTRY_CAPABILITIES = (
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
_CONTROLLER = {"field": "controller", "op": "eq", "value": "$source.controller"}


def other_controlled_nontoken_entry_condition():
    from ..token_copy_recipient_model import other_nontoken_creature_entry_condition

    return {"all": [dict(_CONTROLLER), *other_nontoken_creature_entry_condition()["all"]]}


def entry_counter_haste_effects():
    return (
        {"op": "place_counters", "card": EVENT_ENTRY_OBJECT, "counter": "+1/+1", "amount": 1, "source": "$source"},
        flying_entry_haste_effect(),
    )


def entry_counter_haste_capabilities(effects, target_schema):
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities

    if (target_schema is not None or len(effects) != 2
            or effects[0].get("op") != "place_counters" or effects[1].get("op") != "grant_keyword_until_end_of_turn"
            or tuple(thaw_value(effects)) != entry_counter_haste_effects()):
        return ()
    counter = fixed_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=None,
        mechanic_ids=("cr-122-counters", "fixed-entry-event-object-counter"),
    )
    if not counter:
        return ()
    return (
        ENTRY_COUNTER_HASTE_CAPABILITY, *counter, "counter.producer.fixed_event_trigger",
        "resolution.event_object.fixed_result", "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "combat.attack.haste", "activation.tap_untap_cost.haste", *_ENTRY_CAPABILITIES,
    )


def entry_counter_haste_runtime_dependencies(program):
    marked = (ENTRY_COUNTER_HASTE_CAPABILITY in program.capability_dependencies
              or program.provenance.get("template_id") == ENTRY_COUNTER_HASTE_TEMPLATE)
    required = entry_counter_haste_capabilities(program.effects, program.target_schema)
    if not marked and not required:
        return ()
    if (not required or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or (program.event, program.active_zone) != ("creature.enter", "battlefield")
            or thaw_value(program.event_condition) != other_controlled_nontoken_entry_condition()
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Counter and haste require the original other controlled nontoken creature entry")
    return required


def controlled_flying_entry_condition():
    return {"all": [dict(_CONTROLLER), {"field": "keywords", "op": "contains_any", "value": ["flying"]}]}


def controlled_subtype_entry_condition(subtype):
    if subtype is None or canonical_creature_subtype(subtype) != subtype:
        raise ValueError("Controlled entry requires a canonical subtype")
    return {"all": [dict(_CONTROLLER), {"field": "subtypes", "op": "contains_any", "value": [subtype]}]}


def source_or_controlled_subtype_entry_condition(subtype):
    return {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        controlled_subtype_entry_condition(subtype),
    ]}


def zombie_entry_shrink_condition():
    return {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
    ]}


def zombie_entry_shrink_effect():
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), excluded_subtypes=("zombie",))
    return {"op": "modify_all_matching_permanents_until_end_of_turn", "predicate": query.to_dict(),
            "power": -1, "toughness": -1}


def zombie_entry_shrink_node_dependencies():
    return (*_ENTRY_CAPABILITIES, "continuous.resolution.fixed_characteristics_until_end_of_turn")


def flying_entry_haste_effect():
    return {"op": "grant_keyword_until_end_of_turn", "card": "$event.permanent_object", "keyword": "Haste"}


def flying_entry_haste_node_capabilities(*, effects, target_schema, mechanic_ids=()):
    del mechanic_ids
    if target_schema is not None or tuple(thaw_value(effects)) != (flying_entry_haste_effect(),):
        return ()
    return (
        ENTRY_FLYING_HASTE_CAPABILITY, "resolution.event_object.fixed_result", "combat.block.flying",
        "combat.attack.haste", "activation.tap_untap_cost.haste",
        "continuous.resolution.fixed_characteristics_until_end_of_turn", *_ENTRY_CAPABILITIES,
    )


def flying_entry_haste_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    leaves = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if effect.get("op") == "grant_keyword_until_end_of_turn"
                   and effect.get("card") == "$event.permanent_object")
    if not leaves and ENTRY_FLYING_HASTE_CAPABILITY not in program.capability_dependencies:
        return ()
    required = flying_entry_haste_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if (
        not required or leaves != tuple(program.effects) or program.handlers or program.cost_schema is not None
        or (program.event, program.active_zone) != ("creature.enter", "battlefield")
        or thaw_value(program.event_condition) != controlled_flying_entry_condition()
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Entry haste requires its sole originally controlled flying creature occurrence")
    return required


def entry_subtype_damage_effect(subtype):
    quantity = CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,)),
    )
    return {
        "op": "damage", "source": EventDamageSourceReference("permanent.enter").to_dict(),
        "target": "$target.0", "amount": PublicQueryAmountSpec(quantity).to_dict(),
    }


def entry_subtype_damage_subtype(effect):
    amount = effect.get("amount")
    if not isinstance(amount, Mapping) or amount.get("kind") != PUBLIC_QUERY_AMOUNT_KIND:
        return None
    spec = PublicQueryAmountSpec.from_dict(amount)
    quantity = spec.quantity
    query = getattr(quantity, "query", None)
    subtypes = getattr(query, "subtypes_all", ())
    if len(subtypes) != 1 or canonical_creature_subtype(subtypes[0]) != subtypes[0]:
        return None
    subtype, = subtypes
    return subtype if thaw_value(effect) == entry_subtype_damage_effect(subtype) else None


def entry_subtype_damage_target_schema():
    from .damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS

    return thaw_value(_FIXED_DAMAGE_TARGET_SCHEMAS["any_target"])


def entry_subtype_damage_capabilities(effect, target_schema):
    from .damage_capability_shapes import fixed_damage_node_capabilities

    if (entry_subtype_damage_subtype(effect) is None
            or thaw_value(target_schema) != entry_subtype_damage_target_schema()
            or type(target_schema["count"]) is not int):
        return ()
    base = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$target.0", "amount": 1},),
        target_schema=target_schema, mechanic_ids=("cr-120-damage", "cr-115-targets"),
    )
    return (*base, EVENT_DAMAGE_SOURCE_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY,
            ENTRY_SUBTYPE_DAMAGE_CAPABILITY, *_ENTRY_CAPABILITIES) if base else ()


def entry_subtype_damage_program_dependencies(program, leaves):
    template = program.provenance.get("template_id")
    source_or_subtype = template == SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE
    marked = source_or_subtype or SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY in program.capability_dependencies
    subtype = entry_subtype_damage_subtype(leaves[0]) if len(leaves) == 1 else None
    if subtype is None and not marked:
        return ()
    return validate_entry_subtype_damage_program(program, leaves, subtype, source_or_subtype=source_or_subtype,
                                                 marked=marked)


def validate_entry_subtype_damage_program(program, leaves, subtype, *, source_or_subtype=False, marked=False):
    if (
        subtype is None or leaves != tuple(program.effects) or program.handlers or program.cost_schema is not None
        or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Entry damage requires the same controlled entering subtype as the live count")
    if source_or_subtype:
        if (thaw_value(program.event_condition) != source_or_controlled_subtype_entry_condition(subtype)
                or program.trigger_limit is not None):
            raise ValueError("Source-or-subtype damage requires its exact source and controlled entry alternatives")
        return (SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY,)
    if marked or thaw_value(program.event_condition) != controlled_subtype_entry_condition(subtype):
        raise ValueError("Entry damage requires the same controlled entering subtype as the live count")
    return ()
