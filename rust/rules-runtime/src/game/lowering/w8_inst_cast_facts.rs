//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_inst_cast_facts;`
//! 2. In `lowering/instructions.rs` (`lower_conditional`, `"apply_if_public_condition"`):
//!      - Before the existing `cast_fact` rejection / `KICKED_V6_KEYS` check, dispatch
//!        nodes carrying `cast_fact` (other than the existing v4/v5 `$context.kicked`
//!        envelope without `target_binding`) to:
//!          `super::w8_inst_cast_facts::parse_apply_if_cast_fact_envelope(ctx.schema_version, map)`
//!      - Optionally delegate `cast_fact` validation in
//!        `w7_inst_flow_special::validate_cast_fact_envelope` to
//!        `super::w8_inst_cast_facts::parse_cast_fact_condition(ctx.schema_version, map)`.
//! 3. In `artifacts/instruction.rs` / runtime `EffectCondition`:
//!      - Wire each `CastFactConditionSpec` variant to its concrete runtime
//!        `EffectCondition` / `PublicCondition` variant once cast-history tracking
//!        (`mana_spent_units`, `main_phase_cast`, `cast_origin`,
//!        `paid_sacrifice_characteristic`, `declared_cast_costs`,
//!        `paid_alternative_cast`, `was_foretold`, `other_spell_cast_this_turn`,
//!        `paid_activation_card_types`) and kicked `target_binding` lowering are added.
//! 4. Child instruction bodies (`effects`, `otherwise_effects`) validated as non-empty
//!    object arrays here MUST be lowered via `lower_child_ops` with
//!    `InstructionBranch::Then` / `InstructionBranch::Else` during full integration.
//!
//! Wave 8E (`w8_inst_cast_facts`): strict typed specs, validators, and
//! `schema_version >= 6` gating for `apply_if_public_condition` `cast_fact`
//! envelopes audited from `np_project_v6_wave7_final/results.jsonl` and
//! `corpus_enriched_jsonl` (51 blocked `unsupported field cast_fact` cards /
//! 55 nodes + 6 blocked kicked `target_binding` cards / 6 nodes + 1
//! `paid_activation_card_types_value` corpus node = 58 cards / 62 nodes total).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_str_list,
    exact_u16, exact_u32, mana_color_from_symbol,
};
use crate::game::artifacts::ManaColor;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_CAST_FACT_SCHEMA_VERSION: u16 = 6;

pub const OP_APPLY_IF_PUBLIC_CONDITION: &str = "apply_if_public_condition";
const CONTROLLER_PLAYER_REF: &str = "$controller";

const STANDARD_ENVELOPE_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "player",
    "cast_fact",
    "condition",
    "effects",
    "otherwise_effects",
    "mechanic_ids",
    "otherwise_mechanic_ids",
    "prefix_mechanic_ids",
    "minimum",
    "target_binding",
];

// ---------------------------------------------------------------------------
// Shared strict helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, family: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_CAST_FACT_SCHEMA_VERSION {
        return Err(err(format!(
            "{family} requires schema_version >= {MIN_W8_CAST_FACT_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    required: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    expect_allowed_keys(map, required, label)
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))
}

fn parse_mana_type_symbol(value: &Value, label: &str) -> LoweringResult<ManaColor> {
    let raw = exact_str(value, label)?;
    // Corpus encodes exact uppercase single-letter symbols (`W`, `U`, `B`, `R`, `G`, `C`).
    if !matches!(raw, "W" | "U" | "B" | "R" | "G" | "C") {
        return Err(err(format!(
            "{label} must be one of `W`, `U`, `B`, `R`, `G`, `C`, got `{raw}`"
        )));
    }
    mana_color_from_symbol(raw)
        .ok_or_else(|| err(format!("{label} failed to map mana symbol `{raw}`")))
}

fn is_valid_instance_id(raw: &str) -> bool {
    if raw.is_empty() {
        return false;
    }
    raw.split(':').all(|seg| {
        !seg.is_empty()
            && seg
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    })
}

fn parse_nonempty_instance_id(value: &Value, label: &str) -> LoweringResult<String> {
    let raw = exact_nonempty_str(value, label)?;
    if !is_valid_instance_id(raw) {
        return Err(err(format!("{label} must be a valid instance id, got `{raw}`")));
    }
    Ok(raw.to_string())
}

fn parse_string_vec_field(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    match map.get(key) {
        None => Ok(Vec::new()),
        Some(value) => exact_str_list(value, &format!("{label}.{key}"))
            .map(|items| items.into_iter().map(str::to_string).collect()),
    }
}

fn parse_effect_list(
    value: &Value,
    label: &str,
    allow_empty: bool,
) -> LoweringResult<Vec<Value>> {
    let arr = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be an array")))?;
    if !allow_empty && arr.is_empty() {
        return Err(err(format!("{label} must be a non-empty array")));
    }
    for (idx, item) in arr.iter().enumerate() {
        if !item.is_object() {
            return Err(err(format!("{label}[{idx}] must be an instruction object")));
        }
    }
    Ok(arr.clone())
}

fn validate_optional_otherwise_pair(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<(Vec<Value>, Vec<String>)> {
    let otherwise_effects = match map.get("otherwise_effects") {
        None => {
            if map.contains_key("otherwise_mechanic_ids") {
                return Err(err(format!(
                    "{label} has `otherwise_mechanic_ids` without `otherwise_effects`"
                )));
            }
            Vec::new()
        }
        Some(val) => parse_effect_list(val, &format!("{label}.otherwise_effects"), false)?,
    };
    let otherwise_mechanic_ids = parse_string_vec_field(map, "otherwise_mechanic_ids", label)?;
    Ok((otherwise_effects, otherwise_mechanic_ids))
}

// ---------------------------------------------------------------------------
// Strict typed specs (`#[serde(deny_unknown_fields)]`)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CastOriginConditionKind {
    CastFromGraveyard,
    CastFromExile,
    CastFromNonhand,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidSacrificeConditionKind {
    PaidSacrificeCharacteristic,
    PaidSacrificeSuspected,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastManaSpentAtLeastSpec {
    pub mana_type: ManaColor,
    pub minimum: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidSacrificeCharacteristicSpec {
    pub cast_fact_schema_version: u16,
    pub condition_kind: PaidSacrificeConditionKind,
    pub subject: String,
    pub trait_name: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredCastCostSpec {
    pub cost_kind: String,
    pub instance_id: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidAlternativeCastSpec {
    pub condition_schema_version: u16,
    pub method: String,
    pub cost_text: Option<String>,
    pub line_index: Option<u32>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXMinimumSpec {
    pub minimum: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidActivationCardTypesSpec {
    pub minimum: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetCountParameterSpec {
    pub schema_version: u16,
    pub parameter: String,
    pub selection: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KickedTargetBranchSpec {
    pub categories: Vec<String>,
    pub zones: Vec<String>,
    pub count: Option<u32>,
    pub count_parameter: Option<TargetCountParameterSpec>,
    pub types_any: Vec<String>,
    pub types_none: Vec<String>,
    pub controller_relation: Option<String>,
    pub owner_relation: Option<String>,
    pub player_relation: Option<String>,
    pub mana_value_max: Option<u32>,
    pub source_exclusion: Option<bool>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KickedTargetBindingSpec {
    pub schema_version: u16,
    pub normal: KickedTargetBranchSpec,
    pub kicked: KickedTargetBranchSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum CastFactConditionSpec {
    ManaSpentAtLeast(CastManaSpentAtLeastSpec),
    CastDuringOwnMainPhase,
    CastOrigin {
        origin: CastOriginConditionKind,
    },
    PaidSacrificeCharacteristic(PaidSacrificeCharacteristicSpec),
    DeclaredCastCost(DeclaredCastCostSpec),
    PaidAlternativeCast(PaidAlternativeCastSpec),
    ForetoldCast,
    AnnouncedXAdditionalTokens(AnnouncedXMinimumSpec),
    OtherSpellCastThisTurn,
    KickedCastWithTargetBinding(KickedTargetBindingSpec),
    PaidActivationCardTypes(PaidActivationCardTypesSpec),
}

/// Fully validated `apply_if_public_condition` envelope with a Wave 8E `cast_fact`.
///
/// Child instructions (`effects`, `otherwise_effects`) are preserved verbatim as
/// validated JSON objects for handoff to `lower_child_ops` during integration.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastFactConditionalEnvelope {
    pub node_schema_version: u16,
    pub condition: CastFactConditionSpec,
    pub effects: Vec<Value>,
    pub otherwise_effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub prefix_mechanic_ids: Vec<String>,
}

// ---------------------------------------------------------------------------
// Per-family condition parsers
// ---------------------------------------------------------------------------

fn parse_mana_spent_pair(
    cast_fact: &Map<String, Value>,
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    expect_exact_keys(
        cast_fact,
        &["kind", "schema_version", "mana_type"],
        &format!("{label}.cast_fact"),
    )?;
    if exact_u16(req_field(cast_fact, "schema_version", label)?, "cast_fact.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.cast_fact (`cast_mana_spent_units`) requires schema_version 1"
        )));
    }
    let fact_mana = parse_mana_type_symbol(
        req_field(cast_fact, "mana_type", label)?,
        &format!("{label}.cast_fact.mana_type"),
    )?;

    expect_exact_keys(
        condition,
        &["kind", "schema_version", "mana_type", "minimum"],
        &format!("{label}.condition"),
    )?;
    if exact_str(req_field(condition, "kind", label)?, "condition.kind")? != "mana_spent_at_least" {
        return Err(err(format!(
            "{label} requires condition.kind `mana_spent_at_least` for `cast_mana_spent_units`"
        )));
    }
    if exact_u16(req_field(condition, "schema_version", label)?, "condition.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.condition (`mana_spent_at_least`) requires schema_version 1"
        )));
    }
    let cond_mana = parse_mana_type_symbol(
        req_field(condition, "mana_type", label)?,
        &format!("{label}.condition.mana_type"),
    )?;
    if fact_mana != cond_mana {
        return Err(err(format!(
            "{label} mana_type mismatch between cast_fact ({fact_mana:?}) and condition ({cond_mana:?})"
        )));
    }
    let minimum = exact_u32(
        req_field(condition, "minimum", label)?,
        &format!("{label}.condition.minimum"),
    )?;
    if minimum == 0 {
        return Err(err(format!(
            "{label}.condition.minimum must be >= 1"
        )));
    }
    Ok(CastFactConditionSpec::ManaSpentAtLeast(
        CastManaSpentAtLeastSpec {
            mana_type: fact_mana,
            minimum,
        },
    ))
}

fn parse_simple_v1_condition(
    condition: &Map<String, Value>,
    expected_kind: &str,
    label: &str,
) -> LoweringResult<()> {
    expect_exact_keys(condition, &["kind", "schema_version"], &format!("{label}.condition"))?;
    let actual_kind = exact_str(req_field(condition, "kind", label)?, "condition.kind")?;
    if actual_kind != expected_kind {
        return Err(err(format!(
            "{label}.condition.kind expected `{expected_kind}`, got `{actual_kind}`"
        )));
    }
    if exact_u16(req_field(condition, "schema_version", label)?, "condition.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.condition (`{expected_kind}`) requires schema_version 1"
        )));
    }
    Ok(())
}

fn parse_cast_origin_condition(
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    expect_exact_keys(condition, &["kind", "schema_version"], &format!("{label}.condition"))?;
    if exact_u16(req_field(condition, "schema_version", label)?, "condition.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.condition for `$context.cast_origin` requires schema_version 1"
        )));
    }
    let origin = match exact_str(req_field(condition, "kind", label)?, "condition.kind")? {
        "cast_from_graveyard" => CastOriginConditionKind::CastFromGraveyard,
        "cast_from_exile" => CastOriginConditionKind::CastFromExile,
        "cast_from_nonhand" => CastOriginConditionKind::CastFromNonhand,
        other => {
            return Err(err(format!(
                "{label} has unsupported `$context.cast_origin` condition kind `{other}`"
            )));
        }
    };
    Ok(CastFactConditionSpec::CastOrigin { origin })
}

fn parse_paid_sacrifice_condition_obj(
    obj: &Map<String, Value>,
    label: &str,
) -> LoweringResult<(PaidSacrificeConditionKind, String, String)> {
    expect_exact_keys(obj, &["kind", "schema_version", "subject", "trait"], label)?;
    if exact_u16(req_field(obj, "schema_version", label)?, &format!("{label}.schema_version"))? != 1
    {
        return Err(err(format!("{label} requires schema_version 1")));
    }
    let kind = match exact_str(req_field(obj, "kind", label)?, &format!("{label}.kind"))? {
        "paid_sacrifice_characteristic" => PaidSacrificeConditionKind::PaidSacrificeCharacteristic,
        "paid_sacrifice_suspected" => PaidSacrificeConditionKind::PaidSacrificeSuspected,
        other => {
            return Err(err(format!(
                "{label} has unsupported condition kind `{other}`"
            )));
        }
    };
    let subject = exact_nonempty_str(req_field(obj, "subject", label)?, &format!("{label}.subject"))?
        .to_string();
    let trait_name = exact_nonempty_str(req_field(obj, "trait", label)?, &format!("{label}.trait"))?
        .to_string();
    if kind == PaidSacrificeConditionKind::PaidSacrificeSuspected && trait_name != "suspected" {
        return Err(err(format!(
            "{label} with kind `paid_sacrifice_suspected` requires trait `suspected`, got `{trait_name}`"
        )));
    }
    Ok((kind, subject, trait_name))
}

fn parse_paid_sacrifice_pair(
    cast_fact: &Map<String, Value>,
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    expect_exact_keys(
        cast_fact,
        &["kind", "schema_version", "condition"],
        &format!("{label}.cast_fact"),
    )?;
    let fact_sv = exact_u16(
        req_field(cast_fact, "schema_version", label)?,
        "cast_fact.schema_version",
    )?;
    if !matches!(fact_sv, 1 | 2 | 3) {
        return Err(err(format!(
            "{label}.cast_fact (`paid_sacrifice_characteristic_value`) requires schema_version 1|2|3, got {fact_sv}"
        )));
    }
    let fact_cond_obj = expect_obj(
        req_field(cast_fact, "condition", label)?,
        &format!("{label}.cast_fact.condition"),
    )?;
    let fact_parsed = parse_paid_sacrifice_condition_obj(
        fact_cond_obj,
        &format!("{label}.cast_fact.condition"),
    )?;
    let top_parsed =
        parse_paid_sacrifice_condition_obj(condition, &format!("{label}.condition"))?;
    if fact_parsed != top_parsed {
        return Err(err(format!(
            "{label} mismatch between cast_fact.condition and condition"
        )));
    }
    if fact_parsed.0 == PaidSacrificeConditionKind::PaidSacrificeSuspected && fact_sv != 3 {
        return Err(err(format!(
            "{label} `paid_sacrifice_suspected` requires cast_fact.schema_version 3, got {fact_sv}"
        )));
    }
    Ok(CastFactConditionSpec::PaidSacrificeCharacteristic(
        PaidSacrificeCharacteristicSpec {
            cast_fact_schema_version: fact_sv,
            condition_kind: fact_parsed.0,
            subject: fact_parsed.1,
            trait_name: fact_parsed.2,
        },
    ))
}

fn parse_declared_cast_cost_condition(
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    expect_exact_keys(
        condition,
        &["kind", "schema_version", "cost_kind", "instance_id"],
        &format!("{label}.condition"),
    )?;
    if exact_str(req_field(condition, "kind", label)?, "condition.kind")? != "declared_cast_cost" {
        return Err(err(format!(
            "{label} requires condition.kind `declared_cast_cost`"
        )));
    }
    if exact_u16(req_field(condition, "schema_version", label)?, "condition.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.condition (`declared_cast_cost`) requires schema_version 1"
        )));
    }
    let cost_kind = exact_nonempty_str(
        req_field(condition, "cost_kind", label)?,
        &format!("{label}.condition.cost_kind"),
    )?
    .to_string();
    let instance_id = parse_nonempty_instance_id(
        req_field(condition, "instance_id", label)?,
        &format!("{label}.condition.instance_id"),
    )?;
    Ok(CastFactConditionSpec::DeclaredCastCost(
        DeclaredCastCostSpec {
            cost_kind,
            instance_id,
        },
    ))
}

fn parse_paid_alternative_cast_condition(
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    if exact_str(req_field(condition, "kind", label)?, "condition.kind")?
        != "paid_alternative_cast_requirement"
    {
        return Err(err(format!(
            "{label} requires condition.kind `paid_alternative_cast_requirement`"
        )));
    }
    let sv = exact_u16(
        req_field(condition, "schema_version", label)?,
        "condition.schema_version",
    )?;
    match sv {
        1 => {
            expect_exact_keys(
                condition,
                &["kind", "schema_version", "method"],
                &format!("{label}.condition"),
            )?;
            let method = exact_nonempty_str(
                req_field(condition, "method", label)?,
                &format!("{label}.condition.method"),
            )?
            .to_string();
            Ok(CastFactConditionSpec::PaidAlternativeCast(
                PaidAlternativeCastSpec {
                    condition_schema_version: 1,
                    method,
                    cost_text: None,
                    line_index: None,
                },
            ))
        }
        2 => {
            expect_exact_keys(
                condition,
                &["kind", "schema_version", "method", "cost_text", "line_index"],
                &format!("{label}.condition"),
            )?;
            let method = exact_nonempty_str(
                req_field(condition, "method", label)?,
                &format!("{label}.condition.method"),
            )?
            .to_string();
            let cost_text = exact_nonempty_str(
                req_field(condition, "cost_text", label)?,
                &format!("{label}.condition.cost_text"),
            )?
            .to_string();
            let line_index = exact_u32(
                req_field(condition, "line_index", label)?,
                &format!("{label}.condition.line_index"),
            )?;
            Ok(CastFactConditionSpec::PaidAlternativeCast(
                PaidAlternativeCastSpec {
                    condition_schema_version: 2,
                    method,
                    cost_text: Some(cost_text),
                    line_index: Some(line_index),
                },
            ))
        }
        other => Err(err(format!(
            "{label}.condition (`paid_alternative_cast_requirement`) requires schema_version 1|2, got {other}"
        ))),
    }
}

fn parse_paid_activation_card_types_pair(
    cast_fact: &Map<String, Value>,
    condition: &Map<String, Value>,
    label: &str,
) -> LoweringResult<CastFactConditionSpec> {
    expect_exact_keys(cast_fact, &["kind", "schema_version"], &format!("{label}.cast_fact"))?;
    if exact_u16(req_field(cast_fact, "schema_version", label)?, "cast_fact.schema_version")? != 1 {
        return Err(err(format!(
            "{label}.cast_fact (`paid_activation_card_types_value`) requires schema_version 1"
        )));
    }
    expect_exact_keys(condition, &["kind", "minimum"], &format!("{label}.condition"))?;
    if exact_str(req_field(condition, "kind", label)?, "condition.kind")?
        != "paid_activation_card_types"
    {
        return Err(err(format!(
            "{label} requires condition.kind `paid_activation_card_types`"
        )));
    }
    let minimum = exact_u32(
        req_field(condition, "minimum", label)?,
        &format!("{label}.condition.minimum"),
    )?;
    if minimum == 0 {
        return Err(err(format!("{label}.condition.minimum must be >= 1")));
    }
    Ok(CastFactConditionSpec::PaidActivationCardTypes(
        PaidActivationCardTypesSpec { minimum },
    ))
}

fn parse_kicked_target_branch(
    value: &Value,
    label: &str,
) -> LoweringResult<KickedTargetBranchSpec> {
    const ALLOWED_KEYS: &[&str] = &[
        "categories",
        "zones",
        "count",
        "count_parameter",
        "types_any",
        "types_none",
        "controller_relation",
        "owner_relation",
        "player_relation",
        "mana_value_max",
        "source_exclusion",
    ];
    let map = expect_obj(value, label)?;
    expect_allowed_keys(map, ALLOWED_KEYS, label)?;

    let categories = exact_str_list(
        req_field(map, "categories", label)?,
        &format!("{label}.categories"),
    )?
    .into_iter()
    .map(str::to_string)
    .collect::<Vec<_>>();
    let zones = exact_str_list(req_field(map, "zones", label)?, &format!("{label}.zones"))?
        .into_iter()
        .map(str::to_string)
        .collect::<Vec<_>>();
    if categories.is_empty() || zones.is_empty() {
        return Err(err(format!(
            "{label} requires non-empty `categories` and `zones`"
        )));
    }

    let count = match map.get("count") {
        None => None,
        Some(v) => {
            let n = exact_u32(v, &format!("{label}.count"))?;
            if n == 0 {
                return Err(err(format!("{label}.count must be >= 1")));
            }
            Some(n)
        }
    };
    let count_parameter = match map.get("count_parameter") {
        None => None,
        Some(v) => {
            let cp = expect_obj(v, &format!("{label}.count_parameter"))?;
            expect_exact_keys(
                cp,
                &["schema_version", "parameter", "selection"],
                &format!("{label}.count_parameter"),
            )?;
            let sv = exact_u16(
                req_field(cp, "schema_version", label)?,
                &format!("{label}.count_parameter.schema_version"),
            )?;
            if sv != 2 {
                return Err(err(format!(
                    "{label}.count_parameter requires schema_version 2, got {sv}"
                )));
            }
            let parameter = exact_nonempty_str(
                req_field(cp, "parameter", label)?,
                &format!("{label}.count_parameter.parameter"),
            )?
            .to_string();
            let selection = exact_nonempty_str(
                req_field(cp, "selection", label)?,
                &format!("{label}.count_parameter.selection"),
            )?
            .to_string();
            Some(TargetCountParameterSpec {
                schema_version: sv,
                parameter,
                selection,
            })
        }
    };

    if count.is_some() == count_parameter.is_some() {
        return Err(err(format!(
            "{label} must specify exactly one of `count` or `count_parameter`"
        )));
    }

    let types_any = parse_string_vec_field(map, "types_any", label)?;
    let types_none = parse_string_vec_field(map, "types_none", label)?;
    let controller_relation = match map.get("controller_relation") {
        None => None,
        Some(v) => Some(exact_nonempty_str(v, &format!("{label}.controller_relation"))?.to_string()),
    };
    let owner_relation = match map.get("owner_relation") {
        None => None,
        Some(v) => Some(exact_nonempty_str(v, &format!("{label}.owner_relation"))?.to_string()),
    };
    let player_relation = match map.get("player_relation") {
        None => None,
        Some(v) => Some(exact_nonempty_str(v, &format!("{label}.player_relation"))?.to_string()),
    };
    let mana_value_max = match map.get("mana_value_max") {
        None => None,
        Some(v) => Some(exact_u32(v, &format!("{label}.mana_value_max"))?),
    };
    let source_exclusion = match map.get("source_exclusion") {
        None => None,
        Some(v) => Some(exact_bool(v, &format!("{label}.source_exclusion"))?),
    };

    Ok(KickedTargetBranchSpec {
        categories,
        zones,
        count,
        count_parameter,
        types_any,
        types_none,
        controller_relation,
        owner_relation,
        player_relation,
        mana_value_max,
        source_exclusion,
    })
}

fn parse_kicked_target_binding(
    value: &Value,
    label: &str,
) -> LoweringResult<KickedTargetBindingSpec> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &["schema_version", "normal", "kicked"], label)?;
    let schema_version = exact_u16(
        req_field(map, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    if !matches!(schema_version, 1 | 2) {
        return Err(err(format!(
            "{label} requires schema_version 1|2, got {schema_version}"
        )));
    }
    let normal = parse_kicked_target_branch(
        req_field(map, "normal", label)?,
        &format!("{label}.normal"),
    )?;
    let kicked = parse_kicked_target_branch(
        req_field(map, "kicked", label)?,
        &format!("{label}.kicked"),
    )?;
    if schema_version == 1 && (normal.count_parameter.is_some() || kicked.count_parameter.is_some())
    {
        return Err(err(format!(
            "{label} schema_version 1 cannot carry `count_parameter` (requires schema_version 2)"
        )));
    }
    Ok(KickedTargetBindingSpec {
        schema_version,
        normal,
        kicked,
    })
}

// ---------------------------------------------------------------------------
// Public v6-gated entrypoints
// ---------------------------------------------------------------------------

/// Parse and strictly validate only the `cast_fact` + `condition` pair of an
/// `apply_if_public_condition` node (requires `schema_version >= 6`).
pub fn parse_cast_fact_condition(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CastFactConditionSpec> {
    require_v6(schema_version, OP_APPLY_IF_PUBLIC_CONDITION)?;
    let label = OP_APPLY_IF_PUBLIC_CONDITION;
    let cast_fact = req_field(map, "cast_fact", label)?;
    let condition = expect_obj(req_field(map, "condition", label)?, &format!("{label}.condition"))?;

    match cast_fact {
        Value::Null => {
            parse_simple_v1_condition(condition, "other_spell_cast_this_turn", label)?;
            Ok(CastFactConditionSpec::OtherSpellCastThisTurn)
        }
        Value::String(fact_str) => match fact_str.as_str() {
            "$context.main_phase_cast" => {
                parse_simple_v1_condition(condition, "cast_during_own_main_phase", label)?;
                Ok(CastFactConditionSpec::CastDuringOwnMainPhase)
            }
            "$context.cast_origin" => parse_cast_origin_condition(condition, label),
            "$context.declared_cast_costs" => parse_declared_cast_cost_condition(condition, label),
            "$context.paid_alternative_cast" => {
                parse_paid_alternative_cast_condition(condition, label)
            }
            "$context.was_foretold" => {
                parse_simple_v1_condition(condition, "foretold_cast", label)?;
                Ok(CastFactConditionSpec::ForetoldCast)
            }
            "$x" => {
                parse_simple_v1_condition(condition, "announced_x_additional_tokens", label)?;
                let minimum = exact_u32(
                    req_field(map, "minimum", label)?,
                    &format!("{label}.minimum"),
                )?;
                if minimum == 0 {
                    return Err(err(format!("{label}.minimum must be >= 1")));
                }
                Ok(CastFactConditionSpec::AnnouncedXAdditionalTokens(
                    AnnouncedXMinimumSpec { minimum },
                ))
            }
            "$context.kicked" => {
                parse_simple_v1_condition(condition, "kicked_cast", label)?;
                let binding_val = req_field(map, "target_binding", label)?;
                let binding =
                    parse_kicked_target_binding(binding_val, &format!("{label}.target_binding"))?;
                Ok(CastFactConditionSpec::KickedCastWithTargetBinding(binding))
            }
            other => Err(err(format!(
                "{label} has unsupported `cast_fact` string `{other}`"
            ))),
        },
        Value::Object(fact_obj) => {
            let kind = exact_str(
                req_field(fact_obj, "kind", &format!("{label}.cast_fact"))?,
                &format!("{label}.cast_fact.kind"),
            )?;
            match kind {
                "cast_mana_spent_units" => parse_mana_spent_pair(fact_obj, condition, label),
                "paid_sacrifice_characteristic_value" => {
                    parse_paid_sacrifice_pair(fact_obj, condition, label)
                }
                "paid_activation_card_types_value" => {
                    parse_paid_activation_card_types_pair(fact_obj, condition, label)
                }
                other => Err(err(format!(
                    "{label} has unsupported structured `cast_fact` kind `{other}`"
                ))),
            }
        }
        _ => Err(err(format!(
            "{label}.cast_fact must be a string, object, or null"
        ))),
    }
}

/// Parse and strictly validate a full `apply_if_public_condition` envelope
/// carrying a Wave 8E `cast_fact` (requires `schema_version >= 6`).
pub fn parse_apply_if_cast_fact_envelope(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CastFactConditionalEnvelope> {
    require_v6(schema_version, OP_APPLY_IF_PUBLIC_CONDITION)?;
    let label = OP_APPLY_IF_PUBLIC_CONDITION;
    expect_allowed_keys(map, STANDARD_ENVELOPE_KEYS, label)?;

    if exact_str(req_field(map, "op", label)?, &format!("{label}.op"))?
        != OP_APPLY_IF_PUBLIC_CONDITION
    {
        return Err(err(format!("{label}.op must be `{OP_APPLY_IF_PUBLIC_CONDITION}`")));
    }
    let node_schema_version = exact_u16(
        req_field(map, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    if node_schema_version == 0 {
        return Err(err(format!("{label}.schema_version must be >= 1")));
    }
    if exact_str(req_field(map, "player", label)?, &format!("{label}.player"))?
        != CONTROLLER_PLAYER_REF
    {
        return Err(err(format!(
            "{label} requires `player: \"{CONTROLLER_PLAYER_REF}\"`"
        )));
    }

    let condition = parse_cast_fact_condition(schema_version, map)?;

    // Ensure `minimum` only accompanies `$x` / `announced_x_additional_tokens`.
    if map.contains_key("minimum")
        && !matches!(condition, CastFactConditionSpec::AnnouncedXAdditionalTokens(_))
    {
        return Err(err(format!(
            "{label}.minimum is only valid for `announced_x_additional_tokens`"
        )));
    }
    // Ensure `target_binding` only accompanies kicked target binding.
    if map.contains_key("target_binding")
        && !matches!(
            condition,
            CastFactConditionSpec::KickedCastWithTargetBinding(_)
        )
    {
        return Err(err(format!(
            "{label}.target_binding is only valid for `kicked_cast` with target binding"
        )));
    }

    let effects = parse_effect_list(
        req_field(map, "effects", label)?,
        &format!("{label}.effects"),
        false,
    )?;
    let (otherwise_effects, otherwise_mechanic_ids) = validate_optional_otherwise_pair(map, label)?;
    let mechanic_ids = parse_string_vec_field(map, "mechanic_ids", label)?;
    let prefix_mechanic_ids = parse_string_vec_field(map, "prefix_mechanic_ids", label)?;

    Ok(CastFactConditionalEnvelope {
        node_schema_version,
        condition,
        effects,
        otherwise_effects,
        mechanic_ids,
        otherwise_mechanic_ids,
        prefix_mechanic_ids,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be a JSON object")
    }

    #[test]
    fn mana_spent_and_main_phase_positive_mismatch_and_prev6() {
        let unnerving = json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "cast_fact": { "kind": "cast_mana_spent_units", "mana_type": "U", "schema_version": 1 },
            "condition": { "kind": "mana_spent_at_least", "mana_type": "U", "minimum": 1, "schema_version": 1 },
            "effects": [{ "op": "pump" }],
            "mechanic_ids": ["cr-611-continuous-effects"],
            "prefix_mechanic_ids": []
        });
        let parsed = parse_apply_if_cast_fact_envelope(6, as_map(&unnerving)).unwrap();
        assert_eq!(
            parsed.condition,
            CastFactConditionSpec::ManaSpentAtLeast(CastManaSpentAtLeastSpec {
                mana_type: ManaColor::Blue,
                minimum: 1,
            })
        );
        assert!(parse_apply_if_cast_fact_envelope(5, as_map(&unnerving)).is_err());

        let mismatch = json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "cast_fact": { "kind": "cast_mana_spent_units", "mana_type": "R", "schema_version": 1 },
            "condition": { "kind": "mana_spent_at_least", "mana_type": "U", "minimum": 1, "schema_version": 1 },
            "effects": [{ "op": "pump" }]
        });
        assert!(parse_apply_if_cast_fact_envelope(6, as_map(&mismatch)).is_err());

        let sphinx = json!({
            "op": "apply_if_public_condition",
            "schema_version": 27,
            "player": "$controller",
            "cast_fact": "$context.main_phase_cast",
            "condition": { "kind": "cast_during_own_main_phase", "schema_version": 1 },
            "effects": [{ "op": "draw" }, { "op": "gain_life" }],
            "otherwise_effects": [{ "op": "draw" }],
            "mechanic_ids": ["cr-121-drawing-a-card", "cr-119-life"],
            "otherwise_mechanic_ids": ["cr-121-drawing-a-card"],
            "prefix_mechanic_ids": []
        });
        let parsed_sphinx = parse_apply_if_cast_fact_envelope(6, as_map(&sphinx)).unwrap();
        assert_eq!(
            parsed_sphinx.condition,
            CastFactConditionSpec::CastDuringOwnMainPhase
        );
        assert_eq!(parsed_sphinx.effects.len(), 2);
        assert_eq!(parsed_sphinx.otherwise_effects.len(), 1);
    }

    #[test]
    fn cast_origin_graveyard_exile_nonhand_and_unknown_field() {
        for (cond_kind, expected) in [
            ("cast_from_graveyard", CastOriginConditionKind::CastFromGraveyard),
            ("cast_from_exile", CastOriginConditionKind::CastFromExile),
            ("cast_from_nonhand", CastOriginConditionKind::CastFromNonhand),
        ] {
            let node = json!({
                "op": "apply_if_public_condition",
                "schema_version": 23,
                "player": "$controller",
                "cast_fact": "$context.cast_origin",
                "condition": { "kind": cond_kind, "schema_version": 1 },
                "effects": [{ "op": "effect_a" }],
                "otherwise_effects": [{ "op": "effect_b" }],
                "mechanic_ids": [],
                "otherwise_mechanic_ids": [],
                "prefix_mechanic_ids": []
            });
            let parsed = parse_apply_if_cast_fact_envelope(6, as_map(&node)).unwrap();
            assert_eq!(
                parsed.condition,
                CastFactConditionSpec::CastOrigin { origin: expected }
            );
        }

        let extra_field = json!({
            "op": "apply_if_public_condition",
            "schema_version": 23,
            "player": "$controller",
            "cast_fact": "$context.cast_origin",
            "condition": { "kind": "cast_from_graveyard", "schema_version": 1 },
            "effects": [{ "op": "effect_a" }],
            "unexpected": true
        });
        assert!(parse_apply_if_cast_fact_envelope(6, as_map(&extra_field)).is_err());
    }

    #[test]
    fn paid_sacrifice_characteristic_and_suspected_strict_match() {
        let suspected = json!({
            "op": "apply_if_public_condition",
            "schema_version": 14,
            "player": "$controller",
            "cast_fact": {
                "kind": "paid_sacrifice_characteristic_value",
                "schema_version": 3,
                "condition": { "kind": "paid_sacrifice_suspected", "schema_version": 1, "subject": "creature", "trait": "suspected" }
            },
            "condition": { "kind": "paid_sacrifice_suspected", "schema_version": 1, "subject": "creature", "trait": "suspected" },
            "effects": [{ "op": "draw" }],
            "otherwise_effects": [{ "op": "draw" }]
        });
        let parsed = parse_apply_if_cast_fact_envelope(6, as_map(&suspected)).unwrap();
        assert_eq!(
            parsed.condition,
            CastFactConditionSpec::PaidSacrificeCharacteristic(PaidSacrificeCharacteristicSpec {
                cast_fact_schema_version: 3,
                condition_kind: PaidSacrificeConditionKind::PaidSacrificeSuspected,
                subject: "creature".to_string(),
                trait_name: "suspected".to_string(),
            })
        );

        let mismatch = json!({
            "op": "apply_if_public_condition",
            "schema_version": 14,
            "player": "$controller",
            "cast_fact": {
                "kind": "paid_sacrifice_characteristic_value",
                "schema_version": 1,
                "condition": { "kind": "paid_sacrifice_characteristic", "schema_version": 1, "subject": "artifact", "trait": "legendary" }
            },
            "condition": { "kind": "paid_sacrifice_characteristic", "schema_version": 1, "subject": "creature", "trait": "legendary" },
            "effects": [{ "op": "draw" }]
        });
        assert!(parse_apply_if_cast_fact_envelope(6, as_map(&mismatch)).is_err());
    }

    #[test]
    fn declared_cost_alt_cast_foretold_x_and_other_spell_this_turn() {
        let bargain = json!({
            "op": "apply_if_public_condition",
            "schema_version": 12,
            "player": "$controller",
            "cast_fact": "$context.declared_cast_costs",
            "condition": { "kind": "declared_cast_cost", "cost_kind": "bargain", "instance_id": "front:bargain:1", "schema_version": 1 },
            "effects": [{ "op": "damage" }],
            "otherwise_effects": [{ "op": "damage" }]
        });
        assert!(matches!(
            parse_apply_if_cast_fact_envelope(6, as_map(&bargain)).unwrap().condition,
            CastFactConditionSpec::DeclaredCastCost(DeclaredCastCostSpec { cost_kind, instance_id })
                if cost_kind == "bargain" && instance_id == "front:bargain:1"
        ));

        let alt_v2 = json!({
            "op": "apply_if_public_condition",
            "schema_version": 18,
            "player": "$controller",
            "cast_fact": "$context.paid_alternative_cast",
            "condition": { "kind": "paid_alternative_cast_requirement", "method": "plain_mana", "cost_text": "{1}{B}", "line_index": 0, "schema_version": 2 },
            "effects": [{ "op": "draw" }]
        });
        assert!(matches!(
            parse_apply_if_cast_fact_envelope(6, as_map(&alt_v2)).unwrap().condition,
            CastFactConditionSpec::PaidAlternativeCast(PaidAlternativeCastSpec {
                condition_schema_version: 2,
                cost_text: Some(ct),
                line_index: Some(0),
                ..
            }) if ct == "{1}{B}"
        ));

        let foretold = json!({
            "op": "apply_if_public_condition",
            "schema_version": 73,
            "player": "$controller",
            "cast_fact": "$context.was_foretold",
            "condition": { "kind": "foretold_cast", "schema_version": 1 },
            "effects": [{ "op": "scry" }]
        });
        assert_eq!(
            parse_apply_if_cast_fact_envelope(6, as_map(&foretold)).unwrap().condition,
            CastFactConditionSpec::ForetoldCast
        );

        let finale = json!({
            "op": "apply_if_public_condition",
            "schema_version": 1,
            "player": "$controller",
            "cast_fact": "$x",
            "minimum": 10,
            "condition": { "kind": "announced_x_additional_tokens", "schema_version": 1 },
            "effects": [{ "op": "create_token" }]
        });
        assert_eq!(
            parse_apply_if_cast_fact_envelope(6, as_map(&finale)).unwrap().condition,
            CastFactConditionSpec::AnnouncedXAdditionalTokens(AnnouncedXMinimumSpec { minimum: 10 })
        );

        let slick = json!({
            "op": "apply_if_public_condition",
            "schema_version": 22,
            "player": "$controller",
            "cast_fact": null,
            "condition": { "kind": "other_spell_cast_this_turn", "schema_version": 1 },
            "effects": [{ "op": "draw" }]
        });
        assert_eq!(
            parse_apply_if_cast_fact_envelope(6, as_map(&slick)).unwrap().condition,
            CastFactConditionSpec::OtherSpellCastThisTurn
        );
    }

    #[test]
    fn kicked_target_binding_v1_v2_and_paid_activation_card_types() {
        let divine = json!({
            "op": "apply_if_public_condition",
            "schema_version": 11,
            "player": "$controller",
            "cast_fact": "$context.kicked",
            "condition": { "kind": "kicked_cast", "schema_version": 1 },
            "target_binding": {
                "schema_version": 2,
                "normal": { "categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["creature"], "zones": ["battlefield"] },
                "kicked": {
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "count_parameter": { "schema_version": 2, "parameter": "any_number", "selection": "up_to" },
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }
            },
            "effects": [{ "op": "grant" }],
            "otherwise_effects": [{ "op": "grant" }]
        });
        assert!(matches!(
            parse_apply_if_cast_fact_envelope(6, as_map(&divine)).unwrap().condition,
            CastFactConditionSpec::KickedCastWithTargetBinding(KickedTargetBindingSpec { schema_version: 2, .. })
        ));

        let baba = json!({
            "op": "apply_if_public_condition",
            "schema_version": 14,
            "player": "$controller",
            "cast_fact": { "kind": "paid_activation_card_types_value", "schema_version": 1 },
            "condition": { "kind": "paid_activation_card_types", "minimum": 3 },
            "effects": [{ "op": "lose_life" }, { "op": "gain_life" }, { "op": "draw" }]
        });
        assert_eq!(
            parse_apply_if_cast_fact_envelope(6, as_map(&baba)).unwrap().condition,
            CastFactConditionSpec::PaidActivationCardTypes(PaidActivationCardTypesSpec { minimum: 3 })
        );

        let missing_binding = json!({
            "op": "apply_if_public_condition",
            "schema_version": 11,
            "player": "$controller",
            "cast_fact": "$context.kicked",
            "condition": { "kind": "kicked_cast", "schema_version": 1 },
            "effects": [{ "op": "counter" }]
        });
        assert!(parse_apply_if_cast_fact_envelope(6, as_map(&missing_binding)).is_err());
    }
}
