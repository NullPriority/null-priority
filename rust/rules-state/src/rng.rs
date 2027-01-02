//! Versioned native random streams. Historical CPython stream archives are separate.

use crate::ext_prelude::*;
pub use np_game_state::rng::RngState;

use std::collections::BTreeMap;

use ring::digest::{Context, SHA256};
use serde::{Deserialize, Serialize};

use super::{ObjectId, SeatId, State, StateError, StockImportOrigin, Zone};

use np_game_state::rng::stock_library_shuffle::{StockLibraryShuffle, StockShuffleEvidence};
pub use np_game_state::rng::StockOpeningProof;
use np_game_state::rng::stock_opening::{StockLibraryOccurrence, StockOpeningLineage};

pub trait StateRngExt: Sized {
    fn random_below(&mut self, stream: Option<&str>, upper: u64) -> Result<u64, StateError>;
    fn first_random_draw_for_stream(&self, stream: &str, upper: u64) -> Result<(u64, u64), StateError>;
    fn shuffle_opening(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn shuffle_library(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn shuffle_library_under_top(&mut self, seat: SeatId, top: &[super::ObjectRef]) -> Result<(), StateError>;
    fn verify_stock_chance_progress(&self) -> Result<(), StateError>;
    fn verify_stock_opening_dealt(&self) -> Result<(), StateError>;
    fn stock_shuffle_counts(&self) -> Result<[u64; 2], StateError>;
    fn stock_library_permutation(&self, seat: SeatId, cards: &[ObjectId], shuffle_count: Option<u64>) -> Result<Option<Vec<u32>>, StateError>;
    fn permute_library(&mut self, seat: SeatId, stream: &str, shuffle_count: Option<u64>, top: &[super::ObjectRef]) -> Result<(), StateError>;
}

impl StateRngExt for State {
    fn random_below(&mut self, stream: Option<&str>, upper: u64) -> Result<u64, StateError> {
        if self.rng.has_stock_opening() {
            return Err(StateError::Unsupported("unverified random consumer in stock opening replay"));
        }
        self.rng.below(stream, upper)
    }
    fn first_random_draw_for_stream(&self, stream: &str, upper: u64) -> Result<(u64, u64), StateError> {
        if self.rng.has_stock_opening() {
            return Err(StateError::Unsupported("unverified random consumer in stock opening replay"));
        }
        let mut replay = self.rng.clone();
        replay.streams.remove(stream);
        let value = replay.below(Some(stream), upper)?;
        Ok((value, replay.streams.get(stream).copied().unwrap_or(0)))
    }
    fn shuffle_opening(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.permute_library(seat, &format!("opening-library:{}", seat.0), None, &[])
    }
    fn shuffle_library(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.shuffle_library_under_top(seat, &[])
    }
    fn shuffle_library_under_top(&mut self, seat: SeatId, top: &[super::ObjectRef]) -> Result<(), StateError> {
        if !top.is_empty() {
            self.validate_library_selection(seat, top, top)?;
        }
        let count = self
            .player(seat)?
            .shuffle_count
            .checked_add(1)
            .ok_or(StateError::Limit("shuffle count"))?;
        self.permute_library(seat, &format!("library-shuffles:{}", seat.0), Some(count), top)
    }
    fn verify_stock_chance_progress(&self) -> Result<(), StateError> {
        if let Some(opening) = &self.rng.stock_opening {
            opening
                .proof
                .verify_progress(self.revision(), self.stock_shuffle_counts()?)?;
        }
        Ok(())
    }
    fn verify_stock_opening_dealt(&self) -> Result<(), StateError> {
        let opening = self
            .rng
            .stock_opening
            .as_ref()
            .ok_or(StateError::InvalidSetup(
                "missing verified stock opening chance tape",
            ))?;
        for seat in [SeatId(0), SeatId(1)] {
            let recorded = opening.proof.seat(seat)?;
            for (zone, expected) in [
                (Zone::Hand, &recorded.hand),
                (Zone::Library, &recorded.library),
                (Zone::Command, &recorded.command),
            ] {
                let actual = self
                    .objects_in(seat, zone)
                    .iter()
                    .map(|id| self.card(*id).and_then(|card| card.registered_copy));
                if actual.ne(expected.iter().copied().map(Some)) {
                    return Err(StateError::InvalidSnapshot("dealt stock opening order differs"));
                }
            }
        }
        Ok(())
    }
    fn stock_shuffle_counts(&self) -> Result<[u64; 2], StateError> {
        Ok([
            self.player(SeatId(0))?.shuffle_count,
            self.player(SeatId(1))?.shuffle_count,
        ])
    }
    fn stock_library_permutation(&self, seat: SeatId, cards: &[ObjectId], shuffle_count: Option<u64>) -> Result<Option<Vec<u32>>, StateError> {
        let Some(opening) = &self.rng.stock_opening else {
            return Ok(None);
        };
        let proof = &opening.proof;
        let recorded_seat = proof.seat(seat)?;
        let live = cards
            .iter()
            .map(|id| {
                let card = self.card(*id).ok_or(StateError::UnknownObject(*id))?;
                let copy = card.registered_copy.ok_or(StateError::InvalidSnapshot(
                    "stock shuffle requires a registered library occurrence",
                ))?;
                Ok(StockLibraryOccurrence {
                    copy,
                    incarnation: card.incarnation,
                })
            })
            .collect::<Result<Vec<_>, StateError>>()?;
        let after = if let Some(occurrence) = shuffle_count {
            let recorded = proof.search(
                self.stock_shuffle_counts()?,
                seat,
                occurrence,
                self.revision(),
                self.turn_sequence(),
            )?;
            StockLibraryShuffle::Library { occurrence }.checked_permutation(
                &live,
                self.rng.seed,
                &recorded_seat.key,
                StockShuffleEvidence {
                    before: &recorded.before,
                    after_ordinals: &recorded.after_ordinals,
                },
            )?
        } else {
            let copies: Vec<_> = live.iter().map(|entry| entry.copy).collect();
            StockLibraryShuffle::Initial.checked_permutation(
                &copies,
                self.rng.seed,
                &recorded_seat.key,
                StockShuffleEvidence {
                    before: &recorded_seat.library_before_shuffle,
                    after_ordinals: &recorded_seat.after_ordinals,
                },
            )?
        };
        Ok(Some(after))
    }
    fn permute_library(&mut self, seat: SeatId, stream: &str, shuffle_count: Option<u64>, top: &[super::ObjectRef]) -> Result<(), StateError> {
        let mut cards: Vec<ObjectId> = self.objects_in(seat, Zone::Library).to_vec();
        self.player(seat)?;
        let public_top = self
            .library_top_disclosures
            .get(&seat)
            .map(|proof| proof.occurrence);
        let mut revealed_count = 0;
        for id in &cards {
            let card = self.card(*id).ok_or(StateError::UnknownObject(*id))?;
            if card.zone != Zone::Library || card.owner != seat {
                return Err(StateError::InvalidSnapshot("shuffle requires current library membership"));
            }
            if !card.revealed_to.is_empty() || public_top == Some(card.reference()) {
                card.incarnation
                    .checked_add(1)
                    .ok_or(StateError::Limit("object incarnation"))?;
                revealed_count += 1;
            }
        }
        self.check_zone_timestamps(revealed_count)?;
        if !top.is_empty() {
            let reserved: std::collections::BTreeSet<_> = top.iter().map(|object| object.id).collect();
            cards.retain(|id| !reserved.contains(id));
        }
        if let Some(ordinals) = self.stock_library_permutation(seat, &cards, shuffle_count)? {
            cards = ordinals
                .into_iter()
                .map(|index| cards[index as usize])
                .collect();
        } else {
            let prior_rng = self.rng.clone();
            for index in (1..cards.len()).rev() {
                match self.random_below(Some(stream), (index + 1) as u64) {
                    Ok(sample) => cards.swap(index, sample as usize),
                    Err(error) => {
                        self.rng = prior_rng;
                        return Err(error);
                    }
                }
            }
        }
        cards.extend(top.iter().rev().map(|object| object.id));
        // Shuffling ends positional knowledge. A live reveal also has a
        // fresh incarnation, even when the same card remains on top.
        self.library_knowledge.retain(|_, look| look.viewer != seat && look.owner.unwrap_or(look.viewer) != seat);
        for id in &cards {
            let card = self.cards.get(id).expect("shuffle card validated");
            if !card.revealed_to.is_empty() || public_top == Some(card.reference()) {
                self.renew_revealed_library_occurrence(*id);
            } else if !card.known_to.is_empty() {
                self.cards
                    .get_mut(id)
                    .expect("shuffle card validated")
                    .known_to
                    .clear();
            }
        }
        let player = self
            .player_mut(seat)
            .expect("seat validated before shuffle");
        player.zones.insert(Zone::Library, cards);
        if let Some(count) = shuffle_count {
            player.shuffle_count = count;
        }
        if !top.is_empty() {
            let restored = self.scry_candidates(seat, top.len())?;
            self.begin_scry_knowledge(seat, top.len(), &restored)?;
        }
        Ok(())
    }
}
