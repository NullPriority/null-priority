//! Lifetime rules for explicit priority consent and its committed opportunity journal.

use super::types::SchedulerEvent;
use super::{invalid_state, policies::PriorityWindowOutcome};
use crate::game::combat::CombatEvent;
use crate::game::events::{self, DamageTarget, Event, EventId, EventKind};
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::{
    ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, OfferId, Selection,
};
use crate::priority::yield_policy::{
    ChangeEpochs, Phase, Step, WindowTime, YieldConsent, YieldInvalidation, YieldMode,
    YieldStopStep, YieldWindow,
};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

const TURN_LIMIT: &str = "yield_expires_turn_sequence";
const STACK_LIMIT: &str = "yield_expire_on_stack_change";
const HAND_LIMIT: &str = "yield_expire_on_hand_change";
const BATTLEFIELD_LIMIT: &str = "yield_expire_on_battlefield_change";
const STOP_PHASE: &str = "yield_stop_phase";
const STOP_STEP: &str = "yield_stop_step";
const NOTE: &str = "yield_note";

pub(crate) const LIMIT_SLOTS: [&str; 7] = [
    TURN_LIMIT,
    STACK_LIMIT,
    HAND_LIMIT,
    BATTLEFIELD_LIMIT,
    STOP_PHASE,
    STOP_STEP,
    NOTE,
];

const STOP_PHASES: [&str; 5] = [
    "beginning",
    "precombat_main",
    "combat",
    "postcombat_main",
    "ending",
];

const STOP_STEPS: [&str; 13] = [
    "upkeep",
    "draw",
    "precombat_main",
    "beginning_combat",
    "declare_attackers",
    "declare_blockers",
    "first_strike_damage",
    "combat_damage",
    "either_combat_damage",
    "end_combat",
    "postcombat_main",
    "end",
    "cleanup",
];

fn optional(slot: &str, options: Vec<ChoiceValue>) -> ChoiceSlot {
    ChoiceSlot {
        id: slot.to_owned(),
        min: 0,
        max: 1,
        options,
    }
}

fn options<const N: usize>(ids: [&str; N]) -> Vec<ChoiceValue> {
    ids.into_iter()
        .map(|id| ChoiceValue::Option { id: id.to_owned() })
        .collect()
}

pub(crate) fn pass_slots(turn: u64) -> Vec<ChoiceSlot> {
    let mut slots = Vec::new();
    if let Some(minimum) = turn.checked_add(1) {
        slots.push(optional(
            TURN_LIMIT,
            vec![ChoiceValue::WideNumberRange {
                minimum,
                maximum: u64::MAX,
                suggested: Some(minimum),
            }],
        ));
    }
    for flag in [STACK_LIMIT, HAND_LIMIT, BATTLEFIELD_LIMIT] {
        slots.push(optional(flag, options(["yes", "no"])));
    }
    slots.push(optional(STOP_PHASE, options(STOP_PHASES)));
    slots.push(optional(STOP_STEP, options(STOP_STEPS)));
    slots.push(optional(NOTE, vec![ChoiceValue::NonEmptyText]));
    slots
}

fn invalid_terms(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

fn one<'a>(selection: &'a Selection, id: &str) -> Result<Option<&'a ChoiceValue>, Error> {
    let mut matches = selection.choices.iter().filter(|choice| choice.slot == id);
    let values = matches
        .next()
        .map_or(&[][..], |choice| choice.values.as_slice());
    if matches.next().is_some() || values.len() > 1 {
        return Err(invalid_terms("Yield controls require one value per slot"));
    }
    Ok(values.first())
}

fn option<'a>(selection: &'a Selection, slot: &str) -> Result<Option<&'a str>, Error> {
    match one(selection, slot)? {
        None => Ok(None),
        Some(ChoiceValue::Option { id }) => Ok(Some(id)),
        _ => Err(invalid_terms("Yield control requires an issued option")),
    }
}

fn flag(selection: &Selection, slot: &str) -> Result<bool, Error> {
    match option(selection, slot)? {
        None | Some("yes") => Ok(true),
        Some("no") => Ok(false),
        _ => Err(invalid_terms("Unrecognized yield limit")),
    }
}

fn time_label<T: serde::de::DeserializeOwned>(id: &str) -> Result<T, Error> {
    serde_json::from_value(serde_json::Value::String(id.to_owned()))
        .map_err(|_| invalid_terms("Unrecognized yield stop"))
}

pub(crate) fn decode_terms(
    selection: &Selection,
    mode: YieldMode,
    created_turn: u64,
) -> Result<Option<YieldLifetimeTerms>, Error> {
    if !selection
        .choices
        .iter()
        .any(|choice| LIMIT_SLOTS.contains(&choice.slot.as_str()) && !choice.values.is_empty())
    {
        return Ok(None);
    }
    if mode == YieldMode::None {
        return Err(invalid_terms("Yield limits require an active yield mode"));
    }
    let expires_turn_sequence = match one(selection, TURN_LIMIT)? {
        None => None,
        Some(ChoiceValue::WideNumber { value }) => Some(*value),
        _ => return Err(invalid_terms("Yield deadline requires a turn sequence")),
    };
    let stop_step = option(selection, STOP_STEP)?
        .map(|id| match id {
            "either_combat_damage" => Ok(YieldStopStep::EitherCombatDamage),
            _ => time_label(id).map(YieldStopStep::Exact),
        })
        .transpose()?;
    let stop_phase = option(selection, STOP_PHASE)?
        .map(time_label)
        .transpose()?
        .or_else(|| stop_step.map(stop_step_phase));
    let note = match one(selection, NOTE)? {
        None => String::new(),
        Some(ChoiceValue::Text { text }) if !text.trim().is_empty() => text.clone(),
        _ => return Err(invalid_terms("Yield note requires text")),
    };
    let terms = YieldLifetimeTerms {
        expires_turn_sequence,
        expires_on_stack_change: flag(selection, STACK_LIMIT)?,
        expires_on_hand_change: flag(selection, HAND_LIMIT)?,
        expires_on_battlefield_change: flag(selection, BATTLEFIELD_LIMIT)?,
        stop_phase,
        stop_step,
        note,
    };
    if !terms.validates_at(created_turn) {
        return Err(invalid_terms(
            "Yield deadline or stop does not match this window",
        ));
    }
    Ok(Some(terms))
}

/// An explicit native pass may set additional limits on a continuing consent.
/// The accepted policy itself retains these values, alongside its issued basis.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct YieldLifetimeTerms {
    pub expires_turn_sequence: Option<u64>,
    pub expires_on_stack_change: bool,
    pub expires_on_hand_change: bool,
    pub expires_on_battlefield_change: bool,
    pub stop_phase: Option<Phase>,
    pub stop_step: Option<YieldStopStep>,
    pub note: String,
}

impl YieldLifetimeTerms {
    pub(crate) fn validates_at(&self, created_turn: u64) -> bool {
        valid_boundaries(
            created_turn,
            self.expires_turn_sequence,
            self.stop_phase,
            self.stop_step,
        )
    }
}

fn valid_boundaries(
    created_turn: u64,
    expires_turn: Option<u64>,
    phase: Option<Phase>,
    step: Option<YieldStopStep>,
) -> bool {
    if expires_turn.is_some_and(|turn| turn <= created_turn) || phase == Some(Phase::Opening) {
        return false;
    }
    step.is_none_or(|step| {
        !matches!(step, YieldStopStep::Exact(Step::Opening | Step::Untap))
            && phase == Some(stop_step_phase(step))
    })
}

fn stop_step_phase(step: YieldStopStep) -> Phase {
    match step {
        YieldStopStep::Exact(step) => step.phase(),
        YieldStopStep::EitherCombatDamage => Phase::Combat,
    }
}

fn hand_or_library(zone: Zone) -> bool {
    matches!(zone, Zone::Hand | Zone::Library)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ActionChangeKind {
    Hand,
    Untap,
}

pub(crate) fn action_change(state: &State, event: &Event) -> Option<(SeatId, ActionChangeKind)> {
    match &event.kind {
        EventKind::ZoneChanged { .. } => {
            events::hand_change_owner(state, event.id).map(|owner| (owner, ActionChangeKind::Hand))
        }
        EventKind::TapChanged {
            before,
            tapped: false,
            ..
        } if before.zone == Zone::Battlefield => Some((before.controller, ActionChangeKind::Untap)),
        _ => None,
    }
}

fn battlefield_change(state: &State, kind: &EventKind) -> bool {
    match kind {
        EventKind::ZoneChanged {
            origin,
            destination,
            ..
        } => *origin == Zone::Battlefield || *destination == Zone::Battlefield,
        EventKind::TapChanged { before, .. } => before.zone == Zone::Battlefield,
        EventKind::ControlChanged { .. }
        | EventKind::AttachmentChanged { .. }
        | EventKind::PlayerAttachmentChanged { .. }
        | EventKind::RegenerationApplied { .. }
        | EventKind::UmbraArmorApplied { .. }
        | EventKind::TurnedFaceUp { .. }
        | EventKind::ObjectManifested { .. }
        | EventKind::LandPlayed { .. }
        | EventKind::TokensCreated { .. }
        | EventKind::SoulbondPaired { .. }
        | EventKind::RegenerationShieldCreated { .. }
        | EventKind::RegenerationSourceShieldCreated { .. }
        | EventKind::PermanentPhased { .. }
        | EventKind::PermanentTransformed { .. }
        | EventKind::BecameRenowned { .. }
        | EventKind::AttackerBecameBlocked { .. }
        | EventKind::CreatureKept { .. }
        | EventKind::PermanentKeptByType { .. }
        | EventKind::PermanentGoaded { .. }
        | EventKind::Mutated { .. }
        | EventKind::ClassLevelChanged { .. }
        | EventKind::RoomUnlocked { .. } => true,
        EventKind::CounterPlaced { subject, .. } | EventKind::CounterRemoved { subject, .. } => {
            state
                .object(*subject)
                .is_ok_and(|object| object.zone == Zone::Battlefield)
        }
        EventKind::Damage {
            target: DamageTarget::Object(_),
            dealt,
            ..
        } => *dealt > 0,
        _ => false,
    }
}

pub(crate) fn explicit_stop<A, T>(
    policy: &crate::priority::yield_policy::YieldPolicy<SeatId, A, T>,
    time: WindowTime,
) -> Option<YieldInvalidation> {
    if policy
        .expires_turn_sequence
        .is_some_and(|turn| time.turn.turn_sequence >= turn)
    {
        return Some(YieldInvalidation::TurnExpired);
    }
    let step = time.turn.step;
    let step_matches = match policy.stop_step {
        None => true,
        Some(YieldStopStep::Exact(expected)) => step == expected,
        Some(YieldStopStep::EitherCombatDamage) => {
            matches!(step, Step::FirstStrikeDamage | Step::CombatDamage)
        }
    };
    (policy.stop_phase == Some(step.phase()) && step_matches).then_some(YieldInvalidation::Phase)
}

/// The normal policy still checks its authority, phase, exact current stack,
/// action signature, and remaining land plays. Explicit terms only add limits
/// or narrow an epoch-only invalidation when the live signatures still match.
pub(crate) fn explicit_invalidation<A: Eq, T: Eq>(
    state: &State,
    consent: &YieldConsent<SeatId, DecisionId, A, T>,
    position: &YieldWindow<'_, SeatId, A, T>,
    meaningful: bool,
    is_public_change: impl Fn(&EventKind) -> bool,
    is_stack_change: impl Fn(&EventKind) -> bool,
) -> Option<YieldInvalidation> {
    let policy = consent.policy();
    if consent.validate_restored(position).is_err()
        || !valid_boundaries(
            policy.created_turn_sequence,
            policy.expires_turn_sequence,
            policy.stop_phase,
            policy.stop_step,
        )
    {
        return Some(YieldInvalidation::Authority);
    }
    let mut battlefield_changed = false;
    let mut hand_changed = false;
    let mut other_action_change = false;
    let mut other_public_change = false;
    for event in events::events_after(state, EventId(policy.created_event_sequence)) {
        let battlefield = battlefield_change(state, &event.kind);
        battlefield_changed |= battlefield;
        if let Some((owner, change)) = action_change(state, event)
            && owner == position.scope.seat
        {
            hand_changed |= change == ActionChangeKind::Hand;
            other_action_change |= change != ActionChangeKind::Hand;
        }
        let private_move = matches!(&event.kind, EventKind::ZoneChanged { origin, destination, .. }
            if hand_or_library(*origin) && hand_or_library(*destination));
        let empty_combat = match &event.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. }) => {
                attackers.is_empty()
            }
            EventKind::Combat(CombatEvent::BlockersDeclared { blockers, .. }) => {
                blockers.is_empty()
            }
            EventKind::Combat(CombatEvent::Ended {
                attackers,
                blockers,
            }) => *attackers == 0 && *blockers == 0,
            _ => false,
        };
        other_public_change |= is_public_change(&event.kind)
            && events::event_scope(event) == events::EventScope::Public
            && !private_move
            && !empty_combat
            && !(!policy.expires_on_battlefield_change && battlefield)
            && !(!policy.expires_on_stack_change && is_stack_change(&event.kind));
    }
    let epochs = ChangeEpochs {
        stack: if policy.expires_on_stack_change {
            position.epochs.stack
        } else {
            policy.created_stack_change_epoch
        },
        public: if other_public_change {
            position.epochs.public
        } else {
            policy.created_public_change_epoch
        },
        draw: if policy.expires_on_hand_change {
            position.epochs.draw
        } else {
            policy.created_draw_epoch
        },
        action: if !policy.expires_on_hand_change && hand_changed && !other_action_change {
            policy.created_action_change_epoch
        } else {
            position.epochs.action
        },
    };
    let current = YieldWindow {
        epochs,
        ..*position
    };
    let invalidation = policy.invalidation(&current, meaningful);
    match invalidation {
        Some(YieldInvalidation::Phase | YieldInvalidation::Stack | YieldInvalidation::Draw) => {
            invalidation
        }
        _ if policy.expires_on_hand_change && hand_changed => Some(YieldInvalidation::HandChange),
        _ if policy.expires_on_battlefield_change && battlefield_changed => {
            Some(YieldInvalidation::PublicChange)
        }
        _ => invalidation.or(meaningful.then_some(YieldInvalidation::ActionChange)),
    }
}

/// The committed record owns the opportunity. Its actor's catalog identifiers
/// are private diagnostics and never used to authorize a subsequent decision.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityOpportunityFacts {
    pub time: WindowTime,
    pub active_player: SeatId,
    pub meaningful_offers: Vec<OfferId>,
    pub action_signature: [u8; 32],
    pub stack_signature: [u8; 32],
}

/// Struct and vector encodings preserve the authority's existing typed order.
/// Private notes and offer choices are never copied to the journal or a view.
pub(crate) fn signature(value: &impl Serialize) -> Result<[u8; 32], Error> {
    let encoded = serde_json::to_vec(value)
        .map_err(|error| invalid_state(format!("Cannot encode the priority receipt: {error}")))?;
    digest(&SHA256, &encoded)
        .as_ref()
        .try_into()
        .map_err(|_| invalid_state("Invalid priority signature size"))
}

pub(crate) fn validate_opportunity_history(
    state: &State,
    current: WindowTime,
) -> Result<(), Error> {
    let mut previous_sequence = 0_u64;
    let mut previous_decision = None;
    let mut previous_time: Option<WindowTime> = None;
    for event in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat,
            sequence,
            outcome,
            decision,
            ref facts,
            ..
        }) = event.kind
        else {
            continue;
        };
        state.player(seat)?;
        if previous_sequence.checked_add(1) != Some(sequence)
            || (outcome == PriorityWindowOutcome::Issued) != decision.is_some()
            || decision.is_some_and(|id| previous_decision.is_some_and(|before| before >= id))
        {
            return Err(invalid_state(
                "Priority opportunity history is out of order",
            ));
        }
        previous_sequence = sequence;
        if decision.is_some() {
            previous_decision = decision;
        }
        if let Some(facts) = facts {
            validate_opportunity_facts(state, event.id, sequence, facts, previous_time, current)?;
            previous_time = Some(facts.time);
        } else if previous_time.is_some() {
            return Err(invalid_state(
                "Priority opportunity history lost its scoped facts",
            ));
        }
    }
    if previous_sequence != current.opportunity_sequence {
        return Err(invalid_state(
            "Priority opportunity cursor disagrees with history",
        ));
    }
    Ok(())
}

fn validate_opportunity_facts(
    state: &State,
    event: EventId,
    sequence: u64,
    facts: &PriorityOpportunityFacts,
    previous_time: Option<WindowTime>,
    current: WindowTime,
) -> Result<(), Error> {
    state.player(facts.active_player)?;
    let time = facts.time;
    let stamped = events::event_time(state, event)
        .ok_or_else(|| invalid_state("Priority opportunity lacks its event time"))?;
    let stamped_step =
        super::policies::policy_step(stamped.step, time.turn.step == Step::FirstStrikeDamage);
    if time.turn.step != stamped_step
        || (
            time.revision,
            time.turn.turn_sequence,
            time.turn.step_occurrence,
            Some(facts.active_player),
        ) != (
            stamped.revision,
            stamped.turn_sequence,
            stamped.step_occurrence,
            stamped.active_player,
        )
        || time.event_sequence.checked_add(1) != Some(event.0)
        || time.opportunity_sequence != sequence
        || time.revision > current.revision
        || time.priority_epoch > current.priority_epoch
        || time.turn.turn_sequence > current.turn.turn_sequence
        || time.turn.step_occurrence > current.turn.step_occurrence
        || previous_time.is_some_and(|before| {
            before.revision > time.revision
                || before.priority_epoch > time.priority_epoch
                || before.turn.turn_sequence > time.turn.turn_sequence
                || before.turn.step_occurrence > time.turn.step_occurrence
        })
    {
        return Err(invalid_state(
            "Priority opportunity facts are no longer bound to the window",
        ));
    }
    let distinct: BTreeSet<_> = facts.meaningful_offers.iter().collect();
    if distinct.len() != facts.meaningful_offers.len() {
        return Err(invalid_state("Priority opportunity repeats an offer"));
    }
    Ok(())
}
