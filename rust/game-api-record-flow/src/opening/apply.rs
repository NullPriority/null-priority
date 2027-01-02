//! Write-side checkpoint projection, invariant enforcement, and cold-reopen
//! round-trip verification for the 14 saved-game v3 `opening` fields.
//!
//! All checks execute before mutating `draft` or `config_out` so any error
//! leaves both unchanged (rollback-on-error). Private opening-setup keys
//! (`_draft_colors`, `_registered_reveals`, `_scheme_registration`) are never
//! emitted to wire JSON.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::{Value, value::RawValue};

use null_priority_record_codec::native_record::admission::{
    raw_object_to_value_map, read_draft_object, validate_trimmed_id,
};
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AUTO_DRAW_KEY, AUTO_UNTAP_KEY, AdmittedOpening, MULLIGAN_BOTTOM_ON_KEEP_VERSION_KEY,
    MULLIGAN_ROUND_KEY, MulliganStatus, PRIVATE_OPENING_KEYS, REALISTIC_MULLIGAN_GUARD_KEY,
    VARIANT_CONFIG_KEYS, effective_free_mulligans, read_opening, validate_giant_order_shape,
};

/// Re-validate all `opening` invariants before writing to a draft.
pub fn validate_opening_invariants(opening: &AdmittedOpening) -> io::Result<()> {
    if opening.players.is_empty() {
        return Err(malformed("players"));
    }
    if opening.opening_hand_size >= 100 {
        return Err(malformed("config.opening_hand_size"));
    }
    if opening.turn_order.is_empty() || opening.turn_order.len() != opening.players.len() {
        return Err(malformed("state.turn_order"));
    }
    let mut seen_seats = BTreeSet::new();
    for seat in &opening.turn_order {
        validate_trimmed_id(seat, "state.turn_order")?;
        if !seen_seats.insert(seat.as_str()) || !opening.players.contains_key(seat) {
            return Err(malformed("state.turn_order"));
        }
    }
    if let Some(version) = opening.mulligan_bottom_on_keep_version
        && version != 1
    {
        return Err(unsupported("config.mulligan_bottom_on_keep_version"));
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
pub fn apply_to_draft(
    opening: &AdmittedOpening,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_opening_invariants(opening)?;
    reject_private_draft_keys(draft)?;
    reject_variant_config_values(config_out)?;

    let players_map = read_draft_object(draft, "players")?;
    if players_map.len() != opening.players.len() {
        return Err(malformed("players"));
    }

    let mut updated_players: BTreeMap<String, Value> = BTreeMap::new();
    for (seat, raw_player) in &players_map {
        let state = opening
            .players
            .get(seat)
            .ok_or_else(|| malformed(&format!("players.{seat}")))?;
        let mut obj = raw_object_to_value_map(raw_player, &format!("players.{seat}"))?;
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
    draft.set("turn_order", &opening.turn_order)?;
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
    match opening.mulligan_bottom_on_keep_version {
        Some(version) => {
            config_out.insert(
                MULLIGAN_BOTTOM_ON_KEEP_VERSION_KEY.to_owned(),
                Value::from(version),
            );
        }
        None => {
            config_out.remove(MULLIGAN_BOTTOM_ON_KEEP_VERSION_KEY);
        }
    }

    Ok(())
}

/// Convenience wrapper matching the spec API: reads `draft`'s `config` object,
/// validates variant/private keys and invariants, applies `opening`, and writes
/// the updated `config` back into `draft`.
pub fn write_opening(
    draft: &mut CheckpointDraft<'_>,
    opening: &AdmittedOpening,
) -> io::Result<()> {
    let raw_config = read_draft_object(draft, "config")?;
    let mut config_out = BTreeMap::new();
    for (key, raw_val) in raw_config {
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
pub fn verify_round_trip(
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
