use super::*;

// ---------------------------------------------------------------------------
// Cost modifiers (`cast.cost.modify`)
// ---------------------------------------------------------------------------

pub(super) fn lower_sum_stat_reduction(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public characteristic reduction"))?;
    if schema_version >= 6
        && map.get("schema_version").and_then(Value::as_u64) == Some(4)
        && has_exact_keys(
            map,
            &[
                "characteristic",
                "controller_relation",
                "minimum_value",
                "query",
                "reduction",
                "schema_version",
            ],
        )
    {
        if exact_str(&map["controller_relation"], "stat reduction")? != "source_controller"
            || exact_str(&map["characteristic"], "stat reduction characteristic")? != "power"
            || exact_str(&map["reduction"], "stat reduction")? != "count_at_least"
        {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
        let minimum_value = exact_i32(&map["minimum_value"], "stat reduction minimum_value")?;
        if minimum_value < 0 {
            return Err(LoweringError::native(
                "stat reduction minimum_value must be nonnegative",
            ));
        }
        let query_val = fold_singleton_subtypes_all(&map["query"])?;
        let mut predicate = lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            schema_version,
            false,
            false,
        )?;
        if predicate.power.is_some()
            || (!predicate.types_all.contains(&CardType::Creature)
                && predicate.types_any.as_slice() != [CardType::Creature])
        {
            return Err(LoweringError::native(
                "stat reduction requires a creature collection",
            ));
        }
        predicate.power = Some(PowerBound::AtLeast(minimum_value));
        return Ok(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::Count,
        });
    }
    if !has_exact_keys(
        map,
        &[
            "characteristic",
            "controller_relation",
            "query",
            "reduction",
            "schema_version",
        ],
    ) || exact_str(&map["controller_relation"], "stat reduction")? != "source_controller"
    {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let agg_version = exact_u32(&map["schema_version"], "stat reduction schema_version")?;
    let characteristic = exact_str(&map["characteristic"], "stat reduction characteristic")?;
    let reduction_name = exact_str(&map["reduction"], "stat reduction")?;
    if schema_version >= 6
        && agg_version == 6
        && characteristic == "mana_value"
        && reduction_name == "maximum"
    {
        let query_val = fold_singleton_subtypes_all(&map["query"])?;
        let predicate = lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            schema_version,
            false,
            false,
        )?;
        return Ok(QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::MaximumManaValue,
        });
    }
    if agg_version != 1 {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let stat = match characteristic {
        "power" => EffectiveStat::Power,
        "toughness" => EffectiveStat::Toughness,
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let reduction = match reduction_name {
        "sum" => QueryReduction::Sum(stat),
        "maximum" if schema_version >= 6 => QueryReduction::Maximum(stat),
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let query_val = fold_singleton_subtypes_all(&map["query"])?;
    let predicate = lower_object_predicate(
        &query_val,
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        false,
        schema_version,
        false,
        false,
    )?;
    if !predicate.types_all.contains(&CardType::Creature)
        && predicate.types_any.as_slice() != [CardType::Creature]
    {
        return Err(LoweringError::native(
            "stat reduction requires a creature collection",
        ));
    }
    Ok(QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction,
    })
}

pub(super) const METRIC_KEYS_V1: [&str; 8] = [
    "color",
    "kind",
    "maximum",
    "minimum",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];
pub(super) const METRIC_KEYS_WITH_COUNTER: [&str; 9] = [
    "color",
    "counter_name",
    "kind",
    "maximum",
    "minimum",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];
pub(super) const SELF_PUBLIC_STATE_CONDITION_CAPABILITY: &str = "casting.cost.self_public_state_condition";
pub(super) const METRIC_KEYS_PUBLIC_STATE: [&str; 10] = [
    "color",
    "counter_name",
    "kind",
    "maximum",
    "minimum",
    "public_state",
    "queries",
    "require_all",
    "schema_version",
    "turn_fact",
];

pub(super) fn lower_self_public_threshold_query(
    raw_entry: &Value,
    minimum: i32,
    schema_version: u16,
) -> LoweringResult<PublicCondition> {
    let raw_count = raw_entry
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["query", "schema_version", "scope"])
                && is_version_one(&obj["schema_version"])
        })
        .ok_or_else(|| {
            LoweringError::native("fixed public threshold requires an exact query envelope")
        })?;
    let scope_name = exact_str(&raw_count["scope"], "fixed public threshold scope")?;
    let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
    let zones = query_val
        .as_object()
        .and_then(|obj| obj.get("zones"))
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("fixed public threshold query requires an explicit zone")
        })?;
    if zones.len() != 1 {
        return Err(LoweringError::native(
            "fixed public threshold query requires exactly one zone",
        ));
    }
    let zone_name = exact_str(&zones[0], "fixed public threshold zone")?;
    let quantity = match zone_name {
        "battlefield" => {
            let controller = match scope_name {
                "all_zones" => ControllerRelation::Any,
                "controller_zone" => ControllerRelation::ContextController,
                "opponents_combined" => ControllerRelation::Opponent,
                // "If an opponent controls ..." matches opponents_combined iff minimum == 1.
                "any_opponent" if minimum == 1 => ControllerRelation::Opponent,
                _ => {
                    return Err(LoweringError::native(
                        "fixed public threshold needs a supported battlefield scope",
                    ));
                }
            };
            let predicate = lower_object_predicate_ext(
                &query_val,
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(false),
                schema_version,
                true,
                false,
                false,
            )?;
            QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::Count,
            }
        }
        "graveyard" => {
            let scope = match scope_name {
                "all_zones" => ZoneScope::AllPlayers,
                "controller_zone" => ZoneScope::Controller,
                "opponents_combined" => ZoneScope::Opponent,
                // "If an opponent has a ... in their graveyard" matches opponents_combined iff minimum == 1.
                "any_opponent" if minimum == 1 => ZoneScope::Opponent,
                _ => {
                    return Err(LoweringError::native(
                        "fixed public threshold needs a supported graveyard scope",
                    ));
                }
            };
            let predicate = lower_object_predicate_ext(
                &query_val,
                Some(&[Zone::Graveyard]),
                None,
                Some(false),
                schema_version,
                true,
                false,
                false,
            )?;
            QueryQuantity {
                domain: QueryDomain::Graveyard { scope },
                predicate,
                reduction: QueryReduction::Count,
            }
        }
        _ => {
            return Err(LoweringError::native(
                "fixed public threshold requires a battlefield or graveyard zone",
            ));
        }
    };
    Ok(PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity,
        minimum,
    })
}

pub(super) fn lower_self_public_condition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_metric: &Value,
) -> LoweringResult<Option<PublicCondition>> {
    let Some(metric) = raw_metric.as_object() else {
        return Ok(None);
    };
    let Some(kind) = metric.get("kind").and_then(Value::as_str) else {
        return Ok(None);
    };
    match kind {
        "fixed_public_threshold" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self fixed public threshold cost reduction requires schema version 6+",
                ));
            }
            if metric.get("color").is_some_and(|v| !v.is_null())
                || metric.get("maximum").is_some_and(|v| !v.is_null())
                || metric.get("turn_fact").is_some_and(|v| !v.is_null())
            {
                return Err(LoweringError::native(
                    "unsupported fixed public threshold metric fields",
                ));
            }
            let has_v1 = has_exact_keys(metric, &METRIC_KEYS_V1)
                && is_version_one(&metric["schema_version"]);
            let has_v2 = has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                && exact_u32(
                    &metric["schema_version"],
                    "fixed public threshold schema_version",
                )? == 2
                && metric.get("counter_name").is_none_or(Value::is_null);
            if !has_v1 && !has_v2 {
                return Err(LoweringError::native(
                    "unsupported fixed public threshold metric envelope",
                ));
            }
            let minimum = exact_i32(&metric["minimum"], "fixed public threshold minimum")?;
            if minimum <= 0 {
                return Err(LoweringError::native(
                    "fixed public threshold minimum must be positive",
                ));
            }
            let require_all = metric["require_all"].as_bool().ok_or_else(|| {
                LoweringError::native("fixed public threshold require_all must be a boolean")
            })?;
            let raw_queries = metric["queries"].as_array().ok_or_else(|| {
                LoweringError::native("fixed public threshold queries must be an array")
            })?;
            if raw_queries.is_empty() || (!require_all && raw_queries.len() != 1) {
                return Err(LoweringError::native(
                    "fixed public threshold requires one query or require_all conjunction",
                ));
            }
            let condition = if raw_queries.len() == 1 {
                lower_self_public_threshold_query(&raw_queries[0], minimum, ctx.schema_version)?
            } else {
                let mut conditions = Vec::with_capacity(raw_queries.len());
                for raw_entry in raw_queries {
                    conditions.push(lower_self_public_threshold_query(
                        raw_entry,
                        minimum,
                        ctx.schema_version,
                    )?);
                }
                PublicCondition::All { conditions }
            };
            if !condition.is_controlled_flying_creature_threshold() {
                condition.validate_stable().map_err(|err| LoweringError::native(err.to_string()))?;
            }
            Ok(Some(condition))
        }
        "fixed_public_state_condition" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self public state condition cost reduction requires schema version 6+",
                ));
            }
            if !ability.has_capability(SELF_PUBLIC_STATE_CONDITION_CAPABILITY) {
                return Err(LoweringError::native(
                    "self public state condition cost reduction requires capability",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_PUBLIC_STATE)
                || exact_u32(
                    &metric["schema_version"],
                    "self public state condition schema_version",
                )? != 5
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported self public state condition metric envelope",
                ));
            }
            let condition = lower_public_condition(&metric["public_state"], ctx.schema_version)?;
            Ok(Some(condition))
        }
        "turn_fact" => {
            let turn_fact = match metric.get("turn_fact").and_then(Value::as_str) {
                Some(
                    fact @ ("controller_turn"
                    | "controller_cast_another_spell"
                    | "controller_cast_instant_or_sorcery"
                    | "creature_died"
                    | "controller_attacked"
                    | "controller_sacrificed_permanent"
                    | "opponent_cast_two_spells"),
                ) => fact,
                _ => return Ok(None),
            };
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self turn-fact cost reduction requires schema version 6+",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_V1)
                || !is_version_one(&metric["schema_version"])
                || !metric["color"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported self turn-fact metric envelope",
                ));
            }
            let condition = match turn_fact {
                "controller_turn" => PublicCondition::ControllerTurn,
                "controller_attacked" => PublicCondition::ControllerAttackedThisTurn,
                "controller_cast_another_spell" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                "controller_cast_instant_or_sorcery" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                "opponent_cast_two_spells" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Opponent,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 2,
                },
                "creature_died" => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
                "controller_sacrificed_permanent" => PublicCondition::QuantityAtLeast {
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
                },
                _ => unreachable!("guarded above"),
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        "controller_draw_count" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self controller_draw_count cost reduction requires schema version 6+",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                || exact_u32(
                    &metric["schema_version"],
                    "controller_draw_count schema_version",
                )? != 2
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported controller_draw_count metric envelope",
                ));
            }
            let minimum = exact_i32(&metric["minimum"], "controller_draw_count minimum")?;
            if minimum <= 0 {
                return Err(LoweringError::native(
                    "controller_draw_count minimum must be positive",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        "creature_attacking_controller" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "self creature_attacking_controller cost reduction requires schema version 6+",
                ));
            }
            if !ability.has_capability("casting.cost.self_attacking_controller") {
                return Err(LoweringError::native(
                    "self creature_attacking_controller cost reduction requires capability",
                ));
            }
            if !has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER)
                || exact_u32(
                    &metric["schema_version"],
                    "creature_attacking_controller schema_version",
                )? != 4
                || !metric["color"].is_null()
                || !metric["counter_name"].is_null()
                || !metric["maximum"].is_null()
                || !metric["minimum"].is_null()
                || !metric["turn_fact"].is_null()
                || metric["require_all"].as_bool() != Some(false)
                || !metric["queries"].as_array().is_some_and(Vec::is_empty)
            {
                return Err(LoweringError::native(
                    "unsupported creature_attacking_controller metric envelope",
                ));
            }
            let condition = PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        combat_state: Some(CombatStateFilter::AttackingActor),
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            };
            condition
                .validate_stable()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(Some(condition))
        }
        _ => Ok(None),
    }
}

pub(super) fn lower_cast_cost_metric(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_metric: &Value,
    applies_to_self: bool,
) -> LoweringResult<QueryQuantity> {
    let metric = raw_metric
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?;
    if metric.get("maximum").is_some_and(|v| !v.is_null())
        || metric.get("minimum").is_some_and(|v| !v.is_null())
        || metric.get("require_all").and_then(Value::as_bool) != Some(false)
    {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }

    let kind = exact_str(
        metric
            .get("kind")
            .ok_or_else(|| LoweringError::native("unsupported public cast price metric"))?,
        "public cast price metric kind",
    )?;
    if kind != "turn_value" && metric.get("turn_fact").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }
    if kind != "devotion" && metric.get("color").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    }
    let has_v1_envelope = has_exact_keys(metric, &METRIC_KEYS_V1);
    let has_counter_envelope = has_exact_keys(metric, &METRIC_KEYS_WITH_COUNTER);
    let counter_name_is_null = metric.get("counter_name").is_none_or(Value::is_null);
    let has_empty_queries = metric
        .get("queries")
        .and_then(Value::as_array)
        .is_some_and(Vec::is_empty);

    let is_object_count_v1 = has_v1_envelope && is_version_one(&metric["schema_version"]);
    let is_object_count_v2 = (kind == "object_count"
        || kind == "total_mana_value"
        || kind == "distinct_name_count")
        && ctx.schema_version >= 6
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "object count metric schema_version",
        )? == 2
        && counter_name_is_null;

    let quantity = if ((kind == "object_count"
        || (kind == "total_mana_value" && ctx.schema_version >= 6))
        && (is_object_count_v1 || is_object_count_v2))
        || (kind == "distinct_name_count" && is_object_count_v2)
    {
        let reduction = if kind == "total_mana_value" {
            QueryReduction::SumManaValue
        } else if kind == "distinct_name_count" {
            QueryReduction::DistinctPublicNames
        } else {
            QueryReduction::Count
        };
        if ctx.schema_version >= 6 && applies_to_self && kind == "object_count"
            && let Some([left, right]) = metric["queries"].as_array().map(Vec::as_slice)
        {
            let mut terms = Vec::new();
            for query in [left, right] {
                let mut singleton = raw_metric.clone();
                singleton["queries"] = Value::Array(vec![query.clone()]);
                terms.push(lower_cast_cost_metric(ctx, ability, &singleton, true)?);
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::Sum { terms },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity.validate().map_err(|e| LoweringError::native(e.to_string()))?;
            return Ok(quantity);
        }
        let queries = metric["queries"]
            .as_array()
            .filter(|arr| arr.len() == 1)
            .ok_or_else(|| {
                LoweringError::native("public count price requires its exact cast query")
            })?;
        let raw_count = queries[0].as_object().ok_or_else(|| {
            LoweringError::native("public count price requires its exact cast query")
        })?;
        if !has_exact_keys(raw_count, &["query", "schema_version", "scope"])
            || !is_version_one(&raw_count["schema_version"])
        {
            return Err(LoweringError::native(
                "public count price requires its exact cast query",
            ));
        }
        let scope = exact_str(&raw_count["scope"], "public count price scope")?;
        let query_val = fold_singleton_subtypes_all(&raw_count["query"])?;
        let zone_name = match query_val
            .as_object()
            .and_then(|obj| obj.get("zones"))
            .and_then(Value::as_array)
        {
            Some(zones) if zones.len() == 1 => exact_str(&zones[0], "public count price zone")?,
            Some(_) => {
                return Err(LoweringError::native(
                    "public count price requires exactly one zone",
                ));
            }
            None => "battlefield",
        };
        match zone_name {
            "battlefield" => {
                let controller = match scope {
                    "all_zones" => ControllerRelation::Any,
                    "controller_zone" => ControllerRelation::ContextController,
                    "opponents_combined" if ctx.schema_version >= 6 => ControllerRelation::Opponent,
                    _ => {
                        return Err(LoweringError::native(
                            "public count price needs an exact supported battlefield scope",
                        ));
                    }
                };
                let predicate = lower_object_predicate_ext(
                    &query_val,
                    Some(&[Zone::Battlefield]),
                    Some(controller),
                    Some(false),
                    ctx.schema_version,
                    ctx.schema_version >= 6,
                    false,
                    false,
                )?;
                if predicate.power.is_some() && ctx.schema_version < 6 {
                    return Err(LoweringError::native(
                        "public count price needs earlier battlefield facts",
                    ));
                }
                QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate,
                    reduction,
                }
            }
            "exile" if ctx.schema_version >= 6 && applies_to_self
                && scope == "controller_zone" && kind == "object_count" => {
                let predicate = lower_object_predicate_ext(
                    &query_val, Some(&[Zone::Exile]), None, Some(false),
                    ctx.schema_version, true, false, false,
                )?;
                if predicate != (ObjectPredicate {
                    zones: vec![Zone::Exile], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }) {
                    return Err(LoweringError::native("unsupported exile cast-price query"));
                }
                QueryQuantity {
                    domain: QueryDomain::Exile { scope: ZoneScope::Controller }, predicate, reduction,
                }
            }
            "graveyard" if ctx.schema_version >= 6 => {
                let zone_scope = match scope {
                    "all_zones" => ZoneScope::AllPlayers,
                    "controller_zone" => ZoneScope::Controller,
                    "opponents_combined" => ZoneScope::Opponent,
                    _ => {
                        return Err(LoweringError::native(
                            "public count price needs an exact supported graveyard scope",
                        ));
                    }
                };
                let predicate = lower_object_predicate_ext(
                    &query_val,
                    Some(&[Zone::Graveyard]),
                    None,
                    Some(false),
                    ctx.schema_version,
                    true,
                    false,
                    false,
                )?;
                QueryQuantity {
                    domain: QueryDomain::Graveyard { scope: zone_scope },
                    predicate,
                    reduction,
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported or changed object predicate zone scope",
                ));
            }
        }
    } else if ctx.schema_version >= 4
        && kind == "public_characteristic_aggregate"
        && has_exact_keys(
            metric,
            &[
                "aggregate",
                "color",
                "counter_name",
                "kind",
                "maximum",
                "minimum",
                "queries",
                "require_all",
                "schema_version",
                "turn_fact",
            ],
        )
        && exact_u32(&metric["schema_version"], "aggregate metric schema_version")? == 3
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(PUBLIC_AGGREGATE_CAPABILITY)
    {
        let aggregate = &metric["aggregate"];
        if applies_to_self
            && ctx.schema_version >= 6
            && ability.has_capability("quantity_expression.distinct_public_characteristic_count")
            && aggregate.get("reduction").and_then(Value::as_str) == Some("distinct_count")
            && aggregate.get("characteristic").and_then(Value::as_str) == Some("mana_value")
        {
            let quantity = np_lower_queries::quantities::lower_stat_reduction(
                aggregate,
                "distinct_count",
                ctx.schema_version,
            )?;
            if quantity.domain != (QueryDomain::Graveyard { scope: ZoneScope::Controller })
                || quantity.reduction != QueryReduction::DistinctManaValues
                || quantity.predicate.types_any != [CardType::Instant, CardType::Sorcery]
            {
                return Err(LoweringError::native(
                    "distinct mana value reduction requires own graveyard instants and sorceries",
                ));
            }
            quantity
        } else {
            lower_sum_stat_reduction(aggregate, ctx.schema_version)?
        }
    } else if ctx.schema_version >= 6
        && kind == "domain"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::BasicLandTypes {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "devotion"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(DEVOTION_CAPABILITY)
    {
        let color_code = exact_str(&metric["color"], "devotion metric color")?;
        let color = parse_color(color_code)?;
        QueryQuantity {
            domain: QueryDomain::ControllerDevotion(color),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && !applies_to_self
        && kind == "source_counter_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "source counter metric schema_version",
        )? == 2
        && has_empty_queries
    {
        let counter_name = exact_str(
            &metric["counter_name"],
            "source counter metric counter_name",
        )?;
        let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
        QueryQuantity {
            domain: QueryDomain::SourceCounter { counter },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && !applies_to_self
        && kind == "source_power"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "source power metric schema_version",
        )? == 4
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability("cost.modification.public_source_power")
    {
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                is_source: true,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Maximum(EffectiveStat::Power),
        }
    } else if ctx.schema_version >= 6
        && kind == "controller_experience_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "controller experience metric schema_version",
        )? == 7
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(CONTROLLER_EXPERIENCE_COST_CAPABILITY)
    {
        QueryQuantity {
            domain: QueryDomain::ControllerExperienceCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "own_graveyard_distinct_card_types"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
        && ability.has_capability(SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY)
    {
        QueryQuantity {
            domain: QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
        }
    } else if ctx.schema_version >= 6
        && kind == "permanent_color_count"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "permanent color count metric schema_version",
        )? == 2
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctColors,
        }
    } else if ctx.schema_version >= 6
        && kind == "party_size"
        && (has_v1_envelope || has_counter_envelope)
        && (is_version_one(&metric["schema_version"])
            || exact_u32(&metric["schema_version"], "party_size metric schema_version")? == 2)
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::PartySize,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "opponent_count"
        && (has_v1_envelope || has_counter_envelope)
        && is_version_one(&metric["schema_version"])
        && counter_name_is_null
        && has_empty_queries
    {
        QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else if ctx.schema_version >= 6
        && kind == "turn_value"
        && has_counter_envelope
        && exact_u32(
            &metric["schema_version"],
            "turn value metric schema_version",
        )? == 2
        && counter_name_is_null
        && has_empty_queries
    {
        let turn_fact = exact_str(&metric["turn_fact"], "turn value metric turn_fact")?;
        let turn_metric = match turn_fact {
            "opponents_attacked_count" => TurnMetric::OpponentsAttacked,
            "controller_attacked_creature_count" => TurnMetric::CreaturesAttacked {
                scope: ZoneScope::Controller,
            },
            "controller_other_spell_cast_count" => TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            },
            "opponent_spell_cast_count" => TurnMetric::SpellsCast {
                scope: ZoneScope::Opponent,
            },
            "controller_card_draw_count" => TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
            "controller_discarded_count" => TurnMetric::CardsDiscarded {
                scope: ZoneScope::Controller,
            },
            "controller_sacrificed_permanent_count" => TurnMetric::PermanentsSacrificed {
                scope: ZoneScope::Controller,
                card_type: None,
            },
            "creature_death_count" => TurnMetric::CreaturesDied {
                scope: ZoneScope::AllPlayers,
            },
            "controller_life_gained_amount" => TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            },
            "opponent_life_lost_amount" => TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            },
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported turn_value cast cost metric {turn_fact:?}"
                )));
            }
        };
        QueryQuantity {
            domain: QueryDomain::TurnHistory(turn_metric),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else {
        return Err(LoweringError::native(
            "unsupported public cast price metric",
        ));
    };

    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

pub(super) fn lower_self_public_reduction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !has_exact_keys(
        handler,
        &["event", "handler_id", "reduction", "schema_version"],
    ) || exact_str(&handler["event"], "self cost reduction")? != FIXED_SPELL_COST_REDUCTION_EVENT
        || !is_version_one(&handler["schema_version"])
    {
        return Err(LoweringError::native(
            "only one declared public count price term is represented",
        ));
    }
    let reduction = handler["reduction"]
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["schema_version", "terms"])
                && is_version_one(&obj["schema_version"])
        })
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    if ctx.schema_version >= 6
        && let Some([left, right]) = reduction["terms"].as_array().map(Vec::as_slice)
    {
        let threshold = |term: &Value| -> LoweringResult<PublicCondition> {
            if !term.as_object().is_some_and(|map| has_exact_keys(map, &["metric", "reduction", "schema_version"]))
                || !is_version_one(&term["schema_version"])
                || term["reduction"] != serde_json::json!({"GENERIC":1})
                || term["metric"]["kind"] != "fixed_public_threshold"
                || term["metric"]["minimum"].as_i64() != Some(1)
            {
                return Err(LoweringError::native("paired prices require two unit thresholds"));
            }
            lower_self_public_condition(ctx, ability, &term["metric"])?
                .ok_or_else(|| LoweringError::native("unsupported independent threshold"))
        };
        let conditions = [threshold(left)?, threshold(right)?];
        if conditions[0] == conditions[1] {
            return Err(LoweringError::native("duplicate threshold requires explicit weighting"));
        }
        let modifier = CastCostModifier {
            rule: Some(CastPriceRule::IndependentThresholds { conditions: Box::new(conditions) }),
            predicate: ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
            generic_reduction: 1, generic_increase: 0, quantity: None,
            affected_controller: AffectedSpellController::SourceController,
            applies_to_self: true, condition: None, target_condition: None,
        };
        modifier.validate().map_err(LoweringError::native)?;
        return Ok(AbilityKind::CastCost { modifier });
    }
    let terms = reduction["terms"]
        .as_array()
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    let term = terms[0]
        .as_object()
        .filter(|obj| {
            has_exact_keys(obj, &["metric", "reduction", "schema_version"])
                && is_version_one(&obj["schema_version"])
        })
        .ok_or_else(|| {
            LoweringError::native("only one declared public count price term is represented")
        })?;
    let per_map = term["reduction"].as_object().ok_or_else(|| {
        LoweringError::native("public price term must reduce generic mana per object")
    })?;
    let special = lower_self_price_rule(ctx, &term["metric"], &term["reduction"])?;
    let colored = ctx.schema_version >= 6
        && term["reduction"] == serde_json::json!({"GENERIC":2,"U":1})
        && term["metric"]["kind"] == "turn_fact"
        && term["metric"]["turn_fact"] == "controller_cast_instant_or_sorcery";
    if special.is_none() && !colored && (per_map.len() != 1 || !per_map.contains_key("GENERIC")) {
        let keys: Vec<&str> = per_map.keys().map(String::as_str).collect();
        return Err(LoweringError::native(format!(
            "color-specific self cost reduction {keys:?} cannot be lowered into CastCostModifier.generic_reduction"
        )));
    }
    let generic_reduction = match per_map.get("GENERIC") {
        Some(raw) => exact_u16(raw, "self cost reduction GENERIC")?,
        None => 0,
    };
    if generic_reduction == 0 && special.is_none() {
        return Err(LoweringError::native(
            "public price term must reduce positive generic mana per object",
        ));
    }
    let (quantity, condition) = if special.is_some()
        && !matches!(special, Some(CastPriceRule::ColoredPerObject { .. }))
    {
        (None, None)
    } else { match lower_self_public_condition(ctx, ability, &term["metric"])? {
        Some(condition) => (None, Some(condition)),
        None => (
            Some(lower_cast_cost_metric(ctx, ability, &term["metric"], true)?),
            None,
        ),
    } };

    let modifier = CastCostModifier {
        rule: special.or_else(|| colored.then_some(CastPriceRule::Colored { adjustment: [0, -1, 0, 0, 0] })),
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        },
        affected_controller: AffectedSpellController::SourceController,
        generic_reduction,
        generic_increase: 0,
        quantity,
        applies_to_self: true,
        condition,
        target_condition: None,
    };
    modifier
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CastCost { modifier })
}

pub(super) fn lower_self_price_rule(
    ctx: &LoweringContext<'_>,
    metric: &Value,
    reduction: &Value,
) -> LoweringResult<Option<CastPriceRule>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    let empty_metric = |kind: &str, maximum: Value, fact: Value, version: u16| {
        let mut raw = serde_json::json!({
            "kind": kind, "color": null, "maximum": maximum, "minimum": null,
            "turn_fact": fact, "queries": [], "require_all": false, "schema_version": version
        });
        if version == 2 {
            raw["counter_name"] = Value::Null;
        }
        raw
    };
    let generic = reduction.as_object().is_some_and(|map| {
        map.len() == 1 && map.get("GENERIC").and_then(Value::as_u64).is_some_and(|n| n > 0 && n <= u64::from(u16::MAX))
    });
    if generic && let Some(rule) = opponent_limits::lower(ctx, metric)? {
        return Ok(Some(rule));
    }
    if reduction == &serde_json::json!({"GENERIC":1})
        && *metric == empty_metric("opponent_colorless_land_count", Value::Null, Value::Null, 2)
    {
        return Ok(Some(CastPriceRule::OpponentColorlessLandCount));
    }
    if generic && *metric == empty_metric("life_difference", Value::Null, Value::Null, 2) {
        return Ok(Some(CastPriceRule::ControllerLifeBelowStart));
    }
    if generic && *metric == empty_metric("public_player_permanent_counter_total", Value::Null, Value::Null, 2) {
        return Ok(Some(CastPriceRule::BattlefieldAndPlayerCounters));
    }
    if generic {
        let stock_query = |scope: &str, card_type: &str| serde_json::json!({
            "schema_version":1, "scope":scope, "query":{
                "zones":["battlefield"], "types_all":[card_type], "types_any":[],
                "colors_all":[], "colors_any":[], "excluded_types":[], "keywords_all":[],
                "subtypes_all":[], "supertypes_all":[], "controller":null, "owner":null,
                "known_to_actor":null, "exclude_ref":null, "include_phased_out":false,
                "token":null, "tapped":null
            }
        });
        let mut advantage = empty_metric("opponent_count_difference", Value::Null, Value::Null, 2);
        advantage["minimum"] = serde_json::json!(4);
        advantage["queries"] = serde_json::json!([
            stock_query("any_opponent", "creature"), stock_query("controller_zone", "creature")
        ]);
        if *metric == advantage {
            return Ok(Some(CastPriceRule::OpponentBattlefieldCountAdvantage {
                card_type: CardType::Creature, minimum: 4,
            }));
        }
        let mut maximum = empty_metric("opponent_maximum_artifact_count", Value::Null, Value::Null, 6);
        maximum["counter_name"] = Value::Null;
        maximum["queries"] = serde_json::json!([stock_query("any_opponent", "artifact")]);
        if *metric == maximum {
            return Ok(Some(CastPriceRule::MaximumOpponentBattlefieldCount { card_type: CardType::Artifact }));
        }
    }
    if generic && *metric == empty_metric("opponent_hand_count", serde_json::json!(0), Value::Null, 2) {
        return Ok(Some(CastPriceRule::OpponentWithEmptyHand));
    }
    if *reduction == serde_json::json!({"U":1})
        && *metric == empty_metric("turn_fact", Value::Null, serde_json::json!("opponent_cast_two_spells"), 1)
    {
        return Ok(Some(CastPriceRule::OpponentCastTwoSpells));
    }
    if metric["kind"] == "object_count" {
        for (symbol, color) in [("W", ManaColor::White), ("U", ManaColor::Blue), ("B", ManaColor::Black), ("R", ManaColor::Red), ("G", ManaColor::Green)] {
            if reduction.as_object().is_some_and(|map| map.len() == 1 && map.get(symbol).and_then(Value::as_u64) == Some(1)) {
                return Ok(Some(CastPriceRule::ColoredPerObject { color }));
            }
        }
    }
    Ok(None)
}

pub(super) fn validate_mana_floor_modifier(
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<u16> {
    validate_complete_card_carrier(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "floor",
        ],
        SPELL_MANA_FLOOR_HANDLER_ID,
        FIXED_SPELL_COST_REDUCTION_EVENT,
        "Untapped spell mana floor",
    )?;
    let _ = ability;
    let floor = descriptor["floor"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Spell mana floor descriptor must be an object"))?;
    if !has_exact_keys(floor, &["schema_version", "minimum_mana"])
        || !is_version_one(&floor["schema_version"])
    {
        return Err(LoweringError::native(
            "The untapped spell minimum has a closed cost descriptor",
        ));
    }
    let min_mana = exact_u16(&floor["minimum_mana"], "minimum_mana")?;
    if min_mana != 3 {
        return Err(LoweringError::native(
            "The untapped spell minimum requires its versioned three-mana floor",
        ));
    }
    Ok(min_mana)
}

pub(super) fn parse_mana_value_filter(
    modifier_map: &Map<String, Value>,
) -> LoweringResult<Option<ManaValueFilter>> {
    let min_raw = modifier_map
        .get("minimum_mana_value")
        .filter(|v| !v.is_null());
    let max_raw = modifier_map
        .get("maximum_mana_value")
        .filter(|v| !v.is_null());
    match (min_raw, max_raw) {
        (None, None) => Ok(None),
        (Some(min_val), None) => Ok(Some(ManaValueFilter::AtLeast(exact_u32(
            min_val,
            "minimum_mana_value",
        )?))),
        (None, Some(max_val)) => Ok(Some(ManaValueFilter::AtMost(exact_u32(
            max_val,
            "maximum_mana_value",
        )?))),
        (Some(min_val), Some(max_val)) => {
            let min = exact_u32(min_val, "minimum_mana_value")?;
            let max = exact_u32(max_val, "maximum_mana_value")?;
            if min == max {
                Ok(Some(ManaValueFilter::Equal(min)))
            } else {
                Err(LoweringError::native(
                    "Cast cost modifier mana value range requires min == max or a single bound",
                ))
            }
        }
    }
}

pub(super) fn is_creature_only_stack_query(raw: &Value) -> bool {
    let Some(map) = raw.as_object() else {
        return false;
    };
    let types_all = map
        .get("types_all")
        .and_then(Value::as_array)
        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
    types_all.is_some() && other_query_fields_are_default(map, &["types_all"])
}

