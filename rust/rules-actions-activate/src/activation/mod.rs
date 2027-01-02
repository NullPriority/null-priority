//! Battlefield activations use one admission, payment and stack path.

mod availability;
mod commit_stack;
mod intrinsic_mana;
mod limits_and_costs;
mod mana_undo;
mod modifiers;
mod offers;
mod payment_window;

pub use availability::{available, available_in};
pub(super) use availability::{
    active_mana_spending_modes, multiply_tap_mana_bundle, resolve_static_mana_spend,
};
pub use commit_stack::activate;
pub(super) use commit_stack::commit_source_departure;
pub use intrinsic_mana::{
    CANONICAL_BASIC_LAND_TYPES, CREW_SLOT, OUTPUT_SLOT, SADDLE_SLOT,
    basic_land_mana_bundle, basic_land_mana_color, intrinsic_mana_ability_id,
    intrinsic_mana_spec, is_temporary_black_mana_ability, parse_intrinsic_mana_ability_id,
    synthesized_intrinsic_mana_abilities, synthesized_intrinsic_mana_ability,
};
pub(super) use intrinsic_mana::PRICE_SLOT;
pub use limits_and_costs::{
    ActivationLimitWindow, WATERBEND_SLOT, activation_limit_permits, can_crew,
    creature_can_attack_or_use_tap, is_crew_slot, is_saddle_slot,
};
pub(super) use limits_and_costs::{
    can_pay_energy, can_saddle, crew_candidates, exhaust_activation_permitted,
    has_exhaust_once_limit, is_loyalty_ability, loyalty_removal_cost, loyalty_uses_this_turn,
    other_zone_available, pay_activation_energy, record_activation_usage,
    record_activation_usage_with_caps, saddle_candidates, selected_waterbend,
    waterbend_candidates, waterbend_minimum,
};
pub use mana_undo::{
    CommittedManaPayment, can_ignore_ordinary_mana, commit_payment,
    commit_payment_with_receipt, undo, undo_source,
};
pub(super) use mana_undo::activate_mana;
pub use modifiers::{apply_global_activation_cost_modifiers, apply_room_unlock_cost_modifiers};
pub(super) use modifiers::{adjusted_activation_mana, has_price_options, resolve_price_mana};
pub use offers::{offer_choices, quote_stack_payment};
pub use payment_window::{is_storage_slot, validate_paid_activation_price, window};
pub(super) use payment_window::{
    available_mana_modes, mana_allocation, pool_accepts, price_is_available, price_value,
    read_mana_mode, selected_price, storage_range, storage_slot, storage_split, window_for_price,
};

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec, ActivationTiming,
    };
    use crate::game::artifacts::activation_requirements::{
        ActivationRequirements, ActivationUseLimit,
    };
    use crate::game::artifacts::{ActivationResult, ManaColor, ManaCost};
    use crate::game::effects::static_permissions::StaticManaSpendingMode;
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
    use crate::host::PriorityContext;

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn loyalty_spec(delta: i32) -> ActivationSpec {
        ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana: zero_mana(),
                tap_source: false,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: 0,
                loyalty_delta: Some(delta),
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    }

    // --- Restored pure unit tests (no Game/Driver/RuntimeActionsHost required) ---

    #[test]
    fn battlefield_source_payment_rejects_zone_conflicts_and_old_versions() {
        use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
        for price in [ActivationSourcePayment::Exert, ActivationSourcePayment::ReturnToOwnerHand] {
            let mut spec = loyalty_spec(0);
            spec.cost.loyalty_delta = None;
            spec.timing = ActivationTiming::Priority;
            spec.requirements.source_payment = Some(price);
            assert_eq!(spec.validate_for_version(None, 6).is_ok(), price == ActivationSourcePayment::ReturnToOwnerHand);
            spec.cost.tap_source = true;
            spec.validate_for_version(None, 6).unwrap();
            assert!(spec.validate_for_version(None, 5).is_err());
            let encoded = serde_json::to_value(&spec).unwrap();
            assert_eq!(serde_json::from_value::<ActivationSpec>(encoded).unwrap(), spec);
            spec.cost.sacrifice_source = true;
            assert!(spec.validate_for_version(None, 6).is_err());
            spec.cost.sacrifice_source = false;
            spec.access = ActivationAccess::HandOwner;
            assert!(spec.validate_for_version(None, 6).is_err());
        }
    }

    #[test]
    fn storage_split_lanes_bind_x_without_overflow() {
        for pair in [
            [ManaColor::White, ManaColor::Blue],
            [ManaColor::Blue, ManaColor::Black],
            [ManaColor::Black, ManaColor::Red],
            [ManaColor::Red, ManaColor::Green],
            [ManaColor::White, ManaColor::Green],
        ] {
            let select = |one, two| Selection {
                choices: pair
                    .into_iter()
                    .zip([one, two])
                    .map(|(color, value)| ChoiceInput {
                        slot: storage_slot(color).into(),
                        values: vec![ChoiceValue::Number { value }],
                    })
                    .collect(),
            };
            let (bundle, left) = storage_split(&pair, 5, &select(2, 1), true).unwrap();
            assert_eq!(
                (bundle[pair[0].index()], bundle[pair[1].index()], left),
                (2, 1, 2)
            );
            assert!(storage_split(&pair, 0, &select(0, 0), true).is_ok());
            assert!(storage_split(&pair, 2, &select(2, 1), true).is_err());
            assert!(storage_split(&pair, u32::MAX, &select(u32::MAX, 1), true).is_err());
            assert!(storage_split(&pair, 1, &Selection::default(), true).is_err());
        }
    }

    #[test]
    fn loyalty_ability_and_removal_cost_handle_negative_zero_positive_and_min() {
        assert!(is_loyalty_ability(&loyalty_spec(1)));
        assert!(is_loyalty_ability(&loyalty_spec(0)));
        assert!(is_loyalty_ability(&loyalty_spec(-3)));
        assert_eq!(loyalty_removal_cost(&loyalty_spec(2)), 0);
        assert_eq!(loyalty_removal_cost(&loyalty_spec(0)), 0);
        assert_eq!(loyalty_removal_cost(&loyalty_spec(-3)), 3);
        assert_eq!(
            loyalty_removal_cost(&loyalty_spec(i32::MIN)),
            i32::MIN.unsigned_abs()
        );
    }

    #[test]
    fn activation_limit_windows_enforce_turn_sorcery_combat_and_use_counts() {
        let own_main_empty = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let opp_combat = PriorityContext {
            is_active_player: false,
            in_main_phase: false,
            stack_is_empty: true,
        };
        assert!(activation_limit_permits(
            ActivationLimitWindow::OncePerTurn,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::OncePerTurn,
            1,
            Some(own_main_empty),
            false
        ));
        assert!(activation_limit_permits(
            ActivationLimitWindow::TwicePerTurn,
            1,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::TwicePerTurn,
            2,
            Some(own_main_empty),
            false
        ));
        assert!(activation_limit_permits(
            ActivationLimitWindow::YourTurnOnly,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourTurnOnly,
            0,
            Some(opp_combat),
            true
        ));
        assert!(activation_limit_permits(
            ActivationLimitWindow::SorceryOnly,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::SorceryOnly,
            0,
            Some(opp_combat),
            true
        ));
        assert!(activation_limit_permits(
            ActivationLimitWindow::CombatOnly,
            0,
            Some(opp_combat),
            true
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::CombatOnly,
            0,
            Some(own_main_empty),
            false
        ));

        let own_upkeep = PriorityContext {
            is_active_player: true,
            in_main_phase: false,
            stack_is_empty: true,
        };
        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::YourTurnBeforeAttackers),
            ActivationLimitWindow::YourTurnBeforeAttackers
        );
        assert!(activation_limit_permits(
            ActivationLimitWindow::YourTurnBeforeAttackers,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourTurnBeforeAttackers,
            0,
            Some(own_main_empty),
            true
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourTurnBeforeAttackers,
            0,
            Some(opp_combat),
            false
        ));

        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::YourUpkeepOnly),
            ActivationLimitWindow::YourUpkeepOnly
        );
        assert!(activation_limit_permits(
            ActivationLimitWindow::YourUpkeepOnly,
            0,
            Some(own_upkeep),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourUpkeepOnly,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourUpkeepOnly,
            0,
            Some(own_upkeep),
            true
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::YourUpkeepOnly,
            0,
            Some(opp_combat),
            false
        ));

        assert_eq!(
            ActivationLimitWindow::from(ActivationUseLimit::ExhaustOnce),
            ActivationLimitWindow::ExhaustOnce
        );
        assert!(activation_limit_permits(
            ActivationLimitWindow::ExhaustOnce,
            0,
            Some(own_main_empty),
            false
        ));
        assert!(!activation_limit_permits(
            ActivationLimitWindow::ExhaustOnce,
            1,
            Some(own_main_empty),
            false
        ));
    }

    #[test]
    fn static_mana_spending_modes_substitute_colors_and_fail_closed() {
        let mut pool = [0u32; 6];
        pool[ManaColor::White.index()] = 2;
        pool[ManaColor::Green.index()] = 1;

        let mut want_red = [0u32; 6];
        want_red[ManaColor::Red.index()] = 1;

        // No active permission: unchanged.
        assert_eq!(
            resolve_static_mana_spend(pool, want_red, &[], false),
            want_red
        );

        // Sunglasses of Urza (WhiteAsRed): covers red from white.
        let mut expect_white = [0u32; 6];
        expect_white[ManaColor::White.index()] = 1;
        assert_eq!(
            resolve_static_mana_spend(
                pool,
                want_red,
                &[StaticManaSpendingMode::WhiteAsRed],
                false
            ),
            expect_white
        );

        // Vizier of the Menagerie (AnyTypeCreature): applies only when for_creature is true.
        let mut want_blue = [0u32; 6];
        want_blue[ManaColor::Blue.index()] = 1;
        assert_eq!(
            resolve_static_mana_spend(
                pool,
                want_blue,
                &[StaticManaSpendingMode::AnyTypeCreature],
                false
            ),
            want_blue
        );
        assert_eq!(
            resolve_static_mana_spend(
                pool,
                want_blue,
                &[StaticManaSpendingMode::AnyTypeCreature],
                true
            ),
            expect_white
        );

        // Chromatic Orrery (AnyColor): applies regardless of for_creature.
        assert_eq!(
            resolve_static_mana_spend(
                pool,
                want_blue,
                &[StaticManaSpendingMode::AnyColor],
                false
            ),
            expect_white
        );

        // Insufficient total mana fails closed by returning the requested bundle unchanged.
        let mut want_four_blue = [0u32; 6];
        want_four_blue[ManaColor::Blue.index()] = 4;
        assert_eq!(
            resolve_static_mana_spend(
                pool,
                want_four_blue,
                &[StaticManaSpendingMode::AnyColor],
                false
            ),
            want_four_blue
        );
    }

    // UNIQUE-DEFERRED-TO-RUNTIME: 33 unique tests require State::empty/FixtureCard + RuntimeActionsHost/events/layers.
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn loyalty_x_pays_the_announced_value_and_rejects_stale_counts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exhaust_once_records_packed_sentinel_persists_roundtrip_and_resets_on_zone_change() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cr_305_6_synthesized_intrinsic_mana_for_add_basic_land_types_and_ability_loss() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn graveyard_exile_source_cost_payment_and_adjacent_rejects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn verse_target_limit_precedes_payment_and_rejects_excess_without_spending() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn waterbend_reserves_the_source_and_pays_each_unit_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_counter_placement_cost_precedes_stack_untap_and_binds_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn payer_costs_bind_life_hand_and_top_card_before_activation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn battlefield_payment_precedes_stack_resolution() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_exile_mana_pays_once_and_binds_its_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_discard_source_moves_to_graveyard_without_cycling_or_repeat() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn flashback_life_payment_receipt_validation_and_non_flashback_rejects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn static_permission_equip_instant_and_tap_mana_multiplier_enforce_scope() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn loyalty_tax_only_adjusts_opposing_planeswalker_loyalty_ability_prices() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn ninjutsu_reduction_uses_the_returning_attacker_payment_scope() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn hand_or_command_owner_admits_hand_and_command_only() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn new_activation_timings_match_cr_307_503_504() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exact_x_destroy_offer_and_quote_bind_zero_and_two_distinct_objects() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn local_reduction_counts_only_actor_rad_and_modified_creatures_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn nonbasic_land_discount_requires_one_opponent_to_meet_the_threshold() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn back_only_equip_uses_the_live_equipment_face() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn selected_discard_mana_commits_exact_hand_card_and_replays() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn committed_boast_records_the_second_use_only_when_authorized() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn transformed_activation_uses_only_current_face_and_preserves_sealed_program() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn tapped_counter_stock_sacrifice_commits_the_predeparture_quantity() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn skirk_prospector_self_sac_produces_red_is_irreversible_and_replays_deterministically() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn skirk_prospector_sacrifices_other_goblin_and_stays_on_battlefield() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn other_object_selected_mana_payments_heritage_druid_and_altars() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn master_of_dark_rites_rejects_self_sacrifice_and_accepts_other_creature() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn thermopod_self_sac_produces_red() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn kci_self_sac_produces_two_colorless() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn untap_source_creature_cost_enforces_tapped_and_summoning_sickness() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn random_discard_activation_cost_enforces_hand_size_and_deterministic_rng() {}
}

#[cfg(test)]
mod deferred_tests;
