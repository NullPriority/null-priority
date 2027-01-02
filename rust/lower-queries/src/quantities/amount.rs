//! Amount, scalar, paid-object slot, and modifier lowering.

use super::*;

pub(super) fn lower_public_amount(
    raw: &Value,
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    let version = exact_u32(&map["schema_version"], "public_amount.schema_version")?;
    let has_extra_arith = schema_version >= 6
        && (map.contains_key("offset")
            || map.contains_key("divide_round_down")
            || map.contains_key("divide_round_up"));
    let valid_keys = match version {
        1 => {
            has_exact_keys(map, &["coefficient", "kind", "quantity", "schema_version"])
                || (has_extra_arith
                    && map.keys().all(|k| {
                        matches!(
                            k.as_str(),
                            "coefficient"
                                | "kind"
                                | "quantity"
                                | "schema_version"
                                | "offset"
                                | "divide_round_down"
                                | "divide_round_up"
                        )
                    })
                    && map.contains_key("coefficient")
                    && map.contains_key("kind")
                    && map.contains_key("quantity")
                    && map.contains_key("schema_version"))
        }
        2 => {
            has_exact_keys(
                map,
                &[
                    "binding_id",
                    "coefficient",
                    "kind",
                    "quantity",
                    "schema_version",
                ],
            ) || (has_extra_arith
                && map.keys().all(|k| {
                    matches!(
                        k.as_str(),
                        "binding_id"
                            | "coefficient"
                            | "kind"
                            | "quantity"
                            | "schema_version"
                            | "offset"
                            | "divide_round_down"
                            | "divide_round_up"
                    )
                })
                && map.contains_key("binding_id")
                && map.contains_key("coefficient")
                && map.contains_key("kind")
                && map.contains_key("quantity")
                && map.contains_key("schema_version"))
        }
        _ => false,
    };
    if !valid_keys {
        return Err(LoweringError::native(
            "public amount requires its exact coefficient and binding",
        ));
    }
    let outer_arith = if schema_version >= 6 {
        parse_amount_arithmetic(map, "coefficient", schema_version)?
    } else if !is_exact_one(&map["coefficient"]) {
        return Err(LoweringError::native(
            "public amount requires its exact coefficient and binding",
        ));
    } else {
        None
    };
    if version == 2 && amount_binding_id(raw)?.is_none() {
        return Err(LoweringError::native(
            "public amount requires its exact coefficient and binding",
        ));
    }
    let quantity_map = map["quantity"].as_object();
    let (quantity, inner_arith) = if let Some(qmap) = quantity_map
        && matches!(
            qmap.get("reduction").and_then(Value::as_str),
            Some("devotion" | "colored_mana_symbols")
        ) {
        lower_devotion_inner(qmap, schema_version, true)?
    } else if let Some(qmap) = quantity_map
        && schema_version >= 6
        && (qmap.contains_key("multiplier")
            || qmap.contains_key("offset")
            || qmap.contains_key("divide_round_down")
            || qmap.contains_key("divide_round_up"))
    {
        let arith = parse_amount_arithmetic(qmap, "multiplier", schema_version)?;
        let mut stripped = qmap.clone();
        for key in [
            "multiplier",
            "offset",
            "divide_round_down",
            "divide_round_up",
        ] {
            stripped.remove(key);
        }
        let qty = lower_public_query(&Value::Object(stripped), schema_version)?;
        (qty, arith)
    } else {
        (lower_public_query(&map["quantity"], schema_version)?, None)
    };
    let attached = quantity.domain == QueryDomain::AttachedToSource;
    if attached && (version != 1 || quantity.predicate.power.is_some()) {
        return Err(LoweringError::native(
            "source attachment fallback requires a stable exact count",
        ));
    }
    let base = AmountExpr::PublicQuery {
        quantity,
        read: if attached {
            ObjectRead::CurrentOrDeparture
        } else {
            ObjectRead::Current
        },
    };
    let with_inner = wrap_amount_arithmetic(base, inner_arith)?;
    wrap_amount_arithmetic(with_inner, outer_arith)
}

pub(super) fn missing_w8_scalar_amount_error(
    spec: &crate::quantities::scalar::W8ScalarAmountSpec,
) -> LoweringError {
    use crate::quantities::scalar::W8ScalarAmountOrigin;
    let missing = match spec.origin {
        W8ScalarAmountOrigin::CommittedEventAmount => "BoundAmountRef::CommittedEventAmount",
        W8ScalarAmountOrigin::TargetCharacteristic { .. } => {
            "BoundAmountRef::TargetCharacteristic (with PaidObjectCharacteristic)"
        }
        W8ScalarAmountOrigin::EventObjectCharacteristic { .. } => {
            "BoundAmountRef::EventObjectCharacteristic (with PaidObjectCharacteristic and ObjectRead::CurrentOrDeparture)"
        }
        W8ScalarAmountOrigin::CastManaColorCount => "BoundAmountRef::CastManaColorCount",
        W8ScalarAmountOrigin::TargetPlayerHandCount => "BoundAmountRef::TargetPlayerHandCount",
        W8ScalarAmountOrigin::ControllerCommanderCastCount => {
            "QueryDomain::ControllerCommanderCastCount"
        }
        W8ScalarAmountOrigin::TargetCreaturePower => {
            "BoundAmountRef::TargetCreaturePower (or target-slot binding for BoundAmountRef::PriorZoneTargetStat)"
        }
        W8ScalarAmountOrigin::ControllerSpeed => "QueryDomain::ControllerSpeed",
        W8ScalarAmountOrigin::TargetGraveyardManaValue => {
            "BoundAmountRef::TargetGraveyardManaValue"
        }
        W8ScalarAmountOrigin::SourceCounterKindCount => "QueryDomain::SourceCounterKindCount",
        W8ScalarAmountOrigin::SourceTotalCounterCount => "QueryDomain::SourceTotalCounters",
        W8ScalarAmountOrigin::TargetOpponentHandExcess => {
            "BoundAmountRef::TargetOpponentHandExcess"
        }
    };
    LoweringError::native(format!(
        "scalar amount origin `{}` (v{}) validated for schema-v6 but lacks runtime variant `{missing}`",
        spec.origin.origin_name(),
        spec.origin.origin_schema_version(),
    ))
}

/// Originating cost provider for a paid-object quantity binding.
///
/// Spell additional-cost sacrifices and activation-cost sacrifices are kept
/// distinct so neither consumer can bind the other's slot.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PaidObjectProvider {
    SpellAdditionalSacrifice,
    ActivationSacrifice,
}

/// Verified unique paid-object sacrifice slot tagged with its cost provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PaidObjectSlot {
    SpellAdditionalSacrifice(CostSlotId),
    ActivationSacrifice(CostSlotId),
}

impl PaidObjectSlot {
    pub const fn slot(self) -> CostSlotId {
        match self {
            Self::SpellAdditionalSacrifice(slot) | Self::ActivationSacrifice(slot) => slot,
        }
    }

    pub const fn provider(self) -> PaidObjectProvider {
        match self {
            Self::SpellAdditionalSacrifice(_) => PaidObjectProvider::SpellAdditionalSacrifice,
            Self::ActivationSacrifice(_) => PaidObjectProvider::ActivationSacrifice,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum PaidSlotBinding {
    Verified(PaidObjectSlot),
    // Temporary compatibility wrapper for unmigrated callers of
    // `lower_amount_with_bindings`; still rejects `CostSlotId::SOURCE`.
    Legacy(CostSlotId),
}

pub(super) fn is_battlefield_zone_predicate(pred: &Map<String, Value>) -> bool {
    pred.get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some("battlefield"))
}

pub(super) fn checked_paid_slot_index(idx: usize) -> LoweringResult<CostSlotId> {
    let slot_index = u16::try_from(idx)
        .map_err(|_| LoweringError::native("paid-object slot index overflows u16"))?;
    let slot = CostSlotId(slot_index);
    if slot == CostSlotId::SOURCE {
        return Err(LoweringError::native(
            "paid-object amount cannot bind CostSlotId::SOURCE",
        ));
    }
    Ok(slot)
}

/// Resolve the unique zero-based sacrifice-cost slot from `ability.cost_schema`
/// for the requested provider, rejecting absent, ambiguous, multi-object,
/// non-battlefield, or cross-provider schemas.
pub fn resolve_paid_sacrifice_slot(
    cost_schema: Option<&Value>,
    provider: PaidObjectProvider,
) -> LoweringResult<PaidObjectSlot> {
    let schema = cost_schema.and_then(Value::as_object).ok_or_else(|| {
        LoweringError::native(match provider {
            PaidObjectProvider::SpellAdditionalSacrifice => {
                "paid-object stat must bind a verified additional-cost slot"
            }
            PaidObjectProvider::ActivationSacrifice => {
                "paid-object stat must bind a verified activation-cost slot"
            }
        })
    })?;
    match provider {
        PaidObjectProvider::SpellAdditionalSacrifice => {
            if schema.contains_key("choices") {
                return Err(LoweringError::native(
                    "paid-object spell sacrifice amount cannot bind an activation-cost schema",
                ));
            }
            let has_additional = schema.contains_key("additional_costs");
            let has_objects = schema.contains_key("objects");
            if has_additional && has_objects {
                return Err(LoweringError::native(
                    "paid-object spell sacrifice cost schema is ambiguous",
                ));
            }
            let mut matched_slot = None;
            if has_additional {
                let rows = schema["additional_costs"].as_array().ok_or_else(|| {
                    LoweringError::native(
                        "paid-object spell additional_costs must be an array",
                    )
                })?;
                for (idx, raw) in rows.iter().enumerate() {
                    let entry = raw.as_object().ok_or_else(|| {
                        LoweringError::native(
                            "paid-object spell additional cost entry must be an object",
                        )
                    })?;
                    let kind = entry.get("kind").and_then(Value::as_str);
                    let is_sacrifice = kind == Some("sacrifice")
                        || (kind == Some("zone_change")
                            && entry.get("operation").and_then(Value::as_str)
                                == Some("sacrifice_one"));
                    if !is_sacrifice {
                        continue;
                    }
                    let count = entry.get("count").ok_or_else(|| {
                        LoweringError::native(
                            "paid-object spell sacrifice requires exact count 1",
                        )
                    })?;
                    if exact_u32(count, "additional_costs.count")? != 1 {
                        return Err(LoweringError::native(
                            "paid-object spell sacrifice must sacrifice exactly one object",
                        ));
                    }
                    if !entry
                        .get("predicate")
                        .and_then(Value::as_object)
                        .is_some_and(is_battlefield_zone_predicate)
                    {
                        return Err(LoweringError::native(
                            "paid-object spell sacrifice must target the battlefield",
                        ));
                    }
                    if matched_slot.replace(idx).is_some() {
                        return Err(LoweringError::native(
                            "paid-object spell sacrifice slot is ambiguous",
                        ));
                    }
                }
            } else if has_objects {
                let rows = schema["objects"].as_array().ok_or_else(|| {
                    LoweringError::native("paid-object spell objects must be an array")
                })?;
                for (idx, raw) in rows.iter().enumerate() {
                    let entry = raw.as_object().ok_or_else(|| {
                        LoweringError::native(
                            "paid-object spell object cost entry must be an object",
                        )
                    })?;
                    if entry.get("kind").and_then(Value::as_str) != Some("sacrifice") {
                        continue;
                    }
                    if let Some(count) = entry.get("count") {
                        if exact_u32(count, "objects.count")? != 1 {
                            return Err(LoweringError::native(
                                "paid-object spell sacrifice must sacrifice exactly one object",
                            ));
                        }
                    }
                    if matched_slot.replace(idx).is_some() {
                        return Err(LoweringError::native(
                            "paid-object spell sacrifice slot is ambiguous",
                        ));
                    }
                }
            }
            let idx = matched_slot.ok_or_else(|| {
                LoweringError::native("paid-object stat must bind a verified additional-cost slot")
            })?;
            Ok(PaidObjectSlot::SpellAdditionalSacrifice(
                checked_paid_slot_index(idx)?,
            ))
        }
        PaidObjectProvider::ActivationSacrifice => {
            if schema.contains_key("objects") || schema.contains_key("additional_costs") {
                return Err(LoweringError::native(
                    "paid-object activation stat cannot bind a spell additional-cost schema",
                ));
            }
            let choices = schema
                .get("choices")
                .and_then(Value::as_array)
                .ok_or_else(|| {
                    LoweringError::native(
                        "paid-object stat must bind a verified activation-cost slot",
                    )
                })?;
            let mut matched_slot = None;
            for (idx, raw) in choices.iter().enumerate() {
                let entry = raw.as_object().ok_or_else(|| {
                    LoweringError::native("activation cost choice must be an object")
                })?;
                let is_sacrifice = matches!(
                    entry.get("k").and_then(Value::as_str),
                    Some("sacrifice" | "sacrifice_one")
                );
                if !is_sacrifice {
                    continue;
                }
                let count = entry.get("n").ok_or_else(|| {
                    LoweringError::native(
                        "paid-object activation sacrifice requires exact count `n`",
                    )
                })?;
                if exact_u32(count, "choices.n")? != 1 {
                    return Err(LoweringError::native(
                        "paid-object activation sacrifice must sacrifice exactly one object",
                    ));
                }
                if entry.get("z").and_then(Value::as_str) != Some("battlefield") {
                    return Err(LoweringError::native(
                        "paid-object activation sacrifice must target the battlefield",
                    ));
                }
                if matched_slot.replace(idx).is_some() {
                    return Err(LoweringError::native(
                        "paid-object activation sacrifice slot is ambiguous",
                    ));
                }
            }
            let idx = matched_slot.ok_or_else(|| {
                LoweringError::native("paid-object stat must bind a verified activation-cost slot")
            })?;
            Ok(PaidObjectSlot::ActivationSacrifice(
                checked_paid_slot_index(idx)?,
            ))
        }
    }
}

pub(super) fn require_paid_slot(
    binding: Option<PaidSlotBinding>,
    expected: PaidObjectProvider,
    missing_msg: &'static str,
) -> LoweringResult<CostSlotId> {
    let slot = match binding {
        None => return Err(LoweringError::native(missing_msg)),
        Some(PaidSlotBinding::Verified(verified)) => {
            if verified.provider() != expected {
                return Err(LoweringError::native(match expected {
                    PaidObjectProvider::SpellAdditionalSacrifice => {
                        "paid-object spell sacrifice amount cannot bind an activation-cost slot"
                    }
                    PaidObjectProvider::ActivationSacrifice => {
                        "paid-object activation stat cannot bind a spell additional-cost slot"
                    }
                }));
            }
            verified.slot()
        }
        Some(PaidSlotBinding::Legacy(slot)) => slot,
    };
    if slot == CostSlotId::SOURCE {
        return Err(LoweringError::native(
            "paid-object amount cannot bind CostSlotId::SOURCE",
        ));
    }
    Ok(slot)
}

/// Match exact history schemas. In particular a filtered permanent death
/// is not equivalent to a creature death under the caster's control.
pub(super) fn lower_counted_history(raw: &Value, coefficient: i32) -> LoweringResult<TurnMetric> {
    use serde_json::json;
    let invalid = || LoweringError::native("unsupported turn-history count filters");
    let map = raw.as_object().ok_or_else(invalid)?;
    let base = &["schema_version", "event", "relation", "reduction", "types_all", "types_any", "excluded_types"];
    let mut extra = &[][..];
    let metric = match (
        map.get("schema_version").and_then(Value::as_u64),
        map.get("event").and_then(Value::as_str),
        map.get("relation").and_then(Value::as_str),
        map.get("reduction").and_then(Value::as_str),
        coefficient,
    ) {
        (Some(1), Some("creature_died"), Some("controller"), Some("count"), 1)
            if raw["types_all"] == json!([]) => TurnMetric::CreaturesDied { scope: ZoneScope::Controller },
        (Some(14), Some("permanent_entered"), Some("controller"), Some("count"), 1)
            if raw["types_all"] == json!([]) => {
                extra = &["creature_subtype"];
                let subtype = raw["creature_subtype"].as_str().ok_or_else(invalid)?;
                if !np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(subtype) {
                    return Err(invalid());
                }
                TurnMetric::ControlledSubtypeEntries { subtype: subtype.into() }
            }
        (Some(9), Some("permanent_entered"), Some("controller"), Some("count"), 1)
            if raw["types_all"] == json!(["creature"]) && raw["token"] == json!(false) => {
                extra = &["token"];
                TurnMetric::ControlledNontokenCreaturesEntered
            }
        (Some(3), Some("permanent_died"), Some("any_player"), Some("count"), 1 | 2)
            if raw["types_all"] == json!([]) && raw["token"].is_null() => {
                extra = &["token", "creature_subtype"];
                let subtype = raw["creature_subtype"].as_str().ok_or_else(invalid)?;
                if !np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(subtype) {
                    return Err(invalid());
                }
                TurnMetric::PermanentsOfSubtypeDied { subtype: subtype.into() }
            }
        (Some(3), Some("permanent_died"), Some("any_player"), Some("count"), 1)
        | (Some(11), Some("permanent_died"), Some("graveyard_owner"), Some("count"), 1)
            if raw["types_all"] == json!(["creature"]) && raw["token"] == json!(false)
                && raw["creature_subtype"].is_null() => {
                extra = &["token", "creature_subtype"];
                if raw["relation"] == "graveyard_owner" {
                    TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
                } else {
                    TurnMetric::NontokenCreaturesDied
                }
            }
        (Some(10), Some("card_drawn"), Some("opponents"), Some("count_players_at_least_two"), 1)
            if raw["types_all"] == json!([]) => TurnMetric::OpponentsWhoDrewAtLeastTwo,
        (Some(10), Some("permanent_entered"), Some("opponents"), Some("count_players_at_least_two"), 1)
            if raw["types_all"] == json!(["land"]) => TurnMetric::OpponentsWhoHadTwoLandsEnter,
        _ => return Err(invalid()),
    };
    if !has_exact_keys_plus(map, base, extra)
        || raw["excluded_types"] != json!([]) || raw["types_any"] != json!([])
    {
        return Err(invalid());
    }
    Ok(metric)
}

pub(super) fn lower_scalar_amount(
    raw: &Value,
    map: &Map<String, Value>,
    paid_slot: Option<PaidSlotBinding>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    let origin = map.get("origin").and_then(Value::as_str);
    let valid_keys = match origin {
        Some("public_turn_history_count") => {
            has_exact_keys_plus(map, SCALAR_KEYS, &["history_count"])
        }
        Some("public_characteristic_aggregate") => {
            has_exact_keys_plus(map, SCALAR_KEYS, &["aggregate"])
        }
        Some("source_characteristic")
            if map
                .get("schema_version")
                .and_then(|v| exact_u32(v, "scalar_amount.schema_version").ok())
                == Some(2) =>
        {
            has_exact_keys_plus(map, SCALAR_KEYS, &["counter_name"])
        }
        _ => has_exact_keys(map, SCALAR_KEYS),
    };
    let is_turn_history = origin == Some("public_turn_history")
        && map
            .get("schema_version")
            .and_then(|v| exact_u32(v, "scalar_amount.schema_version").ok())
            == Some(1);
    if !valid_keys || (!is_turn_history && !map["history_fact"].is_null()) {
        return Err(LoweringError::native(
            "unsupported scalar amount fields or multiplier",
        ));
    }
    let arithmetic = if schema_version >= 6 {
        parse_amount_arithmetic(map, "coefficient", schema_version)?
    } else if !is_exact_one(&map["coefficient"]) {
        return Err(LoweringError::native(
            "unsupported scalar amount fields or multiplier",
        ));
    } else {
        None
    };
    let version = exact_u32(&map["schema_version"], "scalar_amount.schema_version")?;
    let binding = amount_binding_id(raw)?;
    let base = match (origin, version) {
        (Some("source_characteristic"), 1) => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            AmountExpr::SourceStat {
                characteristic,
                read: ObjectRead::CurrentOrDeparture,
            }
        }
        (Some("committed_event_amount"), 1)
            if schema_version >= 6 && map["characteristic"].is_null() =>
        {
            AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
        }
        (Some("source_characteristic"), 2)
            if schema_version >= 6 && map["characteristic"].is_null() =>
        {
            let counter_name = exact_str(&map["counter_name"], "scalar_amount.counter_name")?;
            let counter = lower_counter_kind(counter_name, schema_version)?;
            let quantity = QueryQuantity {
                domain: QueryDomain::SourceCounter { counter },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }
        }
        (Some("paid_sacrifice_creature_stat"), 9) if binding.is_none() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            let slot = require_paid_slot(
                paid_slot,
                PaidObjectProvider::SpellAdditionalSacrifice,
                "paid-object stat must bind a verified additional-cost slot",
            )?;
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot,
                characteristic: PaidObjectCharacteristic::from(characteristic),
            })
        }
        (Some("paid_activation_creature_stat"), 13) if schema_version >= 6 && binding.is_none() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            let slot = require_paid_slot(
                paid_slot,
                PaidObjectProvider::ActivationSacrifice,
                "paid-object stat must bind a verified activation-cost slot",
            )?;
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot,
                characteristic: PaidObjectCharacteristic::from(characteristic),
            })
        }
        (Some("paid_sacrifice_mana_value"), 12)
            if schema_version >= 6
                && binding.is_none()
                && map["characteristic"].as_str() == Some("mana_value") =>
        {
            let slot = require_paid_slot(
                paid_slot,
                PaidObjectProvider::SpellAdditionalSacrifice,
                "paid-object mana value must bind a verified additional-cost slot",
            )?;
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot,
                characteristic: PaidObjectCharacteristic::ManaValue,
            })
        }
        (Some("committed_cast_spell_mana_value"), 8)
            if map["characteristic"].as_str() == Some("mana_value")
                && (binding.is_some() || schema_version >= 6) =>
        {
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
        }
        (Some("committed_cast_spell_x_value"), 1)
            if map["characteristic"].is_null()
                && map.get("history_fact").is_none_or(Value::is_null)
                && (binding.is_some() || schema_version >= 6) =>
        {
            AmountExpr::Captured(BoundAmountRef::CommittedCastXValue)
        }
        (Some("paid_revealed_creature_characteristic"), 17)
            if schema_version >= 6 && binding.is_none() =>
        {
            let characteristic = match map["characteristic"].as_str() {
                Some("power") => PaidObjectCharacteristic::Power,
                Some("mana_value") => PaidObjectCharacteristic::ManaValue,
                _ => return Err(LoweringError::native("reveal retains creature power or mana value")),
            };
            AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { slot: CostSlotId(0), characteristic })
        }
        (Some("public_characteristic_aggregate"), 3)
            if map["characteristic"].is_null() && (binding.is_some() || schema_version >= 6) =>
        {
            let reduction_name = map["aggregate"]
                .as_object()
                .and_then(|agg| agg.get("reduction"))
                .and_then(Value::as_str)
                .unwrap_or("maximum");
            let selected = if schema_version >= 6 {
                reduction_name
            } else {
                "maximum"
            };
            let quantity = lower_stat_reduction(&map["aggregate"], selected, schema_version)?;
            AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }
        }
        (Some("public_turn_history_count"), 10)
            if schema_version >= 6 && map["characteristic"].is_null() =>
        {
            let metric = lower_counted_history(
                &map["history_count"], exact_i32(&map["coefficient"], "history coefficient")?,
            )?;
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        }
        (Some("public_turn_history"), 1)
            if schema_version >= 6 && map["characteristic"].is_null() =>
        {
            let fact = exact_str(&map["history_fact"], "scalar_amount.history_fact")?;
            // The scalar authority encodes the player set. Death counts include
            // tokens and all players. Discards refer only to the controller.
            let metric = match fact {
                "cards_discarded" | "creatures_died" | "damage_received"
                    if binding.is_some() || !is_exact_one(&map["coefficient"]) =>
                {
                    return Err(LoweringError::native("invalid counted history scalar binding"));
                }
                "cards_discarded" => TurnMetric::CardsDiscarded { scope: ZoneScope::Controller },
                "damage_received" => TurnMetric::ControllerDamageReceived,
                "creatures_died" => TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers },
                _ => parse_turn_metric(fact, ZoneScope::Controller)?,
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }
        }
        _ if schema_version >= 6 && crate::quantities::scalar::is_w8_scalar_amount(map) => {
            let spec = crate::quantities::scalar::lower_w8_scalar_amount(raw, map, schema_version)?;
            match spec.origin {
                crate::quantities::scalar::W8ScalarAmountOrigin::TargetCharacteristic {
                    characteristic,
                } => AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic,
                }),
                crate::quantities::scalar::W8ScalarAmountOrigin::EventObjectCharacteristic {
                    characteristic,
                    read,
                } => AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic,
                    read,
                }),
                scalar::W8ScalarAmountOrigin::TargetGraveyardManaValue => {
                    AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue)
                }
                scalar::W8ScalarAmountOrigin::TargetCreaturePower => {
                    AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                        slot: 0,
                        characteristic: PaidObjectCharacteristic::Power,
                    })
                }
                scalar::W8ScalarAmountOrigin::ControllerCommanderCastCount => {
                    let quantity = QueryQuantity {
                        domain: QueryDomain::ControllerCommanderCastCount,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity.validate()
                        .map_err(|error| LoweringError::native(error.to_string()))?;
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                }
                crate::quantities::scalar::W8ScalarAmountOrigin::TargetPlayerHandCount => {
                    AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot: 0 })
                }
                crate::quantities::scalar::W8ScalarAmountOrigin::SourceTotalCounterCount => {
                    let quantity = QueryQuantity {
                        domain: QueryDomain::SourceTotalCounters,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity
                        .validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::Current,
                    }
                }
                crate::quantities::scalar::W8ScalarAmountOrigin::CastManaColorCount => {
                    AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
                }
                crate::quantities::scalar::W8ScalarAmountOrigin::ControllerSpeed => {
                    let quantity = QueryQuantity {
                        domain: QueryDomain::ControllerSpeed,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity
                        .validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::Current,
                    }
                }
                _ => return Err(missing_w8_scalar_amount_error(&spec)),
            }
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported scalar amount origin or authority",
            ));
        }
    };
    wrap_amount_arithmetic(base, arithmetic)
}

pub(super) fn lower_paid_addon_amount(
    map: &Map<String, Value>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    if schema_version < 6
        || !has_exact_keys_plus(map, SCALAR_KEYS, &["multikicker"])
        || exact_u32(&map["schema_version"], "multikicker.schema_version").ok() != Some(5)
        || !is_exact_one(&map["coefficient"])
        || !map["characteristic"].is_null()
        || !map["binding_id"].is_null()
        || !map["history_fact"].is_null()
    {
        return Err(LoweringError::native(
            "multi-paid amount requires its exact authorized cast add-on",
        ));
    }
    let (slot, declared) = paid_addon.ok_or_else(|| {
        LoweringError::native("multi-paid amount requires its exact authorized cast add-on")
    })?;
    let declared_map = declared.as_object().ok_or_else(|| {
        LoweringError::native("multi-paid amount must bind its same authored casting term")
    })?;
    if slot == CostSlotId::SOURCE
        || !has_exact_keys(
            declared_map,
            &["instance_id", "requirements", "schema_version"],
        )
        || &map["multikicker"] != declared
    {
        return Err(LoweringError::native(
            "multi-paid amount must bind its same authored casting term",
        ));
    }
    Ok(AmountExpr::Captured(BoundAmountRef::PaidAddonCount {
        slot,
    }))
}

pub(super) fn lower_adjusted_amount(
    map: &Map<String, Value>,
    paid_slot: Option<PaidSlotBinding>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    if schema_version < 6 || !map.contains_key("schema_version") || !map.contains_key("expr") {
        return Err(LoweringError::native(
            "adjusted_effect_amount requires schema version 6+ and expr",
        ));
    }
    if !is_version_one(&map["schema_version"]) {
        return Err(LoweringError::native(
            "adjusted_effect_amount requires schema_version 1",
        ));
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "schema_version"
                | "kind"
                | "expr"
                | "multiplier"
                | "offset"
                | "divide_round_down"
                | "divide_round_up"
        ) {
            return Err(LoweringError::native(format!(
                "unsupported adjusted_effect_amount field `{key}`"
            )));
        }
    }
    let inner = lower_amount_with_slot_binding(&map["expr"], paid_slot, paid_addon, schema_version)?;
    let arithmetic =
        parse_amount_arithmetic(map, "multiplier", schema_version)?.ok_or_else(|| {
            LoweringError::native("adjusted_effect_amount cannot use identity arithmetic")
        })?;
    wrap_amount_arithmetic(inner, Some(arithmetic))
}

/// Literal names have already passed the public-query validator. This
/// batch form only adds two to an unscaled controller graveyard count.
pub fn is_named_graveyard_batch(amount: &AmountExpr) -> bool {
    let AmountExpr::Adjusted { expr, arithmetic } = amount else { return false };
    let AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } = expr.as_ref() else {
        return false;
    };
    let Some(name) = quantity.predicate.literal_name.as_ref() else { return false };
    arithmetic.multiplier == 1
        && arithmetic.offset == 2
        && arithmetic.divisor.is_none()
        && arithmetic.rounding.is_none()
        && matches!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller })
        && quantity.reduction == QueryReduction::Count
        && quantity.predicate == ObjectPredicate {
            zones: vec![Zone::Graveyard],
            literal_name: Some(name.clone()),
            token: Some(false),
            ..ObjectPredicate::default()
        }
}

/// Lower one exact amount operand with a provider-typed paid-object sacrifice slot.
pub fn lower_amount_with_paid_object(
    raw: &Value,
    paid_object: Option<PaidObjectSlot>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    lower_amount_with_slot_binding(
        raw,
        paid_object.map(PaidSlotBinding::Verified),
        paid_addon,
        schema_version,
    )
}

pub fn lower_amount_with_bindings(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    lower_amount_with_slot_binding(
        raw,
        paid_slot.map(PaidSlotBinding::Legacy),
        paid_addon,
        schema_version,
    )
}

pub(super) fn lower_amount_with_slot_binding(
    raw: &Value,
    paid_slot: Option<PaidSlotBinding>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    if raw.is_number() {
        let fixed = exact_i32(raw, "amount")?;
        return Ok(AmountExpr::Fixed(fixed));
    }
    if schema_version >= 6 && raw.as_str() == Some("$x") {
        return Ok(AmountExpr::Captured(BoundAmountRef::AnnouncedX));
    }
    if schema_version >= 6 && raw.as_str() == Some("$neg_x") {
        return wrap_amount_arithmetic(
            AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            Some(AmountArithmetic {
                multiplier: -1,
                offset: 0,
                divisor: None,
                rounding: None,
            }),
        );
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("amount requires a fixed integer or a typed V2 operand")
    })?;
    if map.get("kind").is_none() && map.contains_key("opponents_with_more_lands_version") {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "opponents_with_more_lands_version requires schema version 6+",
            ));
        }
        if !has_exact_keys(map, &["opponents_with_more_lands_version"]) {
            return Err(LoweringError::native(
                "opponents_with_more_lands_version has unknown fields",
            ));
        }
        if !is_version_one(&map["opponents_with_more_lands_version"]) {
            return Err(LoweringError::native(
                "opponents_with_more_lands_version must be 1",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::OpponentsWithMoreLands,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(AmountExpr::PublicQuery {
            quantity,
            read: ObjectRead::Current,
        });
    }
    match map.get("kind").and_then(Value::as_str) {
        Some("public_query_effect_amount") => lower_public_amount(raw, map, schema_version),
        Some("adjusted_effect_amount") => {
            lower_adjusted_amount(map, paid_slot, paid_addon, schema_version)
        }
        Some("scalar_effect_amount") => {
            if map.get("origin").and_then(Value::as_str) == Some("multikicker_count") {
                lower_paid_addon_amount(map, paid_addon, schema_version)
            } else {
                lower_scalar_amount(raw, map, paid_slot, schema_version)
            }
        }
        Some("opponents_attacked_this_turn")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "schema_version"])
                && is_version_one(&map["schema_version"]) =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("nonhand_spells_cast_this_turn")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "schema_version"])
                && is_version_one(&map["schema_version"]) =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::NonhandSpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("controller_experience_counter_count")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "schema_version"])
                && is_version_one(&map["schema_version"]) =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::ControllerExperienceCounters,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("current_controller_life_effect_amount") => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "current_controller_life_effect_amount requires schema version 6+",
                ));
            }
            if !has_exact_keys(map, &["binding_id", "coefficient", "kind", "schema_version"])
                && !has_exact_keys(map, &["coefficient", "kind", "schema_version"])
            {
                return Err(LoweringError::native(
                    "current_controller_life_effect_amount has missing or unknown fields",
                ));
            }
            if !is_version_one(&map["schema_version"]) {
                return Err(LoweringError::native(
                    "current_controller_life_effect_amount requires schema_version 1",
                ));
            }
            let _ = amount_binding_id(raw)?;
            if exact_i32(&map["coefficient"], "current_controller_life_effect_amount.coefficient")?
                <= 0
            {
                return Err(LoweringError::native(
                    "current_controller_life_effect_amount coefficient must be positive",
                ));
            }
            let arithmetic = parse_amount_arithmetic(map, "coefficient", schema_version)?;
            let quantity = QueryQuantity {
                domain: QueryDomain::ControllerLifeTotal,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            wrap_amount_arithmetic(
                AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                },
                arithmetic,
            )
        }
        Some("turn_discarding_player_count") => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "turn_discarding_player_count requires schema version 6+",
                ));
            }
            if !has_exact_keys(map, &["kind", "schema_version"]) {
                return Err(LoweringError::native(
                    "turn_discarding_player_count has missing or unknown fields",
                ));
            }
            if !is_version_one(&map["schema_version"]) {
                return Err(LoweringError::native(
                    "turn_discarding_player_count requires schema_version 1",
                ));
            }
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PlayersWhoDiscarded),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("current_turn_spell_count_life")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "recipient", "schema_version"])
                && is_version_one(&map["schema_version"])
                && exact_str(&map["recipient"], "current_turn_spell_count_life.recipient").ok()
                    == Some("controller") =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("all_player_turn_life_loss_amount")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "schema_version"])
                && is_version_one(&map["schema_version"]) =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        Some("controller_instant_sorcery_cast_count_plus_one")
            if schema_version >= 6
                && has_exact_keys(map, &["kind", "schema_version"])
                && is_version_one(&map["schema_version"]) =>
        {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            let base = AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            };
            wrap_amount_arithmetic(
                base,
                Some(AmountArithmetic {
                    multiplier: 1,
                    offset: 1,
                    divisor: None,
                    rounding: None,
                }),
            )
        }
        Some("cast_x_effect_amount")
            if has_exact_keys(map, &["coefficient", "kind", "schema_version"])
                && ((is_version_one(&map["schema_version"])
                    && (is_exact_one(&map["coefficient"]) || schema_version >= 6))
                    || (schema_version >= 6
                        && exact_u32(&map["schema_version"], "cast_x.schema_version").ok()
                            == Some(2))) =>
        {
            let arithmetic = parse_amount_arithmetic(map, "coefficient", schema_version)?;
            wrap_amount_arithmetic(AmountExpr::Captured(BoundAmountRef::AnnouncedX), arithmetic)
        }
        Some("cast_x_effect_amount")
            if schema_version >= 6 && has_exact_keys(map, &["coefficient","kind","schema_version","bonus"])
                && map["schema_version"].as_u64() == Some(3)
                && is_exact_one(&map["coefficient"]) && map["bonus"].as_i64() == Some(2) =>
        {
            wrap_amount_arithmetic(
                AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                Some(AmountArithmetic { offset: 2, ..Default::default() }),
            )
        }
        Some("cast_x_effect_amount")
            if schema_version >= 6
                && has_exact_keys(map, &["coefficient", "kind", "schema_version"])
                && exact_u32(&map["schema_version"], "cast_x.schema_version").ok() == Some(5)
                && is_exact_one(&map["coefficient"]) =>
        {
            // Schema v5 denotes half of announced X rounded down (e.g. Hydroid Krasis).
            wrap_amount_arithmetic(
                AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                Some(AmountArithmetic {
                    multiplier: 1,
                    offset: 0,
                    divisor: Some(2),
                    rounding: Some(RoundingMode::Down),
                }),
            )
        }
        Some("target_player_public_query_amount") => {
            if schema_version < 6
                || !has_exact_keys(map, &["kind", "schema_version", "amount", "target_index"])
                || map["schema_version"].as_u64() != Some(1)
                || map["target_index"].as_u64() != Some(0)
            {
                return Err(LoweringError::native("unsupported target player query version or binding"));
            }
            let (predicate, coefficient) = lower_player_battlefield_count(&map["amount"], schema_version)?;
            let base = AmountExpr::TargetPlayerBattlefieldCount { slot: 0, predicate };
            base.validate().map_err(|error| LoweringError::native(error.to_string()))?;
            if coefficient == 1 {
                return Ok(base);
            }
            wrap_amount_arithmetic(base, Some(AmountArithmetic {
                multiplier: coefficient, ..AmountArithmetic::default()
            }))
        }
        Some("source_entry_x_amount") => {
            if schema_version < 6
                || !has_exact_keys(map, &["kind", "schema_version", "coefficient"])
            {
                return Err(LoweringError::native("invalid source_entry_x_amount descriptor"));
            }
            let base = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
            let version = exact_u32(&map["schema_version"], "source_entry_x.schema_version")?;
            let coefficient = exact_i32(&map["coefficient"], "source_entry_x.coefficient")?;
            let arithmetic = match (version, coefficient) {
                (1, 1) => return Ok(base),
                (1, -1) => AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() },
                (2, 1) => AmountArithmetic {
                    divisor: Some(2),
                    rounding: Some(RoundingMode::Up),
                    ..AmountArithmetic::default()
                },
                _ => return Err(LoweringError::native("invalid source_entry_x_amount arithmetic")),
            };
            wrap_amount_arithmetic(base, Some(arithmetic))
        }
        Some("half_quantity") => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "half_quantity requires schema version 6+",
                ));
            }
            if !has_exact_keys(map, &["divisor", "kind", "rounding", "schema_version"]) {
                return Err(LoweringError::native(
                    "half_quantity has missing or unknown fields",
                ));
            }
            if !is_version_one(&map["schema_version"]) {
                return Err(LoweringError::native(
                    "half_quantity requires schema_version 1",
                ));
            }
            let divisor = exact_u32(&map["divisor"], "half_quantity.divisor")?;
            if divisor != 2 {
                return Err(LoweringError::native("half_quantity requires divisor 2"));
            }
            let rounding = match map["rounding"].as_str() {
                Some("up") => RoundingMode::Up,
                Some("down") => RoundingMode::Down,
                _ => {
                    return Err(LoweringError::native(
                        "half_quantity requires explicit rounding (`up` or `down`)",
                    ));
                }
            };
            let expr = AmountExpr::FractionOfSubject { divisor, rounding };
            expr.validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(expr)
        }
        Some("per_player_public_query_life_loss_amount") => {
            lower_per_opponent_life_loss(map, schema_version)
        }
        _ => Err(LoweringError::native(
            "unrepresented effect amount descriptor",
        )),
    }
}

pub(super) fn lower_player_battlefield_count(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<(ObjectPredicate, i32)> {
    let invalid = || LoweringError::native("player query requires a positive count of battlefield objects they control");
    let map = raw.as_object().ok_or_else(invalid)?;
    if !has_exact_keys(map, &["kind", "schema_version", "coefficient", "quantity"])
        || map["kind"].as_str() != Some("public_query_effect_amount")
        || map["schema_version"].as_u64() != Some(1)
    {
        return Err(invalid());
    }
    let coefficient = exact_i32(&map["coefficient"], "player count coefficient")?;
    let quantity = lower_public_query(&map["quantity"], schema_version)?;
    if coefficient <= 0 || !matches!(quantity.domain, QueryDomain::Battlefield)
        || quantity.reduction != QueryReduction::Count
    {
        return Err(invalid());
    }
    Ok((quantity.predicate, coefficient))
}

pub(super) fn lower_per_opponent_life_loss(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    use np_card_program::artifacts::quantity::OpponentLifeLoss;
    let invalid = || LoweringError::native("unsupported per-opponent life query or player scope");
    if schema_version < 6
        || !has_exact_keys(map, &["kind", "schema_version", "amount", "relation"])
        || map["relation"].as_str() != Some("controller_opponents")
    {
        return Err(invalid());
    }
    let amount = &map["amount"];
    let loss = match map["schema_version"].as_u64() {
        Some(1 | 2) => {
            let (predicate, coefficient) = lower_player_battlefield_count(amount, schema_version)?;
            if coefficient != 1 {
                return Err(invalid());
            }
            if map["schema_version"].as_u64() == Some(1) {
                OpponentLifeLoss::PermanentCount { predicate }
            } else {
                OpponentLifeLoss::NoMatchingPermanent { predicate }
            }
        }
        Some(3) => {
            let pair = amount.as_object().ok_or_else(invalid)?;
            if !has_exact_keys(pair, &["life_loss", "minimum_counters"]) {
                return Err(invalid());
            }
            OpponentLifeLoss::PoisonThreshold {
                minimum: exact_u32(&pair["minimum_counters"], "poison threshold")?,
                loss: exact_u32(&pair["life_loss"], "poison threshold life loss")?,
            }
        }
        Some(4) if amount.as_str() == Some("actual_current_turn_life_lost") => {
            OpponentLifeLoss::ActualTurnLoss
        }
        Some(5) if amount.get("kind").and_then(Value::as_str) == Some("live_battlefield_quantity")
            && amount.get("schema_version").and_then(Value::as_u64) == Some(3) =>
        {
            let quantity = lower_public_query(amount, schema_version)?;
            if quantity.domain != QueryDomain::CreaturesAttackingController {
                return Err(invalid());
            }
            OpponentLifeLoss::DirectAttackers
        }
        _ => return Err(invalid()),
    };
    let expr = AmountExpr::OpponentLifeLoss(loss);
    expr.validate().map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(expr)
}

pub fn validate_target_player_count(
    ctx: &np_lowering_input::context::LoweringContext<'_>,
    targets: &[np_card_program::artifacts::TargetRequirement],
    amount: &AmountExpr,
) -> LoweringResult<()> {
    use np_card_program::artifacts::TargetRequirement;
    match amount {
        AmountExpr::Adjusted { expr, .. } => validate_target_player_count(ctx, targets, expr),
        AmountExpr::TargetPlayerBattlefieldCount { slot: 0, .. }
            if ctx.has_capability("quantity_expression.target_player_public_query")
                && ctx.has_capability("target.revalidate_resolution")
                && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer]) => Ok(()),
        AmountExpr::TargetPlayerBattlefieldCount { .. } => Err(LoweringError::native(
            "target player count needs exactly one declared player and its query capability",
        )),
        _ => Ok(()),
    }
}

/// Require the source-bound trigger before passing a captured entry amount onward.
pub fn require_source_entry_x(ctx: &np_lowering_input::context::LoweringContext<'_>) -> LoweringResult<()> {
    if ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.enter.self"
                && ability.active_zone == "battlefield"
                && ability.has_capability("quantity_expression.source_entry_x")
        })
    {
        // Native admission checks the linked spell price independently. The runtime
        // reads the amount only through this source's committed entry occurrence.
        return Ok(());
    }
    Err(LoweringError::native("source_entry_x_amount needs a self-entry quantity binding"))
}

/// Lower one exact amount operand with no external paid-cost slot bindings.
pub fn lower_amount(raw: &Value, schema_version: u16) -> LoweringResult<AmountExpr> {
    lower_amount_with_bindings(raw, None, None, schema_version)
}

/// The versioned live collection on the printed largest-type mode denotes
/// the maximum group, rather than the total number of controlled creatures.
pub fn lower_largest_creature_type_group_amount(
    ctx: &np_lowering_input::context::LoweringContext<'_>, raw: &Value,
) -> LoweringResult<Option<AmountExpr>> {
    if raw.get("schema_version").and_then(Value::as_u64) != Some(7)
        || raw.get("kind").and_then(Value::as_str) != Some("public_query_effect_amount")
        || !ctx.has_capability("quantity_expression.controlled_creature_type_maximum")
    {
        return Ok(None);
    }
    let expected = serde_json::json!({
        "schema_version":7,"kind":"public_query_effect_amount","coefficient":1,
        "quantity":{"kind":"live_battlefield_quantity","schema_version":1,
            "controller_relation":"source_controller","exclude_source":false,
            "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["creature"],"types_any":[],"zones":["battlefield"]}}
    });
    if ctx.schema_version < 6 || !np_lowering_input::context::is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || ctx.current_mode.is_none() || *raw != expected
        || !ctx.face.is_some_and(|face| face.oracle_text.contains(
            "the greatest number of creatures you control that have a creature type in common"))
    {
        return Err(LoweringError::native("largest creature-type quantity differs from its verified modal source"));
    }
    Ok(Some(AmountExpr::PublicQuery {
        quantity: QueryQuantity { domain: QueryDomain::ControllerLargestCreatureTypeGroup,
            predicate:ObjectPredicate::default(), reduction:QueryReduction::Count },
        read: ObjectRead::Current,
    }))
}

/// Lower paired `+X/+X` public maximum aggregates sharing one exact `binding_id`.
pub fn lower_paired_stat_aggregate(
    power: &Value,
    toughness: &Value,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    let power_map = power.as_object().ok_or_else(|| {
        LoweringError::native("paired stat aggregate requires two typed scalar operands")
    })?;
    let toughness_map = toughness.as_object().ok_or_else(|| {
        LoweringError::native("paired stat aggregate requires two typed scalar operands")
    })?;
    if power_map.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount")
        || toughness_map.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount")
        || power_map.get("origin").and_then(Value::as_str)
            != Some("public_characteristic_aggregate")
        || toughness_map.get("origin").and_then(Value::as_str)
            != Some("public_characteristic_aggregate")
    {
        return Err(LoweringError::native(
            "paired stat aggregate requires public characteristic aggregate operands",
        ));
    }
    let power_binding = amount_binding_id(power)?;
    let toughness_binding = amount_binding_id(toughness)?;
    if power_binding.is_none() || power_binding != toughness_binding {
        return Err(LoweringError::native(
            "paired stat aggregate operands must share one non-empty binding_id",
        ));
    }
    if power_map.get("aggregate") != toughness_map.get("aggregate") {
        return Err(LoweringError::native(
            "paired stat aggregate operands must snapshot the same aggregate",
        ));
    }
    let lowered_power = lower_scalar_amount(power, power_map, None, schema_version)?;
    let lowered_toughness = lower_scalar_amount(toughness, toughness_map, None, schema_version)?;
    if lowered_power != lowered_toughness {
        return Err(LoweringError::native(
            "paired stat aggregate operands lowered to different quantities",
        ));
    }
    Ok(lowered_power)
}

/// Resolve any of the 21 named counters or 12 keyword counters supported by
/// `np_card_program::artifacts::instruction::CounterKind`, enforcing schema version gates.
pub fn lower_counter_kind(name: &str, schema_version: u16) -> LoweringResult<CounterKind> {
    let normalized = normalize_counter_name(name)?;
    let kind = CounterKind::for_name(&normalized)
        .ok_or_else(|| LoweringError::native(format!("unrepresented counter kind `{name}`")))?;
    if kind == CounterKind::Page && schema_version < 5 {
        return Err(LoweringError::native(
            "page counter requires schema version 5+",
        ));
    }
    if counter_requires_v6(kind) && schema_version < 6 {
        return Err(LoweringError::native(format!(
            "counter kind `{}` requires schema version 6+",
            kind.name()
        )));
    }
    Ok(kind)
}

/// Lower a typed continuous keyword grant list into unique `Keyword` values.
pub fn lower_modifier_keywords(raw: &Value, schema_version: u16) -> LoweringResult<Vec<Keyword>> {
    let values = raw
        .as_array()
        .ok_or_else(|| LoweringError::native("continuous grant requires its typed keyword list"))?;
    let mut keywords = Vec::with_capacity(values.len());
    for value in values {
        let name = exact_str(value, "keywords[]")?;
        let keyword = parse_keyword(&name.to_lowercase())?;
        if keywords.contains(&keyword)
            || (keyword == Keyword::Shroud && schema_version < 4)
            || (keyword.requires_v6() && schema_version < 6)
        {
            return Err(LoweringError::native(
                "unsupported or repeated continuous keyword",
            ));
        }
        keywords.push(keyword);
    }
    Ok(keywords)
}
