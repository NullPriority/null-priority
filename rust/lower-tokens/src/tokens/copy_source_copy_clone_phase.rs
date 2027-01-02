//! Copy-source and copy-until-end-of-turn lowering helpers extracted verbatim
//! from `w9_copy_clone_phase`.

use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, TemporaryCopyScope};
use np_card_program::layer_spec::Duration;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};
use crate::tokens::copy_overrides_exact_copy_phase_ops::{
    has_copy_until_end_of_turn_family_key, lower_copy_until_end_of_turn,
};

// ============================================================================
// 5. Fail-closed gap handlers (no canonical Operation::* variant)
// ============================================================================

/// Lower `copy_until_end_of_turn` payloads into [`Operation::CopyUntilEndOfTurn`].
///
/// Dispatches recognized corpus family keysets to
/// [`lower_copy_until_end_of_turn`] (which lowers admitted EOT families and
/// fails closed on non-EOT or unsupported override shapes), and otherwise
/// delegates to [`parse_copy_until_end_of_turn_v6`].
///
/// Fails closed on schema < 6, non-canonical `op` values (including raw
/// `become_copy`), unsupported durations, unknown/malformed fields, invalid
/// scopes, or out-of-bounds target slots.
pub fn lower_become_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if has_copy_until_end_of_turn_family_key(map) {
        return lower_copy_until_end_of_turn(ctx, map, targets, derivatives);
    }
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

