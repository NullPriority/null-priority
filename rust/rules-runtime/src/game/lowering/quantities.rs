//! Lower admitted `CardProgram` amount operands, public queries, and conditions.

use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32, is_version_one,
};
use super::predicates::{
    lower_object_predicate_ext, normalize_counter_name, parse_color, parse_keyword,
};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, ColorSet, ConditionSubject, EffectiveStat,
    ObjectRead, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, RoundingMode,
    TurnMetric, ZoneScope, counter_requires_v6,
};
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::state::Zone;

const COUNT_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];

const DEVOTION_EXTRA_KEYS: &[&str] = &["reduction", "mana_colors", "multiplier", "offset"];

const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

const STAT_REDUCTION_KEYS: &[&str] = &[
    "characteristic",
    "controller_relation",
    "query",
    "reduction",
    "schema_version",
];

const PUBLIC_CONDITION_V2_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const SOURCE_COUNTER_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];

const COMMANDER_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn has_exact_keys_plus(map: &Map<String, Value>, base: &[&str], extra: &[&str]) -> bool {
    map.len() == base.len() + extra.len()
        && base.iter().all(|key| map.contains_key(*key))
        && extra.iter().all(|key| map.contains_key(*key))
}

fn is_exact_one(value: &Value) -> bool {
    is_version_one(value)
}

fn validate_binding_id(binding: &str) -> bool {
    (1..=192).contains(&binding.len())
        && binding
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'.' | b':' | b'-'))
}

pub(super) fn amount_binding_id(value: &Value) -> LoweringResult<Option<&str>> {
    let Some(map) = value.as_object() else {
        return Ok(None);
    };
    let Some(raw) = map.get("binding_id") else {
        return Ok(None);
    };
    if raw.is_null() {
        return Ok(None);
    }
    let binding = exact_str(raw, "amount.binding_id")?;
    if !validate_binding_id(binding) {
        return Err(LoweringError::native(
            "invalid declared amount binding identity",
        ));
    }
    Ok(Some(binding))
}

fn parse_effective_stat(value: &Value) -> LoweringResult<EffectiveStat> {
    match exact_str(value, "amount.characteristic")? {
        "power" => Ok(EffectiveStat::Power),
        "toughness" => Ok(EffectiveStat::Toughness),
        _ => Err(LoweringError::native(
            "characteristic must be \"power\" or \"toughness\"",
        )),
    }
}

fn parse_zone_scope(scope: &str) -> LoweringResult<ZoneScope> {
    match scope {
        "controller_zone" | "controller" | "you" => Ok(ZoneScope::Controller),
        "opponent_zone" | "opponent_zones" | "opponent" | "opponents" => Ok(ZoneScope::Opponent),
        "all_zones" | "all_players" | "all" => Ok(ZoneScope::AllPlayers),
        _ => Err(LoweringError::native(format!(
            "unrepresented public quantity scope `{scope}`"
        ))),
    }
}

fn parse_query_reduction(name: &str, schema_version: u16) -> LoweringResult<QueryReduction> {
    match name {
        "count" | "object_count" => Ok(QueryReduction::Count),
        "maximum_name_count" => {
            if schema_version < 5 {
                return Err(LoweringError::native(
                    "maximum_name_count requires schema version 5+",
                ));
            }
            Ok(QueryReduction::MaximumNameCount)
        }
        "distinct_types" | "distinct_card_types" | "distinct_subtypes" | "distinct_colors" => {
            if schema_version < 6 {
                return Err(LoweringError::native(format!(
                    "reduction `{name}` requires schema version 6+"
                )));
            }
            Ok(match name {
                "distinct_types" | "distinct_card_types" => QueryReduction::DistinctTypes,
                "distinct_subtypes" => QueryReduction::DistinctSubtypes,
                "distinct_colors" => QueryReduction::DistinctColors,
                _ => unreachable!(),
            })
        }
        _ => Err(LoweringError::native(format!(
            "unrepresented query reduction `{name}`"
        ))),
    }
}

fn parse_turn_metric(name: &str, scope: ZoneScope) -> LoweringResult<TurnMetric> {
    match name {
        "opponents_attacked" | "opponents_attacked_this_turn" => {
            if scope != ZoneScope::Controller {
                return Err(LoweringError::native(
                    "opponents_attacked_this_turn is always scoped to the controller",
                ));
            }
            Ok(TurnMetric::OpponentsAttacked)
        }
        "spells_cast" | "spells_cast_this_turn" => Ok(TurnMetric::SpellsCast { scope }),
        "life_gained" | "life_gained_this_turn" => Ok(TurnMetric::LifeGained { scope }),
        "life_lost" | "life_lost_this_turn" => Ok(TurnMetric::LifeLost { scope }),
        _ => Err(LoweringError::native(format!(
            "unrepresented turn-history metric `{name}`"
        ))),
    }
}

fn parse_amount_arithmetic(
    map: &Map<String, Value>,
    multiplier_key: &str,
    schema_version: u16,
) -> LoweringResult<Option<AmountArithmetic>> {
    let multiplier = match map.get(multiplier_key) {
        None | Some(Value::Null) => 1,
        Some(v) => exact_i32(v, multiplier_key)?,
    };
    let offset = match map.get("offset") {
        None | Some(Value::Null) => 0,
        Some(v) => exact_i32(v, "amount.offset")?,
    };
    let round_down = match map.get("divide_round_down") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_down")?),
    };
    let round_up = match map.get("divide_round_up") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "amount.divide_round_up")?),
    };
    let (divisor, rounding) = match (round_down, round_up) {
        (None, None) => (None, None),
        (Some(d), None) => (Some(d), Some(RoundingMode::Down)),
        (None, Some(d)) => (Some(d), Some(RoundingMode::Up)),
        (Some(_), Some(_)) => {
            return Err(LoweringError::native(
                "amount cannot specify both divide_round_down and divide_round_up",
            ));
        }
    };
    let arithmetic = AmountArithmetic {
        multiplier,
        offset,
        divisor,
        rounding,
    };
    if arithmetic.is_identity() {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "amount arithmetic requires schema version 6+",
        ));
    }
    arithmetic
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(arithmetic))
}

fn wrap_amount_arithmetic(
    base: AmountExpr,
    arithmetic: Option<AmountArithmetic>,
) -> LoweringResult<AmountExpr> {
    let Some(arithmetic) = arithmetic else {
        return Ok(base);
    };
    let wrapped = AmountExpr::Adjusted {
        expr: Box::new(base),
        arithmetic,
    };
    wrapped
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrapped)
}

/// Normalize a battlefield query predicate for quantities, folding a singleton
/// `subtypes_all` into `subtypes_any` when `subtypes_any` is empty.
fn lower_quantity_predicate(
    raw: &Value,
    controller: Option<ControllerRelation>,
    exclude_source: Option<bool>,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<ObjectPredicate> {
    lower_quantity_predicate_in_zone(
        raw,
        Zone::Battlefield,
        controller,
        exclude_source,
        schema_version,
        allow_token,
    )
}

fn lower_quantity_predicate_in_zone(
    raw: &Value,
    zone: Zone,
    controller: Option<ControllerRelation>,
    exclude_source: Option<bool>,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<ObjectPredicate> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("quantity requires a canonical object query"))?;
    let owned;
    let target_value = if schema_version < 6
        && let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array)
    {
        if !subtypes_all.is_empty() {
            let has_subtypes_any = map
                .get("subtypes_any")
                .and_then(Value::as_array)
                .is_some_and(|values| !values.is_empty());
            if subtypes_all.len() != 1 || has_subtypes_any {
                return Err(LoweringError::native(
                    "public quantity supports a singleton required subtype or a subtype union",
                ));
            }
            let mut cloned = map.clone();
            cloned.insert("subtypes_any".to_string(), Value::Array(subtypes_all.clone()));
            cloned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
            owned = Value::Object(cloned);
            &owned
        } else {
            raw
        }
    } else {
        raw
    };
    lower_object_predicate_ext(
        target_value,
        Some(&[zone]),
        controller,
        exclude_source,
        schema_version,
        allow_token,
        false,
        false,
    )
}

fn lower_devotion_inner(
    map: &Map<String, Value>,
    schema_version: u16,
    allow_arithmetic: bool,
) -> LoweringResult<(QueryQuantity, Option<AmountArithmetic>)> {
    if schema_version < 6
        || !has_exact_keys_plus(map, COUNT_KEYS, DEVOTION_EXTRA_KEYS)
        || exact_u32(&map["schema_version"], "devotion.schema_version").ok() != Some(2)
        || exact_str(&map["scope"], "devotion.scope").ok() != Some("controller_zone")
        || !map["counter_name"].is_null()
        || exact_bool(&map["exclude_source"], "devotion.exclude_source").ok() != Some(false)
        || exact_bool(
            &map["exclude_attached_object"],
            "devotion.exclude_attached_object",
        )
        .ok()
            != Some(false)
    {
        return Err(LoweringError::native(
            "devotion needs its exact controller quantity envelope",
        ));
    }
    let arithmetic = parse_amount_arithmetic(map, "multiplier", schema_version)?;
    if !allow_arithmetic && arithmetic.is_some() {
        return Err(LoweringError::native(
            "devotion quantity cannot apply arithmetic without an amount wrapper",
        ));
    }
    let raw_colors = map["mana_colors"].as_array().ok_or_else(|| {
        LoweringError::native("devotion requires a non-empty mana_colors array")
    })?;
    if raw_colors.is_empty() || raw_colors.len() > 5 {
        return Err(LoweringError::native(
            "devotion requires between 1 and 5 actual mana colors",
        ));
    }
    let mut colors = Vec::with_capacity(raw_colors.len());
    for (idx, item) in raw_colors.iter().enumerate() {
        let code = exact_str(item, "devotion.mana_colors[]")?;
        let color = parse_color(code)?;
        if color == ManaColor::Colorless || colors.contains(&color) {
            return Err(LoweringError::native(format!(
                "devotion color at index {idx} must be a unique actual color"
            )));
        }
        colors.push(color);
    }
    let domain = if colors.len() == 1 {
        QueryDomain::ControllerDevotion(colors[0])
    } else {
        QueryDomain::ControllerDevotionColors(
            ColorSet::from_colors(&colors).map_err(|err| LoweringError::native(err.to_string()))?,
        )
    };
    let predicate = lower_quantity_predicate(&map["query"], None, None, schema_version, false)?;
    let unfiltered = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    if predicate != unfiltered {
        return Err(LoweringError::native(
            "devotion considers all permanents controlled by the effect's actor",
        ));
    }
    let quantity = QueryQuantity {
        domain,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok((quantity, arithmetic))
}

fn lower_devotion(map: &Map<String, Value>, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let (quantity, _) = lower_devotion_inner(map, schema_version, false)?;
    Ok(quantity)
}

fn lower_turn_history_query(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "turn-history metric requires schema version 6+",
        ));
    }
    if let Some(version) = map.get("schema_version")
        && !is_version_one(version)
        && exact_u32(version, "turn_history.schema_version")? != 6
    {
        return Err(LoweringError::native(
            "unsupported turn-history query schema_version",
        ));
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "schema_version" | "metric" | "scope") {
            return Err(LoweringError::native(format!(
                "unsupported turn-history query field `{key}`"
            )));
        }
    }
    let metric_name = exact_str(
        map.get("metric")
            .ok_or_else(|| LoweringError::native("turn-history query missing metric"))?,
        "turn_history.metric",
    )?;
    let scope = match map.get("scope") {
        None | Some(Value::Null) => ZoneScope::Controller,
        Some(value) => parse_zone_scope(exact_str(value, "turn_history.scope")?)?,
    };
    let metric = parse_turn_metric(metric_name, scope)?;
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

fn query_has_single_zone(raw_query: &Value, expected: &str) -> bool {
    raw_query
        .as_object()
        .and_then(|map| map.get("zones"))
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some(expected))
}

fn single_zone_name(raw_query: &Value) -> Option<&str> {
    let zones = raw_query
        .as_object()
        .and_then(|map| map.get("zones"))
        .and_then(Value::as_array)?;
    if zones.len() == 1 {
        zones[0].as_str()
    } else {
        None
    }
}

/// Lower a stable public object-count, zone reduction, devotion, domain, or turn-history quantity.
pub fn lower_public_query(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if map.get("reduction").and_then(Value::as_str) == Some("devotion") {
        return lower_devotion(map, schema_version);
    }
    if map.contains_key("metric") {
        return lower_turn_history_query(map, schema_version);
    }

    let has_reduction_key = map.contains_key("reduction");
    let valid_shape = if has_reduction_key && schema_version >= 6 {
        has_exact_keys_plus(map, COUNT_KEYS, &["reduction"])
    } else {
        has_exact_keys(map, COUNT_KEYS)
    };
    if !valid_shape
        || !is_version_one(&map["schema_version"])
        || !map["counter_name"].is_null()
        || exact_bool(&map["exclude_attached_object"], "quantity.exclude_attached_object").ok()
            != Some(false)
    {
        return Err(LoweringError::native(
            "unsupported public object-count envelope",
        ));
    }

    let exclude_source = exact_bool(&map["exclude_source"], "quantity.exclude_source")?;
    let scope_name = exact_str(&map["scope"], "quantity.scope")?;
    let raw_query = &map["query"];
    let raw_reduction = map.get("reduction").and_then(Value::as_str);

    // Domain (distinct basic land types among controlled/opponent/all lands).
    if matches!(
        raw_reduction,
        Some("basic_land_types" | "distinct_basic_land_types" | "domain")
    ) {
        if schema_version < 6 || exclude_source {
            return Err(LoweringError::native(
                "domain basic land type query requires schema version 6+ without source exclusion",
            ));
        }
        if !query_has_single_zone(raw_query, "battlefield") {
            return Err(LoweringError::native(
                "domain basic land type query requires battlefield zone",
            ));
        }
        let scope = parse_zone_scope(scope_name)?;
        let predicate =
            lower_quantity_predicate(raw_query, None, Some(false), schema_version, false)?;
        let quantity = QueryQuantity {
            domain: QueryDomain::BasicLandTypes { scope },
            predicate,
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }

    let reduction = match raw_reduction {
        None => QueryReduction::Count,
        Some(name) => parse_query_reduction(name, schema_version)?,
    };

    if query_has_single_zone(raw_query, "hand") {
        if schema_version >= 4
            && scope_name == "controller_zone"
            && !exclude_source
            && reduction == QueryReduction::Count
        {
            let predicate = lower_object_predicate_ext(
                raw_query,
                Some(&[Zone::Hand]),
                None,
                Some(false),
                schema_version,
                false,
                false,
                false,
            )?;
            let unfiltered = ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            };
            if predicate == unfiltered {
                let quantity = QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate,
                    reduction: QueryReduction::Count,
                };
                quantity
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                return Ok(quantity);
            }
        }
        if schema_version < 6 {
            return Err(LoweringError::native(
                "private hand quantity requires an unfiltered controller hand count",
            ));
        }
        let scope = parse_zone_scope(scope_name)?;
        let predicate = lower_quantity_predicate_in_zone(
            raw_query,
            Zone::Hand,
            None,
            Some(exclude_source),
            schema_version,
            false,
        )?;
        let quantity = QueryQuantity {
            domain: QueryDomain::Hand { scope },
            predicate,
            reduction,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }

    if let Some(zone_name) = single_zone_name(raw_query)
        && matches!(zone_name, "graveyard" | "exile" | "library")
    {
        if schema_version < 6 {
            return Err(LoweringError::native(format!(
                "{zone_name} quantity domain requires schema version 6+"
            )));
        }
        let scope = parse_zone_scope(scope_name)?;
        let (domain, zone) = match zone_name {
            "graveyard" => (QueryDomain::Graveyard { scope }, Zone::Graveyard),
            "exile" => (QueryDomain::Exile { scope }, Zone::Exile),
            "library" => (QueryDomain::Library { scope }, Zone::Library),
            _ => unreachable!(),
        };
        let predicate = lower_quantity_predicate_in_zone(
            raw_query,
            zone,
            None,
            Some(exclude_source),
            schema_version,
            false,
        )?;
        let quantity = QueryQuantity {
            domain,
            predicate,
            reduction,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }

    if !query_has_single_zone(raw_query, "battlefield") {
        return Err(LoweringError::native(
            "public quantity requires exact battlefield input",
        ));
    }
    let (domain, controller) = match scope_name {
        "all_zones" | "all_players" => (QueryDomain::Battlefield, None),
        "controller_zone" => (
            QueryDomain::Battlefield,
            Some(ControllerRelation::ContextController),
        ),
        "opponent_zone" | "opponent_zones" if schema_version >= 6 => (
            QueryDomain::Battlefield,
            Some(ControllerRelation::Opponent),
        ),
        "attached_to_source" => {
            if exclude_source {
                return Err(LoweringError::native(
                    "unrepresented source exclusion in an attached count",
                ));
            }
            (QueryDomain::AttachedToSource, None)
        }
        _ => {
            return Err(LoweringError::native("unrepresented public quantity domain"));
        }
    };
    let predicate = lower_quantity_predicate(
        raw_query,
        controller,
        Some(exclude_source),
        schema_version,
        false,
    )?;
    let quantity = QueryQuantity {
        domain,
        predicate,
        reduction,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

fn lower_stat_reduction(
    raw: &Value,
    reduction_name: &str,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public characteristic reduction"))?;
    if !has_exact_keys(map, STAT_REDUCTION_KEYS)
        || !is_version_one(&map["schema_version"])
        || exact_str(&map["reduction"], "aggregate.reduction").ok() != Some(reduction_name)
        || exact_str(&map["controller_relation"], "aggregate.controller_relation").ok()
            != Some("source_controller")
    {
        return Err(LoweringError::native(
            "unrepresented public characteristic reduction",
        ));
    }
    let stat = parse_effective_stat(&map["characteristic"])?;
    let reduction = match reduction_name {
        "maximum" => QueryReduction::Maximum(stat),
        "sum" => QueryReduction::Sum(stat),
        "minimum" if schema_version >= 6 => QueryReduction::Minimum(stat),
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let predicate = lower_quantity_predicate(
        &map["query"],
        Some(ControllerRelation::ContextController),
        None,
        schema_version,
        false,
    )?;
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

fn lower_public_amount(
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
                &["binding_id", "coefficient", "kind", "quantity", "schema_version"],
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
        && qmap.get("reduction").and_then(Value::as_str) == Some("devotion")
    {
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
        for key in ["multiplier", "offset", "divide_round_down", "divide_round_up"] {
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

fn lower_scalar_amount(
    raw: &Value,
    map: &Map<String, Value>,
    paid_slot: Option<CostSlotId>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    let origin = map.get("origin").and_then(Value::as_str);
    let valid_keys = if origin == Some("public_characteristic_aggregate") {
        has_exact_keys_plus(map, SCALAR_KEYS, &["aggregate"])
    } else {
        has_exact_keys(map, SCALAR_KEYS)
    };
    if !valid_keys || !map["history_fact"].is_null() {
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
        (Some("source_characteristic"), 1) if binding.is_some() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            AmountExpr::SourceStat {
                characteristic,
                read: ObjectRead::CurrentOrDeparture,
            }
        }
        (Some("paid_sacrifice_creature_stat"), 9) if binding.is_none() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            let slot = paid_slot.ok_or_else(|| {
                LoweringError::native(
                    "paid-object stat must bind a verified additional-cost slot",
                )
            })?;
            AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot,
                characteristic,
            })
        }
        (Some("committed_cast_spell_mana_value"), 8)
            if map["characteristic"].as_str() == Some("mana_value") && binding.is_some() =>
        {
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
        }
        (Some("public_characteristic_aggregate"), 3)
            if map["characteristic"].is_null() && binding.is_some() =>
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
        _ => {
            return Err(LoweringError::native(
                "unsupported scalar amount origin or authority",
            ));
        }
    };
    wrap_amount_arithmetic(base, arithmetic)
}

fn lower_paid_addon_amount(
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
        || !has_exact_keys(declared_map, &["instance_id", "requirements", "schema_version"])
        || &map["multikicker"] != declared
    {
        return Err(LoweringError::native(
            "multi-paid amount must bind its same authored casting term",
        ));
    }
    Ok(AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }))
}

fn lower_adjusted_amount(
    map: &Map<String, Value>,
    paid_slot: Option<CostSlotId>,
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
    let inner = lower_amount_with_bindings(&map["expr"], paid_slot, paid_addon, schema_version)?;
    let arithmetic = parse_amount_arithmetic(map, "multiplier", schema_version)?.ok_or_else(
        || LoweringError::native("adjusted_effect_amount cannot use identity arithmetic"),
    )?;
    wrap_amount_arithmetic(inner, Some(arithmetic))
}

pub(super) fn lower_amount_with_bindings(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    if raw.is_number() {
        let fixed = exact_i32(raw, "amount")?;
        return Ok(AmountExpr::Fixed(fixed));
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("amount requires a fixed integer or a typed V2 operand")
    })?;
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
        Some("cast_x_effect_amount")
            if has_exact_keys(map, &["coefficient", "kind", "schema_version"])
                && is_exact_one(&map["coefficient"])
                && is_version_one(&map["schema_version"]) =>
        {
            Ok(AmountExpr::Captured(BoundAmountRef::AnnouncedX))
        }
        _ => Err(LoweringError::native("unrepresented effect amount descriptor")),
    }
}

/// Lower one exact amount operand with no external paid-cost slot bindings.
pub fn lower_amount(raw: &Value, schema_version: u16) -> LoweringResult<AmountExpr> {
    lower_amount_with_bindings(raw, None, None, schema_version)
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
/// `crate::game::artifacts::instruction::CounterKind`, enforcing schema version gates.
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

fn equipped_condition(subject: ConditionSubject) -> LoweringResult<PublicCondition> {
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

fn is_equipped_only_battlefield_query(raw: &Value) -> bool {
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

fn lower_v6_public_fact_condition(map: &Map<String, Value>) -> LoweringResult<PublicCondition> {
    let fact = exact_str(&map["fact"], "condition.fact")?;
    let minimum = exact_i32(&map["amount"], "condition.amount")?;
    if minimum < 0 {
        return Err(LoweringError::native(
            "public fact threshold must be non-negative",
        ));
    }
    let scope = match map.get("fact_parameter") {
        None | Some(Value::Null) => ZoneScope::Controller,
        Some(value) => parse_zone_scope(exact_str(value, "condition.fact_parameter")?)?,
    };
    let quantity = match fact {
        "delirium" => QueryQuantity {
            domain: QueryDomain::Graveyard { scope },
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::DistinctTypes,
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
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(condition)
}

pub(super) fn lower_public_condition_ext(
    raw: &Value,
    schema_version: u16,
    attached_recipient: bool,
) -> LoweringResult<PublicCondition> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unrepresented public condition envelope"))?;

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
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(condition);
    }

    if has_exact_keys(map, SOURCE_COUNTER_KEYS)
        && map["counter_name"].is_null()
        && is_version_one(&map["schema_version"])
    {
        match map["kind"].as_str() {
            Some("controller_hand_count_at_least") => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller hand count threshold must be non-negative",
                    ));
                }
                let condition = PublicCondition::QuantityAtLeast {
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
                };
                condition
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                return Ok(condition);
            }
            Some("controller_spell_cast_count_at_least") if schema_version >= 6 => {
                let minimum = exact_i32(&map["amount"], "condition.amount")?;
                if minimum < 0 {
                    return Err(LoweringError::native(
                        "controller spell cast count threshold must be non-negative",
                    ));
                }
                let condition = PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                };
                condition
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                return Ok(condition);
            }
            _ => {}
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
        if schema_version >= 6 && matches!(cond_version, Some(4 | 6)) {
            return lower_v6_public_fact_condition(map);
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
            condition
                .validate()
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
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(condition)
        }
        Some("source_matches_query") if map["amount"].is_null() && map["quantity"].is_null() => {
            if is_equipped_only_battlefield_query(&map["predicate"]) {
                return equipped_condition(ConditionSubject::Source);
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
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(condition)
        }
        _ => Err(LoweringError::native("unsupported public condition")),
    }
}

/// Lower one stable public condition without attached-recipient context.
pub fn lower_public_condition(raw: &Value, schema_version: u16) -> LoweringResult<PublicCondition> {
    lower_public_condition_ext(raw, schema_version, false)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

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
        assert!(lower_public_condition(&hand_at_most, 6).is_err());

        let controller_turn = json!({
            "schema_version": 1,
            "kind": "controller_turn",
            "amount": null,
            "counter_name": null
        });
        assert!(lower_public_condition(&controller_turn, 6).is_err());
    }
}
