from __future__ import annotations

"""Bound trigger result templates for combat, end-step, cast, and library events."""

from dataclasses import replace

from . import regex_working_set as re
from ..native_rules import native
from ..rules.source_references import SourceReferenceSpec
from .fixed_entry_return_requirements import fixed_entry_return_effect_template
from .trigger_result_binding_helpers import _is_binding, _is_upkeep, _norm, _norm_fold, _norm_quote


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

    if _is_upkeep(binding, body) and _norm_fold(body) == (
        "create a token that's a copy of enchanted artifact. then if you control eight or more "
        "artifacts with the same name as one another, you win the game."
    ):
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


def _occurrence_stats_result(template_id: str, power: int, toughness: int):
    from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    stats = FixedSourceCharacteristicsTemplate(
        source_kind="creature", power=power, toughness=toughness
    )
    # The creature in the triggering event can differ from the ability source.
    effect = {**stats.effects[0], "card": "$event.permanent_object"}
    mechanics = (*stats.mechanics, "trigger-event-normalized-public-action")
    return (template_id, (effect,), None, mechanics), False


def _bound_trigger_combat_and_end_step_result(binding, body, *, card_name, effect_template):
    from ..rules.legend_of_yangchen import yangchen_second_spell_airbend_result
    from ..rules.liliana_heretical_healer import liliana_front_result
    if (_is_binding(binding, body, "permanent.transforms", "source_transforms_into")
            and _norm_quote(body).startswith("you may have it fight target non-")):
        from .creature_power_damage_templates import fixed_creature_power_damage_effect_template

        fight = fixed_creature_power_damage_effect_template(
            body.replace("’", "'"), card_name=card_name, allow_source_pronoun=True,
        )
        if fight is not None:
            return fight.compiled(), False
    if _is_binding(binding, body, "damage.dealt.self", "source_combat_damage_player"):
        from .manifest_templates import shuffled_pile_trigger_template

        if pile := shuffled_pile_trigger_template(binding, body):
            return pile, False
    if yangchen := yangchen_second_spell_airbend_result(binding, body):
        return yangchen, False
    if liliana := liliana_front_result(binding, body, card_name=card_name):
        return liliana, False
    if (_is_binding(binding, body, "step.begin", "your end step")
            and body.casefold().removesuffix(".") == "return this creature to its owner's hand"):
        from .self_return_templates import FIXED_SELF_RETURN_MECHANIC
        result = fixed_entry_return_effect_template(body)
        if result[0] is not None:
            return ("controller-end-step-self-return-v1", result[1], None,
                    (FIXED_SELF_RETURN_MECHANIC,)), False
    if _is_binding(binding, body, "step.begin", "your end step"):
        from .recipient_control_templates import (
            RANDOM_OPPONENT_SOURCE_CONTROL_TEMPLATE,
            recipient_control_effect_template,
        )

        rand_control = recipient_control_effect_template(
            body, card_name=card_name, source_is_permanent=True,
        )
        if rand_control is not None and rand_control[0] == RANDOM_OPPONENT_SOURCE_CONTROL_TEMPLATE:
            return rand_control, False
    if (_is_binding(binding, body, "creature.blocks", "this_creature_blocks")
            and body.replace("’", "'").casefold().removesuffix(".") == "return it to its owner's hand"):
        from .self_return_templates import FIXED_SELF_RETURN_MECHANIC

        return ("source-blocks-self-return-v1", ({"op": "bounce", "card": "$source.zone_object"},), None,
                (FIXED_SELF_RETURN_MECHANIC,)), False
    if (binding.variant == "source_or_equipped_attack_power" and body == binding.body
            and _norm_quote(body) ==
            "add an amount of {g} equal to its power. until end of turn, you don't lose this mana as steps and phases end."):
        from ..rules.turn_retained_resolution_mana import attacker_effect
        from .fixed_resolution_mana import FIXED_RESOLUTION_MANA_MECHANIC

        return ("original-attacker-power-mana-v1", (attacker_effect(),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)), False
    if binding.variant == "source_or_equipped_attack_power" and body == binding.body:
        pump = re.fullmatch(
            r"it gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.",
            _norm(body), re.IGNORECASE,
        )
        if pump is not None:
            power, toughness = int(pump["power"]), int(pump["toughness"])
            if power or toughness:
                return _occurrence_stats_result(
                    "source-or-equipped-attack-stats-v1", power, toughness
                )
    if (binding.event.value == "creature.becomes_blocked"
            and binding.variant == "a_creature_you_control_becomes_blocked"
            and body == binding.body):
        pump = re.fullmatch(
            r"it gets \+(?P<power>[0-9]+)/\+(?P<toughness>[0-9]+) until end of turn\.",
            _norm(body), re.IGNORECASE,
        )
        if pump is not None:
            power, toughness = int(pump["power"]), int(pump["toughness"])
            if power or toughness:
                return _occurrence_stats_result(
                    "controlled-blocked-creature-stats-v1", power, toughness
                )
    if (_is_binding(binding, body, "damage.dealt", "source_combat_damage_player_or_planeswalker")
            and _norm_quote(body) == (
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
    from .animate_land_source_power_templates import animate_land_source_power_trigger_template
    if animated_land := animate_land_source_power_trigger_template(binding, body, card_name=card_name):
        return animated_land
    return None


def bound_trigger_effect_template(binding, body, *, card_name, effect_template, source_counter_variants):
    if binding.event.value == "creature.attacks":
        from .event_outcome_templates import paid_attack_counter_template
        if paid := paid_attack_counter_template(binding, body):
            return paid
    if binding.variant in {"controller_attack_batch", "source_enters_or_attacks"}:
        from .cast_spell_suspend_templates import external_suspension_template
        if suspension := external_suspension_template(binding, body):
            return suspension
    if result := _bound_trigger_combat_and_end_step_result(
        binding, body, card_name=card_name, effect_template=effect_template,
    ):
        return result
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
    from .counter_movement_templates import life_gained_counter_trigger_result

    if distribution := life_gained_counter_trigger_result(binding, body):
        return distribution, True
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

    if (_is_binding(binding, body, TURN_FACE_UP_EVENT, "controlled_permanent_turned_face_up")):
        if _norm_quote(body) == "if it's a creature, you may have it fight target creature you don't control.":
            from ..rules import turned_face_up_fight

            if (binding.event_condition == turned_face_up_fight.condition()
                    and turned_face_up_fight.CAPABILITY in binding.public_capabilities):
                return turned_face_up_fight.result(), True
            return (None, (), None, ()), False
        pump = re.fullmatch(
            r"if it's a creature, it gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
            _norm(body.replace("’", "'")), re.IGNORECASE,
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
    if _is_binding(binding, body, TURN_FACE_UP_EVENT, "source_turned_face_up"):
        from .turned_face_up_effect_templates import source_turned_face_up_effect_template
        if turned_up := source_turned_face_up_effect_template(binding, body):
            return turned_up, False
        from .stack_and_choice_pump_templates import bound_source_turned_face_up_stack_or_choice_pump_result
        if turned_up_extra := bound_source_turned_face_up_stack_or_choice_pump_result(binding, body):
            return turned_up_extra
    if (_is_binding(binding, body) and _norm_quote(body) == (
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
    if _is_binding(binding, body) and _norm_quote(body) == "you may destroy target creature if it's tapped.":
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

        if _norm(body).replace("“", '"').replace("”", '"').casefold() == (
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

        if binding.event.value == "permanent.enter" and " ".join(body.split()).casefold().replace("’", "'") == (
            "reveal the top card of your library. you may cast that card without paying its mana cost "
            "if that spell's mana value is equal to or less than the number of differently named lands "
            "you control. if it's a land card, you may put it onto the battlefield tapped. "
            "if that card is still on top of your library, draw a card."
        ):
            from ..rules.shared_type_library_model import revealed_land_count_result

            result = revealed_land_count_result()
            return ("revealed-top-distinct-land-cast-v1", (result.effect(),), None, result.mechanics), True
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

        if energy := energy_attack_extra_combat_template(binding, body):
            return energy, True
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


def energy_attack_extra_combat_template(binding, body):
    from ..rules.paid_attacking_extra_combat import (
        ENERGY_MECHANICS, energy_attack_binding, energy_combat_dependencies, energy_combat_effects,
    )

    if not energy_attack_binding(binding) or not re.fullmatch(
        r"you get \{e\}\{e\}(?: \(two energy counters\))?\s*, then you may pay eight \{e\}\. "
        r"if you pay, untap all creatures you control, and after this phase, there is an additional combat phase\.",
        " ".join(body.casefold().split()),
    ):
        return None
    effects = energy_combat_effects()
    if energy_combat_dependencies(effects, None, ENERGY_MECHANICS):
        return "energy-self-attack-extra-combat-v1", effects, None, ENERGY_MECHANICS
    return None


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
