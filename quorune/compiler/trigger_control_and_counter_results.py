from __future__ import annotations

"""Bound trigger results for control, counter, monarch, and attack/upkeep families."""

from . import regex_working_set as re
from ..native_rules import native
from ..rules.source_references import SourceReferenceSpec
from .opponent_event_mana_templates import opponent_event_mana_result
from .trigger_result_binding_helpers import (
    _COLORS,
    _is_binding,
    _is_monarch_upkeep,
    _is_source_attack,
    _is_upkeep,
    _norm,
    _norm_fold,
    _norm_quote,
)


def _equipped_color_upkeep_counter(binding, body, *, compile_effect):
    if not _is_upkeep(binding, body):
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
    reference = AttachmentReferenceSpec(
        AttachmentReferenceKind.EQUIPPED, "creature", schema_version=3,
        required_color=_COLORS[match["color"].casefold()],
    )
    return (template, ({**effects[0], "card": reference.to_dict()},), schema, mechanics), False


def _upkeep_opponent_threshold_search_result(binding, body):
    from ..continuous_conditions import FixedPublicStateFact
    from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, fixed_source_sacrifice_effect
    from .public_trigger_conditions import opponent_threshold_search_body

    if (not _is_upkeep(binding, body)
            or getattr(binding.public_state_condition, "fact", None) is not FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM):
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

    if (not _is_source_attack(binding, body)
            or FrozenMap(binding.event_condition or {}) != FrozenMap(ATTACK_FOOD_SOURCE_CONDITION)
            or not attack_food_stats_body_matches(body)):
        return None
    return ("attacking-creature-stats-and-food-entry-v1", (attack_food_stats_effect(),),
            None, ATTACK_FOOD_STATS_MECHANICS)


def defending_player_top_exile_result(binding, body):
    from ..defending_player_library_exile import defending_player_exile_effect
    from ..replacement.immutable import FrozenMap
    from ..rules.defending_player_top_exile import DEFENDING_PLAYER_TOP_ATTACK_CONDITION
    from .impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID

    if (not _is_source_attack(binding, body)
            or FrozenMap(binding.event_condition or {}) != DEFENDING_PLAYER_TOP_ATTACK_CONDITION
            or _norm_fold(body) != "defending player exiles the top twenty cards of their library."):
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

    if not _is_monarch_upkeep(binding, body, FrozenMap(CONTROLLER_UPKEEP)):
        return None
    if _norm_quote(body) != ("distribute two +1/+1 counters among up to two target creatures. then if you're the monarch, "
                             "double the number of +1/+1 counters on each creature you control."):
        return None
    return ("monarch-counter-distribution-doubling-v1", monarch_counter_distribution_effects(),
            monarch_counter_distribution_target_schema(), MONARCH_COUNTER_DISTRIBUTION_MECHANICS)


def monarch_knight_entry_damage_result(binding, body, *, card_name):
    from ..rules.monarch_knight_entry_damage import (
        MONARCH_KNIGHT_ENTRY_DAMAGE_MECHANICS, guard_monarch_knight_damage, knight_damage_instruction,
    )
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from .damage_templates import fixed_damage_effect_template
    from .declared_effect_amounts import declared_effect_amount_template
    from .token_templates import fixed_token_creation_effect_template

    if not _is_monarch_upkeep(binding, body, MONARCH_MOVEMENT_UPKEEP):
        return None
    token_text = "Create a 3/1 red Knight creature token."
    damage_text = "This enchantment deals X damage to each opponent, where X is the number of creatures you control."
    if _norm_quote(body) != f"{token_text} Then if you're the monarch, {damage_text}".casefold():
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
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from ..rules.monarch_selected_player_mill import (
        monarch_selected_player_mill_effect, monarch_selected_player_mill_schema,
    )

    if not _is_monarch_upkeep(binding, body, MONARCH_MOVEMENT_UPKEEP):
        return None
    if _norm_quote(body) != ("any number of target players each mill two cards. "
                             "if you're the monarch, each of those players mills ten cards instead."):
        return None
    return ("monarch-selected-player-mill-v1", (monarch_selected_player_mill_effect(),),
            monarch_selected_player_mill_schema(), ("fixed-resolution-public-condition",))


def monarch_movement_replacement_result(binding, body):
    from ..rules.monarch_movement_replacements import (
        MONARCH_MOVEMENT_TEMPLATE, MONARCH_MOVEMENT_UPKEEP, monarch_movement_effect, monarch_movement_target_schema,
    )

    if not _is_monarch_upkeep(binding, body, MONARCH_MOVEMENT_UPKEEP):
        return None
    variants = {
        ("you may put a land card from your hand onto the battlefield. if you're the monarch, "
         "instead you may put a creature or land card from your hand onto the battlefield."): "hand_entry",
        ("return target permanent card with mana value 3 or less from your graveyard to your hand. "
         "if you're the monarch, return that permanent card to the battlefield instead."): "graveyard_destination",
    }
    mode = variants.get(_norm_quote(body))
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

    if not _is_binding(binding, body, "creature.enter"):
        return None
    condition = FrozenMap(binding.event_condition or {})
    normalized = _norm_quote(body)
    if (condition == FrozenMap(OTHER_CREATURE_ENTRY)
            and normalized == "its controller may draw a card if its power is greater than each other creature's power."):
        return (ENTRANT_GREATEST_POWER_DRAW_TEMPLATE, (entrant_greatest_power_draw_effect(),), None,
                ("fixed-resolution-public-condition",))
    if condition != FrozenMap(CONTROLLED_CREATURE_ENTRY):
        return None
    if normalized == "target opponent loses life equal to the difference between that creature's power and its toughness.":
        return (ENTRANT_STAT_GAP_LIFE_TEMPLATE, (entrant_stat_gap_life_effect(),), entrant_stat_gap_life_target(),
                ("fixed-resolution-public-condition", "cr-115-targets", "cr-119-life"))
    match = re.fullmatch(
        r"Draw a card if its power is (?P<minimum>[1-9]) or greater\. "
        r"Otherwise, put (?P<counters>one \+1/\+1 counter|two \+1/\+1 counters|three \+1/\+1 counters) on it\.",
        _norm(body), re.I,
    )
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
    from .draw_templates import fixed_draw_effect_template
    from .optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC
    from .oracle_source_text import without_parenthetical_reminder

    if (not _is_binding(binding, body, "spell.cast")
            or FrozenMap(binding.event_condition) != FrozenMap(opponent_source_power_payment_condition())):
        return None
    named = "|" + SourceReferenceSpec(card_name).regex_pattern if card_name else ""
    pattern = (
        r"Draw a card unless that player pays \{X\}, where X is "
        rf"(?:this creature{named})['’]s power\."
    )
    if re.fullmatch(pattern, _norm(without_parenthetical_reminder(body)), re.I) is None:
        return None
    _, _, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
    return (
        "opponent-source-power-mana-payment-v1", (opponent_source_power_mana_effect(),), None,
        (FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC, *draw_mechanics),
    )


def _mana_value_revealed_cast_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.revealed_library_cast import HAND_CAST_CONDITION, mana_value_cast_instruction

    if (not _is_binding(binding, body, "spell.cast")
            or FrozenMap(binding.event_condition or {}) != HAND_CAST_CONDITION
            or _norm_quote(body) != (
                "reveal the top x cards of your library, where x is that spell's mana value. "
                "you may cast a spell with mana value x or less from among cards revealed this way "
                "without paying its mana cost. put the rest on the bottom of your library in a random order."
            )):
        return None
    return "hand-cast-mana-value-reveal-cast-v1", (mana_value_cast_instruction(),), None, ()


def _odd_library_cast_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.revealed_library_cast import ODD_CAST_CONDITION, odd_library_cast_instruction

    if (not _is_source_attack(binding, body)
            or FrozenMap(binding.event_condition or {}) != ODD_CAST_CONDITION
            or _norm_quote(body) != (
                "reveal the top card of your library. you may cast it without paying its mana cost "
                "if its mana value is odd. if you don't cast it, draw a card.")):
        return None
    return "source-attack-odd-library-cast-or-draw-v1", (odd_library_cast_instruction(),), None, ()


def _attacking_power_library_look_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.revealed_library_cast import (
        ATTACK_POWER_LOOK_CONDITION, ATTACK_POWER_LOOK_EVENT, ATTACK_POWER_LOOK_VARIANT,
        attacking_power_look_instruction,
    )

    if (not _is_binding(binding, body, ATTACK_POWER_LOOK_EVENT, ATTACK_POWER_LOOK_VARIANT)
            or FrozenMap(binding.event_condition or {}) != ATTACK_POWER_LOOK_CONDITION
            or _norm_fold(body) != (
                "look at the top six cards of your library. you may cast a spell from among them with mana value "
                "less than or equal to the greatest power among attacking creatures you control without paying its "
                "mana cost. put the rest on the bottom of your library in a random order."
            )):
        return None
    return "attack-power-private-library-cast-v1", (attacking_power_look_instruction(),), None, ()


def _bound_combat_damage_result(binding, body):
    if body != binding.body:
        return None
    from ..rules.event_damage_sources import (
        ATTACHED_COMBAT_DAMAGE_RESULT, COMMANDER_COMBAT_DAMAGE_RESULT, SELF_COMBAT_DAMAGE_RESULT,
        attached_combat_damage_effect, commander_combat_damage_effect, self_combat_damage_effect,
    )

    builders = {
        SELF_COMBAT_DAMAGE_RESULT: self_combat_damage_effect,
        COMMANDER_COMBAT_DAMAGE_RESULT: commander_combat_damage_effect,
        ATTACHED_COMBAT_DAMAGE_RESULT: attached_combat_damage_effect,
    }
    builder = builders.get(binding.variant)
    if builder is None:
        return None
    return (binding.variant, (builder(),), None, ("cr-120-damage",)), True


def _end_step_counter_reward_result(binding, body):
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
                         or _odd_library_cast_result(binding, body)
                         or _attacking_power_library_look_result(binding, body)):
        return revealed_cast, False
    return _bound_control_and_counter_result(binding, body, card_name=card_name, effect_template=effect_template)


def _bound_control_and_counter_result(binding, body, *, card_name, effect_template):
    from .counter_movement_templates import fixed_counter_movement_trigger_result
    from .opponent_top_exile_templates import opponent_top_exile_trigger_result
    from .fixed_control_templates import attached_temporary_control_trigger_result
    from .resolution_condition_templates import (
        first_ability_counter_trigger_result, first_ability_reveal_trigger_result, second_ability_trigger_result,
    )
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
    if reveal := first_ability_reveal_trigger_result(binding, body):
        return reveal, True
    if ordinal := second_ability_trigger_result(binding, body):
        from ..ability_resolution_ordinal import is_second_ability_counter_replacement

        return ordinal, is_second_ability_counter_replacement(ordinal[1][0])
    if result := _bound_end_step_monarch_and_mana_result(binding, body, card_name=card_name):
        return result
    if attached_control := attached_temporary_control_trigger_result(binding, body):
        return attached_control
    if colored_counter := _equipped_color_upkeep_counter(
        binding, body, compile_effect=lambda text: effect_template(text, card_name=card_name),
    ):
        return colored_counter
    from .source_block_defender import source_block_defender_result

    if block_change := source_block_defender_result(binding, body):
        return block_change
    return _bound_damage_event_and_sacrifice_result(
        binding, body, card_name=card_name, effect_template=effect_template,
    )


def _bound_end_step_monarch_and_mana_result(binding, body, *, card_name):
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
    return None


def _bound_damage_event_and_sacrifice_result(binding, body, *, card_name, effect_template):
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
