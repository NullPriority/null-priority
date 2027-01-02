//! Sealed choices that a stack copy inherits without making a second payment.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::copied_choices::{GiftPromise, Choices};

use super::{ProgramRef, SchedulerEvent, StackEntry, StackKind, invalid_state};
use crate::game::artifacts::action_targets::{DamageShare, DeclaredTargetGroup};
use crate::game::artifacts::cost::ModeId;
use crate::game::artifacts::Catalog;
use crate::game::events::{self, Event, EventId, EventKind, ZoneArrival};
use crate::game::state::{ObjectKind, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;
use crate::host::SchedulerFlowsHost;
use serde::{Deserialize, Serialize};


pub trait ChoicesExt: Sized {
    fn same_selection(&self, prior: &Self) -> bool;
    fn from_paid(host: &dyn SchedulerFlowsHost, catalog: &Catalog, paid: &crate::game::artifacts::cost::PaidCostReceipt) -> Self;
}

impl ChoicesExt for Choices {
    fn same_selection(&self, prior: &Self) -> bool {
        self.gift == prior.gift && self.announced_x == prior.announced_x
            && self.modes == prior.modes && self.shares == prior.shares
            && self.groups.len() == prior.groups.len() && self.groups.iter().zip(&prior.groups)
                .all(|(copy, original)| copy.group == original.group && copy.count == original.count)
    }
    fn from_paid(host: &dyn SchedulerFlowsHost, catalog: &Catalog, paid: &crate::game::artifacts::cost::PaidCostReceipt) -> Self {
        Self {
            gift: host.spell_gift_fish_token_by_id(catalog, &paid.ability)
                .map(|_| paid.declaration.gift_recipient.map_or(GiftPromise::Declined, GiftPromise::Promised)),
            announced_x: paid.declaration.announced_x,
            modes: paid.declaration.modes().to_vec(),
            groups: paid.declaration.target_groups.clone(),
            shares: paid.declaration.damage_shares.clone(),
        }
    }
}

pub fn choices_to_copy(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog, state: &State, original: &StackEntry,
    controller: crate::game::state::SeatId, replacements: Option<&[crate::game::wire::Target]>,
) -> Result<Option<(EventId, Choices)>, Error> {
    if catalog.schema_version() < 6 || original.object.kind != StackKind::Spell {
        return Ok(None);
    }
    let mut choices = if original.is_copy {
        let original_choices = stored_copy(state, original.id);
        if original_choices.is_none() { return Ok(None); }
        checked(host, catalog, state, original, None)
            .ok_or_else(|| invalid_state("spell copy lost its prior choices"))?.1.clone()
    } else {
        let Some(paid) = &original.paid_cost else { return Ok(None) };
        Choices::from_paid(host, catalog, paid)
    };
    if let Some(rebound) = host.latest_retarget_groups(state, original.id) {
        choices.groups = rebound.to_vec();
    }
    if choices == Choices::default() {
        return Ok(None);
    }
    host.validate_public_announcement(catalog, state, original)?;
    let ability = catalog.ability(original.object.program.ability.as_deref().unwrap_or_default())
        .ok_or_else(|| invalid_state("spell copy lost its authored declaration"))?;
    host.validate_stack_declaration_with_x(catalog, original, ability, choices.announced_x)?;
    if let Some(replacements) = replacements && replacements != original.object.targets {
        host.rebind_copy_groups_for_entry(
            state, catalog, controller, ability, original, &mut choices.groups, replacements,
        )?;
    }
    let announcement = original.public_announcement
        .ok_or_else(|| invalid_state("spell copy lost its original announcement"))?;
    Ok(Some((announcement, choices)))
}

pub fn valid_original(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> bool {
    let mut rows = events::journal(state).iter().filter(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::OriginalSpellChoices { stack, .. }) if *stack == entry.id));
    let Some(row) = rows.next() else {
        return entry.is_copy || entry.paid_cost.as_ref().is_none_or(|paid| Choices::from_paid(host, catalog, paid).gift.is_none());
    };
    let (Some(paid), Some(announcement)) = (&entry.paid_cost, entry.public_announcement) else { return false };
    rows.next().is_none() && entry.object.kind == StackKind::Spell && !entry.is_copy
        && entry.action_announcement.is_some_and(|cast| row.cause == Some(cast) && cast < row.id)
        && row.id < announcement && matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::OriginalSpellChoices { declaration, .. })
                if *declaration == Choices::from_paid(host, catalog, paid) && *declaration != Choices::default())
}

pub fn has_original_choices(state: &State, stack: StackId) -> bool {
    events::journal(state).iter().any(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::OriginalSpellChoices { stack: actual, .. }) if *actual == stack))
}

pub fn stored_copy(state: &State, stack: StackId) -> Option<&Event> {
    events::journal(state).iter().find(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices { stack: actual, .. }) if *actual == stack))
}

fn placement<'a>(row: &'a Event, program: &ProgramRef) -> Option<(StackId, ObjectRef)> {
    let EventKind::Scheduler(SchedulerEvent::StackAdded { stack, disclosure: Some(disclosure), .. }) =
        &row.kind else { return None };
    (disclosure.program == *program && disclosure.basis == super::StackDisclosureBasis::PublicSource)
        .then_some((*stack, disclosure.source))
}

pub fn checked<'a>(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog, state: &'a State, entry: &StackEntry, arrival: Option<&ZoneArrival>,
) -> Option<(EventId, &'a Choices)> {
    if !entry.is_copy || entry.object.kind != StackKind::Spell
        || entry.paid_cost.is_some() || entry.action_announcement.is_some() || entry.trigger_occurrence.is_some()
    {
        return None;
    }
    let source = entry.object.source?;
    let mut added = events::event_at(state, entry.public_announcement?)?;
    if placement(added, &entry.object.program)? != (entry.id, source) { return None; }
    let occurrence = match arrival {
        None => {
            let card = state.object(source).ok()?;
            (card.zone == Zone::Stack && !card.face_down).then_some(source)?
        }
        Some(arrival) => {
            if arrival.previous != source || arrival.departure.object != source
                || arrival.departure.origin != Zone::Stack || arrival.departure.physical.is_some()
                || arrival.departure.controller != entry.object.controller
                || arrival.departure.definition != entry.object.program.card
                || arrival.object.id != source.id || source.incarnation.checked_add(1) != Some(arrival.object.incarnation)
                || !matches!(events::event_at(state, arrival.event).map(|row| &row.kind),
                    Some(EventKind::ZoneChanged { origin: Zone::Stack, from: Some(prior), destination, to, .. })
                        if *prior == source && *destination == arrival.destination && to.is_none_or(|to| to == arrival.object))
            {
                return None;
            }
            arrival.object
        }
    };
    let card = host.object_lki(state, occurrence).ok()?;
    let form = card.copied_token_form.as_ref()?;
    if card.kind != ObjectKind::Copy || card.definition != entry.object.program.card
        || form.definition != entry.object.program.card || form.exception.is_some() || form.additional_type.is_some()
    {
        return None;
    }
    let origin = added.cause?;
    let mut proofs = events::journal(state).iter().filter(|row|
        matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices { stack, .. }) if *stack == entry.id));
    let proof = proofs.next()?;
    let EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices { controller, targets, declaration, .. }) =
        &proof.kind else { return None };
    if proofs.next().is_some() || proof.cause != Some(origin) || proof.id >= added.id
        || *controller != entry.object.controller || declaration.modes != entry.triggered_modes
        || declaration.groups != entry.triggered_target_groups || declaration.shares != entry.triggered_damage_shares
        || !host.restored_targets_match(catalog, state, entry, targets)
    {
        return None;
    }
    let mut original_source = form.source;
    let mut edge = events::event_at(state, origin)?;
    loop {
        if edge.id >= added.id { return None; }
        let (ancestor, ancestor_source) = placement(edge, &entry.object.program)?;
        if ancestor_source != original_source { return None; }
        let prior = events::event_at(state, edge.cause?)?;
        if prior.id >= edge.id { return None; }
        if let EventKind::SpellCast { source, ability, announced_x, .. } = &prior.kind {
            let mut seals = events::journal(state).iter().filter(|row|
                matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::OriginalSpellChoices {
                    stack, ..
                }) if *stack == ancestor));
            let seal = seals.next()?;
            if seals.next().is_some() || seal.id <= prior.id || seal.id >= edge.id
                || seal.cause != Some(prior.id)
                || !matches!(&seal.kind, EventKind::Scheduler(SchedulerEvent::OriginalSpellChoices {
                    declaration: original_choices, ..
                }) if declaration.same_selection(original_choices))
            {
                return None;
            }
            return (*source == ancestor_source
                && entry.object.program.ability.as_ref() == Some(ability)
                && announced_x == &declaration.announced_x).then_some((origin, declaration));
        }
        let inherited = stored_copy(state, ancestor)?;
        if inherited.cause != edge.cause || inherited.id >= edge.id
            || !matches!(&inherited.kind, EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices {
                declaration: prior_choices, ..
            }) if declaration.same_selection(prior_choices))
        {
            return None;
        }
        original_source = placement(prior, &entry.object.program)?.1;
        added = edge;
        edge = prior;
    }
}

pub fn recorded_x(state: &State, stack: StackId) -> Option<u32> {
    match &stored_copy(state, stack)?.kind {
        EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices { declaration, .. }) => declaration.announced_x,
        _ => None,
    }
}

pub fn paid_or_inherited_gift(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog, state: &State, entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let bad = || invalid_state("Gift promise differs from its committed spell choices");
    let promise = if entry.is_copy {
        checked(host, catalog, state, entry, None).and_then(|(_, choices)| choices.gift)
    } else {
        if !valid_original(host, state, catalog, entry) {
            return Err(bad());
        }
        entry.paid_cost.as_ref().and_then(|paid| Choices::from_paid(host, catalog, paid).gift)
    };
    match promise.ok_or_else(bad)? {
        GiftPromise::Declined => Ok(None),
        GiftPromise::Promised(recipient) => Ok(Some(recipient)),
    }
}

pub fn announced_x(host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32> {
    checked(host, catalog, state, entry, None)?.1.announced_x
}
