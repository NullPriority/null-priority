//! Write-side checkpoint projection, invariant enforcement, and cold-reopen
//! round-trip verification for the 14 saved-game v3 `opening` fields.
//!
//! All checks execute before mutating `draft` or `config_out` so any error
//! leaves both unchanged (rollback-on-error). Private opening-setup keys
//! (`_draft_colors`, `_registered_reveals`, `_scheme_registration`) are never
//! emitted to wire JSON.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::{is_json_null, read_unique_raw_map};
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AUTO_DRAW_KEY, AUTO_UNTAP_KEY, AdmittedOpening, MULLIGAN_ROUND_KEY, MulliganStatus,
    PRIVATE_OPENING_KEYS, REALISTIC_MULLIGAN_GUARD_KEY, VARIANT_CONFIG_KEYS,
    effective_free_mulligans, read_opening, validate_giant_order_shape,
};

/// Re-validate all `opening` invariants before writing to a draft.
pub(crate) fn validate_opening_invariants(opening: &AdmittedOpening) -> io::Result<()> {
    if opening.players.is_empty() {
        return Err(malformed("players"));
    }

    let free = effective_free_mulligans(opening.free_mulligans, opening.players.len());
    for (key, player) in &opening.players {
        if key != &player.seat {
            return Err(malformed(&format!("players.{key}")));
        }

        let penalty_path = format!("players.{key}.mulligan_penalty");
        let expected_penalty = player.mulligans_taken.saturating_sub(free);
        if player.mulligan_penalty != expected_penalty {
            return Err(malformed(&penalty_path));
        }

        let status_path = format!("players.{key}.mulligan_status");
        if player.kept_hand != (player.mulligan_status == MulliganStatus::Kept) {
            return Err(malformed(&status_path));
        }

        if player.mulligan_status == MulliganStatus::Bottoming {
            if opening.mulligan_bottom_on_keep_version == Some(1) {
                return Err(malformed(&status_path));
            }
            if player.kept_hand || player.mulligan_penalty == 0 {
                return Err(malformed(&status_path));
            }
            return Err(unsupported(&status_path));
        }
    }

    Ok(())
}

/// Apply `opening` onto `draft` and `config_out`.
///
/// Validates invariants, rejects private wire keys on `draft`, verifies
/// `draft.players` matches every seat in `opening.players`, and rejects
/// non-null variant config keys in `config_out` before mutating either output.
pub(crate) fn apply_to_draft(
    opening: &AdmittedOpening,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_opening_invariants(opening)?;
    reject_private_draft_keys(draft)?;
    reject_variant_config_values(config_out)?;

    let players_raw = draft
        .state_member("players")
        .ok_or_else(|| malformed("players"))?;
    let players_map = read_unique_raw_map(players_raw, "players")?;
    if players_map.len() != opening.players.len() {
        return Err(malformed("players"));
    }

    let mut updated_players: BTreeMap<String, Value> = BTreeMap::new();
    for (seat, raw_player) in &players_map {
        let state = opening
            .players
            .get(seat)
            .ok_or_else(|| malformed(&format!("players.{seat}")))?;
        let raw_fields = read_unique_raw_map(raw_player, &format!("players.{seat}"))?;
        let mut obj = serde_json::Map::new();
        for (field, raw_val) in raw_fields {
            let value: Value = serde_json::from_str(raw_val.get())
                .map_err(|_| malformed(&format!("players.{seat}.{field}")))?;
            obj.insert(field, value);
        }
        obj.insert(
            "mulligans_taken".to_owned(),
            Value::from(state.mulligans_taken),
        );
        obj.insert(
            "mulligan_penalty".to_owned(),
            Value::from(state.mulligan_penalty),
        );
        obj.insert(
            "mulligan_status".to_owned(),
            Value::String(state.mulligan_status.as_str().to_owned()),
        );
        obj.insert("kept_hand".to_owned(), Value::Bool(state.kept_hand));
        updated_players.insert(seat.clone(), Value::Object(obj));
    }

    // All validation succeeded — commit mutations to draft and config_out.
    draft.set(MULLIGAN_ROUND_KEY, &opening.mulligan_round)?;
    draft.set("players", &updated_players)?;

    config_out.insert(
        AUTO_UNTAP_KEY.to_owned(),
        Value::Bool(opening.policy.auto_untap),
    );
    config_out.insert(
        AUTO_DRAW_KEY.to_owned(),
        Value::Bool(opening.policy.auto_draw),
    );
    config_out.insert(
        REALISTIC_MULLIGAN_GUARD_KEY.to_owned(),
        Value::Bool(opening.policy.realistic_mulligan_guard),
    );

    Ok(())
}

/// Convenience wrapper matching the spec API: reads `draft`'s `config` object,
/// validates variant/private keys and invariants, applies `opening`, and writes
/// the updated `config` back into `draft`.
pub(crate) fn write_opening(
    draft: &mut CheckpointDraft<'_>,
    opening: &AdmittedOpening,
) -> io::Result<()> {
    let config_raw = draft
        .state_member("config")
        .ok_or_else(|| malformed("config"))?;
    let raw_config = read_unique_raw_map(config_raw, "config")?;
    let mut config_out = BTreeMap::new();
    for (key, raw_val) in raw_config {
        if key == "giant_order" && !is_json_null(&raw_val) {
            validate_giant_order_shape(&raw_val, "config.giant_order")?;
            return Err(unsupported("config.giant_order"));
        }
        let value: Value = serde_json::from_str(raw_val.get())
            .map_err(|_| malformed(&format!("config.{key}")))?;
        config_out.insert(key, value);
    }

    apply_to_draft(opening, draft, &mut config_out)?;
    draft.set("config", &config_out)?;
    Ok(())
}

/// Re-decode all `opening` fields from a cold-reopened checkpoint and confirm
/// exact parity with `expected`.
pub(crate) fn verify_round_trip(
    expected: &AdmittedOpening,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_opening(reopened)?;
    if &actual != expected {
        return Err(malformed("opening"));
    }
    Ok(())
}

fn reject_private_draft_keys(draft: &CheckpointDraft<'_>) -> io::Result<()> {
    for &key in PRIVATE_OPENING_KEYS {
        if draft.state_member(key).is_some() {
            return Err(malformed(&format!("state.{key}")));
        }
    }
    Ok(())
}

fn reject_variant_config_values(config_out: &BTreeMap<String, Value>) -> io::Result<()> {
    for &key in VARIANT_CONFIG_KEYS {
        let Some(value) = config_out.get(key) else {
            continue;
        };
        if value.is_null() {
            continue;
        }
        let path = format!("config.{key}");
        if key == "giant_order" {
            let raw_text = serde_json::to_string(value).map_err(|_| malformed(&path))?;
            let raw: Box<RawValue> = serde_json::from_str(&raw_text).map_err(|_| malformed(&path))?;
            validate_giant_order_shape(&raw, &path)?;
        }
        return Err(unsupported(&path));
    }
    Ok(())
}
