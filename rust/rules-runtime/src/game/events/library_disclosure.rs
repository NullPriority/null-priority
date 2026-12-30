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

pub fn shuffle_library_for_effect(
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    if cause.is_some_and(|event| event_at(state, event).is_none()) {
        return Err(EventError::Invalid(
            "shuffle lacks its actual preceding occurrence",
        ));
    }
    state.shuffle_library(owner)?;
    let kind = EventKind::LibraryShuffled { owner };
    if let Some(cause) = cause {
        emit_caused(state, cause, kind)
    } else {
        emit(state, kind)
    }
}

/// The calling instruction binds the same ordered root and consumes the
/// shuffle receipt once. A held entry resumes from the returned reveal.
pub fn reveal_public_library_top(
    state: &mut State,
    owner: SeatId,
    shuffle: EventId,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
    if !matches!(event_at(state, shuffle).map(|row| &row.kind),
        Some(EventKind::LibraryShuffled { owner: actual }) if *actual == owner)
    {
        return Err(EventError::Invalid(
            "public reveal does not match its authorized shuffle",
        ));
    }
    let Some(object) = state.top_of_library(owner) else {
        return Ok(None);
    };
    let card = state.object(object)?.definition.clone();
    let event = emit_caused(
        state,
        shuffle,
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

pub fn validate_held_public_library_reveal(
    state: &State,
    receipt: &LibraryRevealReceipt,
) -> Result<(), EventError> {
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
        || !matches!(row.cause.and_then(|cause| event_at(state, cause)).map(|cause| &cause.kind),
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

pub fn publish_effect_discard(
    state: &mut State,
    _catalog: &crate::game::artifacts::Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    if arrivals.is_empty() {
        return Ok(None);
    }
    if !state.player(actor)?.in_game || !state.player(owner)?.in_game {
        return Err(EventError::Invalid(
            "effect discard lacks its authorized participants",
        ));
    }
    let mut members = BTreeSet::new();
    for arrival in arrivals {
        let actual = departure(state, arrival.previous).ok_or(EventError::Invalid(
            "discard lacks its actual retained departure",
        ))?;
        if actual.event != arrival.event
            || actual.destination != arrival.destination
            || actual.arrival != arrival.object
            || actual.before.owner != owner
            || actual.before.origin != Zone::Hand
            || !members.insert(arrival.event)
        {
            return Err(EventError::Invalid(
                "effect discard differs from its exact committed hand departures",
            ));
        }
    }
    let members = arrivals.iter().map(|row| row.event).collect();
    disclose(
        state,
        cause,
        EventKind::EffectDiscarded {
            actor,
            owner,
            members,
        },
    )
    .map(Some)
}

fn disclose(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    match cause {
        Some(cause) if event_at(state, cause).is_some() => emit_caused(state, cause, kind),
        Some(_) => Err(EventError::Invalid(
            "public occurrence has no exact known cause",
        )),
        None => emit(state, kind),
    }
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

pub fn publish_face_up_exile_with_duration(
    state: &mut State,
    actor: SeatId,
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
    if !state.player(actor)?.in_game || cause.is_some_and(|event| event_at(state, event).is_none())
    {
        return Err(EventError::Invalid(
            "face-up exile lacks its authorized actor or cause",
        ));
    }
    let mut contents = Vec::new();
    let mut seen = BTreeSet::new();
    for arrival in arrivals {
        let actual = departure(state, arrival.previous).ok_or(EventError::Invalid(
            "face-up exile lacks an ordinary retained departure",
        ))?;
        if actual.event != arrival.event
            || actual.arrival != arrival.object
            || actual.destination != arrival.destination
            || actual.before.origin != Zone::Library
            || actual.before.owner != actor
            || !seen.insert(arrival.object)
        {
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
    let event = if let Some(cause) = cause {
        emit_caused(state, cause, kind)?
    } else {
        emit(state, kind)?
    };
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
    matches!(event_at(state, event).map(|row| &row.kind),
        Some(EventKind::FaceUpExiled { actor: actual, price: actual_price, issued_own_turn: actual_turn, duration: actual_duration, issued_turn: global_turn, contents }) if *actual == actor
            && *actual_price == price && *actual_turn == issued_own_turn
            && *actual_duration == duration && *global_turn == issued_turn
            && contents.iter().any(|face| face.object == object))
}
