//! Temporary spell-granted stack activations. The layer gates live offers.
//! The committed stack uses the provider's immutable child and historical receipts.

use super::{EffectProgress, completed, invalid_state};
use crate::game::artifacts::continuous::GrantedAbility;
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::temporary_activation::bound_bounce;
use crate::game::artifacts::{AbilityDefinition, Catalog};
use crate::game::events::{self, Event, EventKind};
use crate::game::layers::{self, CharacteristicRead, Modifier};
use crate::game::scheduler::{self, SchedulerEvent, StackEntry, StackKind};
use crate::game::state::{ObjectRef, StackId, State};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

pub(crate) fn definition<'a>(catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition> {
    if catalog.schema_version() != 6 || catalog.ability(id).is_some() {
        return None;
    }
    let (owner, _) = id.split_once(":ability:granted:front:n")?;
    catalog
        .card(owner)?
        .abilities
        .iter()
        .filter_map(bound_bounce)
        .find(|child| child.id == id)
}

fn grant_body<'a>(
    state: &State,
    catalog: &'a Catalog,
    row: &Event,
) -> Option<&'a AbilityDefinition> {
    let EventKind::TemporaryActivationGranted { recipient, stack } = row.kind else {
        return None;
    };
    let parent = events::event_at(state, row.cause?)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: added,
        disclosure: Some(ref declaration),
        ..
    }) = parent.kind
    else {
        return None;
    };
    if parent.id >= row.id || added != stack || !state.recognized_incarnation(recipient) {
        return None;
    }
    let caster = catalog.card(&declaration.program.card)?;
    let spell = caster
        .abilities
        .iter()
        .find(|spell| Some(spell.id.as_str()) == declaration.program.ability.as_deref())?;
    let child = bound_bounce(spell)?;
    let mut selected = parent
        .cause
        .and_then(|id| events::event_at(state, id))
        .and_then(|event| {
            let EventKind::SpellCast {
                source,
                ability,
                targets,
                ..
            } = &event.kind
            else {
                return None;
            };
            let [target] = targets.as_slice() else {
                return None;
            };
            (*source == declaration.source && ability == &spell.id).then_some(*target)
        })
        .or_else(|| {
            let copy = copy_declaration(state, stack)?;
            let EventKind::TemporaryGrantCopyDeclared {
                target,
                activation: None,
                ref program,
                source,
                ..
            } = copy.kind
            else {
                return None;
            };
            (copy.id < parent.id && *program == declaration.program && source == declaration.source)
                .then_some(target)
        });
    for event in events::events_after(state, parent.id)
        .iter()
        .take_while(|event| event.id < row.id)
    {
        match &event.kind {
            EventKind::TargetsAnnounced {
                stack: original,
                targets,
                ..
            } if *original == stack && event.cause == Some(parent.id) && selected.is_none() => {
                let [target] = targets.as_slice() else {
                    return None;
                };
                selected = Some(*target);
            }
            EventKind::Scheduler(
                SchedulerEvent::SpellTargetChanged {
                    stack: changed,
                    previous,
                    replacement,
                    ..
                }
                | SchedulerEvent::StackSingleTargetChanged {
                    stack: changed,
                    previous,
                    replacement,
                    ..
                },
            ) if *changed == stack => {
                if selected != Some(*previous) {
                    return None;
                }
                selected = Some(*replacement);
            }
            EventKind::Scheduler(SchedulerEvent::StackTargetsChanged {
                stack: changed,
                previous,
                replacements,
                ..
            }) if *changed == stack => {
                let [old] = previous.as_slice() else {
                    return None;
                };
                let [new] = replacements.as_slice() else {
                    return None;
                };
                if selected != Some(*old) || old == new {
                    return None;
                }
                selected = Some(*new);
            }
            EventKind::Scheduler(
                SchedulerEvent::StackResolved { stack: gone }
                | SchedulerEvent::StackFizzled { stack: gone, .. }
                | SchedulerEvent::StackCountered { stack: gone, .. }
                | SchedulerEvent::StackRemovedByEffect { stack: gone, .. },
            ) if *gone == stack => {
                return None;
            }
            _ => {}
        }
    }
    (selected == Some(Target::Object { object: recipient })).then_some(child)
}

pub(super) fn publish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let fail = || invalid_state("temporary activation lost its resolving spell and target");
    if catalog.schema_version() != 6
        || entry.object.kind != StackKind::Spell
        || !entry.targets_checked
        || entry.instruction != 0
        || scheduler::stack(state).last() != Some(entry)
    {
        return Err(fail());
    }
    let Some(recipient) = super::bindings::legal_target_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    let announcement = entry.public_announcement.ok_or_else(fail)?;
    let grant = events::emit_caused(
        state,
        announcement,
        EventKind::TemporaryActivationGranted {
            recipient,
            stack: entry.id,
        },
    )?;
    if !events::event_at(state, grant).is_some_and(|row| grant_body(state, catalog, row).is_some())
    {
        return Err(fail());
    }
    layers::add_until_end_of_turn_set(
        state,
        catalog,
        &[recipient],
        Modifier {
            granted_abilities: vec![GrantedAbility::TemporaryActivated { grant }],
            ..Modifier::default()
        },
    )?;
    Ok(completed(true))
}

pub(crate) fn active<'a>(
    frame: &CharacteristicRead<'a>,
    source: ObjectRef,
) -> Result<Vec<&'a AbilityDefinition>, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    if catalog.schema_version() != 6 || !events::journal(state).iter().rev()
        .take_while(|row| events::event_time(state, row.id)
            .is_some_and(|at| at.turn_sequence == state.turn_sequence()))
        .any(|row| matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source))
    {
        return Ok(Vec::new());
    }
    let mut ids = BTreeSet::new();
    let mut active = Vec::new();
    for grant in layers::active_granted_abilities(frame, source)? {
        let GrantedAbility::TemporaryActivated { grant } = grant else {
            continue;
        };
        let Some(row) = events::event_at(state, grant) else {
            continue;
        };
        if !matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source)
            || !events::event_time(state, grant)
                .is_some_and(|when| when.turn_sequence == state.turn_sequence())
        {
            continue;
        }
        if let Some(child) = grant_body(state, catalog, row)
            && ids.insert(child.id.as_str())
        {
            active.push(child);
        }
    }
    Ok(active)
}

fn copy_declaration(state: &State, id: StackId) -> Option<&Event> {
    events::journal(state).iter().find(|row| {
        matches!(row.kind,
        EventKind::TemporaryGrantCopyDeclared { copy, .. } if copy == id)
    })
}

pub(crate) fn publish_copy(
    catalog: &Catalog,
    state: &mut State,
    original: StackId,
    copy: StackId,
) -> Result<(), Error> {
    let fail = || invalid_state("temporary grant copy lost its original declaration");
    let entries = scheduler::stack(state);
    let Some(new) = entries.last().filter(|entry| entry.id == copy) else {
        return Err(fail());
    };
    let Some(id) = new.object.program.ability.as_deref() else {
        return Ok(());
    };
    let relevant = match new.object.kind {
        StackKind::Spell => catalog.ability(id).and_then(bound_bounce).is_some(),
        StackKind::ActivatedAbility => definition(catalog, id).is_some(),
        StackKind::TriggeredAbility => false,
    };
    if !relevant {
        return Ok(());
    }
    let parent = entries
        .iter()
        .find(|entry| entry.id == original)
        .ok_or_else(fail)?;
    let activation = if new.object.kind == StackKind::ActivatedAbility {
        Some(
            parent
                .action_announcement
                .or_else(|| {
                    let EventKind::TemporaryGrantCopyDeclared { activation, .. } =
                        copy_declaration(state, original)?.kind
                    else {
                        return None;
                    };
                    activation
                })
                .ok_or_else(fail)?,
        )
    } else {
        None
    };
    let [target] = new.object.targets.as_slice() else {
        return Err(fail());
    };
    let row = EventKind::TemporaryGrantCopyDeclared {
        original,
        copy,
        controller: new.object.controller,
        source: new.object.source.ok_or_else(fail)?,
        program: new.object.program.clone(),
        target: *target,
        activation,
    };
    let announcement = events::journal(state).iter().rev().find(|event| matches!(
        event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == original
    )).ok_or_else(fail)?;
    events::emit_caused(state, announcement.id, row)?;
    Ok(())
}

fn valid_copy(state: &State, catalog: &Catalog, row: &Event) -> bool {
    let EventKind::TemporaryGrantCopyDeclared {
        original,
        copy,
        controller,
        source,
        ref program,
        activation,
        ..
    } = row.kind
    else {
        return false;
    };
    let Some(parent) = row.cause.and_then(|id| events::event_at(state, id)) else {
        return false;
    };
    let observed = matches!(&parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack, disclosure, ..
    }) if *stack == original && match disclosure {
        Some(old) => old.program == *program && (activation.is_none() || old.source == source),
        None => activation.is_some(),
    });
    let placed = events::events_after(state, row.id).iter().any(|event| {
        matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack, controller: seat, disclosure,
        }) if *stack == copy && *seat == controller && match disclosure {
            Some(new) => new.source == source && new.program == *program,
            None => activation.is_some(),
        })
    });
    let Some(id) = program.ability.as_deref() else {
        return false;
    };
    catalog.schema_version() == 6 && parent.id < row.id && original < copy && observed && placed
        && match activation {
            None => catalog.ability(id).and_then(bound_bounce).is_some(),
            Some(lock) => lock < parent.id && definition(catalog, id).is_some()
                && (copy_declaration(state, original).is_some_and(|prior| matches!(prior.kind,
                    EventKind::TemporaryGrantCopyDeclared { activation: Some(event), .. } if event == lock))
                    || events::event_time(state, lock) == events::event_time(state, parent.id)),
        }
}

pub(crate) fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), Error> {
    let mut stacks = BTreeSet::new();
    let mut copies = BTreeSet::new();
    for row in events::journal(state) {
        if let EventKind::TemporaryGrantCopyDeclared { copy, .. } = row.kind
            && (!copies.insert(copy) || !valid_copy(state, catalog, row))
        {
            return Err(invalid_state(
                "temporary grant copy has no exact original placement",
            ));
        }
        let EventKind::TemporaryActivationGranted { stack, .. } = row.kind else {
            continue;
        };
        if catalog.schema_version() != 6 || !stacks.insert(stack)
            || grant_body(state, catalog, row).is_none()
            || !events::events_after(state, row.id).iter().any(|end|
                matches!(end.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack: actual })
                    if actual == stack && events::event_time(state, end.id) == events::event_time(state, row.id)))
        {
            return Err(invalid_state("temporary activation grant has no exact resolved source"));
        }
    }
    Ok(())
}

pub(crate) fn validate_activation(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    id: &str,
) -> Result<(), Error> {
    let fail = || invalid_state("temporary activation lacks its exact grant or committed tap");
    let source = entry.object.source.ok_or_else(fail)?;
    let action = if entry.is_copy {
        let row = copy_declaration(state, entry.id).ok_or_else(fail)?;
        let EventKind::TemporaryGrantCopyDeclared {
            activation: Some(action),
            controller,
            target,
            source: copied_source,
            ref program,
            ..
        } = row.kind
        else {
            return Err(fail());
        };
        if controller != entry.object.controller
            || copied_source != source
            || *program != entry.object.program
            || !valid_copy(state, catalog, row)
            || !scheduler::placement::restored_target_matches(catalog, state, entry, &[target])
        {
            return Err(fail());
        }
        action
    } else {
        entry.action_announcement.ok_or_else(fail)?
    };
    let when = events::event_time(state, action).ok_or_else(fail)?;
    let Some(EventKind::AbilityActivated {
        seat: actor,
        source: announced,
        ability,
        ..
    }) = events::event_at(state, action).map(|row| &row.kind)
    else {
        return Err(fail());
    };
    if *announced != source
        || ability != id
        || (!entry.is_copy && *actor != entry.object.controller)
    {
        return Err(fail());
    }
    let actor = *actor;
    let history = events::journal(state);
    let mut preceding = history.iter().rev().filter(|row| row.id < action);
    let tap = preceding
        .find(|row| {
            events::event_time(state, row.id) == Some(when)
                && events::validate_selected_tap_payment(
                    state,
                    row.id,
                    source,
                    actor,
                    id,
                    CostSlotId::SOURCE,
                    0,
                )
                .is_ok()
        })
        .ok_or_else(fail)?;
    let valid_grant = preceding.any(|row| {
        row.id < tap.id && events::event_time(state, row.id)
            .is_some_and(|grant_at| grant_at.turn_sequence == when.turn_sequence)
            && matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source)
            && grant_body(state, catalog, row).is_some_and(|child| child.id == id)
    });
    if !valid_grant {
        return Err(fail());
    }
    Ok(())
}
