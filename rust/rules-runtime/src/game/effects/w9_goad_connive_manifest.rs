//! Standalone V6 runtime helpers for:
//! 1. **Goad** (CR 701.38) — reuses `events::commit_goad` and `state::goad`.
//! 2. **Connive** (CR 701.47) — reuses `events::prepare_draw_one` /
//!    `events::commit_draw_one`, `events::prepare_zone_with_options` /
//!    `events::commit_zone_change`, and `events::prepare_resolved_counters` /
//!    `events::commit_counters_with_catalog`.
//! 3. **Manifest & Manifest Dread** (CR 701.34 / CR 701.58) — reuses
//!    `events::prepare_zone_with_options` / `events::commit_zone_change`,
//!    `state::State::install_face_down_manifest`, `events::emit_caused` with
//!    `EventKind::ObjectManifested`, `state::State::bind_manifest_receipt`, and
//!    `state::State::turn_face_down_face_up`.
//! 4. **Detain** (CR 701.29 / CR 701.35) — self-contained designation tracker
//!    using the same `turns_begun + 1` expiry model as `state::goad::GoadExpiry`.
//! 5. **Suspect** (CR 701.60) — self-contained designation tracker granting
//!    menace and can't-block until cleared or the permanent leaves the battlefield.
//!
//! # Wiring notes (status against `state.rs` / `effects.rs`)
//!
//! - Module is already registered in `src/game/effects.rs`:
//!   `pub mod w9_goad_connive_manifest;`
//! - `State::detain_designations: Vec<DetainDesignation>` and
//!   `Card::suspected: bool` (cleared on zone change in `state/objects.rs`)
//!   are already live and serde round-trip tested.
//! - **Goad**: `events::commit_goad` is already live; wire `Operation::Goad`
//!   dispatch to `execute_goad` / `execute_goad_many`.
//! - **Connive**: add `Operation::Connive` (plus a persisted continuation
//!   variant holding the chosen discard card(s) for hidden-information hand
//!   selection) and dispatch to `execute_connive`.
//! - **Manifest / Manifest Dread**: add `Operation::Manifest` /
//!   `Operation::ManifestDread` and dispatch to `execute_manifest_top` /
//!   `execute_manifest_dread`. Face-up special action reuses
//!   `turn_manifested_face_up`.
//! - **Detain**: `State::detain_designations` is already present; add a
//!   `State`-level mutator/expiry hook at the player's next-turn untap
//!   boundary alongside `state::goad`, and consult `prevents_attack`,
//!   `prevents_block`, and `prevents_activation` in combat/activation checks.
//! - **Suspect**: `Card::suspected` (`is_suspected` / `set_suspected`) is
//!   already live on `Card`; wire `Operation::Suspect` / `Operation::ClearSuspect`,
//!   hook menace into layer characteristic calculation, and block prevention
//!   into combat blocking legality.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, cause, completed, effect_error, invalid_state};
use crate::game::{
    artifacts::{CardType, Catalog, CounterKind},
    events::{
        self, CounterDirection, DrawMode, DrawProgress, DrawResult, EventId, EventKind,
        ResolvedCounterLeg, ZoneOptions, ZoneProgress, ZoneProposal,
    },
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, StateError, Zone},
    wire::Error,
};

// ---------------------------------------------------------------------------
// 1. Goad (CR 701.38)
// ---------------------------------------------------------------------------

/// Summary of goading one or more permanents during a single effect resolution.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct GoadBatchResult {
    /// Permanents that received a new or extended goad designation and its event.
    pub goaded: Vec<(ObjectRef, EventId)>,
    /// Permanents skipped because the same goader already supplied this duration.
    pub skipped: Vec<ObjectRef>,
}

/// Goad a single creature permanent (CR 701.38a) using the canonical
/// `events::commit_goad` helper (which delegates to
/// `State::prepare_goad_designation`, emits `EventKind::PermanentGoaded`, and
/// calls `State::commit_goad_designation`).
pub fn execute_goad(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<EffectProgress, Error> {
    let created = events::commit_goad(state, catalog, entry, permanent, rest_of_game)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(created.is_some()))
}

/// Goad a batch of creature permanents in order, deduplicating repeated refs.
pub fn execute_goad_many(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanents: &[ObjectRef],
    rest_of_game: bool,
) -> Result<GoadBatchResult, Error> {
    let mut seen = BTreeSet::new();
    let mut result = GoadBatchResult::default();
    for &permanent in permanents {
        if !seen.insert(permanent) {
            continue;
        }
        match events::commit_goad(state, catalog, entry, permanent, rest_of_game)
            .map_err(|error| effect_error(entry, error))?
        {
            Some(event) => result.goaded.push((permanent, event)),
            None => result.skipped.push(permanent),
        }
    }
    Ok(result)
}

/// CR 701.38b: Return the live non-goader seats that a goaded creature must
/// prefer to attack if able. Returns an empty `Vec` if the permanent is not
/// goaded or if every live defender is one of its goaders (in which case the
/// creature still must attack *some* player/planeswalker/battle if able).
pub fn preferred_goad_defenders(
    state: &State,
    permanent: ObjectRef,
    legal_defenders: &[SeatId],
) -> Vec<SeatId> {
    if !state.is_goaded(permanent) {
        return Vec::new();
    }
    let goaders: BTreeSet<SeatId> = state.active_goaders(permanent).collect();
    legal_defenders
        .iter()
        .copied()
        .filter(|seat| !goaders.contains(seat))
        .collect()
}

// ---------------------------------------------------------------------------
// 2. Connive (CR 701.47)
// ---------------------------------------------------------------------------

/// Result of resolving one connive N instruction (CR 701.47a–b).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ConniveResult {
    /// Cards actually drawn (may be fewer than `N` if library emptied or draw was replaced).
    pub drawn: Vec<ObjectRef>,
    /// Cards actually discarded to the graveyard.
    pub discarded: Vec<ObjectRef>,
    /// Number of discarded cards that were nonland cards.
    pub nonland_discarded: u32,
    /// Number of `+1/+1` counters placed on the conniving permanent.
    pub counters_placed: u32,
}

fn is_land_card(state: &State, catalog: &Catalog, object: ObjectRef) -> bool {
    state
        .object(object)
        .ok()
        .and_then(|card| catalog.card(&card.definition))
        .is_some_and(|def| def.has_type(CardType::Land))
}

fn draw_one_card(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
) -> Result<Option<ObjectRef>, Error> {
    let op_cause = cause(entry);
    let draft = match events::prepare_draw_one(state, catalog, controller, op_cause)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawProgress::Empty => None,
        DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
        DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
            return Err(invalid_state(
                "connive draw requires a pending replacement choice",
            ));
        }
    };
    match events::commit_draw_one(state, catalog, controller, DrawMode::DuringPlay, draft)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawResult::Drawn { card, .. } => Ok(Some(card)),
        DrawResult::Empty | DrawResult::Replaced { .. } => Ok(None),
    }
}

fn discard_one_card(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    card: ObjectRef,
) -> Result<bool, Error> {
    let proposal = ZoneProposal::for_object(state, card, Zone::Graveyard, None)
        .map_err(|error| effect_error(entry, error))?;
    if proposal.origin != Zone::Hand || proposal.owner != controller {
        return Err(invalid_state(
            "connive discard must originate in the conniving controller's hand",
        ));
    }
    let proposal = proposal
        .with_discard_actor(controller)
        .map_err(|error| effect_error(entry, error))?;
    let op_cause = cause(entry);
    let draft = match events::prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause: op_cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(_) => {
            return Err(invalid_state(
                "connive discard requires a pending replacement choice",
            ));
        }
    };
    let arrivals = events::commit_zone_change(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    if !arrivals.is_empty() {
        events::publish_effect_discard(
            state,
            catalog,
            controller,
            controller,
            &arrivals,
            cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(!arrivals.is_empty())
}

fn place_connive_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    amount: u32,
) -> Result<u32, Error> {
    if amount == 0 {
        return Ok(0);
    }
    // CR 701.47a: If the conniving permanent has left the battlefield before
    // counter placement, the draw and discard still occurred, and no counters
    // are placed.
    let still_live = state
        .object(permanent)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
    if !still_live {
        return Ok(0);
    }
    let prepared = events::prepare_resolved_counters(
        state,
        vec![ResolvedCounterLeg {
            object: permanent,
            counter: CounterKind::PlusOnePlusOne,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        }],
    )
    .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(receipts
        .iter()
        .map(|receipt| receipt.update.after.saturating_sub(receipt.update.before))
        .sum())
}

/// Execute connive `count` (CR 701.47a–b):
/// 1. `controller` draws `count` cards via `events::prepare_draw_one` /
///    `events::commit_draw_one`.
/// 2. `choose_discard` picks one card from `controller`'s hand per discard leg
///    (up to `count` cards, stopping early if the hand is empty).
/// 3. For each nonland card discarded, place a `+1/+1` counter on `permanent`
///    via `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`.
pub fn execute_connive<F>(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    count: u32,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId, usize) -> Option<ObjectRef>,
{
    let mut result = ConniveResult::default();
    if count == 0 {
        return Ok(result);
    }
    for _ in 0..count {
        if let Some(drawn) = draw_one_card(state, catalog, entry, controller)? {
            result.drawn.push(drawn);
        }
    }
    for discard_index in 0..(count as usize) {
        let Some(chosen) = choose_discard(state, controller, discard_index) else {
            break;
        };
        let was_nonland = !is_land_card(state, catalog, chosen);
        if discard_one_card(state, catalog, entry, controller, chosen)? {
            result.discarded.push(chosen);
            if was_nonland {
                result.nonland_discarded = result.nonland_discarded.saturating_add(1);
            }
        }
    }
    result.counters_placed =
        place_connive_counters(state, catalog, entry, permanent, result.nonland_discarded)?;
    Ok(result)
}

/// Convenience wrapper for single connive (CR 701.47a).
pub fn execute_connive_one<F>(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    controller: SeatId,
    mut choose_discard: F,
) -> Result<ConniveResult, Error>
where
    F: FnMut(&State, SeatId) -> Option<ObjectRef>,
{
    execute_connive(state, catalog, entry, permanent, controller, 1, |s, c, _| {
        choose_discard(s, c)
    })
}

// ---------------------------------------------------------------------------
// 3. Manifest & Manifest Dread (CR 701.34 / CR 701.58)
// ---------------------------------------------------------------------------

/// Result of manifesting a single library card onto the battlefield face down.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ManifestResult {
    /// New battlefield incarnation (face down as a 2/2 colorless nameless creature).
    pub arrival: ObjectRef,
    /// The underlying `ZoneChanged` event (Library -> Battlefield).
    pub zone_event: EventId,
    /// The receipt-bound `EventKind::ObjectManifested` event.
    pub manifest_event: EventId,
}

/// Result of resolving Manifest Dread (look at top 2, manifest 1, mill the other).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ManifestDreadResult {
    pub manifested: Option<ManifestResult>,
    pub graveyarded: Vec<ObjectRef>,
}

/// Move a specific library card onto the battlefield face down as a manifested
/// 2/2 creature and bind its private-safe `ObjectManifested` receipt chain:
/// `ZoneChanged(Library -> Battlefield)` -> `ObjectManifested`.
pub fn manifest_library_card(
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
pub fn execute_manifest_top(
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
pub fn execute_manifest_dread(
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
pub fn turn_manifested_face_up(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    occurrence: ObjectRef,
) -> Result<(), StateError> {
    state
        .turn_face_down_face_up(catalog, actor, occurrence, None)
        .map(|_| ())
}

// ---------------------------------------------------------------------------
// 4. Detain (CR 701.29 / CR 701.35)
// ---------------------------------------------------------------------------

/// One active detain designation on a permanent incarnation.
/// Until `detainer`'s next turn (`turns_begun >= expires_at_turn`), the
/// permanent can't attack, can't block, and its activated abilities can't be
/// activated.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DetainDesignation {
    pub permanent: ObjectRef,
    pub detainer: SeatId,
    pub expires_at_turn: u64,
    pub created: Option<EventId>,
}

/// Standalone tracker for detain designations (ready to be embedded on `State`).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DetainTracker {
    entries: Vec<DetainDesignation>,
}

impl DetainTracker {
    pub fn new() -> Self {
        Self::default()
    }

    /// Detain a live battlefield permanent until `detainer`'s next turn.
    pub fn detain(
        &mut self,
        state: &State,
        permanent: ObjectRef,
        detainer: SeatId,
        created: Option<EventId>,
    ) -> Result<DetainDesignation, StateError> {
        let card = state.object(permanent)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "detain requires a live battlefield permanent",
            ));
        }
        let player = state.player(detainer)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "detain requires an active detaining player",
            ));
        }
        let expires_at_turn = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("detain expiration turn"))?;
        let designation = DetainDesignation {
            permanent,
            detainer,
            expires_at_turn,
            created,
        };
        if let Some(existing) = self
            .entries
            .iter_mut()
            .find(|entry| entry.permanent == permanent && entry.detainer == detainer)
        {
            *existing = designation;
        } else {
            self.entries.push(designation);
        }
        Ok(designation)
    }

    /// Expire all detain designations owned by `detainer` whose next turn has begun.
    pub fn expire_for_turn(&mut self, detainer: SeatId, current_turns_begun: u64) -> usize {
        let before = self.entries.len();
        self.entries.retain(|entry| {
            !(entry.detainer == detainer && entry.expires_at_turn <= current_turns_begun)
        });
        before - self.entries.len()
    }

    /// Drop designations for permanents that left the battlefield (CR 400.7).
    pub fn prune_departed(&mut self, state: &State) -> usize {
        let before = self.entries.len();
        self.entries.retain(|entry| {
            state
                .object(entry.permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
        });
        before - self.entries.len()
    }

    pub fn is_detained(&self, permanent: ObjectRef) -> bool {
        self.entries.iter().any(|entry| entry.permanent == permanent)
    }

    pub fn prevents_attack(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub fn prevents_block(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub fn prevents_activation(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub fn entries(&self) -> &[DetainDesignation] {
        &self.entries
    }
}

// ---------------------------------------------------------------------------
// 5. Suspect (CR 701.60)
// ---------------------------------------------------------------------------

/// Standalone tracker for suspected permanent designations (CR 701.60).
/// A suspected permanent has menace and can't block until cleared or it leaves
/// the battlefield.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct SuspectTracker {
    suspected: BTreeSet<ObjectRef>,
}

impl SuspectTracker {
    pub fn new() -> Self {
        Self::default()
    }

    /// Designate a live battlefield permanent as suspected (CR 701.60a).
    /// Returns `Ok(true)` if it became suspected, or `Ok(false)` if it was
    /// already suspected (CR 701.60c).
    pub fn suspect(&mut self, state: &State, permanent: ObjectRef) -> Result<bool, StateError> {
        let card = state.object(permanent)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "suspect requires a live battlefield permanent",
            ));
        }
        Ok(self.suspected.insert(permanent))
    }

    /// Stop a permanent from being suspected (CR 701.60d).
    pub fn clear_suspected(&mut self, permanent: ObjectRef) -> bool {
        self.suspected.remove(&permanent)
    }

    /// Clear all suspected designations (e.g. `clear: "suspected_creatures"`).
    pub fn clear_all(&mut self) -> usize {
        let count = self.suspected.len();
        self.suspected.clear();
        count
    }

    /// Drop designations for permanents that left the battlefield (CR 400.7).
    pub fn prune_departed(&mut self, state: &State) -> usize {
        let before = self.suspected.len();
        self.suspected.retain(|&permanent| {
            state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
        });
        before - self.suspected.len()
    }

    pub fn is_suspected(&self, permanent: ObjectRef) -> bool {
        self.suspected.contains(&permanent)
    }

    pub fn grants_menace(&self, permanent: ObjectRef) -> bool {
        self.is_suspected(permanent)
    }

    pub fn prevents_block(&self, permanent: ObjectRef) -> bool {
        self.is_suspected(permanent)
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, ActivationSpec, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const P0: SeatId = SeatId(0);
    const P1: SeatId = SeatId(1);
    const CREATURE: &str = "90000000-0000-0000-0000-000000000091";
    const LAND: &str = "90000000-0000-0000-0000-000000000092";

    fn creature_def() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: CREATURE.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{CREATURE}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn land_def() -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: LAND.into(),
            name: "Forest".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["forest".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![ManaColor::Green],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{LAND}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn fixture_state(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let catalog =
            fixture_catalog_v6_with_tokens(vec![creature_def(), land_def()], vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w9-goad-connive-manifest".into(),
                seed: 42,
                first_player: P0,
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
        (catalog, state)
    }

    fn card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    #[test]
    fn detain_prevents_actions_and_expires_on_detainers_next_turn() {
        let (_, state) = fixture_state(vec![card(CREATURE, P1, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P1, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = DetainTracker::new();

        assert!(!tracker.is_detained(perm));
        let designation = tracker
            .detain(&state, perm, P0, None)
            .expect("detain permanent");
        assert!(tracker.prevents_attack(perm));
        assert!(tracker.prevents_block(perm));
        assert!(tracker.prevents_activation(perm));

        // Another player's turn advancing does not expire seat 0's detain.
        assert_eq!(tracker.expire_for_turn(P1, designation.expires_at_turn), 0);
        assert!(tracker.is_detained(perm));

        // Seat 0's next turn expires it.
        assert_eq!(tracker.expire_for_turn(P0, designation.expires_at_turn), 1);
        assert!(!tracker.is_detained(perm));
    }

    #[test]
    fn detain_prunes_departed_permanent_on_zone_change() {
        let (_, mut state) = fixture_state(vec![card(CREATURE, P1, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P1, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = DetainTracker::new();
        tracker
            .detain(&state, perm, P0, None)
            .expect("detain permanent");

        state
            .move_object(perm, Zone::Graveyard, None)
            .expect("move creature to graveyard");
        assert_eq!(tracker.prune_departed(&state), 1);
        assert!(!tracker.is_detained(perm));
    }

    #[test]
    fn suspect_is_idempotent_grants_menace_blocks_and_clears() {
        let (_, state) = fixture_state(vec![card(CREATURE, P0, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = SuspectTracker::new();

        assert_eq!(tracker.suspect(&state, perm), Ok(true));
        assert_eq!(tracker.suspect(&state, perm), Ok(false));
        assert!(tracker.is_suspected(perm));
        assert!(tracker.grants_menace(perm));
        assert!(tracker.prevents_block(perm));

        assert!(tracker.clear_suspected(perm));
        assert!(!tracker.is_suspected(perm));
        assert!(!tracker.grants_menace(perm));
        assert!(!tracker.prevents_block(perm));
    }

    #[test]
    fn suspect_prunes_departed_and_rejects_non_battlefield_object() {
        let (_, mut state) = fixture_state(vec![
            card(CREATURE, P0, Zone::Hand),
            card(CREATURE, P0, Zone::Battlefield),
        ]);
        let in_hand = state
            .card(state.objects_in(P0, Zone::Hand)[0])
            .unwrap()
            .reference();
        let on_field = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = SuspectTracker::new();

        assert!(tracker.suspect(&state, in_hand).is_err());
        assert_eq!(tracker.suspect(&state, on_field), Ok(true));
        state
            .move_object(on_field, Zone::Exile, None)
            .expect("exile creature");
        assert_eq!(tracker.prune_departed(&state), 1);
        assert!(!tracker.is_suspected(on_field));
    }

    #[test]
    fn preferred_goad_defenders_returns_empty_when_not_goaded() {
        let (_, state) = fixture_state(vec![card(CREATURE, P0, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        assert!(preferred_goad_defenders(&state, perm, &[P1]).is_empty());
    }
}
