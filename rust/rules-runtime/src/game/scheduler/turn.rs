use super::departed_turns::{self, TurnDeparture};
use super::turn_agenda::{
    BoundarySkipEntry, OptionalUntapPlan, OptionalUntapSource, SkippableBoundary, TurnAgenda,
    TurnBoundary, TurnEntry, TurnEntryId, TurnGrantSource, TurnSkipResumeKind,
    validate_boundary_skip_entry, validate_optional_untap_entries,
};
use super::{Direction, SchedulerEvent, StackEntry, Step, TurnState, invalid_state, live, stack};
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::effects;
use crate::game::events::{self, EventId, EventKind};
use crate::game::state::{ObjectRef, Player, SeatId, State, Zone};
use crate::game::wire::Error;
use std::collections::{BTreeMap, BTreeSet};

pub fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub fn active_player(state: &State) -> SeatId {
    turn(state).active
}

/// Cursor into the ordinary turn steps. Re-entering a step reuses its
/// position and receives a new `step_occurrence`.
pub fn phase_index(state: &State) -> u8 {
    turn(state).step.phase_index()
}

pub fn step_occurrence(state: &State) -> u64 {
    state.scheduler.step_occurrence
}

pub(super) fn validate_step_clock(state: &State) -> Result<(), Error> {
    let current = turn(state);
    let mut last = None;
    let mut steps = 0_u64;
    for event in events::journal(state) {
        if let EventKind::Scheduler(SchedulerEvent::StepBegan { active, step }) = event.kind {
            if step == Step::Opening {
                return Err(invalid_state("Opening was recorded as an entered turn step"));
            }
            steps = super::increment(steps, "Step occurrence exhausted")?;
            last = Some((active, step));
        }
    }
    if steps != step_occurrence(state)
        || last != (current.number > 0).then_some((current.active, current.step))
    {
        return Err(invalid_state("Saved step clock differs from committed turn steps"));
    }
    Ok(())
}

/// Whether an upkeep actually ended during the ongoing physical turn.
pub fn upkeep_completed(state: &State) -> Option<bool> {
    state.rules_profile().scheduler_modes().tracks_upkeep_completion().then(|| {
        let mut left_upkeep = false;
        for event in events::journal(state).iter().rev() {
            match &event.kind {
                EventKind::Scheduler(SchedulerEvent::TurnBegan { .. }) => break,
                EventKind::Scheduler(SchedulerEvent::StepBegan { step: Step::Upkeep, .. }) => {
                    if left_upkeep {
                        return true;
                    }
                }
                EventKind::Scheduler(SchedulerEvent::StepBegan { .. }) => left_upkeep = true,
                _ => {}
            }
        }
        false
    })
}

pub fn current_turn_entry(state: &State) -> Option<&TurnEntry> {
    state
        .scheduler
        .turn_agenda
        .as_ref()
        .map(TurnAgenda::current)
}

pub fn last_normal_turn_player(state: &State) -> Option<SeatId> {
    state
        .scheduler
        .turn_agenda
        .as_ref()
        .map(TurnAgenda::last_normal)
        .or_else(|| (turn(state).number > 0).then_some(turn(state).active))
}

/// Extra turns in their consumption order, newest grant first.
pub fn extra_turns(state: &State) -> impl Iterator<Item = &TurnEntry> {
    state.scheduler.turn_agenda.iter().flat_map(TurnAgenda::extra_turns)
}

pub fn scheduled_turn_skips(state: &State) -> impl Iterator<Item = (SeatId, u32)> + '_ {
    state.scheduler.turn_agenda.iter().flat_map(TurnAgenda::skipped_turns)
}

pub fn turn_reversal_count(state: &State) -> u64 {
    state.scheduler.turn_agenda.as_ref().map_or(0, TurnAgenda::reversals)
}

pub(crate) fn schedule_extra_turn(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let source = resolving_turn_source(state, entry, path)?;
    let Some(player) = effects::extra_turn_beneficiary(state, catalog, entry, path)? else {
        return Ok(false);
    };
    if !live(state, player) {
        return Ok(false);
    }
    let sequence = turn(state).number;
    let entry =
        active_agenda(state)?.prepare_extra(player, source, sequence, |seat| seat == player)?;
    let event = events::emit(
        state,
        EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled {
            entry: entry.clone(),
        }),
    )?;
    active_agenda(state)?.commit_extra(entry, event)?;
    Ok(true)
}

pub(crate) fn schedule_turn_skip(
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let source = resolving_turn_source(state, entry, path)?;
    let Some(player) = effects::turn_skip_beneficiary(state, catalog, entry, path)? else {
        return Ok(false);
    };
    if !live(state, player) {
        return Ok(false);
    }
    let grant = active_agenda(state)?.schedule_skip(player, 1, |seat| seat == player)?;
    super::record(
        state,
        SchedulerEvent::TurnSkipScheduled {
            player,
            grant: grant.id,
            count: 1,
            source,
        },
    )?;
    Ok(true)
}

pub(super) fn resolving_turn_source(
    state: &State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<TurnGrantSource, Error> {
    if !entry.targets_checked
        || stack(state).last() != Some(entry)
        || path.root() != entry.instruction
    {
        return Err(invalid_state(
            "Turn effect is outside the resolving authored instruction",
        ));
    }
    Ok(TurnGrantSource {
        stack: entry.id,
        object: entry.object.source,
        instruction: path.clone(),
    })
}

pub(crate) fn reverse_turn_order(
    _catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<(), Error> {
    resolving_turn_source(state, entry, path)?;
    Err(Error::unsupported(
        "turn_order.reverse.effect",
        "scheduler",
        "Turn reversal requires an admitted authored effect and paid departure receipt",
    ))
}

fn active_agenda(state: &mut State) -> Result<&mut TurnAgenda, Error> {
    if state.scheduler.turn_agenda.is_none() {
        let current = turn(state);
        if current.direction != Direction::Forward {
            return Err(invalid_state(
                "Historical turn direction lacks its exact rotation agenda",
            ));
        }
        let ordinary = events::journal(state)
            .iter()
            .rev()
            .find(|row| {
                matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number })
                if (active, number) == (current.active, current.number))
            })
            .ok_or_else(|| invalid_state("Turn agenda requires the actual ordinary turn boundary"))?
            .id;
        let (active, number) = (current.active, current.number);
        let initialization = events::emit(
            state,
            EventKind::Scheduler(SchedulerEvent::TurnAgendaInitialized {
                active,
                number,
                ordinary,
            }),
        )?;
        let agenda = TurnAgenda::from_ordinary(active, number, ordinary, initialization)?;
        state.scheduler.turn_agenda = Some(agenda);
    }
    state
        .scheduler
        .turn_agenda
        .as_mut()
        .ok_or_else(|| invalid_state("Turn agenda did not initialize"))
}

fn next_normal(state: &State, anchor: SeatId) -> Result<SeatId, Error> {
    directed_from(state, anchor, false)
        .into_iter()
        .next()
        .ok_or_else(|| invalid_state("No live player can take the next normal turn"))
}

pub(super) fn initialize_v6_agenda(state: &mut State) -> Result<(), Error> {
    active_agenda(state)?;
    Ok(())
}

pub(super) fn drive_boundary(state: &mut State) -> Result<Option<TurnBoundary>, Error> {
    let Some(agenda) = &state.scheduler.turn_agenda else {
        return Ok(None);
    };
    let normal = next_normal(state, agenda.last_normal())?;
    let sequence = turn(state).number;
    let live_seats: BTreeSet<_> = state.live_seats().collect();
    active_agenda(state)?
        .advance(normal, sequence, |seat| live_seats.contains(&seat))
        .map(Some)
}

pub(super) fn following_turn_for_holds(state: &State) -> Result<Option<SeatId>, Error> {
    let Some(agenda) = &state.scheduler.turn_agenda else {
        return next_normal(state, turn(state).active).map(Some);
    };
    let normal = next_normal(state, agenda.last_normal())?;
    Ok(agenda.immediate_next_live(normal, |seat| live(state, seat)))
}

pub(super) fn record_turn_entry(state: &mut State, kind: SchedulerEvent) -> Result<EventId, Error> {
    let normal = match &kind {
        SchedulerEvent::TurnEntryBegan { entry, .. }
        | SchedulerEvent::TurnSkipped { entry, .. }
            if matches!(entry.id, TurnEntryId::Normal(_)) =>
        {
            Some(entry.clone())
        }
        _ => None,
    };
    let receipt = events::emit(state, EventKind::Scheduler(kind))?;
    if let Some(entry) = normal {
        active_agenda(state)?.bind_normal_boundary(&entry, receipt)?;
    }
    Ok(receipt)
}

pub(super) fn validate_restored_agenda(catalog: &Catalog, state: &State) -> Result<(), Error> {
    if catalog.schema_version() < 5 {
        return if state.scheduler.turn_agenda.is_none() {
            Ok(())
        } else {
            Err(invalid_state(
                "Earlier native format cannot restore an active turn agenda",
            ))
        };
    }
    let current = turn(state);
    let mut replay = None;
    let mut elapsed = 0;
    let mut begun = None;
    let mut departed = BTreeSet::new();
    let mut grants = BTreeSet::new();
    let mut departures = BTreeMap::new();
    let mut visited_extra = BTreeSet::new();
    let mut visited_normal = BTreeSet::new();
    for row in events::journal(state) {
        let EventKind::Scheduler(kind) = &row.kind else {
            continue;
        };
        if let SchedulerEvent::PlayerEliminated { seat } = kind {
            departed.insert(*seat);
            if catalog.schema_version() >= 6 && replay.is_some() {
                departures.insert(row.id, *seat);
            }
        }
        if let SchedulerEvent::TurnAgendaInitialized {
            active,
            number,
            ordinary,
        } = *kind
        {
            if replay.is_some()
                || ordinary >= row.id
                || !matches!(events::event_at(state, ordinary).map(|source| &source.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::TurnBegan {active: owner, number: begun}))
                        if (*owner, *begun) == (active, number))
            {
                return Err(invalid_state(
                    "Saved turn agenda has no unique actual first boundary",
                ));
            }
            replay = Some(TurnAgenda::from_ordinary(active, number, ordinary, row.id)?);
            elapsed = number;
            continue;
        }
        let Some(agenda) = &mut replay else {
            if matches!(
                kind,
                SchedulerEvent::ExtraTurnScheduled { .. }
                    | SchedulerEvent::TurnEntryBegan { .. }
                    | SchedulerEvent::TurnSkipped { .. }
                    | SchedulerEvent::ExtraTurnDeparted { .. }
                    | SchedulerEvent::TurnDepartureReconciled { .. }
                    | SchedulerEvent::DepartedTurnVisited { .. }
                    | SchedulerEvent::TurnSkipScheduled { .. }
                    | SchedulerEvent::TurnOrderReversed { .. }
            ) {
                return Err(invalid_state("Turn work was recorded before its agenda"));
            }
            continue;
        };
        let live_at_event = |seat| state.player(seat).is_ok() && !departed.contains(&seat);
        match kind {
            SchedulerEvent::TurnBegan { active, number } => {
                if begun.replace((*active, *number)).is_some() {
                    return Err(invalid_state("Saved agenda omitted an entered turn"));
                }
            }
            SchedulerEvent::ExtraTurnScheduled { entry } => {
                let source = entry
                    .source
                    .clone()
                    .ok_or_else(|| invalid_state("Extra turn has no authored source"))?;
                if !grants.insert((source.stack, source.instruction.clone())) {
                    return Err(invalid_state(
                        "An instruction scheduled its extra turn twice",
                    ));
                }
                let planned = agenda.prepare_extra(entry.player, source, elapsed, live_at_event)?;
                if planned != *entry {
                    return Err(invalid_state(
                        "Saved extra turn grant differs from its occurrence",
                    ));
                }
                agenda.commit_extra(planned, row.id)?;
            }
            SchedulerEvent::TurnSkipScheduled {
                player,
                grant,
                count,
                source,
            } => {
                if !super::turn_agenda::source_is_well_formed(source)
                    || !grants.insert((source.stack, source.instruction.clone()))
                    || agenda.schedule_skip(*player, *count, live_at_event)?.id != *grant
                {
                    return Err(invalid_state("Saved turn skip differs from its grant"));
                }
            }
            SchedulerEvent::TurnOrderReversed { count, source } => {
                if !super::turn_agenda::source_is_well_formed(source)
                    || !grants.insert((source.stack, source.instruction.clone()))
                {
                    return Err(invalid_state("Saved turn reversal lost its actual source"));
                }
                agenda.reverse()?;
                if agenda.reversal_count() != *count {
                    return Err(invalid_state("Saved turn reversal count changed"));
                }
            }
            SchedulerEvent::TurnEntryBegan { entry, number } => {
                let normal = replay_normal(state, agenda, live_at_event)?;
                if begun.take() != Some((entry.player, *number))
                    || *number != super::increment(elapsed, "Turn sequence exhausted")?
                    || agenda.advance(normal, elapsed, live_at_event)?
                        != TurnBoundary::Begun(entry.clone())
                {
                    return Err(invalid_state("Saved agenda began a different turn"));
                }
                elapsed = *number;
                if matches!(entry.id, TurnEntryId::Normal(_)) {
                    agenda.bind_normal_boundary(entry, row.id)?;
                }
            }
            SchedulerEvent::TurnSkipped { entry, grant } => {
                let normal = replay_normal(state, agenda, live_at_event)?;
                if begun.is_some()
                    || agenda.advance(normal, elapsed, live_at_event)?
                        != (TurnBoundary::Skipped {
                            entry: entry.clone(),
                            grant: *grant,
                        })
                {
                    return Err(invalid_state("Saved agenda skipped a different turn"));
                }
                if matches!(entry.id, TurnEntryId::Normal(_)) {
                    agenda.bind_normal_boundary(entry, row.id)?;
                }
            }
            SchedulerEvent::ExtraTurnDeparted { entry } => {
                let normal = replay_normal(state, agenda, live_at_event)?;
                if begun.is_some()
                    || agenda.advance(normal, elapsed, live_at_event)?
                        != TurnBoundary::Departed(entry.clone())
                {
                    return Err(invalid_state(
                        "Saved agenda retired a different departing turn",
                    ));
                }
            }
            SchedulerEvent::TurnDepartureReconciled { owner, disposition } => {
                if row.cause.and_then(|event| departures.remove(&event)) != Some(*owner) {
                    return Err(invalid_state("Turn retirement lost its exact elimination"));
                }
                if let TurnDeparture::Retired { extra, skip } = disposition
                    && agenda.retire_owner(*owner) != (extra.clone(), *skip)
                {
                    return Err(invalid_state("Turn retirement changed its queued grants"));
                }
            }
            SchedulerEvent::DepartedTurnVisited {
                owner,
                turn,
                extra,
                next_normal,
                skipped,
            } => {
                if catalog.schema_version() < 6
                    || *turn != elapsed
                    || !departed.contains(owner)
                    || begun.is_some()
                {
                    return Err(invalid_state(
                        "Departed turn visit changed its elapsed boundary",
                    ));
                }
                match (extra, next_normal) {
                    (Some(id), None) => {
                        if !visited_extra.insert(*id)
                            || !matches!(row.cause.and_then(|event| events::event_at(state, event)).map(|parent| &parent.kind),
                                Some(EventKind::Scheduler(SchedulerEvent::ExtraTurnDeparted { entry }))
                                    if (entry.id, entry.player) == (*id, *owner))
                        {
                            return Err(invalid_state("Departed visit lost its exact extra turn"));
                        }
                    }
                    (None, Some(next)) => {
                        let physical = directed_roster(
                            state.players(),
                            agenda.last_normal(),
                            false,
                            agenda.direction(),
                            |_| true,
                        );
                        let missing =
                            departed_turns::missing_before_normal(physical, *next, live_at_event)?;
                        if agenda.has_queued_extra()
                            || !missing.contains(owner)
                            || row.cause.is_some()
                            || !visited_normal.insert((agenda.normal_cursor(), *owner))
                        {
                            return Err(invalid_state(
                                "Departed visit changed its normal rotation",
                            ));
                        }
                    }
                    _ => return Err(invalid_state("Departed visit has no exact turn kind")),
                }
                if agenda.consume_skip_for(*owner)? != *skipped {
                    return Err(invalid_state("Departed visit changed its consumed skip"));
                }
            }
            _ => {}
        }
    }
    if begun.is_some() || !departures.is_empty() || replay != state.scheduler.turn_agenda {
        return Err(invalid_state(
            "Saved turn agenda differs from its committed boundary history",
        ));
    }
    if let Some(agenda) = replay {
        agenda.validate(current.number, current.active, current.direction, |seat| {
            state.player(seat).is_ok()
        })?;
        if elapsed != current.number {
            return Err(invalid_state("Saved agenda changed elapsed turn count"));
        }
    }
    Ok(())
}

fn replay_normal(
    state: &State,
    agenda: &TurnAgenda,
    live_at_event: impl Fn(SeatId) -> bool,
) -> Result<SeatId, Error> {
    directed_roster(
        state.players(),
        agenda.last_normal(),
        false,
        agenda.direction(),
        |player| live_at_event(player.id),
    )
    .into_iter()
    .next()
    .ok_or_else(|| invalid_state("Saved turn rotation named no living player"))
}

/// Ordered live seats, starting at the active turn anchor if it still lives.
/// Retaining a departed anchor preserves the physical turn's position.
pub fn apnap_order(state: &State) -> Vec<SeatId> {
    directed_from(state, active_player(state), true)
}

pub(super) fn directed_from(state: &State, anchor: SeatId, include_anchor: bool) -> Vec<SeatId> {
    directed_roster(
        state.players(),
        anchor,
        include_anchor,
        turn(state).direction,
        |player| player.in_game,
    )
}

fn directed_roster(
    players: &[Player],
    anchor: SeatId,
    include_anchor: bool,
    direction: Direction,
    eligible: impl Fn(&Player) -> bool,
) -> Vec<SeatId> {
    let Some(start) = players.iter().position(|player| player.id == anchor) else {
        return Vec::new();
    };
    let offset = usize::from(!include_anchor);
    (offset..players.len() + offset)
        .map(|offset| match direction {
            Direction::Forward => (start + offset) % players.len(),
            Direction::Reverse => (start + players.len() - offset % players.len()) % players.len(),
        })
        .filter_map(|index| eligible(&players[index]).then_some(players[index].id))
        .collect()
}

pub(super) fn unique_seats(seats: &[SeatId]) -> Option<BTreeSet<SeatId>> {
    let mut seen = BTreeSet::new();
    for &seat in seats {
        if !seen.insert(seat) {
            return None;
        }
    }
    Some(seen)
}

pub(super) fn validate_apnap_subset(
    state: &State,
    actors: &[SeatId],
    require_live: bool,
    error_message: &'static str,
) -> Result<(), Error> {
    let ordered = order_apnap_subset(state, actors, require_live, error_message, error_message)?;
    if ordered.as_slice() != actors {
        return Err(invalid_state(error_message));
    }
    Ok(())
}

pub(super) fn order_apnap_subset(
    state: &State,
    seats: &[SeatId],
    require_live: bool,
    duplicate_message: &'static str,
    eligibility_message: &'static str,
) -> Result<Vec<SeatId>, Error> {
    let requested = unique_seats(seats).ok_or_else(|| invalid_state(duplicate_message))?;
    if require_live {
        if requested.iter().any(|&seat| !live(state, seat)) {
            return Err(invalid_state(eligibility_message));
        }
    } else {
        for &seat in &requested {
            state.player(seat)?;
        }
    }
    let ordered: Vec<_> = apnap_order(state)
        .into_iter()
        .filter(|seat| requested.contains(seat))
        .collect();
    if ordered.len() != requested.len() {
        return Err(invalid_state(eligibility_message));
    }
    Ok(ordered)
}

pub(super) fn successor_step(step: Step) -> Option<Step> {
    step.successor()
}

/// Returns whether the seat currently has a whole-turn skip scheduled on the
/// active turn agenda (`turn_start_skip`).
pub fn turn_start_skip_required(state: &State, seat: SeatId) -> bool {
    scheduled_turn_skips(state).any(|(player, remaining)| player == seat && remaining > 0)
}

/// Classifies a skippable boundary into its `replacement.order` resume kind.
pub fn classify_skip_resume(boundary: SkippableBoundary) -> TurnSkipResumeKind {
    TurnSkipResumeKind::for_boundary(boundary)
}

/// Resolves whether entering `step` for `active` is replaced by skipping ahead.
/// Returns an error if malformed/duplicate entries appear or if distinct
/// competing skip grants match simultaneously so callers route through
/// explicit `replacement.order` choice instead of picking silently.
pub fn resolve_step_skip(
    step: Step,
    pending_skips: &[BoundarySkipEntry],
    active: SeatId,
) -> Result<Option<Step>, Error> {
    let mut seen_ids = BTreeSet::new();
    let mut matched: Option<(u64, Step)> = None;
    for entry in pending_skips {
        validate_boundary_skip_entry(entry, &mut seen_ids)?;
        if entry.player == active && entry.boundary.matches_step(step) {
            let candidate = entry.boundary.skip_target_step().ok_or_else(|| {
                invalid_state("Matching step skip boundary has no target step")
            })?;
            if let Some((existing_id, _)) = matched
                && existing_id != entry.id
            {
                return Err(invalid_state(
                    "Multiple competing step skips require explicit replacement ordering",
                ));
            }
            matched = Some((entry.id, candidate));
        }
    }
    Ok(matched.map(|(_, target)| target))
}

/// Validates optional-untap source declarations during an untap step.
pub fn validate_optional_untap_sources(
    state: &State,
    actor: SeatId,
    sources: &[OptionalUntapSource],
) -> Result<(), Error> {
    if turn(state).step != Step::Untap || !live(state, actor) {
        return Err(invalid_state(
            "Optional untap decisions require a living seat during the untap step",
        ));
    }
    validate_optional_untap_entries(actor, sources)?;
    for source in sources {
        let card = state
            .object(source.object)
            .map_err(invalid_state)?;
        if card.zone != Zone::Battlefield
            || card.controller != actor
            || !card.tapped
            || card.phased_out
        {
            return Err(invalid_state(
                "Optional untap source must be a tapped phased-in battlefield permanent controlled by the actor",
            ));
        }
    }
    Ok(())
}

/// Validates `plan` against the current untap step occurrence and removes any
/// permanent whose controller opted to leave it tapped.
pub fn apply_optional_untap_plan(
    state: &State,
    actor: SeatId,
    candidates: Vec<ObjectRef>,
    plan: &OptionalUntapPlan,
) -> Result<Vec<ObjectRef>, Error> {
    plan.validate(actor, step_occurrence(state))?;
    validate_optional_untap_sources(state, actor, &plan.decisions)?;
    Ok(plan.filter_untapping(candidates))
}
