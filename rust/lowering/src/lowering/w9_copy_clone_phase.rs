//! Standalone Wave 9 V6 lowering helpers for copy, clone, transform, phase,
//! flip, attach, unattach, and untap-prohibition opcodes.
//!
//! Grounded in `np_project_v6_wave5/results.jsonl` and `corpus_enriched_jsonl`
//! (77 shards). Every helper matches the `OPCODE_TABLE` `Handler` signature in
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
//! ## Representable on existing `Operation::*` variants
//! - `prohibit_next_untap` -> [`Operation::ProhibitNextUntap`] (registered in
//!   `OPCODE_TABLE`; lowers 39 plain `$target.0` rows + 1 `controller_untap_step_count`
//!   *Telekinesis* row out of 66 corpus occurrences; 26 event/source/target-group/
//!   player-scope/attacking-set rows fail closed).
//! - `transform` -> [`Operation::Transform`] (173 plain `$source.zone_object` rows
//!   + target `$target.0`; 3 threshold/subtype rows fail closed).
//! - `attach` -> [`Operation::AttachSource`] (94 fixed-source equipment rows out
//!   of 153 corpus occurrences) and [`Operation::AttachTargetToEntry`] (2
//!   `targeted_equipment_version: 1` equipment-to-`$event.entry_object` rows:
//!   *Kemba, Kha Enduring*, *Sokka and Suki*; 6 aura, 18 legacy equip, 17 entry
//!   attachment, 14 other targeted equipment, 1 kicked entry artifact attachment,
//!   and 1 fortification fail closed).
//! - `unattach` -> [`Operation::UnattachSource`] (20 battlefield non-resolve
//!   `$source.zone_object` rows).
//!
//! ## Fail-closed runtime/variant gaps
//! The following requested opcodes have zero exact corpus occurrences:
//! - `copy_spell`, `copy_ability`: [`Operation::CopyStackItem`] now exists and
//!   is handled under opcode `copy_stack_item` in `w9_exact_copy_phase_ops`.
//! - `phase_out`: [`Operation::PhaseOutPermanent`] and
//!   [`Operation::PhaseOutSource`] now exist; corpus uses `phase_out_permanent`
//!   [34] handled in `w9_exact_copy_phase_ops`.
//! - `become_copy`: delegates to [`parse_copy_until_end_of_turn_v6`] for
//!   closed v6 `copy_until_end_of_turn` payloads into
//!   [`Operation::CopyUntilEndOfTurn`]; fails closed on non-canonical
//!   `become_copy` or malformed/pre-v6 shapes.
//! - `phase_in`, `blink`, `flip`, `prohibit_untap`, `does_not_untap`: no
//!   canonical `Operation::*` variant.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, TemporaryCopyScope};
use _np_rules_native::game::layers::Duration;

use super::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

const ATTACH_CAPABILITY: &str = "attachment.action.fixed_source";

use super::context::require_exact_fields_labeled as require_exact_keys;

// ============================================================================
// 1. prohibit_next_untap -> Operation::ProhibitNextUntap (NEW opcode)
// ============================================================================

/// Lower closed `prohibit_next_untap` instructions into
/// [`Operation::ProhibitNextUntap`].
///
/// Admits:
/// - `{"op": "prohibit_next_untap", "card": "$target.0"}` (39 corpus rows, e.g.
///   *Frost Trickster*) -> `Operation::ProhibitNextUntap { target: 0, steps: 1 }`.
/// - `{"op": "prohibit_next_untap", "card": "$target.0",
///     "controller_untap_step_count": N, "schema_version": 2}` (*Telekinesis*,
///   `N = 1..=u8::MAX`) -> `Operation::ProhibitNextUntap { target: 0, steps: N }`.
///
/// Fails closed on event-bound cards (`$event.damaged_permanent`,
/// `$event.block_counterpart`, `$event.permanent_object`), source-bound cards
/// (`$source.zone_object`), target-group bindings (`$target_group.*`),
/// player-scoped sets (`player` + `scope`), and attacking-creature sets
/// (`attacking_creatures_next_untap_version`).
pub fn lower_prohibit_next_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "prohibit_next_untap")?;

    if map.contains_key("attacking_creatures_next_untap_version") {
        return Err(err(
            "prohibit_next_untap with `attacking_creatures_next_untap_version` requires a set-based untap prohibition Operation",
        ));
    }
    if map.contains_key("player") || map.contains_key("scope") {
        let scope = str_field(map, "scope").unwrap_or("unknown");
        return Err(err(format!(
            "prohibit_next_untap player-scoped set (`scope: {scope}`) requires a player/set untap prohibition Operation"
        )));
    }

    let steps = if map.contains_key("controller_untap_step_count") {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller_untap_step_count",
                "schema_version",
            ],
            "prohibit_next_untap",
        )?;
        match map.get("schema_version").and_then(Value::as_u64) {
            Some(2) => {}
            _ => {
                return Err(err(
                    "prohibit_next_untap with `controller_untap_step_count` requires `schema_version: 2`",
                ));
            }
        }
        let raw = map
            .get("controller_untap_step_count")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                err("prohibit_next_untap `controller_untap_step_count` must be a positive integer")
            })?;
        let parsed = u8::try_from(raw).map_err(|_| {
            err(format!(
                "prohibit_next_untap `controller_untap_step_count` {raw} exceeds u8::MAX"
            ))
        })?;
        if parsed == 0 {
            return Err(err(
                "prohibit_next_untap `controller_untap_step_count` must be positive",
            ));
        }
        parsed
    } else {
        require_exact_keys(map, &["op", "card"], "prohibit_next_untap")?;
        1
    };

    let card = str_field(map, "card")
        .ok_or_else(|| err("prohibit_next_untap requires a string `card` binding"))?;
    match card {
        "$target.0" => {
            if targets.len() != 1 {
                return Err(err(format!(
                    "prohibit_next_untap requires exactly 1 target requirement, got {}",
                    targets.len()
                )));
            }
            Ok(Operation::ProhibitNextUntap { target: 0, steps })
        }
        "$source.zone_object" | "$source" => Err(err(format!(
            "prohibit_next_untap source binding `{card}` requires a source-targeted untap prohibition Operation (target is non-optional u8)"
        ))),
        other if other.starts_with("$event.") => Err(err(format!(
            "prohibit_next_untap event binding `{other}` is not representable on Operation::ProhibitNextUntap {{ target: u8, steps: u8 }}"
        ))),
        other if other.starts_with("$target_group.") => Err(err(format!(
            "prohibit_next_untap target-group binding `{other}` requires clause target-group index mapping"
        ))),
        other => Err(err(format!(
            "prohibit_next_untap has unsupported card binding `{other}`"
        ))),
    }
}

// ============================================================================
// 2. transform -> Operation::Transform
// ============================================================================

/// Lower closed `transform` instructions into [`Operation::Transform`].
///
/// Mirrors the strict contract in `instructions::lower_transform` and emits
/// exact gap messages for the 3 non-plain corpus shapes (`Moonmist` subtype
/// transform, `The Emperor of Palamecia` paid-cast counter threshold, and
/// `Wedding Announcement` end-step reward counter threshold).
pub fn lower_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "transform")?;

    if map.contains_key("subtype") || map.contains_key("subtype_transform_version") {
        return Err(err(
            "transform with `subtype` / `subtype_transform_version` requires a set-based transform Operation",
        ));
    }
    if map.contains_key("paid_cast_source_counter_threshold") {
        return Err(err(
            "transform with `paid_cast_source_counter_threshold` requires a conditional counter-threshold transform shape",
        ));
    }
    if map.contains_key("end_step_reward_counter_threshold") {
        return Err(err(
            "transform with `end_step_reward_counter_threshold` requires an end-step reward counter-threshold transform shape",
        ));
    }

    const ALLOWED_KEYS: &[&str] = &["op", "card", "expected_transform_count"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("transform has unsupported field `{key}`")));
        }
    }

    match str_field(map, "card") {
        None | Some("$source.zone_object" | "$source") => {
            if !targets.is_empty() {
                return Err(err("source transform does not accept targets"));
            }
            if let Some(expected) = map.get("expected_transform_count") {
                if expected.as_str() != Some("$source.transform_count") {
                    return Err(err(
                        "transform `expected_transform_count` must be `$source.transform_count`",
                    ));
                }
            }
            Ok(Operation::Transform { target: None })
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err("target transform requires exactly one target"));
            }
            if map.contains_key("expected_transform_count") {
                return Err(err(
                    "target transform does not accept `expected_transform_count`",
                ));
            }
            Ok(Operation::Transform { target: Some(0) })
        }
        Some(other) => Err(err(format!(
            "transform has unsupported card binding `{other}`"
        ))),
    }
}

// ============================================================================
// 3. attach -> Operation::AttachSource
// ============================================================================

/// Lower fixed-source equipment `attach` instructions into
/// [`Operation::AttachSource`] and targeted equipment-to-entry attachments
/// (*Kemba, Kha Enduring*, *Sokka and Suki*) into
/// [`Operation::AttachTargetToEntry`].
///
/// Fails closed with exact gap messages for corpus shapes outside those two
/// variants: legacy Equip (`creature`/`equipment`/`reason`), source/entry
/// attachments (`entry_attachment_version` v1/v2/v3), other targeted equipment
/// shapes (`targeted_equipment_version` v1 non-entry / v2 / v3), fortifications
/// (`fortify_version`), and aura attachments.
pub fn lower_attach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "attach")?;

    if map.contains_key("kicked_entry_artifact_attachment") {
        return Err(err(
            "kicked entry artifact attachment (`kicked_entry_artifact_attachment`) requires a dedicated Operation variant",
        ));
    }
    if map.contains_key("targeted_equipment_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "attachment_kind",
                "targeted_equipment_version",
            ],
            "attach",
        )?;
        let version = map
            .get("targeted_equipment_version")
            .and_then(Value::as_u64);
        let source = str_field(map, "source");
        let target = str_field(map, "target");
        let kind = str_field(map, "attachment_kind");
        if version == Some(1)
            && kind == Some("equipment")
            && source == Some("$target_group.target_0")
            && target == Some("$event.entry_object")
        {
            if targets.len() != 1 {
                return Err(err(format!(
                    "targeted entry attachment requires exactly 1 target requirement, got {}",
                    targets.len()
                )));
            }
            let op = Operation::AttachTargetToEntry { target: 0 };
            op.validate().map_err(|e| err(e.to_string()))?;
            return Ok(op);
        }
        return Err(err(
            "targeted equipment attachment (`targeted_equipment_version`) outside v1 `$target_group.target_0` -> `$event.entry_object` requires a dedicated Operation variant",
        ));
    }
    if map.contains_key("entry_attachment_version") {
        return Err(err(
            "entry attachment (`entry_attachment_version`) requires a source-to-entry (v1/v3) or entry-to-target (v2) Operation variant (Operation::AttachTargetToEntry attaches a targeted equipment to `$event.entry_object`)",
        ));
    }
    if map.contains_key("fortify_version")
        || str_field(map, "attachment_kind") == Some("fortification")
    {
        return Err(err(
            "fortification attachment (`fortify_version` / `attachment_kind: \"fortification\"`) is not supported on Operation::AttachSource",
        ));
    }
    if map.contains_key("creature") || map.contains_key("equipment") || map.contains_key("reason") {
        return Err(err(
            "legacy Equip attach payload (`creature`/`equipment`/`reason`) is handled by activation lowering, not generic instruction lowering",
        ));
    }
    if let Some(kind @ ("aura" | "aura_or_equipment")) = str_field(map, "attachment_kind") {
        return Err(err(format!(
            "attach `attachment_kind: \"{kind}\"` is not representable on equipment-only Operation::AttachSource"
        )));
    }

    require_exact_keys(
        map,
        &["op", "source", "target", "attachment_kind"],
        "attach",
    )?;
    if targets.len() != 1
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "target") != Some("$target.0")
        || str_field(map, "attachment_kind") != Some("equipment")
        || !ctx.has_capability(ATTACH_CAPABILITY)
    {
        return Err(err(
            "attach requires fixed `$source.zone_object` equipment, `$target.0`, 1 target, and capability `attachment.action.fixed_source`",
        ));
    }
    Ok(Operation::AttachSource { target: 0 })
}

// ============================================================================
// 4. unattach -> Operation::UnattachSource
// ============================================================================

/// Lower plain battlefield non-resolve `unattach` instructions into
/// [`Operation::UnattachSource`].
pub fn lower_unattach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "unattach")?;
    if !targets.is_empty() {
        return Err(err("unattach requires no targets"));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("unattach requires an active ability context"))?;
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err("unattach requires a battlefield non-resolve ability"));
    }
    require_exact_keys(map, &["op", "source"], "unattach")?;
    if str_field(map, "source") != Some("$source.zone_object") {
        return Err(err("unattach requires `$source.zone_object`"));
    }
    Ok(Operation::UnattachSource)
}

// ============================================================================
// 5. Fail-closed gap handlers (no canonical Operation::* variant)
// ============================================================================

/// Lower closed v6 `copy_until_end_of_turn` payloads into
/// [`Operation::CopyUntilEndOfTurn`] via [`parse_copy_until_end_of_turn_v6`].
///
/// Fails closed on schema < 6, non-canonical `op` values (including raw
/// `become_copy`), unsupported durations, unknown/malformed fields, invalid
/// scopes, or out-of-bounds target slots.
pub fn lower_become_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    parse_copy_until_end_of_turn_v6(ctx, map, targets)
}

/// Fail-closed handler for `copy_spell` (0 exact corpus rows; corpus uses
/// `copy_stack_item` [168], `izzet_guildmage_copy_instant_or_sorcery` [4]).
pub fn lower_copy_spell(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `copy_spell` is not supported; use `copy_stack_item` for Operation::CopyStackItem",
    ))
}

/// Fail-closed handler for `copy_ability` (0 exact corpus rows; corpus uses
/// `copy_stack_item` [168], `schedule_next_loyalty_ability_copy` [2]).
pub fn lower_copy_ability(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `copy_ability` is not supported; use `copy_stack_item` for Operation::CopyStackItem",
    ))
}

/// Fail-closed handler for `phase_out` (0 exact corpus rows; corpus uses
/// `phase_out_permanent` [34]).
pub fn lower_phase_out(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `phase_out` is not supported; use `phase_out_permanent` for Operation::PhaseOutPermanent / Operation::PhaseOutSource",
    ))
}

/// Fail-closed handler for `phase_in` (0 exact corpus rows).
pub fn lower_phase_in(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `phase_in` requires a new Operation::PhaseIn variant",
    ))
}

/// Fail-closed handler for `blink` (0 exact corpus rows; corpus uses card-specific
/// `p2_b3_15_gilraen_blink` [1] and `p2_b2_10_blink_*` [2]).
pub fn lower_blink(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `blink` requires a dedicated exile-and-return Operation or linked-exile decomposition",
    ))
}

/// Fail-closed handler for `flip` (0 exact corpus rows; corpus uses
/// `flip_source_permanent` [5]).
pub fn lower_flip(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `flip` requires a new Operation::Flip variant (corpus uses `flip_source_permanent`)",
    ))
}

/// Fail-closed handler for `prohibit_untap` (0 exact corpus rows; corpus uses
/// `prohibit_next_untap` [66]).
pub fn lower_prohibit_untap(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `prohibit_untap` is not supported; use `prohibit_next_untap` for Operation::ProhibitNextUntap",
    ))
}

/// Fail-closed handler for `does_not_untap` (0 exact corpus rows; continuous
/// static untap-step prohibition has no `Operation::*` variant).
pub fn lower_does_not_untap(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `does_not_untap` requires a static untap-prohibition layer rule, not an Operation variant",
    ))
}

// ============================================================================
// 6. Staged standalone parser: copy_until_end_of_turn (v6)
// ============================================================================

/// Strictly parses a closed `copy_until_end_of_turn` v6 payload into
/// [`Operation::CopyUntilEndOfTurn`].
///
/// Used by [`lower_become_copy`] to lower schema v6 payloads while failing
/// closed on pre-v6 schemas, unsupported durations, unknown/malformed fields,
/// invalid scopes, or out-of-bounds target slots.
pub fn parse_copy_until_end_of_turn_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_until_end_of_turn")?;

    if str_field(map, "op") != Some("copy_until_end_of_turn") {
        return Err(err(
            "copy_until_end_of_turn requires `op: \"copy_until_end_of_turn\"`",
        ));
    }

    let duration = if map.contains_key("duration") {
        require_exact_keys(
            map,
            &["op", "scope", "duration"],
            "copy_until_end_of_turn",
        )?;
        match str_field(map, "duration") {
            Some("until_end_of_turn") => Duration::UntilEndOfTurn,
            other => {
                return Err(err(format!(
                    "copy_until_end_of_turn has unsupported duration `{}` (expected `until_end_of_turn`)",
                    other.unwrap_or("<non-string>")
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "scope"], "copy_until_end_of_turn")?;
        Duration::UntilEndOfTurn
    };

    let raw_scope = map
        .get("scope")
        .ok_or_else(|| err("copy_until_end_of_turn requires a `scope` object"))?;
    if !raw_scope.is_object() {
        return Err(err("copy_until_end_of_turn `scope` must be a JSON object"));
    }
    let scope: TemporaryCopyScope = serde_json::from_value(raw_scope.clone()).map_err(|e| {
        err(format!(
            "copy_until_end_of_turn has invalid `scope`: {e}"
        ))
    })?;
    scope.validate().map_err(|e| err(e.to_string()))?;

    for slot in scope.target_slots() {
        if slot >= targets.len() {
            return Err(err(format!(
                "copy_until_end_of_turn target slot {slot} out of bounds for {} target(s)",
                targets.len()
            )));
        }
    }

    let op = Operation::CopyUntilEndOfTurn { scope, duration };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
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

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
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
            capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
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

    #[test]
    fn prohibit_next_untap_lowers_plain_and_telekinesis_shapes() {
        let plain = json!({ "op": "prohibit_next_untap", "card": "$target.0" });
        let multi = json!({
            "op": "prohibit_next_untap",
            "card": "$target.0",
            "controller_untap_step_count": 2,
            "schema_version": 2,
        });
        let (rec, prog) =
            make_ctx_data("permanent.enter.self", "battlefield", vec![], plain.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&plain), &targets, &mut derivs).unwrap(),
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            }
        );
        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&multi), &targets, &mut derivs).unwrap(),
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 2,
            }
        );

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_prohibit_next_untap(&ctx_v5, as_map(&plain), &targets, &mut derivs).is_err());
        assert!(lower_prohibit_next_untap(&ctx, as_map(&plain), &[], &mut derivs).is_err());
        let two_targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        assert!(
            lower_prohibit_next_untap(&ctx, as_map(&plain), &two_targets, &mut derivs).is_err()
        );
    }

    #[test]
    fn prohibit_next_untap_fails_closed_on_unrepresentable_corpus_shapes() {
        let (rec, prog) = make_ctx_data("permanent.enter.self", "battlefield", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        for bad in [
            json!({ "op": "prohibit_next_untap", "card": "$event.damaged_permanent" }),
            json!({ "op": "prohibit_next_untap", "card": "$event.block_counterpart" }),
            json!({ "op": "prohibit_next_untap", "card": "$event.permanent_object" }),
            json!({ "op": "prohibit_next_untap", "card": "$source.zone_object" }),
            json!({ "op": "prohibit_next_untap", "card": "$target_group.clause_0.0" }),
            json!({ "op": "prohibit_next_untap", "player": "$target.0", "schema_version": 2, "scope": "lands" }),
            json!({ "op": "prohibit_next_untap", "attacking_creatures_next_untap_version": 1 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 0, "schema_version": 2 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 256, "schema_version": 2 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 2, "schema_version": 1 }),
        ] {
            assert!(
                lower_prohibit_next_untap(&ctx, as_map(&bad), &targets, &mut derivs).is_err(),
                "expected fail-closed error for {bad}"
            );
        }
    }

    #[test]
    fn transform_lowers_source_and_target_and_rejects_thresholds() {
        let src = json!({
            "op": "transform",
            "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        });
        let tgt = json!({ "op": "transform", "card": "$target.0" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], src.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_transform(&ctx, as_map(&src), &[], &mut derivs).unwrap(),
            Operation::Transform { target: None }
        );
        assert_eq!(
            lower_transform(
                &ctx,
                as_map(&tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Transform { target: Some(0) }
        );

        assert!(
            lower_transform(
                &ctx,
                as_map(&src),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        let bad_tgt = json!({
            "op": "transform",
            "card": "$target.0",
            "expected_transform_count": "$source.transform_count",
        });
        assert!(
            lower_transform(
                &ctx,
                as_map(&bad_tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        for bad in [
            json!({ "op": "transform", "subtype": "human", "subtype_transform_version": 1 }),
            json!({
                "op": "transform",
                "card": "$source.zone_object",
                "expected_transform_count": "$source.transform_count",
                "paid_cast_source_counter_threshold": { "counter": "+1/+1", "minimum": 3, "schema_version": 1 },
            }),
            json!({
                "op": "transform",
                "card": "$source.zone_object",
                "end_step_reward_counter_threshold": 1,
                "expected_transform_count": "$source.transform_count",
            }),
        ] {
            assert!(lower_transform(&ctx, as_map(&bad), &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn attach_and_unattach_enforce_closed_contracts() {
        let attach_ok = json!({
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0",
            "attachment_kind": "equipment",
        });
        let unattach_ok = json!({
            "op": "unattach",
            "source": "$source.zone_object",
        });
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![ATTACH_CAPABILITY],
            attach_ok.clone(),
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_eq!(
            lower_attach(&ctx, as_map(&attach_ok), &targets, &mut derivs).unwrap(),
            Operation::AttachSource { target: 0 }
        );
        assert_eq!(
            lower_unattach(&ctx, as_map(&unattach_ok), &[], &mut derivs).unwrap(),
            Operation::UnattachSource
        );

        let attach_target_to_entry = json!({
            "op": "attach",
            "attachment_kind": "equipment",
            "source": "$target_group.target_0",
            "target": "$event.entry_object",
            "targeted_equipment_version": 1,
        });
        assert_eq!(
            lower_attach(
                &ctx,
                as_map(&attach_target_to_entry),
                &targets,
                &mut derivs
            )
            .unwrap(),
            Operation::AttachTargetToEntry { target: 0 }
        );
        assert!(
            lower_attach(&ctx, as_map(&attach_target_to_entry), &[], &mut derivs).is_err()
        );
        let two_targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        assert!(
            lower_attach(
                &ctx,
                as_map(&attach_target_to_entry),
                &two_targets,
                &mut derivs
            )
            .is_err()
        );

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_attach(
                &ctx_v5,
                as_map(&attach_target_to_entry),
                &targets,
                &mut derivs
            )
            .is_err()
        );

        for bad in [
            json!({ "op": "attach", "creature": "$target.0", "equipment": "$source.zone_object", "reason": "Equip" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 1, "source": "$source.zone_object", "target": "$event.entry_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "entry_attachment_version": 2, "source": "$event.entry_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 1, "source": "$target_group.target_0", "target": "$target_group.target_1" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 1, "source": "$target_group.target_0", "target": "$source.zone_object" }),
            json!({ "op": "attach", "attachment_kind": "aura_or_equipment", "targeted_equipment_version": 2, "source": "$target_group.target_0", "target": "$target_group.target_1" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "targeted_equipment_version": 3, "source": "$targets", "target": "$source.zone_object" }),
            json!({ "op": "attach", "attachment_kind": "equipment", "kicked_entry_artifact_attachment": 1, "source": "$target_group.target_0", "target": "$source.zone_object", "targeted_equipment_version": 1 }),
            json!({ "op": "attach", "attachment_kind": "fortification", "fortify_version": 1, "reason": "Fortify", "source": "$source.zone_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "aura", "source": "$source.zone_object", "target": "$target.0" }),
            json!({ "op": "attach", "attachment_kind": "aura", "source": "$source.zone_object", "target": "$context.player" }),
        ] {
            assert!(
                lower_attach(&ctx, as_map(&bad), &targets, &mut derivs).is_err(),
                "expected fail-closed error for {bad}"
            );
        }

        // Adjacent rejects: missing capability on attach, resolve/non-battlefield context on unattach.
        let (no_cap_rec, no_cap_prog) =
            make_ctx_data("resolve", "stack", vec![], attach_ok.clone());
        let no_cap_base = LoweringContext::new(&no_cap_rec, &no_cap_prog, 6);
        let no_cap_ctx = no_cap_base
            .for_ability(&no_cap_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_attach(&no_cap_ctx, as_map(&attach_ok), &targets, &mut derivs).is_err());
        assert!(lower_unattach(&no_cap_ctx, as_map(&unattach_ok), &[], &mut derivs).is_err());
    }

    #[test]
    fn missing_variant_opcodes_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let empty = Map::new();
        let mut derivs = Vec::new();

        for handler in [
            lower_become_copy
                as fn(
                    &LoweringContext<'_>,
                    &Map<String, Value>,
                    &[TargetRequirement],
                    &mut Vec<TokenDefinition>,
                ) -> LoweringResult<Operation>,
            lower_copy_spell,
            lower_copy_ability,
            lower_phase_out,
            lower_phase_in,
            lower_blink,
            lower_flip,
            lower_prohibit_untap,
            lower_does_not_untap,
        ] {
            assert!(handler(&ctx, &empty, &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn parse_copy_until_end_of_turn_v6_accepts_closed_scopes_and_rejects_invalid() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];

        let mirrorweave = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "all_other_creatures", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&mirrorweave), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::AllOtherCreatures { model: 0 },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let mycosynth = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_target", "model": 0 },
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&mycosynth), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let dimir = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_graveyard_target", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&dimir), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromGraveyardTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        // Schema < 6 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(parse_copy_until_end_of_turn_v6(&ctx_v5, as_map(&mirrorweave), &targets).is_err());

        // Out-of-bounds target slot rejected.
        assert!(parse_copy_until_end_of_turn_v6(&ctx, as_map(&mirrorweave), &[]).is_err());

        // Invalid duration, unknown fields, and non-object scope rejected.
        for bad in [
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "duration": "indefinite",
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "extra": true,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0, "unknown": 1 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": "all_other_creatures",
            }),
        ] {
            assert!(
                parse_copy_until_end_of_turn_v6(&ctx, as_map(&bad), &targets).is_err(),
                "expected error for {bad}"
            );
        }
    }

    #[test]
    fn lower_become_copy_delegates_to_copy_until_end_of_turn_v6() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        let valid_explicit = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "all_other_creatures", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            lower_become_copy(&ctx, as_map(&valid_explicit), &targets, &mut derivs).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::AllOtherCreatures { model: 0 },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let valid_default_duration = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_target", "model": 0 },
        });
        assert_eq!(
            lower_become_copy(&ctx, as_map(&valid_default_duration), &targets, &mut derivs)
                .unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        // Pre-v6 schema rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_become_copy(&ctx_v5, as_map(&valid_explicit), &targets, &mut derivs).is_err()
        );

        // Out-of-bounds target slot rejected.
        assert!(lower_become_copy(&ctx, as_map(&valid_explicit), &[], &mut derivs).is_err());

        // Wrong op and malformed shapes fail closed.
        for bad in [
            json!({}),
            json!({
                "op": "become_copy",
                "scope": { "kind": "all_other_creatures", "model": 0 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "duration": "permanent",
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "unexpected": 1,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "invalid_scope", "model": 0 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": 42,
            }),
        ] {
            assert!(
                lower_become_copy(&ctx, as_map(&bad), &targets, &mut derivs).is_err(),
                "expected fail-closed error for {bad}"
            );
        }
    }
}
