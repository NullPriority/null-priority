//! CR 701.57: a discovered spell is cast during resolution or moved to hand.
//! Only cards actually exiled by this instruction enter the random bottom batch.
use super::{
    EffectProgress, PendingInstruction, amounts, cause, completed, invalid_state, pending_effect,
};
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{CardDefinition, CardLayout, CardType, Catalog, Operation};
use crate::game::events::{
    self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::{self, SchedulerEvent, StackEntry, child_cast};
use crate::game::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) const DISCOVER_CAST: &str = "discover_cast";
pub(crate) const DISCOVER_OPTION_CAST: &str = "cast";
pub(crate) const DISCOVER_OPTION_HAND: &str = "hand";
const DISCOVER_BOTTOM_RNG_STREAM: &str = "discover-bottom";

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscoverRequest {
    actor: SeatId,
    path: InstructionPath,
    pub(crate) max_mana_value: u32,
    scan: EventId,
    hit: ObjectRef,
    missed: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    quote: Option<child_cast::ChildQuote>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    declaration: Option<Offer>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    other_declarations: Vec<Offer>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    ordinary_declaration: bool,
}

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

// Library identities are private before exile. Bind only face-up arrivals,
// in journal order, to the exact interval and stack instruction.
fn optional_scan_approved(
    state: &State, path: &InstructionPath, stack: StackId, actor: SeatId, start: EventId,
) -> bool {
    matches!(path.children(), [child] if child.branch == InstructionBranch::Optional && child.slot == 0)
        && events::event_at(state, start).is_some_and(|row| matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
                actor: chooser, stack: parent, path: accepted, ..
            }) if *chooser == actor && *parent == stack && path.parent().as_ref() == Some(accepted)))
}

fn scan_receipt(state: &State, at: EventId) -> Option<Scan<'_>> {
    let row = events::event_at(state, at)?;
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
    if *start >= at || (hit.is_none() && missed.is_empty())
        || !path.children().is_empty() && !optional_scan_approved(state, path, *stack, *actor, *start)
    {
        return None;
    }
    if missed
        .iter()
        .copied()
        .chain(hit.iter().copied())
        .collect::<std::collections::BTreeSet<_>>()
        .len()
        != missed.len() + usize::from(hit.is_some())
    {
        return None;
    }
    let revealed = events::events_after(state, *start)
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

pub(crate) fn validated_exile_hit(
    state: &State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
) -> Option<SeatId> {
    let scan = exact_hit_scan(state, parent, source, limit)?;
    Some(scan.actor)
}

fn exact_hit_scan(
    state: &State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
) -> Option<Scan<'_>> {
    let mut hits = events::journal(state).iter().filter(|row| {
        matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::DiscoverScan { stack, hit: Some(hit), .. })
            if stack == parent && hit == source)
    });
    let at = hits.next()?.id;
    if hits.next().is_some() || declined(state, at) {
        return None;
    }
    let scan = scan_receipt(state, at)?;
    (scan.limit == limit).then_some(scan)
}

pub(crate) fn authorized_exile_hit(
    state: &State,
    parent: StackId,
    announcement: EventId,
    path: &InstructionPath,
    source: ObjectRef,
    limit: u32,
) -> Option<SeatId> {
    let scan = exact_hit_scan(state, parent, source, limit)?;
    (scan.start >= announcement && scan.path == path).then_some(scan.actor)
}

pub(crate) fn validates_declared_settlement(
    state: &State,
    parent: StackId,
    source: ObjectRef,
    limit: u32,
    committed: EventId,
) -> bool {
    let Some(scan) = exact_hit_scan(state, parent, source, limit) else { return false };
    let Some(time) = events::event_time(state, committed) else { return false };
    if scan.event >= committed {
        return false;
    }
    let Some(parent_resolution) = events::events_after(state, committed).iter()
        .take_while(|row| events::event_time(state, row.id) == Some(time))
        .find(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == parent))
    else {
        return false;
    };
    scan.missed.iter().all(|&object| {
        events::departure(state, object).is_some_and(|departure|
            departure.before.object == object
                && departure.before.owner == scan.actor
                && departure.before.origin == Zone::Exile
                && matches!(departure.destination, Zone::Library | Zone::Command)
                && committed < departure.event && departure.event < parent_resolution.id
                && events::event_at(state, departure.event)
                    .is_some_and(|row| row.cause == Some(scan.event))
        )
    })
}

fn declined(state: &State, at: EventId) -> bool {
    events::events_after(state, at).iter().any(|row| {
        matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, .. }) if scan == at)
    })
}

fn exact_decline(state: &State, at: EventId, actor: SeatId) -> bool {
    let mut replies = events::events_after(state, at).iter().filter(|row| matches!(
        row.kind, EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, .. }) if scan == at
    ));
    matches!(replies.next(), Some(row) if row.cause == Some(at)
        && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { actor: chooser, .. })
            if chooser == actor))
        && replies.next().is_none()
}

fn validate_scan<'a>(
    state: &'a State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    at: EventId,
) -> Result<Scan<'a>, Error> {
    let scan =
        scan_receipt(state, at).ok_or_else(|| invalid_state("Invalid Discover scan receipt"))?;
    if !entry.targets_checked
        || scan.stack != entry.id
        || scan.path != path
        || path.root() != entry.instruction
        || !state.player(scan.actor)?.in_game
        || events::event_at(state, at).and_then(|row| row.cause) != cause(entry)
    {
        return Err(invalid_state("Discover lost its parent or player"));
    }
    match super::path::operation_at(catalog, entry, path)? {
        Operation::Discover { amount, .. }
            if scan.actor == entry.object.controller
                && amounts::magnitude(state, catalog, entry, amount)? == scan.limit => {}
        Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Err(invalid_state("Missing shuffled target"));
            };
            let captured = events::event_at(state, scan.start)
                .filter(|row| matches!(row.kind,
                    EventKind::Scheduler(SchedulerEvent::DiscoverShuffledTarget {
                        stack, object: target, owner, max_mana_value,
                    }) if stack == entry.id && target == *object
                        && owner == scan.actor && max_mana_value == scan.limit))
                .and_then(|row| row.cause)
                .and_then(|shuffle| events::event_at(state, shuffle))
                .filter(|row| matches!(row.kind,
                    EventKind::LibraryShuffled { owner } if owner == scan.actor))
                .and_then(|row| row.cause)
                .and_then(|departure| events::event_at(state, departure));
            if state.retained_object_owner(object.id) != Some(scan.actor)
                || !captured.is_some_and(|row| row.cause == cause(entry)
                    && matches!(row.kind, EventKind::ZoneChanged {
                        from: Some(previous), origin: Zone::Battlefield,
                        destination: Zone::Library | Zone::Command, ..
                    } if previous == *object))
            {
                return Err(invalid_state("Discover lost the shuffled target or its captured mana value"));
            }
        }
        _ => {
            return Err(invalid_state(
                "Discover lost its authored operation or ceiling",
            ));
        }
    }
    for &object in scan.missed {
        let card = state.object(object)?;
        if card.zone != Zone::Exile
            || card.owner != scan.actor
            || card.face_down
            || !catalog
                .card(&card.definition)
                .is_some_and(|def| !discover_card_is_eligible(def, scan.limit))
        {
            return Err(invalid_state(
                "Discover misses differ from the committed scan",
            ));
        }
    }
    Ok(scan)
}

impl DiscoverRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    fn validate_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let receipt = validate_scan(state, catalog, entry, &self.path, self.scan)?;
        let card = state.object(self.hit)?;
        let supports_ordinary = catalog.card(&card.definition).is_some_and(ordinary_declaration_needed);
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
                .is_some_and(|def| discover_card_is_eligible(def, receipt.limit))
            || validated_exile_hit(state, entry.id, self.hit, receipt.limit) != Some(self.actor)
        {
            return Err(invalid_state(
                "Discover choice no longer matches its hit, price or actor",
            ));
        }
        Ok(())
    }

    pub(super) fn validate(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate_receipt(state, catalog, entry)?;
        let available = match (&self.quote, &self.declaration) {
            (Some(_), None) => self.cast_available(state, catalog, entry)?,
            (None, Some(_)) => !self.declared_offers(state, catalog, entry)?.is_empty(),
            _ => false,
        };
        if !available {
            return Err(invalid_state("Restored Discover offer changed its child declaration"));
        }
        Ok(())
    }

    fn cast_available(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        let Some(quote) = &self.quote else { return Ok(false) };
        Ok(self.declaration.is_none() && self.other_declarations.is_empty()
            && !post_cast_replacement_needed(state, entry, catalog, self.scan)?
            && child_cast::quote(state, catalog, entry, self.hit, Zone::Exile, self.max_mana_value)?
                .as_ref() == Some(quote))
    }

    fn request_for(
        &self, state: &State, catalog: &Catalog, action: &Action,
    ) -> Result<child_cast::ChildRequest, Error> {
        let Action::Cast { source, ability } = action else {
            return Err(invalid_state("Discover expects an exact child action"));
        };
        if *source != self.hit {
            return Err(invalid_state("Discover offer changed its exiled object"));
        }
        let def = catalog.card(&state.object(self.hit)?.definition)
            .ok_or_else(|| invalid_state("Discover hit lost its definition"))?;
        let (face, _, _) = crate::game::actions::child_cast::resolution_spell_faces(def).into_iter()
            .find(|(_, spell, _)| spell.id == *ability)
            .ok_or_else(|| invalid_state("Discover offer changed its spell face"))?;
        Ok(child_request(self.hit, self.max_mana_value, self.ordinary_declaration, face))
    }

    pub(super) fn declared_offers(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        let Some(expected) = &self.declaration else {
            if !self.other_declarations.is_empty() {
                return Err(invalid_state("Discover lost its first declaration"));
            }
            return Ok(Vec::new());
        };
        self.validate_receipt(state, catalog, entry)?;
        if self.quote.is_some() || post_cast_replacement_needed(state, entry, catalog, self.scan)? {
            return Err(invalid_state("Discover lost its declared cast window"));
        }
        let mut offers = declared_candidates(
            state, catalog, entry, self.actor, self.hit, self.max_mana_value, self.ordinary_declaration,
        )?;
        if !offers.iter().eq(std::iter::once(expected).chain(&self.other_declarations)) {
            return Err(invalid_state("Discover cast declarations changed"));
        }
        for (index, offer) in offers.iter_mut().enumerate() {
            offer.id = OfferId(index as u32 + 1);
        }
        Ok(offers)
    }

    pub(super) fn quote_declared(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &Offer, prefix: &Selection,
    ) -> Result<crate::game::actions::PaymentQuote, Error> {
        if !self.declared_offers(state, catalog, entry)?.contains(offer) {
            return Err(invalid_state("Discover cast declaration is unavailable"));
        }
        child_cast::quote_declared(state, catalog, entry, self.request_for(state, catalog, &offer.action)?, prefix)
    }

    pub(super) fn resume_declared(
        self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, grant: &scheduler::NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        if let Some(offer) = self.declared_offers(state, catalog, entry)?.into_iter()
            .find(|offer| grant.matches_child_action(&offer.action))
        {
            let request = self.request_for(state, catalog, &offer.action)?;
            child_cast::cast_declared(state, catalog, entry, request, selection, grant)?;
            return finish_declared_cast(state, catalog, entry, self.scan);
        }
        resume_discover(state, catalog, entry, self, selection)
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate_receipt(state, catalog, entry)?;
        let mut options = Vec::new();
        if self.cast_available(state, catalog, entry)? {
            options.push(ChoiceValue::Option { id: DISCOVER_OPTION_CAST.into() });
        }
        options.push(ChoiceValue::Option { id: DISCOVER_OPTION_HAND.into() });
        Ok(ChoiceSlot { id: DISCOVER_CAST.into(), min: 1, max: 1, options })
    }
}

/// Printed mana value of a card in `Zone::Exile` for Discover eligibility.
///
/// - Cards with no mana cost have mana value 0 (CR 202.3a).
/// - Split cards off the stack sum the mana values of both halves (CR 709.4b).
/// - Other multi-face layouts use the front face's mana value (CR 712.8e).
pub(crate) fn discover_mana_value(card: &CardDefinition) -> u32 {
    layers::printed_mana_value_for_face(card, crate::game::state::FaceState::Front, Zone::Exile)
}

/// CR 701.55a: True when `card` is a nonland card whose mana value is less than
/// or equal to `max_mv` (inclusive, unlike Cascade's strict `<`).
pub(crate) fn discover_card_is_eligible(card: &CardDefinition, max_mv: u32) -> bool {
    !card.has_type(CardType::Land) && discover_mana_value(card) <= max_mv
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
enum Move {
    Shuffle {
        object: ObjectRef,
        owner: SeatId,
        limit: u32,
    },
    Hand {
        scan: EventId,
    },
    Bottom {
        scan: EventId,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DiscoverMove {
    pub(super) path: InstructionPath,
    step: Move,
    pub(super) zone: ZoneContinuation,
}

fn movement(
    state: &State,
    entry: &StackEntry,
    step: &Move,
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    let (objects, destination, anchor) = match *step {
        Move::Shuffle { object, .. } => (vec![object], Zone::Library, cause(entry)),
        Move::Hand { scan } => {
            let hit = scan_receipt(state, scan)
                .and_then(|receipt| receipt.hit)
                .ok_or_else(|| invalid_state("Discover hand move lacks an exiled hit"))?;
            (vec![hit], Zone::Hand, Some(scan))
        }
        Move::Bottom { scan } => {
            let receipt =
                scan_receipt(state, scan).ok_or_else(|| invalid_state("Missing Discover scan"))?;
            (receipt.missed.to_vec(), Zone::Library, Some(scan))
        }
    };
    let proposals = objects
        .into_iter()
        .map(|object| {
            ZoneProposal::for_object(state, object, destination, None).map_err(Error::from)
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

impl DiscoverMove {
    pub(super) fn validate(
        &self,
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
                    super::path::operation_at(catalog, entry, &self.path)?
                else {
                    return Err(invalid_state("Missing Discover shuffle"));
                };
                let card = state.object(object)?;
                if entry.object.targets.get(usize::from(*target))
                    != Some(&Target::Object { object })
                    || card.zone != Zone::Battlefield
                    || card.phased_out
                    || card.owner != owner
                    || layers::predicates::mana_value_of(state, catalog, object)?.unwrap_or(0)
                        != limit
                {
                    return Err(invalid_state("Discover shuffle changed its target"));
                }
            }
            Move::Hand { scan } => {
                let receipt = validate_scan(state, catalog, entry, &self.path, scan)?;
                let hit = receipt
                    .hit
                    .ok_or_else(|| invalid_state("Discover hand move lost its hit"))?;
                let card = state.object(hit)?;
                if !exact_decline(state, scan, receipt.actor)
                    || card.owner != receipt.actor
                    || card.zone != Zone::Exile
                    || card.face_down
                    || !catalog.card(&card.definition)
                        .is_some_and(|definition| discover_card_is_eligible(definition, receipt.limit))
                {
                    return Err(invalid_state(
                        "Discover hand move changed its actor or choice",
                    ));
                }
            }
            Move::Bottom { scan } => {
                let receipt = validate_scan(state, catalog, entry, &self.path, scan)?;
                if let Some(hit) = receipt.hit
                    && (!exact_decline(state, scan, receipt.actor)
                        || !events::events_after(state, scan).iter().any(|row|
                            row.cause == Some(scan) && matches!(row.kind, EventKind::ZoneChanged {
                                from: Some(previous), origin: Zone::Exile,
                                destination: Zone::Hand | Zone::Command, ..
                            } if previous == hit)))
                {
                    return Err(invalid_state(
                        "Discover bottoming began before the hit left exile",
                    ));
                }
            }
        }
        let (proposals, options) = movement(state, entry, &self.step)?;
        if self.zone.proposals() != proposals.as_slice() || self.zone.options() != &options {
            return Err(invalid_state(
                "Discover replacement changed the proposed move",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.zone)?;
        Ok(())
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, catalog, entry)?;
        let selected = scheduler::decode_zone_choice(self.zone.choice(), selection)?;
        let progress = events::resume_zone_change(state, catalog, self.zone, selected)?;
        finish_move(state, catalog, entry, &self.path, self.step, progress)
    }
}

fn start_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    step: Move,
) -> Result<EffectProgress, Error> {
    let (proposals, options) = movement(state, entry, &step)?;
    if proposals.is_empty() {
        return match step {
            Move::Bottom { scan } => finish_bottom(state, catalog, entry, scan, &[]),
            _ => Ok(completed(true)),
        };
    }
    let prepared = events::prepare_zone_with_options(state, catalog, proposals, options)?;
    finish_move(state, catalog, entry, path, step, prepared)
}

fn finish_move(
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
    let arrivals = events::commit_zone_change(state, catalog, draft)?;
    match step {
        Move::Shuffle { object, owner, limit } => {
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("Missing shuffled target"));
            };
            if arrival.previous != object || !matches!(arrival.destination, Zone::Library | Zone::Command) {
                return Err(invalid_state("Discover shuffle changed its exact target"));
            }
            let shuffle = events::shuffle_library_for_effect(state, owner, Some(arrival.event))?;
            events::emit_caused(state, shuffle, EventKind::Scheduler(SchedulerEvent::DiscoverShuffledTarget {
                stack: entry.id, object, owner, max_mana_value: limit,
            }))?;
            execute_discover_for_player(state, catalog, entry, owner, limit, path)
        }
        Move::Hand { scan } => {
            if !matches!(arrivals.as_slice(), [arrival] if matches!(arrival.destination, Zone::Hand | Zone::Command))
            {
                return Err(invalid_state("Discover hand move did not complete"));
            }
            start_move(state, catalog, entry, path, Move::Bottom { scan })
        }
        Move::Bottom { scan } => finish_bottom(state, catalog, entry, scan, &arrivals),
    }
}

fn finish_bottom(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scan_event: EventId,
    arrivals: &[events::ZoneArrival],
) -> Result<EffectProgress, Error> {
    let scan = scan_receipt(state, scan_event)
        .ok_or_else(|| invalid_state("Missing scan receipt"))?;
    if scan.stack != entry.id || scan.path.root() != entry.instruction {
        return Err(invalid_state("Discover bottom settlement lost its instruction"));
    }
    let actor = scan.actor;
    let treasure = match (scan.hit, super::path::operation_at(catalog, entry, scan.path)?) {
        (Some(hit), Operation::Discover { tapped_treasure_difference: Some(token), .. }) => {
            // The scan bound the exact exiled occurrence, whereas the child may
            // now be on the stack or the found card in hand. Its printed card
            // identity survives either move; a spell's cast face does not change this comparison.
            let definition = state.retained_object_definition(hit.id)
                .and_then(|id| catalog.card(id))
                .filter(|definition| discover_card_is_eligible(definition, scan.limit))
                .ok_or_else(|| invalid_state("Discover treasure lost its exact discovered card"))?;
            Some((token, scan.limit - discover_mana_value(definition)))
        }
        _ => None,
    };
    let landed: Vec<_> = arrivals
        .iter()
        .filter(|arrival| arrival.destination == Zone::Library)
        .map(|arrival| arrival.object)
        .collect();
    if !landed.is_empty() {
        let library = state.library_objects(actor)?;
        let window = library
            .get(..landed.len())
            .ok_or_else(|| invalid_state("Missing Discover bottom window"))?;
        let landed_set = landed
            .iter()
            .copied()
            .collect::<std::collections::BTreeSet<_>>();
        if landed_set.len() != window.len()
            || !window.iter().all(|object| landed_set.contains(object))
        {
            return Err(invalid_state(
                "Discover would reorder unrelated library cards",
            ));
        }
        let mut bottom = landed;
        for index in (1..bottom.len()).rev() {
            let swap = state
                .random_below(Some(DISCOVER_BOTTOM_RNG_STREAM), (index + 1) as u64)?
                as usize;
            bottom.swap(index, swap);
        }
        state.finish_scry(actor, window.len(), window, &[], &bottom)?;
    }
    if let Some((token, count @ 1..)) = treasure {
        super::tokens::create_with_flags(
            state, catalog, entry, token, actor, count, true, false, None, false,
        )?;
    }
    Ok(completed(true))
}

pub(super) fn shuffle_then_discover(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    object: ObjectRef,
    owner: SeatId,
    limit: u32,
) -> Result<EffectProgress, Error> {
    start_move(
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    scan: EventId,
    actor: SeatId,
) -> Result<EffectProgress, Error> {
    events::emit_caused(
        state,
        scan,
        EventKind::Scheduler(SchedulerEvent::DiscoverDeclined { scan, actor }),
    )?;
    start_move(state, catalog, entry, path, Move::Hand { scan })
}

fn post_cast_replacement_needed(
    state: &State,
    entry: &StackEntry,
    catalog: &Catalog,
    scan: EventId,
) -> Result<bool, Error> {
    let (proposals, options) = movement(state, entry, &Move::Bottom { scan })?;
    if proposals.is_empty() {
        return Ok(false);
    }
    Ok(matches!(
        events::prepare_zone_with_options(state, catalog, proposals, options)?,
        ZoneProgress::Awaiting(_)
    ))
}

fn ordinary_declaration_needed(card: &CardDefinition) -> bool {
    card.layout != CardLayout::Single || card.secondary_face.is_some()
        || card.spell_ability().is_some_and(|ability| ability.has_mode_shape() || !ability.target_groups.is_empty())
}

fn child_request(hit: ObjectRef, limit: u32, ordinary: bool, face: FaceState) -> child_cast::ChildRequest {
    let authority = if ordinary {
        child_cast::ChildAuthority::DiscoverDeclaration { face }
    } else {
        child_cast::ChildAuthority::Existing
    };
    child_cast::ChildRequest { source: hit, origin: Zone::Exile, limit, authority }
}

fn declared_candidates(
    state: &State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, hit: ObjectRef,
    limit: u32, ordinary: bool,
) -> Result<Vec<Offer>, Error> {
    let def = catalog.card(&state.object(hit)?.definition)
        .ok_or_else(|| invalid_state("Discover hit lost its definition"))?;
    let mut offers = Vec::new();
    for (face, _, _) in crate::game::actions::child_cast::resolution_spell_faces(def) {
        if let Some(child) = child_cast::declare(state, catalog, entry, child_request(hit, limit, ordinary, face))? {
            if child.actor != actor || offers.iter().any(|offer: &Offer| offer.action == child.offer.action) {
                return Err(invalid_state("Discover produced an ambiguous face or chooser"));
            }
            offers.push(child.offer);
        }
    }
    Ok(offers)
}

fn execute_discover_for_player(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    max_mv: u32,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if !state.player(actor)?.in_game {
        return Ok(completed(false));
    }
    if !entry.targets_checked
        || path.root() != entry.instruction
        || scheduler::stack(state).last() != Some(entry)
    {
        return Err(invalid_state(
            "Discover requires the active checked resolution cursor",
        ));
    }
    let start = events::tail(state);
    if !path.children().is_empty()
        && (!super::resolution_ability(catalog, entry)?
            .is_some_and(|ability| ability.terminal_optional_death_discover(path.root()).is_some())
            || !optional_scan_approved(state, path, entry.id, actor, start))
    {
        return Err(invalid_state("nested Discover lacks its exact terminal optional acceptance"));
    }
    let mut missed = Vec::new();
    let mut hit = None;
    while let Some(top) = state.top_of_library(actor) {
        let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)?;
        let options = ZoneOptions {
            cause: cause(entry),
            ..ZoneOptions::default()
        };
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(state, catalog, vec![proposal], options)?
        else {
            return Err(invalid_state(
                "Unexpected replacement on a library-to-exile move",
            ));
        };
        let arrivals = events::commit_zone_change(state, catalog, draft)?;
        let [arrival] = arrivals.as_slice() else {
            return Err(invalid_state("Missing Discover arrival"));
        };
        let card = state.object(arrival.object)?;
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
        if discover_card_is_eligible(def, max_mv) {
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
    let scan = match cause(entry) {
        Some(parent) => events::emit_caused(state, parent, event)?,
        None => events::emit(state, event)?,
    };
    let Some(hit) = hit else {
        return start_move(state, catalog, entry, path, Move::Bottom { scan });
    };
    let def = catalog.card(&state.object(hit)?.definition)
        .ok_or_else(|| invalid_state("Discover hit lost its definition"))?;
    let ordinary_declaration = ordinary_declaration_needed(def);
    let requires_targets = def.spell_ability().is_some_and(|ability| !ability.targets.is_empty());
    let (quote, declaration, other_declarations) = if requires_targets || ordinary_declaration {
        let mut choices = declared_candidates(state, catalog, entry, actor, hit, max_mv, ordinary_declaration)?.into_iter();
        let Some(first) = choices.next() else {
            return put_in_hand(state, catalog, entry, path, scan, actor);
        };
        (None, Some(first), choices.collect())
    } else {
        let Some(quote) = child_cast::quote(state, catalog, entry, hit, Zone::Exile, max_mv)? else {
            return put_in_hand(state, catalog, entry, path, scan, actor);
        };
        (Some(quote), None, Vec::new())
    };
    // A pending commander replacement after the child is pushed needs a
    // scheduler capable of suspending a parent below its live child.
    if post_cast_replacement_needed(state, entry, catalog, scan)? {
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

pub(crate) fn execute_discover(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let limit = amounts::magnitude(state, catalog, entry, amount)?;
    execute_discover_for_player(state, catalog, entry, entry.object.controller, limit, path)
}

pub(crate) fn resume_discover(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: DiscoverRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate_receipt(state, catalog, entry)?;
    let cast = scheduler::replies::decode_binary_choice(
        selection,
        DISCOVER_CAST,
        DISCOVER_OPTION_CAST,
        DISCOVER_OPTION_HAND,
    )?;
    if !cast {
        return put_in_hand(
            state,
            catalog,
            entry,
            &request.path,
            request.scan,
            request.actor,
        );
    }
    if !request.cast_available(state, catalog, entry)? {
        return Err(invalid_state("Discover cast offer changed"));
    }
    child_cast::cast(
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
    finish_cast(state, catalog, entry, &request.path, request.scan)
}

fn finish_cast(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, scan: EventId,
) -> Result<EffectProgress, Error> {
    let progress = start_move(state, catalog, entry, path, Move::Bottom { scan })?;
    if matches!(progress, EffectProgress::Pending(_)) {
        return Err(invalid_state(
            "Discover cannot suspend after committing the child",
        ));
    }
    Ok(progress)
}

fn finish_declared_cast(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, scan: EventId,
) -> Result<EffectProgress, Error> {
    let (proposals, options) = movement(state, entry, &Move::Bottom { scan })?;
    if proposals.is_empty() {
        return finish_bottom(state, catalog, entry, scan, &[]);
    }
    let demands = proposals.iter().map(|proposal|
        (proposal.object, events::DepartureDemand::default())).collect();
    let ZoneProgress::Complete(draft) =
        events::prepare_zone_with_options(state, catalog, proposals, options)?
    else {
        return Err(invalid_state("Discover cannot suspend after committing the child"));
    };
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)?;
    finish_bottom(state, catalog, entry, scan, &arrivals)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardFaceDefinition, CardProvenance,
        ManaColor, ManaCost, ManaOutput, Operation, fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "30000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "30000000-0000-0000-0000-000000000002";
    const EXPENSIVE_ID: &str = "30000000-0000-0000-0000-000000000003";
    const EQUAL_MV_ID: &str = "30000000-0000-0000-0000-000000000004";
    const KEEPER_ID: &str = "30000000-0000-0000-0000-000000000005";
    const NO_COST_ID: &str = "30000000-0000-0000-0000-000000000006";
    const SPLIT_ID: &str = "30000000-0000-0000-0000-000000000007";

    fn mana(generic: u16, red: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, 0, red, 0, 0],
        }
    }

    fn card_def(id: &str, types: Vec<CardType>, mana_cost: Option<ManaCost>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_spell = !types.contains(&CardType::Land);
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: if is_spell && mana_cost.is_some() {
                vec![ManaColor::Red]
            } else {
                vec![]
            },
            color_identity: if is_spell && mana_cost.is_some() {
                vec![ManaColor::Red]
            } else {
                vec![]
            },
            mana_cost,
            aura_enchant: None,
            abilities: if is_spell {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![Operation::Discover {
                        amount: AmountExpr::Fixed(3),
                        tapped_treasure_difference: None,
                    }],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:mana:0"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                energy_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 0, 0, 1,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn test_catalog() -> Catalog {
        let mut split = card_def(SPLIT_ID, vec![CardType::Instant], Some(mana(1, 1)));
        split.layout = CardLayout::Split;
        split.secondary_face = Some(CardFaceDefinition {
            face_id: "back".into(),
            name: "Split Back".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![ManaColor::Red],
            mana_cost: Some(mana(2, 1)),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{SPLIT_ID}:spell:back"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::GainLife { amount: 1 }],
            )],
        });
        fixture_catalog_v6(vec![
            card_def(SOURCE_ID, vec![CardType::Sorcery], Some(mana(3, 1))),
            card_def(LAND_ID, vec![CardType::Land], None),
            card_def(EXPENSIVE_ID, vec![CardType::Sorcery], Some(mana(3, 1))), // MV 4
            card_def(EQUAL_MV_ID, vec![CardType::Instant], Some(mana(2, 1))),  // MV 3
            card_def(KEEPER_ID, vec![CardType::Instant], Some(mana(0, 1))),    // MV 1
            card_def(NO_COST_ID, vec![CardType::Sorcery], None),               // MV 0 (CR 202.3a)
            split,                                                              // MV 2 + 3 = 5 (CR 709.4b)
        ])
        .unwrap()
    }

    fn lib_card(def: &str) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Library,
            tapped: false,
            commander: false,
        }
    }

    /// Build a v6 `State` with event-time enabled on turn 1.
    /// `library_bottom_to_top` lists cards from bottom index to top index.
    fn test_state(catalog: &Catalog, seed: u64, library_bottom_to_top: &[&str]) -> (State, StackEntry) {
        let mut cards = vec![FixtureCard {
            definition: SOURCE_ID.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for &def in library_bottom_to_top {
            cards.push(lib_card(def));
        }
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "discover-test".into(),
                seed,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;

        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let mut entry = entry;
        state.scheduler.turn.step = crate::game::scheduler::Step::Upkeep;
        entry.public_announcement = Some(events::emit(&mut state, EventKind::Scheduler(
            crate::game::scheduler::SchedulerEvent::StackAdded {
                stack: entry.id, controller: entry.object.controller,
                disclosure: Some(crate::game::scheduler::PublicStackAnnouncement {
                    declared_modes: Vec::new(),
                    source: entry.object.source.unwrap(), program: entry.object.program.clone(),
                    basis: crate::game::scheduler::StackDisclosureBasis::PublicSource,
                }),
            }
        )).unwrap());
        state.scheduler.stack.push(entry.clone());
        (state, entry)
    }

    fn reply(option: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: DISCOVER_CAST.into(),
                values: vec![ChoiceValue::Option { id: option.into() }],
            }],
        }
    }

    #[test]
    fn discover_eligibility_respects_inclusive_mv_no_cost_and_split() {
        let catalog = test_catalog();
        let land = catalog.card(LAND_ID).unwrap();
        let expensive = catalog.card(EXPENSIVE_ID).unwrap();
        let equal = catalog.card(EQUAL_MV_ID).unwrap();
        let no_cost = catalog.card(NO_COST_ID).unwrap();
        let split = catalog.card(SPLIT_ID).unwrap();

        assert!(!discover_card_is_eligible(land, 3));
        assert!(!discover_card_is_eligible(expensive, 3)); // MV 4 > 3
        assert!(discover_card_is_eligible(equal, 3));      // MV 3 <= 3 (inclusive!)
        assert!(discover_card_is_eligible(no_cost, 0));    // MV 0 (CR 202.3a)
        assert!(!discover_card_is_eligible(split, 4));     // MV 2 + 3 = 5 > 4 (CR 709.4b)
        assert!(discover_card_is_eligible(split, 5));      // MV 5 <= 5
    }

    #[test]
    fn discover_cast_is_immediate_free_and_replays_before_child_resolution() {
        exercise_discover_cast(false, false, false, false);
    }

    #[test]
    fn discover_declares_opponent_target_in_the_saved_resolving_window() {
        exercise_discover_cast(true, true, false, false);
    }

    #[test]
    fn discover_targeted_hit_without_mandatory_tax_goes_to_hand() {
        exercise_discover_cast(true, false, false, false);
    }

    #[test]
    fn discover_declares_a_mode_and_target_then_restores_the_paid_child() {
        exercise_discover_cast(true, true, true, false);
    }

    #[test]
    fn discover_offers_both_faces_and_restores_the_selected_back_face() {
        exercise_discover_cast(true, true, false, true);
    }

    fn exercise_discover_cast(targeted: bool, funded: bool, modal: bool, back_face: bool) {
        use crate::game::{Command, Game, Viewer, wire::PaymentQuoteRequest};
        use std::sync::Arc;
        let parent = card_def(SOURCE_ID, vec![CardType::Instant], Some(mana(0, 0)));
        // A non-instant that cannot be paid from hand and must bypass normal timing.
        let mut child = card_def(EQUAL_MV_ID, vec![CardType::Sorcery], Some(mana(2, 1)));
        if modal {
            use crate::game::artifacts::{ModeDefinition, TargetRequirement, cost::ModeId};
            child.abilities[0].instructions.clear();
            child.abilities[0].modes = vec![
                ModeDefinition {
                    id: ModeId(0), targets: vec![TargetRequirement::OpponentPlayer],
                    instructions: vec![Operation::Damage { target: 0, amount: 7 }],
                    target_groups: vec![], distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1), targets: vec![], instructions: vec![Operation::GainLife { amount: 7 }],
                    target_groups: vec![], distinct_this_turn: false,
                },
            ];
        } else if targeted {
            child.abilities[0].targets = vec![crate::game::artifacts::TargetRequirement::OpponentPlayer];
            child.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 7 }];
        } else {
            child.abilities[0].instructions = vec![Operation::GainLife { amount: 7 }];
        }
        let back_id = format!("{EQUAL_MV_ID}:spell:Back");
        if back_face {
            let mut back = child.abilities[0].clone();
            back.id = back_id.clone();
            child.layout = CardLayout::ModalDfc;
            child.secondary_face = Some(CardFaceDefinition {
                face_id: "Back".into(), name: "Discover Back".into(),
                card_types: vec![CardType::Sorcery], legendary: false, basic: false,
                snow: false, world: false, subtypes: vec![], power: None,
                toughness: None, loyalty: None, defense: None, keywords: vec![],
                colors: vec![ManaColor::Red], mana_cost: Some(mana(1, 1)),
                aura_enchant: None, saga_final_chapter: None, abilities: vec![back],
            });
        }
        use crate::game::artifacts::{CastCostModifier, ObjectPredicate, fixture_ability};
        use crate::game::artifacts::action_targets::AffectedSpellController;
        let mut keeper = card_def(KEEPER_ID, vec![CardType::Artifact], Some(mana(0, 1)));
        keeper.abilities[0].instructions.clear();
        keeper.abilities.push(fixture_ability(format!("{KEEPER_ID}:tax"), AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack], types_all: vec![CardType::Sorcery], ..Default::default()
                },
                generic_reduction: 0, generic_increase: 1,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, applies_to_self: false, condition: None, target_condition: None,
            },
        }, vec![], vec![]));
        let catalog = Arc::new(
            fixture_catalog_v6(vec![
                parent, child, keeper,
                card_def(LAND_ID, vec![CardType::Land], None),
                card_def(EXPENSIVE_ID, vec![CardType::Sorcery], Some(mana(3, 1))),
            ]).unwrap(),
        );
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "discover-immediate".into(),
                seed: 42,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: [
                    FixtureCard { zone: Zone::Hand, ..lib_card(SOURCE_ID) },
                    lib_card(KEEPER_ID), lib_card(EQUAL_MV_ID),
                    lib_card(EXPENSIVE_ID), lib_card(LAND_ID),
                ].into_iter()
                    .chain(targeted.then_some(FixtureCard { zone: Zone::Battlefield, ..lib_card(KEEPER_ID) }))
                    .chain(funded.then_some(FixtureCard { zone: Zone::Battlefield, ..lib_card(LAND_ID) }))
                    .collect(),
            },
        )
        .unwrap();
        fn issue(game: &mut Game, kind: &str, selection: Selection) -> Result<(), Error> {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor))?.decision.unwrap();
            let offer = decision
                .offers
                .iter()
                .find(|offer| {
                    match (&offer.action, kind) {
                        (Action::Cast { ability, .. }, "back_cast") => ability.ends_with(":Back"),
                        (Action::Cast { .. }, "cast") | (Action::Pass, "pass")
                            | (Action::Choose, "choose") => true,
                        _ => false,
                    }
                })
                .expect("missing game offer");
            game.submit(&Command {
                pilot: actor,
                decision_id: decision.id,
                expected_revision: decision.revision,
                offer_id: offer.id,
                selection,
            })?;
            Ok(())
        }
        let empty = || Selection {
            choices: Vec::new(),
        };
        issue(&mut game, "cast", empty()).unwrap();
        issue(&mut game, "pass", empty()).unwrap();
        issue(&mut game, "pass", empty()).unwrap();
        if targeted && !funded {
            let state = game.trusted_state();
            assert!(scheduler::stack(state).is_empty());
            let [hit] = state.objects_in(CASTER, Zone::Hand) else { panic!("Discover must put its hit in hand") };
            let hit = state.card(*hit).unwrap();
            assert_eq!(hit.definition, EQUAL_MV_ID);
            assert!(state.play_permission(CASTER, hit.reference()).is_none());
            assert!(!events::journal(state).iter().any(|row| matches!(&row.kind,
                EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { .. }))));
            Game::restore(catalog, game.snapshot()).unwrap();
            return;
        }
        assert_eq!(game.decision_owner(), Some(CASTER));
        let before = serde_json::to_vec(&game.snapshot()).unwrap();
        let restore =
            || Game::restore(catalog.clone(), serde_json::from_slice(&before).unwrap()).unwrap();
        let mut replay = restore();
        let mut decline = restore();
        let parent_id = scheduler::stack(game.trusted_state())[0].id;
        let hit = events::journal(game.trusted_state())
            .iter()
            .find_map(|row| match row.kind {
                EventKind::Scheduler(SchedulerEvent::DiscoverScan {
                    hit: Some(object), ..
                }) => Some(object),
                _ => None,
            })
            .unwrap();
        assert_eq!(
            validated_exile_hit(game.trusted_state(), parent_id, hit, 3),
            Some(CASTER)
        );
        assert_eq!(
            validated_exile_hit(game.trusted_state(), parent_id, hit, 2),
            None
        );
        assert_eq!(
            validated_exile_hit(game.trusted_state(), StackId(999), hit, 3),
            None
        );
        assert!(issue(&mut game, "choose", reply("printed")).is_err());
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
        issue(&mut decline, "choose", reply(DISCOVER_OPTION_HAND)).unwrap();
        let hand = decline.trusted_state();
        assert!(scheduler::stack(hand).is_empty());
        assert_eq!(hand.card(hit.id).unwrap().zone, Zone::Hand);
        assert!(hand.play_permission(CASTER, hit).is_none());
        assert_eq!(validated_exile_hit(hand, parent_id, hit, 3), None);
        let select_target = |seat| {
            let mut choices = Vec::new();
            if modal {
                choices.push(ChoiceInput {
                    slot: "mode".into(), values: vec![ChoiceValue::Option { id: "mode_0".into() }],
                });
            }
            choices.push(ChoiceInput {
                slot: if modal { "mode_0_target_0" } else { "target_0" }.into(),
                values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
            });
            Selection { choices }
        };
        if targeted {
            let decision = game.observe(Viewer::Seat(CASTER)).unwrap().decision.unwrap();
            let mut casts = decision.offers.iter().filter(|offer| matches!(offer.action,
                Action::Cast { source, .. } if source == hit)).collect::<Vec<_>>();
            assert_eq!(casts.len(), if back_face { 2 } else { 1 });
            if back_face {
                casts.retain(|offer| matches!(&offer.action,
                    Action::Cast { ability, .. } if ability == &back_id));
            }
            let [offer] = casts.as_slice() else { panic!("one exact selected child offer"); };
            let quote = PaymentQuoteRequest {
                expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, prefix: select_target(OPPONENT),
            };
            assert!(game.quote_payment(Viewer::Seat(CASTER), &quote).unwrap().can_finish);
            assert!(game.quote_payment(Viewer::Seat(OPPONENT), &quote).is_err());
            assert!(issue(&mut game, "cast", empty()).is_err());
            assert!(issue(&mut game, "cast", select_target(CASTER)).is_err());
            assert!(issue(&mut game, "choose", reply(DISCOVER_OPTION_CAST)).is_err());
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
        }
        let parent = &scheduler::stack(game.trusted_state())[0];
        let announcement = parent.public_announcement.unwrap();
        assert_eq!(
            authorized_exile_hit(game.trusted_state(), parent_id, announcement, &InstructionPath::flat(1).unwrap(), hit, 3),
            None,
        );
        for live in [&mut game, &mut replay] {
            if targeted {
                issue(live, if back_face { "back_cast" } else { "cast" }, select_target(OPPONENT)).unwrap();
            } else {
                issue(live, "choose", reply(DISCOVER_OPTION_CAST)).unwrap();
            }
            let state = live.trusted_state();
            let [spell] = scheduler::stack(state) else {
                panic!("only the child should remain");
            };
            assert_ne!(spell.id, parent_id);
            assert_eq!(spell.object.source.unwrap().id, hit.id);
            assert_eq!(spell.object.controller, CASTER);
            if back_face {
                assert_eq!(spell.object.program.ability.as_ref(), Some(&back_id));
                assert_eq!(state.face_state(spell.object.source.unwrap()), Some(FaceState::Back));
            }
            if targeted {
                assert_eq!(spell.object.targets, vec![Target::Player { seat: OPPONENT }]);
                if modal {
                    assert_eq!(spell.paid_cost.as_ref().unwrap().declaration.mode,
                        Some(crate::game::artifacts::cost::ModeId(0)));
                }
                let committed = events::journal(state).iter().find(|row| matches!(&row.kind,
                    EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { child, .. })
                        if *child == spell.id)).unwrap().id;
                assert!(validates_declared_settlement(state, parent_id, hit, 3, committed));
                assert!(!validates_declared_settlement(state, parent_id, hit, 3, announcement));
            } else {
                assert!(spell.object.targets.is_empty());
            }
            assert_eq!(spell.paid_cost.as_ref().unwrap().mana_spent,
                [0, 0, 0, 0, 0, if targeted { 1 } else { 0 }]);
            assert_eq!(
                spell.paid_cost.as_ref().unwrap().declaration.cast_method,
                crate::game::artifacts::cast_permissions::CastMethod::WithoutManaCost
            );
            assert!(state.play_permission(CASTER, hit).is_none());
            assert_eq!(state.player(CASTER).unwrap().life, 40);
            let lib = state.library_objects(CASTER).unwrap();
            assert_eq!(lib.len(), 3);
            assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
            let mut bottom: Vec<_> = lib[1..]
                .iter()
                .map(|object| state.object(*object).unwrap().definition.as_str())
                .collect();
            bottom.sort();
            assert_eq!(bottom, vec![LAND_ID, EXPENSIVE_ID]);
        }
        let after = serde_json::to_vec(&game.snapshot()).unwrap();
        assert_eq!(after, serde_json::to_vec(&replay.snapshot()).unwrap());
        let mut restored =
            Game::restore(catalog.clone(), serde_json::from_slice(&after).unwrap()).unwrap();
        for live in [&mut game, &mut restored] {
            issue(live, "pass", empty()).unwrap();
            issue(live, "pass", empty()).unwrap();
            let state = live.trusted_state();
            assert_eq!(state.player(CASTER).unwrap().life, if targeted { 40 } else { 47 });
            assert_eq!(state.player(OPPONENT).unwrap().life, if targeted { 33 } else { 40 });
            assert!(scheduler::stack(state).is_empty());
        }
        assert_eq!(
            serde_json::to_vec(&game.snapshot()).unwrap(),
            serde_json::to_vec(&restored.snapshot()).unwrap()
        );
    }

    #[test]
    fn discover_decline_puts_hit_in_hand_without_permission_and_bottoms_misses() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            42,
            &[KEEPER_ID, EQUAL_MV_ID, EXPENSIVE_ID, LAND_ID],
        );
        let root_path = InstructionPath::flat(0).unwrap();
        let EffectProgress::Pending(decision) = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap() else {
            panic!("expected pending discover choice");
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::Discover");
        };
        let old_hit = request.hit;
        let resumed =
            resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_HAND))
                .unwrap();
        assert!(matches!(
            resumed,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.play_permission(CASTER, old_hit).is_none());
        let hand = state.objects_in(CASTER, Zone::Hand);
        assert_eq!(hand.len(), 1);
        assert_eq!(
            state.card(hand[0]).unwrap().definition.as_str(),
            EQUAL_MV_ID
        );
        let lib = state.library_objects(CASTER).unwrap();
        assert_eq!(lib.len(), 3);
        assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
    }

    #[test]
    fn discover_empty_library_and_all_lands_bottom_cleanly_without_prompt() {
        let catalog = test_catalog();
        let root_path = InstructionPath::flat(0).unwrap();

        // Empty library -> Skipped, no pending choice.
        let (mut empty_state, empty_entry) = test_state(&catalog, 7, &[]);
        let empty_res = execute_discover(
            &mut empty_state,
            &catalog,
            &empty_entry,
            &AmountExpr::Fixed(4),
            &root_path,
        )
        .unwrap();
        assert!(matches!(
            empty_res,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(empty_state.library_objects(CASTER).unwrap().is_empty());

        // All lands (and MV > N) -> Applied, all bottomed, no pending choice.
        let (mut lands_state, lands_entry) =
            test_state(&catalog, 7, &[LAND_ID, EXPENSIVE_ID, LAND_ID]);
        let lands_res = execute_discover(
            &mut lands_state,
            &catalog,
            &lands_entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap();
        assert!(matches!(
            lands_res,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(lands_state.library_objects(CASTER).unwrap().len(), 3);
        assert!(lands_state.objects_in(CASTER, Zone::Exile).is_empty());
    }

    #[test]
    fn discover_mv_above_limit_is_skipped_and_bottom_order_is_deterministic() {
        let catalog = test_catalog();
        let root_path = InstructionPath::flat(0).unwrap();
        let run_once = |seed| -> (Vec<String>, u64) {
            let (mut state, entry) = test_state(
                &catalog,
                seed,
                &[KEEPER_ID, EQUAL_MV_ID, EXPENSIVE_ID, SPLIT_ID, LAND_ID, EXPENSIVE_ID],
            );
            let EffectProgress::Pending(decision) = execute_discover(
                &mut state,
                &catalog,
                &entry,
                &AmountExpr::Fixed(3),
                &root_path,
            )
            .unwrap() else {
                panic!("expected pending discover choice");
            };
            let PendingInstruction::Discover { request } = decision.continuation.pending else {
                panic!("expected PendingInstruction::Discover");
            };
            assert_eq!(
                state.object(request.hit).unwrap().definition.as_str(),
                EQUAL_MV_ID
            );
            assert_eq!(request.missed.len(), 4);
            resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_HAND))
                .unwrap();
            let lib = state.library_objects(CASTER).unwrap();
            assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
            let bottom = lib[1..]
                .iter()
                .map(|&r| state.object(r).unwrap().definition.as_str().to_owned())
                .collect();
            (bottom, state.rng_position(Some(DISCOVER_BOTTOM_RNG_STREAM)))
        };

        let (order_a, rng_a) = run_once(12345);
        let (order_b, rng_b) = run_once(12345);
        assert_eq!(order_a, order_b);
        assert_eq!(rng_a, rng_b);
        assert!(rng_a > 0);
    }

    #[test]
    fn discover_cast_prohibition_moves_hit_to_hand_and_invalidates_a_stale_offer() {
        let catalog = test_catalog();
        let root = InstructionPath::flat(0).unwrap();
        let (mut state, entry) = test_state(&catalog, 12, &[KEEPER_ID, EQUAL_MV_ID, LAND_ID]);
        state.engage_spell_cast_lock_this_turn(CASTER);
        let progress =
            execute_discover(&mut state, &catalog, &entry, &AmountExpr::Fixed(3), &root).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let hand = state.objects_in(CASTER, Zone::Hand);
        assert_eq!(hand.len(), 1);
        assert_eq!(
            state.card(hand[0]).unwrap().definition.as_str(),
            EQUAL_MV_ID
        );
        assert!(state.objects_in(CASTER, Zone::Exile).is_empty());
        assert_eq!(state.library_objects(CASTER).unwrap().len(), 2);

        let (mut state, entry) = test_state(&catalog, 13, &[EQUAL_MV_ID]);
        let EffectProgress::Pending(decision) =
            execute_discover(&mut state, &catalog, &entry, &AmountExpr::Fixed(3), &root).unwrap()
        else {
            panic!("expected a free-cast offer")
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("wrong Discover continuation")
        };
        let quoted = request.hit;
        state.engage_spell_cast_lock_this_turn(CASTER);
        assert_eq!(request.slot(&state, &catalog, &entry).unwrap().options,
            [ChoiceValue::Option { id: DISCOVER_OPTION_HAND.into() }]);
        assert!(
            resume_discover(
                &mut state,
                &catalog,
                &entry,
                request.clone(),
                &reply(DISCOVER_OPTION_CAST)
            )
            .is_err()
        );
        assert_eq!(state.object(quoted).unwrap().zone, Zone::Exile);
        assert!(state.play_permission(CASTER, quoted).is_none());
        resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_HAND)).unwrap();
        assert_eq!(state.card(quoted.id).unwrap().zone, Zone::Hand);
    }

    #[test]
    fn discover_unchecked_resolution_cannot_exile_or_offer_a_cast() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(&catalog, 14, &[EQUAL_MV_ID]);
        entry.targets_checked = false;
        let top = state.top_of_library(CASTER);
        let tail = events::tail(&state);
        assert!(execute_discover(&mut state, &catalog, &entry, &AmountExpr::Fixed(3),
            &InstructionPath::flat(0).unwrap()).is_err());
        assert_eq!(state.top_of_library(CASTER), top);
        assert_eq!(events::tail(&state), tail);
    }

    #[test]
    fn discover_requires_mandatory_mana_increase_and_waives_only_the_base_price() {
        use crate::game::artifacts::{CastCostModifier, ObjectPredicate, fixture_ability};
        use crate::game::artifacts::action_targets::AffectedSpellController;
        let mut tax = card_def(KEEPER_ID, vec![CardType::Artifact], Some(mana(0, 1)));
        tax.abilities[0].instructions.clear();
        tax.abilities.push(fixture_ability(format!("{KEEPER_ID}:tax"), AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None, predicate: ObjectPredicate { zones: vec![Zone::Stack],
                    types_all: vec![CardType::Instant], ..Default::default() },
                generic_reduction: 0, generic_increase: 2,
                affected_controller: AffectedSpellController::SourceController,
                quantity: None, applies_to_self: false, condition: None, target_condition: None,
            },
        }, vec![], vec![]));
        let catalog = fixture_catalog_v6(vec![tax,
            card_def(SOURCE_ID, vec![CardType::Sorcery], Some(mana(1, 0))),
            card_def(EQUAL_MV_ID, vec![CardType::Instant], Some(mana(2, 1))),
        ]).unwrap();
        for (funds, option) in [(1, None), (2, Some(DISCOVER_OPTION_HAND)), (2, Some(DISCOVER_OPTION_CAST))] {
            let (mut state, entry) = test_state(&catalog, 15, &[EQUAL_MV_ID]);
            state.insert_card(FixtureCard { zone: Zone::Battlefield, ..lib_card(KEEPER_ID) },
                crate::game::state::ObjectKind::Card).unwrap();
            state.add_mana(CASTER, [0, 0, 0, 0, funds, 0]).unwrap();
            state.scheduler.next_stack = 2;
            state.scheduler.next_decision = 1;
            let path = InstructionPath::flat(0).unwrap();
            let progress = execute_discover(&mut state, &catalog, &entry, &AmountExpr::Fixed(3), &path).unwrap();
            match option {
                None => assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied))),
                Some(option) => {
                    let EffectProgress::Pending(decision) = progress else { panic!("expected a payable hit") };
                    let PendingInstruction::Discover { request } = decision.continuation.pending else {
                        panic!("wrong Discover continuation")
                    };
                    resume_discover(&mut state, &catalog, &entry, request, &reply(option)).unwrap();
                }
            }
            if option == Some(DISCOVER_OPTION_CAST) {
                let spell = scheduler::stack(&state).last().unwrap();
                assert_ne!(spell.id, entry.id);
                assert_eq!(spell.paid_cost.as_ref().unwrap().mana_spent, [0, 0, 0, 0, 2, 0]);
            } else {
                assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
                assert_eq!(scheduler::stack(&state).last().unwrap().id, entry.id);
            }
        }
    }

    #[test]
    fn discover_bottom_commander_replacement_restores_and_excludes_redirected_card() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(&catalog, 18, &[LAND_ID]);
        let commander = state
            .insert_card(
                FixtureCard {
                    commander: true,
                    ..lib_card(EXPENSIVE_ID)
                },
                crate::game::state::ObjectKind::Card,
            )
            .unwrap();
        let EffectProgress::Pending(decision) = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &InstructionPath::flat(0).unwrap(),
        )
        .unwrap() else {
            panic!("expected a commander replacement")
        };
        assert_eq!(decision.actor, CASTER);
        let PendingInstruction::DiscoverMove { request } = decision.continuation.pending else {
            panic!("expected a bottom replacement")
        };
        let bytes = serde_json::to_vec(&request).unwrap();
        let restored: DiscoverMove = serde_json::from_slice(&bytes).unwrap();
        restored.validate(&state, &catalog, &entry).unwrap();
        let mut forged = restored.clone();
        forged.path = InstructionPath::flat(1).unwrap();
        assert!(forged.validate(&state, &catalog, &entry).is_err());
        let redirect = Selection {
            choices: vec![ChoiceInput {
                slot: "replacement".into(),
                values: vec![ChoiceValue::Option {
                    id: "command".into(),
                }],
            }],
        };
        assert!(matches!(
            restored
                .resume(&mut state, &catalog, &entry, &redirect)
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.card(commander.id).unwrap().zone, Zone::Command);
        let library = state.library_objects(CASTER).unwrap();
        assert_eq!(library.len(), 1);
        assert_eq!(
            state.object(library[0]).unwrap().definition.as_str(),
            LAND_ID
        );
    }

    #[test]
    fn discover_rejects_invalid_reply_and_wrong_actor() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(&catalog, 9, &[EQUAL_MV_ID]);
        let root_path = InstructionPath::flat(0).unwrap();
        let EffectProgress::Pending(decision) = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap() else {
            panic!("expected pending discover choice");
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::Discover");
        };
        let mut wrong_ceiling = request.clone();
        wrong_ceiling.max_mana_value += 1;
        assert!(wrong_ceiling.validate(&state, &catalog, &entry).is_err());
        let mut wrong_hit = request.clone();
        wrong_hit.hit.incarnation += 1;
        assert!(wrong_hit.validate(&state, &catalog, &entry).is_err());
        let mut wrong_misses = request.clone();
        wrong_misses.missed.push(request.hit);
        assert!(wrong_misses.validate(&state, &catalog, &entry).is_err());
        let mut wrong_actor = request.clone();
        wrong_actor.actor = OPPONENT;
        assert!(wrong_actor.validate(&state, &catalog, &entry).is_err());

        assert!(
            resume_discover(&mut state, &catalog, &entry, request, &reply("bogus")).is_err()
        );
    }
}
