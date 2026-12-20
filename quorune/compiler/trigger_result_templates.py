from __future__ import annotations

from .counter_trigger_results import (
    accepts_counter_bearing_event_result as accepts_counter_bearing_event_result,
    accepts_counter_binding_result as accepts_counter_binding_result,
    accepts_closed_typed_counter_result as accepts_closed_typed_counter_result,
    bound_attack_reflexive_result_is_closed as bound_attack_reflexive_result_is_closed,
)
from .opponent_event_mana_templates import opponent_event_mana_result

"""Existing typed result leaves bound to one normalized trigger occurrence."""

from collections.abc import Mapping
from dataclasses import replace

from . import regex_working_set as re
from .source_combat_trigger_results import _bound_source_combat_result

from ..rules.source_references import SourceReferenceSpec
from .target_announcement_bindings import target_announcement_result, target_announcement_bound_result
from .tap_state_event_bindings import tap_state_bound_result
from .scalar_effect_amounts import trigger_scalar_effect_amount_template
from .token_copy_templates import token_copy_recipe_template
from .fixed_source_combat_growth import fixed_source_combat_growth_effect_template
from .fixed_entry_return_requirements import (
    fixed_controller_return_choice_template,
    fixed_entry_return_effect_template,
)
from .endure_templates import binding_endure_trigger_result


def _cast_coin_result(binding, body, *, card_name):
    from ..replacement.immutable import FrozenMap
    from ..rules.cast_coin_transform import MECHANIC, TEMPLATE, coin_instruction, original_cast_condition

    if ((binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or binding.event_condition is None
            or FrozenMap(binding.event_condition) != FrozenMap(original_cast_condition())):
        return None
    match = re.fullmatch(
        r"flip a coin\. If you lose the flip, (?P<dealer>.+?) deals 1 damage to you\. "
        r"If you win the flip, you may exile (?P<source>.+?)\. If you do, return (?:it|him|her) "
        r"to the battlefield transformed under (?:its|his|her) owner['’]s control\.",
        body, re.IGNORECASE,
    )
    reference = SourceReferenceSpec(card_name)
    if match is None or not all(reference.matches(match[role]) for role in ("dealer", "source")):
        return None
    return TEMPLATE, (coin_instruction(),), None, (MECHANIC,)


def _artifact_copy_upkeep_win_result(binding, body):
    from ..rules.upkeep_game_win import ARTIFACT_COPY_UPKEEP_WIN_TEMPLATE, artifact_copy_upkeep_win_instructions

    if ((binding.event.value, binding.variant, binding.active_zone) == ("step.begin", "your upkeep", "battlefield")
            and body == binding.body and " ".join(body.split()).casefold() == (
                "create a token that's a copy of enchanted artifact. then if you control eight or more "
                "artifacts with the same name as one another, you win the game."
            )):
        return (ARTIFACT_COPY_UPKEEP_WIN_TEMPLATE, artifact_copy_upkeep_win_instructions(), None,
                ("cr-111-tokens", "fixed-token-copy", "cr-707-copying-objects"))
    return None


def _controller_end_step_hand_refill_result(binding, body):
    if (binding.event.value, binding.active_zone, body.casefold()) != (
            "step.begin", "battlefield", "draw cards equal to the difference."):
        return None
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
    from ..rules.controller_step_hand_refill import PROFILES
    from ..replacement.immutable import immutable_fingerprint

    condition = binding.public_state_condition
    if (not isinstance(condition, FixedPublicStateConditionSpec)
            or condition.kind is not FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST):
        return None
    limit = condition.amount + 1
    for refill in PROFILES:
        try:
            if immutable_fingerprint(binding.event_condition) == immutable_fingerprint(refill.event_condition(limit)):
                return refill.template, (refill.effect(limit),), None, ("cr-121-drawing-a-card",)
        except ValueError:
            continue
    return None


def bound_trigger_effect_template(binding, body, *, card_name, effect_template, source_counter_variants):
    from ..rules.legend_of_yangchen import yangchen_second_spell_airbend_result
    from ..rules.liliana_heretical_healer import liliana_front_result
    if yangchen := yangchen_second_spell_airbend_result(binding, body):
        return yangchen, False
    if liliana := liliana_front_result(binding, body, card_name=card_name):
        return liliana, False
    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("step.begin", "your end step", "battlefield") and body == binding.body
            and body.casefold().removesuffix(".") == "return this creature to its owner's hand"):
        from .self_return_templates import FIXED_SELF_RETURN_MECHANIC
        result = fixed_entry_return_effect_template(body)
        if result[0] is not None:
            return ("controller-end-step-self-return-v1", result[1], None,
                    (FIXED_SELF_RETURN_MECHANIC,)), False
    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("creature.blocks", "this_creature_blocks", "battlefield") and body == binding.body
            and body.replace("’", "'").casefold().removesuffix(".") == "return it to its owner's hand"):
        from .self_return_templates import FIXED_SELF_RETURN_MECHANIC

        return ("source-blocks-self-return-v1", ({"op": "bounce", "card": "$source.zone_object"},), None,
                (FIXED_SELF_RETURN_MECHANIC,)), False
    if (binding.variant == "source_or_equipped_attack_power" and body == binding.body
            and " ".join(body.replace("’", "'").split()).casefold() ==
            "add an amount of {g} equal to its power. until end of turn, you don't lose this mana as steps and phases end."):
        from ..rules.turn_retained_resolution_mana import attacker_effect
        from .fixed_resolution_mana import FIXED_RESOLUTION_MANA_MECHANIC

        return ("original-attacker-power-mana-v1", (attacker_effect(),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)), False
    if binding.variant == "source_or_equipped_attack_power" and body == binding.body:
        pump = re.fullmatch(
            r"it gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.",
            " ".join(body.split()),
            re.IGNORECASE,
        )
        if pump is not None:
            power, toughness = int(pump["power"]), int(pump["toughness"])
            if power or toughness:
                return (
                    "source-or-equipped-attack-stats-v1",
                    ({
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "card": "$event.permanent_object",
                        "power": power,
                        "toughness": toughness,
                        "keywords": [],
                        "set_card_types": None,
                        "set_subtypes": None,
                        "set_colors": None,
                        "base_power": None,
                        "base_toughness": None,
                    },),
                    None,
                    ("cr-611-continuous-effects", "fixed-source-characteristics-until-end-of-turn",
                     "trigger-event-normalized-public-action"),
                ), False
    if (binding.event.value == "creature.becomes_blocked"
            and binding.variant == "a_creature_you_control_becomes_blocked"
            and body == binding.body):
        pump = re.fullmatch(
            r"it gets \+(?P<power>[0-9]+)/\+(?P<toughness>[0-9]+) until end of turn\.",
            " ".join(body.split()),
            re.IGNORECASE,
        )
        if pump is not None:
            power, toughness = int(pump["power"]), int(pump["toughness"])
            if power or toughness:
                return (
                    "controlled-blocked-creature-stats-v1",
                    ({
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "card": "$event.permanent_object",
                        "power": power,
                        "toughness": toughness,
                        "keywords": [],
                        "set_card_types": None,
                        "set_subtypes": None,
                        "set_colors": None,
                        "base_power": None,
                        "base_toughness": None,
                    },),
                    None,
                    ("cr-611-continuous-effects", "fixed-source-characteristics-until-end-of-turn",
                     "trigger-event-normalized-public-action"),
                ), False
    if (binding.variant == "source_combat_damage_player_or_planeswalker"
            and binding.event.value == "damage.dealt" and binding.active_zone == "battlefield"
            and body == binding.body and " ".join(body.replace("’", "'").split()).casefold() == (
                "you may discard any number of cards. if you do, draw that many cards and add that much {r}. "
                "until end of turn, you don't lose this mana as steps and phases end.")):
        from .fixed_public_action_event_bindings import fixed_source_combat_damage_recipient_condition
        from ..discard_result_model import VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC, retained_discard_effect

        if binding.event_condition == fixed_source_combat_damage_recipient_condition("planeswalker"):
            return ("retained-discard-draw-v1", (retained_discard_effect(),), None,
                    (VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC,)), False
    from .fixed_resolution_mana import retained_event_mana_result

    if (binding.active_zone == "battlefield" and body == binding.body
            and (binding.event.value == "step.begin" or (binding.event.value, binding.variant) in {
                ("creature.attacks", "source_attacks"), ("permanent.turned_face_up", "source_turned_face_up"),
                ("damage.dealt.self", "source_combat_damage_player"),
            })
            and (mana := retained_event_mana_result(body, binding.event.value, binding.event_condition))):
        return mana, False
    from ..rules.graveyard_threshold_transform import compile_result as graveyard_transform_result
    from .combat_source_power_subtype import combat_source_power_subtype_result
    from .first_main_named_copy import first_main_named_copy_result
    from .per_player_query_life import controller_attack_opponent_live_attacker_life_result
    from .scouring_swarm_branches import template as scouring_swarm_template
    from ..rules.discarded_card_exile import DISCARD_EXILE_MECHANIC, discard_batch_tapped_zombies_result
    from ..rules.nonland_discard_cast import NONLAND_DISCARD_BODY, nonland_discard_cast_effect

    if (
        binding.event.value == "card.discarded.batch"
        and binding.variant == "controller_discards_one_or_more_nonland_cards"
        and " ".join(body.casefold().split()) == NONLAND_DISCARD_BODY
    ):
        return (
            "nonland-discard-batch-exile-cast-v1",
            (nonland_discard_cast_effect(),),
            None,
            (DISCARD_EXILE_MECHANIC,),
        ), False
    if tokens := discard_batch_tapped_zombies_result(binding, body):
        return tokens, False
    if life := controller_attack_opponent_live_attacker_life_result(binding, body):
        return life, False
    if result := scouring_swarm_template(binding, body, card_name=card_name, effect_template=effect_template):
        return result, True
    if named_copy := first_main_named_copy_result(binding, body, card_name=card_name):
        return named_copy
    if transform := graveyard_transform_result(binding, body, card_name):
        return transform, True
    if combat_subtype := combat_source_power_subtype_result(binding, body, card_name=card_name):
        return combat_subtype

    from .aggregated_zone_event_bindings import artifact_arrival_damage_result
    from .attack_event_results import other_attack_draw_result
    from .crew_nodes import first_crew_copy_result

    if copied := first_crew_copy_result(binding):
        return copied, True
    if draw := other_attack_draw_result(binding):
        return draw, True

    from ..rules import cast_hand_refill

    if (binding.spell_subject is not None and binding.spell_subject.source_spell
            and binding.public_state_condition == cast_hand_refill.CONDITION
            and body.casefold() == "draw cards equal to the difference."):
        return (cast_hand_refill.TEMPLATE, (cast_hand_refill.EFFECT,), None, ("cr-121-drawing-a-card",)), True
    from .life_gained_target_reanimation import life_gained_reanimation_trigger_result

    if reanimation := life_gained_reanimation_trigger_result(binding, body):
        return reanimation, True
    if refill := _controller_end_step_hand_refill_result(binding, body):
        return refill, True
    from ..face_up_effect_model import TURN_FACE_UP_EVENT
    from ..rules.turned_face_up_pump import (
        TURNED_FACE_UP_PUMP_MECHANIC,
        TURNED_FACE_UP_PUMP_TEMPLATE,
        turned_face_up_pump_effect,
    )

    if ((binding.event.value, binding.variant, binding.active_zone)
            == (TURN_FACE_UP_EVENT, "controlled_permanent_turned_face_up", "battlefield")
            and body == binding.body):
        normalized_body = " ".join(body.replace("’", "'").split())
        pump = re.fullmatch(
            r"if it's a creature, it gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
            normalized_body, re.IGNORECASE,
        )
        if pump is not None:
            power, toughness = int(pump["power"]), int(pump["toughness"])
            if power != 0 or toughness != 0:
                return (
                    TURNED_FACE_UP_PUMP_TEMPLATE,
                    (turned_face_up_pump_effect(power, toughness),),
                    None,
                    (TURNED_FACE_UP_PUMP_MECHANIC,),
                ), False
    if (binding.active_zone == "battlefield" and body == binding.body
            and " ".join(body.replace("’", "'").split()).casefold() == (
                "you may reveal the top card of your library and put it into your hand. "
                "if you do, you lose life equal to its mana value."
            )):
        from ..rules.library_selection_capability_shapes import revealed_top_hand_life_effect
        from .fixed_library_selection_templates import FIXED_LIBRARY_SELECTION_MECHANIC
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, OPTIONAL_EFFECT_OPERATION

        return (
            "optional-revealed-top-hand-life-v1",
            ({
                "op": OPTIONAL_EFFECT_OPERATION,
                "player": "$controller",
                "effects": [revealed_top_hand_life_effect()],
            },),
            None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, FIXED_LIBRARY_SELECTION_MECHANIC),
        ), False
    if (binding.active_zone == "battlefield" and body == binding.body
            and " ".join(body.replace("’", "'").split()).casefold() ==
            "you may destroy target creature if it's tapped."):
        from ..rules.conditional_destroy import (
            CONDITIONAL_DESTROY_TEMPLATE,
            conditional_destroy_target_schema,
            optional_destroy_tapped_creature_effect,
        )

        return (
            CONDITIONAL_DESTROY_TEMPLATE,
            (optional_destroy_tapped_creature_effect(),),
            conditional_destroy_target_schema(),
            ("fixed-optional-effect-choice", "destroy", "cr-115-targets"),
        ), False
    if damage := artifact_arrival_damage_result(binding, body):
        return damage, True
    from .token_creation_reflexive_templates import optional_upkeep_treasure_reflexive_template

    if treasure := optional_upkeep_treasure_reflexive_template(binding, body):
        return treasure, True
    if result := _artifact_copy_upkeep_win_result(binding, body):
        return result, True
    if binding.event.value == "step.begin" and binding.variant == "your upkeep":
        from .life_token_sequence_templates import controller_life_loss_fixed_token_template

        if result := controller_life_loss_fixed_token_template(body):
            return result, False
        from ..rules.source_counter_token_release import MECHANIC, release_effects
        from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

        if " ".join(body.split()).replace("“", '"').replace("”", '"').casefold() == (
            'put a night counter on this artifact. then if it has eight or more night counters on it, '
            'remove all of them and create eight colorless snow artifact tokens named replicated ring '
            'with "{t}: add one mana of any color."'
        ):
            return ("source-night-counter-threshold-token-release-v1", release_effects(),
                    None, (MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-122-counters", "cr-111-tokens")), True
    return _bound_cast_and_library_result(
        binding,
        body,
        card_name=card_name,
        effect_template=effect_template,
        source_counter_variants=source_counter_variants,
    )


def _bound_cast_and_library_result(binding, body, *, card_name, effect_template, source_counter_variants):
    from .owned_graveyard_turn_play import owned_graveyard_turn_cast_door_template

    if graveyard_cast := owned_graveyard_turn_cast_door_template(binding, body):
        return graveyard_cast, True
    from .power_counted_impulse import power_counted_impulse_trigger

    if impulse := power_counted_impulse_trigger(binding, body, card_name=card_name):
        return impulse, False
    if binding.variant == "source_enters_or_deals_combat_damage_to_a_player":
        from ..rules.owner_cast_exile import owner_cast_result

        if result := owner_cast_result(body):
            return result, False

    from ..rules.cast_or_attack_source_exile import VARIANT as CAST_OR_ATTACK_EXILE_VARIANT

    if binding.variant == CAST_OR_ATTACK_EXILE_VARIANT:
        from .cast_or_attack_source_exile import cast_or_attack_source_exile_result

        if compiled := cast_or_attack_source_exile_result(body, card_name=card_name):
            return compiled, False
    if coin := _cast_coin_result(binding, body, card_name=card_name):
        return coin, True
    if binding.variant == "source_enters_or_attacks" and binding.active_zone == "battlefield" and body == binding.body:
        from .fixed_effect_clause_sequences import fixed_proliferate_sequence_template
        from .target_player_sequences import opponent_sacrifice_discard_trigger_result

        if ordered := opponent_sacrifice_discard_trigger_result(binding, body):
            return ordered, True
        if sequence := fixed_proliferate_sequence_template(body):
            return sequence, False
    from .committed_nonland_mill import committed_nonland_mill_counter_result, source_enters_attacks_rad_result
    from .trigger_event_vocabulary import FixedCounterTriggerEvent
    from ..rules.cast_name_graveyard_returns import (
        CAST_CREATURE_CONDITION, CAST_NAME_RETURN_MECHANICS, cast_name_graveyard_return_effect,
    )
    from ..replacement.immutable import FrozenMap

    if (binding.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST and binding.active_zone == "battlefield"
            and binding.spell_subject is not None
            and FrozenMap(binding.spell_subject.event_condition or {}) == CAST_CREATURE_CONDITION
            and body == binding.body and body.casefold() == (
                "each player returns all cards with the same name as that spell from their graveyard to the battlefield."
            )):
        return ("creature-cast-same-name-graveyard-return-v1", (cast_name_graveyard_return_effect(),),
                None, CAST_NAME_RETURN_MECHANICS), True

    if result := (committed_nonland_mill_counter_result(binding, body) or source_enters_attacks_rad_result(binding, body)):
        return result, True
    if binding.event is FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER and body == binding.body:
        from .per_player_target_sets import controlled_destruction_source_counter_template

        if result := controlled_destruction_source_counter_template(body):
            return result, False
    if binding.event is FixedCounterTriggerEvent.LOYALTY_ACTIVATED:
        from .token_templates import fixed_token_creation_effect_template

        token = fixed_token_creation_effect_template(body)
        if token is not None and body == binding.body and "fixed-named-token" in token.mechanics:
            return (token.template_id, (token.effect,), None, token.mechanics), True
        return (None, (), None, ()), False
    if binding.event is FixedCounterTriggerEvent.NONMANA_ACTIVATED:
        from .nonmana_activation_copy import (
            OPPOSING_NONMANA_DAMAGE_VARIANT, OPPOSING_NONMANA_DRAW_VARIANT, nonmana_activation_copy_result,
        )

        return nonmana_activation_copy_result(binding, body), binding.variant in {
            OPPOSING_NONMANA_DAMAGE_VARIANT, OPPOSING_NONMANA_DRAW_VARIANT,
        }
    if binding.event is FixedCounterTriggerEvent.NINJUTSU_ACTIVATED:
        from .fixed_public_action_event_bindings import fixed_ninjutsu_observer_effect

        return fixed_ninjutsu_observer_effect(effect_template(body, card_name=card_name)), True
    noncreature_cast = (binding.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST
                        and binding.variant == "noncreature" and body == binding.body)
    own_discard = (binding.event is FixedCounterTriggerEvent.CARD_DISCARDED
                   and binding.variant == "controller_discards_card"
                   and binding.active_zone == "battlefield" and body == binding.body)
    if noncreature_cast:
        from .fixed_public_characteristic_sets import controller_subtype_stat_untap_template

        if stats_untap := controller_subtype_stat_untap_template(body):
            return stats_untap, False
    if noncreature_cast or own_discard:
        from ..native_rules import native

        subject = native.source_counter_and_opponent_damage_subject(body)
        if subject is not None and SourceReferenceSpec(card_name).matches(subject):
            body = f"Put a +1/+1 counter on {card_name}. {card_name} deals 1 damage to each opponent."
            binding = replace(binding, body=body)
        elif noncreature_cast:
            pump_and_damage = re.fullmatch(
                r"(?P<source>.+?) gets (?P<stats>[+-][0-9]+/[+-][0-9]+) until end of turn "
                r"and deals (?P<damage>[1-9][0-9]*) damage to each opponent\.",
                body,
                re.IGNORECASE,
            )
            if pump_and_damage and SourceReferenceSpec(card_name).matches(pump_and_damage["source"]):
                body = (f"This permanent gets {pump_and_damage['stats']} until end of turn. "
                        f"{card_name} deals {pump_and_damage['damage']} damage to each opponent.")
                binding = replace(binding, body=body)

    if (binding.event is FixedCounterTriggerEvent.SOURCE_ATTACKS
            and binding.variant == "source_attacks" and body == binding.body):
        from .target_recipient_results import controlled_artifact_draw_template

        result = (paid_attack_extra_combat_template(body)
                  or controlled_artifact_draw_template(body, compile_component=lambda text: effect_template(text, card_name=card_name)))
        if result is not None:
            return result.compiled(), False

    return _bound_library_event_result(binding, body, card_name, effect_template, source_counter_variants)


def _bound_library_event_result(binding, body, card_name, effect_template, source_counter_variants):
    from .opponent_library_shuffle_templates import opponent_library_shuffle_result

    from .opponent_library_search_templates import opponent_library_search_result

    if search_result := opponent_library_search_result(binding, body):
        return search_result, False
    if shuffle_result := opponent_library_shuffle_result(binding, body):
        return shuffle_result, False
    from .cast_trigger_life_payment_templates import binding_with_cast_life_payment

    return binding_with_cast_life_payment(
        binding, body, card_name=card_name, effect_template=effect_template,
        source_counter_variants=source_counter_variants,
    )


def paid_attack_extra_combat_template(body):
    from ..extra_combat_model import EXTRA_COMBAT_MECHANIC, ExtraCombatUntap, extra_combat_effect
    from .optional_payment_templates import fixed_optional_mana_payment_template

    def compile_result(text):
        if " ".join(text.casefold().split()) != (
            "untap all attacking creatures and after this phase, there is an additional combat phase."
        ):
            return None, (), None, ()
        result = extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES)
        return "fixed-current-attacker-untap-extra-combat-v1", (result,), None, (EXTRA_COMBAT_MECHANIC,)

    return fixed_optional_mana_payment_template(body, compile_effect=compile_result)

_DISCARD_CAST_AFTER_SOURCE_COUNTERS = re.compile(
    r"Put a chorus counter on it\. Draw a card, then discard a card\. "
    r"If there are four or more chorus counters on (?P<source>.+?), "
    r"you may cast the discarded card without paying its mana cost\.",
    re.IGNORECASE,
)


def _source_combat_discard_cast_result(binding, body, card_name):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        or body != binding.body
    ):
        return None
    match = _DISCARD_CAST_AFTER_SOURCE_COUNTERS.fullmatch(body)
    if match is None or not SourceReferenceSpec(card_name).matches(match["source"]):
        return None
    from ..rules.discarded_card_cast import DISCARDED_CARD_CAST_MECHANIC, discarded_card_cast_effects

    return ("source-combat-damage-chorus-discard-cast-v1", discarded_card_cast_effects(),
            None, (DISCARDED_CARD_CAST_MECHANIC,))


def _equipped_life_and_optional_graveyard_return(binding, body, *, compile_effect):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        or body != binding.body
        or body.casefold() != (
            "you gain 3 life and you may return up to one target creature card "
            "from your graveyard to your hand."
        )
    ):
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


def _bound_payment_result(binding, body, *, card_name, effect_template, source_counter_variants, allow_optional):
    if allow_optional:
        from .attached_copy_payment import attached_copy_payment_result

        if attached_copy := attached_copy_payment_result(binding, body, card_name=card_name):
            return attached_copy
        from .draw_step_drawing_settlement import draw_step_settlement_trigger_result

        if settlement := draw_step_settlement_trigger_result(binding, body):
            return settlement, False
        from .bounded_hand_cast_templates import (
            damaged_player_hand_cast_trigger_result, equipped_damage_hand_cast_trigger_result,
            legendary_wizard_hand_cast_trigger_result, own_combat_hand_cast_trigger_result,
        )

        hand_cast = (damaged_player_hand_cast_trigger_result(binding, body)
                     or own_combat_hand_cast_trigger_result(binding, body)
                     or equipped_damage_hand_cast_trigger_result(binding, body)
                     or legendary_wizard_hand_cast_trigger_result(binding, body))
        if hand_cast is not None:
            return hand_cast
    if (binding.event.value == "creature.dies" and binding.variant == "equipped_creature_dies"
            and binding.active_zone == "battlefield" and body == binding.body
            and body.casefold() == "you may pay x life, where x is its power. if you do, draw x cards."):
        from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
        from ..fixed_effect_payment import equipped_death_life_draw_effect

        return ("equipped-death-life-draw-v1", (equipped_death_life_draw_effect(),), None,
                (FIXED_EFFECT_PAYMENT_MECHANIC,)), True
    from .shared_type_sacrifice import shared_type_sacrifice_binding_result
    from .optional_sacrifice_stat_results import optional_sacrifice_stat_binding_result
    from ..rules.shared_return_shapes import shared_return_binding

    if allow_optional and (shared_return := shared_return_binding(binding, body)):
        return shared_return
    if allow_optional and (shared := shared_type_sacrifice_binding_result(binding, body)):
        return shared
    paid_stat = optional_sacrifice_stat_binding_result(binding, body, compile_fixed=lambda text: effect_template(text, card_name=card_name)) if allow_optional else None
    if paid_stat is not None:return paid_stat
    if allow_optional:
        from ..rules.attack_sacrifice_combat_mana import compile_result as attack_sac_mana
        if (ozai_mana := attack_sac_mana(binding, body)) is not None:
            return ozai_mana
    from .life_gain_counted_results import (
        capped_life_gain_draw_payment, life_gain_counted_counter_payment, life_gain_life_draw_payment,
    )

    if allow_optional and (draw_payment := life_gain_life_draw_payment(body, binding=binding)
                           or capped_life_gain_draw_payment(body, binding=binding)):
        return draw_payment
    counted_payment = life_gain_counted_counter_payment(body, binding=binding, compile_result=lambda child: binding_effect_template(
        binding, child, card_name=card_name, effect_template=effect_template, _allow_payment=False,
        source_counter_variants=source_counter_variants, _allow_optional=allow_optional))
    if counted_payment is not None:return counted_payment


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
            return ("first-most-life-attack-untap-extra-combat-v1",
                    (extra_combat_effect(ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES),),
                    None, (EXTRA_COMBAT_MECHANIC,)), True
        if body.casefold() == (
            "untap it and all samurai you control. after this phase, there is an additional combat phase."
        ):
            return (SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE,
                    (extra_combat_effect(ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI),),
                    None, (EXTRA_COMBAT_MECHANIC,)), True
        return ("first-source-attack-untap-extra-combat-v1", (extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES),),
                None, (EXTRA_COMBAT_MECHANIC,)), True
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
    if body == binding.body and body.casefold().startswith('you may return '):
        from .controlled_return_templates import controlled_return_trigger_template
        selected = controlled_return_trigger_template(binding, body)
        if selected is not None:
            return selected


def _bound_public_occurrence_result(binding, body, *, card_name, effect_template, allow_optional):
    from ..rules.event_player_result_shapes import (
        SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION, sacrificed_noncreature_token_poison_effect,
    )

    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("permanent.sacrificed", "opponent_sacrifices_qualified_permanent", "battlefield")
            and binding.event_condition == SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION and body == binding.body):
        from _quorune_rules_native import EventPlayerChoiceCompiler

        if EventPlayerChoiceCompiler.sacrifice_poison(body):
            return ("opponent-noncreature-token-sacrifice-poison-v1",
                    (sacrificed_noncreature_token_poison_effect(),), None, ("cr-122-counters",)), True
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
            and body == binding.body and " ".join(body.casefold().replace("’", "'").split()) == (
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
    from .linked_exile_return_templates import linked_exile_return_effect_template
    from ..rules.source_references import SourceReferenceSpec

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
    from ..native_rules import native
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


def binding_effect_template(binding, body: str, *, card_name: str, effect_template, _allow_payment: bool = True, source_counter_variants=(), _allow_optional: bool = True):
    from ..rules import opponent_death_exile_counters
    from .event_counter_results import source_counter_keyword_result

    if granted := source_counter_keyword_result(binding, body, card_name=card_name, effect_template=effect_template):
        return granted

    if ((binding.event.value, binding.active_zone) == ("creature.dies", "battlefield")
            and binding.event_condition == opponent_death_exile_counters.condition() and body == binding.body):
        from _quorune_rules_native import GraveyardReturnChoiceCompiler
        from ..creature_subtypes import canonical_creature_subtype

        raw_subtype = GraveyardReturnChoiceCompiler.opponent_death_exile_counter_subtype(body)
        subtype = canonical_creature_subtype(raw_subtype) if raw_subtype is not None else None
        if subtype is not None:
            return (opponent_death_exile_counters.TEMPLATE, opponent_death_exile_counters.instructions(subtype),
                    None, ("cr-122-counters",)), True
    from ..rules.controlled_attachment_batch import controlled_attachment_set_trigger_result

    if _allow_optional and (attachment_set := controlled_attachment_set_trigger_result(binding, body)) is not None:
        return attachment_set, True
    if counter_blink := _counter_end_step_blink_result(binding, body, card_name=card_name):
        return counter_blink
    if body == binding.body and binding.variant in {"your first main phase", "your precombat main phase"}:
        from .public_quantity_mana_effects import first_main_source_counter_mana_template

        if counter_mana := first_main_source_counter_mana_template(body, source_name=card_name):
            return counter_mana, False
    from ..rules.attacked_player_life import (
        GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE,
        GROUPED_OPPONENT_ATTACK_LIFE_VARIANT, grouped_opponent_attack_life_effects,
    )

    if binding.variant == GROUPED_OPPONENT_ATTACK_LIFE_VARIANT and body == binding.body:
        from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

        return (GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE, grouped_opponent_attack_life_effects(), None,
                (FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,)), True
    from .fixed_control_templates import damaged_player_artifact_control_trigger_result

    if artifact_control := damaged_player_artifact_control_trigger_result(binding, body):
        return artifact_control
    from ..rules.transform_capability_shapes import counter_end_step_flip_template

    if flip := counter_end_step_flip_template(binding, body):
        return flip, True
    from ..replacement.immutable import FrozenMap
    from ..rules.sacrifice_battlefield_return import (
        EVENT, GRAVEYARD_MECHANIC, GRAVEYARD_VARIANT, MECHANIC, condition, graveyard_option, instruction,
    )

    if binding.variant == GRAVEYARD_VARIANT:
        return ("optional-opponent-committed-graveyard-return-v1", (graveyard_option(),), None, (GRAVEYARD_MECHANIC,)), True

    if (binding.event.value == EVENT and FrozenMap(binding.event_condition or {}) == FrozenMap(condition())
            and body.casefold() == "put that card onto the battlefield under your control."):
        return ("committed-opponent-sacrifice-return-v1", (instruction(),), None, (MECHANIC,)), False

    from .combat_keyword_share_templates import combat_keyword_share_template

    if share := combat_keyword_share_template(binding, body):
        return share, True
    from .magecraft_rummage_ordinal_templates import magecraft_rummage_ordinal_template

    if ordinal := magecraft_rummage_ordinal_template(binding,body,card_name=card_name):
        return ordinal, False
    if step_result := _bound_step_blink_or_experience_result(binding, body):
        return step_result
    if _allow_optional:
        equipped_return = _equipped_life_and_optional_graveyard_return(
            binding, body, compile_effect=lambda text: effect_template(text, card_name=card_name),
        )
        if equipped_return is not None:
            return equipped_return, False
    from .shared_type_library_templates import shared_type_library_result_template
    shared = shared_type_library_result_template(binding, body,
        compile_result=lambda clause: effect_template(clause, card_name=card_name))
    if shared is not None:
        return shared, False
    window = _combat_damage_library_result(binding, body)
    if window is not None:
        return window
    if _allow_payment:
        paid = _bound_payment_result(
            binding, body, card_name=card_name, effect_template=effect_template,
            source_counter_variants=source_counter_variants, allow_optional=_allow_optional,
        )
        if paid is not None:
            return paid
    public_result = _bound_public_occurrence_result(
        binding, body, card_name=card_name, effect_template=effect_template, allow_optional=_allow_optional,
    )
    if public_result is not None:
        return public_result
    from .discard_result_templates import event_player_discard_result_template

    if discard_result := event_player_discard_result_template(binding, body):
        return discard_result, False
    discard_cast = _source_combat_discard_cast_result(binding, body, card_name) if _allow_optional else None
    if discard_cast is not None:
        return discard_cast, False
    source_result = _bound_source_zone_and_combat_result(
        binding, body, card_name=card_name, allow_optional=_allow_optional,
    )
    if source_result is not None:
        return source_result
    from .discover_templates import (cast_event_fixed_top_exile, damage_player_qualified_exile_cast,
                                     elected_nonland_exile_trigger_result)
    exile_cast = (damage_player_qualified_exile_cast(binding, body) or cast_event_fixed_top_exile(binding, body)
                  or elected_nonland_exile_trigger_result(binding, body))
    if exile_cast is not None:
        return exile_cast, False
    if _allow_payment and _allow_optional and body == binding.body:
        from .occurrence_object_results import entry_aura_attachment_result, entry_equipment_attachment_result, entry_permanent_result
        from .qualified_entry_effects import qualified_entry_result
        from .fixed_resolution_characteristics import entry_group_characteristics

        entry = (
            entry_group_characteristics(binding, body) or
            qualified_entry_result(binding, body, card_name=card_name) or entry_permanent_result(binding, body)
            or entry_aura_attachment_result(binding, body)
            or entry_equipment_attachment_result(binding, body, card_name=card_name, effect_template=effect_template)
        )
        if entry is not None:
            return entry
    source_transition = _bound_battlefield_source_transition(binding, body, card_name=card_name)
    if source_transition is not None:
        return source_transition
    if _allow_payment:
        from .source_sacrifice_payments import normalized_source_sacrifice_payment_text
        body=normalized_source_sacrifice_payment_text(binding,body,card_name=card_name)
    endure = binding_endure_trigger_result(binding, body, source_name=card_name, effect_template=effect_template)
    if endure is not None:
        return endure, False
    from ..source_sacrifice_model import (
        SOURCE_SACRIFICE_MECHANIC, SOURCE_UNATTACHMENT_VARIANT, former_attachment_sacrifice_effect,
    )
    if binding.variant == SOURCE_UNATTACHMENT_VARIANT and body.strip().casefold() == "sacrifice that permanent.":
        return ("fixed-former-attachment-sacrifice-v1", (former_attachment_sacrifice_effect(),),
            None, (SOURCE_SACRIFICE_MECHANIC,)), False
    from .event_player_modifiers import event_player_modifier_result
    modifier=event_player_modifier_result(binding,body)
    if modifier is not None:return modifier
    from .per_player_query_life import (
        each_end_step_opponent_turn_life_loss_result, source_attack_opponent_subtype_absence_life_result,
    )
    loss = (each_end_step_opponent_turn_life_loss_result(binding, body)
            or source_attack_opponent_subtype_absence_life_result(binding, body))
    if loss is not None:
        return loss, False
    from .event_player_target_results import event_player_target_result
    defending_target=event_player_target_result(binding,body,card_name=card_name,compile_result=lambda text: binding_effect_template(
        binding,text,card_name=card_name,effect_template=effect_template,_allow_payment=_allow_payment,
        source_counter_variants=source_counter_variants,_allow_optional=_allow_optional))
    if defending_target is not None:return defending_target
    if _allow_optional:
        from .combat_removal_templates import optional_blocked_combat_removal_template
        combat_removal = optional_blocked_combat_removal_template(binding, body)
        if combat_removal is not None:
            return combat_removal, True
    compiled, current = _binding_result_template(binding,body,card_name=card_name,effect_template=effect_template,
        _allow_payment=_allow_payment,source_counter_variants=source_counter_variants,_allow_optional=_allow_optional)
    if binding.event.value == "spell.cast" and compiled[1] == ({"op": "bounce", "card": "$source"},):
        from .source_self_effect_templates import pin_source_result_incarnation

        compiled = pin_source_result_incarnation(compiled)
    return _binding_reflexive_payment_fallback(binding, _allow_payment, body, card_name, compiled, current, effect_template, source_counter_variants)


def _binding_reflexive_payment_fallback(binding, _allow_payment, body, card_name, compiled, current, effect_template, source_counter_variants):
    result = compiled, current
    if result[0][0] is not None or not _allow_payment:
        return result
    from .reflexive_payment_templates import binding_aware_reflexive_payment_template, bound_energy_attack_angel_result

    from .entry_opponents_destroy_reflexive import entry_opponents_destroy_result

    if entry := entry_opponents_destroy_result(binding, body):
        return entry
    if angel := bound_energy_attack_angel_result(binding, body):
        return angel, True
    return binding_aware_reflexive_payment_template(
        body, allow_attack_discard=binding.variant == 'controller_attack_batch',
        compile_result=lambda child: binding_effect_template(
            binding, child, card_name=card_name, effect_template=effect_template,
            source_counter_variants=source_counter_variants, _allow_payment=False,
        ),
    ) or result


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


def _equipped_color_upkeep_counter(binding, body, *, compile_effect):
    if (
        (binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "your upkeep", "battlefield")
        or body != binding.body
    ):
        return None
    match = re.fullmatch(
        r"Put a \+1/\+1 counter on equipped creature if it['’]s (?P<color>white|blue|black|red|green)\.",
        body, re.I,
    )
    if match is None:
        return None

    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec

    template, effects, schema, mechanics = compile_effect("Put a +1/+1 counter on equipped creature.")
    if template is None or len(effects) != 1 or schema is not None:
        return None
    effect = effects[0]
    colors = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
    reference = AttachmentReferenceSpec(
        AttachmentReferenceKind.EQUIPPED, "creature", schema_version=3,
        required_color=colors[match["color"].casefold()],
    )
    return (template, ({**effect, "card": reference.to_dict()},), schema, mechanics), False


def _upkeep_opponent_threshold_search_result(binding, body):
    from ..continuous_conditions import FixedPublicStateFact
    from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, fixed_source_sacrifice_effect
    from .public_trigger_conditions import opponent_threshold_search_body

    if ((binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "your upkeep", "battlefield")
            or getattr(binding.public_state_condition, "fact", None) is not FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM
            or body != binding.body):
        return None
    search = opponent_threshold_search_body(body)
    if search is None:
        return None
    _, children, target_schema, mechanics = search
    return ("upkeep-source-sacrifice-and-creature-search-v1", (fixed_source_sacrifice_effect(), *children),
            target_schema, (SOURCE_SACRIFICE_MECHANIC, *mechanics))


def attack_food_stats_trigger_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.attack_food_bonus import (
        ATTACK_FOOD_SOURCE_CONDITION, ATTACK_FOOD_STATS_MECHANICS, attack_food_stats_effect,
    )
    from .fixed_public_event_trigger_bindings import attack_food_stats_body_matches

    if (
        (binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "source_attacks", "battlefield")
        or FrozenMap(binding.event_condition or {}) != FrozenMap(ATTACK_FOOD_SOURCE_CONDITION)
        or body != binding.body or not attack_food_stats_body_matches(body)
    ):
        return None
    return ("attacking-creature-stats-and-food-entry-v1", (attack_food_stats_effect(),),
            None, ATTACK_FOOD_STATS_MECHANICS)


def defending_player_top_exile_result(binding, body):
    from ..defending_player_library_exile import defending_player_exile_effect
    from ..replacement.immutable import FrozenMap
    from ..rules.defending_player_top_exile import DEFENDING_PLAYER_TOP_ATTACK_CONDITION
    from .impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID

    if ((binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "source_attacks", "battlefield")
            or body != binding.body
            or FrozenMap(binding.event_condition or {}) != DEFENDING_PLAYER_TOP_ATTACK_CONDITION
            or " ".join(body.split()).casefold() != "defending player exiles the top twenty cards of their library."):
        return None
    return ("defending-player-twenty-top-exile-v1", (defending_player_exile_effect(),),
            None, (IMPULSE_ACCESS_MECHANIC_ID,))


def monarch_counter_distribution_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
    from ..rules.monarch_counter_distribution import (
        MONARCH_COUNTER_DISTRIBUTION_MECHANICS, monarch_counter_distribution_effects,
        monarch_counter_distribution_target_schema,
    )

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != FrozenMap(CONTROLLER_UPKEEP)):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != ("distribute two +1/+1 counters among up to two target creatures. then if you're the monarch, "
                    "double the number of +1/+1 counters on each creature you control."):
        return None
    return ("monarch-counter-distribution-doubling-v1", monarch_counter_distribution_effects(),
            monarch_counter_distribution_target_schema(), MONARCH_COUNTER_DISTRIBUTION_MECHANICS)


def monarch_knight_entry_damage_result(binding, body, *, card_name):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_knight_entry_damage import (
        MONARCH_KNIGHT_ENTRY_DAMAGE_MECHANICS, guard_monarch_knight_damage, knight_damage_instruction,
    )
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from .damage_templates import fixed_damage_effect_template
    from .declared_effect_amounts import declared_effect_amount_template
    from .token_templates import fixed_token_creation_effect_template

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    token_text = "Create a 3/1 red Knight creature token."
    damage_text = "This enchantment deals X damage to each opponent, where X is the number of creatures you control."
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != f"{token_text} Then if you're the monarch, {damage_text}".casefold():
        return None

    def fixed_opponent_damage(text):
        fixed = fixed_damage_effect_template(text, card_name=card_name)
        if fixed is None:
            return None, (), None, ()
        template, effects, target_schema, mechanics = fixed.compiled()
        if (len(effects) != 1 or target_schema is not None or effects[0] !=
                {"op": "damage_each_opponent", "source": "$source", "amount": effects[0].get("amount")}):
            return None, (), None, ()
        return template, (knight_damage_instruction(effects[0]["amount"]),), None, mechanics

    token = fixed_token_creation_effect_template(token_text)
    damage = declared_effect_amount_template(damage_text, source_name=card_name, compile_fixed=fixed_opponent_damage)
    if token is None or damage is None:
        return None
    return ("monarch-knight-entry-damage-v1", (*token.compiled()[1], guard_monarch_knight_damage(damage[1][0])),
            None, MONARCH_KNIGHT_ENTRY_DAMAGE_MECHANICS)


def monarch_selected_player_mill_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from ..rules.monarch_selected_player_mill import (
        monarch_selected_player_mill_effect, monarch_selected_player_mill_schema,
    )

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != ("any number of target players each mill two cards. "
                    "if you're the monarch, each of those players mills ten cards instead."):
        return None
    return ("monarch-selected-player-mill-v1", (monarch_selected_player_mill_effect(),),
            monarch_selected_player_mill_schema(), ("fixed-resolution-public-condition",))


def monarch_movement_replacement_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_movement_replacements import (
        MONARCH_MOVEMENT_TEMPLATE, MONARCH_MOVEMENT_UPKEEP, monarch_movement_effect, monarch_movement_target_schema,
    )

    if (binding.event.value != "step.begin" or binding.active_zone != "battlefield" or body != binding.body
            or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    variants = {
        ("you may put a land card from your hand onto the battlefield. if you're the monarch, "
         "instead you may put a creature or land card from your hand onto the battlefield."): "hand_entry",
        ("return target permanent card with mana value 3 or less from your graveyard to your hand. "
         "if you're the monarch, return that permanent card to the battlefield instead."): "graveyard_destination",
    }
    mode = variants.get(material)
    if mode is None:
        return None
    effect = monarch_movement_effect(mode)
    mechanics = ("fixed-resolution-public-condition",
                 *effect["mechanic_ids"], *effect["otherwise_mechanic_ids"])
    return MONARCH_MOVEMENT_TEMPLATE, (effect,), monarch_movement_target_schema(mode), tuple(dict.fromkeys(mechanics))


def _entrant_power_branch_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.entrant_power_branch import (
        CONTROLLED_CREATURE_ENTRY, ENTRANT_GREATEST_POWER_DRAW_TEMPLATE, OTHER_CREATURE_ENTRY,
        ENTRANT_STAT_GAP_LIFE_TEMPLATE, entrant_greatest_power_draw_effect, entrant_power_branch_effect,
        entrant_stat_gap_life_effect, entrant_stat_gap_life_target,
    )

    if binding.active_zone != "battlefield" or binding.event.value != "creature.enter" or body != binding.body:
        return None
    condition = FrozenMap(binding.event_condition or {})
    if (condition == FrozenMap(OTHER_CREATURE_ENTRY)
            and " ".join(body.split()).casefold().replace("’", "'")
            == "its controller may draw a card if its power is greater than each other creature's power."):
        return (ENTRANT_GREATEST_POWER_DRAW_TEMPLATE, (entrant_greatest_power_draw_effect(),), None,
                ("fixed-resolution-public-condition",))
    if condition != FrozenMap(CONTROLLED_CREATURE_ENTRY):
        return None
    if " ".join(body.split()).casefold().replace("’", "'") == (
        "target opponent loses life equal to the difference between that creature's power and its toughness."
    ):
        return (ENTRANT_STAT_GAP_LIFE_TEMPLATE, (entrant_stat_gap_life_effect(),), entrant_stat_gap_life_target(),
                ("fixed-resolution-public-condition", "cr-115-targets", "cr-119-life"))
    pattern = (
        r"Draw a card if its power is (?P<minimum>[1-9]) or greater\. "
        r"Otherwise, put (?P<counters>one \+1/\+1 counter|two \+1/\+1 counters|three \+1/\+1 counters) on it\."
    )
    match = re.fullmatch(pattern, " ".join(body.split()), re.I)
    if not match:
        return None
    count = {"one": 1, "two": 2, "three": 3}[match["counters"].split()[0].casefold()]
    effect = entrant_power_branch_effect(int(match["minimum"]), count)
    return ("entrant-power-draw-or-counters-v1", (effect,), None, ("fixed-resolution-public-condition", "cr-122-counters"))


def opponent_source_power_mana_result(binding, body, *, card_name):
    from ..replacement.immutable import FrozenMap
    from ..rules.opponent_event_mana_payment import (
        opponent_source_power_mana_effect, opponent_source_power_payment_condition,
    )
    from ..rules.source_references import SourceReferenceSpec
    from .draw_templates import fixed_draw_effect_template
    from .optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC
    from .oracle_source_text import without_parenthetical_reminder

    if (binding.active_zone != "battlefield" or binding.event.value != "spell.cast"
            or body != binding.body
            or FrozenMap(binding.event_condition) != FrozenMap(opponent_source_power_payment_condition())):
        return None
    named = "|" + SourceReferenceSpec(card_name).regex_pattern if card_name else ""
    pattern = (
        r"Draw a card unless that player pays \{X\}, where X is "
        rf"(?:this creature{named})['’]s power\."
    )
    if re.fullmatch(pattern, " ".join(without_parenthetical_reminder(body).split()), re.I) is None:
        return None
    _, _, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
    return (
        "opponent-source-power-mana-payment-v1", (opponent_source_power_mana_effect(),), None,
        (FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC, *draw_mechanics),
    )


def _mana_value_revealed_cast_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.revealed_library_cast import HAND_CAST_CONDITION, mana_value_cast_instruction

    if ((binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(binding.event_condition or {}) != HAND_CAST_CONDITION or body != binding.body
            or " ".join(body.split()).casefold().replace("’", "'") != (
                "reveal the top x cards of your library, where x is that spell's mana value. "
                "you may cast a spell with mana value x or less from among cards revealed this way "
                "without paying its mana cost. put the rest on the bottom of your library in a random order."
            )):
        return None
    return "hand-cast-mana-value-reveal-cast-v1", (mana_value_cast_instruction(),), None, ()


def _attacking_power_library_look_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.revealed_library_cast import (
        ATTACK_POWER_LOOK_CONDITION, ATTACK_POWER_LOOK_EVENT, ATTACK_POWER_LOOK_VARIANT,
        attacking_power_look_instruction,
    )

    if ((binding.event.value, binding.variant, binding.active_zone) !=
            (ATTACK_POWER_LOOK_EVENT, ATTACK_POWER_LOOK_VARIANT, "battlefield")
            or FrozenMap(binding.event_condition or {}) != ATTACK_POWER_LOOK_CONDITION or body != binding.body
            or " ".join(body.casefold().split()) != (
                "look at the top six cards of your library. you may cast a spell from among them with mana value "
                "less than or equal to the greatest power among attacking creatures you control without paying its "
                "mana cost. put the rest on the bottom of your library in a random order."
            )):
        return None
    return "attack-power-private-library-cast-v1", (attacking_power_look_instruction(),), None, ()


def _bound_combat_damage_result(binding, body):
    from ..rules.event_damage_sources import (
        ATTACHED_COMBAT_DAMAGE_RESULT, COMMANDER_COMBAT_DAMAGE_RESULT, SELF_COMBAT_DAMAGE_RESULT,
        attached_combat_damage_effect, commander_combat_damage_effect, self_combat_damage_effect,
    )

    if body == binding.body:
        if binding.variant == SELF_COMBAT_DAMAGE_RESULT:
            return (
                (SELF_COMBAT_DAMAGE_RESULT, (self_combat_damage_effect(),), None, ("cr-120-damage",)),
                True,
            )
        if binding.variant == COMMANDER_COMBAT_DAMAGE_RESULT:
            return (
                (COMMANDER_COMBAT_DAMAGE_RESULT, (commander_combat_damage_effect(),), None, ("cr-120-damage",)),
                True,
            )
        if binding.variant == ATTACHED_COMBAT_DAMAGE_RESULT:
            return (
                (ATTACHED_COMBAT_DAMAGE_RESULT, (attached_combat_damage_effect(),), None, ("cr-120-damage",)),
                True,
            )
    return None


def _end_step_counter_reward_result(binding, body):
    from ..native_rules import native
    from ..rules.event_optional_draw_shapes import controller_end_step_condition

    if (binding.variant == "your end step" and binding.event_condition == controller_end_step_condition()
            and native.is_end_step_counter_reward(" ".join(body.split()))):
        effects = native.end_step_counter_reward_effects()
        mechanics = ("fixed-resolution-public-condition", *effects[1]["prefix_mechanic_ids"],
                     *effects[1]["mechanic_ids"], *effects[1]["otherwise_mechanic_ids"], "cr-701-transform")
        return "ordered-end-step-counter-transform-v1", effects, None, mechanics


def _bound_source_specific_result(binding, body, *, card_name, effect_template):
    from .opponents_attacked import attack_amount_result
    if result := attack_amount_result(binding, body, card_name=card_name, effect_template=effect_template):
        return result, False
    if (binding.event.value, binding.variant, binding.active_zone) == ("land.enter", "controlled_land", "battlefield"):
        from ..native_rules import native

        if native.ScopedCommittedMill.is_optional_two_rad_text(" ".join(body.split())):
            from .counter_placement_templates import FixedPlayerCounterPlacementTemplate, PlayerCounterPlacementSubject

            rad = FixedPlayerCounterPlacementTemplate(2, "rad", PlayerCounterPlacementSubject.CONTROLLER)
            return rad.compiled(), True
    from ..rules.opponent_blight import OPPONENT_BLIGHT_ENTRY_VARIANT, OPPONENT_BLIGHT_MECHANIC, opponent_blight_effect

    if binding.variant == OPPONENT_BLIGHT_ENTRY_VARIANT and re.fullmatch(r"each opponent blights 1[.]?", body, re.I):
        return ("fixed-opponents-blight-v1", (opponent_blight_effect(),), None, (OPPONENT_BLIGHT_MECHANIC,)), False
    from ..rules.rottenmouth_viper import blight_punisher_template

    if binding.template_id == "fixed-counter-public-multi-event-trigger-v1":
        if blight_punisher := blight_punisher_template(body):
            return blight_punisher, True
    from .captured_counter_keyword_mode import captured_legendary_cast_counter_result

    if cohort := captured_legendary_cast_counter_result(binding, body):
        return cohort
    if binding.variant == "one_or_more_qualified_attack":
        from .attacking_token_results import source_counter_attacking_tokens_template

        if result := source_counter_attacking_tokens_template(body, card_name=card_name):
            return result, False
    if binding.variant == "source_attacks":
        from .attacking_token_results import experience_attacking_tokens_template
        from ..rules.graveyard_attack_tokens import result_for
        if result := result_for(body):
            return result, False

        if result := experience_attacking_tokens_template(body):
            return result, True
    if revealed_cast := (_mana_value_revealed_cast_result(binding, body)
                         or _attacking_power_library_look_result(binding, body)):
        return revealed_cast, False
    return _bound_control_and_counter_result(binding, body, card_name=card_name, effect_template=effect_template)


def _bound_control_and_counter_result(binding, body, *, card_name, effect_template):
    from .counter_movement_templates import fixed_counter_movement_trigger_result
    from .opponent_top_exile_templates import opponent_top_exile_trigger_result
    from .fixed_control_templates import attached_temporary_control_trigger_result
    from .resolution_condition_templates import first_ability_counter_trigger_result, second_ability_trigger_result
    from .opponent_library_exile_templates import (
        controlled_opponent_library_exile_play_result,
        each_opponent_library_top_exile_result,
    )
    from .opposing_owner_entry_life import opposing_owner_entry_result

    from .temporary_player_rule_templates import turn_creature_target_prohibition_trigger_template
    if prohibition := turn_creature_target_prohibition_trigger_template(binding, body):
        return prohibition, False

    from .creature_power_damage_templates import source_tap_optional_power_damage_template

    if tap_damage := source_tap_optional_power_damage_template(binding, body):
        return tap_damage, True
    from .land_entry_library_exile import land_entry_top_exile_result
    if land_top := land_entry_top_exile_result(binding, body):
        return land_top, False
    from .source_attack_ordered_results import source_attack_declaration_results
    from .upkeep_other_subtype import upkeep_other_subtype_result

    if upkeep_result := upkeep_other_subtype_result(binding, body):
        return upkeep_result, True

    if attack_result := source_attack_declaration_results(binding, body, card_name=card_name):
        return attack_result

    from ..rules.milled_permanent_recovery import food_paid_mill_result

    if paid_mill := food_paid_mill_result(binding, body):
        return paid_mill, False
    from ..rules.other_attacker_power import compile_attack

    if bonus := compile_attack(binding, body):
        return bonus, True
    if attack_food := attack_food_stats_trigger_result(binding, body):
        return attack_food, True
    from ..rules.defender_land_reveal import attack_template

    if defending_land := attack_template(binding, body):
        return defending_land, True
    if defending_top := defending_player_top_exile_result(binding, body):
        return defending_top, True
    from .graveyard_return_choice_templates import defending_nonland_return_template
    if defending_return := defending_nonland_return_template(binding, body):
        return defending_return, False
    if each_opponent_exile := each_opponent_library_top_exile_result(binding, body):
        return each_opponent_exile, True
    if opponent_library_play := controlled_opponent_library_exile_play_result(binding, body):
        return opponent_library_play, True
    from .extra_turn_templates import compensated_source_cast_turn_control_result

    if turn_control := compensated_source_cast_turn_control_result(binding, body):
        return turn_control, True
    if opponent_top := opponent_top_exile_trigger_result(binding, body):
        return opponent_top, True
    if owned_entry := opposing_owner_entry_result(binding, body):
        return owned_entry, True
    from .reanimation_templates import class_level_reanimation_toughness_template

    if returned_toughness := class_level_reanimation_toughness_template(binding, body):
        return returned_toughness, True
    from ..rules.controlled_creature_counter_tokens import controlled_creature_counter_token_result

    if tokens := controlled_creature_counter_token_result(binding, body):
        return tokens, False
    from ..rules.library_creature_arrival import RETURNS

    for family in RETURNS:
        if ((binding.event.value, binding.variant, binding.active_zone) == (family.event, family.variant, "battlefield")
                and body == binding.body and " ".join(body.casefold().split()) == family.printed_result):
            return (f"library-{family.card_type}-arrival-return-v1", (family.effect(),), None, (family.mechanic,)), True
    if movement := fixed_counter_movement_trigger_result(binding, body):
        return movement, True
    if counter := first_ability_counter_trigger_result(
        binding, body, compile_component=lambda text: effect_template(text, card_name=card_name),
    ):
        return counter, False
    if ordinal := second_ability_trigger_result(binding, body):
        from ..ability_resolution_ordinal import is_second_ability_counter_replacement

        return ordinal, is_second_ability_counter_replacement(ordinal[1][0])
    if reward := _end_step_counter_reward_result(binding, body):
        return reward, False
    if (
        binding.active_zone == "battlefield"
        and body == binding.body
        and " ".join(body.casefold().split()) == "put a +1/+1 counter on this creature and untap it."
    ):
        from ..rules.spell_cast_events import creature_growth_cast_effects

        return (
            ("source-counter-and-untap-v1", creature_growth_cast_effects(), None,
             ("cr-122-counters", "tap-and-untap", "fixed-effect-clause-sequence")),
            True,
        )
    if search := _upkeep_opponent_threshold_search_result(binding, body):
        return search, False
    if monarch_distribution := monarch_counter_distribution_result(binding, body):
        return monarch_distribution, True
    if monarch_knight := monarch_knight_entry_damage_result(binding, body, card_name=card_name):
        return monarch_knight, True
    if monarch_mill := monarch_selected_player_mill_result(binding, body):
        return monarch_mill, True
    if movement := monarch_movement_replacement_result(binding, body):
        return movement, True
    from .hand_entry_templates import conditional_enchantment_hand_entry_result

    if hand_entry := conditional_enchantment_hand_entry_result(binding, body, card_name=card_name):
        return hand_entry, True
    from ..extra_combat_model import (
        EXTRA_COMBAT_MECHANIC, MAIN_PHASE_EXTRA_COMBAT_CAPABILITY, ExtraCombatUntap,
        extra_combat_effect, main_phase_extra_combat_condition,
    )

    if (
        MAIN_PHASE_EXTRA_COMBAT_CAPABILITY in binding.public_capabilities
        and (binding.event.value, binding.active_zone) == ("land.enter", "battlefield")
        and binding.event_condition == main_phase_extra_combat_condition() and body == binding.body
    ):
        return ("own-main-landfall-extra-combat-v2", (extra_combat_effect(ExtraCombatUntap.GRANTED_COMBAT_CREATURES),),
                None, (EXTRA_COMBAT_MECHANIC,)), True
    if power_branch := _entrant_power_branch_result(binding, body):
        return power_branch, False
    if payment := (opponent_source_power_mana_result(binding, body, card_name=card_name)
                   or opponent_event_mana_result(binding, body)):
        return payment, False
    if attached_control := attached_temporary_control_trigger_result(binding, body):
        return attached_control
    if colored_counter := _equipped_color_upkeep_counter(
        binding, body, compile_effect=lambda text: effect_template(text, card_name=card_name),
    ):
        return colored_counter
    from .source_block_defender import source_block_defender_result

    if block_change := source_block_defender_result(binding, body):
        return block_change
    from .attack_counter_unblockable import attack_counter_unblockable_result
    from .source_optional_creature_unblockable import clue_sacrifice_source_optional_unblockable
    from .source_counter_reflexive import source_counter_reflexive_result
    from .third_resolved_source_trigger import third_resolved_source_trigger_result

    from .affected_player_sacrifice_templates import attack_sacrifice_stat_result, entry_sacrifice_power_draw_result
    from .fixed_public_multi_event_bindings import graveyard_creature_transition_result
    from .fixed_public_event_trigger_bindings import linked_player_cast_mill_result
    from .received_damage_bindings import linked_player_receiving_result, targeted_receiving_damage_result

    if damage := _bound_combat_damage_result(binding, body):
        return damage
    if result := (graveyard_creature_transition_result(binding, body)
                  or linked_player_receiving_result(binding, body) or linked_player_cast_mill_result(binding, body)
                  or targeted_receiving_damage_result(binding, body)):
        return result
    if sacrifice := (entry_sacrifice_power_draw_result(binding, body) or attack_sacrifice_stat_result(binding, body)):
        return sacrifice
    return _bound_optional_source_result(binding, attack_counter_unblockable_result, body, card_name, clue_sacrifice_source_optional_unblockable, effect_template, source_counter_reflexive_result, third_resolved_source_trigger_result)


def _bound_optional_source_result(binding, attack_counter_unblockable_result, body, card_name, clue_sacrifice_source_optional_unblockable, effect_template, source_counter_reflexive_result, third_resolved_source_trigger_result):
    result = (clue_sacrifice_source_optional_unblockable(binding, body, card_name=card_name)
              or source_counter_reflexive_result(binding, body, card_name=card_name)
              or attack_counter_unblockable_result(binding, body, card_name=card_name)
              or third_resolved_source_trigger_result(binding, body, card_name=card_name))
    if result is not None:
        return result, False
    from .graveyard_self_return import graveyard_self_return_result
    returned=graveyard_self_return_result(binding,body,card_name=card_name)
    if returned is not None:return returned
    from .delayed_object_templates import delayed_object_result
    delayed=delayed_object_result(binding,body,card_name=card_name)
    if delayed is not None:return delayed
    from .source_counter_quantity_sequences import source_bound_sequence_result
    source_sequence=source_bound_sequence_result(binding,body,card_name=card_name,effect_template=effect_template)
    if source_sequence is not None:return source_sequence
    from .attack_event_results import direct_player_attack_token_result
    if attack_tokens := direct_player_attack_token_result(binding, body):
        return attack_tokens, False
    return None


def _combat_receiving_life_result(binding, body):
    if binding.variant != "source_received_combat_damage" or not re.fullmatch(
        r"you gain that much life and (?:the )?attacking player loses that much life[.]",
        body, re.IGNORECASE,
    ):
        return None
    from ..rules.combat_receiving_life import COMBAT_RECEIVING_LIFE_TEMPLATE, combat_receiving_life_effects

    return ((COMBAT_RECEIVING_LIFE_TEMPLATE, combat_receiving_life_effects(), None, ("cr-119-life",)), True)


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


def _scoped_occurrence_effect(binding, body):
    from ..rules.combat_recipient_goad import combat_recipient_goad_template
    from ..rules.countered_death_land import countered_death_land_template
    from ..rules.current_base_power_counters import current_base_power_template
    from ..rules.relative_exile_protection import relative_exile_protection_template
    from ..rules.scoped_committed_mill import scoped_committed_mill_template

    for scoped_result in (combat_recipient_goad_template, countered_death_land_template, current_base_power_template,
                          relative_exile_protection_template, scoped_committed_mill_template):
        if owned := scoped_result(binding, body):
            return owned
    return None


def _binding_result_template(binding, body: str, *, card_name: str, effect_template, _allow_payment: bool = True, source_counter_variants=(), _allow_optional: bool = True):
    from .amass_templates import cast_amass_effect_template

    if cast_amass := cast_amass_effect_template(binding, body):
        return cast_amass, True
    from .target_artifact_animation import reviewed_target_artifact_animation
    from .replacing_linked_exile import replacing_linked_exile_result
    from .discard_result_templates import attack_discard_shortfall_result

    if ((binding.event.value, binding.variant, binding.active_zone)
            == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            and body == binding.body and " ".join(body.lower().split()) == (
                "each opponent discards a card. each player who discarded a card with the greatest "
                "mana value among cards discarded this way loses life equal to that mana value.")):
        from ..rules.selected_discard_draw import GREATEST_DISCARD_VERSION, selected_discard_draw_choice

        return (("combat-greatest-discard-loss-v1",
                 (selected_discard_draw_choice(version=GREATEST_DISCARD_VERSION),),
                 None, ("combat-greatest-discard-loss",)), False)

    if discard_shortfall := attack_discard_shortfall_result(binding, body):
        return discard_shortfall, False

    if (binding.event.value, binding.active_zone, binding.body) == ("step.begin", "battlefield", body):
        if artifact := reviewed_target_artifact_animation(body):
            return artifact, True

    if replacement_exile := replacing_linked_exile_result(binding, body):
        return replacement_exile, True
    source_result = _bound_source_specific_result(binding, body, card_name=card_name, effect_template=effect_template)
    if source_result is not None:
        return source_result
    from .source_self_effect_templates import source_cycled_optional_result
    cycled_result = source_cycled_optional_result(binding, body) if _allow_optional and _allow_payment else None
    if cycled_result is not None:
        return cycled_result, False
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
                return (
                    FixedOptionalEffectTemplate(
                        component_template_id=template_id,
                        _component_effects=leaf_effects,
                        _target_schema=leaf_schema,
                        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, *leaf_mechanics),
                    ).compiled(),
                    False,
                )
    from .counter_removal_templates import fixed_source_counter_removal_effect_template, all_named_source_counter_removal_effect_template
    source_pronoun = binding.event.value.endswith('.self') or binding.variant in {
            'source_attacks', 'this_creature_blocks', 'this_creature_becomes_blocked',
            'source_dealt_damage', 'source_received_combat_damage',
        }
    if binding.active_zone == 'battlefield' and _allow_optional and _allow_payment:
        for compile_removal in (fixed_source_counter_removal_effect_template, all_named_source_counter_removal_effect_template):
            source_removal = compile_removal(body, card_name=card_name, allow_source_pronoun=source_pronoun)
            if source_removal is not None:
                return source_removal, False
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
            compile_child=lambda text: binding_effect_template(binding,text,card_name=card_name,effect_template=effect_template,_allow_payment=_allow_payment,source_counter_variants=source_counter_variants,_allow_optional=False),
        )
        if optional is not None:return optional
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

        return (COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE, (colorless_cast_source_growth_effect(),), None,
                ("cr-611-continuous-effects", FIXED_SOURCE_CHARACTERISTIC_MECHANIC, "trample",
                 SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC)), True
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
        from .optional_payment_templates import (
            binding_aware_mandatory_source_counter_followup, binding_aware_optional_mana_payment_template,
        )
        def compile_payment_result(text):
            return binding_effect_template(
                binding, text, card_name=card_name, effect_template=effect_template,
                _allow_payment=False, source_counter_variants=source_counter_variants,
            )
        required = binding_aware_mandatory_source_counter_followup(binding, body, compile_result=compile_payment_result)
        if required is not None:
            return required
        payment = binding_aware_optional_mana_payment_template(
            body,
            source_is_permanent=binding.active_zone == "battlefield",
            compile_result=compile_payment_result,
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
        entry_return = fixed_entry_return_effect_template(body)
        if entry_return[0] is not None:
            return entry_return, True
    if ((binding.event.value, binding.variant, binding.active_zone) == ("step.begin", "your upkeep", "battlefield")
            and body == binding.body and body.casefold() in {
                "sacrifice this creature unless you return a land you control to its owner's hand.",
                "sacrifice this creature unless you return an untapped island you control to its owner's hand.",
            }):
        payment = fixed_entry_return_effect_template("Sacrifice it " + body[len("sacrifice this creature "):])
        if payment[0] is not None:
            return payment, False
    return effect_template(body, card_name=card_name), False
