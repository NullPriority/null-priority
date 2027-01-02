//! Core quantity, devotion, turn-history, and public-fact tests.

#[cfg(test)]
mod small_history_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn attack_history_and_room_thresholds_bind_their_exact_public_facts() {
        let lower = |fact, amount| lower_public_condition(&json!({
            "schema_version":4,"kind":"public_fact_at_least","fact":fact,"amount":amount,
            "counter_name":null,"fact_parameter":null,"quantity":null,"predicate":null,
        }),6);
        assert_eq!(lower("opponent_hand_empty",1).unwrap(),PublicCondition::OpponentHasEmptyHand);
        assert!(lower("opponent_hand_empty",2).is_err());
        assert_eq!(lower("controller_unlocked_room_doors",2).unwrap(),
            PublicCondition::ControllerUnlockedRoomDoorsAtLeast { minimum:2 });
        assert!(lower("controller_unlocked_room_doors",0).is_err());
        assert_eq!(lower("controller_distinct_creatures_attacked_this_turn",2).unwrap(),
            PublicCondition::ControllerAttackedWithTwoDistinctCreatures);
        assert!(lower("controller_distinct_creatures_attacked_this_turn",0).is_err());
        assert_eq!(lower("controller_distinct_creatures_attacked_this_turn",3).unwrap(),
            PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { minimum:3 });
        assert_eq!(lower("source_attacked_battle_this_turn",1).unwrap(),
            PublicCondition::SourceAttackedBattleThisTurn);
        assert_eq!(lower("current_combat_after_blockers",1).unwrap(),PublicCondition::CurrentCombatAfterBlockers);
        assert_eq!(lower("first_combat_before_damage",1).unwrap(),PublicCondition::FirstCombatBeforeDamage);
        assert!(lower("first_combat_before_damage",2).is_err());
        assert!(lower("source_attacked_battle_this_turn",2).is_err());
    }
}


use super::*;
use serde_json::json;

#[test]
fn closed_stat_collections_preserve_zone_scope_and_source_exclusion() {
    let mut aggregate = json!({
        "schema_version": 2, "controller_relation": "source_controller",
        "characteristic": "mana_value", "reduction": "distinct_count",
        "query": {"zones": ["battlefield"], "excluded_types": ["land"]}
    });
    assert!(lower_stat_reduction(&aggregate, "distinct_count", 5).is_err());
    let battlefield = lower_stat_reduction(&aggregate, "distinct_count", 6).unwrap();
    assert_eq!(battlefield.reduction, QueryReduction::DistinctManaValues);
    assert_eq!(battlefield.predicate.controller, ControllerRelation::ContextController);
    assert_eq!(battlefield.predicate.types_none, vec![CardType::Land]);
    aggregate["query"] = json!({
        "zones": ["graveyard"], "token": false, "types_any": ["instant", "sorcery"]
    });
    let grave = lower_stat_reduction(&aggregate, "distinct_count", 6).unwrap();
    assert_eq!(grave.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller });
    assert_eq!(grave.predicate.controller, ControllerRelation::Any);
    assert_eq!(grave.predicate.types_any, vec![CardType::Instant, CardType::Sorcery]);
    aggregate["query"]["token"] = json!(true);
    assert!(lower_stat_reduction(&aggregate, "distinct_count", 6).is_err());
    aggregate["query"] = json!({"zones": ["battlefield"], "types_all": ["creature"]});
    aggregate["characteristic"] = json!("power");
    let power = lower_stat_reduction(&aggregate, "distinct_count", 6).unwrap();
    assert_eq!(power.reduction, QueryReduction::Distinct(EffectiveStat::Power));
    assert!(!power.predicate.exclude_source);
    aggregate["reduction"] = json!("maximum");
    for (version, stat) in [(5, "toughness"), (7, "power")] {
        aggregate["schema_version"] = json!(version);
        aggregate["characteristic"] = json!(stat);
        let other = lower_stat_reduction(&aggregate, "maximum", 6).unwrap();
        assert!(other.predicate.exclude_source);
    }
    aggregate["characteristic"] = json!("power_or_toughness");
    let either = lower_stat_reduction(&aggregate, "maximum", 6).unwrap();
    assert_eq!(either.domain, QueryDomain::Battlefield);
    assert_eq!(either.reduction, QueryReduction::MaximumPowerOrToughness);
    assert_eq!(either.predicate, ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controller: ControllerRelation::ContextController, exclude_source: true,
        ..ObjectPredicate::default()
    });
    let mut wrong = aggregate.clone();
    wrong["query"]["zones"] = json!(["graveyard"]);
    assert!(lower_stat_reduction(&wrong, "maximum", 6).is_err());
    wrong = aggregate.clone();
    wrong["schema_version"] = json!(5);
    assert!(lower_stat_reduction(&wrong, "maximum", 6).is_err());
    aggregate["characteristic"] = json!("power");
    aggregate["controller_relation"] = json!("source_opponents");
    assert!(lower_stat_reduction(&aggregate, "maximum", 6).is_err());
    aggregate["schema_version"] = json!(1);
    aggregate["query"]["state_predicate"] = json!({
        "entered_this_turn": false, "tapped": true, "counter_name": null,
        "minimum_counter_count": null
    });
    let tapped = lower_stat_reduction(&aggregate, "maximum", 6).unwrap();
    assert_eq!(tapped.predicate.tapped, Some(true));
    assert_eq!(tapped.predicate.controller, ControllerRelation::Opponent);
}

#[test]
fn controlled_subtype_entry_scalar_does_not_imply_nontoken() {
    let mut query = json!({
        "schema_version":14,"event":"permanent_entered","relation":"controller",
        "reduction":"count","creature_subtype":"goblin","types_all":[],"types_any":[],"excluded_types":[]
    });
    assert_eq!(lower_counted_history(&query,1).unwrap(),
        TurnMetric::ControlledSubtypeEntries { subtype:"goblin".into() });
    assert!(lower_counted_history(&query,2).is_err());
    query["token"] = json!(false);
    assert!(lower_counted_history(&query,1).is_err());
}

#[test]
fn counted_zone_history_validates_exact_filters_and_roundtrips() {
    let mut raw = json!({
        "schema_version":3, "event":"permanent_died", "relation":"any_player", "reduction":"count",
        "token":false, "types_all":["creature"], "types_any":[], "excluded_types":[], "creature_subtype":null
    });
    assert_eq!(lower_counted_history(&raw, 1).unwrap(), TurnMetric::NontokenCreaturesDied);
    raw["relation"] = json!("graveyard_owner");
    assert!(lower_counted_history(&raw, 1).is_err());
    raw["schema_version"] = json!(11);
    assert_eq!(lower_counted_history(&raw, 1).unwrap(), TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard);
    raw["schema_version"] = json!(3);
    raw["relation"] = json!("any_player");
    raw["types_all"] = json!([]);
    raw["token"] = Value::Null;
    raw["creature_subtype"] = json!("bear");
    let metric = lower_counted_history(&raw, 2).unwrap();
    let wire = serde_json::to_vec(&metric).unwrap();
    assert_eq!(serde_json::from_slice::<TurnMetric>(&wire).unwrap(), metric);
    raw["types_any"] = json!(["enchantment"]);
    assert!(lower_counted_history(&raw, 2).is_err());
    let mut threshold = json!({
        "schema_version":10, "event":"card_drawn", "relation":"opponents",
        "reduction":"count_players_at_least_two", "types_all":[], "types_any":[], "excluded_types":[]
    });
    assert_eq!(lower_counted_history(&threshold, 1).unwrap(), TurnMetric::OpponentsWhoDrewAtLeastTwo);
    threshold["event"] = json!("permanent_entered");
    assert!(lower_counted_history(&threshold, 1).is_err());
    threshold["types_all"] = json!(["land"]);
    assert_eq!(lower_counted_history(&threshold, 1).unwrap(), TurnMetric::OpponentsWhoHadTwoLandsEnter);
}

#[test]
fn creature_death_scalar_preserves_departing_controller() {
    let mut raw = json!({
        "kind": "scalar_effect_amount", "origin": "public_turn_history_count",
        "characteristic": null, "coefficient": 1, "schema_version": 10,
        "binding_id": null, "history_fact": null,
        "history_count": {
            "schema_version": 1, "relation": "controller", "event": "creature_died",
            "reduction": "count", "excluded_types": [], "types_all": [], "types_any": []
        }
    });
    assert!(lower_amount(&raw, 5).is_err());
    for binding in [Value::Null, json!("front:scalar:x")] {
        raw["binding_id"] = binding;
        assert!(matches!(
            lower_amount(&raw, 6).unwrap(),
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                        scope: ZoneScope::Controller
                    }),
                    reduction: QueryReduction::Count, ..
                }, read: ObjectRead::Current
            }
        ));
    }
    raw["history_count"]["relation"] = json!("graveyard_owner");
    assert!(lower_amount(&raw, 6).is_err());
    raw["history_count"]["relation"] = json!("controller");
    raw["history_count"]["token"] = json!(false);
    assert!(lower_amount(&raw, 6).is_err());
}

#[test]
fn additive_named_batch_requires_an_exact_controller_graveyard_count() {
    let mut raw = json!({
        "kind": "public_query_effect_amount", "schema_version": 1, "coefficient": 1,
        "quantity": {
            "schema_version": 7, "counter_name": null, "exclude_source": false,
            "exclude_attached_object": false, "literal_name": "Example",
            "mana_colors": [], "multiplier": 1, "offset": 2, "scope": "controller_zone",
            "reduction": "object_count", "query": {"zones": ["graveyard"], "token": false}
        }
    });
    assert!(is_named_graveyard_batch(&lower_amount(&raw, 6).unwrap()));
    raw["quantity"]["offset"] = json!(-2);
    assert!(!is_named_graveyard_batch(&lower_amount(&raw, 6).unwrap()));
    raw["quantity"]["offset"] = json!(2);
    raw["quantity"]["query"]["token"] = Value::Null;
    assert!(!is_named_graveyard_batch(&lower_amount(&raw, 6).unwrap()));
}

#[test]
fn lowers_multi_color_devotion_and_zone_domains() {
    let devotion_br = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "devotion",
        "mana_colors": ["B", "R"],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    let qty = lower_public_query(&devotion_br, 6).unwrap();
    assert_eq!(
        qty.domain,
        QueryDomain::ControllerDevotionColors(
            ColorSet::from_colors(&[ManaColor::Black, ManaColor::Red]).unwrap()
        )
    );
    assert!(lower_public_query(&devotion_br, 5).is_err());

    let delirium = json!({
        "schema_version": 1,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_types",
        "query": { "zones": ["graveyard"] }
    });
    let delirium_qty = lower_public_query(&delirium, 6).unwrap();
    assert_eq!(
        delirium_qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(delirium_qty.reduction, QueryReduction::DistinctTypes);
    assert!(lower_public_query(&delirium, 5).is_err());

    let domain = json!({
        "schema_version": 1,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_basic_land_types",
        "query": { "zones": ["battlefield"], "types_all": ["land"] }
    });
    let domain_qty = lower_public_query(&domain, 6).unwrap();
    assert_eq!(
        domain_qty.domain,
        QueryDomain::BasicLandTypes {
            scope: ZoneScope::Controller
        }
    );

    let distinct_card_types = json!({
        "schema_version": 1,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_card_types",
        "query": { "zones": ["graveyard"] }
    });
    let dct_qty = lower_public_query(&distinct_card_types, 6).unwrap();
    assert_eq!(dct_qty.reduction, QueryReduction::DistinctTypes);
}

#[test]
fn lowers_public_query_amount_with_inner_arithmetic_and_cr107_rounding() {
    let amt = json!({
        "schema_version": 1,
        "kind": "public_query_effect_amount",
        "coefficient": 1,
        "quantity": {
            "schema_version": 1,
            "scope": "all_players",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "reduction": "object_count",
            "multiplier": 1,
            "offset": 1,
            "divide_round_down": 2,
            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
        }
    });
    let lowered = lower_amount(&amt, 6).unwrap();
    match lowered {
        AmountExpr::Adjusted { arithmetic, .. } => {
            assert_eq!(arithmetic.apply(4).unwrap(), 2);
            assert_eq!(arithmetic.apply(5).unwrap(), 3);
            assert_eq!(arithmetic.apply(i32::MAX).unwrap(), 1_073_741_824);
            let overflow = AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            };
            assert!(overflow.apply(i32::MAX).is_err());
        }
        other => panic!("expected AmountExpr::Adjusted, got {other:?}"),
    }
}

#[test]
fn lowers_turn_history_and_adjusted_amounts() {
    let spells = json!({
        "schema_version": 1,
        "metric": "spells_cast_this_turn",
        "scope": "all_players"
    });
    let qty = lower_public_query(&spells, 6).unwrap();
    assert_eq!(
        qty.domain,
        QueryDomain::TurnHistory(TurnMetric::SpellsCast {
            scope: ZoneScope::AllPlayers
        })
    );

    let adjusted = json!({
        "schema_version": 1,
        "kind": "adjusted_effect_amount",
        "expr": 5,
        "multiplier": 2,
        "offset": 1,
        "divide_round_up": 3
    });
    let expr = lower_amount(&adjusted, 6).unwrap();
    assert!(matches!(
        expr,
        AmountExpr::Adjusted {
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 1,
                divisor: Some(3),
                rounding: Some(RoundingMode::Up),
            },
            ..
        }
    ));
    assert!(lower_amount(&adjusted, 5).is_err());

    let both_divisors = json!({
        "schema_version": 1,
        "kind": "adjusted_effect_amount",
        "expr": 5,
        "divide_round_down": 2,
        "divide_round_up": 2
    });
    assert!(lower_amount(&both_divisors, 6).is_err());
}

#[test]
fn life_thresholds_and_departure_facts_preserve_controller_scope() {
    let history = |metric| PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(metric), predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    };
    for (fact, amount, expected) in [
        ("controller_at_or_above_starting_life", 1, PublicCondition::ControllerLifeAboveStartingAtLeast { minimum: 0 }),
        ("controller_at_or_below_half_starting_life", 1, PublicCondition::ControllerAtOrBelowHalfStartingLife),
        ("controller_life_above_starting", 10, PublicCondition::ControllerLifeAboveStartingAtLeast { minimum: 10 }),
        ("controller_permanent_left_this_turn", 1, history(TurnMetric::PermanentsLeft {
            scope: ZoneScope::Controller, exclude_lands: false,
        })),
        ("controller_permanents_sacrificed_this_turn", 1, history(TurnMetric::PermanentsSacrificed {
            scope: ZoneScope::Controller, card_type: None,
        })),
    ] {
        let mut raw = json!({"schema_version":4,"kind":"public_fact_at_least","amount":amount,
            "counter_name":null,"quantity":null,"predicate":null,"fact":fact,"fact_parameter":null});
        assert_eq!(lower_public_condition(&raw, 6).unwrap(), expected);
        raw["fact_parameter"] = json!("opponent");
        assert!(lower_public_condition(&raw, 6).is_err());
    }
}

#[test]
fn exact_public_thresholds_preserve_comparison_scope_and_replay() {
    for (fact, minimum, param) in [
        ("controller_committed_crime_this_turn",1,None),
        ("controller_completed_a_dungeon",1,None),
        ("controller_graveyard_distinct_mana_values",5,None),
        ("controller_life_above_starting",7,None),
        ("controller_other_creatures_entered_this_turn",1,None),
        ("controller_distinct_creatures_attacked_this_turn",2,None),
        ("opponent_has_greater_metric",1,Some("hand_count")),
        ("opponent_has_greater_metric",1,Some("land_count")),
        ("any_library_count_at_most",1,Some("20")),
        ("any_graveyard_count_at_least",1,Some("20")),
    ] {
        let mut raw = json!({"schema_version":4,"kind":"public_fact_at_least","amount":minimum,
            "counter_name":null,"quantity":null,"predicate":null,"fact":fact,"fact_parameter":param});
        assert!(lower_public_condition(&raw, 5).is_err());
        let condition = lower_public_condition(&raw, 6).unwrap();
        assert_eq!(serde_json::from_slice::<PublicCondition>(&serde_json::to_vec(&condition).unwrap()).unwrap(),condition);
        raw["fact_parameter"] = json!("foreign");
        assert!(lower_public_condition(&raw,6).is_err());
    }
}

#[test]
fn owned_public_spell_collection_is_two_scoped_terms_with_one_offset() {
    let mut raw = json!({"schema_version":5,"scope":"controller_zone",
        "exclude_source":false,"exclude_attached_object":false,"counter_name":null,
        "mana_colors":[],"multiplier":1,"offset":0,"reduction":"object_count",
        "query":{"zones":["exile","graveyard"],"token":false,"types_any":["instant","sorcery"]}});
    let q = lower_public_query(&raw,6).unwrap();
    assert!(matches!(q.domain,QueryDomain::Sum { terms } if terms.len()==2));
    raw["offset"] = json!(1);
    let wrapper = json!({"kind":"public_query_effect_amount","schema_version":2,
        "binding_id":"front:q","coefficient":1,"quantity":raw.clone()});
    assert!(matches!(lower_amount(&wrapper,6).unwrap(), AmountExpr::Adjusted { arithmetic, .. }
        if arithmetic.offset == 1));
    raw["offset"] = json!(0);
    raw["query"]["zones"] = json!(["hand","graveyard"]);
    assert!(lower_public_query(&raw,6).is_err());
}

#[test]
fn renowned_is_an_incarnation_designation_not_a_quantity() {
    let mut cond = json!({
        "schema_version": 4, "kind": "public_fact_at_least", "fact": "source_renowned",
        "amount": 1, "counter_name": null, "fact_parameter": null, "predicate": null, "quantity": null
    });
    assert_eq!(lower_public_condition(&cond, 6).unwrap(), PublicCondition::SourceRenowned);
    assert!(lower_public_condition(&cond, 5).is_err());
    cond["amount"] = json!(2);
    assert!(lower_public_condition(&cond, 6).is_err());
}

#[test]
fn public_controller_facts_and_counts_preserve_exact_scopes() {
    for fact in ["controller_attacked_this_turn", "controller_hand_advantage",
        "controller_lands_entered_this_turn"] {
        let mut raw = json!({
            "schema_version":4,"kind":"public_fact_at_least","fact":fact,"amount":1,
            "counter_name":null,"predicate":null,"quantity":null,"fact_parameter":null
        });
        let condition = lower_public_condition(&raw, 6).unwrap();
        assert!(lower_public_condition(&raw, 5).is_err());
        assert_eq!(serde_json::from_slice::<PublicCondition>(
            &serde_json::to_vec(&condition).unwrap()).unwrap(), condition);
        raw["amount"] = json!(2);
        assert!(lower_public_condition(&raw, 6).is_err());
        raw["amount"] = json!(1);
        raw["fact_parameter"] = json!("opponents");
        assert!(lower_public_condition(&raw, 6).is_err());
    }
    for (fact, expected) in [
        ("cards_discarded", TurnMetric::CardsDiscarded { scope: ZoneScope::Controller }),
        ("creatures_died", TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers }),
    ] {
        let mut raw = json!({
            "schema_version":1,"kind":"scalar_effect_amount","origin":"public_turn_history",
            "coefficient":1,"history_fact":fact,"characteristic":null,"binding_id":null
        });
        let AmountExpr::PublicQuery { quantity, .. } = lower_amount(&raw, 6).unwrap() else {
            panic!("expected public count")
        };
        assert_eq!(quantity.domain, QueryDomain::TurnHistory(expected));
        raw["coefficient"] = json!(2);
        assert!(lower_amount(&raw, 6).is_err());
    }
}

#[test]
fn restricted_counter_and_subtype_history_reject_adjacent_filters() {
    let mut raw = json!({
        "schema_version":8,"kind":"history_count_at_least","amount":1,"counter_name":null,
        "history_query":{
            "schema_version":7,"event":"permanent_plus_one_counters_placed","relation":"controller",
            "source_only":true,"reduction":"count","types_all":[],"types_any":[],"excluded_types":[]
        }
    });
    assert_eq!(lower_public_condition(&raw, 6).unwrap(),
        PublicCondition::ControllerPutPlusOneOnSourceThisTurn);
    raw["history_query"]["source_only"] = json!(false);
    assert!(lower_public_condition(&raw, 6).is_err());
    raw["history_query"] = json!({
        "schema_version":14,"event":"permanent_entered","relation":"controller",
        "creature_subtype":"frog","reduction":"count","types_all":[],"types_any":[],"excluded_types":[]
    });
    assert!(matches!(lower_public_condition(&raw, 6).unwrap(),
        PublicCondition::ControlledSubtypeEnteredThisTurn { .. }));
    raw["history_query"]["creature_subtype"] = json!("Frog");
    assert!(lower_public_condition(&raw, 6).is_err());
}

#[test]
fn lowers_v6_public_fact_conditions() {
    let cond = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "delirium",
        "fact_parameter": null,
        "amount": 4,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert!(lower_public_condition(&cond, 5).is_err());
    let lowered = lower_public_condition(&cond, 6).unwrap();
    assert!(matches!(
        lowered,
        PublicCondition::QuantityAtLeast {
            minimum: 4,
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller
                },
                reduction: QueryReduction::DistinctTypes,
                ..
            },
            ..
        }
    ));
}

#[test]
fn lowers_controller_hand_count_and_spell_cast_count_conditions() {
    let hand = json!({
        "schema_version": 1,
        "kind": "controller_hand_count_at_least",
        "amount": 4,
        "counter_name": null
    });
    let lowered_hand = lower_public_condition(&hand, 1).unwrap();
    assert_eq!(
        lowered_hand,
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 4,
        }
    );

    let spells = json!({
        "schema_version": 1,
        "kind": "controller_spell_cast_count_at_least",
        "amount": 2,
        "counter_name": null
    });
    assert!(lower_public_condition(&spells, 5).is_err());
    let lowered_spells = lower_public_condition(&spells, 6).unwrap();
    assert_eq!(
        lowered_spells,
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        }
    );

    // Adjacent rejected cases
    let neg_hand = json!({
        "schema_version": 1,
        "kind": "controller_hand_count_at_least",
        "amount": -1,
        "counter_name": null
    });
    assert!(lower_public_condition(&neg_hand, 6).is_err());

    let hand_with_counter = json!({
        "schema_version": 1,
        "kind": "controller_hand_count_at_least",
        "amount": 4,
        "counter_name": "charge"
    });
    assert!(lower_public_condition(&hand_with_counter, 6).is_err());

    let neg_spells = json!({
        "schema_version": 1,
        "kind": "controller_spell_cast_count_at_least",
        "amount": -1,
        "counter_name": null
    });
    assert!(lower_public_condition(&neg_spells, 6).is_err());

    let hand_at_most = json!({
        "schema_version": 1,
        "kind": "controller_hand_count_at_most",
        "amount": 1,
        "counter_name": null
    });
    assert!(lower_public_condition(&hand_at_most, 5).is_err());
    assert_eq!(
        lower_public_condition(&hand_at_most, 6).unwrap(),
        PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            maximum: 1,
        }
    );

    let controller_turn = json!({
        "schema_version": 1,
        "kind": "controller_turn",
        "amount": null,
        "counter_name": null
    });
    assert!(lower_public_condition(&controller_turn, 5).is_err());
    assert_eq!(
        lower_public_condition(&controller_turn, 6).unwrap(),
        PublicCondition::ControllerTurn
    );
}

#[test]
fn lowers_v6_turn_metrics_and_new_public_conditions() {
    for (metric, expected) in [
        (
            "noncreature_spells_cast",
            TurnMetric::NoncreatureSpellsCast {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "noncreature_spells_cast_this_turn",
            TurnMetric::NoncreatureSpellsCast {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "instant_or_sorcery_spells_cast",
            TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::Opponent,
            },
        ),
        (
            "instant_or_sorcery_spells_cast_this_turn",
            TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::Opponent,
            },
        ),
        (
            "cards_drawn",
            TurnMetric::CardsDrawn {
                scope: ZoneScope::AllPlayers,
            },
        ),
        (
            "cards_drawn_this_turn",
            TurnMetric::CardsDrawn {
                scope: ZoneScope::AllPlayers,
            },
        ),
    ] {
        let scope = match expected {
            TurnMetric::NoncreatureSpellsCast { scope }
            | TurnMetric::InstantOrSorcerySpellsCast { scope }
            | TurnMetric::CardsDrawn { scope } => match scope {
                ZoneScope::Controller => "controller_zone",
                ZoneScope::Opponent => "opponent_zone",
                ZoneScope::AllPlayers => "all_players",
                ZoneScope::TargetPlayer => "target_player",
                ZoneScope::EachPlayer => "each_player",
            },
            _ => unreachable!(),
        };
        let raw = json!({
            "schema_version": 1,
            "metric": metric,
            "scope": scope
        });
        assert!(lower_public_query(&raw, 5).is_err());
        let qty = lower_public_query(&raw, 6).unwrap();
        assert_eq!(qty.domain, QueryDomain::TurnHistory(expected));
        assert_eq!(qty.predicate, ObjectPredicate::default());
        assert_eq!(qty.reduction, QueryReduction::Count);
    }

    // Boolean v1 source-counter-envelope conditions (all v6-gated).
    for (kind, expected) in [
        ("controller_turn", PublicCondition::ControllerTurn),
        ("other_turn", PublicCondition::OtherTurn),
        (
            "controller_has_citys_blessing",
            PublicCondition::ControllerHasCitysBlessing,
        ),
        (
            "source_entered_this_turn",
            PublicCondition::SourceEnteredThisTurn,
        ),
        (
            "controller_is_monarch",
            PublicCondition::ControllerIsMonarch,
        ),
    ] {
        let raw = json!({
            "schema_version": 1,
            "kind": kind,
            "amount": null,
            "counter_name": null
        });
        assert!(lower_public_condition(&raw, 5).is_err());
        assert_eq!(lower_public_condition(&raw, 6).unwrap(), expected);

        let with_amount = json!({
            "schema_version": 1,
            "kind": kind,
            "amount": 1,
            "counter_name": null
        });
        assert!(lower_public_condition(&with_amount, 6).is_err());
    }

    // Numeric v1 source-counter-envelope conditions (all v6-gated).
    let draw_two = json!({
        "schema_version": 1,
        "kind": "controller_draw_count_at_least",
        "amount": 2,
        "counter_name": null
    });
    assert!(lower_public_condition(&draw_two, 5).is_err());
    assert_eq!(
        lower_public_condition(&draw_two, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        }
    );

    let noncreature_two = json!({
        "schema_version": 1,
        "kind": "controller_noncreature_spell_cast_count_at_least",
        "amount": 2,
        "counter_name": null
    });
    assert!(lower_public_condition(&noncreature_two, 5).is_err());
    assert_eq!(
        lower_public_condition(&noncreature_two, 6).unwrap(),
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        }
    );

    let instant_sorcery = json!({
        "schema_version": 1,
        "kind": "controller_instant_sorcery_cast_count_at_least",
        "amount": 1,
        "counter_name": null
    });
    assert!(lower_public_condition(&instant_sorcery, 5).is_err());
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

    let total_counters = json!({
        "schema_version": 1,
        "kind": "source_total_counters_at_least",
        "amount": 4,
        "counter_name": null
    });
    assert!(lower_public_condition(&total_counters, 5).is_err());
    assert_eq!(
        lower_public_condition(&total_counters, 6).unwrap(),
        PublicCondition::SourceTotalCountersAtLeast { minimum: 4 }
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 1,
                "kind": "source_total_counters_at_least",
                "amount": 0,
                "counter_name": null
            }),
            6
        )
        .is_err()
    );

    let opp_poison = json!({
        "schema_version": 1,
        "kind": "opponent_poison_counter_at_least",
        "amount": 3,
        "counter_name": null
    });
    assert!(lower_public_condition(&opp_poison, 5).is_err());
    assert_eq!(
        lower_public_condition(&opp_poison, 6).unwrap(),
        PublicCondition::OpponentPoisonAtLeast { minimum: 3 }
    );
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 1,
                "kind": "opponent_poison_counter_at_least",
                "amount": 0,
                "counter_name": null
            }),
            6
        )
        .is_err()
    );

    let life_min = json!({
        "schema_version": 1,
        "kind": "controller_life_at_least",
        "amount": 30,
        "counter_name": null
    });
    assert!(lower_public_condition(&life_min, 5).is_err());
    assert_eq!(
        lower_public_condition(&life_min, 6).unwrap(),
        PublicCondition::ControllerLifeAtLeast { minimum: 30 }
    );

    let life_max = json!({
        "schema_version": 1,
        "kind": "controller_life_at_most",
        "amount": 5,
        "counter_name": null
    });
    assert!(lower_public_condition(&life_max, 5).is_err());
    assert_eq!(
        lower_public_condition(&life_max, 6).unwrap(),
        PublicCondition::ControllerLifeAtMost { maximum: 5 }
    );

    let opp_life_max = json!({
        "schema_version": 1,
        "kind": "opponent_life_at_most",
        "amount": 10,
        "counter_name": null
    });
    assert!(lower_public_condition(&opp_life_max, 5).is_err());
    assert_eq!(
        lower_public_condition(&opp_life_max, 6).unwrap(),
        PublicCondition::OpponentLifeAtMost { maximum: 10 }
    );

    // Negative thresholds fail closed for counts.
    for kind in [
        "controller_hand_count_at_most",
        "controller_draw_count_at_least",
        "controller_noncreature_spell_cast_count_at_least",
        "controller_instant_sorcery_cast_count_at_least",
    ] {
        assert!(
            lower_public_condition(
                &json!({
                    "schema_version": 1,
                    "kind": kind,
                    "amount": -1,
                    "counter_name": null
                }),
                6
            )
            .is_err()
        );
    }

    // Negative life thresholds stay valid (i32).
    assert_eq!(
        lower_public_condition(
            &json!({
                "schema_version": 1,
                "kind": "controller_life_at_most",
                "amount": 0,
                "counter_name": null
            }),
            6
        )
        .unwrap(),
        PublicCondition::ControllerLifeAtMost { maximum: 0 }
    );

    // Real corpus payload: Raving Oni-Slave (query_count_at_most sv=2).
    let raving = json!({
        "amount": 0,
        "counter_name": null,
        "kind": "query_count_at_most",
        "predicate": null,
        "quantity": {
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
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
                "subtypes_all": ["demon"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "schema_version": 1,
            "scope": "controller_zone"
        },
        "schema_version": 2
    });
    assert!(lower_public_condition(&raving, 5).is_err());
    assert!(matches!(
        lower_public_condition(&raving, 6).unwrap(),
        PublicCondition::QuantityAtMost { maximum: 0, .. }
    ));

    let neg_qcam = json!({
        "amount": -1,
        "counter_name": null,
        "kind": "query_count_at_most",
        "predicate": null,
        "quantity": {
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            "schema_version": 1,
            "scope": "controller_zone"
        },
        "schema_version": 2
    });
    assert!(lower_public_condition(&neg_qcam, 6).is_err());

    // Real corpus payload: Blood Baron of Vizkopa (all sv=6).
    let blood_baron = json!({
        "amount": null,
        "counter_name": null,
        "kind": "all",
        "schema_version": 6,
        "terms": [
            {
                "amount": 30,
                "counter_name": null,
                "kind": "controller_life_at_least",
                "schema_version": 1
            },
            {
                "amount": 10,
                "counter_name": null,
                "kind": "opponent_life_at_most",
                "schema_version": 1
            }
        ]
    });
    assert!(lower_public_condition(&blood_baron, 5).is_err());
    assert_eq!(
        lower_public_condition(&blood_baron, 6).unwrap(),
        PublicCondition::All {
            conditions: vec![
                PublicCondition::ControllerLifeAtLeast { minimum: 30 },
                PublicCondition::OpponentLifeAtMost { maximum: 10 },
            ],
        }
    );

    let any_cond = json!({
        "amount": null,
        "counter_name": null,
        "kind": "any",
        "schema_version": 6,
        "terms": [
            {
                "amount": null,
                "counter_name": null,
                "kind": "source_entered_this_turn",
                "schema_version": 1
            },
            {
                "amount": 1,
                "counter_name": null,
                "kind": "controller_is_monarch",
                "schema_version": 1
            }
        ]
    });
    // Rejects when any child fails closed.
    assert!(lower_public_condition(&any_cond, 6).is_err());

    let valid_any = json!({
        "amount": null,
        "counter_name": null,
        "kind": "any",
        "schema_version": 6,
        "terms": [
            {
                "amount": null,
                "counter_name": null,
                "kind": "source_entered_this_turn",
                "schema_version": 1
            },
            {
                "amount": null,
                "counter_name": null,
                "kind": "controller_is_monarch",
                "schema_version": 1
            }
        ]
    });
    assert_eq!(
        lower_public_condition(&valid_any, 6).unwrap(),
        PublicCondition::Any {
            conditions: vec![
                PublicCondition::SourceEnteredThisTurn,
                PublicCondition::ControllerIsMonarch,
            ],
        }
    );

    // Compound fail-closed checks: empty, > MAX_PUBLIC_CONDITION_CHILDREN, > MAX_PUBLIC_CONDITION_DEPTH, wrong schema_version.
    let empty_all = json!({
        "amount": null,
        "counter_name": null,
        "kind": "all",
        "schema_version": 6,
        "terms": []
    });
    assert!(lower_public_condition(&empty_all, 6).is_err());

    let bad_sv_all = json!({
        "amount": null,
        "counter_name": null,
        "kind": "all",
        "schema_version": 1,
        "terms": [
            {
                "amount": null,
                "counter_name": null,
                "kind": "controller_turn",
                "schema_version": 1
            }
        ]
    });
    assert!(lower_public_condition(&bad_sv_all, 6).is_err());

    let leaf = json!({
        "amount": null,
        "counter_name": null,
        "kind": "controller_turn",
        "schema_version": 1
    });
    let too_wide = json!({
        "amount": null,
        "counter_name": null,
        "kind": "any",
        "schema_version": 6,
        "terms": vec![leaf.clone(); MAX_PUBLIC_CONDITION_CHILDREN + 1]
    });
    assert!(lower_public_condition(&too_wide, 6).is_err());

    let mut deep_ok = leaf.clone();
    for _ in 0..MAX_PUBLIC_CONDITION_DEPTH {
        deep_ok = json!({
            "amount": null,
            "counter_name": null,
            "kind": "all",
            "schema_version": 6,
            "terms": [deep_ok]
        });
    }
    assert!(lower_public_condition(&deep_ok, 6).is_ok());

    let too_deep = json!({
        "amount": null,
        "counter_name": null,
        "kind": "all",
        "schema_version": 6,
        "terms": [deep_ok]
    });
    assert!(lower_public_condition(&too_deep, 6).is_err());

    // Real corpus public_fact_at_least aliases.
    for (fact, amount, expected) in [
        (
            "controller_graveyard_distinct_card_types",
            4,
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::Controller,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctTypes,
                },
                minimum: 4,
            },
        ),
        (
            "controller_life_gained_this_turn",
            3,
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
        ),
        (
            "controller_life_lost_this_turn",
            1,
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            },
        ),
        (
            "opponent_lost_life_this_turn",
            1,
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
            },
        ),
    ] {
        let cond = json!({
            "schema_version": 4,
            "kind": "public_fact_at_least",
            "fact": fact,
            "fact_parameter": null,
            "amount": amount,
            "counter_name": null,
            "predicate": null,
            "quantity": null
        });
        assert!(lower_public_condition(&cond, 5).is_err());
        assert_eq!(lower_public_condition(&cond, 6).unwrap(), expected);
    }

    // Reject multiplayer-ambiguous opponent_lost_life_this_turn > 1 and unexpected fact_parameter.
    assert!(
        lower_public_condition(
            &json!({
                "schema_version": 4,
                "kind": "public_fact_at_least",
                "fact": "opponent_lost_life_this_turn",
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
                "fact": "controller_life_gained_this_turn",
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
}

#[test]
fn lowers_v2_non_devotion_quantity_envelopes_and_rejects_adjacent_cases() {
    let domain_v2 = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_basic_land_types",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"], "types_all": ["land"] }
    });
    assert!(lower_public_query(&domain_v2, 5).is_err());
    let domain_qty = lower_public_query(&domain_v2, 6).unwrap();
    assert_eq!(
        domain_qty.domain,
        QueryDomain::BasicLandTypes {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(domain_qty.reduction, QueryReduction::Count);

    let delirium_v2 = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_card_types",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["graveyard"], "token": false }
    });
    let delirium_qty = lower_public_query(&delirium_v2, 6).unwrap();
    assert_eq!(
        delirium_qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(delirium_qty.reduction, QueryReduction::DistinctTypes);
    assert_eq!(delirium_qty.predicate.token, Some(false));

    let gy_count_v2 = json!({
        "schema_version": 2,
        "scope": "opponent_zones",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["graveyard"], "token": false }
    });
    let gy_qty = lower_public_query(&gy_count_v2, 6).unwrap();
    assert_eq!(
        gy_qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Opponent
        }
    );
    assert_eq!(gy_qty.reduction, QueryReduction::Count);
    assert_eq!(gy_qty.predicate.token, Some(false));

    let distinct_colors_v2 = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "distinct_colors",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    let dc_qty = lower_public_query(&distinct_colors_v2, 6).unwrap();
    assert_eq!(dc_qty.domain, QueryDomain::Battlefield);
    assert_eq!(dc_qty.reduction, QueryReduction::DistinctColors);

    let attached_v2 = json!({
        "schema_version": 2,
        "scope": "attached_to_source",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"], "subtypes_any": ["aura", "equipment"] }
    });
    let att_qty = lower_public_query(&attached_v2, 6).unwrap();
    assert_eq!(att_qty.domain, QueryDomain::AttachedToSource);
    assert_eq!(att_qty.reduction, QueryReduction::Count);

    let amt_v2 = json!({
        "schema_version": 1,
        "kind": "public_query_effect_amount",
        "coefficient": 1,
        "quantity": {
            "schema_version": 2,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "reduction": "object_count",
            "mana_colors": [],
            "multiplier": 2,
            "offset": 1,
            "query": { "zones": ["graveyard"], "types_all": ["creature"], "token": false }
        }
    });
    let lowered_amt = lower_amount(&amt_v2, 6).unwrap();
    assert!(matches!(
        lowered_amt,
        AmountExpr::Adjusted {
            arithmetic: AmountArithmetic {
                multiplier: 2,
                offset: 1,
                divisor: None,
                rounding: None,
            },
            ..
        }
    ));

    // Adjacent rejected cases
    let bad_colors = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": ["R"],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&bad_colors, 6).is_err());

    let direct_non_identity = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 2,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&direct_non_identity, 6).is_err());

    let non_null_counter = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": "charge",
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&non_null_counter, 6).is_err());

    let bad_attached_exclusion = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": true,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&bad_attached_exclusion, 6).is_err());
}

#[test]
fn lowers_live_battlefield_quantity_and_rejects_adjacent_cases() {
    let mana_geyser = json!({
        "schema_version": 1,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_opponents",
        "exclude_source": false,
        "query": {
            "zones": ["battlefield"],
            "types_all": ["land"],
            "tapped": true
        }
    });
    let qty = lower_public_query(&mana_geyser, 6).unwrap();
    assert_eq!(qty.domain, QueryDomain::Battlefield);
    assert_eq!(qty.reduction, QueryReduction::Count);
    assert_eq!(qty.predicate.controller, ControllerRelation::Opponent);
    assert_eq!(qty.predicate.types_all, vec![CardType::Land]);
    assert_eq!(qty.predicate.tapped, Some(true));
    assert!(!qty.predicate.exclude_source);

    let wrapped = json!({
        "schema_version": 1,
        "kind": "public_query_effect_amount",
        "coefficient": 1,
        "quantity": mana_geyser
    });
    let amt = lower_amount(&wrapped, 6).unwrap();
    assert!(matches!(
        amt,
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                ..
            },
            read: ObjectRead::Current
        }
    ));

    let controller_qty = json!({
        "schema_version": 1,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_controller",
        "exclude_source": true,
        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
    });
    let lowered_ctrl = lower_public_query(&controller_qty, 6).unwrap();
    assert_eq!(
        lowered_ctrl.predicate.controller,
        ControllerRelation::ContextController
    );
    assert!(lowered_ctrl.predicate.exclude_source);

    let any_qty = json!({
        "schema_version": 1,
        "kind": "live_battlefield_quantity",
        "controller_relation": "any",
        "exclude_source": false,
        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
    });
    assert_eq!(
        lower_public_query(&any_qty, 6)
            .unwrap()
            .predicate
            .controller,
        ControllerRelation::Any
    );

    // Adjacent rejected cases
    let bad_rel = json!({
        "schema_version": 1,
        "kind": "live_battlefield_quantity",
        "controller_relation": "target_controller",
        "exclude_source": false,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&bad_rel, 6).is_err());

    let non_bf = json!({
        "schema_version": 1,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_opponents",
        "exclude_source": false,
        "query": { "zones": ["graveyard"] }
    });
    assert!(lower_public_query(&non_bf, 6).is_err());

    let bad_sv = json!({
        "schema_version": 2,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_opponents",
        "exclude_source": false,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&bad_sv, 5).is_err());

    let bad_sv_v3 = json!({
        "schema_version": 3,
        "kind": "live_battlefield_quantity",
        "controller_relation": "source_opponents",
        "exclude_source": false,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&bad_sv_v3, 6).is_err());
}

#[test]
fn lowers_v5_v6_object_count_envelopes_and_chroma_devotion() {
    let hand_all_v5 = json!({
        "schema_version": 5,
        "scope": "all_zones",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["hand"] }
    });
    assert!(lower_public_query(&hand_all_v5, 5).is_err());
    let hand_qty = lower_public_query(&hand_all_v5, 6).unwrap();
    assert_eq!(
        hand_qty.domain,
        QueryDomain::Hand {
            scope: ZoneScope::AllPlayers
        }
    );
    assert_eq!(hand_qty.reduction, QueryReduction::Count);

    let flying_v6 = json!({
        "schema_version": 6,
        "scope": "all_zones",
        "counter_name": null,
        "exclude_source": true,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": {
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "keywords_all": ["flying"]
        }
    });
    let flying_qty = lower_public_query(&flying_v6, 6).unwrap();
    assert_eq!(flying_qty.domain, QueryDomain::Battlefield);
    assert!(flying_qty.predicate.exclude_source);
    assert_eq!(flying_qty.predicate.keywords_all, vec![Keyword::Flying]);

    // Multi-zone v5 stays rejected
    let multi_zone_v5 = json!({
        "schema_version": 5,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "object_count",
        "mana_colors": [],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["exile", "graveyard"], "types_any": ["instant", "sorcery"] }
    });
    assert!(lower_public_query(&multi_zone_v5, 6).is_err());

    // Chroma colored_mana_symbols lowers to devotion on battlefield only
    let chroma_r = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "colored_mana_symbols",
        "mana_colors": ["R"],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["battlefield"] }
    });
    assert!(lower_public_query(&chroma_r, 5).is_err());
    let chroma_qty = lower_public_query(&chroma_r, 6).unwrap();
    assert_eq!(
        chroma_qty.domain,
        QueryDomain::ControllerDevotion(ManaColor::Red)
    );

    let chroma_gy = json!({
        "schema_version": 2,
        "scope": "controller_zone",
        "counter_name": null,
        "exclude_source": false,
        "exclude_attached_object": false,
        "reduction": "colored_mana_symbols",
        "mana_colors": ["B"],
        "multiplier": 1,
        "offset": 0,
        "query": { "zones": ["graveyard"], "token": false }
    });
    assert!(lower_public_query(&chroma_gy, 6).is_err());
}
