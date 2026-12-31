//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #1141..#1200 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (8/8 cards matched; see `w8_reports/w8p_04_tail_p.json`).
//!
//! Covered clusters (8 blocked_native findings across 8 unique cards; tier `2_9`):
//! 1. Rank #1141 (1 card): `query_power_toughness_definition` with
//!    `reduction = "total_mana_value"` (`PtDefTotalManaValueSpec`).
//! 2. Rank #1142 (1 card): `linked_exile_return` with
//!    `spec.timing = "owner_next_end_step"` (`LinkedExileOwnerNextEndStepSpec`).
//! 3. Rank #1148 (1 card): mana spend restriction
//!    `"mana-restriction-v1|ability.any=*"` (`ManaAbilityAnySpendRestrictionSpec`).
//! 4. Rank #1152 (1 card): `modification.cast-cost.fixed-query.v1` with
//!    `turn_relation = "not_caster_turn"` (`CastCostTurnRelationModifierSpec`).
//! 5. Rank #1165 (1 card): `search` with `shared_land_type` and
//!    `enters_tapped_override` (`SearchSharedLandTypeSpec`).
//! 6. Rank #1166 (1 card): `replacement.zone.dynamic-self-entry-counter.v1` with
//!    `amount_spec.value_source = "max_opponent_draws"` (`DynamicEntryMaxOpponentDrawsSpec`).
//! 7. Rank #1189 (1 card): `lose_life` instruction with multi-target `players`
//!    (`LoseLifePlayersSpec`).
//! 8. Rank #1200 (1 card): `transform` instruction with `subtype` and
//!    `subtype_transform_version` (`TransformBySubtypeSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_p;` alongside sibling `w8_*` modules.
//! 2. Rank #1141 (`total_mana_value`): in continuous query P/T definition lowering
//!    when `ctx.schema_version >= 6` and `reduction == "total_mana_value"`,
//!    validate via `super::w8_tail_clusters_p::parse_pt_def_total_mana_value_spec(ctx.schema_version, node)`.
//! 3. Rank #1142 (`owner_next_end_step`): in `linked_exile.rs` when
//!    `ctx.schema_version >= 6` and `spec.timing == "owner_next_end_step"`,
//!    validate via `super::w8_tail_clusters_p::parse_linked_exile_owner_next_end_step_spec(ctx.schema_version, node)`.
//! 4. Rank #1148 (`mana-restriction-v1|ability.any=*`): in mana spend restriction
//!    lowering when `ctx.schema_version >= 6` and `spend_restriction == "mana-restriction-v1|ability.any=*"`,
//!    validate via `super::w8_tail_clusters_p::parse_mana_ability_any_spend_restriction_spec(ctx.schema_version, node)`.
//! 5. Rank #1152 (`not_caster_turn`): in `costs.rs` fixed spell cost modifier lowering
//!    when `ctx.schema_version >= 6` and `turn_relation == "not_caster_turn"`,
//!    validate via `super::w8_tail_clusters_p::parse_cast_cost_turn_relation_modifier_spec(ctx.schema_version, node)`.
//! 6. Rank #1165 (`shared_land_type`): in land search lowering when
//!    `ctx.schema_version >= 6` and key `shared_land_type` is present,
//!    validate via `super::w8_tail_clusters_p::parse_search_shared_land_type_spec(ctx.schema_version, node)`.
//! 7. Rank #1166 (`max_opponent_draws`): in `entry.rs` dynamic self-entry counter lowering
//!    when `ctx.schema_version >= 6` and `amount_spec.value_source == "max_opponent_draws"`,
//!    validate via `super::w8_tail_clusters_p::parse_dynamic_entry_max_opponent_draws_spec(ctx.schema_version, node)`.
//! 8. Rank #1189 (`lose_life` with `players`): in `instructions.rs` when
//!    `ctx.schema_version >= 6` and `op == "lose_life"` carries key `players`,
//!    validate via `super::w8_tail_clusters_p::parse_lose_life_players_spec(ctx.schema_version, node)`.
//! 9. Rank #1200 (`transform` with `subtype`): in `transform_layouts.rs` when
//!    `ctx.schema_version >= 6` and `op == "transform"` carries key `subtype`,
//!    validate via `super::w8_tail_clusters_p::parse_transform_by_subtype_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_P_SCHEMA_VERSION: u16 = 6;

const PT_DEF_VALUE_EXACT_KEYS: &[&str] = &[
    "define_power",
    "define_toughness",
    "quantity",
    "schema_version",
];
const PT_DEF_QUANTITY_EXACT_KEYS: &[&str] = &[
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
const OBJECT_QUERY_EXACT_KEYS: &[&str] = &[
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

const LINKED_EXILE_PHASE_EXILE_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const LINKED_EXILE_PHASE_RETURN_KEYS: &[&str] = &["binding_id", "op", "phase", "spec"];
const LINKED_EXILE_SPEC_EXACT_KEYS: &[&str] = &[
    "controller",
    "entry_counters",
    "keywords",
    "schema_version",
    "tapped",
    "timing",
];

const MANA_FIXED_OUTPUT_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "modes",
    "oracle_line",
    "sacrifice_source",
    "spend_restriction",
    "tap_source",
];
const MANA_MODE_EXACT_KEYS: &[&str] = &["bundle"];
const MANA_BUNDLE_COLORED_KEYS: &[&str] = &["B", "C", "G", "R", "U", "W"];
const MANA_BUNDLE_COST_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const CAST_COST_MODIFIER_EXACT_KEYS: &[&str] = &[
    "affected_controller",
    "cast_origin_zones",
    "excluded_cast_origin_zones",
    "mana_adjustment",
    "maximum_mana_value",
    "minimum_mana_value",
    "multiplier",
    "ordinal",
    "predicates_any",
    "schema_version",
    "turn_relation",
];

const SEARCH_SHARED_LAND_TYPE_EXACT_KEYS: &[&str] = &[
    "count",
    "destination",
    "enters_tapped_override",
    "op",
    "reveal",
    "schema_version",
    "selector",
    "shared_land_type",
    "shuffle_after",
    "shuffle_before_placement",
    "zone",
];
const SEARCH_COUNT_EXACT_KEYS: &[&str] = &["maximum", "minimum"];
const SEARCH_SELECTOR_EXACT_KEYS: &[&str] = &["supertypes", "types"];

const DYNAMIC_ENTRY_COUNTER_HANDLER_KEYS: &[&str] = &[
    "amount_spec",
    "counter_name",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "rule_id",
    "schema_version",
];
const DYNAMIC_ENTRY_AMOUNT_SPEC_KEYS: &[&str] = &[
    "calculation",
    "coefficient",
    "minimum",
    "offset",
    "quantity",
    "value_source",
];

const LOSE_LIFE_PLAYERS_EXACT_KEYS: &[&str] = &["amount", "op", "players"];
const TRANSFORM_BY_SUBTYPE_EXACT_KEYS: &[&str] = &["op", "subtype", "subtype_transform_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_P_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_P_SCHEMA_VERSION}, got {schema_version}"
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

fn decode_strict<T: for<'de> Deserialize<'de>>(value: &Value, label: &str) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} failed strict decode: {err}")))
}

fn require_nonempty(s: &str, label: &str) -> LoweringResult<()> {
    if s.trim().is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Shared Strict Object Query Spec
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pObjectQuerySpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

// ---------------------------------------------------------------------------
// 1. Rank #1141: query_power_toughness_definition reduction "total_mana_value"
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PtDefQuantitySpec {
    pub counter_name: Option<String>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<String>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: W8pObjectQuerySpec,
    pub reduction: String,
    pub schema_version: u32,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PtDefTotalManaValueSpec {
    pub define_power: bool,
    pub define_toughness: bool,
    pub quantity: PtDefQuantitySpec,
    pub schema_version: u32,
}

pub fn parse_pt_def_total_mana_value_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PtDefTotalManaValueSpec> {
    const LABEL: &str = "pt_def_total_mana_value";
    require_schema_v6(schema_version, LABEL)?;
    let root = expect_exact_object(node, PT_DEF_VALUE_EXACT_KEYS, LABEL)?;
    let qty = expect_exact_object(
        root.get("quantity").expect("key checked"),
        PT_DEF_QUANTITY_EXACT_KEYS,
        "pt_def_total_mana_value.quantity",
    )?;
    let _ = expect_exact_object(
        qty.get("query").expect("key checked"),
        OBJECT_QUERY_EXACT_KEYS,
        "pt_def_total_mana_value.quantity.query",
    )?;
    let spec: PtDefTotalManaValueSpec = decode_strict(node, LABEL)?;
    if !spec.define_power && !spec.define_toughness {
        return Err(LoweringError::native(
            "pt_def_total_mana_value must define at least one of power or toughness",
        ));
    }
    if spec.quantity.reduction != "total_mana_value" {
        return Err(LoweringError::native(format!(
            "pt_def_total_mana_value.quantity.reduction must be \"total_mana_value\", got {:?}",
            spec.quantity.reduction
        )));
    }
    if spec.quantity.schema_version < 2 {
        return Err(LoweringError::native(format!(
            "pt_def_total_mana_value.quantity.schema_version must be >= 2, got {}",
            spec.quantity.schema_version
        )));
    }
    if spec.quantity.multiplier == 0 {
        return Err(LoweringError::native(
            "pt_def_total_mana_value.quantity.multiplier must be non-zero",
        ));
    }
    require_nonempty(&spec.quantity.scope, "pt_def_total_mana_value.quantity.scope")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. Rank #1142: linked_exile_return spec.timing = "owner_next_end_step"
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpecInner {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<String>,
    pub schema_version: u32,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileOwnerNextEndStepSpec {
    pub binding_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cards: Option<String>,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturnSpecInner,
}

pub fn parse_linked_exile_owner_next_end_step_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LinkedExileOwnerNextEndStepSpec> {
    const LABEL: &str = "linked_exile_owner_next_end_step";
    require_schema_v6(schema_version, LABEL)?;
    let map = node
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} must be a JSON object")))?;
    let phase = map
        .get("phase")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.phase must be a string")))?;
    let expected = match phase {
        "exile" => LINKED_EXILE_PHASE_EXILE_KEYS,
        "return" => LINKED_EXILE_PHASE_RETURN_KEYS,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.phase must be \"exile\" or \"return\", got {other:?}"
            )));
        }
    };
    let root = expect_exact_object(node, expected, LABEL)?;
    let _ = expect_exact_object(
        root.get("spec").expect("key checked"),
        LINKED_EXILE_SPEC_EXACT_KEYS,
        "linked_exile_owner_next_end_step.spec",
    )?;
    let parsed: LinkedExileOwnerNextEndStepSpec = decode_strict(node, LABEL)?;
    if parsed.op != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"linked_exile_return\", got {:?}",
            parsed.op
        )));
    }
    require_nonempty(&parsed.binding_id, "linked_exile_owner_next_end_step.binding_id")?;
    if parsed.spec.timing != "owner_next_end_step" {
        return Err(LoweringError::native(format!(
            "{LABEL}.spec.timing must be \"owner_next_end_step\", got {:?}",
            parsed.spec.timing
        )));
    }
    if parsed.spec.controller != "owner" && parsed.spec.controller != "controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}.spec.controller must be \"owner\" or \"controller\", got {:?}",
            parsed.spec.controller
        )));
    }
    if parsed.phase == "exile" {
        match parsed.cards.as_deref() {
            Some(c) if !c.trim().is_empty() => {}
            _ => {
                return Err(LoweringError::native(
                    "linked_exile_owner_next_end_step (phase=exile) requires non-empty cards ref",
                ));
            }
        }
    }
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// 3. Rank #1148: mana spend restriction "mana-restriction-v1|ability.any=*"
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pColoredManaBundle {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pManaCostBundle {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pManaModeSpec {
    pub bundle: W8pColoredManaBundle,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaAbilityAnySpendRestrictionSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: u32,
    pub line_index: u32,
    pub mana_cost: W8pManaCostBundle,
    pub modes: Vec<W8pManaModeSpec>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_ability_any_spend_restriction_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ManaAbilityAnySpendRestrictionSpec> {
    const LABEL: &str = "mana_ability_any_spend_restriction";
    require_schema_v6(schema_version, LABEL)?;
    let root = expect_exact_object(node, MANA_FIXED_OUTPUT_KEYS, LABEL)?;
    let _ = expect_exact_object(
        root.get("mana_cost").expect("key checked"),
        MANA_BUNDLE_COST_KEYS,
        "mana_ability_any_spend_restriction.mana_cost",
    )?;
    let modes = root
        .get("modes")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.modes must be an array")))?;
    if modes.is_empty() {
        return Err(LoweringError::native(format!("{LABEL}.modes must be non-empty")));
    }
    for (idx, mode) in modes.iter().enumerate() {
        let mode_map = expect_exact_object(
            mode,
            MANA_MODE_EXACT_KEYS,
            &format!("{LABEL}.modes[{idx}]"),
        )?;
        let _ = expect_exact_object(
            mode_map.get("bundle").expect("key checked"),
            MANA_BUNDLE_COLORED_KEYS,
            &format!("{LABEL}.modes[{idx}].bundle"),
        )?;
    }
    let spec: ManaAbilityAnySpendRestrictionSpec = decode_strict(node, LABEL)?;
    require_nonempty(&spec.ability_id, "mana_ability_any_spend_restriction.ability_id")?;
    if spec.spend_restriction != "mana-restriction-v1|ability.any=*" {
        return Err(LoweringError::native(format!(
            "{LABEL}.spend_restriction must be \"mana-restriction-v1|ability.any=*\", got {:?}",
            spec.spend_restriction
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. Rank #1152: fixed spell cost modifier turn_relation = "not_caster_turn"
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostTurnRelationModifierSpec {
    pub affected_controller: String,
    pub cast_origin_zones: Vec<String>,
    pub excluded_cast_origin_zones: Vec<String>,
    pub mana_adjustment: Map<String, Value>,
    pub maximum_mana_value: Option<u32>,
    pub minimum_mana_value: Option<u32>,
    pub multiplier: Option<u32>,
    pub ordinal: String,
    pub predicates_any: Vec<W8pObjectQuerySpec>,
    pub schema_version: u32,
    pub turn_relation: String,
}

pub fn parse_cast_cost_turn_relation_modifier_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastCostTurnRelationModifierSpec> {
    const LABEL: &str = "cast_cost_turn_relation_modifier";
    require_schema_v6(schema_version, LABEL)?;
    let root = expect_exact_object(node, CAST_COST_MODIFIER_EXACT_KEYS, LABEL)?;
    let preds = root
        .get("predicates_any")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.predicates_any must be an array")))?;
    if preds.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}.predicates_any must be non-empty"
        )));
    }
    for (idx, pred) in preds.iter().enumerate() {
        let _ = expect_exact_object(
            pred,
            OBJECT_QUERY_EXACT_KEYS,
            &format!("{LABEL}.predicates_any[{idx}]"),
        )?;
    }
    let spec: CastCostTurnRelationModifierSpec = decode_strict(node, LABEL)?;
    if spec.schema_version < 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.schema_version must be >= 2, got {}",
            spec.schema_version
        )));
    }
    match spec.turn_relation.as_str() {
        "not_caster_turn" | "caster_turn" => {}
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}.turn_relation unsupported: {other:?}"
            )));
        }
    }
    if spec.mana_adjustment.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}.mana_adjustment must be non-empty"
        )));
    }
    require_nonempty(&spec.affected_controller, "cast_cost_turn_relation_modifier.affected_controller")?;
    require_nonempty(&spec.ordinal, "cast_cost_turn_relation_modifier.ordinal")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. Rank #1165: land search op with `shared_land_type`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pSearchCountSpec {
    pub maximum: u32,
    pub minimum: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8pSearchSelectorSpec {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSharedLandTypeSpec {
    pub count: W8pSearchCountSpec,
    pub destination: String,
    pub enters_tapped_override: bool,
    pub op: String,
    pub reveal: bool,
    pub schema_version: u32,
    pub selector: W8pSearchSelectorSpec,
    pub shared_land_type: bool,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_search_shared_land_type_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchSharedLandTypeSpec> {
    const LABEL: &str = "search_shared_land_type";
    require_schema_v6(schema_version, LABEL)?;
    let root = expect_exact_object(node, SEARCH_SHARED_LAND_TYPE_EXACT_KEYS, LABEL)?;
    let _ = expect_exact_object(
        root.get("count").expect("key checked"),
        SEARCH_COUNT_EXACT_KEYS,
        "search_shared_land_type.count",
    )?;
    let _ = expect_exact_object(
        root.get("selector").expect("key checked"),
        SEARCH_SELECTOR_EXACT_KEYS,
        "search_shared_land_type.selector",
    )?;
    let spec: SearchSharedLandTypeSpec = decode_strict(node, LABEL)?;
    if spec.op != "search" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"search\", got {:?}",
            spec.op
        )));
    }
    if !spec.shared_land_type {
        return Err(LoweringError::native(format!(
            "{LABEL}.shared_land_type must be true"
        )));
    }
    if spec.count.minimum > spec.count.maximum || spec.count.maximum < 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}.count must satisfy minimum <= maximum and maximum >= 2, got min={} max={}",
            spec.count.minimum, spec.count.maximum
        )));
    }
    if !spec.selector.types.iter().any(|t| t == "land") {
        return Err(LoweringError::native(format!(
            "{LABEL}.selector.types must include \"land\""
        )));
    }
    require_nonempty(&spec.destination, "search_shared_land_type.destination")?;
    require_nonempty(&spec.zone, "search_shared_land_type.zone")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. Rank #1166: dynamic self-entry counter value_source = "max_opponent_draws"
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicEntryAmountSpec {
    pub calculation: String,
    pub coefficient: i64,
    pub minimum: Option<i64>,
    pub offset: i64,
    pub quantity: Option<Value>,
    pub value_source: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicEntryMaxOpponentDrawsSpec {
    pub amount_spec: DynamicEntryAmountSpec,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub rule_id: String,
    pub schema_version: u32,
}

pub fn parse_dynamic_entry_max_opponent_draws_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DynamicEntryMaxOpponentDrawsSpec> {
    const LABEL: &str = "dynamic_entry_max_opponent_draws";
    require_schema_v6(schema_version, LABEL)?;
    let root = expect_exact_object(node, DYNAMIC_ENTRY_COUNTER_HANDLER_KEYS, LABEL)?;
    let _ = expect_exact_object(
        root.get("amount_spec").expect("key checked"),
        DYNAMIC_ENTRY_AMOUNT_SPEC_KEYS,
        "dynamic_entry_max_opponent_draws.amount_spec",
    )?;
    let spec: DynamicEntryMaxOpponentDrawsSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL}.handler_id mismatch: {:?}",
            spec.handler_id
        )));
    }
    if spec.event != "zone.change" {
        return Err(LoweringError::native(format!(
            "{LABEL}.event must be \"zone.change\", got {:?}",
            spec.event
        )));
    }
    if spec.amount_spec.value_source != "max_opponent_draws" {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount_spec.value_source must be \"max_opponent_draws\", got {:?}",
            spec.amount_spec.value_source
        )));
    }
    if spec.amount_spec.coefficient == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount_spec.coefficient must be non-zero"
        )));
    }
    require_nonempty(&spec.counter_name, "dynamic_entry_max_opponent_draws.counter_name")?;
    require_nonempty(&spec.rule_id, "dynamic_entry_max_opponent_draws.rule_id")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. Rank #1189: lose_life with multi-target `players`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifePlayersSpec {
    pub amount: u32,
    pub op: String,
    pub players: String,
}

pub fn parse_lose_life_players_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifePlayersSpec> {
    const LABEL: &str = "lose_life_players";
    require_schema_v6(schema_version, LABEL)?;
    let _ = expect_exact_object(node, LOSE_LIFE_PLAYERS_EXACT_KEYS, LABEL)?;
    let spec: LoseLifePlayersSpec = decode_strict(node, LABEL)?;
    if spec.op != "lose_life" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"lose_life\", got {:?}",
            spec.op
        )));
    }
    if spec.amount == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}.amount must be >= 1"
        )));
    }
    require_nonempty(&spec.players, "lose_life_players.players")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. Rank #1200: transform with `subtype` + `subtype_transform_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformBySubtypeSpec {
    pub op: String,
    pub subtype: String,
    pub subtype_transform_version: u32,
}

pub fn parse_transform_by_subtype_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TransformBySubtypeSpec> {
    const LABEL: &str = "transform_by_subtype";
    require_schema_v6(schema_version, LABEL)?;
    let _ = expect_exact_object(node, TRANSFORM_BY_SUBTYPE_EXACT_KEYS, LABEL)?;
    let spec: TransformBySubtypeSpec = decode_strict(node, LABEL)?;
    if spec.op != "transform" {
        return Err(LoweringError::native(format!(
            "{LABEL}.op must be \"transform\", got {:?}",
            spec.op
        )));
    }
    if spec.subtype_transform_version < 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}.subtype_transform_version must be >= 1, got {}",
            spec.subtype_transform_version
        )));
    }
    require_nonempty(&spec.subtype, "transform_by_subtype.subtype")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_pt_def_total_mana_value_and_enforces_schema_v6() {
        let payload = json!({
            "define_power": true,
            "define_toughness": true,
            "schema_version": 1,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": true,
                "mana_colors": [],
                "multiplier": 1,
                "offset": 0,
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
                "reduction": "total_mana_value",
                "schema_version": 2,
                "scope": "controller_zone"
            }
        });
        assert!(parse_pt_def_total_mana_value_spec(5, &payload).is_err());
        let parsed = parse_pt_def_total_mana_value_spec(6, &payload).expect("pt def ok");
        assert_eq!(parsed.quantity.reduction, "total_mana_value");
        assert!(parsed.quantity.exclude_source);
    }

    #[test]
    fn parses_linked_exile_owner_next_end_step_both_phases() {
        let exile_node = json!({
            "binding_id": "blink:047c9205ea60aa49d125af26",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 22,
                "tapped": false,
                "timing": "owner_next_end_step"
            }
        });
        let ret_node = json!({
            "binding_id": "blink:047c9205ea60aa49d125af26",
            "op": "linked_exile_return",
            "phase": "return",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 22,
                "tapped": false,
                "timing": "owner_next_end_step"
            }
        });
        let exile = parse_linked_exile_owner_next_end_step_spec(6, &exile_node).expect("exile ok");
        let ret = parse_linked_exile_owner_next_end_step_spec(6, &ret_node).expect("return ok");
        assert_eq!(exile.cards.as_deref(), Some("$targets"));
        assert_eq!(ret.spec.timing, "owner_next_end_step");
        assert!(ret.cards.is_none());
    }

    #[test]
    fn parses_mana_ability_any_and_cast_cost_turn_relation() {
        let mana = json!({
            "ability_id": "ab1",
            "cost_text": "{T}",
            "effect_text": "Add {C}{U}. Spend this mana only to activate abilities.",
            "life_payment": 0,
            "line_index": 0,
            "mana_cost": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
            "modes": [{ "bundle": { "B": 0, "C": 1, "G": 0, "R": 0, "U": 1, "W": 0 } }],
            "oracle_line": "{T}: Add {C}{U}. Spend this mana only to activate abilities.",
            "sacrifice_source": false,
            "spend_restriction": "mana-restriction-v1|ability.any=*",
            "tap_source": true
        });
        let parsed_mana =
            parse_mana_ability_any_spend_restriction_spec(6, &mana).expect("mana ok");
        assert_eq!(parsed_mana.modes[0].bundle.u, 1);

        let cost_mod = json!({
            "affected_controller": "all_players",
            "cast_origin_zones": [],
            "excluded_cast_origin_zones": [],
            "mana_adjustment": { "GENERIC": 3 },
            "maximum_mana_value": null,
            "minimum_mana_value": null,
            "multiplier": null,
            "ordinal": "any",
            "predicates_any": [{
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
            }],
            "schema_version": 2,
            "turn_relation": "not_caster_turn"
        });
        let parsed_mod =
            parse_cast_cost_turn_relation_modifier_spec(6, &cost_mod).expect("cost mod ok");
        assert_eq!(parsed_mod.turn_relation, "not_caster_turn");
    }

    #[test]
    fn parses_search_shared_land_type_and_dynamic_entry_counter() {
        let search = json!({
            "count": { "maximum": 2, "minimum": 0 },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "reveal": false,
            "schema_version": 2,
            "selector": { "supertypes": ["basic"], "types": ["land"] },
            "shared_land_type": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "zone": "library"
        });
        let parsed_search = parse_search_shared_land_type_spec(6, &search).expect("search ok");
        assert!(parsed_search.shared_land_type);
        assert!(parsed_search.enters_tapped_override);

        let entry = json!({
            "amount_spec": {
                "calculation": "multiply",
                "coefficient": 1,
                "minimum": null,
                "offset": 0,
                "quantity": null,
                "value_source": "max_opponent_draws"
            },
            "counter_name": "+1/+1",
            "event": "zone.change",
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "requires_complete_card_program": true,
            "rule_id": "614.1c",
            "schema_version": 1
        });
        let parsed_entry =
            parse_dynamic_entry_max_opponent_draws_spec(6, &entry).expect("entry ok");
        assert_eq!(parsed_entry.amount_spec.value_source, "max_opponent_draws");
    }

    #[test]
    fn parses_lose_life_players_and_transform_by_subtype_and_rejects_extra_keys() {
        let lose = json!({
            "amount": 2,
            "op": "lose_life",
            "players": "$targets"
        });
        let parsed_lose = parse_lose_life_players_spec(6, &lose).expect("lose_life ok");
        assert_eq!(parsed_lose.amount, 2);

        let lose_extra = json!({
            "amount": 2,
            "op": "lose_life",
            "players": "$targets",
            "extra": true
        });
        assert!(parse_lose_life_players_spec(6, &lose_extra).is_err());

        let tf = json!({
            "op": "transform",
            "subtype": "human",
            "subtype_transform_version": 1
        });
        let parsed_tf = parse_transform_by_subtype_spec(6, &tf).expect("transform ok");
        assert_eq!(parsed_tf.subtype, "human");
        assert_eq!(parsed_tf.subtype_transform_version, 1);
    }
}
