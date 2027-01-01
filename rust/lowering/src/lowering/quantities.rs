//! Lower admitted `CardProgram` amount operands, public queries, and conditions.

pub(crate) mod counter_amount;
pub(crate) mod paid_object_activation;
pub(crate) mod public_count;
pub(crate) mod scalar;

use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_str_list, exact_u32,
    is_version_one,
};
use super::predicates::{
    lower_object_predicate_ext, normalize_counter_name, parse_card_type, parse_color,
    parse_keyword,
};
use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::instruction::CounterKind;
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ObjectPredicate, ObjectStatePredicate,
};
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, ColorSet, ConditionSubject, EffectiveStat,
    MAX_PUBLIC_CONDITION_CHILDREN, MAX_PUBLIC_CONDITION_DEPTH, NumericComparison, ObjectRead,
    OpponentGreaterMetric, PaidObjectCharacteristic, PowerAggregateReduction, PublicCondition,
    QueryDomain, QueryQuantity, QueryReduction, RoundingMode, TurnMetric, ZoneScope,
    counter_requires_v6, is_valid_card_name,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::state::Zone;

const COUNT_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];

const DEVOTION_EXTRA_KEYS: &[&str] = &["reduction", "mana_colors", "multiplier", "offset"];
const V2_STRIPPED_EXTRA_KEYS: &[&str] = &["reduction", "mana_colors"];
const V7_LITERAL_NAME_EXTRA_KEYS: &[&str] = &[
    "reduction",
    "mana_colors",
    "multiplier",
    "offset",
    "literal_name",
];
const V7_LITERAL_NAME_STRIPPED_EXTRA_KEYS: &[&str] =
    &["reduction", "mana_colors", "literal_name"];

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

const HISTORY_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "history_query",
    "kind",
    "schema_version",
];

const HISTORY_QUERY_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

const COMPOUND_CONDITION_KEYS: &[&str] =
    &["amount", "counter_name", "kind", "schema_version", "terms"];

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

use super::context::exact_keys as has_exact_keys;

fn has_exact_keys_plus(map: &Map<String, Value>, base: &[&str], extra: &[&str]) -> bool {
    map.len() == base.len() + extra.len()
        && base.iter().all(|key| map.contains_key(*key))
        && extra.iter().all(|key| map.contains_key(*key))
}

fn is_exact_one(value: &Value) -> bool {
    is_version_one(value)
}

fn validate_binding_id(binding: &str) -> bool {
    if !(1..=192).contains(&binding.len()) {
        return false;
    }
    if binding.bytes().all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'.' | b':' | b'-')) {
        return true;
    }
    // Named faces may contain spaces. Keep the generated identity framed by
    // the same face in both fields and a single declared numeric source slot.
    let mut fields = binding.split(':');
    let (Some(face), Some(repeated), Some(line), Some(next)) =
        (fields.next(), fields.next(), fields.next(), fields.next()) else { return false; };
    if face != repeated || !face.contains(' ') || face.trim() != face
        || !face.bytes().all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b' ' | b'-' | 0x27))
        || !line.strip_prefix('n').and_then(|line| line.parse::<u32>().ok()).is_some_and(|line| line > 0)
    {
        return false;
    }
    let slot = if next == "scalar" { fields.next().unwrap_or("") } else { next };
    let Some(hash) = fields.next() else { return false; };
    slot == "x" && fields.next().is_none() && hash.len() == 24
        && hash.bytes().all(|byte| byte.is_ascii_digit() || matches!(byte,b'a'..=b'f'))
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
        "distinct_types"
        | "distinct_card_types"
        | "distinct_subtypes"
        | "distinct_colors"
        | "distinct_public_names"
        | "maximum_mana_value" | "total_mana_value" => {
            if schema_version < 6 {
                return Err(LoweringError::native(format!(
                    "reduction `{name}` requires schema version 6+"
                )));
            }
            Ok(match name {
                "distinct_types" | "distinct_card_types" => QueryReduction::DistinctTypes,
                "distinct_subtypes" => QueryReduction::DistinctSubtypes,
                "distinct_colors" => QueryReduction::DistinctColors,
                "distinct_public_names" => QueryReduction::DistinctPublicNames,
                "maximum_mana_value" => QueryReduction::MaximumManaValue,
                "total_mana_value" => QueryReduction::SumManaValue,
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
        "noncreature_spells_cast" | "noncreature_spells_cast_this_turn" => {
            Ok(TurnMetric::NoncreatureSpellsCast { scope })
        }
        "instant_or_sorcery_spells_cast" | "instant_or_sorcery_spells_cast_this_turn" => {
            Ok(TurnMetric::InstantOrSorcerySpellsCast { scope })
        }
        "controller_tokens_created_this_turn" if scope == ZoneScope::Controller =>
            Ok(TurnMetric::ControllerTokensCreated),
        "cards_drawn" | "cards_drawn_this_turn" => Ok(TurnMetric::CardsDrawn { scope }),
        "life_gained" | "life_gained_this_turn" => Ok(TurnMetric::LifeGained { scope }),
        "life_lost" | "life_lost_this_turn" => Ok(TurnMetric::LifeLost { scope }),
        "creatures_attacked" | "creatures_attacked_this_turn" => {
            Ok(TurnMetric::CreaturesAttacked { scope })
        }
        "cards_left_graveyard" | "cards_left_graveyard_this_turn" => {
            Ok(TurnMetric::CardsLeftGraveyard { scope })
        }
        "permanents_sacrificed" | "permanents_sacrificed_this_turn" => {
            Ok(TurnMetric::PermanentsSacrificed {
                scope,
                card_type: None,
            })
        }
        "controls_a_greatest_power_creature" => {
            if scope != ZoneScope::Controller {
                return Err(LoweringError::native(
                    "controls_a_greatest_power_creature is always scoped to the controller",
                ));
            }
            Ok(TurnMetric::ControlsGreatestPowerCreature)
        }
        "controller_nonland_permanents_entered_this_turn" => {
            if scope != ZoneScope::Controller {
                return Err(LoweringError::native(
                    "controller_nonland_permanents_entered_this_turn is always scoped to the controller",
                ));
            }
            Ok(TurnMetric::PermanentsEntered {
                scope,
                card_type: None,
                exclude_lands: true,
            })
        }
        "controller_artifacts_entered_this_turn" => {
            if scope != ZoneScope::Controller {
                return Err(LoweringError::native(
                    "controller_artifacts_entered_this_turn is always scoped to the controller",
                ));
            }
            Ok(TurnMetric::PermanentsEntered {
                scope,
                card_type: Some(CardType::Artifact),
                exclude_lands: false,
            })
        }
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
            cloned.insert(
                "subtypes_any".to_string(),
                Value::Array(subtypes_all.clone()),
            );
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
        schema_version >= 6,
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
    let raw_colors = map["mana_colors"]
        .as_array()
        .ok_or_else(|| LoweringError::native("devotion requires a non-empty mana_colors array"))?;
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

const LIVE_BATTLEFIELD_KEYS: &[&str] = &[
    "controller_relation",
    "exclude_source",
    "kind",
    "query",
    "schema_version",
];

fn lower_source_counter_query(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "source_counter quantity requires schema version 6+",
        ));
    }
    if !has_exact_keys(map, COUNT_KEYS)
        || !is_version_one(&map["schema_version"])
        || !map["query"].is_null()
        || exact_bool(&map["exclude_source"], "quantity.exclude_source").ok() != Some(false)
        || exact_bool(
            &map["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )
        .ok()
            != Some(false)
    {
        return Err(LoweringError::native(
            "unsupported public object-count envelope",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "quantity.counter_name")?;
    let counter = lower_counter_kind(counter_name, schema_version)?;
    let quantity = QueryQuantity {
        domain: QueryDomain::SourceCounter { counter },
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

fn lower_live_battlefield_quantity(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    let envelope_version = map
        .get("schema_version")
        .and_then(|v| exact_u32(v, "live_battlefield_quantity.schema_version").ok());
    // v3: creatures attacking controller (`attack_destination: "controller_player"`),
    // e.g. Jaheira's Respite.
    if schema_version >= 6
        && envelope_version == Some(3)
        && has_exact_keys_plus(map, LIVE_BATTLEFIELD_KEYS, &["attack_destination"])
    {
        if exact_str(
            &map["attack_destination"],
            "live_battlefield_quantity.attack_destination",
        )? != "controller_player"
            || exact_str(
                &map["controller_relation"],
                "live_battlefield_quantity.controller_relation",
            )? != "any"
            || exact_bool(
                &map["exclude_source"],
                "live_battlefield_quantity.exclude_source",
            )?
        {
            return Err(LoweringError::native(
                "unsupported attack_destination live battlefield quantity envelope",
            ));
        }
        let raw_query = &map["query"];
        if !query_has_single_zone(raw_query, "battlefield") {
            return Err(LoweringError::native(
                "live battlefield quantity requires exact battlefield input",
            ));
        }
        let predicate =
            lower_quantity_predicate(raw_query, None, Some(false), schema_version, false)?;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::Attacking),
            ..ObjectPredicate::default()
        };
        if predicate != expected {
            return Err(LoweringError::native(
                "unsupported attack_destination live battlefield quantity query",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::CreaturesAttackingController,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }
    if schema_version >= 6 && envelope_version == Some(7) {
        if !has_exact_keys(map, LIVE_BATTLEFIELD_KEYS)
            || map["controller_relation"].as_str() != Some("source_opponents")
            || map["exclude_source"].as_bool() != Some(false)
            || !query_has_single_zone(&map["query"], "battlefield")
        {
            return Err(LoweringError::native("invalid fewer-creatures player comparison envelope"));
        }
        let predicate = lower_quantity_predicate(&map["query"], None, Some(false), schema_version, false)?;
        if predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }) {
            return Err(LoweringError::native("fewer-creatures comparison needs all creatures"));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::OpponentsWithFewerCreatures,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        return Ok(quantity);
    }
    // v8: number of players controlling more lands than you (Oreskos Explorer).
    if schema_version >= 6
        && envelope_version == Some(8)
        && has_exact_keys(map, LIVE_BATTLEFIELD_KEYS)
    {
        if exact_str(
            &map["controller_relation"],
            "live_battlefield_quantity.controller_relation",
        )? != "any"
            || exact_bool(
                &map["exclude_source"],
                "live_battlefield_quantity.exclude_source",
            )?
        {
            return Err(LoweringError::native(
                "unsupported live battlefield quantity v8 envelope",
            ));
        }
        let raw_query = &map["query"];
        if !query_has_single_zone(raw_query, "battlefield") {
            return Err(LoweringError::native(
                "live battlefield quantity requires exact battlefield input",
            ));
        }
        let predicate =
            lower_quantity_predicate(raw_query, None, Some(false), schema_version, false)?;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        if predicate != expected {
            return Err(LoweringError::native(
                "unsupported live battlefield quantity v8 query",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::PlayersControllingMoreLands,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }
    if schema_version >= 6 && envelope_version == Some(4) {
        let expected = serde_json::json!({
            "kind":"live_battlefield_quantity","schema_version":4,"controller_relation":"source_opponents",
            "exclude_source":false,"query":{"colors_all":[],"colors_any":[],"controller":null,
                "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":"$controller","subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]}
        });
        if expected.as_object() != Some(map) {
            return Err(LoweringError::native("owner/controller battlefield query differs from its closed envelope"));
        }
        return Ok(QueryQuantity { domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones:vec![Zone::Battlefield],controller:ControllerRelation::Opponent,
                owner:Some(_np_rules_native::game::artifacts::SeatRelation::ContextController),
                ..Default::default()
            },
        });
    }
    if !has_exact_keys(map, LIVE_BATTLEFIELD_KEYS)
        || !(envelope_version == Some(1)
            || (schema_version >= 6 && matches!(envelope_version, Some(2 | 5 | 6))))
    {
        return Err(LoweringError::native(
            "unsupported live battlefield quantity envelope",
        ));
    }
    let controller = match exact_str(
        &map["controller_relation"],
        "live_battlefield_quantity.controller_relation",
    )? {
        "source_controller" => Some(ControllerRelation::ContextController),
        "source_opponents" => Some(ControllerRelation::Opponent),
        "any" => None,
        other => {
            return Err(LoweringError::native(format!(
                "unrepresented live battlefield quantity controller relation `{other}`"
            )));
        }
    };
    let exclude_source = exact_bool(
        &map["exclude_source"],
        "live_battlefield_quantity.exclude_source",
    )?;
    let raw_query = &map["query"];
    if !query_has_single_zone(raw_query, "battlefield") {
        return Err(LoweringError::native(
            "live battlefield quantity requires exact battlefield input",
        ));
    }
    let predicate = lower_quantity_predicate(
        raw_query,
        controller,
        Some(exclude_source),
        schema_version,
        false,
    )?;
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate,
        reduction: QueryReduction::Count,
    };
    quantity
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

/// Lower a stable public object-count, zone reduction, devotion, domain, or turn-history quantity.
pub fn lower_public_query(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if map.get("kind").and_then(Value::as_str) == Some("live_battlefield_quantity") {
        return lower_live_battlefield_quantity(map, schema_version);
    }
    if matches!(
        map.get("reduction").and_then(Value::as_str),
        Some("devotion" | "colored_mana_symbols")
    ) {
        return lower_devotion(map, schema_version);
    }
    if map.contains_key("metric") {
        return lower_turn_history_query(map, schema_version);
    }
    if map.get("scope").and_then(Value::as_str) == Some("source_counter") {
        return lower_source_counter_query(map, schema_version);
    }
    if map.get("scope").and_then(Value::as_str) == Some("source_linked_exile") {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "source_linked_exile quantity requires schema version 6+",
            ));
        }
        if !has_exact_keys(map, COUNT_KEYS)
            || exact_u32(&map["schema_version"], "quantity.schema_version").ok() != Some(13)
            || !map["query"].is_null()
            || !map["counter_name"].is_null()
            || exact_bool(&map["exclude_source"], "quantity.exclude_source").ok() != Some(false)
            || exact_bool(
                &map["exclude_attached_object"],
                "quantity.exclude_attached_object",
            )
            .ok()
                != Some(false)
        {
            return Err(LoweringError::native(
                "unsupported public object-count envelope",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::SourceLinkedExile,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }
    if map.get("reduction").and_then(Value::as_str) == Some("sum_quantities") {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "sum_quantities quantity requires schema version 6+",
            ));
        }
        let envelope_version = map
            .get("schema_version")
            .and_then(|v| exact_u32(v, "quantity.schema_version").ok());
        let has_full = has_exact_keys_plus(
            map,
            COUNT_KEYS,
            &["reduction", "mana_colors", "multiplier", "offset", "terms"],
        );
        let has_stripped =
            has_exact_keys_plus(map, COUNT_KEYS, &["reduction", "mana_colors", "terms"]);
        let mana_colors_empty = matches!(
            map.get("mana_colors"),
            Some(Value::Array(items)) if items.is_empty()
        );
        let multiplier_identity = match map.get("multiplier") {
            None | Some(Value::Null) => true,
            Some(v) => is_exact_one(v),
        };
        let offset_identity = match map.get("offset") {
            None | Some(Value::Null) => true,
            Some(v) => exact_i32(v, "quantity.offset").ok() == Some(0),
        };
        if !(has_full || has_stripped)
            || envelope_version != Some(3)
            || map.get("scope").and_then(Value::as_str) != Some("controller_zone")
            || !map["query"].is_null()
            || !map["counter_name"].is_null()
            || exact_bool(&map["exclude_source"], "quantity.exclude_source").ok() != Some(false)
            || exact_bool(
                &map["exclude_attached_object"],
                "quantity.exclude_attached_object",
            )
            .ok()
                != Some(false)
            || !mana_colors_empty
            || !multiplier_identity
            || !offset_identity
        {
            return Err(LoweringError::native(
                "unsupported public object-count envelope",
            ));
        }
        let raw_terms = map["terms"]
            .as_array()
            .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
        if !(2..=8).contains(&raw_terms.len()) {
            return Err(LoweringError::native(
                "sum_quantities requires 2 to 8 additive terms",
            ));
        }
        let mut terms = Vec::with_capacity(raw_terms.len());
        for raw_term in raw_terms {
            let term = lower_public_query(raw_term, schema_version)?;
            if matches!(term.domain, QueryDomain::Sum { .. }) {
                return Err(LoweringError::native(
                    "sum_quantities cannot nest another sum_quantities term",
                ));
            }
            terms.push(term);
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::Sum { terms },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }
    if map.get("kind").and_then(Value::as_str) == Some("opponents_attacked_this_turn") {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "opponents_attacked_this_turn quantity requires schema version 6+",
            ));
        }
        if !has_exact_keys(map, &["kind", "schema_version"])
            || !is_version_one(&map["schema_version"])
        {
            return Err(LoweringError::native(
                "unsupported public object-count envelope",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }
    if let Some(scope_name) = map.get("scope").and_then(Value::as_str) {
        let reduction_name = map.get("reduction").and_then(Value::as_str);
        let null_query_scalar = match (scope_name, reduction_name) {
            ("opponent_poison_counters", Some("object_count")) => {
                Some((4u32, QueryDomain::OpponentPoisonCounters))
            }
            ("controller_life_total", Some("object_count")) => {
                Some((4u32, QueryDomain::ControllerLifeTotal))
            }
            ("players_at_or_below_half_starting_life", Some("object_count")) => {
                Some((4u32, QueryDomain::PlayersAtOrBelowHalfStartingLife))
            }
            ("controller_commander_cast_count", Some("object_count")) => {
                Some((8u32, QueryDomain::ControllerCommanderCastCount))
            }
            ("opponents_below_half_starting_life", Some("object_count")) => {
                Some((4u32, QueryDomain::OpponentsBelowHalfStartingLife))
            }
            ("controller_turn_life_loss", Some("object_count")) => Some((
                4u32,
                QueryDomain::TurnHistory(TurnMetric::LifeLost {
                    scope: ZoneScope::Controller,
                }),
            )),
            ("controller_transformed_permanents", Some("object_count")) => {
                Some((4u32, QueryDomain::ControllerTransformedPermanents))
            }
            ("controlled_creature_auras", Some("object_count")) => {
                Some((4u32, QueryDomain::ControlledCreatureAuras))
            }
            ("controller_unspent_mana" | "controller_green_mana", Some("object_count")) => {
                Some((4u32, QueryDomain::ControllerUnspentMana))
            }
            ("linked_opponent_hand", Some("object_count")) => {
                Some((9u32, QueryDomain::LinkedOpponentHand))
            }
            ("attached_object", Some("total_counters")) => {
                Some((4u32, QueryDomain::AttachedObjectTotalCounters))
            }
            ("attached_object", Some("maximum_mana_value")) => {
                Some((4u32, QueryDomain::AttachedObjectManaValue))
            }
            ("owned_commanders", Some("maximum_mana_value")) => {
                Some((4u32, QueryDomain::OwnedCommandersMaxManaValue))
            }
            _ => None,
        };
        let is_reserved_null_scope = matches!(
            scope_name,
            "opponent_poison_counters"
                | "controller_life_total"
                | "players_at_or_below_half_starting_life"
                | "controller_commander_cast_count"
                | "opponents_below_half_starting_life"
                | "controller_turn_life_loss"
                | "controller_transformed_permanents"
                | "controlled_creature_auras"
                | "controller_green_mana"
                | "controller_unspent_mana"
                | "linked_opponent_hand"
                | "owned_commanders"
        ) || (scope_name == "attached_object"
            && map.get("query").is_some_and(Value::is_null));
        if is_reserved_null_scope {
            let Some((expected_version, domain)) = null_query_scalar else {
                return Err(LoweringError::native(
                    "unsupported public object-count envelope",
                ));
            };
            if schema_version < 6 {
                return Err(LoweringError::native(format!(
                    "{scope_name} quantity requires schema version 6+"
                )));
            }
            let envelope_version = map
                .get("schema_version")
                .and_then(|v| exact_u32(v, "quantity.schema_version").ok());
            // Accept both full envelopes and envelopes whose identity arithmetic
            // keys were stripped by `lower_public_amount`.
            let valid_keys = has_exact_keys_plus(map, COUNT_KEYS, DEVOTION_EXTRA_KEYS)
                || has_exact_keys_plus(map, COUNT_KEYS, V2_STRIPPED_EXTRA_KEYS);
            let mana_colors_empty = matches!(
                map.get("mana_colors"),
                Some(Value::Array(items)) if items.is_empty()
            );
            let multiplier_identity = match map.get("multiplier") {
                None | Some(Value::Null) => true,
                Some(v) => is_exact_one(v),
            };
            let offset_identity = match map.get("offset") {
                None | Some(Value::Null) => true,
                Some(v) => exact_i32(v, "quantity.offset").ok() == Some(0),
            };
            if !valid_keys
                || envelope_version != Some(expected_version)
                || !map["query"].is_null()
                || !map["counter_name"].is_null()
                || exact_bool(&map["exclude_source"], "quantity.exclude_source").ok()
                    != Some(false)
                || exact_bool(
                    &map["exclude_attached_object"],
                    "quantity.exclude_attached_object",
                )
                .ok()
                    != Some(false)
                || !mana_colors_empty
                || !multiplier_identity
                || !offset_identity
            {
                return Err(LoweringError::native(
                    "unsupported public object-count envelope",
                ));
            }
            let predicate = if scope_name == "controller_green_mana" {
                ObjectPredicate { colors_all: vec![ManaColor::Green], ..ObjectPredicate::default() }
            } else { ObjectPredicate::default() };
            let quantity = QueryQuantity { domain, predicate, reduction: QueryReduction::Count };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            return Ok(quantity);
        }
    }

    let has_reduction_key = map.contains_key("reduction");
    let envelope_version = map
        .get("schema_version")
        .and_then(|v| exact_u32(v, "quantity.schema_version").ok());
    let is_v1_shape = envelope_version == Some(1)
        && if has_reduction_key && schema_version >= 6 {
            has_exact_keys_plus(map, COUNT_KEYS, &["reduction"])
        } else {
            has_exact_keys(map, COUNT_KEYS)
        };
    let is_v7_literal_shape = schema_version >= 6
        && envelope_version == Some(7)
        && (has_exact_keys_plus(map, COUNT_KEYS, V7_LITERAL_NAME_EXTRA_KEYS)
            || has_exact_keys_plus(map, COUNT_KEYS, V7_LITERAL_NAME_STRIPPED_EXTRA_KEYS));
    let is_v2_shape = (schema_version >= 6
        && matches!(envelope_version, Some(2 | 5 | 6))
        && (has_exact_keys_plus(map, COUNT_KEYS, DEVOTION_EXTRA_KEYS)
            || has_exact_keys_plus(map, COUNT_KEYS, V2_STRIPPED_EXTRA_KEYS)))
        || is_v7_literal_shape;
    if is_v2_shape {
        let mana_colors_empty = match &map["mana_colors"] {
            Value::Null => true,
            Value::Array(items) => items.is_empty(),
            _ => false,
        };
        let multiplier_identity = match map.get("multiplier") {
            None | Some(Value::Null) => true,
            Some(v) => is_exact_one(v),
        };
        let offset_identity = match map.get("offset") {
            None | Some(Value::Null) => true,
            Some(v) => exact_i32(v, "quantity.offset").ok() == Some(0),
        };
        if !mana_colors_empty || !multiplier_identity || !offset_identity {
            return Err(LoweringError::native(
                "unsupported public object-count envelope",
            ));
        }
    }
    let is_named_counter_total =
        schema_version >= 6 && map.get("reduction").and_then(Value::as_str) == Some("named_counter_total");
    let counter_field_ok = if is_named_counter_total {
        is_v2_shape && map.get("counter_name").is_some_and(Value::is_string)
    } else {
        map.get("counter_name").is_some_and(Value::is_null)
    };
    if !(is_v1_shape || is_v2_shape)
        || !counter_field_ok
        || exact_bool(
            &map["exclude_attached_object"],
            "quantity.exclude_attached_object",
        )
        .ok()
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
    let literal_name = if is_v7_literal_shape {
        match map.get("literal_name") {
            None | Some(Value::Null) => None,
            Some(value) => {
                let name = exact_str(value, "quantity.literal_name")?;
                if name.is_empty()
                    || name.trim() != name
                    || name.contains('\n')
                    || name.contains('\r')
                {
                    return Err(LoweringError::native(
                        "quantity `literal_name` requires a nonempty trimmed single-line string",
                    ));
                }
                Some(name.to_string())
            }
        }
    } else {
        None
    };
    let apply_literal_name = |predicate: &mut ObjectPredicate| -> LoweringResult<()> {
        if let Some(ref name) = literal_name {
            if let Some(existing) = predicate.literal_name.as_deref()
                && existing != name.as_str()
            {
                return Err(LoweringError::native(
                    "conflicting literal_name on quantity and object predicate",
                ));
            }
            predicate.literal_name = Some(name.clone());
        }
        Ok(())
    };

    // Domain (distinct basic land types among controlled/opponent/all lands).
    if matches!(
        raw_reduction,
        Some("basic_land_types" | "distinct_basic_land_types" | "domain")
    ) {
        if schema_version < 6 || exclude_source || literal_name.is_some() {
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
        Some("named_counter_total") if is_named_counter_total => {
            let counter_name = exact_str(&map["counter_name"], "quantity.counter_name")?;
            let counter = lower_counter_kind(counter_name, schema_version)?;
            QueryReduction::NamedCounterTotal(counter)
        }
        Some(name) => parse_query_reduction(name, schema_version)?,
    };

    if schema_version >= 6 && envelope_version == Some(5)
        && scope_name == "controller_zone" && !exclude_source && literal_name.is_none()
        && raw_reduction == Some("object_count")
        && raw_query.get("zones") == Some(&serde_json::json!(["exile", "graveyard"]))
    {
        // Only public faces in exile count. Keep the same owner scope and
        // type union in both disjoint zones; arithmetic belongs to the sum.
        let mut terms = Vec::new();
        for (name, zone, domain) in [
            ("exile", Zone::Exile, QueryDomain::Exile { scope: ZoneScope::Controller }),
            ("graveyard", Zone::Graveyard, QueryDomain::Graveyard { scope: ZoneScope::Controller }),
        ] {
            let mut raw = raw_query.clone();
            raw["zones"] = serde_json::json!([name]);
            let predicate = lower_quantity_predicate_in_zone(&raw, zone, None, Some(false), schema_version, true)?;
            let expected = ObjectPredicate {
                zones: vec![zone], token: Some(false),
                types_any: vec![CardType::Instant, CardType::Sorcery],
                ..Default::default()
            };
            if predicate != expected {
                return Err(LoweringError::native("unsupported public two-zone collection"));
            }
            terms.push(QueryQuantity { domain, predicate, reduction: QueryReduction::Count });
        }
        let quantity = QueryQuantity { domain: QueryDomain::Sum { terms },
            predicate: ObjectPredicate::default(), reduction: QueryReduction::Count };
        quantity.validate().map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(quantity);
    }
    if scope_name == "controller_opponent_count" {
        if schema_version < 6
            || !raw_query.is_null()
            || exclude_source
            || literal_name.is_some()
            || reduction != QueryReduction::Count
        {
            return Err(LoweringError::native(
                "controller_opponent_count requires schema version 6+ with null query, no source exclusion, and object_count reduction",
            ));
        }
        let quantity = QueryQuantity {
            domain: QueryDomain::OpponentCount,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        quantity
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(quantity);
    }

    if query_has_single_zone(raw_query, "hand") {
        if schema_version >= 4
            && scope_name == "controller_zone"
            && !exclude_source
            && literal_name.is_none()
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
        if is_named_counter_total {
            return Err(LoweringError::native(
                "named_counter_total requires a battlefield query",
            ));
        }
        if schema_version < 6 {
            return Err(LoweringError::native(
                "private hand quantity requires an unfiltered controller hand count",
            ));
        }
        let scope = parse_zone_scope(scope_name)?;
        let mut predicate = lower_quantity_predicate_in_zone(
            raw_query,
            Zone::Hand,
            None,
            Some(exclude_source),
            schema_version,
            schema_version >= 6,
        )?;
        apply_literal_name(&mut predicate)?;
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
        if is_named_counter_total {
            return Err(LoweringError::native(
                "named_counter_total requires a battlefield query",
            ));
        }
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
        let mut predicate = lower_quantity_predicate_in_zone(
            raw_query,
            zone,
            None,
            Some(exclude_source),
            schema_version,
            schema_version >= 6,
        )?;
        apply_literal_name(&mut predicate)?;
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
        "opponent_zone" | "opponent_zones" if schema_version >= 6 => {
            (QueryDomain::Battlefield, Some(ControllerRelation::Opponent))
        }
        "attached_to_source" => {
            if exclude_source || is_named_counter_total {
                return Err(LoweringError::native(
                    "unrepresented source exclusion or counter total in an attached count",
                ));
            }
            (QueryDomain::AttachedToSource, None)
        }
        _ => {
            return Err(LoweringError::native(
                "unrepresented public quantity domain",
            ));
        }
    };
    let mut predicate = lower_quantity_predicate(
        raw_query,
        controller,
        Some(exclude_source),
        schema_version,
        false,
    )?;
    apply_literal_name(&mut predicate)?;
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

/// A v2 distinct mana value count is defined on a closed set of public
/// collections. Graveyard membership follows the player, not card control.
fn distinct_mana_values(query: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let (zone, domain, controller) = match single_zone_name(query) {
        Some("battlefield") => (
            Zone::Battlefield,
            QueryDomain::Battlefield,
            ControllerRelation::ContextController,
        ),
        Some("graveyard") => (
            Zone::Graveyard,
            QueryDomain::Graveyard { scope: ZoneScope::Controller },
            ControllerRelation::Any,
        ),
        _ => return Err(LoweringError::native("distinct mana values require a public zone")),
    };
    let predicate = lower_quantity_predicate_in_zone(
        query, zone, Some(controller), Some(false), schema_version, true,
    )?;
    let mut expected = ObjectPredicate {
        zones: vec![zone],
        controller,
        ..ObjectPredicate::default()
    };
    if zone == Zone::Battlefield {
        expected.types_none = vec![CardType::Land];
    } else {
        expected.token = Some(false);
        if predicate.types_none == [CardType::Land] {
            expected.types_none = vec![CardType::Land];
        } else if predicate.types_any == [CardType::Instant, CardType::Sorcery] {
            expected.types_any = predicate.types_any.clone();
        }
    }
    if predicate != expected {
        return Err(LoweringError::native("unsupported distinct mana value collection"));
    }
    let quantity = QueryQuantity {
        domain,
        predicate,
        reduction: QueryReduction::DistinctManaValues,
    };
    quantity.validate().map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(quantity)
}

pub(super) fn lower_stat_reduction(
    raw: &Value,
    reduction_name: &str,
    schema_version: u16,
) -> LoweringResult<QueryQuantity> {
    let unsupported = || LoweringError::native("unrepresented public characteristic reduction");
    let map = raw.as_object().ok_or_else(unsupported)?;
    if !has_exact_keys(map, STAT_REDUCTION_KEYS)
        || exact_str(&map["reduction"], "aggregate.reduction")? != reduction_name
    {
        return Err(unsupported());
    }
    let version = exact_u32(&map["schema_version"], "aggregate.schema_version")?;
    let characteristic = exact_str(&map["characteristic"], "aggregate.characteristic")?;
    let relation = exact_str(&map["controller_relation"], "aggregate.controller_relation")?;
    if (version, relation, reduction_name, characteristic)
        == (7, "source_controller", "maximum", "power_or_toughness") && schema_version >= 6
    {
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], ..Default::default()
        };
        let predicate = lower_quantity_predicate(&map["query"], Some(ControllerRelation::ContextController),
            Some(false), schema_version, false)?;
        if predicate != expected {
            return Err(unsupported());
        }
        return Ok(QueryQuantity { domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate { exclude_source: true, ..predicate },
            reduction: QueryReduction::MaximumPowerOrToughness,
        });
    }
    let controller = match (version, relation, reduction_name, characteristic) {
        (1, "source_controller", "maximum" | "minimum" | "sum", _) => {
            ControllerRelation::ContextController
        }
        (1, "source_opponents", "maximum", "power") if schema_version >= 6 => {
            ControllerRelation::Opponent
        }
        (2, "source_controller", "distinct_count", "mana_value") if schema_version >= 6 => {
            return distinct_mana_values(&map["query"], schema_version);
        }
        (2, "source_controller", "distinct_count", "power")
        | (5, "source_controller", "maximum", "toughness")
        | (7, "source_controller", "maximum", "power") if schema_version >= 6 => {
            ControllerRelation::ContextController
        }
        _ => return Err(unsupported()),
    };
    let stat = parse_effective_stat(&map["characteristic"])?;
    let reduction = match reduction_name {
        "maximum" => QueryReduction::Maximum(stat),
        "sum" => QueryReduction::Sum(stat),
        "minimum" if schema_version >= 6 => QueryReduction::Minimum(stat),
        "distinct_count" if schema_version >= 6 => QueryReduction::Distinct(stat),
        _ => {
            return Err(LoweringError::native(
                "unrepresented public characteristic reduction",
            ));
        }
    };
    let exclude_source = matches!(version, 5 | 7);
    let mut predicate = lower_quantity_predicate(
        &map["query"],
        Some(controller),
        if version == 1 { None } else { Some(false) },
        schema_version,
        false,
    )?;
    if version != 1 || controller == ControllerRelation::Opponent {
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Creature],
            tapped: (controller == ControllerRelation::Opponent).then_some(true),
            ..ObjectPredicate::default()
        };
        if predicate != expected {
            return Err(unsupported());
        }
    }
    // A kindred noncreature can share the subtype, but it has no power
    // characteristic. The greatest-power cohort is therefore creatures.
    if schema_version >= 6 && version == 1 && controller == ControllerRelation::ContextController
        && matches!(reduction, QueryReduction::Maximum(EffectiveStat::Power))
        && predicate.types_all.is_empty() && predicate.types_any.is_empty()
        && predicate.types_none.is_empty() && predicate.subtypes_all.len() == 1
        && predicate.subtypes_any.is_empty()
        && _np_rules_native::game::artifacts::quantity::is_valid_player_maximum_subtype(
            &predicate.subtypes_all[0],
        )
    {
        predicate.types_all.push(CardType::Creature);
    }
    let predicate = ObjectPredicate {
        exclude_source: exclude_source || predicate.exclude_source,
        ..predicate
    };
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

#[cfg(test)]
#[test]
fn greatest_power_of_a_creature_subtype_uses_only_objects_with_power() {
    let raw = serde_json::json!({"characteristic":"power","controller_relation":"source_controller","query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":["giant"],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"reduction":"maximum","schema_version":1});
    let result = lower_stat_reduction(&raw, "maximum", 6).unwrap();
    assert_eq!(result.predicate.types_all, [CardType::Creature]);
    assert_eq!(result.predicate.subtypes_all, ["giant"]);
    assert_eq!(result.reduction, QueryReduction::Maximum(EffectiveStat::Power));

    let mut bare = raw;
    bare["query"]["subtypes_all"] = serde_json::json!([]);
    assert!(lower_stat_reduction(&bare, "maximum", 6).is_err());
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

fn missing_w8_scalar_amount_error(
    spec: &crate::lowering::quantities::scalar::W8ScalarAmountSpec,
) -> LoweringError {
    use crate::lowering::quantities::scalar::W8ScalarAmountOrigin;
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
pub(super) enum PaidObjectProvider {
    SpellAdditionalSacrifice,
    ActivationSacrifice,
}

/// Verified unique paid-object sacrifice slot tagged with its cost provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum PaidObjectSlot {
    SpellAdditionalSacrifice(CostSlotId),
    ActivationSacrifice(CostSlotId),
}

impl PaidObjectSlot {
    pub(super) const fn slot(self) -> CostSlotId {
        match self {
            Self::SpellAdditionalSacrifice(slot) | Self::ActivationSacrifice(slot) => slot,
        }
    }

    pub(super) const fn provider(self) -> PaidObjectProvider {
        match self {
            Self::SpellAdditionalSacrifice(_) => PaidObjectProvider::SpellAdditionalSacrifice,
            Self::ActivationSacrifice(_) => PaidObjectProvider::ActivationSacrifice,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum PaidSlotBinding {
    Verified(PaidObjectSlot),
    // Temporary compatibility wrapper for unmigrated callers of
    // `lower_amount_with_bindings`; still rejects `CostSlotId::SOURCE`.
    Legacy(CostSlotId),
}

fn is_battlefield_zone_predicate(pred: &Map<String, Value>) -> bool {
    pred.get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some("battlefield"))
}

fn checked_paid_slot_index(idx: usize) -> LoweringResult<CostSlotId> {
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
pub(super) fn resolve_paid_sacrifice_slot(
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

fn require_paid_slot(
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
fn lower_counted_history(raw: &Value, coefficient: i32) -> LoweringResult<TurnMetric> {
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
                if !_np_rules_native::game::artifacts::quantity::is_valid_player_maximum_subtype(subtype) {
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
                if !_np_rules_native::game::artifacts::quantity::is_valid_player_maximum_subtype(subtype) {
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

fn lower_scalar_amount(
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
        _ if schema_version >= 6 && crate::lowering::quantities::scalar::is_w8_scalar_amount(map) => {
            let spec = crate::lowering::quantities::scalar::lower_w8_scalar_amount(raw, map, schema_version)?;
            match spec.origin {
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::TargetCharacteristic {
                    characteristic,
                } => AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic,
                }),
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::EventObjectCharacteristic {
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
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::TargetPlayerHandCount => {
                    AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot: 0 })
                }
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::SourceTotalCounterCount => {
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
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::CastManaColorCount => {
                    AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
                }
                crate::lowering::quantities::scalar::W8ScalarAmountOrigin::ControllerSpeed => {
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

fn lower_adjusted_amount(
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
pub(super) fn is_named_graveyard_batch(amount: &AmountExpr) -> bool {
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

/// Only exact spell operands consume the spell price. All other kinds stay
/// with their existing source, event or activation providers.
pub(super) fn spell_creature_stat(
    ctx: &super::context::LoweringContext<'_>,
    raw: &Value,
    coefficient: i32,
) -> LoweringResult<Option<AmountExpr>> {
    if raw.get("origin").and_then(Value::as_str) != Some("paid_sacrifice_creature_stat") {
        return Ok(None);
    }
    if raw.get("kind").and_then(Value::as_str) != Some("scalar_effect_amount")
        || raw.get("coefficient").and_then(Value::as_i64) != Some(i64::from(coefficient))
    {
        return Err(LoweringError::native("unexpected spell creature stat expression"));
    }
    lower_amount_with_paid_object(raw, Some(verified_spell_creature_slot(ctx)?), None, ctx.schema_version)
        .map(Some)
}

/// Only the exact v12 descriptor can read a sacrificed object's mana value.
/// The payment provider and unique slot are authenticated before lowering.
pub(super) fn paid_sacrifice_mana_value(
    ctx: &super::context::LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<Option<AmountExpr>> {
    use _np_rules_native::game::artifacts::cost::ObjectCost;
    if raw.get("origin").and_then(Value::as_str) != Some("paid_sacrifice_mana_value") {
        return Ok(None);
    }
    let invalid = || LoweringError::native("invalid paid mana value binding");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !ability.has_capability("quantity_expression.paid_sacrifice_mana_value")
        || !ability.has_capability("quantity_expression.scalar_effect_amount")
        || raw != &serde_json::json!({
            "schema_version": 12, "kind": "scalar_effect_amount", "coefficient": 1,
            "binding_id": null, "history_fact": null, "origin": "paid_sacrifice_mana_value",
            "characteristic": "mana_value"
        })
    {
        return Err(invalid());
    }
    let slot = if super::context::is_spell_source(ctx)
        && ability.has_capability("casting.additional_cost.fixed_sacrifice")
    {
        let verified = resolve_paid_sacrifice_slot(
            ability.cost_schema.as_ref(), PaidObjectProvider::SpellAdditionalSacrifice,
        )?;
        let cost = super::costs::lower_spell_cost(ctx, ability)?.ok_or_else(invalid)?;
        match cost.object(verified.slot()) {
            Some(ObjectCost::Sacrifice { .. }) => {}
            Some(ObjectCost::Selected { term }) if term.is_sacrifice() && term.count == 1 => {}
            _ => return Err(invalid()),
        }
        verified.slot()
    } else if ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("activation.selected_zone_change.fixed")
    {
        paid_object_activation::resolve_verified_activation_paid_slot(ctx)?.slot()
    } else {
        return Err(invalid());
    };
    Ok(Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
        slot, characteristic: PaidObjectCharacteristic::ManaValue,
    })))
}

/// A paid creature stat must refer to the same single sacrifice in the
/// descriptor and the compiled spell price. Never infer a slot from order alone.
fn verified_spell_creature_slot(
    ctx: &super::context::LoweringContext<'_>,
) -> LoweringResult<PaidObjectSlot> {
    use _np_rules_native::game::artifacts::cost::ObjectCost;

    let invalid = || LoweringError::native("paid creature stat requires a verified spell sacrifice");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !super::context::is_spell_source(ctx)
        || !ability.has_capability("casting.additional_cost.fixed_sacrifice")
        || !ability.has_capability("quantity_expression.paid_sacrifice_creature_stat")
    {
        return Err(invalid());
    }
    let slot = resolve_paid_sacrifice_slot(
        ability.cost_schema.as_ref(),
        PaidObjectProvider::SpellAdditionalSacrifice,
    )?;
    let cost = super::costs::lower_spell_cost(ctx, ability)?.ok_or_else(invalid)?;
    let predicate = match cost.object(slot.slot()) {
        Some(ObjectCost::Sacrifice { predicate }) => predicate,
        Some(ObjectCost::Selected { term }) if term.is_sacrifice() && term.count == 1 => {
            term.predicate.as_ref().ok_or_else(invalid)?
        }
        _ => return Err(invalid()),
    };
    if predicate.zones != [Zone::Battlefield]
        || !(predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any == [CardType::Creature])
    {
        return Err(invalid());
    }
    Ok(slot)
}

/// Lower one exact amount operand with a provider-typed paid-object sacrifice slot.
pub(super) fn lower_amount_with_paid_object(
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

pub(super) fn lower_amount_with_bindings(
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

fn lower_amount_with_slot_binding(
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

fn lower_player_battlefield_count(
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

fn lower_per_opponent_life_loss(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    use _np_rules_native::game::artifacts::quantity::OpponentLifeLoss;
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

pub(crate) fn validate_target_player_count(
    ctx: &super::context::LoweringContext<'_>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    amount: &AmountExpr,
) -> LoweringResult<()> {
    use _np_rules_native::game::artifacts::TargetRequirement;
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
pub(crate) fn require_source_entry_x(ctx: &super::context::LoweringContext<'_>) -> LoweringResult<()> {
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
pub(super) fn lower_largest_creature_type_group_amount(
    ctx: &crate::lowering::context::LoweringContext<'_>, raw: &Value,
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
    if ctx.schema_version < 6 || !crate::lowering::context::is_event_zone(ctx, "permanent.enter.self", "battlefield")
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
/// `_np_rules_native::game::artifacts::instruction::CounterKind`, enforcing schema version gates.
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

fn enchanted_condition(subject: ConditionSubject) -> LoweringResult<PublicCondition> {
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

fn is_enchanted_only_battlefield_query(raw: &Value) -> bool {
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

fn lower_v6_public_fact_condition(map: &Map<String, Value>) -> LoweringResult<PublicCondition> {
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

fn lower_history_count_condition(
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

fn lower_w8_public_condition(
    spec: crate::lowering::predicates::public_state::W8PublicConditionSpec,
) -> LoweringResult<PublicCondition> {
    use crate::lowering::predicates::public_state::{CreatureExcludeRef, NumericCharacteristicKind, NumericComparison as W8NumericComparison, PowerAggregateReduction as W8PowerAggregateReduction, W8PublicConditionSpec};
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

fn lower_public_condition_depth(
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
                    == Some(crate::lowering::predicates::public_state::FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN)
                && crate::lowering::predicates::public_state::is_mapped_public_condition(raw)
            {
                return crate::lowering::predicates::public_state::lower_mapped_public_condition(schema_version, raw);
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
        if crate::lowering::predicates::public_state::is_mapped_public_condition(raw) {
            return crate::lowering::predicates::public_state::lower_mapped_public_condition(schema_version, raw);
        }
        let is_w8_pub_cond = match map.get("kind").and_then(Value::as_str) {
            Some(
                crate::lowering::predicates::public_state::KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS
                | crate::lowering::predicates::public_state::KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST
                | crate::lowering::predicates::public_state::KIND_CONTROLLER_MAX_SPEED
                | crate::lowering::predicates::public_state::KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT,
            ) => true,
            Some(crate::lowering::predicates::public_state::KIND_PUBLIC_FACT_AT_LEAST) => {
                map.get("fact").and_then(Value::as_str)
                    == Some(crate::lowering::predicates::public_state::FACT_PERMANENT_COLOR_IS_MOST_COMMON)
            }
            _ => false,
        };
        if is_w8_pub_cond {
            let spec = crate::lowering::predicates::public_state::parse_w8_public_condition(schema_version, raw)?;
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

pub(super) fn lower_public_condition_ext(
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

#[cfg(test)]
mod tests {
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
    fn paid_mana_value_needs_a_single_typed_additional_price() {
        use crate::lowering::context::LoweringContext;
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
        let rec = CardRecord { layout:"normal".into(), type_line:"Instant".into(), ..Default::default() };
        let mut prog = CardProgram {
            faces: vec![FaceIR { face_id:"front".into(), type_line:"Instant".into(),
                mana_cost:Some("{1}{B}".into()), ..Default::default() }],
            abilities: vec![AbilityIR {
                key:"spell:front".into(), ability_id:"spell:front".into(),
                face_id:Some("front".into()), event:"resolve".into(),
                active_zone:"stack".into(), trust_level:"trusted".into(),
                capability_dependencies:vec!["casting.additional_cost.fixed_sacrifice".into(),
                    "quantity_expression.paid_sacrifice_mana_value".into(),
                    "quantity_expression.scalar_effect_amount".into()],
                cost_schema:Some(json!({"additional_costs":[{
                    "schema_version":1,"kind":"sacrifice","count":1,"choice_field":"sacrifice_cards",
                    "predicate":{"zones":["battlefield"],"controller":"$actor",
                        "known_to_actor":true,"types_any":["artifact","creature"]}
                }]})), ..Default::default()
            }], ..Default::default()
        };
        let mut raw = json!({"kind":"scalar_effect_amount","origin":"paid_sacrifice_mana_value",
            "schema_version":12,"characteristic":"mana_value","history_fact":null,
            "binding_id":null,"coefficient":1});
        let lower = |program: &CardProgram, raw: &Value, version| {
            let ctx = LoweringContext::new(&rec, program, version).for_ability(&program.abilities[0]).unwrap();
            paid_sacrifice_mana_value(&ctx, raw)
        };
        assert!(matches!(lower(&prog, &raw, 6).unwrap(),
            Some(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot:CostSlotId(0),characteristic:PaidObjectCharacteristic::ManaValue
            }))));
        assert!(lower(&prog, &raw, 5).is_err());
        raw["coefficient"] = json!(-1);
        assert!(lower(&prog, &raw, 6).is_err());
        raw["coefficient"] = json!(1);
        prog.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]["count"] = json!(2);
        assert!(lower(&prog, &raw, 6).is_err());
    }

    #[test]
    fn spell_creature_stat_requires_verified_single_creature_sacrifice() {
        use crate::lowering::context::LoweringContext;
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

        let rec = CardRecord {
            layout: "normal".into(),
            type_line: "Sorcery".into(),
            ..CardRecord::default()
        };
        let mut program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(), type_line: "Sorcery".into(),
                mana_cost: Some("{1}{G}".into()), ..FaceIR::default()
            }],
            abilities: vec![AbilityIR {
                key: "spell:front".into(), ability_id: "spell:front".into(),
                face_id: Some("front".into()), event: "resolve".into(),
                active_zone: "stack".into(), trust_level: "trusted".into(),
                capability_dependencies: vec![
                    "casting.additional_cost.fixed_sacrifice".into(),
                    "quantity_expression.paid_sacrifice_creature_stat".into(),
                ],
                cost_schema: Some(json!({
                    "additional_costs": [{
                        "schema_version": 1, "kind": "sacrifice", "count": 1,
                        "choice_field": "sacrifice_cards",
                        "predicate": {
                            "zones": ["battlefield"], "controller": "$actor",
                            "types_any": ["creature"], "known_to_actor": true
                        }
                    }]
                })),
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let raw = json!({
            "kind": "scalar_effect_amount", "schema_version": 9, "coefficient": 1,
            "origin": "paid_sacrifice_creature_stat", "characteristic": "power",
            "binding_id": null, "history_fact": null
        });
        let lower = |prog: &CardProgram, coefficient| {
            let ctx = LoweringContext::new(&rec, prog, 6).for_ability(&prog.abilities[0]).unwrap();
            spell_creature_stat(&ctx, &raw, coefficient)
        };
        assert!(matches!(lower(&program, 1).unwrap(), Some(AmountExpr::Captured(
            BoundAmountRef::PaidObject { slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::Power }
        ))));
        assert!(lower(&program, -1).is_err());
        program.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]
            ["predicate"]["types_any"] = json!(["artifact"]);
        assert!(lower(&program, 1).is_err());
        program.abilities[0].cost_schema = None;
        assert!(lower(&program, 1).is_err());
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
            _np_rules_native::game::artifacts::quantity::OpponentLifeLoss::PoisonThreshold {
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
}
