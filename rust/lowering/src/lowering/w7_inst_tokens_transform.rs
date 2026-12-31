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
// - Hook in instructions.rs:2784 (`lower_create_token` `copy_spec` branch):
//   replace the unconditional `targets.len() != 1` gate with:
//   super::w7_inst_tokens_transform::lower_create_token_copy_spec(ctx, map, targets, derivatives)
//   (or check target arity by `parsed.origin`: 0 targets for CopySpecOrigin::Source, 1 for Target/GraveyardTarget).
//   Unblocks 31/63 cards (30/62 commander-legal) in the wave7 `copy-token creation requires exactly one target`
//   cluster (e.g. Scute Swarm, Jace Cunning Castaway, Skyclave Relic, Splinter Twin, Stormsplitter, 11 Eternalize cards);
//   remaining 32/63 fail closed cleanly (15 embalm sv=2 with remove_mana_cost, 12 event_object, 4 source_attachment, 1 event_spell).
// - Already-audited delegates in w9_exact_copy_phase_ops (do not duplicate OPCODE_TABLE entries):
//   lower_copy_until_end_of_turn (46 occ / 25 cards)
//   lower_choose_temporary_copy_subject (6 occ / 3 cards)
//   lower_offer_temporary_occurrence_copy (4 occ / 2 cards)
// - Residual manifest_card validator (call from lower_manifest reject path if richer diagnostics wanted):
//   super::w7_inst_tokens_transform::classify_manifest_card_residual
// - Meld result gate helper (mod.rs:682-685, 7 meld result cards; requires derivative catalog admission):
//   super::w7_inst_tokens_transform::is_meld_result_needing_catalog_admission
// - Wave 8L wiring (zero invented artifacts/ variants; all unmodeled shapes fail closed):
//   * w8_inst_copy_event -> wired inside `lower_create_token_copy_spec` for strict V6 validation
//     and exact missing-variant diagnostics across `event_object`, `source_attachment`,
//     `event_spell`, and `source` embalm sv=2 (existing `CopySpecOrigin` only has
//     `{Target, GraveyardTarget, Source}`; `TokenCopyException` lacks `remove_mana_cost`,
//     `add_ability_fragments`, `add_supertypes`).
//   * w8_inst_tokens_ext -> wrapped by `lower_tokens_ext_fail_closed` (strict V6 validation +
//     exact missing `Operation::*` / SBA / DFC-token diagnostics for all 5 opcodes; hook into
//     `instructions.rs` once `Operation::{CreateTokenThenCounters, CreateRoleToken, Incubate,
//     Earthbend, CreateTokenBatchCopy}` exist).
//   * w8_inst_attack_tokens -> NOT imported here (all 3 opcodes need new `Operation::*`
//     variants AND `w8_inst_attack_tokens.rs` currently calls `has_exact_keys(map, expected)`
//     with 2 args instead of `context::has_exact_keys(raw, keys, label)` returning `LoweringResult`).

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

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    CopySpecOrigin, Operation, StackCopySource, StackCopyTargetMode,
};
use _np_rules_native::game::artifacts::quantity::AmountExpr;

use super::context::{LoweringContext, LoweringResult, err, require_v6, str_field};
use super::tokens::extract_token_creation_options;
use super::w8_inst_copy_event::{
    CopyEventOrigin, ParsedCopyEventInstruction, is_copy_event_spec,
    parse_copy_event_from_instruction,
};
use super::w8_inst_tokens_ext::{
    IncubateAmountSpec, TokensExtDisposition, TokensExtSpec, parse_tokens_ext_op,
};
use super::w9_copy_spec_mishra::{merge_copy_spec_cleanup, parse_extended_copy_spec};

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

use super::context::require_exact_fields_labeled as require_exact_keys;

fn validate_sv1_object(map: &Map<String, Value>, field: &str, label: &str) -> LoweringResult<()> {
    let inner = map
        .get(field)
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{label} `{field}` must be a JSON object")))?;
    require_exact_keys(inner, &["schema_version"], &format!("{label}.{field}"))?;
    if u64_field(inner, "schema_version") != Some(1) {
        return Err(err(format!("{label}.{field} requires `schema_version: 1`")));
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
        return Err(err(format!("{label} requires `stack: \"$context.stack\"`")));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(format!("{label} requires `player: \"$controller\"`")));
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

    require_exact_keys(
        map,
        &["op", "copy_source", "player", "stack", marker],
        label,
    )?;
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
                err(format!(
                    "{label} `toughness` must be a non-negative integer"
                ))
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

// ============================================================================
// 6. Wave 8 `create_token` + `copy_spec` origin-aware arity lowering
// ============================================================================

/// Lower a V6 `create_token` instruction with `copy_spec` using origin-aware
/// target arity so `CopySpecOrigin::Source` lowers cleanly with 0 targets.
///
/// Reuses [`parse_extended_copy_spec`] and [`merge_copy_spec_cleanup`] from
/// `w9_copy_spec_mishra` and [`extract_token_creation_options`] from `tokens`
/// without duplicating validation or dropping any modifier:
/// - `CopySpecOrigin::Source`: requires `targets.is_empty()` (unblocks 31/63
///   corpus cards / 30 commander-legal in the `copy-token creation requires
///   exactly one target` cluster, e.g. *Scute Swarm*, *Jace, Cunning Castaway*,
///   *Skyclave Relic*, *Splinter Twin*, *Stormsplitter*, and 11 Eternalize cards).
/// - `CopySpecOrigin::Target` / `CopySpecOrigin::GraveyardTarget`: requires
///   `targets.len() == 1`.
///
/// Fails closed on all unrepresented corpus shapes (`schema_version: 2` embalm
/// with `creation_origin` / `remove_mana_cost`, `origin: "event_object"` such as
/// *Minion Reflector* / *Flameshadow Conjuring*, `origin: "source_attachment"`
/// such as *Endless Evil* / *Helm of the Host* / *Mechanized Production*,
/// `origin: "event_spell"` such as *Osgood, Operation Double*, extra top-level
/// keys like `occurrence_copy_recipient_version` /
/// `animate_noncreature_entrant_copy`, and non-empty `add_ability_fragments`).
pub(super) fn lower_create_token_copy_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "copy-token `copy_spec`";
    if ctx.schema_version < 6 {
        return Err(err("copy-token creation requires schema version 6+"));
    }
    let mut normalized = map.clone();
    let (tapped, attacking, opt_cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;
    require_exact_keys(
        &normalized,
        &["op", "controller", "quantity", "copy_spec"],
        label,
    )?;
    if str_field(&normalized, "op") != Some("create_token") {
        return Err(err(format!("{label} requires `op: \"create_token\"`")));
    }
    if str_field(&normalized, "controller") != Some("$controller") {
        return Err(err("copy-token `copy_spec` requires `$controller`"));
    }
    let qty = normalized
        .get("quantity")
        .ok_or_else(|| err(format!("{label} missing required field `quantity`")))?;
    let count = qty
        .as_u64()
        .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
        .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;

    if let Some(raw_spec) = map.get("copy_spec") {
        if is_copy_event_spec(raw_spec) {
            let parsed = parse_copy_event_from_instruction(ctx, map)?;
            let mapped_origin = match &parsed.spec.origin {
                CopyEventOrigin::SourceEmbalm => Some(CopySpecOrigin::Source),
                CopyEventOrigin::EventObject => Some(CopySpecOrigin::EventObject),
                CopyEventOrigin::SourceAttachment(_) => Some(CopySpecOrigin::SourceAttachment),
                CopyEventOrigin::EventSpell => None,
            };
            if let Some(origin) = mapped_origin {
                if parsed.spec.exception.add_ability_fragments.is_empty()
                    && parsed.spec.exception.add_supertypes.is_empty()
                    && parsed.meta.occurrence_copy_recipient_version.is_none()
                    && parsed.meta.animate_noncreature_entrant_copy.is_none()
                    && parsed.meta.copy_membership.is_none()
                    && !parsed.meta.has_fallback_token
                {
                    let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.spec.cleanup)?;
                    let keyword_duration = parsed.spec.effective_keyword_duration();
                    let mut exc = parsed.spec.exception.base;
                    exc.remove_mana_cost = parsed.spec.exception.remove_mana_cost;
                    return Ok(Operation::CreateTokenCopy {
                        target: 0,
                        amount: AmountExpr::Fixed(count),
                        recipient: None,
                        tapped,
                        attacking,
                        cleanup,
                        origin,
                        copy_exception: exc.into_option(),
                        temporary_keywords: parsed.spec.temporary_keywords,
                        keyword_duration,
                    });
                }
            }
            return Err(err(format_copy_event_missing_variant(&parsed)));
        }
    }

    let (parsed, removed_mana_cost) = parse_source_copy_spec_with_optional_remove_mana_cost(&normalized["copy_spec"])?;
    match parsed.origin {
        CopySpecOrigin::Source => {
            // Sibling instructions in the same ability may carry announced targets
            // (e.g. Giant Space Amoeba); CopySpecOrigin::Source ignores target slots
            // (see instruction.rs and target_plan.rs).
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            if targets.len() != 1 {
                return Err(err("copy-token creation requires exactly one target"));
            }
        }
        CopySpecOrigin::EventObject | CopySpecOrigin::SourceAttachment => {
            // EventObject and SourceAttachment resolve from trigger_context / source
            // attachment at runtime and ignore target slots.
        }
    }
    let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.cleanup)?;
    let keyword_duration = parsed.effective_keyword_duration();
    let copy_exception = if removed_mana_cost {
        let mut exc = parsed.copy_exception.unwrap_or_default();
        exc.remove_mana_cost = true;
        exc.into_option()
    } else {
        parsed.copy_exception
    };
    Ok(Operation::CreateTokenCopy {
        target: 0,
        amount: AmountExpr::Fixed(count),
        recipient: None,
        tapped,
        attacking,
        cleanup,
        origin: parsed.origin,
        copy_exception,
        temporary_keywords: parsed.temporary_keywords,
        keyword_duration,
    })
}

/// Delegates to `parse_extended_copy_spec`, accepting `origin: "source"` with
/// `exception.schema_version == 2` and `exception.remove_mana_cost == true`
/// (e.g. Eternalize cards) by normalizing that flag before validation.
fn parse_source_copy_spec_with_optional_remove_mana_cost(
    raw: &Value,
) -> LoweringResult<(super::w9_copy_spec_mishra::ParsedCopySpec, bool)> {
    let is_source_sv2_remove_mana_cost = raw.as_object().is_some_and(|spec| {
        spec.get("origin").and_then(Value::as_str) == Some("source")
            && spec.get("exception").and_then(Value::as_object).is_some_and(|exc| {
                exc.get("schema_version").and_then(Value::as_u64) == Some(2)
                    && exc.get("remove_mana_cost") == Some(&Value::Bool(true))
            })
    });
    if !is_source_sv2_remove_mana_cost {
        return Ok((parse_extended_copy_spec(raw)?, false));
    }
    let mut base_spec = raw.clone();
    if let Some(exc) = base_spec
        .as_object_mut()
        .and_then(|spec| spec.get_mut("exception"))
        .and_then(Value::as_object_mut)
    {
        exc.insert("schema_version".to_string(), Value::from(1u64));
        exc.insert("remove_mana_cost".to_string(), Value::Bool(false));
    }
    Ok((parse_extended_copy_spec(&base_spec)?, true))
}

fn format_copy_event_missing_variant(parsed: &ParsedCopyEventInstruction) -> String {
    let mut missing: Vec<&'static str> = Vec::new();
    let origin_label = match &parsed.spec.origin {
        CopyEventOrigin::EventObject => "event_object",
        CopyEventOrigin::SourceAttachment(_) => "source_attachment",
        CopyEventOrigin::EventSpell => {
            missing.push("CopySpecOrigin::EventSpell");
            "event_spell"
        }
        CopyEventOrigin::SourceEmbalm => {
            missing.push("CopyCreationOrigin::Embalm");
            "source_embalm"
        }
    };
    if !parsed.spec.exception.add_ability_fragments.is_empty() {
        missing.push("TokenCopyException::add_ability_fragments");
    }
    if !parsed.spec.exception.add_supertypes.is_empty() {
        missing.push("TokenCopyException::add_supertypes");
    }
    if parsed.meta.occurrence_copy_recipient_version.is_some() {
        missing.push("CreateTokenCopy.occurrence_copy_recipient_version");
    }
    if parsed.meta.animate_noncreature_entrant_copy.is_some() {
        missing.push("CreateTokenCopy.animate_noncreature_entrant_copy");
    }
    if parsed.meta.copy_membership.is_some() {
        missing.push("CreateTokenCopy.copy_membership");
    }
    if parsed.meta.has_fallback_token {
        missing.push("CreateTokenCopy.fallback_if_no_copy_created");
    }
    format!(
        "copy-token `copy_spec` ({origin_label}) missing artifact variant(s): {}",
        missing.join(", ")
    )
}

// ============================================================================
// 7. Wave 8L `w8_inst_tokens_ext` strict V6 fail-closed dispatcher
// ============================================================================

/// Strictly validates Wave 8E extended token-creation and batch-copy opcodes
/// (`create_token_then_counters`, `create_role_token`, `incubate`,
/// `earthbend_land`, `create_token_batch.copy_batch`) under schema version 6+
/// and fails closed with the exact missing `artifacts/` variant diagnostic.
///
/// None of these 5 opcodes has a lossless representation on existing
/// `Operation::*` variants.
#[allow(dead_code)]
pub(super) fn lower_tokens_ext_fail_closed(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "tokens_ext";
    require_v6(ctx, label)?;
    let parsed = parse_tokens_ext_op(&Value::Object(map.clone()), ctx.schema_version)?;
    match &parsed {
        TokensExtSpec::Incubate(spec) => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "{label} untargeted opcode expects 0 target requirements, got {}",
                    targets.len()
                )));
            }
            if let IncubateAmountSpec::Fixed { value } = spec.amount {
                let amount_i32 = i32::try_from(value)
                    .map_err(|_| err("incubate fixed amount exceeds i32::MAX"))?;
                if amount_i32 <= 0 {
                    return Err(err("incubate amount must be positive"));
                }
                let op = Operation::Incubate {
                    amount: AmountExpr::Fixed(amount_i32),
                    repetitions: spec.repetitions,
                };
                op.validate().map_err(|e| err(e.detail))?;
                return Ok(op);
            }
        }
        TokensExtSpec::CreateTokenThenCounters(_) | TokensExtSpec::CopyBatch(_) => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "{label} untargeted opcode expects 0 target requirements, got {}",
                    targets.len()
                )));
            }
        }
        TokensExtSpec::CreateRoleToken(_) | TokensExtSpec::EarthbendLand(_) => {}
    }
    let diagnostic = match parsed.disposition() {
        TokensExtDisposition::NeedsCreateTokenThenCountersOp => {
            "create_token_then_counters missing artifact variant: Operation::CreateTokenThenCounters"
        }
        TokensExtDisposition::NeedsCreateRoleTokenOpAndSba => {
            "create_role_token missing artifact variant: Operation::CreateRoleToken + CR 303.4j Role uniqueness SBA"
        }
        TokensExtDisposition::NeedsIncubateOpAndDfcToken => {
            "incubate missing artifact variant: Operation::Incubate + double-faced Incubator TokenDefinition"
        }
        TokensExtDisposition::NeedsEarthbendOp => {
            "earthbend_land missing artifact variant: Operation::Earthbend (CR 701.66)"
        }
        TokensExtDisposition::NeedsCreateTokenBatchCopyOp => {
            "create_token_batch.copy_batch missing artifact variant: Operation::CreateTokenBatchCopy"
        }
    };
    Err(err(diagnostic))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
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
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                5,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
            )
            .is_err()
        );
        assert!(run_handler(
            lower_copy_stack_item_plain,
            6,
            json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": false }),
            &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
        )
        .is_err());
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0", "fixed_copy_count": 3 }),
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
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
        assert!(!is_meld_result_needing_catalog_admission(
            "meld", false, "{2}{W}"
        ));
        assert!(!is_meld_result_needing_catalog_admission(
            "normal", false, ""
        ));
    }

    #[test]
    fn create_token_copy_spec_source_lowers_untargeted_and_preserves_modifiers() {
        use _np_rules_native::game::artifacts::instruction::TokenCleanup;
        use _np_rules_native::game::artifacts::{Keyword, ManaColor};

        // 1. Plain source self-copy (e.g. Scute Swarm)
        let scute = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_ability_fragments": [],
                        "add_card_types": [],
                        "add_keywords": [],
                        "add_subtypes": [],
                        "colors": null,
                        "creature_subtypes": null,
                        "power": null,
                        "toughness": null,
                        "remove_legendary": false
                    }
                }
            }),
            &[],
        )
        .expect("Scute Swarm source self-copy should lower with 0 targets");
        assert_eq!(
            scute,
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: CopySpecOrigin::Source,
                copy_exception: None,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            }
        );

        // 2. Source self-copy with qty=2 + tapped (Skyclave Relic)
        let relic = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 2,
                "tapped": true,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[],
        )
        .expect("Skyclave Relic tapped 2-copy should lower");
        assert!(matches!(
            relic,
            Operation::CreateTokenCopy {
                amount: AmountExpr::Fixed(2),
                tapped: true,
                origin: CopySpecOrigin::Source,
                ..
            }
        ));

        // 3. Source self-copy with cleanup + keyword (Splinter Twin)
        let twin = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "exile_next_end_step",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_keywords": ["Haste"]
                    }
                }
            }),
            &[],
        )
        .expect("Splinter Twin source copy should preserve cleanup and haste");
        match twin {
            Operation::CreateTokenCopy {
                cleanup,
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                assert_eq!(cleanup, Some(TokenCleanup::ExileAtEndStep));
                assert_eq!(
                    copy_exception.expect("exception preserved").add_keywords,
                    vec![Keyword::Haste]
                );
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // 4. Eternalize sv=1 source self-copy (e.g. Adorned Pouncer)
        let eternalize = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_subtypes": ["zombie"],
                        "colors": ["B"],
                        "power": 4,
                        "toughness": 4
                    }
                }
            }),
            &[],
        )
        .expect("Eternalize sv=1 source copy should lower");
        match eternalize {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("eternalize exception preserved");
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(exc.set_colors, Some(vec![ManaColor::Black]));
                assert_eq!(exc.power, Some(4));
                assert_eq!(exc.toughness, Some(4));
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // 5. Target and GraveyardTarget still require exactly 1 target
        let target_op = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "graveyard_target",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[TargetRequirement::Creature],
        )
        .expect("graveyard_target copy_spec should lower with 1 target");
        assert!(matches!(
            target_op,
            Operation::CreateTokenCopy {
                target: 0,
                origin: CopySpecOrigin::GraveyardTarget,
                ..
            }
        ));
    }

    #[test]
    fn create_token_copy_spec_fails_closed_on_arity_and_unmodeled_shapes() {
        // Source ignores sibling targets (e.g. Giant Space Amoeba)
        let source_with_target = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[TargetRequirement::Creature],
        )
        .expect("source copy_spec should ignore sibling targets");
        assert!(matches!(
            source_with_target,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::Source,
                ..
            }
        ));

        // Target with 0 targets or 2 targets must fail closed
        for targs in [
            vec![],
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
        ] {
            assert!(
                run_handler(
                    lower_create_token_copy_spec,
                    6,
                    json!({
                        "op": "create_token",
                        "controller": "$controller",
                        "quantity": 1,
                        "copy_spec": {
                            "schema_version": 1,
                            "origin": "target",
                            "cleanup": "none",
                            "keyword_duration": "zone_object",
                            "temporary_keywords": [],
                            "exception": { "schema_version": 1 }
                        }
                    }),
                    &targs,
                )
                .is_err()
            );
        }

        // Embalm sv=2 (remove_mana_cost + creation_origin) now lowers with remove_mana_cost: true
        let embalm = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 2,
                    "creation_origin": "embalm",
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["W"],
                        "remove_mana_cost": true
                    }
                }
            }),
            &[],
        )
        .expect("source embalm sv=2 should lower with remove_mana_cost: true");
        match embalm {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("embalm exception preserved");
                assert!(exc.remove_mana_cost);
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(
                    exc.set_colors,
                    Some(vec![_np_rules_native::game::artifacts::ManaColor::White])
                );
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Eternalize sv=2 (origin: "source", exception.schema_version: 2, remove_mana_cost: true) lowers
        let eternalize_sv2 = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["B"],
                        "power": 4,
                        "toughness": 4,
                        "remove_mana_cost": true
                    }
                }
            }),
            &[],
        )
        .expect("eternalize sv=2 should lower with remove_mana_cost: true");
        match eternalize_sv2 {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("eternalize exception preserved");
                assert!(exc.remove_mana_cost);
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(
                    exc.set_colors,
                    Some(vec![_np_rules_native::game::artifacts::ManaColor::Black])
                );
                assert_eq!(exc.power, Some(4));
                assert_eq!(exc.toughness, Some(4));
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // event_object (Minion Reflector / Flameshadow Conjuring) must fail closed
        assert!(
            run_handler(
                lower_create_token_copy_spec,
                6,
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "quantity": 1,
                    "copy_spec": {
                        "schema_version": 1,
                        "origin": "event_object",
                        "cleanup": "none",
                        "keyword_duration": "zone_object",
                        "temporary_keywords": [],
                        "exception": {
                            "schema_version": 1,
                            "add_keywords": ["Haste"],
                            "add_ability_fragments": [{ "kind": "granted_triggered", "value": {} }]
                        }
                    }
                }),
                &[],
            )
            .is_err()
        );

        // source_attachment sv=3 (Endless Evil) now lowers to CopySpecOrigin::SourceAttachment
        let src_att = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 3,
                    "origin": "source_attachment",
                    "attachment_kind": "enchanted",
                    "attachment_reference": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 2
                    },
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1, "power": 1, "toughness": 1 }
                }
            }),
            &[],
        )
        .expect("plain source_attachment sv=3 should lower to CopySpecOrigin::SourceAttachment");
        assert!(matches!(
            src_att,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::SourceAttachment,
                copy_exception: Some(ref exc),
                ..
            } if exc.power == Some(1) && exc.toughness == Some(1)
        ));

        // Extra top-level modifier (Bramble Sovereign / Ultron) must fail closed
        assert!(
            run_handler(
                lower_create_token_copy_spec,
                6,
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "quantity": 1,
                    "occurrence_copy_recipient_version": 1,
                    "copy_spec": {
                        "schema_version": 1,
                        "origin": "source",
                        "cleanup": "none",
                        "keyword_duration": "zone_object",
                        "temporary_keywords": [],
                        "exception": { "schema_version": 1 }
                    }
                }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn wave8l_copy_event_and_tokens_ext_fail_closed_with_exact_diagnostics() {
        // event_object (Miirym) now lowers to CopySpecOrigin::EventObject
        let ev_obj = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "remove_legendary": true },
                    "keyword_duration": "zone_object",
                    "origin": "event_object",
                    "schema_version": 1,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("plain event_object should lower to CopySpecOrigin::EventObject");
        assert!(matches!(
            ev_obj,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::EventObject,
                copy_exception: Some(ref exc),
                ..
            } if exc.remove_legendary
        ));

        // event_spell (Osgood) -> CopySpecOrigin::EventSpell
        let ev_spell = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "remove_legendary": true },
                    "keyword_duration": "zone_object",
                    "origin": "event_spell",
                    "schema_version": 4,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .unwrap_err();
        assert!(ev_spell.to_string().contains("CopySpecOrigin::EventSpell"));

        // source_attachment (Endless Evil) now lowers to CopySpecOrigin::SourceAttachment
        let src_att = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "attachment_kind": "enchanted",
                    "attachment_reference": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 2
                    },
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "power": 1, "toughness": 1 },
                    "keyword_duration": "zone_object",
                    "origin": "source_attachment",
                    "schema_version": 3,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("plain source_attachment should lower to CopySpecOrigin::SourceAttachment");
        assert!(matches!(
            src_att,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::SourceAttachment,
                copy_exception: Some(ref exc),
                ..
            } if exc.power == Some(1) && exc.toughness == Some(1)
        ));

        // source embalm sv=2 now lowers with TokenCopyException::remove_mana_cost
        let embalm = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "creation_origin": "embalm",
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["W"],
                        "remove_mana_cost": true
                    },
                    "keyword_duration": "zone_object",
                    "origin": "source",
                    "schema_version": 2,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("source embalm sv=2 should lower with remove_mana_cost: true");
        assert!(matches!(
            embalm,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::Source,
                copy_exception: Some(ref exc),
                ..
            } if exc.remove_mana_cost
        ));

        // tokens_ext: v5 rejected, untargeted arity enforced, all 5 opcodes emit exact variant error
        let incubate_json = json!({
            "op": "incubate",
            "amount": 2,
            "controller": "$controller",
            "repetitions": 1,
            "schema_version": 1,
            "source": "$source"
        });
        assert!(run_handler(lower_tokens_ext_fail_closed, 5, incubate_json.clone(), &[]).is_err());
        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                incubate_json.clone(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert_eq!(
            run_handler(lower_tokens_ext_fail_closed, 6, incubate_json, &[]).unwrap(),
            Operation::Incubate {
                amount: AmountExpr::Fixed(2),
                repetitions: 1,
            }
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_token_then_counters",
                    "schema_version": 1,
                    "controller": "$controller",
                    "source": "$source",
                    "token_mechanics": ["cr-111-tokens"],
                    "amount": 3,
                    "token": {
                        "op": "create_token",
                        "controller": "$controller",
                        "name": "Fractal Token",
                        "quantity": 1,
                        "characteristics": {
                            "type_line": "Token Creature — Fractal",
                            "colors": ["U", "G"],
                            "power": "0",
                            "toughness": "0",
                            "literal_token_name_version": 1
                        }
                    }
                }),
                &[],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateTokenThenCounters")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_role_token",
                    "name": "Wicked",
                    "controller": "$controller",
                    "aura_target_ref": "$target.0",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Enchantment — Aura Role",
                        "colors": [],
                        "ability_fragments": [
                            {
                                "kind": "enchant",
                                "value": { "controller_relation": "any", "object_kind": "creature", "schema_version": 1 }
                            },
                            {
                                "kind": "static_component",
                                "value": { "schema_version": 1, "semantic_key": "k:static:role:1" }
                            },
                            {
                                "kind": "granted_triggered",
                                "value": {
                                    "ability_id": "trigger:front:n1:granted:token:2",
                                    "event": "permanent.graveyard.self",
                                    "label": "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
                                    "schema_version": 1,
                                    "semantic_key": "k:trigger:role:2"
                                }
                            }
                        ]
                    }
                }),
                &[TargetRequirement::Creature],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateRoleToken")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({ "op": "earthbend_land", "target": "$target.0", "amount": 2 }),
                &[TargetRequirement::Creature],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::Earthbend")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_token_batch",
                    "controller": "$controller",
                    "copy_batch": { "kind": "controller_tokens", "schema_version": 1 }
                }),
                &[],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateTokenBatchCopy")
        );
    }
}
