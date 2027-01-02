//! Occurrence receipts for actual authorized public library and exile disclosure.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::library_disclosure::{LibraryRevealReceipt, ExileFace};

use super::{EventError, EventId, EventKind, ZoneArrival, departure, emit, emit_caused, event_at};
use crate::game::artifacts::CardId;
use crate::game::state::{ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;


pub trait LibraryRevealReceiptExt: Sized {
    fn event(&self) -> EventId;
    fn owner(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn card(&self) -> &str;
}

impl LibraryRevealReceiptExt for LibraryRevealReceipt {
    fn event(&self) -> EventId {
        self.event
    }
    fn owner(&self) -> SeatId {
        self.owner
    }
    fn object(&self) -> ObjectRef {
        self.object
    }
    fn card(&self) -> &str {
        &self.card
    }
}


/// Opaque result passed to State's exact authorized exile access grant.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FaceUpExileProof {
    event: EventId,
    actor: SeatId,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
    duration: PlayPermissionDuration,
    issued_turn: Option<u64>,
    arrivals: Vec<ObjectRef>,
}

impl FaceUpExileProof {
    pub fn event(&self) -> EventId {
        self.event
    }
    pub fn actor(&self) -> SeatId {
        self.actor
    }
    pub fn arrivals(&self) -> &[ObjectRef] {
        &self.arrivals
    }
    pub fn price(&self) -> PermittedPlayPrice {
        self.price
    }
    pub fn issued_own_turn(&self) -> u64 {
        self.issued_own_turn
    }
    pub fn duration(&self) -> PlayPermissionDuration {
        self.duration
    }
    pub fn issued_turn(&self) -> Option<u64> {
        self.issued_turn
    }
}

pub fn require_live_seat(
    state: &State,
    seat: SeatId,
    message: &'static str,
) -> Result<(), EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

pub fn require_optional_cause(
    state: &State,
    cause: Option<EventId>,
    message: &'static str,
) -> Result<(), EventError> {
    if cause.is_some_and(|event| event_at(state, event).is_none()) {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

pub fn emit_optional_cause(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    match cause {
        Some(cause) => emit_caused(state, cause, kind),
        None => emit(state, kind),
    }
}

fn validate_retained_arrival<'a>(
    state: &'a State,
    arrival: &ZoneArrival,
    owner: SeatId,
    origin: Zone,
    missing_message: &'static str,
    mismatch_message: &'static str,
) -> Result<&'a super::DepartureReceipt, EventError> {
    let actual = departure(state, arrival.previous).ok_or(EventError::Invalid(missing_message))?;
    if actual.event != arrival.event
        || actual.destination != arrival.destination
        || actual.arrival != arrival.object
        || actual.before.owner != owner
        || actual.before.origin != origin
    {
        return Err(EventError::Invalid(mismatch_message));
    }
    Ok(actual)
}

pub fn shuffle_library_for_effect(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    shuffle_library_below_selection(host, state, owner, cause, &[])
}

pub fn shuffle_library_below_selection(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
    top: &[ObjectRef],
) -> Result<EventId, EventError> {
    require_optional_cause(
        state,
        cause,
        "shuffle lacks its actual preceding occurrence",
    )?;
    super::history::reserve_event_ids(state, 1, "event ID exhausted")?;
    host.shuffle_library_under_top(state, owner, top)?;
    emit_optional_cause(state, cause, EventKind::LibraryShuffled { owner })
}

pub fn reveal_public_library_top_caused(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
    require_live_seat(state, owner, "public reveal owner is not live")?;
    require_optional_cause(
        state,
        cause,
        "public reveal lacks its actual preceding occurrence",
    )?;
    let Some(object) = state.top_of_library(owner) else {
        return Ok(None);
    };
    let card = state.object(object)?;
    if card.owner != owner || card.zone != Zone::Library {
        return Err(EventError::Invalid(
            "revealed library top belongs to another owner or zone",
        ));
    }
    let card = card.definition.clone();
    let event = emit_optional_cause(
        state,
        cause,
        EventKind::LibraryTopRevealed {
            owner,
            object,
            definition: card.clone(),
        },
    )?;
    host.reveal_exact_library_top(state, owner, object, event)?;
    Ok(Some(LibraryRevealReceipt {
        event,
        owner,
        object,
        card,
    }))
}

/// The calling instruction binds the same ordered root and consumes the
/// shuffle receipt once. A held entry resumes from the returned reveal.
pub fn reveal_public_library_top(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    owner: SeatId,
    shuffle: EventId,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
    require_live_seat(state, owner, "public reveal owner is not live")?;
    if !matches!(event_at(state, shuffle).map(|row| &row.kind),
        Some(EventKind::LibraryShuffled { owner: actual }) if *actual == owner)
    {
        return Err(EventError::Invalid(
            "public reveal does not match its authorized shuffle",
        ));
    }
    reveal_public_library_top_caused(host, state, owner, Some(shuffle))
}

pub fn validate_owner_library_shuffle(
    state: &State,
    owner: SeatId,
    departure: EventId,
    shuffle: EventId,
) -> Result<(), EventError> {
    let matches = event_at(state, shuffle).is_some_and(|row| {
        row.cause == Some(departure)
            && matches!(row.kind, EventKind::LibraryShuffled { owner: actual } if actual == owner)
    });
    if !matches || event_at(state, departure).is_none() {
        return Err(EventError::Invalid(
            "shuffle differs from the exact preceding departure",
        ));
    }
    Ok(())
}

fn validate_held_public_library_reveal_row<'a>(
    state: &'a State,
    receipt: &LibraryRevealReceipt,
) -> Result<&'a super::Event, EventError> {
    if state.top_of_library(receipt.owner) != Some(receipt.object) {
        return Err(EventError::Invalid(
            "the revealed entry subject is no longer the library top",
        ));
    }
    let card = state.object(receipt.object)?;
    let Some(row) = event_at(state, receipt.event) else {
        return Err(EventError::Invalid("held reveal has no actual receipt"));
    };
    if card.owner != receipt.owner
        || card.zone != Zone::Library
        || card.definition != receipt.card
        || !matches!(&row.kind, EventKind::LibraryTopRevealed { owner, object, definition }
            if (*owner, *object, definition) == (receipt.owner, receipt.object, &receipt.card))
    {
        return Err(EventError::Invalid(
            "the held reveal changed its subject or actual shuffle",
        ));
    }
    Ok(row)
}

pub fn validate_held_public_library_reveal_caused(
    state: &State,
    receipt: &LibraryRevealReceipt,
    expected_cause: Option<EventId>,
) -> Result<(), EventError> {
    let row = validate_held_public_library_reveal_row(state, receipt)?;
    if row.cause != expected_cause
        || expected_cause.is_some_and(|cause| event_at(state, cause).is_none())
    {
        return Err(EventError::Invalid(
            "the held reveal changed its subject or actual cause",
        ));
    }
    Ok(())
}

pub fn validate_held_public_library_reveal(
    state: &State,
    receipt: &LibraryRevealReceipt,
) -> Result<(), EventError> {
    let row = validate_held_public_library_reveal_row(state, receipt)?;
    if !matches!(row.cause.and_then(|cause| event_at(state, cause)).map(|cause| &cause.kind),
        Some(EventKind::LibraryShuffled { owner }) if *owner == receipt.owner)
    {
        return Err(EventError::Invalid(
            "the held reveal changed its subject or actual shuffle",
        ));
    }
    Ok(())
}

pub fn public_library_top_matches(
    state: &State,
    event: EventId,
    owner: SeatId,
    object: ObjectRef,
) -> bool {
    matches!(event_at(state, event).map(|row| &row.kind),
        Some(EventKind::LibraryTopRevealed { owner: actual, object: subject, .. })
            if *actual == owner && *subject == object)
}

/// Selected identities become public at this instruction, independent of
/// their eventual destinations. The rest of the private library stays opaque.
pub fn publish_selected_library_reveal(
    state: &mut State,
    owner: SeatId,
    selected: &[ObjectRef],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    if selected.is_empty() {
        return Ok(None);
    }
    require_live_seat(state, owner, "library reveal owner is not live")?;
    let mut seen = BTreeSet::new();
    let mut contents = Vec::with_capacity(selected.len());
    for &object in selected {
        let card = state.object(object)?;
        if card.owner != owner || card.zone != Zone::Library || !seen.insert(object) {
            return Err(EventError::Invalid(
                "library reveal has a duplicate or foreign selected card",
            ));
        }
        contents.push(ExileFace {
            object,
            definition: card.definition.clone(),
        });
    }
    if contents.is_empty() {
        return Ok(None);
    }
    let kind = EventKind::SelectedLibraryRevealed { owner, contents };
    disclose(state, cause, kind).map(Some)
}

pub fn publish_hand_disclosure(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    disclose(state, cause, kind)
}

pub fn publish_effect_discard(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    catalog: &crate::game::artifacts::Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    if arrivals.is_empty() {
        return Ok(None);
    }
    require_live_seat(
        state,
        actor,
        "effect discard lacks its authorized participants",
    )?;
    require_live_seat(
        state,
        owner,
        "effect discard lacks its authorized participants",
    )?;
    let mut members = BTreeSet::new();
    for arrival in arrivals {
        let actual = validate_retained_arrival(
            state,
            arrival,
            owner,
            Zone::Hand,
            "discard lacks its actual retained departure",
            "effect discard differs from its exact committed hand departures",
        )?;
        if actual
            .before
            .discard_actor
            .is_some_and(|recorded| recorded != actor)
        {
            return Err(EventError::Invalid(
                "effect discard actor contradicts its committed departure",
            ));
        }
        if !members.insert(arrival.event) {
            return Err(EventError::Invalid(
                "effect discard differs from its exact committed hand departures",
            ));
        }
    }
    if catalog.schema_version() >= 6 {
        if super::journal(state).iter().any(|row| matches!(&row.kind,
            EventKind::EffectDiscarded { members: earlier, .. }
                if earlier.iter().any(|member| members.contains(member))))
        {
            return Err(EventError::Invalid("discard member already published"));
        }
        for arrival in arrivals {
            if authorized_discard(state, arrival.event, actor, owner).is_none() {
                return Err(EventError::Invalid("invalid discard departure authority"));
            }
        }
    }
    let members = arrivals.iter().map(|row| row.event).collect();
    let event = disclose(state, cause, EventKind::EffectDiscarded { actor, owner, members })?;
    if catalog.schema_version() >= 6 {
        host.publish_discard_subscribers(state, catalog, event)?;
    }
    Ok(Some(event))
}

fn authorized_discard(
    state: &State,
    member: EventId,
    actor: SeatId,
    owner: SeatId,
) -> Option<&super::DepartureReceipt> {
    use super::departures::{DepartureCause, PaidDepartureKind};
    let receipt = state.events.departures.discard_member(member)?;
    let EventKind::ZoneChanged { origin: Zone::Hand, destination, from, to, .. } =
        &event_at(state, member)?.kind else { return None };
    if receipt.before.origin != Zone::Hand || receipt.before.owner != owner
        || receipt.before.discard_actor.is_some_and(|actual| actual != actor)
        || receipt.destination != *destination
        || from.is_some_and(|prior| prior != receipt.before.object)
        || to.is_some_and(|arrival| arrival != receipt.arrival)
    {
        return None;
    }
    match &receipt.cause {
        DepartureCause::Move if receipt.before.discard_actor == Some(actor) => Some(receipt),
        DepartureCause::PaidCost { payer, operation: PaidDepartureKind::Discard, .. }
        | DepartureCause::SelectedPaidCost { payer, operation: PaidDepartureKind::Discard, .. }
            if actor == owner && *payer == owner => Some(receipt),
        _ => None,
    }
}

/// Resolve one owner-specific action. The private member list contains only
/// publicly identified opponent-effect arrivals. Costs still count toward the batch.
pub fn discard_receipt(
    state: &State,
    event: EventId,
) -> Option<(SeatId, Vec<ObjectRef>)> {
    let EventKind::EffectDiscarded { actor, owner, members } = &event_at(state, event)?.kind
        else { return None };
    if members.is_empty() { return None; }
    let mut seen = BTreeSet::new();
    let mut opponents = Vec::new();
    for &member in members {
        if member >= event || !seen.insert(member) { return None; }
        let receipt = authorized_discard(state, member, *actor, *owner)?;
        if actor != owner
            && matches!(receipt.cause, super::departures::DepartureCause::Move)
            && receipt.before.discard_actor == Some(*actor)
            && matches!(&event_at(state, member)?.kind, EventKind::ZoneChanged {
                to: Some(actual), destination: Zone::Graveyard | Zone::Exile | Zone::Battlefield, ..
            } if *actual == receipt.arrival)
        {
            opponents.push(receipt.arrival);
        }
    }
    if super::journal(state).iter().any(|row| row.id != event && matches!(&row.kind,
        EventKind::EffectDiscarded { members: other, .. }
            if other.iter().any(|id| seen.contains(id))))
    {
        return None;
    }
    Some((*owner, opponents))
}

fn disclose(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    require_optional_cause(state, cause, "public occurrence has no exact known cause")?;
    emit_optional_cause(state, cause, kind)
}

/// The authorized face-up operation supplies real ordinary zone arrivals.
/// The departed library alias is never included in the public disclosure.
pub fn publish_face_up_exile(
    state: &mut State,
    actor: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
    price: PermittedPlayPrice,
) -> Result<FaceUpExileProof, EventError> {
    publish_face_up_exile_with_duration(state, actor, arrivals, cause, price, PlayPermissionDuration::ThroughNextOwnTurn)
}

fn is_discarded_graveyard_exile_arrival(
    state: &State,
    actual: &super::DepartureReceipt,
    cause: Option<EventId>,
) -> bool {
    if actual.before.origin != Zone::Graveyard || actual.destination != Zone::Exile {
        return false;
    }
    let Some(cause_id) = cause else {
        return false;
    };
    matches!(
        event_at(state, cause_id).map(|row| &row.kind),
        Some(EventKind::ZoneChanged {
            origin: Zone::Hand,
            destination: Zone::Graveyard,
            to: Some(discarded),
            ..
        }) if *discarded == actual.before.object
    )
}

pub fn publish_face_up_exile_with_duration(
    state: &mut State,
    actor: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
    price: PermittedPlayPrice,
    duration: PlayPermissionDuration,
) -> Result<FaceUpExileProof, EventError> {
    if price == PermittedPlayPrice::PrintedAnyColor {
        return Err(EventError::Invalid("attacker-only permission lacks an opponent binding"));
    }
    if price == PermittedPlayPrice::AirbendTwo {
        return Err(EventError::Invalid("airbend permission needs its battlefield departure"));
    }
    publish_exile_for_owner(state, actor, actor, arrivals, cause, price, duration)
}

/// Issue normal play only for a committed own-graveyard exile tied to the
/// actual announced target and original self-entry authority.
pub fn publish_own_graveyard_permanent_play(
    state: &mut State, actor: SeatId, arrival: &ZoneArrival,
) -> Result<FaceUpExileProof, EventError> {
    if !own_graveyard_play_movement(state, actor, arrival.object, arrival.event) {
        return Err(EventError::Invalid("graveyard permission lacks its original arrival and discovery"));
    }
    publish_exile_for_owner(state, actor, actor, std::slice::from_ref(arrival), Some(arrival.event),
        PermittedPlayPrice::Printed, PlayPermissionDuration::WhileExiled)
}

pub fn own_graveyard_play_declaration(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &State, entry: &crate::game::scheduler::StackEntry,
) -> Result<EventId, crate::game::wire::Error> {
    use crate::game::scheduler::SchedulerEvent;
    if let Some(declaration) = entry.trigger_declaration {
        return Ok(declaration);
    }
    host.original_trigger_cause(state, entry)
        .map_err(|err| crate::game::wire::Error::new(crate::game::wire::ErrorCode::InvalidState, err.to_string()))?;
    super::journal(state).iter().rev().find(|row| matches!(row.kind,
        EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { stack, controller, .. })
            if stack == entry.id && controller == entry.object.controller))
        .map(|row| row.id).ok_or_else(|| crate::game::wire::Error::new(
            crate::game::wire::ErrorCode::InvalidState, "graveyard play lost its original copy declaration"))
}

fn own_graveyard_play_movement(state: &State, actor: SeatId, object: ObjectRef, movement: EventId) -> bool {
    use crate::game::scheduler::SchedulerEvent;
    use crate::game::wire::Target;
    let Some(event) = event_at(state, movement) else { return false; };
    let EventKind::ZoneChanged { from: Some(previous), to: Some(arrival), origin: Zone::Graveyard,
        destination: Zone::Exile, .. } = &event.kind else { return false; };
    if *arrival != object { return false; }
    let Some(receipt) = departure(state, *previous) else { return false; };
    if receipt.event != movement || receipt.before.owner != actor || receipt.before.physical.is_none()
        || receipt.arrival != object || receipt.destination != Zone::Exile
    {
        return false;
    }
    let Some(declaration) = event.cause.and_then(|id| event_at(state, id)) else { return false; };
    let (stack, targets) = match &declaration.kind {
        EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, controller, targets, .. }
            | SchedulerEvent::TriggerCopyDeclared { stack, controller, targets, .. }) if *controller == actor =>
            (*stack, targets),
        _ => return false,
    };
    let rows = super::journal(state);
    let final_target = rows.iter().rev().filter(|row| declaration.id < row.id && row.id < movement)
        .find_map(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::StackSingleTargetChanged { stack: changed, replacement, .. })
                if *changed == stack => Some(std::slice::from_ref(replacement)),
            EventKind::Scheduler(SchedulerEvent::StackTargetsChanged { stack: changed, replacements, .. })
                if *changed == stack => Some(replacements.as_slice()),
            _ => None,
        }).unwrap_or(targets);
    if final_target != [Target::Object { object: *previous }] { return false; }
    let mut original = declaration;
    loop {
        match &original.kind {
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { occurrence, .. }) => {
                let Some(discovery) = occurrence.discovery.and_then(|id| event_at(state, id)) else {
                    return false;
                };
                let EventKind::TriggerDiscovered { occurrence: trigger } = &discovery.kind else {
                    return false;
                };
                return discovery.id < original.id
                    && discovery.cause == Some(occurrence.cause)
                    && trigger.id == occurrence.id && trigger.discovery == occurrence.discovery
                    && trigger.cause == occurrence.cause
                    && event_at(state, occurrence.cause).is_some_and(|arrival|
                        matches!(&arrival.kind, EventKind::ZoneChanged { to: Some(source), destination: Zone::Battlefield, .. }
                            if Some(*source) == trigger.source));
            }
            EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { original: parent, .. }) => {
                let Some(placed) = original.cause.and_then(|cause| event_at(state, cause)) else { return false; };
                if placed.id >= original.id || !matches!(placed.kind,
                    EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == *parent)
                {
                    return false;
                }
                let Some(prior) = rows.iter().rev().find(|row| row.id < placed.id && matches!(row.kind,
                    EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, .. }
                        | SchedulerEvent::TriggerCopyDeclared { stack, .. }) if stack == *parent))
                else { return false; };
                original = prior;
            }
            _ => return false,
        }
    }
}

/// Publish the owner-only rule for one actual face-up permanent departure.
pub fn publish_airbend_arrival(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    arrival: &ZoneArrival,
) -> Result<(), EventError> {
    let owner = arrival.departure.owner;
    if arrival.departure.origin != Zone::Battlefield || arrival.destination != Zone::Exile {
        return Err(EventError::Invalid("airbend needs a committed battlefield-to-exile movement"));
    }
    if !state.player(owner).is_ok_and(|player| player.in_game)
        || arrival.departure.physical.is_none()
    {
        return Ok(());
    }
    let proof = publish_exile_for_owner(
        state, owner, owner, std::slice::from_ref(arrival), Some(arrival.event),
        PermittedPlayPrice::AirbendTwo, PlayPermissionDuration::WhileExiled,
    )?;
    host.bank_play_permissions(state, &proof)?;
    Ok(())
}

/// Only the actual face-up arrival from the separately bound opponent's
/// library can grant the ability controller a one-turn, printed-price play.
pub fn publish_opponent_top_for_turn(
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
    if actor == owner || arrivals.len() != 1 || arrivals[0].departure.origin != Zone::Library {
        return Err(EventError::Invalid("opponent top permission requires one foreign library arrival"));
    }
    require_live_seat(state, owner, "opponent library owner departed")?;
    publish_exile_for_owner(
        state, actor, owner, arrivals, cause, PermittedPlayPrice::Printed, PlayPermissionDuration::ThisTurn,
    )
}

pub fn publish_attacking_opponent_top(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
    if cause.and_then(|id| host.attacking_opponent_for_exile(state, actor, id)) != Some(owner)
        || !matches!(arrivals, [a] if a.departure.origin == Zone::Library && a.departure.owner == owner)
    {
        return Err(EventError::Invalid("foreign permission lacks one attacking player's library departure"));
    }
    require_live_seat(state, owner, "attacking player departed")?;
    publish_exile_for_owner(state, actor, owner, arrivals, cause,
        PermittedPlayPrice::PrintedAnyColor, PlayPermissionDuration::WhileExiled)
}

pub fn publish_combat_impulse_exile(
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: EventId,
    mode: crate::game::artifacts::library::CombatImpulse,
) -> Result<FaceUpExileProof, EventError> {
    use crate::game::artifacts::library::CombatImpulse;
    use crate::game::events::DamageTarget;
    let Some(EventKind::Damage {
        source, target: DamageTarget::Player(recipient), combat: true, dealt, ..
    }) = event_at(state, cause).map(|row| &row.kind) else {
        return Err(EventError::Invalid("combat impulse requires a committed player hit"));
    };
    let (expected_owner, cap, price) = match mode {
        CombatImpulse::CastHitPlayerTop { count } =>
            (*recipient, u32::from(count), PermittedPlayPrice::PrintedSpellOnly),
        CombatImpulse::PlayHitPlayerTopWithoutBaseManaCost { count } =>
            (*recipient, u32::from(count), PermittedPlayPrice::WithoutBaseManaCostOrLand),
        CombatImpulse::CastOwnTopPerDamage => (actor, *dealt, PermittedPlayPrice::PrintedSpellOnly),
    };
    if source.controller != actor || source.object.is_none() || *dealt == 0
        || owner != expected_owner || u32::try_from(arrivals.len()).ok().is_none_or(|amount| amount > cap)
        || arrivals.iter().any(|arrival| arrival.departure.origin != Zone::Library)
    {
        return Err(EventError::Invalid("combat impulse differs from its library and occurrence"));
    }
    publish_exile_for_owner(state, actor, owner, arrivals, Some(cause), price,
        PlayPermissionDuration::ThisTurn)
}

pub fn is_controller_end_step(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &State,
    controller: SeatId,
    occurrence: EventId,
) -> bool {
    host.is_step_begin(
        state, occurrence, controller, crate::game::scheduler::Step::End,
    )
}

fn end_step_opponent_library_departure(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &State, actor: SeatId, object: ObjectRef, end_step: EventId,
) -> Option<(SeatId, EventId)> {
    if !is_controller_end_step(host, state, actor, end_step) {
        return None;
    }
    let prior = ObjectRef { incarnation: object.incarnation.checked_sub(1)?, ..object };
    let receipt = departure(state, prior)?;
    let owner = receipt.before.owner;
    let movement = event_at(state, receipt.event)?;
    (owner != actor && receipt.before.origin == Zone::Library
        && receipt.arrival == object && receipt.destination == Zone::Exile
        && end_step < receipt.event && movement.cause == Some(end_step))
        .then_some((owner, receipt.event))
}

pub fn publish_end_step_opponent_top(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrival: &ZoneArrival,
    end_step: EventId,
) -> Result<FaceUpExileProof, EventError> {
    if end_step_opponent_library_departure(host, state, actor, arrival.object, end_step)
        != Some((owner, arrival.event))
    {
        return Err(EventError::Invalid("foreign exile permission lacks its controller end step and library departure"));
    }
    require_live_seat(state, owner, "opponent library owner departed")?;
    publish_exile_for_owner(state, actor, owner, std::slice::from_ref(arrival), Some(end_step),
        PermittedPlayPrice::PrintedAnyColor, PlayPermissionDuration::WhileExiled)
}

pub fn publish_opponent_top_prefix_until_next_own_turn(
    state: &mut State, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
    if actor == owner || !(1..=3).contains(&arrivals.len())
        || arrivals.iter().any(|arrival| arrival.departure.origin != Zone::Library
            || arrival.departure.owner != owner)
    {
        return Err(EventError::Invalid("foreign prefix permission requires exact opponent library arrivals"));
    }
    require_live_seat(state, owner, "opponent library owner departed")?;
    publish_exile_for_owner(state, actor, owner, arrivals, cause,
        PermittedPlayPrice::PrintedAnyType, PlayPermissionDuration::ThroughNextOwnTurn)
}

fn publish_exile_for_owner(
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
    price: PermittedPlayPrice,
    duration: PlayPermissionDuration,
) -> Result<FaceUpExileProof, EventError> {
    let issued_turn = if duration.is_default() {
        None
    } else {
        if !super::has_event_time(state) || state.turn_sequence() == 0 {
            return Err(EventError::Unsupported("scoped exile duration requires its current V6 turn"));
        }
        Some(state.turn_sequence())
    };
    require_live_seat(
        state,
        actor,
        "face-up exile lacks its authorized actor or cause",
    )?;
    require_optional_cause(
        state,
        cause,
        "face-up exile lacks its authorized actor or cause",
    )?;
    let mut contents = Vec::new();
    let mut seen = BTreeSet::new();
    for arrival in arrivals {
        let actual = departure(state, arrival.previous).ok_or(EventError::Invalid(
            "face-up exile lacks an ordinary retained departure",
        ))?;
        let discarded_graveyard_exile = matches!(
            duration,
            PlayPermissionDuration::ThisTurn | PlayPermissionDuration::ThroughEndOfNextTurn
        ) && is_discarded_graveyard_exile_arrival(state, actual, cause);
        let origin_allowed = match duration {
            PlayPermissionDuration::ReboundNextUpkeep => actual.before.origin == Zone::Stack,
            PlayPermissionDuration::WhileExiled if price == PermittedPlayPrice::AirbendTwo => {
                actual.before.origin == Zone::Battlefield && actual.destination == Zone::Exile
                    && actual.before.owner == actor && cause == Some(arrival.event)
            }
            PlayPermissionDuration::WhileExiled => {
                actual.before.origin == Zone::Library
                    || (actual.before.origin == Zone::Hand && actual.before.owner == actor)
                    || (price == PermittedPlayPrice::Printed && actual.before.origin == Zone::Graveyard
                        && cause == Some(arrival.event)
                        && own_graveyard_play_movement(state, actor, arrival.object, arrival.event))
            }
            PlayPermissionDuration::ThisTurn | PlayPermissionDuration::ThroughEndOfNextTurn => {
                actual.before.origin == Zone::Library || discarded_graveyard_exile
            }
            _ => actual.before.origin == Zone::Library,
        };
        if !origin_allowed {
            return Err(EventError::Invalid(
                "face-up exile differs from the authorized exact arrival",
            ));
        }
        let expected_owner = if discarded_graveyard_exile && owner == actor {
            actual.before.owner
        } else {
            owner
        };
        let actual = validate_retained_arrival(
            state,
            arrival,
            expected_owner,
            actual.before.origin,
            "face-up exile lacks an ordinary retained departure",
            "face-up exile differs from the authorized exact arrival",
        )?;
        if !seen.insert(arrival.object) {
            return Err(EventError::Invalid(
                "face-up exile differs from the authorized exact arrival",
            ));
        }
        if actual.destination == Zone::Exile {
            let card = state.object(actual.arrival)?;
            if card.zone != Zone::Exile || card.face_down {
                return Err(EventError::Invalid(
                    "a face-up exile result changed before publication",
                ));
            }
            contents.push(ExileFace {
                object: card.reference(),
                definition: card.definition.clone(),
            });
        }
    }
    let refs = contents.iter().map(|face| face.object).collect();
    let issued_own_turn = state.player(actor)?.turns_begun;
    let kind = EventKind::FaceUpExiled {
        actor,
        price,
        issued_own_turn,
        duration,
        issued_turn,
        contents,
    };
    let event = emit_optional_cause(state, cause, kind)?;
    Ok(FaceUpExileProof {
        event,
        actor,
        price,
        issued_own_turn,
        duration,
        issued_turn,
        arrivals: refs,
    })
}

pub fn face_up_exile_proof_matches(
    host: &dyn crate::host::EventsDeparturesHost,
    state: &State,
    event: EventId,
    actor: SeatId,
    object: ObjectRef,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
) -> bool {
    face_up_exile_proof_matches_timing(host,state,event,actor,object,price,issued_own_turn,PlayPermissionDuration::ThroughNextOwnTurn,None)
}

pub fn face_up_exile_proof_matches_timing(
    host:&dyn crate::host::EventsDeparturesHost,
    state:&State,event:EventId,actor:SeatId,object:ObjectRef,price:PermittedPlayPrice,
    issued_own_turn:u64,duration:PlayPermissionDuration,issued_turn:Option<u64>,
) -> bool {
    if price == PermittedPlayPrice::Printed && duration == PlayPermissionDuration::WhileExiled
        && let Some(prior) = object.incarnation.checked_sub(1).and_then(|incarnation|
            departure(state, ObjectRef { incarnation, ..object }))
        && prior.before.origin == Zone::Graveyard && prior.destination == Zone::Exile
        && (!event_at(state, event).is_some_and(|grant| grant.cause == Some(prior.event))
            || !own_graveyard_play_movement(state, actor, object, prior.event))
    {
        return false;
    }
    if price == PermittedPlayPrice::AirbendTwo {
        let Some(grant) = event_at(state, event) else { return false; };
        let Some(movement) = grant.cause.and_then(|id| event_at(state, id)) else { return false; };
        let EventKind::ZoneChanged { origin: Zone::Battlefield, destination: Zone::Exile,
            from: Some(previous), to: Some(arrival), .. } = &movement.kind
        else { return false; };
        let Some(receipt) = departure(state, *previous) else { return false; };
        if duration != PlayPermissionDuration::WhileExiled
            || state.retained_object_owner(object.id) != Some(actor)
            || *arrival != object || receipt.before.physical.is_none()
            || receipt.before.owner != actor || receipt.event != movement.id
            || receipt.arrival != object || receipt.destination != Zone::Exile
            || !matches!(&grant.kind, EventKind::FaceUpExiled { contents, .. }
                if matches!(contents.as_slice(), [face] if face.object == object
                    && face.definition == receipt.before.definition))
        {
            return false;
        }
    }
    if matches!(price, PermittedPlayPrice::PrintedSpellOnly | PermittedPlayPrice::WithoutBaseManaCostOrLand) {
        let Some(owner) = state.card(object.id).map(|card| card.owner) else { return false; };
        if duration != PlayPermissionDuration::ThisTurn {
            return false;
        }
        if owner != actor || price == PermittedPlayPrice::PrintedSpellOnly {
            let damage = event_at(state, event).and_then(|row| row.cause)
                .and_then(|cause| event_at(state, cause));
            if !matches!(damage.map(|row| &row.kind),
                Some(EventKind::Damage { source, target: super::DamageTarget::Player(recipient),
                    combat: true, dealt: 1.., .. })
                if source.controller == actor && source.object.is_some()
                    && (owner == *recipient || (owner == actor && price == PermittedPlayPrice::PrintedSpellOnly)))
            {
                return false;
            }
        }
    }
    if price == PermittedPlayPrice::PrintedAnyColor {
        let Some(cause) = event_at(state, event).and_then(|row| row.cause) else { return false; };
        let owner = state.retained_object_owner(object.id);
        let attack = host.attacking_opponent_for_exile(state, actor, cause)
            .is_some_and(|attacker| owner == Some(attacker));
        let end_step = end_step_opponent_library_departure(host, state, actor, object, cause)
            .is_some_and(|(supplier, movement)| owner == Some(supplier) && movement < event);
        if duration != PlayPermissionDuration::WhileExiled || !(attack || end_step) {
            return false;
        }
    }
    matches!(event_at(state, event).map(|row| &row.kind),
        Some(EventKind::FaceUpExiled { actor: actual, price: actual_price, issued_own_turn: actual_turn, duration: actual_duration, issued_turn: global_turn, contents }) if *actual == actor
            && *actual_price == price && *actual_turn == issued_own_turn
            && *actual_duration == duration && *global_turn == issued_turn
            && contents.iter().any(|face| face.object == object))
}
