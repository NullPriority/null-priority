//! Match-owned settings and the ordinary Game's priority-window adapter.

use super::choices::decision_for;
use super::execution::Work;
use super::types::{PendingKind, SchedulerEvent, StackEntry};
use super::yield_lifetime::{self, PriorityOpportunityFacts};
use super::{increment, invalid_state, issue, live, record, stack, turn};
use crate::game::artifacts::{AbilityKind, ActivationResult, Catalog};
use crate::game::events::{self, EventId, EventKind};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, OfferId, Selection,
};
use crate::priority::window::{
    self, Disposition, HoldSettings, HoldStop, ManualMain, NextTurn, OfferFact, OfferMeaning,
    PassTurn, SeatStops, WindowBoundary, WindowFacts, WindowPolicies, WindowRules, YieldInput,
};
use crate::priority::yield_policy::{
    ChangeEpochs, ControlScope, OpenGrant, Step, TurnClock, WindowTime, YieldConsent, YieldExpiry,
    YieldMode, YieldWindow,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityHoldView {
    pub preserve_empty: bool,
    pub steps: Vec<HoldStop>,
    pub seat_steps: Vec<SeatStops<SeatId>>,
    pub resume_turn_after: Option<u64>,
    pub concede_on_return: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityEdit {
    pub expected_policy_revision: u64,
    pub request_id: String,
    pub holds: PriorityHoldView,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityBoundary {
    pub state_revision: u64,
    pub turn_sequence: u64,
    pub decision_id: Option<DecisionId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriorityStatus {
    pub enabled: bool,
    pub seat: SeatId,
    pub policy_revision: u64,
    pub request_id: Option<String>,
    pub applies_after: PriorityBoundary,
    pub holds: Option<PriorityHoldView>,
    pub auto_pass_empty: bool,
    pub manual_active_main: bool,
}

pub type PriorityEditReceipt = PriorityStatus;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct OfferKey {
    action: Action,
    choices: Vec<ChoiceSlot>,
}

impl From<&Offer> for OfferKey {
    fn from(offer: &Offer) -> Self {
        Self {
            action: offer.action.clone(),
            choices: offer.choices.clone(),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct StackKey {
    id: StackId,
    object: super::types::StackObject,
}

type Consent = YieldConsent<SeatId, DecisionId, Vec<OfferKey>, Vec<StackKey>>;
type Holds = HoldSettings<SeatId, OfferKey>;

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct SeatControls {
    holds: Option<Holds>,
    accepted: Option<(PriorityEdit, PriorityEditReceipt)>,
    #[serde(skip_serializing_if = "zero_revision")]
    revision_floor: u64,
    yielded: Option<Consent>,
    #[serde(skip_serializing_if = "Option::is_none")]
    yield_acceptance: Option<EventId>,
    draws: u64,
    action_changes: u64,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(crate) struct PriorityControls {
    opportunity_sequence: u64,
    stack_epoch: u64,
    public_epoch: u64,
    last_event: EventId,
    seats: BTreeMap<SeatId, SeatControls>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PriorityWindowOutcome {
    Issued,
    AutoEmpty,
    Yield,
    Waiver,
    Concede,
}

fn status_boundary(state: &State, seat: SeatId) -> PriorityBoundary {
    PriorityBoundary {
        state_revision: state.revision(),
        turn_sequence: turn(state).number,
        decision_id: state
            .scheduler
            .pending
            .as_ref()
            .filter(|decision| decision.actor == seat)
            .map(|decision| decision.id),
    }
}

fn scope_at(seat: SeatId, timeline_generation: u64) -> ControlScope<SeatId> {
    // Ordinary native matches pin one authenticated occupant per seat.
    ControlScope {
        seat,
        actor: seat,
        timeline_generation,
        occupant_generation: 0,
        control_generation: 0,
    }
}

fn scope(state: &State, seat: SeatId) -> ControlScope<SeatId> {
    scope_at(seat, state.scheduler.timeline_generation)
}

fn zero_revision(value: &u64) -> bool {
    *value == 0
}

fn window_rules(state: &State) -> WindowRules {
    let established = state.rules_profile().edition()
        == crate::game::rules_profile::RulesEdition::Established;
    let config = state.config();
    WindowRules {
        auto_pass_empty: established || config.auto_pass_empty_priority.unwrap_or(true),
        manual_main: if established || config.manual_active_main_phase.unwrap_or(false) {
            ManualMain::Hold
        } else {
            ManualMain::Disabled
        },
    }
}

pub(crate) fn priority_auto_pass_empty(state: &State) -> bool {
    state.config().priority_controls && window_rules(state).auto_pass_empty
}

#[derive(Clone, Debug, Serialize)]
pub(crate) struct ActiveYieldView {
    mode: YieldMode,
    #[serde(skip_serializing_if = "Option::is_none")]
    expires_turn_sequence: Option<String>,
    expires_on_stack_change: bool,
    expires_on_hand_change: bool,
    expires_on_battlefield_change: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    stop_phase: Option<crate::priority::yield_policy::Phase>,
    #[serde(skip_serializing_if = "Option::is_none")]
    stop_step: Option<crate::priority::yield_policy::YieldStopStep>,
    note: String,
}

pub(crate) fn active_yield_for_seat(state: &State, seat: SeatId) -> Option<ActiveYieldView> {
    if state.result().is_some() || !live(state, seat) || !checks_native_lifetimes(state) {
        return None;
    }
    let controls = state.scheduler.priority_controls.as_ref()?.seats.get(&seat)?;
    controls.yield_acceptance?;
    let policy = controls.yielded.as_ref()?.policy();
    Some(ActiveYieldView {
        mode: policy.mode,
        expires_turn_sequence: policy.expires_turn_sequence.map(|turn| turn.to_string()),
        expires_on_stack_change: policy.expires_on_stack_change,
        expires_on_hand_change: policy.expires_on_hand_change,
        expires_on_battlefield_change: policy.expires_on_battlefield_change,
        stop_phase: policy.stop_phase,
        stop_step: policy.stop_step,
        note: policy.note.clone(),
    })
}

pub(crate) fn manual_active_main(state: &State, seat: SeatId) -> bool {
    window_rules(state).manual_main != ManualMain::Disabled
        && turn(state).active == seat
        && clock_step(state).main_phase()
        && stack(state).is_empty()
}

pub(crate) fn priority_status(state: &State, seat: SeatId) -> Result<PriorityStatus, Error> {
    if !live(state, seat) {
        return Err(Error::new(
            ErrorCode::ForeignPilot,
            "Priority settings require a live seat",
        ));
    }
    let policy = state
        .scheduler
        .priority_controls
        .as_ref()
        .and_then(|controls| controls.seats.get(&seat));
    if let Some((_, receipt)) = policy.and_then(|policy| policy.accepted.as_ref()) {
        return Ok(receipt.clone());
    }
    let enabled = state.config().priority_controls;
    Ok(PriorityStatus {
        enabled,
        seat,
        policy_revision: policy.map_or(0, |policy| policy.revision_floor),
        request_id: None,
        applies_after: status_boundary(state, seat),
        holds: policy
            .and_then(|policy| policy.holds.as_ref())
            .map(view_holds),
        auto_pass_empty: enabled && window_rules(state).auto_pass_empty,
        manual_active_main: enabled && manual_active_main(state, seat),
    })
}

fn view_holds(holds: &Holds) -> PriorityHoldView {
    PriorityHoldView {
        preserve_empty: holds.preserve_empty,
        steps: holds.stops.clone(),
        seat_steps: holds.seat_stops.clone(),
        resume_turn_after: holds.pass_turn.as_ref().map(|pass| pass.resume_after_turn),
        concede_on_return: holds
            .pass_turn
            .as_ref()
            .is_some_and(|pass| pass.concede_on_return),
    }
}

/// Rebase trusted match-control lineage without resolving or reissuing a
/// gameplay choice. The outer match owner rotates the transport grants.
pub(crate) fn fork_timeline(state: &mut State, epoch: u64) -> Result<(), Error> {
    if epoch == 0 || epoch == state.scheduler.timeline_generation {
        return Err(Error::new(
            ErrorCode::StaleRevision,
            "Expected a fresh native timeline",
        ));
    }
    state.scheduler.timeline_generation = epoch;
    if let Some(controls) = state.scheduler.priority_controls.as_mut() {
        for (&seat, policy) in &mut controls.seats {
            clear_yield(policy);
            if let Some((_, receipt)) = policy.accepted.take() {
                policy.revision_floor = policy.revision_floor.max(receipt.policy_revision);
            }
            if let Some(holds) = &mut policy.holds {
                holds.scope = scope_at(seat, epoch);
                holds.pass_turn = None;
            }
        }
    }
    if let Some(pending) = &mut state.scheduler.pending
        && let Some(grant) = &mut pending.priority_grant
    {
        grant.scope = scope_at(pending.actor, epoch);
    }
    Ok(())
}
pub(crate) fn edit_priority(
    state: &mut State,
    seat: SeatId,
    edit: &PriorityEdit,
) -> Result<PriorityEditReceipt, Error> {
    let current = priority_status(state, seat)?;
    if !current.enabled || state.result().is_some() {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Priority controls unavailable for this match",
        ));
    }
    if edit.request_id.len() != 32
        || !edit
            .request_id
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Invalid priority settings request ID",
        ));
    }
    let old = state
        .scheduler
        .priority_controls
        .as_ref()
        .and_then(|controls| controls.seats.get(&seat));
    if let Some((accepted, receipt)) = old.and_then(|old| old.accepted.as_ref())
        && accepted.request_id == edit.request_id
    {
        return if accepted == edit {
            Ok(receipt.clone())
        } else {
            Err(Error::new(
                ErrorCode::StaleRevision,
                "Priority settings request was reused",
            ))
        };
    }
    if edit.expected_policy_revision != current.policy_revision {
        return Err(Error::new(
            ErrorCode::StaleRevision,
            "Priority settings changed",
        ));
    }
    let turn_number = turn(state).number;
    if edit
        .holds
        .seat_steps
        .iter()
        .any(|row| state.player(row.active_seat).is_err())
        || edit.holds.concede_on_return && edit.holds.resume_turn_after.is_none()
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Invalid priority hold scope",
        ));
    }
    let old_pass = old
        .and_then(|old| old.holds.as_ref())
        .and_then(|holds| holds.pass_turn.as_ref());
    let holds = Holds {
        scope: scope(state, seat),
        preserve_empty: edit.holds.preserve_empty,
        stops: edit.holds.steps.clone(),
        seat_stops: edit.holds.seat_steps.clone(),
        pass_turn: edit.holds.resume_turn_after.map(|after| PassTurn {
            resume_after_turn: after,
            concede_on_return: edit.holds.concede_on_return,
            activation_waiver: old_pass
                .filter(|old| {
                    old.resume_after_turn == after
                        && old.concede_on_return == edit.holds.concede_on_return
                })
                .and_then(|old| old.activation_waiver.as_ref())
                .filter(|waiver| waiver.turn_sequence == turn_number)
                .cloned(),
        }),
    };
    if holds.pass_turn.as_ref().is_some_and(|pass| {
        pass.concede_on_return
            && pass.resume_after_turn != turn_number
            && !old_pass.is_some_and(|old| {
                old.concede_on_return && old.resume_after_turn == pass.resume_after_turn
            })
    }) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Deferred concession starts on the current turn",
        ));
    }
    window::validate_holds(&holds, turn_number)
        .map_err(|_| Error::new(ErrorCode::InvalidSelection, "Invalid priority stops"))?;
    let receipt = PriorityStatus {
        applies_after: status_boundary(state, seat),
        policy_revision: increment(
            current.policy_revision,
            "Priority settings revisions exhausted",
        )?,
        request_id: Some(edit.request_id.clone()),
        holds: Some(edit.holds.clone()),
        manual_active_main: manual_active_main(state, seat),
        ..current
    };
    record(
        state,
        SchedulerEvent::PriorityControlEdited {
            seat,
            receipt: receipt.clone(),
        },
    )?;
    let seat = state
        .scheduler
        .priority_controls
        .get_or_insert_with(PriorityControls::default)
        .seats
        .entry(seat)
        .or_default();
    seat.holds = Some(holds);
    seat.accepted = Some((edit.clone(), receipt.clone()));
    Ok(receipt)
}

pub(super) fn clock_step(state: &State) -> Step {
    let step = turn(state).step;
    let first_strike = step == super::Step::CombatDamage
        && crate::game::combat::in_first_strike_step(state);
    policy_step(step, first_strike)
}

pub(super) fn policy_step(step: super::Step, first_strike: bool) -> Step {
    use super::Step as Actual;
    match step {
        Actual::Opening => Step::Opening,
        Actual::Untap => Step::Untap,
        Actual::Upkeep => Step::Upkeep,
        Actual::Draw => Step::Draw,
        Actual::PrecombatMain => Step::PrecombatMain,
        Actual::BeginningCombat => Step::BeginningCombat,
        Actual::DeclareAttackers => Step::DeclareAttackers,
        Actual::DeclareBlockers => Step::DeclareBlockers,
        Actual::CombatDamage if first_strike => {
            Step::FirstStrikeDamage
        }
        Actual::CombatDamage => Step::CombatDamage,
        Actual::EndCombat => Step::EndCombat,
        Actual::PostcombatMain => Step::PostcombatMain,
        Actual::End => Step::End,
        Actual::Cleanup => Step::Cleanup,
    }
}

pub(super) fn note_step(state: &mut State) -> Result<(), Error> {
    state.scheduler.step_occurrence =
        increment(state.scheduler.step_occurrence, "Step occurrence exhausted")?;
    Ok(())
}

pub(super) fn note_new_round(state: &mut State) -> Result<(), Error> {
    state.scheduler.priority_epoch =
        increment(state.scheduler.priority_epoch, "Priority epoch exhausted")?;
    Ok(())
}

pub(crate) fn priority_window_clock(state: &State) -> WindowTime {
    WindowTime {
        revision: state.revision(),
        event_sequence: events::tail(state).0,
        opportunity_sequence: state
            .scheduler
            .priority_controls
            .as_ref()
            .map_or(0, |value| value.opportunity_sequence),
        turn: TurnClock {
            turn_sequence: turn(state).number,
            step_occurrence: state.scheduler.step_occurrence,
            step: clock_step(state),
        },
        priority_epoch: state.scheduler.priority_epoch,
    }
}
fn checks_native_lifetimes(state: &State) -> bool {
    state.rules_profile().edition() == crate::game::rules_profile::RulesEdition::StateAuthority
}

fn changes_stack(kind: &EventKind) -> bool {
    matches!(
        kind,
        EventKind::Scheduler(
            SchedulerEvent::StackAdded { .. }
                | SchedulerEvent::StackResolved { .. }
                | SchedulerEvent::StackFizzled { .. }
                | SchedulerEvent::StackCountered { .. }
                | SchedulerEvent::StackRemovedByEffect { .. }
                | SchedulerEvent::StackTriggerConditionFailed { .. }
        )
    )
}

fn refreshes_public_epoch(kind: &EventKind) -> bool {
    !matches!(
        kind,
        EventKind::CardDrawn { .. }
        | EventKind::TargetsAnnounced { .. }
        | EventKind::Scheduler(
            SchedulerEvent::PriorityPassed { .. }
                | SchedulerEvent::PriorityOpportunity { .. }
                | SchedulerEvent::PriorityControlEdited { .. }
                | SchedulerEvent::PriorityYieldAccepted { .. }
                | SchedulerEvent::StepBegan { .. }
                | SchedulerEvent::TurnBegan { .. }
                | SchedulerEvent::DiscoverShuffledTarget { .. }
                | SchedulerEvent::DiscoverScan { .. }
                | SchedulerEvent::CascadeScan { .. }
                | SchedulerEvent::CascadeGrantsLocked { .. }
                | SchedulerEvent::CascadeFinished { .. }
                | SchedulerEvent::DiscoverDeclined { .. }
                | SchedulerEvent::CreatedTokenGroupCleanup { .. }
                | SchedulerEvent::DrawOfferAnswered { .. }
                | SchedulerEvent::DrawOfferStage { .. }
                | SchedulerEvent::ReanimationDepartureRegistered { .. }
                | SchedulerEvent::PublicDrawCountSealed { .. }
                | SchedulerEvent::TurnAgendaInitialized { .. }
                | SchedulerEvent::TurnEntryBegan { .. }
                | SchedulerEvent::TurnDepartureReconciled { .. }
                | SchedulerEvent::BeginningPhaseAdvanced { .. }
                | SchedulerEvent::ExtraCombatAdvanced { .. }
                | SchedulerEvent::TriggerDeclared { .. }
            | SchedulerEvent::AwakenCopyDeclared { .. }
            | SchedulerEvent::StackExileCopyDeclared { .. }
            | SchedulerEvent::OriginalSpellChoices { .. }
            | SchedulerEvent::CopiedSpellChoices { .. }
            | SchedulerEvent::TriggerCopyDeclared { .. }
            | SchedulerEvent::WardObserved { .. }
            | SchedulerEvent::WardAnswered { .. }
                | SchedulerEvent::StackConcluded { .. }
                | SchedulerEvent::RetargetPaymentDeclined { .. } | SchedulerEvent::SpellTargetChanged { .. } | SchedulerEvent::StackSingleTargetChanged { .. } | SchedulerEvent::StackTargetsChanged { .. } | SchedulerEvent::SpellPlaced { .. }
                | SchedulerEvent::PreparedCopyMade { .. } | SchedulerEvent::CipherCopyMade { .. }
                | SchedulerEvent::HarmonizeCostLocked { .. }
                | SchedulerEvent::CommanderFlashbackLocked { .. }
                | SchedulerEvent::ResolutionCastCommitted { .. }
            | SchedulerEvent::RunestoneLandPlayed { .. }
            | SchedulerEvent::RunestoneClosed { .. }
            | SchedulerEvent::TopLibraryCastOpened { .. }
            | SchedulerEvent::TopLibraryCastClosed { .. }
            | SchedulerEvent::TopLibraryOpponentChosen { .. }
            | SchedulerEvent::TopLibraryCardExcluded { .. }
                | SchedulerEvent::StackNoteAuthored { .. }
                | SchedulerEvent::LandEntryAccepted { .. }

                | SchedulerEvent::EnergyChoicePaid { .. }
                | SchedulerEvent::CastLifeReply { .. }
                | SchedulerEvent::PublicCardChosen { .. }
                | SchedulerEvent::CreatureSubtypeChosen { .. }
                | SchedulerEvent::PermanentSpared { .. }
                | SchedulerEvent::EnteringAttackChosen { .. }
                | SchedulerEvent::HandSurplusChosen { .. }
                | SchedulerEvent::CollectiveDamageReply { .. }
                | SchedulerEvent::EffectChoiceAccepted { .. }
                | SchedulerEvent::EffectObjectsAccepted { .. }
                | SchedulerEvent::LibrarySearchPlacementAccepted { .. }
        )
    )
}

// Read only newly committed rules events, never a history prefix. Cursor and
// changes are rolled back with State if this command fails to settle.
fn refresh_epochs(state: &mut State) -> Result<(), Error> {
    let mut controls = state.scheduler.priority_controls.take().unwrap_or_default();
    let current = checks_native_lifetimes(state);
    for row in events::events_after(state, controls.last_event) {
        if changes_stack(&row.kind) {
            controls.stack_epoch = increment(controls.stack_epoch, "Stack change epoch exhausted")?;
        }
        if let EventKind::CardDrawn { seat, .. } = row.kind
            && (!current || live(state, seat))
        {
            let player = controls.seats.entry(seat).or_default();
            player.draws = increment(player.draws, "Draw change epoch exhausted")?;
        }
        if refreshes_public_epoch(&row.kind) {
            controls.public_epoch = increment(controls.public_epoch, "Public change epoch exhausted")?;
        }
        if current && let Some((owner, _)) = yield_lifetime::action_change(state, row)
            && live(state, owner)
        {
            let player = controls.seats.entry(owner).or_default();
            player.action_changes = increment(player.action_changes, "Pilot action epoch exhausted")?;
        }
        controls.last_event = row.id;
    }
    state.scheduler.priority_controls = Some(controls);
    Ok(())
}

fn uses_stack(ability: &crate::game::artifacts::AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.result == ActivationResult::Stack)
}

fn waivable_activation(catalog: &Catalog, offer: &Offer) -> bool {
    matches!(&offer.action, Action::Activate { ability, .. }
        if catalog.ability(ability).is_some_and(uses_stack))
}

fn classify(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    offer: &Offer,
) -> Result<OfferMeaning<OfferKey>, Error> {
    Ok(match &offer.action {
        Action::Pass => OfferMeaning::Pass,
        Action::Concede => OfferMeaning::Concede,
        Action::Activate { ability, .. } => {
            let Some(ability) = catalog.ability(ability) else {
                return Ok(OfferMeaning::Unknown);
            };
            if uses_stack(ability) {
                OfferMeaning::WaivableActivation(OfferKey::from(offer))
            } else if catalog.schema_version() >= 4
                && crate::game::actions::can_ignore_ordinary_mana(state, catalog, actor, offer)?
            {
                OfferMeaning::OrdinaryMana
            } else {
                OfferMeaning::Meaningful
            }
        }
        _ => OfferMeaning::Meaningful,
    })
}

fn offer_facts(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    offers: &[Offer],
) -> Result<Vec<OfferFact<OfferId, OfferKey>>, Error> {
    offers
        .iter()
        .map(|offer| {
            Ok(OfferFact {
                id: offer.id,
                meaning: classify(state, catalog, actor, offer)?,
            })
        })
        .collect()
}

fn action_stamp(offers: &[Offer], facts: &[OfferFact<OfferId, OfferKey>]) -> Vec<OfferKey> {
    // The facts are derived from this exact ordered issued catalog.
    offers
        .iter()
        .zip(facts)
        .filter(|(_, fact)| {
            !matches!(
                fact.meaning,
                OfferMeaning::Pass | OfferMeaning::Concede | OfferMeaning::OrdinaryMana
            )
        })
        .map(|(offer, _)| OfferKey::from(offer))
        .collect()
}
fn stack_stamp(entries: &[StackEntry]) -> Vec<StackKey> {
    entries
        .iter()
        .map(|entry| StackKey {
            id: entry.id,
            object: entry.object.clone(),
        })
        .collect()
}

fn yield_window<'a>(
    state: &State,
    actor: SeatId,
    actions: &'a Vec<OfferKey>,
    stack: &'a Vec<StackKey>,
) -> Result<YieldWindow<'a, SeatId, Vec<OfferKey>, Vec<StackKey>>, Error> {
    let controls = state.scheduler.priority_controls.as_ref();
    let seat = controls.and_then(|controls| controls.seats.get(&actor));
    Ok(YieldWindow {
        scope: scope(state, actor),
        time: priority_window_clock(state),
        active_player: Some(turn(state).active),
        holder_on_active_turn: turn(state).active == actor,
        epochs: ChangeEpochs {
            stack: controls.map_or(0, |value| value.stack_epoch),
            public: controls.map_or(0, |value| value.public_epoch),
            draw: seat.map_or(0, |seat| seat.draws),
            action: seat.map_or(0, |seat| seat.action_changes),
        },
        land_plays_remaining: usize::try_from(state.player(actor)?.land_plays_remaining)
            .map_err(invalid_state)?,
        action_signature: actions,
        stack_signature: stack,
    })
}

pub(super) fn open_priority(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
) -> Result<Work, Error> {
    if !state.config().priority_controls {
        return Ok(Work::Issue(actor, PendingKind::Priority));
    }
    if state.scheduler.pending.is_some()
        || events::has_waiting_triggers(state)
        || turn(state).priority != Some(actor)
    {
        return Err(invalid_state(
            "Only a settled priority window may run its policy",
        ));
    }
    refresh_epochs(state)?;
    let decision = super::types::PendingDecision {
        id: DecisionId(increment(
            state.scheduler.next_decision,
            "Decision ID exhausted",
        )?),
        issued_revision: Some(state.revision()),
        actor,
        kind: PendingKind::Priority,
        priority_grant: None,
    };
    let offered = decision_for(catalog, state, &decision)?.offers;
    let facts = offer_facts(state, catalog, actor, &offered)?;
    let signature = action_stamp(&offered, &facts);
    let stack = stack_stamp(stack(state));
    let [members, active] = [[actor], [turn(state).active]];
    let next = super::turn::following_turn_for_holds(state)?;
    let next_turn = match next {
        Some(_) => NextTurn::Known(next.as_slice()),
        None => NextTurn::Uncertain,
    };
    let position = yield_window(state, actor, &signature, &stack)?;
    let seat = state
        .scheduler
        .priority_controls
        .as_ref()
        .and_then(|controls| controls.seats.get(&actor));
    let meaningful_offers = facts.iter().filter_map(|fact| {
        (!matches!(fact.meaning, OfferMeaning::Pass | OfferMeaning::Concede | OfferMeaning::OrdinaryMana))
            .then_some(fact.id)
    }).collect::<Vec<_>>();
    let yielded = match seat.and_then(|seat| seat.yielded.as_ref()) {
        Some(consent) if seat.is_some_and(|seat| seat.yield_acceptance.is_some()) => {
            let stop = yield_lifetime::explicit_stop(consent.policy(), position.time);
            YieldInput::CheckedNative {
                consent,
                stop: stop.is_some(),
                invalidation: stop.or_else(|| {
                    yield_lifetime::explicit_invalidation(
                        state, consent, &position, !meaningful_offers.is_empty(),
                        refreshes_public_epoch, changes_stack,
                    )
                }),
            }
        }
        Some(consent) => YieldInput::Current(consent),
        None => YieldInput::None,
    };
    let plan = window::plan_window(
        &WindowFacts {
            boundary: WindowBoundary::Ready { members: &members },
            position,
            active_turn_members: &active,
            next_turn,
            stack_waiting: !stack.is_empty(),
            offers: &facts,
        },
        WindowPolicies {
            rules: window_rules(state),
            holds: seat.and_then(|seat| seat.holds.as_ref()),
            yielded,
        },
    )
    .map_err(|error| invalid_state(format!("Invalid priority policy window: {error:?}")))?;
    {
        let controls = state
            .scheduler
            .priority_controls
            .as_mut()
            .ok_or_else(|| invalid_state("Priority controls missing"))?;
        controls.opportunity_sequence = increment(
            controls.opportunity_sequence,
            "Priority opportunity exhausted",
        )?;
        if plan.yield_invalidation.is_some() {
            clear_yield(controls.seats.entry(actor).or_default());
        }
    }
    let (outcome, decision_id) = match plan.outcome {
        Disposition::Issue(_) => {
            issue(state, actor, PendingKind::Priority)?;
            (PriorityWindowOutcome::Issued, Some(decision.id))
        }
        Disposition::AutoEmpty => (PriorityWindowOutcome::AutoEmpty, None),
        Disposition::ConsentedYield => (PriorityWindowOutcome::Yield, None),
        Disposition::WaivedActivations => (PriorityWindowOutcome::Waiver, None),
        Disposition::DeferredConcession => (PriorityWindowOutcome::Concede, None),
        Disposition::KeepDecision(_) => {
            return Err(invalid_state("Ready priority unexpectedly kept a grant"));
        }
    };
    let time = priority_window_clock(state);
    let opportunity = time.opportunity_sequence;
    let facts = if checks_native_lifetimes(state) {
        Some(PriorityOpportunityFacts {
            time,
            active_player: active[0],
            meaningful_offers,
            action_signature: yield_lifetime::signature(&signature)?,
            stack_signature: yield_lifetime::signature(&stack)?,
        })
    } else {
        None
    };
    record(
        state,
        SchedulerEvent::PriorityOpportunity {
            seat: actor,
            sequence: opportunity,
            outcome,
            decision: decision_id,
            yield_invalidation: plan.yield_invalidation,
            facts,
        },
    )?;
    if let Some(decision) = decision_id {
        let grant = OpenGrant {
            scope: scope(state, actor),
            decision,
            active_player: Some(turn(state).active),
            issued_at: priority_window_clock(state),
        };
        state
            .scheduler
            .pending
            .as_mut()
            .ok_or_else(|| invalid_state("Issued priority decision vanished"))?
            .priority_grant = Some(grant);
        return Ok(Work::Done);
    }
    if outcome == PriorityWindowOutcome::Concede {
        return super::execution::concede_at_priority(catalog, state, actor);
    }
    super::execution::pass(catalog, state, actor, true, None)
}

pub(super) fn append_pass_choices(
    state: &State,
    catalog: &Catalog,
    _actor: SeatId,
    offers: &mut [Offer],
) {
    if !state.config().priority_controls {
        return;
    }
    let mut slots = vec![ChoiceSlot {
        id: "yield".into(),
        min: 0,
        max: 1,
        options: [
            "none",
            "until_public_change",
            "until_my_turn",
            "auto_if_no_response",
        ]
        .into_iter()
        .map(option)
        .collect(),
    }];
    let possible: Vec<_> = offers
        .iter()
        .filter(|offer| waivable_activation(catalog, offer))
        .map(|offer| option(offer.id.0.to_string()))
        .collect();
    if !possible.is_empty() {
        slots.push(ChoiceSlot {
            id: "ignored_activation_ids".into(),
            min: 0,
            max: possible.len().min(64) as u16,
            options: possible,
        });
        slots.push(ChoiceSlot {
            id: "pass_turn_sequence".into(),
            min: 0,
            max: 1,
            options: vec![option(turn(state).number.to_string())],
        });
    }
    if checks_native_lifetimes(state) {
        slots.extend(yield_lifetime::pass_slots(turn(state).number));
    }
    if let Some(pass) = offers.iter_mut().find(|offer| offer.action == Action::Pass) {
        pass.choices.extend(slots);
    }
}

fn option(id: impl Into<String>) -> ChoiceValue {
    ChoiceValue::Option { id: id.into() }
}

fn selected_options<'a>(selection: &'a Selection, slot: &str) -> Result<Vec<&'a str>, Error> {
    selection
        .choices
        .iter()
        .find(|choice| choice.slot == slot)
        .into_iter()
        .flat_map(|choice| &choice.values)
        .map(|value| match value {
            ChoiceValue::Option { id } => Ok(id.as_str()),
            _ => Err(Error::new(
                ErrorCode::InvalidSelection,
                "Expected a priority option",
            )),
        })
        .collect()
}

pub(super) struct YieldAcceptance {
    decision: DecisionId,
    policy_hash: [u8; 32],
}

pub(super) fn record_yield_acceptance(
    state: &mut State,
    seat: SeatId,
    passed: EventId,
    acceptance: YieldAcceptance,
) -> Result<(), Error> {
    let event = events::emit_caused(
        state, passed,
        EventKind::Scheduler(SchedulerEvent::PriorityYieldAccepted {
            seat,
            decision: acceptance.decision,
            policy_hash: acceptance.policy_hash,
        }),
    )?;
    let saved = state.scheduler.priority_controls.as_mut()
        .and_then(|controls| controls.seats.get_mut(&seat))
        .filter(|controls| controls.yielded.is_some() && controls.yield_acceptance.is_none())
        .ok_or_else(|| invalid_state("Accepted priority yield changed before actual pass"))?;
    saved.yield_acceptance = Some(event);
    Ok(())
}

pub(super) fn apply_pass_controls(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    grant: Option<OpenGrant<SeatId, DecisionId>>,
    pass: &Offer,
    offers: &[Offer],
    selection: &Selection,
) -> Result<Option<YieldAcceptance>, Error> {
    if !state.config().priority_controls {
        return Ok(None);
    }
    let grant = grant.ok_or_else(|| invalid_state("Priority pass has no scoped grant"))?;
    let mode = match selected_options(selection, "yield")?.as_slice() {
        [] | ["none"] => YieldMode::None,
        ["until_public_change"] => YieldMode::UntilPublicChange,
        ["until_my_turn"] => YieldMode::UntilMyTurn,
        ["auto_if_no_response"] => YieldMode::AutoIfNoResponse,
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Unrecognized yield mode",
            ));
        }
    };
    let ignored = selected_options(selection, "ignored_activation_ids")?;
    let pass_turn_stamp = selected_options(selection, "pass_turn_sequence")?;
    if ignored.is_empty() != pass_turn_stamp.is_empty()
        || pass_turn_stamp
            .first()
            .is_some_and(|stamp| *stamp != grant.issued_at.turn.turn_sequence.to_string())
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Pass Turn waiver does not match this turn",
        ));
    }
    let facts = if mode == YieldMode::None && ignored.is_empty() {
        Vec::new()
    } else {
        offer_facts(state, catalog, actor, offers)?
    };
    let terms = if checks_native_lifetimes(state) {
        yield_lifetime::decode_terms(selection, mode, grant.issued_at.turn.turn_sequence)?
    } else {
        None
    };
    let mut acceptance = None;
    let consent = if mode == YieldMode::None {
        None
    } else {
        let signature = action_stamp(offers, &facts);
        let stack = stack_stamp(stack(state));
        let position = yield_window(state, actor, &signature, &stack)?;
        let note = terms.as_ref().map_or_else(
            || "Pilot-issued priority yield".to_owned(),
            |terms| terms.note.clone(),
        );
        let mut consent = YieldConsent::issue(grant, &position, mode, None, note)
            .map_err(|error| invalid_state(format!("Unbound priority yield: {error:?}")))?;
        if let Some(terms) = terms {
            consent = consent.apply_lifetime_terms(&position, YieldExpiry {
                turn_sequence: terms.expires_turn_sequence,
                on_stack_change: terms.expires_on_stack_change,
                on_hand_change: terms.expires_on_hand_change,
                on_battlefield_change: terms.expires_on_battlefield_change,
                stop_phase: terms.stop_phase,
                stop_step: terms.stop_step,
            }).map_err(|error| invalid_state(format!("Invalid explicit priority yield: {error:?}")))?;
            acceptance = Some(YieldAcceptance {
                decision: grant.decision,
                policy_hash: yield_lifetime::signature(&consent)?,
            });
        }
        Some(consent)
    };
    let waiver = if ignored.is_empty() {
        None
    } else {
        let holds = state
            .scheduler
            .priority_controls
            .as_ref()
            .and_then(|controls| controls.seats.get(&actor))
            .and_then(|seat| seat.holds.as_ref())
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidSelection,
                    "Pass Turn is not scoped to this seat",
                )
            })?;
        let refs = ignored
            .iter()
            .map(|id| {
                id.parse::<u32>()
                    .map(OfferId)
                    .map_err(|_| Error::new(ErrorCode::InvalidSelection, "Invalid activation ID"))
            })
            .collect::<Result<Vec<_>, _>>()?;
        window::capture_pass_turn_waiver(&grant, &grant, holds, &facts, &pass.id, &refs).map_err(
            |_| {
                Error::new(
                    ErrorCode::InvalidSelection,
                    "Activation waiver was not offered",
                )
            },
        )?
    };
    let controls = state
        .scheduler
        .priority_controls
        .as_mut()
        .ok_or_else(|| invalid_state("Priority controls missing"))?;
    let seat = controls.seats.entry(actor).or_default();
    seat.yielded = consent;
    seat.yield_acceptance = None;
    if let Some(waiver) = waiver {
        let pass_turn = seat
            .holds
            .as_mut()
            .and_then(|holds| holds.pass_turn.as_mut())
            .ok_or_else(|| invalid_state("Pass Turn consent disappeared"))?;
        pass_turn.activation_waiver = Some(waiver);
    }
    Ok(acceptance)
}

fn validate_yield_acceptance(
    state: &State,
    seat: SeatId,
    accepted: EventId,
    consent: &Consent,
) -> Result<(), Error> {
    let issued = consent.issuer();
    let event = events::event_at(state, accepted)
        .ok_or_else(|| invalid_state("Saved explicit yield lacks its acceptance"))?;
    let policy_hash = yield_lifetime::signature(consent)?;
    if !matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::PriorityYieldAccepted {
            seat: owner, decision, policy_hash: recorded,
        }) if (*owner, *decision, *recorded) == (seat, issued.decision, policy_hash))
        || !event.cause.is_some_and(|pass| pass < accepted && matches!(
            events::event_at(state, pass).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::PriorityPassed { seat: owner, .. })) if *owner == seat
        ))
    {
        return Err(invalid_state("Saved explicit yield differs from its actual accepted pass"));
    }
    let policy = consent.policy();
    let Some(actions) = policy.action_signature.as_ref() else {
        return Err(invalid_state("Accepted yield lost its actual offer signature"));
    };
    let Some(stack) = policy.stack_signature.as_ref() else {
        return Err(invalid_state("Accepted yield lost its actual stack signature"));
    };
    let action_signature = yield_lifetime::signature(actions)?;
    let stack_signature = yield_lifetime::signature(stack)?;
    let issued_event = EventId(issued.issued_at.event_sequence);
    if issued_event >= accepted || !matches!(
        events::event_at(state, issued_event).map(|row| &row.kind),
        Some(EventKind::Scheduler(SchedulerEvent::PriorityOpportunity {
            seat: owner, sequence, decision: Some(decision), facts: Some(facts), ..
        })) if (*owner, *sequence, *decision)
            == (seat, issued.issued_at.opportunity_sequence, issued.decision)
            && Some(facts.active_player) == issued.active_player
            && facts.time.turn == issued.issued_at.turn
            && facts.time.revision == issued.issued_at.revision
            && facts.time.priority_epoch == issued.issued_at.priority_epoch
            && facts.action_signature == action_signature
            && facts.stack_signature == stack_signature
    ) {
        return Err(invalid_state("Saved yield differs from its actual issued opportunity"));
    }
    Ok(())
}

fn clear_yield(seat: &mut SeatControls) {
    seat.yielded = None;
    seat.yield_acceptance = None;
}

pub(super) fn retire_native_yield(state: &mut State, actor: SeatId) {
    if checks_native_lifetimes(state)
        && let Some(seat) = state.scheduler.priority_controls.as_mut()
            .and_then(|controls| controls.seats.get_mut(&actor))
    {
        clear_yield(seat);
    }
}

pub(super) fn validate_restored(state: &State) -> Result<(), Error> {
    let pending = state.scheduler.pending.as_ref();
    let grant = pending.and_then(|pending| pending.priority_grant.as_ref());
    let controls = state.scheduler.priority_controls.as_ref();
    if !state.config().priority_controls {
        if grant.is_some() || controls.is_some() {
            return Err(invalid_state(
                "Manual game retained native priority controls",
            ));
        }
        return Ok(());
    }
    let priority_pending =
        pending.is_some_and(|pending| matches!(pending.kind, PendingKind::Priority));
    if priority_pending != grant.is_some() {
        return Err(invalid_state("Priority request lost its policy grant"));
    }
    let time = priority_window_clock(state);
    if checks_native_lifetimes(state) {
        yield_lifetime::validate_opportunity_history(state, time)?;
    }
    if let Some(pending) = pending
        && let Some(grant) = &pending.priority_grant
    {
        let issued = grant.issued_at;
        if grant.scope != scope(state, pending.actor)
            || grant.decision != pending.id
            || grant.active_player != Some(turn(state).active)
            || issued.revision != time.revision
            || issued.priority_epoch != time.priority_epoch
            || issued.opportunity_sequence != time.opportunity_sequence
            || issued.turn != time.turn
            || issued.event_sequence > time.event_sequence
        {
            return Err(invalid_state("Saved priority policy grant is stale"));
        }
    }
    let Some(controls) = controls else {
        return Ok(());
    };
    if controls.last_event > events::tail(state) {
        return Err(invalid_state("Priority event cursor is ahead of history"));
    }
    let actions = Vec::new();
    let stack = Vec::new();
    for (&seat, saved) in &controls.seats {
        state.player(seat)?;
        if let Some(holds) = &saved.holds {
            if holds.scope != scope(state, seat)
                || holds
                    .seat_stops
                    .iter()
                    .any(|stop| state.player(stop.active_seat).is_err())
            {
                return Err(invalid_state("Saved priority holds changed seat scope"));
            }
            window::validate_holds(holds, turn(state).number)
                .map_err(|_| invalid_state("Saved priority holds are invalid"))?;
        }
        if let Some((edit, receipt)) = &saved.accepted {
            if edit.expected_policy_revision < saved.revision_floor
                || receipt.seat != seat
                || Some(receipt.policy_revision) != edit.expected_policy_revision.checked_add(1)
                || receipt.request_id.as_deref() != Some(edit.request_id.as_str())
                || receipt.holds.as_ref() != Some(&edit.holds)
                || receipt.applies_after.state_revision > state.revision()
                || receipt.applies_after.turn_sequence > turn(state).number
                || saved.holds.is_none()
            {
                return Err(invalid_state("Saved priority edit receipt changed"));
            }
        }
        if let Some(yielded) = &saved.yielded {
            if checks_native_lifetimes(state) {
                let source = yielded.policy().created_event_sequence.checked_add(2).map(EventId);
                let exact_acceptance = source.filter(|event| matches!(
                    events::event_at(state, *event).map(|row| &row.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::PriorityYieldAccepted {
                        seat: owner, decision, ..
                    })) if *owner == seat && *decision == yielded.issuer().decision
                ));
                if saved.yield_acceptance != exact_acceptance {
                    return Err(invalid_state("Saved explicit yield lost its actual accepted pass"));
                }
                if let Some(accepted) = exact_acceptance {
                    validate_yield_acceptance(state, seat, accepted, yielded)?;
                } else {
                    let policy = yielded.policy();
                    if policy.expires_turn_sequence.is_some()
                        || !policy.expires_on_stack_change
                        || !policy.expires_on_hand_change
                        || !policy.expires_on_battlefield_change
                        || policy.stop_phase.is_some()
                        || policy.stop_step.is_some()
                        || policy.note != "Pilot-issued priority yield"
                    {
                        return Err(invalid_state("Saved explicit yield terms lack their accepted pass"));
                    }
                }
            } else if saved.yield_acceptance.is_some() {
                return Err(invalid_state("Established yield retained an unadmitted native acceptance"));
            }
            let expected = yield_window(state, seat, &actions, &stack)?;
            yielded
                .validate_restored(&expected)
                .map_err(|_| invalid_state("Saved yield failed its actor or time binding"))?;
        } else if saved.yield_acceptance.is_some() {
            return Err(invalid_state("An explicit yield acceptance has no active native consent"));
        }
    }
    Ok(())
}
