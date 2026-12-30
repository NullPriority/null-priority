//! Write-side checkpoint projection, live-rules capability gating, and
//! consent/invalidation delegation for the 23 `yield_policy` continuation fields.
//!
//! Reuses `_quorune_rules_native::priority::yield_policy::{OpenGrant, WindowTime,
//! YieldConsent, YieldError, YieldInvalidation, YieldMode, YieldPolicy, YieldStopStep,
//! YieldWindow}` exclusively — never builds a parallel yield state model.
//!
//! Explicitly returns `io::ErrorKind::Unsupported` for:
//! - Active `mode != "none"` where live restore is not wired on base
//!   (`scheduler::policies::PriorityControls` is private with no public restorer
//!   on `State`/`Game`), and
//! - Signature representation mismatch (`[u8; 32]` / legacy hex digest `str` vs
//!   `PriorityControls`'s typed `Vec<OfferKey>` / `Vec<StackKey>`).

use std::io;

use _quorune_rules_native::priority::yield_policy::{
    OpenGrant, Step, WindowTime, YieldConsent, YieldError, YieldInvalidation, YieldMode,
    YieldPolicy, YieldStopStep, YieldWindow,
};
use serde_json::{Map, Value};

use crate::native_record::admission::{raw_object_to_value_map, read_unique_raw_map};
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{ParsedYieldPolicy, read_player_yield_policy};

/// Gate a parsed `yield_policy` for live native execution.
///
/// Neutral `mode == "none"` succeeds immediately. Active policies validate
/// structural bindings and stop invariants first, then return
/// `io::ErrorKind::Unsupported` explicitly because `scheduler::policies::PriorityControls`
/// is private on base and legacy hex / `[u8; 32]` signatures do not match typed
/// `Vec<OfferKey>` / `Vec<StackKey>`.
pub(crate) fn apply_yield_policy(seat: &str, parsed: &ParsedYieldPolicy) -> io::Result<()> {
    let path = format!("players.{seat}.yield_policy");
    validate_stop_pair(&parsed.policy, &path)?;
    if parsed.policy.mode == YieldMode::None {
        return Ok(());
    }
    validate_active_bindings(&parsed.policy, &path)?;
    if parsed.action_signature_hex.is_some() || parsed.stack_signature_hex.is_some() {
        return Err(unsupported(&format!(
            "{path} (signature representation mismatch: legacy hex/[u8; 32] vs OfferKey/StackKey)"
        )));
    }
    Err(unsupported(&format!(
        "{path} (active yield live restore unavailable: PriorityControls is private on base)"
    )))
}

/// Delegate restored consent validation exclusively to
/// `YieldConsent::from_restored`.
pub(crate) fn validate_restored_consent<'a, D: Copy>(
    seat: &str,
    parsed: &'a ParsedYieldPolicy,
    issuer: OpenGrant<&'a str, D>,
    installed_at: WindowTime,
    current: &YieldWindow<'_, &'a str, [u8; 32], [u8; 32]>,
) -> io::Result<YieldConsent<&'a str, D, [u8; 32], [u8; 32]>> {
    let path = format!("players.{seat}.yield_policy");
    let borrowed = borrow_policy(&parsed.policy);
    YieldConsent::from_restored(issuer, installed_at, borrowed, current)
        .map_err(|err| map_yield_error(err, &path))
}

/// Delegate live invalidation evaluation exclusively to `YieldPolicy::invalidation`.
///
/// Stock continuity-only fields (`expires_turn_sequence`,
/// `expires_on_stack_change`, `expires_on_hand_change`,
/// `expires_on_battlefield_change`) are retained verbatim on the wire and do not
/// override stamped epochs, signatures, or stop phases here.
pub(crate) fn evaluate_invalidation(
    parsed: &ParsedYieldPolicy,
    window: &YieldWindow<'_, &str, [u8; 32], [u8; 32]>,
    meaningful: bool,
) -> Option<YieldInvalidation> {
    let borrowed = borrow_policy(&parsed.policy);
    borrowed.invalidation(window, meaningful)
}

/// Strictly enforce monotonic `turn_sequence` / `step_occurrence` ordering
/// between the policy installation boundary and the current window.
///
/// Within the same turn, `step_occurrence` may never regress; when both
/// `turn_sequence` and `step_occurrence` are equal, `step` must also match.
pub(crate) fn validate_monotonic_step_occurrence(
    installed: &WindowTime,
    current: &WindowTime,
    path: &str,
) -> io::Result<()> {
    if installed.revision > current.revision
        || installed.event_sequence > current.event_sequence
        || installed.opportunity_sequence > current.opportunity_sequence
        || installed.priority_epoch > current.priority_epoch
        || installed.turn.turn_sequence > current.turn.turn_sequence
    {
        return Err(malformed(&format!("{path} (stale_clock)")));
    }
    if installed.turn.turn_sequence == current.turn.turn_sequence {
        if installed.turn.step_occurrence > current.turn.step_occurrence {
            return Err(malformed(&format!("{path} (step_occurrence regression)")));
        }
        if installed.turn.step_occurrence == current.turn.step_occurrence
            && installed.turn.step != current.turn.step
        {
            return Err(malformed(&format!("{path} (step mismatch at same step_occurrence)")));
        }
    }
    Ok(())
}

/// Evaluate invalidation on a restored `YieldConsent`, covering `Authority`,
/// `Phase` (including `EitherCombatDamage`, `Upkeep`, and active-turn changes),
/// `Stack`, `Draw`, `ActionChange`, and `PublicChange`.
pub(crate) fn evaluate_restored_consent_invalidation<'a, D: Copy>(
    consent: &YieldConsent<&'a str, D, [u8; 32], [u8; 32]>,
    window: &YieldWindow<'_, &'a str, [u8; 32], [u8; 32]>,
    meaningful: bool,
) -> Option<YieldInvalidation> {
    consent.invalidation(window, meaningful)
}

/// Evaluate extended v3 continuity lifetime terms (`TurnExpired` and
/// `HandChange`) alongside the stock `YieldPolicy::invalidation` precedence
/// (`Phase`, `Stack`, `Draw`, `ActionChange`, `PublicChange`).
///
/// Use `evaluate_invalidation` when strict stock protocol parity (where
/// `expires_turn_sequence` / `expires_on_hand_change` are continuity-only) is
/// required.
pub(crate) fn evaluate_extended_lifetime_invalidation(
    parsed: &ParsedYieldPolicy,
    window: &YieldWindow<'_, &str, [u8; 32], [u8; 32]>,
    hand_changed: bool,
    meaningful: bool,
) -> Option<YieldInvalidation> {
    if parsed.policy.mode == YieldMode::None {
        return None;
    }
    if let Some(expires_turn) = parsed.policy.expires_turn_sequence
        && window.time.turn.turn_sequence >= expires_turn
    {
        return Some(YieldInvalidation::TurnExpired);
    }
    if let Some(reason) = evaluate_invalidation(parsed, window, meaningful) {
        return Some(reason);
    }
    if parsed.policy.expires_on_hand_change && hand_changed {
        return Some(YieldInvalidation::HandChange);
    }
    None
}

/// Losslessly write `players.<seat>.yield_policy` onto a transient
/// `CheckpointDraft`, restoring any dropped or mutated fields while leaving
/// sibling seats and sibling player fields intact.
///
/// Validates all structural invariants before mutating `draft` so any error
/// leaves `draft` unchanged (rollback-on-error).
pub(crate) fn apply_to_draft(
    seat: &str,
    parsed: &ParsedYieldPolicy,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let path = format!("players.{seat}.yield_policy");
    validate_stop_pair(&parsed.policy, &path)?;
    if parsed.policy.mode != YieldMode::None {
        validate_active_bindings(&parsed.policy, &path)?;
    }

    let players_raw = draft
        .state_member("players")
        .ok_or_else(|| malformed("players"))?;
    let players = read_unique_raw_map(players_raw, "players")?;
    let player_raw = players
        .get(seat)
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("players.{seat}")))?;
    let mut player_obj = raw_object_to_value_map(player_raw, &format!("players.{seat}"))?;
    player_obj.insert("yield_policy".to_owned(), parsed.to_json_value());

    let mut updated_players = Map::new();
    for (key, value) in &players {
        if key == seat {
            updated_players.insert(key.clone(), Value::Object(player_obj.clone()));
        } else {
            let sibling = raw_object_to_value_map(value, &format!("players.{key}"))?;
            updated_players.insert(key.clone(), Value::Object(sibling));
        }
    }
    draft.set("players", &Value::Object(updated_players))
}

/// Cold-reopen verification confirming exact parity across all 22 inner
/// `yield_policy` fields plus raw alias and hex digest preservation.
pub(crate) fn verify_round_trip(
    seat: &str,
    expected: &ParsedYieldPolicy,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_player_yield_policy(reopened, seat)?;
    if &actual != expected {
        return Err(malformed(&format!("players.{seat}.yield_policy")));
    }
    Ok(())
}

fn validate_stop_pair<S, A, T>(policy: &YieldPolicy<S, A, T>, path: &str) -> io::Result<()> {
    if let Some(created_step) = policy.created_step
        && policy.created_phase != Some(created_step.phase())
    {
        return Err(malformed(&format!("{path}.created_step")));
    }
    if policy.stop_phase == Some(_quorune_rules_native::priority::yield_policy::Phase::Opening) {
        return Err(malformed(&format!("{path}.stop_phase")));
    }
    if let Some(stop_step) = policy.stop_step {
        let stop_phase = match stop_step {
            YieldStopStep::Exact(Step::Opening | Step::Untap) => {
                return Err(malformed(&format!("{path}.stop_step")));
            }
            YieldStopStep::Exact(step) => step.phase(),
            YieldStopStep::EitherCombatDamage => {
                _quorune_rules_native::priority::yield_policy::Phase::Combat
            }
        };
        if policy.stop_phase != Some(stop_phase) {
            return Err(malformed(&format!("{path}.stop_phase")));
        }
    }
    if policy.mode != YieldMode::None
        && policy
            .expires_turn_sequence
            .is_some_and(|turn| turn <= policy.created_turn_sequence)
    {
        return Err(malformed(&format!("{path}.expires_turn_sequence")));
    }
    Ok(())
}

fn validate_active_bindings<S, A, T>(policy: &YieldPolicy<S, A, T>, path: &str) -> io::Result<()> {
    if policy.created_active_player.is_none()
        || policy.created_phase.is_none()
        || policy.created_step.is_none()
        || policy.created_land_plays_remaining.is_none()
        || policy.action_signature.is_none()
        || policy.stack_signature.is_none()
    {
        return Err(malformed(&format!("{path} (unbound active policy)")));
    }
    Ok(())
}

fn borrow_policy(
    policy: &YieldPolicy<String, [u8; 32], [u8; 32]>,
) -> YieldPolicy<&str, [u8; 32], [u8; 32]> {
    YieldPolicy {
        mode: policy.mode,
        created_revision: policy.created_revision,
        created_event_sequence: policy.created_event_sequence,
        created_stack_change_epoch: policy.created_stack_change_epoch,
        created_public_change_epoch: policy.created_public_change_epoch,
        created_draw_epoch: policy.created_draw_epoch,
        created_action_change_epoch: policy.created_action_change_epoch,
        created_turn_sequence: policy.created_turn_sequence,
        created_priority_epoch: policy.created_priority_epoch,
        created_active_player: policy.created_active_player.as_deref(),
        created_phase: policy.created_phase,
        created_step: policy.created_step,
        created_land_plays_remaining: policy.created_land_plays_remaining,
        action_signature: policy.action_signature,
        stack_signature: policy.stack_signature,
        expires_turn_sequence: policy.expires_turn_sequence,
        expires_on_stack_change: policy.expires_on_stack_change,
        expires_on_hand_change: policy.expires_on_hand_change,
        expires_on_battlefield_change: policy.expires_on_battlefield_change,
        stop_phase: policy.stop_phase,
        stop_step: policy.stop_step,
        note: policy.note.clone(),
    }
}

fn map_yield_error(err: YieldError, path: &str) -> io::Error {
    let reason = match err {
        YieldError::WrongScope => "wrong_scope",
        YieldError::StaleClock => "stale_clock",
        YieldError::BadStop => "bad_stop",
        YieldError::InactivePolicy => "inactive_policy",
        YieldError::UnboundPolicy => "unbound_policy",
    };
    malformed(&format!("{path} ({reason})"))
}
