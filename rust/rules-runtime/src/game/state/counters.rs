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
            CounterKind::PlusOnePlusOne | CounterKind::Page => true,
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

fn stamps_counter(semantics: CounterTimestampSemantics, counter: CounterKind) -> bool {
    match semantics {
        CounterTimestampSemantics::Unstamped => false,
        CounterTimestampSemantics::KeywordOnly => matches!(counter, CounterKind::Keyword(_)),
        CounterTimestampSemantics::AllCounters => true,
    }
}
