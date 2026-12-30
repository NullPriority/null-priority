use super::turn_agenda::{TurnAgenda, TurnBoundary, TurnEntry, TurnEntryId, TurnGrantSource};
use super::{Direction, SchedulerEvent, StackEntry, Step, TurnState, invalid_state, live, stack};
use crate::game::artifacts::{Catalog, InstructionPath};
use crate::game::effects;
use crate::game::events::{self, EventKind};
use crate::game::state::{Player, SeatId, State};
use crate::game::wire::Error;
use std::collections::BTreeSet;

pub fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub fn active_player(state: &State) -> SeatId {
    turn(state).active
}

pub fn current_turn_entry(state: &State) -> Option<&TurnEntry> {
    state
        .scheduler
        .turn_agenda
        .as_ref()
        .map(TurnAgenda::current)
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

fn resolving_turn_source(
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

pub(super) fn drive_boundary(state: &mut State) -> Result<Option<TurnBoundary>, Error> {
    let Some(agenda) = &state.scheduler.turn_agenda else {
        return Ok(None);
    };
    let normal = next_normal(state, agenda.last_normal())?;
    let sequence = turn(state).number;
    let live_seats: Vec<_> = state
        .players()
        .iter()
        .filter_map(|player| player.in_game.then_some(player.id))
        .collect();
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

pub(super) fn record_turn_entry(state: &mut State, kind: SchedulerEvent) -> Result<(), Error> {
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
    Ok(())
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
    for row in events::journal(state) {
        let EventKind::Scheduler(kind) = &row.kind else {
            continue;
        };
        if let SchedulerEvent::PlayerEliminated { seat } = kind {
            departed.insert(*seat);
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
            _ => {}
        }
    }
    if begun.is_some() || replay != state.scheduler.turn_agenda {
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

pub(super) fn successor_step(step: Step) -> Option<Step> {
    Some(match step {
        Step::Opening => Step::Untap,
        Step::Untap => Step::Upkeep,
        Step::Upkeep => Step::Draw,
        Step::Draw => Step::PrecombatMain,
        Step::PrecombatMain => Step::BeginningCombat,
        Step::BeginningCombat => Step::DeclareAttackers,
        Step::DeclareAttackers => Step::DeclareBlockers,
        Step::DeclareBlockers => Step::CombatDamage,
        Step::CombatDamage => Step::EndCombat,
        Step::EndCombat => Step::PostcombatMain,
        Step::PostcombatMain => Step::End,
        Step::End => Step::Cleanup,
        Step::Cleanup => return None,
    })
}
