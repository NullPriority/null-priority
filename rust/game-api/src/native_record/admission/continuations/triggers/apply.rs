//! Write-side checkpoint projection, incarnation checks, expiry/inactive-queue
//! pruning, and explicit `Unsupported` core-gap gating for the 16 `triggers`
//! continuation fields.
//!
//! All validation checks execute before mutating `CheckpointDraft` so any
//! error leaves the draft unchanged (rollback-on-error).

use std::collections::BTreeSet;
use std::io;

use _np_rules_native::game::events::{DelayClock, DelayRepetition, UsageLimit};
use serde::Serialize;
use serde_json::value::RawValue;

use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    DELAYED_TRIGGERS_KEY, DelayedTriggerClock, DelayedTriggerInput, PENDING_TRIGGER_BATCHES_KEY,
    PendingTriggerBatchInput, PendingTriggerItemInput, TriggerFamily, TriggersAdmissionInput,
    is_stock_dt_ref, is_stock_hex_uuid, read_triggers,
};

/// Result of rechecking a triggered ability's intervening-if clause (CR 603.4).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum TriggerRecheckOutcome {
    Proceed,
    SkipOnResolution,
}

/// Live physical object snapshot used for exact incarnation matching.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LiveObjectIncarnation {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: Option<String>,
    pub(crate) controller: String,
    pub(crate) zone_change_counter: u64,
}

#[derive(Serialize)]
struct DelayedTriggerWire<'a> {
    trigger_id: &'a str,
    #[serde(rename = "ref", skip_serializing_if = "str::is_empty")]
    reference: &'a str,
    controller: &'a str,
    #[serde(skip_serializing_if = "str::is_empty")]
    label: &'a str,
    #[serde(skip_serializing_if = "Option::is_none")]
    source_object_id: Option<&'a str>,
    event_kind: &'a str,
    condition: Box<RawValue>,
    stack_template: Box<RawValue>,
    #[serde(skip_serializing_if = "Option::is_none")]
    source_logical_object_id: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    once: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    created_turn_sequence: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    expires_turn_sequence: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    active: Option<bool>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    referred_object_ids: &'a Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    cause: Option<u64>,
}

#[derive(Serialize)]
#[serde(untagged)]
enum PendingTriggerItemWire<'a> {
    Stock(Box<RawValue>),
    Legacy {
        #[serde(rename = "ref")]
        reference: &'a str,
        #[serde(skip_serializing_if = "Option::is_none")]
        trigger_id: Option<&'a str>,
        #[serde(skip_serializing_if = "Option::is_none")]
        label: Option<&'a str>,
    },
}

#[derive(Serialize)]
struct PendingTriggerGroupWire<'a> {
    controller: &'a str,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    second_pass: bool,
    items: Vec<PendingTriggerItemWire<'a>>,
}

#[derive(Serialize)]
struct PendingTriggerBatchWire<'a> {
    batch_id: &'a str,
    #[serde(rename = "ref")]
    reference: &'a str,
    apnap_order: &'a [String],
    groups: Vec<PendingTriggerGroupWire<'a>>,
    turn_sequence: u64,
    priority_epoch: u64,
    placement_started: bool,
    schema_version: u64,
}

/// Fail closed with `io::ErrorKind::Unsupported` for every feature lacking a
/// native `rules-runtime::game::events::triggers` owner.
///
/// Accepts ordinary stock delayed-trigger fields (32-hex UUIDv5 `trigger_id`,
/// `DT<pos>` `ref`, `label`, and explicit `once: true`, `created_turn_sequence`,
/// and `active: true`).
pub(crate) fn check_native_runtime_support(input: &TriggersAdmissionInput) -> io::Result<()> {
    for (index, delay) in input.delayed_triggers.iter().enumerate() {
        let path = format!("state.delayed_triggers[{index}]");
        if delay.native_id.is_none() && !is_stock_hex_uuid(&delay.trigger_id) {
            return Err(unsupported(&format!("{path}.trigger_id")));
        }
        if delay.has_ref && !is_stock_dt_ref(&delay.reference) {
            return Err(unsupported(&format!("{path}.ref")));
        }
        if matches!(delay.clock, DelayedTriggerClock::UnsupportedWatcher { .. }) {
            return Err(unsupported(&format!("{path}.condition")));
        }
        if !delay.once {
            return Err(unsupported(&format!("{path}.once")));
        }
        if delay.expires_turn_sequence.is_some() {
            return Err(unsupported(&format!("{path}.expires_turn_sequence")));
        }
        if !delay.active {
            return Err(unsupported(&format!("{path}.active")));
        }
        if !delay.referred_object_ids.is_empty() {
            return Err(unsupported(&format!("{path}.referred_object_ids")));
        }
    }
    Ok(())
}

/// Gate v6 `DelayedRegistration` capabilities (`Once` / `EachBoundary`,
/// inclusive `expires_turn_sequence`, and referred LKI objects) against a
/// native `DelayClock` and valid trigger identity.
pub(crate) fn check_registered_delay_support(delay: &DelayedTriggerInput) -> io::Result<()> {
    if delay.native_id.is_none() && !is_stock_hex_uuid(&delay.trigger_id) {
        return Err(unsupported("state.delayed_triggers.trigger_id"));
    }
    if delay.has_ref && !is_stock_dt_ref(&delay.reference) {
        return Err(unsupported("state.delayed_triggers.ref"));
    }
    if matches!(delay.clock, DelayedTriggerClock::UnsupportedWatcher { .. }) {
        return Err(unsupported("state.delayed_triggers.condition"));
    }
    if let Some(expires) = delay.expires_turn_sequence
        && let Some(clock_turn) = delay.clock_turn()
        && expires < clock_turn
    {
        return Err(malformed("state.delayed_triggers.expires_turn_sequence"));
    }
    let _repetition: DelayRepetition = delay.repetition();
    Ok(())
}

/// Gate pending trigger items whose specialized mechanics (`Soulbond`, `Echo`,
/// `Ward`, `BattleZeroDefense`, `SagaFinalChapter`, `trigger_limit`) require
/// dedicated runtime resume handlers beyond ordinary queued triggers.
pub(crate) fn check_pending_item_runtime_support(input: &TriggersAdmissionInput) -> io::Result<()> {
    for (b_idx, batch) in input.pending_trigger_batches.iter().enumerate() {
        for (g_idx, group) in batch.groups.iter().enumerate() {
            for (i_idx, item) in group.items.iter().enumerate() {
                let path =
                    format!("state.pending_trigger_batches[{b_idx}].groups[{g_idx}].items[{i_idx}]");
                if item.trigger_limit.is_some() {
                    return Err(unsupported(&format!("{path}.context.trigger_limit")));
                }
                if item.trigger_family != TriggerFamily::Standard {
                    return Err(unsupported(&format!("{path}.context.trigger_family")));
                }
            }
        }
    }
    Ok(())
}

/// Enforce `UsageLimit` (`OncePerTurnLiveIncarnation` vs
/// `OncePerTurnEventIncarnation`) without collapsing the two scopes.
pub(crate) fn check_trigger_limit_live_vs_event(
    item: &PendingTriggerItemInput,
    live_incarnation: Option<&str>,
    event_incarnation: Option<&str>,
    seen_live: &BTreeSet<String>,
    seen_event: &BTreeSet<String>,
) -> io::Result<bool> {
    let Some(limit) = item.trigger_limit else {
        return Ok(true);
    };
    let semantic = item
        .semantic_key
        .as_deref()
        .filter(|s| !s.is_empty())
        .ok_or_else(|| malformed("pending_trigger.semantic_key required for trigger_limit"))?;
    match limit {
        UsageLimit::OncePerTurnLiveIncarnation => {
            let inc = live_incarnation
                .filter(|s| !s.is_empty())
                .ok_or_else(|| malformed("live_incarnation required for trigger_limit"))?;
            Ok(!seen_live.contains(&format!("{semantic}@{inc}")))
        }
        UsageLimit::OncePerTurnEventIncarnation => {
            let inc = event_incarnation
                .filter(|s| !s.is_empty())
                .ok_or_else(|| malformed("event_incarnation required for trigger_limit"))?;
            Ok(!seen_event.contains(&format!("{semantic}@{inc}")))
        }
        UsageLimit::OncePerTurnOptionalResult => Ok(true),
    }
}

/// Recheck an intervening-if clause (CR 603.4) before placing or resolving a
/// triggered ability, rejecting mismatched evaluating controllers.
pub(crate) fn recheck_intervening_if(
    item: &PendingTriggerItemInput,
    condition_holds: bool,
    evaluating_controller: &str,
) -> io::Result<TriggerRecheckOutcome> {
    if !item.has_intervening_condition {
        return Ok(TriggerRecheckOutcome::Proceed);
    }
    if let Some(expected) = item.intervening_condition_controller.as_deref()
        && expected != evaluating_controller
    {
        return Err(malformed(
            "pending_trigger.context.intervening_condition_controller mismatch",
        ));
    }
    if condition_holds {
        Ok(TriggerRecheckOutcome::Proceed)
    } else {
        Ok(TriggerRecheckOutcome::SkipOnResolution)
    }
}

/// Return true if any waiting trigger occurrence in `pending_trigger_batches`
/// originated from `source_object_id`.
pub(crate) fn has_waiting_trigger_for_source(
    input: &TriggersAdmissionInput,
    source_object_id: &str,
) -> bool {
    input.pending_trigger_batches.iter().any(|batch| {
        batch.groups.iter().any(|group| {
            group
                .items
                .iter()
                .any(|item| item.source_object_id.as_deref() == Some(source_object_id))
        })
    })
}

/// CR 704.5w / Saga final-chapter waiting-trigger guard: return true when a
/// Battle (0 defense) or Saga (final chapter) still has a waiting trigger
/// queued in `pending_trigger_batches` and must remain on the battlefield.
pub(crate) fn holds_battle_or_saga_from_sba(
    input: &TriggersAdmissionInput,
    source_object_id: &str,
) -> bool {
    input.pending_trigger_batches.iter().any(|batch| {
        batch.groups.iter().any(|group| {
            group.items.iter().any(|item| {
                item.source_object_id.as_deref() == Some(source_object_id)
                    && matches!(
                        item.trigger_family,
                        TriggerFamily::BattleZeroDefense | TriggerFamily::SagaFinalChapter
                    )
            })
        })
    })
}

/// Validate `referred_object_ids` on a delayed trigger against known live or
/// last-known-information (LKI) object IDs.
pub(crate) fn validate_referred_lki_entries(
    delay: &DelayedTriggerInput,
    known_lki_ids: &[String],
) -> io::Result<()> {
    for id in &delay.referred_object_ids {
        if id.is_empty() || !known_lki_ids.iter().any(|known| known == id) {
            return Err(malformed("state.delayed_triggers.referred_object_ids"));
        }
    }
    Ok(())
}

/// Validate controller membership and exact `source_object_id` /
/// `source_logical_object_id` incarnation matching before any mutation.
pub(crate) fn validate_sources_and_incarnations(
    input: &TriggersAdmissionInput,
    live_seats: &[String],
    live_objects: &[LiveObjectIncarnation],
) -> io::Result<()> {
    for (index, delay) in input.delayed_triggers.iter().enumerate() {
        let path = format!("state.delayed_triggers[{index}]");
        if !live_seats.is_empty() && !live_seats.iter().any(|s| s == &delay.controller) {
            return Err(malformed(&format!("{path}.controller")));
        }
        if let Some(source_id) = delay.source_object_id.as_deref() {
            let matched = live_objects.iter().find(|obj| obj.object_id == source_id);
            let Some(live_obj) = matched else {
                return Err(malformed(&format!("{path}.source_object_id")));
            };
            if live_obj.logical_object_id.as_deref() != delay.source_logical_object_id.as_deref() {
                return Err(malformed(&format!("{path}.source_logical_object_id")));
            }
        } else if delay.source_logical_object_id.is_some() {
            return Err(malformed(&format!("{path}.source_logical_object_id")));
        }
    }
    Ok(())
}

/// Return true if a delayed trigger is live, unexpired, and owned by a seat in `live_seats`.
fn is_delay_retained(
    delay: &DelayedTriggerInput,
    current_turn_sequence: u64,
    live_seats: &[String],
) -> bool {
    if !delay.active {
        return false;
    }
    if let Some(expires) = delay.expires_turn_sequence {
        if expires < current_turn_sequence {
            return false;
        }
    }
    if !live_seats.is_empty() && !live_seats.iter().any(|s| s == &delay.controller) {
        return false;
    }
    true
}

/// Check whether a typed `DelayClock` is due at `boundary` (mirroring
/// `rules-runtime::game::events::triggers::DelayClock::is_due`).
fn is_clock_due(scheduled: DelayClock, boundary: DelayClock) -> bool {
    match (scheduled, boundary) {
        (DelayClock::EndStep { turn }, DelayClock::EndStep { turn: actual }) => actual >= turn,
        (DelayClock::BeginningCombat { turn }, DelayClock::BeginningCombat { turn: actual })
        | (DelayClock::EndOfCombat { turn }, DelayClock::EndOfCombat { turn: actual }) => {
            actual >= turn
        }
        (
            DelayClock::Upkeep { turn, active },
            DelayClock::Upkeep {
                turn: actual,
                active: actual_active,
            },
        ) => active == actual_active && actual >= turn,
        (DelayClock::AnyUpkeep { turn }, DelayClock::Upkeep { turn: actual, .. }) => actual >= turn,
        _ => false,
    }
}

/// Remove inactive entries, expired entries (`expires_turn_sequence < current_turn_sequence`),
/// and departed-controller entries from `input.delayed_triggers`.
pub(crate) fn prune_inactive_and_expired(
    input: &mut TriggersAdmissionInput,
    current_turn_sequence: u64,
    live_seats: &[String],
) -> usize {
    let before = input.delayed_triggers.len();
    input
        .delayed_triggers
        .retain(|delay| is_delay_retained(delay, current_turn_sequence, live_seats));
    before - input.delayed_triggers.len()
}

/// Fire due `EndStep` / `Upkeep` delayed triggers: prunes inactive/expired/departed
/// entries first, returns fired occurrences, and removes one-shot (`once == true`)
/// triggers while keeping repeating (`once == false`) ones.
pub(crate) fn fire_due_delays(
    input: &mut TriggersAdmissionInput,
    boundary: DelayClock,
    current_turn_sequence: u64,
    live_seats: &[String],
) -> Vec<DelayedTriggerInput> {
    prune_inactive_and_expired(input, current_turn_sequence, live_seats);
    let mut fired = Vec::new();
    let mut retained = Vec::with_capacity(input.delayed_triggers.len());
    for delay in input.delayed_triggers.drain(..) {
        let due = matches!(delay.clock, DelayedTriggerClock::Native(clock) if is_clock_due(clock, boundary));
        if due {
            fired.push(delay.clone());
            if !delay.once {
                retained.push(delay);
            }
        } else {
            retained.push(delay);
        }
    }
    input.delayed_triggers = retained;
    fired
}

fn delayed_to_wire(delay: &DelayedTriggerInput) -> io::Result<DelayedTriggerWire<'_>> {
    let condition = RawValue::from_string(delay.condition_json.clone())
        .map_err(|_| malformed("state.delayed_triggers.condition"))?;
    let stack_template = RawValue::from_string(delay.stack_template_json.clone())
        .map_err(|_| malformed("state.delayed_triggers.stack_template"))?;
    Ok(DelayedTriggerWire {
        trigger_id: &delay.trigger_id,
        reference: &delay.reference,
        controller: &delay.controller,
        label: &delay.label,
        source_object_id: delay.source_object_id.as_deref(),
        event_kind: &delay.event_kind,
        condition,
        stack_template,
        source_logical_object_id: delay.source_logical_object_id.as_deref(),
        once: delay.once_explicit.then_some(delay.once),
        created_turn_sequence: delay
            .created_turn_sequence_explicit
            .then_some(delay.created_turn_sequence),
        expires_turn_sequence: delay.expires_turn_sequence,
        active: delay.active_explicit.then_some(delay.active),
        referred_object_ids: &delay.referred_object_ids,
        cause: delay.cause,
    })
}

fn batch_to_wire(batch: &PendingTriggerBatchInput) -> io::Result<PendingTriggerBatchWire<'_>> {
    let mut groups = Vec::with_capacity(batch.groups.len());
    for group in &batch.groups {
        let mut items = Vec::with_capacity(group.items.len());
        for item in &group.items {
            let wire = match &item.stock_payload_json {
                Some(raw_json) => PendingTriggerItemWire::Stock(
                    RawValue::from_string(raw_json.clone())
                        .map_err(|_| malformed("state.pending_trigger_batches.groups.items"))?,
                ),
                None => PendingTriggerItemWire::Legacy {
                    reference: &item.reference,
                    trigger_id: item.trigger_id.as_deref(),
                    label: item.label.as_deref(),
                },
            };
            items.push(wire);
        }
        groups.push(PendingTriggerGroupWire {
            controller: &group.controller,
            second_pass: group.second_pass,
            items,
        });
    }
    Ok(PendingTriggerBatchWire {
        batch_id: &batch.batch_id,
        reference: &batch.reference,
        apnap_order: &batch.apnap_order,
        groups,
        turn_sequence: batch.turn_sequence,
        priority_epoch: batch.priority_epoch,
        placement_started: batch.placement_started,
        schema_version: batch.schema_version,
    })
}

/// Validate all invariants and write `delayed_triggers` and
/// `pending_trigger_batches` onto `draft`.
///
/// Rollback-on-error: all validation and wire serialization happen before any
/// `draft.set` or `draft.remove` call, so any error leaves `draft` untouched.
pub(crate) fn apply_to_draft(
    input: &TriggersAdmissionInput,
    current_turn_sequence: u64,
    live_seats: &[String],
    live_objects: &[LiveObjectIncarnation],
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    validate_sources_and_incarnations(input, live_seats, live_objects)?;

    let retained_delays: Vec<&DelayedTriggerInput> = input
        .delayed_triggers
        .iter()
        .filter(|delay| is_delay_retained(delay, current_turn_sequence, live_seats))
        .collect();

    let mut delay_wires = Vec::with_capacity(retained_delays.len());
    for delay in retained_delays {
        delay_wires.push(delayed_to_wire(delay)?);
    }

    let mut batch_wires = Vec::with_capacity(input.pending_trigger_batches.len());
    for batch in &input.pending_trigger_batches {
        batch_wires.push(batch_to_wire(batch)?);
    }

    if delay_wires.is_empty() && !input.delayed_triggers_present {
        draft.remove(DELAYED_TRIGGERS_KEY)?;
    } else {
        draft.set(DELAYED_TRIGGERS_KEY, &delay_wires)?;
    }

    if batch_wires.is_empty() && !input.pending_batches_present {
        draft.remove(PENDING_TRIGGER_BATCHES_KEY)?;
    } else {
        draft.set(PENDING_TRIGGER_BATCHES_KEY, &batch_wires)?;
    }

    Ok(())
}

/// Re-decode `reopened` via `read_triggers` and confirm exact preservation of
/// retained `delayed_triggers` and `pending_trigger_batches`.
pub(crate) fn verify_round_trip(
    expected: &TriggersAdmissionInput,
    reopened: &VerifiedCheckpoint,
) -> io::Result<()> {
    let actual = read_triggers(reopened)?;
    if actual.delayed_triggers_present != expected.delayed_triggers_present
        || actual.delayed_triggers != expected.delayed_triggers
    {
        return Err(malformed("state.delayed_triggers"));
    }
    if actual.pending_batches_present != expected.pending_batches_present
        || actual.pending_trigger_batches != expected.pending_trigger_batches
    {
        return Err(malformed("state.pending_trigger_batches"));
    }
    Ok(())
}
