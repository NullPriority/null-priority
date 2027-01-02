//! Live battlefield, paid-sacrifice, scalar binding, and history-condition tests.

use super::*;
use serde_json::json;

#[test]
fn lowers_source_characteristic_with_null_binding_id() {
    let src_power = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&src_power, 6).unwrap(),
        AmountExpr::SourceStat {
            characteristic: EffectiveStat::Power,
            read: ObjectRead::CurrentOrDeparture,
        }
    );

    let invalid_binding = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": "",
        "history_fact": null
    });
    assert!(lower_amount(&invalid_binding, 6).is_err());
}

#[test]
fn lowers_source_counter_queries_and_experience_counters_in_v6() {
    for (name, expected) in [
        ("charge", CounterKind::Charge),
        ("oil", CounterKind::Oil),
        ("time", CounterKind::Time),
        ("storage", CounterKind::Storage),
        ("+1/+1", CounterKind::PlusOnePlusOne),
        ("age", CounterKind::Age),
    ] {
        let raw = json!({
            "schema_version": 1,
            "scope": "source_counter",
            "counter_name": name,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": null
        });
        assert!(lower_public_query(&raw, 5).is_err());
        let qty = lower_public_query(&raw, 6).unwrap();
        assert_eq!(qty.domain, QueryDomain::SourceCounter { counter: expected });
        assert_eq!(qty.predicate, ObjectPredicate::default());
        assert_eq!(qty.reduction, QueryReduction::Count);
    }

    // Unknown counter kind and malformed envelopes stay rejected.
    let unknown_counter = json!({
        "schema_version": 1,
        "scope": "source_counter",
        "counter_name": "definitely_unknown_counter",
        "exclude_source": false,
        "exclude_attached_object": false,
        "query": null
    });
    assert!(lower_public_query(&unknown_counter, 6).is_err());

    let with_query = json!({
        "schema_version": 1,
        "scope": "source_counter",
        "counter_name": "charge",
        "exclude_source": false,
        "exclude_attached_object": false,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&with_query, 6).is_err());

    let exclude_src = json!({
        "schema_version": 1,
        "scope": "source_counter",
        "counter_name": "charge",
        "exclude_source": true,
        "exclude_attached_object": false,
        "query": null
    });
    assert!(lower_public_query(&exclude_src, 6).is_err());

    // Conquest Mission: scalar_effect_amount source_characteristic v2 with counter_name.
    let quest_amt = json!({
        "schema_version": 2,
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "characteristic": null,
        "counter_name": "quest",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(lower_amount(&quest_amt, 5).is_err());
    assert_eq!(
        lower_amount(&quest_amt, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: CounterKind::Quest,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );

    // Azlask / Zuko: controller_experience_counter_count.
    let exp = json!({
        "schema_version": 1,
        "kind": "controller_experience_counter_count"
    });
    assert!(lower_amount(&exp, 5).is_err());
    assert_eq!(
        lower_amount(&exp, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerExperienceCounters,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );
}

#[test]
fn lowers_paid_sacrifice_mana_value_and_scaled_cast_x_in_v6() {
    let paid_mv = json!({
        "schema_version": 12,
        "kind": "scalar_effect_amount",
        "origin": "paid_sacrifice_mana_value",
        "characteristic": "mana_value",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(lower_amount(&paid_mv, 6).is_err());
    assert!(lower_amount_with_bindings(&paid_mv, Some(CostSlotId(0)), None, 5).is_err());
    assert_eq!(
        lower_amount_with_bindings(&paid_mv, Some(CostSlotId(0)), None, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(0),
            characteristic: PaidObjectCharacteristic::ManaValue,
        })
    );

    let cast_x_double = json!({
        "schema_version": 2,
        "kind": "cast_x_effect_amount",
        "coefficient": 2
    });
    assert!(lower_amount(&cast_x_double, 5).is_err());
    assert_eq!(
        lower_amount(&cast_x_double, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );

    let cast_x_neg = json!({
        "schema_version": 2,
        "kind": "cast_x_effect_amount",
        "coefficient": -2
    });
    assert!(lower_amount(&cast_x_neg, 6).is_ok());

    let cast_x_zero = json!({
        "schema_version": 2,
        "kind": "cast_x_effect_amount",
        "coefficient": 0
    });
    assert!(lower_amount(&cast_x_zero, 6).is_err());

    let cast_x_v1_scaled = json!({
        "schema_version": 1,
        "kind": "cast_x_effect_amount",
        "coefficient": 2
    });
    assert!(lower_amount(&cast_x_v1_scaled, 5).is_err());
    assert_eq!(
        lower_amount(&cast_x_v1_scaled, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );

    let cast_x_v1_neg_one = json!({
        "schema_version": 1,
        "kind": "cast_x_effect_amount",
        "coefficient": -1
    });
    assert!(lower_amount(&cast_x_v1_neg_one, 5).is_err());
    assert_eq!(
        lower_amount(&cast_x_v1_neg_one, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );

    let cast_x_v1_zero = json!({
        "schema_version": 1,
        "kind": "cast_x_effect_amount",
        "coefficient": 0
    });
    assert!(lower_amount(&cast_x_v1_zero, 6).is_err());

    let cast_x_v5_half_down = json!({
        "schema_version": 5,
        "kind": "cast_x_effect_amount",
        "coefficient": 1
    });
    assert!(lower_amount(&cast_x_v5_half_down, 5).is_err());
    assert_eq!(
        lower_amount(&cast_x_v5_half_down, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            arithmetic: AmountArithmetic {
                multiplier: 1,
                offset: 0,
                divisor: Some(2),
                rounding: Some(RoundingMode::Down),
            },
        }
    );

    let cast_x_v5_scaled = json!({
        "schema_version": 5,
        "kind": "cast_x_effect_amount",
        "coefficient": 2
    });
    assert!(lower_amount(&cast_x_v5_scaled, 6).is_err());

    assert_eq!(
        lower_amount(
            &json!({
                "kind": "half_quantity",
                "divisor": 2,
                "rounding": "up",
                "schema_version": 1
            }),
            6
        )
        .unwrap(),
        AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Up,
        }
    );
    assert_eq!(
        lower_amount(
            &json!({
                "kind": "half_quantity",
                "divisor": 2,
                "rounding": "down",
                "schema_version": 1
            }),
            6
        )
        .unwrap(),
        AmountExpr::FractionOfSubject {
            divisor: 2,
            rounding: RoundingMode::Down,
        }
    );
    assert!(lower_amount(
        &json!({ "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 }),
        5
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "kind": "half_quantity", "divisor": 3, "rounding": "up", "schema_version": 1 }),
        6
    )
    .is_err());
    assert!(lower_amount(
        &json!({ "kind": "half_quantity", "divisor": 2, "rounding": "nearest", "schema_version": 1 }),
        6
    )
    .is_err());
    assert!(lower_amount(&json!({ "kind": "half_quantity", "schema_version": 1 }), 6).is_err());

    for (kind, expected_missing) in [
        ("target_player_public_query_amount", "unsupported target player query version or binding"),
        (
            "per_player_public_query_life_loss_amount",
            "unsupported per-opponent life query or player scope",
        ),
    ] {
        let err = lower_amount(&json!({ "kind": kind, "schema_version": 1 }), 6).unwrap_err();
        assert!(
            err.to_string().contains(expected_missing),
            "expected `{expected_missing}` in error for `{kind}`, got: {err}"
        );
    }
}

#[test]
fn lowers_live_battlefield_quantity_v2_and_v5_in_v6_and_rejects_v3() {
    let ferocious = json!({
        "schema_version": 2,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_controller",
        "exclude_source": false,
        "query": {
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "numeric_characteristic": {
                "characteristic": "power",
                "comparison": "at_least",
                "value": 4
            }
        }
    });
    assert!(lower_public_query(&ferocious, 5).is_err());
    let qty = lower_public_query(&ferocious, 6).unwrap();
    assert_eq!(qty.domain, QueryDomain::Battlefield);
    assert_eq!(
        qty.predicate.controller,
        ControllerRelation::ContextController
    );
    assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);
    assert!(qty.predicate.power.is_some());

    let zombies_v5 = json!({
        "schema_version": 5,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_controller",
        "exclude_source": false,
        "query": {
            "zones": ["battlefield"],
            "subtypes_all": ["zombie"]
        }
    });
    assert!(lower_public_query(&zombies_v5, 5).is_err());
    let zqty = lower_public_query(&zombies_v5, 6).unwrap();
    assert_eq!(zqty.domain, QueryDomain::Battlefield);
    assert_eq!(zqty.predicate.subtypes_all, vec!["zombie".to_string()]);

    let attack_dest_v3 = json!({
        "schema_version": 3,
        "kind": "live_battlefield_quantity",
        "controller_relation": "any",
        "exclude_source": false,
        "attack_destination": "controller_player",
        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
    });
    assert!(lower_public_query(&attack_dest_v3, 6).is_err());

    let attacking_you_v3 = json!({
        "schema_version": 3,
        "kind": "live_battlefield_quantity",
        "controller_relation": "any",
        "exclude_source": false,
        "attack_destination": "controller_player",
        "query": {
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "attacking": true, "entered_this_turn": false }
        }
    });
    assert!(lower_public_query(&attacking_you_v3, 5).is_err());
    assert_eq!(
        lower_public_query(&attacking_you_v3, 6).unwrap().domain,
        QueryDomain::CreaturesAttackingController
    );

    let more_lands_v8 = json!({
        "schema_version": 8,
        "kind": "live_battlefield_quantity",
        "controller_relation": "any",
        "exclude_source": false,
        "query": { "zones": ["battlefield"], "types_all": ["land"] }
    });
    assert!(lower_public_query(&more_lands_v8, 5).is_err());
    assert_eq!(
        lower_public_query(&more_lands_v8, 6).unwrap().domain,
        QueryDomain::PlayersControllingMoreLands
    );
}

#[test]
fn lowers_fewer_creatures_player_comparison_with_draw_multiplier() {
    let mut raw = json!({
        "kind":"public_query_effect_amount","schema_version":1,"coefficient":2,
        "quantity":{
            "kind":"live_battlefield_quantity","schema_version":7,
            "controller_relation":"source_opponents","exclude_source":false,
            "query":{"zones":["battlefield"],"types_all":["creature"]}
        }
    });
    assert!(matches!(lower_amount(&raw, 6).unwrap(),
        AmountExpr::Adjusted { expr, arithmetic }
            if matches!(expr.as_ref(), AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                if quantity.domain == QueryDomain::OpponentsWithFewerCreatures)
            && arithmetic.apply(3).unwrap() == 6));
    assert!(lower_amount(&raw, 5).is_err());
    raw["quantity"]["query"]["tapped"] = json!(true);
    assert!(lower_amount(&raw, 6).is_err());
}

#[test]
fn lowers_v6_scalar_amount_bindings_and_paid_activation_stat() {
    // source_characteristic v2 with declared binding_id (e.g., Mister Gutsy).
    let bound_counter = json!({
        "schema_version": 2,
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "characteristic": null,
        "counter_name": "+1/+1",
        "coefficient": 1,
        "binding_id": "front:front:n2:scalar:x:479f08602323efe4147746da",
        "history_fact": null
    });
    assert!(lower_amount(&bound_counter, 5).is_err());
    assert_eq!(
        lower_amount(&bound_counter, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: CounterKind::PlusOnePlusOne,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );

    // paid_activation_creature_stat v13 (requires verified paid_slot).
    let paid_act_power = json!({
        "schema_version": 13,
        "kind": "scalar_effect_amount",
        "origin": "paid_activation_creature_stat",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(lower_amount(&paid_act_power, 6).is_err());
    assert!(lower_amount_with_bindings(&paid_act_power, Some(CostSlotId(0)), None, 5).is_err());
    assert_eq!(
        lower_amount_with_bindings(&paid_act_power, Some(CostSlotId(0)), None, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::PaidObject {
            slot: CostSlotId(0),
            characteristic: PaidObjectCharacteristic::Power,
        })
    );

    // committed_cast_spell_mana_value v8 with null binding_id in v6 only.
    let cast_mv_nobind = json!({
        "schema_version": 8,
        "kind": "scalar_effect_amount",
        "origin": "committed_cast_spell_mana_value",
        "characteristic": "mana_value",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(lower_amount(&cast_mv_nobind, 5).is_err());
    assert_eq!(
        lower_amount(&cast_mv_nobind, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
    );

    // public_characteristic_aggregate v3 with null binding_id in v6 only.
    let agg_nobind = json!({
        "schema_version": 3,
        "kind": "scalar_effect_amount",
        "origin": "public_characteristic_aggregate",
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null,
        "aggregate": {
            "schema_version": 1,
            "reduction": "maximum",
            "characteristic": "power",
            "controller_relation": "source_controller",
            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
        }
    });
    assert!(lower_amount(&agg_nobind, 5).is_err());
    assert!(matches!(
        lower_amount(&agg_nobind, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Maximum(EffectiveStat::Power),
                ..
            },
            read: ObjectRead::Current,
        }
    ));
}

#[test]
fn tokens_created_scalar_reads_only_the_controllers_committed_turn_count() {
    let raw = json!({
        "kind":"scalar_effect_amount","origin":"public_turn_history","schema_version":1,
        "history_fact":"controller_tokens_created_this_turn","characteristic":null,
        "coefficient":1,"binding_id":"fixture:amount"
    });
    let amount = lower_amount(&raw, 6).unwrap();
    assert!(matches!(amount, AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::ControllerTokensCreated),
            reduction: QueryReduction::Count, ..
        }, read: ObjectRead::Current,
    }));
    assert!(parse_turn_metric("controller_tokens_created_this_turn", ZoneScope::Opponent).is_err());
    assert!(lower_amount(&raw, 5).is_err());
}

#[test]
fn lowers_public_turn_history_scalar_amounts_in_v6() {
    let essence_pulse = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "public_turn_history",
        "characteristic": null,
        "coefficient": -1,
        "binding_id": "front:front:n1:scalar:x:779fba432530a4cdbeecd5e2",
        "history_fact": "life_gained"
    });
    assert!(lower_amount(&essence_pulse, 5).is_err());
    assert_eq!(
        lower_amount(&essence_pulse, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );

    for (fact, expected) in [
        (
            "life_gained",
            TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "life_lost",
            TurnMetric::LifeLost {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "cards_drawn",
            TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "spells_cast",
            TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            },
        ),
    ] {
        let raw = json!({
            "schema_version": 1,
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history",
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": fact
        });
        assert_eq!(
            lower_amount(&raw, 6).unwrap(),
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(expected),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        );
    }

    // Creature deaths include every player. Adjacent unsupported facts remain closed.
    let unknown_fact = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "public_turn_history",
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": "creatures_died"
    });
    assert!(matches!(lower_amount(&unknown_fact, 6).unwrap(),
        AmountExpr::PublicQuery { quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers }), ..
        }, .. }));
    let mut invalid = unknown_fact.clone();
    invalid["history_fact"] = json!("unknown_death_metric");
    assert!(lower_amount(&invalid, 6).is_err());

    // Non-null characteristic fails closed.
    let bad_char = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "public_turn_history",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": "life_gained"
    });
    assert!(lower_amount(&bad_char, 6).is_err());

    // history_fact on another origin still fails closed.
    let wrong_origin = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": "life_gained"
    });
    assert!(lower_amount(&wrong_origin, 6).is_err());
}

#[test]
fn lowers_w7s_library_empty_graveyard_instant_sorcery_and_lbq_v6() {
    // Jace, Wielder of Mysteries / Doctor Doom, Unrivaled: controller_library_empty.
    let lib_empty = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "controller_library_empty",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert!(lower_public_condition(&lib_empty, 5).is_err());
    assert_eq!(
        lower_public_condition(&lib_empty, 6).unwrap(),
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::Library {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        }
    );
    // Adjacent rejects for controller_library_empty.
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 4,
                "kind": "public_fact_at_least",
                "fact": "controller_library_empty",
                "fact_parameter": null,
                "amount": 2,
                "counter_name": null,
                "predicate": null,
                "quantity": null
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 4,
                "kind": "public_fact_at_least",
                "fact": "controller_library_empty",
                "fact_parameter": "opponent",
                "amount": 1,
                "counter_name": null,
                "predicate": null,
                "quantity": null
            }),
            6
        )
        .is_err()
    );

    // Bloodfire Enforcers / Flow State: controller_graveyard_has_instant_and_sorcery.
    let gy_inst_sorc = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "controller_graveyard_has_instant_and_sorcery",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert!(lower_public_condition(&gy_inst_sorc, 5).is_err());
    assert_eq!(
        lower_public_condition(&gy_inst_sorc, 6).unwrap(),
        PublicCondition::All {
            conditions: vec![
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard {
                            scope: ZoneScope::Controller,
                        },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![CardType::Instant],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard {
                            scope: ZoneScope::Controller,
                        },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![CardType::Sorcery],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            ],
        }
    );
    // Adjacent rejects for controller_graveyard_has_instant_and_sorcery.
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 4,
                "kind": "public_fact_at_least",
                "fact": "controller_graveyard_has_instant_and_sorcery",
                "fact_parameter": null,
                "amount": 2,
                "counter_name": null,
                "predicate": null,
                "quantity": null
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 4,
                "kind": "public_fact_at_least",
                "fact": "controller_graveyard_has_instant_and_sorcery",
                "fact_parameter": "opponent",
                "amount": 1,
                "counter_name": null,
                "predicate": null,
                "quantity": null
            }),
            6
        )
        .is_err()
    );

    // The existential opponent-hand condition has one exact public fact.
    let mut empty_hand = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "opponent_hand_empty",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert_eq!(lower_public_condition(&empty_hand, 6).unwrap(), PublicCondition::OpponentHasEmptyHand);
    empty_hand["amount"] = json!(2);
    assert!(lower_public_condition(&empty_hand, 6).is_err());
    empty_hand["amount"] = json!(1);
    empty_hand["fact_parameter"] = json!("controller");
    assert!(lower_public_condition(&empty_hand, 6).is_err());

    // Spock, Voice of Reason: live_battlefield_quantity sv=6 with entered_this_turn.
    let spock = json!({
        "schema_version": 6,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_controller",
        "exclude_source": false,
        "query": {
            "zones": ["battlefield"],
            "token": false,
            "state_predicate": {
                "counter_name": null,
                "entered_this_turn": true,
                "minimum_counter_count": null,
                "tapped": null
            }
        }
    });
    assert!(lower_public_query(&spock, 5).is_err());
    let spock_qty = lower_public_query(&spock, 6).unwrap();
    assert_eq!(spock_qty.domain, QueryDomain::Battlefield);
    assert_eq!(spock_qty.reduction, QueryReduction::Count);
    assert_eq!(
        spock_qty.predicate.controller,
        ControllerRelation::ContextController
    );
    assert_eq!(spock_qty.predicate.token, Some(false));
    assert_eq!(
        spock_qty
            .predicate
            .state_predicate
            .and_then(|s| s.entered_this_turn),
        Some(true)
    );

    // V7 counts opponents with strictly fewer creatures, using a whole-board comparison.
    let mut lbq_v7 = json!({
        "schema_version": 7,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_opponents",
        "exclude_source": false,
        "query": {
            "zones": ["battlefield"],
            "types_all": ["creature"]
        }
    });
    assert_eq!(
        lower_public_query(&lbq_v7, 6).unwrap(),
        QueryQuantity {
            domain: QueryDomain::OpponentsWithFewerCreatures,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    );
    assert!(lower_public_query(&lbq_v7, 5).is_err());
    lbq_v7["query"]["types_all"] = json!(["land"]);
    assert!(lower_public_query(&lbq_v7, 6).is_err());

    // Torrent of Fire: maximum_mana_value lowered as QueryReduction::MaximumManaValue (sv=6+, no creature predicate required).
    let torrent = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "maximum_mana_value",
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&torrent, 5).is_err());
    let torrent_qty = lower_public_query(&torrent, 6).unwrap();
    assert_eq!(torrent_qty.domain, QueryDomain::Battlefield);
    assert_eq!(torrent_qty.reduction, QueryReduction::MaximumManaValue);
    assert_eq!(
        torrent_qty.predicate.controller,
        ControllerRelation::ContextController
    );
    assert_eq!(torrent_qty.predicate.zones, vec![Zone::Battlefield]);
    assert!(torrent_qty.predicate.types_all.is_empty());

    // One with the Machine: artifact-scoped maximum_mana_value.
    let one_with_machine = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "maximum_mana_value",
        "query": { "zones": ["battlefield"], "types_all": ["artifact"] }
    });
    let owm_qty = lower_public_query(&one_with_machine, 6).unwrap();
    assert_eq!(owm_qty.reduction, QueryReduction::MaximumManaValue);
    assert_eq!(owm_qty.predicate.types_all, vec![CardType::Artifact]);

    // Command Chair: commander-filtered maximum_mana_value.
    let command_chair = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "maximum_mana_value",
        "query": { "zones": ["battlefield"], "commander": true }
    });
    let cc_qty = lower_public_query(&command_chair, 6).unwrap();
    assert_eq!(cc_qty.reduction, QueryReduction::MaximumManaValue);
    assert_eq!(cc_qty.predicate.commander, Some(true));

    // Monstrous War-Leech: graveyard-scoped maximum_mana_value.
    let war_leech = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "maximum_mana_value",
        "query": { "zones": ["graveyard"], "token": false }
    });
    let wl_qty = lower_public_query(&war_leech, 6).unwrap();
    assert_eq!(
        wl_qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(wl_qty.reduction, QueryReduction::MaximumManaValue);
    assert_eq!(wl_qty.predicate.token, Some(false));

    // A V4 owned-commander maximum is a scalar, not a zone query.
    // Its typed domain computes the maximum itself and requires Count.
    let owned = json!({
        "schema_version": 4,
        "scope": "owned_commanders",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "maximum_mana_value",
        "query": null
    });
    assert_eq!(
        lower_public_query(&owned, 6).unwrap(),
        QueryQuantity {
            domain: QueryDomain::OwnedCommandersMaxManaValue,
            reduction: QueryReduction::Count,
            predicate: ObjectPredicate::default(),
        }
    );
    assert!(lower_public_query(&owned, 5).is_err());
    for (field, invalid) in [
        ("schema_version", json!(3)),
        ("query", json!({"zones": ["battlefield"]})),
        ("reduction", json!("object_count")),
        ("exclude_source", json!(true)),
        ("multiplier", json!(2)),
        ("offset", json!(1)),
        ("extra", json!(true)),
    ] {
        let mut adjacent = owned.clone();
        adjacent[field] = invalid;
        assert!(lower_public_query(&adjacent, 6).is_err(), "accepted {field}");
    }
    // An attachment scope still cannot carry a mana-value reduction.
    assert!(
        lower_public_query(
            &json!({
                "schema_version": 2,
                "scope": "attached_to_source",
                "counter_name": null,
                "exclude_source": false,
                "exclude_attached_object": false,
                "mana_colors": [],
                "multiplier": 1,
                "offset": 0,
                "reduction": "maximum_mana_value",
                "query": { "zones": ["battlefield"] }
            }),
            6
        )
        .is_err()
    );
    let mut total = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "reduction": "total_mana_value",
        "query": { "zones": ["battlefield"] }
    });
    assert_eq!(
        lower_public_query(&total, 6).unwrap(),
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            reduction: QueryReduction::SumManaValue,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
        }
    );
    assert!(lower_public_query(&total, 5).is_err());
    total["scope"] = json!("attached_to_source");
    assert!(lower_public_query(&total, 6).is_err());
}

#[test]
fn controller_creature_counter_condition_preserves_plus_one_requirement() {
    let mut row = json!({
        "kind":"history_count_at_least","amount":1,"counter_name":null,"schema_version":8,
        "history_query":{"schema_version":7,"event":"permanent_plus_one_counters_placed",
            "relation":"controller","reduction":"count","source_only":false,
            "types_all":["creature"],"types_any":[],"excluded_types":[]}
    });
    assert_eq!(lower_public_condition(&row, 6).unwrap(), PublicCondition::ControllerPutPlusOneOnCreatureThisTurn);
    assert!(lower_public_condition(&row, 5).is_err());
    row["history_query"]["relation"] = json!("opponents");
    assert!(lower_public_condition(&row, 6).is_err());
}

#[test]
fn lowers_v6_history_count_and_source_counter_at_most_conditions() {
    // Sanguine Indulgence: player_gained_life sum_amount >= 3 (controller).
    let sanguine = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 3,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "player_gained_life",
            "reduction": "sum_amount",
            "relation": "controller",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&sanguine, 5).is_err());
    assert_eq!(
        lower_public_condition(&sanguine, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 3,
        }
    );

    // Rakdos, Lord of Riots: player_lost_life sum_amount >= 1 (opponents, hq sv=6).
    let rakdos = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 6,
            "event": "player_lost_life",
            "reduction": "sum_amount",
            "relation": "opponents",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&rakdos, 5).is_err());
    assert_eq!(
        lower_public_condition(&rakdos, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::Opponent,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );

    // Stoic Sphinx: spell_cast count <= 0 (controller).
    let stoic = json!({
        "schema_version": 8,
        "kind": "history_count_at_most",
        "amount": 0,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "spell_cast",
            "reduction": "count",
            "relation": "controller",
            "types_all": [],
            "types_any": [],
            "excluded_types": []
        }
    });
    assert!(lower_public_condition(&stoic, 5).is_err());
    assert_eq!(
        lower_public_condition(&stoic, 6).unwrap(),
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        }
    );

    // Exact type-filtered spell_cast metrics and any_player scope.
    let noncreature = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 2,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "spell_cast",
            "reduction": "count",
            "relation": "any_player",
            "types_all": [],
            "types_any": [],
            "excluded_types": ["creature"]
        }
    });
    assert_eq!(
        lower_public_condition(&noncreature, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        }
    );

    let instant_sorcery = json!({
        "schema_version": 8,
        "kind": "history_count_at_least",
        "amount": 1,
        "counter_name": null,
        "history_query": {
            "schema_version": 1,
            "event": "spell_cast",
            "reduction": "count",
            "relation": "controller",
            "types_all": [],
            "types_any": ["sorcery", "instant"],
            "excluded_types": []
        }
    });
    assert_eq!(
        lower_public_condition(&instant_sorcery, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        }
    );

    // Compound `any` containing representable history_count branches.
    let compound = json!({
        "schema_version": 6,
        "kind": "any",
        "amount": null,
        "counter_name": null,
        "terms": [sanguine.clone(), stoic.clone()]
    });
    assert!(matches!(
        lower_public_condition(&compound, 6).unwrap(),
        PublicCondition::Any { conditions } if conditions.len() == 2
    ));

    // Roc Hatchling: source_counter_at_most with shell counter (sv=6 gated).
    let roc = json!({
        "schema_version": 1,
        "kind": "source_counter_at_most",
        "amount": 0,
        "counter_name": "shell"
    });
    assert!(lower_public_condition(&roc, 5).is_err());
    assert_eq!(
        lower_public_condition(&roc, 6).unwrap(),
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: CounterKind::Shell,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        }
    );

    // Adjacent rejects: extra qualifier (Talara's Battalion spell_color), wrong reduction,
    // unsupported type filter, unsupported event, unsupported hq sv, negative thresholds,
    // non-null counter_name, unknown counter name.
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "schema_version": 16,
                    "event": "spell_cast",
                    "reduction": "count",
                    "relation": "controller",
                    "spell_color": "G",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "schema_version": 1,
                    "event": "player_gained_life",
                    "reduction": "count",
                    "relation": "controller",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "schema_version": 1,
                    "event": "spell_cast",
                    "reduction": "count",
                    "relation": "controller",
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert_eq!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_most",
                "amount": 0,
                "counter_name": null,
                "history_query": {
                    "schema_version": 1,
                    "event": "creature_attacked",
                    "reduction": "count",
                    "relation": "controller",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .unwrap(),
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreaturesAttacked {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum: 0,
        }
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "schema_version": 16,
                    "event": "spell_cast",
                    "reduction": "count",
                    "relation": "controller",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": -1,
                "counter_name": null,
                "history_query": {
                    "schema_version": 1,
                    "event": "player_gained_life",
                    "reduction": "sum_amount",
                    "relation": "controller",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 8,
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": "charge",
                "history_query": {
                    "schema_version": 1,
                    "event": "player_gained_life",
                    "reduction": "sum_amount",
                    "relation": "controller",
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": []
                }
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 1,
                "kind": "source_counter_at_most",
                "amount": -1,
                "counter_name": "shell"
            }),
            6
        )
        .is_err()
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 1,
                "kind": "source_counter_at_most",
                "amount": 0,
                "counter_name": "not_a_real_counter"
            }),
            6
        )
        .is_err()
    );
    assert_eq!(
        lower_public_condition(
            &json!({
                "schema_version": 6,
                "kind": "any",
                "amount": null,
                "counter_name": null,
                "terms": [
                    sanguine,
                    {
                        "schema_version": 8,
                        "kind": "history_count_at_least",
                        "amount": 1,
                        "counter_name": null,
                        "history_query": {
                            "schema_version": 1,
                            "event": "permanent_left",
                            "reduction": "count",
                            "relation": "any_player",
                            "types_all": [],
                            "types_any": [],
                            "excluded_types": ["land"]
                        }
                    }
                ]
            }),
            6
        )
        .unwrap(),
        PublicCondition::Any {
            conditions: vec![
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 3,
                },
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
            ],
        }
    );
}

#[test]
fn w8_scalar_amounts_and_pub_conditions_fail_closed_with_diagnostics() {
    let committed = json!({
        "kind": "scalar_effect_amount",
        "origin": "committed_event_amount",
        "schema_version": 1,
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&committed, 5).unwrap_err().message,
        "unsupported scalar amount origin or authority"
    );
    assert_eq!(
        lower_amount(&committed, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
    );

    let counter_kinds = json!({
        "kind": "scalar_effect_amount",
        "origin": "source_characteristic",
        "schema_version": 18,
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(
        lower_amount(&counter_kinds, 6)
            .unwrap_err()
            .message
            .contains("QueryDomain::SourceCounterKindCount")
    );

    let max_speed = json!({
        "amount": null,
        "counter_name": null,
        "kind": "controller_max_speed",
        "schema_version": 1
    });
    assert_eq!(
        lower_public_condition(&max_speed, 5).unwrap_err().message,
        "unrepresented public condition envelope"
    );
    assert_eq!(
        lower_public_condition(&max_speed, 6).unwrap(),
        PublicCondition::ControllerMaxSpeed
    );

    let controller_speed = json!({
        "schema_version": 1,
        "kind": "scalar_effect_amount",
        "origin": "controller_speed",
        "characteristic": null,
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&controller_speed, 6).unwrap(),
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerSpeed,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    );

    let most_common_g = json!({
        "amount": 1,
        "counter_name": null,
        "fact": "permanent_color_is_most_common",
        "fact_parameter": "G",
        "kind": "public_fact_at_least",
        "predicate": null,
        "quantity": null,
        "schema_version": 7
    });
    assert!(lower_public_condition(&most_common_g, 5).is_err());
    assert_eq!(
        lower_public_condition(&most_common_g, 6).unwrap(),
        PublicCondition::PermanentColorIsMostCommon {
            color: ManaColor::Green,
        }
    );

    let most_common_c = json!({
        "amount": 1,
        "counter_name": null,
        "fact": "permanent_color_is_most_common",
        "fact_parameter": "C",
        "kind": "public_fact_at_least",
        "predicate": null,
        "quantity": null,
        "schema_version": 7
    });
    assert!(
        lower_public_condition(&most_common_c, 6)
            .unwrap_err()
            .message
            .contains("colorless")
    );
}

#[test]
fn player_relative_quantity_decodes_exact_scope_before_arithmetic() {
    let battlefield = json!({
        "kind":"public_query_effect_amount","schema_version":1,"coefficient":2,
        "quantity":{"schema_version":1,"scope":"controller_zone","counter_name":null,
            "exclude_source":false,"exclude_attached_object":false,
            "query":{"zones":["battlefield"],"types_all":["creature"],"tapped":true}}
    });
    let mut raw = json!({
        "kind":"target_player_public_query_amount","schema_version":1,
        "target_index":0,"amount":battlefield
    });
    assert!(matches!(lower_amount(&raw, 6).unwrap(), AmountExpr::Adjusted { expr, arithmetic }
        if arithmetic.apply(3).unwrap() == 6
            && matches!(expr.as_ref(), AmountExpr::TargetPlayerBattlefieldCount { slot:0, predicate }
                if predicate.tapped == Some(true) && predicate.types_all == [CardType::Creature])));
    assert!(lower_amount(&raw, 5).is_err());
    raw["target_index"] = json!(1);
    assert!(lower_amount(&raw, 6).is_err());
    raw["target_index"] = json!(0);
    raw["amount"]["quantity"]["scope"] = json!("opponent_zones");
    assert!(lower_amount(&raw, 6).is_err());
    raw["amount"]["quantity"]["scope"] = json!("controller_zone");
    raw["amount"]["quantity"]["query"]["owner"] = json!("$controller");
    assert!(lower_amount(&raw, 6).is_err());

    let mut raw = json!({
        "kind":"per_player_public_query_life_loss_amount","schema_version":3,
        "relation":"controller_opponents","amount":{"minimum_counters":3,"life_loss":1}
    });
    assert!(matches!(lower_amount(&raw, 6).unwrap(), AmountExpr::OpponentLifeLoss(
        np_card_program::artifacts::quantity::OpponentLifeLoss::PoisonThreshold {
            minimum:3, loss:1
        })));
    raw["amount"]["minimum_counters"] = json!(0);
    assert!(lower_amount(&raw, 6).is_err());
    raw["amount"]["minimum_counters"] = json!(3);
    raw["relation"] = json!("all_players");
    assert!(lower_amount(&raw, 6).is_err());
}

#[test]
fn lowers_entry_x_and_cast_count_with_exact_arithmetic() {
    let mut raw = json!({"kind":"source_entry_x_amount","schema_version":1,"coefficient":1});
    let entry = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
    assert_eq!(lower_amount(&raw, 6).unwrap(), entry);
    assert!(lower_amount(&raw, 5).is_err());
    raw["coefficient"] = json!(-1);
    assert!(matches!(lower_amount(&raw, 6).unwrap(),
        AmountExpr::Adjusted { expr, arithmetic } if *expr == entry
            && arithmetic.apply(5).unwrap() == -5));
    raw["schema_version"] = json!(2);
    assert!(lower_amount(&raw, 6).is_err());
    raw["coefficient"] = json!(1);
    assert!(matches!(lower_amount(&raw, 6).unwrap(),
        AmountExpr::Adjusted { expr, arithmetic } if *expr == entry
            && arithmetic.apply(5).unwrap() == 3));
    raw["target_index"] = json!(0);
    assert!(lower_amount(&raw, 6).is_err());

    let mut raw = json!({
        "kind":"scalar_effect_amount","origin":"controller_commander_cast_count",
        "schema_version":1,"coefficient":1,"characteristic":null,
        "history_fact":null,"binding_id":null
    });
    assert!(matches!(lower_amount(&raw, 6).unwrap(),
        AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
            if quantity.domain == QueryDomain::ControllerCommanderCastCount));
    assert!(lower_amount(&raw, 5).is_err());
    raw["characteristic"] = json!("power");
    assert!(lower_amount(&raw, 6).is_err());
}

#[test]
fn lowers_w8_target_characteristic_scalar_amount() {
    let target_mv = json!({
        "kind": "scalar_effect_amount",
        "origin": "target_characteristic",
        "schema_version": 1,
        "characteristic": "mana_value",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert!(lower_amount(&target_mv, 5).is_err());
    assert_eq!(
        lower_amount(&target_mv, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::ManaValue,
        })
    );

    let target_power = json!({
        "kind": "scalar_effect_amount",
        "origin": "target_characteristic",
        "schema_version": 1,
        "characteristic": "power",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&target_power, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0,
            characteristic: PaidObjectCharacteristic::Power,
        })
    );

    let target_toughness_scaled = json!({
        "kind": "scalar_effect_amount",
        "origin": "target_characteristic",
        "schema_version": 1,
        "characteristic": "toughness",
        "coefficient": -1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&target_toughness_scaled, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: 0,
                characteristic: PaidObjectCharacteristic::Toughness,
            })),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );
}

#[test]
fn lowers_event_object_characteristic_scalar_amount() {
    let event_mv = json!({
        "kind": "scalar_effect_amount",
        "origin": "event_object_characteristic",
        "schema_version": 1,
        "characteristic": "mana_value",
        "coefficient": 1,
        "binding_id": "front:front:n1:scalar:x:be696867edf91c5f906bc7bc",
        "history_fact": null
    });
    assert!(lower_amount(&event_mv, 5).is_err());
    assert_eq!(
        lower_amount(&event_mv, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::ManaValue,
            read: ObjectRead::CurrentOrDeparture,
        })
    );

    let event_toughness = json!({
        "kind": "scalar_effect_amount",
        "origin": "event_object_characteristic",
        "schema_version": 1,
        "characteristic": "toughness",
        "coefficient": 1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&event_toughness, 6).unwrap(),
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Toughness,
            read: ObjectRead::CurrentOrDeparture,
        })
    );

    let event_power_scaled = json!({
        "kind": "scalar_effect_amount",
        "origin": "event_object_characteristic",
        "schema_version": 1,
        "characteristic": "power",
        "coefficient": -1,
        "binding_id": null,
        "history_fact": null
    });
    assert_eq!(
        lower_amount(&event_power_scaled, 6).unwrap(),
        AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Captured(
                BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power,
                    read: ObjectRead::CurrentOrDeparture,
                }
            )),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            },
        }
    );
}
