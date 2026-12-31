from __future__ import annotations

"""Runtime minimum and event compatibility for sealed occurrence results."""

from collections.abc import Mapping
from importlib import import_module
from ..block_characteristic_model import BLOCK_CHARACTERISTIC_CONDITION
from ..phasing_model import (
    PHASE_OUT_ANY_NUMBER_SET_CAPABILITY, PHASE_OUT_CAPABILITY, PHASE_OUT_OPERATION,
    PHASE_OUT_TARGET_SET_CAPABILITY, PHASE_OUT_TARGET_SET_SUBJECT, PHASING_CAPABILITY,
    OPTIONAL_ENTRY_PHASE_OUT_CAPABILITY, OPTIONAL_ENTRY_PHASE_OUT_VERSION,
    SOURCE_ENTRY_PHASE_OUT_CAPABILITY, SOURCE_ENTRY_PHASE_OUT_TEMPLATE, SOURCE_ENTRY_PHASE_OUT_VERSION,
    source_entry_phase_out_schema,
    any_number_phase_out_schema, optional_entry_phase_out_schema, validate_phase_out_effect,
)
from ..replacement.immutable import FrozenMap
from ..source_control_phase_in_model import (
    SOURCE_CONTROL_PHASE_OUT_CAPABILITY, SOURCE_CONTROL_PHASE_OUT_SUBJECT, SOURCE_CONTROL_PHASE_OUT_TARGET,
)
from .equipped_attack_die import equipped_attack_die_runtime_dependencies
from .event_subscriptions import FixedEventSubscriptionSet
from .tap_state_capability_shapes import event_next_untap_node_capabilities
from .rdup_4_common import is_closed_redirection_program


def _permanent_receiving_condition(value):
    if not isinstance(value,Mapping):return False
    if set(value)=={'field','op','value'}:
        return value=={'field':'target_kind','op':'eq','value':'permanent'}
    if set(value)=={'all'} and isinstance(value['all'],(list,tuple)):
        return any(_permanent_receiving_condition(child) for child in value['all'])
    if set(value)=={'any'} and isinstance(value['any'],(list,tuple)) and value['any']:
        return all(_permanent_receiving_condition(child) for child in value['any'])
    return False


def _permanent_occurrence_subscriptions(program):
    condition=getattr(program,'event_condition',None)
    subscriptions=FixedEventSubscriptionSet.from_condition(condition)
    values=tuple((child.event,child.condition) for child in subscriptions.subscriptions) if subscriptions else ((program.event,condition),)
    for event,condition in values:
        event=event.removesuffix('.self')
        if event in {'permanent.tap','permanent.untap'}:continue
        if event not in {'damage.received','combat.damage.received'} or not _permanent_receiving_condition(condition):return False
    return True


_PHASE_OUT_CREATURE = {"zones": ["battlefield"], "categories": ["permanent"],
                       "count": 1, "types_any": ["creature"]}


def _announced_phase_out_capabilities(target_schema):
    from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
    from ..replacement.immutable import FrozenMap
    from ..target_cardinality import ANNOUNCED_TARGET_SET_CAPABILITY, AnnouncedTargetCardinality
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    schema = {key: value for key, value in _PHASE_OUT_CREATURE.items() if key != "count"}
    schema["count_parameter"] = AnnouncedTargetCardinality(selection="up_to").to_dict()
    if not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != FrozenMap(schema):
        return ()
    try:
        AnnouncedTargetCardinality.from_dict(target_schema["count_parameter"])
    except (TypeError, ValueError):
        return ()
    return (
        PHASE_OUT_TARGET_SET_CAPABILITY, PHASE_OUT_CAPABILITY, PHASING_CAPABILITY,
        ANNOUNCED_TARGET_SET_CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "target.revalidate_resolution",
        *direct_target_predicate_capabilities(_PHASE_OUT_CREATURE),
    )



def _any_number_phase_out_capabilities(target_schema):
    from ..replacement.immutable import FrozenMap
    from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY, AnnouncedTargetCardinality
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    if not isinstance(target_schema, Mapping):
        return ()
    scopes = [any_number_phase_out_schema(other_creatures=other) for other in (False, True)]
    if not any(FrozenMap(target_schema) == FrozenMap(scope) for scope in scopes):
        return ()
    try:
        AnnouncedTargetCardinality.from_dict(target_schema["count_parameter"])
    except (TypeError, ValueError):
        return ()
    singular = {key: value for key, value in target_schema.items() if key != "count_parameter"}
    singular["count"] = 1
    return (
        PHASE_OUT_ANY_NUMBER_SET_CAPABILITY, PHASE_OUT_CAPABILITY, PHASING_CAPABILITY,
        ANY_NUMBER_TARGET_CAPABILITY, "target.revalidate_resolution",
        *direct_target_predicate_capabilities(singular),
    )


COUNTER_THEN_PHASE_OUT_CAPABILITY = "resolution.effect.counter_then_phase_out_target_creature"


def counter_then_phase_out_effects():
    from ..phasing_model import phase_out_effect

    return (
        {"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source"},
        phase_out_effect(targeted=True),
    )


def counter_then_phase_out_capabilities(effects, target_schema, *, cost_schema=None):
    if (len(effects) != 2 or cost_schema is not None or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != FrozenMap(_PHASE_OUT_CREATURE)
            or any(not isinstance(effect, Mapping) for effect in effects)
            or tuple(FrozenMap(effect) for effect in effects) != tuple(
                FrozenMap(effect) for effect in counter_then_phase_out_effects()
            )
            or type(effects[0].get("amount")) is not int or type(effects[1].get("schema_version")) is not int):
        return ()
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities

    counter = fixed_counter_placement_node_capabilities(
        effects=(effects[0],), target_schema=target_schema, mechanic_ids=("cr-122-counters", "cr-115-targets"),
    )
    phase = phase_out_node_capabilities((effects[1],), target_schema)
    return (COUNTER_THEN_PHASE_OUT_CAPABILITY, *dict.fromkeys((*counter, *phase))) if counter and phase else ()


def phase_out_node_capabilities(effects, target_schema, *, cost_schema=None):
    if len(effects) == 2:
        from .battlefield_phase_hold import activated_battlefield_phase_hold_capabilities

        return (counter_then_phase_out_capabilities(effects, target_schema, cost_schema=cost_schema)
                or activated_battlefield_phase_hold_capabilities(effects, target_schema, cost_schema=cost_schema))
    if len(effects) != 1:
        return ()
    effect = effects[0]
    try:
        subject = validate_phase_out_effect(effect)
    except ValueError:
        return ()
    if subject == PHASE_OUT_TARGET_SET_SUBJECT:
        from .casting_additional_cost_groups import fixed_additional_cost_node_capabilities

        if effect["schema_version"] in (OPTIONAL_ENTRY_PHASE_OUT_VERSION, SOURCE_ENTRY_PHASE_OUT_VERSION):
            from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

            with_source = effect["schema_version"] == SOURCE_ENTRY_PHASE_OUT_VERSION
            schema = source_entry_phase_out_schema() if with_source else optional_entry_phase_out_schema()
            if (not isinstance(target_schema, Mapping) or type(target_schema.get("up_to")) is not int
                    or FrozenMap(target_schema) != FrozenMap(schema)
                    or cost_schema is not None):
                return ()
            if with_source:
                return (SOURCE_ENTRY_PHASE_OUT_CAPABILITY, PHASE_OUT_CAPABILITY, PHASING_CAPABILITY,
                        "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                        "target.revalidate_resolution", *direct_target_predicate_capabilities(
                            {**_PHASE_OUT_CREATURE, "controller_relation": "you"}))
            return (OPTIONAL_ENTRY_PHASE_OUT_CAPABILITY, PHASE_OUT_CAPABILITY, PHASING_CAPABILITY,
                    "target.revalidate_resolution", *direct_target_predicate_capabilities(_PHASE_OUT_CREATURE))
        if effect["schema_version"] == 3:
            owned = _any_number_phase_out_capabilities(target_schema)
        else:
            owned = _announced_phase_out_capabilities(target_schema)
        return (*owned, *fixed_additional_cost_node_capabilities(cost_schema=cost_schema)) if owned else ()
    from ..phasing_model import BATTLEFIELD_PHASE_OUT_SUBJECT, SPELL_TARGET_PHASE_OUT_SUBJECT
    from .phase_occurrence_shapes import SPELL_TARGET_PHASE_OUT_DEPENDENCIES
    from ..phasing_model import CREATURE_SET_PHASE_HOLD_SUBJECT
    from .counted_creature_phase_hold import counted_creature_phase_hold_capabilities

    if subject == CREATURE_SET_PHASE_HOLD_SUBJECT:
        return counted_creature_phase_hold_capabilities(effect, target_schema) if cost_schema is None else ()
    from .battlefield_phase_hold import battlefield_phase_hold_capabilities

    if subject == BATTLEFIELD_PHASE_OUT_SUBJECT:
        return battlefield_phase_hold_capabilities(effect, target_schema) if cost_schema is None else ()

    if subject == SPELL_TARGET_PHASE_OUT_SUBJECT:
        return SPELL_TARGET_PHASE_OUT_DEPENDENCIES if target_schema is None and cost_schema is None else ()
    required = (PHASE_OUT_CAPABILITY, PHASING_CAPABILITY)
    if subject == SOURCE_CONTROL_PHASE_OUT_SUBJECT:
        if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != SOURCE_CONTROL_PHASE_OUT_TARGET):
            return ()
        from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities
        return (*required, SOURCE_CONTROL_PHASE_OUT_CAPABILITY, "target.revalidate_resolution",
                *direct_target_predicate_capabilities(target_schema))
    from ..phasing_model import (
        CONTROLLED_LAND_PHASE_OUT_SUBJECT, TARGET_PLAYER_NONLAND_PHASE_OUT_SUBJECT,
        TARGET_PLAYER_CREATURE_PHASE_OUT_CAPABILITY, TARGET_PLAYER_CREATURE_PHASE_OUT_SUBJECT,
        target_player_creature_phase_out_schema,
    )

    if subject == TARGET_PLAYER_NONLAND_PHASE_OUT_SUBJECT:
        return ()
    if subject == TARGET_PLAYER_CREATURE_PHASE_OUT_SUBJECT:
        if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != FrozenMap(target_player_creature_phase_out_schema())):
            return ()
        return (*required, TARGET_PLAYER_CREATURE_PHASE_OUT_CAPABILITY, "target.revalidate_resolution")
    if subject == CONTROLLED_LAND_PHASE_OUT_SUBJECT:
        return (*required, "trigger.effect.fixed_event", "trigger.placement.apnap") if target_schema is None else ()
    from ..phasing_model import EQUIPPED_CREATURE_PHASE_OUT_SUBJECT

    if subject == EQUIPPED_CREATURE_PHASE_OUT_SUBJECT:
        from ..attachment_references import ATTACHMENT_INFORMATION_CAPABILITY

        return (*required, ATTACHMENT_INFORMATION_CAPABILITY,
                "attachment.reference.current_or_lki") if target_schema is None else ()
    if subject == "source":
        return required if target_schema is None else ()
    if (effect["card"] != "$target.0" or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int):
        return ()
    allowed = ({"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
               _PHASE_OUT_CREATURE, {**_PHASE_OUT_CREATURE, "controller_relation": "you"},
               {**_PHASE_OUT_CREATURE, "controller_relation": "opponent"},
               {**_PHASE_OUT_CREATURE, "types_any": ["artifact", "creature", "land"]})
    if not any(FrozenMap(target_schema) == FrozenMap(schema) for schema in allowed):
        return ()
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities
    return (*required, "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema))


def _kicked_player_creature_phasing_dependencies(program):
    from ..phasing_model import phase_out_effect, target_player_creature_phase_out_effect
    from ..replacement.immutable import thaw_value
    from .kicked_target_replacement_shapes import kicked_target_replacement_capabilities

    if len(program.effects) != 1:
        return ()
    wrapper = program.effects[0]
    if (not isinstance(wrapper, Mapping) or wrapper.get("op") != "apply_if_public_condition"
            or wrapper.get("schema_version") != 11):
        return ()
    target_binding = wrapper.get("target_binding")
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:") or program.handlers
        or program.event_condition is not None or program.trigger_limit is not None
        or not isinstance(target_binding, Mapping)
        or thaw_value(wrapper.get("effects")) != [target_player_creature_phase_out_effect()]
        or thaw_value(wrapper.get("otherwise_effects")) != [phase_out_effect(targeted=True)]
        or thaw_value(target_binding.get("normal")) != _PHASE_OUT_CREATURE
    ):
        raise ValueError("Kicked creature phasing requires both original target contracts")
    return kicked_target_replacement_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )


def phase_out_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effect_operations
    from .next_personal_turn_protection import next_personal_turn_protection_runtime_dependencies

    if (SOURCE_ENTRY_PHASE_OUT_CAPABILITY in getattr(program, "capability_dependencies", ())
            or getattr(program, "provenance", {}).get("template_id") == SOURCE_ENTRY_PHASE_OUT_TEMPLATE
            or any(isinstance(effect, Mapping) and effect.get("op") == PHASE_OUT_OPERATION
                   and effect.get("schema_version") == SOURCE_ENTRY_PHASE_OUT_VERSION
                   for effect in program.effects)):
        required = phase_out_node_capabilities(program.effects, program.target_schema, cost_schema=program.cost_schema)
        if (SOURCE_ENTRY_PHASE_OUT_CAPABILITY not in required
                or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or not program.ability_id.startswith("trigger:") or program.handlers
                or program.event_condition is not None or program.trigger_limit is not None):
            raise ValueError("Source and optional controlled creature phasing requires its original entry trigger")
        return required
    if required := next_personal_turn_protection_runtime_dependencies(program):
        return required
    if len(program.effects) == 2:
        from ..phasing_model import ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT

        if program.effects[1].get("subject") == ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT:
            from .battlefield_phase_hold import activated_battlefield_phase_hold_runtime_dependencies

            return activated_battlefield_phase_hold_runtime_dependencies(program)
    if COUNTER_THEN_PHASE_OUT_CAPABILITY in getattr(program, "capability_dependencies", ()) or (
        len(program.effects) == 2 and PHASE_OUT_OPERATION in nested_effect_operations(program.effects)
    ):
        required = counter_then_phase_out_capabilities(
            program.effects, program.target_schema, cost_schema=getattr(program, "cost_schema", None),
        )
        if (not required or (program.event, program.active_zone) != ("resolve", "stack")
                or not program.ability_id.startswith("spell:") or program.handlers
                or program.event_condition is not None or program.trigger_limit is not None):
            raise ValueError("The counter and phase-out require one complete legal spell target")
        return required
    if PHASE_OUT_OPERATION not in nested_effect_operations(program.effects):
        return ()
    if required := _kicked_player_creature_phasing_dependencies(program):
        return required
    required = phase_out_node_capabilities(program.effects, program.target_schema)
    if (not required or program.active_zone not in ("battlefield", "stack")
            or (program.effects[0]["subject"] == "source" and program.active_zone != "battlefield")):
        raise ValueError("Phase out requires one complete battlefield-source or single-target result")
    subject = program.effects[0]["subject"]
    from ..phasing_model import CREATURE_SET_PHASE_HOLD_SUBJECT, EQUIPPED_CREATURE_PHASE_OUT_SUBJECT

    if subject == EQUIPPED_CREATURE_PHASE_OUT_SUBJECT and (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or program.event_condition is not None or program.trigger_limit is not None
    ):
        raise ValueError("Equipped phasing requires its original Equipment activation")
    if subject == CREATURE_SET_PHASE_HOLD_SUBJECT:
        from .counted_creature_phase_hold import counted_creature_phase_hold_runtime_dependencies

        return counted_creature_phase_hold_runtime_dependencies(program)
    from ..phasing_model import BATTLEFIELD_PHASE_OUT_SUBJECT, SPELL_TARGET_PHASE_OUT_SUBJECT
    if subject == BATTLEFIELD_PHASE_OUT_SUBJECT:
        from .battlefield_phase_hold import battlefield_phase_hold_runtime_dependencies

        return battlefield_phase_hold_runtime_dependencies(program)
    if subject == SPELL_TARGET_PHASE_OUT_SUBJECT:
        from .phase_occurrence_shapes import spell_target_phase_out_runtime_dependencies

        return spell_target_phase_out_runtime_dependencies(program)
    if subject == SOURCE_CONTROL_PHASE_OUT_SUBJECT and (
        program.event not in {"saga.chapter.1", "saga.chapter.2"} or program.active_zone != "battlefield"
        or program.cost_schema is not None or program.handlers or program.event_condition is not None
    ):
        raise ValueError("Source-controlled phasing requires one original ordinary first or second Saga chapter")
    from ..phasing_model import CONTROLLED_LAND_PHASE_OUT_SUBJECT, controlled_land_set_phase_out_condition

    if subject == CONTROLLED_LAND_PHASE_OUT_SUBJECT and (
        (program.event, program.active_zone) != ("step.begin", "battlefield")
        or program.cost_schema is not None or program.handlers
        or program.event_condition != controlled_land_set_phase_out_condition()
    ):
        raise ValueError("Land set phasing requires the original controller's upkeep")
    if subject == PHASE_OUT_TARGET_SET_SUBJECT:
        effect = program.effects[0]
        entry_targets = effect["schema_version"] == 3 and program.target_schema.get("source_exclusion") is True
        if effect["schema_version"] == OPTIONAL_ENTRY_PHASE_OUT_VERSION:
            valid = ((program.event, program.active_zone) == ("permanent.enter.self", "battlefield")
                     and program.cost_schema is None and not program.handlers)
        elif entry_targets:
            valid = program.event == "permanent.enter.self" and program.active_zone == "battlefield"
        else:
            valid = program.event == "resolve" and program.active_zone == "stack" and program.ability_id.startswith("spell:")
        if not valid:
            raise ValueError("The phasing target set requires its printed spell or entry scope")
    return required


def is_closed_phase_out_program(program):
    if not any(effect.get("op") == PHASE_OUT_OPERATION for effect in program.effects):
        return False
    return is_closed_redirection_program(program, phase_out_runtime_dependencies)


def controlled_attacker_delayed_phase_out_runtime_dependencies(program):
    from ..delayed_object_model import (
        CONTROLLED_ATTACKER_PHASE_OUT_VERSION, RESOLVE_OBJECT_ACTION, SCHEDULE_OBJECT_ACTION,
        controlled_attacker_delayed_phase_out_capabilities, controlled_attacker_delayed_phase_out_effect,
        validate_delayed_object_instruction,
    )
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") in (SCHEDULE_OBJECT_ACTION, RESOLVE_OBJECT_ACTION)
               and (effect.get("schema_version") == CONTROLLED_ATTACKER_PHASE_OUT_VERSION
                    or effect.get("action") == "phase_out")
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or "one_or_more_event_batch" in program.coverage or len(program.effects) != 1
            or program.event_condition != {"field": "controller", "op": "eq", "value": "$source.controller"}
            or program.effects[0] != controlled_attacker_delayed_phase_out_effect()):
        raise ValueError("Delayed phasing requires its exact controlled attack and end-of-combat action")
    validate_delayed_object_instruction(program.effects[0], compiled=True)
    return controlled_attacker_delayed_phase_out_capabilities()


def controlled_combat_dealer_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}


def _controlled_combat_dealer_blink_dependencies(program):
    from ..replacement.immutable import FrozenMap
    from .fixed_effect_clause_shapes import fixed_optional_effect_node_capabilities
    from .effect_shape_walkers import nested_effects

    linked = [
        effect for effect in nested_effects(program.effects)
        if effect.get("op") == "linked_exile_return" and effect.get("cards") == "$event.permanent_object"
    ]
    if not linked:
        return ()
    if (program.event == "creature.enter" and program.target_schema is None
            and len(program.effects) == 2
            and program.effects[0].get("op") == "linked_exile_return"
            and program.effects[0].get("phase") == "exile"
            and program.effects[0].get("cards") == "$event.permanent_object"
            and program.effects[1].get("op") == "linked_exile_return"
            and program.effects[1].get("phase") == "return"
            and program.effects[0].get("spec", {}).get("timing") == "source_departure"):
        return ()
    effects = program.effects
    if (
        (program.event, program.active_zone) != ("damage.dealt", "battlefield")
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or len(linked) != 1 or len(effects) != 1 or effects[0].get("op") != "offer_optional_effect"
        or FrozenMap(program.event_condition or {}) != FrozenMap(controlled_combat_dealer_condition())
    ):
        raise ValueError("Optional combat dealer return requires its exact sealed untargeted damage occurrence")
    required = fixed_optional_effect_node_capabilities(
        effects=effects, target_schema=None, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Optional combat dealer return requires its closed immediate owner-return pair")
    return (*required, "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap")


def attacking_color_bonus_effects():
    """CR 611.2c locks each color's current attacking creatures at resolution."""
    from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

    return tuple({
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), colors_all=(color,),
            state_predicate=PermanentStatePredicateSpec(attacking=True),
        ).to_dict(),
        "power": power, "toughness": toughness,
    } for color, power, toughness in (("R", 2, 0), ("W", 0, 2)))


def _attacking_color_bonus_dependencies(program):
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if program.event != "creature.attacks" and template != "fixed-typed-effect-source-attacks-trigger-v1":
        return ()
    operation = "modify_all_matching_permanents_until_end_of_turn"
    if not program.effects or any(effect.get("op") != operation for effect in program.effects):
        return ()
    if not any(isinstance(query := effect.get("predicate"), Mapping) and query.get("colors_all")
               and isinstance(state := query.get("state_predicate"), Mapping) and state.get("attacking") is True
               for effect in program.effects):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import immutable_fingerprint
    from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC, closed_effect_program_node_capabilities

    if len(program.effects) != 2 and CLOSED_EFFECT_PROGRAM_MECHANIC not in program.coverage:
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or immutable_fingerprint(program.effects) != immutable_fingerprint(attacking_color_bonus_effects())):
        raise ValueError("Attacking color bonuses require the original source attack and both exact creature sets")
    required = closed_effect_program_node_capabilities(
        effects=program.effects, target_schema=None, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Attacking color bonuses require an ordered pair of closed public modifiers")
    return (*required, "trigger.event.normalized_self_attack", "trigger.effect.fixed_event", "trigger.placement.apnap")


def _library_counter_result_dependencies(effect, coverage):
    from ..replacement.immutable import immutable_fingerprint

    if effect.get("op") == "place_counters_on_set":
        from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
        from ..object_predicate import ObjectQuerySpec
        from .public_event_counter_set_shapes import public_event_counter_set_node_capabilities

        creatures = AffectedPermanentSetSpec(
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)), PermanentControllerRelation.ACTOR,
        )
        if (effect.get("counter") != "+1/+1" or effect.get("amount") != 1
                or immutable_fingerprint(effect.get("set")) != immutable_fingerprint(creatures.to_dict())):
            return ()
        return public_event_counter_set_node_capabilities(effects=(effect,), target_schema=None, mechanic_ids=coverage)

    if (effect.get("op") != "offer_optional_mana_payment"
            or not {"fixed-public-event-source-counter", "cr-121-drawing-a-card"} <= coverage):
        return ()
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from ..util import normalize_mana_bundle
    from .fixed_controller_effect_shapes import fixed_counter_controller_effect_sequence_node_capabilities
    from .fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities

    cost = {"GENERIC": 2, **normalize_mana_bundle(None)}
    expected = {
        "op": "offer_optional_mana_payment", "schema_version": 2, "player": "$controller", "cost": cost,
        "payment": FixedEffectPaymentSpec("mana", requirements=FrozenMap(cost)).to_dict(),
        "effects": [
            {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
             "counter": "+1/+1", "amount": 1},
            {"op": "draw", "player": "$controller", "count": 1, "private": True},
        ],
    }
    if immutable_fingerprint(effect) != immutable_fingerprint(expected):
        return ()
    sequence = fixed_counter_controller_effect_sequence_node_capabilities(
        effects=effect["effects"], target_schema=None, mechanic_ids=coverage,
    )
    payment = fixed_effect_payment_node_capabilities(effects=(effect,), target_schema=None, mechanic_ids=coverage)
    return tuple(sorted({*sequence, *payment})) if sequence and payment else ()


def _controller_library_counter_dependencies(program):
    """Recognize both controller actions independently of the declared capabilities."""
    events = ("player.scried", "player.surveilled")
    multi = getattr(program, "provenance", {}).get("template_id") == "fixed-counter-public-multi-event-trigger-v1"
    if not multi and program.event not in events:
        return ()
    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    arms = subscriptions.subscriptions if subscriptions is not None else ()
    observed = tuple(arm.event for arm in arms)
    if program.event not in events and not set(events).intersection(observed):
        return ()
    # The same two actions also have an independent, draw-only subscription.
    if not multi and not (observed == events and any(
            effect.get("op") in {"place_counters_on_set", "offer_optional_mana_payment"} for effect in program.effects)):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    coverage = set(program.coverage)
    controller = {"field": "player", "op": "eq", "value": "$source.controller"}
    if (not multi or (program.event, program.active_zone) != (events[0], "battlefield")
            or observed != events or any(arm.condition != controller for arm in arms)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription",
                    "fixed-counter-event-trigger", "trigger-event-normalized-public-action"} <= coverage):
        raise ValueError("Library counters require both original controller actions on one untargeted trigger")
    result = _library_counter_result_dependencies(program.effects[0], coverage)
    if not result:
        raise ValueError("Library counters require the controlled creature set or the paid source counter and draw")
    return (*result, "trigger.subscription.fixed_multi_event", "trigger.event.normalized_public_action",
            "counter.producer.fixed_event_trigger", "trigger.placement.apnap")


def collect_occurrence_runtime_requirements(program, required: set[str], blockers: set[str]) -> None:
    """Collect independently validated event-result bindings and their exact diagnostics."""
    from .death_controller_opponents import death_opponents_program_dependencies
    from .controlled_creature_counter_tokens import controlled_creature_counter_token_runtime_dependencies
    from .counter_placement_capability_shapes import entrant_source_runtime_dependencies
    from .fixed_controller_effect_shapes import entry_counter_draw_runtime_dependencies
    from .saga_chapter_grants import saga_chapter_grant_runtime_dependencies

    for resolve, label in (
        (_attacking_color_bonus_dependencies, "attacking_color_bonus"),
        (_controller_library_counter_dependencies, "controller_library_counter"),
        (entrant_source_runtime_dependencies, "entrant_source_counters"),
        (entry_counter_draw_runtime_dependencies, "entry_counter_draw"),
        (occurrence_object_runtime_dependencies, "occurrence_object"),
        (saga_chapter_grant_runtime_dependencies, "saga_chapter_grant"),
        (death_opponents_program_dependencies, "death_controller_opponents"),
        (controlled_creature_counter_token_runtime_dependencies, "controlled_creature_counter_tokens"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


def _bound_occurrence_result_dependencies(program):
    from .attack_event_results import attached_block_growth_runtime_dependencies
    from .qualified_entry_effects import entry_counter_haste_runtime_dependencies, flying_entry_haste_runtime_dependencies

    from .paid_entrant_grant import runtime_dependencies as paid_entrant_dependencies

    return (paid_entrant_dependencies(program)
            or entry_counter_haste_runtime_dependencies(program)
            or flying_entry_haste_runtime_dependencies(program)
            or _controlled_combat_dealer_blink_dependencies(program)
            or attached_block_growth_runtime_dependencies(program))


_OCCURRENCE_LEADING_RESOLVERS = (
    (".entry_explore", "entry_explore_program_dependencies"),
    (".attacking_entry_copy", "runtime_dependencies"),
    (".proliferate_phase_out", "proliferate_phase_out_program_dependencies"),
    (".mill_capability_shapes", "attacker_controller_mill_program_dependencies"),
    (".unpaid_creature_entry", "runtime_dependencies"),
    (".trigger_source_information", "untapped_damage_draw_runtime_dependencies"),
    (None, "controlled_attacker_delayed_phase_out_runtime_dependencies"),
    (".attachment_actions", "created_entry_aura_attachment_runtime_dependencies"),
    (".attachment_actions", "entry_attachment_runtime_dependencies"),
    (".attachment_action_capability_shapes", "targeted_equipment_attachment_runtime_dependencies"),
    ("..event_card_return", "event_hand_return_runtime_dependencies"),
    ("..event_card_return", "event_library_move_runtime_dependencies"),
    (".creature_power_damage_capability_shapes", "occurrence_power_damage_runtime_dependencies"),
    (None, "phase_out_runtime_dependencies"),
    (".combat_removal_shapes", "combat_removal_runtime_dependencies"),
    (".damage_permanent_recipients", "damage_permanent_runtime_dependencies"),
)


def _first_occurrence_dependency(program, resolvers):
    local_globals = globals()
    for module_name, attr_name in resolvers:
        if module_name is None:
            resolver = local_globals[attr_name]
        else:
            resolver = getattr(import_module(module_name, __package__), attr_name)
        if required := resolver(program):
            return required
    return ()


def _contains_value(value, target):
    if isinstance(value, Mapping):
        return any(_contains_value(child, target) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_value(child, target) for child in value)
    return value == target


def _block_counterpart_runtime_dependencies(program):
    from .node_capability_shapes import fixed_source_characteristics_node_capabilities
    from .damage_capability_shapes import fixed_damage_node_capabilities
    from ..delayed_object_model import delayed_object_node_capabilities

    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    pairs = tuple((child.event, child.condition) for child in subscriptions.subscriptions) if subscriptions else ((program.event, program.event_condition),)

    def guarantees(condition, field, operation, value):
        if not isinstance(condition, Mapping):
            return False
        if condition.get('field') == field and condition.get('op') == operation and condition.get('value') == value:
            return True
        if isinstance(condition.get('all'), (list, tuple)):
            return any(guarantees(child, field, operation, value) for child in condition['all'])
        return False

    if (program.event not in {'creature.blocks', 'creature.becomes_blocked_by'} or program.active_zone != 'battlefield'
            or program.target_schema is not None or not pairs
            or {event for event, _condition in pairs} not in ({'creature.blocks'}, {'creature.becomes_blocked_by'}, {'creature.blocks', 'creature.becomes_blocked_by'})
            or any(not guarantees(condition, 'card', 'eq', '$source.ref') for _event, condition in pairs)
            or any(event == 'creature.blocks' and not guarantees(condition, 'blocked_attacker', 'truthy', True) for event, condition in pairs)):
        raise ValueError('Block counterpart requires the closed source-specific per-creature subscriptions')
    required = (fixed_source_characteristics_node_capabilities(effects=program.effects,
        target_schema=None, mechanic_ids=program.coverage)
        or fixed_damage_node_capabilities(effects=program.effects, target_schema=None, mechanic_ids=program.coverage)
        or delayed_object_node_capabilities(effects=program.effects, target_schema=None, mechanic_ids=program.coverage))
    if not required:
        required = block_counterpart_zone_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if not required:
        required = event_next_untap_node_capabilities(effects=program.effects, target_schema=None, mechanic_ids=program.coverage)
        if required:
            from .block_characteristics import qualified_block_runtime_dependencies
            if any(not guarantees(condition, BLOCK_CHARACTERISTIC_CONDITION, 'eq', True) for _event, condition in pairs):
                raise ValueError('Next-untap block counterparts require sealed counterpart characteristics')
            required = (*required, *qualified_block_runtime_dependencies(program))
    if not required:
        raise ValueError('Block counterpart requires one independently closed untargeted result')
    return tuple(sorted(set(required) | {'trigger.event.block_pair_counterpart', 'trigger.event.normalized_public_action'}
        | ({'trigger.subscription.fixed_multi_event'} if subscriptions else set())))


def _occurrence_controller_runtime_dependencies(program):
    if program.event == 'creature.attacks':
        from .event_player_result_shapes import attack_occurrence_controller_runtime_dependencies
        required = attack_occurrence_controller_runtime_dependencies(program)
        if not required:
            raise ValueError('Attack controller information requires a closed life instruction')
        return required
    if program.event in {'creature.blocks', 'creature.becomes_blocked_by'}:
        from .event_player_result_shapes import blocking_controller_runtime_dependencies
        required = blocking_controller_runtime_dependencies(program)
        if not required:
            raise ValueError('Blocking controller information requires one closed untargeted result')
        return required
    from ..received_damage_model import RECEIVED_DAMAGE_EVENTS
    from ..target_controller_information import OCCURRENCE_CONTROLLER_ENTRY_EVENTS
    if program.event in OCCURRENCE_CONTROLLER_ENTRY_EVENTS | RECEIVED_DAMAGE_EVENTS:
        from .event_player_result_shapes import event_player_damage_runtime_dependencies
        required = event_player_damage_runtime_dependencies(program) if len(program.effects) == 1 else ()
        if not required:
            raise ValueError('Occurrence controller information requires one closed untargeted damage result')
        return required
    if len(program.effects) == 1 and program.effects[0].get('op') in {'life', 'lose_life', 'mill', 'damage'}:
        from .tap_state_event_capability_shapes import tap_state_event_player_node_capabilities
        required = tap_state_event_player_node_capabilities(effects=program.effects, target_schema=program.target_schema,
            mechanic_ids=program.coverage)
    else:
        required = occurrence_object_node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=('cr-122-counters',))
    if program.event not in {'permanent.tap', 'permanent.untap'} or not required:
        raise ValueError('Occurrence controller result requires a closed untargeted tap-state instruction')
    return required


def occurrence_object_runtime_dependencies(program):
    if required := _first_occurrence_dependency(program, _OCCURRENCE_LEADING_RESOLVERS):
        return required
    if _contains_value(program.effects, '$event.block_counterpart'):
        return _block_counterpart_runtime_dependencies(program)
    attached = any(e.get('op') == 'destroy' and isinstance(e.get('card'), Mapping) and e['card'].get('kind') == 'source_attachment' for e in program.effects)
    if attached:
        from ..attachment_references import AttachmentReferenceSpec
        if program.target_schema is not None or len(program.effects) != 1 or set(program.effects[0]) != {'op', 'card'}:
            raise ValueError('Attached destruction requires one closed untargeted relation')
        AttachmentReferenceSpec.from_dict(program.effects[0]['card'])
        return ('permanent.destroy.effect', 'attachment.reference.current_or_lki')
    controller = any(isinstance(e.get(field), Mapping) and e[field].get('kind') == 'occurrence_controller_information'
        for e in program.effects for field in ('target', 'player'))
    if controller:
        return _occurrence_controller_runtime_dependencies(program)
    from .optional_counter_capability_shapes import (
        opponent_damage_source_counter_runtime_dependencies, recipient_damage_source_counter_runtime_dependencies,
    )

    if counters := (recipient_damage_source_counter_runtime_dependencies(program)
                    or opponent_damage_source_counter_runtime_dependencies(program)):
        return counters
    if dealer := (equipped_attack_die_runtime_dependencies(program) or _damage_dealer_result_runtime_dependencies(program)):
        return dealer
    if bound_result := _bound_occurrence_result_dependencies(program):
        return bound_result
    from .blocking_requirements import attack_block_requirement_runtime_dependencies

    if requirement := attack_block_requirement_runtime_dependencies(program):
        return requirement
    if (program.event == "creature.enter" and program.target_schema is None
            and len(program.effects) == 2
            and program.effects[0].get("op") == "linked_exile_return"
            and program.effects[0].get("phase") == "exile"
            and program.effects[0].get("cards") == "$event.permanent_object"
            and program.effects[1].get("op") == "linked_exile_return"
            and program.effects[1].get("phase") == "return"
            and program.effects[0].get("spec", {}).get("timing") == "source_departure"):
        from .linked_exile_return_shapes import linked_exile_return_node_capabilities
        from ..linked_exile_return_model import CONDITIONAL_EXILE_CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY
        required = linked_exile_return_node_capabilities(
            effects=program.effects, target_schema=None, mechanic_ids=program.coverage,
        )
        if not required:
            raise ValueError("Entrant conditional exile requires its closed linked source-departure pair")
        return (LINKED_EXILE_RETURN_CAPABILITY, CONDITIONAL_EXILE_CAPABILITY, "resolution.event_object.fixed_result")
    if not _contains_value(program.effects, '$event.permanent_object'):
        return ()
    return _attack_and_tap_occurrence_dependencies(program)


def _attack_and_tap_occurrence_dependencies(program):
    from .tap_state_capability_shapes import mana_tapped_land_untap_runtime_dependencies
    from ..triggered_mana_model import land_mana_tap_return_runtime_dependencies

    if restraint := mana_tapped_land_untap_runtime_dependencies(program):
        return restraint
    if returned := land_mana_tap_return_runtime_dependencies(program):
        return returned
    from .land_mana_tap_triggers import runtime_dependencies as land_tap_dependencies

    if qualified := land_tap_dependencies(program):
        return qualified
    if program.event in {'creature.attacks', 'creature.becomes_blocked'}:
        if program.event == 'creature.attacks':
            from .attached_attack_power_unblockable import attached_attack_power_runtime_dependencies
            if attached := attached_attack_power_runtime_dependencies(program):
                return attached
            from .referenced_damage_shapes import referenced_damage_node_capabilities,referenced_damage_runtime_dependencies
            if referenced_damage_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=('cr-120-damage',)):
                return referenced_damage_runtime_dependencies(program)
        if (program.event == 'creature.becomes_blocked'
                and (len(program.effects) != 1
                     or program.effects[0].get('op') != 'apply_source_characteristics_until_end_of_turn')):
            raise ValueError('Blocked occurrence requires one closed stat characteristic result')
        from .equipped_combat_subtype_deathtouch import (
            ATTACK_BLOCK_FIELD as EQUIPPED_SUBTYPE_DT_FIELD,
            equipped_subtype_deathtouch_node_capabilities,
        )
        if any(EQUIPPED_SUBTYPE_DT_FIELD in e for e in program.effects):
            required = equipped_subtype_deathtouch_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if not required:
                raise ValueError('Equipped subtype deathtouch requires one closed untargeted result')
            return required
        from .attack_event_results import attack_event_characteristic_capabilities
        required=attack_event_characteristic_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
        if not required:raise ValueError('Attack occurrence characteristics require one closed untargeted result')
        return required
    prohibited=len(program.effects)==1 and program.effects[0].get('regeneration_prohibited') is True
    expected={'op':'destroy','card':'$event.permanent_object',**({'regeneration_prohibited':True} if prohibited else {})}
    if (not _permanent_occurrence_subscriptions(program) or program.target_schema is not None
            or len(program.effects)!=1 or program.effects[0]!=expected):
        raise ValueError('Occurrence destruction requires one sealed untargeted permanent incarnation')
    return ('permanent.destroy.effect','resolution.event_object.fixed_result',*(('permanent.destroy.regeneration_prohibition',) if prohibited else ()))


DAMAGE_DEALER_RESULT_TEMPLATE = "fixed-typed-effect-public-damage-dealer-response-v1"
DAMAGE_DEALER_RESULT_VARIANTS = (
    "damage_creature_destroy", "damage_permanent_return", "combat_damage_creature_destroy_token", "damage_human_destroy",
)
HUMAN_DAMAGE_DEALER_CAPABILITY = "trigger.effect.human_damage_dealer_response"


def damage_dealer_result_condition(variant):
    if variant not in DAMAGE_DEALER_RESULT_VARIANTS:
        raise ValueError("Unknown damage-dealer result role")
    conditions = [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "eq", "value": "$source.controller"},
    ]
    if variant == "damage_human_destroy":
        conditions.append({"field": "source_subtypes", "op": "contains_any", "value": ["human"]})
        return {"all": conditions}
    conditions.append({"field": "source_zone", "op": "eq", "value": "battlefield"})
    if variant != "damage_permanent_return":
        conditions.append({"field": "source_types", "op": "contains_any", "value": ["creature"]})
    if variant == "combat_damage_creature_destroy_token":
        conditions.append({"field": "combat", "op": "truthy", "value": True})
    return {"all": conditions}


def damage_dealer_result_effects(variant):
    if variant not in DAMAGE_DEALER_RESULT_VARIANTS:
        raise ValueError("Unknown damage-dealer result role")
    from ..event_counter_reference import DAMAGE_DEALER_PERMANENT

    result = {"op": "bounce" if variant == "damage_permanent_return" else "destroy",
              "card": DAMAGE_DEALER_PERMANENT if variant == "damage_human_destroy" else "$event.permanent_object"}
    if variant != "combat_damage_creature_destroy_token":
        return (result,)
    return (result, {
        "op": "create_token", "controller": "$controller", "name": "Spirit Token", "quantity": 1,
        "characteristics": {"type_line": "Token Creature — Spirit", "literal_token_name_version": 1,
                            "colors": ["W", "B"], "power": "1", "toughness": "1", "keywords": ["Flying"]},
    })


def _damage_dealer_result_variant(effects):
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    from ..event_counter_reference import DAMAGE_DEALER_PERMANENT

    if not effects or effects[0].get("card") not in ("$event.permanent_object", DAMAGE_DEALER_PERMANENT):
        return None
    observed = stable_json(thaw_value(effects))
    return next((variant for variant in DAMAGE_DEALER_RESULT_VARIANTS
                 if observed == stable_json(damage_dealer_result_effects(variant))), None)


def _damage_dealer_result_dependencies(variant):
    operation = "permanent.return.owner_hand" if variant == "damage_permanent_return" else "permanent.destroy.effect"
    token = ("token.creation.fixed_definition", "combat.block.flying") if variant == "combat_damage_creature_destroy_token" else ()
    human = (HUMAN_DAMAGE_DEALER_CAPABILITY,) if variant == "damage_human_destroy" else ()
    return (operation, "resolution.event_object.fixed_result", "trigger.event.normalized_damage", *token, *human)


def _damage_dealer_result_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..event_counter_reference import DAMAGE_DEALER_PERMANENT
    from ..replacement.immutable import thaw_value
    from .effect_shape_walkers import nested_effects

    human = HUMAN_DAMAGE_DEALER_CAPABILITY in program.capability_dependencies or any(
        effect.get("card") == DAMAGE_DEALER_PERMANENT for effect in nested_effects((program.effects, program.handlers))
    )
    if not human and DAMAGE_DEALER_RESULT_TEMPLATE not in str(program.provenance.get("template_id") or "").split("+"):
        return ()
    variant = _damage_dealer_result_variant(program.effects)
    if (variant is None or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or thaw_value(program.event_condition) != damage_dealer_result_condition(variant)
            or human and (variant != "damage_human_destroy" or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage)):
        raise ValueError("Damage-dealer response requires the original untargeted damage and complete result")
    return _damage_dealer_result_dependencies(variant)


def occurrence_object_node_capabilities(*,effects,target_schema,mechanic_ids):
    if target_schema is None and "trigger-event-normalized-damage" in mechanic_ids:
        variant = _damage_dealer_result_variant(effects)
        if variant is not None:
            return _damage_dealer_result_dependencies(variant)
    if target_schema is not None or len(effects)!=1:return ()
    effect=effects[0];mechanics=set(mechanic_ids)
    expected={'op':'place_player_counters','subjects':'target','counter':'poison','amount':1,'source':'$source',
        'target':{'kind':'occurrence_controller_information','schema_version':1}}
    if effect==expected and 'cr-122-counters' in mechanics and type(effect.get('amount')) is int and type(effect['target'].get('schema_version')) is int:
        return ('resolution.event_object.fixed_result','counter.producer.fixed_player_effect','resolution.target_controller_information')
    from ..triggered_mana_model import land_mana_tap_return_effect
    if (effect == land_mana_tap_return_effect()
            and {'return-to-owner-hand', 'trigger-event-normalized-public-action'}.issubset(mechanics)):
        return ('permanent.return.owner_hand', 'resolution.event_object.fixed_result', 'trigger.event.normalized_public_action')
    return ()


def block_counterpart_zone_capabilities(*,effects,target_schema,mechanic_ids):
    if target_schema is not None:return ()
    if (len(effects)==2 and 'destroy' in mechanic_ids
            and tuple(effects)==({'op':'destroy','card':'$source.zone_object'},
                                {'op':'destroy','card':'$event.block_counterpart'})):
        return ('permanent.destroy.effect','trigger.event.block_pair_counterpart')
    if len(effects)!=1:return ()
    effect=effects[0]
    if effect=={'op':'bounce','card':'$event.block_counterpart'} and 'return-to-owner-hand'in mechanic_ids:
        return ('permanent.return.owner_hand','trigger.event.block_pair_counterpart')
    if 'destroy'not in mechanic_ids:return ()
    for prohibited in (False,True):
        expected={'op':'destroy','card':'$event.block_counterpart',**({'regeneration_prohibited':True} if prohibited else {})}
        if effect==expected:return ('permanent.destroy.effect','trigger.event.block_pair_counterpart',
            *(('permanent.destroy.regeneration_prohibition',) if prohibited else ()))
    return ()
