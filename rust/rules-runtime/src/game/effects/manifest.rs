//! Manifest & Manifest Dread runtime helpers (CR 701.34 / CR 701.58).
//!
//! Reuses `events::prepare_zone_with_options` / `events::commit_zone_change`,
//! `state::State::install_face_down_manifest`, `events::emit_caused` with
//! `EventKind::ObjectManifested`, `state::State::bind_manifest_receipt`, and
//! `state::State::turn_face_down_face_up`.

#![allow(dead_code)]

use super::invalid_state;
use crate::game::{
    artifacts::Catalog,
    events::{self, EventId, EventKind, ZoneOptions, ZoneProgress, ZoneProposal},
    state::{ObjectRef, SeatId, State, StateError, Zone},
    wire::Error,
};

/// Result of manifesting a single library card onto the battlefield face down.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ManifestResult {
    /// New battlefield incarnation (face down as a 2/2 colorless nameless creature).
    pub(crate) arrival: ObjectRef,
    /// The underlying `ZoneChanged` event (Library -> Battlefield).
    pub(crate) zone_event: EventId,
    /// The receipt-bound `EventKind::ObjectManifested` event.
    pub(crate) manifest_event: EventId,
}

/// Result of resolving Manifest Dread (look at top 2, manifest 1, mill the other).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ManifestDreadResult {
    pub(crate) manifested: Option<ManifestResult>,
    pub(crate) graveyarded: Vec<ObjectRef>,
}

/// Move a specific library card onto the battlefield face down as a manifested
/// 2/2 creature and bind its private-safe `ObjectManifested` receipt chain:
/// `ZoneChanged(Library -> Battlefield)` -> `ObjectManifested`.
pub(crate) fn manifest_library_card(
    state: &mut State,
    catalog: &Catalog,
    card: ObjectRef,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<ManifestResult, Error> {
    let proposal = ZoneProposal::for_object(state, card, Zone::Battlefield, Some(controller))
        .map_err(|error| invalid_state(error))?;
    if proposal.origin != Zone::Library {
        return Err(invalid_state("manifest requires a card in a library"));
    }
    let draft = match events::prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| invalid_state(error))?
    {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(_) => {
            return Err(invalid_state(
                "manifest requires a pending replacement choice",
            ));
        }
    };
    let arrivals =
        events::commit_zone_change(state, catalog, draft).map_err(|error| invalid_state(error))?;
    let [arrival] = arrivals.as_slice() else {
        return Err(invalid_state(
            "manifest did not produce exactly one battlefield arrival",
        ));
    };
    state
        .install_face_down_manifest(arrival.object)
        .map_err(|error| invalid_state(error))?;
    let manifest_event = events::emit_caused(
        state,
        arrival.event,
        EventKind::ObjectManifested {
            object: arrival.object,
            controller,
        },
    )
    .map_err(|error| invalid_state(error))?;
    state
        .bind_manifest_receipt(arrival.object, manifest_event)
        .map_err(|error| invalid_state(error))?;
    Ok(ManifestResult {
        arrival: arrival.object,
        zone_event: arrival.event,
        manifest_event,
    })
}

/// CR 701.34a: Manifest the top card of `owner`'s library under `controller`'s
/// control. Returns `Ok(None)` if `owner`'s library is empty.
pub(crate) fn execute_manifest_top(
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    controller: SeatId,
    cause: Option<EventId>,
) -> Result<Option<ManifestResult>, Error> {
    let Some(top) = state.top_of_library(owner) else {
        return Ok(None);
    };
    manifest_library_card(state, catalog, top, controller, cause).map(Some)
}

/// CR 701.58 (Manifest Dread): Look at the top two cards of `owner`'s library.
/// Manifest the card selected by `choose_index` (`0` = top card, `1` = second
/// card from top, clamped to available cards) under `controller`'s control, then
/// put any remaining looked-at card into `owner`'s graveyard.
pub(crate) fn execute_manifest_dread(
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    controller: SeatId,
    choose_index: usize,
    cause: Option<EventId>,
) -> Result<ManifestDreadResult, Error> {
    let lib = state.objects_in(owner, Zone::Library);
    let mut top_cards = Vec::with_capacity(2);
    for id in lib.iter().rev().take(2) {
        if let Some(card) = state.card(*id) {
            top_cards.push(card.reference());
        }
    }
    if top_cards.is_empty() {
        return Ok(ManifestDreadResult::default());
    }
    let chosen_idx = choose_index.min(top_cards.len() - 1);
    let chosen = top_cards.remove(chosen_idx);
    let manifested = Some(manifest_library_card(
        state, catalog, chosen, controller, cause,
    )?);
    let mut graveyarded = Vec::new();
    for rest in top_cards {
        let proposal = ZoneProposal::for_object(state, rest, Zone::Graveyard, None)
            .map_err(|error| invalid_state(error))?;
        let draft = match events::prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            ZoneOptions {
                cause,
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| invalid_state(error))?
        {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(_) => {
                return Err(invalid_state(
                    "manifest dread graveyard move requires a pending replacement choice",
                ));
            }
        };
        let arrivals = events::commit_zone_change(state, catalog, draft)
            .map_err(|error| invalid_state(error))?;
        graveyarded.extend(arrivals.into_iter().map(|arrival| arrival.object));
    }
    Ok(ManifestDreadResult {
        manifested,
        graveyarded,
    })
}

/// CR 701.34b: Turn a manifested creature permanent face up after its printed
/// mana cost has been paid. Reuses `State::turn_face_down_face_up`.
pub(crate) fn turn_manifested_face_up(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    occurrence: ObjectRef,
) -> Result<(), StateError> {
    state
        .turn_face_down_face_up(catalog, actor, occurrence, None)
        .map(|_| ())
}
