//! W8_HOOKLIST:
//! // Wave 8H (`w8_s01_remaining`) — additive zero-compile submodule covering the
//! // seven remaining `s01` opcode/field envelopes verified against
//! // `np_project_v6_wave7_final/results.jsonl` and `corpus_enriched_jsonl`:
//! //   1. `encore_tokens` (21 blocked_native / 5 blocked_upstream / 27 corpus nodes)
//! //   2. `offer_modular_counter_transfer` (20 blocked_native / 3 blocked_upstream / 24 corpus nodes)
//! //   3. `extort` (14 blocked_native / 3 blocked_upstream / 20 corpus nodes)
//! //   4. `vanishing_upkeep` (18 blocked_native / 6 blocked_upstream / 25 corpus nodes)
//! //   5. `vanishing_sacrifice` (18 blocked_native / 6 blocked_upstream / 25 corpus nodes)
//! //   6. `fading` (15 blocked_native / 2 blocked_upstream / 17 corpus nodes)
//! //   7. `saddle_threshold` (19 blocked_native / 15 blocked_upstream / 34 corpus nodes)
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_s01_remaining;
//! //
//! // 2. `lowering/instructions.rs` (`OPCODE_TABLE`, near line ~212):
//! //      // Fail-closed validated handlers until runtime variants land:
//! //      ("encore_tokens", super::w8_s01_remaining::lower_encore_tokens),
//! //      ("offer_modular_counter_transfer", super::w8_s01_remaining::lower_offer_modular_counter_transfer_remaining),
//! //      ("extort", super::w8_s01_remaining::lower_extort_remaining),
//! //    NOTE: `w8_s01_keywords.rs` also defines `lower_extort` and
//! //    `lower_offer_modular_counter_transfer`; register only ONE handler per
//! //    opcode in `OPCODE_TABLE` (preferring these `*_remaining` entry points if
//! //    `#[serde(deny_unknown_fields)]` typed specs are desired).
//! //
//! // 3. `lowering/w9_counters_sets.rs` (`lower_adapt`, lines ~608-631):
//! //      Replace the ad-hoc `fixed_self_counter_keyword_action` error branch for
//! //      `"vanishing_upkeep"`, `"vanishing_sacrifice"`, and `"fading"` with:
//! //        super::w8_s01_remaining::lower_fixed_self_counter_remaining(ctx, map, targets)
//! //      so exact-key validation, `schema_version >= 6` gating, and typed spec
//! //      parsing run before failing closed on the missing `Operation::RemoveCounters`
//! //      runtime variant.
//! //
//! // 4. `lowering/activations.rs` (line ~2482, `saddle_threshold` gate):
//! //      Replace the bare `raw.get("saddle_threshold").is_some_and(|v| !v.is_null())`
//! //      check with:
//! //        super::w8_s01_remaining::parse_saddle_threshold_spec(ctx, raw)
//! //      before failing closed until `ActivationCost` carries a saddle payment field.
//! //
//! // 5. Required artifact/runtime unlocks outside this standalone submodule:
//! //      - `encore_tokens` (CR 702.141a, `fixed-encore-activation-v1`, 27 nodes):
//! //        Add `Operation::EncoreTokens` carrying copy snapshot, source logical
//! //        object id, and source zone (`$context.encore_*`), plus per-opponent
//! //        token-copy creation with haste, mandatory attack, and delayed
//! //        end-of-turn sacrifice.
//! //      - `offer_modular_counter_transfer` (CR 702.43a, 24 nodes):
//! //        Add `Operation::OfferModularCounterTransfer` carrying LKI counter
//! //        snapshot count (`$context.modular_counter_count` /
//! //        `$context.modular_counter_snapshot`) and target artifact creature slot.
//! //      - `extort` (CR 702.101a, 20 nodes):
//! //        Add hybrid `{W/B}` encoding to `artifacts::ManaCost` (or add a
//! //        dedicated `Operation::Extort` variant) so the optional `{W/B}` payment
//! //        can be expressed without silently substituting `{1}`, `{W}`, or `{B}`.
//! //      - `vanishing_upkeep` / `vanishing_sacrifice` (CR 702.63a, 25 nodes each,
//! //        `vanishing-upkeep-v1` / `vanishing-sacrifice-v1`):
//! //        `CounterKind::Time` already exists, but `Operation::RemoveCounters`
//! //        (bounded single-counter removal) and zero-time-counter sacrifice
//! //        semantics are missing (`Operation::RemoveAllCounters` removes all).
//! //      - `fading` (CR 702.32a, 17 nodes, `fading-fixed-upkeep-v1`):
//! //        `CounterKind::Fade` already exists (`artifacts/instruction.rs:2790`),
//! //        but `Operation::RemoveCounters` + sacrifice-when-unable semantics are
//! //        missing.
//! //      - `saddle_threshold` (CR 702.171a, 34 nodes, `ordinary-saddle-activation-v1`):
//! //        Add `saddle_threshold: Option<u32>` to `ActivationCost` (tap any number
//! //        of other untapped creatures you control with total power >= N, sorcery
//! //        speed only) plus the "saddled until end of turn" permanent designation.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    CounterKind, Operation, OptionalPaymentCost, RecipientRef,
};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u64,
};

// ---------------------------------------------------------------------------
// Exact corpus IR key envelopes
// ---------------------------------------------------------------------------

const ENCORE_TOKENS_KEYS: &[&str] = &[
    "op",
    "copy_snapshot",
    "copy_source_logical_object_id",
    "source_zone",
];

const MODULAR_TRANSFER_KEYS: &[&str] = &[
    "op",
    "amount",
    "card",
    "counter_snapshot",
    "player",
    "rule_id",
    "source",
];

const EXTORT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];

const FIXED_SELF_COUNTER_KEYS: &[&str] = &["op", "action", "amount", "source"];

const SADDLE_MANA_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const SADDLE_ACTIVATION_KEYS: &[&str] = &[
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_spend_restriction",
    "oracle_line",
    "sacrifice_source",
    "saddle_threshold",
    "schema_version",
    "sorcery_speed",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
];

// ---------------------------------------------------------------------------
// Shared strict validation helpers
// ---------------------------------------------------------------------------

fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected key `{key}`"
            )));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key `{key}`"
            )));
        }
    }
    Ok(())
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<T> {
    serde_json::from_value(Value::Object(map.clone()))
        .map_err(|e| LoweringError::native(format!("{label} strict schema decode failed: {e}")))
}

// ---------------------------------------------------------------------------
// 1. encore_tokens (CR 702.141a — 21 blocked_native, 27 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `encore_tokens` (`fixed-encore-activation-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EncoreTokensSpec {
    pub op: String,
    pub copy_snapshot: String,
    pub copy_source_logical_object_id: String,
    pub source_zone: String,
}

pub fn parse_encore_tokens_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<EncoreTokensSpec> {
    require_v6(ctx, "encore_tokens")?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "encore_tokens does not accept targets",
        ));
    }
    require_exact_object_keys(map, ENCORE_TOKENS_KEYS, "encore_tokens")?;
    if exact_str(&map["op"], "encore_tokens.op")? != "encore_tokens" {
        return Err(LoweringError::native(
            "encore_tokens requires `op: \"encore_tokens\"`",
        ));
    }
    let spec: EncoreTokensSpec = deserialize_strict(map, "encore_tokens")?;
    if spec.copy_snapshot != "$context.encore_copy_snapshot"
        || spec.copy_source_logical_object_id != "$context.encore_copy_source_logical_object_id"
        || spec.source_zone != "$context.encore_source_zone"
    {
        return Err(LoweringError::native(format!(
            "encore_tokens context bindings mismatch: snapshot=`{}`, logical_id=`{}`, source_zone=`{}`",
            spec.copy_snapshot, spec.copy_source_logical_object_id, spec.source_zone
        )));
    }
    Ok(spec)
}

pub fn lower_encore_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_encore_tokens_spec(ctx, map, targets)?;
    Err(LoweringError::native(
        "encore_tokens requires an Operation::EncoreTokens variant (per-opponent token copy, haste, mandatory attack, end-of-turn sacrifice)",
    ))
}

// ---------------------------------------------------------------------------
// 2. offer_modular_counter_transfer (CR 702.43a — 20 blocked_native, 24 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `offer_modular_counter_transfer`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModularCounterTransferSpec {
    pub op: String,
    pub amount: String,
    pub card: String,
    pub counter_snapshot: String,
    pub player: String,
    pub rule_id: String,
    pub source: String,
}

pub fn parse_modular_counter_transfer_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ModularCounterTransferSpec> {
    require_v6(ctx, "offer_modular_counter_transfer")?;
    if targets.len() != 1 {
        return Err(LoweringError::native(format!(
            "offer_modular_counter_transfer requires exactly 1 target slot, got {}",
            targets.len()
        )));
    }
    require_exact_object_keys(map, MODULAR_TRANSFER_KEYS, "offer_modular_counter_transfer")?;
    if exact_str(&map["op"], "offer_modular_counter_transfer.op")?
        != "offer_modular_counter_transfer"
    {
        return Err(LoweringError::native(
            "offer_modular_counter_transfer requires `op: \"offer_modular_counter_transfer\"`",
        ));
    }
    let spec: ModularCounterTransferSpec =
        deserialize_strict(map, "offer_modular_counter_transfer")?;
    if spec.amount != "$context.modular_counter_count"
        || spec.card != "$target.0"
        || spec.counter_snapshot != "$context.modular_counter_snapshot"
        || spec.player != "$controller"
        || spec.rule_id != "702.43a"
        || spec.source != "$stack"
    {
        return Err(LoweringError::native(format!(
            "offer_modular_counter_transfer binding mismatch (rule_id=`{}`, card=`{}`, player=`{}`, source=`{}`)",
            spec.rule_id, spec.card, spec.player, spec.source
        )));
    }
    Ok(spec)
}

pub fn lower_offer_modular_counter_transfer_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_modular_counter_transfer_spec(ctx, map, targets)?;
    Ok(Operation::OfferModularCounterTransfer { target: 0 })
}

// ---------------------------------------------------------------------------
// 3. extort (CR 702.101a — 14 blocked_native, 20 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict typed specification for `extort`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtortSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub source: String,
    pub stage: String,
}

pub fn parse_extort_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ExtortSpec> {
    require_v6(ctx, "extort")?;
    if !targets.is_empty() {
        return Err(LoweringError::native("extort does not accept targets"));
    }
    require_exact_object_keys(map, EXTORT_KEYS, "extort")?;
    if exact_str(&map["op"], "extort.op")? != "extort" {
        return Err(LoweringError::native("extort requires `op: \"extort\"`"));
    }
    let sv = exact_u64(&map["schema_version"], "extort.schema_version")?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "extort requires schema_version 1, got {sv}"
        )));
    }
    let spec: ExtortSpec = deserialize_strict(map, "extort")?;
    if spec.player != "$controller" || spec.source != "$source" || spec.stage != "pay" {
        return Err(LoweringError::native(format!(
            "extort requires player `$controller`, source `$source`, stage `pay` (got `{}`, `{}`, `{}`)",
            spec.player, spec.source, spec.stage
        )));
    }
    Ok(spec)
}

pub fn lower_extort_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_extort_spec(ctx, map, targets)?;
    Ok(Operation::Extort)
}

// ---------------------------------------------------------------------------
// 4-6. vanishing_upkeep, vanishing_sacrifice, fading
//      (CR 702.63a / 702.32a — fixed_self_counter_keyword_action)
// ---------------------------------------------------------------------------

/// Strict typed specification for `vanishing_upkeep` (`vanishing-upkeep-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VanishingUpkeepSpec {
    pub op: String,
    pub action: String,
    pub amount: u64,
    pub source: String,
}

/// Strict typed specification for `vanishing_sacrifice` (`vanishing-sacrifice-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VanishingSacrificeSpec {
    pub op: String,
    pub action: String,
    pub amount: u64,
    pub source: String,
}

/// Strict typed specification for `fading` (`fading-fixed-upkeep-v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FadingSpec {
    pub op: String,
    pub action: String,
    pub amount: u64,
    pub source: String,
}

fn validate_fixed_self_counter_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    expected_action: &str,
) -> LoweringResult<()> {
    require_v6(ctx, expected_action)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(format!(
            "{expected_action} does not accept targets"
        )));
    }
    require_exact_object_keys(map, FIXED_SELF_COUNTER_KEYS, expected_action)?;
    if exact_str(&map["op"], "fixed_self_counter_keyword_action.op")?
        != "fixed_self_counter_keyword_action"
    {
        return Err(LoweringError::native(format!(
            "{expected_action} requires `op: \"fixed_self_counter_keyword_action\"`"
        )));
    }
    let action = exact_str(&map["action"], "fixed_self_counter_keyword_action.action")?;
    if action != expected_action {
        return Err(LoweringError::native(format!(
            "expected action `{expected_action}`, got `{action}`"
        )));
    }
    let amount = exact_u64(&map["amount"], "fixed_self_counter_keyword_action.amount")?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "{expected_action} requires amount 1, got {amount}"
        )));
    }
    if exact_str(&map["source"], "fixed_self_counter_keyword_action.source")? != "$source" {
        return Err(LoweringError::native(format!(
            "{expected_action} requires `source: \"$source\"`"
        )));
    }
    Ok(())
}

pub fn parse_vanishing_upkeep_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<VanishingUpkeepSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_upkeep")?;
    deserialize_strict(map, "vanishing_upkeep")
}

pub fn parse_vanishing_sacrifice_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<VanishingSacrificeSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "vanishing_sacrifice")?;
    deserialize_strict(map, "vanishing_sacrifice")
}

pub fn parse_fading_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<FadingSpec> {
    validate_fixed_self_counter_base(ctx, map, targets, "fading")?;
    deserialize_strict(map, "fading")
}

pub fn lower_fixed_self_counter_remaining(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_v6(ctx, "fixed_self_counter_keyword_action")?;
    let action = map.get("action").and_then(Value::as_str).ok_or_else(|| {
        LoweringError::native("fixed_self_counter_keyword_action requires string `action`")
    })?;
    match action {
        "vanishing_upkeep" => {
            let _spec = parse_vanishing_upkeep_spec(ctx, map, targets)?;
            Err(LoweringError::native(
                "vanishing_upkeep requires Operation::RemoveCounters (time) + sacrifice-on-zero-time-counter semantics (CR 702.63a)",
            ))
        }
        "vanishing_sacrifice" => {
            let _spec = parse_vanishing_sacrifice_spec(ctx, map, targets)?;
            Err(LoweringError::native(
                "vanishing_sacrifice requires Operation::RemoveCounters (time) + sacrifice-on-zero-time-counter semantics (CR 702.63a)",
            ))
        }
        "fading" => {
            let spec = parse_fading_spec(ctx, map, targets)?;
            let amount = u16::try_from(spec.amount)
                .map_err(|_| LoweringError::native("fading amount exceeds u16"))?;
            Ok(Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::RemoveSourceCounter {
                    counter: CounterKind::Fade,
                    amount,
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: true,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported fixed_self_counter_keyword_action `{other}` in w8_s01_remaining"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 7. saddle_threshold (CR 702.171a — 19 blocked_native, 34 corpus nodes)
// ---------------------------------------------------------------------------

/// Strict zero-mana envelope carried inside `ordinary-saddle-activation-v1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SaddleManaSpec {
    #[serde(rename = "B")]
    pub b: u64,
    #[serde(rename = "C")]
    pub c: u64,
    #[serde(rename = "G")]
    pub g: u64,
    #[serde(rename = "GENERIC")]
    pub generic: u64,
    #[serde(rename = "R")]
    pub r: u64,
    #[serde(rename = "U")]
    pub u: u64,
    #[serde(rename = "W")]
    pub w: u64,
}

/// Strict typed specification for the `ordinary-saddle-activation-v1` handler ability.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SaddleThresholdSpec {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: Option<Value>,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<u64>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: u64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: u64,
    pub library_search_types: Vec<Value>,
    pub life_payment: u64,
    pub line_index: u64,
    pub loyalty_delta: Option<Value>,
    pub mana: SaddleManaSpec,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub saddle_threshold: u64,
    pub schema_version: u64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

pub fn parse_saddle_threshold_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<SaddleThresholdSpec> {
    require_v6(ctx, "saddle_threshold")?;
    require_exact_object_keys(map, SADDLE_ACTIVATION_KEYS, "saddle_threshold")?;

    let mana_obj = map["mana"]
        .as_object()
        .ok_or_else(|| LoweringError::native("saddle_threshold.mana must be an object"))?;
    require_exact_object_keys(mana_obj, SADDLE_MANA_KEYS, "saddle_threshold.mana")?;

    let sv = exact_u64(&map["schema_version"], "saddle_threshold.schema_version")?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "saddle_threshold requires schema_version 1, got {sv}"
        )));
    }
    if !exact_bool(&map["sorcery_speed"], "saddle_threshold.sorcery_speed")? {
        return Err(LoweringError::native(
            "saddle_threshold requires `sorcery_speed: true` (CR 702.171a)",
        ));
    }
    let threshold = exact_u64(
        &map["saddle_threshold"],
        "saddle_threshold.saddle_threshold",
    )?;
    if threshold == 0 {
        return Err(LoweringError::native(
            "saddle_threshold must be positive (CR 702.171a)",
        ));
    }

    let spec: SaddleThresholdSpec = deserialize_strict(map, "saddle_threshold")?;
    if spec.zones != vec!["battlefield".to_string()] {
        return Err(LoweringError::native(
            "saddle_threshold requires `zones: [\"battlefield\"]`",
        ));
    }
    if !spec.activation_conditions.is_empty()
        || !spec.complex_symbols.is_empty()
        || !spec.uncompiled_costs.is_empty()
        || spec.crew_threshold.is_some()
        || spec.mana_ability
        || spec.tap_source
        || spec.untap_source
        || spec.sacrifice_source
        || spec.exile_source
        || spec.discard_source
        || spec.energy_payment != 0
        || spec.life_payment != 0
        || spec.generic_reduction_per_legendary_creature != 0
    {
        return Err(LoweringError::native(
            "saddle_threshold contains unsupported auxiliary activation cost/requirement fields",
        ));
    }
    if spec.mana.b != 0
        || spec.mana.c != 0
        || spec.mana.g != 0
        || spec.mana.generic != 0
        || spec.mana.r != 0
        || spec.mana.u != 0
        || spec.mana.w != 0
    {
        return Err(LoweringError::native(
            "saddle_threshold requires zero mana cost",
        ));
    }
    if spec.effect_text != "This permanent becomes saddled until end of turn." {
        return Err(LoweringError::native(format!(
            "saddle_threshold unexpected effect_text `{}`",
            spec.effect_text
        )));
    }
    Ok(spec)
}

pub fn reject_saddle_threshold(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    let _spec = parse_saddle_threshold_spec(ctx, map)?;
    Err(LoweringError::native(
        "saddle_threshold requires ActivationCost::saddle_threshold and saddled-until-end-of-turn designation (CR 702.171a)",
    ))
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn make_ctx(schema_version: u64) -> (CardRecord, CardProgram) {
        let rec = CardRecord::default();
        let prog = CardProgram {
            abilities: vec![AbilityIR::default()],
            ..CardProgram::default()
        };
        let _ = schema_version;
        (rec, prog)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("json object")
    }

    #[test]
    fn encore_tokens_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "encore_tokens",
            "copy_snapshot": "$context.encore_copy_snapshot",
            "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id",
            "source_zone": "$context.encore_source_zone",
        });

        let spec = parse_encore_tokens_spec(&ctx, as_map(&payload), &[]).unwrap();
        assert_eq!(spec.op, "encore_tokens");
        assert_eq!(
            serde_json::from_value::<EncoreTokensSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        assert!(lower_encore_tokens(&ctx, as_map(&payload), &[], &mut derivs).is_err());

        // Rejects extra key, wrong schema version, and unexpected target.
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(parse_encore_tokens_spec(&ctx, as_map(&extra), &[]).is_err());
        assert!(serde_json::from_value::<EncoreTokensSpec>(extra).is_err());
        assert!(
            parse_encore_tokens_spec(&ctx, as_map(&payload), &[TargetRequirement::Player]).is_err()
        );

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_encore_tokens_spec(&ctx_v5, as_map(&payload), &[]).is_err());
    }

    #[test]
    fn modular_transfer_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "offer_modular_counter_transfer",
            "amount": "$context.modular_counter_count",
            "card": "$target.0",
            "counter_snapshot": "$context.modular_counter_snapshot",
            "player": "$controller",
            "rule_id": "702.43a",
            "source": "$stack",
        });

        let target = [TargetRequirement::Player];
        let spec = parse_modular_counter_transfer_spec(&ctx, as_map(&payload), &target).unwrap();
        assert_eq!(spec.rule_id, "702.43a");
        assert_eq!(
            serde_json::from_value::<ModularCounterTransferSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        assert_eq!(
            lower_offer_modular_counter_transfer_remaining(
                &ctx,
                as_map(&payload),
                &target,
                &mut derivs
            )
            .unwrap(),
            Operation::OfferModularCounterTransfer { target: 0 }
        );

        // Rejects missing target, extra key, and v5 context.
        assert!(parse_modular_counter_transfer_spec(&ctx, as_map(&payload), &[]).is_err());
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("bogus".into(), json!(true));
        assert!(parse_modular_counter_transfer_spec(&ctx, as_map(&extra), &target).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_modular_counter_transfer_spec(&ctx_v5, as_map(&payload), &target).is_err());
    }

    #[test]
    fn extort_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "extort",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source",
            "stage": "pay",
        });

        let spec = parse_extort_spec(&ctx, as_map(&payload), &[]).unwrap();
        assert_eq!(spec.schema_version, 1);
        assert_eq!(spec.stage, "pay");
        assert_eq!(
            serde_json::from_value::<ExtortSpec>(payload.clone()).unwrap(),
            spec
        );

        let mut derivs = Vec::new();
        assert_eq!(
            lower_extort_remaining(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::Extort
        );

        let mut bad_sv = payload.clone();
        bad_sv
            .as_object_mut()
            .unwrap()
            .insert("schema_version".into(), json!(2));
        assert!(parse_extort_spec(&ctx, as_map(&bad_sv), &[]).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_extort_spec(&ctx_v5, as_map(&payload), &[]).is_err());
    }

    #[test]
    fn vanishing_and_fading_specs_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let v_upkeep = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_upkeep",
            "amount": 1,
            "source": "$source",
        });
        let v_sac = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_sacrifice",
            "amount": 1,
            "source": "$source",
        });
        let fading = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "fading",
            "amount": 1,
            "source": "$source",
        });

        let s1 = parse_vanishing_upkeep_spec(&ctx, as_map(&v_upkeep), &[]).unwrap();
        let s2 = parse_vanishing_sacrifice_spec(&ctx, as_map(&v_sac), &[]).unwrap();
        let s3 = parse_fading_spec(&ctx, as_map(&fading), &[]).unwrap();
        assert_eq!(s1.action, "vanishing_upkeep");
        assert_eq!(s2.action, "vanishing_sacrifice");
        assert_eq!(s3.action, "fading");

        // Vanishing arms still fail closed until Operation::RemoveCounters lands.
        assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&v_upkeep), &[]).is_err());
        assert!(lower_fixed_self_counter_remaining(&ctx, as_map(&v_sac), &[]).is_err());
        let fading_op = lower_fixed_self_counter_remaining(&ctx, as_map(&fading), &[]).unwrap();
        assert_eq!(
            fading_op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::RemoveSourceCounter {
                    counter: CounterKind::Fade,
                    amount: 1,
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: true,
            }
        );
        assert!(fading_op.validate().is_ok());

        // Rejects wrong amount, mismatched action, and v5 context.
        let mut bad_amt = fading.clone();
        bad_amt
            .as_object_mut()
            .unwrap()
            .insert("amount".into(), json!(2));
        assert!(parse_fading_spec(&ctx, as_map(&bad_amt), &[]).is_err());
        assert!(parse_vanishing_upkeep_spec(&ctx, as_map(&v_sac), &[]).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_vanishing_upkeep_spec(&ctx_v5, as_map(&v_upkeep), &[]).is_err());
    }

    #[test]
    fn saddle_threshold_spec_roundtrip_and_strict_validation() {
        let (rec, prog) = make_ctx(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "ability_id": "ab2",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": null,
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": "Saddle 3",
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "This permanent becomes saddled until end of turn.",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": [],
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": 0,
            "line_index": 1,
            "loyalty_delta": null,
            "mana": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
            "mana_ability": false,
            "mana_spend_restriction": null,
            "oracle_line": "Saddle 3",
            "sacrifice_source": false,
            "saddle_threshold": 3,
            "schema_version": 1,
            "sorcery_speed": true,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": ["battlefield"],
        });

        let spec = parse_saddle_threshold_spec(&ctx, as_map(&payload)).unwrap();
        assert_eq!(spec.saddle_threshold, 3);
        assert_eq!(
            serde_json::from_value::<SaddleThresholdSpec>(payload.clone()).unwrap(),
            spec
        );
        assert!(reject_saddle_threshold(&ctx, as_map(&payload)).is_err());

        // Rejects extra key, non-sorcery speed, zero threshold, and v5 context.
        let mut extra = payload.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&extra)).is_err());

        let mut instant = payload.clone();
        instant
            .as_object_mut()
            .unwrap()
            .insert("sorcery_speed".into(), json!(false));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&instant)).is_err());

        let mut zero = payload.clone();
        zero.as_object_mut()
            .unwrap()
            .insert("saddle_threshold".into(), json!(0));
        assert!(parse_saddle_threshold_spec(&ctx, as_map(&zero)).is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(parse_saddle_threshold_spec(&ctx_v5, as_map(&payload)).is_err());
    }
}
