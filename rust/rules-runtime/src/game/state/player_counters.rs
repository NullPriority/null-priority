//! Ordered and atomic resource mutations for public player counters.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{CounterTimestampSemantics, Player, SeatId, State, StateError};

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct PlayerCounterName(String);

impl PlayerCounterName {
    pub const POISON: &'static str = "poison";
    pub const ENERGY: &'static str = "energy";
    pub const EXPERIENCE: &'static str = "experience";
    pub const RAD: &'static str = "rad";
    pub const TICKET: &'static str = "ticket";
    pub const ACORN: &'static str = "acorn";

    pub fn new(name: &str) -> Result<Self, StateError> {
        let name = name
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        if name.is_empty() || name.chars().any(char::is_control) {
            return Err(StateError::InvalidMutation("counter name is invalid"));
        }
        Ok(Self(name))
    }

    pub fn poison() -> Self {
        Self(Self::POISON.to_owned())
    }

    pub fn energy() -> Self {
        Self(Self::ENERGY.to_owned())
    }

    pub fn experience() -> Self {
        Self(Self::EXPERIENCE.to_owned())
    }

    pub fn rad() -> Self {
        Self(Self::RAD.to_owned())
    }

    pub fn ticket() -> Self {
        Self(Self::TICKET.to_owned())
    }

    pub fn acorn() -> Self {
        Self(Self::ACORN.to_owned())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }

    pub fn is_dedicated_field(&self) -> bool {
        matches!(self.0.as_str(), Self::POISON | Self::ENERGY)
    }

    pub fn is_known_player_counter(&self) -> bool {
        matches!(
            self.0.as_str(),
            Self::POISON | Self::ENERGY | Self::EXPERIENCE | Self::RAD | Self::TICKET | Self::ACORN
        )
    }

    /// CR 704.5c: A player with ten or more poison counters loses the game.
    pub fn is_lethal_at_ten(&self) -> bool {
        self.0 == Self::POISON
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
            PlayerCounterName::POISON => self.poison,
            PlayerCounterName::ENERGY => self.energy,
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

    pub fn player_counter_by_name(&self, seat: SeatId, name: &str) -> Result<u32, StateError> {
        let counter = PlayerCounterName::new(name)?;
        self.player_counter(seat, &counter)
    }

    pub fn player_poison(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.poison)
    }

    pub fn player_energy(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.energy)
    }

    pub fn player_experience(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::experience())
    }

    pub fn player_rad(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::rad())
    }

    pub fn player_tickets(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::ticket())
    }

    pub fn player_acorns(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::acorn())
    }

    /// Return all nonzero counters on `seat`, including dedicated `poison` and `energy` fields.
    pub fn all_player_counters(
        &self,
        seat: SeatId,
    ) -> Result<BTreeMap<PlayerCounterName, u32>, StateError> {
        let player = self.player(seat)?;
        let mut counts = player.player_counters.clone();
        if player.poison > 0 {
            counts.insert(PlayerCounterName::poison(), player.poison);
        }
        if player.energy > 0 {
            counts.insert(PlayerCounterName::energy(), player.energy);
        }
        Ok(counts)
    }

    pub(crate) fn add_player_counters(
        &mut self,
        seat: SeatId,
        name: &PlayerCounterName,
        amount: u32,
    ) -> Result<u32, StateError> {
        let before = self.player_counter(seat, name)?;
        let after = before
            .checked_add(amount)
            .ok_or(StateError::Limit("player counters"))?;
        self.commit_player_counter_transitions(&[PlayerCounterTransition {
            seat,
            counter: name.clone(),
            before,
            after,
        }])?;
        Ok(after)
    }

    pub(crate) fn remove_player_counters(
        &mut self,
        seat: SeatId,
        name: &PlayerCounterName,
        max_amount: u32,
    ) -> Result<u32, StateError> {
        self.require_live_seat(seat, "player counter owner is out of the game")?;
        let before = self.player_counter(seat, name)?;
        let removed = before.min(max_amount);
        if removed == 0 {
            return Ok(0);
        }
        self.commit_player_counter_transitions(&[PlayerCounterTransition {
            seat,
            counter: name.clone(),
            before,
            after: before - removed,
        }])?;
        Ok(removed)
    }

    pub(crate) fn remove_all_player_counters(
        &mut self,
        seat: SeatId,
    ) -> Result<BTreeMap<PlayerCounterName, u32>, StateError> {
        self.require_live_seat(seat, "player counter owner is out of the game")?;
        let current = self.all_player_counters(seat)?;
        if current.is_empty() {
            return Ok(current);
        }
        let transitions = current
            .iter()
            .map(|(counter, &before)| PlayerCounterTransition {
                seat,
                counter: counter.clone(),
                before,
                after: 0,
            })
            .collect::<Vec<_>>();
        self.commit_player_counter_transitions(&transitions)?;
        Ok(current)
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
            let player = self.require_live_seat(
                change.seat,
                "player counter transition is stale or its subject left",
            )?;
            let key = (change.seat, &change.counter);
            if amounts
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
                PlayerCounterName::POISON => player.poison = amount,
                PlayerCounterName::ENERGY => player.energy = amount,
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
            let bad_count = player.player_counters.iter().any(|(name, amount)| {
                *amount == 0
                    || name.is_dedicated_field()
                    || name.as_str().is_empty()
                    || name.as_str().trim() != name.as_str()
                    || name.as_str().chars().any(char::is_control)
                    || name.as_str().to_lowercase() != name.as_str()
            });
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
