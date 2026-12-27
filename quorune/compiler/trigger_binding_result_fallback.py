from __future__ import annotations

"""Fallback bound trigger result compiler and target-announcement lowering."""

from collections.abc import Mapping

from . import regex_working_set as re
from .fixed_entry_return_requirements import fixed_entry_return_effect_template
from .fixed_source_combat_growth import fixed_source_combat_growth_effect_template
from .scalar_effect_amounts import trigger_scalar_effect_amount_template
from .tap_state_event_bindings import tap_state_bound_result
from .target_announcement_bindings import target_announcement_bound_result, target_announcement_result
from .token_copy_templates import token_copy_recipe_template
from .trigger_control_and_counter_results import _bound_source_specific_result
from .trigger_result_binding_helpers import _is_source_combat_player, _is_upkeep, _norm_fold


def _temporary_occurrence_copy_result(binding, body):
    from ..rules.temporary_occurrence_copy import (
        TEMPORARY_OCCURRENCE_COPY_MECHANIC, temporary_occurrence_copy_condition_matches,
        temporary_occurrence_copy_effect,
    )

    if (binding.event.value != "creature.enter" or binding.active_zone != "battlefield"
            or body != binding.body or not temporary_occurrence_copy_condition_matches(binding.event_condition)
            or " ".join(body.split()).casefold() !=
            "you may have this creature become a copy of that creature until end of turn."):
        return None
    return ("temporary-occurrence-copy-v1", (temporary_occurrence_copy_effect(),), None,
            (TEMPORARY_OCCURRENCE_COPY_MECHANIC,)), False


def _source_bound_optional_trigger_result(binding, body, *, card_name):
    from ..permanent_event_state_model import COUNTERED_DAMAGE_SOURCE_VARIANT

    if binding.variant == COUNTERED_DAMAGE_SOURCE_VARIANT and body == binding.body:
        if body.casefold().rstrip(".") == "that player discards a card":
            from .affected_player_discard_templates import damage_player_discard_result

            return damage_player_discard_result(binding, body)
        from .draw_templates import fixed_draw_effect_template

        return fixed_draw_effect_template(body), False

    from .landfall_plains_return import landfall_plains_return_result
    from .optional_effect_templates import (
        optional_landfall_life_loss_counter_result, optional_shared_entrant_type_mana_trigger_result,
        optional_opposing_graveyard_life_result, optional_shared_source_type_trigger_result,
        optional_targeted_control_trigger_result,
    )

    return (_temporary_occurrence_copy_result(binding, body)
            or optional_opposing_graveyard_life_result(binding, body)
            or optional_shared_entrant_type_mana_trigger_result(binding, body)
            or optional_shared_source_type_trigger_result(binding, body)
            or optional_targeted_control_trigger_result(binding, body)
            or landfall_plains_return_result(binding, body, card_name=card_name)
            or optional_landfall_life_loss_counter_result(binding, body, card_name=card_name))


def _event_player_damage_result(binding, body, *, card_name, effect_template):
    from ..rules.event_player_targets import is_source_combat_damage_player_binding
    from .event_player_results import fixed_event_player_damage_result

    fixed = fixed_event_player_damage_result(binding, body, effect_template=effect_template, card_name=card_name)
    if fixed is not None:
        return fixed
    if (is_source_combat_damage_player_binding(binding.event.value, binding.event_condition)
            and re.fullmatch(r"It deals that much damage to each creature that player controls\.", body.strip(), re.I)):
        from ..rules.combat_player_creature_damage import combat_player_creature_damage_effect

        return (
            "damage-combat-player-creature-set-v1", (combat_player_creature_damage_effect(),),
            None, ("cr-120-damage",),
        ), False
    return None


def _source_pronoun_result(body, *, card_name):
    from .explore_templates import single_explore_effect_template

    explored = single_explore_effect_template(body, allow_source_pronoun=True)
    if explored is not None:
        return explored.compiled(), False
    from .damage_templates import source_pronoun_damage_effect_template

    damage = source_pronoun_damage_effect_template(body)
    if damage is not None:
        return damage.compiled(), False
    from .connive_templates import fixed_connive_effect_template

    connive = fixed_connive_effect_template(
        body, source_name=card_name, source_is_permanent=True, allow_source_pronoun=True,
    )
    if connive is not None:
        return connive, False
    return None


def source_attack_mill_creature_tokens(binding, body):
    """One mandatory self-attack instruction, including its entire Mill result."""
    if (binding.variant != "public_attack_this_vehicle" or binding.event.value != "creature.attacks"
            or binding.active_zone != "battlefield" or body != binding.body
            or binding.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}):
        return None
    match = re.fullmatch(
        r"mill three cards\. For each creature card milled this way, "
        r"(create a 2/2 black Necron Warrior artifact creature token\.)",
        " ".join(body.split()), re.I,
    )
    if match is None:
        return None
    from .token_templates import fixed_token_creation_effect_template
    from ..rules.milled_creature_tokens import MilledPublicCreatureTokens, PUBLIC_CREATURE_TOKEN_TEMPLATE

    token = fixed_token_creation_effect_template(match[1])
    if token is None:
        return None
    try:
        result = MilledPublicCreatureTokens(token.effect)
    except (TypeError, ValueError):
        return None
    return (PUBLIC_CREATURE_TOKEN_TEMPLATE, (result.effect(),), None, ("mill", *token.mechanics)), True


def _scoped_occurrence_effect(binding, body):
    from ..rules.combat_recipient_goad import combat_recipient_goad_template
    from ..rules.countered_death_land import countered_death_land_template
    from ..rules.current_base_power_counters import current_base_power_template
    from ..rules.relative_exile_protection import relative_exile_protection_template
    from ..rules.scoped_committed_mill import scoped_committed_mill_template

    for scoped_result in (source_attack_mill_creature_tokens, combat_recipient_goad_template,
                          countered_death_land_template, current_base_power_template,
                          relative_exile_protection_template, scoped_committed_mill_template):
        if owned := scoped_result(binding, body):
            return owned
    return None


def _is_source_pronoun_binding(binding) -> bool:
    return binding.event.value.endswith(".self") or binding.variant in {
        "source_attacks", "this_creature_blocks", "this_creature_becomes_blocked",
        "source_dealt_damage", "source_received_combat_damage",
    }


def _binding_result_prelude(
    binding, body: str, *, card_name: str, effect_template,
    _allow_payment: bool, source_counter_variants, _allow_optional: bool,
    compile_result,
):
    from .amass_templates import cast_amass_effect_template

    if cast_amass := cast_amass_effect_template(binding, body):
        return (cast_amass, True), body
    from .target_artifact_animation import reviewed_target_artifact_animation
    from .replacing_linked_exile import replacing_linked_exile_result
    from .discard_result_templates import attack_discard_shortfall_result

    if (_is_source_combat_player(binding, body) and _norm_fold(body) == (
            "each opponent discards a card. each player who discarded a card with the greatest "
            "mana value among cards discarded this way loses life equal to that mana value.")):
        from ..rules.selected_discard_draw import GREATEST_DISCARD_VERSION, selected_discard_draw_choice

        return ((("combat-greatest-discard-loss-v1",
                 (selected_discard_draw_choice(version=GREATEST_DISCARD_VERSION),),
                 None, ("combat-greatest-discard-loss",)), False)), body

    if discard_shortfall := attack_discard_shortfall_result(binding, body):
        return (discard_shortfall, False), body

    if (binding.event.value, binding.active_zone, binding.body) == ("step.begin", "battlefield", body):
        if artifact := reviewed_target_artifact_animation(body):
            return (artifact, True), body

    if replacement_exile := replacing_linked_exile_result(binding, body):
        return (replacement_exile, True), body
    source_result = _bound_source_specific_result(binding, body, card_name=card_name, effect_template=effect_template)
    if source_result is not None:
        return (source_result), body
    from .source_self_effect_templates import source_cycled_optional_result
    cycled_result = source_cycled_optional_result(binding, body) if _allow_optional and _allow_payment else None
    if cycled_result is not None:
        return (cycled_result, False), body
    if (
        _allow_optional
        and (binding.event.value, binding.variant, binding.active_zone)
        == ("creature.becomes_blocked", "this_creature_becomes_blocked", "battlefield")
    ):
        opt_dmg = re.fullmatch(
            r"you may have it deal (?P<damage>[1-9][0-9]* damage to any target\.?)",
            " ".join(body.split()),
            re.IGNORECASE,
        )
        if opt_dmg is not None:
            from .damage_templates import source_pronoun_damage_effect_template
            from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

            leaf = source_pronoun_damage_effect_template("It deals " + opt_dmg["damage"])
            if leaf is not None:
                template_id, leaf_effects, leaf_schema, leaf_mechanics = leaf.compiled()
                return ((
                    FixedOptionalEffectTemplate(
                        component_template_id=template_id,
                        _component_effects=leaf_effects,
                        _target_schema=leaf_schema,
                        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, *leaf_mechanics),
                    ).compiled(),
                    False,
                )), body
    from .counter_removal_templates import fixed_source_counter_removal_effect_template, all_named_source_counter_removal_effect_template
    source_pronoun = _is_source_pronoun_binding(binding)



    if binding.active_zone == 'battlefield' and _allow_optional and _allow_payment:
        for compile_removal in (fixed_source_counter_removal_effect_template, all_named_source_counter_removal_effect_template):
            source_removal = compile_removal(body, card_name=card_name, allow_source_pronoun=source_pronoun)
            if source_removal is not None:
                return (source_removal, False), body
    if _allow_optional:
        from .binding_optional_results import binding_aware_optional_result
        optional = _source_bound_optional_trigger_result(binding, body, card_name=card_name) or binding_aware_optional_result(
            body,
            allow_source_it_deal=(
                (binding.event.value, binding.variant) in {
                    ("damage.dealt.self", "source_combat_damage_player"),
                    ("creature.becomes_blocked", "this_creature_becomes_blocked"),
                }
            ),
            compile_child=lambda text: compile_result(binding,text,card_name=card_name,effect_template=effect_template,_allow_payment=_allow_payment,source_counter_variants=source_counter_variants,_allow_optional=False),
        )
        if optional is not None:return (optional), body
    from ..expend_model import EXPEND_CAPABILITY
    if EXPEND_CAPABILITY in binding.explicit_capabilities:
        from .source_self_effect_templates import normalized_source_result_body
        normalized=normalized_source_result_body(body)
        if normalized is not None:body=normalized
    from ..cast_event_amounts import (
        CAST_MANA_VALUE_MECHANIC, COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE,
        colorless_cast_source_growth_context, colorless_cast_source_growth_effect,
    )

    if (body == binding.body
            and colorless_cast_source_growth_context(binding.event.value, binding.active_zone, binding.event_condition)
            and " ".join(body.casefold().replace("’", "'").split()) ==
            "until end of turn, this creature gains trample and gets +x/+x, where x is that spell's mana value."):
        from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC
        from .fixed_target_effect_sequences import FIXED_SOURCE_CHARACTERISTIC_MECHANIC

        return ((COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE, (colorless_cast_source_growth_effect(),), None,
                ("cr-611-continuous-effects", FIXED_SOURCE_CHARACTERISTIC_MECHANIC, "trample",
                 SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC)), True), body
    return (None), body


def _binding_result_payment_fallback(
    binding, body: str, *, card_name: str, effect_template, source_counter_variants, compile_result,
):
    from .optional_payment_templates import (
        binding_aware_mandatory_source_counter_followup, binding_aware_optional_mana_payment_template,
    )
    def compile_payment_result(text):
        return compile_result(
            binding, text, card_name=card_name, effect_template=effect_template,
            _allow_payment=False, source_counter_variants=source_counter_variants,
        )
    from .optional_payment_templates import controller_upkeep_sacrifice_counter_impulse
    if result := controller_upkeep_sacrifice_counter_impulse(binding, body, compile_result=compile_payment_result):
        return result
    required = binding_aware_mandatory_source_counter_followup(binding, body, compile_result=compile_payment_result)
    if required is not None:
        return required
    return binding_aware_optional_mana_payment_template(
        body,
        source_is_permanent=binding.active_zone == "battlefield",
        compile_result=compile_payment_result,
    )


def _binding_result_template(
    binding, body: str, *, card_name: str, effect_template,
    _allow_payment: bool = True, source_counter_variants=(), _allow_optional: bool = True,
    compile_result,
):
    prelude, body = _binding_result_prelude(
        binding, body, card_name=card_name, effect_template=effect_template,
        _allow_payment=_allow_payment, source_counter_variants=source_counter_variants,
        _allow_optional=_allow_optional, compile_result=compile_result,
    )
    if prelude is not None:
        return prelude
    source_pronoun = _is_source_pronoun_binding(binding)
    from .fixed_stack_spell_copy import cast_event_spell_copy_template
    cast_copy=cast_event_spell_copy_template(binding,body)
    if cast_copy is not None:return cast_copy
    from .attack_event_results import qualified_attack_characteristic_result
    attack_result=qualified_attack_characteristic_result(binding,body,effect_template=effect_template,card_name=card_name)
    if attack_result is not None:return attack_result
    from .occurrence_object_results import occurrence_object_result, occurrence_power_damage_result
    occurrence=occurrence_power_damage_result(binding,body) or occurrence_object_result(binding,body,effect_template=effect_template,card_name=card_name)
    if occurrence is not None:return occurrence
    from .event_counter_results import bound_public_event_counter_result

    counters = bound_public_event_counter_result(
        binding, body, effect_template=effect_template, card_name=card_name,
        accepted_variants=source_counter_variants,
        allow_source_pronoun=source_pronoun or binding.variant == "source_attacks_or_blocks",
    )
    if counters is not None:
        return counters
    from .event_player_results import fixed_event_player_result
    player_result=fixed_event_player_result(binding,body,effect_template=effect_template,card_name=card_name)
    if player_result is not None:return player_result
    player_damage = _event_player_damage_result(binding, body, effect_template=effect_template, card_name=card_name)
    if player_damage is not None:
        return player_damage
    from .scheduled_turn_skip_templates import damage_player_turn_skip_result
    skip = damage_player_turn_skip_result(binding, body)
    if skip is not None:
        return skip
    if scoped := _scoped_occurrence_effect(binding, body):
        return scoped
    from .event_player_choice_templates import fixed_event_player_choice_result

    player_choice = fixed_event_player_choice_result(binding, body, card_name=card_name)
    if player_choice is not None:return player_choice
    from .mill_templates import event_recipient_mill_result
    mill=event_recipient_mill_result(binding,body,compile_fixed=lambda text:effect_template(text,card_name=card_name),source_name=card_name)
    if mill is not None:return mill
    from .creature_power_damage_templates import source_damage_optional_opposing_fight_result

    fight = source_damage_optional_opposing_fight_result(binding, body, card_name=card_name)
    if fight is not None:
        return fight
    if source_pronoun or binding.variant in {'source_turned_face_up', 'source_enters_or_attacks'}:
        if result := _source_pronoun_result(body, card_name=card_name):
            return result
    if _allow_payment:
        payment = _binding_result_payment_fallback(
            binding, body, card_name=card_name, effect_template=effect_template,
            source_counter_variants=source_counter_variants, compile_result=compile_result,
        )
        if payment is not None:
            return payment
    from .affected_player_discard_templates import damage_player_discard_result,defending_player_discard_result
    defending_discard=defending_player_discard_result(binding,body)
    if defending_discard is not None:return defending_discard
    discard = damage_player_discard_result(binding, body)
    if discard is not None:
        return discard
    specialized = fixed_source_combat_growth_effect_template(body, event=binding.event.value, variant=binding.variant)
    if specialized[0] is not None:return specialized,True
    from ..continuous_conditions import FixedPublicStateConditionKind
    _source_state_cond = (
        binding.event.value == "step.begin"
        and getattr(binding.public_state_condition, "kind", None)
        is FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY
    )
    if _source_state_cond or binding.event.value.endswith('.self') or binding.variant in {'source_attacks','this_creature_blocks','this_creature_becomes_blocked','source_public_tap_state_transition','source_dealt_damage','source_turned_face_up'}:
        from .source_self_effect_templates import normalized_source_result_body, pin_source_result_incarnation, _source_self_counter_payment
        payment=_source_self_counter_payment(body,card_name=card_name,compile_effect=effect_template)
        if payment is not None:return payment,True
        normalized=normalized_source_result_body(body)
        if normalized is not None:
            value=effect_template(normalized,card_name=card_name)
            if value[0] is not None:return pin_source_result_incarnation(value),True
    from .private_opponent_library_cast_templates import private_cast_or_scheduled_result
    scheduled=private_cast_or_scheduled_result(binding,body,effect_template=effect_template,card_name=card_name)
    if scheduled is not None:return scheduled
    from .event_card_return_templates import event_card_return_template
    returned = event_card_return_template(binding, body, card_name=card_name, effect_template=effect_template)
    if returned is not None:
        return returned, False
    if binding.variant == "enchanted_creature_blocks":
        from .oracle_source_text import without_parenthetical_reminder
        if without_parenthetical_reminder(body).strip().casefold() == "destroy it.":
            from ..attachment_references import AttachmentReferenceKind
            from .attached_destruction import attached_destruction_template
            attached = attached_destruction_template(
                "Destroy enchanted creature.",
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
            if attached is not None:
                return attached.compiled(), False
    sacrifice = target_announcement_bound_result(binding, body, card_name=card_name)
    if sacrifice is not None:
        return sacrifice, False
    return _bound_target_announcement_result(binding, body, card_name, effect_template)


def _condition_requires_has_x_cost(condition) -> bool:
    if not isinstance(condition, Mapping):
        return False
    if (
        condition.get("field") == "has_x_cost"
        and condition.get("op") == "truthy"
        and condition.get("value") is True
    ):
        return True
    children = condition.get("all")
    return isinstance(children, (list, tuple)) and any(
        _condition_requires_has_x_cost(child) for child in children
    )


def _bound_target_announcement_result(binding, body, card_name, effect_template):
    body = target_announcement_result(binding, body, card_name=card_name)
    if (binding.event.value == "damage.dealt.self" and binding.variant == "source_combat_damage_player"
            and body.casefold() == "sacrifice it and create that many treasure tokens."):
        # The mandatory sacrifice and token creation use the same damage occurrence.
        body = "Sacrifice this permanent. Create that many Treasure tokens."
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        and body.casefold().startswith("time travel")
    ):
        from .time_travel import time_travel_template

        if result := time_travel_template(body):
            return result, True
    event_result = tap_state_bound_result(binding, body, effect_template=effect_template, card_name=card_name)
    if event_result is not None:
        return event_result
    if (
        binding.event.value == "spell.cast"
        and _condition_requires_has_x_cost(binding.event_condition)
    ):
        from .created_token_counters import created_token_counter_effect_template
        from ..query_effect_amount_model import CAST_X_AMOUNT_KIND
        from ..scalar_effect_amount_model import (
            SCALAR_AMOUNT_MECHANIC,
            ScalarAmountOrigin,
            ScalarEffectAmountSpec,
        )

        created = created_token_counter_effect_template(
            body, source_name=card_name, cast_x_available=True, forbid_public_x=True,
        )
        if created is not None and len(created[1]) == 1:
            eff = created[1][0]
            if (
                eff.get("op") == "create_token_then_counters"
                and isinstance(eff.get("amount"), Mapping)
                and eff["amount"].get("kind") == CAST_X_AMOUNT_KIND
                and eff["amount"].get("coefficient", 1) == 1
            ):
                spec = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_X_VALUE).to_dict()
                return (
                    (
                        created[0],
                        ({**eff, "amount": spec},),
                        created[2],
                        tuple(dict.fromkeys((*created[3], SCALAR_AMOUNT_MECHANIC))),
                    ),
                    False,
                )
    scalar = trigger_scalar_effect_amount_template(
        body, source_name=card_name, binding=binding,
        compile_fixed=lambda text: effect_template(text, card_name=card_name),
    )
    if scalar is not None:
        return scalar, False
    copy_recipe = token_copy_recipe_template(body, source_name=card_name, source_is_permanent=True,
                                             event=binding.event.value, event_variant=binding.variant)
    if copy_recipe is not None:
        return copy_recipe.compiled(), False
    if binding.variant == 'fixed_entry_return_requirement':
        entry_return = fixed_entry_return_effect_template(body, card_name=card_name)
        if entry_return[0] is not None:
            return entry_return, True
    if (_is_upkeep(binding, body) and body.casefold() in {
            "sacrifice this creature unless you return a land you control to its owner's hand.",
            "sacrifice this creature unless you return an untapped island you control to its owner's hand.",
    }):
        payment = fixed_entry_return_effect_template("Sacrifice it " + body[len("sacrifice this creature "):])
        if payment[0] is not None:
            return payment, False
    return effect_template(body, card_name=card_name), False
