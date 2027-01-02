//! The ordered agenda for real future turn boundaries. Physical traversal
//! stays in `scheduler::turn`, and entered-step clocks stay in State.

pub use np_rules_state_data::scheduler::turn_agenda::{TurnEntryId, TurnGrantSource, TurnEntry, TurnSkip, ScopedCombatSkip, TurnAgenda, BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, ScheduledEndCleanupEntry, ScheduledEndCleanupQueue};

use super::{Direction, invalid_state};
use crate::game::artifacts::{InstructionPath, instruction_path::MAX_CHILD_DEPTH};
use crate::game::events::EventId;
use crate::game::state::{ObjectRef, SeatId, StackId};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};


pub trait TurnEntryExt: Sized {
    fn is_extra(&self) -> bool;
}

impl TurnEntryExt for TurnEntry {
    fn is_extra(&self) -> bool {
        matches!(self.id, TurnEntryId::Extra(_))
    }
}


#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TurnBoundary {
    Begun(TurnEntry),
    Skipped { entry: TurnEntry, grant: u64 },
    Departed(TurnEntry),
}


pub trait TurnAgendaExt: Sized {
    fn from_ordinary(
        player: SeatId,
        sequence: u64,
        event: EventId,
        initialization: EventId,
    ) -> Result<Self, Error>;
    fn current(&self) -> &TurnEntry;
    fn last_normal(&self) -> SeatId;
    fn reversals(&self) -> u64;
    fn extra_turns(&self) -> impl Iterator<Item = &TurnEntry>;
    fn peek_next_extra(&self) -> Option<&TurnEntry>;
    fn pop_extra_skipped_by_static(&mut self) -> Option<TurnEntry>;
    fn skipped_turns(&self) -> impl Iterator<Item = (SeatId, u32)> + '_;
    fn normal_cursor(&self) -> u64;
    fn has_queued_extra(&self) -> bool;
    fn has_owner_grants(&self, owner: SeatId) -> bool;
    fn retire_owner(&mut self, owner: SeatId) -> (Vec<TurnEntryId>, Option<u64>);
    fn schedule_boundary_skip(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        count: u32,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error>;
    fn schedule_scoped_combat_skip(
        &mut self,
        player: SeatId,
        scope: crate::game::artifacts::instruction::TurnSkipScope,
        turn_number: u64,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error>;
    fn note_turn_began(&mut self, player: SeatId, turn_number: u64);
    fn consume_scheduled_boundary_skip(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        turn_number: u64,
    ) -> Result<Option<u64>, Error>;
    fn consume_skip_for(&mut self, owner: SeatId) -> Result<Option<u64>, Error>;
    fn reversal_count(&self) -> u64;
    fn bind_normal_boundary(
        &mut self,
        entry: &TurnEntry,
        event: EventId,
    ) -> Result<(), Error>;
    fn prepare_extra(
        &self,
        player: SeatId,
        source: TurnGrantSource,
        sequence: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnEntry, Error>;
    fn commit_extra(
        &mut self,
        entry: TurnEntry,
        event: EventId,
    ) -> Result<TurnEntry, Error>;
    fn schedule_skip(
        &mut self,
        player: SeatId,
        count: u32,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnSkip, Error>;
    fn reverse(&mut self) -> Result<Direction, Error>;
    fn direction(&self) -> Direction;
    fn advance(
        &mut self,
        normal: SeatId,
        sequence: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnBoundary, Error>;
    fn immediate_next_live(
        &self,
        normal: SeatId,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Option<SeatId>;
    fn validate(
        &self,
        sequence: u64,
        active: SeatId,
        direction: Direction,
        known: impl Fn(SeatId) -> bool,
    ) -> Result<(), Error>;
}

impl TurnAgendaExt for TurnAgenda {
    fn from_ordinary(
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
            boundary_skips: BoundarySkipQueue::default(),
            next_scoped_skip: 0,
            scoped_combat_skips: Vec::new(),
        })
    }
    fn current(&self) -> &TurnEntry {
        &self.current
    }
    fn last_normal(&self) -> SeatId {
        self.last_normal
    }
    fn reversals(&self) -> u64 {
        self.reversals
    }
    fn extra_turns(&self) -> impl Iterator<Item = &TurnEntry> {
        self.extra.iter().rev()
    }
    fn peek_next_extra(&self) -> Option<&TurnEntry> {
        self.extra.last()
    }
    fn pop_extra_skipped_by_static(&mut self) -> Option<TurnEntry> {
        self.extra.pop()
    }
    fn skipped_turns(&self) -> impl Iterator<Item = (SeatId, u32)> + '_ {
        self.skips.iter().map(|(&seat, skip)| (seat, skip.remaining))
    }
    fn normal_cursor(&self) -> u64 {
        self.next_normal
    }
    fn has_queued_extra(&self) -> bool {
        !self.extra.is_empty()
    }
    fn has_owner_grants(&self, owner: SeatId) -> bool {
        self.skips.contains_key(&owner)
            || self.extra.iter().any(|entry| entry.player == owner)
            || self
                .boundary_skips
                .entries()
                .iter()
                .any(|entry| entry.player == owner)
            || self
                .scoped_combat_skips
                .iter()
                .any(|entry| entry.player == owner)
    }
    fn retire_owner(&mut self, owner: SeatId) -> (Vec<TurnEntryId>, Option<u64>) {
        let mut retired = Vec::new();
        self.extra.retain(|entry| {
            if entry.player != owner {
                return true;
            }
            retired.push(entry.id);
            false
        });
        retired.reverse();
        self.boundary_skips.retire_owner(owner);
        self.scoped_combat_skips
            .retain(|entry| entry.player != owner);
        (retired, self.skips.remove(&owner).map(|grant| grant.id))
    }
    fn schedule_boundary_skip(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        count: u32,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error> {
        if boundary == SkippableBoundary::NextTurn {
            return Err(invalid_state(
                "Whole-turn skips use TurnAgenda::schedule_skip",
            ));
        }
        self.boundary_skips
            .schedule(player, boundary, count, source, is_live)
    }
    fn schedule_scoped_combat_skip(
        &mut self,
        player: SeatId,
        scope: crate::game::artifacts::instruction::TurnSkipScope,
        turn_number: u64,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error> {
        use crate::game::artifacts::instruction::TurnSkipScope;
        validate_skip_request(player, 1, source.as_ref(), is_live)?;
        let active_turn = match scope {
            TurnSkipScope::ThisTurn | TurnSkipScope::AllOfThisTurn => Some(turn_number),
            TurnSkipScope::AllOfNextTurn => None,
            TurnSkipScope::Next => {
                return Err(invalid_state(
                    "Unscoped skips use BoundarySkipQueue directly",
                ));
            }
        };
        let id = super::increment(self.next_scoped_skip, "Scoped combat skip identity exhausted")?;
        self.next_scoped_skip = id;
        self.scoped_combat_skips.push(ScopedCombatSkip {
            id,
            player,
            scope,
            active_turn,
            source,
        });
        Ok(id)
    }
    fn note_turn_began(&mut self, player: SeatId, turn_number: u64) {
        use crate::game::artifacts::instruction::TurnSkipScope;
        self.scoped_combat_skips.retain_mut(|entry| {
            if let Some(bound) = entry.active_turn {
                return bound >= turn_number;
            }
            if entry.scope == TurnSkipScope::AllOfNextTurn && entry.player == player {
                entry.active_turn = Some(turn_number);
            }
            true
        });
    }
    fn consume_scheduled_boundary_skip(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        turn_number: u64,
    ) -> Result<Option<u64>, Error> {
        use crate::game::artifacts::instruction::TurnSkipScope;
        let pending = self.boundary_skips.pending_for(player, boundary);
        let mut scoped = self.scoped_combat_skips.iter().enumerate().filter(|(_, entry)| {
            boundary == SkippableBoundary::CombatPhase
                && entry.player == player
                && entry.active_turn == Some(turn_number)
        });
        let index = scoped.next().map(|(index, _)| index);
        if pending.len() + usize::from(index.is_some()) > 1 || scoped.next().is_some() {
            return Err(invalid_state(
                "Competing scheduled skips require explicit replacement ordering",
            ));
        }
        if let Some(index) = index {
            let id = self.scoped_combat_skips[index].id;
            if self.scoped_combat_skips[index].scope == TurnSkipScope::ThisTurn {
                self.scoped_combat_skips.remove(index);
            }
            return Ok(Some(id));
        }
        let Some(id) = pending.first().map(|entry| entry.id) else {
            return Ok(None);
        };
        self.boundary_skips.consume(id, player, boundary)?;
        Ok(Some(id))
    }
    fn consume_skip_for(&mut self, owner: SeatId) -> Result<Option<u64>, Error> {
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
    fn reversal_count(&self) -> u64 {
        self.reversals
    }
    fn bind_normal_boundary(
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
    fn prepare_extra(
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
    fn commit_extra(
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
    fn schedule_skip(
        &mut self,
        player: SeatId,
        count: u32,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<TurnSkip, Error> {
        validate_skip_request(player, count, None, is_live)?;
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
    fn reverse(&mut self) -> Result<Direction, Error> {
        self.reversals = super::increment(self.reversals, "Turn reversal count exhausted")?;
        Ok(self.direction())
    }
    fn direction(&self) -> Direction {
        if self.reversals % 2 == 0 {
            Direction::Forward
        } else {
            Direction::Reverse
        }
    }
    fn advance(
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
    fn immediate_next_live(
        &self,
        normal: SeatId,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Option<SeatId> {
        let player = self.extra.last().map_or(normal, |entry| entry.player);
        (is_live(player) && !self.skips.contains_key(&player)).then_some(player)
    }
    fn validate(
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
            validate_skip_record(
                skip.id,
                self.next_skip,
                player,
                skip.remaining,
                None,
                &known,
                &mut skip_ids,
            )?;
        }
        self.boundary_skips.validate(&known)?;
        let mut scoped_ids = BTreeSet::new();
        for entry in &self.scoped_combat_skips {
            validate_skip_record(
                entry.id,
                self.next_scoped_skip,
                entry.player,
                1,
                entry.source.as_ref(),
                &known,
                &mut scoped_ids,
            )?;
        }
        Ok(())
    }
}

pub fn source_is_well_formed(source: &TurnGrantSource) -> bool {
    source.stack.0 > 0 && source.instruction.children().len() <= MAX_CHILD_DEPTH
}

fn validate_skip_request(
    player: SeatId,
    count: u32,
    source: Option<&TurnGrantSource>,
    is_live: impl Fn(SeatId) -> bool,
) -> Result<(), Error> {
    if !is_live(player) || count == 0 {
        return Err(invalid_state(
            "Skip grant requires a live player and positive count",
        ));
    }
    if source.is_some_and(|grant| !source_is_well_formed(grant)) {
        return Err(invalid_state("Skip grant source is malformed"));
    }
    Ok(())
}

fn validate_skip_record(
    id: u64,
    next_id: u64,
    player: SeatId,
    remaining: u32,
    source: Option<&TurnGrantSource>,
    known: impl Fn(SeatId) -> bool,
    seen: &mut BTreeSet<u64>,
) -> Result<(), Error> {
    if !known(player)
        || id == 0
        || id > next_id
        || remaining == 0
        || !seen.insert(id)
        || source.is_some_and(|grant| !source_is_well_formed(grant))
    {
        return Err(invalid_state(
            "Saved skip grant lost its owner, identity, source, or count",
        ));
    }
    Ok(())
}

pub fn validate_boundary_skip_entry(
    entry: &BoundarySkipEntry,
    seen_ids: &mut BTreeSet<u64>,
) -> Result<(), Error> {
    if entry.id == 0
        || entry.remaining == 0
        || !seen_ids.insert(entry.id)
        || entry
            .source
            .as_ref()
            .is_some_and(|grant| !source_is_well_formed(grant))
    {
        return Err(invalid_state(
            "Pending boundary skip queue contains an invalid, malformed, or duplicate grant",
        ));
    }
    Ok(())
}

pub use np_game_types::turn::SkippableBoundary;

/// Distinguishes `turn_boundary_skip` and `turn_start_skip` replacement
/// continuations for explicit `replacement.order` routing.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnSkipResumeKind {
    TurnBoundarySkip,
    TurnStartSkip,
}

impl TurnSkipResumeKind {
    pub fn tag(self) -> &'static str {
        match self {
            Self::TurnBoundarySkip => "turn_boundary_skip",
            Self::TurnStartSkip => "turn_start_skip",
        }
    }

    pub fn for_boundary(boundary: SkippableBoundary) -> Self {
        match boundary {
            SkippableBoundary::NextTurn => Self::TurnStartSkip,
            SkippableBoundary::UntapStep
            | SkippableBoundary::UpkeepStep
            | SkippableBoundary::DrawStep
            | SkippableBoundary::CombatPhase => Self::TurnBoundarySkip,
        }
    }
}


pub trait BoundarySkipEntryExt: Sized {
    fn resume_kind(&self) -> TurnSkipResumeKind;
    fn consume_one(&mut self) -> Result<bool, Error>;
}

impl BoundarySkipEntryExt for BoundarySkipEntry {
    fn resume_kind(&self) -> TurnSkipResumeKind {
        TurnSkipResumeKind::for_boundary(self.boundary)
    }
    fn consume_one(&mut self) -> Result<bool, Error> {
        self.remaining = self
            .remaining
            .checked_sub(1)
            .ok_or_else(|| invalid_state("Boundary skip entry is already exhausted"))?;
        Ok(self.remaining == 0)
    }
}


pub trait BoundarySkipQueueExt: Sized {
    fn entries(&self) -> &[BoundarySkipEntry];
    fn is_empty(&self) -> bool;
    fn is_pristine(&self) -> bool;
    fn schedule(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        count: u32,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error>;
    fn pending_for(
        &self,
        player: SeatId,
        boundary: SkippableBoundary,
    ) -> Vec<&BoundarySkipEntry>;
    fn has_competing_choices(&self, player: SeatId, boundary: SkippableBoundary) -> bool;
    fn consume(
        &mut self,
        id: u64,
        player: SeatId,
        boundary: SkippableBoundary,
    ) -> Result<BoundarySkipEntry, Error>;
    fn retire_owner(&mut self, owner: SeatId) -> Vec<u64>;
    fn validate(&self, known: impl Fn(SeatId) -> bool) -> Result<(), Error>;
}

impl BoundarySkipQueueExt for BoundarySkipQueue {
    fn entries(&self) -> &[BoundarySkipEntry] {
        &self.entries
    }
    fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }
    fn is_pristine(&self) -> bool {
        self.next_id == 0 && self.entries.is_empty()
    }
    fn schedule(
        &mut self,
        player: SeatId,
        boundary: SkippableBoundary,
        count: u32,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error> {
        validate_skip_request(player, count, source.as_ref(), is_live)?;
        let id = super::increment(self.next_id, "Boundary skip identity exhausted")?;
        self.next_id = id;
        self.entries.push(BoundarySkipEntry {
            id,
            player,
            boundary,
            remaining: count,
            source,
        });
        Ok(id)
    }
    fn pending_for(
        &self,
        player: SeatId,
        boundary: SkippableBoundary,
    ) -> Vec<&BoundarySkipEntry> {
        self.entries
            .iter()
            .filter(|entry| entry.player == player && entry.boundary == boundary && entry.remaining > 0)
            .collect()
    }
    fn has_competing_choices(&self, player: SeatId, boundary: SkippableBoundary) -> bool {
        self.pending_for(player, boundary).len() > 1
    }
    fn consume(
        &mut self,
        id: u64,
        player: SeatId,
        boundary: SkippableBoundary,
    ) -> Result<BoundarySkipEntry, Error> {
        let index = self
            .entries
            .iter()
            .position(|entry| {
                entry.id == id && entry.player == player && entry.boundary == boundary
            })
            .ok_or_else(|| invalid_state("Requested boundary skip entry is absent"))?;
        let snapshot = self.entries[index].clone();
        if self.entries[index].consume_one()? {
            self.entries.remove(index);
        }
        Ok(snapshot)
    }
    fn retire_owner(&mut self, owner: SeatId) -> Vec<u64> {
        let mut retired = Vec::new();
        self.entries.retain(|entry| {
            if entry.player == owner {
                retired.push(entry.id);
                false
            } else {
                true
            }
        });
        retired
    }
    fn validate(&self, known: impl Fn(SeatId) -> bool) -> Result<(), Error> {
        let mut seen = BTreeSet::new();
        let mut prev_id = 0_u64;
        for entry in &self.entries {
            validate_skip_record(
                entry.id,
                self.next_id,
                entry.player,
                entry.remaining,
                entry.source.as_ref(),
                &known,
                &mut seen,
            )?;
            if entry.id <= prev_id {
                return Err(invalid_state(
                    "Saved boundary skip queue changed its grant order",
                ));
            }
            prev_id = entry.id;
        }
        Ok(())
    }
}

pub fn validate_optional_untap_entries(
    actor: SeatId,
    entries: &[OptionalUntapSource],
) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for entry in entries {
        if entry.controller != actor || !seen.insert(entry.object) {
            return Err(invalid_state(
                "Optional untap plan repeats an object or names another controller",
            ));
        }
    }
    Ok(())
}

/// Tracks a tapped permanent whose controller may choose whether to untap it
/// during the untap step (e.g. Manor Gargoyle, Basalt Monolith, Seedborn Muse).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalUntapSource {
    pub object: ObjectRef,
    pub controller: SeatId,
    pub stays_tapped: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ability: Option<crate::game::artifacts::AbilityId>,
}

/// Collected optional-untap decisions for one untap step occurrence.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalUntapPlan {
    pub actor: SeatId,
    pub step_occurrence: u64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub decisions: Vec<OptionalUntapSource>,
}

impl OptionalUntapPlan {
    pub fn new(actor: SeatId, step_occurrence: u64) -> Self {
        Self {
            actor,
            step_occurrence,
            decisions: Vec::new(),
        }
    }

    pub fn record(&mut self, choice: OptionalUntapSource) -> Result<(), Error> {
        if self.step_occurrence == 0 {
            return Err(invalid_state(
                "Optional untap plan requires a nonzero step occurrence",
            ));
        }
        if choice.controller != self.actor {
            return Err(invalid_state(
                "Optional untap decision belongs to another controller",
            ));
        }
        if self
            .decisions
            .iter()
            .any(|existing| existing.object == choice.object)
        {
            return Err(invalid_state(
                "Optional untap plan repeats the same permanent",
            ));
        }
        self.decisions.push(choice);
        Ok(())
    }

    pub fn stays_tapped(&self, object: ObjectRef) -> bool {
        self.decisions
            .iter()
            .any(|entry| entry.object == object && entry.stays_tapped)
    }

    pub fn filter_untapping(&self, candidates: impl IntoIterator<Item = ObjectRef>) -> Vec<ObjectRef> {
        candidates
            .into_iter()
            .filter(|&object| !self.stays_tapped(object))
            .collect()
    }

    pub fn validate(&self, expected_actor: SeatId, expected_step_occurrence: u64) -> Result<(), Error> {
        if self.step_occurrence == 0
            || expected_step_occurrence == 0
            || self.actor != expected_actor
            || self.step_occurrence != expected_step_occurrence
        {
            return Err(invalid_state(
                "Optional untap plan differs from the active untap step",
            ));
        }
        validate_optional_untap_entries(self.actor, &self.decisions)
    }
}


pub trait DelayedCleanupKindTurnAgendaExt: Sized {
    fn fires_at_step(self, step: super::Step) -> bool;
}

impl DelayedCleanupKindTurnAgendaExt for DelayedCleanupKind {
    fn fires_at_step(self, step: super::Step) -> bool {
        use super::Step;
        match self {
            Self::DashReturnToHand
            | Self::BlitzSacrifice
            | Self::WarpExile
            | Self::TokenSacrificeAtEndStep
            | Self::TokenExileAtEndStep => matches!(step, Step::End),
            Self::TokenExileAtEndOfCombat | Self::TokenSacrificeAtEndOfCombat => {
                matches!(step, Step::EndCombat)
            }
        }
    }
}


pub trait ScheduledEndCleanupQueueExt: Sized {
    fn entries(&self) -> &[ScheduledEndCleanupEntry];
    fn is_empty(&self) -> bool;
    fn is_pristine(&self) -> bool;
    fn schedule(
        &mut self,
        object: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: DelayedCleanupKind,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error>;
    fn drain_due_for_step(
        &mut self,
        step: super::Step,
        turn: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Vec<ScheduledEndCleanupEntry>;
    fn retire_owner(&mut self, owner: SeatId) -> Vec<u64>;
    fn validate(&self, known: impl Fn(SeatId) -> bool) -> Result<(), Error>;
}

impl ScheduledEndCleanupQueueExt for ScheduledEndCleanupQueue {
    fn entries(&self) -> &[ScheduledEndCleanupEntry] {
        &self.entries
    }
    fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }
    fn is_pristine(&self) -> bool {
        self.next_id == 0 && self.entries.is_empty()
    }
    fn schedule(
        &mut self,
        object: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: DelayedCleanupKind,
        source: Option<TurnGrantSource>,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Result<u64, Error> {
        if !is_live(controller) || due_turn == 0 {
            return Err(invalid_state(
                "Scheduled cleanup requires a live controller and nonzero turn",
            ));
        }
        if source.as_ref().is_some_and(|grant| !source_is_well_formed(grant)) {
            return Err(invalid_state("Scheduled cleanup source is malformed"));
        }
        let id = super::increment(self.next_id, "Scheduled cleanup identity exhausted")?;
        self.next_id = id;
        self.entries.push(ScheduledEndCleanupEntry {
            id,
            object,
            controller,
            due_turn,
            kind,
            source,
        });
        Ok(id)
    }
    fn drain_due_for_step(
        &mut self,
        step: super::Step,
        turn: u64,
        is_live: impl Fn(SeatId) -> bool,
    ) -> Vec<ScheduledEndCleanupEntry> {
        let mut due = Vec::new();
        let mut remaining = Vec::with_capacity(self.entries.len());
        for entry in self.entries.drain(..) {
            if !is_live(entry.controller) {
                continue;
            }
            if entry.due_turn <= turn && entry.kind.fires_at_step(step) {
                due.push(entry);
            } else {
                remaining.push(entry);
            }
        }
        self.entries = remaining;
        due
    }
    fn retire_owner(&mut self, owner: SeatId) -> Vec<u64> {
        let mut retired = Vec::new();
        self.entries.retain(|entry| {
            if entry.controller == owner {
                retired.push(entry.id);
                false
            } else {
                true
            }
        });
        retired
    }
    fn validate(&self, known: impl Fn(SeatId) -> bool) -> Result<(), Error> {
        let mut seen = BTreeSet::new();
        let mut prev_id = 0_u64;
        for entry in &self.entries {
            if entry.id == 0
                || entry.id > self.next_id
                || entry.id <= prev_id
                || !seen.insert(entry.id)
                || entry.due_turn == 0
                || !known(entry.controller)
                || entry
                    .source
                    .as_ref()
                    .is_some_and(|grant| !source_is_well_formed(grant))
            {
                return Err(invalid_state(
                    "Saved scheduled cleanup queue lost identity, order, turn, or controller",
                ));
            }
            prev_id = entry.id;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
    fn scoped_combat_skip_binds_only_the_recipients_next_actual_turn() {
        use crate::game::artifacts::instruction::TurnSkipScope;
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let combat = SkippableBoundary::CombatPhase;
        let id = agenda
            .schedule_scoped_combat_skip(b, TurnSkipScope::AllOfNextTurn, 1, Some(source(3)), |_| true)
            .unwrap();
        agenda.note_turn_began(a, 2);
        assert_eq!(agenda.consume_scheduled_boundary_skip(a, combat, 2).unwrap(), None);
        agenda.note_turn_began(b, 3);
        for _ in 0..2 {
            assert_eq!(agenda.consume_scheduled_boundary_skip(b, combat, 3).unwrap(), Some(id));
        }
        agenda.note_turn_began(b, 4);
        assert_eq!(agenda.consume_scheduled_boundary_skip(b, combat, 4).unwrap(), None);
    }

    #[test]
    fn competing_boundary_skips_leave_both_grants_pending() {
        let a = SeatId(0);
        let mut agenda = TurnAgenda::from_ordinary(a, 1, EventId(1), EventId(2)).unwrap();
        let draw = SkippableBoundary::DrawStep;
        for id in 3..=4 {
            agenda.schedule_boundary_skip(a, draw, 1, Some(source(id)), |_| true).unwrap();
        }
        let before = agenda.clone();
        assert!(agenda.consume_scheduled_boundary_skip(a, draw, 1).is_err());
        assert_eq!(agenda, before);
    }

    #[test]
    fn boundary_skip_queue_tracks_competing_skips_and_optional_untaps() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut queue = BoundarySkipQueue::default();
        let first = queue
            .schedule(a, SkippableBoundary::DrawStep, 2, Some(source(1)), |_| true)
            .unwrap();
        let second = queue
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        queue
            .schedule(b, SkippableBoundary::NextTurn, 1, None, |_| true)
            .unwrap();
        assert!(queue.has_competing_choices(a, SkippableBoundary::DrawStep));
        assert_eq!(
            TurnSkipResumeKind::for_boundary(SkippableBoundary::DrawStep).tag(),
            "turn_boundary_skip"
        );
        assert_eq!(
            TurnSkipResumeKind::for_boundary(SkippableBoundary::NextTurn).tag(),
            "turn_start_skip"
        );
        assert_eq!(
            SkippableBoundary::CombatPhase.skip_target_step(),
            Some(super::super::Step::PostcombatMain)
        );
        assert!(SkippableBoundary::CombatPhase.matches_step(super::super::Step::DeclareAttackers));
        assert_eq!(SkippableBoundary::NextTurn.skip_target_step(), None);

        let consumed = queue.consume(second, a, SkippableBoundary::DrawStep).unwrap();
        assert_eq!(consumed.id, second);
        assert!(!queue.has_competing_choices(a, SkippableBoundary::DrawStep));
        queue.consume(first, a, SkippableBoundary::DrawStep).unwrap();
        assert_eq!(queue.pending_for(a, SkippableBoundary::DrawStep).len(), 1);
        assert_eq!(queue.retire_owner(b).len(), 1);
        queue.validate(|_| true).unwrap();

        let obj_keep = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 0,
        };
        let obj_untap = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 0,
        };
        let mut plan = OptionalUntapPlan::new(a, 5);
        plan.record(OptionalUntapSource {
            object: obj_keep,
            controller: a,
            stays_tapped: true,
            ability: None,
        })
        .unwrap();
        assert!(
            plan.record(OptionalUntapSource {
                object: obj_keep,
                controller: a,
                stays_tapped: false,
                ability: None,
            })
            .is_err()
        );
        assert_eq!(plan.filter_untapping([obj_keep, obj_untap]), vec![obj_untap]);
        plan.validate(a, 5).unwrap();
        assert!(plan.validate(b, 5).is_err());
        assert!(plan.validate(a, 0).is_err());
        assert!(
            OptionalUntapPlan::default()
                .record(OptionalUntapSource {
                    object: obj_untap,
                    controller: SeatId(0),
                    stays_tapped: false,
                    ability: None,
                })
                .is_err()
        );

        let queue_json = serde_json::to_value(&queue).unwrap();
        assert_eq!(
            serde_json::from_value::<BoundarySkipQueue>(queue_json).unwrap(),
            queue
        );
        let empty_queue = BoundarySkipQueue::default();
        assert!(empty_queue.is_pristine());
        assert_eq!(serde_json::to_value(&empty_queue).unwrap(), serde_json::json!({}));
        let mut competing = BoundarySkipQueue::default();
        competing
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        competing
            .schedule(a, SkippableBoundary::DrawStep, 1, None, |_| true)
            .unwrap();
        let mut reordered = competing.clone();
        reordered.entries.swap(0, 1);
        assert!(reordered.validate(|_| true).is_err());
        assert!(
            super::super::turn::resolve_step_skip(
                super::super::Step::Draw,
                competing.entries(),
                a,
            )
            .is_err()
        );
        let mut zero_remaining = queue.clone();
        zero_remaining.entries[0].remaining = 0;
        assert!(zero_remaining.validate(|_| true).is_err());
        assert!(
            serde_json::from_value::<BoundarySkipQueue>(serde_json::json!({
                "entries": [{
                    "id": 1,
                    "player": 0,
                    "boundary": "draw_step",
                    "remaining": 1
                }]
            }))
            .unwrap()
            .validate(|_| true)
            .is_err()
        );
        assert!(
            super::super::turn::resolve_step_skip(
                super::super::Step::Draw,
                &zero_remaining.entries,
                a,
            )
            .is_err()
        );

        let plan_json = serde_json::to_value(&plan).unwrap();
        assert_eq!(
            serde_json::from_value::<OptionalUntapPlan>(plan_json).unwrap(),
            plan
        );
        assert!(serde_json::from_str::<OptionalUntapPlan>("{}").is_err());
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

    #[test]
    fn scheduled_cleanup_queue_drains_by_step_and_retires_departed_seats() {
        use crate::game::state::ObjectId;
        let [a, b] = [SeatId(0), SeatId(1)];
        let obj = |id| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let mut queue = ScheduledEndCleanupQueue::default();
        assert!(queue.is_pristine());
        let combat_tok = queue
            .schedule(
                obj(1),
                a,
                2,
                DelayedCleanupKind::TokenExileAtEndOfCombat,
                None,
                |_| true,
            )
            .unwrap();
        let dash = queue
            .schedule(
                obj(2),
                a,
                2,
                DelayedCleanupKind::DashReturnToHand,
                Some(source(1)),
                |_| true,
            )
            .unwrap();
        let departed = queue
            .schedule(obj(3), b, 2, DelayedCleanupKind::BlitzSacrifice, None, |_| {
                true
            })
            .unwrap();
        assert!(queue.validate(|_| true).is_ok());
        assert_eq!(queue.retire_owner(b), vec![departed]);
        let combat_due = queue.drain_due_for_step(super::super::Step::EndCombat, 2, |_| true);
        assert_eq!(combat_due.len(), 1);
        assert_eq!(combat_due[0].id, combat_tok);
        let end_due = queue.drain_due_for_step(super::super::Step::End, 2, |_| true);
        assert_eq!(end_due.len(), 1);
        assert_eq!(end_due[0].id, dash);
        assert!(queue.is_empty());
        assert!(!queue.is_pristine());
    }
}
