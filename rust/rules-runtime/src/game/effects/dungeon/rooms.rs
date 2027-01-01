//! The command-zone dungeon and its original triggered abilities (CR 309).
//! Static graph validation lives in the parent. This is the only bridge from
//! an accepted graph transition to cards, events and ordinary stack placement.
use super::{
    DungeonJourney, DungeonRoomRef, DungeonState, DungeonVisit, VentureMode, VentureOutcome,
    VentureProgress, VentureRoomRequest, begin_venture, commit_room_entry,
    complete_active_if_bottommost, next_destinations,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog, TriggerEvent};
use crate::game::effects::invalid_state;
use crate::game::events::{self, EventKind, TriggerContext, TriggerSpec};
use crate::game::scheduler::{self, SchedulerEvent, StackKind};
use crate::game::state::{FixtureCard, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Selection};
use std::collections::{BTreeMap, BTreeSet};

fn validate_destinations(catalog: &Catalog, rooms: &[DungeonRoomRef]) -> Result<(), Error> {
    for &room in rooms {
        let Some((card, ability)) = catalog.dungeon_room(room) else {
            return Err(invalid_state("venture lacks a pinned room program"));
        };
        if catalog.schema_version() != 6
            || !card.has_type(CardType::Dungeon)
            || !matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::DungeonRoom { room: bound }
            } if *bound == room)
            || ability.instructions.is_empty()
        {
            return Err(invalid_state(
                "venture room differs from its pinned program",
            ));
        }
    }
    Ok(())
}

fn command_source(
    catalog: &Catalog,
    state: &State,
    owner: SeatId,
    visit: DungeonVisit,
) -> Result<ObjectRef, Error> {
    let (definition, _) = catalog
        .dungeon_room(visit.room)
        .ok_or_else(|| invalid_state("dungeon definition unavailable"))?;
    let mut sources = state
        .objects_in(owner, Zone::Command)
        .iter()
        .filter_map(|&id| state.card(id))
        .filter(|card| card.definition == definition.id);
    let card = sources
        .next()
        .ok_or_else(|| invalid_state("dungeon lost its command source"))?;
    if sources.next().is_some()
        || card.controller != owner
        || card.owner != owner
        || card.zone != Zone::Command
        || card.kind != ObjectKind::Card
        || card.commander.is_some()
    {
        return Err(invalid_state("dungeon command-zone membership changed"));
    }
    Ok(card.reference())
}

pub(crate) fn begin(
    catalog: &Catalog,
    state: &mut State,
    owner: SeatId,
) -> Result<VentureProgress, Error> {
    begin_with_mode(catalog, state, owner, VentureMode::Ordinary, None)
}

pub(crate) fn begin_with_mode(
    catalog: &Catalog,
    state: &mut State,
    owner: SeatId,
    mode: VentureMode,
    authority: Option<events::EventId>,
) -> Result<VentureProgress, Error> {
    let mut next = state.dungeon_state.clone().unwrap_or_default();
    let result = begin_venture(&mut next, state, owner, mode)?;
    match &result {
        VentureProgress::Pending(request) => {
            validate_destinations(catalog, request.destinations())?
        }
        VentureProgress::Complete(outcome) => {
            publish(catalog, state, next, outcome, mode, authority)?
        }
    }
    Ok(result)
}

pub(crate) fn validate_choice(
    catalog: &Catalog,
    state: &State,
    request: &VentureRoomRequest,
    actor: SeatId,
) -> Result<(), Error> {
    if request.initiative_changed().is_some()
        || !crate::game::effects::venture_limits::can_venture(state, catalog, actor)?
    {
        return Err(invalid_state(
            "venture continuation lacks its original authorization",
        ));
    }
    request.validate(
        state,
        &state.dungeon_state.clone().unwrap_or_default(),
        actor,
    )?;
    validate_destinations(catalog, request.destinations())
}

#[cfg(test)]
pub(crate) fn resume(
    catalog: &Catalog,
    state: &mut State,
    request: VentureRoomRequest,
    selection: &Selection,
    actor: SeatId,
) -> Result<(), Error> {
    resume_with_authority(catalog, state, request, selection, actor, None)
}

pub(crate) fn resume_with_authority(
    catalog: &Catalog,
    state: &mut State,
    request: VentureRoomRequest,
    selection: &Selection,
    actor: SeatId,
    authority: Option<events::EventId>,
) -> Result<(), Error> {
    validate_choice(catalog, state, &request, actor)?;
    let mut next = state.dungeon_state.clone().unwrap_or_default();
    let mode = request.mode();
    let outcome = request.resume(&mut next, state, selection, actor)?;
    publish(catalog, state, next, &outcome, mode, authority)
}

fn retire_source(
    state: &mut State,
    owner: SeatId,
    visit: DungeonVisit,
    source: ObjectRef,
) -> Result<events::EventId, Error> {
    state.move_object(source, Zone::Outside, None)?;
    Ok(events::emit(
        state,
        EventKind::DungeonCompleted {
            owner,
            visit,
            source,
        },
    )?)
}

fn publish(
    catalog: &Catalog,
    state: &mut State,
    next: DungeonState,
    outcome: &VentureOutcome,
    mode: VentureMode,
    authority: Option<events::EventId>,
) -> Result<(), Error> {
    let owner = outcome.player;
    let visit = outcome.entered;
    validate_destinations(catalog, &[visit.room])?;
    let (definition, ability) = catalog
        .dungeon_room(visit.room)
        .ok_or_else(|| invalid_state("room definition disappeared"))?;
    // A subsequent venture can retire a bottommost dungeon while its earlier
    // abilities are on the stack. They retain their original source reference.
    let mut staged = state.clone();
    let previous = state.dungeon_journey(owner).and_then(|j| j.active);
    let (existing, completed) = match previous {
        Some(old) => {
            let source = command_source(catalog, state, owner, old)?;
            if old.room.is_bottommost() {
                (None, Some(retire_source(&mut staged, owner, old, source)?))
            } else {
                (Some(source), None)
            }
        }
        None => (None, None),
    };
    let source = match existing {
        Some(source) => source,
        None => staged.insert_card(
            FixtureCard {
                definition: definition.id.clone(),
                owner,
                controller: owner,
                zone: Zone::Command,
                commander: false,
                tapped: false,
            },
            ObjectKind::Card,
        )?,
    };
    staged.set_dungeon_state(next);
    let event = EventKind::DungeonEntered {
        owner,
        visit,
        source,
        mode,
    };
    let cause = match (mode, authority) {
        (VentureMode::Undercity, Some(cause)) => {
            events::initiative::validate_room_cause(&staged, catalog, cause, None, owner)?;
            events::emit_caused(&mut staged, cause, event)?
        }
        (VentureMode::Ordinary, None) => events::emit(&mut staged, event)?,
        _ => {
            return Err(invalid_state(
                "dungeon traversal lacks its exact resolution authority",
            ));
        }
    };
    events::occurrences::enqueue_discovery_with_multipliers(
        &mut staged,
        catalog,
        cause,
        TriggerSpec {
            source: Some(source),
            controller: owner,
            card: definition.id.clone(),
            ability: ability.id.clone(),
        },
        TriggerContext::None,
        None,
        true,
    )?;
    // Preserve adjacent completion and entry receipts on the new-venture path.
    if let Some(completed) = completed {
        events::occurrences::publish_dungeon_completion_observers(&mut staged, catalog, completed)?;
    }
    *state = staged;
    Ok(())
}

fn outstanding(state: &State, source: ObjectRef) -> bool {
    events::has_waiting_trigger_from(state, source)
        || scheduler::pending_trigger_frames(state).any(|trigger| trigger.source == Some(source))
        || scheduler::stack(state).iter().any(|entry| {
            !entry.is_copy
                && entry.trigger_occurrence.is_some()
                && entry.object.kind == StackKind::TriggeredAbility
                && entry.object.source == Some(source)
        })
}

/// Include original pending triggers and original stack objects from *every*
/// room of this incarnation. A spell or effect copying a trigger cannot delay
/// the state-based action after the original has left the stack.
pub(crate) fn ready(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
) -> Result<Vec<(SeatId, DungeonVisit, ObjectRef)>, Error> {
    let mut result = Vec::new();
    if state.dungeon_state.is_some() {
        for &owner in apnap {
            if let Some(visit) = state.dungeon_journey(owner).and_then(|j| j.active)
                && visit.room.is_bottommost()
            {
                let source = command_source(catalog, state, owner, visit)?;
                if !outstanding(state, source) {
                    result.push((owner, visit, source));
                }
            }
        }
    }
    Ok(result)
}

pub(crate) fn finish(
    catalog: &Catalog,
    state: &mut State,
    owner: SeatId,
    visit: DungeonVisit,
    source: ObjectRef,
) -> Result<(), Error> {
    let mut next = state
        .dungeon_state
        .clone()
        .ok_or_else(|| invalid_state("missing dungeon"))?;
    if next.journey(owner).and_then(|j| j.active) != Some(visit)
        || source != command_source(catalog, state, owner, visit)?
        || outstanding(state, source)
        || complete_active_if_bottommost(next.journey_mut(owner), owner)?.is_none()
    {
        return Err(invalid_state("dungeon completion pass expired"));
    }
    let mut staged = state.clone();
    let completed = retire_source(&mut staged, owner, visit, source)?;
    staged.set_dungeon_state(next);
    events::occurrences::publish_dungeon_completion_observers(&mut staged, catalog, completed)?;
    *state = staged;
    Ok(())
}

/// Replay only authoritative public movement and scheduler records. The room
/// card is not a deck card and must never be restored into a playable zone.
/// Rebuild each entered path, and distinguish queued originals, ordered target
/// decisions, announced triggers, copies, countered triggers and new visits.
pub(crate) fn validate_history(catalog: &Catalog, state: &State) -> Result<(), Error> {
    let dungeon_cards: Vec<_> = state
        .cards()
        .filter(|card| {
            catalog
                .card(&card.definition)
                .is_some_and(|d| d.has_type(CardType::Dungeon))
        })
        .collect();
    let rows = events::journal(state);
    if dungeon_cards.is_empty()
        && state.dungeon_state.is_none()
        && !rows.iter().any(|row| {
            matches!(
                row.kind,
                EventKind::DungeonEntered { .. } | EventKind::DungeonCompleted { .. }
            )
        })
    {
        return Ok(());
    }
    let mut journeys = BTreeMap::<SeatId, DungeonJourney>::new();
    let mut sources = BTreeMap::new();
    let mut seen_sources = BTreeSet::new();
    let mut queued = BTreeMap::new();
    let mut placed = BTreeMap::new();
    let mut entered = BTreeSet::new();
    let mut initiative_parents = BTreeSet::new();
    let mut discovered = BTreeSet::new();
    let mut ids = BTreeSet::new();
    let invalid = || invalid_state("invalid dungeon movement or original trigger receipt");
    for (index, row) in rows.iter().enumerate() {
        match &row.kind {
            EventKind::DungeonEntered {
                owner,
                visit,
                source,
                mode,
            } => {
                match (*mode, row.cause) {
                    (VentureMode::Undercity, Some(cause)) if initiative_parents.insert(cause) => {
                        events::initiative::validate_room_cause(
                            state,
                            catalog,
                            cause,
                            Some(row.id),
                            *owner,
                        )?
                    }
                    (VentureMode::Ordinary, None) => {}
                    _ => return Err(invalid()),
                }
                validate_destinations(catalog, &[visit.room])?;
                let (definition, _) = catalog.dungeon_room(visit.room).ok_or_else(invalid)?;
                let card = state.card(source.id).ok_or_else(invalid)?;
                let journey = journeys.entry(*owner).or_default();
                if source.incarnation != 0
                    || card.owner != *owner
                    || card.definition != definition.id
                    || journey.active.is_some_and(|v| v.room.is_bottommost())
                    || !next_destinations(journey, *mode).contains(&visit.room)
                {
                    return Err(invalid());
                }
                if journey.active.is_some() {
                    if sources.get(owner) != Some(source) {
                        return Err(invalid());
                    }
                } else if !seen_sources.insert(source.id)
                    || sources.insert(*owner, *source).is_some()
                {
                    return Err(invalid());
                }
                let replay = commit_room_entry(journey, *owner, visit.room, None)?;
                if replay.entered != *visit {
                    return Err(invalid());
                }
                entered.insert(row.id);
            }
            EventKind::TriggerDiscovered { occurrence } if entered.contains(&occurrence.cause) => {
                events::validate_trigger_receipt(state, catalog, occurrence)?;
                if occurrence.discovery != Some(row.id) || !ids.insert(occurrence.id) {
                    return Err(invalid());
                }
                queued.insert(occurrence.id, occurrence);
                discovered.insert(occurrence.cause);
            }
            EventKind::Scheduler(SchedulerEvent::TriggerUnavailable { trigger })
                if ids.contains(trigger) =>
            {
                let original = queued.remove(trigger).ok_or_else(invalid)?;
                if row.cause != Some(original.cause)
                    || catalog.ability(&original.ability).is_none_or(|ability| {
                        ability.targets.is_empty() && ability.target_groups.is_empty()
                    })
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                stack,
                controller,
                occurrence,
                ..
            }) if ids.contains(&occurrence.id) || entered.contains(&occurrence.cause) => {
                let original = queued.remove(&occurrence.id).ok_or_else(invalid)?;
                if *controller != original.controller
                    || occurrence.cause != original.cause
                    || row.cause != Some(original.cause)
                    || occurrence.discovery != original.discovery
                    || placed.insert(*stack, (row.id, original)).is_some()
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) => {
                if let Some((_, original)) = placed.remove(&conclusion.stack)
                    && (conclusion.kind != StackKind::TriggeredAbility
                        || conclusion.source != original.source
                        || conclusion.controller != original.controller)
                {
                    return Err(invalid());
                }
            }
            EventKind::DungeonCompleted {
                owner,
                visit,
                source,
            } => {
                let journey = journeys.get_mut(owner).ok_or_else(invalid)?;
                let held = queued.values().any(|t| t.source == Some(*source))
                    || placed.values().any(|(_, t)| t.source == Some(*source));
                if journey.active != Some(*visit)
                    || sources.remove(owner) != Some(*source)
                    || complete_active_if_bottommost(journey, *owner)?.is_none()
                    || (held
                        && !matches!(rows.get(index + 1).map(|r| &r.kind),
                        Some(EventKind::DungeonEntered { owner: next, .. }) if next == owner))
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) => {
                journeys.remove(seat);
                sources.remove(seat);
                queued.retain(|_, t| t.controller != *seat);
                placed.retain(|_, (_, t)| t.controller != *seat);
            }
            _ => {}
        }
    }
    if entered != discovered
        || state
            .dungeon_state
            .as_ref()
            .map(|ds| &ds.journeys)
            .filter(|journeys| !journeys.is_empty())
            != (!journeys.is_empty()).then_some(&journeys)
    {
        return Err(invalid());
    }
    let mut waiting = BTreeMap::new();
    for card in dungeon_cards {
        let active = sources
            .get(&card.owner)
            .is_some_and(|source| source.id == card.id);
        if !seen_sources.contains(&card.id)
            || card.kind != ObjectKind::Card
            || card.commander.is_some()
            || card.owner != card.controller
            || (active && (card.zone != Zone::Command || card.incarnation != 0))
            || (!active && (card.zone != Zone::Outside || card.incarnation != 1))
        {
            return Err(invalid());
        }
        let source = ObjectRef {
            id: card.id,
            incarnation: 0,
        };
        for t in events::waiting_triggers_for_source(state, source) {
            if state.player(t.controller)?.in_game && waiting.insert(t.id, t).is_some() {
                return Err(invalid());
            }
        }
    }
    // TriggerOrder still mirrors the queue. TriggerTarget has taken ownership.
    for t in scheduler::pending_trigger_frames(state) {
        if ids.contains(&t.id) && waiting.insert(t.id, t.clone()).is_some_and(|old| old != *t) {
            return Err(invalid());
        }
    }
    if waiting.len() != queued.len() || queued.iter().any(|(id, t)| waiting.get(id) != Some(*t)) {
        return Err(invalid());
    }
    for entry in scheduler::stack(state) {
        if !catalog
            .card(&entry.object.program.card)
            .is_some_and(|d| d.has_type(CardType::Dungeon))
        {
            continue;
        }
        if events::initiative::is_program(
            catalog,
            &entry.object.program.card,
            entry.object.program.ability.as_deref(),
        ) {
            continue;
        }
        if entry.object.kind != StackKind::TriggeredAbility
            || entry.ward_payment.is_some()
            || !entry.reflexive_body.is_empty()
            || entry.reflexive_paid_x.is_some()
        {
            return Err(invalid());
        }
        if entry.is_copy {
            if entry.trigger_occurrence.is_some()
                || entry.trigger_declaration.is_some()
                || !entry.object.source.is_some_and(|source| {
                    source.incarnation == 0
                        && seen_sources.contains(&source.id)
                        && state
                            .card(source.id)
                            .is_some_and(|card| card.definition == entry.object.program.card)
                })
            {
                return Err(invalid());
            }
            continue;
        }
        let (announced, original) = placed.remove(&entry.id).ok_or_else(invalid)?;
        if entry.trigger_declaration != Some(announced)
            || entry.trigger_occurrence.is_none_or(|r| r.id != original.id)
            || entry.object.source != original.source
            || entry.object.controller != original.controller
            || entry.object.program.ability.as_ref() != Some(&original.ability)
        {
            return Err(invalid());
        }
    }
    if !placed.is_empty() {
        return Err(invalid());
    }
    Ok(())
}
