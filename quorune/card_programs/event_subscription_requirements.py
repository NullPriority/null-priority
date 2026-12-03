"""Normalize printed event subscriptions and their runtime capability requirements."""

from ..crime_model import CRIME_EVENT,CRIME_CAPABILITY,crime_fact_dependencies
from ..rules.event_subscriptions import (
    FixedEventSubscriptionSet, LAND_PLAY_EVENT, controller_keyword_absence_runtime_dependencies,
    death_keyword_absence_runtime_dependencies, dungeon_completion_dependencies,
    face_transition_event_dependencies, upkeep_hand_runtime_dependencies,
)


def _event_subscription_runtime_requirements(program):
    """Validate normalized subscriptions and their shared intervening condition."""
    from ..rules.transform_capability_shapes import PERMANENT_TRANSFORM_CAPABILITY_ID
    from ..transform_timestamp_model import TRANSFORM_EVENT
    from ..mutate_model import MUTATE_EVENT,MUTATE_CAPABILITY
    required,blockers=set(),set()
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
    from ..rules.counter_placement_capability_shapes import counter_placement_event_dependencies
    from ..rules.counter_threshold_reset import counter_threshold_runtime_dependencies
    from ..player_result_events import player_result_runtime_dependencies
    from ..rules.spell_cast_events import spell_cast_event_runtime_dependencies
    from ..rules.event_subscriptions import (
        commander_intervening_runtime_dependencies,
        entrant_land_advantage_runtime_dependencies, graveyard_creature_transition_runtime_dependencies,
        opponent_attack_draw_cast_runtime_dependencies,
        greatest_artifact_upkeep_runtime_dependencies,
        older_source_end_step_return_dependencies,
        physical_card_play_runtime_dependencies,
    )
    from ..rules.attached_greatest_power_condition import attached_greatest_power_runtime_dependencies
    from ..rules.attached_temporary_control import attached_temporary_control_runtime_dependencies
    from ..rules.announced_x_damage_hand_cast import announced_x_damage_hand_cast_program_dependencies
    from ..rules.announced_land_entry import announced_land_entry_program_dependencies
    from ..rules.bounded_hand_cast import (
        damaged_player_hand_cast_runtime_dependencies, equipped_damage_hand_cast_runtime_dependencies,
        legendary_wizard_hand_cast_runtime_dependencies,
    )
    from ..rules.source_upkeep_handoff import source_control_or_conversion_runtime_dependencies
    from ..rules.entrant_name_absence import entrant_name_absence_runtime_dependencies
    from ..rules.defended_attack_draw import defended_attack_draw_runtime_dependencies
    from ..rules.attack_batches import other_attack_draw_program_dependencies
    from ..rules.monarch_transition import monarch_became_runtime_dependencies
    from ..combat_entry_activations import ninjutsu_activation_trigger_dependencies
    from ..rules.creature_ability_activation import creature_ability_activation_runtime_dependencies, loyalty_activation_token_runtime_dependencies
    from ..rules.gift_occurrence import gift_observer_runtime_dependencies
    from ..rules.nonmana_activation_copy import nonmana_activation_copy_runtime_dependencies
    from ..rules.opponent_library_exile_triggers import library_exile_trigger_runtime_dependencies
    from ..rules.opposing_owner_entry_life import opposing_graveyard_life_runtime_dependencies, opposing_owner_entry_runtime_dependencies
    from ..rules.draw_step_drawing_settlement import draw_step_settlement_program_dependencies
    from ..rules.trigger_source_information import tapped_draw_damage_runtime_dependencies
    from ..rules.subtype_damage_controller import subtype_damage_program_dependencies
    from ..rules.source_power_opponent_damage import source_power_opponent_damage_program_dependencies
    from ..rules.target_announcements import source_attack_or_spell_target_runtime_dependencies
    from ..rules.exile_origin_creature_counters import exile_origin_counter_runtime_dependencies
    from ..rules.event_player_result_shapes import opponent_creature_entry_loss_runtime_dependencies
    try:
        required.update(draw_step_settlement_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_draw_step_settlement:invalid:{exc}')
    from ..rules.controlled_spell_counter import controlled_spell_counter_runtime_dependencies
    try:
        subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
        from ..rules.night_shift_dice import night_shift_runtime_dependencies
        from ..rules.retained_die_roll import retained_dice_runtime_dependencies

        from ..rules.active_turn_second_action import active_turn_second_action_runtime_dependencies

        required.update(active_turn_second_action_runtime_dependencies(program))
        required.update(retained_dice_runtime_dependencies(program))
        required.update(night_shift_runtime_dependencies(program))
        required.update(counter_placement_event_dependencies(program, subscriptions))
        required.update(counter_threshold_runtime_dependencies(program, subscriptions))
        required.update(player_result_runtime_dependencies(program, subscriptions))
        required.update(spell_cast_event_runtime_dependencies(program, subscriptions))
        from ..rules.opponent_library_shuffle import opponent_shuffle_runtime_dependencies

        from ..rules.opponent_library_search import opponent_library_search_runtime_dependencies

        required.update(opponent_shuffle_runtime_dependencies(program))
        required.update(opponent_library_search_runtime_dependencies(program))
        required.update(physical_card_play_runtime_dependencies(program))
        required.update(graveyard_creature_transition_runtime_dependencies(program, subscriptions))
        required.update(opponent_attack_draw_cast_runtime_dependencies(program, subscriptions))
        from ..rules.opposing_end_step_advantage import opposing_end_step_runtime_dependencies
        required.update(opposing_end_step_runtime_dependencies(program))
        from ..rules.loyalty_permission_programs import loyalty_absence_dependencies

        required.update(loyalty_absence_dependencies(program))
        required.update(entrant_land_advantage_runtime_dependencies(program))
        from ..rules.effect_node_capabilities import main_phase_extra_combat_program_dependencies

        required.update(main_phase_extra_combat_program_dependencies(program))
        required.update(attached_greatest_power_runtime_dependencies(program))
        required.update(attached_temporary_control_runtime_dependencies(program))
        required.update(legendary_wizard_hand_cast_runtime_dependencies(program))
        required.update(announced_x_damage_hand_cast_program_dependencies(program))
        required.update(announced_land_entry_program_dependencies(program))
        required.update(source_control_or_conversion_runtime_dependencies(program))
        required.update(damaged_player_hand_cast_runtime_dependencies(program))
        required.update(equipped_damage_hand_cast_runtime_dependencies(program))
        required.update(entrant_name_absence_runtime_dependencies(program))
        defended_attack_draw = defended_attack_draw_runtime_dependencies(program)
        required.update(defended_attack_draw)
        required.update(other_attack_draw_program_dependencies(program))
        required.update(monarch_became_runtime_dependencies(program))
        required.update(ninjutsu_activation_trigger_dependencies(program, subscriptions))
        required.update(creature_ability_activation_runtime_dependencies(program, subscriptions))
        required.update(loyalty_activation_token_runtime_dependencies(program, subscriptions))
        required.update(gift_observer_runtime_dependencies(program, subscriptions))
        required.update(nonmana_activation_copy_runtime_dependencies(program, subscriptions))
        from ..rules.attacked_player_life import grouped_opponent_attack_life_program_dependencies

        grouped_attack_life = grouped_opponent_attack_life_program_dependencies(program)
        required.update(grouped_attack_life)
        if not (defended_attack_draw or grouped_attack_life):
            required.update(library_exile_trigger_runtime_dependencies(program))
        required.update(opposing_owner_entry_runtime_dependencies(program))
        required.update(opposing_graveyard_life_runtime_dependencies(program))
        required.update(tapped_draw_damage_runtime_dependencies(program))
        required.update(subtype_damage_program_dependencies(program))
        required.update(source_power_opponent_damage_program_dependencies(program))
        required.update(source_attack_or_spell_target_runtime_dependencies(program))
        required.update(exile_origin_counter_runtime_dependencies(program))
        required.update(opponent_creature_entry_loss_runtime_dependencies(program))
        required.update(controlled_spell_counter_runtime_dependencies(program, subscriptions))
        from ..rules.controlled_commander_occurrences import commander_occurrence_dependencies
        required.update(commander_occurrence_dependencies(program, subscriptions))
        from ..saga_lifecycle import final_saga_chapter_runtime_dependencies

        required.update(final_saga_chapter_runtime_dependencies(program, subscriptions))
        if program.event == TRANSFORM_EVENT or (
            subscriptions is not None and subscriptions.subscription_for(TRANSFORM_EVENT) is not None
        ):
            required.add(PERMANENT_TRANSFORM_CAPABILITY_ID)
        if program.event == LAND_PLAY_EVENT or (
            subscriptions is not None and subscriptions.subscription_for(LAND_PLAY_EVENT) is not None
        ):
            required.add('trigger.event.normalized_public_action')
        if subscriptions is not None:
            required.add('trigger.subscription.fixed_multi_event')
            shared = subscriptions.shared_public_state_condition()
            coverage = set(program.coverage)
            if shared is not None or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in coverage:
                if shared is None or not {
                    'intervening_condition', FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                    'fixed_multi_event_subscription',
                } <= coverage:
                    raise ValueError('Conditioned subscriptions require complete intervening coverage')
                required.add('trigger.condition.fixed_public_state')
            if any(child.event.removesuffix('.self') == 'permanent.enter' for child in subscriptions.subscriptions):
                required.add('trigger.event.normalized_zone_change')
            if any(child.event.removesuffix('.self')==MUTATE_EVENT for child in subscriptions.subscriptions):
                required.add(MUTATE_CAPABILITY)
        required.update(upkeep_hand_runtime_dependencies(program), dungeon_completion_dependencies(program, subscriptions))
        required.update(commander_intervening_runtime_dependencies(program))
        required.update(controller_keyword_absence_runtime_dependencies(program))
        required.update(greatest_artifact_upkeep_runtime_dependencies(program))
        required.update(older_source_end_step_return_dependencies(program))
        required.update(death_keyword_absence_runtime_dependencies(program))
        required.update(face_transition_event_dependencies(program, subscriptions))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_event_subscriptions:invalid:{exc}')
    return required,blockers


def _normalized_event_condition_requirements(program, required, blockers):
    """Bind immediate event facts and subscriptions before their result queries."""
    from ..rules.chosen_color_events import chosen_color_cast_dependencies
    from ..rules.noncombat_damage_impulse import program_dependencies as noncombat_impulse_dependencies

    try:
        required.update(noncombat_impulse_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_noncombat_impulse:invalid:{exc}")
    required.update(chosen_color_cast_dependencies(program))
    from ..rules.chosen_type_events import chosen_type_event_dependencies
    required.update(chosen_type_event_dependencies(program))
    from ..permanent_event_state_model import state_qualified_zone_runtime_dependencies
    try:required.update(state_qualified_zone_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_permanent_state:invalid:{exc}')
    from ..permanent_event_state_model import state_qualified_damage_runtime_dependencies
    try:required.update(state_qualified_damage_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_damage_state:invalid:{exc}')
    from ..explore_action_model import CREATURE_EXPLORE_EVENT, CREATURE_EXPLORE_CAPABILITY
    if program.event == CREATURE_EXPLORE_EVENT:required.add(CREATURE_EXPLORE_CAPABILITY)
    from ..mutate_model import MUTATE_EVENT,MUTATE_CAPABILITY
    if program.event.removesuffix('.self')==MUTATE_EVENT:required.add(MUTATE_CAPABILITY)
    if program.event==CRIME_EVENT:required.add(CRIME_CAPABILITY)
    required.update(crime_fact_dependencies((program.handlers,program.event_condition,program.effects,program.cost_schema)))
    subscriptions,subscription_blockers=_event_subscription_runtime_requirements(program)
    required.update(subscriptions);blockers.update(subscription_blockers)


def _scheduled_and_day_night_runtime_dependencies(program):
    from ..day_night_model import day_night_toggle_runtime_dependencies
    from ..rules.scheduled_player_shapes import scheduled_player_departure_runtime_dependencies

    return (*scheduled_player_departure_runtime_dependencies(program),
            *day_night_toggle_runtime_dependencies(program))


def collect_event_query_runtime_requirements(program, required, blockers):
    from ..public_history_query_model import public_history_query_dependencies
    from ..spell_history_ordinal_model import qualified_spell_ordinal_dependencies
    from ..rules.qualified_attacks import qualified_attack_runtime_dependencies
    from ..rules.chosen_creature_departure import linked_creature_runtime_dependencies
    from ..saddle import saddle_activation_runtime_dependencies, saddled_attack_runtime_dependencies
    from ..rules.entry_permanent_results import (
        entry_animation_runtime_dependencies, tapped_entry_untap_runtime_dependencies,
        untapped_entry_tap_runtime_dependencies,
    )
    from ..rules.transform_capability_shapes import triggered_source_transform_runtime_dependencies
    from ..rules.subtype_transform import subtype_transform_runtime_dependencies
    from ..rules.unblocked_attackers import unblocked_attacker_runtime_dependencies
    from ..rules.block_characteristics import qualified_block_runtime_dependencies
    from ..rules.attack_batches import qualified_attack_batch_runtime_dependencies
    from ..rules.combat_damaged_player_metrics import program_dependencies as combat_damage_metric_dependencies
    from ..rules.attacked_player_life import attacked_player_life_runtime_dependencies
    from ..rules.combat_damage_entry_history import combat_damage_entry_runtime_dependencies
    from ..rules.event_player_result_shapes import (
        damaged_player_artifact_treasure_runtime_dependencies,
        event_player_damage_runtime_dependencies, spell_cast_count_life_runtime_dependencies,
    )
    from ..rules.scheduled_turn_skip_shapes import scheduled_turn_skip_event_dependencies
    from ..rules.self_zone_move_followups import self_entry_followup_runtime_dependencies
    from ..rules.source_self_entry_counters import source_self_entry_counter_runtime_dependencies
    from ..rules.combat_defending_players import combat_defending_player_runtime_dependencies
    from ..rules.discard_result_shapes import event_player_discard_result_runtime_dependencies
    from ..rules.event_player_targets import event_player_target_runtime_dependencies
    from ..rules.per_player_target_sets import per_player_target_runtime_dependencies
    from ..rules.reanimation_entry_counters import reanimation_entry_counter_runtime_dependencies
    from ..rules.hand_entry_followup import hand_entry_followup_runtime_dependencies
    from ..rules.finality_counters import finality_counter_runtime_dependencies
    from ..rules.target_set_result_sequences import target_set_result_sequence_runtime_dependencies
    from ..rules.targeted_graveyard_outcomes import targeted_graveyard_outcome_runtime_dependencies
    from ..rules.graveyard_exile_branches import graveyard_exile_branch_runtime_dependencies
    from ..rules.graveyard_exile_tokens import graveyard_exile_token_runtime_dependencies
    from ..rules.graveyard_exile_type_outcomes import graveyard_exile_type_outcome_runtime_dependencies
    from ..rules.linked_death_exile_life import death_exile_return_runtime_dependencies
    from ..rules.target_player_sequences import target_player_sequence_runtime_dependencies
    from ..rules.stack_controller_payment_shapes import stack_controller_payment_scope_dependencies
    from ..rules.fixed_effect_payment_shapes import fixed_payment_event_player_runtime_dependencies
    from ..rules.artifact_search_exchange import artifact_search_exchange_program_dependencies
    from ..rules.reflexive_payment_shapes import reflexive_payment_runtime_dependencies
    from ..rules.token_creation_reflexive import empower_jace_runtime_dependencies, token_creation_reflexive_runtime_dependencies
    from ..rules.created_token_counter_shapes import (
        announced_x_token_wipe_runtime_dependencies, granted_attachment_counter_runtime_dependencies,
    )
    from ..cast_event_amounts import cast_color_count_runtime_dependencies, cast_mana_value_runtime_dependencies
    from ..rules.event_spell_copy import cast_copy_runtime_dependencies
    from ..rules.gravestorm import gravestorm_program_dependencies
    from ..rules.demonstrate import demonstrate_program_dependencies
    from ..rules.ripple import ripple_program_dependencies
    from ..rules.named_card_copy import program_dependencies as named_copy_program_dependencies
    from ..rules.casting.spell_mana_payments import expend_runtime_dependencies
    from ..rules.modal_node_capabilities import modal_event_runtime_dependencies
    from ..rules.fixed_resolution_mana_shapes import fixed_resolution_mana_runtime_dependencies
    from ..rules.special_node_shapes import special_result_trigger_runtime_dependencies
    from ..rules.discarded_card_cast import discarded_card_cast_runtime_dependencies
    from ..rules.state_triggers import state_trigger_runtime_dependencies
    from ..rules.received_damage_events import received_damage_runtime_dependencies
    from ..rules.designation_events import designation_event_runtime_dependencies
    from ..rules.room_unlock import room_runtime_dependencies
    from ..source_entry_cast_information import source_entry_cast_program_dependencies
    from ..rules.tribute import tribute_condition_dependencies
    from ..rules.graveyard_return_choices import graveyard_return_choice_runtime_dependencies
    from ..rules.targeted_graveyard_exile import targeted_graveyard_exile_runtime_dependencies
    from ..rules.additional_beginning import additional_beginning_runtime_dependencies
    from ..rules.additional_end_step import additional_end_step_runtime_dependencies
    from ..triggered_mana_model import fixed_triggered_mana_runtime_dependencies

    for resolver,value,label in (
        (linked_creature_runtime_dependencies,program,'linked_creature_departure'),
        (public_history_query_dependencies,program.event_condition,'public_history'),
        (qualified_spell_ordinal_dependencies,program.event_condition,'qualified_spell_ordinal'),
        (qualified_attack_runtime_dependencies,program,'qualified_attack'),
        (saddle_activation_runtime_dependencies,program,'saddle_activation'),
        (entry_animation_runtime_dependencies,program,'entry_animation'),
        (tapped_entry_untap_runtime_dependencies, program, 'tapped_entry_untap'),
        (untapped_entry_tap_runtime_dependencies, program, 'untapped_opponent_entry_tap'),
        (triggered_source_transform_runtime_dependencies,program,'triggered_source_transform'),
        (subtype_transform_runtime_dependencies,program,'fixed_subtype_transform'),
        (saddled_attack_runtime_dependencies,program,'saddled_attack'),
        (unblocked_attacker_runtime_dependencies,program,'unblocked_attacker'),
        (qualified_block_runtime_dependencies,program,'qualified_block'),
        (qualified_attack_batch_runtime_dependencies,program,'qualified_attack_batch'),
        (attacked_player_life_runtime_dependencies,program,'attacked_player_life'),
        (combat_damage_entry_runtime_dependencies,program,'combat_damage_entry_history'),
        (event_player_damage_runtime_dependencies,program,'event_player_damage'),
        (spell_cast_count_life_runtime_dependencies,program,'spell_cast_count_life'),
        (scheduled_turn_skip_event_dependencies,program,'scheduled_turn_skip_player'),
        (self_entry_followup_runtime_dependencies,program,'self_entry_followup'),
        (source_self_entry_counter_runtime_dependencies,program,'source_self_entry_counter'),
        (combat_defending_player_runtime_dependencies,program,'combat_defending_player'),
        (event_player_discard_result_runtime_dependencies,program,'event_player_discard_result'),
        (damaged_player_artifact_treasure_runtime_dependencies,program,'damaged_player_artifact_treasures'),
        (combat_damage_metric_dependencies, program, 'combat_damaged_player_metric_comparisons'),
        (event_player_target_runtime_dependencies,program,'event_player_target'),
        (per_player_target_runtime_dependencies,program,'per_player_targets'),
        (reanimation_entry_counter_runtime_dependencies,program,'reanimation_entry_counters'),
        (hand_entry_followup_runtime_dependencies,program,'hand_entry_followup'),
        (finality_counter_runtime_dependencies,program,'finality_counter'),
        (target_set_result_sequence_runtime_dependencies,program,'target_set_result_sequence'),
        (targeted_graveyard_outcome_runtime_dependencies,program,'targeted_graveyard_outcome'),
        (graveyard_exile_branch_runtime_dependencies,program,'graveyard_exile_branch'),
        (graveyard_exile_token_runtime_dependencies,program,'graveyard_exile_token'),
        (graveyard_exile_type_outcome_runtime_dependencies,program,'graveyard_exile_type_outcomes'),
        (death_exile_return_runtime_dependencies,program,'linked_death_exile_return'),
        (target_player_sequence_runtime_dependencies,program,'target_player_sequence'),
        (stack_controller_payment_scope_dependencies,program,'stack_controller_payment_scope'),
        (fixed_payment_event_player_runtime_dependencies,program,'payment_event_player'),
        (artifact_search_exchange_program_dependencies,program,'artifact_search_exchange'),
        (reflexive_payment_runtime_dependencies,program,'reflexive_payment'),
        (token_creation_reflexive_runtime_dependencies,program,'token_creation_reflexive'),
        (empower_jace_runtime_dependencies,program,'empower_jace'),
        (announced_x_token_wipe_runtime_dependencies,program,'announced_x_created_token_destruction'),
        (granted_attachment_counter_runtime_dependencies,program,'granted_attack_attachment_counters'),
        (cast_mana_value_runtime_dependencies,program,'cast_spell_mana_value'),
        (cast_color_count_runtime_dependencies,program,'cast_spell_color_count'),
        (cast_copy_runtime_dependencies,program,'event_spell_copy'),
        (gravestorm_program_dependencies,program,'gravestorm'),
        (demonstrate_program_dependencies,program,'demonstrate'),
        (ripple_program_dependencies,program,'ripple'),
        (named_copy_program_dependencies,program,'distinct_named_copy'),
        (expend_runtime_dependencies,program,'expend'),
        (modal_event_runtime_dependencies,program,'modal_event'),
        (fixed_resolution_mana_runtime_dependencies,program,'fixed_resolution_mana'),
        (special_result_trigger_runtime_dependencies,program,'special_result_trigger'),
        (discarded_card_cast_runtime_dependencies,program,'discarded_card_cast'),
        (state_trigger_runtime_dependencies,program,'state_trigger'),
        (received_damage_runtime_dependencies,program,'received_damage'),
        (designation_event_runtime_dependencies,program,'designation_event'),
        (room_runtime_dependencies,program,'room'),
        (source_entry_cast_program_dependencies,program,'source_entry_cast'),
        (tribute_condition_dependencies,program,'tribute_entry'),
        (graveyard_return_choice_runtime_dependencies,program,'graveyard_return_choice'),
        (targeted_graveyard_exile_runtime_dependencies,program,'targeted_graveyard_exile'),
        (_scheduled_and_day_night_runtime_dependencies,program,'scheduled_player_departure'),
        (additional_beginning_runtime_dependencies,program,'additional_beginning'),
        (additional_end_step_runtime_dependencies,program,'additional_end_step'),
        (fixed_triggered_mana_runtime_dependencies,program,'fixed_triggered_mana'),
    ):
        try:required.update(resolver(value))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')
