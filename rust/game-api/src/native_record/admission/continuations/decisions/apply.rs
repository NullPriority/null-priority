//! Write-side checkpoint projection, authority delegation, anti-stale checks,
//! and secret-leakage guards for the 18 saved-game v3 `decisions` fields.
//!
//! All checks execute before mutating `draft` or `config_out` so any error
//! leaves both unchanged (rollback-on-error). Raw bearer tokens are never
//! written to `draft`, logged, or echoed in error messages.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Map, Value};

use crate::decision::{PriorityControl, PriorityDecisions};
use crate::native_record::admission::{is_json_null, read_unique_raw_map};
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AdmittedDecisionEnvelope, CAPABILITIES_KEY, DecisionGroupView, HIDDEN_INFORMATION_MODE_KEY,
    PENDING_DECISION_KEY, REF_COUNTERS_KEY, SEAT_PROJECTED_MODE, validate_empty_state_capabilities,
};

/// Re-validate all `decisions` envelope invariants before mutating a draft
/// or installing runtime priority authority.
pub(crate) fn validate_envelope_invariants(env: &AdmittedDecisionEnvelope) -> io::Result<()> {
    if env.hidden_information_mode != SEAT_PROJECTED_MODE {
        return Err(unsupported("config.hidden_information_mode"));
    }

    if let Some(pending) = &env.pending_decision {
        if pending.created_revision != env.revision {
            return Err(malformed("pending_decision.created_revision"));
        }
        if pending.decision_ordinal != env.decision_counter {
            return Err(malformed("pending_decision.decision_id"));
        }
        if pending.kind != "priority" {
            return Err(unsupported("pending_decision.kind"));
        }
        if pending.role != "pilot" {
            return Err(unsupported("pending_decision.role"));
        }
        if pending.simultaneous {
            return Err(unsupported("pending_decision.simultaneous"));
        }
        if pending.actors.len() != 1 {
            return Err(unsupported("pending_decision.actors"));
        }
        if !pending.responses.is_empty() {
            return Err(unsupported("pending_decision.responses"));
        }
        if !pending.continuation.is_empty() {
            return Err(unsupported("pending_decision.continuation"));
        }
    }

    for cap in &env.active_capabilities {
        if cap.consumed {
            return Err(malformed("active_capabilities.consumed"));
        }
        if cap.role.is_some() {
            return Err(unsupported("active_capabilities.role"));
        }
        if cap.allowed_actions.is_some() {
            return Err(unsupported("active_capabilities.allowed_actions"));
        }
        if cap.created_revision.is_some() {
            return Err(unsupported("active_capabilities.created_revision"));
        }
        if cap.actor.is_none() {
            return Err(unsupported("active_capabilities.actor"));
        }
    }

    Ok(())
}

/// Convert a validated `DecisionGroupView` into its canonical JSON object.
fn decision_group_to_value(view: &DecisionGroupView) -> io::Result<Value> {
    let mut obj = Map::new();
    obj.insert(
        "decision_id".to_owned(),
        Value::String(view.decision_id.clone()),
    );
    obj.insert("kind".to_owned(), Value::String(view.kind.clone()));
    obj.insert("role".to_owned(), Value::String(view.role.clone()));
    obj.insert(
        "actors".to_owned(),
        Value::Array(view.actors.iter().cloned().map(Value::String).collect()),
    );
    obj.insert(
        "allowed_actions".to_owned(),
        Value::Array(
            view.allowed_actions
                .iter()
                .cloned()
                .map(Value::String)
                .collect(),
        ),
    );
    let mut payloads = Map::new();
    for (seat, raw) in &view.payload_by_actor {
        let value: Value = serde_json::from_str(raw.get())
            .map_err(|_| malformed(&format!("pending_decision.payload_by_actor.{seat}")))?;
        payloads.insert(seat.clone(), value);
    }
    obj.insert("payload_by_actor".to_owned(), Value::Object(payloads));
    obj.insert("simultaneous".to_owned(), Value::Bool(view.simultaneous));
    obj.insert("responses".to_owned(), Value::Object(Map::new()));
    obj.insert("continuation".to_owned(), Value::Object(Map::new()));
    obj.insert(
        "created_revision".to_owned(),
        Value::from(view.created_revision),
    );
    Ok(Value::Object(obj))
}

/// Apply `env` onto `draft` and `config_out`.
///
/// All checks execute before mutating either output (rollback-on-error).
/// Persisted `state.capabilities` is verified empty and never modified here
/// (owned by `CheckpointDraft::encode_with_capabilities`).
pub(crate) fn apply_to_draft(
    env: &AdmittedDecisionEnvelope,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_envelope_invariants(env)?;
    validate_empty_state_capabilities(draft.state_member(CAPABILITIES_KEY))?;

    let ref_counters_value = match draft.state_member(REF_COUNTERS_KEY) {
        None => {
            let mut map = Map::new();
            map.insert("decision".to_owned(), Value::from(env.decision_counter));
            Value::Object(map)
        }
        Some(raw) => {
            if is_json_null(raw) {
                return Err(malformed(REF_COUNTERS_KEY));
            }
            let raw_map = read_unique_raw_map(raw, REF_COUNTERS_KEY)?;
            let mut obj = Map::new();
            for (k, v) in raw_map {
                let parsed: Value = serde_json::from_str(v.get())
                    .map_err(|_| malformed(&format!("{REF_COUNTERS_KEY}.{k}")))?;
                obj.insert(k, parsed);
            }
            obj.insert("decision".to_owned(), Value::from(env.decision_counter));
            Value::Object(obj)
        }
    };

    let pending_value = match &env.pending_decision {
        None => Value::Null,
        Some(view) => decision_group_to_value(view)?,
    };

    // All validation succeeded — commit mutations.
    draft.set(REF_COUNTERS_KEY, &ref_counters_value)?;
    draft.set(PENDING_DECISION_KEY, &pending_value)?;
    config_out.insert(
        HIDDEN_INFORMATION_MODE_KEY.to_owned(),
        Value::String(env.hidden_information_mode.clone()),
    );
    Ok(())
}

/// Delegate single-pilot priority window restoration directly to
/// `PriorityDecisions::from_checkpoint` after verifying envelope invariants.
pub(crate) fn apply_decisions(
    env: &AdmittedDecisionEnvelope,
    verified: &VerifiedCheckpoint,
    control: PriorityControl<'_>,
) -> io::Result<PriorityDecisions> {
    validate_envelope_invariants(env)?;
    validate_empty_state_capabilities(verified.state_member(CAPABILITIES_KEY))?;
    PriorityDecisions::from_checkpoint(verified, control).map_err(|err| match err {
        crate::decision::DecisionError::UnsupportedDecision => unsupported(PENDING_DECISION_KEY),
        _ => malformed(PENDING_DECISION_KEY),
    })
}

/// Validate out-of-turn `concede_self` authority rules:
/// - `role == "pilot"`
/// - `principal == format!("pilot:{actor}")`
/// - `allowed_actions == ["concede_self"]`
/// - `created_revision + 1 == state_revision` (anti-stale)
pub(crate) fn validate_concede_authority(
    principal: &str,
    actor: &str,
    role: &str,
    allowed_actions: &[String],
    created_revision: u64,
    state_revision: u64,
) -> io::Result<()> {
    if actor.is_empty() {
        return Err(malformed("active_capabilities.actor"));
    }
    if role != "pilot" {
        return Err(unsupported("active_capabilities.role"));
    }
    if principal.strip_prefix("pilot:") != Some(actor) {
        return Err(malformed("active_capabilities.principal"));
    }
    if allowed_actions.len() != 1 || allowed_actions[0] != "concede_self" {
        return Err(malformed("active_capabilities.allowed_actions"));
    }
    if created_revision.checked_add(1) != Some(state_revision) {
        return Err(malformed("active_capabilities.created_revision"));
    }
    Ok(())
}

/// Guard verifying that none of the provided synthetic bearer tokens appear
/// anywhere in encoded checkpoint bytes. Never echoes the token on failure.
pub(crate) fn assert_no_secret_leakage(
    encoded: &[u8],
    synthetic_tokens: &[&str],
) -> io::Result<()> {
    for token in synthetic_tokens {
        if token.is_empty() {
            continue;
        }
        let needle = token.as_bytes();
        if encoded
            .windows(needle.len())
            .any(|window| window == needle)
        {
            return Err(malformed(CAPABILITIES_KEY));
        }
    }
    Ok(())
}
