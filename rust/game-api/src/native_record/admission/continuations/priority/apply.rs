//! Write-side checkpoint projection, live-rules capability gating, and
//! cold-reopen round-trip verification for the 10 `priority` continuation fields.
//!
//! Explicitly returns `io::ErrorKind::Unsupported` for missing core features
//! (`priority_concession_resume_from`, `post_resolution_priority_seat`, active
//! `mandatory_linked_loop` Brent witness, `auto_pass_empty_priority: true`,
//! and unmodeled `GameConfig` policy flags) while preserving exact inert
//! historical options losslessly and leaving `draft`/`config_out` unchanged on
//! error (rollback-on-error).

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::native_record::admission::parse_exact_string;
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    ACTION_OPPORTUNITIES_FIELD, AdmittedPriorityFields,
    CONFIG_AUTO_PASS_EMPTY_PRIORITY_FIELD, CONFIG_AUTO_RESOLVE_REGISTERED_SEMANTICS_FIELD,
    CONFIG_MANUAL_ACTIVE_MAIN_PHASE_FIELD, CONFIG_PRIORITY_OPTIMIZATION_FIELD,
    CONFIG_SEMANTIC_POLICY_FIELD, LoopWatchWire, MANDATORY_LINKED_LOOP_FIELD,
    OPPORTUNITY_SEQUENCE_FIELD, POST_RESOLUTION_PRIORITY_SEAT_FIELD,
    PRIORITY_CONCESSION_RESUME_FROM_FIELD, read_priority_fields, validate_loop_watch,
};

pub(crate) const DEFAULT_PRIORITY_OPTIMIZATION: &str = "conservative-yield";
pub(crate) const DEFAULT_SEMANTIC_POLICY: &str = "arbitrate_or_pause";
pub(crate) const TRUSTED_ONLY_SEMANTIC_POLICY: &str = "trusted_only";

/// Runtime-admitted priority parameters derived from `AdmittedPriorityFields`
/// after gating unimplemented core features.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AppliedPriorityState {
    pub(crate) opportunity_sequence: u64,
    pub(crate) opportunity_count: usize,
    pub(crate) auto_pass_empty_priority: bool,
    pub(crate) manual_active_main_phase: bool,
}

/// Gate `AdmittedPriorityFields` for live native execution.
///
/// Neutral/default configurations pass through to `AppliedPriorityState`.
/// Active `priority_concession_resume_from`, active
/// `post_resolution_priority_seat`, active Brent `mandatory_linked_loop`
/// witnesses, `auto_pass_empty_priority: true`, and non-default policy flags
/// return `io::ErrorKind::Unsupported` until their `rules-runtime` owners land.
pub(crate) fn apply_priority_fields(
    fields: &AdmittedPriorityFields,
) -> io::Result<AppliedPriorityState> {
    if fields.opportunity_count as u64 != fields.opportunity_sequence {
        return Err(malformed("state.opportunity_sequence"));
    }
    if let Some(watch) = &fields.mandatory_linked_loop {
        validate_loop_watch(watch)?;
        if watch.is_active() {
            return Err(unsupported("state.mandatory_linked_loop"));
        }
    }
    if fields.priority_concession_resume_from.is_some() {
        return Err(unsupported("state.priority_concession_resume_from"));
    }
    if fields.post_resolution_priority_seat.is_some() {
        return Err(unsupported("state.post_resolution_priority_seat"));
    }
    if fields.config_flags.auto_pass_empty_priority {
        return Err(unsupported("config.auto_pass_empty_priority"));
    }
    if fields.config_flags.priority_optimization != DEFAULT_PRIORITY_OPTIMIZATION {
        return Err(unsupported("config.priority_optimization"));
    }
    if !fields.config_flags.auto_resolve_registered_semantics {
        return Err(unsupported("config.auto_resolve_registered_semantics"));
    }
    if !matches!(
        fields.config_flags.semantic_policy.as_str(),
        DEFAULT_SEMANTIC_POLICY | TRUSTED_ONLY_SEMANTIC_POLICY
    ) {
        return Err(unsupported("config.semantic_policy"));
    }

    Ok(AppliedPriorityState {
        opportunity_sequence: fields.opportunity_sequence,
        opportunity_count: fields.opportunity_count,
        auto_pass_empty_priority: fields.config_flags.auto_pass_empty_priority,
        manual_active_main_phase: fields.config_flags.manual_active_main_phase,
    })
}

/// Losslessly write all 10 `priority` fields onto `draft` and `config_out`.
///
/// Validates all invariants before mutating either output so any error leaves
/// `draft` and `config_out` completely unchanged (rollback-on-error).
pub(crate) fn apply_to_draft(
    fields: &AdmittedPriorityFields,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_for_draft(fields, draft)?;

    // `action_opportunities` is owner-managed on `CheckpointDraft` (append-only
    // via `append_opportunity`). Never call `draft.set` / `draft.remove` on it:
    // verify the existing prefix matches and append only new trailing rows.
    let existing_count = match draft.state_member(ACTION_OPPORTUNITIES_FIELD) {
        None => 0,
        Some(raw) => {
            let rows: Vec<Box<RawValue>> = serde_json::from_str(raw.get())
                .map_err(|_| malformed("state.action_opportunities"))?;
            if rows.len() > fields.action_opportunities.len() {
                return Err(malformed("state.action_opportunities"));
            }
            for (idx, existing) in rows.iter().enumerate() {
                if existing.get() != fields.action_opportunities[idx].get() {
                    return Err(malformed("state.action_opportunities"));
                }
            }
            rows.len()
        }
    };
    for row in &fields.action_opportunities[existing_count..] {
        draft.append_opportunity(row)?;
    }
    draft.set(OPPORTUNITY_SEQUENCE_FIELD, &fields.opportunity_sequence)?;

    match &fields.priority_concession_resume_from {
        Some(seat) => draft.set(PRIORITY_CONCESSION_RESUME_FROM_FIELD, seat)?,
        None => draft.remove(PRIORITY_CONCESSION_RESUME_FROM_FIELD)?,
    }
    match &fields.post_resolution_priority_seat {
        Some(seat) => draft.set(POST_RESOLUTION_PRIORITY_SEAT_FIELD, seat)?,
        None => draft.remove(POST_RESOLUTION_PRIORITY_SEAT_FIELD)?,
    }
    match &fields.mandatory_linked_loop {
        Some(watch) => draft.set(MANDATORY_LINKED_LOOP_FIELD, &watch.to_json_value())?,
        None => draft.remove(MANDATORY_LINKED_LOOP_FIELD)?,
    }

    config_out.insert(
        CONFIG_PRIORITY_OPTIMIZATION_FIELD.to_owned(),
        Value::String(fields.config_flags.priority_optimization.clone()),
    );
    config_out.insert(
        CONFIG_AUTO_RESOLVE_REGISTERED_SEMANTICS_FIELD.to_owned(),
        Value::Bool(fields.config_flags.auto_resolve_registered_semantics),
    );
    config_out.insert(
        CONFIG_SEMANTIC_POLICY_FIELD.to_owned(),
        Value::String(fields.config_flags.semantic_policy.clone()),
    );
    config_out.insert(
        CONFIG_AUTO_PASS_EMPTY_PRIORITY_FIELD.to_owned(),
        Value::Bool(fields.config_flags.auto_pass_empty_priority),
    );
    config_out.insert(
        CONFIG_MANUAL_ACTIVE_MAIN_PHASE_FIELD.to_owned(),
        Value::Bool(fields.config_flags.manual_active_main_phase),
    );

    Ok(())
}

/// Clear `post_resolution_priority_seat` after turn command consumption
/// (matches `turn_command.rs:158`).
pub(crate) fn clear_post_resolution_priority_seat(draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
    draft.remove(POST_RESOLUTION_PRIORITY_SEAT_FIELD)
}

/// Cold-reopen verification confirming exact parity across all 10 `priority`
/// fields (including lossless historical `action_opportunities` rows).
pub(crate) fn verify_round_trip(
    expected: &AdmittedPriorityFields,
    reopened: &VerifiedCheckpoint,
    seats: &[String],
    players_in_game: &BTreeMap<String, bool>,
) -> io::Result<()> {
    let actual = read_priority_fields(reopened, seats, players_in_game)?;
    if actual.opportunity_sequence != expected.opportunity_sequence {
        return Err(malformed("state.opportunity_sequence"));
    }
    if actual.opportunity_count != expected.opportunity_count {
        return Err(malformed("state.action_opportunities"));
    }
    if actual.opportunity_raw_texts() != expected.opportunity_raw_texts() {
        return Err(malformed("state.action_opportunities"));
    }
    if actual.priority_concession_resume_from != expected.priority_concession_resume_from {
        return Err(malformed("state.priority_concession_resume_from"));
    }
    if actual.post_resolution_priority_seat != expected.post_resolution_priority_seat {
        return Err(malformed("state.post_resolution_priority_seat"));
    }
    if actual.mandatory_linked_loop != expected.mandatory_linked_loop {
        return Err(malformed("state.mandatory_linked_loop"));
    }
    if actual.config_flags != expected.config_flags {
        return Err(malformed("config"));
    }
    Ok(())
}

fn validate_for_draft(
    fields: &AdmittedPriorityFields,
    draft: &CheckpointDraft<'_>,
) -> io::Result<()> {
    if fields.action_opportunities.len() != fields.opportunity_count
        || fields.opportunity_count as u64 != fields.opportunity_sequence
    {
        return Err(malformed("state.opportunity_sequence"));
    }
    if let Some(watch) = &fields.mandatory_linked_loop {
        validate_loop_watch(watch)?;
    }

    if fields.priority_concession_resume_from.is_some()
        || fields.post_resolution_priority_seat.is_some()
    {
        let turn_order = read_draft_turn_order(draft)?;
        if let Some(seat) = fields.priority_concession_resume_from.as_deref() {
            if !turn_order.iter().any(|s| s == seat) {
                return Err(malformed("state.priority_concession_resume_from"));
            }
        }
        if let Some(seat) = fields.post_resolution_priority_seat.as_deref() {
            if !turn_order.iter().any(|s| s == seat) {
                return Err(malformed("state.post_resolution_priority_seat"));
            }
        }
    }

    if let Some(watch) = fields.mandatory_linked_loop.as_ref() {
        ensure_supported_loop_schema(watch)?;
    }
    Ok(())
}

fn ensure_supported_loop_schema(watch: &LoopWatchWire) -> io::Result<()> {
    match watch.schema_version {
        1 | 2 => Ok(()),
        _ => Err(unsupported("state.mandatory_linked_loop.schema_version")),
    }
}

fn read_draft_turn_order(draft: &CheckpointDraft<'_>) -> io::Result<Vec<String>> {
    let raw = draft
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed("state.turn_order"));
    }
    let elements = serde_json::from_str::<Vec<Box<RawValue>>>(text)
        .map_err(|_| malformed("state.turn_order"))?;
    let mut out = Vec::with_capacity(elements.len());
    for element in elements {
        out.push(parse_exact_string(&element, "state.turn_order")?);
    }
    Ok(out)
}
