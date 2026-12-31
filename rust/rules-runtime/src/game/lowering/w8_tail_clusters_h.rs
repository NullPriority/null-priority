//! W8_HOOKLIST:
//! Additive Wave 8O zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #661..#720 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (39/39 cards matched; see `w8_reports/w8o_11_tail_h.json`).
//!
//! Covered clusters (39 total blocked_native findings across 39 unique cards):
//! 1. Rank #662 (3 cards): `linked_borg_assimilation`
//!    (`LinkedBorgAssimilationSpec` covering schema v1 `cards`, v2 bare
//!    `binding_id`, and v3 `supplier`).
//! 2. Rank #663 (3 cards): `player.ring_tempted` trigger event envelope
//!    (`PlayerRingTemptedConditionSpec` covering simple `eq` and compound `all`
//!    predicates over `player`, `creature_chosen`, and `chosen_bearer`).
//! 3. Rank #664 (3 cards): `controller_other_creatures_entered_this_turn`
//!    turn-history metric on `continuous.characteristics.fixed-public-state.v1`
//!    (`OtherCreaturesEnteredMetricSpec`).
//! 4. Rank #667 (3 cards): `control_next_turn` opcode
//!    (`ControlNextTurnSpec` covering lifetime-only and lifetime+compensation).
//! 5. Rank #668 (8 cards total): `exile` with `cast_spell_suspend_version`
//!    (`CastSpellSuspendExileSpec` covering versions 1..=6).
//! 6. Rank #669 (3 cards): `intrinsic-block-only-keyword-v1` token
//!    `declaration_restriction` ability fragment (`IntrinsicBlockOnlyKeywordSpec`).
//! 7. Rank #673 (3 cards at rank #673; 13 cards total across all `maximum` /
//!    `controller_scope` variants): `choose_untap_lands`
//!    (`ChooseUntapLandsSpec` covering v1 and schema_version=2).
//! 8. Rank #676 (3 cards): `continuous.characteristics.controller-experience.v1`
//!    handler envelope (`ControllerExperienceHandlerSpec` covering
//!    `source_power_toughness` and `controlled_creature_power`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_h;` alongside sibling `w8_*` modules.
//! 2. Rank #662 (`linked_borg_assimilation`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_h::parse_linked_borg_assimilation_spec(ctx.schema_version, node)`.
//! 3. Rank #663 (`player.ring_tempted`): in trigger event envelope lowering
//!    when `ctx.schema_version >= 6` and `event == "player.ring_tempted"`,
//!    validate `event_condition` via
//!    `super::w8_tail_clusters_h::parse_player_ring_tempted_condition_spec(ctx.schema_version, cond)`.
//! 4. Rank #664 (`controller_other_creatures_entered_this_turn`): in
//!    `continuous.characteristics.fixed-public-state.v1` handler lowering when
//!    `ctx.schema_version >= 6` and `fact == "controller_other_creatures_entered_this_turn"`,
//!    validate via `super::w8_tail_clusters_h::parse_other_creatures_entered_metric_spec(ctx.schema_version, handler)`.
//! 5. Rank #667 (`control_next_turn`): in `instructions.rs` opcode dispatch
//!    when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_h::parse_control_next_turn_spec(ctx.schema_version, node)`.
//! 6. Rank #668 (`cast_spell_suspend_version`): in `exile` instruction lowering
//!    when `ctx.schema_version >= 6` and key `cast_spell_suspend_version` is
//!    present, validate via
//!    `super::w8_tail_clusters_h::parse_cast_spell_suspend_exile_spec(ctx.schema_version, node)`.
//! 7. Rank #669 (`intrinsic-block-only-keyword-v1`): in token
//!    `declaration_restriction` fragment lowering when `ctx.schema_version >= 6`,
//!    validate via
//!    `super::w8_tail_clusters_h::parse_intrinsic_block_only_keyword_spec(ctx.schema_version, frag)`.
//! 8. Rank #673 (`choose_untap_lands`): in `instructions.rs` opcode dispatch
//!    when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_h::parse_choose_untap_lands_spec(ctx.schema_version, node)`.
//! 9. Rank #676 (`continuous.characteristics.controller-experience.v1`): in
//!    continuous handler dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_h::parse_controller_experience_handler_spec(ctx.schema_version, handler)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_H_SCHEMA_VERSION: u16 = 6;

const LINKED_BORG_V1_EXACT_KEYS: &[&str] =
    &["binding_id", "cards", "op", "player", "schema_version"];
const LINKED_BORG_V2_EXACT_KEYS: &[&str] = &["binding_id", "op", "player", "schema_version"];
const LINKED_BORG_V3_EXACT_KEYS: &[&str] =
    &["binding_id", "op", "player", "schema_version", "supplier"];

const RING_TEMPTED_PRED_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const RING_TEMPTED_ALL_EXACT_KEYS: &[&str] = &["all"];

const OTHER_CREATURES_HANDLER_EXACT_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "schema_version",
    "source_condition",
    "target",
];
const OTHER_CREATURES_MODIFIER_EXACT_KEYS: &[&str] = &["add_abilities", "power", "toughness"];
const OTHER_CREATURES_SOURCE_COND_EXACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];
const OTHER_CREATURES_TARGET_EXACT_KEYS: &[&str] = &[
    "exclude_source",
    "kind",
    "predicate",
    "target_controller",
    "types_all",
];

const CONTROL_NEXT_TURN_BASE_KEYS: &[&str] = &["op", "player", "turn_control_lifetime_version"];
const CONTROL_NEXT_TURN_COMP_KEYS: &[&str] = &[
    "op",
    "player",
    "source",
    "turn_control_compensation_version",
    "turn_control_lifetime_version",
];

const SUSPEND_V1_EXACT_KEYS: &[&str] =
    &["cast_spell_suspend_version", "copy_source", "op", "stack"];
const SUSPEND_V2_EXACT_KEYS: &[&str] = &["card", "cast_spell_suspend_version", "op"];
const SUSPEND_V3_EXACT_KEYS: &[&str] = &[
    "card",
    "cast_spell_suspend_version",
    "op",
    "with_time_counters",
];
const SUSPEND_V4_V5_EXACT_KEYS: &[&str] = &[
    "cast_spell_suspend_version",
    "op",
    "then_time_counters",
    "until",
];
const SUSPEND_V6_EXACT_KEYS: &[&str] = &[
    "cast_spell_suspend_version",
    "grant_suspend",
    "minimum_mana_value",
    "op",
    "remainder",
    "reveal_until",
    "with_time_counters",
];

const DECL_FRAG_OUTER_EXACT_KEYS: &[&str] = &["kind", "value"];
const DECL_FRAG_INNER_EXACT_KEYS: &[&str] = &[
    "applies_when_condition",
    "condition",
    "count",
    "declarations",
    "includes_planeswalkers",
    "matching",
    "mode",
    "opposing",
    "option_relation",
    "scope",
    "subject",
    "template_id",
];
const DECL_FILTER_EXACT_KEYS: &[&str] = &[
    "additional_stats",
    "colors_any",
    "colors_none",
    "enchanted",
    "goaded",
    "has_any_counter",
    "keywords_any",
    "keywords_none",
    "stat",
    "subtypes_any",
    "subtypes_none",
    "supertypes_any",
    "supertypes_none",
    "tapped",
    "token",
    "types_any",
    "types_none",
];

const CHOOSE_UNTAP_LANDS_V1_EXACT_KEYS: &[&str] =
    &["controller_scope", "maximum", "op", "player"];
const CHOOSE_UNTAP_LANDS_V2_EXACT_KEYS: &[&str] = &[
    "controller_scope",
    "maximum",
    "op",
    "player",
    "schema_version",
];

const CONTROLLER_EXPERIENCE_EXACT_KEYS: &[&str] =
    &["event", "handler_id", "schema_version", "scope"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_H_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_H_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {want:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let raw = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if raw.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(raw.to_string())
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_opt_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Bool(b)) => Ok(Some(*b)),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be a boolean or null"
        ))),
    }
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))
}

fn exact_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i32> {
    let n = map
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a signed integer")))?;
    i32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32")))
}

fn exact_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null"
        ))),
    }
}

fn exact_string_array(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key} elements must be strings"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key} elements must be non-empty"
            )));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

fn expect_literal(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<()> {
    let got = exact_nonempty_str(map, key, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected:?}, got {got:?}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. Rank #662: `linked_borg_assimilation`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum LinkedBorgAssimilationSourceSpec {
    Cards { cards: String },
    BindingOnly,
    Supplier { supplier: String },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedBorgAssimilationSpec {
    pub op: String,
    pub binding_id: String,
    pub player: String,
    pub schema_version: u16,
    pub source: LinkedBorgAssimilationSourceSpec,
}

pub fn parse_linked_borg_assimilation_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LinkedBorgAssimilationSpec> {
    require_schema_v6(schema_version, "linked_borg_assimilation")?;
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("linked_borg_assimilation must be a JSON object")
    })?;
    let version = exact_u16(obj, "schema_version", "linked_borg_assimilation")?;
    let source = match version {
        1 => {
            let map = expect_exact_object(
                value,
                LINKED_BORG_V1_EXACT_KEYS,
                "linked_borg_assimilation(v1)",
            )?;
            let cards = exact_nonempty_str(map, "cards", "linked_borg_assimilation(v1)")?;
            LinkedBorgAssimilationSourceSpec::Cards { cards }
        }
        2 => {
            let _ = expect_exact_object(
                value,
                LINKED_BORG_V2_EXACT_KEYS,
                "linked_borg_assimilation(v2)",
            )?;
            LinkedBorgAssimilationSourceSpec::BindingOnly
        }
        3 => {
            let map = expect_exact_object(
                value,
                LINKED_BORG_V3_EXACT_KEYS,
                "linked_borg_assimilation(v3)",
            )?;
            let supplier = exact_nonempty_str(map, "supplier", "linked_borg_assimilation(v3)")?;
            LinkedBorgAssimilationSourceSpec::Supplier { supplier }
        }
        other => {
            return Err(LoweringError::native(format!(
                "linked_borg_assimilation.schema_version must be 1, 2, or 3, got {other}"
            )));
        }
    };
    expect_literal(obj, "op", "linked_borg_assimilation", "linked_borg_assimilation")?;
    let binding_id = exact_nonempty_str(obj, "binding_id", "linked_borg_assimilation")?;
    let player = exact_nonempty_str(obj, "player", "linked_borg_assimilation")?;
    Ok(LinkedBorgAssimilationSpec {
        op: "linked_borg_assimilation".to_string(),
        binding_id,
        player,
        schema_version: version,
        source,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #663: `player.ring_tempted` trigger event condition envelope
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum RingTemptedValueSpec {
    Str(String),
    Bool(bool),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RingTemptedPredicateSpec {
    pub field: String,
    pub op: String,
    pub value: RingTemptedValueSpec,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerRingTemptedConditionSpec {
    pub predicates: Vec<RingTemptedPredicateSpec>,
}

fn parse_ring_tempted_predicate(
    value: &Value,
    label: &str,
) -> LoweringResult<RingTemptedPredicateSpec> {
    let map = expect_exact_object(value, RING_TEMPTED_PRED_EXACT_KEYS, label)?;
    let field = exact_nonempty_str(map, "field", label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    if op != "eq" && op != "ne" {
        return Err(LoweringError::native(format!(
            "{label}.op must be \"eq\" or \"ne\", got {op:?}"
        )));
    }
    let val = match (field.as_str(), map.get("value")) {
        ("player", Some(Value::String(s))) if !s.trim().is_empty() => {
            RingTemptedValueSpec::Str(s.clone())
        }
        ("chosen_bearer", Some(Value::String(s))) if !s.trim().is_empty() => {
            RingTemptedValueSpec::Str(s.clone())
        }
        ("creature_chosen", Some(Value::Bool(b))) => RingTemptedValueSpec::Bool(*b),
        (other, _) => {
            return Err(LoweringError::native(format!(
                "{label} has unsupported field/value pair for field {other:?}"
            )));
        }
    };
    Ok(RingTemptedPredicateSpec {
        field,
        op,
        value: val,
    })
}

pub fn parse_player_ring_tempted_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlayerRingTemptedConditionSpec> {
    require_schema_v6(schema_version, "player.ring_tempted")?;
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("player.ring_tempted event_condition must be a JSON object")
    })?;
    if obj.contains_key("all") {
        let map = expect_exact_object(
            value,
            RING_TEMPTED_ALL_EXACT_KEYS,
            "player.ring_tempted.event_condition",
        )?;
        let items = map.get("all").and_then(Value::as_array).ok_or_else(|| {
            LoweringError::native("player.ring_tempted.event_condition.all must be an array")
        })?;
        if items.is_empty() {
            return Err(LoweringError::native(
                "player.ring_tempted.event_condition.all must not be empty",
            ));
        }
        let mut predicates = Vec::with_capacity(items.len());
        for (idx, item) in items.iter().enumerate() {
            predicates.push(parse_ring_tempted_predicate(
                item,
                &format!("player.ring_tempted.event_condition.all[{idx}]"),
            )?);
        }
        Ok(PlayerRingTemptedConditionSpec { predicates })
    } else {
        let pred = parse_ring_tempted_predicate(value, "player.ring_tempted.event_condition")?;
        Ok(PlayerRingTemptedConditionSpec {
            predicates: vec![pred],
        })
    }
}

// ---------------------------------------------------------------------------
// 3. Rank #664: `controller_other_creatures_entered_this_turn` metric
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateModifierSpec {
    pub add_abilities: Vec<String>,
    pub power: i32,
    pub toughness: i32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateTargetSpec {
    pub exclude_source: bool,
    pub kind: String,
    pub types_all: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OtherCreaturesEnteredMetricSpec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub condition_kind: String,
    pub condition_schema_version: u16,
    pub fact: String,
    pub amount: u32,
    pub modifier: PublicStateModifierSpec,
    pub target: PublicStateTargetSpec,
}

pub fn parse_other_creatures_entered_metric_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OtherCreaturesEnteredMetricSpec> {
    require_schema_v6(schema_version, "controller_other_creatures_entered_this_turn")?;
    let map = expect_exact_object(
        value,
        OTHER_CREATURES_HANDLER_EXACT_KEYS,
        "controller_other_creatures_entered_this_turn",
    )?;
    expect_literal(map, "event", "characteristics.evaluate", "other_creatures_handler")?;
    expect_literal(
        map,
        "handler_id",
        "continuous.characteristics.fixed-public-state.v1",
        "other_creatures_handler",
    )?;
    let handler_schema = exact_u16(map, "schema_version", "other_creatures_handler")?;
    if handler_schema != 1 {
        return Err(LoweringError::native(format!(
            "other_creatures_handler.schema_version must be 1, got {handler_schema}"
        )));
    }

    let mod_map = expect_exact_object(
        map.get("modifier").ok_or_else(|| {
            LoweringError::native("other_creatures_handler.modifier is required")
        })?,
        OTHER_CREATURES_MODIFIER_EXACT_KEYS,
        "other_creatures_handler.modifier",
    )?;
    let add_abilities = exact_string_array(
        mod_map,
        "add_abilities",
        "other_creatures_handler.modifier",
    )?;
    let power = exact_i32(mod_map, "power", "other_creatures_handler.modifier")?;
    let toughness = exact_i32(mod_map, "toughness", "other_creatures_handler.modifier")?;

    let cond_map = expect_exact_object(
        map.get("source_condition").ok_or_else(|| {
            LoweringError::native("other_creatures_handler.source_condition is required")
        })?,
        OTHER_CREATURES_SOURCE_COND_EXACT_KEYS,
        "other_creatures_handler.source_condition",
    )?;
    expect_literal(
        cond_map,
        "fact",
        "controller_other_creatures_entered_this_turn",
        "other_creatures_handler.source_condition",
    )?;
    expect_literal(
        cond_map,
        "kind",
        "public_fact_at_least",
        "other_creatures_handler.source_condition",
    )?;
    exact_null(cond_map, "counter_name", "other_creatures_handler.source_condition")?;
    exact_null(cond_map, "fact_parameter", "other_creatures_handler.source_condition")?;
    exact_null(cond_map, "predicate", "other_creatures_handler.source_condition")?;
    exact_null(cond_map, "quantity", "other_creatures_handler.source_condition")?;
    let amount = exact_u32(cond_map, "amount", "other_creatures_handler.source_condition")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "other_creatures_handler.source_condition.amount must be >= 1",
        ));
    }
    let cond_schema = exact_u16(
        cond_map,
        "schema_version",
        "other_creatures_handler.source_condition",
    )?;

    let target_map = expect_exact_object(
        map.get("target")
            .ok_or_else(|| LoweringError::native("other_creatures_handler.target is required"))?,
        OTHER_CREATURES_TARGET_EXACT_KEYS,
        "other_creatures_handler.target",
    )?;
    let exclude_source =
        exact_bool(target_map, "exclude_source", "other_creatures_handler.target")?;
    let target_kind = exact_nonempty_str(target_map, "kind", "other_creatures_handler.target")?;
    exact_null(target_map, "predicate", "other_creatures_handler.target")?;
    exact_null(
        target_map,
        "target_controller",
        "other_creatures_handler.target",
    )?;
    let types_all = exact_string_array(target_map, "types_all", "other_creatures_handler.target")?;

    Ok(OtherCreaturesEnteredMetricSpec {
        event: "characteristics.evaluate".to_string(),
        handler_id: "continuous.characteristics.fixed-public-state.v1".to_string(),
        schema_version: handler_schema,
        condition_kind: "public_fact_at_least".to_string(),
        condition_schema_version: cond_schema,
        fact: "controller_other_creatures_entered_this_turn".to_string(),
        amount,
        modifier: PublicStateModifierSpec {
            add_abilities,
            power,
            toughness,
        },
        target: PublicStateTargetSpec {
            exclude_source,
            kind: target_kind,
            types_all,
        },
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #667: `control_next_turn`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnControlCompensationSpec {
    pub source: String,
    pub version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlNextTurnSpec {
    pub op: String,
    pub player: String,
    pub turn_control_lifetime_version: u16,
    pub compensation: Option<TurnControlCompensationSpec>,
}

pub fn parse_control_next_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ControlNextTurnSpec> {
    require_schema_v6(schema_version, "control_next_turn")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("control_next_turn must be a JSON object"))?;
    let compensation = if obj.contains_key("turn_control_compensation_version") {
        let map = expect_exact_object(
            value,
            CONTROL_NEXT_TURN_COMP_KEYS,
            "control_next_turn(compensation)",
        )?;
        let source = exact_nonempty_str(map, "source", "control_next_turn(compensation)")?;
        let version = exact_u16(
            map,
            "turn_control_compensation_version",
            "control_next_turn(compensation)",
        )?;
        Some(TurnControlCompensationSpec { source, version })
    } else {
        let _ = expect_exact_object(value, CONTROL_NEXT_TURN_BASE_KEYS, "control_next_turn")?;
        None
    };
    expect_literal(obj, "op", "control_next_turn", "control_next_turn")?;
    let player = exact_nonempty_str(obj, "player", "control_next_turn")?;
    let lifetime = exact_u16(obj, "turn_control_lifetime_version", "control_next_turn")?;
    if lifetime == 0 {
        return Err(LoweringError::native(
            "control_next_turn.turn_control_lifetime_version must be >= 1",
        ));
    }
    Ok(ControlNextTurnSpec {
        op: "control_next_turn".to_string(),
        player,
        turn_control_lifetime_version: lifetime,
        compensation,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #668: `exile` with `cast_spell_suspend_version` (v1..=v6)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum CastSpellSuspendVariantSpec {
    CopyFromStack {
        copy_source: String,
        stack: String,
    },
    ExileCardSelf {
        card: String,
    },
    ExileCardWithTimeCounters {
        card: String,
        with_time_counters: u32,
    },
    ExileUntilWithTimeCounters {
        until: String,
        then_time_counters: u32,
    },
    RevealUntilGrantSuspend {
        grant_suspend: String,
        minimum_mana_value: u32,
        remainder: String,
        reveal_until: String,
        with_time_counters: u32,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendExileSpec {
    pub op: String,
    pub cast_spell_suspend_version: u16,
    pub variant: CastSpellSuspendVariantSpec,
}

pub fn parse_cast_spell_suspend_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastSpellSuspendExileSpec> {
    require_schema_v6(schema_version, "cast_spell_suspend_version")?;
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("cast_spell_suspend_version exile op must be a JSON object")
    })?;
    let version = exact_u16(obj, "cast_spell_suspend_version", "cast_spell_suspend_exile")?;
    let variant = match version {
        1 => {
            let map = expect_exact_object(value, SUSPEND_V1_EXACT_KEYS, "cast_spell_suspend(v1)")?;
            CastSpellSuspendVariantSpec::CopyFromStack {
                copy_source: exact_nonempty_str(map, "copy_source", "cast_spell_suspend(v1)")?,
                stack: exact_nonempty_str(map, "stack", "cast_spell_suspend(v1)")?,
            }
        }
        2 => {
            let map = expect_exact_object(value, SUSPEND_V2_EXACT_KEYS, "cast_spell_suspend(v2)")?;
            CastSpellSuspendVariantSpec::ExileCardSelf {
                card: exact_nonempty_str(map, "card", "cast_spell_suspend(v2)")?,
            }
        }
        3 => {
            let map = expect_exact_object(value, SUSPEND_V3_EXACT_KEYS, "cast_spell_suspend(v3)")?;
            CastSpellSuspendVariantSpec::ExileCardWithTimeCounters {
                card: exact_nonempty_str(map, "card", "cast_spell_suspend(v3)")?,
                with_time_counters: exact_u32(
                    map,
                    "with_time_counters",
                    "cast_spell_suspend(v3)",
                )?,
            }
        }
        4 | 5 => {
            let label = format!("cast_spell_suspend(v{version})");
            let map = expect_exact_object(value, SUSPEND_V4_V5_EXACT_KEYS, &label)?;
            CastSpellSuspendVariantSpec::ExileUntilWithTimeCounters {
                until: exact_nonempty_str(map, "until", &label)?,
                then_time_counters: exact_u32(map, "then_time_counters", &label)?,
            }
        }
        6 => {
            let map = expect_exact_object(value, SUSPEND_V6_EXACT_KEYS, "cast_spell_suspend(v6)")?;
            CastSpellSuspendVariantSpec::RevealUntilGrantSuspend {
                grant_suspend: exact_nonempty_str(map, "grant_suspend", "cast_spell_suspend(v6)")?,
                minimum_mana_value: exact_u32(
                    map,
                    "minimum_mana_value",
                    "cast_spell_suspend(v6)",
                )?,
                remainder: exact_nonempty_str(map, "remainder", "cast_spell_suspend(v6)")?,
                reveal_until: exact_nonempty_str(map, "reveal_until", "cast_spell_suspend(v6)")?,
                with_time_counters: exact_u32(
                    map,
                    "with_time_counters",
                    "cast_spell_suspend(v6)",
                )?,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend_version must be 1..=6, got {other}"
            )));
        }
    };
    expect_literal(obj, "op", "exile", "cast_spell_suspend_exile")?;
    Ok(CastSpellSuspendExileSpec {
        op: "exile".to_string(),
        cast_spell_suspend_version: version,
        variant,
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #669: `intrinsic-block-only-keyword-v1` token declaration restriction
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeclarationFilterSpec {
    pub additional_stats: Vec<String>,
    pub colors_any: Vec<String>,
    pub colors_none: Vec<String>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub has_any_counter: Option<bool>,
    pub keywords_any: Vec<String>,
    pub keywords_none: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub subtypes_none: Vec<String>,
    pub supertypes_any: Vec<String>,
    pub supertypes_none: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_any: Vec<String>,
    pub types_none: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicBlockOnlyKeywordSpec {
    pub kind: String,
    pub template_id: String,
    pub mode: String,
    pub scope: String,
    pub declarations: Vec<String>,
    pub applies_when_condition: bool,
    pub includes_planeswalkers: bool,
    pub count: u32,
    pub matching: DeclarationFilterSpec,
    pub opposing: DeclarationFilterSpec,
    pub subject: DeclarationFilterSpec,
}

fn parse_declaration_filter(value: &Value, label: &str) -> LoweringResult<DeclarationFilterSpec> {
    let map = expect_exact_object(value, DECL_FILTER_EXACT_KEYS, label)?;
    exact_null(map, "stat", label)?;
    Ok(DeclarationFilterSpec {
        additional_stats: exact_string_array(map, "additional_stats", label)?,
        colors_any: exact_string_array(map, "colors_any", label)?,
        colors_none: exact_string_array(map, "colors_none", label)?,
        enchanted: exact_opt_bool(map, "enchanted", label)?,
        goaded: exact_opt_bool(map, "goaded", label)?,
        has_any_counter: exact_opt_bool(map, "has_any_counter", label)?,
        keywords_any: exact_string_array(map, "keywords_any", label)?,
        keywords_none: exact_string_array(map, "keywords_none", label)?,
        subtypes_any: exact_string_array(map, "subtypes_any", label)?,
        subtypes_none: exact_string_array(map, "subtypes_none", label)?,
        supertypes_any: exact_string_array(map, "supertypes_any", label)?,
        supertypes_none: exact_string_array(map, "supertypes_none", label)?,
        tapped: exact_opt_bool(map, "tapped", label)?,
        token: exact_opt_bool(map, "token", label)?,
        types_any: exact_string_array(map, "types_any", label)?,
        types_none: exact_string_array(map, "types_none", label)?,
    })
}

pub fn parse_intrinsic_block_only_keyword_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<IntrinsicBlockOnlyKeywordSpec> {
    require_schema_v6(schema_version, "intrinsic-block-only-keyword-v1")?;
    let outer = expect_exact_object(
        value,
        DECL_FRAG_OUTER_EXACT_KEYS,
        "intrinsic-block-only-keyword-v1",
    )?;
    expect_literal(
        outer,
        "kind",
        "declaration_restriction",
        "intrinsic-block-only-keyword-v1",
    )?;
    let inner = expect_exact_object(
        outer.get("value").ok_or_else(|| {
            LoweringError::native("intrinsic-block-only-keyword-v1.value is required")
        })?,
        DECL_FRAG_INNER_EXACT_KEYS,
        "intrinsic-block-only-keyword-v1.value",
    )?;
    expect_literal(
        inner,
        "template_id",
        "intrinsic-block-only-keyword-v1",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    expect_literal(
        inner,
        "mode",
        "prohibit",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    expect_literal(
        inner,
        "scope",
        "self",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    exact_null(inner, "condition", "intrinsic-block-only-keyword-v1.value")?;
    exact_null(
        inner,
        "option_relation",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    let applies_when_condition = exact_bool(
        inner,
        "applies_when_condition",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    let includes_planeswalkers = exact_bool(
        inner,
        "includes_planeswalkers",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    let count = exact_u32(inner, "count", "intrinsic-block-only-keyword-v1.value")?;
    let declarations = exact_string_array(
        inner,
        "declarations",
        "intrinsic-block-only-keyword-v1.value",
    )?;
    if declarations.as_slice() != ["block"] {
        return Err(LoweringError::native(format!(
            "intrinsic-block-only-keyword-v1.value.declarations must be [\"block\"], got {declarations:?}"
        )));
    }
    let matching = parse_declaration_filter(
        inner.get("matching").ok_or_else(|| {
            LoweringError::native("intrinsic-block-only-keyword-v1.value.matching is required")
        })?,
        "intrinsic-block-only-keyword-v1.value.matching",
    )?;
    let opposing = parse_declaration_filter(
        inner.get("opposing").ok_or_else(|| {
            LoweringError::native("intrinsic-block-only-keyword-v1.value.opposing is required")
        })?,
        "intrinsic-block-only-keyword-v1.value.opposing",
    )?;
    let subject = parse_declaration_filter(
        inner.get("subject").ok_or_else(|| {
            LoweringError::native("intrinsic-block-only-keyword-v1.value.subject is required")
        })?,
        "intrinsic-block-only-keyword-v1.value.subject",
    )?;
    Ok(IntrinsicBlockOnlyKeywordSpec {
        kind: "declaration_restriction".to_string(),
        template_id: "intrinsic-block-only-keyword-v1".to_string(),
        mode: "prohibit".to_string(),
        scope: "self".to_string(),
        declarations,
        applies_when_condition,
        includes_planeswalkers,
        count,
        matching,
        opposing,
        subject,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #673: `choose_untap_lands` (13 cards across all variants)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapLandsControllerScope {
    Any,
    Controller,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseUntapLandsSpec {
    pub op: String,
    pub player: String,
    pub controller_scope: UntapLandsControllerScope,
    pub maximum: u16,
    pub schema_version: Option<u16>,
}

pub fn parse_choose_untap_lands_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseUntapLandsSpec> {
    require_schema_v6(schema_version, "choose_untap_lands")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("choose_untap_lands must be a JSON object"))?;
    let inner_schema = if obj.contains_key("schema_version") {
        let map = expect_exact_object(
            value,
            CHOOSE_UNTAP_LANDS_V2_EXACT_KEYS,
            "choose_untap_lands(v2)",
        )?;
        let v = exact_u16(map, "schema_version", "choose_untap_lands(v2)")?;
        if v != 2 {
            return Err(LoweringError::native(format!(
                "choose_untap_lands.schema_version must be 2, got {v}"
            )));
        }
        Some(v)
    } else {
        let _ = expect_exact_object(value, CHOOSE_UNTAP_LANDS_V1_EXACT_KEYS, "choose_untap_lands")?;
        None
    };
    expect_literal(obj, "op", "choose_untap_lands", "choose_untap_lands")?;
    let player = exact_nonempty_str(obj, "player", "choose_untap_lands")?;
    let scope_raw = exact_nonempty_str(obj, "controller_scope", "choose_untap_lands")?;
    let controller_scope = match scope_raw.as_str() {
        "any" => UntapLandsControllerScope::Any,
        "controller" => UntapLandsControllerScope::Controller,
        other => {
            return Err(LoweringError::native(format!(
                "choose_untap_lands.controller_scope must be \"any\" or \"controller\", got {other:?}"
            )));
        }
    };
    let maximum = exact_u16(obj, "maximum", "choose_untap_lands")?;
    if maximum == 0 {
        return Err(LoweringError::native(
            "choose_untap_lands.maximum must be >= 1",
        ));
    }
    Ok(ChooseUntapLandsSpec {
        op: "choose_untap_lands".to_string(),
        player,
        controller_scope,
        maximum,
        schema_version: inner_schema,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #676: `continuous.characteristics.controller-experience.v1`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ExperienceStatScope {
    SourcePowerToughness,
    ControlledCreaturePower,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerExperienceHandlerSpec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub scope: ExperienceStatScope,
}

pub fn parse_controller_experience_handler_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ControllerExperienceHandlerSpec> {
    require_schema_v6(
        schema_version,
        "continuous.characteristics.controller-experience.v1",
    )?;
    let map = expect_exact_object(
        value,
        CONTROLLER_EXPERIENCE_EXACT_KEYS,
        "continuous.characteristics.controller-experience.v1",
    )?;
    expect_literal(
        map,
        "event",
        "characteristics.evaluate",
        "controller-experience.v1",
    )?;
    expect_literal(
        map,
        "handler_id",
        "continuous.characteristics.controller-experience.v1",
        "controller-experience.v1",
    )?;
    let handler_schema = exact_u16(map, "schema_version", "controller-experience.v1")?;
    if handler_schema != 1 {
        return Err(LoweringError::native(format!(
            "controller-experience.v1.schema_version must be 1, got {handler_schema}"
        )));
    }
    let scope_raw = exact_nonempty_str(map, "scope", "controller-experience.v1")?;
    let scope = match scope_raw.as_str() {
        "source_power_toughness" => ExperienceStatScope::SourcePowerToughness,
        "controlled_creature_power" => ExperienceStatScope::ControlledCreaturePower,
        other => {
            return Err(LoweringError::native(format!(
                "controller-experience.v1.scope unsupported: {other:?}"
            )));
        }
    };
    Ok(ControllerExperienceHandlerSpec {
        event: "characteristics.evaluate".to_string(),
        handler_id: "continuous.characteristics.controller-experience.v1".to_string(),
        schema_version: handler_schema,
        scope,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 parsers + schema_v6/key gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let untap = json!({
            "op": "choose_untap_lands",
            "player": "$controller",
            "controller_scope": "any",
            "maximum": 2
        });
        assert!(parse_choose_untap_lands_spec(5, &untap).is_err());

        let extra = json!({
            "op": "choose_untap_lands",
            "player": "$controller",
            "controller_scope": "any",
            "maximum": 2,
            "extra_field": true
        });
        assert!(parse_choose_untap_lands_spec(6, &extra).is_err());

        let ok = parse_choose_untap_lands_spec(6, &untap).expect("valid v1 choose_untap_lands");
        assert_eq!(ok.maximum, 2);
        assert_eq!(ok.controller_scope, UntapLandsControllerScope::Any);
        assert_eq!(ok.schema_version, None);

        let v2 = json!({
            "op": "choose_untap_lands",
            "player": "$context.player",
            "controller_scope": "controller",
            "maximum": 1,
            "schema_version": 2
        });
        let ok_v2 = parse_choose_untap_lands_spec(6, &v2).expect("valid v2 choose_untap_lands");
        assert_eq!(ok_v2.controller_scope, UntapLandsControllerScope::Controller);
        assert_eq!(ok_v2.schema_version, Some(2));
    }

    #[test]
    fn parses_linked_borg_assimilation_all_three_versions() {
        let v1 = json!({
            "op": "linked_borg_assimilation",
            "binding_id": "ability-exile:33771d73ffa6b8c6ce48a59f",
            "cards": "$targets",
            "player": "$controller",
            "schema_version": 1
        });
        let p1 = parse_linked_borg_assimilation_spec(6, &v1).expect("borg v1 ok");
        assert!(matches!(p1.source, LinkedBorgAssimilationSourceSpec::Cards { .. }));

        let v2 = json!({
            "op": "linked_borg_assimilation",
            "binding_id": "ability-exile:53a28e29f1a8fbabcf4b3e4f",
            "player": "$controller",
            "schema_version": 2
        });
        let p2 = parse_linked_borg_assimilation_spec(6, &v2).expect("borg v2 ok");
        assert_eq!(p2.source, LinkedBorgAssimilationSourceSpec::BindingOnly);

        let v3 = json!({
            "op": "linked_borg_assimilation",
            "binding_id": "ability-exile:f7717821540ebc7c537fe13e",
            "player": "$controller",
            "supplier": "$target",
            "schema_version": 3
        });
        let p3 = parse_linked_borg_assimilation_spec(6, &v3).expect("borg v3 ok");
        assert!(matches!(p3.source, LinkedBorgAssimilationSourceSpec::Supplier { .. }));
    }

    #[test]
    fn parses_ring_tempted_and_control_next_turn() {
        let simple = json!({
            "field": "player",
            "op": "eq",
            "value": "$source.controller"
        });
        let ps = parse_player_ring_tempted_condition_spec(6, &simple).expect("simple ring ok");
        assert_eq!(ps.predicates.len(), 1);

        let compound = json!({
            "all": [
                { "field": "player", "op": "eq", "value": "$source.controller" },
                { "field": "creature_chosen", "op": "eq", "value": true },
                { "field": "chosen_bearer", "op": "ne", "value": "$source.ref" }
            ]
        });
        let pc = parse_player_ring_tempted_condition_spec(6, &compound).expect("compound ring ok");
        assert_eq!(pc.predicates.len(), 3);

        let base_turn = json!({
            "op": "control_next_turn",
            "player": "$target.0",
            "turn_control_lifetime_version": 1
        });
        let pt1 = parse_control_next_turn_spec(6, &base_turn).expect("base turn control ok");
        assert!(pt1.compensation.is_none());

        let comp_turn = json!({
            "op": "control_next_turn",
            "player": "$target.0",
            "source": "$source",
            "turn_control_compensation_version": 1,
            "turn_control_lifetime_version": 1
        });
        let pt2 = parse_control_next_turn_spec(6, &comp_turn).expect("comp turn control ok");
        assert!(pt2.compensation.is_some());
    }

    #[test]
    fn parses_cast_spell_suspend_versions_one_through_six() {
        let v1 = json!({
            "op": "exile",
            "cast_spell_suspend_version": 1,
            "copy_source": "$context.event_spell_copy_source",
            "stack": "$context.stack"
        });
        assert!(matches!(
            parse_cast_spell_suspend_exile_spec(6, &v1).expect("v1 ok").variant,
            CastSpellSuspendVariantSpec::CopyFromStack { .. }
        ));

        let v2 = json!({
            "op": "exile",
            "card": "$card",
            "cast_spell_suspend_version": 2
        });
        assert!(matches!(
            parse_cast_spell_suspend_exile_spec(6, &v2).expect("v2 ok").variant,
            CastSpellSuspendVariantSpec::ExileCardSelf { .. }
        ));

        let v3 = json!({
            "op": "exile",
            "card": "$target.0",
            "cast_spell_suspend_version": 3,
            "with_time_counters": 2
        });
        assert!(matches!(
            parse_cast_spell_suspend_exile_spec(6, &v3).expect("v3 ok").variant,
            CastSpellSuspendVariantSpec::ExileCardWithTimeCounters { with_time_counters: 2, .. }
        ));

        let v5 = json!({
            "op": "exile",
            "cast_spell_suspend_version": 5,
            "then_time_counters": 3,
            "until": "nonland"
        });
        assert!(matches!(
            parse_cast_spell_suspend_exile_spec(6, &v5).expect("v5 ok").variant,
            CastSpellSuspendVariantSpec::ExileUntilWithTimeCounters { then_time_counters: 3, .. }
        ));

        let v6 = json!({
            "op": "exile",
            "cast_spell_suspend_version": 6,
            "grant_suspend": "if_absent",
            "minimum_mana_value": 3,
            "remainder": "library_bottom_random",
            "reveal_until": "nonland",
            "with_time_counters": 3
        });
        assert!(matches!(
            parse_cast_spell_suspend_exile_spec(6, &v6).expect("v6 ok").variant,
            CastSpellSuspendVariantSpec::RevealUntilGrantSuspend { minimum_mana_value: 3, .. }
        ));
    }

    #[test]
    fn parses_other_creatures_metric_block_only_keyword_and_experience() {
        let metric = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.fixed-public-state.v1",
            "schema_version": 1,
            "modifier": {
                "add_abilities": ["Trample", "Indestructible"],
                "power": 0,
                "toughness": 0
            },
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "controller_other_creatures_entered_this_turn",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            }
        });
        let pm = parse_other_creatures_entered_metric_spec(6, &metric).expect("metric ok");
        assert_eq!(pm.modifier.add_abilities.len(), 2);

        let empty_filter = json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        });
        let mut opposing = empty_filter.clone();
        opposing["keywords_none"] = json!(["Flying"]);
        let frag = json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_filter,
                "mode": "prohibit",
                "opposing": opposing,
                "option_relation": null,
                "scope": "self",
                "subject": empty_filter,
                "template_id": "intrinsic-block-only-keyword-v1"
            }
        });
        let pf = parse_intrinsic_block_only_keyword_spec(6, &frag).expect("block-only ok");
        assert_eq!(pf.opposing.keywords_none, vec!["Flying"]);

        let exp = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.controller-experience.v1",
            "schema_version": 1,
            "scope": "controlled_creature_power"
        });
        let pe = parse_controller_experience_handler_spec(6, &exp).expect("experience ok");
        assert_eq!(pe.scope, ExperienceStatScope::ControlledCreaturePower);
    }
}
