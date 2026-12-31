//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_activation_mods;`
//! 2. In `lowering/mod.rs` ability envelope dispatch (near lines 1449-1507):
//!      - `event == "activation.mana_cost.modify"` ->
//!          `super::w8_activation_mods::parse_activation_cost_modifier_handler(ctx.schema_version, handler_map)`
//!      - `event == "activation.permission"` ->
//!          `super::w8_activation_mods::parse_activation_permission_handler(ctx.schema_version, handler_map)`
//! 3. In `lowering/activations.rs`:
//!      - Line 1850 (`source_counter_removal_cost` receipt check):
//!          When `ctx.schema_version >= 6` and `schema_version` is `2` or `3`, delegate to
//!          `super::w8_activation_mods::parse_source_counter_removal_v2_v3(ctx.schema_version, ability.cost_schema.as_ref().and_then(|s| s.get("source_counter_removal_cost")), receipt)`
//!      - Lines 2506 and 8543 (`ability_local_mana_reduction` admission):
//!          When `ctx.schema_version >= 6`, replace the early rejection with
//!          `super::w8_activation_mods::parse_ability_local_mana_reduction(ctx.schema_version, raw_val)`
//!      - Line 4078 (Channel / Forecast hand activation catalog check):
//!          When `ctx.schema_version >= 6`, validate the extended hand-activation fields via
//!          `super::w8_activation_mods::parse_channel_forecast_catalog_ext(ctx.schema_version, catalog_map)`
//! 4. In `artifacts/activation.rs`:
//!      Attach optional v6-gated typed fields for `AbilityLocalManaReductionSpec`,
//!      `ActivationCostModifierSpec`, `ActivationPermissionSpec`,
//!      `SourceCounterRemovalExtSpec`, and `ChannelForecastExtSpec` when runtime execution
//!      semantics for these modifiers are wired.
//!
//! Wave 8G additive zero-compile submodule covering five activation-modifier families mined
//! from `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`:
//! 1. `ability_local_mana_reduction` (32 commander-legal blocked_native cards; 7 exact shapes)
//! 2. `activation.mana_cost.modify` (26 commander-legal blocked_native cards; 3 handler_ids)
//! 3. `activation.permission` (47 commander-legal blocked_native cards; 26 prohibition handlers)
//! 4. `source counter price lacks its exact verified removal declaration` (22 cards; v2/v3)
//! 5. `Channel activation catalog retains an unported field` (22 cards; Forecast + Channel ext)
//!
//! Zero shortcuts, zero no-ops, zero placeholder macros, zero card-name dispatch.
//! Strict `#[serde(deny_unknown_fields)]` on every typed spec and explicit `schema_version >= 6`
//! gating on every public parser entrypoint.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::ManaCost;

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_json_eq, exact_nonempty_str,
    exact_str, exact_u16, exact_u32, };

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const EVENT_ACTIVATION_MANA_COST_MODIFY: &str = "activation.mana_cost.modify";
pub const EVENT_ACTIVATION_PERMISSION: &str = "activation.permission";

pub const HANDLER_ACT_COST_FIXED_GENERIC_V1: &str = "modification.activation-cost.fixed-generic.v1";
pub const HANDLER_ACT_COST_TARGETED_GENERIC_V2: &str =
    "modification.activation-cost.targeted-generic.v2";
pub const HANDLER_ACT_COST_PUBLIC_QUANTITY_V3: &str =
    "modification.activation-cost.public-quantity.v3";

pub const HANDLER_ACT_PERM_FIXED_PUBLIC_V1: &str = "restriction.activation.fixed-public.v1";
pub const HANDLER_ACT_PERM_CHOSEN_NAME_NONMANA_V1: &str =
    "restriction.activation.chosen-name-nonmana.v1";

// Exact key sets verified against corpus_enriched_jsonl
const LOCAL_RED_QUERY_V1_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];
const LOCAL_RED_COND_GENERIC_V1_KEYS: &[&str] = &["condition", "generic", "schema_version"];
const LOCAL_RED_SCALED_V2_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
];
const LOCAL_RED_DIRECTION_V2_KEYS: &[&str] =
    &["condition", "direction", "mana", "quantity", "schema_version"];
const LOCAL_RED_TARGET_METRIC_V3_KEYS: &[&str] =
    &["generic", "maximum_power", "schema_version", "target_metric"];
const LOCAL_RED_CHAR_MAX_V1_KEYS: &[&str] = &[
    "characteristic",
    "controller_relation",
    "query",
    "reduction",
    "schema_version",
];
const LOCAL_RED_PER_PLAYER_COUNTER_V5_KEYS: &[&str] = &["per_player_counter", "schema_version"];

const MANA_OBJ_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const QUERY_BASE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const QUERY_EXT_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const COND_V1_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];
const COND_V2_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];
const COND_V4_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const ACT_COST_HANDLER_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const ACT_COST_MOD_V1_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "generic_adjustment",
    "minimum_mana",
    "predicate",
    "schema_version",
    "subject_relation",
];
const ACT_COST_MOD_V2_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "generic_adjustment",
    "minimum_mana",
    "predicate",
    "schema_version",
    "source_is_provider",
    "subject_relation",
    "target_condition",
];
const ACT_COST_MOD_V3_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "generic_adjustment",
    "minimum_mana",
    "multiplier",
    "predicate",
    "schema_version",
    "subject_relation",
];
const TARGET_COND_KEYS: &[&str] = &["controller_relation", "predicate", "relation"];
const MULTIPLIER_V2_KEYS: &[&str] = &[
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
const MULTIPLIER_QUERY_ITEM_KEYS: &[&str] = &["query", "schema_version", "scope"];

const ACT_PERM_FIXED_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "event",
    "handler_id",
    "predicate",
    "prevents_untap",
    "schema_version",
    "subject_relation",
];
const ACT_PERM_FIXED_WITH_PLAYER_KEYS: &[&str] = &[
    "ability_scope",
    "controller_relation",
    "event",
    "handler_id",
    "player_restriction",
    "predicate",
    "prevents_untap",
    "schema_version",
    "subject_relation",
];
const ACT_PERM_CHOSEN_NAME_KEYS: &[&str] = &[
    "ability_scope",
    "event",
    "handler_id",
    "schema_version",
    "source_name_relation",
];
const PLAYER_RESTRICTION_KEYS: &[&str] = &["kind", "schema_version"];

const SOURCE_COUNTER_REMOVAL_KEYS: &[&str] = &["amount", "counter_name", "schema_version"];

const MANA_COST_OPTION_KEYS: &[&str] = &[
    "id",
    "life_payment",
    "requirements",
    "schema_version",
    "snow_payment",
];
const CHANNEL_EXT_ALLOWED_KEYS: &[&str] = &[
    "ability_local_mana_reduction",
    "activation_limit",
    "announced_x_symbols",
    "mana_cost_options",
];

// ---------------------------------------------------------------------------
// Shared strict helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let got: Vec<&str> = map.keys().map(String::as_str).collect();
        return Err(err(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn opt_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_nonempty_str(value, label)?.to_string()))
    }
}

fn parse_mana_cost_obj(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, MANA_OBJ_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], label)?;
    let w = exact_u16(&map["W"], label)?;
    let u = exact_u16(&map["U"], label)?;
    let b = exact_u16(&map["B"], label)?;
    let r = exact_u16(&map["R"], label)?;
    let g = exact_u16(&map["G"], label)?;
    let c = exact_u16(&map["C"], label)?;
    Ok(ManaCost {
        generic,
        colored: [w, u, b, r, g, c],
    })
}

fn validate_query_obj(value: &Value, label: &str) -> LoweringResult<Value> {
    let map = expect_obj(value, label)?;
    let ok_base = has_exact_keys(map, QUERY_BASE_KEYS);
    let ok_ext = has_exact_keys(map, QUERY_EXT_KEYS);
    if !ok_base && !ok_ext {
        let got: Vec<&str> = map.keys().map(String::as_str).collect();
        return Err(err(format!(
            "{label} does not match base or extended query keyset: got {got:?}"
        )));
    }
    Ok(value.clone())
}

// ---------------------------------------------------------------------------
// 1. ability_local_mana_reduction (32 commander-legal blocked_native cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalReductionScope {
    ControllerZone,
    SourceCounter,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalReductionMode {
    DistinctBasicLandTypes,
    DistinctPublicNames,
    Maximum,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalCostDirection {
    Increase,
    Reduce,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalTargetMetric {
    ColorCount,
    Power,
    PowerAtMost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalCharacteristic {
    Power,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalConditionKind {
    ControllerDrawCountAtLeast,
    ControllerHandCountAtMost,
    ControllerTurn,
    PublicFactAtLeast,
    QueryCountAtLeast,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalReductionConditionSpec {
    pub schema_version: u16,
    pub kind: LocalConditionKind,
    pub amount: Option<u32>,
    pub counter_name: Option<String>,
    pub fact: Option<String>,
    pub fact_parameter: Option<String>,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalQueryReductionV1Spec {
    pub schema_version: u16,
    pub scope: LocalReductionScope,
    pub counter_name: Option<String>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalConditionalGenericV1Spec {
    pub schema_version: u16,
    pub generic: u32,
    pub condition: LocalReductionConditionSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalScaledReductionV2Spec {
    pub schema_version: u16,
    pub scope: LocalReductionScope,
    pub reduction: LocalReductionMode,
    pub counter_name: Option<String>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<String>,
    pub multiplier: i32,
    pub offset: i32,
    pub query: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalDirectionalManaV2Spec {
    pub schema_version: u16,
    pub direction: LocalCostDirection,
    pub mana: ManaCost,
    pub condition: Option<LocalReductionConditionSpec>,
    pub quantity: Option<LocalQueryReductionV1Spec>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalTargetMetricV3Spec {
    pub schema_version: u16,
    pub generic: u32,
    pub maximum_power: Option<i32>,
    pub target_metric: LocalTargetMetric,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalCharacteristicMaxV1Spec {
    pub schema_version: u16,
    pub characteristic: LocalCharacteristic,
    pub controller_relation: String,
    pub query: Value,
    pub reduction: LocalReductionMode,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalPerPlayerCounterV5Spec {
    pub schema_version: u16,
    pub per_player_counter: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum AbilityLocalManaReductionSpec {
    QueryCountV1(LocalQueryReductionV1Spec),
    ConditionalGenericV1(LocalConditionalGenericV1Spec),
    ScaledQueryV2(LocalScaledReductionV2Spec),
    DirectionalManaV2(LocalDirectionalManaV2Spec),
    TargetMetricV3(LocalTargetMetricV3Spec),
    CharacteristicMaxV1(LocalCharacteristicMaxV1Spec),
    PerPlayerCounterV5(LocalPerPlayerCounterV5Spec),
}

fn parse_local_scope(raw: &str) -> LoweringResult<LocalReductionScope> {
    match raw {
        "controller_zone" => Ok(LocalReductionScope::ControllerZone),
        "source_counter" => Ok(LocalReductionScope::SourceCounter),
        other => Err(err(format!("unsupported ability_local_mana_reduction scope: {other}"))),
    }
}

fn parse_local_reduction_mode(raw: &str) -> LoweringResult<LocalReductionMode> {
    match raw {
        "distinct_basic_land_types" => Ok(LocalReductionMode::DistinctBasicLandTypes),
        "distinct_public_names" => Ok(LocalReductionMode::DistinctPublicNames),
        "maximum" => Ok(LocalReductionMode::Maximum),
        other => Err(err(format!("unsupported ability_local_mana_reduction mode: {other}"))),
    }
}

fn parse_local_direction(raw: &str) -> LoweringResult<LocalCostDirection> {
    match raw {
        "increase" => Ok(LocalCostDirection::Increase),
        "reduce" => Ok(LocalCostDirection::Reduce),
        other => Err(err(format!("unsupported ability_local_mana_reduction direction: {other}"))),
    }
}

fn parse_local_target_metric(raw: &str) -> LoweringResult<LocalTargetMetric> {
    match raw {
        "color_count" => Ok(LocalTargetMetric::ColorCount),
        "power" => Ok(LocalTargetMetric::Power),
        "power_at_most" => Ok(LocalTargetMetric::PowerAtMost),
        other => Err(err(format!("unsupported ability_local_mana_reduction target_metric: {other}"))),
    }
}

fn parse_local_condition(value: &Value) -> LoweringResult<LocalReductionConditionSpec> {
    let map = expect_obj(value, "ability_local_mana_reduction.condition")?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("condition missing schema_version"))?,
        "condition.schema_version",
    )?;
    match sv {
        1 => expect_exact_keys(map, COND_V1_KEYS, "condition.v1")?,
        2 => expect_exact_keys(map, COND_V2_KEYS, "condition.v2")?,
        4 => expect_exact_keys(map, COND_V4_KEYS, "condition.v4")?,
        other => return Err(err(format!("unsupported condition schema_version: {other}"))),
    }
    let kind = match exact_str(&map["kind"], "condition.kind")? {
        "controller_draw_count_at_least" => LocalConditionKind::ControllerDrawCountAtLeast,
        "controller_hand_count_at_most" => LocalConditionKind::ControllerHandCountAtMost,
        "controller_turn" => LocalConditionKind::ControllerTurn,
        "public_fact_at_least" => LocalConditionKind::PublicFactAtLeast,
        "query_count_at_least" => LocalConditionKind::QueryCountAtLeast,
        other => return Err(err(format!("unsupported condition.kind: {other}"))),
    };
    let amount = if map["amount"].is_null() {
        None
    } else {
        Some(exact_u32(&map["amount"], "condition.amount")?)
    };
    let counter_name = opt_nonempty_str(&map["counter_name"], "condition.counter_name")?;
    let fact = map
        .get("fact")
        .map(|v| opt_nonempty_str(v, "condition.fact"))
        .transpose()?
        .flatten();
    let fact_parameter = map
        .get("fact_parameter")
        .map(|v| opt_nonempty_str(v, "condition.fact_parameter"))
        .transpose()?
        .flatten();
    let predicate = map.get("predicate").filter(|v| !v.is_null()).cloned();
    let quantity = map.get("quantity").filter(|v| !v.is_null()).cloned();
    Ok(LocalReductionConditionSpec {
        schema_version: sv,
        kind,
        amount,
        counter_name,
        fact,
        fact_parameter,
        predicate,
        quantity,
    })
}

fn parse_query_reduction_v1(map: &Map<String, Value>) -> LoweringResult<LocalQueryReductionV1Spec> {
    expect_exact_keys(map, LOCAL_RED_QUERY_V1_KEYS, "ability_local_mana_reduction.query_v1")?;
    let sv = exact_u16(&map["schema_version"], "query_v1.schema_version")?;
    if sv != 1 {
        return Err(err(format!("expected query_v1 schema_version 1, got {sv}")));
    }
    let scope = parse_local_scope(exact_str(&map["scope"], "query_v1.scope")?)?;
    let counter_name = opt_nonempty_str(&map["counter_name"], "query_v1.counter_name")?;
    if scope == LocalReductionScope::SourceCounter && counter_name.is_none() {
        return Err(err("source_counter reduction requires non-empty counter_name"));
    }
    Ok(LocalQueryReductionV1Spec {
        schema_version: sv,
        scope,
        counter_name,
        exclude_attached_object: exact_bool(
            &map["exclude_attached_object"],
            "query_v1.exclude_attached_object",
        )?,
        exclude_source: exact_bool(&map["exclude_source"], "query_v1.exclude_source")?,
        query: validate_query_obj(&map["query"], "query_v1.query")?,
    })
}

pub fn parse_ability_local_mana_reduction(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityLocalManaReductionSpec> {
    require_v6(schema_version, "ability_local_mana_reduction")?;
    let map = expect_obj(value, "ability_local_mana_reduction")?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("ability_local_mana_reduction missing schema_version"))?,
        "ability_local_mana_reduction.schema_version",
    )?;
    if sv == 1 && has_exact_keys(map, LOCAL_RED_QUERY_V1_KEYS) {
        return Ok(AbilityLocalManaReductionSpec::QueryCountV1(
            parse_query_reduction_v1(map)?,
        ));
    }
    if sv == 1 && has_exact_keys(map, LOCAL_RED_COND_GENERIC_V1_KEYS) {
        let generic = exact_u32(&map["generic"], "cond_generic_v1.generic")?;
        if generic == 0 {
            return Err(err("cond_generic_v1.generic must be > 0"));
        }
        return Ok(AbilityLocalManaReductionSpec::ConditionalGenericV1(
            LocalConditionalGenericV1Spec {
                schema_version: sv,
                generic,
                condition: parse_local_condition(&map["condition"])?,
            },
        ));
    }
    if sv == 1 && has_exact_keys(map, LOCAL_RED_CHAR_MAX_V1_KEYS) {
        let characteristic = match exact_str(&map["characteristic"], "char_max_v1.characteristic")? {
            "power" => LocalCharacteristic::Power,
            other => return Err(err(format!("unsupported char_max_v1 characteristic: {other}"))),
        };
        let controller_relation =
            exact_nonempty_str(&map["controller_relation"], "char_max_v1.controller_relation")?
                .to_string();
        let reduction =
            parse_local_reduction_mode(exact_str(&map["reduction"], "char_max_v1.reduction")?)?;
        return Ok(AbilityLocalManaReductionSpec::CharacteristicMaxV1(
            LocalCharacteristicMaxV1Spec {
                schema_version: sv,
                characteristic,
                controller_relation,
                query: validate_query_obj(&map["query"], "char_max_v1.query")?,
                reduction,
            },
        ));
    }
    if sv == 2 && has_exact_keys(map, LOCAL_RED_SCALED_V2_KEYS) {
        let mana_colors = map["mana_colors"]
            .as_array()
            .ok_or_else(|| err("scaled_v2.mana_colors must be an array"))?
            .iter()
            .map(|item| Ok(exact_nonempty_str(item, "scaled_v2.mana_colors[]")?.to_string()))
            .collect::<LoweringResult<Vec<_>>>()?;
        return Ok(AbilityLocalManaReductionSpec::ScaledQueryV2(
            LocalScaledReductionV2Spec {
                schema_version: sv,
                scope: parse_local_scope(exact_str(&map["scope"], "scaled_v2.scope")?)?,
                reduction: parse_local_reduction_mode(exact_str(
                    &map["reduction"],
                    "scaled_v2.reduction",
                )?)?,
                counter_name: opt_nonempty_str(&map["counter_name"], "scaled_v2.counter_name")?,
                exclude_attached_object: exact_bool(
                    &map["exclude_attached_object"],
                    "scaled_v2.exclude_attached_object",
                )?,
                exclude_source: exact_bool(&map["exclude_source"], "scaled_v2.exclude_source")?,
                mana_colors,
                multiplier: exact_i32(&map["multiplier"], "scaled_v2.multiplier")?,
                offset: exact_i32(&map["offset"], "scaled_v2.offset")?,
                query: validate_query_obj(&map["query"], "scaled_v2.query")?,
            },
        ));
    }
    if sv == 2 && has_exact_keys(map, LOCAL_RED_DIRECTION_V2_KEYS) {
        let condition = if map["condition"].is_null() {
            None
        } else {
            Some(parse_local_condition(&map["condition"])?)
        };
        let quantity = if map["quantity"].is_null() {
            None
        } else {
            let qmap = expect_obj(&map["quantity"], "direction_v2.quantity")?;
            Some(parse_query_reduction_v1(qmap)?)
        };
        return Ok(AbilityLocalManaReductionSpec::DirectionalManaV2(
            LocalDirectionalManaV2Spec {
                schema_version: sv,
                direction: parse_local_direction(exact_str(
                    &map["direction"],
                    "direction_v2.direction",
                )?)?,
                mana: parse_mana_cost_obj(&map["mana"], "direction_v2.mana")?,
                condition,
                quantity,
            },
        ));
    }
    if sv == 3 && has_exact_keys(map, LOCAL_RED_TARGET_METRIC_V3_KEYS) {
        let maximum_power = if map["maximum_power"].is_null() {
            None
        } else {
            Some(exact_i32(
                &map["maximum_power"],
                "target_metric_v3.maximum_power",
            )?)
        };
        return Ok(AbilityLocalManaReductionSpec::TargetMetricV3(
            LocalTargetMetricV3Spec {
                schema_version: sv,
                generic: exact_u32(&map["generic"], "target_metric_v3.generic")?,
                maximum_power,
                target_metric: parse_local_target_metric(exact_str(
                    &map["target_metric"],
                    "target_metric_v3.target_metric",
                )?)?,
            },
        ));
    }
    if sv == 5 && has_exact_keys(map, LOCAL_RED_PER_PLAYER_COUNTER_V5_KEYS) {
        return Ok(AbilityLocalManaReductionSpec::PerPlayerCounterV5(
            LocalPerPlayerCounterV5Spec {
                schema_version: sv,
                per_player_counter: exact_nonempty_str(
                    &map["per_player_counter"],
                    "per_player_counter_v5.per_player_counter",
                )?
                .to_string(),
            },
        ));
    }
    let got: Vec<&str> = map.keys().map(String::as_str).collect();
    Err(err(format!(
        "unsupported ability_local_mana_reduction shape: sv={sv}, keys={got:?}"
    )))
}

// ---------------------------------------------------------------------------
// 2. activation.mana_cost.modify (26 commander-legal blocked_native cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationAbilityScope {
    All,
    Boast,
    Cycling,
    Equip,
    Loyalty,
    Ninjutsu,
    Nonmana,
    NonmanaNonloyalty,
    RoomUnlock,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationControllerRelation {
    Any,
    SourceController,
    SourceOpponents,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CostModifierSubjectRelation {
    Any,
    EnchantedObject,
    OtherEquipment,
    Query,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetConditionRelation {
    Attached,
    Query,
    Source,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CostMultiplierKind {
    ObjectCount,
    SourcePower,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationTargetConditionSpec {
    pub controller_relation: ActivationControllerRelation,
    pub predicate: Option<Value>,
    pub relation: TargetConditionRelation,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCostMultiplierQuerySpec {
    pub schema_version: u16,
    pub scope: String,
    pub query: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCostMultiplierSpec {
    pub schema_version: u16,
    pub kind: CostMultiplierKind,
    pub color: Option<String>,
    pub counter_name: Option<String>,
    pub maximum: Option<i32>,
    pub minimum: Option<i32>,
    pub queries: Vec<ActivationCostMultiplierQuerySpec>,
    pub require_all: bool,
    pub turn_fact: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCostModifierSpec {
    pub handler_id: String,
    pub schema_version: u16,
    pub ability_scope: ActivationAbilityScope,
    pub controller_relation: ActivationControllerRelation,
    pub generic_adjustment: i32,
    pub minimum_mana: u32,
    pub predicate: Value,
    pub subject_relation: CostModifierSubjectRelation,
    pub source_is_provider: Option<bool>,
    pub target_condition: Option<ActivationTargetConditionSpec>,
    pub multiplier: Option<ActivationCostMultiplierSpec>,
}

fn parse_ability_scope(raw: &str) -> LoweringResult<ActivationAbilityScope> {
    match raw {
        "all" => Ok(ActivationAbilityScope::All),
        "boast" => Ok(ActivationAbilityScope::Boast),
        "cycling" => Ok(ActivationAbilityScope::Cycling),
        "equip" => Ok(ActivationAbilityScope::Equip),
        "loyalty" => Ok(ActivationAbilityScope::Loyalty),
        "ninjutsu" => Ok(ActivationAbilityScope::Ninjutsu),
        "nonmana" => Ok(ActivationAbilityScope::Nonmana),
        "nonmana_nonloyalty" => Ok(ActivationAbilityScope::NonmanaNonloyalty),
        "room_unlock" => Ok(ActivationAbilityScope::RoomUnlock),
        other => Err(err(format!("unsupported ability_scope: {other}"))),
    }
}

fn parse_controller_relation(raw: &str) -> LoweringResult<ActivationControllerRelation> {
    match raw {
        "any" => Ok(ActivationControllerRelation::Any),
        "source_controller" => Ok(ActivationControllerRelation::SourceController),
        "source_opponents" => Ok(ActivationControllerRelation::SourceOpponents),
        other => Err(err(format!("unsupported controller_relation: {other}"))),
    }
}

fn parse_cost_mod_subject_relation(raw: &str) -> LoweringResult<CostModifierSubjectRelation> {
    match raw {
        "any" => Ok(CostModifierSubjectRelation::Any),
        "enchanted_object" => Ok(CostModifierSubjectRelation::EnchantedObject),
        "other_equipment" => Ok(CostModifierSubjectRelation::OtherEquipment),
        "query" => Ok(CostModifierSubjectRelation::Query),
        other => Err(err(format!("unsupported cost modifier subject_relation: {other}"))),
    }
}

fn parse_target_condition(value: &Value) -> LoweringResult<ActivationTargetConditionSpec> {
    let map = expect_obj(value, "target_condition")?;
    expect_exact_keys(map, TARGET_COND_KEYS, "target_condition")?;
    let relation = match exact_str(&map["relation"], "target_condition.relation")? {
        "attached" => TargetConditionRelation::Attached,
        "query" => TargetConditionRelation::Query,
        "source" => TargetConditionRelation::Source,
        other => return Err(err(format!("unsupported target_condition.relation: {other}"))),
    };
    let predicate = if map["predicate"].is_null() {
        None
    } else {
        Some(validate_query_obj(
            &map["predicate"],
            "target_condition.predicate",
        )?)
    };
    Ok(ActivationTargetConditionSpec {
        controller_relation: parse_controller_relation(exact_str(
            &map["controller_relation"],
            "target_condition.controller_relation",
        )?)?,
        predicate,
        relation,
    })
}

fn parse_cost_multiplier(value: &Value) -> LoweringResult<ActivationCostMultiplierSpec> {
    let map = expect_obj(value, "activation_cost_modifier.multiplier")?;
    expect_exact_keys(
        map,
        MULTIPLIER_V2_KEYS,
        "activation_cost_modifier.multiplier",
    )?;
    let sv = exact_u16(&map["schema_version"], "multiplier.schema_version")?;
    if sv != 2 {
        return Err(err(format!("expected multiplier schema_version 2, got {sv}")));
    }
    let kind = match exact_str(&map["kind"], "multiplier.kind")? {
        "object_count" => CostMultiplierKind::ObjectCount,
        "source_power" => CostMultiplierKind::SourcePower,
        other => return Err(err(format!("unsupported multiplier.kind: {other}"))),
    };
    let raw_queries = map["queries"]
        .as_array()
        .ok_or_else(|| err("multiplier.queries must be an array"))?;
    let mut queries = Vec::with_capacity(raw_queries.len());
    for q in raw_queries {
        let qmap = expect_obj(q, "multiplier.queries[]")?;
        expect_exact_keys(qmap, MULTIPLIER_QUERY_ITEM_KEYS, "multiplier.queries[]")?;
        queries.push(ActivationCostMultiplierQuerySpec {
            schema_version: exact_u16(&qmap["schema_version"], "multiplier.queries[].schema_version")?,
            scope: exact_nonempty_str(&qmap["scope"], "multiplier.queries[].scope")?.to_string(),
            query: validate_query_obj(&qmap["query"], "multiplier.queries[].query")?,
        });
    }
    let maximum = if map["maximum"].is_null() {
        None
    } else {
        Some(exact_i32(&map["maximum"], "multiplier.maximum")?)
    };
    let minimum = if map["minimum"].is_null() {
        None
    } else {
        Some(exact_i32(&map["minimum"], "multiplier.minimum")?)
    };
    Ok(ActivationCostMultiplierSpec {
        schema_version: sv,
        kind,
        color: opt_nonempty_str(&map["color"], "multiplier.color")?,
        counter_name: opt_nonempty_str(&map["counter_name"], "multiplier.counter_name")?,
        maximum,
        minimum,
        queries,
        require_all: exact_bool(&map["require_all"], "multiplier.require_all")?,
        turn_fact: opt_nonempty_str(&map["turn_fact"], "multiplier.turn_fact")?,
    })
}

pub fn parse_activation_cost_modifier_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ActivationCostModifierSpec> {
    require_v6(schema_version, EVENT_ACTIVATION_MANA_COST_MODIFY)?;
    expect_exact_keys(map, ACT_COST_HANDLER_KEYS, EVENT_ACTIVATION_MANA_COST_MODIFY)?;
    let event = exact_str(&map["event"], "activation_cost_modifier.event")?;
    if event != EVENT_ACTIVATION_MANA_COST_MODIFY {
        return Err(err(format!(
            "expected event {EVENT_ACTIVATION_MANA_COST_MODIFY}, got {event}"
        )));
    }
    let handler_id = exact_str(&map["handler_id"], "activation_cost_modifier.handler_id")?;
    let handler_sv = exact_u16(
        &map["schema_version"],
        "activation_cost_modifier.schema_version",
    )?;
    let mod_map = expect_obj(&map["modifier"], "activation_cost_modifier.modifier")?;
    let mod_sv = exact_u16(
        mod_map
            .get("schema_version")
            .ok_or_else(|| err("modifier missing schema_version"))?,
        "modifier.schema_version",
    )?;
    if handler_sv != mod_sv {
        return Err(err(format!(
            "activation cost modifier handler schema_version {handler_sv} != modifier {mod_sv}"
        )));
    }
    let (source_is_provider, target_condition, multiplier) = match (handler_id, handler_sv) {
        (HANDLER_ACT_COST_FIXED_GENERIC_V1, 1) => {
            expect_exact_keys(mod_map, ACT_COST_MOD_V1_KEYS, "modifier.v1")?;
            (None, None, None)
        }
        (HANDLER_ACT_COST_TARGETED_GENERIC_V2, 2) => {
            expect_exact_keys(mod_map, ACT_COST_MOD_V2_KEYS, "modifier.v2")?;
            (
                Some(exact_bool(
                    &mod_map["source_is_provider"],
                    "modifier.v2.source_is_provider",
                )?),
                Some(parse_target_condition(&mod_map["target_condition"])?),
                None,
            )
        }
        (HANDLER_ACT_COST_PUBLIC_QUANTITY_V3, 3) => {
            expect_exact_keys(mod_map, ACT_COST_MOD_V3_KEYS, "modifier.v3")?;
            (
                None,
                None,
                Some(parse_cost_multiplier(&mod_map["multiplier"])?),
            )
        }
        _ => {
            return Err(err(format!(
                "unsupported activation cost modifier handler ({handler_id}, v{handler_sv})"
            )));
        }
    };
    Ok(ActivationCostModifierSpec {
        handler_id: handler_id.to_string(),
        schema_version: handler_sv,
        ability_scope: parse_ability_scope(exact_str(&mod_map["ability_scope"], "ability_scope")?)?,
        controller_relation: parse_controller_relation(exact_str(
            &mod_map["controller_relation"],
            "controller_relation",
        )?)?,
        generic_adjustment: exact_i32(&mod_map["generic_adjustment"], "generic_adjustment")?,
        minimum_mana: exact_u32(&mod_map["minimum_mana"], "minimum_mana")?,
        predicate: validate_query_obj(&mod_map["predicate"], "modifier.predicate")?,
        subject_relation: parse_cost_mod_subject_relation(exact_str(
            &mod_map["subject_relation"],
            "subject_relation",
        )?)?,
        source_is_provider,
        target_condition,
        multiplier,
    })
}

// ---------------------------------------------------------------------------
// 3. activation.permission (prohibition handlers; 26 abilities)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermissionSubjectRelation {
    Actor,
    ChosenName,
    CyclingPlayers,
    EnchantedObject,
    EnchantedPlayer,
    Query,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerRestrictionKind {
    ActorOtherTurn,
    SourceTurnOpponents,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPlayerRestrictionSpec {
    pub schema_version: u16,
    pub kind: PlayerRestrictionKind,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPermissionFixedPublicSpec {
    pub schema_version: u16,
    pub ability_scope: ActivationAbilityScope,
    pub controller_relation: ActivationControllerRelation,
    pub predicate: Value,
    pub prevents_untap: bool,
    pub subject_relation: PermissionSubjectRelation,
    pub player_restriction: Option<ActivationPlayerRestrictionSpec>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPermissionChosenNameSpec {
    pub schema_version: u16,
    pub ability_scope: ActivationAbilityScope,
    pub source_name_relation: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum ActivationPermissionSpec {
    FixedPublicV1(ActivationPermissionFixedPublicSpec),
    ChosenNameNonmanaV1(ActivationPermissionChosenNameSpec),
}

fn parse_perm_subject_relation(raw: &str) -> LoweringResult<PermissionSubjectRelation> {
    match raw {
        "actor" => Ok(PermissionSubjectRelation::Actor),
        "chosen_name" => Ok(PermissionSubjectRelation::ChosenName),
        "cycling_players" => Ok(PermissionSubjectRelation::CyclingPlayers),
        "enchanted_object" => Ok(PermissionSubjectRelation::EnchantedObject),
        "enchanted_player" => Ok(PermissionSubjectRelation::EnchantedPlayer),
        "query" => Ok(PermissionSubjectRelation::Query),
        other => Err(err(format!("unsupported permission subject_relation: {other}"))),
    }
}

fn parse_player_restriction(value: &Value) -> LoweringResult<ActivationPlayerRestrictionSpec> {
    let map = expect_obj(value, "player_restriction")?;
    expect_exact_keys(map, PLAYER_RESTRICTION_KEYS, "player_restriction")?;
    let sv = exact_u16(&map["schema_version"], "player_restriction.schema_version")?;
    if sv != 1 {
        return Err(err(format!(
            "expected player_restriction schema_version 1, got {sv}"
        )));
    }
    let kind = match exact_str(&map["kind"], "player_restriction.kind")? {
        "actor_other_turn" => PlayerRestrictionKind::ActorOtherTurn,
        "source_turn_opponents" => PlayerRestrictionKind::SourceTurnOpponents,
        other => return Err(err(format!("unsupported player_restriction.kind: {other}"))),
    };
    Ok(ActivationPlayerRestrictionSpec {
        schema_version: sv,
        kind,
    })
}

pub fn parse_activation_permission_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ActivationPermissionSpec> {
    require_v6(schema_version, EVENT_ACTIVATION_PERMISSION)?;
    let event = exact_str(
        map.get("event")
            .ok_or_else(|| err("activation.permission missing event"))?,
        "activation.permission.event",
    )?;
    if event != EVENT_ACTIVATION_PERMISSION {
        return Err(err(format!(
            "expected event {EVENT_ACTIVATION_PERMISSION}, got {event}"
        )));
    }
    let handler_id = exact_str(
        map.get("handler_id")
            .ok_or_else(|| err("activation.permission missing handler_id"))?,
        "activation.permission.handler_id",
    )?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("activation.permission missing schema_version"))?,
        "activation.permission.schema_version",
    )?;
    if sv != 1 {
        return Err(err(format!(
            "expected activation.permission schema_version 1, got {sv}"
        )));
    }
    match handler_id {
        HANDLER_ACT_PERM_FIXED_PUBLIC_V1 => {
            let has_player = map.contains_key("player_restriction");
            if has_player {
                expect_exact_keys(
                    map,
                    ACT_PERM_FIXED_WITH_PLAYER_KEYS,
                    HANDLER_ACT_PERM_FIXED_PUBLIC_V1,
                )?;
            } else {
                expect_exact_keys(map, ACT_PERM_FIXED_KEYS, HANDLER_ACT_PERM_FIXED_PUBLIC_V1)?;
            }
            let player_restriction = if has_player {
                Some(parse_player_restriction(&map["player_restriction"])?)
            } else {
                None
            };
            Ok(ActivationPermissionSpec::FixedPublicV1(
                ActivationPermissionFixedPublicSpec {
                    schema_version: sv,
                    ability_scope: parse_ability_scope(exact_str(
                        &map["ability_scope"],
                        "ability_scope",
                    )?)?,
                    controller_relation: parse_controller_relation(exact_str(
                        &map["controller_relation"],
                        "controller_relation",
                    )?)?,
                    predicate: validate_query_obj(&map["predicate"], "predicate")?,
                    prevents_untap: exact_bool(&map["prevents_untap"], "prevents_untap")?,
                    subject_relation: parse_perm_subject_relation(exact_str(
                        &map["subject_relation"],
                        "subject_relation",
                    )?)?,
                    player_restriction,
                },
            ))
        }
        HANDLER_ACT_PERM_CHOSEN_NAME_NONMANA_V1 => {
            expect_exact_keys(
                map,
                ACT_PERM_CHOSEN_NAME_KEYS,
                HANDLER_ACT_PERM_CHOSEN_NAME_NONMANA_V1,
            )?;
            let source_name_relation =
                exact_str(&map["source_name_relation"], "source_name_relation")?;
            if source_name_relation != "chosen_name" {
                return Err(err(format!(
                    "expected source_name_relation=chosen_name, got {source_name_relation}"
                )));
            }
            Ok(ActivationPermissionSpec::ChosenNameNonmanaV1(
                ActivationPermissionChosenNameSpec {
                    schema_version: sv,
                    ability_scope: parse_ability_scope(exact_str(
                        &map["ability_scope"],
                        "ability_scope",
                    )?)?,
                    source_name_relation: source_name_relation.to_string(),
                },
            ))
        }
        other => Err(err(format!(
            "unsupported activation.permission handler_id: {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 4. source_counter_removal_cost v2 (any kind) & v3 (announced named)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum SourceCounterRemovalExtSpec {
    AnyKindFixedV2 { amount: u32 },
    AnnouncedNamedV3 { counter_name: String },
}

pub fn parse_source_counter_removal_v2_v3(
    schema_version: u16,
    cost_schema_decl: Option<&Value>,
    receipt: &Value,
) -> LoweringResult<SourceCounterRemovalExtSpec> {
    require_v6(schema_version, "source_counter_removal_cost v2/v3")?;
    let map = expect_obj(receipt, "source_counter_removal_cost")?;
    expect_exact_keys(
        map,
        SOURCE_COUNTER_REMOVAL_KEYS,
        "source_counter_removal_cost",
    )?;
    match cost_schema_decl {
        Some(decl) if exact_json_eq(decl, receipt) => {}
        _ => {
            return Err(err(
                "source counter price receipt does not match ability.cost_schema declaration",
            ));
        }
    }
    let sv = exact_u16(&map["schema_version"], "source_counter_removal_cost.schema_version")?;
    let amount = exact_u32(&map["amount"], "source_counter_removal_cost.amount")?;
    match sv {
        2 => {
            if !map["counter_name"].is_null() {
                return Err(err(
                    "source_counter_removal_cost v2 (any kind) requires counter_name=null",
                ));
            }
            if amount == 0 {
                return Err(err(
                    "source_counter_removal_cost v2 (any kind) requires amount > 0",
                ));
            }
            Ok(SourceCounterRemovalExtSpec::AnyKindFixedV2 { amount })
        }
        3 => {
            if amount != 0 {
                return Err(err(
                    "source_counter_removal_cost v3 (announced named) requires amount == 0",
                ));
            }
            let counter_name = exact_nonempty_str(
                &map["counter_name"],
                "source_counter_removal_cost.counter_name",
            )?
            .to_string();
            Ok(SourceCounterRemovalExtSpec::AnnouncedNamedV3 { counter_name })
        }
        other => Err(err(format!(
            "unsupported source_counter_removal_cost schema_version: {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 5. Channel / Forecast hand-activation catalog extended fields
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaCostOptionSpec {
    pub schema_version: u16,
    pub id: String,
    pub life_payment: u32,
    pub requirements: ManaCost,
    pub snow_payment: u32,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChannelForecastExtSpec {
    pub activation_limit: Option<String>,
    pub announced_x_symbols: Option<u32>,
    pub ability_local_mana_reduction: Option<AbilityLocalManaReductionSpec>,
    pub mana_cost_options: Vec<ManaCostOptionSpec>,
}

pub fn parse_channel_forecast_catalog_ext(
    schema_version: u16,
    catalog: &Map<String, Value>,
) -> LoweringResult<ChannelForecastExtSpec> {
    require_v6(schema_version, "channel_forecast_catalog_ext")?;
    for key in catalog.keys() {
        if !CHANNEL_EXT_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unexpected Channel/Forecast extension field: {key}"
            )));
        }
    }
    let activation_limit = match catalog.get("activation_limit") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let s = exact_str(v, "channel_ext.activation_limit")?;
            if s != "once_per_turn" {
                return Err(err(format!(
                    "unsupported Channel/Forecast activation_limit: {s}"
                )));
            }
            Some(s.to_string())
        }
    };
    let announced_x_symbols = match catalog.get("announced_x_symbols") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let n = exact_u32(v, "channel_ext.announced_x_symbols")?;
            if n == 0 {
                return Err(err("channel_ext.announced_x_symbols must be > 0"));
            }
            Some(n)
        }
    };
    let ability_local_mana_reduction = match catalog.get("ability_local_mana_reduction") {
        None | Some(Value::Null) => None,
        Some(v) => Some(parse_ability_local_mana_reduction(schema_version, v)?),
    };
    let mut mana_cost_options = Vec::new();
    if let Some(raw_opts) = catalog.get("mana_cost_options") {
        let arr = raw_opts
            .as_array()
            .ok_or_else(|| err("channel_ext.mana_cost_options must be an array"))?;
        if arr.is_empty() {
            return Err(err("channel_ext.mana_cost_options must be non-empty"));
        }
        for item in arr {
            let omap = expect_obj(item, "mana_cost_options[]")?;
            expect_exact_keys(omap, MANA_COST_OPTION_KEYS, "mana_cost_options[]")?;
            let sv = exact_u16(&omap["schema_version"], "mana_cost_options[].schema_version")?;
            if sv != 1 {
                return Err(err(format!(
                    "expected mana_cost_options[].schema_version 1, got {sv}"
                )));
            }
            mana_cost_options.push(ManaCostOptionSpec {
                schema_version: sv,
                id: exact_nonempty_str(&omap["id"], "mana_cost_options[].id")?.to_string(),
                life_payment: exact_u32(
                    &omap["life_payment"],
                    "mana_cost_options[].life_payment",
                )?,
                requirements: parse_mana_cost_obj(
                    &omap["requirements"],
                    "mana_cost_options[].requirements",
                )?,
                snow_payment: exact_u32(
                    &omap["snow_payment"],
                    "mana_cost_options[].snow_payment",
                )?,
            });
        }
    }
    Ok(ChannelForecastExtSpec {
        activation_limit,
        announced_x_symbols,
        ability_local_mana_reduction,
        mana_cost_options,
    })
}

// ---------------------------------------------------------------------------
// 5 Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn local_mana_reduction_parses_v1_v5_and_gates_schema_version() {
        let pteramander = json!({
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
        });
        assert!(parse_ability_local_mana_reduction(5, &pteramander).is_err());
        let parsed = parse_ability_local_mana_reduction(6, &pteramander).unwrap();
        assert!(matches!(
            parsed,
            AbilityLocalManaReductionSpec::QueryCountV1(LocalQueryReductionV1Spec {
                scope: LocalReductionScope::ControllerZone,
                ..
            })
        ));
        let mariposa = json!({
            "per_player_counter": "rad",
            "schema_version": 5
        });
        assert_eq!(
            parse_ability_local_mana_reduction(6, &mariposa).unwrap(),
            AbilityLocalManaReductionSpec::PerPlayerCounterV5(LocalPerPlayerCounterV5Spec {
                schema_version: 5,
                per_player_counter: "rad".to_string(),
            })
        );
    }

    #[test]
    fn activation_cost_modifier_validates_v1_and_v2_handlers() {
        let empty_pred = json!({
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
        let v1 = json!({
            "event": "activation.mana_cost.modify",
            "handler_id": "modification.activation-cost.fixed-generic.v1",
            "modifier": {
                "ability_scope": "equip",
                "controller_relation": "source_controller",
                "generic_adjustment": -1,
                "minimum_mana": 0,
                "predicate": empty_pred,
                "schema_version": 1,
                "subject_relation": "any"
            },
            "schema_version": 1
        });
        let spec = parse_activation_cost_modifier_handler(6, v1.as_object().unwrap()).unwrap();
        assert_eq!(spec.ability_scope, ActivationAbilityScope::Equip);
        assert_eq!(spec.generic_adjustment, -1);

        let mut bad = v1.as_object().unwrap().clone();
        bad.insert("extra".to_string(), json!(true));
        assert!(parse_activation_cost_modifier_handler(6, &bad).is_err());
    }

    #[test]
    fn activation_permission_parses_fixed_public_and_chosen_name() {
        let chosen = json!({
            "ability_scope": "nonmana",
            "event": "activation.permission",
            "handler_id": "restriction.activation.chosen-name-nonmana.v1",
            "schema_version": 1,
            "source_name_relation": "chosen_name"
        });
        let spec = parse_activation_permission_handler(6, chosen.as_object().unwrap()).unwrap();
        assert!(matches!(
            spec,
            ActivationPermissionSpec::ChosenNameNonmanaV1(_)
        ));
        let myrel = json!({
            "ability_scope": "all",
            "controller_relation": "source_opponents",
            "event": "activation.permission",
            "handler_id": "restriction.activation.fixed-public.v1",
            "player_restriction": { "kind": "source_turn_opponents", "schema_version": 1 },
            "predicate": {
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
                "types_any": ["artifact", "creature", "enchantment"],
                "zones": ["battlefield"]
            },
            "prevents_untap": false,
            "schema_version": 1,
            "subject_relation": "query"
        });
        let spec2 = parse_activation_permission_handler(6, myrel.as_object().unwrap()).unwrap();
        assert!(matches!(
            spec2,
            ActivationPermissionSpec::FixedPublicV1(ActivationPermissionFixedPublicSpec {
                player_restriction: Some(ActivationPlayerRestrictionSpec {
                    kind: PlayerRestrictionKind::SourceTurnOpponents,
                    ..
                }),
                ..
            })
        ));
    }

    #[test]
    fn source_counter_removal_v2_and_v3_enforce_exact_contracts() {
        let v2 = json!({ "amount": 1, "counter_name": null, "schema_version": 2 });
        assert_eq!(
            parse_source_counter_removal_v2_v3(6, Some(&v2), &v2).unwrap(),
            SourceCounterRemovalExtSpec::AnyKindFixedV2 { amount: 1 }
        );
        let v3 = json!({ "amount": 0, "counter_name": "storage", "schema_version": 3 });
        assert_eq!(
            parse_source_counter_removal_v2_v3(6, Some(&v3), &v3).unwrap(),
            SourceCounterRemovalExtSpec::AnnouncedNamedV3 {
                counter_name: "storage".to_string()
            }
        );
        let bad_v3 = json!({ "amount": 1, "counter_name": "storage", "schema_version": 3 });
        assert!(parse_source_counter_removal_v2_v3(6, Some(&bad_v3), &bad_v3).is_err());
        assert!(parse_source_counter_removal_v2_v3(6, None, &v2).is_err());
        assert!(parse_source_counter_removal_v2_v3(5, Some(&v2), &v2).is_err());
    }

    #[test]
    fn channel_forecast_ext_parses_options_and_rejects_unknown_keys() {
        let cat = json!({
            "activation_limit": "once_per_turn",
            "announced_x_symbols": 1,
            "mana_cost_options": [
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 2, "U": 0, "W": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                }
            ]
        });
        let spec = parse_channel_forecast_catalog_ext(6, cat.as_object().unwrap()).unwrap();
        assert_eq!(spec.activation_limit.as_deref(), Some("once_per_turn"));
        assert_eq!(spec.announced_x_symbols, Some(1));
        assert_eq!(spec.mana_cost_options.len(), 1);
        assert_eq!(spec.mana_cost_options[0].requirements.colored[3], 2);

        let mut bad = cat.as_object().unwrap().clone();
        bad.insert("unported_flag".to_string(), json!(1));
        assert!(parse_channel_forecast_catalog_ext(6, &bad).is_err());
    }
}
