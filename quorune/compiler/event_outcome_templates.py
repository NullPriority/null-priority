"""Closed event-bound countering, damage and player outcomes."""
from dataclasses import replace

from . import regex_working_set as re
from .event_player_results import _event_player


def fixed_target_player_loss_template(text):
    from ..rules.event_outcome_shapes import target_player_loss_effect, target_player_loss_schema

    if re.fullmatch(r"Target player loses the game\.?", text.strip(), re.I) is None:
        return None
    return ("fixed-target-player-game-loss-v1", (target_player_loss_effect(),),
            target_player_loss_schema(), ("cr-115-targets",))


def _combat_dealer_toughness_life_template(binding, body):
    from ..native_rules import native as _native_rules_mod
    native_combat_dealer_matches_condition = _native_rules_mod.native_combat_dealer_matches_condition
    native_combat_dealer_text = _native_rules_mod.native_combat_dealer_text
    from ..replacement.immutable import freeze_value, thaw_value
    from ..rules.event_damage_sources import COMBAT_DEALER_TOUGHNESS_RESULT, combat_dealer_toughness_effect

    if (body == binding.body
            and native_combat_dealer_text(re, binding.variant, binding.event.value, binding.active_zone, body)
            and native_combat_dealer_matches_condition(thaw_value(freeze_value(binding.event_condition)), False)):
        return (COMBAT_DEALER_TOUGHNESS_RESULT, (combat_dealer_toughness_effect(),), None, ('cr-119-life',)), True
    return None


def refine_combat_damage_outcome_binding(binding, template):
    from ..replacement.immutable import thaw_value
    from ..rules.blocked_damage_cast import EQUIPPED_WINDOW_TEMPLATE
    from ..rules.bounded_hand_cast import (
        EQUIPPED_CREATURE_PLAYER_COMBAT_DAMAGE, EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE,
        EQUIPPED_DAMAGE_INSTANT_SORCERY_TEMPLATE,
    )
    from ..rules.event_damage_sources import (
        COMBAT_DEALER_TOUGHNESS_BINDING, COMBAT_DEALER_TOUGHNESS_RESULT, combat_dealer_toughness_condition,
    )

    if template in {
        EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE, EQUIPPED_DAMAGE_INSTANT_SORCERY_TEMPLATE, EQUIPPED_WINDOW_TEMPLATE,
    }:
        return replace(binding, public_condition=thaw_value(EQUIPPED_CREATURE_PLAYER_COMBAT_DAMAGE)), False
    if template == COMBAT_DEALER_TOUGHNESS_RESULT:
        return replace(binding, public_condition=combat_dealer_toughness_condition(),
                       public_template_id=COMBAT_DEALER_TOUGHNESS_BINDING), True
    return binding, False


def _equipped_damage_window(binding, body):
    from ..native_rules import native
    from ..replacement.immutable import FrozenMap
    from ..rules.blocked_damage_cast import EQUIPPED_WINDOW_TEMPLATE, damage_window
    from ..rules.bounded_hand_cast import EQUIPPED_PLAYER_COMBAT_DAMAGE

    if (binding.variant == "equipped_creature_combat_damage_a_player" and body == binding.body
            and native.native_damage_window_route(binding.event.value, binding.active_zone, False) == "equipped"
            and native.native_equipped_damage_window_text(body)
            and FrozenMap(binding.event_condition or {}) == EQUIPPED_PLAYER_COMBAT_DAMAGE):
        return (EQUIPPED_WINDOW_TEMPLATE, (damage_window(),), None, ("fixed-library-selection",)), True
    return None


def _source_damage_unless_paid(binding, body, card_name):
    from ..native_rules import native as _native_rules_mod
    FixedPaymentShapes = _native_rules_mod.FixedPaymentShapes
    from .damage_templates import fixed_damage_effect_template
    from .fixed_effect_payment_templates import fixed_effect_payment_template

    if binding.active_zone != "battlefield" or body != binding.body:
        return None
    payment = FixedPaymentShapes.source_damage_unless_paid(binding.event.value, binding.variant, body)
    if payment is None:
        return None

    def compile_damage(text):
        damage = fixed_damage_effect_template(text, card_name=card_name)
        return damage.compiled() if damage else (None, (), None, ())

    return fixed_effect_payment_template(payment, compile_effect=compile_damage, source_is_permanent=True)


def paid_attack_counter_template(binding, body):
    """Compile the two printed if-paid results only on their original declaration."""
    if binding.event.value != "creature.attacks" or body != binding.body:
        return None
    from ..rules.paid_attack_counter_results import ATTACKER_CHOICE, SOURCE_TAP, matches_binding, payment_parts
    from ..rules.fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities, fixed_payment_result_capabilities
    from .fixed_effect_payment_templates import fixed_effect_payment_spec

    material = " ".join(body.casefold().split())
    if material == ("you may pay {e}{e}. if you do, put a +1/+1 counter on it and tap up to one target creature "
                    "defending player controls."):
        owner, cost = SOURCE_TAP, "pay {E}{E}"
    elif material == ("you may pay {e}. if you do, put your choice of a +1/+1, first strike, or trample counter "
                      "on that creature."):
        owner, cost = ATTACKER_CHOICE, "pay {E}"
    else:
        return None
    price = fixed_effect_payment_spec(cost)
    if not matches_binding(binding, owner) or price is None:
        return None
    wrapper, schema, mechanics = payment_parts(owner, price)
    if not fixed_payment_result_capabilities(
        effects=wrapper["effects"], target_schema=schema, mechanic_ids=mechanics,
    ):
        return None
    owned = fixed_effect_payment_node_capabilities(effects=(wrapper,), target_schema=schema, mechanic_ids=mechanics)
    if owner not in owned:
        return None
    return ("paid-declared-attacker-counter-v1", (wrapper,), schema, mechanics), True


def fixed_event_outcome_template(binding, body, *, card_name, effect_template):
    from ..rules.equipped_death_counters import BODY, TEMPLATE, VARIANT, equipped_death_counter_effect

    if binding.variant == VARIANT and body == BODY:
        return (TEMPLATE, (equipped_death_counter_effect(),), None, ("cr-122-counters",)), True
    if combat_dealer := _combat_dealer_toughness_life_template(binding, body):
        return combat_dealer
    if payment := _source_damage_unless_paid(binding, body, card_name):
        return payment, False
    if damage_window := _equipped_damage_window(binding, body):
        return damage_window

    from ..saga_lifecycle import (
        FINAL_SAGA_CHAPTER_RESOLVED_EVENT, FINAL_SAGA_LIFE_AMOUNT_MECHANIC, final_saga_life_drain_effect,
    )
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

    if binding.event.value == FINAL_SAGA_CHAPTER_RESOLVED_EVENT and re.fullmatch(
        r"Each opponent loses X life and you gain X life, where X is that Saga['’]s mana value[.]?",
        body, re.I,
    ):
        return (
            "saga-mana-value-drain-each-opponent-v1", (final_saga_life_drain_effect(),), None,
            ("cr-119-life", "cr-101-the-magic-golden-rules", SCALAR_AMOUNT_MECHANIC, FINAL_SAGA_LIFE_AMOUNT_MECHANIC),
        ), True

    del card_name, effect_template

    from ..rules.postcombat_life_loss_mana import TEMPLATE as POSTCOMBAT_MANA_TEMPLATE, VARIANT as POSTCOMBAT_MANA_VARIANT
    from ..rules.postcombat_life_loss_mana import effect as postcombat_mana

    if binding.variant == POSTCOMBAT_MANA_VARIANT and body == binding.body:
        from .fixed_resolution_mana import FIXED_RESOLUTION_MANA_MECHANIC

        color = re.search(r"\{([WUBRGC])\}", body, re.I)
        if color is not None:
            return (POSTCOMBAT_MANA_TEMPLATE, (postcombat_mana(color[1].upper()),), None,
                    (FIXED_RESOLUTION_MANA_MECHANIC,)), False
    from ..rules.exile_origin_creature_counters import BODY, TEMPLATE, exile_origin_counter_condition, exile_origin_counter_effect

    if (body.casefold() == BODY and binding.event.value == "spell.cast"
            and binding.active_zone == "battlefield" and binding.event_condition == exile_origin_counter_condition()):
        return (TEMPLATE, (exile_origin_counter_effect(),), None, ("cr-122-counters",)), True
    from ..rules.source_power_opponent_damage import (
        SOURCE_POWER_OPPONENT_DAMAGE_BODY, SOURCE_POWER_OPPONENT_DAMAGE_MECHANIC,
        SOURCE_POWER_OPPONENT_DAMAGE_TEMPLATE, SOURCE_POWER_OPPONENT_DAMAGE_VARIANT, source_power_opponent_damage_effect,
    )
    if (binding.variant == SOURCE_POWER_OPPONENT_DAMAGE_VARIANT and body == binding.body
            and body.casefold() == SOURCE_POWER_OPPONENT_DAMAGE_BODY):
        return (SOURCE_POWER_OPPONENT_DAMAGE_TEMPLATE, (source_power_opponent_damage_effect(),), None,
                (SOURCE_POWER_OPPONENT_DAMAGE_MECHANIC, "cr-120-damage")), True
    if (binding.event.value == "spell.cast" and binding.active_zone == "battlefield"
            and binding.event_condition == {"field": "controller", "op": "ne", "value": "$source.controller"}
            and " ".join(body.split()).casefold() == (
                "you may reveal the top card of your library. if you do, "
                "counter that spell if it has the same mana value as the revealed card."
            )):
        from ..rules.event_outcome_shapes import cast_reveal_counter_effect
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

        return ("optional-reveal-top-and-compare-cast-v1", (cast_reveal_counter_effect(),), None,
                (FIXED_OPTIONAL_EFFECT_MECHANIC,)), False
    if (binding.event.value == "step.begin" and binding.active_zone == "battlefield"
            and re.fullmatch(r"all lands you control phase out\.?", body.strip(), re.I)):
        from ..phasing_model import (
            PHASE_OUT_MECHANIC, controlled_land_set_phase_out_condition, controlled_land_set_phase_out_effect,
        )

        if binding.event_condition == controlled_land_set_phase_out_condition():
            return (("controlled-land-set-phase-out-v1", (controlled_land_set_phase_out_effect(),),
                     None, (PHASE_OUT_MECHANIC,)), False)
    from ..life_change import LIFE_LOSS_EVENT
    loss_body = body.strip().casefold().removesuffix(".")
    if binding.event.value == LIFE_LOSS_EVENT and loss_body == "draw that many cards":
        from ..rules.event_outcome_shapes import (
            CONTROLLER_LIFE_LOSS_DRAW_MECHANIC, controller_life_loss_draw_condition, controller_life_loss_draw_effect,
        )

        if binding.event_condition == controller_life_loss_draw_condition():
            return (
                "controller-life-loss-draw-v1", (controller_life_loss_draw_effect(),), None,
                (CONTROLLER_LIFE_LOSS_DRAW_MECHANIC,),
            ), True
    if binding.event.value == LIFE_LOSS_EVENT and loss_body in (
        "you gain that much life", "that player mills that many cards",
    ):
        from ..rules.event_outcome_shapes import OPPONENT_LIFE_LOSS_MECHANIC, opponent_life_loss_effect

        effect = opponent_life_loss_effect(mill=loss_body == "that player mills that many cards")
        return ("opponent-life-loss-result-v1", (effect,), None, (OPPONENT_LIFE_LOSS_MECHANIC,)), False
    if (
        binding.event.value == "spell.cast"
        and binding.active_zone == "battlefield"
        and binding.event_condition is None
        and re.fullmatch(
            r"Sacrifice this enchantment\. If you do, each of that player['’]s opponents draws three cards\.?",
            " ".join(body.split()), re.I,
        )
    ):
        from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, cast_participant_sacrifice_draw_effect

        return (
            "cast-participant-source-sacrifice-draw-v1", (cast_participant_sacrifice_draw_effect(),),
            None, (SOURCE_SACRIFICE_MECHANIC, "sacrifice"),
        ), False
    if (
        binding.event.value == "spell.cast"
        and binding.active_zone == "battlefield"
        and binding.event_condition == {"field": "controller", "op": "ne", "value": "$source.controller"}
        and re.fullmatch(
            r"Counter that spell and put a depletion counter on this enchantment\. "
            r"If there are three or more depletion counters on this enchantment, sacrifice it\.?",
            " ".join(body.strip().split()), re.I,
        )
    ):
        from ..rules.event_counter_threshold import source_depletion_counter_effects

        return (
            "opponent-cast-counter-and-source-depletion-v1", source_depletion_counter_effects(),
            None, ("cr-122-counters", "sacrifice"),
        ), False
    if (
        binding.event.value == "spell.cast"
        and binding.active_zone == "battlefield"
        and binding.event_condition in (None, {"field": "controller", "op": "ne", "value": "$source.controller"})
        and re.fullmatch(r"Sacrifice this enchantment and counter that spell\.?", body.strip(), re.I)
    ):
        from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, fixed_source_sacrifice_effect

        return (
            "cast-event-source-sacrifice-and-counter-v1",
            (fixed_source_sacrifice_effect(), {"op": "counter_stack_target", "stack": "$context.stack"}),
            None,
            (SOURCE_SACRIFICE_MECHANIC, "sacrifice"),
        ), False
    if binding.event.value == "spell.cast" and binding.active_zone == "battlefield":
        from ..rules.event_outcome_shapes import cast_event_counter_birds_effects, noncreature_cast_condition

        if binding.event_condition == noncreature_cast_condition() and re.fullmatch(
            r"Counter that spell\. That player creates X 1/1 white and blue Bird creature tokens with flying, "
            r"where X is the spell['’]s mana value\.?", " ".join(body.strip().split()), re.I,
        ):
            from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
            from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

            return (
                "cast-event-counter-and-mana-value-birds-v1", cast_event_counter_birds_effects(), None,
                (CAST_MANA_VALUE_MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-111-tokens", "flying"),
            ), False
    source = re.fullmatch(r'Counter it unless you sacrifice (?:a|an) (?P<type>artifact|battle|creature|enchantment|land|planeswalker)\.',body.strip(),re.I)
    return _spell_event_fallback(binding, body, source)


def _spell_event_fallback(binding, body, source):
    if (source is not None and binding.event.value == 'spell.cast'
            and getattr(getattr(binding,'spell_subject',None),'source_spell',False)):
        from ..cast_source_sacrifice_payment import CastSourceSacrificePaymentSpec
        from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
        spec = CastSourceSacrificePaymentSpec(source['type'].casefold())
        return ('fixed-cast-source-sacrifice-or-counter-v1',(spec.effect(),),None,(FIXED_EFFECT_PAYMENT_MECHANIC,)),False
    if binding.event.value == 'spell.cast' and re.fullmatch(r'Counter that spell\.', body.strip(), re.I):
        return ('fixed-cast-event-counter-v1', ({'op':'counter_stack_target','stack':'$context.stack'},), None, ()), False
    if re.fullmatch(
        r"That player loses the game if the Ring has tempted you four or more times this game\. "
        r"Otherwise, the Ring tempts you\.", " ".join(body.split()), re.I,
    ):
        from ..rules.event_player_targets import is_source_combat_damage_player_binding
        from ..rules.source_subtype_progression import RING_DAMAGE_OUTCOME_TEMPLATE, ring_damage_outcome_effect

        if is_source_combat_damage_player_binding(binding.event.value, binding.event_condition):
            return (RING_DAMAGE_OUTCOME_TEMPLATE, (ring_damage_outcome_effect(),), None, ()), False
    if (re.fullmatch(r'That player loses the game\.', body.strip(), re.I)
            and _event_player(binding, 'that player') == '$context.target'):
        return ('fixed-damage-player-game-loss-v1', ({'op':'lose_game','player':'$context.target'},), None, ()), False
    return None
