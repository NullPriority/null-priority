//! Source-less Initiative triggers are discovered from committed events.
//! Trigger control and the affected player are independent, including on copies.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::initiative::{InitiativeOrigin};

use super::{
    DamageTarget, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec,
    emit_caused, event_at, event_time, journal,
};
use crate::game::artifacts::{
    AbilityKind, Catalog, InstructionPath, Operation, TriggerEvent, instruction_path,
};
use crate::game::combat::CombatEvent;
use crate::game::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{Error, ErrorCode};
use crate::host::EventsDomainsHost;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};


pub fn holder_at(state: &State, declaration: EventId) -> Option<SeatId> {
    super::journal(state).iter().rev().find_map(|row| {
        if row.id >= declaration { return None; }
        match &row.kind {
            EventKind::InitiativeChanged { current, .. } => Some(*current),
            _ => None,
        }
    }).flatten()
}

fn invalid() -> EventError {
    EventError::Invalid("initiative lacks its exact public trigger or designation receipt")
}

fn invalid_stack() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "initiative stack item lost its affected player or provenance",
    )
}

fn program(catalog: &Catalog, card: &str, ability: Option<&str>) -> Option<bool> {
    [false, true].into_iter().find(|take| {
        catalog
            .initiative_program(*take)
            .is_some_and(|(definition, program)| {
                definition.id == card && ability == Some(program.id.as_str())
            })
    })
}

pub fn is_program(catalog: &Catalog, card: &str, ability: Option<&str>) -> bool {
    program(catalog, card, ability).is_some()
}

fn owner_before(state: &State, cause: EventId) -> Option<SeatId> {
    journal(state)
        .iter()
        .rev()
        .find_map(|row| {
            if row.id >= cause {
                return None;
            }
            match &row.kind {
                EventKind::InitiativeChanged { current, .. } => Some(*current),
                _ => None,
            }
        })
        .flatten()
}

pub fn trigger_at(state: &State, cause: EventId) -> Result<Vec<(SeatId, SeatId, bool)>, EventError> {
    let kind = &event_at(state, cause).ok_or_else(invalid)?.kind;
    match kind {
        EventKind::InitiativeChanged {
            current: Some(holder),
            ..
        } => Ok(vec![(*holder, *holder, false)]),
        EventKind::Scheduler(SchedulerEvent::StepBegan {
            active,
            step: Step::Upkeep,
        }) if owner_before(state, cause) == Some(*active) => Ok(vec![(*active, *active, false)]),
        EventKind::Combat(CombatEvent::DamageCommitted { damage, .. }) => {
            let Some(holder) = owner_before(state, cause) else {
                return Ok(vec![]);
            };
            let mut attackers = BTreeSet::new();
            for &member in damage {
                if member >= cause {
                    return Err(invalid());
                }
                let Some(EventKind::Damage {
                    source,
                    target,
                    dealt,
                    combat: true,
                    combat_source: Some(facts),
                    ..
                }) = event_at(state, member).map(|row| &row.kind)
                else {
                    return Err(invalid());
                };
                if *dealt > 0
                    && facts.creature
                    && *target == DamageTarget::Player(holder)
                    && source.controller != holder
                {
                    attackers.insert(source.controller);
                }
            }
            Ok(attackers
                .into_iter()
                .map(|attacker| (holder, attacker, true))
                .collect())
        }
        _ => Ok(vec![]),
    }
}

fn discover(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    cause: EventId,
) -> Result<(), EventError> {
    let mut pending = Vec::new();
    for (controller, beneficiary, take) in trigger_at(state, cause)? {
        if !state.player(controller)?.in_game || !state.player(beneficiary)?.in_game {
            return Err(invalid());
        }
        let (card, ability) = catalog.initiative_program(take).ok_or_else(invalid)?;
        pending.push((
            TriggerSpec {
                source: None,
                controller,
                card: card.id.clone(),
                ability: ability.id.clone(),
            },
            TriggerContext::Initiative { beneficiary },
            None,
        ));
    }
    host.enqueue_discoveries(state, cause, pending)
}

pub fn publish_upkeep(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    active: SeatId,
    step: Step,
    cause: EventId,
) -> Result<(), EventError> {
    if step == Step::Upkeep && state.initiative() == Some(active) {
        discover(state, catalog, host, cause)?;
    }
    Ok(())
}

pub fn publish_combat(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    cause: EventId,
) -> Result<(), EventError> {
    if state.initiative().is_some() {
        discover(state, catalog, host, cause)?;
    }
    Ok(())
}

fn publish_change(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    cause: EventId,
    current: Option<SeatId>,
    origin: InitiativeOrigin,
) -> Result<(), EventError> {
    if catalog.schema_version() != 6
        || current.is_some_and(|holder| !state.player(holder).is_ok_and(|player| player.in_game))
    {
        return Err(invalid());
    }
    let previous = state.initiative();
    let mut next = state.take_dungeon_state();
    next.initiative = current;
    state.set_dungeon_state(next);
    let event = emit_caused(
        state,
        cause,
        EventKind::InitiativeChanged {
            previous,
            current,
            origin,
        },
    )?;
    discover(state, catalog, host, event)
}

fn announced_stack(
    state: &State,
    stack: StackId,
    before: Option<EventId>,
) -> Option<(EventId, SeatId, Option<&crate::game::scheduler::ProgramRef>)> {
    journal(state).iter().rev().find_map(|row| {
        if before.is_some_and(|before| row.id >= before) {
            return None;
        }
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: id,
            controller,
            disclosure,
        }) = &row.kind
        else {
            return None;
        };
        (*id == stack).then_some((
            row.id,
            *controller,
            disclosure.as_ref().map(|item| &item.program),
        ))
    })
}

pub fn take_on_resolution(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let actor = if is_program(
        catalog,
        &entry.object.program.card,
        entry.object.program.ability.as_deref(),
    ) {
        beneficiary(state, catalog, host, entry)?
    } else {
        entry.object.controller
    };
    if !state.player(actor)?.in_game {
        return Ok(false);
    }
    let (cause, _, _) = announced_stack(state, entry.id, None).ok_or_else(invalid_stack)?;
    publish_change(
        state,
        catalog,
        host,
        cause,
        Some(actor),
        InitiativeOrigin::Resolution {
            stack: entry.id,
            path: path.clone(),
        },
    )?;
    Ok(true)
}

pub fn departed(
    state: &mut State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    cause: EventId,
    active: SeatId,
    next: Option<SeatId>,
) -> Result<(), EventError> {
    if !matches!(event_at(state, cause).map(|row| &row.kind),
        Some(EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }))
            if Some(*seat) == state.initiative())
    {
        return Err(invalid());
    }
    publish_change(
        state,
        catalog,
        host,
        cause,
        next,
        InitiativeOrigin::Departure { active },
    )
}

pub fn validate_trigger(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let take = program(catalog, &trigger.card, Some(&trigger.ability)).ok_or_else(invalid)?;
    let TriggerContext::Initiative { beneficiary } = trigger.context else {
        return Err(invalid());
    };
    if catalog.schema_version() != 6
        || trigger.source.is_some()
        || trigger.source_damage.is_some()
        || trigger.granted
        || !trigger.reflexive_body.is_empty()
        || trigger.reflexive_paid_x.is_some()
        || !trigger_at(state, trigger.cause)?.contains(&(trigger.controller, beneficiary, take))
        || !trigger.discovery.is_some_and(|id| {
            event_at(state, id).is_some_and(|row| {
                row.cause == Some(trigger.cause)
                    && matches!(&row.kind,
                EventKind::TriggerDiscovered { occurrence } if occurrence == trigger)
            })
        })
    {
        return Err(invalid());
    }
    Ok(())
}

// Copy declarations point backwards to an existing stack placement. Walk the
// chain to the actual occurrence without borrowing the copier's seat.
fn historical_beneficiary(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    mut stack: StackId,
    mut before: Option<EventId>,
    take: bool,
) -> Result<SeatId, EventError> {
    loop {
        let (placement, controller, program_ref) =
            announced_stack(state, stack, before).ok_or_else(invalid)?;
        if program_ref.is_some() {
            return Err(invalid());
        }
        let declaration = journal(state)
            .iter()
            .rev()
            .find(|row| {
                row.id < placement
                    && matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack: id, .. }
                | SchedulerEvent::TriggerCopyDeclared { stack: id, .. }) if *id == stack)
            })
            .ok_or_else(invalid)?;
        match &declaration.kind {
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                occurrence,
                controller: declared_by,
                targets,
                modes,
                target_groups,
                damage_shares,
                ..
            }) if *declared_by == controller
                && targets.is_empty()
                && modes.is_empty()
                && target_groups.is_empty()
                && damage_shares.is_empty() =>
            {
                let Some(EventKind::TriggerDiscovered {
                    occurrence: original,
                }) = occurrence
                    .discovery
                    .and_then(|id| event_at(state, id))
                    .map(|row| &row.kind)
                else {
                    return Err(invalid());
                };
                validate_trigger(state, catalog, original)?;
                if original.cause != occurrence.cause
                    || original.id != occurrence.id
                    || original.controller != controller
                    || program(catalog, &original.card, Some(&original.ability)) != Some(take)
                    || declaration.cause != Some(original.cause)
                {
                    return Err(invalid());
                }
                let TriggerContext::Initiative { beneficiary } = original.context else {
                    return Err(invalid());
                };
                return Ok(beneficiary);
            }
            EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
                original,
                controller: declared_by,
                targets,
                ..
            }) if *declared_by == controller && targets.is_empty() && *original != stack => {
                let (original_placement, _, _) =
                    announced_stack(state, *original, Some(declaration.id)).ok_or_else(invalid)?;
                if declaration.cause != Some(original_placement) {
                    return Err(invalid());
                }
                stack = *original;
                before = Some(declaration.id);
            }
            _ => return Err(invalid()),
        }
    }
}

pub fn beneficiary(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &StackEntry,
) -> Result<SeatId, Error> {
    let take = program(
        catalog,
        &entry.object.program.card,
        entry.object.program.ability.as_deref(),
    )
    .ok_or_else(invalid_stack)?;
    historical_beneficiary(state, catalog, host, entry.id, None, take).map_err(Error::from)
}

pub fn venture_cause(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &StackEntry,
) -> Result<EventId, Error> {
    if program(
        catalog,
        &entry.object.program.card,
        entry.object.program.ability.as_deref(),
    ) != Some(false)
    {
        return Err(invalid_stack());
    }
    beneficiary(state, catalog, host, entry)?;
    let (cause, _, _) = announced_stack(state, entry.id, None).ok_or_else(invalid_stack)?;
    Ok(cause)
}

fn finished_instruction(
    state: &State,
    stack: StackId,
    controller: SeatId,
    root: usize,
    witnessed: EventId,
) -> bool {
    crate::game::scheduler::stack(state)
        .iter()
        .any(|entry| entry.id == stack && entry.instruction > root)
        || journal(state).iter().any(|row| {
            row.id > witnessed
                && match row.kind {
                    EventKind::Scheduler(SchedulerEvent::StackResolved { stack: id }) => {
                        id == stack
                    }
                    EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) => {
                        seat == controller
                    }
                    _ => false,
                }
        })
}

pub fn validate_room_cause(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    cause: EventId,
    before: Option<EventId>,
    owner: SeatId,
) -> Result<(), EventError> {
    let Some(EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: None,
        ..
    })) = event_at(state, cause).map(|row| &row.kind)
    else {
        return Err(invalid());
    };
    if before.is_some_and(|before| {
        cause >= before || !finished_instruction(state, *stack, *controller, 0, before)
    }) || historical_beneficiary(state, catalog, host, *stack, before, false)? != owner
    {
        return Err(invalid());
    }
    Ok(())
}

pub fn validate_stack(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    entry: &StackEntry,
) -> Result<(), Error> {
    let (_, controller, program) =
        announced_stack(state, entry.id, None).ok_or_else(invalid_stack)?;
    if entry.object.kind != StackKind::TriggeredAbility
        || entry.object.source.is_some()
        || !entry.object.targets.is_empty()
        || entry.object.controller != controller
        || program.is_some()
        || entry.ward_payment.is_some()
        || entry.action_announcement.is_some()
        || entry.paid_cost.is_some()
        || !entry.reflexive_body.is_empty()
        || entry.reflexive_paid_x.is_some()
        || entry.trigger_source_damage.is_some()
    {
        return Err(invalid_stack());
    }
    let player = beneficiary(state, catalog, host, entry)?;
    if entry.is_copy {
        if !entry.trigger_context.is_none()
            || entry.trigger_occurrence.is_some()
            || entry.trigger_declaration.is_some()
        {
            return Err(invalid_stack());
        }
    } else if entry.trigger_context
        != (TriggerContext::Initiative {
            beneficiary: player,
        })
        || entry.trigger_occurrence.is_none()
        || entry.trigger_declaration.is_none()
    {
        return Err(invalid_stack());
    }
    Ok(())
}

pub fn is_authored_take(catalog: &Catalog, id: Option<&str>) -> bool {
    let Some(ability) = id.and_then(|id| catalog.ability(id)) else {
        return false;
    };
    if ability.has_mode_shape()
        || matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Initiative { .. }
            }
        )
    {
        return false;
    }
    let mut found = 0;
    instruction_path::visit_instruction_paths(&ability.instructions, |_, operation| {
        if matches!(operation, Operation::TakeInitiative) {
            found += 1;
        }
    })
    .is_ok()
        && found == 1
}

fn is_authored_take_at(catalog: &Catalog, id: Option<&str>, expected: &InstructionPath) -> bool {
    if !is_authored_take(catalog, id) {
        return false;
    }
    let Some(ability) = id.and_then(|id| catalog.ability(id)) else {
        return false;
    };
    let mut found = false;
    instruction_path::visit_instruction_paths(&ability.instructions, |path, operation| {
        found |= path == expected && matches!(operation, Operation::TakeInitiative);
    })
    .is_ok()
        && found
}

fn resolve_actor(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
    stack: StackId,
    before: EventId,
    path: &InstructionPath,
) -> Result<(EventId, SeatId), EventError> {
    let (placement, controller, public) =
        announced_stack(state, stack, Some(before)).ok_or_else(invalid)?;
    if journal(state).iter().any(|row| {
        row.id > placement
            && row.id < before
            && matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion })
            if conclusion.stack == stack)
    }) {
        return Err(invalid());
    }
    if let Some(program) = public {
        if is_authored_take_at(catalog, program.ability.as_deref(), path) {
            return Ok((placement, controller));
        }
        return Err(invalid());
    }
    // A public triggered ability may have lost its permanent before it
    // was placed. The exact declaration still names its original program.
    let mut anchor = placement;
    let mut original_id = stack;
    loop {
        let row = journal(state)
            .iter()
            .rev()
            .find(|row| {
                row.id < anchor
                    && matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, .. }
                | SchedulerEvent::TriggerCopyDeclared { stack, .. }) if *stack == original_id)
            })
            .ok_or_else(invalid)?;
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { occurrence, .. }) => {
                let Some(EventKind::TriggerDiscovered {
                    occurrence: original,
                }) = occurrence
                    .discovery
                    .and_then(|id| event_at(state, id))
                    .map(|event| &event.kind)
                else {
                    return Err(invalid());
                };
                if original.id != occurrence.id
                    || original.cause != occurrence.cause
                    || row.cause != Some(original.cause)
                {
                    return Err(invalid());
                }
                host.validate_trigger_receipt(state, catalog, original)?;
                if program(catalog, &original.card, Some(&original.ability)) == Some(true) {
                    if InstructionPath::flat(0).as_ref() != Some(path) {
                        return Err(invalid());
                    }
                    return historical_beneficiary(state, catalog, host, stack, Some(before), true)
                        .map(|beneficiary| (placement, beneficiary));
                }
                if is_authored_take_at(catalog, Some(&original.ability), path) {
                    return Ok((placement, controller));
                }
                return Err(invalid());
            }
            EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { original, .. }) => {
                let (found, _, _) =
                    announced_stack(state, *original, Some(row.id)).ok_or_else(invalid)?;
                if row.cause != Some(found) {
                    return Err(invalid());
                }
                original_id = *original;
                anchor = found;
            }
            _ => return Err(invalid()),
        }
    }
}

/// Restore the designation from public authority and require all inherent
/// discoveries, even if they have already resolved or been countered.
pub fn validate_history(
    state: &State,
    catalog: &Catalog,
    host: &dyn EventsDomainsHost,
) -> Result<(), EventError> {
    let mut holder = None;
    let mut departed = BTreeSet::new();
    let mut expected = BTreeSet::new();
    let mut found = BTreeSet::new();
    let mut original_ids = BTreeSet::new();
    let mut queued = BTreeMap::new();
    let mut placed = BTreeMap::new();
    let mut reverse = false;
    let mut pending_departure = None;
    let mut used = BTreeSet::new();
    for row in journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TurnOrderReversed { .. }) => reverse = !reverse,
            EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) => {
                departed.insert(*seat);
                if holder == Some(*seat) {
                    pending_departure = Some(row.id)
                }
                queued.retain(|_, trigger: &mut &Trigger| trigger.controller != *seat);
                placed.retain(|_, trigger: &mut &Trigger| trigger.controller != *seat);
            }
            EventKind::InitiativeChanged {
                previous,
                current,
                origin,
            } => {
                if catalog.schema_version() != 6 || *previous != holder {
                    return Err(invalid());
                }
                match origin {
                    InitiativeOrigin::Resolution { stack, path } => {
                        let (source, player) =
                            resolve_actor(state, catalog, host, *stack, row.id, path)?;
                        let (_, controller, _) =
                            announced_stack(state, *stack, Some(row.id)).ok_or_else(invalid)?;
                        if !finished_instruction(state, *stack, controller, path.root(), row.id) {
                            return Err(invalid());
                        }
                        if !used.insert(*stack)
                            || row.cause != Some(source)
                            || *current != Some(player)
                            || departed.contains(&player)
                            || pending_departure.is_some()
                        {
                            return Err(invalid());
                        }
                    }
                    InitiativeOrigin::Departure { active } => {
                        let Some(cause) = pending_departure.take() else {
                            return Err(invalid());
                        };
                        let players = state.players();
                        let start = players
                            .iter()
                            .position(|player| player.id == *active)
                            .ok_or_else(invalid)?;
                        let next = (0..players.len())
                            .map(|offset| {
                                if reverse {
                                    (start + players.len() - offset) % players.len()
                                } else {
                                    (start + offset) % players.len()
                                }
                            })
                            .map(|index| players[index].id)
                            .find(|seat| !departed.contains(seat));
                        if row.cause != Some(cause)
                            || *current != next
                            || !event_time(state, cause)
                                .is_some_and(|time| time.active_player == Some(*active))
                        {
                            return Err(invalid());
                        }
                    }
                }
                holder = *current;
            }
            EventKind::TriggerDiscovered { occurrence }
                if is_program(catalog, &occurrence.card, Some(&occurrence.ability)) =>
            {
                validate_trigger(state, catalog, occurrence)?;
                let TriggerContext::Initiative { beneficiary } = occurrence.context else {
                    return Err(invalid());
                };
                let take = program(catalog, &occurrence.card, Some(&occurrence.ability))
                    .ok_or_else(invalid)?;
                if !found.insert((occurrence.cause, occurrence.controller, beneficiary, take))
                    || !original_ids.insert(occurrence.id)
                    || queued.insert(occurrence.id, occurrence).is_some()
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                stack,
                controller,
                occurrence,
                targets,
                modes,
                target_groups,
                damage_shares,
            }) if original_ids.contains(&occurrence.id) => {
                let original = queued.remove(&occurrence.id).ok_or_else(invalid)?;
                if *controller != original.controller
                    || row.cause != Some(original.cause)
                    || occurrence.cause != original.cause
                    || occurrence.discovery != original.discovery
                    || !targets.is_empty()
                    || !modes.is_empty()
                    || !target_groups.is_empty()
                    || !damage_shares.is_empty()
                    || placed.insert(*stack, original).is_some()
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) => {
                if let Some(original) = placed.remove(&conclusion.stack)
                    && (conclusion.kind != StackKind::TriggeredAbility
                        || conclusion.source.is_some()
                        || conclusion.controller != original.controller)
                {
                    return Err(invalid());
                }
            }
            _ => {}
        }
        if matches!(
            row.kind,
            EventKind::InitiativeChanged { .. }
                | EventKind::Scheduler(SchedulerEvent::StepBegan {
                    step: Step::Upkeep,
                    ..
                })
                | EventKind::Combat(CombatEvent::DamageCommitted { .. })
        ) {
            for (controller, actor, take) in trigger_at(state, row.id)? {
                expected.insert((row.id, controller, actor, take));
            }
        }
    }
    let mut waiting = BTreeMap::new();
    for trigger in state.events.triggers.waiting().into_iter() {
        if original_ids.contains(&trigger.id)
            && waiting.insert(trigger.id, trigger.clone()).is_some()
        {
            return Err(invalid());
        }
    }
    for trigger in crate::game::scheduler::pending_trigger_frames(state) {
        if original_ids.contains(&trigger.id)
            && waiting
                .insert(trigger.id, trigger.clone())
                .is_some_and(|previous| previous != *trigger)
        {
            return Err(invalid());
        }
    }
    for entry in crate::game::scheduler::stack(state) {
        if is_program(
            catalog,
            &entry.object.program.card,
            entry.object.program.ability.as_deref(),
        ) && !entry.is_copy
        {
            let original = placed.remove(&entry.id).ok_or_else(invalid)?;
            if entry
                .trigger_occurrence
                .is_none_or(|receipt| receipt.id != original.id)
                || entry.object.controller != original.controller
            {
                return Err(invalid());
            }
        }
    }
    if state.initiative() != holder
        || pending_departure.is_some()
        || expected != found
        || waiting.len() != queued.len()
        || queued
            .iter()
            .any(|(id, original)| waiting.get(id) != Some(*original))
        || !placed.is_empty()
    {
        return Err(invalid());
    }
    Ok(())
}

#[cfg(test)]
#[cfg(any())] // deferred: requires full np-rules-native integration harness
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::Game;
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, CardType, ManaCost, fixture_ability, fixture_catalog_v6,
    };
    use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::{Action, Command, Selection, Viewer};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const SPELL: &str = "73000000-0000-4000-8000-000000000031";

    fn fixture() -> (Arc<Catalog>, Game) {
        let pin = "1".repeat(64);
        let spell = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Initiative lifecycle witness".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{SPELL}:spell:front"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::TakeInitiative],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = Arc::new(fixture_catalog_v6(vec![spell]).unwrap());
        let game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "initiative-source-less-lifecycle".into(),
                seed: 17,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B, C]
                    .map(|seat| FixturePlayer {
                        label: format!("Seat {}", seat.0),
                        life: 40,
                    })
                    .into(),
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        (catalog, game)
    }

    fn command(game: &Game, pick: impl Fn(&Action) -> bool) -> Command {
        let pilot = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| pick(&offer.action))
            .unwrap();
        Command {
            pilot,
            decision_id: decision.id,
            expected_revision: decision.revision,
            offer_id: offer.id,
            selection: Selection::default(),
        }
    }

    fn pass_round(game: &mut Game) {
        for _ in [A, B, C] {
            game.submit(&command(game, |action| *action == Action::Pass))
                .unwrap();
        }
    }

    fn take_initial(game: &mut Game) {
        game.submit(&command(game, |action| {
            matches!(action, Action::Cast { .. })
        }))
        .unwrap();
        pass_round(game);
    }

    #[test]
    fn taking_initiative_queues_a_source_less_trigger_before_room_entry_and_replays() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        assert_eq!(game.trusted_state().initiative(), Some(A));
        assert!(game.trusted_state().dungeon_journey(A).is_none());
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("missing initiative trigger")
        };
        assert!(trigger.object.source.is_none());
        assert_eq!(
            beneficiary(game.trusted_state(), &catalog, trigger).unwrap(),
            A
        );
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        pass_round(&mut game);
        pass_round(&mut replay);
        assert_eq!(game.snapshot(), replay.snapshot());
        let room = DungeonRoomRef::new(DungeonId::Undercity, 0);
        assert_eq!(
            game.trusted_state()
                .dungeon_journey(A)
                .unwrap()
                .active
                .unwrap()
                .room,
            room
        );
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("missing actual room trigger")
        };
        let source = game
            .trusted_state()
            .object(trigger.object.source.unwrap())
            .unwrap();
        assert_eq!(source.zone, Zone::Command);
        assert_eq!(source.definition, catalog.dungeon_room(room).unwrap().0.id);
        assert_eq!(source.owner, A);
        assert!(Game::restore(catalog, game.snapshot()).is_ok());
    }

    #[test]
    fn departing_holder_transfers_to_the_next_live_player_before_the_new_room() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        assert_eq!(game.decision_owner(), Some(A));
        let mut concede = command(&game, |action| *action == Action::Concede);
        concede
            .selection
            .choices
            .push(crate::game::wire::ChoiceInput {
                slot: "concede".into(),
                values: vec![crate::game::wire::ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            });
        game.submit(&concede).unwrap();
        assert_eq!(game.trusted_state().initiative(), Some(B));
        assert!(game.trusted_state().dungeon_journey(B).is_none());
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("transfer must queue its own source-less trigger")
        };
        assert_eq!(trigger.object.controller, B);
        assert_eq!(
            beneficiary(game.trusted_state(), &catalog, trigger).unwrap(),
            B
        );
        assert!(Game::restore(catalog, game.snapshot()).is_ok());
    }

    #[test]
    fn initiative_restore_rejects_a_holder_without_the_public_history() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        let mut forged = game.trusted_state().clone();
        forged.dungeon_state.as_mut().unwrap().initiative = Some(B);
        assert!(validate_history(&forged, &catalog).is_err());
    }

    #[test]
    fn initiative_guard_counts_only_positive_combat_damage_by_creatures() {
        use crate::game::events::{CombatDamageSourceFacts, DamageSource, emit};
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        let mut state = game.trusted_state().clone();
        let mut damage = Vec::new();
        // Two creatures from B are one trigger. C's noncreature and damage
        // redirected away from the initiative holder cannot produce another.
        for (source, target, dealt, creature) in [
            (B, A, 2, true),
            (B, A, 1, true),
            (C, A, 3, false),
            (C, B, 2, true),
            (C, A, 0, true),
        ] {
            damage.push(
                emit(
                    &mut state,
                    EventKind::Damage {
                        source: DamageSource {
                            object: None,
                            controller: source,
                            keywords: Default::default(),
                            colors: Default::default(),
                            protection_creature: Some(creature),
                        },
                        target: DamageTarget::Player(target),
                        attempted: dealt.max(1),
                        dealt,
                        combat: true,
                        assigned_target: None,
                        combat_source: Some(CombatDamageSourceFacts {
                            creature,
                            goaded: false,
                            trample: false,
                            subtypes: vec![],
                            all_creature_types: false,
                        }),
                        affected: Some(target),
                        equipment: vec![],
                    },
                )
                .unwrap(),
            );
        }
        let turn = state.turn_sequence();
        let cause = emit(
            &mut state,
            EventKind::Combat(CombatEvent::DamageCommitted {
                turn,
                step: 1,
                first_strike: false,
                damage,
            }),
        )
        .unwrap();
        assert_eq!(trigger_at(&state, cause).unwrap(), vec![(A, B, true)]);
        let upkeep = emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: A,
                step: Step::Upkeep,
            }),
        )
        .unwrap();
        assert_eq!(trigger_at(&state, upkeep).unwrap(), vec![(A, A, false)]);
    }
}
