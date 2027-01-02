#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::departed_turns::{self, TurnDeparture};
use super::turn_agenda::{
    BoundarySkipEntry, DelayedCleanupKind, OptionalUntapPlan, OptionalUntapSource,
    ScheduledEndCleanupQueue, SkippableBoundary, TurnAgenda, TurnBoundary, TurnEntry, TurnEntryId,
    TurnGrantSource, TurnSkipResumeKind, validate_boundary_skip_entry,
    validate_optional_untap_entries,
};
use super::{Direction, SchedulerEvent, StackEntry, Step, TurnState, invalid_state, live, stack};
use crate::game::artifacts::cast_permissions::{CastMethod, CastPermission};
use crate::game::artifacts::instruction::TokenCleanup;
use crate::game::artifacts::{Catalog, CounterKind, InstructionPath};
use crate::host::{SchedulerFlowsHost, StaticPermissionSource};
use np_card_program::permission_spec::static_permissions::StaticActionPermission;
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

pub fn validate_step_clock(state: &State) -> Result<(), Error> {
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

pub fn schedule_extra_turn(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let author = entry;
    let source = resolving_turn_source(state, author, path)?;
    let Some(player) = host.extra_turn_beneficiary(state, catalog, author, path)? else {
        return Ok(false);
    };
    if !live(state, player) {
        return Ok(false);
    }
    let sequence = turn(state).number;
    let entry =
        active_agenda(host, state)?.prepare_extra(player, source, sequence, |seat| seat == player)?;
    let event = host.emit_event(
        state,
        EventKind::Scheduler(SchedulerEvent::ExtraTurnScheduled {
            entry: entry.clone(),
        }),
    )?;
    active_agenda(host, state)?.commit_extra(entry, event)?;
    if let crate::game::artifacts::Operation::ExtraTurnWithEndStepLoss { ability_id } =
        host.authored_turn_operation(catalog, author, path)?
    {
        use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition};
        use crate::game::events::TriggerSpec;
        host.schedule_registered_trigger(
            state,
            catalog,
            DelayClock::EndStep { turn: sequence },
            TriggerSpec {
                source: None,
                controller: player,
                card: author.object.program.card.clone(),
                ability: ability_id.clone(),
            },
            event,
            DelayRepetition::Once,
            None,
        )?;
    }
    Ok(true)
}

pub fn schedule_turn_skip(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    use crate::game::artifacts::instruction::TurnSkipScope;
    let source = resolving_turn_source(state, entry, path)?;
    let Some((players, boundary, count, scope)) =
        host.turn_skip_request(state, catalog, entry, path)?
    else {
        return Ok(false);
    };
    let live_players: Vec<SeatId> = players.into_iter().filter(|&p| live(state, p)).collect();
    if live_players.is_empty() {
        return Ok(false);
    }
    if boundary == SkippableBoundary::NextTurn && scope == TurnSkipScope::Next {
        let mut scheduled = false;
        for player in live_players {
            let grant =
                active_agenda(host, state)?.schedule_skip(player, count, |seat| seat == player)?;
            host.emit_event(
                state,
                EventKind::Scheduler(SchedulerEvent::TurnSkipScheduled {
                    player,
                    grant: grant.id,
                    count,
                    source: source.clone(),
                }),
            )?;
            scheduled = true;
        }
        return Ok(scheduled);
    }
    let turn_number = turn(state).number;
    for player in live_players {
        let grant = if scope == TurnSkipScope::Next {
            active_agenda(host, state)?.schedule_boundary_skip(
                player,
                boundary,
                count,
                Some(source.clone()),
                |seat| seat == player,
            )?
        } else {
            active_agenda(host, state)?.schedule_scoped_combat_skip(
                player,
                scope,
                turn_number,
                Some(source.clone()),
                |seat| seat == player,
            )?
        };
        host.emit_event(
            state,
            EventKind::Scheduler(SchedulerEvent::BoundarySkipScheduled {
                player,
                grant,
                boundary,
                count,
                scope,
                turn_number,
                source: source.clone(),
            }),
        )?;
    }
    Ok(true)
}

pub fn note_turn_began(state: &mut State, player: SeatId, turn_number: u64) {
    if let Some(agenda) = &mut state.scheduler.turn_agenda {
        agenda.note_turn_began(player, turn_number);
    }
}

pub fn consume_scheduled_boundary_skip(
    state: &mut State,
    player: SeatId,
    boundary: SkippableBoundary,
    turn_number: u64,
) -> Result<Option<u64>, Error> {
    let Some(agenda) = &mut state.scheduler.turn_agenda else {
        return Ok(None);
    };
    agenda.consume_scheduled_boundary_skip(player, boundary, turn_number)
}

pub fn resolving_turn_source(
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

pub fn reverse_turn_order(
    _catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<(), Error> {
    resolving_turn_source(state, entry, path)?;
    // When an authored reversal effect is admitted, update
    // `state.scheduler.turn.direction = agenda.direction()` atomically with
    // the committed `SchedulerEvent::TurnOrderReversed` event.
    Err(Error::unsupported(
        "turn_order.reverse.effect",
        "scheduler",
        "Turn reversal requires an admitted authored effect and paid departure receipt",
    ))
}

fn active_agenda<'a>(host: &dyn SchedulerFlowsHost, state: &'a mut State) -> Result<&'a mut TurnAgenda, Error> {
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
        let initialization = host.emit_event(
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

pub fn initialize_v6_agenda(host: &dyn SchedulerFlowsHost, state: &mut State) -> Result<(), Error> {
    active_agenda(host, state)?;
    Ok(())
}

pub fn drive_boundary(host: &dyn SchedulerFlowsHost, state: &mut State) -> Result<Option<TurnBoundary>, Error> {
    let Some(agenda) = &state.scheduler.turn_agenda else {
        return Ok(None);
    };
    let normal = next_normal(state, agenda.last_normal())?;
    let sequence = turn(state).number;
    // An extra turn never crosses an ordinary seat in the rotation. Process
    // only missing owners whose next-turn duration actually needs this visit.
    if !agenda.has_queued_extra() && state.players().iter().any(|player| {
        !player.in_game && host.has_dungeon_turn_change(state, player.id)
    }) {
        let physical = directed_roster(
            state.players(), agenda.last_normal(), false, agenda.direction(), |_| true,
        );
        let missing = departed_turns::missing_before_normal(physical, normal, |seat| live(state, seat))?;
        for owner in missing {
            if host.has_dungeon_turn_change(state, owner) {
                departed_turns::visit(host, state, owner, None, Some(normal))?;
            }
        }
    }
    let live_seats: BTreeSet<_> = state.live_seats().collect();
    active_agenda(host, state)?
        .advance(normal, sequence, |seat| live_seats.contains(&seat))
        .map(Some)
}

pub fn following_turn_for_holds(state: &State) -> Result<Option<SeatId>, Error> {
    let Some(agenda) = &state.scheduler.turn_agenda else {
        return next_normal(state, turn(state).active).map(Some);
    };
    let normal = next_normal(state, agenda.last_normal())?;
    Ok(agenda.immediate_next_live(normal, |seat| live(state, seat)))
}

pub fn record_turn_entry(host: &dyn SchedulerFlowsHost, state: &mut State, kind: SchedulerEvent) -> Result<EventId, Error> {
    let normal = match &kind {
        SchedulerEvent::TurnEntryBegan { entry, .. }
        | SchedulerEvent::TurnSkipped { entry, .. }
            if matches!(entry.id, TurnEntryId::Normal(_)) =>
        {
            Some(entry.clone())
        }
        _ => None,
    };
    let receipt = host.emit_event(state, EventKind::Scheduler(kind))?;
    if let Some(entry) = normal {
        active_agenda(host, state)?.bind_normal_boundary(&entry, receipt)?;
    }
    Ok(receipt)
}

pub fn validate_restored_agenda(catalog: &Catalog, state: &State) -> Result<(), Error> {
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
    let mut skip_grants = BTreeMap::new();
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
                    | SchedulerEvent::ExtraTurnSkippedByStatic { .. }
                    | SchedulerEvent::ExtraTurnDeparted { .. }
                    | SchedulerEvent::TurnDepartureReconciled { .. }
                    | SchedulerEvent::DepartedTurnVisited { .. }
                    | SchedulerEvent::TurnSkipScheduled { .. }
                    | SchedulerEvent::BoundarySkipScheduled { .. }
                    | SchedulerEvent::BoundarySkipConsumed { .. }
                    | SchedulerEvent::TurnOrderReversed { .. }
            ) {
                return Err(invalid_state("Turn work was recorded before its agenda"));
            }
            continue;
        };
        let live_at_event = |seat| state.player(seat).is_ok() && !departed.contains(&seat);
        // One authored skip can affect several opponents, each exactly once.
        // All recipients must share the same turn, count, boundary and scope.
        let mut register_skip = |source: &TurnGrantSource, player: SeatId, count, target| {
            let key = (source.stack, source.instruction.clone());
            if grants.contains(&key) {
                return false;
            }
            let request = (elapsed, source.object, count, target);
            let (first, recipients) = skip_grants
                .entry(key)
                .or_insert_with(|| (request, BTreeSet::new()));
            *first == request && recipients.insert(player)
        };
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
                if skip_grants.contains_key(&(source.stack, source.instruction.clone()))
                    || !grants.insert((source.stack, source.instruction.clone()))
                {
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
                    || !(1..=10).contains(count)
                    || !register_skip(source, *player, *count, None)
                    || agenda.schedule_skip(*player, *count, live_at_event)?.id != *grant
                {
                    return Err(invalid_state("Saved turn skip differs from its grant"));
                }
            }
            SchedulerEvent::BoundarySkipScheduled {
                player,
                grant,
                boundary,
                count,
                scope,
                turn_number,
                source,
            } => {
                use crate::game::artifacts::instruction::TurnSkipScope;
                if !super::turn_agenda::source_is_well_formed(source)
                    || *turn_number != elapsed
                    || *count != 1
                    || (*scope != TurnSkipScope::Next && *boundary != SkippableBoundary::CombatPhase)
                    || !register_skip(source, *player, *count, Some((*boundary, *scope)))
                {
                    return Err(invalid_state("Saved boundary skip lost its unique source"));
                }
                let replayed = if *scope == TurnSkipScope::Next {
                    agenda.schedule_boundary_skip(
                        *player,
                        *boundary,
                        *count,
                        Some(source.clone()),
                        live_at_event,
                    )?
                } else {
                    agenda.schedule_scoped_combat_skip(
                        *player,
                        *scope,
                        *turn_number,
                        Some(source.clone()),
                        live_at_event,
                    )?
                };
                if replayed != *grant {
                    return Err(invalid_state("Saved boundary skip differs from its grant"));
                }
            }
            SchedulerEvent::BoundarySkipConsumed {
                player,
                grant,
                boundary,
                turn_number,
            } => {
                if *turn_number != elapsed
                    || *player != agenda.current().player
                    || !live_at_event(*player)
                    || agenda.consume_scheduled_boundary_skip(*player, *boundary, elapsed)?
                        != Some(*grant)
                {
                    return Err(invalid_state("Saved boundary skip changed its active grant"));
                }
            }
            SchedulerEvent::TurnOrderReversed { count, source } => {
                if !super::turn_agenda::source_is_well_formed(source)
                    || skip_grants.contains_key(&(source.stack, source.instruction.clone()))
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
                agenda.note_turn_began(entry.player, *number);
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
            SchedulerEvent::ExtraTurnSkippedByStatic { entry, .. } => {
                if begun.is_some()
                    || agenda.pop_extra_skipped_by_static().as_ref() != Some(entry)
                {
                    return Err(invalid_state(
                        "Saved agenda statically skipped a different extra turn",
                    ));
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

pub fn directed_from(state: &State, anchor: SeatId, include_anchor: bool) -> Vec<SeatId> {
    directed_roster(
        state.players(),
        anchor,
        include_anchor,
        turn(state).direction,
        |player| player.in_game,
    )
}

pub fn directed_roster(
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

pub fn unique_seats(seats: &[SeatId]) -> Option<BTreeSet<SeatId>> {
    let mut seen = BTreeSet::new();
    for &seat in seats {
        if !seen.insert(seat) {
            return None;
        }
    }
    Some(seen)
}

pub fn validate_apnap_subset(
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

pub fn order_apnap_subset(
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

pub fn successor_step(step: Step) -> Option<Step> {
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

/// CR 702.62a: Return `(object, time_counters)` for every live exiled card
/// owned by `active` carrying a Suspend designation and at least one time
/// counter, in deterministic exile zone order.
pub fn suspend_upkeep_candidates(host: &dyn SchedulerFlowsHost, state: &State, active: SeatId) -> Vec<(ObjectRef, u32)> {
    if !live(state, active) {
        return Vec::new();
    }
    state
        .objects_in(active, Zone::Exile)
        .iter()
        .filter_map(|&id| {
            let object = state.card(id)?.reference();
            if !host.has_live_suspended(state, active, object) {
                return None;
            }
            let count = state.counter_kind_count(object, CounterKind::Time).ok()?;
            (count > 0).then_some((object, count))
        })
        .collect()
}

/// Return live exiled cards owned by `active` currently carrying a Warp
/// designation whose play permission expires at cleanup.
pub fn warp_cleanup_candidates(host: &dyn SchedulerFlowsHost, state: &State, active: SeatId) -> Vec<ObjectRef> {
    if !live(state, active) {
        return Vec::new();
    }
    state
        .objects_in(active, Zone::Exile)
        .iter()
        .filter_map(|&id| {
            let object = state.card(id)?.reference();
            host.has_live_warped(state, active, object).then_some(object)
        })
        .collect()
}

/// Exact mapping from `TokenCleanup` to the turn agenda's delayed cleanup queue.
pub const fn delayed_cleanup_for_token(cleanup: TokenCleanup) -> DelayedCleanupKind {
    match cleanup {
        TokenCleanup::SacrificeAtEndStep | TokenCleanup::SacrificeCreatedGroupAtEndStep =>
            DelayedCleanupKind::TokenSacrificeAtEndStep,
        TokenCleanup::ExileAtEndStep => DelayedCleanupKind::TokenExileAtEndStep,
        TokenCleanup::ExileAtEndOfCombat => DelayedCleanupKind::TokenExileAtEndOfCombat,
        TokenCleanup::SacrificeAtEndOfCombat => DelayedCleanupKind::TokenSacrificeAtEndOfCombat,
    }
}

/// Exact mapping from Dash / Blitz / Warp printed cast permissions to their
/// delayed end-step cleanup action.
pub const fn delayed_cleanup_for_cast_permission(
    permission: &CastPermission,
) -> Option<DelayedCleanupKind> {
    match permission {
        CastPermission::Dash { .. } => Some(DelayedCleanupKind::DashReturnToHand),
        CastPermission::Blitz { .. } => Some(DelayedCleanupKind::BlitzSacrifice),
        CastPermission::Warp { .. } => Some(DelayedCleanupKind::WarpExile),
        _ => None,
    }
}

/// Exact mapping from a sealed `CastMethod` to its delayed end-step cleanup action.
pub const fn delayed_cleanup_for_cast_method(
    method: CastMethod,
) -> Option<DelayedCleanupKind> {
    match method {
        CastMethod::Warp => Some(DelayedCleanupKind::WarpExile),
        _ => None,
    }
}

/// Retire all scheduled Dash/Blitz/Warp/token-cleanup entries owned by an
/// eliminated seat so multiplayer eliminations leave no dangling grants.
pub fn retire_scheduled_cleanups_on_elimination(
    queue: &mut ScheduledEndCleanupQueue,
    owner: SeatId,
) -> Vec<u64> {
    queue.retire_owner(owner)
}

fn collect_additional_land_play_sources(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &State,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let mut sources = Vec::new();
    for player in state.players() {
        for id in state.objects_in(player.id, Zone::Battlefield) {
            let Some(card) = state.card(*id) else {
                continue;
            };
            if card.phased_out
                || card.face_down
                || !live(state, card.controller)
                || host.synthetic_token_form(state, card.reference()).is_some()
            {
                continue;
            }
            let Some(abilities) = host.active_source_abilities(state, catalog, card.reference())?
            else {
                continue;
            };
            for ability in abilities.programs {
                if !host.component_ability_active(state, catalog, card.reference(), &abilities.registry_owner, &ability.id)? {
                    continue;
                }
                if let crate::game::artifacts::AbilityKind::StaticActionPermission {
                    permission: permission @ StaticActionPermission::AdditionalLandPlay { .. },
                } = ability.kind
                {
                    sources.push(StaticPermissionSource {
                        source: card.reference(),
                        controller: card.controller,
                        permission,
                    });
                }
            }
        }
    }
    Ok(sources)
}

/// Computes `1 + additional_land_plays_for_player(...)` for `active`'s turn-start
/// reset. Allocates nothing and returns `1` immediately when no live phased-in
/// face-up battlefield permanent carries `StaticActionPermission::AdditionalLandPlay`.
pub fn turn_land_plays_allowance(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &State,
    active: SeatId,
) -> Result<u32, Error> {
    let sources = collect_additional_land_play_sources(host, catalog, state)?;
    if sources.is_empty() {
        return Ok(1);
    }
    let bonus = host.additional_land_plays_for_player(state, active, &sources)?;
    1_u32
        .checked_add(bonus)
        .ok_or_else(|| invalid_state("Additional land play allowance overflow"))
}

/// Applies active `StaticActionPermission::AdditionalLandPlay` sources (e.g.
/// *Azusa*, *Oracle of Mul Daya*, *Exploration*, *Rites of Flourishing*,
/// *Ghirapur Orrery*) on top of the base `1` land play set by
/// `State::begin_player_turn`.
pub fn apply_additional_land_plays_at_turn_start(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    active: SeatId,
) -> Result<u32, Error> {
    let allowance = turn_land_plays_allowance(host, catalog, state, active)?;
    if allowance > 1 {
        state.player_mut(active)?.land_plays_remaining = allowance;
    }
    Ok(allowance)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::ManaCost;

    /// Deferred to `np-rules-native`: requires `State::from_fixture`,
    /// `State::begin_player_turn`, `layers::add_until_controller_next_turn`, and `State::eliminate_many`.
    #[cfg(any())]
    fn dummy_card(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Dummy".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[cfg(any())]
    fn players_state(count: usize) -> State {
        let catalog = fixture_catalog_with_tokens(
            vec![dummy_card("30000000-0000-0000-0000-000000000001")],
            vec![],
        )
        .unwrap();
        let players = (0..count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        State::from_fixture(
            &catalog,
            Fixture {
                game_id: "turn-order-test".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards: vec![],
            },
        )
        .unwrap()
    }

    /// Deferred to `np-rules-native`: requires `layers::add_until_controller_next_turn` and `State::eliminate_many`.
    #[cfg(any())]
    #[test]
    fn normal_rotation_expires_changes_at_a_departed_controllers_missing_turn() {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        use crate::game::layers;
        use crate::game::state::{FixtureCard, ObjectKind, Zone};
        let id = "30000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_v6_with_tokens(vec![dummy_card(id)], vec![]).unwrap();
        let mut state = players_state(3);
        let [first, owner, next] = [SeatId(0), SeatId(1), SeatId(2)];
        state.scheduler.turn.active = first;
        state.scheduler.turn.number = 1;
        state.begin_player_turn(first).unwrap();
        events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: first, number: 1,
        })).unwrap();
        initialize_v6_agenda(&mut state).unwrap();
        let target = state.insert_card(FixtureCard {
            definition: id.into(), owner: next, controller: next,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        layers::add_until_controller_next_turn(
            &mut state, &catalog, target, owner, NextTurnCreatureChange::CantAttack,
        ).unwrap();
        state.eliminate_many(&[owner]).unwrap();
        assert!(layers::has_dungeon_turn_change(&state, owner));
        let before = events::tail(&state);
        assert!(matches!(drive_boundary(&mut state).unwrap(),
            Some(TurnBoundary::Begun(entry)) if entry.player == next));
        assert!(departed_turns::has_departed_turn_visit_after(&state, owner, before));
        assert!(!layers::has_dungeon_turn_change(&state, owner));
    }

    /// Pure unit test for direction reversal and APNAP order using `State::new` / direct player state.
    #[cfg(any())]
    #[test]
    fn turn_reversal_and_apnap_order_for_two_and_four_players() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];

        let two = players_state(2);
        assert_eq!(
            directed_roster(two.players(), a, false, Direction::Forward, |p| p.in_game),
            vec![b, a]
        );
        assert_eq!(
            directed_roster(two.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![b, a]
        );
        assert_eq!(
            directed_roster(two.players(), a, true, Direction::Reverse, |p| p.in_game),
            vec![a, b]
        );

        let mut four = players_state(4);
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Forward, |p| p.in_game),
            vec![b, c, d, a]
        );
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![d, c, b, a]
        );
        assert_eq!(
            directed_roster(four.players(), b, true, Direction::Forward, |p| p.in_game),
            vec![b, c, d, a]
        );
        assert_eq!(
            directed_roster(four.players(), b, true, Direction::Reverse, |p| p.in_game),
            vec![b, a, d, c]
        );

        four.eliminate_many(&[d]).unwrap();
        assert_eq!(
            directed_roster(four.players(), a, false, Direction::Reverse, |p| p.in_game),
            vec![c, b, a]
        );
    }

    #[test]
    fn step_skip_resolution_and_resume_classification() {
        let [a, b] = [SeatId(0), SeatId(1)];
        assert_eq!(
            classify_skip_resume(SkippableBoundary::NextTurn),
            TurnSkipResumeKind::TurnStartSkip
        );
        for boundary in [
            SkippableBoundary::UntapStep,
            SkippableBoundary::UpkeepStep,
            SkippableBoundary::DrawStep,
            SkippableBoundary::CombatPhase,
        ] {
            assert_eq!(
                classify_skip_resume(boundary),
                TurnSkipResumeKind::TurnBoundarySkip
            );
        }

        let draw_skip = BoundarySkipEntry {
            id: 1,
            player: a,
            boundary: SkippableBoundary::DrawStep,
            remaining: 1,
            source: None,
        };
        let combat_skip = BoundarySkipEntry {
            id: 2,
            player: a,
            boundary: SkippableBoundary::CombatPhase,
            remaining: 1,
            source: None,
        };
        let other_player = BoundarySkipEntry {
            id: 3,
            player: b,
            boundary: SkippableBoundary::DrawStep,
            remaining: 1,
            source: None,
        };
        assert_eq!(
            resolve_step_skip(Step::Draw, &[draw_skip.clone(), other_player], a).unwrap(),
            Some(Step::PrecombatMain)
        );
        assert_eq!(
            resolve_step_skip(Step::Upkeep, &[draw_skip.clone()], a).unwrap(),
            None
        );
        assert_eq!(
            resolve_step_skip(Step::BeginningCombat, &[combat_skip], a).unwrap(),
            Some(Step::PostcombatMain)
        );
        let competing = BoundarySkipEntry {
            id: 4,
            ..draw_skip.clone()
        };
        assert!(resolve_step_skip(Step::Draw, &[draw_skip.clone(), competing], a).is_err());
        let dup_id = BoundarySkipEntry {
            player: b,
            ..draw_skip.clone()
        };
        assert!(resolve_step_skip(Step::Draw, &[draw_skip, dup_id], a).is_err());
    }

    #[test]
    fn token_and_cast_permission_cleanup_mappings_are_exact() {
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::SacrificeAtEndStep),
            DelayedCleanupKind::TokenSacrificeAtEndStep
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::ExileAtEndStep),
            DelayedCleanupKind::TokenExileAtEndStep
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::ExileAtEndOfCombat),
            DelayedCleanupKind::TokenExileAtEndOfCombat
        );
        assert_eq!(
            delayed_cleanup_for_token(TokenCleanup::SacrificeAtEndOfCombat),
            DelayedCleanupKind::TokenSacrificeAtEndOfCombat
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Dash { mana: zero }),
            Some(DelayedCleanupKind::DashReturnToHand)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Blitz { mana: zero }),
            Some(DelayedCleanupKind::BlitzSacrifice)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Warp { mana: zero }),
            Some(DelayedCleanupKind::WarpExile)
        );
        assert_eq!(
            delayed_cleanup_for_cast_permission(&CastPermission::Rebound),
            None
        );
        assert_eq!(
            delayed_cleanup_for_cast_method(CastMethod::Warp),
            Some(DelayedCleanupKind::WarpExile)
        );
        assert_eq!(delayed_cleanup_for_cast_method(CastMethod::Printed), None);
    }

    /// Deferred to `np-rules-native`: requires `State::from_fixture`, `fixture_catalog_with_tokens`, and `static_permissions`.
    #[cfg(any())]
    #[test]
    fn additional_land_plays_at_turn_start_respects_scope_and_base_allowance() {
        use crate::game::effects::static_permissions::LandPlayScope;
        use crate::game::state::FixtureCard;

        let [a, b] = [SeatId(0), SeatId(1)];
        let plain = dummy_card("30000000-0000-0000-0000-000000000010");
        let mut azusa = dummy_card("30000000-0000-0000-0000-000000000011");
        azusa.abilities.push(fixture_ability(
            "30000000-0000-0000-0000-000000000011:extra-lands",
            AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 2,
                },
            },
            vec![],
            vec![],
        ));
        let mut rites = dummy_card("30000000-0000-0000-0000-000000000012");
        rites.abilities.push(fixture_ability(
            "30000000-0000-0000-0000-000000000012:all-extra-lands",
            AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::AllPlayers,
                    amount: 1,
                },
            },
            vec![],
            vec![],
        ));
        let catalog = fixture_catalog_v6_with_tokens(vec![plain, azusa, rites], vec![]).unwrap();

        let make_state = |cards: Vec<FixtureCard>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "additional-land-plays-test".into(),
                    seed: 7,
                    first_player: a,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "P0".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "P1".into(),
                            life: 40,
                        },
                    ],
                    cards,
                },
            )
            .unwrap()
        };

        // No AdditionalLandPlay sources: preserves base 1 with zero allocation.
        let mut base = make_state(vec![FixtureCard {
            definition: "30000000-0000-0000-0000-000000000010".into(),
            owner: a,
            controller: a,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }]);
        base.begin_player_turn(a).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut base, a).unwrap(),
            1
        );
        assert_eq!(base.player(a).unwrap().land_plays_remaining, 1);

        // Azusa (+2 controller) + Rites (+1 all players) owned by P0.
        let mut boosted = make_state(vec![
            FixtureCard {
                definition: "30000000-0000-0000-0000-000000000011".into(),
                owner: a,
                controller: a,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: "30000000-0000-0000-0000-000000000012".into(),
                owner: a,
                controller: a,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ]);
        boosted.begin_player_turn(a).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut boosted, a).unwrap(),
            4
        );
        assert_eq!(boosted.player(a).unwrap().land_plays_remaining, 4);

        boosted.begin_player_turn(b).unwrap();
        assert_eq!(
            apply_additional_land_plays_at_turn_start(&catalog, &mut boosted, b).unwrap(),
            2
        );
        assert_eq!(boosted.player(b).unwrap().land_plays_remaining, 2);

        // Phased-out source no longer grants bonus land plays.
        let azusa_id = boosted.objects_in(a, Zone::Battlefield)[0];
        let azusa_ref = boosted.card(azusa_id).unwrap().reference();
        boosted.object_mut(azusa_ref).unwrap().phased_out = true;
        assert_eq!(turn_land_plays_allowance(&catalog, &boosted, a).unwrap(), 2);
    }
}
