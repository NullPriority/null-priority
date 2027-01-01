//! The bounded postcombat beginning insertion. It returns to the existing
//! step driver and never creates a new turn or a new priority engine.

use super::{SchedulerEvent, StackEntry, Step, TurnGrantSource, turn};
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::events::{self, EventId, EventKind};
use crate::game::state::{SeatId, State};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseBoundary {
    pub actor: SeatId,
    pub turn: u64,
    pub occurrence: u64,
    pub step_event: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BeginningGrant {
    pub source: TurnGrantSource,
    pub scheduled: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BeginningInsertions {
    after_main: PhaseBoundary,
    pending: Vec<BeginningGrant>,
    active: Option<BeginningGrant>,
    last_boundary: u64,
}

impl BeginningInsertions {
    pub(crate) fn after_postcombat_main(boundary: PhaseBoundary) -> Self {
        Self {
            after_main: boundary,
            pending: Vec::new(),
            active: None,
            last_boundary: 0,
        }
    }

    /// The caller independently proves this resolving operation and the
    /// actual emitted scheduling event before adding its grant.
    pub(crate) fn queue(
        &mut self,
        at: PhaseBoundary,
        step: Step,
        grant: BeginningGrant,
    ) -> Result<(), Error> {
        if step != Step::PostcombatMain
            || at != self.after_main
            || self.last_boundary != 0
            || grant.scheduled.0 == 0
            || self
                .pending
                .last()
                .is_some_and(|prior| prior.scheduled >= grant.scheduled)
        {
            return Err(invalid(
                "Beginning grant is outside its authored main phase",
            ));
        }
        self.pending.push(grant);
        Ok(())
    }

    /// Consume only after the complete current priority round and mandatory
    /// work, in the ordinary scheduler's `advance_step` path.
    pub(crate) fn after_step(
        &mut self,
        at: PhaseBoundary,
        step: Step,
    ) -> Result<Option<Step>, Error> {
        if at.actor != self.after_main.actor || at.turn != self.after_main.turn {
            return Err(invalid("Beginning insertion moved to another turn"));
        }
        if step == Step::PostcombatMain && at == self.after_main && self.last_boundary == 0 {
            if self.pending.is_empty() {
                return Ok(None);
            }
        } else if step == Step::Draw && self.active.is_some() && at.occurrence > self.last_boundary
        {
            // Finishing a real inserted draw closes only that insertion.
        } else {
            return Ok(None);
        }
        self.last_boundary = at.occurrence;
        self.active = self.pending.pop();
        Ok(Some(if self.active.is_some() {
            Step::Untap
        } else {
            Step::End
        }))
    }

    pub(crate) fn in_inserted_beginning(&self) -> bool {
        self.active.is_some()
    }
}

pub(crate) fn schedule_additional_beginning(
    _catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    super::turn::resolving_turn_source(state, entry, path)?;
    Err(Error::unsupported(
        "turn.phase.additional_beginning",
        "scheduler",
        "An inserted beginning requires an admitted beneficiary at the actual postcombat main occurrence",
    ))
}

pub(crate) fn in_inserted_beginning(state: &State) -> bool {
    state
        .scheduler
        .beginning_phases
        .as_ref()
        .is_some_and(BeginningInsertions::in_inserted_beginning)
}

pub(super) fn advance_inserted_beginning(
    state: &mut State,
    from: Step,
) -> Result<Option<Step>, Error> {
    if state.scheduler.beginning_phases.is_none()
        || !matches!(from, Step::PostcombatMain | Step::Draw)
    {
        return Ok(None);
    }
    let boundary = current_boundary(state)?;
    let agenda = state
        .scheduler
        .beginning_phases
        .as_mut()
        .ok_or_else(|| invalid("Beginning agenda disappeared"))?;
    let Some(next) = agenda.after_step(boundary, from)? else {
        return Ok(None);
    };
    let active_grant = agenda.active.as_ref().map(|grant| grant.scheduled);
    events::emit_caused(
        state,
        boundary.step_event,
        EventKind::Scheduler(SchedulerEvent::BeginningPhaseAdvanced {
            boundary,
            from,
            next,
            active_grant,
        }),
    )?;
    if active_grant.is_none() {
        state.scheduler.beginning_phases = None;
    }
    Ok(Some(next))
}

fn current_boundary(state: &State) -> Result<PhaseBoundary, Error> {
    let current = turn(state);
    let step = events::journal(state)
        .iter()
        .rev()
        .find(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan { .. })
            )
        })
        .filter(|row| {
            matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active, step })
            if (active, step) == (current.active, current.step))
        })
        .ok_or_else(|| invalid("Beginning insertion needs the actual step occurrence"))?;
    Ok(PhaseBoundary {
        actor: current.active,
        turn: current.number,
        occurrence: state.scheduler.step_occurrence,
        step_event: step.id,
    })
}

pub(super) fn validate_restored_beginning(catalog: &Catalog, state: &State) -> Result<(), Error> {
    if catalog.schema_version() < 6 && state.scheduler.beginning_phases.is_none() {
        return Ok(());
    }
    let mut replay = None;
    let mut sources = std::collections::BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::BeginningPhaseScheduled {
                after_main,
                source,
            }) => {
                validate_phase_boundary(state, row.cause, *after_main, Step::PostcombatMain)?;
                if !super::turn_agenda::source_is_well_formed(source)
                    || !sources.insert((source.stack, source.instruction.clone()))
                {
                    return Err(invalid(
                        "Beginning phase duplicated or lost its authored grant",
                    ));
                }
                replay
                    .get_or_insert_with(|| BeginningInsertions::after_postcombat_main(*after_main))
                    .queue(
                        *after_main,
                        Step::PostcombatMain,
                        BeginningGrant {
                            source: source.clone(),
                            scheduled: row.id,
                        },
                    )?;
            }
            EventKind::Scheduler(SchedulerEvent::BeginningPhaseAdvanced {
                boundary,
                from,
                next,
                active_grant,
            }) => {
                validate_phase_boundary(state, row.cause, *boundary, *from)?;
                let agenda = replay
                    .as_mut()
                    .ok_or_else(|| invalid("Beginning phase advanced without an issued grant"))?;
                if agenda.after_step(*boundary, *from)? != Some(*next)
                    || agenda.active.as_ref().map(|grant| grant.scheduled) != *active_grant
                {
                    return Err(invalid("Beginning phase changed its next boundary"));
                }
                if active_grant.is_none() {
                    replay = None;
                }
            }
            _ => {}
        }
    }
    if catalog.schema_version() < 6
        || replay != state.scheduler.beginning_phases
        || replay.as_ref().is_some_and(|agenda| {
            agenda.after_main.actor != turn(state).active
                || agenda.after_main.turn != turn(state).number
        })
    {
        return Err(invalid(
            "Saved beginning agenda differs from the committed work",
        ));
    }
    Ok(())
}

fn validate_phase_boundary(
    state: &State,
    cause: Option<EventId>,
    boundary: PhaseBoundary,
    from: Step,
) -> Result<(), Error> {
    if cause != Some(boundary.step_event)
        || boundary.occurrence == 0
        || boundary.turn == 0
        || boundary.occurrence > state.scheduler.step_occurrence
        || boundary.turn > turn(state).number
        || !events::event_time(state, boundary.step_event).is_some_and(|time| {
            (time.turn_sequence, time.active_player, time.step)
                == (boundary.turn, Some(boundary.actor), from)
        })
        || !matches!(events::event_at(state, boundary.step_event).map(|event| &event.kind),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }))
                if (*active, *step) == (boundary.actor, from))
    {
        return Err(invalid(
            "Saved phase insertion lost its actual step occurrence",
        ));
    }
    Ok(())
}


/// Closed phase-insertion request recorded in `SchedulerEvent::ExtraCombatScheduled`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtraCombatScheduleKind {
    /// Insert one additional combat phase after the current step's phase.
    OneCombat,
    /// Insert one additional combat phase followed by an additional main phase
    /// after the current main phase.
    CombatAndMain,
    /// Insert two additional combat phases after the current main phase and
    /// untap all creatures that attacked this turn at the beginning of each
    /// combat phase for the remainder of the turn (Full Throttle).
    TwoCombatsUntapTurnAttackersEachCombat,
    /// After the first postcombat main phase this turn, insert one additional
    /// combat phase followed by one additional main phase, untapping all
    /// creatures that attacked this turn at the beginning of that combat
    /// (World at War).
    CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum InsertedPhaseKind {
    Combat,
    PostcombatMain,
}

impl InsertedPhaseKind {
    const fn entry_step(self) -> Step {
        match self {
            Self::Combat => Step::BeginningCombat,
            Self::PostcombatMain => Step::PostcombatMain,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct InsertedPhase {
    pub kind: InsertedPhaseKind,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub untap_turn_attackers: bool,
    pub scheduled: EventId,
}

/// Journal-backed agenda for inserted combat (and paired main) phases within
/// the current turn (CR 500.8, 505.1, 506.1).
///
/// `pending` is stored in LIFO order so `pop()` returns the next phase to run
/// (most recently scheduled phases run first per CR 500.8).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ExtraCombatAgenda {
    pub turn: u64,
    pub actor: SeatId,
    pub anchor_step: Step,
    pub pending: Vec<InsertedPhase>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub active: Option<InsertedPhase>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub return_to_regular_combat: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub untap_turn_attackers_each_combat: bool,
    #[serde(default, skip_serializing_if = "is_zero_u32")]
    pub pending_after_first_postcombat_main: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub after_first_postcombat_event: Option<EventId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub earlier_postcombat_events: Vec<EventId>,
}

const fn is_zero_u32(value: &u32) -> bool {
    *value == 0
}

fn canonical_anchor(step: Step) -> Option<Step> {
    if step.is_combat() {
        Some(Step::EndCombat)
    } else if matches!(step, Step::PrecombatMain | Step::PostcombatMain) {
        Some(step)
    } else {
        None
    }
}

impl ExtraCombatAgenda {
    fn new(turn: u64, actor: SeatId, anchor_step: Step) -> Self {
        Self {
            turn,
            actor,
            anchor_step,
            pending: Vec::new(),
            active: None,
            return_to_regular_combat: false,
            untap_turn_attackers_each_combat: false,
            pending_after_first_postcombat_main: 0,
            after_first_postcombat_event: None,
            earlier_postcombat_events: Vec::new(),
        }
    }

    fn is_done(&self) -> bool {
        self.pending.is_empty()
            && self.active.is_none()
            && !self.return_to_regular_combat
            && self.pending_after_first_postcombat_main == 0
            && !self.untap_turn_attackers_each_combat
    }

    fn apply_schedule(
        &mut self,
        boundary: PhaseBoundary,
        step: Step,
        kind: ExtraCombatScheduleKind,
        scheduled: EventId,
    ) -> Result<(), Error> {
        if boundary.turn != self.turn || boundary.actor != self.actor || scheduled.0 == 0 {
            return Err(invalid("Extra combat grant moved to another turn"));
        }
        // Older grants waiting for this main must sit below every grant
        // created during it, including a copied spell (CR 500.8).
        if step == Step::PostcombatMain && self.pending_after_first_postcombat_main > 0 {
            self.materialize_after_first_postcombat_main()?;
        }
        if kind == ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers
        {
            if matches!(step, Step::End | Step::Cleanup) {
                return Err(invalid("World at War grant is past the postcombat main phase"));
            }
            if step == Step::PostcombatMain {
                self.anchor_step = Step::PostcombatMain;
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::PostcombatMain,
                    untap_turn_attackers: false,
                    scheduled,
                });
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::Combat,
                    untap_turn_attackers: true,
                    scheduled,
                });
            } else {
                self.pending_after_first_postcombat_main = self
                    .pending_after_first_postcombat_main
                    .checked_add(1)
                    .ok_or_else(|| invalid("Pending World at War grant count overflow"))?;
                if let Some(previous) = self.after_first_postcombat_event.replace(scheduled) {
                    self.earlier_postcombat_events.push(previous);
                }
            }
            return Ok(());
        }
        let anchor = canonical_anchor(step)
            .ok_or_else(|| invalid("Extra combat grant is outside a main or combat phase"))?;
        if self.active.is_none() && self.pending.is_empty() && !self.return_to_regular_combat {
            self.anchor_step = anchor;
        }
        match kind {
            ExtraCombatScheduleKind::OneCombat => {
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::Combat,
                    untap_turn_attackers: false,
                    scheduled,
                });
            }
            ExtraCombatScheduleKind::CombatAndMain => {
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::PostcombatMain,
                    untap_turn_attackers: false,
                    scheduled,
                });
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::Combat,
                    untap_turn_attackers: false,
                    scheduled,
                });
            }
            ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat => {
                self.untap_turn_attackers_each_combat = true;
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::Combat,
                    untap_turn_attackers: true,
                    scheduled,
                });
                self.pending.push(InsertedPhase {
                    kind: InsertedPhaseKind::Combat,
                    untap_turn_attackers: true,
                    scheduled,
                });
            }
            ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers => {
                unreachable!()
            }
        }
        Ok(())
    }

    fn materialize_after_first_postcombat_main(&mut self) -> Result<(), Error> {
        let latest = self.after_first_postcombat_event
            .ok_or_else(|| invalid("Missing deferred combat grant"))?;
        if self.pending_after_first_postcombat_main as usize != self.earlier_postcombat_events.len() + 1
            || latest.0 == 0
        {
            return Err(invalid("Deferred combat count differs from its grants"));
        }
        self.pending_after_first_postcombat_main = 0;
        self.after_first_postcombat_event = None;
        self.anchor_step = Step::PostcombatMain;
        for scheduled in self.earlier_postcombat_events.drain(..).chain([latest]) {
            self.pending.push(InsertedPhase {
                kind: InsertedPhaseKind::PostcombatMain,
                untap_turn_attackers: false,
                scheduled,
            });
            self.pending.push(InsertedPhase {
                kind: InsertedPhaseKind::Combat,
                untap_turn_attackers: true,
                scheduled,
            });
        }
        Ok(())
    }

    pub(crate) fn after_step(
        &mut self,
        from: Step,
        is_first_postcombat_main: bool,
    ) -> Result<Option<Step>, Error> {
        match from {
            Step::PrecombatMain => {
                if self.anchor_step == Step::PrecombatMain
                    && self.active.is_none()
                    && !self.pending.is_empty()
                {
                    let next = self.pending.pop().expect("non-empty pending");
                    let entry_step = next.kind.entry_step();
                    self.active = Some(next);
                    self.return_to_regular_combat = true;
                    return Ok(Some(entry_step));
                }
                Ok(None)
            }
            Step::EndCombat => {
                if self
                    .active
                    .as_ref()
                    .is_some_and(|p| p.kind == InsertedPhaseKind::Combat)
                {
                    self.active = None;
                    if let Some(next) = self.pending.pop() {
                        let entry_step = next.kind.entry_step();
                        self.active = Some(next);
                        return Ok(Some(entry_step));
                    }
                    if self.return_to_regular_combat {
                        self.return_to_regular_combat = false;
                        return Ok(Some(Step::BeginningCombat));
                    }
                    if self.anchor_step == Step::PostcombatMain {
                        return Ok(Some(Step::End));
                    }
                    return Ok(None);
                }
                if self.anchor_step == Step::EndCombat && !self.pending.is_empty() {
                    let next = self.pending.pop().expect("non-empty pending");
                    let entry_step = next.kind.entry_step();
                    self.active = Some(next);
                    return Ok(Some(entry_step));
                }
                Ok(None)
            }
            Step::PostcombatMain => {
                if is_first_postcombat_main && self.pending_after_first_postcombat_main > 0 {
                    self.materialize_after_first_postcombat_main()?;
                }
                if self
                    .active
                    .as_ref()
                    .is_some_and(|p| p.kind == InsertedPhaseKind::PostcombatMain)
                {
                    self.active = None;
                    if let Some(next) = self.pending.pop() {
                        let entry_step = next.kind.entry_step();
                        self.active = Some(next);
                        return Ok(Some(entry_step));
                    }
                    if self.return_to_regular_combat {
                        self.return_to_regular_combat = false;
                        return Ok(Some(Step::BeginningCombat));
                    }
                    if self.anchor_step == Step::PostcombatMain {
                        return Ok(Some(Step::End));
                    }
                    return Ok(None);
                }
                if self.anchor_step == Step::PostcombatMain && !self.pending.is_empty() {
                    let next = self.pending.pop().expect("non-empty pending");
                    let entry_step = next.kind.entry_step();
                    self.active = Some(next);
                    return Ok(Some(entry_step));
                }
                Ok(None)
            }
            _ => Ok(None),
        }
    }

    pub(crate) fn needs_turn_attacker_untap(&self) -> bool {
        self.untap_turn_attackers_each_combat
            || self
                .active
                .as_ref()
                .is_some_and(|p| p.kind == InsertedPhaseKind::Combat && p.untap_turn_attackers)
    }
}

/// Schedule an extra combat (and optional main) phase insertion from a
/// currently resolving stack entry (CR 500.8).
pub(crate) fn schedule_extra_combat(
    _catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
    kind: ExtraCombatScheduleKind,
) -> Result<(), Error> {
    let source = super::turn::resolving_turn_source(state, entry, path)?;
    let step = turn(state).step;
    let boundary = current_boundary(state)?;
    let scheduled = events::emit_caused(
        state,
        boundary.step_event,
        EventKind::Scheduler(SchedulerEvent::ExtraCombatScheduled {
            boundary,
            step,
            source,
            kind,
        }),
    )?;
    let anchor = canonical_anchor(step).unwrap_or(Step::PostcombatMain);
    let agenda = state
        .scheduler
        .extra_combats
        .get_or_insert_with(|| ExtraCombatAgenda::new(boundary.turn, boundary.actor, anchor));
    agenda.apply_schedule(boundary, step, kind, scheduled)
}

/// Returns whether entering `Step::BeginningCombat` right now should untap all
/// creatures that attacked earlier this turn (Full Throttle / World at War).
pub(crate) fn should_untap_turn_attackers_at_beginning_combat(state: &State) -> bool {
    let current = turn(state);
    state.scheduler.extra_combats.as_ref().is_some_and(|agenda| {
        agenda.turn == current.number
            && agenda.actor == current.active
            && agenda.needs_turn_attacker_untap()
    })
}

/// Returns whether the active turn currently has entered exactly one combat
/// phase (`StepBegan { step: BeginningCombat }`) so far.
pub(crate) fn is_first_combat_phase_of_turn(state: &State, turn_num: u64, active: SeatId) -> bool {
    if turn_num == 0 {
        return false;
    }
    let mut current_turn: Option<u64> = None;
    let mut combat_count: u32 = 0;
    for row in events::journal(state) {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(number);
            }
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::BeginningCombat,
            }) if current_turn == Some(turn_num) && step_active == active => {
                combat_count = combat_count.saturating_add(1);
            }
            _ => {}
        }
    }
    combat_count == 1
}

// A skipped phase has no StepBegan or EndCombat event. Advance its queue
// directly from BoundarySkipConsumed, both live and during journal replay.
pub(super) fn after_skipped_combat(
    combat: &mut Option<ExtraCombatAgenda>,
    player: SeatId,
    number: u64,
) -> Result<Step, Error> {
    let Some(agenda) = combat else {
        return Ok(Step::PostcombatMain);
    };
    if agenda.actor != player || agenda.turn != number {
        return Err(invalid("Skipped combat does not match the active agenda"));
    }
    let next = agenda.after_step(Step::EndCombat, false)?;
    if agenda.is_done() {
        *combat = None;
    }
    Ok(next.unwrap_or(Step::PostcombatMain))
}

pub(super) fn advance_inserted_extra_combat(
    state: &mut State,
    from: Step,
) -> Result<Option<Step>, Error> {
    if state.scheduler.extra_combats.is_none()
        || !matches!(
            from,
            Step::PrecombatMain | Step::EndCombat | Step::PostcombatMain
        )
    {
        return Ok(None);
    }
    let boundary = current_boundary(state)?;
    let is_first_postcombat_main = from == Step::PostcombatMain
        && events::subscriptions::is_first_postcombat_main_of_turn(
            state,
            boundary.step_event,
            boundary.turn,
            boundary.actor,
        );
    let (next, cleared) = {
        let agenda = state
            .scheduler
            .extra_combats
            .as_mut()
            .ok_or_else(|| invalid("Extra combat agenda disappeared"))?;
        if agenda.turn != boundary.turn || agenda.actor != boundary.actor {
            return Ok(None);
        }
        let next = agenda.after_step(from, is_first_postcombat_main)?;
        let cleared = agenda.is_done();
        (next, cleared)
    };
    if next.is_some() || cleared {
        events::emit_caused(
            state,
            boundary.step_event,
            EventKind::Scheduler(SchedulerEvent::ExtraCombatAdvanced {
                boundary,
                from,
                next,
                cleared,
            }),
        )?;
    }
    if cleared {
        state.scheduler.extra_combats = None;
    }
    Ok(next)
}

pub(super) fn clear_extra_combats_at_cleanup(state: &mut State) -> Result<(), Error> {
    if state.scheduler.extra_combats.is_none() {
        return Ok(());
    }
    let boundary = current_boundary(state)?;
    events::emit_caused(
        state,
        boundary.step_event,
        EventKind::Scheduler(SchedulerEvent::ExtraCombatAdvanced {
            boundary,
            from: Step::Cleanup,
            next: None,
            cleared: true,
        }),
    )?;
    state.scheduler.extra_combats = None;
    Ok(())
}

pub(super) fn validate_restored_extra_combats(
    catalog: &Catalog,
    state: &State,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 && state.scheduler.extra_combats.is_none() {
        return Ok(());
    }
    let mut replay: Option<ExtraCombatAgenda> = None;
    let mut sources = std::collections::BTreeSet::new();
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::ExtraCombatScheduled {
                boundary,
                step,
                source,
                kind,
            }) => {
                validate_phase_boundary(state, row.cause, *boundary, *step)?;
                if !super::turn_agenda::source_is_well_formed(source)
                    || !sources.insert((source.stack, source.instruction.clone()))
                {
                    return Err(invalid(
                        "Extra combat duplicated or lost its authored grant",
                    ));
                }
                let anchor = canonical_anchor(*step).unwrap_or(Step::PostcombatMain);
                replay
                    .get_or_insert_with(|| ExtraCombatAgenda::new(boundary.turn, boundary.actor, anchor))
                    .apply_schedule(*boundary, *step, *kind, row.id)?;
            }
            EventKind::Scheduler(SchedulerEvent::BoundarySkipConsumed {
                player,
                boundary: super::SkippableBoundary::CombatPhase,
                turn_number,
                ..
            }) => {
                after_skipped_combat(&mut replay, *player, *turn_number)?;
            }
            EventKind::Scheduler(SchedulerEvent::ExtraCombatAdvanced {
                boundary,
                from,
                next,
                cleared,
            }) => {
                validate_phase_boundary(state, row.cause, *boundary, *from)?;
                if *from == Step::Cleanup && *cleared && next.is_none() {
                    replay = None;
                    continue;
                }
                let is_first_postcombat_main = *from == Step::PostcombatMain
                    && events::subscriptions::is_first_postcombat_main_of_turn(
                        state,
                        boundary.step_event,
                        boundary.turn,
                        boundary.actor,
                    );
                let agenda = replay
                    .as_mut()
                    .ok_or_else(|| invalid("Extra combat advanced without an issued grant"))?;
                if agenda.after_step(*from, is_first_postcombat_main)? != *next
                    || agenda.is_done() != *cleared
                {
                    return Err(invalid("Extra combat changed its next boundary"));
                }
                if *cleared {
                    replay = None;
                }
            }
            _ => {}
        }
    }
    if catalog.schema_version() < 6 || replay != state.scheduler.extra_combats {
        return Err(invalid(
            "Saved extra combat agenda differs from the committed work",
        ));
    }
    Ok(())
}

fn invalid(message: &str) -> Error {
    Error::new(ErrorCode::InvalidState, message)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::InstructionPath;
    use crate::game::state::StackId;

    #[test]
    fn two_insertions_keep_real_ordinals_and_the_same_elapsed_turn() {
        let main = PhaseBoundary {
            actor: SeatId(1),
            turn: 4,
            occurrence: 36,
            step_event: EventId(10),
        };
        let mut agenda = BeginningInsertions::after_postcombat_main(main);
        for id in [11, 12] {
            let source = TurnGrantSource {
                stack: StackId(id),
                object: None,
                instruction: InstructionPath::flat(0).unwrap(),
            };
            agenda
                .queue(
                    main,
                    Step::PostcombatMain,
                    BeginningGrant {
                        source,
                        scheduled: EventId(id),
                    },
                )
                .unwrap();
        }
        assert_eq!(
            Some(Step::Untap),
            agenda.after_step(main, Step::PostcombatMain).unwrap()
        );
        assert!(agenda.in_inserted_beginning());
        assert_eq!(EventId(12), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(None, agenda.after_step(main, Step::PostcombatMain).unwrap());
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 38,
                        ..main
                    },
                    Step::Upkeep
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::Untap),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(EventId(11), agenda.active.as_ref().unwrap().scheduled);
        assert_eq!(
            None,
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 39,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert_eq!(
            Some(Step::End),
            agenda
                .after_step(
                    PhaseBoundary {
                        occurrence: 42,
                        ..main
                    },
                    Step::Draw
                )
                .unwrap()
        );
        assert!(!agenda.in_inserted_beginning());
        assert!(
            agenda
                .after_step(
                    PhaseBoundary {
                        turn: 5,
                        occurrence: 43,
                        ..main
                    },
                    Step::Untap
                )
                .is_err()
        );
    }

    #[test]
    fn skipped_inserted_combat_resumes_regular_combat() {
        let actor = SeatId(0);
        let boundary = PhaseBoundary {
            actor,
            turn: 1,
            occurrence: 1,
            step_event: EventId(1),
        };
        let mut agenda = ExtraCombatAgenda::new(1, actor, Step::PrecombatMain);
        agenda
            .apply_schedule(boundary, Step::PrecombatMain, ExtraCombatScheduleKind::OneCombat, EventId(10))
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        let mut active = Some(agenda);
        assert_eq!(after_skipped_combat(&mut active, actor, 1).unwrap(), Step::BeginningCombat);
        assert!(active.is_none());
        assert_eq!(after_skipped_combat(&mut active, actor, 1).unwrap(), Step::PostcombatMain);
    }

    #[test]
    fn aggravated_assault_in_precombat_main_returns_to_regular_combat() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 1,
            occurrence: 1,
            step_event: EventId(1),
        };
        let mut agenda = ExtraCombatAgenda::new(1, SeatId(0), Step::PrecombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PrecombatMain,
                ExtraCombatScheduleKind::CombatAndMain,
                EventId(10),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::PostcombatMain)
        );
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.is_done());
    }

    #[test]
    fn full_throttle_in_postcombat_main_runs_two_combats_with_untap_then_end() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 2,
            occurrence: 10,
            step_event: EventId(2),
        };
        let mut agenda = ExtraCombatAgenda::new(2, SeatId(0), Step::PostcombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PostcombatMain,
                ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat,
                EventId(11),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, true).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::End)
        );
        assert!(agenda.untap_turn_attackers_each_combat);
    }

    #[test]
    fn deferred_combats_preserve_grants_and_newer_main_insertions_run_first() {
        let actor = SeatId(0);
        let boundary = PhaseBoundary { actor, turn: 2, occurrence: 3, step_event: EventId(3) };
        let mut agenda = ExtraCombatAgenda::new(2, actor, Step::PostcombatMain);
        let delayed = ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers;
        for id in [4, 5] {
            agenda.apply_schedule(boundary, Step::Upkeep, delayed, EventId(id)).unwrap();
        }
        let mut corrupt = agenda.clone();
        corrupt.after_first_postcombat_event = None;
        assert!(corrupt.after_step(Step::PostcombatMain, true).is_err());
        let mut mismatched = agenda.clone();
        mismatched.earlier_postcombat_events.clear();
        assert!(mismatched.after_step(Step::PostcombatMain, true).is_err());

        agenda.apply_schedule(
            PhaseBoundary { occurrence: 9, step_event: EventId(12), ..boundary },
            Step::PostcombatMain, ExtraCombatScheduleKind::OneCombat, EventId(13),
        ).unwrap();
        assert_eq!(agenda.after_step(Step::PostcombatMain, true).unwrap(), Some(Step::BeginningCombat));
        assert_eq!(agenda.active.as_ref().unwrap().scheduled, EventId(13));
        assert!(!agenda.needs_turn_attacker_untap());
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), Some(Step::BeginningCombat));
        for id in [5, 4] {
            assert_eq!(agenda.active.as_ref().unwrap().scheduled, EventId(id));
            assert!(agenda.needs_turn_attacker_untap());
            assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), Some(Step::PostcombatMain));
            let next = if id == 5 { Step::BeginningCombat } else { Step::End };
            assert_eq!(agenda.after_step(Step::PostcombatMain, false).unwrap(), Some(next));
        }
        assert!(agenda.is_done());
    }

    #[test]
    fn world_at_war_in_precombat_main_waits_for_first_postcombat_main() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 3,
            occurrence: 20,
            step_event: EventId(3),
        };
        let mut agenda = ExtraCombatAgenda::new(3, SeatId(0), Step::PostcombatMain);
        agenda
            .apply_schedule(
                b,
                Step::PrecombatMain,
                ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
                EventId(12),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::PrecombatMain, false).unwrap(),
            None
        );
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), None);
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, true).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert!(agenda.needs_turn_attacker_untap());
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::PostcombatMain)
        );
        assert_eq!(
            agenda.after_step(Step::PostcombatMain, false).unwrap(),
            Some(Step::End)
        );
        assert!(agenda.is_done());
    }

    #[test]
    fn lifo_extra_combats_during_combat_resume_postcombat_main() {
        let b = PhaseBoundary {
            actor: SeatId(0),
            turn: 4,
            occurrence: 30,
            step_event: EventId(4),
        };
        let mut agenda = ExtraCombatAgenda::new(4, SeatId(0), Step::EndCombat);
        agenda
            .apply_schedule(
                b,
                Step::DeclareBlockers,
                ExtraCombatScheduleKind::OneCombat,
                EventId(13),
            )
            .unwrap();
        assert_eq!(
            agenda.after_step(Step::EndCombat, false).unwrap(),
            Some(Step::BeginningCombat)
        );
        assert_eq!(agenda.after_step(Step::EndCombat, false).unwrap(), None);
        assert!(agenda.is_done());
    }
}
