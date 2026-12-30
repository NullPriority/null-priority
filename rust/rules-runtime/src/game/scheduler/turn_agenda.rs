//! The ordered agenda for real future turn boundaries. Physical traversal
//! stays in `scheduler::turn`, and entered-step clocks stay in State.

use super::{Direction, invalid_state};
use crate::game::artifacts::{InstructionPath, instruction_path::MAX_CHILD_DEPTH};
use crate::game::events::EventId;
use crate::game::state::{ObjectRef, SeatId, StackId};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "id",
    deny_unknown_fields
)]
pub enum TurnEntryId {
    Normal(u64),
    Extra(u64),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnGrantSource {
    pub stack: StackId,
    pub object: Option<ObjectRef>,
    pub instruction: InstructionPath,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnEntry {
    pub id: TurnEntryId,
    pub player: SeatId,
    pub created_sequence: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<TurnGrantSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub grant_event: Option<EventId>,
}

impl TurnEntry {
    pub fn is_extra(&self) -> bool {
        matches!(self.id, TurnEntryId::Extra(_))
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TurnSkip {
    pub id: u64,
    pub remaining: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) enum TurnBoundary {
    Begun(TurnEntry),
    Skipped { entry: TurnEntry, grant: u64 },
    Departed(TurnEntry),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TurnAgenda {
    initialization: EventId,
    current: TurnEntry,
    last_normal: SeatId,
    last_normal_event: EventId,
    next_normal: u64,
    next_extra: u64,
    next_skip: u64,
    reversals: u64,
    // Most recently granted extra turn lives at the end and is consumed first.
    extra: Vec<TurnEntry>,
    skips: BTreeMap<SeatId, TurnSkip>,
}

impl TurnAgenda {
    /// Native checkpoints before this carrier have only verified ordinary
    /// turns. The exact historical importer initializes its own real IDs.
    pub(super) fn from_ordinary(
        player: SeatId,
        sequence: u64,
        event: EventId,
        initialization: EventId,
    ) -> Result<Self, Error> {
        let created_sequence = sequence
            .checked_sub(1)
            .ok_or_else(|| invalid_state("Turn agenda requires a begun turn"))?;
        Ok(Self {
            initialization,
            current: TurnEntry {
                id: TurnEntryId::Normal(sequence),
                player,
                created_sequence,
                source: None,
                grant_event: None,
            },
            last_normal: player,
            last_normal_event: event,
            next_normal: sequence,
            next_extra: 0,
            next_skip: 0,
            reversals: 0,
            extra: Vec::new(),
            skips: BTreeMap::new(),
        })
    }

    pub(super) fn current(&self) -> &TurnEntry {
        &self.current
    }

    pub(super) fn last_normal(&self) -> SeatId {
        self.last_normal
    }

    pub(super) fn reversals(&self) -> u64 {
        self.reversals
    }

    pub(super) fn extra_turns(&self) -> impl Iterator<Item = &TurnEntry> {
        self.extra.iter().rev()
    }

    pub(super) fn skipped_turns(&self) -> impl Iterator<Item = (SeatId, u32)> + '_ {
        self.skips.iter().map(|(&seat, skip)| (seat, skip.remaining))
    }

    pub(super) fn normal_cursor(&self) -> u64 {
        self.next_normal
    }

    pub(super) fn has_queued_extra(&self) -> bool {
        !self.extra.is_empty()
    }

    pub(super) fn has_owner_grants(&self, owner: SeatId) -> bool {
        self.skips.contains_key(&owner) || self.extra.iter().any(|entry| entry.player == owner)
    }

    pub(super) fn retire_owner(&mut self, owner: SeatId) -> (Vec<TurnEntryId>, Option<u64>) {
        let mut retired = Vec::new();
        self.extra.retain(|entry| {
            if entry.player != owner {
                return true;
            }
            retired.push(entry.id);
            false
        });
        retired.reverse();
        (retired, self.skips.remove(&owner).map(|grant| grant.id))
    }

    pub(super) fn consume_skip_for(&mut self, owner: SeatId) -> Result<Option<u64>, Error> {
        let Some(skip) = self.skips.get_mut(&owner) else {
            return Ok(None);
        };
        skip.remaining = skip
            .remaining
            .checked_sub(1)
            .ok_or_else(|| invalid_state("Empty whole-turn skip escaped restoration"))?;
        let grant = skip.id;
        if skip.remaining == 0 {
            self.skips.remove(&owner);
        }
        Ok(Some(grant))
    }

    pub(super) fn reversal_count(&self) -> u64 {
        self.reversals
    }

    pub(super) fn bind_normal_boundary(
        &mut self,
        entry: &TurnEntry,
        event: EventId,
    ) -> Result<(), Error> {
        if entry.id != TurnEntryId::Normal(self.next_normal)
            || entry.player != self.last_normal
            || event.0 == 0
        {
            return Err(invalid_state("Normal turn lost its actual boundary event"));
        }
        self.last_normal_event = event;
        Ok(())
    }

    pub(super) fn prepare_extra(
        &self,
        player: SeatId,
        source: TurnGrantSource,
        sequence: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnEntry, Error> {
        if !is_live(player)
            || !source_is_well_formed(&source)
            || sequence <= self.current.created_sequence
        {
            return Err(invalid_state(
                "Extra turn grant lost its live source or beneficiary",
            ));
        }
        let counter = super::increment(self.next_extra, "Extra turn identity exhausted")?;
        Ok(TurnEntry {
            id: TurnEntryId::Extra(counter),
            player,
            created_sequence: sequence,
            source: Some(source),
            grant_event: None,
        })
    }

    pub(super) fn commit_extra(
        &mut self,
        mut entry: TurnEntry,
        event: EventId,
    ) -> Result<TurnEntry, Error> {
        let counter = super::increment(self.next_extra, "Extra turn identity exhausted")?;
        if entry.id != TurnEntryId::Extra(counter) || entry.grant_event.is_some() || event.0 == 0 {
            return Err(invalid_state("Extra turn grant changed before publication"));
        }
        entry.grant_event = Some(event);
        self.next_extra = counter;
        self.extra.push(entry.clone());
        Ok(entry)
    }

    pub(super) fn schedule_skip(
        &mut self,
        player: SeatId,
        count: u32,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnSkip, Error> {
        if !is_live(player) || count == 0 {
            return Err(invalid_state(
                "Whole-turn skip needs a live beneficiary and positive count",
            ));
        }
        if let Some(skip) = self.skips.get_mut(&player) {
            skip.remaining = skip
                .remaining
                .checked_add(count)
                .ok_or_else(|| invalid_state("Whole-turn skip count exhausted"))?;
            return Ok(*skip);
        }
        let id = super::increment(self.next_skip, "Turn skip identity exhausted")?;
        let skip = TurnSkip {
            id,
            remaining: count,
        };
        self.next_skip = id;
        self.skips.insert(player, skip);
        Ok(skip)
    }

    pub(super) fn reverse(&mut self) -> Result<Direction, Error> {
        self.reversals = super::increment(self.reversals, "Turn reversal count exhausted")?;
        Ok(self.direction())
    }

    pub(super) fn direction(&self) -> Direction {
        if self.reversals % 2 == 0 {
            Direction::Forward
        } else {
            Direction::Reverse
        }
    }

    /// The scheduler obtains `normal` from its one directed traversal rooted
    /// at `last_normal()`. A skipped normal still moves that anchor once.
    /// Only `Begun` is allowed to advance elapsed turn and player clocks.
    pub(super) fn advance(
        &mut self,
        normal: SeatId,
        sequence: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnBoundary, Error> {
        let entry = if let Some(extra) = self.extra.last().cloned() {
            extra
        } else {
            if !is_live(normal) {
                return Err(invalid_state(
                    "Normal turn rotation returned a departed seat",
                ));
            }
            let counter = super::increment(self.next_normal, "Normal turn identity exhausted")?;
            TurnEntry {
                id: TurnEntryId::Normal(counter),
                player: normal,
                created_sequence: sequence,
                source: None,
                grant_event: None,
            }
        };
        if !is_live(entry.player) {
            self.extra.pop();
            return Ok(TurnBoundary::Departed(entry));
        }
        let skip = self.consume_skip_for(entry.player)?;
        match entry.id {
            TurnEntryId::Extra(_) => {
                self.extra.pop();
            }
            TurnEntryId::Normal(counter) => {
                self.next_normal = counter;
                self.last_normal = normal;
            }
        }
        if let Some(grant) = skip {
            return Ok(TurnBoundary::Skipped { entry, grant });
        }
        self.current = entry.clone();
        Ok(TurnBoundary::Begun(entry))
    }

    /// A tentative first boundary that needs skip or departure work is not a
    /// confirmed future turn for a hold or yield preview.
    pub(super) fn immediate_next_live(
        &self,
        normal: SeatId,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Option<SeatId> {
        let player = self.extra.last().map_or(normal, |entry| entry.player);
        (is_live(player) && !self.skips.contains_key(&player)).then_some(player)
    }

    pub(super) fn validate(
        &self,
        sequence: u64,
        active: SeatId,
        direction: Direction,
        known: impl Fn(SeatId) -> bool,
    ) -> Result<(), Error> {
        if self.current.player != active
            || !known(self.last_normal)
            || self.last_normal_event.0 == 0
            || self.direction() != direction
            || self.current.created_sequence >= sequence
        {
            return Err(invalid_state(
                "Saved turn agenda changed its active boundary",
            ));
        }
        let mut ids = BTreeSet::new();
        let mut receipts = BTreeSet::new();
        for entry in std::iter::once(&self.current).chain(&self.extra) {
            let valid_source = match (entry.id, &entry.source, entry.grant_event) {
                (TurnEntryId::Normal(id), None, None) => id > 0 && id <= self.next_normal,
                (TurnEntryId::Extra(id), Some(source), Some(event)) => {
                    id > 0
                        && id <= self.next_extra
                        && source_is_well_formed(source)
                        && event.0 > 0
                        && receipts.insert(event)
                }
                _ => false,
            };
            if !valid_source
                || !known(entry.player)
                || entry.created_sequence > sequence
                || !ids.insert(entry.id)
            {
                return Err(invalid_state(
                    "Saved turn agenda interchanged an identity or source",
                ));
            }
        }
        let mut prev = 0;
        for entry in &self.extra {
            let TurnEntryId::Extra(id) = entry.id else {
                return Err(invalid_state("Pending extra queue contains a normal turn"));
            };
            if id <= prev {
                return Err(invalid_state(
                    "Pending extra turns changed their grant order",
                ));
            }
            prev = id;
        }
        let mut skip_ids = BTreeSet::new();
        for (&player, skip) in &self.skips {
            if !known(player)
                || skip.id == 0
                || skip.id > self.next_skip
                || skip.remaining == 0
                || !skip_ids.insert(skip.id)
            {
                return Err(invalid_state(
                    "Saved whole-turn skip lost its owner or count",
                ));
            }
        }
        Ok(())
    }
}

pub(super) fn source_is_well_formed(source: &TurnGrantSource) -> bool {
    source.stack.0 > 0 && source.instruction.children().len() <= MAX_CHILD_DEPTH
}

#[cfg(test)]
mod tests {
    use super::*;

    fn source(id: u64) -> TurnGrantSource {
        TurnGrantSource {
            stack: StackId(id),
            object: None,
            instruction: InstructionPath::flat(0).unwrap(),
        }
    }

    fn schedule_extra(agenda: &mut TurnAgenda, seat: SeatId, event: u64, turn: u64) -> TurnEntry {
        let planned = agenda
            .prepare_extra(seat, source(event), turn, |_| true)
            .unwrap();
        agenda.commit_extra(planned, EventId(event)).unwrap()
    }

    #[test]
    fn newest_matching_extra_spends_skip_without_moving_normal_rotation() {
        let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let live = |_| true;
        let first = schedule_extra(&mut agenda, b, 1, 1);
        let middle = schedule_extra(&mut agenda, c, 2, 1);
        let newest = schedule_extra(&mut agenda, b, 3, 1);
        let skip = agenda.schedule_skip(b, 1, live).unwrap();
        assert_eq!(None, agenda.immediate_next_live(b, live));
        assert_eq!(
            TurnBoundary::Skipped {
                entry: newest,
                grant: skip.id
            },
            agenda.advance(b, 1, live).unwrap()
        );
        assert_eq!(a, agenda.current().player);
        assert_eq!(a, agenda.last_normal());
        assert_eq!(Some(c), agenda.immediate_next_live(b, live));
        assert_eq!(
            TurnBoundary::Begun(middle),
            agenda.advance(b, 1, live).unwrap()
        );
        assert_eq!(
            TurnBoundary::Begun(first),
            agenda.advance(b, 2, live).unwrap()
        );
        assert_eq!(a, agenda.last_normal());
        let TurnBoundary::Begun(normal) = agenda.advance(b, 3, live).unwrap() else {
            panic!("expected ordinary rotation")
        };
        assert_eq!(TurnEntryId::Normal(2), normal.id);
        assert_eq!(b, agenda.last_normal());
        agenda.validate(4, b, Direction::Forward, live).unwrap();
    }

    #[test]
    fn departed_extra_and_skipped_normal_are_not_begun_turns() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let mut agenda = TurnAgenda::from_ordinary(a, 7, EventId(1), EventId(2)).unwrap();
        let departed = schedule_extra(&mut agenda, c, 8, 7);
        assert_eq!(Direction::Reverse, agenda.reverse().unwrap());
        let live = |seat| seat != c;
        let skip = agenda.schedule_skip(d, 1, live).unwrap();
        assert_eq!(
            TurnBoundary::Departed(departed),
            agenda.advance(d, 7, live).unwrap()
        );
        let TurnBoundary::Skipped { entry, grant } = agenda.advance(d, 7, live).unwrap() else {
            panic!("expected skipped normal")
        };
        assert_eq!(skip.id, grant);
        assert_eq!(TurnEntryId::Normal(8), entry.id);
        assert_eq!(d, agenda.last_normal());
        assert_eq!(a, agenda.current().player);
        let TurnBoundary::Begun(entry) = agenda.advance(b, 7, live).unwrap() else {
            panic!("expected next live normal")
        };
        assert_eq!(TurnEntryId::Normal(9), entry.id);
        assert_eq!(7, entry.created_sequence);
        agenda.validate(8, b, Direction::Reverse, |_| true).unwrap();
    }

    #[test]
    fn restore_rejects_reordered_extras_and_unknown_owners() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        schedule_extra(&mut agenda, b, 1, 1);
        schedule_extra(&mut agenda, a, 2, 1);
        assert!(
            agenda
                .validate(1, a, Direction::Forward, |seat| seat == a)
                .is_err()
        );
        agenda.extra.swap(0, 1);
        assert!(agenda.validate(1, a, Direction::Forward, |_| true).is_err());
        assert!(agenda.schedule_skip(b, 1, |_| false).is_err());
    }
}
