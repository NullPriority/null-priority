//! W8_HOOKLIST:
//! Additive Wave 8I submodule for strict typed specifications and exact-key
//! validators covering six library-inspection, top-reveal, colored-hand-reveal,
//! bounded-hand-cast, and `fixed_library_selection` (`predicate_groups` + `look_count`)
//! families.
//!
//! Corpus audit across `np_project_v6_wave7_final/results.jsonl` and
//! `corpus_enriched_jsonl` (77 shards):
//! - `look_top_shared_type_reveal`:
//!   `results.jsonl` 14 cards (`blocked_native`: 14) | `corpus_enriched_jsonl` 14 cards, 14 nodes.
//!   Exact keys: `["op", "player", "result"]`.
//!   `result` exact keys: `["effects", "mechanics", "schema_version"]` (`schema_version` in {1, 2, 3}).
//! - `inspect_target_library`:
//!   `results.jsonl` 12 cards (`blocked_native`: 12) | `corpus_enriched_jsonl` 12 cards, 12 nodes.
//!   Exact keys: `["inspection", "op", "player", "target"]`.
//!   `inspection` exact keys: `["count", "mode", "opponent_only", "schema_version"]`.
//!   `mode` enum: `"look"` (7), `"may_graveyard"` (3), `"one_graveyard"` (1), `"one_exile"` (1).
//! - `reveal_colored_hand_then_effect`:
//!   `results.jsonl` 12 cards (`blocked_native`: 12) | `corpus_enriched_jsonl` 12 cards, 12 nodes.
//!   Exact keys: `["op", "player", "reveal"]`.
//!   `reveal` exact key sets:
//!   - Color template (10): `["color", "result", "schema_version"]` (`schema_version == 1`).
//!   - Subtype treasure (1): `["result", "schema_version", "subtype"]` (`schema_version == 3`, `result == "treasure"`).
//!   - Nonland matching MV treasures (1): `["maximum", "result", "schema_version", "selection"]` (`schema_version == 2`, `result == "matching_mana_value_treasures"`).
//! - `choose_objects` / `bounded_hand_cast`:
//!   `results.jsonl` 13 cards (`blocked_native`: 13) | `corpus_enriched_jsonl` 16 cards, 16 nodes.
//!   Outer exact keys: `["bounded_hand_cast", "op", "player"]`.
//!   `bounded_hand_cast` exact key sets:
//!   - `["mana_value_limit", "schema_version"]` (11)
//!   - `["schema_version"]` (3)
//!   - `["hand_owner", "schema_version"]` (2, `hand_owner == "$context.target"`)
//!   `mana_value_limit` exact keys: `["maximum", "schema_version"]` (`schema_version == 1`).
//! - `fixed_library_selection` (`entry_tapped` + `look_count` + `mana_value_limit`):
//!   `results.jsonl` 12 cards (`blocked_native`: 12) | `corpus_enriched_jsonl` 21 cards, 23 nodes.
//!   Exact key sets:
//!   - Base (18): `["entry_tapped", "look_count", "mana_value_limit", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"]`
//!   - With `entry_followup` (2): base + `"entry_followup"`
//!   - With `total_mana_value_max` (2): base + `"total_mana_value_max"`
//!   - With `entry_trigger` (1): base + `"entry_trigger"`
//! - `fixed_library_selection` (`predicate_groups` + `look_count` + `selected_destination`):
//!   `results.jsonl` 13 cards (`blocked_native`: 11, `blocked_upstream`: 2) | `corpus_enriched_jsonl` 14 nodes (235 cards / 248 nodes across all `predicate_groups` + `look_count` variants including the 224 base 11-key nodes).
//!   Exact keys (14-node `selected_destination` family): `["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"]`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_inst_library_reveal;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/`:
//!    - `instructions.rs` (`OPCODE_TABLE`):
//!      - `("look_top_shared_type_reveal", ...)` -> validate via `validate_look_top_shared_type_reveal`
//!      - `("inspect_target_library", ...)` -> validate via `validate_inspect_target_library`
//!      - `("reveal_colored_hand_then_effect", ...)` -> validate via `validate_reveal_colored_hand_then_effect`
//!    - `instructions.rs:486` (`lower_choose_objects_with_w7`):
//!      - Route nodes containing `"bounded_hand_cast"` through `validate_bounded_hand_cast`
//!    - `instructions.rs:4279` (`lower_fixed_library_selection`) / `w9_scry_surveil_mill.rs:461`:
//!      - Route `entry_tapped` + `look_count` + `mana_value_limit` through `validate_entry_tapped_library_selection`
//!      - Route `selected_destination` + `predicate_groups` + `look_count` through `validate_predicate_groups_selected_dest`
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`, zero modifications to existing files.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32,
};

pub const MIN_SCHEMA_VERSION: u16 = 6;

pub const OP_LOOK_TOP_SHARED_TYPE_REVEAL: &str = "look_top_shared_type_reveal";
pub const OP_INSPECT_TARGET_LIBRARY: &str = "inspect_target_library";
pub const OP_REVEAL_COLORED_HAND_THEN_EFFECT: &str = "reveal_colored_hand_then_effect";
pub const OP_CHOOSE_OBJECTS: &str = "choose_objects";
pub const OP_FIXED_LIBRARY_SELECTION: &str = "fixed_library_selection";

const LOOK_TOP_SHARED_KEYS: &[&str] = &["op", "player", "result"];
const LOOK_TOP_SHARED_RESULT_KEYS: &[&str] = &["effects", "mechanics", "schema_version"];

const INSPECT_TARGET_LIB_KEYS: &[&str] = &["inspection", "op", "player", "target"];
const INSPECT_TARGET_LIB_INNER_KEYS: &[&str] = &["count", "mode", "opponent_only", "schema_version"];

const REVEAL_COLORED_KEYS: &[&str] = &["op", "player", "reveal"];
const REVEAL_COLOR_KEYS: &[&str] = &["color", "result", "schema_version"];
const REVEAL_SUBTYPE_TREASURE_KEYS: &[&str] = &["result", "schema_version", "subtype"];
const REVEAL_NONLAND_MV_TREASURE_KEYS: &[&str] =
    &["maximum", "result", "schema_version", "selection"];
const REVEAL_COLOR_RESULT_KEYS: &[&str] = &["effect", "kind", "schema_version", "target_schema"];
const REVEAL_SCALED_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const BOUNDED_HAND_CAST_OUTER_KEYS: &[&str] = &["bounded_hand_cast", "op", "player"];
const BOUNDED_HAND_CAST_BASE_KEYS: &[&str] = &["schema_version"];
const BOUNDED_HAND_CAST_MV_KEYS: &[&str] = &["mana_value_limit", "schema_version"];
const BOUNDED_HAND_CAST_OWNER_KEYS: &[&str] = &["hand_owner", "schema_version"];
const MV_LIMIT_KEYS: &[&str] = &["maximum", "schema_version"];

const ENTRY_TAPPED_BASE_KEYS: &[&str] = &[
    "entry_tapped",
    "look_count",
    "mana_value_limit",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
];
const ENTRY_TAPPED_FOLLOWUP_KEYS: &[&str] = &[
    "entry_followup",
    "entry_tapped",
    "look_count",
    "mana_value_limit",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
];
const ENTRY_TAPPED_TOTAL_MV_KEYS: &[&str] = &[
    "entry_tapped",
    "look_count",
    "mana_value_limit",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
    "total_mana_value_max",
];
const ENTRY_TAPPED_TRIGGER_KEYS: &[&str] = &[
    "entry_tapped",
    "entry_trigger",
    "look_count",
    "mana_value_limit",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
];
const ENTRY_FOLLOWUP_SHORT_KEYS: &[&str] = &["counters"];
const ENTRY_FOLLOWUP_FULL_KEYS: &[&str] = &["counters", "mana_value_max", "schema_version"];
const ENTRY_TRIGGER_KEYS: &[&str] = &["kind", "value"];
const ENTRY_TRIGGER_VAL_KEYS: &[&str] =
    &["ability_id", "event", "label", "schema_version", "semantic_key"];

const PRED_GROUPS_SELECTED_DEST_KEYS: &[&str] = &[
    "look_count",
    "maximum",
    "minimum",
    "op",
    "player",
    "predicate_groups",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
    "schema_version",
    "selected_destination",
    "selected_reveal",
    "selection_policy",
];

fn require_min_schema(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    let actual: BTreeSet<&str> = map.keys().map(String::as_str).collect();
    let wanted: BTreeSet<&str> = expected.iter().copied().collect();
    if actual != wanted {
        return Err(LoweringError::native(format!(
            "{label} unexpected keys: got {actual:?}, expected {wanted:?}"
        )));
    }
    Ok(())
}

fn require_one_of_key_sets(
    map: &Map<String, Value>,
    candidates: &[&[&str]],
    label: &str,
) -> LoweringResult<usize> {
    let actual: BTreeSet<&str> = map.keys().map(String::as_str).collect();
    for (idx, candidate) in candidates.iter().enumerate() {
        let wanted: BTreeSet<&str> = candidate.iter().copied().collect();
        if actual == wanted {
            return Ok(idx);
        }
    }
    Err(LoweringError::native(format!(
        "{label} unexpected key set: got {actual:?}"
    )))
}

fn as_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn as_array<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Vec<Value>> {
    value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON array")))
}

fn require_controller(value: &Value, label: &str) -> LoweringResult<String> {
    let s = exact_str(value, label)?;
    if s != "$controller" {
        return Err(LoweringError::native(format!(
            "{label} must be \"$controller\", got {s:?}"
        )));
    }
    Ok(s.to_owned())
}

// ============================================================================
// 1. look_top_shared_type_reveal (14c results / 14c enriched)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookTopSharedTypeRevealSpec {
    pub player: String,
    pub result_schema_version: u16,
    pub mechanics: Vec<String>,
    pub effect_ops: Vec<String>,
}

pub fn validate_look_top_shared_type_reveal(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<LookTopSharedTypeRevealSpec> {
    require_min_schema(schema_version, OP_LOOK_TOP_SHARED_TYPE_REVEAL)?;
    require_exact_keys(map, LOOK_TOP_SHARED_KEYS, OP_LOOK_TOP_SHARED_TYPE_REVEAL)?;
    if exact_str(&map["op"], "op")? != OP_LOOK_TOP_SHARED_TYPE_REVEAL {
        return Err(LoweringError::native("op mismatch for look_top_shared_type_reveal"));
    }
    let player = require_controller(&map["player"], "look_top_shared_type_reveal.player")?;
    let result = as_object(&map["result"], "look_top_shared_type_reveal.result")?;
    require_exact_keys(
        result,
        LOOK_TOP_SHARED_RESULT_KEYS,
        "look_top_shared_type_reveal.result",
    )?;
    let result_schema_version = exact_u16(&result["schema_version"], "result.schema_version")?;
    if !matches!(result_schema_version, 1 | 2 | 3) {
        return Err(LoweringError::native(format!(
            "look_top_shared_type_reveal.result.schema_version must be 1, 2, or 3 (got {result_schema_version})"
        )));
    }
    let mechanics = exact_str_list(&result["mechanics"], "result.mechanics")?
        .into_iter()
        .map(str::to_owned)
        .collect::<Vec<_>>();
    if mechanics.is_empty() {
        return Err(LoweringError::native(
            "look_top_shared_type_reveal.result.mechanics must not be empty",
        ));
    }
    let effects = as_array(&result["effects"], "result.effects")?;
    if effects.is_empty() {
        return Err(LoweringError::native(
            "look_top_shared_type_reveal.result.effects must not be empty",
        ));
    }
    let mut effect_ops = Vec::with_capacity(effects.len());
    for (idx, eff) in effects.iter().enumerate() {
        let obj = as_object(eff, &format!("result.effects[{idx}]"))?;
        let op = exact_nonempty_str(
            obj.get("op")
                .ok_or_else(|| LoweringError::native(format!("result.effects[{idx}] missing op")))?,
            &format!("result.effects[{idx}].op"),
        )?;
        effect_ops.push(op.to_owned());
    }
    Ok(LookTopSharedTypeRevealSpec {
        player,
        result_schema_version,
        mechanics,
        effect_ops,
    })
}

// ============================================================================
// 2. inspect_target_library (12c results / 12c enriched)
// ============================================================================

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetLibraryInspectionMode {
    Look,
    MayGraveyard,
    OneGraveyard,
    OneExile,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InspectTargetLibrarySpec {
    pub player: String,
    pub target: String,
    pub count: u16,
    pub mode: TargetLibraryInspectionMode,
    pub opponent_only: bool,
    pub inspection_schema_version: u16,
}

pub fn validate_inspect_target_library(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<InspectTargetLibrarySpec> {
    require_min_schema(schema_version, OP_INSPECT_TARGET_LIBRARY)?;
    require_exact_keys(map, INSPECT_TARGET_LIB_KEYS, OP_INSPECT_TARGET_LIBRARY)?;
    if exact_str(&map["op"], "op")? != OP_INSPECT_TARGET_LIBRARY {
        return Err(LoweringError::native("op mismatch for inspect_target_library"));
    }
    let player = require_controller(&map["player"], "inspect_target_library.player")?;
    let target = exact_str(&map["target"], "inspect_target_library.target")?;
    if target != "$target.0" {
        return Err(LoweringError::native(format!(
            "inspect_target_library.target must be \"$target.0\", got {target:?}"
        )));
    }
    let inspection = as_object(&map["inspection"], "inspect_target_library.inspection")?;
    require_exact_keys(
        inspection,
        INSPECT_TARGET_LIB_INNER_KEYS,
        "inspect_target_library.inspection",
    )?;
    let inspection_schema_version =
        exact_u16(&inspection["schema_version"], "inspection.schema_version")?;
    if inspection_schema_version != 1 {
        return Err(LoweringError::native(format!(
            "inspect_target_library.inspection.schema_version must be 1 (got {inspection_schema_version})"
        )));
    }
    let count = exact_u16(&inspection["count"], "inspection.count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "inspect_target_library.inspection.count must be >= 1",
        ));
    }
    let mode = match exact_str(&inspection["mode"], "inspection.mode")? {
        "look" => TargetLibraryInspectionMode::Look,
        "may_graveyard" => TargetLibraryInspectionMode::MayGraveyard,
        "one_graveyard" => TargetLibraryInspectionMode::OneGraveyard,
        "one_exile" => TargetLibraryInspectionMode::OneExile,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported inspect_target_library mode {other:?}"
            )));
        }
    };
    let opponent_only = exact_bool(&inspection["opponent_only"], "inspection.opponent_only")?;
    Ok(InspectTargetLibrarySpec {
        player,
        target: target.to_owned(),
        count,
        mode,
        opponent_only,
        inspection_schema_version,
    })
}

// ============================================================================
// 3. reveal_colored_hand_then_effect (12c results / 12c enriched)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandResultTemplate {
    pub kind: String,
    pub schema_version: u16,
    pub effect_op: String,
    pub has_target_schema: bool,
    pub scaled_coefficients: Vec<i32>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "variant", rename_all = "snake_case")]
pub enum RevealHandVariant {
    Color {
        color: String,
        schema_version: u16,
        result: RevealColoredHandResultTemplate,
    },
    SubtypeTreasure {
        subtype: String,
        schema_version: u16,
    },
    NonlandMatchingManaValueTreasures {
        maximum: u16,
        schema_version: u16,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpec {
    pub player: String,
    pub reveal: RevealHandVariant,
}

fn validate_scaled_hand_reveal_amount(value: &Value, label: &str) -> LoweringResult<i32> {
    let obj = as_object(value, label)?;
    require_exact_keys(obj, REVEAL_SCALED_AMOUNT_KEYS, label)?;
    if exact_str(&obj["kind"], &format!("{label}.kind"))? != "selected_hand_reveal_count" {
        return Err(LoweringError::native(format!(
            "{label}.kind must be \"selected_hand_reveal_count\""
        )));
    }
    if exact_u16(&obj["schema_version"], &format!("{label}.schema_version"))? != 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 1"
        )));
    }
    exact_i32(&obj["coefficient"], &format!("{label}.coefficient"))
}

pub fn validate_reveal_colored_hand_then_effect(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<RevealColoredHandThenEffectSpec> {
    require_min_schema(schema_version, OP_REVEAL_COLORED_HAND_THEN_EFFECT)?;
    require_exact_keys(map, REVEAL_COLORED_KEYS, OP_REVEAL_COLORED_HAND_THEN_EFFECT)?;
    if exact_str(&map["op"], "op")? != OP_REVEAL_COLORED_HAND_THEN_EFFECT {
        return Err(LoweringError::native(
            "op mismatch for reveal_colored_hand_then_effect",
        ));
    }
    let player = require_controller(&map["player"], "reveal_colored_hand_then_effect.player")?;
    let reveal_obj = as_object(&map["reveal"], "reveal_colored_hand_then_effect.reveal")?;
    let variant_idx = require_one_of_key_sets(
        reveal_obj,
        &[
            REVEAL_COLOR_KEYS,
            REVEAL_SUBTYPE_TREASURE_KEYS,
            REVEAL_NONLAND_MV_TREASURE_KEYS,
        ],
        "reveal_colored_hand_then_effect.reveal",
    )?;
    let reveal = match variant_idx {
        0 => {
            let color = exact_str(&reveal_obj["color"], "reveal.color")?;
            if !matches!(color, "W" | "U" | "B" | "R" | "G") {
                return Err(LoweringError::native(format!(
                    "reveal.color must be W/U/B/R/G, got {color:?}"
                )));
            }
            let rsv = exact_u16(&reveal_obj["schema_version"], "reveal.schema_version")?;
            if rsv != 1 {
                return Err(LoweringError::native(format!(
                    "reveal.schema_version must be 1 for color variant (got {rsv})"
                )));
            }
            let res_obj = as_object(&reveal_obj["result"], "reveal.result")?;
            require_exact_keys(res_obj, REVEAL_COLOR_RESULT_KEYS, "reveal.result")?;
            let kind = exact_str(&res_obj["kind"], "reveal.result.kind")?;
            if kind != "colored_hand_result_template" {
                return Err(LoweringError::native(format!(
                    "reveal.result.kind must be \"colored_hand_result_template\", got {kind:?}"
                )));
            }
            let res_sv = exact_u16(&res_obj["schema_version"], "reveal.result.schema_version")?;
            if res_sv != 1 {
                return Err(LoweringError::native(format!(
                    "reveal.result.schema_version must be 1 (got {res_sv})"
                )));
            }
            let eff_obj = as_object(&res_obj["effect"], "reveal.result.effect")?;
            let eff_op = exact_nonempty_str(
                eff_obj
                    .get("op")
                    .ok_or_else(|| LoweringError::native("reveal.result.effect missing op"))?,
                "reveal.result.effect.op",
            )?;
            let mut scaled_coefficients = Vec::new();
            match eff_op {
                "modify_stats_until_end_of_turn" => {
                    scaled_coefficients.push(validate_scaled_hand_reveal_amount(
                        eff_obj.get("power").ok_or_else(|| {
                            LoweringError::native("modify_stats_until_end_of_turn missing power")
                        })?,
                        "effect.power",
                    )?);
                    scaled_coefficients.push(validate_scaled_hand_reveal_amount(
                        eff_obj.get("toughness").ok_or_else(|| {
                            LoweringError::native("modify_stats_until_end_of_turn missing toughness")
                        })?,
                        "effect.toughness",
                    )?);
                }
                "life" => {
                    scaled_coefficients.push(validate_scaled_hand_reveal_amount(
                        eff_obj
                            .get("delta")
                            .ok_or_else(|| LoweringError::native("life missing delta"))?,
                        "effect.delta",
                    )?);
                }
                "damage" => {
                    scaled_coefficients.push(validate_scaled_hand_reveal_amount(
                        eff_obj
                            .get("amount")
                            .ok_or_else(|| LoweringError::native("damage missing amount"))?,
                        "effect.amount",
                    )?);
                }
                "counter_unless_pay" => {
                    let cost = as_object(
                        eff_obj
                            .get("cost")
                            .ok_or_else(|| LoweringError::native("counter_unless_pay missing cost"))?,
                        "effect.cost",
                    )?;
                    scaled_coefficients.push(validate_scaled_hand_reveal_amount(
                        cost.get("GENERIC").ok_or_else(|| {
                            LoweringError::native("counter_unless_pay cost missing GENERIC")
                        })?,
                        "effect.cost.GENERIC",
                    )?);
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported reveal_colored_hand_then_effect template op {other:?}"
                    )));
                }
            }
            RevealHandVariant::Color {
                color: color.to_owned(),
                schema_version: rsv,
                result: RevealColoredHandResultTemplate {
                    kind: kind.to_owned(),
                    schema_version: res_sv,
                    effect_op: eff_op.to_owned(),
                    has_target_schema: !res_obj["target_schema"].is_null(),
                    scaled_coefficients,
                },
            }
        }
        1 => {
            if exact_str(&reveal_obj["result"], "reveal.result")? != "treasure" {
                return Err(LoweringError::native(
                    "subtype reveal variant requires result == \"treasure\"",
                ));
            }
            let rsv = exact_u16(&reveal_obj["schema_version"], "reveal.schema_version")?;
            if rsv != 3 {
                return Err(LoweringError::native(format!(
                    "subtype treasure reveal requires schema_version == 3 (got {rsv})"
                )));
            }
            let subtype = exact_nonempty_str(&reveal_obj["subtype"], "reveal.subtype")?;
            RevealHandVariant::SubtypeTreasure {
                subtype: subtype.to_owned(),
                schema_version: rsv,
            }
        }
        2 => {
            if exact_str(&reveal_obj["result"], "reveal.result")? != "matching_mana_value_treasures" {
                return Err(LoweringError::native(
                    "nonland reveal variant requires result == \"matching_mana_value_treasures\"",
                ));
            }
            if exact_str(&reveal_obj["selection"], "reveal.selection")? != "nonland" {
                return Err(LoweringError::native(
                    "nonland reveal variant requires selection == \"nonland\"",
                ));
            }
            let rsv = exact_u16(&reveal_obj["schema_version"], "reveal.schema_version")?;
            if rsv != 2 {
                return Err(LoweringError::native(format!(
                    "nonland matching MV treasure reveal requires schema_version == 2 (got {rsv})"
                )));
            }
            let maximum = exact_u16(&reveal_obj["maximum"], "reveal.maximum")?;
            if maximum == 0 {
                return Err(LoweringError::native("reveal.maximum must be >= 1"));
            }
            RevealHandVariant::NonlandMatchingManaValueTreasures {
                maximum,
                schema_version: rsv,
            }
        }
        _ => unreachable!(),
    };
    Ok(RevealColoredHandThenEffectSpec { player, reveal })
}

// ============================================================================
// 4. choose_objects / bounded_hand_cast (13c results / 16c enriched)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ManaValueMaximumSpec {
    Literal { value: u32 },
    Symbolic { expr: String },
    PublicQueryEffectAmount { coefficient: i32, schema_version: u16 },
    ScalarEffectAmount { coefficient: i32, schema_version: u16 },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundedHandCastSpec {
    pub player: String,
    pub inner_schema_version: u16,
    pub hand_owner: Option<String>,
    pub mana_value_limit: Option<ManaValueMaximumSpec>,
}

fn validate_mana_value_maximum(value: &Value, label: &str) -> LoweringResult<ManaValueMaximumSpec> {
    if let Some(n) = value.as_u64() {
        let v = u32::try_from(n)
            .map_err(|_| LoweringError::native(format!("{label} overflows u32")))?;
        return Ok(ManaValueMaximumSpec::Literal { value: v });
    }
    if let Some(s) = value.as_str() {
        if !matches!(s, "$x" | "$context.amount") {
            return Err(LoweringError::native(format!(
                "unsupported {label} symbolic expr {s:?}"
            )));
        }
        return Ok(ManaValueMaximumSpec::Symbolic { expr: s.to_owned() });
    }
    let obj = as_object(value, label)?;
    let kind = exact_str(
        obj.get("kind")
            .ok_or_else(|| LoweringError::native(format!("{label} object missing kind")))?,
        &format!("{label}.kind"),
    )?;
    let sv = exact_u16(
        obj.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{label} object missing schema_version")))?,
        &format!("{label}.schema_version"),
    )?;
    let coefficient = exact_i32(
        obj.get("coefficient")
            .ok_or_else(|| LoweringError::native(format!("{label} object missing coefficient")))?,
        &format!("{label}.coefficient"),
    )?;
    match kind {
        "public_query_effect_amount" => Ok(ManaValueMaximumSpec::PublicQueryEffectAmount {
            coefficient,
            schema_version: sv,
        }),
        "scalar_effect_amount" => Ok(ManaValueMaximumSpec::ScalarEffectAmount {
            coefficient,
            schema_version: sv,
        }),
        other => Err(LoweringError::native(format!(
            "unsupported {label}.kind {other:?}"
        ))),
    }
}

pub fn validate_bounded_hand_cast(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<BoundedHandCastSpec> {
    require_min_schema(schema_version, "bounded_hand_cast")?;
    require_exact_keys(map, BOUNDED_HAND_CAST_OUTER_KEYS, "bounded_hand_cast")?;
    if exact_str(&map["op"], "op")? != OP_CHOOSE_OBJECTS {
        return Err(LoweringError::native(
            "bounded_hand_cast requires op == \"choose_objects\"",
        ));
    }
    let player = require_controller(&map["player"], "bounded_hand_cast.player")?;
    let inner = as_object(&map["bounded_hand_cast"], "bounded_hand_cast.bounded_hand_cast")?;
    let variant_idx = require_one_of_key_sets(
        inner,
        &[
            BOUNDED_HAND_CAST_BASE_KEYS,
            BOUNDED_HAND_CAST_MV_KEYS,
            BOUNDED_HAND_CAST_OWNER_KEYS,
        ],
        "bounded_hand_cast.bounded_hand_cast",
    )?;
    let inner_schema_version =
        exact_u16(&inner["schema_version"], "bounded_hand_cast.schema_version")?;
    if inner_schema_version == 0 {
        return Err(LoweringError::native(
            "bounded_hand_cast.schema_version must be >= 1",
        ));
    }
    let mut hand_owner = None;
    let mut mana_value_limit = None;
    match variant_idx {
        0 => {}
        1 => {
            let mv_obj = as_object(&inner["mana_value_limit"], "bounded_hand_cast.mana_value_limit")?;
            require_exact_keys(mv_obj, MV_LIMIT_KEYS, "bounded_hand_cast.mana_value_limit")?;
            if exact_u16(&mv_obj["schema_version"], "mana_value_limit.schema_version")? != 1 {
                return Err(LoweringError::native(
                    "bounded_hand_cast.mana_value_limit.schema_version must be 1",
                ));
            }
            mana_value_limit = Some(validate_mana_value_maximum(
                &mv_obj["maximum"],
                "bounded_hand_cast.mana_value_limit.maximum",
            )?);
        }
        2 => {
            let owner = exact_str(&inner["hand_owner"], "bounded_hand_cast.hand_owner")?;
            if owner != "$context.target" {
                return Err(LoweringError::native(format!(
                    "bounded_hand_cast.hand_owner must be \"$context.target\", got {owner:?}"
                )));
            }
            hand_owner = Some(owner.to_owned());
        }
        _ => unreachable!(),
    }
    Ok(BoundedHandCastSpec {
        player,
        inner_schema_version,
        hand_owner,
        mana_value_limit,
    })
}

// ============================================================================
// 5. fixed_library_selection: entry_tapped + look_count + mana_value_limit
//    (12c results / 21c enriched, 23 nodes)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryFollowupSpec {
    pub counters: u32,
    pub mana_value_max: Option<u32>,
    pub schema_version: Option<u16>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryTriggerSpec {
    pub kind: String,
    pub ability_id: String,
    pub event: String,
    pub schema_version: u16,
    pub semantic_key: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryTappedLibrarySelectionSpec {
    pub player: String,
    pub look_count: u16,
    pub minimum: u16,
    pub maximum: u16,
    pub entry_tapped: bool,
    pub mana_value_limit: Option<ManaValueMaximumSpec>,
    pub total_mana_value_max: Option<u32>,
    pub public_reveal: bool,
    pub selected_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_destination: String,
    pub selection_policy: String,
    pub predicate_group_count: usize,
    pub node_schema_version: u16,
    pub entry_followup: Option<EntryFollowupSpec>,
    pub entry_trigger: Option<EntryTriggerSpec>,
}

pub fn validate_entry_tapped_library_selection(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<EntryTappedLibrarySelectionSpec> {
    require_min_schema(schema_version, "entry_tapped_library_selection")?;
    let variant_idx = require_one_of_key_sets(
        map,
        &[
            ENTRY_TAPPED_BASE_KEYS,
            ENTRY_TAPPED_FOLLOWUP_KEYS,
            ENTRY_TAPPED_TOTAL_MV_KEYS,
            ENTRY_TAPPED_TRIGGER_KEYS,
        ],
        "entry_tapped_library_selection",
    )?;
    if exact_str(&map["op"], "op")? != OP_FIXED_LIBRARY_SELECTION {
        return Err(LoweringError::native(
            "entry_tapped_library_selection requires op == \"fixed_library_selection\"",
        ));
    }
    let player = require_controller(&map["player"], "entry_tapped_library_selection.player")?;
    let look_count = exact_u16(&map["look_count"], "look_count")?;
    if look_count == 0 {
        return Err(LoweringError::native("look_count must be >= 1"));
    }
    let minimum = exact_u16(&map["minimum"], "minimum")?;
    let maximum = exact_u16(&map["maximum"], "maximum")?;
    if maximum == 0 || minimum > maximum || maximum > look_count {
        return Err(LoweringError::native(format!(
            "invalid selection bounds min={minimum} max={maximum} look_count={look_count}"
        )));
    }
    let entry_tapped = exact_bool(&map["entry_tapped"], "entry_tapped")?;
    let mana_value_limit = if map["mana_value_limit"].is_null() {
        None
    } else if let Some(s) = map["mana_value_limit"].as_str() {
        if s != "controlled_land_count" {
            return Err(LoweringError::native(format!(
                "unsupported mana_value_limit string {s:?}"
            )));
        }
        Some(ManaValueMaximumSpec::Symbolic { expr: s.to_owned() })
    } else {
        let mv_obj = as_object(&map["mana_value_limit"], "mana_value_limit")?;
        require_exact_keys(mv_obj, MV_LIMIT_KEYS, "mana_value_limit")?;
        if exact_u16(&mv_obj["schema_version"], "mana_value_limit.schema_version")? != 1 {
            return Err(LoweringError::native("mana_value_limit.schema_version must be 1"));
        }
        Some(validate_mana_value_maximum(
            &mv_obj["maximum"],
            "mana_value_limit.maximum",
        )?)
    };
    let selected_destination = exact_str(&map["selected_destination"], "selected_destination")?;
    if selected_destination != "battlefield" {
        return Err(LoweringError::native(format!(
            "entry_tapped_library_selection selected_destination must be \"battlefield\", got {selected_destination:?}"
        )));
    }
    let remainder_destination = exact_str(&map["remainder_destination"], "remainder_destination")?;
    if !matches!(
        remainder_destination,
        "library_bottom" | "library_shuffle" | "graveyard"
    ) {
        return Err(LoweringError::native(format!(
            "unsupported remainder_destination {remainder_destination:?}"
        )));
    }
    let remainder_order = exact_str(&map["remainder_order"], "remainder_order")?;
    if !matches!(remainder_order, "random" | "chosen") {
        return Err(LoweringError::native(format!(
            "unsupported remainder_order {remainder_order:?}"
        )));
    }
    let selection_policy = exact_str(&map["selection_policy"], "selection_policy")?;
    if !matches!(
        selection_policy,
        "up_to_matching" | "all_matching" | "random_matching"
    ) {
        return Err(LoweringError::native(format!(
            "unsupported selection_policy {selection_policy:?}"
        )));
    }
    let predicate_groups = as_array(&map["predicate_groups"], "predicate_groups")?;
    if predicate_groups.is_empty() {
        return Err(LoweringError::native(
            "entry_tapped_library_selection requires non-empty predicate_groups",
        ));
    }
    let node_schema_version = exact_u16(&map["schema_version"], "schema_version")?;
    let mut entry_followup = None;
    let mut total_mana_value_max = None;
    let mut entry_trigger = None;
    match variant_idx {
        0 => {}
        1 => {
            let f_obj = as_object(&map["entry_followup"], "entry_followup")?;
            let f_kind = require_one_of_key_sets(
                f_obj,
                &[ENTRY_FOLLOWUP_SHORT_KEYS, ENTRY_FOLLOWUP_FULL_KEYS],
                "entry_followup",
            )?;
            let counters = exact_u32(&f_obj["counters"], "entry_followup.counters")?;
            entry_followup = Some(if f_kind == 0 {
                EntryFollowupSpec {
                    counters,
                    mana_value_max: None,
                    schema_version: None,
                }
            } else {
                EntryFollowupSpec {
                    counters,
                    mana_value_max: Some(exact_u32(
                        &f_obj["mana_value_max"],
                        "entry_followup.mana_value_max",
                    )?),
                    schema_version: Some(exact_u16(
                        &f_obj["schema_version"],
                        "entry_followup.schema_version",
                    )?),
                }
            });
        }
        2 => {
            total_mana_value_max = Some(exact_u32(
                &map["total_mana_value_max"],
                "total_mana_value_max",
            )?);
        }
        3 => {
            let t_obj = as_object(&map["entry_trigger"], "entry_trigger")?;
            require_exact_keys(t_obj, ENTRY_TRIGGER_KEYS, "entry_trigger")?;
            let kind = exact_str(&t_obj["kind"], "entry_trigger.kind")?;
            if kind != "granted_triggered" {
                return Err(LoweringError::native(format!(
                    "unsupported entry_trigger.kind {kind:?}"
                )));
            }
            let val = as_object(&t_obj["value"], "entry_trigger.value")?;
            require_exact_keys(val, ENTRY_TRIGGER_VAL_KEYS, "entry_trigger.value")?;
            entry_trigger = Some(EntryTriggerSpec {
                kind: kind.to_owned(),
                ability_id: exact_nonempty_str(&val["ability_id"], "entry_trigger.value.ability_id")?
                    .to_owned(),
                event: exact_nonempty_str(&val["event"], "entry_trigger.value.event")?.to_owned(),
                schema_version: exact_u16(
                    &val["schema_version"],
                    "entry_trigger.value.schema_version",
                )?,
                semantic_key: exact_nonempty_str(
                    &val["semantic_key"],
                    "entry_trigger.value.semantic_key",
                )?
                .to_owned(),
            });
        }
        _ => unreachable!(),
    }
    Ok(EntryTappedLibrarySelectionSpec {
        player,
        look_count,
        minimum,
        maximum,
        entry_tapped,
        mana_value_limit,
        total_mana_value_max,
        public_reveal: exact_bool(&map["public_reveal"], "public_reveal")?,
        selected_reveal: exact_bool(&map["selected_reveal"], "selected_reveal")?,
        remainder_destination: remainder_destination.to_owned(),
        remainder_order: remainder_order.to_owned(),
        selected_destination: selected_destination.to_owned(),
        selection_policy: selection_policy.to_owned(),
        predicate_group_count: predicate_groups.len(),
        node_schema_version,
        entry_followup,
        entry_trigger,
    })
}

// ============================================================================
// 6. fixed_library_selection: predicate_groups + look_count + selected_destination
//    (11c blocked_native / 13c total in results, 14 nodes in enriched)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum LookCountSpec {
    Fixed { value: u16 },
    ContextAmount,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PredicateGroupsSelectedDestSpec {
    pub player: String,
    pub look_count: LookCountSpec,
    pub minimum: u16,
    pub maximum: u16,
    pub predicate_group_count: usize,
    pub public_reveal: bool,
    pub selected_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_destination: String,
    pub selection_policy: String,
    pub node_schema_version: u16,
}

pub fn validate_predicate_groups_selected_dest(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<PredicateGroupsSelectedDestSpec> {
    require_min_schema(schema_version, "predicate_groups_selected_dest")?;
    require_exact_keys(
        map,
        PRED_GROUPS_SELECTED_DEST_KEYS,
        "predicate_groups_selected_dest",
    )?;
    if exact_str(&map["op"], "op")? != OP_FIXED_LIBRARY_SELECTION {
        return Err(LoweringError::native(
            "predicate_groups_selected_dest requires op == \"fixed_library_selection\"",
        ));
    }
    let player = exact_str(&map["player"], "player")?;
    if !matches!(player, "$controller" | "$target.0" | "$context.target") {
        return Err(LoweringError::native(format!(
            "unsupported predicate_groups_selected_dest player {player:?}"
        )));
    }
    let look_count = if let Some(s) = map["look_count"].as_str() {
        if s != "$context.amount" {
            return Err(LoweringError::native(format!(
                "unsupported symbolic look_count {s:?}"
            )));
        }
        LookCountSpec::ContextAmount
    } else {
        let value = exact_u16(&map["look_count"], "look_count")?;
        if value == 0 {
            return Err(LoweringError::native("look_count must be >= 1"));
        }
        LookCountSpec::Fixed { value }
    };
    let minimum = exact_u16(&map["minimum"], "minimum")?;
    let maximum = exact_u16(&map["maximum"], "maximum")?;
    if maximum == 0 || minimum > maximum {
        return Err(LoweringError::native(format!(
            "invalid selection bounds min={minimum} max={maximum}"
        )));
    }
    if let LookCountSpec::Fixed { value } = look_count {
        if maximum > value {
            return Err(LoweringError::native(format!(
                "maximum ({maximum}) exceeds fixed look_count ({value})"
            )));
        }
    }
    let selected_destination = exact_str(&map["selected_destination"], "selected_destination")?;
    if !matches!(
        selected_destination,
        "exile_face_down_hideaway"
            | "exile_face_down_cast"
            | "exile_then_resolving_cast"
            | "library_top"
            | "exile_face_down"
    ) {
        return Err(LoweringError::native(format!(
            "unsupported selected_destination {selected_destination:?}"
        )));
    }
    let remainder_destination = exact_str(&map["remainder_destination"], "remainder_destination")?;
    if !matches!(remainder_destination, "library_bottom" | "graveyard" | "exile") {
        return Err(LoweringError::native(format!(
            "unsupported remainder_destination {remainder_destination:?}"
        )));
    }
    let remainder_order = exact_str(&map["remainder_order"], "remainder_order")?;
    if !matches!(remainder_order, "random" | "chosen") {
        return Err(LoweringError::native(format!(
            "unsupported remainder_order {remainder_order:?}"
        )));
    }
    let selection_policy = exact_str(&map["selection_policy"], "selection_policy")?;
    if !matches!(
        selection_policy,
        "fixed_any" | "up_to_matching" | "up_to_any"
    ) {
        return Err(LoweringError::native(format!(
            "unsupported selection_policy {selection_policy:?}"
        )));
    }
    let predicate_groups = as_array(&map["predicate_groups"], "predicate_groups")?;
    Ok(PredicateGroupsSelectedDestSpec {
        player: player.to_owned(),
        look_count,
        minimum,
        maximum,
        predicate_group_count: predicate_groups.len(),
        public_reveal: exact_bool(&map["public_reveal"], "public_reveal")?,
        selected_reveal: exact_bool(&map["selected_reveal"], "selected_reveal")?,
        remainder_destination: remainder_destination.to_owned(),
        remainder_order: remainder_order.to_owned(),
        selected_destination: selected_destination.to_owned(),
        selection_policy: selection_policy.to_owned(),
        node_schema_version: exact_u16(&map["schema_version"], "schema_version")?,
    })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("expected object").clone()
    }

    #[test]
    fn validates_look_top_shared_type_reveal_and_rejects_old_schema() {
        let map = obj(json!({
            "op": "look_top_shared_type_reveal",
            "player": "$controller",
            "result": {
                "schema_version": 1,
                "mechanics": ["cr-120-damage"],
                "effects": [{ "op": "damage_fixed_set" }]
            }
        }));
        let spec = validate_look_top_shared_type_reveal(&map, 6).expect("valid");
        assert_eq!(spec.result_schema_version, 1);
        assert_eq!(spec.effect_ops, vec!["damage_fixed_set"]);
        assert!(validate_look_top_shared_type_reveal(&map, 5).is_err());
    }

    #[test]
    fn validates_inspect_target_library_and_rejects_unknown_keys() {
        let map = obj(json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": {
                "count": 1,
                "mode": "may_graveyard",
                "opponent_only": false,
                "schema_version": 1
            }
        }));
        let spec = validate_inspect_target_library(&map, 6).expect("valid");
        assert_eq!(spec.mode, TargetLibraryInspectionMode::MayGraveyard);
        let mut extra = map;
        extra.insert("bogus".to_owned(), json!(true));
        assert!(validate_inspect_target_library(&extra, 6).is_err());
    }

    #[test]
    fn validates_reveal_colored_hand_then_effect_variants() {
        let color_map = obj(json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "color": "B",
                "schema_version": 1,
                "result": {
                    "kind": "colored_hand_result_template",
                    "schema_version": 1,
                    "target_schema": { "count": 1 },
                    "effect": {
                        "op": "modify_stats_until_end_of_turn",
                        "power": { "kind": "selected_hand_reveal_count", "coefficient": -1, "schema_version": 1 },
                        "toughness": { "kind": "selected_hand_reveal_count", "coefficient": -1, "schema_version": 1 }
                    }
                }
            }
        }));
        let spec = validate_reveal_colored_hand_then_effect(&color_map, 6).expect("valid color");
        match spec.reveal {
            RevealHandVariant::Color { color, result, .. } => {
                assert_eq!(color, "B");
                assert_eq!(result.scaled_coefficients, vec![-1, -1]);
            }
            _ => panic!("expected color variant"),
        }

        let subtype_map = obj(json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": { "result": "treasure", "schema_version": 3, "subtype": "dragon" }
        }));
        assert!(validate_reveal_colored_hand_then_effect(&subtype_map, 6).is_ok());
    }

    #[test]
    fn validates_bounded_hand_cast_variants() {
        let mv_map = obj(json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": {
                "schema_version": 1,
                "mana_value_limit": { "schema_version": 1, "maximum": "$x" }
            }
        }));
        let spec = validate_bounded_hand_cast(&mv_map, 6).expect("valid");
        assert_eq!(
            spec.mana_value_limit,
            Some(ManaValueMaximumSpec::Symbolic {
                expr: "$x".to_owned()
            })
        );

        let owner_map = obj(json!({
            "op": "choose_objects",
            "player": "$controller",
            "bounded_hand_cast": { "schema_version": 2, "hand_owner": "$context.target" }
        }));
        let spec2 = validate_bounded_hand_cast(&owner_map, 6).expect("valid owner");
        assert_eq!(spec2.hand_owner.as_deref(), Some("$context.target"));
    }

    #[test]
    fn validates_entry_tapped_and_predicate_groups_selected_dest() {
        let tapped_map = obj(json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 6,
            "minimum": 0,
            "maximum": 6,
            "entry_tapped": false,
            "mana_value_limit": { "schema_version": 1, "maximum": 5 },
            "predicate_groups": [[{"types_any": ["creature"]}]],
            "public_reveal": true,
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "schema_version": 3,
            "selected_destination": "battlefield",
            "selected_reveal": false,
            "selection_policy": "all_matching"
        }));
        let spec = validate_entry_tapped_library_selection(&tapped_map, 6).expect("valid tapped");
        assert_eq!(spec.selected_destination, "battlefield");
        assert_eq!(spec.predicate_group_count, 1);

        let hideaway_map = obj(json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 4,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "schema_version": 35,
            "selected_destination": "exile_face_down_hideaway",
            "selected_reveal": false,
            "selection_policy": "fixed_any"
        }));
        let spec2 = validate_predicate_groups_selected_dest(&hideaway_map, 6).expect("valid hideaway");
        assert_eq!(spec2.selected_destination, "exile_face_down_hideaway");
        assert_eq!(spec2.look_count, LookCountSpec::Fixed { value: 4 });
    }
}
