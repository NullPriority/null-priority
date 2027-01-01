//! Versioned native random streams. Historical CPython stream archives are separate.

use std::collections::BTreeMap;

use ring::digest::{Context, SHA256};
use serde::{Deserialize, Serialize};

use super::{ObjectId, SeatId, State, StateError, StockImportOrigin, Zone};

mod stock_library_shuffle;
mod stock_opening;

use stock_library_shuffle::{StockLibraryShuffle, StockShuffleEvidence};
pub use stock_opening::StockOpeningProof;
use stock_opening::{StockLibraryOccurrence, StockOpeningLineage};

const NATIVE_RNG_VERSION: u32 = 1;
const STEP: u64 = 0x9e37_79b9_7f4a_7c15;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RngState {
    version: u32,
    seed: u64,
    position: u64,
    streams: BTreeMap<String, u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    stock_opening: Option<StockOpeningLineage>,
}

impl RngState {
    pub(super) fn new(seed: u64) -> Self {
        Self {
            version: NATIVE_RNG_VERSION,
            seed,
            position: 0,
            streams: BTreeMap::new(),
            stock_opening: None,
        }
    }

    pub(super) fn validate(&self) -> Result<(), StateError> {
        if self.stock_opening.is_some() && (self.position != 0 || !self.streams.is_empty()) {
            return Err(StateError::InvalidSnapshot(
                "stock replay used an unverified native stream",
            ));
        }
        if self.version != NATIVE_RNG_VERSION {
            return Err(StateError::Unsupported("native random stream version"));
        }
        if self
            .streams
            .keys()
            .any(|stream| stream.is_empty() || stream.trim() != stream)
        {
            return Err(StateError::InvalidSnapshot("invalid named random stream"));
        }
        Ok(())
    }

    pub(super) fn install_stock_opening(
        &mut self,
        origin: StockImportOrigin,
        proof: StockOpeningProof,
    ) -> Result<(), StateError> {
        origin.validate()?;
        if origin.origin_revision != 0 || self != &Self::new(self.seed) {
            return Err(StateError::InvalidSetup(
                "stock opening must start before the initial deal",
            ));
        }
        self.stock_opening = Some(StockOpeningLineage { origin, proof });
        Ok(())
    }

    pub(super) fn has_stock_opening(&self) -> bool {
        self.stock_opening.is_some()
    }

    pub(super) fn same_stock_opening(&self, anchor: &Self) -> bool {
        self.seed == anchor.seed && self.stock_opening == anchor.stock_opening
    }

    pub(super) fn reference_alias(&self, game_id: &str, timestamp: u64) -> String {
        self.alias_in_namespace(b"null-priority/object-alias/v1", game_id, timestamp)
    }

    pub(super) fn imported_reference_alias(&self, game_id: &str, ordinal: ObjectId) -> String {
        self.alias_in_namespace(
            b"null-priority/imported-object-alias/v1",
            game_id,
            ordinal.0,
        )
    }

    fn alias_in_namespace(&self, namespace: &[u8], game_id: &str, ordinal: u64) -> String {
        let mut hash = Context::new(&SHA256);
        hash.update(namespace);
        hash.update(&self.seed.to_le_bytes());
        hash.update(&ordinal.to_le_bytes());
        hash.update(game_id.as_bytes());
        let digest = hash.finish();
        let mut alias = String::from("o_");
        for byte in &digest.as_ref()[..16] {
            use std::fmt::Write;
            write!(&mut alias, "{byte:02x}").expect("writing to a string is infallible");
        }
        alias
    }

    fn next(&mut self, stream: Option<&str>) -> Result<u64, StateError> {
        let (position, seed) = if let Some(stream) = stream {
            if stream.is_empty() || stream.trim() != stream {
                return Err(StateError::InvalidMutation(
                    "expected a nonempty random stream name",
                ));
            }
            let salt = stream
                .as_bytes()
                .iter()
                .fold(0xcbf2_9ce4_8422_2325u64, |hash, byte| {
                    (hash ^ u64::from(*byte)).wrapping_mul(0x0000_0100_0000_01b3)
                });
            (
                self.streams.entry(stream.to_owned()).or_default(),
                self.seed ^ salt,
            )
        } else {
            (&mut self.position, self.seed)
        };
        *position = position
            .checked_add(1)
            .ok_or(StateError::Limit("random stream position"))?;
        let value = seed.wrapping_add(position.wrapping_mul(STEP));
        let value = (value ^ (value >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        let value = (value ^ (value >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        Ok(value ^ (value >> 31))
    }

    fn below(&mut self, stream: Option<&str>, upper: u64) -> Result<u64, StateError> {
        if upper == 0 {
            return Err(StateError::InvalidMutation("empty random selection"));
        }
        let cutoff = upper.wrapping_neg() % upper;
        loop {
            let value = self.next(stream)?;
            if value >= cutoff {
                return Ok(value % upper);
            }
        }
    }
}

impl State {
    /// Use only inside a checked rules transition, as this advances game state.
    pub(crate) fn random_below(
        &mut self,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        if self.rng.has_stock_opening() {
            return Err(StateError::Unsupported(
                "unverified random consumer in stock opening replay",
            ));
        }
        self.rng.below(stream, upper)
    }

    pub(crate) fn first_random_draw_for_stream(&self, stream: &str, upper: u64)
        -> Result<(u64, u64), StateError>
    {
        if self.rng.has_stock_opening() {
            return Err(StateError::Unsupported("unverified random consumer in stock opening replay"));
        }
        let mut replay = self.rng.clone();
        replay.streams.remove(stream);
        let value = replay.below(Some(stream), upper)?;
        Ok((value, replay.streams.get(stream).copied().unwrap_or(0)))
    }

    /// Trusted diagnostics for replay comparisons. Observations omit RNG positions.
    pub fn rng_position(&self, stream: Option<&str>) -> u64 {
        stream.map_or(self.rng.position, |name| {
            self.rng.streams.get(name).copied().unwrap_or(0)
        })
    }

    pub(super) fn shuffle_opening(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.permute_library(seat, &format!("opening-library:{}", seat.0), None, &[])
    }

    pub(crate) fn shuffle_library(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.shuffle_library_under_top(seat, &[])
    }

    /// The searched cards are still library occurrences. Only the unselected
    /// cards participate in the shuffle. The first submitted card is drawn first.
    pub(crate) fn shuffle_library_under_top(
        &mut self,
        seat: SeatId,
        top: &[super::ObjectRef],
    ) -> Result<(), StateError> {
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

    /// Deny a committed move that failed to reach its recorded chance branch.
    pub(in crate::game) fn verify_stock_chance_progress(&self) -> Result<(), StateError> {
        if let Some(opening) = &self.rng.stock_opening {
            opening
                .proof
                .verify_progress(self.revision(), self.stock_shuffle_counts()?)?;
        }
        Ok(())
    }

    pub(in crate::game) fn verify_stock_opening_dealt(&self) -> Result<(), StateError> {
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
                    return Err(StateError::InvalidSnapshot(
                        "dealt stock opening order differs",
                    ));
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

    fn stock_library_permutation(
        &self,
        seat: SeatId,
        cards: &[ObjectId],
        shuffle_count: Option<u64>,
    ) -> Result<Option<Vec<u32>>, StateError> {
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

    fn permute_library(
        &mut self,
        seat: SeatId,
        stream: &str,
        shuffle_count: Option<u64>,
        top: &[super::ObjectRef],
    ) -> Result<(), StateError> {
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
                return Err(StateError::InvalidSnapshot(
                    "shuffle requires current library membership",
                ));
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
