//! Pure-data helpers and extension traits over `np-rules-state-data` and
//! `np-card-program` used internally across `np-rules-effects-library`.
//! Zero rules execution logic.

use std::collections::{BTreeMap, BTreeSet};

use np_card_program::artifacts::library::ImpulseDuration;
use np_card_program::artifacts::{CardDefinition, CardId, CardType};
use np_rules_state_data::effects::{EffectContinuation, InstructionFrame, PendingInstruction};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::{ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, ObjectId, ObjectRef, PlayPermissionDuration, Player, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{Error, ErrorCode};

use crate::host::{EffectDecision, EffectProgress, InstructionOutcome};

/// Build a completed `EffectProgress` from a boolean `applied` flag.
pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

/// Build an invalid-state `Error`.
pub fn invalid_state(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidState, message.into())
}

/// Wrap an effect-level error with frame context.
pub fn effect_error(entry: &StackEntry, error: impl std::fmt::Display) -> Error {
    Error::new(
        ErrorCode::InvalidState,
        format!("stack {}: {error}", entry.id.0),
    )
}

/// Build a pending `EffectProgress` targeting the pending instruction's actor.
pub fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    let actor = entry.object.controller;
    let frame = InstructionFrame::from(entry);
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation: EffectContinuation {
            frame,
            pending,
            branch: None,
            instruction_path: None,
            approved: None,
        },
    })
}

pub trait CardDefAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CardDefAccessExt for CardDefinition {
    fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }
}

pub trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}

pub trait DepartureReceiptAccessExt {
    fn left_battlefield_to_graveyard(&self) -> bool;
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn attacking_before(&self) -> Option<bool>;
}

impl DepartureReceiptAccessExt for DepartureReceipt {
    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }

    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }

    fn attacking_before(&self) -> Option<bool> {
        self.facts.attacking_before
    }
}

pub trait LibraryRevealReceiptAccessExt {
    fn owner(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn card(&self) -> &CardId;
}

impl LibraryRevealReceiptAccessExt for LibraryRevealReceipt {
    fn owner(&self) -> SeatId {
        self.owner
    }
    fn object(&self) -> ObjectRef {
        self.object
    }
    fn card(&self) -> &CardId {
        &self.card
    }
}

pub trait ZoneProposalAccessExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError>;
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, StateError>;
}

impl ZoneProposalAccessExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }

    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, StateError> {
        if self.origin != Zone::Hand {
            return Err(StateError::InvalidMutation(
                "discard actor requires a hand origin",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }
}

pub trait ZoneContinuationAccessExt {
    fn choice(&self) -> &ZoneChoice;
    fn proposals(&self) -> &[ZoneProposal];
    fn options(&self) -> &ZoneOptions;
}

impl ZoneContinuationAccessExt for ZoneContinuation {
    fn choice(&self) -> &ZoneChoice {
        &self.choice
    }
    fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }
    fn options(&self) -> &ZoneOptions {
        &self.options
    }
}

pub trait PlayPermissionDurationExt: Sized {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self;
}

impl PlayPermissionDurationExt for PlayPermissionDuration {
    fn from_impulse_duration(duration: ImpulseDuration) -> Self {
        match duration {
            ImpulseDuration::UntilEndOfNextTurn => Self::ThroughEndOfNextTurn,
            ImpulseDuration::ThisTurn => Self::ThisTurn,
            ImpulseDuration::UntilNextEndStep => Self::ThroughNextOwnTurn,
        }
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn card(&self, id: ObjectId) -> Option<&Card>;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn objects_in(&self, seat: SeatId, zone: Zone) -> &[ObjectId];
    fn hand_objects(&self, seat: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn scry_candidates(&self, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
    fn finish_scry(
        &mut self,
        seat: SeatId,
        count: usize,
        seen: &[ObjectRef],
        top: &[ObjectRef],
        bottom: &[ObjectRef],
    ) -> Result<(), StateError>;
    fn shuffle_library(
        &mut self,
        host: &dyn crate::host::EffectsLibraryHost,
        seat: SeatId,
    ) -> Result<(), StateError>;
}

impl StateAccessExt for State {
    fn players(&self) -> &[Player] {
        &self.players
    }

    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn card(&self, id: ObjectId) -> Option<&Card> {
        self.cards.get(&id)
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        let player = self.players.iter().find(|p| p.id == seat)?;
        let &id = player.zones.get(&Zone::Library)?.last()?;
        let card = self.cards.get(&id)?;
        Some(card.reference())
    }

    fn objects_in(&self, seat: SeatId, zone: Zone) -> &[ObjectId] {
        self.players
            .iter()
            .find(|p| p.id == seat)
            .and_then(|player| player.zones.get(&zone))
            .map_or(&[], Vec::as_slice)
    }

    fn hand_objects(&self, seat: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        let player = self.player(seat)?;
        let hand = player.zones.get(&Zone::Hand).map_or(&[][..], Vec::as_slice);
        let mut out = Vec::with_capacity(hand.len());
        for &id in hand {
            let card = self.cards.get(&id).ok_or(StateError::UnknownObject(id))?;
            out.push(card.reference());
        }
        Ok(out)
    }

    fn scry_candidates(&self, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        let player = self.player(seat)?;
        let library = player
            .zones
            .get(&Zone::Library)
            .map_or(&[][..], Vec::as_slice);
        let len = library.len();
        let take = count.min(len);
        let mut out = Vec::with_capacity(take);
        for &id in library[len - take..].iter().rev() {
            let card = self.cards.get(&id).ok_or(StateError::UnknownObject(id))?;
            out.push(card.reference());
        }
        Ok(out)
    }

    fn finish_scry(
        &mut self,
        owner: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), StateError> {
        if self.scry_candidates(owner, requested)? != original_top {
            return Err(StateError::InvalidMutation(
                "scry prefix no longer matches the requested library window",
            ));
        }
        let original = original_top.iter().copied().collect::<BTreeSet<_>>();
        let submitted = keep_top
            .iter()
            .chain(put_bottom)
            .copied()
            .collect::<BTreeSet<_>>();
        if original.len() != original_top.len()
            || submitted.len() != keep_top.len() + put_bottom.len()
            || submitted != original
        {
            return Err(StateError::InvalidMutation(
                "scry orders must partition the original prefix",
            ));
        }
        if original.is_empty() {
            return Ok(());
        }
        let library = self.objects_in(owner, Zone::Library).to_vec();
        let positions = library
            .iter()
            .enumerate()
            .map(|(index, &id)| (id, index))
            .collect::<BTreeMap<_, _>>();
        let half = library.len() - original.len();
        let mut reordered = Vec::with_capacity(library.len());
        reordered.extend(put_bottom.iter().map(|reference| reference.id));
        reordered.extend_from_slice(&library[..half]);
        reordered.extend(keep_top.iter().rev().map(|reference| reference.id));
        let obscured = self
            .library_top_disclosures
            .get(&owner)
            .map(|disclosure| disclosure.occurrence.id)
            .filter(|id| reordered.last() != Some(id));
        let mut renewals = Vec::new();
        for (index, id) in reordered.iter().copied().enumerate() {
            let card = self.cards.get(&id).ok_or(StateError::UnknownObject(id))?;
            if Some(id) == obscured
                || (positions[&id] != index
                    && original.contains(&card.reference())
                    && !card.revealed_to.is_empty())
            {
                card.incarnation
                    .checked_add(1)
                    .ok_or(StateError::Limit("object incarnation"))?;
                renewals.push(id);
            }
        }
        self.timestamp
            .checked_add(renewals.len() as u64)
            .ok_or(StateError::Limit("timestamp"))?;
        let player = self
            .players
            .iter_mut()
            .find(|p| p.id == owner)
            .ok_or(StateError::UnknownSeat(owner))?;
        player.zones.insert(Zone::Library, reordered);
        for id in renewals {
            let occurrence = {
                let card = self.cards.get(&id).ok_or(StateError::UnknownObject(id))?;
                (card.owner, card.reference())
            };
            if self
                .library_top_disclosures
                .get(&occurrence.0)
                .is_some_and(|reveal| reveal.occurrence == occurrence.1)
            {
                self.library_top_disclosures.remove(&occurrence.0);
            }
            let timestamp = self
                .timestamp
                .checked_add(1)
                .ok_or(StateError::Limit("timestamp"))?;
            self.timestamp = timestamp;
            let alias = self.rng.reference_alias(&self.game_id, timestamp);
            let card = self
                .cards
                .get_mut(&id)
                .ok_or(StateError::UnknownObject(id))?;
            card.incarnation += 1;
            card.timestamp = timestamp;
            card.public_ref = alias;
            card.known_to.clear();
            card.revealed_to.clear();
            self.library_knowledge.remove(&id);
        }
        for reference in original_top {
            let outsiders_remember = self
                .cards
                .get(&reference.id)
                .ok_or(StateError::UnknownObject(reference.id))?
                .known_to
                .iter()
                .any(|&seat| seat != owner);
            if outsiders_remember {
                self.cards
                    .get_mut(&reference.id)
                    .ok_or(StateError::UnknownObject(reference.id))?
                    .known_to
                    .retain(|&seat| seat == owner);
            }
        }
        Ok(())
    }

    fn shuffle_library(
        &mut self,
        host: &dyn crate::host::EffectsLibraryHost,
        seat: SeatId,
    ) -> Result<(), StateError> {
        let len = self
            .player(seat)?
            .zones
            .get(&Zone::Library)
            .map_or(0, Vec::len);
        if len <= 1 {
            return Ok(());
        }
        for index in (1..len).rev() {
            let offset = host.random_below(self, Some("shuffle"), (index + 1) as u64)? as usize;
            let player = self
                .players
                .iter_mut()
                .find(|p| p.id == seat)
                .ok_or(StateError::UnknownSeat(seat))?;
            if let Some(library) = player.zones.get_mut(&Zone::Library) {
                library.swap(index, offset);
            }
        }
        Ok(())
    }
}
