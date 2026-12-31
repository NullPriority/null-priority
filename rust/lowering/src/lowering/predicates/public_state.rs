//! Wave 8E (`w8_pub_conditions`) strict parsers, validators, and typed specs
//! for 5 unrepresented public condition envelope families audited from
//! `np_project_v6_wave7_final/results.jsonl` (88 blocked commander-legal cards)
//! and `corpus_enriched_jsonl` (144 total corpus condition instances across
//! these 5 families).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_pub_conditions;`
//! 2. In `lowering/quantities.rs` inside `lower_public_condition_depth(...)`
//!    (before the fallback `Err("unrepresented public condition envelope")`):
//!      - `"controller_creature_numeric_exists"` (envelope `schema_version == 5`) ->
//!          `crate::lowering::w8_pub_conditions::parse_controller_creature_numeric_exists(schema_version, map)`
//!      - `"public_power_aggregate_at_least"` (envelope `schema_version == 9`) ->
//!          `crate::lowering::w8_pub_conditions::parse_public_power_aggregate_at_least(schema_version, map)`
//!      - `"controller_max_speed"` (envelope `schema_version == 1`) ->
//!          `crate::lowering::w8_pub_conditions::parse_controller_max_speed(schema_version, map)`
//!      - `"public_fact_at_least"` with `fact == "permanent_color_is_most_common"`
//!        (envelope `schema_version == 7`, `amount == 1`) ->
//!          `crate::lowering::w8_pub_conditions::parse_permanent_color_is_most_common(schema_version, map)`
//!      - `"controller_more_life_than_opponent"` (envelope `schema_version == 1`) ->
//!          `crate::lowering::w8_pub_conditions::parse_controller_more_life_than_opponent(schema_version, map)`
//!    Or call the unified entrypoint:
//!      `crate::lowering::w8_pub_conditions::parse_w8_public_condition(schema_version, raw)`
//! 3. In `artifacts/quantity.rs` (when wiring runtime variants onto `PublicCondition`):
//!      - Map each `W8PublicConditionSpec` variant to its canonical runtime
//!        `PublicCondition` representation and evaluate against public state:
//!          * `ControllerCreatureNumericExists` -> exists battlefield creature
//!            controlled by context controller matching `characteristic` / `comparison`
//!            / `value` (optionally excluding `$source.zone_object`).
//!          * `PublicPowerAggregateAtLeast` -> `Sum` (agg v1) or `DistinctCount`
//!            (agg v2) of `characteristic` across battlefield creatures controlled
//!            by `source_controller` is `>= amount`.
//!          * `ControllerMaxSpeed` -> context controller's speed is at max (4).
//!          * `PermanentColorIsMostCommon` -> `color` is tied for or strictly the
//!            most common color among permanents on the battlefield.
//!          * `ControllerMoreLifeThanOpponent` -> context controller has strictly
//!            more life than an opponent.
//! 4. Integration note:
//!      - Of the 88 cards flagged with `unrepresented public condition envelope`
//!        in `np_project_v6_wave7_final/results.jsonl`, 41 card-level hits belong
//!        directly to these 5 families (18 `controller_creature_numeric_exists`,
//!        14 `public_power_aggregate_at_least`, 7 `controller_max_speed`,
//!        5 `permanent_color_is_most_common` via `public_fact_at_least`,
//!        2 `controller_more_life_than_opponent`, with overlap on multi-finding cards).
//!        The remaining blocked findings in that bucket use separate envelopes
//!        (`history_count_at_least` v8, `history_count_at_most`, `ability_resolution_ordinal`,
//!        `amount`/`maximum` scalar comparison, `source_entered_this_turn`,
//!        `original_target_controller_equals_resolver`, `source_counter_at_most`,
//!        `controllers_turn`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::cast_permissions::has_exact_keys;
use crate::lowering::context::{
    LoweringResult, err, exact_bool, exact_i32, exact_str, exact_str_list, exact_u32,
    mana_color_from_symbol,
};
use crate::lowering::predicates::parse_card_type;
use _np_rules_native::game::artifacts::ManaColor;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, MAX_PUBLIC_CONDITION_CHILDREN, MAX_PUBLIC_CONDITION_DEPTH, PublicCondition,
    QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_PUB_COND_SCHEMA_VERSION: u16 = 6;

pub(crate) const KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS: &str = "controller_creature_numeric_exists";
pub(crate) const KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST: &str = "public_power_aggregate_at_least";
pub(crate) const KIND_CONTROLLER_MAX_SPEED: &str = "controller_max_speed";
pub(crate) const KIND_PUBLIC_FACT_AT_LEAST: &str = "public_fact_at_least";
pub(crate) const KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT: &str = "controller_more_life_than_opponent";
pub(crate) const KIND_OPPONENT_LOST_LIFE_THIS_TURN: &str = "opponent_lost_life_this_turn";
pub(crate) const KIND_CONTROLLER_IS_MONARCH: &str = "controller_is_monarch";
pub(crate) const KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST: &str =
    "controller_noncreature_spell_cast_count_at_least";
pub(crate) const KIND_CONTROLLER_DRAW_COUNT_AT_LEAST: &str = "controller_draw_count_at_least";
pub(crate) const KIND_HISTORY_COUNT_AT_LEAST: &str = "history_count_at_least";
pub(crate) const KIND_HISTORY_COUNT_AT_MOST: &str = "history_count_at_most";
pub(crate) const KIND_ANY: &str = "any";
pub(crate) const KIND_ALL: &str = "all";

pub(crate) const FACT_PERMANENT_COLOR_IS_MOST_COMMON: &str = "permanent_color_is_most_common";
pub(crate) const FACT_CONTROLLER_LIFE_GAINED_THIS_TURN: &str = "controller_life_gained_this_turn";
pub(crate) const FACT_CONTROLLER_CONTROLS_OWN_COMMANDER: &str = "controller_controls_own_commander";
pub(crate) const FACT_OPPONENT_LOST_LIFE_THIS_TURN: &str = "opponent_lost_life_this_turn";
pub(crate) const FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN: &str = "controller_tokens_created_this_turn";
pub(crate) const FACT_ANY_CREATURE_DIED_THIS_TURN: &str = "any_creature_died_this_turn";

const LEGACY_OPPONENT_LOST_LIFE_KEYS: &[&str] = &["card_type", "kind", "minimum"];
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
const COMPOUND_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "schema_version",
    "terms",
];

pub(crate) const SOURCE_ZONE_OBJECT_REF: &str = "$source.zone_object";

const NUMERIC_EXISTS_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const NUMERIC_EXISTS_PREDICATE_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "commander",
    "controller",
    "exclude_ref",
    "excluded_controllers",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "keywords_none",
    "known_to_actor",
    "minimum_color_count",
    "numeric_characteristic",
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

const NUMERIC_CHARACTERISTIC_KEYS: &[&str] = &["characteristic", "comparison", "value"];

const POWER_AGGREGATE_KEYS: &[&str] = &[
    "aggregate",
    "amount",
    "counter_name",
    "kind",
    "schema_version",
];

const AGGREGATE_SPEC_KEYS: &[&str] = &[
    "characteristic",
    "controller_relation",
    "query",
    "reduction",
    "schema_version",
];

const AGGREGATE_QUERY_KEYS: &[&str] = &[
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

const SIMPLE_PUBLIC_COND_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];

const PUBLIC_FACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

// ---------------------------------------------------------------------------
// Typed specs (all strict deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum NumericCharacteristicKind {
    Power,
    Toughness,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum NumericComparison {
    AtLeast,
    AtMost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct NumericCharacteristicSpec {
    pub(crate) characteristic: NumericCharacteristicKind,
    pub(crate) comparison: NumericComparison,
    pub(crate) value: i32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CreatureExcludeRef {
    SourceZoneObject,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ControllerCreatureNumericExistsSpec {
    pub(crate) schema_version: u32,
    pub(crate) numeric_characteristic: NumericCharacteristicSpec,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) exclude_ref: Option<CreatureExcludeRef>,
}

impl ControllerCreatureNumericExistsSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 5 {
            return Err(err(format!(
                "{KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS} requires envelope schema_version 5, got {}",
                self.schema_version
            )));
        }
        if self.numeric_characteristic.value < 0 {
            return Err(err(format!(
                "{KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS} numeric_characteristic.value must be non-negative, got {}",
                self.numeric_characteristic.value
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum PowerAggregateReduction {
    Sum,
    DistinctCount,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AggregateControllerRelation {
    SourceController,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PublicPowerAggregateAtLeastSpec {
    pub(crate) schema_version: u32,
    pub(crate) aggregate_schema_version: u32,
    pub(crate) characteristic: NumericCharacteristicKind,
    pub(crate) controller_relation: AggregateControllerRelation,
    pub(crate) reduction: PowerAggregateReduction,
    pub(crate) amount: i32,
}

impl PublicPowerAggregateAtLeastSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 9 {
            return Err(err(format!(
                "{KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST} requires envelope schema_version 9, got {}",
                self.schema_version
            )));
        }
        match (self.aggregate_schema_version, self.reduction) {
            (1, PowerAggregateReduction::Sum) | (2, PowerAggregateReduction::DistinctCount) => {}
            (ver, red) => {
                return Err(err(format!(
                    "{KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST} aggregate schema_version {ver} does not match reduction {red:?}"
                )));
            }
        }
        if self.amount < 1 {
            return Err(err(format!(
                "{KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST} amount must be >= 1, got {}",
                self.amount
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ControllerMaxSpeedSpec {
    pub(crate) schema_version: u32,
}

impl ControllerMaxSpeedSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(err(format!(
                "{KIND_CONTROLLER_MAX_SPEED} requires envelope schema_version 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PermanentColorIsMostCommonSpec {
    pub(crate) schema_version: u32,
    pub(crate) amount: i32,
    pub(crate) color: ManaColor,
}

impl PermanentColorIsMostCommonSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 7 {
            return Err(err(format!(
                "{FACT_PERMANENT_COLOR_IS_MOST_COMMON} requires envelope schema_version 7, got {}",
                self.schema_version
            )));
        }
        if self.amount != 1 {
            return Err(err(format!(
                "{FACT_PERMANENT_COLOR_IS_MOST_COMMON} requires amount == 1, got {}",
                self.amount
            )));
        }
        if self.color == ManaColor::Colorless {
            return Err(err(format!(
                "{FACT_PERMANENT_COLOR_IS_MOST_COMMON} requires a W/U/B/R/G color, got colorless"
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ControllerMoreLifeThanOpponentSpec {
    pub(crate) schema_version: u32,
}

impl ControllerMoreLifeThanOpponentSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(err(format!(
                "{KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT} requires envelope schema_version 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub(crate) enum W8PublicConditionSpec {
    ControllerCreatureNumericExists(ControllerCreatureNumericExistsSpec),
    PublicPowerAggregateAtLeast(PublicPowerAggregateAtLeastSpec),
    ControllerMaxSpeed(ControllerMaxSpeedSpec),
    PermanentColorIsMostCommon(PermanentColorIsMostCommonSpec),
    ControllerMoreLifeThanOpponent(ControllerMoreLifeThanOpponentSpec),
}

impl W8PublicConditionSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::ControllerCreatureNumericExists(spec) => spec.validate(),
            Self::PublicPowerAggregateAtLeast(spec) => spec.validate(),
            Self::ControllerMaxSpeed(spec) => spec.validate(),
            Self::PermanentColorIsMostCommon(spec) => spec.validate(),
            Self::ControllerMoreLifeThanOpponent(spec) => spec.validate(),
        }
    }
}

// ---------------------------------------------------------------------------
// Shared strict helpers
// ---------------------------------------------------------------------------

use crate::lowering::context::require_v6_version as require_v6;

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected or missing keys (expected exact {expected:?})"
        )));
    }
    Ok(())
}

fn require_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    if !map[key].is_null() {
        return Err(err(format!("{label}.{key} must be null")));
    }
    Ok(())
}

fn require_empty_array(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map[key].as_array() {
        Some(items) if items.is_empty() => Ok(()),
        _ => Err(err(format!("{label}.{key} must be an empty array"))),
    }
}

fn require_singleton_str(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<()> {
    let items = map[key]
        .as_array()
        .ok_or_else(|| err(format!("{label}.{key} must be an array")))?;
    if items.len() != 1 || items[0].as_str() != Some(expected) {
        return Err(err(format!("{label}.{key} must be [{expected:?}]")));
    }
    Ok(())
}

fn require_false(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    if exact_bool(&map[key], &format!("{label}.{key}"))? {
        return Err(err(format!("{label}.{key} must be false")));
    }
    Ok(())
}

fn parse_characteristic(value: &Value, label: &str) -> LoweringResult<NumericCharacteristicKind> {
    match exact_str(value, label)? {
        "power" => Ok(NumericCharacteristicKind::Power),
        "toughness" => Ok(NumericCharacteristicKind::Toughness),
        other => Err(err(format!(
            "{label} unsupported characteristic `{other}` (expected power or toughness)"
        ))),
    }
}

fn parse_comparison(value: &Value, label: &str) -> LoweringResult<NumericComparison> {
    match exact_str(value, label)? {
        "at_least" => Ok(NumericComparison::AtLeast),
        "at_most" => Ok(NumericComparison::AtMost),
        other => Err(err(format!(
            "{label} unsupported comparison `{other}` (expected at_least or at_most)"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Public v6-gated parsers
// ---------------------------------------------------------------------------

/// Parse `controller_creature_numeric_exists` (envelope schema_version 5).
pub(crate) fn parse_controller_creature_numeric_exists(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ControllerCreatureNumericExistsSpec> {
    require_v6(schema_version, KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS)?;
    expect_exact_keys(
        map,
        NUMERIC_EXISTS_KEYS,
        KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS,
    )?;

    if exact_str(&map["kind"], "condition.kind")? != KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS {
        return Err(err(format!(
            "condition.kind must be {KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS:?}"
        )));
    }
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    require_null(map, "amount", KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS)?;
    require_null(map, "counter_name", KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS)?;
    require_null(map, "quantity", KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS)?;

    let pred = expect_obj(&map["predicate"], "condition.predicate")?;
    expect_exact_keys(pred, NUMERIC_EXISTS_PREDICATE_KEYS, "condition.predicate")?;

    require_singleton_str(pred, "zones", "battlefield", "condition.predicate")?;
    require_singleton_str(pred, "types_all", "creature", "condition.predicate")?;
    require_false(pred, "include_phased_out", "condition.predicate")?;

    for null_key in [
        "colorless",
        "commander",
        "controller",
        "known_to_actor",
        "minimum_color_count",
        "owner",
        "state_predicate",
        "tapped",
        "token",
    ] {
        require_null(pred, null_key, "condition.predicate")?;
    }
    for empty_key in [
        "colors_all",
        "colors_any",
        "excluded_controllers",
        "excluded_subtypes",
        "excluded_types",
        "keywords_all",
        "keywords_none",
        "subtypes_all",
        "subtypes_any",
        "supertypes_all",
        "types_any",
    ] {
        require_empty_array(pred, empty_key, "condition.predicate")?;
    }

    let exclude_ref = if pred["exclude_ref"].is_null() {
        None
    } else {
        match exact_str(&pred["exclude_ref"], "condition.predicate.exclude_ref")? {
            SOURCE_ZONE_OBJECT_REF => Some(CreatureExcludeRef::SourceZoneObject),
            other => {
                return Err(err(format!(
                    "condition.predicate.exclude_ref unsupported value `{other}`"
                )));
            }
        }
    };

    let nc = expect_obj(
        &pred["numeric_characteristic"],
        "condition.predicate.numeric_characteristic",
    )?;
    expect_exact_keys(
        nc,
        NUMERIC_CHARACTERISTIC_KEYS,
        "condition.predicate.numeric_characteristic",
    )?;
    let numeric_characteristic = NumericCharacteristicSpec {
        characteristic: parse_characteristic(
            &nc["characteristic"],
            "condition.predicate.numeric_characteristic.characteristic",
        )?,
        comparison: parse_comparison(
            &nc["comparison"],
            "condition.predicate.numeric_characteristic.comparison",
        )?,
        value: exact_i32(
            &nc["value"],
            "condition.predicate.numeric_characteristic.value",
        )?,
    };

    let spec = ControllerCreatureNumericExistsSpec {
        schema_version: env_version,
        numeric_characteristic,
        exclude_ref,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse `public_power_aggregate_at_least` (envelope schema_version 9).
pub(crate) fn parse_public_power_aggregate_at_least(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PublicPowerAggregateAtLeastSpec> {
    require_v6(schema_version, KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST)?;
    expect_exact_keys(
        map,
        POWER_AGGREGATE_KEYS,
        KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST,
    )?;

    if exact_str(&map["kind"], "condition.kind")? != KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST {
        return Err(err(format!(
            "condition.kind must be {KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST:?}"
        )));
    }
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    let amount = exact_i32(&map["amount"], "condition.amount")?;
    require_null(map, "counter_name", KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST)?;

    let agg = expect_obj(&map["aggregate"], "condition.aggregate")?;
    expect_exact_keys(agg, AGGREGATE_SPEC_KEYS, "condition.aggregate")?;

    let aggregate_schema_version =
        exact_u32(&agg["schema_version"], "condition.aggregate.schema_version")?;
    let characteristic =
        parse_characteristic(&agg["characteristic"], "condition.aggregate.characteristic")?;
    let controller_relation = match exact_str(
        &agg["controller_relation"],
        "condition.aggregate.controller_relation",
    )? {
        "source_controller" => AggregateControllerRelation::SourceController,
        other => {
            return Err(err(format!(
                "condition.aggregate.controller_relation unsupported value `{other}`"
            )));
        }
    };
    let reduction = match exact_str(&agg["reduction"], "condition.aggregate.reduction")? {
        "sum" => PowerAggregateReduction::Sum,
        "distinct_count" => PowerAggregateReduction::DistinctCount,
        other => {
            return Err(err(format!(
                "condition.aggregate.reduction unsupported value `{other}`"
            )));
        }
    };

    let query = expect_obj(&agg["query"], "condition.aggregate.query")?;
    expect_exact_keys(query, AGGREGATE_QUERY_KEYS, "condition.aggregate.query")?;
    require_singleton_str(query, "zones", "battlefield", "condition.aggregate.query")?;
    require_singleton_str(query, "types_all", "creature", "condition.aggregate.query")?;
    require_false(query, "include_phased_out", "condition.aggregate.query")?;
    for null_key in [
        "controller",
        "exclude_ref",
        "known_to_actor",
        "owner",
        "tapped",
        "token",
    ] {
        require_null(query, null_key, "condition.aggregate.query")?;
    }
    for empty_key in [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_any",
    ] {
        require_empty_array(query, empty_key, "condition.aggregate.query")?;
    }

    let spec = PublicPowerAggregateAtLeastSpec {
        schema_version: env_version,
        aggregate_schema_version,
        characteristic,
        controller_relation,
        reduction,
        amount,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse `controller_max_speed` (envelope schema_version 1).
pub(crate) fn parse_controller_max_speed(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ControllerMaxSpeedSpec> {
    require_v6(schema_version, KIND_CONTROLLER_MAX_SPEED)?;
    expect_exact_keys(map, SIMPLE_PUBLIC_COND_KEYS, KIND_CONTROLLER_MAX_SPEED)?;

    if exact_str(&map["kind"], "condition.kind")? != KIND_CONTROLLER_MAX_SPEED {
        return Err(err(format!(
            "condition.kind must be {KIND_CONTROLLER_MAX_SPEED:?}"
        )));
    }
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    require_null(map, "amount", KIND_CONTROLLER_MAX_SPEED)?;
    require_null(map, "counter_name", KIND_CONTROLLER_MAX_SPEED)?;

    let spec = ControllerMaxSpeedSpec {
        schema_version: env_version,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse `public_fact_at_least` with `fact == "permanent_color_is_most_common"`
/// (envelope schema_version 7, `amount == 1`).
pub(crate) fn parse_permanent_color_is_most_common(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PermanentColorIsMostCommonSpec> {
    require_v6(schema_version, FACT_PERMANENT_COLOR_IS_MOST_COMMON)?;
    expect_exact_keys(map, PUBLIC_FACT_KEYS, FACT_PERMANENT_COLOR_IS_MOST_COMMON)?;

    if exact_str(&map["kind"], "condition.kind")? != KIND_PUBLIC_FACT_AT_LEAST {
        return Err(err(format!(
            "condition.kind must be {KIND_PUBLIC_FACT_AT_LEAST:?}"
        )));
    }
    if exact_str(&map["fact"], "condition.fact")? != FACT_PERMANENT_COLOR_IS_MOST_COMMON {
        return Err(err(format!(
            "condition.fact must be {FACT_PERMANENT_COLOR_IS_MOST_COMMON:?}"
        )));
    }
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    let amount = exact_i32(&map["amount"], "condition.amount")?;
    require_null(map, "counter_name", FACT_PERMANENT_COLOR_IS_MOST_COMMON)?;
    require_null(map, "predicate", FACT_PERMANENT_COLOR_IS_MOST_COMMON)?;
    require_null(map, "quantity", FACT_PERMANENT_COLOR_IS_MOST_COMMON)?;

    let color_str = exact_str(&map["fact_parameter"], "condition.fact_parameter")?;
    let color = mana_color_from_symbol(color_str).ok_or_else(|| {
        err(format!(
            "condition.fact_parameter unsupported color `{color_str}`"
        ))
    })?;

    let spec = PermanentColorIsMostCommonSpec {
        schema_version: env_version,
        amount,
        color,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse `controller_more_life_than_opponent` (envelope schema_version 1).
pub(crate) fn parse_controller_more_life_than_opponent(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ControllerMoreLifeThanOpponentSpec> {
    require_v6(schema_version, KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT)?;
    expect_exact_keys(
        map,
        SIMPLE_PUBLIC_COND_KEYS,
        KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT,
    )?;

    if exact_str(&map["kind"], "condition.kind")? != KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT {
        return Err(err(format!(
            "condition.kind must be {KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT:?}"
        )));
    }
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    require_null(map, "amount", KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT)?;
    require_null(map, "counter_name", KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT)?;

    let spec = ControllerMoreLifeThanOpponentSpec {
        schema_version: env_version,
    };
    spec.validate()?;
    Ok(spec)
}

/// Unified v6-gated dispatcher for all 5 Wave 8E public condition families.
pub(crate) fn parse_w8_public_condition(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<W8PublicConditionSpec> {
    require_v6(schema_version, "w8_pub_conditions")?;
    let map = expect_obj(raw, "public condition")?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err("public condition is missing required key `kind`"))?,
        "condition.kind",
    )?;
    match kind {
        KIND_CONTROLLER_CREATURE_NUMERIC_EXISTS => {
            parse_controller_creature_numeric_exists(schema_version, map)
                .map(W8PublicConditionSpec::ControllerCreatureNumericExists)
        }
        KIND_PUBLIC_POWER_AGGREGATE_AT_LEAST => {
            parse_public_power_aggregate_at_least(schema_version, map)
                .map(W8PublicConditionSpec::PublicPowerAggregateAtLeast)
        }
        KIND_CONTROLLER_MAX_SPEED => parse_controller_max_speed(schema_version, map)
            .map(W8PublicConditionSpec::ControllerMaxSpeed),
        KIND_PUBLIC_FACT_AT_LEAST => {
            let fact = map
                .get("fact")
                .and_then(Value::as_str)
                .ok_or_else(|| err("public_fact_at_least requires string `fact`"))?;
            if fact == FACT_PERMANENT_COLOR_IS_MOST_COMMON {
                parse_permanent_color_is_most_common(schema_version, map)
                    .map(W8PublicConditionSpec::PermanentColorIsMostCommon)
            } else {
                Err(err(format!(
                    "unsupported w8_pub_conditions public_fact_at_least fact `{fact}`"
                )))
            }
        }
        KIND_CONTROLLER_MORE_LIFE_THAN_OPPONENT => {
            parse_controller_more_life_than_opponent(schema_version, map)
                .map(W8PublicConditionSpec::ControllerMoreLifeThanOpponent)
        }
        other => Err(err(format!("unsupported w8_pub_conditions kind `{other}`"))),
    }
}

/// Returns true when `raw` matches the envelope kind/fact shape of a condition
/// handled by [`lower_mapped_public_condition`].
fn parse_history_scope(relation: &str) -> LoweringResult<ZoneScope> {
    match relation {
        "controller" => Ok(ZoneScope::Controller),
        "opponent" | "opponents" => Ok(ZoneScope::Opponent),
        "any_player" | "all_players" => Ok(ZoneScope::AllPlayers),
        other => Err(err(format!(
            "history_query.relation unsupported value `{other}`"
        ))),
    }
}

fn lower_mapped_history_condition(
    map: &Map<String, Value>,
    kind: &str,
) -> LoweringResult<PublicCondition> {
    expect_exact_keys(map, HISTORY_CONDITION_KEYS, kind)?;
    let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
    if env_version != 8 {
        return Err(err(format!(
            "{kind} requires envelope schema_version 8, got {env_version}"
        )));
    }
    require_null(map, "counter_name", kind)?;
    let amount = exact_i32(&map["amount"], "condition.amount")?;
    if amount < 0 {
        return Err(err(format!(
            "{kind} amount must be non-negative, got {amount}"
        )));
    }

    let hq = expect_obj(&map["history_query"], "condition.history_query")?;
    expect_exact_keys(hq, HISTORY_QUERY_KEYS, "condition.history_query")?;
    let hq_version = exact_u32(&hq["schema_version"], "history_query.schema_version")?;
    if hq_version != 1 {
        return Err(err(format!(
            "history_query.schema_version must be 1 for mapped history conditions, got {hq_version}"
        )));
    }
    let scope = parse_history_scope(exact_str(&hq["relation"], "history_query.relation")?)?;
    let event = exact_str(&hq["event"], "history_query.event")?;
    let reduction = exact_str(&hq["reduction"], "history_query.reduction")?;
    let types_all = exact_str_list(&hq["types_all"], "history_query.types_all")?;
    let types_any = exact_str_list(&hq["types_any"], "history_query.types_any")?;
    let excluded_types = exact_str_list(&hq["excluded_types"], "history_query.excluded_types")?;

    if event == "creature_attacked"
        && reduction == "count"
        && types_all.is_empty()
        && types_any.is_empty()
        && excluded_types.is_empty()
        && kind == KIND_HISTORY_COUNT_AT_LEAST
        && scope == ZoneScope::Controller
        && amount == 1
    {
        return Ok(PublicCondition::ControllerAttackedThisTurn);
    }

    let metric = match (
        event,
        reduction,
        types_all.as_slice(),
        types_any.as_slice(),
        excluded_types.as_slice(),
    ) {
        ("creature_died", "count", [], [], []) => TurnMetric::CreaturesDied { scope },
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
        ("permanent_entered", "count", [single_type], [], []) => TurnMetric::PermanentsEntered {
            scope,
            card_type: Some(parse_card_type(single_type)?),
            exclude_lands: false,
        },
        ("permanent_left", "count", [], [], []) => TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: false,
        },
        ("permanent_left", "count", [], [], ["land"]) => TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: true,
        },
        ("spell_cast", "count", [], [], []) => TurnMetric::SpellsCast { scope },
        ("spell_cast", "count", [], [], ["creature"]) => {
            TurnMetric::NoncreatureSpellsCast { scope }
        }
        ("spell_cast", "count", [], ["instant", "sorcery"] | ["sorcery", "instant"], []) => {
            TurnMetric::InstantOrSorcerySpellsCast { scope }
        }
        _ => {
            return Err(err(format!(
                "unsupported mapped history_query ({event}, {reduction}, types_all={types_all:?}, types_any={types_any:?}, excluded_types={excluded_types:?})"
            )));
        }
    };

    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    match kind {
        KIND_HISTORY_COUNT_AT_LEAST => Ok(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: amount,
        }),
        KIND_HISTORY_COUNT_AT_MOST => Ok(PublicCondition::QuantityAtMost {
            quantity,
            maximum: amount,
        }),
        _ => unreachable!(),
    }
}

fn is_mapped_public_condition_depth(raw: &Value, depth: usize) -> bool {
    if depth > MAX_PUBLIC_CONDITION_DEPTH {
        return false;
    }
    let Some(map) = raw.as_object() else {
        return false;
    };
    match map.get("kind").and_then(Value::as_str) {
        Some(
            KIND_OPPONENT_LOST_LIFE_THIS_TURN
            | KIND_CONTROLLER_IS_MONARCH
            | KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST
            | KIND_CONTROLLER_DRAW_COUNT_AT_LEAST,
        ) => true,
        Some(KIND_PUBLIC_FACT_AT_LEAST) => matches!(
            map.get("fact").and_then(Value::as_str),
            Some(
                FACT_CONTROLLER_LIFE_GAINED_THIS_TURN
                    | FACT_CONTROLLER_CONTROLS_OWN_COMMANDER
                    | FACT_OPPONENT_LOST_LIFE_THIS_TURN
                    | FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN
                    | FACT_ANY_CREATURE_DIED_THIS_TURN
            )
        ),
        Some(kind @ (KIND_HISTORY_COUNT_AT_LEAST | KIND_HISTORY_COUNT_AT_MOST)) => {
            lower_mapped_history_condition(map, kind).is_ok()
        }
        Some(KIND_ANY | KIND_ALL) => {
            if !has_exact_keys(map, COMPOUND_CONDITION_KEYS)
                || exact_u32(&map["schema_version"], "condition.schema_version").ok() != Some(6)
                || !map["amount"].is_null()
                || !map["counter_name"].is_null()
            {
                return false;
            }
            let Some(terms) = map["terms"].as_array() else {
                return false;
            };
            !terms.is_empty()
                && terms.len() <= MAX_PUBLIC_CONDITION_CHILDREN
                && terms
                    .iter()
                    .all(|term| is_mapped_public_condition_depth(term, depth + 1))
        }
        _ => false,
    }
}

pub(crate) fn is_mapped_public_condition(raw: &Value) -> bool {
    is_mapped_public_condition_depth(raw, 0)
}

fn turn_history_at_least(metric: TurnMetric, minimum: i32) -> PublicCondition {
    PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::TurnHistory(metric),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        minimum,
    }
}

fn validate_stable_condition(condition: PublicCondition) -> LoweringResult<PublicCondition> {
    condition
        .validate_stable()
        .map_err(|e| err(e.to_string()))?;
    Ok(condition)
}

/// Strictly parse and lower public condition envelopes that map directly onto
/// existing runtime `PublicCondition` / `TurnMetric` variants (schema-v6 gated).
pub(crate) fn lower_mapped_public_condition(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<PublicCondition> {
    lower_mapped_public_condition_depth(schema_version, raw, 0)
}

fn lower_mapped_public_condition_depth(
    schema_version: u16,
    raw: &Value,
    depth: usize,
) -> LoweringResult<PublicCondition> {
    require_v6(schema_version, "mapped_public_condition")?;
    if depth > MAX_PUBLIC_CONDITION_DEPTH {
        return Err(err("public condition exceeds maximum nesting depth"));
    }
    let map = expect_obj(raw, "public condition")?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err("public condition is missing required key `kind`"))?,
        "condition.kind",
    )?;
    let condition = match kind {
        KIND_ANY | KIND_ALL => {
            expect_exact_keys(map, COMPOUND_CONDITION_KEYS, kind)?;
            let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
            if env_version != 6 {
                return Err(err(format!(
                    "{kind} requires envelope schema_version 6, got {env_version}"
                )));
            }
            require_null(map, "amount", kind)?;
            require_null(map, "counter_name", kind)?;
            let terms = map["terms"]
                .as_array()
                .ok_or_else(|| err(format!("{kind}.terms must be an array")))?;
            if terms.is_empty() {
                return Err(err("compound public condition cannot be empty"));
            }
            if terms.len() > MAX_PUBLIC_CONDITION_CHILDREN {
                return Err(err(
                    "compound public condition exceeds maximum branch count",
                ));
            }
            let mut conditions = Vec::with_capacity(terms.len());
            for term in terms {
                conditions.push(lower_mapped_public_condition_depth(
                    schema_version,
                    term,
                    depth + 1,
                )?);
            }
            match kind {
                KIND_ALL => PublicCondition::All { conditions },
                KIND_ANY => PublicCondition::Any { conditions },
                _ => unreachable!(),
            }
        }
        KIND_HISTORY_COUNT_AT_LEAST | KIND_HISTORY_COUNT_AT_MOST => {
            lower_mapped_history_condition(map, kind)?
        }
        KIND_PUBLIC_FACT_AT_LEAST => {
            expect_exact_keys(map, PUBLIC_FACT_KEYS, KIND_PUBLIC_FACT_AT_LEAST)?;
            let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
            if env_version != 4 {
                return Err(err(format!(
                    "{KIND_PUBLIC_FACT_AT_LEAST} mapped facts require envelope schema_version 4, got {env_version}"
                )));
            }
            require_null(map, "counter_name", KIND_PUBLIC_FACT_AT_LEAST)?;
            require_null(map, "fact_parameter", KIND_PUBLIC_FACT_AT_LEAST)?;
            require_null(map, "predicate", KIND_PUBLIC_FACT_AT_LEAST)?;
            require_null(map, "quantity", KIND_PUBLIC_FACT_AT_LEAST)?;
            let amount = exact_i32(&map["amount"], "condition.amount")?;
            let fact = exact_str(&map["fact"], "condition.fact")?;
            match fact {
                FACT_CONTROLLER_LIFE_GAINED_THIS_TURN => {
                    if amount < 0 {
                        return Err(err(format!(
                            "{FACT_CONTROLLER_LIFE_GAINED_THIS_TURN} amount must be non-negative, got {amount}"
                        )));
                    }
                    turn_history_at_least(
                        TurnMetric::LifeGained {
                            scope: ZoneScope::Controller,
                        },
                        amount,
                    )
                }
                FACT_CONTROLLER_CONTROLS_OWN_COMMANDER => {
                    if amount != 1 {
                        return Err(err(format!(
                            "{FACT_CONTROLLER_CONTROLS_OWN_COMMANDER} requires amount == 1, got {amount}"
                        )));
                    }
                    PublicCondition::ControllerControlsOwnCommander
                }
                FACT_OPPONENT_LOST_LIFE_THIS_TURN => {
                    if amount != 1 {
                        return Err(err(format!(
                            "{FACT_OPPONENT_LOST_LIFE_THIS_TURN} requires amount == 1, got {amount}"
                        )));
                    }
                    turn_history_at_least(
                        TurnMetric::LifeLost {
                            scope: ZoneScope::Opponent,
                        },
                        1,
                    )
                }
                FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN => {
                    if amount != 1 {
                        return Err(err(format!(
                            "{FACT_CONTROLLER_TOKENS_CREATED_THIS_TURN} requires amount == 1, got {amount}"
                        )));
                    }
                    PublicCondition::ControllerCreatedTokenThisTurn
                }
                FACT_ANY_CREATURE_DIED_THIS_TURN => {
                    if amount < 0 {
                        return Err(err(format!(
                            "{FACT_ANY_CREATURE_DIED_THIS_TURN} amount must be non-negative, got {amount}"
                        )));
                    }
                    turn_history_at_least(
                        TurnMetric::CreaturesDied {
                            scope: ZoneScope::AllPlayers,
                        },
                        amount,
                    )
                }
                other => {
                    return Err(err(format!(
                        "unsupported mapped public_fact_at_least fact `{other}`"
                    )));
                }
            }
        }
        KIND_OPPONENT_LOST_LIFE_THIS_TURN => {
            expect_exact_keys(
                map,
                LEGACY_OPPONENT_LOST_LIFE_KEYS,
                KIND_OPPONENT_LOST_LIFE_THIS_TURN,
            )?;
            require_null(map, "card_type", KIND_OPPONENT_LOST_LIFE_THIS_TURN)?;
            let minimum = if map["minimum"].is_null() {
                1
            } else {
                let value = exact_i32(&map["minimum"], "condition.minimum")?;
                if value < 1 {
                    return Err(err(format!(
                        "{KIND_OPPONENT_LOST_LIFE_THIS_TURN} minimum must be >= 1, got {value}"
                    )));
                }
                value
            };
            turn_history_at_least(
                TurnMetric::LifeLost {
                    scope: ZoneScope::Opponent,
                },
                minimum,
            )
        }
        KIND_CONTROLLER_IS_MONARCH => {
            expect_exact_keys(map, SIMPLE_PUBLIC_COND_KEYS, KIND_CONTROLLER_IS_MONARCH)?;
            let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
            if env_version != 1 {
                return Err(err(format!(
                    "{KIND_CONTROLLER_IS_MONARCH} requires envelope schema_version 1, got {env_version}"
                )));
            }
            require_null(map, "amount", KIND_CONTROLLER_IS_MONARCH)?;
            require_null(map, "counter_name", KIND_CONTROLLER_IS_MONARCH)?;
            PublicCondition::ControllerIsMonarch
        }
        KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST => {
            expect_exact_keys(
                map,
                SIMPLE_PUBLIC_COND_KEYS,
                KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST,
            )?;
            let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
            if env_version != 1 {
                return Err(err(format!(
                    "{KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST} requires envelope schema_version 1, got {env_version}"
                )));
            }
            require_null(
                map,
                "counter_name",
                KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST,
            )?;
            let amount = exact_i32(&map["amount"], "condition.amount")?;
            if amount < 0 {
                return Err(err(format!(
                    "{KIND_CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST} amount must be non-negative, got {amount}"
                )));
            }
            turn_history_at_least(
                TurnMetric::NoncreatureSpellsCast {
                    scope: ZoneScope::Controller,
                },
                amount,
            )
        }
        KIND_CONTROLLER_DRAW_COUNT_AT_LEAST => {
            expect_exact_keys(
                map,
                SIMPLE_PUBLIC_COND_KEYS,
                KIND_CONTROLLER_DRAW_COUNT_AT_LEAST,
            )?;
            let env_version = exact_u32(&map["schema_version"], "condition.schema_version")?;
            if env_version != 1 {
                return Err(err(format!(
                    "{KIND_CONTROLLER_DRAW_COUNT_AT_LEAST} requires envelope schema_version 1, got {env_version}"
                )));
            }
            require_null(map, "counter_name", KIND_CONTROLLER_DRAW_COUNT_AT_LEAST)?;
            let amount = exact_i32(&map["amount"], "condition.amount")?;
            if amount < 0 {
                return Err(err(format!(
                    "{KIND_CONTROLLER_DRAW_COUNT_AT_LEAST} amount must be non-negative, got {amount}"
                )));
            }
            turn_history_at_least(
                TurnMetric::CardsDrawn {
                    scope: ZoneScope::Controller,
                },
                amount,
            )
        }
        other => {
            return Err(err(format!(
                "unsupported mapped public condition kind `{other}`"
            )));
        }
    };
    validate_stable_condition(condition)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn creature_numeric_payload(
        characteristic: &str,
        comparison: &str,
        value: i32,
        exclude_ref: Value,
    ) -> Value {
        json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_creature_numeric_exists",
            "predicate": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "commander": null,
                "controller": null,
                "exclude_ref": exclude_ref,
                "excluded_controllers": [],
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "keywords_none": [],
                "known_to_actor": null,
                "minimum_color_count": null,
                "numeric_characteristic": {
                    "characteristic": characteristic,
                    "comparison": comparison,
                    "value": value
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
        })
    }

    fn power_agg_payload(
        agg_version: u32,
        characteristic: &str,
        reduction: &str,
        amount: i32,
    ) -> Value {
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
                "reduction": reduction,
                "schema_version": agg_version
            },
            "amount": amount,
            "counter_name": null,
            "kind": "public_power_aggregate_at_least",
            "schema_version": 9
        })
    }

    #[test]
    fn controller_creature_numeric_exists_variants_reject_and_prev6() {
        let p4 = creature_numeric_payload("power", "at_least", 4, Value::Null);
        assert!(parse_w8_public_condition(5, &p4).is_err());

        let parsed = parse_w8_public_condition(6, &p4).unwrap();
        assert_eq!(
            parsed,
            W8PublicConditionSpec::ControllerCreatureNumericExists(
                ControllerCreatureNumericExistsSpec {
                    schema_version: 5,
                    numeric_characteristic: NumericCharacteristicSpec {
                        characteristic: NumericCharacteristicKind::Power,
                        comparison: NumericComparison::AtLeast,
                        value: 4,
                    },
                    exclude_ref: None,
                }
            )
        );

        let excl =
            creature_numeric_payload("toughness", "at_most", 2, json!("$source.zone_object"));
        let parsed_excl = parse_w8_public_condition(6, &excl).unwrap();
        assert_eq!(
            parsed_excl,
            W8PublicConditionSpec::ControllerCreatureNumericExists(
                ControllerCreatureNumericExistsSpec {
                    schema_version: 5,
                    numeric_characteristic: NumericCharacteristicSpec {
                        characteristic: NumericCharacteristicKind::Toughness,
                        comparison: NumericComparison::AtMost,
                        value: 2,
                    },
                    exclude_ref: Some(CreatureExcludeRef::SourceZoneObject),
                }
            )
        );

        let mut bad_extra = p4.clone();
        bad_extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(parse_w8_public_condition(6, &bad_extra).is_err());

        let bad_cmp = creature_numeric_payload("power", "greater_than", 4, Value::Null);
        assert!(parse_w8_public_condition(6, &bad_cmp).is_err());
    }

    #[test]
    fn public_power_aggregate_at_least_sum_distinct_and_rejects() {
        let sum_payload = power_agg_payload(1, "power", "sum", 8);
        assert!(parse_w8_public_condition(5, &sum_payload).is_err());
        assert_eq!(
            parse_w8_public_condition(6, &sum_payload).unwrap(),
            W8PublicConditionSpec::PublicPowerAggregateAtLeast(PublicPowerAggregateAtLeastSpec {
                schema_version: 9,
                aggregate_schema_version: 1,
                characteristic: NumericCharacteristicKind::Power,
                controller_relation: AggregateControllerRelation::SourceController,
                reduction: PowerAggregateReduction::Sum,
                amount: 8,
            })
        );

        let distinct_payload = power_agg_payload(2, "power", "distinct_count", 3);
        assert_eq!(
            parse_w8_public_condition(6, &distinct_payload).unwrap(),
            W8PublicConditionSpec::PublicPowerAggregateAtLeast(PublicPowerAggregateAtLeastSpec {
                schema_version: 9,
                aggregate_schema_version: 2,
                characteristic: NumericCharacteristicKind::Power,
                controller_relation: AggregateControllerRelation::SourceController,
                reduction: PowerAggregateReduction::DistinctCount,
                amount: 3,
            })
        );

        let toughness_payload = power_agg_payload(1, "toughness", "sum", 10);
        assert_eq!(
            parse_w8_public_condition(6, &toughness_payload).unwrap(),
            W8PublicConditionSpec::PublicPowerAggregateAtLeast(PublicPowerAggregateAtLeastSpec {
                schema_version: 9,
                aggregate_schema_version: 1,
                characteristic: NumericCharacteristicKind::Toughness,
                controller_relation: AggregateControllerRelation::SourceController,
                reduction: PowerAggregateReduction::Sum,
                amount: 10,
            })
        );

        let mismatch = power_agg_payload(1, "power", "distinct_count", 3);
        assert!(parse_w8_public_condition(6, &mismatch).is_err());

        let zero_amount = power_agg_payload(1, "power", "sum", 0);
        assert!(parse_w8_public_condition(6, &zero_amount).is_err());
    }

    #[test]
    fn controller_max_speed_positive_reject_and_prev6() {
        let payload = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_max_speed",
            "schema_version": 1
        });
        assert!(parse_w8_public_condition(5, &payload).is_err());
        assert_eq!(
            parse_w8_public_condition(6, &payload).unwrap(),
            W8PublicConditionSpec::ControllerMaxSpeed(ControllerMaxSpeedSpec { schema_version: 1 })
        );

        let bad_amount = json!({
            "amount": 4,
            "counter_name": null,
            "kind": "controller_max_speed",
            "schema_version": 1
        });
        assert!(parse_w8_public_condition(6, &bad_amount).is_err());
    }

    #[test]
    fn permanent_color_is_most_common_all_colors_reject_colorless_and_prev6() {
        for (sym, expected) in [
            ("W", ManaColor::White),
            ("U", ManaColor::Blue),
            ("B", ManaColor::Black),
            ("R", ManaColor::Red),
            ("G", ManaColor::Green),
        ] {
            let payload = json!({
                "amount": 1,
                "counter_name": null,
                "fact": "permanent_color_is_most_common",
                "fact_parameter": sym,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 7
            });
            assert!(parse_w8_public_condition(5, &payload).is_err());
            assert_eq!(
                parse_w8_public_condition(6, &payload).unwrap(),
                W8PublicConditionSpec::PermanentColorIsMostCommon(PermanentColorIsMostCommonSpec {
                    schema_version: 7,
                    amount: 1,
                    color: expected,
                })
            );
        }

        let colorless = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "permanent_color_is_most_common",
            "fact_parameter": "C",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 7
        });
        assert!(parse_w8_public_condition(6, &colorless).is_err());

        let bad_amount = json!({
            "amount": 2,
            "counter_name": null,
            "fact": "permanent_color_is_most_common",
            "fact_parameter": "G",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 7
        });
        assert!(parse_w8_public_condition(6, &bad_amount).is_err());
    }

    #[test]
    fn controller_more_life_than_opponent_positive_reject_and_prev6() {
        let payload = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_more_life_than_opponent",
            "schema_version": 1
        });
        assert!(parse_w8_public_condition(5, &payload).is_err());
        assert_eq!(
            parse_w8_public_condition(6, &payload).unwrap(),
            W8PublicConditionSpec::ControllerMoreLifeThanOpponent(
                ControllerMoreLifeThanOpponentSpec { schema_version: 1 }
            )
        );

        let bad_ver = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_more_life_than_opponent",
            "schema_version": 2
        });
        assert!(parse_w8_public_condition(6, &bad_ver).is_err());
    }

    #[test]
    fn mapped_public_fact_at_least_variants_and_rejects() {
        let life_gained = json!({
            "amount": 4,
            "counter_name": null,
            "fact": "controller_life_gained_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(is_mapped_public_condition(&life_gained));
        assert!(lower_mapped_public_condition(5, &life_gained).is_err());
        assert_eq!(
            lower_mapped_public_condition(6, &life_gained).unwrap(),
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 4,
            }
        );

        let commander = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "controller_controls_own_commander",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert_eq!(
            lower_mapped_public_condition(6, &commander).unwrap(),
            PublicCondition::ControllerControlsOwnCommander
        );

        let opp_lost = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "opponent_lost_life_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert_eq!(
            lower_mapped_public_condition(6, &opp_lost).unwrap(),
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

        let tokens = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "controller_tokens_created_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert_eq!(
            lower_mapped_public_condition(6, &tokens).unwrap(),
            PublicCondition::ControllerCreatedTokenThisTurn
        );

        let bad_tokens_amt = json!({
            "amount": 2,
            "counter_name": null,
            "fact": "controller_tokens_created_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_mapped_public_condition(6, &bad_tokens_amt).is_err());

        let bad_ver = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "controller_controls_own_commander",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 5
        });
        assert!(lower_mapped_public_condition(6, &bad_ver).is_err());

        let bad_param = json!({
            "amount": 4,
            "counter_name": null,
            "fact": "controller_life_gained_this_turn",
            "fact_parameter": "opponent",
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_mapped_public_condition(6, &bad_param).is_err());
    }

    #[test]
    fn mapped_standalone_public_conditions_and_rejects() {
        let monarch = json!({
            "amount": null,
            "counter_name": null,
            "kind": "controller_is_monarch",
            "schema_version": 1
        });
        assert!(is_mapped_public_condition(&monarch));
        assert!(lower_mapped_public_condition(5, &monarch).is_err());
        assert_eq!(
            lower_mapped_public_condition(6, &monarch).unwrap(),
            PublicCondition::ControllerIsMonarch
        );

        let noncreature = json!({
            "amount": 1,
            "counter_name": null,
            "kind": "controller_noncreature_spell_cast_count_at_least",
            "schema_version": 1
        });
        assert_eq!(
            lower_mapped_public_condition(6, &noncreature).unwrap(),
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::NoncreatureSpellsCast {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            }
        );

        let draw = json!({
            "amount": 2,
            "counter_name": null,
            "kind": "controller_draw_count_at_least",
            "schema_version": 1
        });
        assert_eq!(
            lower_mapped_public_condition(6, &draw).unwrap(),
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

        let legacy_opp_lost = json!({
            "card_type": null,
            "kind": "opponent_lost_life_this_turn",
            "minimum": null
        });
        assert!(is_mapped_public_condition(&legacy_opp_lost));
        assert_eq!(
            lower_mapped_public_condition(6, &legacy_opp_lost).unwrap(),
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

        let bad_legacy_type = json!({
            "card_type": "creature",
            "kind": "opponent_lost_life_this_turn",
            "minimum": null
        });
        assert!(lower_mapped_public_condition(6, &bad_legacy_type).is_err());

        let bad_legacy_min = json!({
            "card_type": null,
            "kind": "opponent_lost_life_this_turn",
            "minimum": 0
        });
        assert!(lower_mapped_public_condition(6, &bad_legacy_min).is_err());

        let bad_draw_neg = json!({
            "amount": -1,
            "counter_name": null,
            "kind": "controller_draw_count_at_least",
            "schema_version": 1
        });
        assert!(lower_mapped_public_condition(6, &bad_draw_neg).is_err());

        let unmapped = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "unknown_public_fact",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(!is_mapped_public_condition(&unmapped));
        assert!(lower_mapped_public_condition(6, &unmapped).is_err());

        let any_creature_died = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "any_creature_died_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(is_mapped_public_condition(&any_creature_died));
        assert!(lower_mapped_public_condition(5, &any_creature_died).is_err());
        assert_eq!(
            lower_mapped_public_condition(6, &any_creature_died).unwrap(),
            turn_history_at_least(
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                },
                1,
            )
        );
    }

    #[test]
    fn mapped_history_v8_and_compound_v6_conditions_and_rejects() {
        let creature_died = json!({
            "amount": 5,
            "counter_name": null,
            "history_query": {
                "event": "creature_died",
                "excluded_types": [],
                "reduction": "count",
                "relation": "any_player",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_least",
            "schema_version": 8
        });
        assert!(is_mapped_public_condition(&creature_died));
        assert!(lower_mapped_public_condition(5, &creature_died).is_err());
        assert_eq!(
            lower_mapped_public_condition(6, &creature_died).unwrap(),
            turn_history_at_least(
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                },
                5,
            )
        );

        let creature_entered = json!({
            "amount": 2,
            "counter_name": null,
            "history_query": {
                "event": "permanent_entered",
                "excluded_types": [],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 1,
                "types_all": ["creature"],
                "types_any": []
            },
            "kind": "history_count_at_least",
            "schema_version": 8
        });
        assert!(is_mapped_public_condition(&creature_entered));
        assert_eq!(
            lower_mapped_public_condition(6, &creature_entered).unwrap(),
            turn_history_at_least(
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: Some(_np_rules_native::game::artifacts::CardType::Creature),
                    exclude_lands: false,
                },
                2,
            )
        );

        let nonland_left = json!({
            "amount": 1,
            "counter_name": null,
            "history_query": {
                "event": "permanent_left",
                "excluded_types": ["land"],
                "reduction": "count",
                "relation": "any_player",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_least",
            "schema_version": 8
        });
        assert!(is_mapped_public_condition(&nonland_left));
        assert_eq!(
            lower_mapped_public_condition(6, &nonland_left).unwrap(),
            turn_history_at_least(
                TurnMetric::PermanentsLeft {
                    scope: ZoneScope::AllPlayers,
                    exclude_lands: true,
                },
                1,
            )
        );

        let attacked_once = json!({
            "amount": 1,
            "counter_name": null,
            "history_query": {
                "event": "creature_attacked",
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
        assert!(is_mapped_public_condition(&attacked_once));
        assert_eq!(
            lower_mapped_public_condition(6, &attacked_once).unwrap(),
            PublicCondition::ControllerAttackedThisTurn
        );

        let compound_any = json!({
            "amount": null,
            "counter_name": null,
            "kind": "any",
            "schema_version": 6,
            "terms": [creature_died, nonland_left]
        });
        assert!(is_mapped_public_condition(&compound_any));
        assert_eq!(
            lower_mapped_public_condition(6, &compound_any).unwrap(),
            PublicCondition::Any {
                conditions: vec![
                    turn_history_at_least(
                        TurnMetric::CreaturesDied {
                            scope: ZoneScope::AllPlayers,
                        },
                        5,
                    ),
                    turn_history_at_least(
                        TurnMetric::PermanentsLeft {
                            scope: ZoneScope::AllPlayers,
                            exclude_lands: true,
                        },
                        1,
                    ),
                ],
            }
        );

        // Negated raid (amount 0 creature_attacked) and unrepresented events reject cleanly.
        let negated_raid = json!({
            "amount": 0,
            "counter_name": null,
            "history_query": {
                "event": "creature_attacked",
                "excluded_types": [],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_most",
            "schema_version": 8
        });
        assert!(!is_mapped_public_condition(&negated_raid));
        assert!(lower_mapped_public_condition(6, &negated_raid).is_err());

        let spell_warped = json!({
            "amount": 1,
            "counter_name": null,
            "history_query": {
                "event": "spell_warped",
                "excluded_types": [],
                "reduction": "count",
                "relation": "any_player",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_least",
            "schema_version": 8
        });
        assert!(!is_mapped_public_condition(&spell_warped));
        assert!(lower_mapped_public_condition(6, &spell_warped).is_err());

        let subtype_entered_v14 = json!({
            "amount": 1,
            "counter_name": null,
            "history_query": {
                "creature_subtype": "angel",
                "event": "permanent_entered",
                "excluded_types": [],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 14,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_least",
            "schema_version": 8
        });
        assert!(!is_mapped_public_condition(&subtype_entered_v14));
        assert!(lower_mapped_public_condition(6, &subtype_entered_v14).is_err());

        let nonland_entered_most = json!({
            "amount": 0,
            "counter_name": null,
            "history_query": {
                "event": "permanent_entered",
                "excluded_types": ["land"],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            },
            "kind": "history_count_at_most",
            "schema_version": 8
        });
        assert!(is_mapped_public_condition(&nonland_entered_most));
        assert_eq!(
            lower_mapped_public_condition(6, &nonland_entered_most).unwrap(),
            PublicCondition::QuantityAtMost {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                        scope: ZoneScope::Controller,
                        card_type: None,
                        exclude_lands: true,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                maximum: 0,
            }
        );

        let empty_compound = json!({
            "amount": null,
            "counter_name": null,
            "kind": "all",
            "schema_version": 6,
            "terms": []
        });
        assert!(!is_mapped_public_condition(&empty_compound));
        assert!(lower_mapped_public_condition(6, &empty_compound).is_err());
    }
}
