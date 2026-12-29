"""Subscription-derived runtime coverage for generated trigger programs."""
from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACHED_PLAYER_ATTACK_VARIANT, DECLARED_ATTACK_POWER_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..controller_creature_keyword_absence import (
    CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE, ControllerCreatureKeywordAbsence,
)
from ..death_keyword_absence import DEATH_KEYWORD_ABSENCE_COVERAGE, DeathKeywordAbsence
from ..day_night_model import DAY_TOGGLE_EVENT
from ..life_change import FIRST_LIFE_GAIN_EVENT
from ..land_entry_condition_model import (
    ENTRANT_LAND_ADVANTAGE_COVERAGE, OTHER_LAND_ARRIVAL_COVERAGE, OTHER_LAND_ARRIVAL_VARIANT,
    uses_entrant_land_advantage,
)
from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC
from ..other_spell_history_model import OTHER_SPELL_CAST_MECHANIC, is_other_spell_self_cast_condition
from ..preparation_model import PREPARATION_RESULT_MECHANIC
from ..rules.attacked_player_life import (
    ATTACKED_PLAYER_LIFE_COVERAGE, MOST_LIFE_ATTACK_COVERAGE, MOST_LIFE_ATTACK_VARIANT,
)
from ..rules.attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_VARIANT
from ..rules.combat_damage_entry_history import COMBAT_DAMAGE_ENTRY_COVERAGE, is_combat_damage_entry_condition
from ..rules.entrant_name_absence import ENTRANT_NAME_ABSENCE_CAPABILITY, ENTRANT_NAME_ABSENCE_COVERAGE
from ..rules.transform_capability_shapes import TRIGGERED_SOURCE_TRANSFORM_MECHANIC
from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE


def fixed_typed_result_requires_current_ability(binding, template, required):
    from ..event_player_result_values import DAMAGED_PLAYER_ARTIFACT_TREASURE_TEMPLATE
    from ..rules.landfall_plains_return import LANDFALL_DAMAGE_MANA_TEMPLATE
    from ..rules.milled_creature_land_to_hand import MILL_ATTACK_ARTIFACT_TEMPLATE, MILL_ATTACK_LAND_TEMPLATE
    from ..rules.milled_creature_tokens import PUBLIC_CREATURE_TOKEN_TEMPLATE
    from ..rules.attachment_actions import ENTRY_AURA_REATTACHMENT_TEMPLATE
    from ..rules.event_damage_sources import LEGENDARY_ATTACK_TOKEN_TEMPLATE
    from ..rules.first_main_named_copy import TEMPLATE as FIRST_MAIN_NAMED_COPY
    from ..rules.owned_subtype_turn_death import CAPABILITY as OWNED_SUBTYPE_DEATH_DRAW
    from .bounded_hand_cast_templates import OWN_COMBAT_HAND_CAST_TEMPLATE

    from ..named_search_model import BASIC_OR_NAMED_TEMPLATE
    from ..next_spell_cost_model import UNDAUNTED_GRANT_TEMPLATE

    if template == BASIC_OR_NAMED_TEMPLATE:
        return binding.variant == "source_enters_or_attacks"
    if template == "opponent-upkeep-boundary-choice-v1":
        return True
    if template == UNDAUNTED_GRANT_TEMPLATE:
        return True
    if OWNED_SUBTYPE_DEATH_DRAW in binding.public_capabilities:
        return True
    from ..rules.free_hand_spell_attack import TEMPLATE as FREE_HAND_SPELL_ATTACK_TEMPLATE

    if template in {DAMAGED_PLAYER_ARTIFACT_TREASURE_TEMPLATE, MILL_ATTACK_LAND_TEMPLATE,
                    MILL_ATTACK_ARTIFACT_TEMPLATE, PUBLIC_CREATURE_TOKEN_TEMPLATE,
                    FIRST_MAIN_NAMED_COPY, "end-step-poison-private-exile-v1",
                    "protected-target-counter-unless-pay-v2", LANDFALL_DAMAGE_MANA_TEMPLATE,
                    OWN_COMBAT_HAND_CAST_TEMPLATE, ENTRY_AURA_REATTACHMENT_TEMPLATE, LEGENDARY_ATTACK_TOKEN_TEMPLATE,
                    FREE_HAND_SPELL_ATTACK_TEMPLATE}:
        return True
    from .impulse_access_templates import UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE

    from ..rules.tempt_draw_token import UPKEEP_TREASURE_OFFER_TEMPLATE
    from ..extra_combat_model import SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE
    from ..cast_event_amounts import COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE
    from ..rules.declared_attack_stats import TEMPLATE as DECLARED_ATTACK_STATS_TEMPLATE
    from ..rules.entry_explore import TEMPLATE as ENTRY_EXPLORE_TEMPLATE
    from ..rules.declared_attacks_damage import TEMPLATE as DECLARED_ATTACK_DAMAGE_TEMPLATE
    from ..rules.opponent_death_exile_counters import TEMPLATE as OPPONENT_DEATH_EXILE_COUNTER_TEMPLATE

    if template in {
        UPKEEP_EXILE_TYPE_TOKENS_TEMPLATE, "graveyard-exile-demon-copy-token-v3",
        UPKEEP_TREASURE_OFFER_TEMPLATE, SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE,
        COLORLESS_CAST_SOURCE_GROWTH_TEMPLATE, DECLARED_ATTACK_STATS_TEMPLATE, ENTRY_EXPLORE_TEMPLATE,
        DECLARED_ATTACK_DAMAGE_TEMPLATE, OPPONENT_DEATH_EXILE_COUNTER_TEMPLATE,
    }:
        return True
    from ..rules.reflexive_payment_shapes import (
        ATTACK_COUNT_EVASION_TEMPLATE, BOUND_DISCARD_DEFENDER_STAT_TEMPLATE, BOUND_ENERGY_ATTACK_ANGEL_TEMPLATE,
    )

    if template in {ATTACK_COUNT_EVASION_TEMPLATE, BOUND_DISCARD_DEFENDER_STAT_TEMPLATE, BOUND_ENERGY_ATTACK_ANGEL_TEMPLATE}:
        return True
    from ..rules.keep_three_sacrifice import KEEP_UP_TO_TWO_TEMPLATE
    from ..rules.combat_keyword_share import (
        CHOICE_TEMPLATE as COMBAT_KEYWORD_CHOICE_TEMPLATE,
        TEMPLATE as COMBAT_KEYWORD_SHARE_TEMPLATE,
    )
    from ..entry_designations import LINKED_PLAYER_CAST_MILL_TEMPLATE, LINKED_PLAYER_RECEIVED_DAMAGE_TEMPLATE
    from ..rules.event_damage_sources import PAIRED_RECEIVING_DAMAGE_RESULT, TARGETED_RECEIVING_DAMAGE_RESULT
    from ..rules.counter_placement_blocking import COUNTER_PLACEMENT_BLOCKING_TEMPLATE
    from ..rules.counter_recipient_control import COUNTER_RECIPIENT_CONTROL_TEMPLATE
    from ..rules.entrant_power_branch import (
        ENTRANT_COMPARE_SOURCE_COUNTER_TEMPLATE, ENTRANT_CURRENT_POWER_COUNTERS_TEMPLATE,
        ENTRANT_GREATEST_POWER_DRAW_TEMPLATE, ENTRANT_STAT_GAP_LIFE_TEMPLATE,
    )
    from ..rules.source_power_opponent_damage import SOURCE_POWER_OPPONENT_DAMAGE_TEMPLATE
    from ..rules.exile_origin_creature_counters import TEMPLATE as EXILE_ORIGIN_COUNTER_TEMPLATE
    from ..power_sacrifice_model import (
        ATTACK_SACRIFICE_STAT_TEMPLATE, CONTROLLER_SACRIFICE_LIFE_TEMPLATE, ENTRY_SACRIFICE_POWER_DRAW_TEMPLATE,
    )
    from .bounded_hand_cast_templates import LEGENDARY_WIZARD_HAND_CAST_TEMPLATE
    from ..rules.bounded_hand_cast import EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE
    from ..rules.target_player_sequences import OPPONENT_SACRIFICE_DISCARD_TEMPLATE
    from ..rules.upkeep_game_win import ARTIFACT_COPY_UPKEEP_WIN_TEMPLATE
    from .fixed_source_combat_growth import FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS
    from ..rules.attached_copy_payment import TEMPLATE as ATTACHED_COPY_PAYMENT_TEMPLATE
    from ..rules.cast_coin_transform import TEMPLATE as CAST_COIN_TRANSFORM_TEMPLATE
    from ..rules.combat_receiving_life import COMBAT_RECEIVING_LIFE_TEMPLATE
    from ..rules.target_creature_power_results import TARGET_POWER_HASTE_TEMPLATE
    from ..rules.temporary_occurrence_copy import NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE

    return template in {ENTRANT_COMPARE_SOURCE_COUNTER_TEMPLATE, ENTRANT_CURRENT_POWER_COUNTERS_TEMPLATE,
                        ENTRANT_GREATEST_POWER_DRAW_TEMPLATE,
                        ENTRANT_STAT_GAP_LIFE_TEMPLATE, TARGET_POWER_HASTE_TEMPLATE} or required and (
        template in FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS
        or binding.variant == "source_dealt_damage" and template == "fixed-source-creature-fight-v1"
        or binding.variant == "fixed_entry_return_requirement"
        or template in {
        "captured-legendary-cast-counter-keyword-v3",
            ARTIFACT_COPY_UPKEEP_WIN_TEMPLATE,
            "optional-entering-equipment-attachment-v1",
            LEGENDARY_WIZARD_HAND_CAST_TEMPLATE, COUNTER_PLACEMENT_BLOCKING_TEMPLATE, COUNTER_RECIPIENT_CONTROL_TEMPLATE,
            SOURCE_POWER_OPPONENT_DAMAGE_TEMPLATE, CAST_COIN_TRANSFORM_TEMPLATE, COMBAT_RECEIVING_LIFE_TEMPLATE,
            EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE,
            EXILE_ORIGIN_COUNTER_TEMPLATE,
            "scheduled-player-hand-difference-v1", "linked-entry-opponent-upkeep-damage-v1",
            "fixed-counter-upkeep-target-hand-life-v1", "upkeep-fixed-other-controlled-creature-damage-v1",
            CONTROLLER_SACRIFICE_LIFE_TEMPLATE, ENTRY_SACRIFICE_POWER_DRAW_TEMPLATE, ATTACK_SACRIFICE_STAT_TEMPLATE,
            LINKED_PLAYER_RECEIVED_DAMAGE_TEMPLATE, LINKED_PLAYER_CAST_MILL_TEMPLATE, ATTACHED_COPY_PAYMENT_TEMPLATE,
            COMBAT_KEYWORD_SHARE_TEMPLATE, COMBAT_KEYWORD_CHOICE_TEMPLATE,
            OPPONENT_SACRIFICE_DISCARD_TEMPLATE,
            TARGETED_RECEIVING_DAMAGE_RESULT, NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE,
            PAIRED_RECEIVING_DAMAGE_RESULT,
            KEEP_UP_TO_TWO_TEMPLATE,
        }
    )


def _current_player_result(template, mechanics):
    from ..rules.draw_step_drawing_settlement import DRAW_STEP_SETTLEMENT_MECHANIC
    from ..rules.event_player_result_shapes import OPPONENT_CREATURE_ENTRY_LOSS_TEMPLATE
    from ..rules.combat_damaged_player_metrics import TEMPLATE

    return (template in {OPPONENT_CREATURE_ENTRY_LOSS_TEMPLATE, TEMPLATE,
                         "combat-damaged-player-land-counters-v1"}
            or DRAW_STEP_SETTLEMENT_MECHANIC in mechanics)


def trigger_runtime_coverage(binding, *, current_ability, qualified_zone_variant, aggregated_zone_variant, ability_word_public_event_variants, public_event_variants, counter_event_variants, one_or_more_variants, multi_event_variants, effect_mechanics=(), result_template_id=None) -> tuple[str, ...]:
    values: list[str] = []
    from ..extra_combat_model import EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE, EQUIPPED_FIRST_COMBAT_TEMPLATE

    if binding.variant == "controlled_permanent_turned_face_up":
        from ..rules import turned_face_up_fight

        if result_template_id == turned_face_up_fight.TEMPLATE:
            values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", turned_face_up_fight.COVERAGE))
    if result_template_id in {EQUIPPED_FIRST_COMBAT_TEMPLATE, EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE}:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"))
    from ..rules.entry_and_death_characteristics import NONHAND_ENTRY_PUMP_COVERAGE, NONHAND_ENTRY_PUMP_VARIANT

    from ..rules.event_damage_sources import GOADED_ATTACK_VARIANT

    if result_template_id in {"clash-win-draw-bounded-hand-cast-v1", "defending-player-clash-v1"}:
        values.append(CURRENT_ABILITY_FRAGMENT_COVERAGE)
    if binding.variant == GOADED_ATTACK_VARIANT:
        values.append(CURRENT_ABILITY_FRAGMENT_COVERAGE)
    if binding.variant == NONHAND_ENTRY_PUMP_VARIANT:
        values.extend(("intervening_condition", NONHAND_ENTRY_PUMP_COVERAGE))
    from ..rules.death_battlefield_return import COUNTERLESS_DEATH_RETURN_VARIANT

    if binding.variant == COUNTERLESS_DEATH_RETURN_VARIANT:
        values.append("intervening_condition")
    from ..rules.attacker_mana_payment import DEFENDED_ATTACK_COVERAGE, DEFENDED_ATTACK_VARIANT

    if binding.variant == DEFENDED_ATTACK_VARIANT:
        values.extend(("intervening_condition", DEFENDED_ATTACK_COVERAGE))
    from .delayed_object_templates import DELAYED_SOURCE_CONVERT_TEMPLATE
    from .fixed_effect_clause_sequences import FIXED_PROLIFERATE_SEQUENCE_TEMPLATE
    from .recipient_control_templates import SOURCE_UPKEEP_HANDOFF_TEMPLATE
    from ..rules.die_roll_draw import MECHANIC as DIE_DRAW_HAND_SIZE_MECHANIC
    from ..rules.die_roll_token_count import MECHANIC as DIE_TOKEN_COUNT_MECHANIC
    from ..rules.trigger_source_information import UNTAPPED_DAMAGE_DRAW_COVERAGE, UNTAPPED_DAMAGE_DRAW_VARIANT
    from ..rules.opposing_death_delayed_return import (
        EQUIPPED_DEATH_DELAYED_RETURN_TEMPLATE, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC,
    )
    from ..triggered_mana_model import SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY
    if result_template_id in {
        SOURCE_UPKEEP_HANDOFF_TEMPLATE, DELAYED_SOURCE_CONVERT_TEMPLATE, EQUIPPED_DEATH_DELAYED_RETURN_TEMPLATE,
    }:
        current_ability = True
    if result_template_id == SOURCE_UPKEEP_HANDOFF_TEMPLATE:
        values.append(SPELL_HISTORY_TRANSFORM_COVERAGE)
    if _current_player_result(result_template_id, effect_mechanics):
        current_ability = True
    from ..rules.rolled_graveyard_reanimation import MECHANIC as DIE_GRAVEYARD_REANIMATION_MECHANIC
    from ..rules.rolled_combat_counters import MECHANIC as DIE_COMBAT_COUNTER_MECHANIC

    if {DIE_DRAW_HAND_SIZE_MECHANIC, DIE_TOKEN_COUNT_MECHANIC, DIE_GRAVEYARD_REANIMATION_MECHANIC,
            DIE_COMBAT_COUNTER_MECHANIC}.intersection(effect_mechanics):
        current_ability = True
    if SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY in binding.public_capabilities:
        current_ability = True

    if binding.variant == UNTAPPED_DAMAGE_DRAW_VARIANT:
        values.append(UNTAPPED_DAMAGE_DRAW_COVERAGE)
    from ..saga_lifecycle import FINAL_SAGA_CHAPTER_RESOLVED_EVENT

    if binding.event.value == FINAL_SAGA_CHAPTER_RESOLVED_EVENT:
        current_ability = True
    if (binding.event.value == FIRST_LIFE_GAIN_EVENT or PREPARATION_RESULT_MECHANIC in effect_mechanics
            or OPPOSING_DEATH_DELAYED_RETURN_MECHANIC in effect_mechanics
            or binding.variant in {"source_graveyard_arrival_shuffle", "source_graveyard_arrival_owner_shuffle",
                                   "unpaid_creature_entry_group"}):
        current_ability = True
    from ..additional_beginning_model import ADDITIONAL_BEGINNING_VARIANTS
    from ..rules.monarch_transition import MONARCH_BECAME_VARIANT

    from ..rules.qualified_entry_effects import (
        ENTRY_COUNTER_HASTE_VARIANT, ENTRY_FLYING_HASTE_VARIANT, ENTRY_SUBTYPE_DAMAGE_VARIANT,
    )

    if binding.variant in {*ADDITIONAL_BEGINNING_VARIANTS, MONARCH_BECAME_VARIANT,
                           ENTRY_COUNTER_HASTE_VARIANT, ENTRY_FLYING_HASTE_VARIANT, ENTRY_SUBTYPE_DAMAGE_VARIANT}:
        current_ability = True
    from ..rules.combat_point_counters import COMBAT_POINT_COUNTER_CAPABILITY

    from ..rules.gift_occurrence import GIFT_GIVEN_CAPABILITY

    if {COMBAT_POINT_COUNTER_CAPABILITY, GIFT_GIVEN_CAPABILITY}.intersection(binding.public_capabilities):
        current_ability = True
    if (binding.event.value == DAY_TOGGLE_EVENT
            or result_template_id == "attack-paid-relative-graveyard-cast-counter-v1"):
        current_ability = True
    if binding.variant in {ATTACHED_PLAYER_ATTACK_VARIANT, ATTACKED_PLAYER_OR_WALKER_VARIANT,
                           "attached_player_controls_entering_land", "controller_discards_subtype_union",
                           "source_graveyard_land_entry", "attached_player_card_draw", "public_attack_source_or_enchanted_creature",
                           "self_or_equipped_creature_combat_draw", "controlled_permanent_graveyard_energy"}:
        current_ability = True
    if current_ability or binding.variant in {qualified_zone_variant, aggregated_zone_variant, "damage_human_destroy", "opponent_sacrifice_or_permanent_discard"} or binding.variant in {'your first main phase', 'your precombat main phase', 'your second main phase', 'your postcombat main phase', *ability_word_public_event_variants, *public_event_variants - counter_event_variants, 'class_level_changed'}:
        values.append(CURRENT_ABILITY_FRAGMENT_COVERAGE)
    from ..rules.event_subscriptions import CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY
    from ..attack_batch_model import ANY_PLAYER_ATTACK_BATCH_VARIANT, OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE
    from ..rules.attack_batches import OTHER_ATTACK_DRAW_VARIANT
    from ..rules.experience_attack_death import VARIANT as SUBTYPE_ATTACK_DEATH_EXPERIENCE

    if binding.variant == SUBTYPE_ATTACK_DEATH_EXPERIENCE:
        values.extend(("one_or_more_event_batch", "fixed_multi_event_subscription", CURRENT_ABILITY_FRAGMENT_COVERAGE))
    if binding.variant == ANY_PLAYER_ATTACK_BATCH_VARIANT:
        values.extend(("one_or_more_event_batch", OPTIONAL_ATTACK_BATCH_STRIKE_COVERAGE,
                       CURRENT_ABILITY_FRAGMENT_COVERAGE))
    if binding.variant == OTHER_ATTACK_DRAW_VARIANT:
        values.extend(("one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE))
    if binding.variant in one_or_more_variants or CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY in binding.public_capabilities:
        values.append('one_or_more_event_batch')
    if binding.variant in multi_event_variants:
        values.append('fixed_multi_event_subscription')
    if binding.variant in {"source_enters_or_attacks"} and result_template_id == FIXED_PROLIFERATE_SEQUENCE_TEMPLATE:
        values.append(FIXED_PROLIFERATE_SEQUENCE_TEMPLATE)
    if binding.event.value == "creature.dies.self" and result_template_id == FIXED_PROLIFERATE_SEQUENCE_TEMPLATE:
        values.append(FIXED_PROLIFERATE_SEQUENCE_TEMPLATE)
    _extend_intervening_trigger_coverage(binding, effect_mechanics, values)
    return _public_trigger_condition_mechanics(binding, effect_mechanics, values)


def _extend_intervening_trigger_coverage(binding, effect_mechanics, values):
    from ..rules.spell_cast_events import source_kicked_cast_condition_matches

    from ..source_damage_death import OPPOSING_DEATH_DRAW_CAPABILITY, OPPOSING_DEATH_DRAW_COVERAGE

    if OPPOSING_DEATH_DRAW_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", OPPOSING_DEATH_DRAW_COVERAGE))
    if source_kicked_cast_condition_matches(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"))
    if getattr(getattr(binding, "spell_subject", None), "requires_no_mana_spent", False):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"))
    if EVENT_SPELL_COPY_MECHANIC in effect_mechanics and is_other_spell_self_cast_condition(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", OTHER_SPELL_CAST_MECHANIC))
    from ..rules.departure_counter_transfer import DEPARTURE_COUNTER_TRANSFER_CAPABILITY
    if DEPARTURE_COUNTER_TRANSFER_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"))
    if ENTRANT_NAME_ABSENCE_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", ENTRANT_NAME_ABSENCE_COVERAGE))
    from ..rules.defended_attack_draw import DEFENDED_ATTACK_DRAW_CAPABILITY, DEFENDED_ATTACK_DRAW_COVERAGE

    if DEFENDED_ATTACK_DRAW_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", DEFENDED_ATTACK_DRAW_COVERAGE))
    from ..rules.attacked_player_life import GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY, GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE

    if GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE))
    if is_combat_damage_entry_condition(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", COMBAT_DAMAGE_ENTRY_COVERAGE))
    if binding.variant == OTHER_LAND_ARRIVAL_VARIANT:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", OTHER_LAND_ARRIVAL_COVERAGE))
    from ..rules.opponent_off_turn_draw import OFF_TURN_DRAW_CAPABILITY, OFF_TURN_DRAW_COVERAGE

    if OFF_TURN_DRAW_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", OFF_TURN_DRAW_COVERAGE))
    from ..rules.opposing_end_step_advantage import counted_public_trigger_coverage
    from ..rules.loyalty_permission_programs import LOYALTY_ABSENCE_MECHANIC, uses_loyalty_absence

    if uses_loyalty_absence(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", LOYALTY_ABSENCE_MECHANIC))
    if advantage_coverage := counted_public_trigger_coverage(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", advantage_coverage))
    if uses_entrant_land_advantage(binding.event_condition):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", ENTRANT_LAND_ADVANTAGE_COVERAGE))
    from ..extra_combat_model import MAIN_PHASE_EXTRA_COMBAT_CAPABILITY, MAIN_PHASE_EXTRA_COMBAT_MECHANIC

    if MAIN_PHASE_EXTRA_COMBAT_CAPABILITY in binding.public_capabilities:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", MAIN_PHASE_EXTRA_COMBAT_MECHANIC))
    from ..rules.main_phase_combat_model import ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY

    from ..rules.monarch_capability_shapes import (
        CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY, OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY,
    )

    if {ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY, OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY,
            CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY}.intersection(binding.public_capabilities):
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"))
    if binding.public_state_condition is not None:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition', FIXED_PUBLIC_STATE_INTERVENING_COVERAGE))
        if binding.event.value == "step.begin" and binding.variant == "your upkeep":
            from ..rules.fixed_effect_payment_shapes import (
                SOURCE_COUNTER_UPKEEP_DRAW_COVERAGE, source_counter_upkeep_draw_condition,
            )

            if binding.public_state_condition == source_counter_upkeep_draw_condition():
                values.append(SOURCE_COUNTER_UPKEEP_DRAW_COVERAGE)


def _public_trigger_condition_mechanics(binding, effect_mechanics, values):
    if isinstance(binding.public_state_condition, ControllerCreatureKeywordAbsence):
        values.append(CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE)
    if isinstance(binding.public_state_condition, DeathKeywordAbsence):
        values.append(DEATH_KEYWORD_ABSENCE_COVERAGE)
    if binding.attacked_player_life:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition', ATTACKED_PLAYER_LIFE_COVERAGE))
    if binding.variant == MOST_LIFE_ATTACK_VARIANT:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition', MOST_LIFE_ATTACK_COVERAGE))
    if binding.minimum_declared_attack_power is not None:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition', DECLARED_ATTACK_POWER_COVERAGE))
    if TRIGGERED_SOURCE_TRANSFORM_MECHANIC in effect_mechanics:
        values.extend((CURRENT_ABILITY_FRAGMENT_COVERAGE, SPELL_HISTORY_TRANSFORM_COVERAGE))
    return tuple(dict.fromkeys(values))
