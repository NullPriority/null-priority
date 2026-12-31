"""Normalize printed event subscriptions and their runtime capability requirements."""

from ..crime_model import CRIME_EVENT,CRIME_CAPABILITY,crime_fact_dependencies
from ..rules.event_subscriptions import (
    FixedEventSubscriptionSet, LAND_PLAY_EVENT, controller_keyword_absence_runtime_dependencies,
    death_keyword_absence_runtime_dependencies, dungeon_completion_dependencies,
    face_transition_event_dependencies, upkeep_hand_runtime_dependencies,
)


def _hand_cast_event_requirements(program):
    from ..rules.kellan_the_kid import kellan_runtime_dependencies
    from ..rules.hidden_hand_guess import hidden_hand_guess_runtime_dependencies
    from ..rules.bounded_hand_cast import (
        damaged_player_hand_cast_runtime_dependencies, equipped_damage_hand_cast_runtime_dependencies,
        legendary_wizard_hand_cast_runtime_dependencies, own_combat_hand_cast_runtime_dependencies,
    )

    from ..rules.free_hand_spell_attack import free_hand_spell_attack_runtime_dependencies

    return (
        *kellan_runtime_dependencies(program),
        *legendary_wizard_hand_cast_runtime_dependencies(program),
        *damaged_player_hand_cast_runtime_dependencies(program),
        *hidden_hand_guess_runtime_dependencies(program),
        *own_combat_hand_cast_runtime_dependencies(program),
        *equipped_damage_hand_cast_runtime_dependencies(program),
        *free_hand_spell_attack_runtime_dependencies(program),
    )


def _subscription_observer_requirements(program, subscriptions):
    from ..combat_entry_activations import ninjutsu_activation_trigger_dependencies
    from ..rules.creature_ability_activation import creature_ability_activation_runtime_dependencies, loyalty_activation_token_runtime_dependencies
    from ..rules.gift_occurrence import gift_observer_runtime_dependencies
    from ..rules.nonmana_activation_copy import nonmana_activation_copy_runtime_dependencies

    required = set()
    required.update(ninjutsu_activation_trigger_dependencies(program, subscriptions))
    from ..rules.creature_ability_activation import artifact_activation_dependencies

    required.update(artifact_activation_dependencies(program, subscriptions))
    required.update(creature_ability_activation_runtime_dependencies(program, subscriptions))
    required.update(loyalty_activation_token_runtime_dependencies(program, subscriptions))
    required.update(gift_observer_runtime_dependencies(program, subscriptions))
    required.update(nonmana_activation_copy_runtime_dependencies(program, subscriptions))
    return required


def _collect_action_and_combat_event_dependencies(program, subscriptions, required):
    from ..counter_placement_event_model import counter_placement_event_dependencies
    from ..rules.counter_threshold_reset import counter_threshold_runtime_dependencies
    from ..player_result_events import player_result_runtime_dependencies
    from ..rules.spell_cast_events import spell_cast_event_runtime_dependencies
    from ..rules.event_subscriptions import (
        entrant_land_advantage_runtime_dependencies,
        graveyard_creature_transition_runtime_dependencies,
        legendary_play_draw_life_dependencies,
        opponent_attack_draw_cast_runtime_dependencies,
        physical_card_play_runtime_dependencies,
    )
    from ..rules.library_creature_arrival import owned_land_arrival_program_dependencies
    from ..rules.event_player_result_shapes import noncombat_opponent_draw_dependencies
    from ..rules.night_shift_dice import night_shift_runtime_dependencies
    from ..rules.retained_die_roll import retained_dice_runtime_dependencies
    from ..rules.active_turn_second_action import active_turn_second_action_runtime_dependencies
    from ..rules.one_or_more_combat_proliferate import program_dependencies as combat_proliferate_dependencies
    from ..rules.linked_play_damage import observer_dependencies
    from ..rules.noncombat_damage_impulse import program_dependencies as noncombat_impulse_dependencies
    from ..rules.combat_hit_results import dependencies as hit_dependencies
    from ..rules.noncast_entry_illusion_copy import program_dependencies as noncast_illusion_copy_dependencies
    from ..rules.opponent_library_shuffle import opponent_shuffle_runtime_dependencies
    from ..rules.opponent_library_search import opponent_library_search_runtime_dependencies
    from ..rules.sacrifice_lesser_return import program_dependencies as sacrifice_lesser_return_dependencies
    from ..rules.hero_exile_batch import hero_exile_batch_program_dependencies
    from ..rules.opposing_end_step_advantage import opposing_end_step_runtime_dependencies
    from ..rules.loyalty_permission_programs import loyalty_absence_dependencies
    from ..rules.effect_node_capabilities import main_phase_extra_combat_program_dependencies

    required.update(observer_dependencies(program))
    required.update(combat_proliferate_dependencies(program))
    required.update(active_turn_second_action_runtime_dependencies(program))
    required.update(retained_dice_runtime_dependencies(program))
    required.update(night_shift_runtime_dependencies(program))
    required.update(counter_placement_event_dependencies(program, subscriptions))
    required.update(counter_threshold_runtime_dependencies(program, subscriptions))
    required.update(player_result_runtime_dependencies(program, subscriptions))
    required.update(noncombat_opponent_draw_dependencies(program))
    required.update(noncombat_impulse_dependencies(program))
    required.update(hit_dependencies(program))
    required.update(spell_cast_event_runtime_dependencies(program, subscriptions))
    required.update(noncast_illusion_copy_dependencies(program))
    required.update(opponent_shuffle_runtime_dependencies(program))
    required.update(opponent_library_search_runtime_dependencies(program))
    required.update(physical_card_play_runtime_dependencies(program))
    required.update(legendary_play_draw_life_dependencies(program))
    required.update(graveyard_creature_transition_runtime_dependencies(program, subscriptions))
    required.update(sacrifice_lesser_return_dependencies(program))
    required.update(owned_land_arrival_program_dependencies(program))
    required.update(hero_exile_batch_program_dependencies(program))
    required.update(opponent_attack_draw_cast_runtime_dependencies(program, subscriptions))
    required.update(opposing_end_step_runtime_dependencies(program))
    required.update(loyalty_absence_dependencies(program))
    required.update(entrant_land_advantage_runtime_dependencies(program))
    required.update(main_phase_extra_combat_program_dependencies(program))


def _collect_remaining_event_dependencies(program, subscriptions, required):
    from ..rules.transform_capability_shapes import PERMANENT_TRANSFORM_CAPABILITY_ID
    from ..transform_timestamp_model import TRANSFORM_EVENT
    from ..rules.event_subscriptions import (
        commander_intervening_runtime_dependencies,
        greatest_artifact_upkeep_runtime_dependencies,
        older_source_end_step_return_dependencies,
    )
    from ..rules.attached_greatest_power_condition import attached_greatest_power_runtime_dependencies
    from ..rules.attached_attack_power_unblockable import attached_attack_power_runtime_dependencies
    from ..rules.named_creature_entry_condition import named_creature_entry_runtime_dependencies
    from ..rules.attached_temporary_control import attached_temporary_control_runtime_dependencies
    from ..rules.announced_x_damage_hand_cast import announced_x_damage_hand_cast_program_dependencies
    from ..rules.source_upkeep_handoff import source_control_or_conversion_runtime_dependencies
    from ..rules.entrant_name_absence import entrant_name_absence_runtime_dependencies
    from ..rules.entry_permanent_results import other_subtype_entry_counter_runtime_dependencies
    from ..rules.attached_player_draw import attached_draw_dependencies
    from ..rules.enlist_shapes import enlist_scry_dependencies
    from ..rules.defended_attack_draw import defended_attack_draw_runtime_dependencies
    from ..rules.attack_batches import other_attack_draw_program_dependencies
    from ..rules.monarch_transition import fight_monarch_program_dependencies, monarch_became_runtime_dependencies
    from ..rules.monarch_capability_shapes import opponent_monarch_upkeep_dependencies
    from ..rules.opponent_library_exile_triggers import library_exile_trigger_runtime_dependencies
    from ..rules.opposing_owner_entry_life import opposing_graveyard_life_runtime_dependencies, opposing_owner_entry_runtime_dependencies
    from ..rules.trigger_source_information import tapped_draw_damage_runtime_dependencies
    from ..rules.subtype_damage_controller import subtype_damage_program_dependencies
    from ..rules.source_power_opponent_damage import source_power_opponent_damage_program_dependencies
    from ..rules.source_blocked_combat import source_blocked_combat_runtime_dependencies
    from ..rules.target_announcements import source_attack_or_spell_target_runtime_dependencies, target_announcing_player_damage_dependencies
    from ..rules.exile_origin_creature_counters import exile_origin_counter_runtime_dependencies
    from ..rules.event_player_result_shapes import opponent_creature_entry_loss_runtime_dependencies
    from ..rules.controlled_spell_counter import controlled_spell_counter_runtime_dependencies
    from ..rules.attacked_player_life import grouped_opponent_attack_life_program_dependencies
    from ..rules.second_main_tapped_hand_entry import second_main_tapped_hand_entry_program_dependencies
    from ..rules.owned_commander_occurrences import owned_commander_occurrence_dependencies
    from ..saga_lifecycle import final_saga_chapter_runtime_dependencies

    required.update(attached_greatest_power_runtime_dependencies(program))
    required.update(attached_attack_power_runtime_dependencies(program))
    required.update(named_creature_entry_runtime_dependencies(program))
    required.update(attached_temporary_control_runtime_dependencies(program))
    required.update(announced_x_damage_hand_cast_program_dependencies(program))
    required.update(source_control_or_conversion_runtime_dependencies(program))
    from ..rules.clash import clash_runtime_dependencies
    required.update(clash_runtime_dependencies(program))
    from ..rules.stack_target_change_shapes import greatest_reveal_target_change_dependencies
    required.update(greatest_reveal_target_change_dependencies(program))
    required.update(_hand_cast_event_requirements(program))
    required.update(entrant_name_absence_runtime_dependencies(program))
    required.update(other_subtype_entry_counter_runtime_dependencies(program))
    required.update(attached_draw_dependencies(program))
    required.update(enlist_scry_dependencies(program))
    defended_attack_draw = defended_attack_draw_runtime_dependencies(program)
    required.update(defended_attack_draw)
    required.update(other_attack_draw_program_dependencies(program))
    required.update(monarch_became_runtime_dependencies(program))
    required.update(fight_monarch_program_dependencies(program))
    from ..rules.monarch_capability_shapes import controller_monarch_upkeep_dependencies
    required.update(controller_monarch_upkeep_dependencies(program))
    required.update(opponent_monarch_upkeep_dependencies(program))
    required.update(_subscription_observer_requirements(program, subscriptions))
    grouped_attack_life = grouped_opponent_attack_life_program_dependencies(program)
    required.update(grouped_attack_life)
    if not (defended_attack_draw or grouped_attack_life):
        required.update(library_exile_trigger_runtime_dependencies(program))
    required.update(opposing_owner_entry_runtime_dependencies(program))
    required.update(opposing_graveyard_life_runtime_dependencies(program))
    required.update(tapped_draw_damage_runtime_dependencies(program))
    required.update(second_main_tapped_hand_entry_program_dependencies(program))
    required.update(subtype_damage_program_dependencies(program))
    required.update(source_power_opponent_damage_program_dependencies(program))
    required.update(source_blocked_combat_runtime_dependencies(program))
    required.update(source_attack_or_spell_target_runtime_dependencies(program))
    from ..rules.target_announcements import announcing_controller_destroy_program_dependencies
    required.update(announcing_controller_destroy_program_dependencies(program))
    required.update(target_announcing_player_damage_dependencies(program))
    required.update(exile_origin_counter_runtime_dependencies(program))
    required.update(opponent_creature_entry_loss_runtime_dependencies(program))
    required.update(controlled_spell_counter_runtime_dependencies(program, subscriptions))
    required.update(owned_commander_occurrence_dependencies(program, subscriptions))
    required.update(final_saga_chapter_runtime_dependencies(program, subscriptions))
    if program.event == TRANSFORM_EVENT or (
        subscriptions is not None and subscriptions.subscription_for(TRANSFORM_EVENT) is not None
    ):
        required.add(PERMANENT_TRANSFORM_CAPABILITY_ID)
    if program.event == LAND_PLAY_EVENT or (
        subscriptions is not None and subscriptions.subscription_for(LAND_PLAY_EVENT) is not None
    ):
        required.add('trigger.event.normalized_public_action')
    _collect_shared_subscription_dependencies(program, subscriptions, required)
    required.update(upkeep_hand_runtime_dependencies(program), dungeon_completion_dependencies(program, subscriptions))
    from ..source_damage_death import opposing_death_draw_dependencies
    required.update(opposing_death_draw_dependencies(program))
    required.update(commander_intervening_runtime_dependencies(program))
    required.update(controller_keyword_absence_runtime_dependencies(program))
    required.update(greatest_artifact_upkeep_runtime_dependencies(program))
    required.update(older_source_end_step_return_dependencies(program))
    from ..rules.command_source_triggers import command_upkeep_runtime_dependencies
    required.update(command_upkeep_runtime_dependencies(program))
    required.update(death_keyword_absence_runtime_dependencies(program))
    required.update(face_transition_event_dependencies(program, subscriptions))


def _event_subscription_runtime_requirements(program):
    """Validate normalized subscriptions and their shared intervening condition."""
    required, blockers = set(), set()
    from ..rules.draw_step_drawing_settlement import draw_step_settlement_program_dependencies
    from ..rules.chosen_opponent_hand_surplus import program_dependencies as chosen_opponent_hand_surplus_dependencies
    try:
        required.update(draw_step_settlement_program_dependencies(program))
        required.update(chosen_opponent_hand_surplus_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_draw_step_settlement:invalid:{exc}')
    try:
        subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
        _collect_action_and_combat_event_dependencies(program, subscriptions, required)
        _collect_remaining_event_dependencies(program, subscriptions, required)
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_event_subscriptions:invalid:{exc}')
    return required, blockers


def _collect_shared_subscription_dependencies(program, subscriptions, required):
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
    from ..mutate_model import MUTATE_EVENT, MUTATE_CAPABILITY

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


def _normalized_event_condition_requirements(program, required, blockers):
    """Bind immediate event facts and subscriptions before their result queries."""
    from ..rules.saga_lore_reward import saga_lore_reward_program_dependencies

    try:
        required.update(saga_lore_reward_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_saga_lore_reward:invalid:{exc}")
    from ..rules.chosen_color_events import chosen_color_cast_dependencies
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

def collect_bound_result_runtime_requirements(program, required, blockers):
    """Bind exact source and event-backed result contracts."""
    from ..rules.hand_graveyard_land_entry import runtime_dependencies as hand_graveyard_land_dependencies
    from ..rules.squirrel_token_copy import runtime_dependencies as squirrel_copy_dependencies
    from ..rules.cast_history_token_copy import runtime_dependencies as cast_history_copy_dependencies
    from ..rules.yojimbo_target import runtime_dependencies as mixed_tapped_exile_dependencies
    from ..rules.opponent_power_treasure import runtime_dependencies as opponent_power_treasure_dependencies
    from ..rules.opponent_hand_threshold_draw import runtime_dependencies as hand_threshold_draw_dependencies
    from ..rules.monarch_conditions import runtime_dependencies as monarch_condition_dependencies
    from ..rules.monarch_combat_creatures import runtime_dependencies as monarch_combat_dependencies
    from ..rules.attack_reselection import runtime_dependencies as reselection_dependencies
    from ..rules.attack_reselection_batch import runtime_dependencies as reselection_batch_dependencies
    from ..rules.combat_artifact_counter_choice import runtime_dependencies as artifact_counter_choice_dependencies
    from ..rules.paid_attack_counter_results import runtime_dependencies as paid_attack_counter_dependencies
    from ..rules.graveyard_entry_counters import runtime_dependencies as graveyard_entry_counter_dependencies
    from ..rules.connive_capability_shapes import combat_connive_runtime_dependencies
    from ..rules.equipped_combat_damage_effects import (
        equipped_connive_x_program_dependencies,
        equipped_gy_cast_program_dependencies,
    )
    from ..rules.controlled_connive_trigger import runtime_dependencies as controlled_connive_dependencies
    from ..rules.borg_assimilation import runtime_dependencies as borg_assimilation_dependencies
    from ..rules.reveal_until_library_selection_shapes import grouped_assimilation_program_dependencies
    from ..rules.text_box_exchange import runtime_dependencies as text_box_exchange_dependencies
    from ..rules.death_or_exile import runtime_dependencies as death_or_exile_dependencies
    from ..rules.tyvar_elf_loyalty import runtime_dependencies as elf_plus_dependencies
    from ..rules.tyvar_elf_emblem import runtime_dependencies as elf_emblem_dependencies
    from ..rules.attacker_cadet import runtime_dependencies as attacker_cadet_dependencies

    for resolve, name in (
        (hand_graveyard_land_dependencies, "hand_graveyard_land"),
        (squirrel_copy_dependencies, "squirrel_token_copy"),
        (cast_history_copy_dependencies, "cast_history_token_copy"),
        (mixed_tapped_exile_dependencies, "mixed_tapped_exile"),
        (opponent_power_treasure_dependencies, "opponent_power_treasure"),
        (hand_threshold_draw_dependencies, "opponent_hand_threshold_draw"),
        (monarch_condition_dependencies, 'monarch_conditions'),
        (monarch_combat_dependencies, 'monarch_combat_creatures'),
        (reselection_dependencies, "reselect_attack"),
        (reselection_batch_dependencies, "reselect_attack_batch"),
        (artifact_counter_choice_dependencies, "combat_artifact_counter_choice"),
        (paid_attack_counter_dependencies, "paid_attack_counter"),
        (graveyard_entry_counter_dependencies, 'graveyard_entry_counters'),
        (combat_connive_runtime_dependencies, "combat_connive"),
        (equipped_connive_x_program_dependencies, "equipped_connive_x"),
        (equipped_gy_cast_program_dependencies, "equipped_gy_cast"),
        (controlled_connive_dependencies, 'controlled_connive_trigger'),
        (borg_assimilation_dependencies, "borg_assimilation"),
        (grouped_assimilation_program_dependencies, "grouped_assimilation"),
        (text_box_exchange_dependencies, "text_box_exchange"),
        (death_or_exile_dependencies, 'death_or_exile'),
        (elf_plus_dependencies, "elf_plus"),
        (elf_emblem_dependencies, "elf_emblem"),
        (attacker_cadet_dependencies, 'attacker_cadet'),
    ):
        try:
            required.update(resolve(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")
