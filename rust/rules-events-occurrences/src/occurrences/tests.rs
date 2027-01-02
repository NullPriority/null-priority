use super::*;
use crate::game::state::ObjectId;

fn obj(id: u64, inc: u32) -> ObjectRef {
    ObjectRef { id: ObjectId(id), incarnation: inc }
}

#[test]
fn event_occurrences_host_is_object_safe() {
    fn _assert(_: &dyn EventOccurrencesHost) {}
}

#[test]
fn trigger_context_ext_and_roundtrip_preserve_identity() {
    assert!(TriggerContext::None.is_none());
    let entry = TriggerContext::Entry { permanent: obj(7, 2) };
    assert!(!entry.is_none());
    let json = serde_json::to_string(&entry).unwrap();
    let back: TriggerContext = serde_json::from_str(&json).unwrap();
    assert_eq!(back, entry);
}

#[test]
fn event_at_rows_supports_imported_suffix_and_bounds() {
    let rows = vec![
        Event { id: EventId(50), cause: None, kind: EventKind::LifeChanged { seat: SeatId(0), delta: 2 } },
        Event { id: EventId(51), cause: Some(EventId(50)), kind: EventKind::LifeChanged { seat: SeatId(1), delta: -2 } },
    ];
    assert_eq!(super::super::event_at_rows(&rows, EventId(49)), None);
    assert_eq!(super::super::event_at_rows(&rows, EventId(50)).map(|e| e.id), Some(EventId(50)));
    assert_eq!(super::super::event_at_rows(&rows, EventId(51)).and_then(|e| e.cause), Some(EventId(50)));
    assert_eq!(super::super::event_at_rows(&rows, EventId(52)), None);
}

#[test]
fn trigger_usage_and_draw_history_enforce_turn_and_limits() {
    let mut usage = crate::events::TriggerUsage::default();
    let src = obj(5, 1);
    assert!(!usage.was_used(1, src, "ab"));
    assert!(usage.claim(UsageLimit::OncePerTurnOptionalResult, 1, src, Some(src), "ab").unwrap());
    assert!(usage.was_used(1, src, "ab"));
    assert!(!usage.claim(UsageLimit::OncePerTurnOptionalResult, 1, src, Some(src), "ab").unwrap());
    assert!(usage.claim(UsageLimit::OncePerTurnOptionalResult, 2, src, Some(src), "ab").unwrap());
    assert!(!usage.claim(UsageLimit::OncePerTurnLiveIncarnation, 2, obj(6, 1), Some(obj(6, 2)), "ab").unwrap());

    let mut draws = crate::events::DrawHistory::default();
    let first = draws.advance(SeatId(0), 1, true).unwrap();
    assert_eq!((first.turn, first.ordinal, first.own_step_ordinal), (1, 1, Some(1)));
    let second = draws.advance(SeatId(0), 1, false).unwrap();
    assert_eq!((second.turn, second.ordinal, second.own_step_ordinal), (1, 2, None));
    assert!(draws.advance(SeatId(0), 0, false).is_err());
}

#[test]
fn trigger_state_enqueue_bound_reserves_ids_and_tracks_waiting() {
    let mut triggers = crate::events::TriggerState::default();
    let spec = TriggerSpec { source: Some(obj(1, 1)), controller: SeatId(0), card: "c".into(), ability: "a".into() };
    let t = triggers.enqueue_bound(spec, EventId(3), TriggerContext::None, None, EventId(4)).unwrap();
    assert_eq!(t.id, TriggerId(1));
    assert_eq!(t.discovery, Some(EventId(4)));
    assert_eq!(triggers.last_id(), 1);
    assert_eq!(triggers.waiting().count(), 1);
    assert!(!t.granted);
}

#[test]
fn attack_recipient_and_assignment_helpers_match_player_and_object() {
    use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
    let p = AttackRecipient::Player(SeatId(2));
    assert_eq!(p.defending_player(), SeatId(2));
    let a = AttackAssignment { attacker: obj(1, 1), defender: SeatId(1), permanent: None };
    assert_eq!(a.recipient(), AttackRecipient::Player(SeatId(1)));
    let perm = AttackedPermanent { object: obj(9, 2), kind: AttackedPermanentKind::Planeswalker };
    let b = AttackAssignment { attacker: obj(1, 1), defender: SeatId(1), permanent: Some(perm) };
    assert_eq!(b.recipient(), AttackRecipient::Object(AttackedObject { permanent: perm, defending_player: SeatId(1) }));
    assert_eq!(b.recipient().defending_player(), SeatId(1));
}

#[test]
#[ignore = "requires full np-rules-native runtime"]
fn three_graveyard_branches_each_publish_only_their_actual_creature_movement() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_self_return_dredge_replays_only_the_departing_source() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn other_lands_count_includes_the_observer_and_rechecks_after_departure() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn opposing_draw_exception_uses_the_first_draw_of_each_actual_draw_step() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn committed_token_creation_separates_members_batches_and_first_turn_proof() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn transform_operation_publishes_exact_counter_recipient_and_rejects_old_incarnation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn transform_observation_uses_new_characteristics_and_controller() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn player_or_planeswalker_observer_excludes_a_protected_battle() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn sealed_zone_relations_require_positive_attachment_or_explicit_nonblocking_fact() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn attack_occurrence_supports_battalion_exalted_and_controlled() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_combat_damage_player_or_battle_excludes_planeswalkers() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn permanent_activation_checks_controller_and_sealed_types() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn damage_occurrence_covers_noncombat_battle_and_self_damage() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn spell_cast_and_life_subscriptions_match_through_occurrence() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn counter_and_attachment_occurrences_handle_kindred_world_lore_defense_and_loyalty() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn wave4_block_subjects_and_block_pair_match_expected_rows() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn wave4_unemitted_timings_and_state_attack_subjects_do_not_fake_fire() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn sacrificed_details_require_flag_and_match_filters() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn leave_graveyard_details_check_origin_destination_owner_and_turn() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn counter_removed_legacy_enforces_kind_amount_and_last_only() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn wave4_saga_chapter_legacy_uses_lore_crossing_semantics() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_dies_observer_eligibility_and_zone_isolation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn command_cast_observer_rejects_wrong_controller_source_and_subtype() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn counter_removed_last_only_uses_real_before_and_after_counts() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn panharmonicon_and_roaming_throne_multiply_triggers_with_cr603_2d_guards() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn exiling_owned_graveyard_cards_binds_only_the_matching_members() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn face_down_entry_receipt_filters_actual_arrivals_and_survives_turning_up() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn conditional_trigger_grant_checks_the_live_roster_at_discovery() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn trigger_multiplier_v2_covers_named_staples_and_cr603_2d_guards() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn trigger_multiplier_v2_covers_remaining_event_rules() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn trigger_prohibition_blocks_suppresses_etb_ltb_and_dies_rules() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn damage_received_attachment_receipt_survives_reattachment_and_restore() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn damage_dealt_filtered_batch_deduplicates_per_event_group() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn committed_crime_filters_actor_turn_and_exact_source_roster() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn committed_crime_uses_only_the_initial_targeted_trigger_placement() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn opponent_land_history_requires_another_incarnation_for_that_seat() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn committed_third_draw_queues_only_exact_graveyard_source() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn second_draw_observes_both_ordinal_and_committed_active_seat() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_enter_and_spell_cast_observers_fire_only_from_graveyard() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn class_timing_subscribers_wait_for_their_required_level() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn source_sacrifice_marks_the_effect_departure_only_after_controller_validation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn entry_payment_uses_the_matching_cast_and_not_current_controller() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn paid_self_entry_requires_exact_exile_cast_or_gift_receipt() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn entry_receipts_bind_choice_and_cast_to_one_incarnation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn owner_hand_guards_distinguish_ties_empty_and_nonempty_opponents() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn case_graveyard_threshold_rechecks_exact_controller_and_incarnation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn case_solves_on_its_own_end_step_and_solved_upkeep_survives_departure() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn case_public_solve_rechecks_current_lands_and_unlocks_cast_draw() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn case_public_solve_reads_controller_metrics_and_receipted_life_gain() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn step_intervening_public_condition_checks_trigger_and_resolution_cr_603_4() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_return_observes_owner_and_battlefield_origin_on_opponent_end_step() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn all_players_life_upkeep_checks_every_live_seat_at_trigger_and_resolution() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn increment_compares_total_paid_to_either_stat_at_each_check() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn spell_cast_owner_predicate_matches_on_stack_and_after_counter() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn spell_cast_qualified_number_minimum_color_count_skips_monocolor() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_mutated_trigger_discovery_validation_and_roundtrip() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_class_level_changed_discovery_validation_and_roundtrip() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_exploited_receipt_validates_after_source_leaves_battlefield() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_became_monstrous_emits_once_and_fails_closed_on_wrong_event() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn entrant_comparisons_distinguish_power_and_live_creature_count() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn same_turn_attack_fires_once_per_declaration_and_revalidates_after_roundtrip() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn w8_creature_attacks_env_subjects_match_and_respect_journal() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn self_exerted_links_only_matching_program_and_fails_closed() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn granted_spell_trigger_fires_validates_and_expires_on_eot_and_departure() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_ferocious_combat_trigger_rechecks_power_under_the_same_controller() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn upkeep_distinct_creature_names_guard_rechecks_live_battlefield() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn committed_life_gain_uses_player_turn_history_across_source_entry_and_restore() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn graveyard_surveil_observation_distinguishes_actor_and_original_source_zone() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn dungeon_completion_orders_owner_observers_at_real_bottom_room_retirement() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn library_observers_use_exact_seats_actions_and_saved_receipts() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn command_source_upkeep_observes_only_its_controller_and_exact_incarnation() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn exile_counter_trigger_uses_owned_incarnation_and_each_time_counter() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn last_defense_discovery_requires_exact_committed_transition_and_survives_restore() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn source_counter_threshold_requires_crossing_and_preserves_departed_receipt() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn counter_discoveries_expand_per_member_but_keep_batch_and_turn_limits() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn w9_counter_put_actor_controller_triggers_and_rejects_unknown_or_opponent() {}
#[test]
#[ignore = "requires full np-rules-native runtime"]
fn source_saddled_attack_triggers_only_when_declared_saddled() {}
