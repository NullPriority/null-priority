//! Standalone Wave 9 V6 lowering module for the 6 exact copy/phase/flip corpus
//! opcodes flagged by `w9_copy_clone_phase.rs`.
//!
//! Grounded in `np_project_v6_wave6/results.jsonl` and `corpus_enriched_jsonl`
//! (77 shards, 263 total occurrences):
//! - `copy_stack_item` — **168** corpus occurrences (89 cards; wave6: **37** blocked, **25** solo incl. *Thurid, Mare of Destiny*)
//! - `copy_until_end_of_turn` — **46** corpus occurrences (25 cards; wave6: **16** blocked, **15** solo)
//! - `phase_out_permanent` — **34** corpus occurrences (30 cards; wave6: **18** blocked, **13** solo)
//! - `choose_temporary_copy_subject` — **6** corpus occurrences (3 cards; wave6: **3** blocked, **1** solo)
//! - `flip_source_permanent` — **5** corpus occurrences (5 Kamigawa flip cards; wave6: **0**)
//! - `offer_temporary_occurrence_copy` — **4** corpus occurrences (2 cards; wave6: **2** blocked, **2** solo)
//!
//! Every public function matches the `OPCODE_TABLE` `Handler` signature in
//! `super::instructions`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```
//!
//! ## `OPCODE_TABLE` registration snippet (do NOT apply until variants land)
//! ```ignore
//!     ("copy_stack_item", super::w9_exact_copy_phase_ops::lower_copy_stack_item),
//!     ("copy_until_end_of_turn", super::w9_exact_copy_phase_ops::lower_copy_until_end_of_turn),
//!     ("phase_out_permanent", super::w9_exact_copy_phase_ops::lower_phase_out_permanent),
//!     ("choose_temporary_copy_subject", super::w9_exact_copy_phase_ops::lower_choose_temporary_copy_subject),
//!     ("flip_source_permanent", super::w9_exact_copy_phase_ops::lower_flip_source_permanent),
//!     ("offer_temporary_occurrence_copy", super::w9_exact_copy_phase_ops::lower_offer_temporary_occurrence_copy),
//! ```
//!
//! ## Why all 6 opcodes fail closed today
//! None of the 6 opcodes is semantically equivalent to an existing
//! `Operation::*` variant in `_np_rules_native::game::artifacts::instruction`
//! (`Operation::CreateTokenCopy` creates a **new token**, and
//! `Operation::Transform` is CR 712.1 DFC transform, not CR 710.1 flip):
//! - `copy_stack_item` needs `Operation::CopyStackItem { .. }` (stack-item copy,
//!   retarget/retain-targets-only, count, permanent-spell copy exception).
//! - `copy_until_end_of_turn` needs `Operation::CopyUntilEndOfTurn { .. }`
//!   (temporary/persistent copiable-values layer effect + copy exception;
//!   extends `TokenCopyException` with `add_ability_fragments` and
//!   `add_supertypes`).
//! - `phase_out_permanent` needs `Operation::PhaseOutPermanent { .. }`
//!   (CR 702.26 phasing state; NOT exile/blink).
//! - `choose_temporary_copy_subject` needs
//!   `Operation::ChooseTemporaryCopySubject { .. }` (resolution-time choice of
//!   copiable model + receiver set).
//! - `flip_source_permanent` needs `Operation::FlipSourcePermanent` (CR 710.1
//!   single-faced flip; NOT `Operation::Transform` which is CR 712.1 DFC).
//! - `offer_temporary_occurrence_copy` needs
//!   `Operation::OfferTemporaryOccurrenceCopy { .. }` (optional triggered copy
//!   of an event occurrence onto the source permanent; reuses `CopyException`
//!   with v9 `add_supertypes` / `name` overlay).
//!
//! Each handler strictly validates the closed corpus schema first (rejecting
//! unknown fields, bad versions, invalid enums, and missing target slots) and
//! then fails closed with an exact minimal artifact spec naming the missing
//! `Operation::*` variant and fields.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, StackCopySource, StackCopyTargetMode,
};

use super::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

use super::context::require_exact_fields_labeled as require_exact_keys;

fn require_allowed_keys(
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

fn require_target_slot(
    targets: &[TargetRequirement],
    index: usize,
    label: &str,
) -> LoweringResult<()> {
    if index >= targets.len() {
        return Err(err(format!(
            "{label} references `$target.{index}` but only {} target(s) declared",
            targets.len()
        )));
    }
    Ok(())
}

fn validate_copy_exception_object(val: &Value, label: &str) -> LoweringResult<()> {
    let obj = val
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let sv = u64_field(obj, "schema_version")
        .ok_or_else(|| err(format!("{label} missing integer `schema_version`")))?;
    match sv {
        1 => require_exact_keys(
            obj,
            &[
                "schema_version",
                "add_ability_fragments",
                "add_card_types",
                "add_keywords",
                "add_subtypes",
                "colors",
                "creature_subtypes",
                "power",
                "remove_legendary",
                "toughness",
            ],
            label,
        )?,
        9 => require_exact_keys(
            obj,
            &[
                "schema_version",
                "add_ability_fragments",
                "add_card_types",
                "add_keywords",
                "add_subtypes",
                "add_supertypes",
                "colors",
                "creature_subtypes",
                "name",
                "power",
                "remove_legendary",
                "toughness",
            ],
            label,
        )?,
        other => {
            return Err(err(format!(
                "{label} has unsupported `schema_version`: {other}"
            )));
        }
    }
    if bool_field(obj, "remove_legendary").is_none() {
        return Err(err(format!("{label} `remove_legendary` must be a boolean")));
    }
    for arr_key in [
        "add_ability_fragments",
        "add_card_types",
        "add_keywords",
        "add_subtypes",
    ] {
        if !obj.get(arr_key).is_some_and(Value::is_array) {
            return Err(err(format!("{label} `{arr_key}` must be an array")));
        }
    }
    if sv == 9 {
        if !obj.get("add_supertypes").is_some_and(Value::is_array) {
            return Err(err(format!("{label} `add_supertypes` must be an array")));
        }
        if let Some(name) = obj.get("name") {
            if !(name.is_null() || name.as_str().is_some_and(|s| !s.is_empty())) {
                return Err(err(format!(
                    "{label} `name` must be null or a non-empty string"
                )));
            }
        }
    }
    Ok(())
}

// ============================================================================
// 1. copy_stack_item (168 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `copy_stack_item` (168 corpus rows).
///
/// Validated closed shapes:
/// - Target stack copy: `stack: "$target.0"` (85 plain, 4 `retain_targets_only`,
///   2 `fixed_copy_count: 3`, 2 `announced_ability_copies: 1`, 2
///   `copy_single_target_all_others` v1, 2 `permanent_spell_copy` kind=`nonlegendary`).
/// - Context stack copy: `stack: "$context.stack"` with `copy_source` in
///   `{"$context.event_spell_copy_source", "$context.activation_copy_source",
///   "$context.declared_attack_copy_source"}` (40 plain, 17 `retain_targets_only`,
///   4 `permanent_spell_copy` v2/v3, 4 `cast_creature_set_copy` v1, 2
///   `fixed_source_cast_copy_version: 1`, 1 `permanent_spell_copy` kind=`artifact`).
/// - Activation copy: `stack: "$context.stack"`, `activation_copy_source: "$context.activation_copy_source"` (2).
/// - Resolving source copy: `stack: "$stack"`, `resolving_source_copy: true` (1).
pub fn lower_copy_stack_item(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_stack_item")?;
    let label = "copy_stack_item";

    let stack = str_field(map, "stack")
        .ok_or_else(|| err("copy_stack_item missing required string field `stack`"))?;

    let spec = match stack {
        "$target.0" => {
            require_target_slot(targets, 0, label)?;
            let retain = bool_field(map, "retain_targets_only").unwrap_or(false);
            if map.contains_key("retain_targets_only")
                && bool_field(map, "retain_targets_only") != Some(true)
            {
                return Err(err(
                    "copy_stack_item `retain_targets_only` must be boolean `true` when present",
                ));
            }

            if map.len() == 2 {
                require_exact_keys(map, &["op", "stack"], label)?;
                if targets.len() == 1 && targets[0].is_stack() {
                    return Ok(Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::Retarget,
                    });
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else if map.contains_key("fixed_copy_count") {
                require_exact_keys(
                    map,
                    &["op", "stack", "retain_targets_only", "fixed_copy_count"],
                    label,
                )?;
                let count = u64_field(map, "fixed_copy_count")
                    .filter(|&c| c > 0 && c <= u8::MAX as u64)
                    .ok_or_else(|| err("copy_stack_item `fixed_copy_count` must be 1..=255"))?;
                if !retain {
                    return Err(err(
                        "copy_stack_item `fixed_copy_count` requires `retain_targets_only: true`",
                    ));
                }
                if targets.len() == 1 && targets[0].is_stack() {
                    let copy_op = Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    };
                    let op = if count == 1 {
                        copy_op
                    } else {
                        Operation::Sequence {
                            body: vec![copy_op; count as usize],
                        }
                    };
                    op.validate().map_err(|e| err(e.to_string()))?;
                    return Ok(op);
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else if map.contains_key("announced_ability_copies") {
                require_exact_keys(map, &["op", "stack", "announced_ability_copies"], label)?;
                let ver = u64_field(map, "announced_ability_copies").ok_or_else(|| {
                    err("copy_stack_item `announced_ability_copies` must be integer")
                })?;
                if ver != 1 {
                    return Err(err(format!(
                        "copy_stack_item unsupported `announced_ability_copies`: {ver}"
                    )));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::AnnouncedX, target_mode: Retarget, permanent_exception: None }"
            } else if map.contains_key("copy_single_target_all_others") {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "stack",
                        "copy_single_target_all_others",
                        "copy_single_target_all_others_version",
                    ],
                    label,
                )?;
                if u64_field(map, "copy_single_target_all_others_version") != Some(1) {
                    return Err(err(
                        "copy_stack_item `copy_single_target_all_others_version` must be 1",
                    ));
                }
                let inner = map
                    .get("copy_single_target_all_others")
                    .and_then(Value::as_object)
                    .ok_or_else(|| {
                        err("copy_stack_item `copy_single_target_all_others` must be an object")
                    })?;
                require_exact_keys(
                    inner,
                    &["controller"],
                    "copy_stack_item.copy_single_target_all_others",
                )?;
                if str_field(inner, "controller") != Some("$controller") {
                    return Err(err(
                        "copy_stack_item `copy_single_target_all_others.controller` must be `$controller`",
                    ));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::AllOtherValidSingleTargets, target_mode: SingleTargetEach, permanent_exception: None }"
            } else if map.contains_key("permanent_spell_copy") {
                require_exact_keys(
                    map,
                    &["op", "stack", "retain_targets_only", "permanent_spell_copy"],
                    label,
                )?;
                let psc = map
                    .get("permanent_spell_copy")
                    .and_then(Value::as_object)
                    .ok_or_else(|| {
                        err("copy_stack_item `permanent_spell_copy` must be an object")
                    })?;
                require_exact_keys(
                    psc,
                    &["kind", "schema_version"],
                    "copy_stack_item.permanent_spell_copy",
                )?;
                if str_field(psc, "kind") != Some("nonlegendary")
                    || u64_field(psc, "schema_version") != Some(1)
                {
                    return Err(err(
                        "copy_stack_item target `permanent_spell_copy` must be { kind: \"nonlegendary\", schema_version: 1 }",
                    ));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::One, target_mode: RetainTargetsOnly, permanent_exception: Some(PermanentSpellCopy::Nonlegendary) }"
            } else if retain {
                require_exact_keys(map, &["op", "stack", "retain_targets_only"], label)?;
                if targets.len() == 1 && targets[0].is_stack() {
                    return Ok(Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    });
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else {
                return Err(err(
                    "copy_stack_item `$target.0` shape contains unsupported field combination",
                ));
            }
        }
        "$context.stack" => {
            if map.contains_key("activation_copy_source") {
                require_exact_keys(map, &["op", "stack", "activation_copy_source"], label)?;
                if str_field(map, "activation_copy_source")
                    != Some("$context.activation_copy_source")
                {
                    return Err(err(
                        "copy_stack_item `activation_copy_source` must be `$context.activation_copy_source`",
                    ));
                }
                return Ok(Operation::CopyStackItem {
                    source: StackCopySource::ActivationCopySource,
                    target_mode: StackCopyTargetMode::Retarget,
                });
            } else {
                let copy_source = str_field(map, "copy_source")
                    .ok_or_else(|| err("copy_stack_item `$context.stack` missing `copy_source`"))?;
                if !matches!(
                    copy_source,
                    "$context.event_spell_copy_source"
                        | "$context.activation_copy_source"
                        | "$context.declared_attack_copy_source"
                ) {
                    return Err(err(format!(
                        "copy_stack_item unsupported `copy_source`: `{copy_source}`"
                    )));
                }
                if map.contains_key("retain_targets_only")
                    && bool_field(map, "retain_targets_only") != Some(true)
                {
                    return Err(err(
                        "copy_stack_item `retain_targets_only` must be boolean `true` when present",
                    ));
                }

                if map.contains_key("cast_creature_set_copy") {
                    require_exact_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "player",
                            "cast_creature_set_copy",
                        ],
                        label,
                    )?;
                    let player = str_field(map, "player").unwrap_or("");
                    if !matches!(player, "$context.controller" | "$controller") {
                        return Err(err(format!(
                            "copy_stack_item unsupported `player` for cast_creature_set_copy: `{player}`"
                        )));
                    }
                    let cfg = map
                        .get("cast_creature_set_copy")
                        .and_then(Value::as_object)
                        .ok_or_else(|| {
                            err("copy_stack_item `cast_creature_set_copy` must be an object")
                        })?;
                    require_exact_keys(
                        cfg,
                        &["controller_scope", "schema_version"],
                        "copy_stack_item.cast_creature_set_copy",
                    )?;
                    let cscope = str_field(cfg, "controller_scope").unwrap_or("");
                    if u64_field(cfg, "schema_version") != Some(1)
                        || !matches!(cscope, "observed_caster" | "ability_controller")
                    {
                        return Err(err(
                            "copy_stack_item `cast_creature_set_copy` must have schema_version=1 and controller_scope in {observed_caster, ability_controller}",
                        ));
                    }
                    "Operation::CopyStackItem { source: StackRef::Context(copy_source), count: CopyCount::EachOtherControlledCreature, target_mode: Retarget, permanent_exception: None }"
                } else if map.contains_key("fixed_source_cast_copy_version") {
                    require_exact_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "fixed_source_cast_copy_version",
                        ],
                        label,
                    )?;
                    if u64_field(map, "fixed_source_cast_copy_version") != Some(1) {
                        return Err(err(
                            "copy_stack_item `fixed_source_cast_copy_version` must be 1",
                        ));
                    }
                    "Operation::CopyStackItem { source: StackRef::Context(EventSpellCopySource), count: CopyCount::One, target_mode: RetargetToSource, permanent_exception: None }"
                } else if map.contains_key("permanent_spell_copy") {
                    require_allowed_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "retain_targets_only",
                            "permanent_spell_copy",
                        ],
                        label,
                    )?;
                    let psc = map
                        .get("permanent_spell_copy")
                        .and_then(Value::as_object)
                        .ok_or_else(|| {
                            err("copy_stack_item `permanent_spell_copy` must be an object")
                        })?;
                    let kind = str_field(psc, "kind").ok_or_else(|| {
                        err("copy_stack_item.permanent_spell_copy missing `kind`")
                    })?;
                    let sv = u64_field(psc, "schema_version").ok_or_else(|| {
                        err("copy_stack_item.permanent_spell_copy missing `schema_version`")
                    })?;
                    match (kind, sv) {
                        ("artifact", 1) => {
                            require_exact_keys(
                                map,
                                &[
                                    "op",
                                    "stack",
                                    "copy_source",
                                    "retain_targets_only",
                                    "permanent_spell_copy",
                                ],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                        }
                        ("second_cast_nonlegendary", 3) => {
                            require_exact_keys(
                                map,
                                &["op", "stack", "copy_source", "permanent_spell_copy"],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                        }
                        ("exile_cast_grant", 2) => {
                            require_exact_keys(
                                map,
                                &["op", "stack", "copy_source", "permanent_spell_copy"],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version", "grant"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                            let grant = psc
                                .get("grant")
                                .and_then(Value::as_object)
                                .ok_or_else(|| {
                                    err("copy_stack_item.permanent_spell_copy `grant` must be an object")
                                })?;
                            require_exact_keys(
                                grant,
                                &[
                                    "ability_id",
                                    "event",
                                    "label",
                                    "schema_version",
                                    "semantic_key",
                                ],
                                "copy_stack_item.permanent_spell_copy.grant",
                            )?;
                            if u64_field(grant, "schema_version") != Some(1) {
                                return Err(err(
                                    "copy_stack_item.permanent_spell_copy.grant requires `schema_version: 1`",
                                ));
                            }
                            for sk in ["ability_id", "event", "label", "semantic_key"] {
                                if str_field(grant, sk).unwrap_or("").is_empty() {
                                    return Err(err(format!(
                                        "copy_stack_item.permanent_spell_copy.grant `{sk}` must be non-empty string"
                                    )));
                                }
                            }
                        }
                        _ => {
                            return Err(err(format!(
                                "copy_stack_item unsupported `permanent_spell_copy` ({kind}, v{sv})"
                            )));
                        }
                    }
                    let target_mode = if bool_field(map, "retain_targets_only") == Some(true) {
                        "RetainTargetsOnly"
                    } else {
                        "Retarget"
                    };
                    return Err(err(format!(
                        "copy_stack_item missing artifact variant: Operation::CopyStackItem {{ source: StackRef::Context({copy_source}), count: CopyCount::One, target_mode: {target_mode}, permanent_exception: Some({kind}/v{sv}) }}"
                    )));
                } else if map.contains_key("retain_targets_only") {
                    require_exact_keys(
                        map,
                        &["op", "stack", "copy_source", "retain_targets_only"],
                        label,
                    )?;
                    let source = match copy_source {
                        "$context.event_spell_copy_source" => {
                            if !targets.is_empty() {
                                return Err(err(
                                    "copy_stack_item `$context.event_spell_copy_source` lowering requires no declared targets",
                                ));
                            }
                            StackCopySource::EventSpellCopySource
                        }
                        "$context.activation_copy_source" => StackCopySource::ActivationCopySource,
                        "$context.declared_attack_copy_source" => {
                            StackCopySource::DeclaredAttackCopySource
                        }
                        _ => unreachable!("copy_source validated above"),
                    };
                    return Ok(Operation::CopyStackItem {
                        source,
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    });
                } else {
                    require_exact_keys(map, &["op", "stack", "copy_source"], label)?;
                    let source = match copy_source {
                        "$context.event_spell_copy_source" => {
                            if !targets.is_empty() {
                                return Err(err(
                                    "copy_stack_item `$context.event_spell_copy_source` lowering requires no declared targets",
                                ));
                            }
                            StackCopySource::EventSpellCopySource
                        }
                        "$context.activation_copy_source" => StackCopySource::ActivationCopySource,
                        "$context.declared_attack_copy_source" => {
                            StackCopySource::DeclaredAttackCopySource
                        }
                        _ => unreachable!("copy_source validated above"),
                    };
                    return Ok(Operation::CopyStackItem {
                        source,
                        target_mode: StackCopyTargetMode::Retarget,
                    });
                }
            }
        }
        "$stack" => {
            require_exact_keys(map, &["op", "stack", "resolving_source_copy"], label)?;
            if bool_field(map, "resolving_source_copy") != Some(true) {
                return Err(err(
                    "copy_stack_item `resolving_source_copy` must be boolean `true`",
                ));
            }
            "Operation::CopyStackItem { source: StackRef::ResolvingSource, count: CopyCount::One, target_mode: Retarget, permanent_exception: None }"
        }
        other => {
            return Err(err(format!(
                "copy_stack_item unsupported `stack` binding: `{other}`"
            )));
        }
    };

    Err(err(format!(
        "copy_stack_item missing artifact variant: {spec}"
    )))
}

// ============================================================================
// 2. copy_until_end_of_turn (46 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `copy_until_end_of_turn` (46 corpus rows).
///
/// Validates all 14 closed keyset families mined from `corpus_enriched_jsonl`
/// and fails closed with the exact minimal `Operation::CopyUntilEndOfTurn` spec.
pub fn lower_copy_until_end_of_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_until_end_of_turn")?;
    let label = "copy_until_end_of_turn";

    let spec = if map.contains_key("temporary_creature_copy_set_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "scope",
                "target",
                "temporary_creature_copy_set_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "target") != Some("$target.0") {
            return Err(err("copy_until_end_of_turn `target` must be `$target.0`"));
        }
        let ver = u64_field(map, "temporary_creature_copy_set_version").unwrap_or(0);
        let scope = str_field(map, "scope").unwrap_or("");
        if !matches!(
            (ver, scope),
            (
                1,
                "other_controlled_creatures_nonlegendary" | "all_other_creatures"
            ) | (2, "all_other_creatures_nonlegendary")
                | (3, "other_controlled_artifacts")
        ) {
            return Err(err(format!(
                "copy_until_end_of_turn invalid set copy (scope={scope:?}, version={ver})"
            )));
        }
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: ReceiverSet::{scope}, model: ObjectRef::Target(0), duration: EndOfTurn, exception: None }}"
        )
    } else if map.contains_key("temporary_self_copy_version") {
        let ver = u64_field(map, "temporary_self_copy_version").unwrap_or(0);
        match ver {
            1 | 3 => {
                require_exact_keys(
                    map,
                    &["op", "source", "target", "temporary_self_copy_version"],
                    label,
                )?;
            }
            2 | 4 | 5 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "copy_exception",
                        "temporary_self_copy_version",
                    ],
                    label,
                )?;
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `temporary_self_copy_version`: {ver}"
                )));
            }
        }
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn self-copy requires source=`$source.zone_object` and target=`$target.0`",
            ));
        }
        let exc_spec = if let Some(exc) = map.get("copy_exception") {
            validate_copy_exception_object(exc, "copy_until_end_of_turn.copy_exception")?;
            "Some(CopyException)"
        } else {
            "None"
        };
        let model = if ver == 3 {
            "GraveyardTarget(0)"
        } else {
            "Target(0)"
        };
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: {model}, duration: EndOfTurn, exception: {exc_spec} }}"
        )
    } else if map.contains_key("controlled_artifact_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "model",
                "recipient",
                "controlled_artifact_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        require_target_slot(targets, 1, label)?;
        if str_field(map, "recipient") != Some("$target.0")
            || str_field(map, "model") != Some("$target.1")
        {
            return Err(err(
                "copy_until_end_of_turn controlled_artifact_copy requires recipient=`$target.0`, model=`$target.1`",
            ));
        }
        let ver = u64_field(map, "controlled_artifact_copy_version").unwrap_or(0);
        if !matches!(ver, 1 | 2) {
            return Err(err(format!(
                "copy_until_end_of_turn unsupported `controlled_artifact_copy_version`: {ver}"
            )));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Target(0), model: Target(1), duration: EndOfTurn, exception: None }".to_string()
    } else if map.contains_key("persistent_public_copy_version") {
        require_exact_keys(
            map,
            &["op", "model", "recipient", "persistent_public_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        require_target_slot(targets, 1, label)?;
        if str_field(map, "recipient") != Some("$target.0")
            || str_field(map, "model") != Some("$target.1")
            || u64_field(map, "persistent_public_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid persistent_public_copy_version shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Target(0), model: Target(1), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("announced_artifact_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "announced_artifact_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "announced_artifact_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid announced_artifact_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("graveyard_exile_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "graveyard_exile_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "graveyard_exile_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid graveyard_exile_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: ExiledTarget(0), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("linked_exile_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "ability_pair",
                "linked_exile_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "linked_exile_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid linked_exile_copy shape",
            ));
        }
        let pair = str_field(map, "ability_pair")
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("copy_until_end_of_turn `ability_pair` must be non-empty string"))?;
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: LinkedExile({pair:?}), duration: Permanent, exception: None }}"
        )
    } else if map.contains_key("land_self_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "land_self_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "land_self_copy_version") != Some(1)
        {
            return Err(err("copy_until_end_of_turn invalid land_self_copy shape"));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainSelfCopyAbility) }".to_string()
    } else if map.contains_key("linked_entry_vehicle_copy") {
        require_exact_keys(map, &["op", "source", "linked_entry_vehicle_copy"], label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || u64_field(map, "linked_entry_vehicle_copy") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid linked_entry_vehicle_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: LinkedEntryExile, duration: EndOfTurn, exception: Some(VehicleArtifact) }".to_string()
    } else if map.contains_key("announced_graveyard_copy_version") {
        let ver = u64_field(map, "announced_graveyard_copy_version").unwrap_or(0);
        let exc_spec = match ver {
            1 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "retained_name",
                        "announced_graveyard_copy_version",
                    ],
                    label,
                )?;
                if str_field(map, "retained_name").unwrap_or("").is_empty() {
                    return Err(err(
                        "copy_until_end_of_turn `retained_name` must be a non-empty string",
                    ));
                }
                "Some(RetainedName)"
            }
            2 => {
                require_exact_keys(
                    map,
                    &["op", "source", "target", "announced_graveyard_copy_version"],
                    label,
                )?;
                "None"
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `announced_graveyard_copy_version`: {ver}"
                )));
            }
        };
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn invalid announced_graveyard_copy binding",
            ));
        }
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: GraveyardTarget(0), duration: Permanent, exception: {exc_spec} }}"
        )
    } else if map.contains_key("first_main_named_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "name",
                "first_main_named_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "first_main_named_copy_version") != Some(1)
            || str_field(map, "name").unwrap_or("").is_empty()
        {
            return Err(err(
                "copy_until_end_of_turn invalid first_main_named_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainName) }".to_string()
    } else if map.contains_key("persistent_self_copy_trigger_version") {
        let ver = u64_field(map, "persistent_self_copy_trigger_version").unwrap_or(0);
        let exc_spec = match ver {
            1 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "persistent_self_copy_trigger_version",
                    ],
                    label,
                )?;
                "RetainTrigger"
            }
            2 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "name",
                        "persistent_self_copy_trigger_version",
                    ],
                    label,
                )?;
                if str_field(map, "name").unwrap_or("").is_empty() {
                    return Err(err(
                        "copy_until_end_of_turn persistent_self_copy_trigger v2 `name` must be non-empty",
                    ));
                }
                "RetainTriggerAndName"
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `persistent_self_copy_trigger_version`: {ver}"
                )));
            }
        };
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn invalid persistent_self_copy_trigger binding",
            ));
        }
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: Target(0), duration: Permanent, exception: Some({exc_spec}) }}"
        )
    } else if map.contains_key("retained_color_upkeep_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "retained_color_upkeep_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "retained_color_upkeep_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid retained_color_upkeep_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainColorAndUpkeepTrigger) }".to_string()
    } else if map.contains_key("temp_self_copy_exception_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "copy_exception",
                "temp_self_copy_exception_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "temp_self_copy_exception_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid temp_self_copy_exception shape",
            ));
        }
        validate_copy_exception_object(
            map.get("copy_exception").unwrap(),
            "copy_until_end_of_turn.copy_exception",
        )?;
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: EndOfTurn, exception: Some(CopyException) }".to_string()
    } else {
        return Err(err(
            "copy_until_end_of_turn missing recognized closed copy family version key",
        ));
    };

    Err(err(format!(
        "copy_until_end_of_turn missing artifact variant: {spec}"
    )))
}

// ============================================================================
// 3. phase_out_permanent (34 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `phase_out_permanent` (34 corpus rows).
///
/// Covers all 13 mined `subject` values (`source`, `target`, `target_set`,
/// `equipped_creature`, `controlled_permanent_set`, `controlled_land_set`,
/// `spell_target_occurrence`, `untap_and_count_held_creatures`,
/// `target_under_source_control_duration`,
/// `target_until_battlefield_departure`,
/// `target_until_battlefield_departure_untapped`,
/// `target_player_nonland_set`, `target_player_creature_set`).
pub fn lower_phase_out_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "phase_out_permanent")?;
    let label = "phase_out_permanent";

    let subject = str_field(map, "subject")
        .ok_or_else(|| err("phase_out_permanent missing required string field `subject`"))?;
    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err("phase_out_permanent missing required integer `schema_version`"))?;

    let spec = match (subject, sv) {
        ("source", 1) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            if !targets.is_empty() {
                return Err(err(
                    "phase_out_permanent `source` does not accept announced targets",
                ));
            }
            let op = Operation::PhaseOutSource;
            op.validate().map_err(|e| err(e.to_string()))?;
            return Ok(op);
        }
        ("controlled_permanent_set", 5) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::ControlledPermanents, duration: UntilControllerNextUntap }"
        }
        ("controlled_land_set", 4) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::ControlledLands, duration: UntilControllerNextUntap }"
        }
        ("spell_target_occurrence", 9) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::EventSpellTargetOccurrence, duration: UntilControllerNextUntap }"
        }
        ("untap_and_count_held_creatures", 11) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::AllCreaturesUntappedCounted, duration: HeldTimeCounters }"
        }
        ("target", 1) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            if targets.len() == 1 && targets[0].is_battlefield_object() {
                return Ok(Operation::PhaseOutPermanent { target: 0 });
            }
            return Err(err(
                "phase_out_permanent `target` lowering requires exactly one battlefield permanent target",
            ));
        }
        ("target_under_source_control_duration", 6) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::Target(0), duration: WhileSourceUnderControl }"
        }
        ("target_until_battlefield_departure", 10) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::Target(0), duration: UntilSourceLeavesBattlefield }"
        }
        ("target_until_battlefield_departure_untapped", 15) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::Target(0), duration: UntilSourceLeavesBattlefieldUntapped }"
        }
        ("equipped_creature", 14) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            let card = map.get("card").and_then(Value::as_object).ok_or_else(|| {
                err("phase_out_permanent equipped_creature `card` must be an object")
            })?;
            require_exact_keys(
                card,
                &["kind", "relation", "required_card_type", "schema_version"],
                "phase_out_permanent.card",
            )?;
            if str_field(card, "kind") != Some("source_attachment")
                || str_field(card, "relation") != Some("equipped_object")
                || str_field(card, "required_card_type") != Some("creature")
                || u64_field(card, "schema_version") != Some(2)
            {
                return Err(err(
                    "phase_out_permanent equipped_creature `card` does not match closed schema v2",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::EquippedCreature, duration: UntilControllerNextUntap }"
        }
        ("target_set", 2 | 3) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "maximum_targets",
                    "announced_target_count",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || bool_field(map, "announced_target_count") != Some(true)
            {
                return Err(err(
                    "phase_out_permanent target_set v2/v3 requires cards=`$targets` and announced_target_count=true",
                ));
            }
            let max_t = map
                .get("maximum_targets")
                .and_then(Value::as_object)
                .ok_or_else(|| {
                    err("phase_out_permanent target_set v2/v3 `maximum_targets` must be object")
                })?;
            if sv == 2 {
                require_exact_keys(
                    max_t,
                    &["coefficient", "kind", "schema_version"],
                    "phase_out_permanent.maximum_targets",
                )?;
                if str_field(max_t, "kind") != Some("cast_x_effect_amount")
                    || u64_field(max_t, "coefficient") != Some(1)
                    || u64_field(max_t, "schema_version") != Some(1)
                {
                    return Err(err(
                        "phase_out_permanent target_set v2 `maximum_targets` must be { kind: \"cast_x_effect_amount\", coefficient: 1, schema_version: 1 }",
                    ));
                }
            } else {
                require_exact_keys(
                    max_t,
                    &["kind", "schema_version"],
                    "phase_out_permanent.maximum_targets",
                )?;
                if str_field(max_t, "kind") != Some("selected_target_count")
                    || u64_field(max_t, "schema_version") != Some(1)
                {
                    return Err(err(
                        "phase_out_permanent target_set v3 `maximum_targets` must be { kind: \"selected_target_count\", schema_version: 1 }",
                    ));
                }
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: false }, duration: UntilControllerNextUntap }"
        }
        ("target_set", 8) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "maximum_targets",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || u64_field(map, "maximum_targets") != Some(1)
            {
                return Err(err(
                    "phase_out_permanent target_set v8 requires cards=`$targets` and maximum_targets=1",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: false }, duration: UntilControllerNextUntap }"
        }
        ("target_set", 16) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "include_source",
                    "maximum_targets",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || bool_field(map, "include_source") != Some(true)
                || u64_field(map, "maximum_targets") != Some(1)
            {
                return Err(err(
                    "phase_out_permanent target_set v16 requires cards=`$targets`, include_source=true, maximum_targets=1",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: true }, duration: UntilControllerNextUntap }"
        }
        ("target_player_nonland_set", 12) => {
            require_exact_keys(
                map,
                &["op", "player", "source", "schema_version", "subject"],
                label,
            )?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "player") != Some("$target.0")
                || str_field(map, "source") != Some("$stack")
            {
                return Err(err(
                    "phase_out_permanent target_player_nonland_set requires player=`$target.0`, source=`$stack`",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetPlayerNonlands(0), duration: UntilControllerNextUntap }"
        }
        ("target_player_creature_set", 13) => {
            require_exact_keys(map, &["op", "player", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "player") != Some("$target.0") {
                return Err(err(
                    "phase_out_permanent target_player_creature_set requires player=`$target.0`",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetPlayerCreatures(0), duration: UntilControllerNextUntap }"
        }
        (other_subject, other_sv) => {
            return Err(err(format!(
                "phase_out_permanent unsupported (subject=`{other_subject}`, schema_version={other_sv})"
            )));
        }
    };

    Err(err(format!(
        "phase_out_permanent missing artifact variant: {spec}"
    )))
}

// ============================================================================
// 4. choose_temporary_copy_subject (6 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `choose_temporary_copy_subject` (6 corpus rows).
///
/// Validated shapes:
/// - `scope: "nonlegendary_for_one_target"` with `receivers: ["$target.0"]`, `schema_version: 1` (2).
/// - `scope: "creature_for_controlled_targets"` with `receivers: "$targets"`, `schema_version: 1` (2).
/// - `linked_clue_copy_version: 1` with `ability_pair: "$context.linked_clue_copy_pair"` (2).
pub fn lower_choose_temporary_copy_subject(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_temporary_copy_subject")?;
    let label = "choose_temporary_copy_subject";

    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_temporary_copy_subject requires `player: \"$controller\"`",
        ));
    }

    let spec = if map.contains_key("linked_clue_copy_version") {
        require_exact_keys(
            map,
            &["op", "player", "ability_pair", "linked_clue_copy_version"],
            label,
        )?;
        if u64_field(map, "linked_clue_copy_version") != Some(1)
            || str_field(map, "ability_pair") != Some("$context.linked_clue_copy_pair")
        {
            return Err(err(
                "choose_temporary_copy_subject invalid `linked_clue_copy_version` shape",
            ));
        }
        "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: LinkedClueCopyPair }"
    } else {
        require_exact_keys(
            map,
            &["op", "player", "receivers", "schema_version", "scope"],
            label,
        )?;
        if u64_field(map, "schema_version") != Some(1) {
            return Err(err(
                "choose_temporary_copy_subject requires `schema_version: 1`",
            ));
        }
        let scope = str_field(map, "scope")
            .ok_or_else(|| err("choose_temporary_copy_subject missing `scope`"))?;
        match scope {
            "nonlegendary_for_one_target" => {
                require_target_slot(targets, 0, label)?;
                let is_single_t0 = map
                    .get("receivers")
                    .and_then(Value::as_array)
                    .map(|a| a.len() == 1 && a[0].as_str() == Some("$target.0"))
                    .unwrap_or(false);
                if !is_single_t0 {
                    return Err(err(
                        "choose_temporary_copy_subject `nonlegendary_for_one_target` requires receivers=[\"$target.0\"]",
                    ));
                }
                "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: NonlegendaryForOneTarget(0) }"
            }
            "creature_for_controlled_targets" => {
                if str_field(map, "receivers") != Some("$targets") {
                    return Err(err(
                        "choose_temporary_copy_subject `creature_for_controlled_targets` requires receivers=\"$targets\"",
                    ));
                }
                "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: CreatureForControlledTargets }"
            }
            other => {
                return Err(err(format!(
                    "choose_temporary_copy_subject unsupported `scope`: `{other}`"
                )));
            }
        }
    };

    Err(err(format!(
        "choose_temporary_copy_subject missing artifact variant: {spec}"
    )))
}

// ============================================================================
// 5. flip_source_permanent (5 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `flip_source_permanent` (5 corpus rows).
///
/// All 5 Kamigawa flip cards emit identically:
/// `{"op": "flip_source_permanent", "card": "$source.zone_object"}`.
///
/// Must NOT lower to [`Operation::Transform`]: CR 710.1 flipping is distinct
/// from CR 712.1 double-faced transformation.
pub fn lower_flip_source_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "flip_source_permanent")?;
    require_exact_keys(map, &["op", "card"], "flip_source_permanent")?;
    if str_field(map, "card") != Some("$source.zone_object") {
        return Err(err(
            "flip_source_permanent requires `card: \"$source.zone_object\"`",
        ));
    }
    Err(err(
        "flip_source_permanent missing artifact variant: Operation::FlipSourcePermanent (CR 710.1; do NOT alias to Operation::Transform)",
    ))
}

// ============================================================================
// 6. offer_temporary_occurrence_copy (4 corpus occurrences)
// ============================================================================

/// Closed validator + fail-closed handler for `offer_temporary_occurrence_copy` (4 corpus rows).
///
/// Validated shapes:
/// - `schema_version: 1`: `op, player, receiver, schema_version, copy_spec` (2).
/// - `schema_version: 2`: `op, player, receiver, schema_version, copy_spec, copy_exception` (2).
pub fn lower_offer_temporary_occurrence_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "offer_temporary_occurrence_copy")?;
    let label = "offer_temporary_occurrence_copy";

    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err("offer_temporary_occurrence_copy missing `schema_version`"))?;
    match sv {
        1 => require_exact_keys(
            map,
            &["op", "player", "receiver", "schema_version", "copy_spec"],
            label,
        )?,
        2 => require_exact_keys(
            map,
            &[
                "op",
                "player",
                "receiver",
                "schema_version",
                "copy_spec",
                "copy_exception",
            ],
            label,
        )?,
        other => {
            return Err(err(format!(
                "offer_temporary_occurrence_copy unsupported `schema_version`: {other}"
            )));
        }
    }

    if str_field(map, "player") != Some("$controller")
        || str_field(map, "receiver") != Some("$source.zone_object")
    {
        return Err(err(
            "offer_temporary_occurrence_copy requires player=\"$controller\" and receiver=\"$source.zone_object\"",
        ));
    }

    let copy_spec = map
        .get("copy_spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_temporary_occurrence_copy `copy_spec` must be an object"))?;
    require_exact_keys(
        copy_spec,
        &[
            "cleanup",
            "exception",
            "keyword_duration",
            "origin",
            "schema_version",
            "temporary_keywords",
        ],
        "offer_temporary_occurrence_copy.copy_spec",
    )?;
    if u64_field(copy_spec, "schema_version") != Some(1)
        || str_field(copy_spec, "origin") != Some("event_object")
        || str_field(copy_spec, "cleanup") != Some("none")
        || str_field(copy_spec, "keyword_duration") != Some("zone_object")
    {
        return Err(err(
            "offer_temporary_occurrence_copy.copy_spec does not match closed v1 schema",
        ));
    }
    if !copy_spec
        .get("temporary_keywords")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.iter().all(Value::is_string))
    {
        return Err(err(
            "offer_temporary_occurrence_copy.copy_spec `temporary_keywords` must be an array of strings",
        ));
    }
    validate_copy_exception_object(
        copy_spec.get("exception").unwrap(),
        "offer_temporary_occurrence_copy.copy_spec.exception",
    )?;
    if let Some(exc) = map.get("copy_exception") {
        validate_copy_exception_object(exc, "offer_temporary_occurrence_copy.copy_exception")?;
    }

    Err(err(format!(
        "offer_temporary_occurrence_copy missing artifact variant: Operation::OfferTemporaryOccurrenceCopy {{ chooser: Controller, receiver: Source, origin: EventObject, has_exception: {} }}",
        sv == 2
    )))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(event: &str, active_zone: &str, effect: Value) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn assert_missing_variant(res: LoweringResult<Operation>, expected_substr: &str) {
        let msg = res.expect_err("expected fail-closed error").message;
        assert!(
            msg.contains("missing artifact variant") && msg.contains(expected_substr),
            "expected missing artifact variant containing `{expected_substr}`, got `{msg}`"
        );
    }

    #[test]
    fn copy_stack_item_validates_closed_shapes_and_fails_closed() {
        let plain = json!({ "op": "copy_stack_item", "stack": "$target.0" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", plain.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let spell_targets = [TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        }];
        let creature_targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        // Clean lowered shapes
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&plain), &spell_targets, &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let retain_target =
            json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": true });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&retain_target), &spell_targets, &mut derivs)
                .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        // StackAbility and StackSpellOrAbility match admission.rs `is_stack()`
        let ability_targets = [TargetRequirement::StackAbility {
            kind: _np_rules_native::game::artifacts::action_targets::StackAbilityKind::Any,
            source_predicate: None,
        }];
        let spell_or_ability_targets = [TargetRequirement::StackSpellOrAbility {
            exclude_self: false,
            predicate: None,
        }];
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&plain), &ability_targets, &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&retain_target), &ability_targets, &mut derivs)
                .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        assert_eq!(
            lower_copy_stack_item(
                &ctx,
                as_map(&plain),
                &spell_or_ability_targets,
                &mut derivs
            )
            .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            lower_copy_stack_item(
                &ctx,
                as_map(&retain_target),
                &spell_or_ability_targets,
                &mut derivs
            )
            .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        let event_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&event_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let activation_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.activation_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&activation_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::ActivationCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let attack_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.declared_attack_copy_source",
            "retain_targets_only": true
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&attack_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::DeclaredAttackCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );

        let activation_copy_key = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "activation_copy_source": "$context.activation_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&activation_copy_key), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::ActivationCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );

        // Non-StackSpell target and targeted event_spell_copy_source fail closed
        assert!(
            lower_copy_stack_item(&ctx, as_map(&plain), &creature_targets, &mut derivs).is_err()
        );
        assert!(
            lower_copy_stack_item(&ctx, as_map(&event_copy), &creature_targets, &mut derivs)
                .is_err()
        );

        // Fixed copy count with retain_targets_only lowers to Operation::Sequence of CopyStackItem.
        let myojin = json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": true, "fixed_copy_count": 3 });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&myojin), &spell_targets, &mut derivs).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    };
                    3
                ],
            }
        );
        assert!(
            lower_copy_stack_item(&ctx, as_map(&myojin), &creature_targets, &mut derivs).is_err()
        );
        assert!(lower_copy_stack_item(&ctx, as_map(&myojin), &[], &mut derivs).is_err());

        // Rare/tail shapes remain strictly failing closed
        for (sample, needle) in [
            (
                json!({ "op": "copy_stack_item", "stack": "$target.0", "announced_ability_copies": 1 }),
                "CopyCount::AnnouncedX",
            ),
            (
                json!({
                    "op": "copy_stack_item",
                    "stack": "$target.0",
                    "copy_single_target_all_others": { "controller": "$controller" },
                    "copy_single_target_all_others_version": 1
                }),
                "AllOtherValidSingleTargets",
            ),
            (
                json!({
                    "op": "copy_stack_item",
                    "stack": "$stack",
                    "resolving_source_copy": true
                }),
                "ResolvingSource",
            ),
        ] {
            assert_missing_variant(
                lower_copy_stack_item(&ctx, as_map(&sample), &spell_targets, &mut derivs),
                needle,
            );
        }

        // Reject missing target slot and unknown field
        assert!(lower_copy_stack_item(&ctx, as_map(&plain), &[], &mut derivs).is_err());
        let bad = json!({ "op": "copy_stack_item", "stack": "$target.0", "bogus": 1 });
        let msg = lower_copy_stack_item(&ctx, as_map(&bad), &spell_targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");
    }

    #[test]
    fn copy_until_end_of_turn_validates_families_and_rejects_bad_keys() {
        let sample_set = json!({
            "op": "copy_until_end_of_turn",
            "scope": "all_other_creatures",
            "target": "$target.0",
            "temporary_creature_copy_set_version": 1
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", sample_set.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [
            TargetRequirement::Creature,
            TargetRequirement::CreatureOrPlaneswalker,
        ];
        let mut derivs = Vec::new();

        for (sample, needle) in [
            (sample_set, "ReceiverSet::all_other_creatures"),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "target": "$target.0",
                    "temporary_self_copy_version": 1
                }),
                "receiver: Source",
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "model": "$target.1",
                    "recipient": "$target.0",
                    "controlled_artifact_copy_version": 1
                }),
                "model: Target(1)",
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "linked_entry_vehicle_copy": 1
                }),
                "LinkedEntryExile",
            ),
        ] {
            assert_missing_variant(
                lower_copy_until_end_of_turn(&ctx, as_map(&sample), &targets, &mut derivs),
                needle,
            );
        }

        let bad = json!({ "op": "copy_until_end_of_turn", "source": "$source.zone_object" });
        let msg = lower_copy_until_end_of_turn(&ctx, as_map(&bad), &targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"));
    }

    #[test]
    fn phase_out_permanent_validates_subjects_and_rejects_unknown_version() {
        let src = json!({ "op": "phase_out_permanent", "schema_version": 1, "subject": "source" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", src.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        // Clean single-target battlefield permanent lowers to Operation::PhaseOutPermanent
        let target_op = json!({
            "op": "phase_out_permanent",
            "card": "$target.0",
            "schema_version": 1,
            "subject": "target"
        });
        assert_eq!(
            lower_phase_out_permanent(&ctx, as_map(&target_op), &targets, &mut derivs).unwrap(),
            Operation::PhaseOutPermanent { target: 0 }
        );
        // Non-permanent or multi-target shapes fail closed
        assert!(
            lower_phase_out_permanent(
                &ctx,
                as_map(&target_op),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_phase_out_permanent(
                &ctx,
                as_map(&target_op),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Source phase-out lowers to Operation::PhaseOutSource with no targets.
        assert_eq!(
            lower_phase_out_permanent(&ctx, as_map(&src), &[], &mut derivs).unwrap(),
            Operation::PhaseOutSource
        );
        assert!(lower_phase_out_permanent(&ctx, as_map(&src), &targets, &mut derivs).is_err());

        for (sample, needle) in [
            (
                json!({
                    "op": "phase_out_permanent",
                    "card": { "kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2 },
                    "schema_version": 14,
                    "subject": "equipped_creature"
                }),
                "EquippedCreature",
            ),
            (
                json!({
                    "op": "phase_out_permanent",
                    "cards": "$targets",
                    "include_source": true,
                    "maximum_targets": 1,
                    "schema_version": 16,
                    "subject": "target_set"
                }),
                "include_source: true",
            ),
        ] {
            assert_missing_variant(
                lower_phase_out_permanent(&ctx, as_map(&sample), &targets, &mut derivs),
                needle,
            );
        }

        let bad = json!({ "op": "phase_out_permanent", "schema_version": 99, "subject": "source" });
        let msg = lower_phase_out_permanent(&ctx, as_map(&bad), &targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"));
    }

    #[test]
    fn choose_flip_and_offer_validate_closed_contracts() {
        let flip = json!({ "op": "flip_source_permanent", "card": "$source.zone_object" });
        let (rec, prog) = make_ctx_data("trigger", "battlefield", flip.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_missing_variant(
            lower_flip_source_permanent(&ctx, as_map(&flip), &[], &mut derivs),
            "Operation::FlipSourcePermanent",
        );

        let choose = json!({
            "op": "choose_temporary_copy_subject",
            "player": "$controller",
            "receivers": ["$target.0"],
            "schema_version": 1,
            "scope": "nonlegendary_for_one_target"
        });
        assert_missing_variant(
            lower_choose_temporary_copy_subject(&ctx, as_map(&choose), &targets, &mut derivs),
            "NonlegendaryForOneTarget",
        );

        let offer = json!({
            "op": "offer_temporary_occurrence_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 1,
            "copy_spec": {
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "schema_version": 1,
                    "toughness": null
                },
                "keyword_duration": "zone_object",
                "origin": "event_object",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        assert_missing_variant(
            lower_offer_temporary_occurrence_copy(&ctx, as_map(&offer), &[], &mut derivs),
            "has_exception: false",
        );
    }

    #[test]
    fn copy_stack_item_permanent_spell_copy_and_thurid_shapes() {
        let thurid = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "retain_targets_only": true
        });
        let (rec, prog) = make_ctx_data("spell.cast", "battlefield", thurid.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&thurid), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );

        let nalfeshnee = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": {
                "kind": "exile_cast_grant",
                "schema_version": 2,
                "grant": {
                    "ability_id": "trigger:front:n2:granted:token:1",
                    "event": "step.begin",
                    "label": "At the beginning of the end step, sacrifice this permanent.",
                    "schema_version": 1,
                    "semantic_key": "97a85a3e-258e-49b7-8ebe-7efee808da7a:trigger:front:n2:granted:token:1"
                }
            }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&nalfeshnee), &[], &mut derivs),
            "exile_cast_grant/v2",
        );

        let tawnos = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "retain_targets_only": true,
            "permanent_spell_copy": { "kind": "artifact", "schema_version": 1 }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&tawnos), &[], &mut derivs),
            "target_mode: RetainTargetsOnly, permanent_exception: Some(artifact/v1)",
        );

        let saruman = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": { "kind": "second_cast_nonlegendary", "schema_version": 3 }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&saruman), &[], &mut derivs),
            "target_mode: Retarget, permanent_exception: Some(second_cast_nonlegendary/v3)",
        );

        let bad_grant = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": {
                "kind": "exile_cast_grant",
                "schema_version": 2,
                "grant": { "schema_version": 1 }
            }
        });
        let msg = lower_copy_stack_item(&ctx, as_map(&bad_grant), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");
    }

    #[test]
    fn copy_until_end_of_turn_enforces_exact_version_contracts() {
        let shifting_woodland = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "temporary_self_copy_version": 3
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", shifting_woodland.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_missing_variant(
            lower_copy_until_end_of_turn(&ctx, as_map(&shifting_woodland), &targets, &mut derivs),
            "model: GraveyardTarget(0), duration: EndOfTurn, exception: None",
        );

        let lazav = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "retained_name": "Lazav, the Multifarious",
            "announced_graveyard_copy_version": 1
        });
        assert_missing_variant(
            lower_copy_until_end_of_turn(&ctx, as_map(&lazav), &targets, &mut derivs),
            "exception: Some(RetainedName)",
        );

        let sunfrill = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "name": "Sunfrill Imitator",
            "persistent_self_copy_trigger_version": 2
        });
        assert_missing_variant(
            lower_copy_until_end_of_turn(&ctx, as_map(&sunfrill), &targets, &mut derivs),
            "RetainTriggerAndName",
        );

        // Reject mismatched (version, scope) and missing copy_exception on v2
        for bad in [
            json!({
                "op": "copy_until_end_of_turn",
                "scope": "all_other_creatures",
                "target": "$target.0",
                "temporary_creature_copy_set_version": 2
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "temporary_self_copy_version": 2
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "announced_graveyard_copy_version": 1
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "persistent_self_copy_trigger_version": 1,
                "name": "Unexpected"
            }),
        ] {
            let msg = lower_copy_until_end_of_turn(&ctx, as_map(&bad), &targets, &mut derivs)
                .unwrap_err()
                .message;
            assert!(!msg.contains("missing artifact variant"), "got {msg}");
        }
    }

    #[test]
    fn phase_out_target_set_and_offer_v2_validate_nested_schemas() {
        let march = json!({
            "op": "phase_out_permanent",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "schema_version": 2,
            "subject": "target_set"
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", march.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_missing_variant(
            lower_phase_out_permanent(&ctx, as_map(&march), &[], &mut derivs),
            "include_source: false",
        );

        let bad_march = json!({
            "op": "phase_out_permanent",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 2,
                "schema_version": 1
            },
            "schema_version": 2,
            "subject": "target_set"
        });
        let msg = lower_phase_out_permanent(&ctx, as_map(&bad_march), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");

        let sarkhan = json!({
            "op": "offer_temporary_occurrence_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 2,
            "copy_exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "add_supertypes": ["legendary"],
                "colors": null,
                "creature_subtypes": null,
                "name": "Sarkhan, Soul Aflame",
                "power": null,
                "remove_legendary": false,
                "schema_version": 9,
                "toughness": null
            },
            "copy_spec": {
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "schema_version": 1,
                    "toughness": null
                },
                "keyword_duration": "zone_object",
                "origin": "event_object",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        assert_missing_variant(
            lower_offer_temporary_occurrence_copy(&ctx, as_map(&sarkhan), &[], &mut derivs),
            "has_exception: true",
        );
    }
}
