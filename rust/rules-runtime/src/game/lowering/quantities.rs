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
    AmountExpr, BoundAmountRef, ConditionSubject, EffectiveStat, ObjectRead, PublicCondition,
    QueryDomain, QueryQuantity, QueryReduction, counter_requires_v6,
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

/// Normalize a battlefield query predicate for quantities, folding a singleton
/// `subtypes_all` into `subtypes_any` when `subtypes_any` is empty.
fn lower_quantity_predicate(
    raw: &Value,
    controller: Option<ControllerRelation>,
    exclude_source: Option<bool>,
    schema_version: u16,
    allow_token: bool,
) -> LoweringResult<ObjectPredicate> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("quantity requires a canonical object query"))?;
    let owned;
    let target_value = if let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array)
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
        Some(&[Zone::Battlefield]),
        controller,
        exclude_source,
        schema_version,
        allow_token,
        false,
        false,
    )
}

fn lower_devotion(map: &Map<String, Value>, schema_version: u16) -> LoweringResult<QueryQuantity> {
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
        || !is_exact_one(&map["multiplier"])
        || exact_i32(&map["offset"], "devotion.offset").ok() != Some(0)
    {
        return Err(LoweringError::native(
            "devotion needs its exact single-color controller quantity",
        ));
    }
    let colors = map["mana_colors"].as_array().ok_or_else(|| {
        LoweringError::native("devotion requires a single-element mana_colors array")
    })?;
    if colors.len() != 1 {
        return Err(LoweringError::native(
            "devotion needs its exact single-color controller quantity",
        ));
    }
    let color_code = exact_str(&colors[0], "devotion.mana_colors[0]")?;
    let color = parse_color(color_code)?;
    if color == ManaColor::Colorless {
        return Err(LoweringError::native(
            "devotion requires one of W, U, B, R, or G",
        ));
    }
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
        domain: QueryDomain::ControllerDevotion(color),
        predicate,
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

/// Lower a stable public object-count or devotion quantity descriptor.
pub fn lower_public_query(raw: &Value, schema_version: u16) -> LoweringResult<QueryQuantity> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported public object-count envelope"))?;
    if map.get("reduction").and_then(Value::as_str) == Some("devotion") {
        return lower_devotion(map, schema_version);
    }
    if !has_exact_keys(map, COUNT_KEYS)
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
    let scope = exact_str(&map["scope"], "quantity.scope")?;
    let raw_query = &map["query"];

    if query_has_single_zone(raw_query, "hand") {
        if schema_version < 4 || scope != "controller_zone" || exclude_source {
            return Err(LoweringError::native(
                "private hand quantity requires an unfiltered controller hand count",
            ));
        }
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
        if predicate != unfiltered {
            return Err(LoweringError::native(
                "private hand quantity requires an unfiltered controller hand count",
            ));
        }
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

    if !query_has_single_zone(raw_query, "battlefield") {
        return Err(LoweringError::native(
            "public quantity requires exact battlefield input",
        ));
    }
    let (domain, controller) = match scope {
        "all_zones" => (QueryDomain::Battlefield, None),
        "controller_zone" => (
            QueryDomain::Battlefield,
            Some(ControllerRelation::ContextController),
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
        reduction: QueryReduction::Count,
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
    let valid_keys = match version {
        1 => has_exact_keys(map, &["coefficient", "kind", "quantity", "schema_version"]),
        2 => has_exact_keys(
            map,
            &["binding_id", "coefficient", "kind", "quantity", "schema_version"],
        ),
        _ => false,
    };
    if !valid_keys || !is_exact_one(&map["coefficient"]) {
        return Err(LoweringError::native(
            "public amount requires its exact coefficient and binding",
        ));
    }
    if version == 2 && amount_binding_id(raw)?.is_none() {
        return Err(LoweringError::native(
            "public amount requires its exact coefficient and binding",
        ));
    }
    let quantity = lower_public_query(&map["quantity"], schema_version)?;
    let attached = quantity.domain == QueryDomain::AttachedToSource;
    if attached && (version != 1 || quantity.predicate.power.is_some()) {
        return Err(LoweringError::native(
            "source attachment fallback requires a stable exact count",
        ));
    }
    Ok(AmountExpr::PublicQuery {
        quantity,
        read: if attached {
            ObjectRead::CurrentOrDeparture
        } else {
            ObjectRead::Current
        },
    })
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
    if !valid_keys || !is_exact_one(&map["coefficient"]) || !map["history_fact"].is_null() {
        return Err(LoweringError::native(
            "unsupported scalar amount fields or multiplier",
        ));
    }
    let version = exact_u32(&map["schema_version"], "scalar_amount.schema_version")?;
    let binding = amount_binding_id(raw)?;
    match (origin, version) {
        (Some("source_characteristic"), 1) if binding.is_some() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            Ok(AmountExpr::SourceStat {
                characteristic,
                read: ObjectRead::CurrentOrDeparture,
            })
        }
        (Some("paid_sacrifice_creature_stat"), 9) if binding.is_none() => {
            let characteristic = parse_effective_stat(&map["characteristic"])?;
            let slot = paid_slot.ok_or_else(|| {
                LoweringError::native(
                    "paid-object stat must bind a verified additional-cost slot",
                )
            })?;
            Ok(AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot,
                characteristic,
            }))
        }
        (Some("committed_cast_spell_mana_value"), 8)
            if map["characteristic"].as_str() == Some("mana_value") && binding.is_some() =>
        {
            Ok(AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue))
        }
        (Some("public_characteristic_aggregate"), 3)
            if map["characteristic"].is_null() && binding.is_some() =>
        {
            let quantity = lower_stat_reduction(&map["aggregate"], "maximum", schema_version)?;
            Ok(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            })
        }
        _ => Err(LoweringError::native(
            "unsupported scalar amount origin or authority",
        )),
    }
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

    if schema_version >= 4
        && has_exact_keys(map, COMMANDER_CONDITION_KEYS)
        && exact_u32(&map["schema_version"], "condition.schema_version").ok() == Some(4)
        && is_exact_one(&map["amount"])
        && map["counter_name"].is_null()
        && map["fact"].as_str() == Some("controller_controls_own_commander")
        && map["fact_parameter"].is_null()
        && map["kind"].as_str() == Some("public_fact_at_least")
        && map["predicate"].is_null()
        && map["quantity"].is_null()
    {
        return Ok(PublicCondition::ControllerControlsOwnCommander);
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
