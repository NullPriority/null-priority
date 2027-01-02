//! History-count v2, wave 5a/7/9, and public-condition tests.

use super::*;
use serde_json::json;

#[test]
fn lowers_history_count_condition_hq_version_2_with_optional_null_origin() {
    let v2_no_origin = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 2,
            "relation": "controller",
            "event": "player_gained_life",
            "reduction": "sum_amount",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    let expected = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    };
    assert_eq!(lower_public_condition(&v2_no_origin, 6).unwrap(), expected);

    let v2_null_origin = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 2,
            "origin": null,
            "relation": "controller",
            "event": "player_gained_life",
            "reduction": "sum_amount",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert_eq!(lower_public_condition(&v2_null_origin, 6).unwrap(), expected);

    let v2_non_null_origin = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 2,
            "origin": "hand",
            "relation": "controller",
            "event": "player_gained_life",
            "reduction": "sum_amount",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&v2_non_null_origin, 6).is_err());

    let v1_null_origin = json!({
        "schema_version": 1,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "origin": null,
            "relation": "controller",
            "event": "player_gained_life",
            "reduction": "sum_amount",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&v1_null_origin, 6).is_err());

    let v2_unmapped_types_any = json!({
        "schema_version": 1,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 2,
            "origin": null,
            "relation": "controller",
            "event": "spell_cast",
            "reduction": "count",
            "types_all": [],
            "types_any": ["artifact"],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&v2_unmapped_types_any, 6).is_err());
}

#[test]
fn lowers_enchanted_only_source_matches_query_condition() {
    let enchanted_only = json!({
        "schema_version": 2,
        "kind": "source_matches_query",
        "amount": null,
        "counter_name": null,
        "quantity": null,
        "predicate": {
            "zones": ["battlefield"],
            "state_predicate": {
                "enchanted": true,
                "entered_this_turn": false,
                "equipped": null,
                "tapped": null
            }
        }
    });
    assert!(is_enchanted_only_battlefield_query(&enchanted_only["predicate"]));
    let expected = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Source,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                enchanted: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(lower_public_condition(&enchanted_only, 6).unwrap(), expected);

    let enchanted_false = json!({
        "schema_version": 2,
        "kind": "source_matches_query",
        "amount": null,
        "counter_name": null,
        "quantity": null,
        "predicate": {
            "zones": ["battlefield"],
            "state_predicate": {
                "enchanted": false
            }
        }
    });
    assert!(!is_enchanted_only_battlefield_query(&enchanted_false["predicate"]));
    let lowered_false = lower_public_condition(&enchanted_false, 6).unwrap();
    assert_eq!(
        lowered_false,
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        }
    );

    let equipped_false = json!({
        "schema_version": 2,
        "kind": "source_matches_query",
        "amount": null,
        "counter_name": null,
        "quantity": null,
        "predicate": {
            "zones": ["battlefield"],
            "state_predicate": {
                "equipped": false
            }
        }
    });
    assert_eq!(
        lower_public_condition(&equipped_false, 6).unwrap(),
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    equipped: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        }
    );

    let tapped_and_enchanted = json!({
        "schema_version": 2,
        "kind": "source_matches_query",
        "amount": null,
        "counter_name": null,
        "quantity": null,
        "predicate": {
            "zones": ["battlefield"],
            "state_predicate": {
                "enchanted": true,
                "tapped": true
            }
        }
    });
    assert!(!is_enchanted_only_battlefield_query(
        &tapped_and_enchanted["predicate"]
    ));
    let lowered_both = lower_public_condition(&tapped_and_enchanted, 6).unwrap();
    assert_eq!(
        lowered_both,
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(true),
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        }
    );
}

#[test]
fn lowers_turn_history_effect_amount_descriptors() {
    let spells_cast = json!({
        "schema_version": 1,
        "kind": "current_turn_spell_count_life",
        "recipient": "controller"
    });
    assert!(lower_amount(&spells_cast, 5).is_err());
    assert_eq!(
        lower_amount(&spells_cast, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );

    let event_caster = json!({
        "schema_version": 1,
        "kind": "current_turn_spell_count_life",
        "recipient": "event_caster"
    });
    assert!(lower_amount(&event_caster, 6).is_err());

    let nonhand = json!({
        "schema_version": 1,
        "kind": "nonhand_spells_cast_this_turn"
    });
    assert!(lower_amount(&nonhand, 5).is_err());
    assert_eq!(
        lower_amount(&nonhand, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::NonhandSpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );
    assert!(
        lower_amount(
            &json!({ "schema_version": 2, "kind": "nonhand_spells_cast_this_turn" }),
            6
        )
        .is_err()
    );
    assert!(
        lower_amount(
            &json!({ "schema_version": 1, "kind": "nonhand_spells_cast_this_turn", "extra": true }),
            6
        )
        .is_err()
    );

    let life_lost = json!({
        "schema_version": 1,
        "kind": "all_player_turn_life_loss_amount"
    });
    assert!(lower_amount(&life_lost, 5).is_err());
    assert_eq!(
        lower_amount(&life_lost, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );
}

#[test]
fn lowers_live_turn_metrics_and_w8_mapped_public_conditions() {
    let attacked = json!({
        "schema_version": 1,
        "metric": "creatures_attacked_this_turn",
        "scope": "controller"
    });
    assert_eq!(
        lower_public_query(&attacked, 6).unwrap().domain,
        QueryDomain::TurnHistory(TurnMetric::CreaturesAttacked {
            scope: ZoneScope::Controller
        })
    );

    let left_gy = json!({
        "schema_version": 1,
        "metric": "cards_left_graveyard_this_turn",
        "scope": "all_players"
    });
    assert_eq!(
        lower_public_query(&left_gy, 6).unwrap().domain,
        QueryDomain::TurnHistory(TurnMetric::CardsLeftGraveyard {
            scope: ZoneScope::AllPlayers
        })
    );

    let sacrificed = json!({
        "schema_version": 1,
        "metric": "permanents_sacrificed_this_turn",
        "scope": "controller"
    });
    assert_eq!(
        lower_public_query(&sacrificed, 6).unwrap().domain,
        QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
            scope: ZoneScope::Controller,
            card_type: None,
        })
    );

    // Keep metrics without runtime receipts/counters fail-closed.
    for metric in ["spells_warped_this_turn", "cards_discarded_this_turn"] {
        assert!(
            lower_public_query(
                &json!({
                    "schema_version": 1,
                    "metric": metric,
                    "scope": "controller"
                }),
                6
            )
            .is_err()
        );
    }

    let left_gy_cond = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "card_left_graveyard",
            "reduction": "count",
            "relation": "controller",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert_eq!(
        lower_public_condition(&left_gy_cond, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsLeftGraveyard {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );

    let sac_artifact_cond = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "permanent_sacrificed",
            "reduction": "count",
            "relation": "controller",
            "types_all": ["artifact"],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert_eq!(
        lower_public_condition(&sac_artifact_cond, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Artifact),
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );

    let tokens_created = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "controller_tokens_created_this_turn",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert!(lower_public_condition(&tokens_created, 5).is_err());
    assert_eq!(
        lower_public_condition(&tokens_created, 6).unwrap(),
        PublicCondition::ControllerCreatedTokenThisTurn
    );

    let legacy_opp_lost = json!({
        "kind": "opponent_lost_life_this_turn",
        "minimum": 2,
        "card_type": null
    });
    assert_eq!(
        lower_public_condition(&legacy_opp_lost, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::Opponent,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        }
    );
}

#[test]
fn lowers_wave_5a_turn_metrics_and_public_conditions() {
    for (fact, expected_metric) in [
        (
            "controls_a_greatest_power_creature",
            TurnMetric::ControlsGreatestPowerCreature,
        ),
        (
            "controller_nonland_permanents_entered_this_turn",
            TurnMetric::PermanentsEntered {
                scope: ZoneScope::Controller,
                card_type: None,
                exclude_lands: true,
            },
        ),
        (
            "controller_artifacts_entered_this_turn",
            TurnMetric::PermanentsEntered {
                scope: ZoneScope::Controller,
                card_type: Some(CardType::Artifact),
                exclude_lands: false,
            },
        ),
    ] {
        let query = json!({
            "schema_version": 1,
            "metric": fact,
            "scope": "controller_zone"
        });
        assert!(lower_public_query(&query, 5).is_err());
        let qty = lower_public_query(&query, 6).unwrap();
        assert_eq!(qty.domain, QueryDomain::TurnHistory(expected_metric.clone()));
        assert_eq!(qty.predicate, ObjectPredicate::default());
        assert_eq!(qty.reduction, QueryReduction::Count);

        let bad_scope = json!({
            "schema_version": 1,
            "metric": fact,
            "scope": "opponent_zone"
        });
        assert!(lower_public_query(&bad_scope, 6).is_err());

        let envelope = json!({
            "amount": 1,
            "counter_name": null,
            "fact": fact,
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_public_condition(&envelope, 5).is_err());
        assert_eq!(
            lower_public_condition(&envelope, 6).unwrap(),
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(expected_metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            }
        );
    }

    for unsupported_fact in [
        "controller_committed_crime_this_turn",
        "controller_completed_a_dungeon",
    ] {
        let query = json!({
            "schema_version": 1,
            "metric": unsupported_fact,
            "scope": "controller_zone"
        });
        assert!(lower_public_query(&query, 6).is_err());
        let envelope = json!({
            "amount": 1,
            "counter_name": null,
            "fact": unsupported_fact,
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        if unsupported_fact == "controller_completed_a_dungeon" {
            // Source condition from Nadaar, Selfless Paladin's static anthem.
            assert_eq!(
                lower_public_condition(&envelope, 6).unwrap(),
                PublicCondition::ControllerCompletedDungeon,
            );
            let mut invalid = envelope.clone();
            invalid["fact_parameter"] = json!("opponent");
            assert!(lower_public_condition(&invalid, 6).is_err());
            invalid["fact_parameter"] = Value::Null;
            invalid["amount"] = json!(2);
            assert!(lower_public_condition(&invalid, 6).is_err());
        } else {
            assert_eq!(unsupported_fact, "controller_committed_crime_this_turn");
            assert!(lower_public_condition(&envelope, 6).is_ok());
            let mut wrong = envelope;
            wrong["amount"] = json!(2);
            assert!(lower_public_condition(&wrong, 6).is_err());
        }
    }

    let source_attacked = json!({
        "amount": 1,
        "counter_name": null,
        "fact": "source_attacked_this_turn",
        "fact_parameter": null,
        "kind": "public_fact_at_least",
        "predicate": null,
        "quantity": null,
        "schema_version": 4
    });
    assert!(lower_public_condition(&source_attacked, 5).is_err());
    assert_eq!(
        lower_public_condition(&source_attacked, 6).unwrap(),
        PublicCondition::SourceAttackedThisTurn
    );

    let creature_numeric = json!({
        "amount": null,
        "counter_name": null,
        "kind": "controller_creature_numeric_exists",
        "predicate": {
            "colorless": null,
            "colors_all": [],
            "colors_any": [],
            "commander": null,
            "controller": null,
            "exclude_ref": "$source.zone_object",
            "excluded_controllers": [],
            "excluded_subtypes": [],
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "keywords_none": [],
            "known_to_actor": null,
            "minimum_color_count": null,
            "numeric_characteristic": {
                "characteristic": "power",
                "comparison": "at_least",
                "value": 4
            },
            "owner": null,
            "state_predicate": null,
            "subtypes_all": [],
            "subtypes_any": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        },
        "quantity": null,
        "schema_version": 5
    });
    assert!(lower_public_condition(&creature_numeric, 5).is_err());
    assert_eq!(
        lower_public_condition(&creature_numeric, 6).unwrap(),
        PublicCondition::ControllerCreatureNumericExists {
            characteristic: EffectiveStat::Power,
            comparison: NumericComparison::AtLeast,
            value: 4,
            exclude_source: true,
        }
    );

    let power_agg = json!({
        "aggregate": {
            "characteristic": "power",
            "controller_relation": "source_controller",
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "reduction": "distinct_count",
            "schema_version": 2
        },
        "amount": 3,
        "counter_name": null,
        "kind": "public_power_aggregate_at_least",
        "schema_version": 9
    });
    assert!(lower_public_condition(&power_agg, 5).is_err());
    assert_eq!(
        lower_public_condition(&power_agg, 6).unwrap(),
        PublicCondition::PublicPowerAggregateAtLeast {
            characteristic: EffectiveStat::Power,
            reduction: PowerAggregateReduction::DistinctCount,
            minimum: 3,
        }
    );

    let more_life = json!({
        "amount": null,
        "counter_name": null,
        "kind": "controller_more_life_than_opponent",
        "schema_version": 1
    });
    assert!(lower_public_condition(&more_life, 5).is_err());
    assert_eq!(
        lower_public_condition(&more_life, 6).unwrap(),
        PublicCondition::ControllerMoreLifeThanOpponent
    );
}

#[test]
fn resolves_unique_paid_sacrifice_slot_and_separates_spell_vs_activation_providers() {
    // Positive: spell additional_costs (direct sacrifice at slot 0, slot 1 after discard, zone_change sacrifice_one).
    let spell_slot0 = json!({
        "additional_costs": [{
            "choice_field": "sacrifice_cards",
            "count": 1,
            "kind": "sacrifice",
            "predicate": { "zones": ["battlefield"], "types_any": ["creature"] }
        }]
    });
    assert_eq!(
        resolve_paid_sacrifice_slot(
            Some(&spell_slot0),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .unwrap(),
        PaidObjectSlot::SpellAdditionalSacrifice(CostSlotId(0))
    );

    let spell_slot1 = json!({
        "additional_costs": [
            {
                "count": 1,
                "kind": "zone_change",
                "operation": "discard_one",
                "predicate": { "zones": ["hand"] }
            },
            {
                "count": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
            }
        ]
    });
    assert_eq!(
        resolve_paid_sacrifice_slot(
            Some(&spell_slot1),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .unwrap(),
        PaidObjectSlot::SpellAdditionalSacrifice(CostSlotId(1))
    );

    let spell_legacy = json!({
        "objects": [{ "kind": "sacrifice" }]
    });
    assert_eq!(
        resolve_paid_sacrifice_slot(
            Some(&spell_legacy),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .unwrap(),
        PaidObjectSlot::SpellAdditionalSacrifice(CostSlotId(0))
    );

    // Positive: activation compact choices (slot 0 and slot 1 after tap).
    let act_slot0 = json!({
        "choices": [{ "k": "sacrifice_one", "n": 1, "z": "battlefield" }]
    });
    assert_eq!(
        resolve_paid_sacrifice_slot(
            Some(&act_slot0),
            PaidObjectProvider::ActivationSacrifice,
        )
        .unwrap(),
        PaidObjectSlot::ActivationSacrifice(CostSlotId(0))
    );

    let act_slot1 = json!({
        "choices": [
            { "k": "tap", "n": 1, "z": "battlefield" },
            { "k": "sacrifice", "n": 1, "z": "battlefield" }
        ]
    });
    assert_eq!(
        resolve_paid_sacrifice_slot(
            Some(&act_slot1),
            PaidObjectProvider::ActivationSacrifice,
        )
        .unwrap(),
        PaidObjectSlot::ActivationSacrifice(CostSlotId(1))
    );

    // Negative: absent, ambiguous, multi-object, non-battlefield, missing predicate, mixed schema.
    assert!(
        resolve_paid_sacrifice_slot(None, PaidObjectProvider::SpellAdditionalSacrifice)
            .is_err()
    );
    assert!(
        resolve_paid_sacrifice_slot(None, PaidObjectProvider::ActivationSacrifice).is_err()
    );
    let act_no_sac = json!({ "choices": [{ "k": "tap", "n": 1, "z": "battlefield" }] });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&act_no_sac),
            PaidObjectProvider::ActivationSacrifice,
        )
        .is_err()
    );
    let act_ambiguous = json!({
        "choices": [
            { "k": "sacrifice_one", "n": 1, "z": "battlefield" },
            { "k": "sacrifice_one", "n": 1, "z": "battlefield" }
        ]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&act_ambiguous),
            PaidObjectProvider::ActivationSacrifice,
        )
        .is_err()
    );
    let act_count_two = json!({
        "choices": [{ "k": "sacrifice_one", "n": 2, "z": "battlefield" }]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&act_count_two),
            PaidObjectProvider::ActivationSacrifice,
        )
        .is_err()
    );
    let act_wrong_zone = json!({
        "choices": [{ "k": "sacrifice_one", "n": 1, "z": "hand" }]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&act_wrong_zone),
            PaidObjectProvider::ActivationSacrifice,
        )
        .is_err()
    );
    let spell_ambiguous = json!({
        "additional_costs": [
            { "count": 1, "kind": "sacrifice", "predicate": { "zones": ["battlefield"] } },
            { "count": 1, "kind": "sacrifice", "predicate": { "zones": ["battlefield"] } }
        ]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_ambiguous),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );
    let spell_count_two = json!({
        "additional_costs": [
            { "count": 2, "kind": "sacrifice", "predicate": { "zones": ["battlefield"] } }
        ]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_count_two),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );
    let spell_missing_pred = json!({
        "additional_costs": [{ "count": 1, "kind": "sacrifice" }]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_missing_pred),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );
    let spell_wrong_zone = json!({
        "additional_costs": [
            { "count": 1, "kind": "sacrifice", "predicate": { "zones": ["graveyard"] } }
        ]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_wrong_zone),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );
    let spell_mixed = json!({
        "objects": [{ "kind": "sacrifice" }],
        "additional_costs": [
            { "count": 1, "kind": "sacrifice", "predicate": { "zones": ["battlefield"] } }
        ]
    });
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_mixed),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );

    // Negative: cross-provider schema rejection.
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&act_slot0),
            PaidObjectProvider::SpellAdditionalSacrifice,
        )
        .is_err()
    );
    assert!(
        resolve_paid_sacrifice_slot(
            Some(&spell_slot0),
            PaidObjectProvider::ActivationSacrifice,
        )
        .is_err()
    );

    // Lowering with typed PaidObjectSlot preserves slot index & enforces provider separation.
    let spell_power = json!({
        "schema_version": 9,
        "kind": "scalar_effect_amount",
        "origin": "paid_sacrifice_creature_stat",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    let spell_mv = json!({
        "schema_version": 12,
        "kind": "scalar_effect_amount",
        "origin": "paid_sacrifice_mana_value",
        "characteristic": "mana_value",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    let act_toughness = json!({
        "schema_version": 13,
        "kind": "scalar_effect_amount",
        "origin": "paid_activation_creature_stat",
        "characteristic": "toughness",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });

    let spell_verified = PaidObjectSlot::SpellAdditionalSacrifice(CostSlotId(1));
    let act_verified = PaidObjectSlot::ActivationSacrifice(CostSlotId(1));

    assert_eq!(
        lower_amount_with_paid_object(&spell_power, Some(spell_verified), None, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(1),
            characteristic: PaidObjectCharacteristic::Power,
        })
    );
    assert_eq!(
        lower_amount_with_paid_object(&spell_mv, Some(spell_verified), None, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(1),
            characteristic: PaidObjectCharacteristic::ManaValue,
        })
    );
    assert_eq!(
        lower_amount_with_paid_object(&act_toughness, Some(act_verified), None, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(1),
            characteristic: PaidObjectCharacteristic::Toughness,
        })
    );

    // Adjusted amount forwards the typed PaidObjectSlot.
    let adjusted_act = json!({
        "schema_version": 1,
        "kind": "adjusted_effect_amount",
        "expr": act_toughness,
        "multiplier": 2
    });
    assert_eq!(
        lower_amount_with_paid_object(&adjusted_act, Some(act_verified), None, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(1),
                characteristic: PaidObjectCharacteristic::Toughness,
            })),
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );

    // Negative: provider mismatch rejected in both directions.
    assert!(lower_amount_with_paid_object(&spell_power, Some(act_verified), None, 6).is_err());
    assert!(lower_amount_with_paid_object(&spell_mv, Some(act_verified), None, 6).is_err());
    assert!(
        lower_amount_with_paid_object(&act_toughness, Some(spell_verified), None, 6).is_err()
    );

    // Negative: CostSlotId::SOURCE rejected on both typed and legacy entrypoints.
    assert!(
        lower_amount_with_paid_object(
            &spell_power,
            Some(PaidObjectSlot::SpellAdditionalSacrifice(CostSlotId::SOURCE)),
            None,
            6,
        )
        .is_err()
    );
    assert!(
        lower_amount_with_paid_object(
            &act_toughness,
            Some(PaidObjectSlot::ActivationSacrifice(CostSlotId::SOURCE)),
            None,
            6,
        )
        .is_err()
    );
    assert!(
        lower_amount_with_bindings(&act_toughness, Some(CostSlotId::SOURCE), None, 6).is_err()
    );

    // Negative: non-null binding_id remains rejected.
    let mut bound_act = act_toughness.clone();
    bound_act["binding_id"] = json!("b1");
    assert!(lower_amount_with_paid_object(&bound_act, Some(act_verified), None, 6).is_err());
}

#[test]
fn lowers_controller_opponent_count_public_query_and_rejects_nonnull_query() {
    let valid = json!({
        "counter_name": null,
        "exclude_attached_object": false,
        "exclude_source": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": null,
        "reduction": "object_count",
        "schema_version": 2,
        "scope": "controller_opponent_count"
    });
    assert_eq!(
        lower_public_query(&valid, 6).unwrap(),
        QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    );
    assert!(lower_public_query(&valid, 5).is_err());

    let mut missing_counter = valid.clone();
    missing_counter.as_object_mut().unwrap().remove("counter_name");
    assert!(lower_public_query(&missing_counter, 6).is_err());

    let mut with_query = valid.clone();
    with_query["query"] = json!({"zones": ["battlefield"]});
    assert!(lower_public_query(&with_query, 6).is_err());

    let mut with_exclude = valid.clone();
    with_exclude["exclude_source"] = json!(true);
    assert!(lower_public_query(&with_exclude, 6).is_err());

    let mut bad_reduction = valid;
    bad_reduction["reduction"] = json!("distinct_colors");
    assert!(lower_public_query(&bad_reduction, 6).is_err());
}

#[test]
fn lowers_void_history_count_with_spell_warped_and_nonland_left() {
    let void_condition = json!({
        "amount": null,
        "counter_name": null,
        "kind": "any",
        "schema_version": 6,
        "terms": [
            {
                "amount": 1,
                "counter_name": null,
                "kind": "history_count_at_least",
                "schema_version": 8,
                "history_query": {
                    "event": "permanent_left",
                    "excluded_types": ["land"],
                    "reduction": "count",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": []
                }
            },
            {
                "amount": 1,
                "counter_name": null,
                "kind": "history_count_at_least",
                "schema_version": 8,
                "history_query": {
                    "event": "spell_warped",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": []
                }
            }
        ]
    });
    assert_eq!(
        lower_public_condition(&void_condition, 6).unwrap(),
        PublicCondition::Any {
            conditions: vec![
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::PermanentsLeft {
                            scope: ZoneScope::AllPlayers,
                            exclude_lands: true,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsWarped {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            ],
        }
    );
}

#[test]
fn declared_subtype_history_requires_exact_public_fact_and_creature_type() {
    let mut source_condition = json!({
        "amount":3,"counter_name":null,"fact":"controller_attacked_with_subtype_this_turn",
        "fact_parameter":"merfolk","kind":"public_fact_at_least","predicate":null,
        "quantity":null,"schema_version":4
    });
    assert_eq!(lower_public_condition(&source_condition, 6).unwrap(),
        PublicCondition::ControllerAttackedWithSubtypeAtLeast { subtype: "merfolk".into(), minimum: 3 });
    source_condition["fact_parameter"] = json!("plains");
    assert!(lower_public_condition(&source_condition, 6).is_err());
}

#[test]
fn lowers_sv7_literal_name_graveyard_quantity_and_preserves_offset() {
    let gy_query = |literal_name: &str, scope: &str, offset: i32| {
        json!({
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "literal_name": literal_name,
            "mana_colors": [],
            "multiplier": 1,
            "offset": offset,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": false,
                "types_all": [],
                "types_any": [],
                "zones": ["graveyard"]
            },
            "reduction": "object_count",
            "schema_version": 7,
            "scope": scope
        })
    };

    let ak = gy_query("Accumulated Knowledge", "all_zones", 0);
    assert_eq!(
        lower_public_query(&ak, 6).unwrap(),
        QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::AllPlayers,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                token: Some(false),
                literal_name: Some("Accumulated Knowledge".to_string()),
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        }
    );
    assert!(lower_public_query(&ak, 5).is_err());

    let ti = gy_query("Take Inventory", "controller_zone", 0);
    assert_eq!(
        lower_public_query(&ti, 6).unwrap().domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller,
        }
    );

    // Non-zero offset fails closed on direct lower_public_query.
    let feast = gy_query("Feast of Flesh", "all_zones", 1);
    assert!(lower_public_query(&feast, 6).is_err());

    // Wrapped in public_query_effect_amount preserves offset via AmountExpr::Adjusted.
    let feast_amount = json!({
        "binding_id": "b1",
        "coefficient": 1,
        "kind": "public_query_effect_amount",
        "quantity": feast,
        "schema_version": 2
    });
    assert_eq!(
        lower_amount(&feast_amount, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::AllPlayers,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        token: Some(false),
                        literal_name: Some("Feast of Flesh".to_string()),
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic {
                multiplier: 1,
                offset: 1,
                divisor: None,
                rounding: None,
            },
        }
    );

    // Negative: invalid literal_name and unknown extra field fail closed.
    assert!(lower_public_query(&gy_query(" ", "all_zones", 0), 6).is_err());
    assert!(lower_public_query(&gy_query("Bad\nName", "all_zones", 0), 6).is_err());
    let mut unknown_key = ak;
    unknown_key["unexpected"] = json!(true);
    assert!(lower_public_query(&unknown_key, 6).is_err());
}

#[test]
fn wave7_public_condition_envelopes_lower_and_fail_closed() {
    let ordinal_2 = json!({
        "kind": "ability_resolution_ordinal",
        "ordinal": 2,
        "schema_version": 1
    });
    assert!(lower_public_condition(&ordinal_2, 5).is_err());
    assert_eq!(
        lower_public_condition(&ordinal_2, 6).unwrap(),
        PublicCondition::AbilityResolutionOrdinal { ordinal: 2 }
    );
    let ordinal_0 = json!({
        "kind": "ability_resolution_ordinal",
        "ordinal": 0,
        "schema_version": 1
    });
    assert!(lower_public_condition(&ordinal_0, 6).is_err());

    let mv_at_most = json!({
        "amount": {
            "binding_id": null,
            "characteristic": "mana_value",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "target_characteristic",
            "schema_version": 1
        },
        "maximum": 3
    });
    assert!(lower_public_condition(&mv_at_most, 5).is_err());
    assert_eq!(
        lower_public_condition(&mv_at_most, 6).unwrap(),
        PublicCondition::TargetCharacteristicAtMost {
            slot: 0,
            characteristic: PaidObjectCharacteristic::ManaValue,
            maximum: 3,
        }
    );
    let mut bad_coeff = mv_at_most.clone();
    bad_coeff["amount"]["coefficient"] = json!(2);
    assert!(lower_public_condition(&bad_coeff, 6).is_err());
    let mut neg_max = mv_at_most.clone();
    neg_max["maximum"] = json!(-1);
    assert!(lower_public_condition(&neg_max, 6).is_err());

    let ctrl_eq = json!({
        "kind": "original_target_controller_equals_resolver",
        "reference": {
            "index": 0,
            "kind": "target_controller_information",
            "schema_version": 1
        }
    });
    assert!(lower_public_condition(&ctrl_eq, 5).is_err());
    assert_eq!(
        lower_public_condition(&ctrl_eq, 6).unwrap(),
        PublicCondition::OriginalTargetControllerEqualsResolver {
            slot: 0,
            optional: false,
        }
    );
    let ctrl_opt = json!({
        "kind": "original_optional_target_controller_equals_resolver",
        "reference": {
            "index": 0,
            "kind": "target_controller_information",
            "schema_version": 1
        }
    });
    assert_eq!(
        lower_public_condition(&ctrl_opt, 6).unwrap(),
        PublicCondition::OriginalTargetControllerEqualsResolver {
            slot: 0,
            optional: true,
        }
    );

    let gy_creature = json!({
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "event": "card_arrived_graveyard",
            "excluded_types": [],
            "origin": null,
            "reduction": "count",
            "relation": "controller",
            "schema_version": 2,
            "types_all": ["creature"],
            "types_any": []
        },
        "kind": "history_count_at_least",
        "schema_version": 8
    });
    assert_eq!(
        lower_public_condition(&gy_creature, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::Controller,
                    from_battlefield_only: false,
                    exclude_battlefield_origin: false,
                    types_all: vec![CardType::Creature],
                    types_any: Vec::new(),
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );

    let discarded = json!({
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "event": "card_discarded",
            "excluded_types": [],
            "reduction": "count",
            "relation": "controller",
            "schema_version": 1,
            "types_all": [],
            "types_any": []
        },
        "kind": "history_count_at_least",
        "schema_version": 8
    });
    assert_eq!(
        lower_public_condition(&discarded, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsDiscarded {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );
}

#[test]
fn lowers_w7_028_public_object_count_envelopes_and_rejects_bad_variants() {
    let attacked = json!({
        "kind": "opponents_attacked_this_turn",
        "schema_version": 1
    });
    assert_eq!(
        lower_public_query(&attacked, 6).unwrap().domain,
        QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked)
    );
    assert!(lower_public_query(&attacked, 5).is_err());
    assert!(lower_public_query(&json!({
        "kind": "opponents_attacked_this_turn",
        "schema_version": 2
    }), 6).is_err());
    assert!(lower_public_query(&json!({
        "kind": "opponents_attacked_this_turn",
        "schema_version": 1,
        "extra": true
    }), 6).is_err());

    for (scope, version, expected_domain) in [
        ("opponent_poison_counters", 4, QueryDomain::OpponentPoisonCounters),
        ("controller_life_total", 4, QueryDomain::ControllerLifeTotal),
        (
            "players_at_or_below_half_starting_life",
            4,
            QueryDomain::PlayersAtOrBelowHalfStartingLife,
        ),
        (
            "controller_commander_cast_count",
            8,
            QueryDomain::ControllerCommanderCastCount,
        ),
    ] {
        let valid = json!({
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "mana_colors": [],
            "multiplier": 1,
            "offset": 0,
            "query": null,
            "reduction": "object_count",
            "schema_version": version,
            "scope": scope
        });
        assert_eq!(
            lower_public_query(&valid, 6).unwrap(),
            QueryQuantity {
                domain: expected_domain,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }
        );
        assert!(lower_public_query(&valid, 5).is_err());

        let mut wrong_ver = valid.clone();
        wrong_ver["schema_version"] = json!(version + 1);
        assert!(lower_public_query(&wrong_ver, 6).is_err());

        let mut non_null_query = valid.clone();
        non_null_query["query"] = json!({"zones": ["battlefield"]});
        assert!(lower_public_query(&non_null_query, 6).is_err());

        let mut bad_reduction = valid.clone();
        bad_reduction["reduction"] = json!("maximum_mana_value");
        assert!(lower_public_query(&bad_reduction, 6).is_err());

        let mut extra_key = valid;
        extra_key["extra"] = json!(1);
        assert!(lower_public_query(&extra_key, 6).is_err());
    }
}

#[test]
fn lowers_bound_dollar_x_at_v6_and_fails_closed_otherwise() {
    assert_eq!(
        lower_amount(&json!("$x"), 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::AnnouncedX)
    );
    assert!(lower_amount(&json!("$x"), 5).is_err());
    assert!(lower_amount(&json!("$X"), 6).is_err());
    assert!(lower_amount(&json!("$y"), 6).is_err());
}

#[test]
fn lowers_w9_controller_life_opponents_more_lands_and_discarding_players() {
    let life_qty = QueryQuantity {
        domain: QueryDomain::ControllerLifeTotal,
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    let bound_life = json!({
        "binding_id": "life:320a05f486c7876e9b9cd92d",
        "coefficient": 1,
        "kind": "current_controller_life_effect_amount",
        "schema_version": 1
    });
    assert!(lower_amount(&bound_life, 5).is_err());
    assert_eq!(
        lower_amount(&bound_life, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: life_qty.clone(),
            read: ObjectRead::Current,
        }
    );
    let unbound_life = json!({
        "coefficient": 1,
        "kind": "current_controller_life_effect_amount",
        "schema_version": 1
    });
    assert_eq!(
        lower_amount(&unbound_life, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: life_qty.clone(),
            read: ObjectRead::Current,
        }
    );
    let scaled_life = json!({
        "binding_id": "life:abc",
        "coefficient": 2,
        "kind": "current_controller_life_effect_amount",
        "schema_version": 1
    });
    assert_eq!(
        lower_amount(&scaled_life, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: life_qty,
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );
    assert!(lower_amount(
        &json!({ "binding_id": "", "coefficient": 1, "kind": "current_controller_life_effect_amount", "schema_version": 1 }),
        6
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "coefficient": 0, "kind": "current_controller_life_effect_amount", "schema_version": 1 }),
        6
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "coefficient": -1, "kind": "current_controller_life_effect_amount", "schema_version": 1 }),
        6
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "coefficient": 1, "kind": "current_controller_life_effect_amount", "schema_version": 2 }),
        6
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "coefficient": 1, "kind": "current_controller_life_effect_amount", "schema_version": 1, "extra": 1 }),
        6
    )
    .is_err());

    let more_lands = json!({ "opponents_with_more_lands_version": 1 });
    assert!(lower_amount(&more_lands, 5).is_err());
    assert_eq!(
        lower_amount(&more_lands, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::OpponentsWithMoreLands,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );
    assert!(lower_amount(&json!({ "opponents_with_more_lands_version": 2 }), 6).is_err());
    assert!(lower_amount(&json!({ "opponents_with_more_lands_version": 1, "extra": 1 }), 6).is_err());

    let disc = json!({ "kind": "turn_discarding_player_count", "schema_version": 1 });
    assert!(lower_amount(&disc, 5).is_err());
    assert_eq!(
        lower_amount(&disc, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PlayersWhoDiscarded),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );
    assert!(lower_amount(&json!({ "kind": "turn_discarding_player_count", "schema_version": 2 }), 6).is_err());
    assert!(lower_amount(&json!({ "kind": "turn_discarding_player_count", "schema_version": 1, "extra": 1 }), 6).is_err());
}
