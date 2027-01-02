//! Public condition lowering.

use super::*;

pub(super) fn equipped_condition(subject: ConditionSubject) -> LoweringResult<PublicCondition> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Artifact],
        subtypes_any: vec!["equipment".to_string()],
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(PublicCondition::QuantityAtLeast {
        subject,
        quantity: QueryQuantity {
            domain: QueryDomain::AttachedToSource,
            predicate,
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    })
}

pub(super) fn is_equipped_only_battlefield_query(raw: &Value) -> bool {
    let Some(map) = raw.as_object() else {
        return false;
    };
    if !query_has_single_zone(raw, "battlefield") {
        return false;
    }
    let Some(state) = map.get("state_predicate").and_then(Value::as_object) else {
        return false;
    };
    if state.get("equipped").and_then(Value::as_bool) != Some(true) {
        return false;
    }
    let other_state_defaults = state.iter().all(|(key, value)| match key.as_str() {
        "equipped" => true,
        "entered_this_turn" => value.as_bool() == Some(false),
        _ => value.is_null(),
    });
    if !other_state_defaults {
        return false;
    }
    map.iter().all(|(key, value)| match key.as_str() {
        "zones" | "state_predicate" | "_serialization_version" => true,
        "include_phased_out" | "controlled_by_nonowner" => value.as_bool() == Some(false),
        _ => value.is_null() || value.as_array().is_some_and(Vec::is_empty),
    })
}

pub(super) fn enchanted_condition(subject: ConditionSubject) -> LoweringResult<PublicCondition> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        state_predicate: Some(ObjectStatePredicate {
            enchanted: Some(true),
            ..ObjectStatePredicate::default()
        }),
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let condition = PublicCondition::ObjectMatches { subject, predicate };
    condition
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(condition)
}

pub(super) fn is_enchanted_only_battlefield_query(raw: &Value) -> bool {
    let Some(map) = raw.as_object() else {
        return false;
    };
    if !query_has_single_zone(raw, "battlefield") {
        return false;
    }
    let Some(state) = map.get("state_predicate").and_then(Value::as_object) else {
        return false;
    };
    if state.get("enchanted").and_then(Value::as_bool) != Some(true) {
        return false;
    }
    let other_state_defaults = state.iter().all(|(key, value)| match key.as_str() {
        "enchanted" => true,
        "entered_this_turn" => value.as_bool() == Some(false),
        _ => value.is_null(),
    });
    if !other_state_defaults {
        return false;
    }
    map.iter().all(|(key, value)| match key.as_str() {
        "zones" | "state_predicate" | "_serialization_version" => true,
        "include_phased_out" | "controlled_by_nonowner" => value.as_bool() == Some(false),
        _ => value.is_null() || value.as_array().is_some_and(Vec::is_empty),
    })
}

pub(super) fn lower_v6_public_fact_condition(map: &Map<String, Value>) -> LoweringResult<PublicCondition> {
    let fact = exact_str(&map["fact"], "condition.fact")?;
    let minimum = exact_i32(&map["amount"], "condition.amount")?;
    if minimum < 0 {
        return Err(LoweringError::native(
            "public fact threshold must be non-negative",
        ));
    }
    let fact_param_is_null = matches!(map.get("fact_parameter"), None | Some(Value::Null));
    if matches!(fact, "controller_attacked_this_turn" | "controller_hand_advantage"
        | "controller_lands_entered_this_turn")
    {
        if !fact_param_is_null || minimum != 1 || map["schema_version"].as_u64() != Some(4) {
            return Err(LoweringError::native("invalid controller fact threshold or parameter"));
        }
        let condition = match fact {
            "controller_attacked_this_turn" => PublicCondition::ControllerAttackedThisTurn,
            "controller_hand_advantage" => PublicCondition::ControllerHasLargestHand,
            _ => PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                        scope: ZoneScope::Controller, card_type: Some(CardType::Land), exclude_lands: false,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            },
        };
        condition.validate_stable().map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(condition);
    }
    if map["schema_version"].as_u64() == Some(4) {
        let count = |domain, predicate, reduction| PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity { domain, predicate, reduction },
            minimum,
        };
        let parameter = map.get("fact_parameter").and_then(Value::as_str);
        let lowered = match (fact, minimum) {
            ("controller_committed_crime_this_turn", 1) if fact_param_is_null => Some(count(
                QueryDomain::TurnHistory(TurnMetric::CommittedCrime { scope: ZoneScope::Controller }),
                ObjectPredicate::default(), QueryReduction::Count,
            )),
            ("controller_owns_exiled_card" | "opponent_owns_exiled_card", 1)
                if fact_param_is_null => Some(count(
                QueryDomain::Exile { scope: if fact == "controller_owns_exiled_card" {
                    ZoneScope::Controller
                } else { ZoneScope::Opponent }},
                ObjectPredicate { zones:vec![Zone::Exile], token:Some(false), ..Default::default() },
                QueryReduction::Count,
            )),
            ("opponent_land_count_maximum", 4) if fact_param_is_null =>
                Some(PublicCondition::OpponentLandCountAtLeast { minimum: 4 }),
            ("controller_graveyard_distinct_mana_values", 5) if fact_param_is_null => Some(count(
                QueryDomain::Graveyard { scope: ZoneScope::Controller },
                ObjectPredicate { zones: vec![Zone::Graveyard], token: Some(false), ..Default::default() },
                QueryReduction::DistinctManaValues,
            )),
            ("controller_life_above_starting", 1 | 7 | 10) if fact_param_is_null =>
                Some(PublicCondition::ControllerLifeAboveStartingAtLeast { minimum }),
            ("controller_at_or_above_starting_life", 1) if fact_param_is_null =>
                Some(PublicCondition::ControllerLifeAboveStartingAtLeast { minimum: 0 }),
            ("controller_at_or_below_half_starting_life", 1) if fact_param_is_null =>
                Some(PublicCondition::ControllerAtOrBelowHalfStartingLife),
            ("controller_permanent_left_this_turn", 1) if fact_param_is_null => Some(count(
                QueryDomain::TurnHistory(TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller, exclude_lands: false,
                }),
                ObjectPredicate::default(), QueryReduction::Count,
            )),
            ("controller_permanents_sacrificed_this_turn", 1) if fact_param_is_null => Some(count(
                QueryDomain::TurnHistory(TurnMetric::PermanentsSacrificed {
                    scope: ZoneScope::Controller, card_type: None,
                }),
                ObjectPredicate::default(), QueryReduction::Count,
            )),
            ("controller_other_creatures_entered_this_turn", 1) if fact_param_is_null =>
                Some(PublicCondition::OtherCreatureEnteredThisTurnAtLeast { minimum }),
            ("controller_completed_a_dungeon", 1) if fact_param_is_null =>
                Some(PublicCondition::ControllerCompletedDungeon),
            ("controller_distinct_creatures_attacked_this_turn", 2) if fact_param_is_null =>
                Some(PublicCondition::ControllerAttackedWithTwoDistinctCreatures),
            ("opponent_has_greater_metric", 1) if parameter == Some("land_count") => Some(count(
                QueryDomain::OpponentsWithMoreLands, ObjectPredicate::default(), QueryReduction::Count,
            )),
            ("opponent_has_greater_metric", 1) if parameter == Some("hand_count") =>
                Some(PublicCondition::OpponentHasLargerHand),
            ("any_library_count_at_most", 1) if parameter == Some("20") =>
                Some(PublicCondition::AnyLibraryCountAtMost { maximum: 20 }),
            ("any_graveyard_count_at_least", 1) if parameter == Some("20") =>
                Some(PublicCondition::AnyGraveyardCountAtLeast { minimum: 20 }),
            _ => None,
        };
        if let Some(condition) = lowered {
            condition.validate_stable().map_err(|e| LoweringError::native(e.to_string()))?;
            return Ok(condition);
        }
    }
    if fact == "controller_below_starting_life" && fact_param_is_null && minimum == 1 {
        let condition = PublicCondition::ControllerBelowStartingLife;
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if fact == "controller_largest_creature_type_group" && fact_param_is_null && minimum >= 1 {
        let min_u32 = u32::try_from(minimum).map_err(|_| {
            LoweringError::native("controller_largest_creature_type_group amount out of range")
        })?;
        let condition = PublicCondition::ControllerLargestCreatureTypeGroup { minimum: min_u32 };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if fact == "opponent_has_greater_metric" && minimum == 1 {
        let metric = match exact_str(&map["fact_parameter"], "condition.fact_parameter")? {
            "life" => OpponentGreaterMetric::Life,
            "creature_count" => OpponentGreaterMetric::CreatureCount,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported opponent_has_greater_metric fact_parameter `{other}`"
                )));
            }
        };
        let condition = PublicCondition::OpponentHasGreaterMetric { metric };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if fact == "opponent_graveyard_count_at_least" && minimum == 1
        && map["schema_version"].as_u64() == Some(4)
    {
        let count = exact_str(&map["fact_parameter"], "opponent graveyard threshold")?;
        let threshold = count.parse::<u16>().ok().filter(|n| *n > 0 && n.to_string() == count)
            .ok_or_else(|| LoweringError::native("opponent graveyard threshold needs a positive count"))?;
        return Ok(PublicCondition::OpponentGraveyardCountAtLeast { minimum: threshold });
    }
    if fact == "controller_attacked_with_subtype_this_turn" {
        if map["schema_version"].as_u64() != Some(4) {
            return Err(LoweringError::native("subtype attack history requires its v4 public fact"));
        }
        let subtype = exact_str(&map["fact_parameter"], "declared creature subtype")?;
        let minimum = exact_u32(&map["amount"], "declared subtype attackers")?;
        let condition = PublicCondition::ControllerAttackedWithSubtypeAtLeast {
            subtype: subtype.to_owned(), minimum,
        };
        condition.validate_stable().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(condition);
    }
    let scope = match map.get("fact_parameter") {
        None | Some(Value::Null) => ZoneScope::Controller,
        Some(value) => parse_zone_scope(exact_str(value, "condition.fact_parameter")?)?,
    };
    if fact == "source_attacked_this_turn" && fact_param_is_null && minimum == 1 {
        let condition = PublicCondition::SourceAttackedThisTurn;
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if fact == "controller_library_empty" && fact_param_is_null && minimum == 1 {
        let condition = PublicCondition::QuantityAtMost {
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
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    if fact == "controller_graveyard_has_instant_and_sorcery" && fact_param_is_null && minimum == 1
    {
        let condition = PublicCondition::All {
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
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }
    let quantity = match fact {
        "controller_completed_a_dungeon" if fact_param_is_null && minimum == 1
            && map["schema_version"].as_u64() == Some(4) => QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::CompletedDungeon { scope: ZoneScope::Controller }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        "delirium" => QueryQuantity {
            domain: QueryDomain::Graveyard { scope },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        },
        "controller_graveyard_distinct_card_types" if fact_param_is_null => QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        },
        "controller_life_gained_this_turn" if fact_param_is_null => QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        "controller_life_lost_this_turn" if fact_param_is_null => QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                scope: ZoneScope::Controller,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        "any_creature_died_this_turn" if fact_param_is_null => QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                scope: ZoneScope::AllPlayers,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        "opponent_lost_life_this_turn" if fact_param_is_null && minimum == 1 => QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            }),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        "domain" | "basic_land_types" => QueryQuantity {
            domain: QueryDomain::BasicLandTypes { scope },
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        other => QueryQuantity {
            domain: QueryDomain::TurnHistory(parse_turn_metric(other, scope)?),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
    };
    let condition = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity,
        minimum,
    };
    condition
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(condition)
}

pub(super) fn lower_history_count_condition(
    map: &Map<String, Value>,
    kind: &str,
) -> LoweringResult<PublicCondition> {
    let threshold = exact_i32(&map["amount"], "condition.amount")?;
    if threshold < 0 {
        return Err(LoweringError::native(
            "history count threshold must be non-negative",
        ));
    }
    if kind == "history_count_at_least" && threshold == 1
        && map["history_query"] == serde_json::json!({
            "schema_version":7, "event":"permanent_plus_one_counters_placed",
            "relation":"controller", "reduction":"count", "source_only":false,
            "types_all":["creature"], "types_any":[], "excluded_types":[]
        })
    {
        return Ok(PublicCondition::ControllerPutPlusOneOnCreatureThisTurn);
    }
    let hq = map["history_query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public condition envelope"))?;
    let hq_version = exact_u32(
        hq.get("schema_version")
            .ok_or_else(|| LoweringError::native("unrepresented public condition envelope"))?,
        "history_query.schema_version",
    )?;
    if hq_version == 7 || hq_version == 14 {
        let invalid = || LoweringError::native("unsupported filtered public history");
        if threshold != 1 || kind != "history_count_at_least" {
            return Err(invalid());
        }
        let query = &map["history_query"];
        let condition = if hq_version == 14 {
            let subtype = query["creature_subtype"].as_str().ok_or_else(invalid)?;
            if query != &serde_json::json!({
                "schema_version": 14, "event": "permanent_entered", "relation": "controller",
                "reduction": "count", "types_all": [], "types_any": [], "excluded_types": [],
                "creature_subtype": subtype
            }) {
                return Err(invalid());
            }
            PublicCondition::ControlledSubtypeEnteredThisTurn { subtype: subtype.to_owned() }
        } else if query == &serde_json::json!({
            "schema_version": 7, "event": "permanent_plus_one_counters_placed",
            "relation": "controller", "reduction": "count", "source_only": true,
            "types_all": [], "types_any": [], "excluded_types": []
        }) {
            PublicCondition::ControllerPutPlusOneOnSourceThisTurn
        } else {
            return Err(invalid());
        };
        condition.validate_stable().map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(condition);
    }
    if !matches!(hq_version, 1 | 2 | 6) {
        return Err(LoweringError::native(
            "unrepresented public condition envelope",
        ));
    }
    let valid_keys = has_exact_keys(hq, HISTORY_QUERY_KEYS)
        || (hq_version == 2
            && has_exact_keys_plus(hq, HISTORY_QUERY_KEYS, &["origin"])
            && hq["origin"].is_null());
    if !valid_keys {
        return Err(LoweringError::native(
            "unrepresented public condition envelope",
        ));
    }
    let scope = match exact_str(&hq["relation"], "history_query.relation")? {
        "controller" => ZoneScope::Controller,
        "opponent" | "opponents" => ZoneScope::Opponent,
        "any_player" | "all_players" => ZoneScope::AllPlayers,
        _ => {
            return Err(LoweringError::native(
                "unrepresented public condition envelope",
            ));
        }
    };
    let event = exact_str(&hq["event"], "history_query.event")?;
    let reduction = exact_str(&hq["reduction"], "history_query.reduction")?;
    let types_all = exact_str_list(&hq["types_all"], "history_query.types_all")?;
    let types_any = exact_str_list(&hq["types_any"], "history_query.types_any")?;
    let excluded_types = exact_str_list(&hq["excluded_types"], "history_query.excluded_types")?;
    let metric = match (
        event,
        reduction,
        types_all.as_slice(),
        types_any.as_slice(),
        excluded_types.as_slice(),
    ) {
        ("player_gained_life", "sum_amount", [], [], []) => TurnMetric::LifeGained { scope },
        ("player_lost_life", "sum_amount", [], [], []) => TurnMetric::LifeLost { scope },
        ("spell_cast", "count", [], [], []) => TurnMetric::SpellsCast { scope },
        ("spell_cast", "count", [], [], ["creature"]) => {
            TurnMetric::NoncreatureSpellsCast { scope }
        }
        ("spell_cast", "count", [], ["instant", "sorcery"] | ["sorcery", "instant"], []) => {
            TurnMetric::InstantOrSorcerySpellsCast { scope }
        }
        ("creature_died", "count", [], [], []) => TurnMetric::CreaturesDied { scope },
        ("permanent_left", "count", [], [], []) => TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: false,
        },
        ("permanent_left", "count", [], [], ["land"]) => TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: true,
        },
        ("permanent_entered", "count", [], [], []) => TurnMetric::PermanentsEntered {
            scope,
            card_type: None,
            exclude_lands: false,
        },
        ("permanent_entered", "count", [], [], ["land"]) => TurnMetric::PermanentsEntered {
            scope,
            card_type: None,
            exclude_lands: true,
        },
        ("permanent_entered", "count", [ty], [], []) => TurnMetric::PermanentsEntered {
            scope,
            card_type: Some(parse_card_type(ty)?),
            exclude_lands: false,
        },
        ("permanent_entered", "count", [ty], [], ["land"]) => TurnMetric::PermanentsEntered {
            scope,
            card_type: Some(parse_card_type(ty)?),
            exclude_lands: true,
        },
        ("creature_attacked", "count", [], [], []) => TurnMetric::CreaturesAttacked { scope },
        ("spell_warped", "count", [], [], []) => TurnMetric::SpellsWarped { scope },
        ("card_discarded", "count", [], [], []) => TurnMetric::CardsDiscarded { scope },
        ("card_arrived_graveyard", "count", [ty], [], []) => TurnMetric::CardsArrivedGraveyard {
            scope,
            from_battlefield_only: false,
            exclude_battlefield_origin: false,
            types_all: vec![parse_card_type(ty)?],
            types_any: Vec::new(),
        },
        ("card_left_graveyard", "count", [], [], []) => TurnMetric::CardsLeftGraveyard { scope },
        ("permanent_sacrificed", "count", [], [], []) => TurnMetric::PermanentsSacrificed {
            scope,
            card_type: None,
        },
        ("permanent_sacrificed", "count", [ty], [], []) => TurnMetric::PermanentsSacrificed {
            scope,
            card_type: Some(parse_card_type(ty)?),
        },
        _ => {
            return Err(LoweringError::native(
                "unrepresented public condition envelope",
            ));
        }
    };
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    let condition = match kind {
        "history_count_at_least" => PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: threshold,
        },
        "history_count_at_most" => PublicCondition::QuantityAtMost {
            quantity,
            maximum: threshold,
        },
        _ => unreachable!(),
    };
    condition
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(condition)
}

pub(super) fn lower_w8_public_condition(
    spec: crate::predicates::public_state::W8PublicConditionSpec,
) -> LoweringResult<PublicCondition> {
    use crate::predicates::public_state::{CreatureExcludeRef, NumericCharacteristicKind, NumericComparison as W8NumericComparison, PowerAggregateReduction as W8PowerAggregateReduction, W8PublicConditionSpec};
    let condition = match spec {
        W8PublicConditionSpec::ControllerCreatureNumericExists(s) => {
            PublicCondition::ControllerCreatureNumericExists {
                characteristic: match s.numeric_characteristic.characteristic {
                    NumericCharacteristicKind::Power => EffectiveStat::Power,
                    NumericCharacteristicKind::Toughness => EffectiveStat::Toughness,
                },
                comparison: match s.numeric_characteristic.comparison {
                    W8NumericComparison::AtLeast => NumericComparison::AtLeast,
                    W8NumericComparison::AtMost => NumericComparison::AtMost,
                },
                value: s.numeric_characteristic.value,
                exclude_source: matches!(s.exclude_ref, Some(CreatureExcludeRef::SourceZoneObject)),
            }
        }
        W8PublicConditionSpec::PublicPowerAggregateAtLeast(s) => {
            PublicCondition::PublicPowerAggregateAtLeast {
                characteristic: match s.characteristic {
                    NumericCharacteristicKind::Power => EffectiveStat::Power,
                    NumericCharacteristicKind::Toughness => EffectiveStat::Toughness,
                },
                reduction: match s.reduction {
                    W8PowerAggregateReduction::Sum => PowerAggregateReduction::Sum,
                    W8PowerAggregateReduction::DistinctCount => {
                        PowerAggregateReduction::DistinctCount
                    }
                },
                minimum: s.amount,
            }
        }
        W8PublicConditionSpec::ControllerMaxSpeed(_) => PublicCondition::ControllerMaxSpeed,
        W8PublicConditionSpec::PermanentColorIsMostCommon(s) => {
            PublicCondition::PermanentColorIsMostCommon { color: s.color }
        }
        W8PublicConditionSpec::ControllerMoreLifeThanOpponent(_) => {
            PublicCondition::ControllerMoreLifeThanOpponent
        }
    };
    condition
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(condition)
}

pub(super) fn lower_public_condition_depth(
    raw: &Value,
    schema_version: u16,
    attached_recipient: bool,
    depth: usize,
) -> LoweringResult<PublicCondition> {
    if depth > MAX_PUBLIC_CONDITION_DEPTH {
        return Err(LoweringError::native(
            "public condition exceeds maximum nesting depth",
        ));
    }
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public condition envelope"))?;

    if schema_version >= 6
        && has_exact_keys(map, COMPOUND_CONDITION_KEYS)
        && exact_u32(&map["schema_version"], "condition.schema_version").ok() == Some(6)
        && map["amount"].is_null()
        && map["counter_name"].is_null()
        && matches!(map["kind"].as_str(), Some("all" | "any"))
    {
        let raw_terms = map["terms"]
            .as_array()
            .ok_or_else(|| LoweringError::native("compound condition terms must be an array"))?;
        if raw_terms.is_empty() {
            return Err(LoweringError::native(
                "compound public condition cannot be empty",
            ));
        }
        if raw_terms.len() > MAX_PUBLIC_CONDITION_CHILDREN {
            return Err(LoweringError::native(
                "compound public condition exceeds maximum branch count",
            ));
        }
        let mut conditions = Vec::with_capacity(raw_terms.len());
        for term in raw_terms {
            conditions.push(lower_public_condition_depth(
                term,
                schema_version,
                attached_recipient,
                depth + 1,
            )?);
        }
        let condition = match map["kind"].as_str() {
            Some("all") => PublicCondition::All { conditions },
            Some("any") => PublicCondition::Any { conditions },
            _ => unreachable!(),
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if schema_version >= 6
        && has_exact_keys(map, &["kind", "ordinal", "schema_version"])
        && map["kind"].as_str() == Some("ability_resolution_ordinal")
        && is_version_one(&map["schema_version"])
    {
        let ordinal = exact_u32(&map["ordinal"], "condition.ordinal")?;
        if ordinal == 0 {
            return Err(LoweringError::native(
                "ability resolution ordinal must be positive",
            ));
        }
        let condition = PublicCondition::AbilityResolutionOrdinal { ordinal };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if schema_version >= 6
        && has_exact_keys(map, &["amount", "maximum"])
        && let Some(amount_map) = map["amount"].as_object()
        && has_exact_keys(
            amount_map,
            &[
                "binding_id",
                "characteristic",
                "coefficient",
                "history_fact",
                "kind",
                "origin",
                "schema_version",
            ],
        )
        && is_version_one(&amount_map["schema_version"])
        && amount_map["kind"].as_str() == Some("scalar_effect_amount")
        && amount_map["origin"].as_str() == Some("target_characteristic")
        && amount_map["binding_id"].is_null()
        && amount_map["history_fact"].is_null()
        && exact_i32(&amount_map["coefficient"], "condition.amount.coefficient").ok() == Some(1)
    {
        let characteristic = match exact_str(
            &amount_map["characteristic"],
            "condition.amount.characteristic",
        )? {
            "mana_value" => PaidObjectCharacteristic::ManaValue,
            "power" => PaidObjectCharacteristic::Power,
            "toughness" => PaidObjectCharacteristic::Toughness,
            _ => {
                return Err(LoweringError::native(
                    "unrepresented public condition envelope",
                ));
            }
        };
        let maximum = exact_i32(&map["maximum"], "condition.maximum")?;
        let condition = PublicCondition::TargetCharacteristicAtMost {
            slot: 0,
            characteristic,
            maximum,
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if schema_version >= 6
        && has_exact_keys(map, &["kind", "reference"])
        && let Some(optional) = match map["kind"].as_str() {
            Some("original_target_controller_equals_resolver") => Some(false),
            Some("original_optional_target_controller_equals_resolver") => Some(true),
            _ => None,
        }
        && let Some(ref_map) = map["reference"].as_object()
        && has_exact_keys(ref_map, &["index", "kind", "schema_version"])
        && is_version_one(&ref_map["schema_version"])
        && ref_map["kind"].as_str() == Some("target_controller_information")
    {
        let index = exact_u32(&ref_map["index"], "condition.reference.index")?;
        let slot = u8::try_from(index).map_err(|_| {
            LoweringError::native("target controller information index exceeds u8 range")
        })?;
        let condition = PublicCondition::OriginalTargetControllerEqualsResolver { slot, optional };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if schema_version >= 6
        && has_exact_keys(map, HISTORY_CONDITION_KEYS)
        && exact_u32(&map["schema_version"], "condition.schema_version").ok() == Some(8)
        && map["counter_name"].is_null()
        && let Some(kind @ ("history_count_at_least" | "history_count_at_most")) =
            map["kind"].as_str()
    {
        return lower_history_count_condition(map, kind);
    }

    if schema_version >= 4
        && has_exact_keys(map, SOURCE_COUNTER_KEYS)
        && map["kind"].as_str() == Some("source_counter_at_least")
        && is_version_one(&map["schema_version"])
    {
        let minimum = exact_u32(&map["amount"], "condition.amount")?;
        if minimum == 0 {
            return Err(LoweringError::native(
                "source counter threshold must be positive",
            ));
        }
        let counter_name = exact_str(&map["counter_name"], "condition.counter_name")?;
        let counter = lower_counter_kind(counter_name, schema_version)?;
        let condition = PublicCondition::SourceCounterAtLeast { counter, minimum };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if schema_version >= 6
        && has_exact_keys(map, SOURCE_COUNTER_KEYS)
        && map["kind"].as_str() == Some("source_counter_at_most")
        && is_version_one(&map["schema_version"])
    {
        let maximum = exact_i32(&map["amount"], "condition.amount")?;
        if maximum < 0 {
            return Err(LoweringError::native(
                "source counter threshold must be non-negative",
            ));
        }
        let counter_name = exact_str(&map["counter_name"], "condition.counter_name")?;
        let counter = lower_counter_kind(counter_name, schema_version)?;
        let condition = PublicCondition::QuantityAtMost {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter { counter },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            maximum,
        };
        condition
            .validate_stable()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if has_exact_keys(map, SOURCE_COUNTER_KEYS)
        && map["counter_name"].is_null()
        && is_version_one(&map["schema_version"])
    {
        let condition = match map["kind"].as_str() {
            Some("controller_hand_count_at_least") => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller hand count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerHandCount,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Hand],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                })
            }
            Some("controller_hand_count_at_most") if schema_version >= 6 => {
                let maximum = exact_i32(&map["amount"], "condition.amount")?;
                if maximum < 0 {
                    return Err(LoweringError::native(
                        "controller hand count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerHandCount,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Hand],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    maximum,
                })
            }
            Some("controller_spell_cast_count_at_least") if schema_version >= 6 => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller spell cast count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                })
            }
            Some("controller_noncreature_spell_cast_count_at_least") if schema_version >= 6 => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller noncreature spell cast count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                })
            }
            Some("controller_instant_sorcery_cast_count_at_least") if schema_version >= 6 => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller instant or sorcery spell cast count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                })
            }
            Some("controller_draw_count_at_least") if schema_version >= 6 => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller draw count threshold must be non-negative",
                    ));
                }
                Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                })
            }
            Some("controller_turn") if schema_version >= 6 && map["amount"].is_null() => {
                Some(PublicCondition::ControllerTurn)
            }
            Some("other_turn") if schema_version >= 6 && map["amount"].is_null() => {
                Some(PublicCondition::OtherTurn)
            }
            Some("controller_has_citys_blessing")
                if schema_version >= 6 && map["amount"].is_null() =>
            {
                Some(PublicCondition::ControllerHasCitysBlessing)
            }
            Some("source_entered_this_turn") if schema_version >= 6 && map["amount"].is_null() => {
                Some(PublicCondition::SourceEnteredThisTurn)
            }
            Some("controller_is_monarch") if schema_version >= 6 && map["amount"].is_null() => {
                Some(PublicCondition::ControllerIsMonarch)
            }
            Some("source_total_counters_at_least") if schema_version >= 6 => {
                let minimum = exact_u32(&map["amount"], "condition.amount")?;
                if minimum == 0 {
                    return Err(LoweringError::native(
                        "source total counter threshold must be positive",
                    ));
                }
                Some(PublicCondition::SourceTotalCountersAtLeast { minimum })
            }
            Some("opponent_poison_counter_at_least") if schema_version >= 6 => {
                let minimum = exact_u32(&map["amount"], "condition.amount")?;
                if minimum == 0 {
                    return Err(LoweringError::native(
                        "opponent poison threshold must be positive",
                    ));
                }
                Some(PublicCondition::OpponentPoisonAtLeast { minimum })
            }
            Some("controller_life_at_least") if schema_version >= 6 => {
                Some(PublicCondition::ControllerLifeAtLeast {
                    minimum: exact_i32(&map["amount"], "condition.amount")?,
                })
            }
            Some("controller_life_at_most") if schema_version >= 6 => {
                Some(PublicCondition::ControllerLifeAtMost {
                    maximum: exact_i32(&map["amount"], "condition.amount")?,
                })
            }
            Some("opponent_life_at_most") if schema_version >= 6 => {
                Some(PublicCondition::OpponentLifeAtMost {
                    maximum: exact_i32(&map["amount"], "condition.amount")?,
                })
            }
            _ => None,
        };
        if let Some(condition) = condition {
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            return Ok(condition);
        }
    }

    if schema_version >= 4
        && has_exact_keys(map, COMMANDER_CONDITION_KEYS)
        && map["counter_name"].is_null()
        && map["kind"].as_str() == Some("public_fact_at_least")
        && map["predicate"].is_null()
        && map["quantity"].is_null()
    {
        let cond_version = exact_u32(&map["schema_version"], "condition.schema_version").ok();
        if cond_version == Some(4)
            && is_exact_one(&map["amount"])
            && map["fact"].as_str() == Some("controller_controls_own_commander")
            && map["fact_parameter"].is_null()
        {
            return Ok(PublicCondition::ControllerControlsOwnCommander);
        }
        if schema_version >= 6 && cond_version == Some(4)
            && map["fact"].as_str() == Some("source_renowned")
            && map["fact_parameter"].is_null() && is_exact_one(&map["amount"])
        {
            return Ok(PublicCondition::SourceRenowned);
        }
        if schema_version >= 6 && matches!(cond_version, Some(4 | 6)) {
            if cond_version == Some(4)
                && map["fact"].as_str()
                    == Some(crate::predicates::public_state::FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN)
                && crate::predicates::public_state::is_mapped_public_condition(raw)
            {
                return crate::predicates::public_state::lower_mapped_public_condition(schema_version, raw);
            }
            if cond_version == Some(4) && map["fact_parameter"].is_null() {
                match map["fact"].as_str() {
                    Some("opponent_hand_empty") if is_exact_one(&map["amount"]) =>
                        return Ok(PublicCondition::OpponentHasEmptyHand),
                    Some("current_combat_after_blockers") if is_exact_one(&map["amount"]) =>
                        return Ok(PublicCondition::CurrentCombatAfterBlockers),
                    Some("first_combat_before_damage") if is_exact_one(&map["amount"]) =>
                        return Ok(PublicCondition::FirstCombatBeforeDamage),
                    Some("source_attacked_battle_this_turn") if is_exact_one(&map["amount"]) =>
                        return Ok(PublicCondition::SourceAttackedBattleThisTurn),
                    Some("controller_distinct_creatures_attacked_this_turn") => {
                        let minimum = exact_u32(&map["amount"], "distinct attacking creatures")?;
                        if minimum == 0 {
                            return Err(LoweringError::native("distinct attacker threshold must be positive"));
                        }
                        // Keep the already published exact-two definition canonical.
                        return Ok(if minimum == 2 {
                            PublicCondition::ControllerAttackedWithTwoDistinctCreatures
                        } else {
                            PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { minimum }
                        });
                    }
                    Some("controller_unlocked_room_doors") => {
                        let minimum = exact_u32(&map["amount"], "unlocked room doors")?;
                        if minimum == 0 {
                            return Err(LoweringError::native("unlocked Room door threshold must be positive"));
                        }
                        return Ok(PublicCondition::ControllerUnlockedRoomDoorsAtLeast { minimum });
                    }
                    _ => {}
                }
            }
            return lower_v6_public_fact_condition(map);
        }
    }

    if schema_version >= 6 {
        if has_exact_keys(map, &["kind", "name", "schema_version"])
            && map["kind"].as_str() == Some("controller_has_other_named_creature")
            && exact_u32(&map["schema_version"], "condition.schema_version").ok() == Some(1)
        {
            let name = exact_str(&map["name"], "condition.name")?;
            if !is_valid_card_name(name) {
                return Err(LoweringError::native(
                    "controller_has_other_named_creature name must be non-empty and trimmed",
                ));
            }
            let condition = PublicCondition::ControllerHasOtherNamedCreature {
                name: name.to_string(),
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            return Ok(condition);
        }
        if has_exact_keys(map, &["attachment", "kind", "schema_version"])
            && map["kind"].as_str() == Some("attached_creature_has_greatest_power")
            && exact_u32(&map["schema_version"], "condition.schema_version").ok() == Some(1)
            && let Some(att) = map["attachment"].as_object()
            && has_exact_keys(
                att,
                &["kind", "relation", "required_card_type", "schema_version"],
            )
            && att["kind"].as_str() == Some("source_attachment")
            && att["relation"].as_str() == Some("enchanted_object")
            && att["required_card_type"].as_str() == Some("creature")
            && exact_u32(&att["schema_version"], "condition.attachment.schema_version").ok()
                == Some(2)
        {
            let condition = PublicCondition::AttachedCreatureHasGreatestPower;
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            return Ok(condition);
        }
        if crate::predicates::public_state::is_mapped_public_condition(raw) {
            return crate::predicates::public_state::lower_mapped_public_condition(schema_version, raw);
        }
        let is_w8_pub_cond = match map.get("kind").and_then(Value::as_str) {
            Some(
                crate::predicates::public_state::KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS
                | crate::predicates::public_state::KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST
                | crate::predicates::public_state::KIND_CONTROLLER_MAX_SPEED
                | crate::predicates::public_state::KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT,
            ) => true,
            Some(crate::predicates::public_state::KIND_PUBLIC_FACT_AT_LEAST) => {
                map.get("fact").and_then(Value::as_str)
                    == Some(crate::predicates::public_state::FACT_PERMANENT_COLOR_IS_MOST_COMMON)
            }
            _ => false,
        };
        if is_w8_pub_cond {
            let spec = crate::predicates::public_state::parse_w8_public_condition(schema_version, raw)?;
            return lower_w8_public_condition(spec);
        }
    }

    if !has_exact_keys(map, PUBLIC_CONDITION_V2_KEYS)
        || exact_u32(&map["schema_version"], "condition.schema_version").ok() != Some(2)
        || !map["counter_name"].is_null()
    {
        return Err(LoweringError::native(
            "unrepresented public condition envelope",
        ));
    }

    match map["kind"].as_str() {
        Some("query_count_at_least") if map["predicate"].is_null() => {
            if schema_version >= 6 && map["quantity"]["reduction"] == "total_counters" {
                let minimum = exact_u32(&map["amount"], "controlled creature counter threshold")?;
                let mut raw = map["quantity"].clone();
                raw["reduction"] = Value::String("object_count".into());
                let quantity = lower_public_query(&raw, schema_version)?;
                if minimum == 0 || quantity != (QueryQuantity {
                    domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController, ..ObjectPredicate::default()
                    },
                }) {
                    return Err(LoweringError::native("total counter threshold requires controlled creatures"));
                }
                return Ok(PublicCondition::ControlledCreatureCounterTotalAtLeast { minimum });
            }
            let quantity = lower_public_query(&map["quantity"], schema_version)?;
            let minimum = exact_i32(&map["amount"], "condition.amount")?;
            if minimum < 0 || quantity.predicate.power.is_some() {
                return Err(LoweringError::native(
                    "public count threshold needs stable, bounded facts",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum,
            };
            if schema_version < 6 || !condition.is_controlled_flying_creature_threshold() {
                condition.validate_stable().map_err(|err| LoweringError::native(err.to_string()))?;
            }
            Ok(condition)
        }
        Some("query_count_at_most") if schema_version >= 6 && map["predicate"].is_null() => {
            let quantity = lower_public_query(&map["quantity"], schema_version)?;
            let maximum = exact_i32(&map["amount"], "condition.amount")?;
            if maximum < 0 {
                return Err(LoweringError::native(
                    "public count threshold needs stable, bounded facts",
                ));
            }
            let condition = PublicCondition::QuantityAtMost { quantity, maximum };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(condition)
        }
        Some("attached_matches_query")
            if schema_version >= 5
                && attached_recipient
                && map["amount"].is_null()
                && map["quantity"].is_null() =>
        {
            let predicate =
                lower_quantity_predicate(&map["predicate"], None, None, schema_version, false)?;
            if predicate.needs_completed_facts() {
                return Err(LoweringError::native(
                    "attached condition requires earlier characteristic facts",
                ));
            }
            let condition = PublicCondition::ObjectMatches {
                subject: ConditionSubject::Recipient,
                predicate,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(condition)
        }
        Some("source_matches_query") if map["amount"].is_null() && map["quantity"].is_null() => {
            if is_equipped_only_battlefield_query(&map["predicate"]) {
                return equipped_condition(ConditionSubject::Source);
            }
            if is_enchanted_only_battlefield_query(&map["predicate"]) {
                return enchanted_condition(ConditionSubject::Source);
            }
            let predicate =
                lower_quantity_predicate(&map["predicate"], None, None, schema_version, false)?;
            if predicate.power.is_some() {
                return Err(LoweringError::native(
                    "stable condition cannot read completed power",
                ));
            }
            let condition = PublicCondition::ObjectMatches {
                subject: ConditionSubject::Source,
                predicate,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(condition)
        }
        _ => Err(LoweringError::native("unsupported public condition")),
    }
}

pub fn lower_public_condition_ext(
    raw: &Value,
    schema_version: u16,
    attached_recipient: bool,
) -> LoweringResult<PublicCondition> {
    lower_public_condition_depth(raw, schema_version, attached_recipient, 0)
}

/// Lower one stable public condition without attached-recipient context.
pub fn lower_public_condition(raw: &Value, schema_version: u16) -> LoweringResult<PublicCondition> {
    lower_public_condition_ext(raw, schema_version, false)
}
