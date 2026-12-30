//! Immutable chance witness for a verified stock record starting before its first Keep.

use std::{collections::BTreeSet, sync::Arc};

use serde::{Deserialize, Deserializer, Serialize, Serializer};

use super::super::{RegisteredCopy, SeatId, StateError, StockImportOrigin};

/// The trusted record reader authenticates the archive before using this witness.
/// This value alone does not authorize historical admission or snapshot restore.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StockOpeningProof(Arc<StockOpeningData>);

#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StockOpeningData {
    pub(super) seats: [StockOpeningSeat; 2],
    pub(super) searches: Vec<StockSearchShuffle>,
}

#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StockOpeningSeat {
    pub(super) key: String,
    pub(super) library_before_shuffle: Vec<RegisteredCopy>,
    pub(super) after_ordinals: Vec<u32>,
    pub(super) hand: Vec<RegisteredCopy>,
    pub(super) library: Vec<RegisteredCopy>,
    pub(super) command: Vec<RegisteredCopy>,
}

#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StockSearchShuffle {
    pub(super) seat: SeatId,
    pub(super) revision: u64,
    pub(super) turn: u64,
    pub(super) occurrence: u64,
    pub(super) before: Vec<StockLibraryOccurrence>,
    pub(super) after_ordinals: Vec<u32>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StockLibraryOccurrence {
    pub(super) copy: RegisteredCopy,
    pub(super) incarnation: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StockOpeningLineage {
    pub(super) origin: StockImportOrigin,
    pub(super) proof: StockOpeningProof,
}

impl StockOpeningProof {
    pub(super) fn seat(&self, seat: SeatId) -> Result<&StockOpeningSeat, StateError> {
        self.0
            .seats
            .get(usize::from(seat.0))
            .ok_or_else(invalid_tape)
    }

    pub(super) fn search(
        &self,
        prior_counts: [u64; 2],
        seat: SeatId,
        occurrence: u64,
        revision: u64,
        turn: u64,
    ) -> Result<&StockSearchShuffle, StateError> {
        let index = prior_counts[0]
            .checked_add(prior_counts[1])
            .and_then(|position| usize::try_from(position).ok())
            .ok_or_else(invalid_tape)?;
        let next = self
            .0
            .searches
            .get(index)
            .ok_or(StateError::InvalidSnapshot(
                "live shuffle has no matching stock chance occurrence",
            ))?;
        if (next.seat, next.occurrence, next.revision, next.turn)
            != (seat, occurrence, revision, turn)
        {
            return Err(StateError::InvalidSnapshot(
                "live shuffle is at a different stock decision boundary",
            ));
        }
        Ok(next)
    }

    pub(super) fn verify_progress(
        &self,
        revision: u64,
        counts: [u64; 2],
    ) -> Result<(), StateError> {
        let mut expected = [0, 0];
        for row in self
            .0
            .searches
            .iter()
            .take_while(|row| row.revision <= revision)
        {
            expected[usize::from(row.seat.0)] = row.occurrence;
        }
        if counts != expected {
            return Err(StateError::InvalidSnapshot(
                "stock shuffle was missing at the committed decision boundary",
            ));
        }
        Ok(())
    }
}

impl Serialize for StockOpeningProof {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        self.0.serialize(serializer)
    }
}

impl<'de> Deserialize<'de> for StockOpeningProof {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let data = StockOpeningData::deserialize(deserializer)?;
        data.validate().map_err(serde::de::Error::custom)?;
        Ok(Self(Arc::new(data)))
    }
}

impl StockOpeningData {
    fn validate(&self) -> Result<(), StateError> {
        if self.seats[0].key == self.seats[1].key {
            return Err(invalid_tape());
        }
        for seat in &self.seats {
            seat.validate()?;
        }
        let mut previous = (0, 0);
        let mut counts = [0, 0];
        for row in &self.searches {
            let index = usize::from(row.seat.0);
            let seat = self.seats.get(index).ok_or_else(invalid_tape)?;
            if row.revision < previous.0 || row.turn < previous.1 || row.turn == 0 {
                return Err(invalid_tape());
            }
            counts[index] += 1;
            if row.occurrence != counts[index]
                || row
                    .before
                    .iter()
                    .any(|entry| !seat.library_before_shuffle.contains(&entry.copy))
                || !exact_permutation(&row.after_ordinals, row.before.len())
                || !unique(row.before.iter().map(|entry| entry.copy), row.before.len())
            {
                return Err(invalid_tape());
            }
            previous = (row.revision, row.turn);
        }
        Ok(())
    }
}

impl StockOpeningSeat {
    fn validate(&self) -> Result<(), StateError> {
        let before = &self.library_before_shuffle;
        if self.key.is_empty()
            || self.key.trim() != self.key
            || self.key.contains('|')
            || before.len() != 99
            || self.command.len() != 1
            || !unique(before.iter().chain(&self.command).copied(), 100)
            || !exact_permutation(&self.after_ordinals, before.len())
        {
            return Err(invalid_tape());
        }
        let after = self
            .after_ordinals
            .iter()
            .map(|index| before[*index as usize]);
        if after.ne(self
            .library
            .iter()
            .copied()
            .chain(self.hand.iter().rev().copied()))
        {
            return Err(invalid_tape());
        }
        Ok(())
    }
}

fn unique<T: Ord>(values: impl Iterator<Item = T>, count: usize) -> bool {
    values.collect::<BTreeSet<_>>().len() == count
}

fn exact_permutation(values: &[u32], count: usize) -> bool {
    values.len() == count
        && values.iter().all(|index| (*index as usize) < count)
        && unique(values.iter().copied(), count)
}

fn invalid_tape() -> StateError {
    StateError::InvalidSnapshot("invalid verified stock opening chance tape")
}
