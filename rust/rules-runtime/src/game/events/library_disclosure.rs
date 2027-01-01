//! Occurrence receipts for actual authorized public library and exile disclosure.

use super::{EventError, EventId, EventKind, ZoneArrival, departure, emit, emit_caused, event_at};
use crate::game::artifacts::CardId;
use crate::game::state::{ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryRevealReceipt {
    event: EventId,
    owner: SeatId,
    object: ObjectRef,
    card: CardId,
}

impl LibraryRevealReceipt {
    pub fn event(&self) -> EventId {
        self.event
    }
    pub fn owner(&self) -> SeatId {
        self.owner
    }
    pub fn object(&self) -> ObjectRef {
        self.object
    }
    pub fn card(&self) -> &str {
        &self.card
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFace {
    pub object: ObjectRef,
    pub definition: CardId,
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

pub(super) fn require_live_seat(
    state: &State,
    seat: SeatId,
    message: &'static str,
) -> Result<(), EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

pub(super) fn require_optional_cause(
    state: &State,
    cause: Option<EventId>,
    message: &'static str,
) -> Result<(), EventError> {
    if cause.is_some_and(|event| event_at(state, event).is_none()) {
        return Err(EventError::Invalid(message));
    }
    Ok(())
}

pub(super) fn emit_optional_cause(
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
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    shuffle_library_below_selection(state, owner, cause, &[])
}

pub(crate) fn shuffle_library_below_selection(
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
    state.shuffle_library_under_top(owner, top)?;
    emit_optional_cause(state, cause, EventKind::LibraryShuffled { owner })
}

pub(crate) fn reveal_public_library_top_caused(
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
    state.reveal_exact_library_top(owner, object, event)?;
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
    reveal_public_library_top_caused(state, owner, Some(shuffle))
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

pub(crate) fn validate_held_public_library_reveal_caused(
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

pub(crate) fn publish_hand_disclosure(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    disclose(state, cause, kind)
}

pub fn publish_effect_discard(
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
        super::occurrences::publish_discard_subscribers(state, catalog, event)?;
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
pub(super) fn discard_receipt(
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
    publish_exile_for_owner(state, actor, actor, arrivals, cause, price, duration)
}

/// Only the actual face-up arrival from the separately bound opponent's
/// library can grant the ability controller a one-turn, printed-price play.
pub(crate) fn publish_opponent_top_for_turn(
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

pub(crate) fn publish_attacking_opponent_top(
    state: &mut State, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
    if cause.and_then(|id| super::occurrences::attacking_opponent_for_exile(state, actor, id)) != Some(owner)
        || !matches!(arrivals, [a] if a.departure.origin == Zone::Library && a.departure.owner == owner)
    {
        return Err(EventError::Invalid("foreign permission lacks one attacking player's library departure"));
    }
    require_live_seat(state, owner, "attacking player departed")?;
    publish_exile_for_owner(state, actor, owner, arrivals, cause,
        PermittedPlayPrice::PrintedAnyColor, PlayPermissionDuration::WhileExiled)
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
            PlayPermissionDuration::WhileExiled => {
                actual.before.origin == Zone::Library
                    || (actual.before.origin == Zone::Hand && actual.before.owner == actor)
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
    state: &State,
    event: EventId,
    actor: SeatId,
    object: ObjectRef,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
) -> bool {
    face_up_exile_proof_matches_timing(state,event,actor,object,price,issued_own_turn,PlayPermissionDuration::ThroughNextOwnTurn,None)
}

pub fn face_up_exile_proof_matches_timing(
    state:&State,event:EventId,actor:SeatId,object:ObjectRef,price:PermittedPlayPrice,
    issued_own_turn:u64,duration:PlayPermissionDuration,issued_turn:Option<u64>,
) -> bool {
    if price == PermittedPlayPrice::PrintedAnyColor {
        let owner = event_at(state, event).and_then(|row| row.cause)
            .and_then(|cause| super::occurrences::attacking_opponent_for_exile(state, actor, cause));
        if duration != PlayPermissionDuration::WhileExiled || owner.is_none()
            || state.card(object.id).map(|card| card.owner) != owner
        {
            return false;
        }
    }
    matches!(event_at(state, event).map(|row| &row.kind),
        Some(EventKind::FaceUpExiled { actor: actual, price: actual_price, issued_own_turn: actual_turn, duration: actual_duration, issued_turn: global_turn, contents }) if *actual == actor
            && *actual_price == price && *actual_turn == issued_own_turn
            && *actual_duration == duration && *global_turn == issued_turn
            && contents.iter().any(|face| face.object == object))
}
