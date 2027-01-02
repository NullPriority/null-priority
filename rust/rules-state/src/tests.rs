//! Unit test suite stub for `state/tests.rs`.
//!
//! The 29 tests below exercise full `np-rules-native` (`Game`, `Viewer`,
//! `events::*`, `scheduler::*`) and remain in `rules-runtime/src/game/state/tests.rs`
//! until parent wiring connects `np-rules-state` back into `np-rules-native`.
use crate::ext_prelude::*;
use super::{GameConfig, SeatId, State};

pub(super) fn match_state(seed: u64, seats: usize) -> State {
    State::empty(
        "native-state-test".into(),
        seed,
        SeatId(0),
        GameConfig::default(),
        (0..seats).map(|seat| (format!("player-{seat}"), 40)),
    )
    .unwrap()
}

#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn commander_choices_are_incarnation_local_and_control_is_not_a_zone_change() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn named_streams_and_order_resume_exactly_after_snapshot_roundtrip() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn failed_move_and_simultaneous_elimination_leave_exact_liveness_and_custody() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn native_concession_freezes_departed_life_and_restores_the_exact_total() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn control_history_uses_the_acquiring_players_turns_and_retires_on_movement() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn archival_unknown_fields_roundtrip_losslessly_and_cannot_execute() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn setup_delegates_deck_admission_and_restore_requires_the_same_catalog() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn direct_hand_library_movement_cannot_reuse_a_declined_commander_choice() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn unsupported_commander_draw_or_hand_return_preflights_the_whole_operation() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn a_library_shuffle_ends_positional_knowledge_even_if_the_singleton_stays_on_top() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn reattachment_and_departure_keep_exact_reciprocal_edges() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn cessation_removes_token_membership_without_movement_or_rng() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn paired_counters_and_mana_overflow_commit_atomically() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn late_transaction_error_restores_prefix_state_and_same_command() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn unwinding_transaction_restores_owned_and_causal_history() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn exact_reversible_mana_undo_removes_only_the_last_bound_production() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn card_store_handoff_shares_rows_and_single_land_movement_forks_only_its_row() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn card_store_preserves_hidden_and_ceased_occurrences_in_sibling_states() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn restricted_mana_pays_only_the_named_tier_and_failed_spends_leave_rows_unchanged() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn stale_counter_batch_keeps_the_original_amount_on_every_subject() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn upkeep_accepts_a_later_occurrence_in_the_same_turn_and_restores_its_predecessor() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn permanent_counter_stamp_reflects_latest_placement_and_survives_partial_removal() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn snow_attribution_survives_a_mixed_ordinary_balance_until_its_exact_lot_is_spent() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn all_five_face_down_forms_enforce_metadata_ward_costs_and_install_rules() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn exile_designations_madness_foretell_plot_enforce_orientation_and_turn_timing() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn linked_exile_validates_schema_v6_and_scoped_draining() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn player_counters_poison_energy_exp_rad_track_timestamps_under_v6() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn goad_expiry_tracks_independent_goaders_and_survives_snapshot_roundtrip() {}
#[test]
#[ignore = "requires full np-rules-native runtime (Game, Viewer, events, scheduler)"]
fn schema_below_six_returns_state_error_unsupported_on_v6_object_forms() {}
