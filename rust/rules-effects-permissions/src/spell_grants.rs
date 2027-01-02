//! Turn-scoped cast benefits. Only accepted cast events use a one-shot grant.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::invalid_state;
use np_card_program::artifacts::cost::{CostPaymentModifier, CostSpec};
use np_card_program::artifacts::instruction::{CastBenefit, validate_cast_benefits};
use np_card_program::artifacts::{AbilityKind, CardType, Operation};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::{ Event, EventError, EventId, EventKind};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{ SchedulerEvent, StackEntry};
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::Error;
use std::collections::BTreeSet;

fn valid_source(state: &State, catalog: &Catalog, row: &Event) -> bool {
    let EventKind::SpellModifiersGranted {
        stack,
        controller,
        benefits,
    } = &row.kind
    else {
        return false;
    };
    let Some(source) = row.cause.and_then(|cause| crate::event_reads::event_at(state, cause)) else {
        return false;
    };
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: announced,
        controller: actor,
        disclosure: Some(disclosure),
    }) = &source.kind
    else {
        return false;
    };
    let Some(ability) = disclosure
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
    else {
        return false;
    };
    catalog.schema_version() == 6
        && source.id < row.id
        && crate::event_reads::event_time(state, row.id).is_some_and(|at| at.turn_sequence > 0)
        && actor == controller
        && stack == announced
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(|card| card.id == disclosure.program.card)
        && validate_cast_benefits(benefits).is_ok()
        && matches!(
            &ability.kind,
            AbilityKind::Activated { .. } | AbilityKind::Triggered { .. }
        )
        && matches!(ability.instructions.as_slice(),
            [Operation::GrantCastBenefits { benefits: authored }] if benefits == authored)
        && !crate::event_reads::events_after(state, source.id)
            .iter()
            .take_while(|event| event.id < row.id)
            .any(|event| {
                matches!(event.kind, EventKind::Scheduler(
                SchedulerEvent::StackResolved { stack: gone, .. }
                    | SchedulerEvent::StackFizzled { stack: gone, .. }
                    | SchedulerEvent::StackCountered { stack: gone, .. }
                    | SchedulerEvent::StackRemovedByEffect { stack: gone, .. }
            ) if gone == *stack)
            })
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    let mut sources = BTreeSet::new();
    for row in crate::event_reads::journal(state) {
        if let EventKind::SpellModifiersGranted { stack, .. } = row.kind {
            let resolved = crate::event_reads::events_after(state, row.id).iter().any(|event|
                matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack: actual })
                    if actual == stack && crate::event_reads::event_time(state, event.id)
                        == crate::event_reads::event_time(state, row.id)));
            if !sources.insert(stack) || !valid_source(state, catalog, row) || !resolved {
                return Err(EventError::Invalid(
                    "cast benefit lacks its exact resolving source",
                ));
            }
        }
    }
    Ok(())
}

pub fn publish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &np_card_program::artifacts::InstructionPath,
    benefits: &[CastBenefit],
) -> Result<(), Error> {
    let fail = || invalid_state("cast benefit requires its sole resolving instruction");
    if state.scheduler.stack.last() != Some(entry)
        || !entry.targets_checked
        || path != &np_card_program::artifacts::InstructionPath::flat(0).ok_or_else(fail)?
        || entry.instruction != 0
        || state.turn_sequence() == 0
        || crate::event_reads::journal(state).iter().any(|event| {
            matches!(event.kind,
            EventKind::SpellModifiersGranted { stack, .. } if stack == entry.id)
        })
    {
        return Err(fail());
    }
    let announcement = entry.public_announcement.ok_or_else(fail)?;
    let id = events::emit_caused(
        state,
        announcement,
        EventKind::SpellModifiersGranted {
            stack: entry.id,
            controller: entry.object.controller,
            benefits: benefits.to_vec(),
        },
    )?;
    if !crate::event_reads::event_at(state, id).is_some_and(|row| valid_source(state, catalog, row)) {
        return Err(fail());
    }
    Ok(())
}

fn applies(benefit: CastBenefit, origin: Zone, facts: Option<&CharacteristicFacts>) -> bool {
    use CastBenefit::*;
    let has = |ty| facts.is_some_and(|facts| facts.has_type(ty));
    match benefit {
        CreatureCascade => has(CardType::Creature),
        NoncreatureCascade => facts.is_some() && !has(CardType::Creature),
        InstantCascade => has(CardType::Instant),
        SorceryCascade => has(CardType::Sorcery),
        HandCascadeThisTurn => origin == Zone::Hand,
        Improvise => true,
    }
}

fn remaining(state: &State, actor: SeatId, bound: Option<EventId>) -> Vec<CastBenefit> {
    let turn = match bound {
        Some(event) => crate::event_reads::event_time(state, event).map_or(0, |stamp| stamp.turn_sequence),
        None => state.turn_sequence(),
    };
    if turn == 0 || !crate::event_reads::has_event_time(state) {
        return Vec::new();
    }
    let history = crate::event_reads::journal(state);
    let end = bound.map_or(history.len(), |event| {
        history.partition_point(|row| row.id < event)
    });
    let history = &history[..end];
    let start = history.partition_point(|row| {
        crate::event_reads::event_time(state, row.id).is_some_and(|at| at.turn_sequence < turn)
    });
    let mut benefits = Vec::new();
    for row in &history[start..] {
        match &row.kind {
            EventKind::SpellModifiersGranted {
                controller,
                benefits: added,
                ..
            } if *controller == actor => benefits.extend(added.iter().copied()),
            EventKind::SpellCast {
                seat,
                origin,
                facts,
                ..
            } if *seat == actor => benefits.retain(|benefit| {
                *benefit == CastBenefit::HandCascadeThisTurn
                    || !applies(*benefit, *origin, facts.as_ref())
            }),
            _ => {}
        }
    }
    benefits
}

pub fn payment_modifiers(
    state: &State,
    actor: SeatId,
    authored: Option<&CostSpec>,
) -> Vec<CostPaymentModifier> {
    let mut modifiers = authored.map_or_else(Vec::new, |cost| cost.payment_modifiers.clone());
    for benefit in remaining(state, actor, None) {
        let modifier = match benefit {
            CastBenefit::Improvise => CostPaymentModifier::Improvise,
            _ => continue,
        };
        if !modifiers.contains(&modifier) {
            modifiers.push(modifier);
        }
    }
    modifiers
}

pub fn cascade_instances(
    state: &State,
    cast: EventId,
    actor: SeatId,
    origin: Zone,
    facts: &CharacteristicFacts,
) -> usize {
    remaining(state, actor, Some(cast))
        .into_iter()
        .filter(|benefit| {
            *benefit != CastBenefit::Improvise && applies(*benefit, origin, Some(facts))
        })
        .count()
}
