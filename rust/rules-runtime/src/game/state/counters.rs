//! Check exact counter transitions before applying the whole final batch.

use std::collections::{BTreeMap, BTreeSet};

use super::{Card, CounterTimestampSemantics, ObjectRef, State, StateError, Zone};
use crate::game::{
    artifacts::CounterKind,
    events::{CounterAmountUpdate, counter_name},
};

struct CounterLane {
    amount: u32,
    last_placement: Option<usize>,
}

impl State {
    pub(super) fn supports_counter_kind(&self, counter: CounterKind) -> bool {
        match counter {
            CounterKind::PlusOnePlusOne
            | CounterKind::MinusOneMinusOne
            | CounterKind::Page
            | CounterKind::Stun
            | CounterKind::Loyalty
            | CounterKind::Lore
            | CounterKind::Charge
            | CounterKind::Fate
            | CounterKind::Oil
            | CounterKind::Time
            | CounterKind::Finality
            | CounterKind::Quest
            | CounterKind::Age
            | CounterKind::Verse
            | CounterKind::Storage
            | CounterKind::Ice
            | CounterKind::Blaze
            | CounterKind::Spore
            | CounterKind::Level
            | CounterKind::Defense => true,
            CounterKind::Shield => {
                self.rules_profile().edition() == super::RulesEdition::StateAuthority
            }
            CounterKind::Keyword(_) => {
                self.rules_profile().edition() == super::RulesEdition::StateAuthority
                    || self.rules_profile().state_modes().counter_timestamps
                        == CounterTimestampSemantics::KeywordOnly
            }
        }
    }

    pub fn counter_timestamp(
        &self,
        object: ObjectRef,
        counter: CounterKind,
    ) -> Result<Option<u64>, StateError> {
        Ok(self
            .object(object)?
            .counter_timestamps
            .get(counter_name(counter))
            .copied())
    }

    pub fn counter_count(&self, object: ObjectRef, name: &str) -> Result<u32, StateError> {
        let canonical = canonical_counter_name(name);
        if canonical.is_empty() {
            return Err(StateError::InvalidMutation("counter name is empty"));
        }
        Ok(self
            .object(object)?
            .counters
            .get(&canonical)
            .copied()
            .unwrap_or(0))
    }

    pub fn counter_kind_count(
        &self,
        object: ObjectRef,
        counter: CounterKind,
    ) -> Result<u32, StateError> {
        Ok(self
            .object(object)?
            .counters
            .get(counter_name(counter))
            .copied()
            .unwrap_or(0))
    }

    pub fn has_counter(&self, object: ObjectRef, name: &str) -> bool {
        self.counter_count(object, name)
            .is_ok_and(|count| count > 0)
    }

    pub fn has_stun_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "stun")
    }

    pub fn has_finality_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "finality")
    }

    pub fn has_shield_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "shield")
    }

    pub fn has_age_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "age")
    }

    pub fn has_plus_one_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "+1/+1")
    }

    pub fn has_minus_one_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "-1/-1")
    }

    pub fn has_time_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "time")
    }

    pub fn has_lore_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "lore")
    }

    pub fn has_loyalty_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "loyalty")
    }

    pub fn has_charge_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "charge")
    }

    pub fn has_fate_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "fate")
    }

    pub fn has_oil_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "oil")
    }

    /// Remove every counter and its timestamp from a present battlefield permanent
    /// (e.g., Oblivion Stone / Vampire Hexmage / reset effects), returning the removed counts.
    pub(crate) fn remove_all_counters(
        &mut self,
        object: ObjectRef,
    ) -> Result<BTreeMap<String, u32>, StateError> {
        let card = self.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "counter subject is not a present permanent",
            ));
        }
        let card = self.object_mut(object).expect("checked counter subject");
        card.counter_timestamps.clear();
        Ok(std::mem::take(&mut card.counters))
    }

    /// Remove up to `max_amount` counters of the given name from a present battlefield
    /// permanent, keeping the existing timestamp if counters remain.
    pub(crate) fn remove_counters_of_name(
        &mut self,
        object: ObjectRef,
        name: &str,
        max_amount: u32,
    ) -> Result<u32, StateError> {
        let canonical = canonical_counter_name(name);
        if canonical.is_empty() {
            return Err(StateError::InvalidMutation("counter name is empty"));
        }
        let card = self.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "counter subject is not a present permanent",
            ));
        }
        let before = card.counters.get(&canonical).copied().unwrap_or(0);
        let removed = before.min(max_amount);
        if removed == 0 {
            return Ok(0);
        }
        let after = before - removed;
        let card = self.object_mut(object).expect("checked counter subject");
        if after == 0 {
            card.counters.remove(&canonical);
            card.counter_timestamps.remove(&canonical);
        } else {
            card.counters.insert(canonical, after);
        }
        Ok(removed)
    }

    /// Atomically move `amount` counters of `name` from `source` to `destination`
    /// (both must be present battlefield permanents), preserving timestamp semantics.
    pub(crate) fn move_counters(
        &mut self,
        source: ObjectRef,
        destination: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError> {
        let canonical = canonical_counter_name(name);
        if canonical.is_empty() {
            return Err(StateError::InvalidMutation("counter name is empty"));
        }
        let src = self.object(source)?;
        let dst = self.object(destination)?;
        if src.zone != Zone::Battlefield
            || src.phased_out
            || dst.zone != Zone::Battlefield
            || dst.phased_out
        {
            return Err(StateError::InvalidMutation(
                "counter transfer subjects must be present permanents",
            ));
        }
        if amount == 0 {
            return Ok(0);
        }
        if let Some(kind) = CounterKind::for_name(&canonical) {
            if !self.supports_counter_kind(kind) {
                return Err(StateError::Unsupported(
                    "this counter has no owner under the current rules profile",
                ));
            }
            let src_before = self
                .object(source)?
                .counters
                .get(counter_name(kind))
                .copied()
                .unwrap_or(0);
            if src_before < amount {
                return Err(StateError::InvalidMutation(
                    "insufficient counters to move",
                ));
            }
            if source == destination {
                let mid = src_before - amount;
                self.commit_ordered_counter_amounts(&[
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: src_before,
                        after: mid,
                    },
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: mid,
                        after: src_before,
                    },
                ])?;
            } else {
                let dst_before = self
                    .object(destination)?
                    .counters
                    .get(counter_name(kind))
                    .copied()
                    .unwrap_or(0);
                let dst_after = dst_before
                    .checked_add(amount)
                    .ok_or(StateError::Limit("counters"))?;
                self.commit_counter_amounts(&[
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: src_before,
                        after: src_before - amount,
                    },
                    CounterAmountUpdate {
                        object: destination,
                        counter: kind,
                        before: dst_before,
                        after: dst_after,
                    },
                ])?;
            }
            return Ok(amount);
        }
        Err(StateError::Unsupported(
            "this counter has no native transfer owner",
        ))
    }

    /// Atomically move every counter from `source` to `destination`
    /// (both must be present battlefield permanents), returning the moved counts.
    pub(crate) fn move_all_counters(
        &mut self,
        source: ObjectRef,
        destination: ObjectRef,
    ) -> Result<BTreeMap<String, u32>, StateError> {
        let src = self.object(source)?;
        let dst = self.object(destination)?;
        if src.zone != Zone::Battlefield
            || src.phased_out
            || dst.zone != Zone::Battlefield
            || dst.phased_out
        {
            return Err(StateError::InvalidMutation(
                "counter transfer subjects must be present permanents",
            ));
        }
        let snapshot = src.counters.clone();
        if snapshot.is_empty() {
            return Ok(BTreeMap::new());
        }
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        let mut stamped_keys = Vec::new();
        for (name, &amount) in &snapshot {
            if amount == 0 {
                return Err(StateError::InvalidSnapshot("zero counter count on source"));
            }
            let kind = CounterKind::for_name(name).ok_or(StateError::Unsupported(
                "this counter has no native transfer owner",
            ))?;
            if !self.supports_counter_kind(kind) {
                return Err(StateError::Unsupported(
                    "this counter has no owner under the current rules profile",
                ));
            }
            if source != destination {
                dst.counters
                    .get(name)
                    .copied()
                    .unwrap_or(0)
                    .checked_add(amount)
                    .ok_or(StateError::Limit("counters"))?;
            }
            if stamps_counter(semantics, kind) {
                stamped_keys.push(name.clone());
            }
        }
        self.check_zone_timestamps(stamped_keys.len())?;
        let mut stamps = BTreeMap::new();
        for name in stamped_keys {
            let stamp = self.next_timestamp().expect("reserved counter timestamp");
            stamps.insert(name, stamp);
        }
        if source == destination {
            let card = self.object_mut(source).expect("checked counter subject");
            for (name, stamp) in stamps {
                card.counter_timestamps.insert(name, stamp);
            }
            return Ok(snapshot);
        }
        let src = self.object_mut(source).expect("checked counter source");
        src.counters.clear();
        src.counter_timestamps.clear();
        let dst = self
            .object_mut(destination)
            .expect("checked counter destination");
        for (name, amount) in &snapshot {
            let next = dst.counters.get(name).copied().unwrap_or(0) + *amount;
            dst.counters.insert(name.clone(), next);
            if let Some(&stamp) = stamps.get(name) {
                dst.counter_timestamps.insert(name.clone(), stamp);
            }
        }
        Ok(snapshot)
    }

    pub(crate) fn commit_counter_amounts(
        &mut self,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError> {
        let mut seen = BTreeSet::new();
        for update in updates {
            if !seen.insert((update.object, counter_name(update.counter))) {
                return Err(StateError::InvalidMutation(
                    "counter batch repeats a final subject and kind",
                ));
            }
        }
        self.commit_ordered_counter_amounts(updates)
    }

    /// Commit each checked amount transition in causal order. A placement
    /// followed by partial removal can refresh a surviving counter's stamp.
    pub(crate) fn commit_ordered_counter_amounts(
        &mut self,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError> {
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        let mut lanes: BTreeMap<_, CounterLane> = BTreeMap::new();
        for (index, update) in updates.iter().enumerate() {
            let subject = self.object(update.object)?;
            let name = counter_name(update.counter);
            if !self.supports_counter_kind(update.counter) {
                return Err(StateError::Unsupported(
                    "this counter has no owner under the current rules profile",
                ));
            }
            if subject.zone != Zone::Battlefield || subject.phased_out {
                return Err(StateError::InvalidMutation(
                    "counter subject is not a present permanent",
                ));
            }
            let lane = (update.object, name);
            let initial = subject.counters.get(name).copied().unwrap_or(0);
            if lanes.get(&lane).map_or(initial, |lane| lane.amount) != update.before {
                return Err(StateError::InvalidMutation(
                    "counter amount changed before commit",
                ));
            }
            if update.before == update.after {
                continue;
            }
            let lane = lanes.entry(lane).or_insert(CounterLane {
                amount: initial,
                last_placement: None,
            });
            lane.amount = update.after;
            if update.after == 0 {
                lane.last_placement = None;
            } else if update.after > update.before && stamps_counter(semantics, update.counter) {
                lane.last_placement = Some(index);
            }
        }

        let mut ordered: Vec<_> = lanes
            .iter()
            .filter_map(|(&key, lane)| lane.last_placement.map(|index| (index, key)))
            .collect();
        ordered.sort_unstable_by_key(|&(index, _)| index);
        self.check_zone_timestamps(ordered.len())?;
        let stamps: BTreeMap<_, _> = ordered
            .into_iter()
            .map(|(_, key)| {
                (
                    key,
                    self.next_timestamp().expect("reserved counter timestamp"),
                )
            })
            .collect();

        for ((object, name), lane) in lanes {
            let card = self.object_mut(object).expect("checked counter subject");
            if lane.amount == 0 {
                card.counters.remove(name);
                card.counter_timestamps.remove(name);
            } else {
                card.counters.insert(name.into(), lane.amount);
                if let Some(&stamp) = stamps.get(&(object, name)) {
                    card.counter_timestamps.insert(name.into(), stamp);
                }
            }
        }
        Ok(())
    }

    pub(super) fn validate_permanent_counter_timestamps(
        &self,
        card: &Card,
    ) -> Result<(), StateError> {
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        if !card.counter_timestamps.is_empty()
            && (card.zone != Zone::Battlefield
                || card.counter_timestamps.iter().any(|(name, stamp)| {
                    let allowed = semantics == CounterTimestampSemantics::AllCounters
                        || CounterKind::for_name(name)
                            .is_some_and(|kind| stamps_counter(semantics, kind));
                    !allowed
                        || *stamp == 0
                        || *stamp > self.timestamp
                        || !card.counters.contains_key(name)
                }))
        {
            return Err(StateError::InvalidSnapshot(
                "invalid permanent counter timestamp",
            ));
        }
        Ok(())
    }
}

fn canonical_counter_name(name: &str) -> String {
    name.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

fn stamps_counter(semantics: CounterTimestampSemantics, counter: CounterKind) -> bool {
    match semantics {
        CounterTimestampSemantics::Unstamped => false,
        CounterTimestampSemantics::KeywordOnly => matches!(counter, CounterKind::Keyword(_)),
        CounterTimestampSemantics::AllCounters => true,
    }
}
