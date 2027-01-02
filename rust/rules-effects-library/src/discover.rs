//! CR 701.57: a discovered spell is cast during resolution or moved to hand.
//! Only cards actually exiled by this instruction enter the random bottom batch.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::discover::{DiscoverMove, DiscoverRequest, Move};

use std::collections::BTreeSet;

use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{CardDefinition, CardLayout, CardType, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{
    EventId, EventKind, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, SchedulerEvent, StackEntry};
use np_rules_state_data::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{DepartureDemand, EffectProgress, EffectsLibraryHost, PaymentQuote, ZoneProgress};

pub const DISCOVER_CAST: &str = "discover_cast";
pub const DISCOVER_OPTION_CAST: &str = "cast";
pub const DISCOVER_OPTION_HAND: &str = "hand";
const DISCOVER_BOTTOM_RNG_STREAM: &str = "discover-bottom";

struct Scan<'a> {
    event: EventId,
    stack: StackId,
    actor: SeatId,
    path: &'a InstructionPath,
    start: EventId,
    limit: u32,
    hit: Option<ObjectRef>,
    missed: &'a [ObjectRef],
}

fn optional_scan_approved(
    host: &dyn EffectsLibraryHost,
    state: &State,
    path: &InstructionPath,
    stack: StackId,
    actor: SeatId,
    start: EventId,
) -> bool {
    matches!(path.children(), [child] if child.branch == InstructionBranch::Optional && child.slot == 0)
        && host.event_at(state, start).is_some_and(|row| {
            matches!(&row.kind,
                EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
                    actor: chooser, stack: parent, path: accepted, ..
                }) if *chooser == actor && *parent == stack && path.parent().as_ref() == Some(accepted))
        })
}

fn scan_receipt<'a>(
    host: &dyn EffectsLibraryHost,
    state: &'a State,
    at: EventId,
) -> Option<Scan<'a>> {
    let row = host.event_at(state, at)?;
    let EventKind::Scheduler(SchedulerEvent::DiscoverScan {
        stack,
        actor,
        path,
        max_mana_value,
        start,
        missed,
        hit,
    }) = &row.kind
    else {
        return None;
    };
    if *start >= at
        || (hit.is_none() && missed.is_empty())
        || !path.children().is_empty()
            && !optional_scan_approved(host, state, path, *stack, *actor, *start)
    {
        return None;
    }
    if missed
        .iter()
        .copied()
        .chain(hit.iter().copied())
        .collect::<BTreeSet<_>>()
        .len()
        != missed.len() + usize::from(hit.is_some())
    {
        return None;
    }
    let revealed = host
        .events_after(state, *start)
        .iter()
        .take_while(|event| event.id < at)
        .filter_map(|event| match event.kind {
            EventKind::ZoneChanged {
                origin: Zone::Library,
                destination: Zone::Exile,
                to: Some(object),
                ..
            } if event.cause == row.cause => Some(object),
            _ => None,
        });
    if !revealed.eq(missed.iter().copied().chain(hit.iter().copied())) {
        return None;
    }
    Some(Scan {
        event: at,
        stack: *stack,
        actor: *actor,
        path,
        start: *start,
        limit: *max_mana_value,
        hit: *hit,
        missed,
    })
}

pub fn validated_exile_hit(
    host: &dyn EffectsLibraryHost,
    state: &State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
) -> Option<SeatId> {
    let scan = exact_hit_scan(host, state, parent, source, limit)?;
    Some(scan.actor)
}

fn exact_hit_scan<'a>(
    host: &dyn EffectsLibraryHost,
    state: &'a State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
) -> Option<Scan<'a>> {
    let mut hits = host.journal(state).iter().filter(|row| {
        matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::DiscoverScan { stack, hit: Some(hit), .. })
                if stack == parent && hit == source)
    });
    let at = hits.next()?.id;
    if hits.next().is_some() || declined(host, state, at) {
        return None;
    }
    let scan = scan_receipt(host, state, at)?;
    (scan.limit == limit).then_some(scan)
}

pub fn authorized_exile_hit(
    host: &dyn EffectsLibraryHost,
    state: &State,
    parent: StackId,
    announcement: EventId,
    path: &InstructionPath,
    source: ObjectRef,
    limit: u32,
) -> Option<SeatId> {
    let scan = exact_hit_scan(host, state, parent, source, limit)?;
    (scan.start >= announcement && scan.path == path).then_some(scan.actor)
}

pub fn validates_declared_settlement(
    host: &dyn EffectsLibraryHost,
    state: &State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
    committed: EventId,
) -> bool {
    let Some(scan) = exact_hit_scan(host, state, parent, source, limit) else {
        return false;
    };
    let Some(time) = host.event_time_turn_sequence(state, committed) else {
        return false;
    };
    if scan.event >= committed {
        return false;
    }
    let Some(parent_resolution) = host
        .events_after(state, committed)
        .iter()
        .take_while(|row| host.event_time_turn_sequence(state, row.id) == Some(time))
        .find(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == parent
            )
        })
    else {
        return false;
    };
    scan.missed.iter().all(|&object| {
        host.departure(state, object).is_some_and(|departure| {
            departure.before.object == object
                && departure.before.owner == scan.actor
                && departure.before.origin == Zone::Exile
                && matches!(departure.destination, Zone::Library | Zone::Command)
                && committed < departure.event
                && departure.event < parent_resolution.id
                && host
                    .event_at(state, departure.event)
                    .is_some_and(|row| row.cause == Some(scan.event))
        })
    })
}

fn declined(host: &dyn EffectsLibraryHost, state: &State, at: EventId) -> bool {
    host.events_after(state, at).iter().any(|row| {
        matches!(
            row.kind,
            EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, .. }) if scan == at
        )
    })
}

fn exact_decline(host: &dyn EffectsLibraryHost, state: &State, at: EventId, actor: SeatId) -> bool {
    let mut replies = host.events_after(state, at).iter().filter(|row| {
        matches!(
            row.kind,
            EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, .. }) if scan == at
        )
    });
    matches!(replies.next(), Some(row) if row.cause == Some(at)
        && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { actor: chooser, .. })
            if chooser == actor))
        && replies.next().is_none()
}

fn validate_scan<'a>(
    host: &dyn EffectsLibraryHost,
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    at: EventId,
) -> Result<Scan<'a>, Error> {
    let scan = scan_receipt(host, state, at)
        .ok_or_else(|| invalid_state("Invalid Discover scan receipt"))?;
    if !entry.targets_checked
        || scan.stack != entry.id
        || scan.path != path
        || path.root() != entry.instruction
        || !state
            .player(scan.actor)
            .map_err(|error| effect_error(entry, error))?
            .in_game
        || host.event_at(state, at).and_then(|row| row.cause) != host.effect_cause(entry)
    {
        return Err(invalid_state("Discover lost its parent or player"));
    }
    match host.operation_at(catalog, entry, path)? {
        Operation::Discover { amount, .. }
            if scan.actor == entry.object.controller
                && host.amounts_magnitude(state, catalog, entry, amount)? == scan.limit => {}
        Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Err(invalid_state("Missing shuffled target"));
            };
            let captured = host
                .event_at(state, scan.start)
                .filter(|row| {
                    matches!(row.kind,
                        EventKind::Scheduler(SchedulerEvent::DiscoverShuffledTarget {
                            stack, object: target, owner, max_mana_value,
                        }) if stack == entry.id && target == *object
                            && owner == scan.actor && max_mana_value == scan.limit)
                })
                .and_then(|row| row.cause)
                .and_then(|shuffle| host.event_at(state, shuffle))
                .filter(|row| {
                    matches!(row.kind, EventKind::LibraryShuffled { owner } if owner == scan.actor)
                })
                .and_then(|row| row.cause)
                .and_then(|departure| host.event_at(state, departure));
            if host.retained_object_owner(state, object.id) != Some(scan.actor)
                || !captured.is_some_and(|row| {
                    row.cause == host.effect_cause(entry)
                        && matches!(row.kind, EventKind::ZoneChanged {
                            from: Some(previous), origin: Zone::Battlefield,
                            destination: Zone::Library | Zone::Command, ..
                        } if previous == *object)
                })
            {
                return Err(invalid_state(
                    "Discover lost the shuffled target or its captured mana value",
                ));
            }
        }
        _ => {
            return Err(invalid_state(
                "Discover lost its authored operation or ceiling",
            ));
        }
    }
    for &object in scan.missed {
        let card = state
            .object(object)
            .map_err(|error| effect_error(entry, error))?;
        if card.zone != Zone::Exile
            || card.owner != scan.actor
            || card.face_down
            || !catalog
                .card(&card.definition)
                .is_some_and(|def| !discover_card_is_eligible(host, def, scan.limit))
        {
            return Err(invalid_state(
                "Discover misses differ from the committed scan",
            ));
        }
    }
    Ok(scan)
}

pub trait DiscoverRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate_receipt(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn cast_available(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn declared_offers(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error>;
    fn quote_declared(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn resume_declared(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
}

impl DiscoverRequestExt for DiscoverRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate_receipt(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let receipt = validate_scan(host, state, catalog, entry, &self.path, self.scan)?;
        let card = state
            .object(self.hit)
            .map_err(|error| effect_error(entry, error))?;
        let supports_ordinary = catalog
            .card(&card.definition)
            .is_some_and(ordinary_declaration_needed);
        if self.ordinary_declaration != supports_ordinary
            || self.actor != receipt.actor
            || self.max_mana_value != receipt.limit
            || Some(self.hit) != receipt.hit
            || self.missed.as_slice() != receipt.missed
            || card.owner != self.actor
            || card.zone != Zone::Exile
            || card.face_down
            || !catalog
                .card(&card.definition)
                .is_some_and(|def| discover_card_is_eligible(host, def, receipt.limit))
            || validated_exile_hit(host, state, entry.id, self.hit, receipt.limit)
                != Some(self.actor)
        {
            return Err(invalid_state(
                "Discover choice no longer matches its hit, price or actor",
            ));
        }
        Ok(())
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_receipt(host, state, catalog, entry)?;
        let available = match (&self.quote, &self.declaration) {
            (Some(_), None) => self.cast_available(host, state, catalog, entry)?,
            (None, Some(_)) => !self.declared_offers(host, state, catalog, entry)?.is_empty(),
            _ => false,
        };
        if !available {
            return Err(invalid_state(
                "Restored Discover offer changed its child declaration",
            ));
        }
        Ok(())
    }
    fn cast_available(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        let Some(quote) = &self.quote else {
            return Ok(false);
        };
        Ok(self.declaration.is_none()
            && self.other_declarations.is_empty()
            && !post_cast_replacement_needed(host, state, entry, catalog, self.scan)?
            && host
                .child_cast_quote(state, catalog, entry, self.hit, Zone::Exile, self.max_mana_value)?
                .as_ref()
                == Some(quote))
    }
    fn declared_offers(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        let Some(expected) = &self.declaration else {
            if !self.other_declarations.is_empty() {
                return Err(invalid_state("Discover lost its first declaration"));
            }
            return Ok(Vec::new());
        };
        self.validate_receipt(host, state, catalog, entry)?;
        if self.quote.is_some()
            || post_cast_replacement_needed(host, state, entry, catalog, self.scan)?
        {
            return Err(invalid_state("Discover lost its declared cast window"));
        }
        let mut offers = host.child_cast_declare_candidates(
            state,
            catalog,
            entry,
            self.actor,
            self.hit,
            Zone::Exile,
            self.max_mana_value,
            self.ordinary_declaration,
        )?;
        if !offers
            .iter()
            .eq(std::iter::once(expected).chain(&self.other_declarations))
        {
            return Err(invalid_state("Discover cast declarations changed"));
        }
        for (index, offer) in offers.iter_mut().enumerate() {
            offer.id = OfferId(index as u32 + 1);
        }
        Ok(offers)
    }
    fn quote_declared(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        if !self.declared_offers(host, state, catalog, entry)?.contains(offer) {
            return Err(invalid_state("Discover cast declaration is unavailable"));
        }
        host.child_cast_quote_declared_action(
            state,
            catalog,
            entry,
            self.hit,
            Zone::Exile,
            self.max_mana_value,
            self.ordinary_declaration,
            &offer.action,
            prefix,
        )
    }
    fn resume_declared(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        if let Some(offer) = self
            .declared_offers(host, state, catalog, entry)?
            .into_iter()
            .find(|offer| host.grant_matches_child_action(grant, &offer.action))
        {
            host.child_cast_commit_declared_action(
                state,
                catalog,
                entry,
                self.hit,
                Zone::Exile,
                self.max_mana_value,
                self.ordinary_declaration,
                &offer.action,
                selection,
                grant,
            )?;
            return finish_declared_cast(host, state, catalog, entry, self.scan);
        }
        resume_discover(host, state, catalog, entry, self, selection)
    }
    fn slot(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate_receipt(host, state, catalog, entry)?;
        let mut options = Vec::new();
        if self.cast_available(host, state, catalog, entry)? {
            options.push(ChoiceValue::Option {
                id: DISCOVER_OPTION_CAST.into(),
            });
        }
        options.push(ChoiceValue::Option {
            id: DISCOVER_OPTION_HAND.into(),
        });
        Ok(ChoiceSlot {
            id: DISCOVER_CAST.into(),
            min: 1,
            max: 1,
            options,
        })
    }
}

/// Printed mana value of a card in `Zone::Exile` for Discover eligibility.
pub fn discover_mana_value(host: &dyn EffectsLibraryHost, card: &CardDefinition) -> u32 {
    host.printed_mana_value_for_face_in_zone(card, FaceState::Front, Zone::Exile)
}

/// CR 701.55a: True when `card` is a nonland card whose mana value is <= `max_mv`.
pub fn discover_card_is_eligible(
    host: &dyn EffectsLibraryHost,
    card: &CardDefinition,
    max_mv: u32,
) -> bool {
    !card.has_type(CardType::Land) && discover_mana_value(host, card) <= max_mv
}

fn movement(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    step: &Move,
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    let (objects, destination, anchor) = match *step {
        Move::Shuffle { object, .. } => (vec![object], Zone::Library, host.effect_cause(entry)),
        Move::Hand { scan } => {
            let hit = scan_receipt(host, state, scan)
                .and_then(|receipt| receipt.hit)
                .ok_or_else(|| invalid_state("Discover hand move lacks an exiled hit"))?;
            (vec![hit], Zone::Hand, Some(scan))
        }
        Move::Bottom { scan } => {
            let receipt = scan_receipt(host, state, scan)
                .ok_or_else(|| invalid_state("Missing Discover scan"))?;
            (receipt.missed.to_vec(), Zone::Library, Some(scan))
        }
    };
    let proposals = objects
        .into_iter()
        .map(|object| {
            ZoneProposal::for_object(state, object, destination, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok((
        proposals,
        ZoneOptions {
            cause: anchor,
            ..ZoneOptions::default()
        },
    ))
}

pub trait DiscoverMoveExt: Sized {
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl DiscoverMoveExt for DiscoverMove {
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || self.path.root() != entry.instruction {
            return Err(invalid_state("Discover replacement lost its parent"));
        }
        match self.step {
            Move::Shuffle {
                object,
                owner,
                limit,
            } => {
                let Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } =
                    host.operation_at(catalog, entry, &self.path)?
                else {
                    return Err(invalid_state("Missing Discover shuffle"));
                };
                let card = state
                    .object(object)
                    .map_err(|error| effect_error(entry, error))?;
                if entry.object.targets.get(usize::from(*target))
                    != Some(&Target::Object { object })
                    || card.zone != Zone::Battlefield
                    || card.phased_out
                    || card.owner != owner
                    || host.mana_value_of(state, catalog, object)?.unwrap_or(0) != limit
                {
                    return Err(invalid_state("Discover shuffle changed its target"));
                }
            }
            Move::Hand { scan } => {
                let receipt = validate_scan(host, state, catalog, entry, &self.path, scan)?;
                let hit = receipt
                    .hit
                    .ok_or_else(|| invalid_state("Discover hand move lost its hit"))?;
                let card = state
                    .object(hit)
                    .map_err(|error| effect_error(entry, error))?;
                if !exact_decline(host, state, scan, receipt.actor)
                    || card.owner != receipt.actor
                    || card.zone != Zone::Exile
                    || card.face_down
                    || !catalog
                        .card(&card.definition)
                        .is_some_and(|definition| {
                            discover_card_is_eligible(host, definition, receipt.limit)
                        })
                {
                    return Err(invalid_state(
                        "Discover hand move changed its actor or choice",
                    ));
                }
            }
            Move::Bottom { scan } => {
                let receipt = validate_scan(host, state, catalog, entry, &self.path, scan)?;
                if let Some(hit) = receipt.hit
                    && (!exact_decline(host, state, scan, receipt.actor)
                        || !host.events_after(state, scan).iter().any(|row| {
                            row.cause == Some(scan)
                                && matches!(row.kind, EventKind::ZoneChanged {
                                    from: Some(previous), origin: Zone::Exile,
                                    destination: Zone::Hand | Zone::Command, ..
                                } if previous == hit)
                        }))
                {
                    return Err(invalid_state(
                        "Discover bottoming began before the hit left exile",
                    ));
                }
            }
        }
        let (proposals, options) = movement(host, state, entry, &self.step)?;
        if self.zone.proposals() != proposals.as_slice() || self.zone.options() != &options {
            return Err(invalid_state(
                "Discover replacement changed the proposed move",
            ));
        }
        host.validate_zone_continuation(state, catalog, &self.zone)
            .map_err(|error| effect_error(entry, error))?;
        Ok(())
    }
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        let selected = host.decode_zone_choice(self.zone.choice(), selection)?;
        let progress = host
            .resume_zone_change(state, catalog, self.zone, selected)
            .map_err(|error| effect_error(entry, error))?;
        finish_move(host, state, catalog, entry, &self.path, self.step, progress)
    }
}

fn start_move(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    step: Move,
) -> Result<EffectProgress, Error> {
    let (proposals, options) = movement(host, state, entry, &step)?;
    if proposals.is_empty() {
        return match step {
            Move::Bottom { scan } => finish_bottom(host, state, catalog, entry, scan, &[]),
            _ => Ok(completed(true)),
        };
    }
    let prepared = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_move(host, state, catalog, entry, path, step, prepared)
}

fn finish_move(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    step: Move,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        ZoneProgress::Awaiting(zone) => {
            return Ok(pending_effect(
                entry,
                PendingInstruction::DiscoverMove {
                    request: DiscoverMove {
                        step,
                        path: path.clone(),
                        zone,
                    },
                },
            ));
        }
        ZoneProgress::Complete(draft) => draft,
    };
    let arrivals = host
        .commit_zone_change(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    match step {
        Move::Shuffle {
            object,
            owner,
            limit,
        } => {
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("Missing shuffled target"));
            };
            if arrival.previous != object
                || !matches!(arrival.destination, Zone::Library | Zone::Command)
            {
                return Err(invalid_state("Discover shuffle changed its exact target"));
            }
            let shuffle = host
                .shuffle_library_for_effect_event(state, owner, Some(arrival.event))
                .map_err(|error| effect_error(entry, error))?;
            host.emit_caused(
                state,
                shuffle,
                EventKind::Scheduler(SchedulerEvent::DiscoverShuffledTarget {
                    stack: entry.id,
                    object,
                    owner,
                    max_mana_value: limit,
                }),
            )
            .map_err(|error| effect_error(entry, error))?;
            execute_discover_for_player(host, state, catalog, entry, owner, limit, path)
        }
        Move::Hand { scan } => {
            if !matches!(
                arrivals.as_slice(),
                [arrival] if matches!(arrival.destination, Zone::Hand | Zone::Command)
            ) {
                return Err(invalid_state("Discover hand move did not complete"));
            }
            start_move(host, state, catalog, entry, path, Move::Bottom { scan })
        }
        Move::Bottom { scan } => finish_bottom(host, state, catalog, entry, scan, &arrivals),
    }
}

fn finish_bottom(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scan_event: EventId,
    arrivals: &[ZoneArrival],
) -> Result<EffectProgress, Error> {
    let scan = scan_receipt(host, state, scan_event)
        .ok_or_else(|| invalid_state("Missing scan receipt"))?;
    if scan.stack != entry.id || scan.path.root() != entry.instruction {
        return Err(invalid_state(
            "Discover bottom settlement lost its instruction",
        ));
    }
    let actor = scan.actor;
    let treasure = match (scan.hit, host.operation_at(catalog, entry, scan.path)?) {
        (
            Some(hit),
            Operation::Discover {
                tapped_treasure_difference: Some(token),
                ..
            },
        ) => {
            let definition = host
                .retained_object_definition(state, hit.id)
                .and_then(|id| catalog.card(id))
                .filter(|definition| discover_card_is_eligible(host, definition, scan.limit))
                .ok_or_else(|| invalid_state("Discover treasure lost its exact discovered card"))?;
            Some((token, scan.limit - discover_mana_value(host, definition)))
        }
        _ => None,
    };
    let landed: Vec<_> = arrivals
        .iter()
        .filter(|arrival| arrival.destination == Zone::Library)
        .map(|arrival| arrival.object)
        .collect();
    if !landed.is_empty() {
        let library = host
            .library_objects(state, actor)
            .map_err(|error| effect_error(entry, error))?;
        let window = library
            .get(..landed.len())
            .ok_or_else(|| invalid_state("Missing Discover bottom window"))?;
        let landed_set = landed.iter().copied().collect::<BTreeSet<_>>();
        if landed_set.len() != window.len()
            || !window.iter().all(|object| landed_set.contains(object))
        {
            return Err(invalid_state(
                "Discover would reorder unrelated library cards",
            ));
        }
        let mut bottom = landed;
        for index in (1..bottom.len()).rev() {
            let swap = host
                .random_below(state, Some(DISCOVER_BOTTOM_RNG_STREAM), (index + 1) as u64)
                .map_err(|error| effect_error(entry, error))? as usize;
            bottom.swap(index, swap);
        }
        state
            .finish_scry(actor, window.len(), window, &[], &bottom)
            .map_err(|error| effect_error(entry, error))?;
    }
    if let Some((token, count @ 1..)) = treasure {
        host.tokens_create_with_flags(
            state, catalog, entry, token, actor, count, true, false, None, false,
        )?;
    }
    Ok(completed(true))
}

pub fn shuffle_then_discover(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    object: ObjectRef,
    owner: SeatId,
    limit: u32,
) -> Result<EffectProgress, Error> {
    start_move(
        host,
        state,
        catalog,
        entry,
        path,
        Move::Shuffle {
            object,
            owner,
            limit,
        },
    )
}

fn put_in_hand(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    scan: EventId,
    actor: SeatId,
) -> Result<EffectProgress, Error> {
    host.emit_caused(
        state,
        scan,
        EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, actor }),
    )
    .map_err(|error| effect_error(entry, error))?;
    start_move(host, state, catalog, entry, path, Move::Hand { scan })
}

fn post_cast_replacement_needed(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    catalog: &Catalog,
    scan: EventId,
) -> Result<bool, Error> {
    let (proposals, options) = movement(host, state, entry, &Move::Bottom { scan })?;
    if proposals.is_empty() {
        return Ok(false);
    }
    host.prepare_zone_would_await(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))
}

fn ordinary_declaration_needed(card: &CardDefinition) -> bool {
    card.layout != CardLayout::Single
        || card.secondary_face.is_some()
        || card
            .spell_ability()
            .is_some_and(|ability| ability.has_mode_shape() || !ability.target_groups.is_empty())
}

pub fn execute_discover_for_player(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    max_mv: u32,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(completed(false));
    }
    if !entry.targets_checked
        || path.root() != entry.instruction
        || host.stack(state).last() != Some(entry)
    {
        return Err(invalid_state(
            "Discover requires the active checked resolution cursor",
        ));
    }
    let start = host.event_tail(state);
    if !path.children().is_empty()
        && (!host
            .resolution_ability(catalog, entry)?
            .is_some_and(|ability| ability.terminal_optional_death_discover(path.root()).is_some())
            || !optional_scan_approved(host, state, path, entry.id, actor, start))
    {
        return Err(invalid_state(
            "nested Discover lacks its exact terminal optional acceptance",
        ));
    }
    let mut missed = Vec::new();
    let mut hit = None;
    while let Some(top) = state.top_of_library(actor) {
        let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        let options = ZoneOptions {
            cause: host.effect_cause(entry),
            ..ZoneOptions::default()
        };
        let ZoneProgress::Complete(draft) = host
            .prepare_zone_with_options(state, catalog, vec![proposal], options)
            .map_err(|error| effect_error(entry, error))?
        else {
            return Err(invalid_state(
                "Unexpected replacement on a library-to-exile move",
            ));
        };
        let arrivals = host
            .commit_zone_change(state, catalog, draft)
            .map_err(|error| effect_error(entry, error))?;
        let [arrival] = arrivals.as_slice() else {
            return Err(invalid_state("Missing Discover arrival"));
        };
        let card = state
            .object(arrival.object)
            .map_err(|error| effect_error(entry, error))?;
        if arrival.previous != top
            || card.zone != Zone::Exile
            || card.face_down
            || card.owner != actor
        {
            return Err(invalid_state(
                "Discover requires an exact face-up library arrival",
            ));
        }
        let def = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Unknown Discover card"))?;
        if discover_card_is_eligible(host, def, max_mv) {
            hit = Some(arrival.object);
            break;
        }
        missed.push(arrival.object);
    }
    if hit.is_none() && missed.is_empty() {
        return Ok(completed(false));
    }
    let event = EventKind::Scheduler(SchedulerEvent::DiscoverScan {
        stack: entry.id,
        actor,
        path: path.clone(),
        max_mana_value: max_mv,
        start,
        missed: missed.clone(),
        hit,
    });
    let scan = match host.effect_cause(entry) {
        Some(parent) => host
            .emit_caused(state, parent, event)
            .map_err(|error| effect_error(entry, error))?,
        None => host
            .emit(state, event)
            .map_err(|error| effect_error(entry, error))?,
    };
    let Some(hit) = hit else {
        return start_move(host, state, catalog, entry, path, Move::Bottom { scan });
    };
    let def = catalog
        .card(
            &state
                .object(hit)
                .map_err(|error| effect_error(entry, error))?
                .definition,
        )
        .ok_or_else(|| invalid_state("Discover hit lost its definition"))?;
    let ordinary_declaration = ordinary_declaration_needed(def);
    let requires_targets = def
        .spell_ability()
        .is_some_and(|ability| !ability.targets.is_empty());
    let (quote, declaration, other_declarations) = if requires_targets || ordinary_declaration {
        let mut choices = host
            .child_cast_declare_candidates(
                state,
                catalog,
                entry,
                actor,
                hit,
                Zone::Exile,
                max_mv,
                ordinary_declaration,
            )?
            .into_iter();
        let Some(first) = choices.next() else {
            return put_in_hand(host, state, catalog, entry, path, scan, actor);
        };
        (None, Some(first), choices.collect())
    } else {
        let Some(quote) =
            host.child_cast_quote(state, catalog, entry, hit, Zone::Exile, max_mv)?
        else {
            return put_in_hand(host, state, catalog, entry, path, scan, actor);
        };
        (Some(quote), None, Vec::new())
    };
    if post_cast_replacement_needed(host, state, entry, catalog, scan)? {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Discover requires a post-cast commander replacement continuation",
        ));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::Discover {
            request: DiscoverRequest {
                actor,
                path: path.clone(),
                max_mana_value: max_mv,
                scan,
                hit,
                missed,
                quote,
                declaration,
                other_declarations,
                ordinary_declaration,
            },
        },
    ))
}

pub fn execute_discover(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let limit = host.amounts_magnitude(state, catalog, entry, amount)?;
    execute_discover_for_player(host, state, catalog, entry, entry.object.controller, limit, path)
}

pub fn resume_discover(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: DiscoverRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate_receipt(host, state, catalog, entry)?;
    let cast = host.decode_binary_choice(
        selection,
        DISCOVER_CAST,
        DISCOVER_OPTION_CAST,
        DISCOVER_OPTION_HAND,
    )?;
    if !cast {
        return put_in_hand(
            host,
            state,
            catalog,
            entry,
            &request.path,
            request.scan,
            request.actor,
        );
    }
    if !request.cast_available(host, state, catalog, entry)? {
        return Err(invalid_state("Discover cast offer changed"));
    }
    host.child_cast_commit(
        state,
        catalog,
        entry,
        request.hit,
        Zone::Exile,
        request.max_mana_value,
        &Selection {
            choices: Vec::new(),
        },
    )?;
    finish_cast(host, state, catalog, entry, &request.path, request.scan)
}

fn finish_cast(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    scan: EventId,
) -> Result<EffectProgress, Error> {
    let progress = start_move(host, state, catalog, entry, path, Move::Bottom { scan })?;
    if matches!(progress, EffectProgress::Pending(_)) {
        return Err(invalid_state(
            "Discover cannot suspend after committing the child",
        ));
    }
    Ok(progress)
}

fn finish_declared_cast(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scan: EventId,
) -> Result<EffectProgress, Error> {
    let (proposals, options) = movement(host, state, entry, &Move::Bottom { scan })?;
    if proposals.is_empty() {
        return finish_bottom(host, state, catalog, entry, scan, &[]);
    }
    let demands = proposals
        .iter()
        .map(|proposal| (proposal.object, DepartureDemand::default()))
        .collect();
    let ZoneProgress::Complete(draft) = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "Discover cannot suspend after committing the child",
        ));
    };
    let arrivals = host
        .commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    finish_bottom(host, state, catalog, entry, scan, &arrivals)
}

#[cfg(test)]
mod tests {
    // Full integration tests live in rules-runtime/src/game/effects/discover.rs
    // and require the full Game/Driver/events integration harness.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_mana_value_handles_normal_no_cost_split_and_mdfc() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_eligibility_rejects_lands_and_over_limit_spells() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_exiles_until_eligible_and_offers_cast_or_hand() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_cast_option_casts_without_paying_and_bottoms_missed() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_hand_option_puts_hit_in_hand_and_bottoms_missed() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_miss_bottoms_entire_library_in_random_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_empty_library_skips_cleanly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_rejects_foreign_pilot_and_invalid_choice() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_request_serde_round_trip() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_declared_cast_supports_modal_and_x_spells() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_optional_branch_validates_acceptance_event() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_post_cast_replacement_suppresses_cast_offer() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_move_bottom_shuffles_deterministically() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discover_shuffle_then_discover_shuffles_first() {}
}
