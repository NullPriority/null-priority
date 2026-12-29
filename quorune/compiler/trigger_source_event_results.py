from __future__ import annotations

"""Bound trigger results for source zone, combat, discard-cast, and step-blink events."""

from . import regex_working_set as re
from ..native_rules import native
from ..rules.source_references import SourceReferenceSpec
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
    from .fixed_counter_trigger_nodes import _extended_binding_effect_template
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
        transformation = fixed_self_transform_effect_template(body, card_name=card_name, triggered=True)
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
