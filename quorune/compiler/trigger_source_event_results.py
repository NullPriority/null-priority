from __future__ import annotations

"""Bound trigger results for source zone, combat, discard-cast, and step-blink events."""

from . import regex_working_set as re
from ..native_rules import native
from ..rules.capabilities import CapabilityRegistry
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan
from .fixed_entry_return_requirements import fixed_controller_return_choice_template
from .source_combat_trigger_results import _bound_source_combat_result
from .trigger_result_binding_helpers import _is_binding, _is_source_combat_player, _norm_quote


_DISCARD_CAST_AFTER_SOURCE_COUNTERS = re.compile(
    r"Put a chorus counter on it\. Draw a card, then discard a card\. "
    r"If there are four or more chorus counters on (?P<source>.+?), "
    r"you may cast the discarded card without paying its mana cost\.",
    re.IGNORECASE,
)


def _source_combat_discard_cast_result(binding, body, card_name):
    if not _is_source_combat_player(binding, body):
        return None
    match = _DISCARD_CAST_AFTER_SOURCE_COUNTERS.fullmatch(body)
    if match is None or not SourceReferenceSpec(card_name).matches(match["source"]):
        return None
    from ..rules.discarded_card_cast import DISCARDED_CARD_CAST_MECHANIC, discarded_card_cast_effects

    return ("source-combat-damage-chorus-discard-cast-v1", discarded_card_cast_effects(),
            None, (DISCARDED_CARD_CAST_MECHANIC,))


def _equipped_life_and_optional_graveyard_return(binding, body, *, compile_effect):
    if (not _is_binding(binding, body, "damage.dealt", "equipped_creature_combat_damage_a_player")
            or body.casefold() != (
                "you gain 3 life and you may return up to one target creature card "
                "from your graveyard to your hand."
            )):
        return None

    from ..rules.fixed_homogeneous_target_set_capability_shapes import (
        OPTIONAL_GRAVEYARD_TARGET_RETURN_VERSION,
    )

    template, effects, targets, mechanics = compile_effect(
        "You gain 3 life. You may return up to one target creature card from your graveyard to your hand."
    )
    if template is None:
        return None
    life, returning = effects
    return template, (
        life, {**returning, "schema_version": OPTIONAL_GRAVEYARD_TARGET_RETURN_VERSION},
    ), targets, mechanics


def _point_combat_result(binding, body):
    from ..rules.combat_point_counters import (
        INBOUND_POINT_VARIANT, OUTBOUND_POINT_VARIANT, point_combat_effects,
    )

    if binding.variant not in {INBOUND_POINT_VARIANT, OUTBOUND_POINT_VARIANT} or body != binding.body:
        return None
    outbound = binding.variant == OUTBOUND_POINT_VARIANT
    mechanics = ("cr-122-counters", "fixed-resolution-public-condition") if outbound else ("cr-122-counters",)
    return "fixed-combat-point-result-v1", point_combat_effects(outbound=outbound), None, mechanics


def _closed_event_outcome(binding, body, *, card_name, effect_template):
    from ..rules.qualified_attacks import FIRST_SOURCE_ATTACK_VARIANT
    from ..rules.attacked_player_life import MOST_LIFE_ATTACK_VARIANT

    if binding.variant in {FIRST_SOURCE_ATTACK_VARIANT, MOST_LIFE_ATTACK_VARIANT} and body == binding.body:
        from ..extra_combat_model import (
            EXTRA_COMBAT_MECHANIC, SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE, ExtraCombatUntap, extra_combat_effect,
        )

        if binding.variant == MOST_LIFE_ATTACK_VARIANT:
            tmpl, mode = "first-most-life-attack-untap-extra-combat-v1", ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES
        elif body.casefold() == (
            "untap it and all samurai you control. after this phase, there is an additional combat phase."
        ):
            tmpl, mode = SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE, ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI
        else:
            tmpl, mode = "first-source-attack-untap-extra-combat-v1", ExtraCombatUntap.CONTROLLED_CREATURES
        return (tmpl, (extra_combat_effect(mode),), None, (EXTRA_COMBAT_MECHANIC,)), True
    from ..rules.attack_event_results import (ATTACHED_BLOCK_GROWTH_VARIANT, ATTACHED_BLOCK_GROWTH_TEMPLATE,
        attached_block_growth_effects)
    if binding.variant == ATTACHED_BLOCK_GROWTH_VARIANT:
        growth = re.fullmatch(
            r"it gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn and you gain (?P<life>[1-9][0-9]*) life[.]?",
            body.strip(), re.I,
        )
        if growth is not None:
            try:
                effects = attached_block_growth_effects(*(int(growth[key]) for key in ("power", "toughness", "life")))
            except ValueError:
                return (None, (), None, ()), False
            return (ATTACHED_BLOCK_GROWTH_TEMPLATE, effects, None,
                    ("cr-611-continuous-effects", "cr-119-life")), False
    point_result = _point_combat_result(binding, body)
    if point_result is not None:
        return point_result, False
    from .event_outcome_templates import fixed_event_outcome_template

    return fixed_event_outcome_template(binding, body, card_name=card_name, effect_template=effect_template)


def _bound_source_return_result(binding, body, *, card_name):
    """Lower the source-bound return forms before generic trigger results."""
    if binding.variant in {"source_attacks", "your end step"} and body == binding.body:
        from .graveyard_copy_cast_templates import mill_random_graveyard_copy_template
        from .reanimation_templates import relative_target_reanimation_template
        event = "attack" if binding.variant == "source_attacks" else "end_step"
        returned = mill_random_graveyard_copy_template(binding, body) or relative_target_reanimation_template(
            body, card_name=card_name, event=event,
        )
        if returned is not None:
            return returned
    if binding.variant in {"your upkeep", "your end step"} and body == binding.body:
        if (binding.variant == "your upkeep" and binding.event.value == "step.begin"
                and binding.active_zone == "battlefield" and binding.public_state_condition is not None):
            from .self_return_templates import fixed_self_return_effect_template
            from .source_self_effect_templates import pin_source_result_incarnation

            # The hand check may still pass after a blink, but the returning creature is a new object.
            self_return = fixed_self_return_effect_template(body)
            if self_return is not None and self_return.source_kind == "creature":
                return pin_source_result_incarnation(self_return.compiled())
        return_choice = fixed_controller_return_choice_template(body)
        if return_choice is not None:
            return return_choice.compiled()
    if binding.variant == "source_attacks" and body == binding.body:
        from .reanimation_entry_counter_templates import conditional_reanimation_entry_counter_template
        conditional_return = conditional_reanimation_entry_counter_template(body, card_name=card_name)
        if conditional_return is not None:
            return conditional_return
        from .graveyard_copy_cast_templates import relative_graveyard_copy_template
        from .targeted_graveyard_cast_templates import relative_graveyard_cast_template
        relative = relative_graveyard_copy_template(body, card_name=card_name, event="attack") or relative_graveyard_cast_template(
            body, card_name=card_name,
        )
        if relative is not None:
            return relative
    if body == binding.body and body.casefold().startswith(("you may return ", "return ")):
        from .bounce_power_counters_templates import bounce_power_counters_trigger_template
        selected = bounce_power_counters_trigger_template(binding, body)
        if selected is not None:
            return selected
    if body == binding.body and body.casefold().startswith('you may return '):
        from .controlled_return_templates import controlled_return_trigger_template
        selected = controlled_return_trigger_template(binding, body)
        if selected is not None:
            return selected
    if body == binding.body and body.casefold().startswith('you may exile '):
        from .exile_donate_source_templates import exile_donate_source_trigger_template
        selected = exile_donate_source_trigger_template(binding, body)
        if selected is not None:
            return selected
    if body == binding.body and body.casefold().startswith("return target "):
        from .subtype_gy_return_power_life_templates import subtype_gy_return_power_life_trigger_template
        selected = subtype_gy_return_power_life_trigger_template(binding, body)
        if selected is not None:
            return selected


def _enchanted_damage_life_result(binding, body):
    if (not _is_binding(binding, body, "damage.received", "received_enchanted_creature")
            or body.casefold() != "its controller loses that much life."):
        return None
    from ..rules.event_player_result_shapes import enchanted_damage_controller_loss, enchanted_damage_loss_condition
    from .event_player_results import EVENT_PLAYER_RESULT_MECHANIC

    if binding.event_condition != enchanted_damage_loss_condition():
        return None
    return (("enchanted-damage-controller-loss-v1", (enchanted_damage_controller_loss(),), None,
             (EVENT_PLAYER_RESULT_MECHANIC, "cr-119-life")), True)


def _bound_public_occurrence_result(binding, body, *, card_name, effect_template, allow_optional):
    from ..rules.event_player_result_shapes import (
        SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION, sacrificed_noncreature_token_poison_effect,
    )

    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("permanent.sacrificed", "opponent_sacrifices_qualified_permanent", "battlefield")
            and binding.event_condition == SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION and body == binding.body):
        EventPlayerChoiceCompiler = native.EventPlayerChoiceCompiler

        if EventPlayerChoiceCompiler.sacrifice_poison(body):
            return ("opponent-noncreature-token-sacrifice-poison-v1",
                    (sacrificed_noncreature_token_poison_effect(),), None, ("cr-122-counters",)), True
    if loss := _enchanted_damage_life_result(binding, body):
        return loss
    outcome = _combat_receiving_life_result(binding, body) or _closed_event_outcome(
        binding, body, card_name=card_name, effect_template=effect_template,
    )
    if outcome is not None: return outcome
    from .event_damage_source_templates import event_damage_source_template
    dealer = event_damage_source_template(binding, body, card_name=card_name, effect_template=effect_template, allow_optional=allow_optional)
    if dealer is not None:return dealer,False
    from .referenced_damage_templates import event_fixed_damage_template
    referenced=event_fixed_damage_template(binding,body,card_name=card_name)
    if referenced is not None:return referenced,False
    from .player_maximum_templates import player_maximum_control_result
    maximum=player_maximum_control_result(binding,body,card_name=card_name)
    if maximum is not None:return maximum,False
    from .recipient_control_templates import source_bound_recipient_control_result
    gift=source_bound_recipient_control_result(binding,body,card_name=card_name)
    if gift is not None:return gift,False
    from .event_counter_results import event_counter_threshold_result

    threshold = event_counter_threshold_result(binding, body, effect_template=effect_template, card_name=card_name)
    if threshold is not None:
        return threshold
    from .combat_prevention_source_results import bound_source_combat_prevention
    source_prevention=bound_source_combat_prevention(binding,body)
    if source_prevention is not None:return source_prevention,False
    return None


def _counter_end_step_blink_result(binding, body, *, card_name):
    from .public_trigger_conditions import is_counter_end_step_blink_binding

    if body != binding.body or not is_counter_end_step_blink_binding(binding):
        return None
    from .linked_exile_return_templates import linked_exile_return_effect_template

    result = linked_exile_return_effect_template(body, card_name=card_name, source_is_permanent=True)
    return (result, True) if result is not None else None


def _first_end_step_blink_result(binding, body):
    if (binding.event.value == "step.begin" and binding.variant == "your end step"
            and body == binding.body and _norm_quote(body) == (
                "exile target creature you control, then return it to the battlefield under its owner's control. "
                "then if it's the first end step of the turn, there is an additional end step after this step."
            )):
        from ..rules.additional_end_step import (
            ADDITIONAL_END_STEP_MECHANIC, end_step_blink_effects, end_step_blink_target_schema,
        )

        return ("first-end-step-linked-blink-v1", end_step_blink_effects(), end_step_blink_target_schema(),
                (ADDITIONAL_END_STEP_MECHANIC, "cr-115-targets")), True
    return None


def _extended_binding_effect_template(binding, body):
    from .bounty_counter_death_reward_templates import counter_bound_death_reward_trigger_template
    from .colored_hand_reveal_shrink_templates import colored_hand_reveal_shrink_trigger_template
    from .copy_single_target_all_others_templates import copy_single_target_all_others_template
    from .cycling_gy_batch_return_templates import cycling_gy_batch_return_trigger_template
    from .dynamic_punisher_sacrifice_templates import dynamic_punisher_sacrifice_trigger_template
    from .each_player_reveal_mv_loss_templates import each_player_reveal_mv_loss_trigger_template
    from .extra_turn_player_protection_templates import extra_turn_player_protection_trigger_template
    from .gy_free_spell_cast_exile_templates import gy_free_spell_cast_exile_trigger_template
    from .land_search_recipient_templates import land_search_recipient_trigger_template
    from .life_gained_pay_token_templates import life_gained_pay_token_trigger_template
    from .opponent_gy_library_reanimate_templates import opponent_gy_library_reanimate_trigger_template
    from .optional_pay_x_search_templates import optional_pay_x_search_trigger_template
    from .sac_power_loss_or_penalty_templates import sac_power_loss_or_penalty_trigger_template
    from .subtype_sacrifice_reflexive_templates import subtype_sacrifice_reflexive_trigger_template
    from .turn_died_gy_batch_return_templates import turn_died_gy_batch_return_trigger_template
    from .enchanted_death_lesser_mv_hand_templates import enchanted_death_lesser_mv_hand_result
    from .opponent_attack_treasure_trigger_templates import opponent_attack_treasure_result
    from .unplayed_opponent_land_entry_templates import unplayed_opponent_land_entry_trigger_template
    from .etb_hand_exile_until_ltb_templates import etb_hand_exile_until_ltb_trigger_template
    from .etb_opponent_sacrifice_unless_pay_templates import etb_opponent_sacrifice_unless_pay_trigger_template

    for fn in (
        each_player_reveal_mv_loss_trigger_template,
        opponent_gy_library_reanimate_trigger_template,
        life_gained_pay_token_trigger_template,
        sac_power_loss_or_penalty_trigger_template,
        optional_pay_x_search_trigger_template,
        dynamic_punisher_sacrifice_trigger_template,
        turn_died_gy_batch_return_trigger_template,
        counter_bound_death_reward_trigger_template,
        extra_turn_player_protection_trigger_template,
        cycling_gy_batch_return_trigger_template,
        land_search_recipient_trigger_template,
        colored_hand_reveal_shrink_trigger_template,
        subtype_sacrifice_reflexive_trigger_template,
        gy_free_spell_cast_exile_trigger_template,
        enchanted_death_lesser_mv_hand_result,
        opponent_attack_treasure_result,
        unplayed_opponent_land_entry_trigger_template,
        etb_opponent_sacrifice_unless_pay_trigger_template,
        etb_hand_exile_until_ltb_trigger_template,
    ):
        res = fn(binding, body)
        if res is not None:
            return res, True
    if (
        (
            getattr(getattr(binding, "event", None), "value", None),
            getattr(binding, "active_zone", None),
        )
        == ("permanent.enter.self", "battlefield")
    ):
        from ..source_entry_cast_information import (
            SOURCE_ENTRY_CAST_HAND_MECHANIC,
            SOURCE_ENTRY_CAST_MECHANIC,
            source_entry_cast_condition,
        )

        if getattr(binding, "event_condition", None) == source_entry_cast_condition(origin="hand"):
            copy_res = copy_single_target_all_others_template(body, source_is_permanent=True)
            if copy_res is not None:
                tpl_id, effects, schema, mechs = copy_res
                return (
                    tpl_id,
                    effects,
                    schema,
                    (*mechs, SOURCE_ENTRY_CAST_MECHANIC, SOURCE_ENTRY_CAST_HAND_MECHANIC),
                ), True
    return None


_EXTENDED_SELF_ENTRY_TRIGGER = re.compile(
    r"When (?P<subject>.+?) enters(?: the battlefield)?, (?P<body>.+)",
    re.IGNORECASE,
)


def _extended_self_entry_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    match = _EXTENDED_SELF_ENTRY_TRIGGER.fullmatch(material_line.strip())
    if match is None:
        return None
    subject = match.group("subject").strip()
    if subject.casefold() not in {"this creature", "this permanent", "it"} and not (
        card_name and SourceReferenceSpec(card_name).matches(subject)
    ):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.extra_turn_player_protection import TEMPLATE as EXTRA_TURN_PROT_TEMPLATE
    from ..source_entry_cast_information import (
        SOURCE_ENTRY_CAST_CAPABILITY,
        SOURCE_ENTRY_CAST_HAND_CAPABILITY,
        source_entry_cast_condition,
        source_entry_cast_runtime_coverage,
    )
    from .fixed_counter_trigger_nodes import FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC, _ZONE_CHANGE_MECHANIC
    from .gated_node import build_gated_triggered_node

    raw_body = match.group("body").strip()
    guard = re.fullmatch(r"if you cast it(?P<origin> from your hand)?, (?P<body>.+)", raw_body, re.IGNORECASE)
    if guard is not None:
        condition = source_entry_cast_condition(origin="hand" if guard.group("origin") else None)
        body = guard.group("body").strip()
    else:
        condition = None
        body = raw_body

    class _SelfEntryEvent:
        value = "permanent.enter.self"

    class _SelfEntryBinding:
        event = _SelfEntryEvent()
        active_zone = "battlefield"
        event_condition = condition

    extended = _extended_binding_effect_template(_SelfEntryBinding(), body)
    if extended is None:
        return None
    compiled, _ = extended
    template, effects, target_schema, body_mechanics = compiled
    if template is None:
        return None
    mechanics = (
        "cr-603-handling-triggered-abilities",
        FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
        _ZONE_CHANGE_MECHANIC,
        *body_mechanics,
    )
    closure = _extended_trigger_closure(effects, target_schema, mechanics, trusted_mechanics)
    if closure is None:
        return None
    _, extra_trusted = closure
    cast_caps: tuple[str, ...] = ()
    if condition is not None:
        cast_caps = (
            (SOURCE_ENTRY_CAST_CAPABILITY, SOURCE_ENTRY_CAST_HAND_CAPABILITY)
            if condition.get("origin") == "hand"
            else (SOURCE_ENTRY_CAST_CAPABILITY,)
        )
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=extra_trusted,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=cast_caps,
    )
    coverage = (
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
        *source_entry_cast_runtime_coverage(condition),
        *(body_mechanics if template == EXTRA_TURN_PROT_TEMPLATE else ()),
    )
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        event="permanent.enter.self",
        active_zone="battlefield",
        event_condition=condition,
        target_schema=target_schema,
        effects=effects,
        template_id=template,
        mechanics=mechanics,
        runtime_coverage=coverage,
        gate=gate,
        residuals=residuals,
        reason="fixed self-entry trigger lacks a trusted capability closure",
    )


def _extended_trigger_closure(effects, target_schema, mechanics, trusted_mechanics):
    from ..rules.special_node_shapes import _extended_node_capabilities
    from ..rules.bounty_counter_death_reward import MECHANIC as BOUNTY_MECH
    from ..rules.colored_hand_reveal_shrink import MECHANIC as COLORED_REVEAL_MECH
    from ..rules.copy_single_target_all_others import MECHANIC as COPY_SINGLE_MECH
    from ..rules.cycling_gy_batch_return import MECHANIC as CYCLING_BATCH_MECH
    from ..rules.dynamic_punisher_sacrifice import MECHANIC as PUNISHER_SAC_MECH
    from ..rules.each_player_reveal_mv_loss import MECHANIC as REVEAL_MV_LOSS_MECH
    from ..rules.extra_turn_player_protection import MECHANIC as EXTRA_TURN_PROT_MECH
    from ..rules.gy_free_spell_cast_exile import MECHANIC as GY_FREE_CAST_MECH
    from ..rules.land_search_recipient import MECHANIC as LAND_RECIPIENT_MECH
    from ..rules.life_gained_pay_token import MECHANIC as LIFE_GAIN_TOKEN_MECH
    from ..rules.opponent_gy_library_reanimate import MECHANIC as OPP_GY_LIB_MECH
    from ..rules.optional_pay_x_search import MECHANIC as PAY_X_SEARCH_MECH
    from ..rules.sac_power_loss_or_penalty import MECHANIC as SAC_POWER_MECH
    from ..rules.subtype_sacrifice_reflexive import MECHANIC as SUBTYPE_SAC_MECH
    from ..rules.turn_died_gy_batch_return import MECHANIC as TURN_DIED_BATCH_MECH

    from ..rules.enchanted_death_lesser_mv_hand import MECHANIC as ENCHANTED_DEATH_MECH
    from ..rules.opponent_attack_treasure_trigger import MECHANIC as OPP_ATTACK_TREASURE_MECH
    from ..rules.unplayed_opponent_land_entry import MECHANIC as UNPLAYED_OPP_LAND_MECH
    owned_mechs = {
        BOUNTY_MECH, COLORED_REVEAL_MECH, COPY_SINGLE_MECH, CYCLING_BATCH_MECH,
        PUNISHER_SAC_MECH, REVEAL_MV_LOSS_MECH, EXTRA_TURN_PROT_MECH, GY_FREE_CAST_MECH,
        LAND_RECIPIENT_MECH, LIFE_GAIN_TOKEN_MECH, OPP_GY_LIB_MECH, PAY_X_SEARCH_MECH,
        SAC_POWER_MECH, SUBTYPE_SAC_MECH, TURN_DIED_BATCH_MECH,
        ENCHANTED_DEATH_MECH, OPP_ATTACK_TREASURE_MECH, UNPLAYED_OPP_LAND_MECH,
    }
    if not owned_mechs.intersection(mechanics):
        return None
    caps = _extended_node_capabilities(effects, target_schema, mechanics, None)
    if not caps:
        return None
    return caps, frozenset(trusted_mechanics) | set(mechanics)


def _bound_source_zone_and_combat_result(binding, body, *, card_name, allow_optional):
    from .exile_templates import triggered_source_exile_template
    from .source_self_effect_templates import bound_source_fixed_damage
    from .aggregated_zone_event_bindings import AGGREGATED_ZONE_VARIANT
    from .linked_exile_return_templates import linked_exile_return_effect_template, repeated_source_return_template

    if (_is_binding(binding, body, "creature.enter")
            and binding.event_condition == {"field": "card", "op": "ne", "value": "$source.ref"}):
        if result := repeated_source_return_template(body, card_name=card_name):
            return result, True

    transform = re.fullmatch(
        r"You may exile (.+?), then return (?:him|her|it) to the battlefield transformed "
        r"under (?:his|her|its) owner's control\.",
        body.replace("’", "'"), re.I,
    )
    if (
        allow_optional and binding.variant == AGGREGATED_ZONE_VARIANT
        and binding.event.value == "creature.dies" and transform is not None
        and SourceReferenceSpec(card_name).matches(transform[1])
    ):
        result = linked_exile_return_effect_template(
            f"You may exile {transform[1]}, then return it to the battlefield transformed under its owner's control.",
            card_name=card_name, source_is_permanent=True, allow_owner_transform=True,
        )
        if result is not None:
            return result, True

    source_combat = _bound_source_combat_result(binding, body, allow_optional=allow_optional, card_name=card_name)
    if source_combat is not None:
        return source_combat, False
    if ext := _extended_binding_effect_template(binding, body):
        return ext
    source_damage = bound_source_fixed_damage(binding, body)
    if source_damage is not None:
        return source_damage, False
    if binding.variant == "your end step" and body == binding.body:
        from .token_copy_templates import chosen_entry_token_copy_trigger_template

        copy_batch = chosen_entry_token_copy_trigger_template(binding, body)
        if copy_batch is not None:
            return copy_batch.compiled(), False
    if (returned := _bound_source_return_result(binding, body, card_name=card_name)) is not None:
        return returned, False
    source_exile = triggered_source_exile_template(binding, body)
    if source_exile is not None:
        return source_exile, True
    return None


def _bound_battlefield_source_transition(binding, body, *, card_name):
    if binding.active_zone == "battlefield":
        from .self_transform_templates import fixed_self_transform_effect_template

        from ..unblocked_attacker_model import intrinsic_unblocked_condition

        source_attack = _is_binding(binding, body, "creature.attacks", "source_attacks")
        source_unblocked = (_is_binding(binding, body, "creature.unblocked", "source_attacks_unblocked")
                            and binding.event_condition == intrinsic_unblocked_condition())
        own_cast = _is_binding(binding, body, "spell.cast") and binding.spell_subject is not None
        own_ordinal_cast = (
            own_cast and binding.spell_subject.controller.value == "source_controller"
            and binding.spell_subject.caster_spell_number is not None
        )
        def compile_transform_result(result):
            if (source_attack or source_unblocked) and re.fullmatch(r"transform (?:it|him|her)[.]?", result, re.I):
                result = "Transform this permanent."
            return (
                fixed_self_transform_effect_template(result, card_name=card_name, triggered=True)
                or (None, (), None, ())
            )

        if (source_attack or source_unblocked) and body.casefold().startswith("you may pay "):
            from .optional_payment_templates import fixed_optional_mana_payment_template

            if payment := fixed_optional_mana_payment_template(body, compile_effect=compile_transform_result):
                return payment.compiled(), False

        if source_attack or own_ordinal_cast:
            optional = re.fullmatch(r"You may (?P<effect>transform .+)", body, re.I)
            if optional is not None:
                transformed = compile_transform_result(optional["effect"])
                if transformed[0] is not None:
                    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC
                    from ..rules.transform_capability_shapes import OPTIONAL_SOURCE_TRANSFORM_VERSION

                    template, effects, targets, mechanics = transformed
                    effect = {"op": "offer_optional_effect", "player": "$controller",
                              "schema_version": OPTIONAL_SOURCE_TRANSFORM_VERSION, "effects": list(effects)}
                    return (template, (effect,), targets, (*mechanics, FIXED_OPTIONAL_EFFECT_MECHANIC)), False

        transform_body = body
        if _is_source_combat_player(binding, body) and re.fullmatch(r"Transform it\.?", body, re.I):
            # The combat-damage event has the original ability source as its
            # grammatical subject. Keep that object's transform snapshot.
            transform_body = "Transform this permanent."
        transformation = fixed_self_transform_effect_template(transform_body, card_name=card_name, triggered=True)
        if transformation is not None:
            return transformation, False
        named_explore = re.fullmatch(r"(?P<source>.+?) explores\.?", body, re.IGNORECASE)
        if named_explore is not None and SourceReferenceSpec(card_name).matches(named_explore["source"]):
            from .explore_templates import single_explore_effect_template

            return single_explore_effect_template("This permanent explores.").compiled(), False
    return None


def _bound_step_blink_or_experience_result(binding, body):
    from ..controller_creature_keyword_absence import is_controller_end_step_schedule
    from ..rules.captured_counter_keyword_grant import (
        CAPTURED_COUNTER_UNTAP_MECHANICS, CAPTURED_COUNTER_UNTAP_VERSION, captured_counter_keyword_instruction,
    )

    if ((binding.event.value, binding.active_zone) == ("step.begin", "battlefield") and body == binding.body
            and is_controller_end_step_schedule(binding.event_condition)
            and native.native_captured_counter_untap_text(" ".join(body.split()))):
        return ("captured-counter-untap-v4", (captured_counter_keyword_instruction(version=CAPTURED_COUNTER_UNTAP_VERSION),),
                None, CAPTURED_COUNTER_UNTAP_MECHANICS), True
    if blink := _first_end_step_blink_result(binding, body):
        return blink
    from .experience_results import experience_graveyard_return_template, experience_scheduled_trigger_template

    if experience_result := experience_scheduled_trigger_template(binding, body):
        return experience_result, True
    if experience_return := experience_graveyard_return_template(binding, body):
        return experience_return, True
    return None


def _combat_damage_library_result(binding, body):
    from .variable_library_selection_templates import (
        combat_damage_creature_land_selection_template, private_damage_window_to_hand_template,
    )

    if combat_entry := combat_damage_creature_land_selection_template(binding, body):
        return combat_entry, True
    if private_damage_window := private_damage_window_to_hand_template(binding, body):
        return private_damage_window, False


def _combat_receiving_life_result(binding, body):
    if binding.variant != "source_received_combat_damage" or not re.fullmatch(
        r"you gain that much life and (?:the )?attacking player loses that much life[.]",
        body, re.IGNORECASE,
    ):
        return None
    from ..rules.combat_receiving_life import COMBAT_RECEIVING_LIFE_TEMPLATE, combat_receiving_life_effects

    return ((COMBAT_RECEIVING_LIFE_TEMPLATE, combat_receiving_life_effects(), None, ("cr-119-life",)), True)


def combat_damage_and_attack_closure(effects, target_schema, mechanics, trusted_mechanics):
    from ..rules.equipped_combat_damage_effects import (
        CONNIVE_X_MECHANIC as EQUIPPED_CONNIVE_X_MECH,
        GY_CAST_MECHANIC as EQUIPPED_GY_CAST_MECH,
        equipped_connive_x_node_capabilities,
        equipped_gy_cast_node_capabilities,
    )
    if EQUIPPED_CONNIVE_X_MECH in mechanics and (
        ecx_caps := equipped_connive_x_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return ecx_caps, frozenset(trusted_mechanics) | {EQUIPPED_CONNIVE_X_MECH}
    if EQUIPPED_GY_CAST_MECH in mechanics and (
        egc_caps := equipped_gy_cast_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return egc_caps, frozenset(trusted_mechanics) | {EQUIPPED_GY_CAST_MECH}
    from ..rules.combat_damage_remove_time_counters import (
        MECHANIC as CDRTC_MECH,
        combat_damage_remove_time_counters_node_capabilities,
    )
    if CDRTC_MECH in mechanics and (
        cdrtc_caps := combat_damage_remove_time_counters_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return cdrtc_caps, frozenset(trusted_mechanics) | {CDRTC_MECH, "cr-702-62-suspend"}
    from ..rules.backup_attack_triggers import (
        COPY_MODIFIED_MECHANIC as BACKUP_COPY_MOD_MECHANIC,
        LOOK_TOP_POWER_MECHANIC as BACKUP_LOOK_TOP_MECHANIC,
        REANIMATE_MECHANIC as BACKUP_REANIMATE_MECHANIC,
        attack_copy_modified_node_capabilities,
        attack_look_top_power_node_capabilities,
        attack_reanimate_nonland_node_capabilities,
    )
    if BACKUP_REANIMATE_MECHANIC in mechanics and (
        br_caps := attack_reanimate_nonland_node_capabilities(effects, target_schema, mechanics)
    ):
        return br_caps, frozenset(trusted_mechanics) | {BACKUP_REANIMATE_MECHANIC}
    if BACKUP_COPY_MOD_MECHANIC in mechanics and (
        bc_caps := attack_copy_modified_node_capabilities(effects, target_schema, mechanics)
    ):
        return bc_caps, frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                BACKUP_COPY_MOD_MECHANIC, "cr-508-1", "cr-508-4", "cr-603-7", "cr-700-9", "cr-707-2",
            }
        }
    if BACKUP_LOOK_TOP_MECHANIC in mechanics and (
        bl_caps := attack_look_top_power_node_capabilities(effects, target_schema, mechanics)
    ):
        return bl_caps, frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                BACKUP_LOOK_TOP_MECHANIC, "cr-107-numbers-and-symbols", "cr-202-3-mana-value",
                "cr-401-4-bottom-random-order", "cr-701-13-look-at-top",
            }
        }
    return None
