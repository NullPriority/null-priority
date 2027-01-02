use super::*;

#[test]
fn lowers_self_public_domain_and_devotion_and_rejects_invalid() {
    let rec = base_record("oid", "This spell costs {1} less to cast.", Some("{6}"));
    let prog = base_program(
        "oid",
        "This spell costs {1} less to cast.",
        Some("{6}"),
        vec![],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let domain_ab = AbilityIR {
        key: "oid:static:front:domain".to_string(),
        ability_id: "static:front:domain".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": {
                        "color": null,
                        "kind": "domain",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 1,
                        "turn_fact": null
                    }
                }]
            }
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &domain_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 1);
    let qty = modifier.quantity.expect("domain quantity");
    assert_eq!(
        qty.domain,
        QueryDomain::BasicLandTypes {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(qty.predicate.types_all, vec![CardType::Land]);
    assert_eq!(qty.reduction, QueryReduction::Count);
    assert!(lower_cost_modifier(&ctx_v5, &domain_ab).is_err());

    let devotion_ab = AbilityIR {
        capability_dependencies: vec![
            SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            DEVOTION_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": {
                        "color": "B",
                        "kind": "devotion",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 1,
                        "turn_fact": null
                    }
                }]
            }
        })],
        ..domain_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &devotion_ab).unwrap()
    else {
        panic!("expected devotion CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.expect("devotion quantity").domain,
        QueryDomain::ControllerDevotion(ManaColor::Black)
    );
    assert!(lower_cost_modifier(&ctx_v5, &devotion_ab).is_err());

    let devotion_no_cap = AbilityIR {
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        ..devotion_ab.clone()
    };
    assert!(lower_cost_modifier(&ctx_v6, &devotion_no_cap).is_err());

    let devotion_colorless = AbilityIR {
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": {
                        "color": "C",
                        "kind": "devotion",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 1,
                        "turn_fact": null
                    }
                }]
            }
        })],
        ..devotion_ab
    };
    assert!(lower_cost_modifier(&ctx_v6, &devotion_colorless).is_err());

    let self_counter_ab = AbilityIR {
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": 1 },
                    "metric": {
                        "color": null,
                        "counter_name": "+1/+1",
                        "kind": "source_counter_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [],
                        "require_all": false,
                        "schema_version": 2,
                        "turn_fact": null
                    }
                }]
            }
        })],
        ..domain_ab
    };
    assert!(lower_cost_modifier(&ctx_v6, &self_counter_ab).is_err());
}

#[test]
fn lowers_self_public_threshold_and_state_condition_cost_reductions_on_v6() {
    let rec = base_record("oid", "This spell costs less to cast.", Some("{5}{U}"));
    let prog = base_program(
        "oid",
        "This spell costs less to cast.",
        Some("{5}{U}"),
        vec![],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let mk_self_ab = |caps: Vec<&str>, generic: u16, metric: Value| AbilityIR {
        key: "oid:static:front:cond".to_string(),
        ability_id: "static:front:cond".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: caps.into_iter().map(str::to_string).collect(),
        handlers: vec![json!({
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "schema_version": 1,
                    "reduction": { "GENERIC": generic },
                    "metric": metric
                }]
            }
        })],
        ..AbilityIR::default()
    };

    // Arwen's Gift: fixed_public_threshold v1 (battlefield, controller_zone, minimum 2).
    let arwen_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        1,
        json!({
            "color": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 2,
            "queries": [{
                "schema_version": 1,
                "scope": "controller_zone",
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": ["legendary"],
                    "tapped": null, "token": null,
                    "types_all": ["creature"], "types_any": [],
                    "zones": ["battlefield"]
                }
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &arwen_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Arwen's Gift");
    };
    assert!(modifier.applies_to_self);
    assert!(modifier.quantity.is_none());
    assert_eq!(modifier.generic_reduction, 1);
    assert!(matches!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            minimum: 2,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                ..
            },
        })
    ));
    assert!(lower_cost_modifier(&ctx_v5, &arwen_ab).is_err());

    // Avatar of Woe: fixed_public_threshold v2 (graveyard, all_zones, minimum 10).
    let avatar_woe_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        6,
        json!({
            "color": null,
            "counter_name": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 10,
            "queries": [{
                "schema_version": 1,
                "scope": "all_zones",
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": false,
                    "types_all": ["creature"], "types_any": [],
                    "zones": ["graveyard"]
                }
            }],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &avatar_woe_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Avatar of Woe");
    };
    assert!(modifier.applies_to_self);
    assert!(modifier.quantity.is_none());
    assert_eq!(modifier.generic_reduction, 6);
    assert!(matches!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            minimum: 10,
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::AllPlayers
                },
                reduction: QueryReduction::Count,
                ..
            },
            ..
        })
    ));
    assert!(lower_cost_modifier(&ctx_v5, &avatar_woe_ab).is_err());

    // Of One Mind: fixed_public_threshold require_all conjunction.
    let of_one_mind_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        2,
        json!({
            "color": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 1,
            "queries": [
                {
                    "schema_version": 1,
                    "scope": "controller_zone",
                    "query": {
                        "subtypes_all": ["human"],
                        "types_all": ["creature"],
                        "zones": ["battlefield"]
                    }
                },
                {
                    "schema_version": 1,
                    "scope": "controller_zone",
                    "query": {
                        "excluded_subtypes": ["human"],
                        "types_all": ["creature"],
                        "zones": ["battlefield"]
                    }
                }
            ],
            "require_all": true,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &of_one_mind_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Of One Mind");
    };
    assert!(matches!(
        modifier.condition,
        Some(PublicCondition::All { ref conditions }) if conditions.len() == 2
    ));

    // Oakhame's presence test and Avatar's seven-land threshold bind a single opponent.
    let oakhame_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        2,
        json!({
            "color": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 1,
            "queries": [{
                "schema_version": 1,
                "scope": "any_opponent",
                "query": { "colors_all": ["G"], "zones": ["battlefield"] }
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    assert!(lower_cost_modifier(&ctx_v6, &oakhame_ab).is_ok());

    let avatar_fury_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        6,
        json!({
            "color": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 7,
            "queries": [{
                "schema_version": 1,
                "scope": "any_opponent",
                "query": { "types_all": ["land"], "zones": ["battlefield"] }
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &avatar_fury_ab).unwrap()
    else {
        panic!("expected Avatar's explicit opposing land threshold");
    };
    assert_eq!(modifier.rule, Some(CastPriceRule::OpponentLandThreshold { minimum: 7 }));
    assert_eq!(modifier.generic_reduction, 6);
    assert!(modifier.applies_to_self);
    assert!(modifier.quantity.is_none() && modifier.condition.is_none());

    let mut wrong_query = avatar_fury_ab.clone();
    wrong_query.handlers[0]["reduction"]["terms"][0]["metric"]["queries"][0]["query"]
        ["types_all"] = json!(["artifact"]);
    assert!(lower_cost_modifier(&ctx_v6, &wrong_query).is_err());
    assert!(lower_cost_modifier(&ctx_v5, &avatar_fury_ab).is_err());

    // Dusk Feaster: fixed_public_state_condition (delirium, schema_version 5).
    let dusk_feaster_ab = mk_self_ab(
        vec![
            SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
            SELF_PUBLIC_STATE_CONDITION_CAPABILITY,
        ],
        2,
        json!({
            "color": null,
            "counter_name": null,
            "kind": "fixed_public_state_condition",
            "maximum": null,
            "minimum": null,
            "public_state": {
                "amount": 4,
                "counter_name": null,
                "fact": "controller_graveyard_distinct_card_types",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "queries": [],
            "require_all": false,
            "schema_version": 5,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &dusk_feaster_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Dusk Feaster");
    };
    assert!(modifier.applies_to_self);
    assert!(modifier.quantity.is_none());
    assert_eq!(modifier.generic_reduction, 2);
    assert!(matches!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            minimum: 4,
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller
                },
                reduction: QueryReduction::DistinctTypes,
                ..
            },
            ..
        })
    ));
    assert!(lower_cost_modifier(&ctx_v5, &dusk_feaster_ab).is_err());

    let dusk_no_cap = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        2,
        json!({
            "color": null,
            "counter_name": null,
            "kind": "fixed_public_state_condition",
            "maximum": null,
            "minimum": null,
            "public_state": {
                "amount": 4,
                "counter_name": null,
                "fact": "controller_graveyard_distinct_card_types",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "queries": [],
            "require_all": false,
            "schema_version": 5,
            "turn_fact": null
        }),
    );
    assert!(lower_cost_modifier(&ctx_v6, &dusk_no_cap).is_err());

    // Avatar of Hope: fixed_public_state_condition (controller_life_at_most).
    let avatar_hope_ab = mk_self_ab(
        vec![
            SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
            SELF_PUBLIC_STATE_CONDITION_CAPABILITY,
        ],
        6,
        json!({
            "color": null,
            "counter_name": null,
            "kind": "fixed_public_state_condition",
            "maximum": null,
            "minimum": null,
            "public_state": {
                "amount": 3,
                "counter_name": null,
                "kind": "controller_life_at_most",
                "schema_version": 1
            },
            "queries": [],
            "require_all": false,
            "schema_version": 5,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &avatar_hope_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Avatar of Hope");
    };
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::ControllerLifeAtMost { maximum: 3 })
    );
    assert!(lower_cost_modifier(&ctx_v5, &avatar_hope_ab).is_err());

    // Gust of Wind has one admitted completed-characteristics threshold.
    let gust_ab = mk_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        2,
        json!({
            "color": null,
            "kind": "fixed_public_threshold",
            "maximum": null,
            "minimum": 1,
            "queries": [{
                "schema_version": 1,
                "scope": "controller_zone",
                "query": {
                    "keywords_all": ["flying"],
                    "types_all": ["creature"],
                    "zones": ["battlefield"]
                }
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &gust_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Gust of Wind");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 2);
    assert!(modifier.quantity.is_none());
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            minimum: 1,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &gust_ab).is_err());
    let mut wrong_minimum = gust_ab.clone();
    wrong_minimum.handlers[0]["reduction"]["terms"][0]["metric"]["minimum"] = json!(2);
    assert!(lower_cost_modifier(&ctx_v6, &wrong_minimum).is_err());
    let mut wrong_keyword = gust_ab;
    wrong_keyword.handlers[0]["reduction"]["terms"][0]["metric"]["queries"][0]["query"]
        ["keywords_all"] = json!(["reach"]);
    assert!(lower_cost_modifier(&ctx_v6, &wrong_keyword).is_err());

    // Sunderflock: public_characteristic_aggregate v6 (maximum mana_value on battlefield).
    let sunderflock_ab = mk_self_ab(
        vec![
            SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
            PUBLIC_AGGREGATE_CAPABILITY,
        ],
        1,
        json!({
            "aggregate": {
                "characteristic": "mana_value",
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
                    "subtypes_all": ["elemental"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "reduction": "maximum",
                "schema_version": 6
            },
            "color": null,
            "counter_name": null,
            "kind": "public_characteristic_aggregate",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 3,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &sunderflock_ab).unwrap()
    else {
        panic!("expected CastCost modifier for Sunderflock");
    };
    let qty = modifier.quantity.expect("expected MaximumManaValue qty");
    assert_eq!(qty.domain, QueryDomain::Battlefield);
    assert_eq!(qty.reduction, QueryReduction::MaximumManaValue);
    assert_eq!(qty.predicate.subtypes_any, vec!["elemental".to_string()]);
    assert!(lower_cost_modifier(&ctx_v5, &sunderflock_ab).is_err());
}

#[test]
fn lowers_conditional_public_state_cost_modifiers_on_v6() {
    use np_card_program::artifacts::quantity::ConditionSubject;

    let rec = base_record(
        "oid",
        "Spells cost less while condition holds.",
        Some("{2}"),
    );
    let prog = base_program(
        "oid",
        "Spells cost less while condition holds.",
        Some("{2}"),
        vec![],
    );
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let base_cond_ab = AbilityIR {
        key: "oid:static:front:cond".to_string(),
        ability_id: "static:front:cond".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            FIXED_PUBLIC_STATE_CAPABILITY.to_string(),
        ],
        ..AbilityIR::default()
    };

    // Gran-Gran shape: 3+ Lesson cards in controller's graveyard.
    let gran_gran = AbilityIR {
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
            "schema_version": 4,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": null,
                "ordinal": "any",
                "predicates_any": [{
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": ["creature"],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": []
                }],
                "schema_version": 2,
                "turn_relation": "any"
            },
            "source_condition": {
                "amount": 3,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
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
                        "subtypes_all": ["lesson"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": false,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["graveyard"]
                    },
                    "reduction": "object_count",
                    "schema_version": 2,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        })],
        ..base_cond_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &gran_gran).unwrap()
    else {
        panic!("expected Gran-Gran CastCost modifier");
    };
    assert_eq!(modifier.generic_reduction, 1);
    assert!(!modifier.applies_to_self);
    match modifier.condition.expect("condition") {
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            assert_eq!(subject, ConditionSubject::Source);
            assert_eq!(minimum, 3);
            assert_eq!(
                quantity.domain,
                QueryDomain::Graveyard {
                    scope: ZoneScope::Controller
                }
            );
            assert_eq!(quantity.predicate.subtypes_all, vec!["lesson"]);
        }
        other => panic!("unexpected condition: {other:?}"),
    }
    assert!(lower_cost_modifier(&ctx_v5, &gran_gran).is_err());

    // Centaur Omenreader shape: source is tapped on the battlefield.
    let omenreader = AbilityIR {
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": CONDITIONAL_SPELL_COST_HANDLER_ID,
            "schema_version": 4,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -2 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": null,
                "ordinal": "any",
                "predicates_any": [{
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
                    "zones": []
                }],
                "schema_version": 2,
                "turn_relation": "any"
            },
            "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "source_matches_query",
                "predicate": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": {
                        "counter_name": null,
                        "entered_this_turn": false,
                        "minimum_counter_count": null,
                        "tapped": true
                    },
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "quantity": null,
                "schema_version": 2
            }
        })],
        ..base_cond_ab
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &omenreader).unwrap()
    else {
        panic!("expected Centaur Omenreader CastCost modifier");
    };
    assert_eq!(modifier.generic_reduction, 2);
    match modifier.condition.expect("tapped condition") {
        PublicCondition::ObjectMatches { subject, predicate } => {
            assert_eq!(subject, ConditionSubject::Source);
            assert_eq!(predicate.tapped, Some(true));
            assert_eq!(predicate.zones, vec![Zone::Battlefield]);
        }
        other => panic!("unexpected condition: {other:?}"),
    }
}

#[test]
fn lowers_non_self_cast_cost_multipliers_and_rejects_unrepresented() {
    use np_card_program::artifacts::instruction::CounterKind;

    let rec = base_record("oid", "Spells cost less per unit.", Some("{2}"));
    let prog = base_program("oid", "Spells cost less per unit.", Some("{2}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let base_ab = AbilityIR {
        key: "oid:static:front:mult".to_string(),
        ability_id: "static:front:mult".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        ..AbilityIR::default()
    };

    // Hamza, Guardian of Arashin: object_count with +1/+1 counter state predicate.
    let hamza = AbilityIR {
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "object_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [{
                        "query": {
                            "colorless": null,
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_subtypes": [],
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "state_predicate": {
                                "counter_name": "+1/+1",
                                "entered_this_turn": false,
                                "minimum_counter_count": 1,
                                "tapped": null
                            },
                            "subtypes_all": [],
                            "subtypes_any": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["creature"],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    }],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": null
                },
                "ordinal": "any",
                "predicates_any": [{ "types_all": ["creature"] }],
                "schema_version": 2,
                "turn_relation": "any"
            }
        })],
        ..base_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &hamza).unwrap()
    else {
        panic!("expected Hamza CastCost modifier");
    };
    assert!(!modifier.applies_to_self);
    let qty = modifier.quantity.expect("Hamza quantity");
    assert_eq!(qty.domain, QueryDomain::Battlefield);
    assert_eq!(
        qty.predicate
            .state_predicate
            .as_ref()
            .and_then(|s| s.counter_minimum.as_ref())
            .map(|c| (c.counter_name.as_str(), c.minimum)),
        Some(("+1/+1", 1))
    );
    assert!(lower_cost_modifier(&ctx_v5, &hamza).is_err());

    // Mindsplice Apparatus: source_counter_count with oil counter.
    let mindsplice = AbilityIR {
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": "oil",
                    "kind": "source_counter_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": null
                },
                "ordinal": "any",
                "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                "schema_version": 2,
                "turn_relation": "any"
            }
        })],
        ..base_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &mindsplice).unwrap()
    else {
        panic!("expected Mindsplice Apparatus CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.expect("oil quantity").domain,
        QueryDomain::SourceCounter {
            counter: CounterKind::Oil
        }
    );

    // Mizzix of the Izmagnus: controller_experience_count v7.
    let mizzix = AbilityIR {
        capability_dependencies: vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            CONTROLLER_EXPERIENCE_COST_CAPABILITY.to_string(),
        ],
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "controller_experience_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 7,
                    "turn_fact": null
                },
                "ordinal": "any",
                "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                "schema_version": 2,
                "turn_relation": "any"
            }
        })],
        ..base_ab.clone()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &mizzix).unwrap()
    else {
        panic!("expected Mizzix CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.expect("experience quantity").domain,
        QueryDomain::ControllerExperienceCounters
    );

    let mizzix_no_cap = AbilityIR {
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        ..mizzix.clone()
    };
    assert!(lower_cost_modifier(&ctx_v6, &mizzix_no_cap).is_err());

    // Fail-closed: multiplier with non-source_controller scope is rejected.
    let mizzix_all = AbilityIR {
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 3,
            "modifier": {
                "affected_controller": "all_players",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "controller_experience_count",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 7,
                    "turn_fact": null
                },
                "ordinal": "any",
                "predicates_any": [{ "types_any": ["instant", "sorcery"] }],
                "schema_version": 2,
                "turn_relation": "any"
            }
        })],
        ..mizzix
    };
    assert!(lower_cost_modifier(&ctx_v6, &mizzix_all).is_err());

    // Fail-closed: unrepresented source_power / unknown turn_value multipliers stay rejected.
    for bad_mult in [
        json!({
            "color": null,
            "counter_name": null,
            "kind": "source_power",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 4,
            "turn_fact": null
        }),
        json!({
            "color": null,
            "counter_name": null,
            "kind": "turn_value",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": "unsupported_turn_fact"
        }),
    ] {
        let bad_ab = AbilityIR {
            handlers: vec![json!({
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "modifier": {
                    "affected_controller": "source_controller",
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": -1 },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": bad_mult,
                    "ordinal": "any",
                    "predicates_any": [{ "types_all": ["creature"] }],
                    "schema_version": 2,
                    "turn_relation": "any"
                }
            })],
            ..base_ab.clone()
        };
        assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
    }
}

#[test]
fn lowers_self_public_graveyard_count_and_turn_conditions() {
    let rec = base_record("oid", "Cost reduction test.", Some("{6}{R}{R}"));
    let prog = base_program("oid", &rec.oracle_text, Some("{6}{R}{R}"), vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let make_self_ab = |metric: Value, generic: u16| AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": 1,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "metric": metric,
                    "reduction": { "GENERIC": generic },
                    "schema_version": 1
                }]
            }
        })],
        ..AbilityIR::default()
    };

    // Bedlam Reveler shape: graveyard instant/sorcery count with token: false.
    let bedlam = make_self_ab(
        json!({
            "color": null,
            "kind": "object_count",
            "maximum": null,
            "minimum": null,
            "queries": [{
                "query": {
                    "types_any": ["instant", "sorcery"],
                    "token": false,
                    "zones": ["graveyard"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            }],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
        1,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &bedlam).unwrap()
    else {
        panic!("expected Bedlam Reveler CastCost modifier");
    };
    let qty = modifier.quantity.expect("graveyard count quantity");
    assert_eq!(
        qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(qty.predicate.zones, vec![Zone::Graveyard]);
    assert_eq!(qty.predicate.token, Some(false));
    assert_eq!(
        qty.predicate.types_any,
        vec![CardType::Instant, CardType::Sorcery]
    );
    assert!(lower_cost_modifier(&ctx_v5, &bedlam).is_err());

    // Graveyard all_zones and opponents_combined scopes.
    for (scope_str, expected_scope) in [
        ("all_zones", ZoneScope::AllPlayers),
        ("opponents_combined", ZoneScope::Opponent),
    ] {
        let scoped_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "object_count",
                "maximum": null,
                "minimum": null,
                "queries": [{
                    "query": { "types_all": ["creature"], "zones": ["graveyard"] },
                    "schema_version": 1,
                    "scope": scope_str
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
            1,
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &scoped_ab).unwrap()
        else {
            panic!("expected scoped graveyard CastCost modifier");
        };
        assert_eq!(
            modifier.quantity.expect("quantity").domain,
            QueryDomain::Graveyard {
                scope: expected_scope
            }
        );
    }

    // Fail-closed: unsupported zone scopes remain rejected.
    for bad_zone in ["library", "hand", "exile"] {
        let bad_ab = make_self_ab(
            json!({
                "color": null,
                "kind": "object_count",
                "maximum": null,
                "minimum": null,
                "queries": [{
                    "query": { "zones": [bad_zone] },
                    "schema_version": 1,
                    "scope": "controller_zone"
                }],
                "require_all": false,
                "schema_version": 1,
                "turn_fact": null
            }),
            1,
        );
        assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
    }

    // Mental Modulation: turn_fact controller_turn.
    let ctrl_turn = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "controller_turn"
        }),
        1,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &ctrl_turn).unwrap()
    else {
        panic!("expected controller_turn CastCost modifier");
    };
    assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
    assert!(modifier.quantity.is_none());
    assert!(lower_cost_modifier(&ctx_v5, &ctrl_turn).is_err());

    // Rally the Monastery / Focus the Mind: turn_fact controller_cast_another_spell.
    let cast_another = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "controller_cast_another_spell"
        }),
        2,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &cast_another).unwrap()
    else {
        panic!("expected controller_cast_another_spell CastCost modifier");
    };
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &cast_another).is_err());

    // Purple Worm / Bone Picker / Dreaded Bat-Cloud: creature_died.
    let died_ab = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "creature_died"
        }),
        2,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &died_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 2);
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &died_ab).is_err());

    // Siren Reaver: controller_attacked.
    let attacked_ab = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "controller_attacked"
        }),
        1,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &attacked_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 1);
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::ControllerAttackedThisTurn)
    );
    assert!(lower_cost_modifier(&ctx_v5, &attacked_ab).is_err());

    // Count Nefaria: controller_sacrificed_permanent.
    let sacrificed_ab = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "controller_sacrificed_permanent"
        }),
        3,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &sacrificed_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 3);
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
                    scope: ZoneScope::Controller,
                    card_type: None,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &sacrificed_ab).is_err());

    // Fail-closed: unsupported turn_fact stays rejected.
    let unknown_fact_ab = make_self_ab(
        json!({
            "color": null,
            "kind": "turn_fact",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": "unknown_turn_fact"
        }),
        2,
    );
    assert!(lower_cost_modifier(&ctx_v6, &unknown_fact_ab).is_err());

    // Gwaihir the Windlord: controller_draw_count >= 2.
    let draw_ab = make_self_ab(
        json!({
            "color": null,
            "counter_name": null,
            "kind": "controller_draw_count",
            "maximum": null,
            "minimum": 2,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }),
        2,
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &draw_ab).unwrap()
    else {
        panic!("expected controller_draw_count CastCost modifier");
    };
    assert_eq!(
        modifier.condition,
        Some(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: 2,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &draw_ab).is_err());

    let zero_draw = make_self_ab(
        json!({
            "color": null,
            "counter_name": null,
            "kind": "controller_draw_count",
            "maximum": null,
            "minimum": 0,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }),
        2,
    );
    assert!(lower_cost_modifier(&ctx_v6, &zero_draw).is_err());

    // Golden-Tail Trainer / The Scarlet Witch: ambient source_power multiplier.
    let source_power_ab = AbilityIR {
        key: "oid:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string(),
            "cost.modification.public_source_power".to_string(),
        ],
        handlers: vec![json!({
            "event": "cast.cost.modify",
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": -1 },
                "maximum_mana_value": null,
                "minimum_mana_value": 4,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "source_power",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 4,
                    "turn_fact": null
                },
                "ordinal": "any",
                "predicates_any": [{
                    "types_any": ["instant", "sorcery"],
                    "zones": []
                }],
                "schema_version": 2,
                "turn_relation": "any"
            },
            "schema_version": 3
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &source_power_ab).unwrap()
    else {
        panic!("expected CastCost modifier");
    };
    assert!(!modifier.applies_to_self);
    assert_eq!(modifier.generic_reduction, 1);
    assert_eq!(
        modifier.quantity,
        Some(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                is_source: true,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Maximum(EffectiveStat::Power),
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &source_power_ab).is_err());

    // Fail-closed: source_power on self-reduction is rejected.
    let self_source_power_ab = make_self_ab(
        json!({
            "color": null,
            "counter_name": null,
            "kind": "source_power",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 4,
            "turn_fact": null
        }),
        1,
    );
    assert!(lower_cost_modifier(&ctx_v6, &self_source_power_ab).is_err());
}

#[test]
fn wave7f_maximum_distinct_and_turn_history_cost_modifiers() {
    let record = base_record("wave7f-cost", "", Some("{8}{G}{G}"));
    let program = base_program("wave7f-cost", "", Some("{8}{G}{G}"), Vec::new());
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);

    let make_self_ab = |caps: Vec<&str>, metric: Value| AbilityIR {
        key: "wave7f-cost:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: caps.into_iter().map(str::to_string).collect(),
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "metric": metric,
                    "reduction": { "GENERIC": 1 },
                    "schema_version": 1
                }]
            },
            "schema_version": 1
        })],
        ..AbilityIR::default()
    };

    let make_fixed_ab = |affected_controller: &str,
                         generic_adjustment: i32,
                         types_all: Vec<&str>,
                         turn_fact: &str| AbilityIR {
        key: "wave7f-cost:static:front:n2".to_string(),
        ability_id: "static:front:n2".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "battlefield".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "modifier": {
                "affected_controller": affected_controller,
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": { "GENERIC": generic_adjustment },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "turn_value",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": turn_fact
                },
                "ordinal": "any",
                "predicates_any": [{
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
                    "types_all": types_all,
                    "types_any": [],
                    "zones": []
                }],
                "schema_version": 2,
                "turn_relation": "any"
            },
            "schema_version": 3
        })],
        ..AbilityIR::default()
    };

    // 1. QueryReduction::Maximum(_) (The Great Henge / Ghalta the Immovable)
    for (characteristic, expected_stat) in [
        ("power", EffectiveStat::Power),
        ("toughness", EffectiveStat::Toughness),
    ] {
        let max_ab = make_self_ab(
            vec![
                SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
                PUBLIC_AGGREGATE_CAPABILITY,
            ],
            json!({
                "aggregate": {
                    "characteristic": characteristic,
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
                    "reduction": "maximum",
                    "schema_version": 1
                },
                "color": null,
                "counter_name": null,
                "kind": "public_characteristic_aggregate",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 3,
                "turn_fact": null
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &max_ab).unwrap()
        else {
            panic!("expected maximum stat CastCost modifier");
        };
        assert!(modifier.applies_to_self);
        assert_eq!(
            modifier.quantity.expect("quantity").reduction,
            QueryReduction::Maximum(expected_stat)
        );
        assert!(lower_cost_modifier(&ctx_v5, &max_ab).is_err());
    }

    // 2. DistinctTypes (Emrakul, the Promised End)
    let emrakul_ab = make_self_ab(
        vec![
            SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY,
            SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
        ],
        json!({
            "color": null,
            "kind": "own_graveyard_distinct_card_types",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &emrakul_ab).unwrap()
    else {
        panic!("expected Emrakul CastCost modifier");
    };
    assert_eq!(
        modifier.quantity,
        Some(QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &emrakul_ab).is_err());
    let emrakul_no_cap = make_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        json!({
            "color": null,
            "kind": "own_graveyard_distinct_card_types",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 1,
            "turn_fact": null
        }),
    );
    assert!(lower_cost_modifier(&ctx_v6, &emrakul_no_cap).is_err());

    // 3. DistinctColors (Wildvine Pummeler / Rime Chill)
    let vivid_ab = make_self_ab(
        vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
        json!({
            "color": null,
            "counter_name": null,
            "kind": "permanent_color_count",
            "maximum": null,
            "minimum": null,
            "queries": [],
            "require_all": false,
            "schema_version": 2,
            "turn_fact": null
        }),
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &vivid_ab).unwrap()
    else {
        panic!("expected Vivid CastCost modifier");
    };
    assert_eq!(
        modifier.quantity,
        Some(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctColors,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &vivid_ab).is_err());

    // 4. Live TurnHistory metrics: Rakdos & Ezzaroot Channeler + self turn_value cases
    let rakdos_ab = make_fixed_ab(
        "source_controller",
        -1,
        vec!["creature"],
        "opponent_life_lost_amount",
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &rakdos_ab).unwrap()
    else {
        panic!("expected Rakdos CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.expect("quantity").domain,
        QueryDomain::TurnHistory(TurnMetric::LifeLost {
            scope: ZoneScope::Opponent,
        })
    );
    assert!(lower_cost_modifier(&ctx_v5, &rakdos_ab).is_err());

    let ezzaroot_ab = make_fixed_ab(
        "source_controller",
        -1,
        vec!["creature"],
        "controller_life_gained_amount",
    );
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &ezzaroot_ab).unwrap()
    else {
        panic!("expected Ezzaroot Channeler CastCost modifier");
    };
    assert_eq!(
        modifier.quantity.expect("quantity").domain,
        QueryDomain::TurnHistory(TurnMetric::LifeGained {
            scope: ZoneScope::Controller,
        })
    );

    for (turn_fact, expected_metric) in [
        ("opponents_attacked_count", TurnMetric::OpponentsAttacked),
        (
            "controller_other_spell_cast_count",
            TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            },
        ),
        (
            "opponent_spell_cast_count",
            TurnMetric::SpellsCast {
                scope: ZoneScope::Opponent,
            },
        ),
        (
            "controller_card_draw_count",
            TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
        ),
    ] {
        let ab = make_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            json!({
                "color": null,
                "counter_name": null,
                "kind": "turn_value",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": turn_fact
            }),
        );
        let Some(AbilityKind::CastCost { modifier }) =
            lower_cost_modifier(&ctx_v6, &ab).unwrap()
        else {
            panic!("expected turn_value CastCost modifier for {turn_fact}");
        };
        assert_eq!(
            modifier.quantity.expect("quantity").domain,
            QueryDomain::TurnHistory(expected_metric)
        );
    }

    // The commander count is game-long and restricted to instant and sorcery
    // spells. It cannot be used as an unrestricted or turn-local price.
    let mut font_ab = make_fixed_ab(
        "source_controller",
        -1,
        vec![],
        "controller_commander_cast_count",
    );
    assert!(lower_cost_modifier(&ctx_v6, &font_ab).is_err());
    font_ab.handlers[0]["modifier"]["predicates_any"][0]["types_any"] = json!(["instant","sorcery"]);
    assert!(matches!(lower_cost_modifier(&ctx_v6, &font_ab).unwrap(),
        Some(AbilityKind::CastCost { modifier }) if modifier.rule == Some(CastPriceRule::ControllerCommanderCasts)
            && modifier.quantity.is_none() && modifier.generic_reduction == 1));

    let damping_ab = make_fixed_ab(
        "all_players",
        1,
        vec![],
        "controller_other_spell_cast_count",
    );
    assert!(lower_cost_modifier(&ctx_v6, &damping_ab).is_err());

    for rejected_fact in [
        "noncreature_spell_cast_count",
        "instant_or_sorcery_spell_cast_count",
    ] {
        let bad_ab = make_self_ab(
            vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID],
            json!({
                "color": null,
                "counter_name": null,
                "kind": "turn_value",
                "maximum": null,
                "minimum": null,
                "queries": [],
                "require_all": false,
                "schema_version": 2,
                "turn_fact": rejected_fact
            }),
        );
        assert!(lower_cost_modifier(&ctx_v6, &bad_ab).is_err());
    }
}

#[test]
fn wave7o_announced_x_discard_reports_missing_variant_and_graveyard_token_false_lowers() {
    let aether_tide_desc = json!({
        "choice_field": "discard_cards",
        "count_parameter": "x",
        "kind": "zone_change",
        "operation": "discard_one",
        "predicate": {
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": "$actor",
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["hand"]
        },
        "schema_version": 3
    });
    let err = lower_discard_cost(aether_tide_desc.as_object().unwrap(), 6).expect_err(
        "announced-X discard must refuse honestly without ObjectCost::AnnouncedXDiscard",
    );
    assert!(
        err.to_string().contains("ObjectCost::AnnouncedXDiscard"),
        "unexpected error: {err}"
    );

    let record = base_record("tolarian-terror", "", Some("{6}{U}"));
    let program = base_program("tolarian-terror", "", Some("{6}{U}"), Vec::new());
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let tolarian_ab = AbilityIR {
        key: "tolarian-terror:static:front:n1".to_string(),
        ability_id: "static:front:n1".to_string(),
        face_id: Some("front".to_string()),
        event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
        active_zone: "all".to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![SELF_SPELL_COST_REDUCTION_CAPABILITY_ID.to_string()],
        handlers: vec![json!({
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "handler_id": SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            "reduction": {
                "schema_version": 1,
                "terms": [{
                    "metric": {
                        "color": null,
                        "kind": "object_count",
                        "maximum": null,
                        "minimum": null,
                        "queries": [{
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
                                "types_any": ["instant", "sorcery"],
                                "zones": ["graveyard"]
                            },
                            "schema_version": 1,
                            "scope": "controller_zone"
                        }],
                        "require_all": false,
                        "schema_version": 1,
                        "turn_fact": null
                    },
                    "reduction": { "GENERIC": 1 },
                    "schema_version": 1
                }]
            },
            "schema_version": 1
        })],
        ..AbilityIR::default()
    };
    let Some(AbilityKind::CastCost { modifier }) =
        lower_cost_modifier(&ctx_v6, &tolarian_ab).expect("Tolarian Terror should lower")
    else {
        panic!("expected CastCost modifier for Tolarian Terror");
    };
    let qty = modifier.quantity.expect("quantity");
    assert_eq!(
        qty.domain,
        QueryDomain::Graveyard {
            scope: ZoneScope::Controller
        }
    );
    assert_eq!(qty.predicate.token, Some(false));
    assert_eq!(
        qty.predicate.types_any,
        vec![CardType::Instant, CardType::Sorcery]
    );
}

#[test]
fn wave7s_turn_relation_and_power_count_at_least_cost_modifiers() {
    let record = base_record("turn-rel", "Spells cost less or more.", Some("{2}{U}"));
    let program = base_program(
        "turn-rel",
        "Spells cost less or more.",
        Some("{2}{U}"),
        Vec::new(),
    );
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let empty_stack_query = json!({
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
        "types_all": [],
        "types_any": [],
        "zones": []
    });
    let creature_bf_query = json!({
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
    });

    let make_fixed_mod = |affected: &str,
                          generic: i32,
                          turn_rel: &str,
                          multiplier: Value,
                          caps: Vec<&str>|
     -> AbilityIR {
        AbilityIR {
            ability_id: "static:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: FIXED_SPELL_COST_REDUCTION_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            handlers: vec![json!({
                "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                "schema_version": 3,
                "event": FIXED_SPELL_COST_REDUCTION_EVENT,
                "modifier": {
                    "schema_version": 2,
                    "affected_controller": affected,
                    "cast_origin_zones": [],
                    "excluded_cast_origin_zones": [],
                    "mana_adjustment": { "GENERIC": generic },
                    "maximum_mana_value": null,
                    "minimum_mana_value": null,
                    "multiplier": multiplier,
                    "ordinal": "any",
                    "predicates_any": [empty_stack_query],
                    "turn_relation": turn_rel
                }
            })],
            ..AbilityIR::default()
        }
    };

    // Accept: Paladin Class (source_controller_turn + opponents + tax)
    let paladin = make_fixed_mod(
        "source_opponents",
        1,
        "source_controller_turn",
        Value::Null,
        vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
    );
    match lower_cost_modifier(&ctx_v6, &paladin).unwrap().unwrap() {
        AbilityKind::CastCost { modifier } => {
            assert_eq!(
                modifier.affected_controller,
                AffectedSpellController::Opponents
            );
            assert_eq!(modifier.generic_increase, 1);
            assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Accept: Naiad of Hidden Coves / Geyser Drake (not_source_controller_turn)
    let naiad = make_fixed_mod(
        "source_controller",
        -1,
        "not_source_controller_turn",
        Value::Null,
        vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
    );
    match lower_cost_modifier(&ctx_v6, &naiad).unwrap().unwrap() {
        AbilityKind::CastCost { modifier } => {
            assert_eq!(
                modifier.affected_controller,
                AffectedSpellController::SourceController
            );
            assert_eq!(modifier.generic_reduction, 1);
            assert_eq!(modifier.condition, Some(PublicCondition::OtherTurn));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Accept: Temur Battlecrier (source_controller_turn + power >= 4 creature count multiplier)
    let temur_mult = json!({
        "aggregate": {
            "characteristic": "power",
            "controller_relation": "source_controller",
            "minimum_value": 4,
            "query": creature_bf_query,
            "reduction": "count_at_least",
            "schema_version": 4
        },
        "color": null,
        "counter_name": null,
        "kind": "public_characteristic_aggregate",
        "maximum": null,
        "minimum": null,
        "queries": [],
        "require_all": false,
        "schema_version": 3,
        "turn_fact": null
    });
    let temur = make_fixed_mod(
        "source_controller",
        -1,
        "source_controller_turn",
        temur_mult.clone(),
        vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
            PUBLIC_AGGREGATE_CAPABILITY,
        ],
    );
    match lower_cost_modifier(&ctx_v6, &temur).unwrap().unwrap() {
        AbilityKind::CastCost { modifier } => {
            assert_eq!(modifier.generic_reduction, 1);
            assert_eq!(modifier.condition, Some(PublicCondition::ControllerTurn));
            let qty = modifier.quantity.expect("expected count_at_least quantity");
            assert_eq!(qty.domain, QueryDomain::Battlefield);
            assert_eq!(qty.reduction, QueryReduction::Count);
            assert_eq!(qty.predicate.power, Some(PowerBound::AtLeast(4)));
            assert_eq!(
                qty.predicate.controller,
                ControllerRelation::ContextController
            );
            assert_eq!(qty.predicate.types_all, vec![CardType::Creature]);
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // The caster's turn controls the symmetric increase.
    let defense_grid = make_fixed_mod(
        "all_players",
        3,
        "not_caster_turn",
        Value::Null,
        vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
    );
    let Some(AbilityKind::CastCost { modifier }) = lower_cost_modifier(&ctx_v6, &defense_grid).unwrap()
        else { panic!("expected caster-turn tax") };
    assert_eq!(modifier.rule, Some(CastPriceRule::NotCastersTurn));
    assert_eq!(modifier.generic_increase, 3);
    assert_eq!(modifier.affected_controller, AffectedSpellController::AllPlayers);
    assert!(lower_cost_modifier(&ctx_v5, &defense_grid).is_err());
    let wrong_relation = make_fixed_mod(
        "source_opponents", 3, "not_caster_turn", Value::Null,
        vec![FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID],
    );
    assert!(lower_cost_modifier(&ctx_v6, &wrong_relation).is_err());

    // Reject: source_controller_turn requires schema_version >= 6
    assert!(lower_cost_modifier(&ctx_v5, &paladin).is_err());

    // Reject: count_at_least with toughness (no ToughnessBound on ObjectPredicate)
    let mut bad_tough = temur_mult.clone();
    bad_tough["aggregate"]["characteristic"] = json!("toughness");
    let bad_tough_ab = make_fixed_mod(
        "source_controller",
        -1,
        "any",
        bad_tough,
        vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
            PUBLIC_AGGREGATE_CAPABILITY,
        ],
    );
    assert!(lower_cost_modifier(&ctx_v6, &bad_tough_ab).is_err());

    // Reject: count_at_least with negative minimum_value
    let mut bad_neg = temur_mult.clone();
    bad_neg["aggregate"]["minimum_value"] = json!(-1);
    let bad_neg_ab = make_fixed_mod(
        "source_controller",
        -1,
        "any",
        bad_neg,
        vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
            PUBLIC_AGGREGATE_CAPABILITY,
        ],
    );
    assert!(lower_cost_modifier(&ctx_v6, &bad_neg_ab).is_err());

    // Reject: count_at_least with non-creature query
    let mut bad_non_creature = temur_mult;
    bad_non_creature["aggregate"]["query"]["types_all"] = json!(["artifact"]);
    let bad_non_creature_ab = make_fixed_mod(
        "source_controller",
        -1,
        "any",
        bad_non_creature,
        vec![
            FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
            PUBLIC_AGGREGATE_CAPABILITY,
        ],
    );
    assert!(lower_cost_modifier(&ctx_v6, &bad_non_creature_ab).is_err());
}

