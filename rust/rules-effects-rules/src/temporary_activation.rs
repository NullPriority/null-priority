//! Temporary spell-granted stack activations. The layer gates live offers.
//! The committed stack uses the provider's immutable child and historical receipts.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EffectProgress, completed, invalid_state};
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::temporary_activation::bound_bounce;
use np_card_program::artifacts::{AbilityDefinition};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::{ Event, EventKind};
use crate::host::{EffectsRulesHost, MatchContext};
use np_rules_state_data::scheduler::{ SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, StackId, State};
use np_rules_state_data::wire::{Error, Target};
use std::collections::BTreeSet;

pub fn definition<'a>(catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition> {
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
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &'a Catalog,
    row: &Event,
) -> Option<&'a AbilityDefinition> {
    let EventKind::TemporaryActivationGranted { recipient, stack } = row.kind else {
        return None;
    };
    let parent = crate::event_reads::event_at(state, row.cause?)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: added,
        controller,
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
    let selected = parent
        .cause
        .and_then(|id| crate::event_reads::event_at(state, id))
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
    let selected = selected.or_else(|| {
        crate::event_reads::events_after(state, parent.id).iter().take_while(|event| event.id < row.id)
            .find_map(|event| match &event.kind {
                EventKind::TargetsAnnounced { stack: declared, actor, source, ability, targets, .. }
                    if event.cause == Some(parent.id) && *declared == stack
                        && *actor == controller && *source == declaration.source && *ability == spell.id =>
                    match targets.as_slice() { [target] => Some(*target), _ => None },
                _ => None,
            })
    })?;
    host.historical_spell_targets_match(
        catalog, state, parent, row.id, &[selected], &[Target::Object { object: recipient }],
    ).then_some(child)
}

pub fn publish(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: Option<ObjectRef>,
) -> Result<EffectProgress, Error> {
    let fail = || invalid_state("temporary activation lost its resolving spell and target");
    if catalog.schema_version() != 6
        || entry.object.kind != StackKind::Spell
        || !entry.targets_checked
        || entry.instruction != 0
        || state.scheduler.stack.as_slice().last() != Some(entry)
    {
        return Err(fail());
    }
    let Some(recipient) = recipient else {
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
    if !crate::event_reads::event_at(state, grant).is_some_and(|row| grant_body(host, state, catalog, row).is_some())
    {
        return Err(fail());
    }
    host.layers_add_eot_modifier(
        state,
        catalog,
        &[recipient],
        vec![GrantedAbility::TemporaryActivated { grant }],
    )?;
    Ok(completed(true))
}

pub fn active<'a>(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &'a Catalog,
    source: ObjectRef,
) -> Result<Vec<&'a AbilityDefinition>, Error> {
    if catalog.schema_version() != 6 || !crate::event_reads::journal(state).iter().rev()
        .take_while(|row| crate::event_reads::event_time(state, row.id)
            .is_some_and(|at| at.turn_sequence == state.turn_sequence()))
        .any(|row| matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source))
    {
        return Ok(Vec::new());
    }
    let mut ids = BTreeSet::new();
    let mut active = Vec::new();
    for grant in host.layers_active_granted_abilities(state, catalog, source)? {
        let GrantedAbility::TemporaryActivated { grant } = grant else {
            continue;
        };
        let Some(row) = crate::event_reads::event_at(state, grant) else {
            continue;
        };
        if !matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source)
            || !crate::event_reads::event_time(state, grant)
                .is_some_and(|when| when.turn_sequence == state.turn_sequence())
        {
            continue;
        }
        if let Some(child) = grant_body(host, state, catalog, row)
            && ids.insert(child.id.as_str())
        {
            active.push(child);
        }
    }
    Ok(active)
}

fn copy_declaration(state: &State, id: StackId) -> Option<&Event> {
    crate::event_reads::journal(state).iter().find(|row| {
        matches!(row.kind,
        EventKind::TemporaryGrantCopyDeclared { copy, .. } if copy == id)
    })
}

pub fn publish_copy(
    catalog: &Catalog,
    state: &mut State,
    original: StackId,
    copy: StackId,
) -> Result<(), Error> {
    let fail = || invalid_state("temporary grant copy lost its original declaration");
    let entries = state.scheduler.stack.as_slice();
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
    let announcement = crate::event_reads::journal(state).iter().rev().find(|event| matches!(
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
    let Some(parent) = row.cause.and_then(|id| crate::event_reads::event_at(state, id)) else {
        return false;
    };
    let observed = matches!(&parent.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack, disclosure, ..
    }) if *stack == original && match disclosure {
        Some(old) => old.program == *program && (activation.is_none() || old.source == source),
        None => activation.is_some(),
    });
    let placed = crate::event_reads::events_after(state, row.id).iter().any(|event| {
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
                    || crate::event_reads::event_time(state, lock) == crate::event_reads::event_time(state, parent.id)),
        }
}

pub fn validate_journal(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), Error> {
    let mut stacks = BTreeSet::new();
    let mut copies = BTreeSet::new();
    for row in crate::event_reads::journal(state) {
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
            || grant_body(host, state, catalog, row).is_none()
            || !crate::event_reads::events_after(state, row.id).iter().any(|end|
                matches!(end.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack: actual })
                    if actual == stack && crate::event_reads::event_time(state, end.id) == crate::event_reads::event_time(state, row.id)))
        {
            return Err(invalid_state("temporary activation grant has no exact resolved source"));
        }
    }
    Ok(())
}

pub fn validate_activation(
    host: &dyn EffectsRulesHost,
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
            || !host.restored_target_matches(catalog, state, entry, &[target])
        {
            return Err(fail());
        }
        action
    } else {
        entry.action_announcement.ok_or_else(fail)?
    };
    let when = crate::event_reads::event_time(state, action).ok_or_else(fail)?;
    let Some(EventKind::AbilityActivated {
        seat: actor,
        source: announced,
        ability,
        ..
    }) = crate::event_reads::event_at(state, action).map(|row| &row.kind)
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
    let history = crate::event_reads::journal(state);
    let mut preceding = history.iter().rev().filter(|row| row.id < action);
    let tap = preceding
        .find(|row| {
            crate::event_reads::event_time(state, row.id) == Some(when)
                && host
                    .validate_selected_tap_payment(
                        state,
                        row.id,
                        source,
                        actor,
                        id,
                        np_card_program::artifacts::cost::CostSlotId::SOURCE,
                        0,
                    )
                    .is_ok()
        })
        .ok_or_else(fail)?;
    let valid_grant = preceding.any(|row| {
        row.id < tap.id && crate::event_reads::event_time(state, row.id)
            .is_some_and(|grant_at| grant_at.turn_sequence == when.turn_sequence)
            && matches!(row.kind, EventKind::TemporaryActivationGranted { recipient, .. } if recipient == source)
            && grant_body(host, state, catalog, row).is_some_and(|child| child.id == id)
    });
    if !valid_grant {
        return Err(fail());
    }
    Ok(())
}
