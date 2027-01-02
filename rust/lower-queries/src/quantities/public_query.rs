//! Public query, devotion, live-battlefield, and stat-reduction lowering.

use super::*;

pub(super) const COUNT_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];

pub(super) const DEVOTION_EXTRA_KEYS: &[&str] = &["reduction", "mana_colors", "multiplier", "offset"];
pub(super) const V2_STRIPPED_EXTRA_KEYS: &[&str] = &["reduction", "mana_colors"];
pub(super) const V7_LITERAL_NAME_EXTRA_KEYS: &[&str] = &[
    "reduction",
    "mana_colors",
    "multiplier",
    "offset",
    "literal_name",
];
pub(super) const V7_LITERAL_NAME_STRIPPED_EXTRA_KEYS: &[&str] =
    &["reduction", "mana_colors", "literal_name"];

pub(super) const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

pub(super) const STAT_REDUCTION_KEYS: &[&str] = &[
    "characteristic",
    "controller_relation",
    "query",
    "reduction",
    "schema_version",
];

pub(super) const PUBLIC_CONDITION_V2_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

pub(super) const SOURCE_COUNTER_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];

pub(super) const HISTORY_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "history_query",
    "kind",
    "schema_version",
];

pub(super) const HISTORY_QUERY_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

pub(super) const COMPOUND_CONDITION_KEYS: &[&str] =
    &["amount", "counter_name", "kind", "schema_version", "terms"];

pub(super) const COMMANDER_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];


pub(super) fn has_exact_keys_plus(map: &Map<String, Value>, base: &[&str], extra: &[&str]) -> bool {
    map.len() == base.len() + extra.len()
        && base.iter().all(|key| map.contains_key(*key))
        && extra.iter().all(|key| map.contains_key(*key))
}

pub(super) fn is_exact_one(value: &Value) -> bool {
    is_version_one(value)
}

pub(super) fn validate_binding_id(binding: &str) -> bool {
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

pub fn amount_binding_id(value: &Value) -> LoweringResult<Option<&str>> {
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

pub(super) fn parse_effective_stat(value: &Value) -> LoweringResult<EffectiveStat> {
    match exact_str(value, "amount.characteristic")? {
        "power" => Ok(EffectiveStat::Power),
        "toughness" => Ok(EffectiveStat::Toughness),
        _ => Err(LoweringError::native(
            "characteristic must be \"power\" or \"toughness\"",
        )),
    }
}

pub(super) fn parse_zone_scope(scope: &str) -> LoweringResult<ZoneScope> {
    match scope {
        "controller_zone" | "controller" | "you" => Ok(ZoneScope::Controller),
        "opponent_zone" | "opponent_zones" | "opponent" | "opponents" => Ok(ZoneScope::Opponent),
        "all_zones" | "all_players" | "all" => Ok(ZoneScope::AllPlayers),
        _ => Err(LoweringError::native(format!(
            "unrepresented public quantity scope `{scope}`"
        ))),
    }
}

pub(super) fn parse_query_reduction(name: &str, schema_version: u16) -> LoweringResult<QueryReduction> {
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

pub(super) fn parse_turn_metric(name: &str, scope: ZoneScope) -> LoweringResult<TurnMetric> {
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

pub(super) fn parse_amount_arithmetic(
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

pub(super) fn wrap_amount_arithmetic(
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
pub(super) fn lower_quantity_predicate(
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

pub(super) fn lower_quantity_predicate_in_zone(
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

pub(super) fn lower_devotion_inner(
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

pub(super) fn lower_devotion(map: &Map<String, Value>, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let (quantity, _) = lower_devotion_inner(map, schema_version, false)?;
    Ok(quantity)
}

pub(super) fn lower_turn_history_query(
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

pub(super) fn query_has_single_zone(raw_query: &Value, expected: &str) -> bool {
    raw_query
        .as_object()
        .and_then(|map| map.get("zones"))
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some(expected))
}

pub(super) fn single_zone_name(raw_query: &Value) -> Option<&str> {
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

pub(super) const LIVE_BATTLEFIELD_KEYS: &[&str] = &[
    "controller_relation",
    "exclude_source",
    "kind",
    "query",
    "schema_version",
];

pub(super) fn lower_source_counter_query(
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

pub(super) fn lower_live_battlefield_quantity(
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
                owner:Some(np_card_program::artifacts::SeatRelation::ContextController),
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
pub(super) fn distinct_mana_values(query: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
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

pub fn lower_stat_reduction(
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
        && np_card_program::artifacts::quantity::is_valid_player_maximum_subtype(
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
pub(super) fn greatest_power_of_a_creature_subtype_uses_only_objects_with_power() {
    let raw = serde_json::json!({"characteristic":"power","controller_relation":"source_controller","query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":["giant"],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"reduction":"maximum","schema_version":1});
    let result = lower_stat_reduction(&raw, "maximum", 6).unwrap();
    assert_eq!(result.predicate.types_all, [CardType::Creature]);
    assert_eq!(result.predicate.subtypes_all, ["giant"]);
    assert_eq!(result.reduction, QueryReduction::Maximum(EffectiveStat::Power));

    let mut bare = raw;
    bare["query"]["subtypes_all"] = serde_json::json!([]);
    assert!(lower_stat_reduction(&bare, "maximum", 6).is_err());
}
