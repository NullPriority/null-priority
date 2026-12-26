"""Closed future actions preserve their independently established object role."""
from ..native_rules import native
from ..delayed_object_model import DELAYED_OBJECT_MECHANIC,SCHEDULE_OBJECT_ACTION
from ..rules.source_references import SourceReferenceSpec
from ..damage_recipient_model import DAMAGE_PERMANENT_VARIANT,DAMAGE_PERMANENT_OBJECT


def paid_sacrifice_return_template(ability, text, *, public_timing):
    from ..delayed_object_model import (
        PAID_RETURN_BODY, PAID_RETURN_PRICE, PAID_RETURN_TEMPLATE, paid_sacrifice_return_effect,
    )

    if (public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.cost_text != PAID_RETURN_PRICE or ability.activation_limit is not None
            or ability.sorcery_speed or ability.activation_conditions
            or " ".join(text.replace("’", "'").split()) != PAID_RETURN_BODY):
        return None
    return PAID_RETURN_TEMPLATE, (paid_sacrifice_return_effect(),), None, (DELAYED_OBJECT_MECHANIC,)


def paid_sacrifice_return_gate(*, effects, target_schema, mechanics, active_zone, cost_schema,
                               capability_registry, capability_profile):
    from ..delayed_object_model import (
        PAID_RETURN_CAPABILITY, is_paid_sacrifice_return, delayed_object_node_capabilities,
    )
    from ..rules.sacrifice_battlefield_return import paid_return_price_is_closed
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if not any(is_paid_sacrifice_return(effect) for effect in effects):
        return None
    required = delayed_object_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if not required or active_zone != "battlefield" or not paid_return_price_is_closed(cost_schema):
        return DependencyGate(blockers=(f"capability:{PAID_RETURN_CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                      capability_profile=capability_profile)


def paid_source_owner_hand_template(ability, text, *, source_name, public_timing):
    if (public_timing is not None or ability.zones != ("battlefield",)
            or ability.cost_text != "{2}{U}{U}" or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None):
        return None
    subject = native.delayed_owner_hand_subject(text.strip())
    if subject is None or not SourceReferenceSpec(source_name).matches(subject):
        return None
    from ..delayed_object_model import delayed_source_owner_hand_effect

    return "paid-delayed-source-owner-hand-v1", (delayed_source_owner_hand_effect(),), None, (DELAYED_OBJECT_MECHANIC,)


def target_death_return_activation_template(ability, text):
    from ..delayed_object_model import (
        TARGET_DEATH_RETURN_MECHANICS, target_death_return_effect, target_death_return_target_schema,
    )

    if (ability.mana_ability or ability.zones != ("battlefield",)
            or ability.sorcery_speed or ability.activation_conditions):
        return None
    battlefield = native.delayed_target_death_activation(" ".join(text.split()), ability.sacrifice_source)
    if battlefield is None:
        return None
    template = "target-creature-death-return-battlefield-v1" if battlefield else "target-counter-creature-death-return-v1"
    return (template, (target_death_return_effect(battlefield=battlefield),),
            target_death_return_target_schema(battlefield=battlefield), TARGET_DEATH_RETURN_MECHANICS)


def target_death_return_activation_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    from ..delayed_object_model import (
        TARGET_DEATH_BATTLEFIELD_CAPABILITY, TARGET_DEATH_RETURN_CAPABILITY,
        is_target_death_battlefield_return, is_target_death_return_effect,
        target_death_return_node_capabilities, target_death_return_price_is_closed,
    )
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if not any(is_target_death_return_effect(effect) for effect in effects):
        return None
    required = target_death_return_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    battlefield = is_target_death_battlefield_return(effects[0])
    if not required or active_zone != "battlefield" or not target_death_return_price_is_closed(cost_schema, battlefield=battlefield):
        capability = TARGET_DEATH_BATTLEFIELD_CAPABILITY if battlefield else TARGET_DEATH_RETURN_CAPABILITY
        return DependencyGate(blockers=(f"capability:{capability}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


DELAYED_SOURCE_CONVERT_TEMPLATE = "combat-damage-player-delayed-source-convert-v1"


def _delayed_source_convert_result(binding, body):
    if (body != binding.body or binding.public_state_condition is not None
            or native.delayed_fixed_source_action(binding.event.value, binding.variant,
                                                  " ".join(body.split()).casefold()) != "convert"):
        return None
    from ..delayed_object_model import delayed_source_convert_effect

    return (DELAYED_SOURCE_CONVERT_TEMPLATE, (delayed_source_convert_effect(),), None, (DELAYED_OBJECT_MECHANIC,)), False


def delayed_object_result(binding,body,*,card_name):
    from .small_creature_delayed_return_templates import small_creature_delayed_return_template

    if conversion := _delayed_source_convert_result(binding, body):
        return conversion
    if returned := small_creature_delayed_return_template(binding, body, card_name=card_name):
        return returned, False
    if native.delayed_fixed_source_action(binding.event.value, binding.variant, body.strip().casefold()) == "phase-out":
        from ..delayed_object_model import controlled_attacker_delayed_phase_out_effect

        return (("controlled-attacker-delayed-phase-out-v1", (controlled_attacker_delayed_phase_out_effect(),),
                 None, (DELAYED_OBJECT_MECHANIC,)), False)

    counter=_delayed_source_counter_result(binding,body,card_name=card_name)
    if counter is not None:return counter
    parsed = native.delayed_object_action_text(body)
    if parsed is None:
        return None
    action, subject, timing = parsed
    role = native.delayed_object_reference(subject, binding.variant, binding.event.value,
                                          SourceReferenceSpec(card_name).matches(subject), DAMAGE_PERMANENT_VARIANT)
    if role is None:
        return None
    reference = {"event-block-counterpart": "$event.block_counterpart", "damage-recipient": DAMAGE_PERMANENT_OBJECT,
                 "source": "$source.zone_object"}[role]
    effect = {"op": SCHEDULE_OBJECT_ACTION, "schema_version": 1, "object": reference,
              "action": action, "timing": timing}
    return ("fixed-delayed-object-action-v1", (effect,), None, (DELAYED_OBJECT_MECHANIC,)), False


def _delayed_source_counter_result(binding,body,*,card_name):
    parsed = native.delayed_counter_text(body, binding.event.value, binding.variant)
    if parsed is None:
        return None
    text, timing = parsed
    from .counter_placement_templates import fixed_counter_placement_effect_template
    from .counter_removal_templates import fixed_source_counter_removal_effect_template
    placement=fixed_counter_placement_effect_template(text,card_name=card_name)
    compiled=placement.compiled() if placement is not None else fixed_source_counter_removal_effect_template(text,card_name=card_name)
    if compiled is None:return None
    template,effects,schema,mechanics=compiled
    if schema is not None or len(effects)!=1 or effects[0].get('card')!='$source.zone_object':return None
    primitive=effects[0]
    effect={'op':SCHEDULE_OBJECT_ACTION,'schema_version':2,'object':'$source.zone_object',
        'action':primitive['op'],'counter':primitive['counter'],'amount':primitive['amount'],'source':'$source',
        'timing':timing}
    return ('fixed-delayed-source-counter-v2',(effect,),None,(DELAYED_OBJECT_MECHANIC,*mechanics)),False


def controlled_death_delayed_return_node(*, node_id, line, material_line, span, card_name,
        capability_registry, capability_profile, residuals):
    from ..delayed_object_model import (
        CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES, CONTROLLED_DEATH_DELAYED_RETURN_EVENT,
        controlled_death_delayed_return_condition, controlled_death_delayed_return_effect,
    )
    from .gated_node import build_gated_triggered_node

    from ..rules.source_death_delayed_hand_return import (
        MULTICOLOR_DEATH_HAND_DEPENDENCIES, MULTICOLOR_DEATH_HAND_TEMPLATE, multicolor_death_hand_condition,
        OTHER_DEATH_HAND_DEPENDENCIES, other_death_hand_condition,
    )
    from ..delayed_object_model import source_death_hand_return_effect

    parsed = native.delayed_death_node_text(material_line)
    if parsed is None:
        return None
    mode, subject = parsed
    if mode == "other-multicolor-hand":
        template = MULTICOLOR_DEATH_HAND_TEMPLATE
        condition = multicolor_death_hand_condition()
        effect = source_death_hand_return_effect()
        dependencies = MULTICOLOR_DEATH_HAND_DEPENDENCIES
    elif mode == "other-hand":
        template = "other-controlled-death-owner-hand-next-end-step-v1"
        condition = other_death_hand_condition()
        effect = source_death_hand_return_effect()
        dependencies = OTHER_DEATH_HAND_DEPENDENCIES
    else:
        if subject.casefold() not in {"this creature", "this permanent"} and not SourceReferenceSpec(card_name).matches(subject):
            return None
        template = "source-or-controlled-death-delayed-return-v1"
        condition = controlled_death_delayed_return_condition()
        effect = controlled_death_delayed_return_effect()
        dependencies = CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=CONTROLLED_DEATH_DELAYED_RETURN_EVENT,
        reason="Delayed death return requires the original observer, graveyard arrivals and next-end-step owners",
        template_id=template,
        effects=(effect,),
        target_schema=None,
        event_condition=condition,
        mechanics=(DELAYED_OBJECT_MECHANIC, "cr-603-handling-triggered-abilities"),
    )
