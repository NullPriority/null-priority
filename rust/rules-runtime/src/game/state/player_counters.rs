//! Ordered and atomic resource mutations for public player counters.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{CounterTimestampSemantics, Player, SeatId, State, StateError};

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct PlayerCounterName(String);

impl PlayerCounterName {
    pub fn new(name: &str) -> Result<Self, StateError> {
        let name = name
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        if name.is_empty() {
            return Err(StateError::InvalidMutation("counter name is empty"));
        }
        Ok(Self(name))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl TryFrom<String> for PlayerCounterName {
    type Error = StateError;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let name = Self::new(&value)?;
        if name.0 != value {
            return Err(StateError::InvalidSnapshot(
                "player counter name is not canonical",
            ));
        }
        Ok(name)
    }
}

impl From<PlayerCounterName> for String {
    fn from(value: PlayerCounterName) -> Self {
        value.0
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PlayerCounterTransition {
    pub seat: SeatId,
    pub counter: PlayerCounterName,
    pub before: u32,
    pub after: u32,
}

impl Player {
    fn counter(&self, name: &PlayerCounterName) -> u32 {
        match name.as_str() {
            "poison" => self.poison,
            "energy" => self.energy,
            _ => self.player_counters.get(name).copied().unwrap_or(0),
        }
    }
}

impl State {
    pub fn player_counter(
        &self,
        seat: SeatId,
        name: &PlayerCounterName,
    ) -> Result<u32, StateError> {
        Ok(self.player(seat)?.counter(name))
    }

    pub fn player_counter_timestamp(
        &self,
        seat: SeatId,
        name: &PlayerCounterName,
    ) -> Result<Option<u64>, StateError> {
        Ok(self.player(seat)?.counter_timestamps.get(name).copied())
    }

    /// The effect/event owner has applied placement/removal eligibility and
    /// replacement order. State rechecks every actual ordered amount, reserves
    /// all surviving placement stamps, then commits the exact final values.
    pub(crate) fn commit_player_counter_transitions(
        &mut self,
        changes: &[PlayerCounterTransition],
    ) -> Result<(), StateError> {
        let has_timestamps = self.rules_profile().state_modes().counter_timestamps
            == CounterTimestampSemantics::AllCounters;
        let mut amounts = BTreeMap::new();
        let mut newest = BTreeMap::new();
        for (index, change) in changes.iter().enumerate() {
            let player = self.player(change.seat)?;
            let key = (change.seat, &change.counter);
            if !player.in_game
                || amounts
                    .get(&key)
                    .copied()
                    .unwrap_or_else(|| player.counter(&change.counter))
                    != change.before
            {
                return Err(StateError::InvalidMutation(
                    "player counter transition is stale or its subject left",
                ));
            }
            amounts.insert(key, change.after);
            if change.after == 0 {
                newest.remove(&key);
            } else if has_timestamps && change.after > change.before {
                newest.insert(key, index);
            }
        }

        let mut clock_order = newest
            .iter()
            .map(|(&key, &index)| (index, key))
            .collect::<Vec<_>>();
        clock_order.sort_unstable_by_key(|(index, _)| *index);
        let count = u64::try_from(clock_order.len())
            .map_err(|_| StateError::Limit("counter timestamps"))?;
        let final_clock = self
            .timestamp
            .checked_add(count)
            .ok_or(StateError::Limit("counter timestamps"))?;
        let stamps: BTreeMap<_, _> = clock_order
            .into_iter()
            .enumerate()
            .map(|(index, (_, key))| (key, self.timestamp + index as u64 + 1))
            .collect();

        for ((seat, name), amount) in amounts {
            let player = self
                .player_mut(seat)
                .expect("preflighted player counter owner");
            match name.as_str() {
                "poison" => player.poison = amount,
                "energy" => player.energy = amount,
                _ if amount == 0 => {
                    player.player_counters.remove(name);
                }
                _ => {
                    player.player_counters.insert(name.clone(), amount);
                }
            }
            if amount == 0 {
                player.counter_timestamps.remove(name);
            } else if let Some(&stamp) = stamps.get(&(seat, name)) {
                player.counter_timestamps.insert(name.clone(), stamp);
            }
        }
        self.timestamp = final_clock;
        Ok(())
    }

    pub(super) fn validate_player_counters(&self) -> Result<(), StateError> {
        let has_timestamps = self.rules_profile().state_modes().counter_timestamps
            == CounterTimestampSemantics::AllCounters;
        for player in self.players() {
            let bad_count = player
                .player_counters
                .iter()
                .any(|(name, amount)| *amount == 0 || matches!(name.as_str(), "poison" | "energy"));
            let bad_stamp = player.counter_timestamps.iter().any(|(name, stamp)| {
                !has_timestamps
                    || *stamp == 0
                    || *stamp > self.timestamp
                    || player.counter(name) == 0
            });
            if bad_count || bad_stamp {
                return Err(StateError::InvalidSnapshot(
                    "invalid player counter amount or timestamp",
                ));
            }
        }
        Ok(())
    }
}
