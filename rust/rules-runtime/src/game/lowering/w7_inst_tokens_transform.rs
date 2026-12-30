// W7_HOOKLIST:
// - OPCODE_TABLE (already registered in instructions.rs):
//   ("copy_stack_item", super::w9_exact_copy_phase_ops::lower_copy_stack_item)
//     -> plain target/context shapes (146/168 occ) already lower to Operation::CopyStackItem
//   ("manifest_card", super::w9_combat_extra::lower_manifest)
//     -> plain mode="top", player="$controller" (17/49 occ) already lowers to Operation::ManifestTop
// - New OPCODE_TABLE candidates (all fail closed pending Operation::* schema deltas):
//   ("exile_death_then_create_linked_copy", super::w7_inst_tokens_transform::lower_exile_death_then_create_linked_copy)
// - Sub-shape validator for choose_objects + `copy_source` (call from choose_objects handler):
//   super::w7_inst_tokens_transform::lower_choose_objects_copy_source
// - Already-audited delegates in w9_exact_copy_phase_ops (do not duplicate OPCODE_TABLE entries):
//   lower_copy_until_end_of_turn (46 occ / 25 cards)
//   lower_choose_temporary_copy_subject (6 occ / 3 cards)
//   lower_offer_temporary_occurrence_copy (4 occ / 2 cards)
// - Residual manifest_card validator (call from lower_manifest reject path if richer diagnostics wanted):
//   super::w7_inst_tokens_transform::classify_manifest_card_residual
// - Meld result gate helper (mod.rs:682-685, 7 meld result cards; requires derivative catalog admission):
//   super::w7_inst_tokens_transform::is_meld_result_needing_catalog_admission

//! Wave 7M (`w7_inst_tokens_copy` + `w7_inst_transform_facedown`) strict
//! lowering helpers and closed corpus-schema validators.
//!
//! Zero-compile standalone module — does NOT edit `mod.rs` or `instructions.rs`.
//!
//! ## Packet 1: `w7_inst_tokens_copy.json` (6 items, dist=69)
//! 1. `copy_stack_item` (dist=35, solo=24, e.g. *Thurid, Mare of Destiny*):
//!    Already registered at `instructions.rs:218` via
//!    `w9_exact_copy_phase_ops::lower_copy_stack_item`. Plain `$target.0` /
//!    `$context.stack` (with optional `retain_targets_only: true`) already lower
//!    to [`Operation::CopyStackItem`]. Residual shapes need `CopyCount` /
//!    `PermanentSpellCopy` / `activation_copy_source` / `resolving_source_copy`
//!    artifact fields.
//! 2. `copy_until_end_of_turn` (dist=16, solo=15, e.g. *Mirrorweave*):
//!    46 corpus occurrences / 25 cards. Not expressible on
//!    `Operation::CreateTokenCopy` (must mutate copiable values of existing
//!    permanent(s)). Needs `Operation::CopyUntilEndOfTurn`.
//! 3. `choose_objects` with `copy_source` (dist=11, solo=6, e.g. *Incarnation Technique*):
//!    13 corpus occurrences across 4 closed sub-families (`demonstrate`,
//!    `gravestorm`, `prior_qualified_cast_copy`, `counter_kinds_cast_copy`).
//!    Validated by [`lower_choose_objects_copy_source`]; fails closed pending
//!    dynamic-count / opponent-copy `Operation::CopyStackItem` extensions.
//! 4. `choose_temporary_copy_subject` (dist=3, solo=1, e.g. *Cytoshape*):
//!    6 corpus occurrences / 3 cards. Needs `Operation::ChooseTemporaryCopySubject`.
//! 5. `offer_temporary_occurrence_copy` (dist=2, solo=2, e.g. *Renegade Doppelganger*):
//!    4 corpus occurrences / 2 cards. Needs `Operation::OfferTemporaryOccurrenceCopy`.
//! 6. `exile_death_then_create_linked_copy` (dist=2, solo=1, e.g. *Hofri Ghostforge*):
//!    3 corpus occurrences / 2 cards (`schema_version` 1 and 2). Validated by
//!    [`lower_exile_death_then_create_linked_copy`]; fails closed pending
//!    `Operation::ExileDeathThenCreateLinkedCopy`.
//!
//! ## Packet 2: `w7_inst_transform_facedown.json` (2 items, dist=39)
//! 7. `manifest_card` (dist=32, solo=21, e.g. *Sultai Emissary*):
//!    Already registered at `instructions.rs:232` via
//!    `w9_combat_extra::lower_manifest`. Plain `mode: "top", player: "$controller"`
//!    already lowers to [`Operation::ManifestTop`]. Residuals (`dread`,
//!    `death_counter_count`, `shuffled_exile_pile`, `top_two`, `hand`,
//!    `manifest_result_counters`, `manifest_attachment_version`,
//!    `manifest_aura_version`) are classified by [`classify_manifest_card_residual`].
//! 8. `CARD: meld result definition requires derivative catalog admission`
//!    (dist=7, solo=7, e.g. *Ragnarok, Divine Deliverance*):
//!    Emitted by `lowering/mod.rs:682-685` for non-land `layout == "meld"` cards
//!    with empty `mana_cost`. Not an instruction opcode; requires derivative
//!    catalog admission.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{Operation, StackCopySource, StackCopyTargetMode};
use crate::game::artifacts::TokenDefinition;

use super::context::{LoweringContext, LoweringError, LoweringResult};

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!("{op} requires schema version 6+")));
    }
    Ok(())
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    Ok(())
}

fn validate_sv1_object(map: &Map<String, Value>, field: &str, label: &str) -> LoweringResult<()> {
    let inner = map
        .get(field)
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{label} `{field}` must be a JSON object")))?;
    require_exact_keys(inner, &["schema_version"], &format!("{label}.{field}"))?;
    if u64_field(inner, "schema_version") != Some(1) {
        return Err(err(format!(
            "{label}.{field} requires `schema_version: 1`"
        )));
    }
    Ok(())
}

// ============================================================================
// 1. choose_objects + `copy_source` (13 corpus occ / 11 dist, 4 closed families)
// ============================================================================

/// Closed classifier/validator for `choose_objects` instructions carrying the
/// `copy_source` marker subsystem (CR 707.10).
///
/// Validates all 4 exact corpus shapes:
/// - `demonstrate` (`schema_version: 1`) — e.g. *Incarnation Technique* (8 occ)
/// - `gravestorm` (`schema_version: 1`) — e.g. *Follow the Bodies* (3 occ)
/// - `prior_qualified_cast_copy` (`schema_version: 1`) — e.g. *Thousand-Year Storm* (1 occ)
/// - `counter_kinds_cast_copy` (`schema_version: 1`) — e.g. *Storm of Forms* (1 occ)
///
/// Always fails closed with the exact minimal `Operation::CopyStackItem` delta
/// because current `Operation::CopyStackItem` only supports single-copy
/// `Retarget`/`RetainTargetsOnly` without dynamic copy counts or opponent-copy
/// semantics.
pub(super) fn lower_choose_objects_copy_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "choose_objects[copy_source]";
    require_v6(ctx, label)?;
    if str_field(map, "op") != Some("choose_objects") {
        return Err(err(format!("{label} requires `op: \"choose_objects\"`")));
    }
    if str_field(map, "copy_source") != Some("$context.event_spell_copy_source") {
        return Err(err(format!(
            "{label} requires `copy_source: \"$context.event_spell_copy_source\"`"
        )));
    }
    if str_field(map, "stack") != Some("$context.stack") {
        return Err(err(format!(
            "{label} requires `stack: \"$context.stack\"`"
        )));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(format!(
            "{label} requires `player: \"$controller\"`"
        )));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{label} expects 0 target requirements, got {}",
            targets.len()
        )));
    }

    let marker = if map.contains_key("demonstrate") {
        "demonstrate"
    } else if map.contains_key("gravestorm") {
        "gravestorm"
    } else if map.contains_key("prior_qualified_cast_copy") {
        "prior_qualified_cast_copy"
    } else if map.contains_key("counter_kinds_cast_copy") {
        "counter_kinds_cast_copy"
    } else {
        return Err(err(format!(
            "{label} has unsupported field or marker subsystem `copy_source`"
        )));
    };

    require_exact_keys(map, &["op", "copy_source", "player", "stack", marker], label)?;
    validate_sv1_object(map, marker, label)?;

    let spec = match marker {
        "demonstrate" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: DemonstrateChoice, target_mode: Retarget }"
        }
        "gravestorm" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: GravestormCount, target_mode: Retarget }"
        }
        "prior_qualified_cast_copy" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: PriorQualifiedSpellsCastThisTurn, target_mode: Retarget }"
        }
        "counter_kinds_cast_copy" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: DistinctCounterKinds, target_mode: Retarget }"
        }
        _ => unreachable!("marker validated above"),
    };

    Err(err(format!(
        "{label} ({marker}) missing artifact variant: {spec}"
    )))
}

// ============================================================================
// 2. exile_death_then_create_linked_copy (3 corpus occ / 2 cards)
// ============================================================================

/// Strict validator + fail-closed handler for
/// `exile_death_then_create_linked_copy` (3 corpus occ / 2 cards).
///
/// Closed shapes:
/// - `schema_version: 1` (*Hofri Ghostforge*): requires `return_ability`
///   object `{ kind: "granted_triggered", value: { ability_id, event, label, schema_version: 1, semantic_key } }`.
/// - `schema_version: 2` (*Nightmare Shepherd*): requires `additional_subtype`
///   (non-empty string), `power` (integer), `toughness` (integer).
pub(super) fn lower_exile_death_then_create_linked_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "exile_death_then_create_linked_copy";
    require_v6(ctx, label)?;
    if str_field(map, "op") != Some(label) {
        return Err(err(format!("{label} requires `op: \"{label}\"`")));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{label} expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err(format!("{label} missing integer `schema_version`")))?;
    match sv {
        1 => {
            require_exact_keys(map, &["op", "return_ability", "schema_version"], label)?;
            let ra = map
                .get("return_ability")
                .and_then(Value::as_object)
                .ok_or_else(|| err(format!("{label} `return_ability` must be an object")))?;
            require_exact_keys(ra, &["kind", "value"], &format!("{label}.return_ability"))?;
            if str_field(ra, "kind") != Some("granted_triggered") {
                return Err(err(format!(
                    "{label}.return_ability `kind` must be \"granted_triggered\""
                )));
            }
            let val = ra
                .get("value")
                .and_then(Value::as_object)
                .ok_or_else(|| err(format!("{label}.return_ability `value` must be an object")))?;
            require_exact_keys(
                val,
                &[
                    "ability_id",
                    "event",
                    "label",
                    "schema_version",
                    "semantic_key",
                ],
                &format!("{label}.return_ability.value"),
            )?;
            if u64_field(val, "schema_version") != Some(1) {
                return Err(err(format!(
                    "{label}.return_ability.value requires `schema_version: 1`"
                )));
            }
            for k in ["ability_id", "event", "label", "semantic_key"] {
                if str_field(val, k).unwrap_or("").is_empty() {
                    return Err(err(format!(
                        "{label}.return_ability.value `{k}` must be a non-empty string"
                    )));
                }
            }
            Err(err(format!(
                "{label} v1 missing artifact variant: Operation::ExileDeathThenCreateLinkedCopy {{ exception: None, leave_return_ability: Some(GrantedTriggered) }}"
            )))
        }
        2 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "additional_subtype",
                    "power",
                    "schema_version",
                    "toughness",
                ],
                label,
            )?;
            let subtype = str_field(map, "additional_subtype")
                .filter(|s| !s.is_empty())
                .ok_or_else(|| {
                    err(format!(
                        "{label} `additional_subtype` must be a non-empty string"
                    ))
                })?;
            let power = u64_field(map, "power")
                .ok_or_else(|| err(format!("{label} `power` must be a non-negative integer")))?;
            let toughness = u64_field(map, "toughness").ok_or_else(|| {
                err(format!("{label} `toughness` must be a non-negative integer"))
            })?;
            Err(err(format!(
                "{label} v2 missing artifact variant: Operation::ExileDeathThenCreateLinkedCopy {{ exception: Some(AdditionalSubtype({subtype:?}), PowerToughness({power}, {toughness})), leave_return_ability: None }}"
            )))
        }
        other => Err(err(format!(
            "{label} unsupported `schema_version`: {other}"
        ))),
    }
}

// ============================================================================
// 3. copy_stack_item plain expressibility check (reuses Operation::CopyStackItem)
// ============================================================================

/// Lower plain `copy_stack_item` shapes expressible on existing
/// [`Operation::CopyStackItem`]. Delegates all residual/extended shapes to an
/// explicit fail-closed error so nothing silently degrades.
///
/// NOTE: `instructions.rs:218` already registers
/// `w9_exact_copy_phase_ops::lower_copy_stack_item` for this opcode. This
/// helper exists strictly for parity verification in standalone W7 tests.
pub(super) fn lower_copy_stack_item_plain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "copy_stack_item";
    require_v6(ctx, label)?;
    let stack = str_field(map, "stack")
        .ok_or_else(|| err("copy_stack_item missing required string field `stack`"))?;
    let target_mode = match map.get("retain_targets_only") {
        None => StackCopyTargetMode::Retarget,
        Some(Value::Bool(true)) => StackCopyTargetMode::RetainTargetsOnly,
        Some(_) => {
            return Err(err(
                "copy_stack_item `retain_targets_only` must be boolean `true` when present",
            ));
        }
    };
    let expected_keys: &[&str] = match (stack, map.contains_key("retain_targets_only")) {
        ("$target.0", false) => &["op", "stack"],
        ("$target.0", true) => &["op", "stack", "retain_targets_only"],
        ("$context.stack", false) => &["op", "stack", "copy_source"],
        ("$context.stack", true) => &["op", "stack", "copy_source", "retain_targets_only"],
        _ => {
            return Err(err(format!(
                "copy_stack_item unsupported plain `stack` binding: `{stack}`"
            )));
        }
    };
    require_exact_keys(map, expected_keys, label)?;

    let source = match stack {
        "$target.0" => {
            if targets.len() != 1 || !matches!(targets[0], TargetRequirement::StackSpell { .. }) {
                return Err(err(
                    "copy_stack_item `$target.0` requires exactly one StackSpell target",
                ));
            }
            StackCopySource::Target { slot: 0 }
        }
        "$context.stack" => {
            if !targets.is_empty() {
                return Err(err(
                    "copy_stack_item `$context.stack` requires 0 declared targets",
                ));
            }
            match str_field(map, "copy_source") {
                Some("$context.event_spell_copy_source") => StackCopySource::EventSpellCopySource,
                Some("$context.activation_copy_source") => StackCopySource::ActivationCopySource,
                Some("$context.declared_attack_copy_source") => {
                    StackCopySource::DeclaredAttackCopySource
                }
                other => {
                    return Err(err(format!(
                        "copy_stack_item unsupported `copy_source`: {other:?}"
                    )));
                }
            }
        }
        _ => unreachable!("stack validated above"),
    };

    Ok(Operation::CopyStackItem {
        source,
        target_mode,
    })
}

// ============================================================================
// 4. manifest_card residual classifier (CR 701.34 / CR 701.58)
// ============================================================================

/// Structured classification of a `manifest_card` JSON instruction outside the
/// closed `Operation::ManifestTop` contract (`mode: "top"`, `player: "$controller"`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ManifestCardResidual {
    /// Already expressible on `Operation::ManifestTop`.
    PlainTop,
    /// CR 701.58 manifest dread (`mode: "dread"`, 28 occ).
    ManifestDread,
    /// `mode: "death_counter_count"` with `count: "$context.death_counter_total"` (1 occ).
    DeathCounterCount,
    /// `mode: "shuffled_exile_pile"` (1 occ).
    ShuffledExilePile,
    /// `mode: "top_two"` (1 occ).
    TopTwo,
    /// `mode: "hand"` (1 occ).
    FromHand,
    /// Rider `manifest_result_counters` (5 occ).
    WithResultCounters,
    /// Rider `manifest_attachment_version` (4 occ).
    WithAttachmentRider,
    /// Rider `manifest_aura_version` (3 occ).
    WithAuraRider,
    /// Unknown or malformed shape.
    Unsupported,
}

/// Classify a `manifest_card` instruction map strictly.
pub(super) fn classify_manifest_card_residual(map: &Map<String, Value>) -> ManifestCardResidual {
    if map.contains_key("manifest_attachment_version") {
        return ManifestCardResidual::WithAttachmentRider;
    }
    if map.contains_key("manifest_aura_version") {
        return ManifestCardResidual::WithAuraRider;
    }
    if map.contains_key("manifest_result_counters") {
        return ManifestCardResidual::WithResultCounters;
    }
    match str_field(map, "mode") {
        Some("top") => {
            if map.len() == 3
                && str_field(map, "op") == Some("manifest_card")
                && str_field(map, "player") == Some("$controller")
            {
                ManifestCardResidual::PlainTop
            } else {
                ManifestCardResidual::Unsupported
            }
        }
        Some("dread") => ManifestCardResidual::ManifestDread,
        Some("death_counter_count") => ManifestCardResidual::DeathCounterCount,
        Some("shuffled_exile_pile") => ManifestCardResidual::ShuffledExilePile,
        Some("top_two") => ManifestCardResidual::TopTwo,
        Some("hand") => ManifestCardResidual::FromHand,
        _ => ManifestCardResidual::Unsupported,
    }
}

// ============================================================================
// 5. Meld result definition admission gate predicate (mod.rs:682-685)
// ============================================================================

/// Returns `true` when a card record matches the `lowering/mod.rs:682-685` gate
/// requiring derivative catalog admission (non-land `layout == "meld"` with
/// empty `mana_cost`).
pub(super) fn is_meld_result_needing_catalog_admission(
    layout: &str,
    is_land: bool,
    raw_mana_cost: &str,
) -> bool {
    layout == "meld" && !is_land && raw_mana_cost.trim().is_empty()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-w7-tok-tr".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{U}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-w7-tok-tr".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data("resolve", "stack", vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn copy_stack_item_plain_accepts_and_rejects_adjacent() {
        assert_eq!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
            )
            .expect("plain target copy_stack_item should lower"),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({
                    "op": "copy_stack_item",
                    "stack": "$context.stack",
                    "copy_source": "$context.event_spell_copy_source",
                    "retain_targets_only": true
                }),
                &[],
            )
            .expect("context retain_targets_only copy_stack_item should lower"),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        // Adjacent rejects: v5, retain_targets_only: false, extra field, missing StackSpell target
        assert!(run_handler(
            lower_copy_stack_item_plain,
            5,
            json!({ "op": "copy_stack_item", "stack": "$target.0" }),
            &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
        )
        .is_err());
        assert!(run_handler(
            lower_copy_stack_item_plain,
            6,
            json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": false }),
            &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
        )
        .is_err());
        assert!(run_handler(
            lower_copy_stack_item_plain,
            6,
            json!({ "op": "copy_stack_item", "stack": "$target.0", "fixed_copy_count": 3 }),
            &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
        )
        .is_err());
        assert!(run_handler(
            lower_copy_stack_item_plain,
            6,
            json!({ "op": "copy_stack_item", "stack": "$target.0" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
    }

    #[test]
    fn choose_objects_copy_source_validates_all_4_families_and_fails_closed() {
        for marker in [
            "demonstrate",
            "gravestorm",
            "prior_qualified_cast_copy",
            "counter_kinds_cast_copy",
        ] {
            let err = run_handler(
                lower_choose_objects_copy_source,
                6,
                json!({
                    "op": "choose_objects",
                    "copy_source": "$context.event_spell_copy_source",
                    "player": "$controller",
                    "stack": "$context.stack",
                    marker: { "schema_version": 1 }
                }),
                &[],
            )
            .expect_err("copy_source marker must fail closed pending Operation delta");
            assert!(
                err.to_string().contains("missing artifact variant"),
                "expected artifact-delta message for {marker}, got: {err}"
            );
        }
        // Adjacent reject: bad schema_version, unknown marker, non-controller player
        let bad_sv = run_handler(
            lower_choose_objects_copy_source,
            6,
            json!({
                "op": "choose_objects",
                "copy_source": "$context.event_spell_copy_source",
                "player": "$controller",
                "stack": "$context.stack",
                "demonstrate": { "schema_version": 2 }
            }),
            &[],
        )
        .unwrap_err();
        assert!(bad_sv.to_string().contains("schema_version: 1"));

        let bad_player = run_handler(
            lower_choose_objects_copy_source,
            6,
            json!({
                "op": "choose_objects",
                "copy_source": "$context.event_spell_copy_source",
                "player": "$target.0",
                "stack": "$context.stack",
                "gravestorm": { "schema_version": 1 }
            }),
            &[],
        )
        .unwrap_err();
        assert!(bad_player.to_string().contains("$controller"));
    }

    #[test]
    fn exile_death_then_create_linked_copy_validates_v1_v2_and_rejects_bad() {
        let v1 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 1,
                "return_ability": {
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n2:granted:token:1",
                        "event": "permanent.leave.self",
                        "label": "When this token leaves the battlefield, return the exiled card to its owner's graveyard.",
                        "schema_version": 1,
                        "semantic_key": "abc:trigger:front:n2:granted:token:1"
                    }
                }
            }),
            &[],
        )
        .unwrap_err();
        assert!(v1.to_string().contains("ExileDeathThenCreateLinkedCopy"));

        let v2 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 2,
                "additional_subtype": "nightmare",
                "power": 1,
                "toughness": 1
            }),
            &[],
        )
        .unwrap_err();
        assert!(v2.to_string().contains("nightmare"));

        // Adjacent reject: v3, missing field in v2
        let v3 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({ "op": "exile_death_then_create_linked_copy", "schema_version": 3 }),
            &[],
        )
        .unwrap_err();
        assert!(v3.to_string().contains("unsupported `schema_version`: 3"));

        let missing = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 2,
                "additional_subtype": "nightmare",
                "power": 1
            }),
            &[],
        )
        .unwrap_err();
        assert!(missing.to_string().contains("toughness"));
    }

    #[test]
    fn manifest_residual_and_meld_gate_classify_strictly() {
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::PlainTop
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::ManifestDread
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$target.0" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::Unsupported
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_result_counters": {} })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::WithResultCounters
        );

        assert!(is_meld_result_needing_catalog_admission("meld", false, ""));
        assert!(!is_meld_result_needing_catalog_admission("meld", true, ""));
        assert!(!is_meld_result_needing_catalog_admission("meld", false, "{2}{W}"));
        assert!(!is_meld_result_needing_catalog_admission("normal", false, ""));
    }
}
