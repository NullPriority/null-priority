//! Ordered and atomic resource mutations for public player counters.

use crate::ext_prelude::*;
pub use np_game_state::player_counters::{PlayerCounterTransition};

use std::collections::BTreeMap;

use super::{CounterTimestampSemantics, Player, SeatId, State, StateError};

pub use np_game_types::counter::PlayerCounterName;

pub trait PlayerCountersExt: Sized {
    fn counter(&self, name: &PlayerCounterName) -> u32;
}

impl PlayerCountersExt for Player {
    fn counter(&self, name: &PlayerCounterName) -> u32 {
        match name.as_str() {
            PlayerCounterName::POISON => self.poison,
            PlayerCounterName::ENERGY => self.energy,
            _ => self.player_counters.get(name).copied().unwrap_or(0),
        }
    }
}

pub trait StatePlayerCountersExt: Sized {
    fn player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<u32, StateError>;
    fn player_counter_timestamp(&self, seat: SeatId, name: &PlayerCounterName) -> Result<Option<u64>, StateError>;
    fn player_counter_by_name(&self, seat: SeatId, name: &str) -> Result<u32, StateError>;
    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_energy(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_rad(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_tickets(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_acorns(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_velocity(&self, seat: SeatId) -> Result<u32, StateError>;
    fn has_player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<bool, StateError>;
    fn player_counter_total(&self, seat: SeatId) -> Result<u64, StateError>;
    fn has_lethal_poison(&self, seat: SeatId) -> Result<bool, StateError>;
    fn lethal_poison_seats(&self) -> Vec<SeatId>;
    fn all_player_counters(&self, seat: SeatId) -> Result<BTreeMap<PlayerCounterName, u32>, StateError>;
    fn add_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, amount: u32) -> Result<u32, StateError>;
    fn remove_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, max_amount: u32) -> Result<u32, StateError>;
    fn set_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, target: u32) -> Result<u32, StateError>;
    fn remove_all_player_counters(&mut self, seat: SeatId) -> Result<BTreeMap<PlayerCounterName, u32>, StateError>;
    fn commit_player_counter_transitions(&mut self, changes: &[PlayerCounterTransition]) -> Result<(), StateError>;
    fn validate_player_counters(&self) -> Result<(), StateError>;
}

impl StatePlayerCountersExt for State {
    fn player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<u32, StateError> {
        Ok(self.player(seat)?.counter(name))
    }
    fn player_counter_timestamp(&self, seat: SeatId, name: &PlayerCounterName) -> Result<Option<u64>, StateError> {
        Ok(self.player(seat)?.counter_timestamps.get(name).copied())
    }
    fn player_counter_by_name(&self, seat: SeatId, name: &str) -> Result<u32, StateError> {
        let counter = PlayerCounterName::new(name)?;
        self.player_counter(seat, &counter)
    }
    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.poison)
    }
    fn player_energy(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.energy)
    }
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::experience())
    }
    fn player_rad(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::rad())
    }
    fn player_tickets(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::ticket())
    }
    fn player_acorns(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::acorn())
    }
    fn player_velocity(&self, seat: SeatId) -> Result<u32, StateError> {
        self.player_counter(seat, &PlayerCounterName::velocity())
    }
    fn has_player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<bool, StateError> {
        Ok(self.player_counter(seat, name)? > 0)
    }
    fn player_counter_total(&self, seat: SeatId) -> Result<u64, StateError> {
        let player = self.player(seat)?;
        let mut total = u64::from(player.poison)
            .checked_add(u64::from(player.energy))
            .ok_or(StateError::Limit("player counters"))?;
        for &amount in player.player_counters.values() {
            total = total
                .checked_add(u64::from(amount))
                .ok_or(StateError::Limit("player counters"))?;
        }
        Ok(total)
    }
    fn has_lethal_poison(&self, seat: SeatId) -> Result<bool, StateError> {
        let player = self.player(seat)?;
        Ok(PlayerCounterName::is_lethal_poison(
            player.poison,
            self.config.poison_to_lose,
        ))
    }
    fn lethal_poison_seats(&self) -> Vec<SeatId> {
        let threshold = self.config.poison_to_lose;
        self.players()
            .iter()
            .filter(|player| {
                player.in_game && PlayerCounterName::is_lethal_poison(player.poison, threshold)
            })
            .map(|player| player.id)
            .collect()
    }
    fn all_player_counters(&self, seat: SeatId) -> Result<BTreeMap<PlayerCounterName, u32>, StateError> {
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
    fn add_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, amount: u32) -> Result<u32, StateError> {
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
    fn remove_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, max_amount: u32) -> Result<u32, StateError> {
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
    fn set_player_counters(&mut self, seat: SeatId, name: &PlayerCounterName, target: u32) -> Result<u32, StateError> {
        self.require_live_seat(seat, "player counter owner is out of the game")?;
        let before = self.player_counter(seat, name)?;
        self.commit_player_counter_transitions(&[PlayerCounterTransition {
            seat,
            counter: name.clone(),
            before,
            after: target,
        }])?;
        Ok(before)
    }
    fn remove_all_player_counters(&mut self, seat: SeatId) -> Result<BTreeMap<PlayerCounterName, u32>, StateError> {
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
    fn commit_player_counter_transitions(&mut self, changes: &[PlayerCounterTransition]) -> Result<(), StateError> {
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
                return Err(StateError::InvalidMutation("player counter transition is stale or its subject left"));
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
    fn validate_player_counters(&self) -> Result<(), StateError> {
        let has_timestamps = self.rules_profile().state_modes().counter_timestamps
            == CounterTimestampSemantics::AllCounters;
        for player in self.players() {
            let bad_count = player.player_counters.iter().any(|(name, amount)| {
                *amount == 0
                    || name.is_dedicated_field()
                    || !PlayerCounterName::is_valid_canonical_name(name.as_str())
            });
            let bad_stamp = player.counter_timestamps.iter().any(|(name, stamp)| {
                !has_timestamps
                    || *stamp == 0
                    || *stamp > self.timestamp
                    || !PlayerCounterName::is_valid_canonical_name(name.as_str())
                    || player.counter(name) == 0
            });
            if bad_count || bad_stamp {
                return Err(StateError::InvalidSnapshot("invalid player counter amount or timestamp"));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn player_counters_support_checked_add_remove_remove_all_and_serde() {
        let mut state = super::super::tests::match_state(601, 2);
        let alice = SeatId(0);

        let poison = PlayerCounterName::poison();
        let energy = PlayerCounterName::energy();
        let exp = PlayerCounterName::experience();
        let rad = PlayerCounterName::rad();
        let ticket = PlayerCounterName::ticket();
        let acorn = PlayerCounterName::acorn();
        let velocity = PlayerCounterName::velocity();

        for name in [&poison, &energy, &exp, &rad, &ticket, &acorn, &velocity] {
            assert!(name.is_known_player_counter());
            assert!(PlayerCounterName::is_valid_canonical_name(name.as_str()));
            let json = serde_json::to_string(name).unwrap();
            let round: PlayerCounterName = serde_json::from_str(&json).unwrap();
            assert_eq!(&round, name);
        }
        assert!(!PlayerCounterName::is_valid_canonical_name("foo  bar"));
        assert!(!PlayerCounterName::is_valid_canonical_name("Poison"));
        assert!(poison.is_lethal_at_ten());
        assert!(!energy.is_lethal_at_ten());
        assert!(!PlayerCounterName::is_lethal_poison(9, PlayerCounterName::POISON_LETHAL_THRESHOLD));
        assert!(PlayerCounterName::is_lethal_poison(10, PlayerCounterName::POISON_LETHAL_THRESHOLD));
        assert!(!PlayerCounterName::is_lethal_poison(10, 0));
        assert!(PlayerCounterName::new("  ").is_err());

        assert_eq!(state.add_player_counters(alice, &poison, 3).unwrap(), 3);
        assert_eq!(state.add_player_counters(alice, &energy, 5).unwrap(), 5);
        assert_eq!(state.add_player_counters(alice, &exp, 2).unwrap(), 2);
        assert_eq!(state.add_player_counters(alice, &rad, 4).unwrap(), 4);
        assert_eq!(state.add_player_counters(alice, &ticket, 1).unwrap(), 1);
        assert_eq!(state.add_player_counters(alice, &acorn, 2).unwrap(), 2);
        assert_eq!(state.add_player_counters(alice, &velocity, 3).unwrap(), 3);
        assert_eq!(state.player_poison(alice).unwrap(), 3);
        assert_eq!(state.player_energy(alice).unwrap(), 5);
        assert_eq!(state.player_experience(alice).unwrap(), 2);
        assert_eq!(state.player_rad(alice).unwrap(), 4);
        assert_eq!(state.player_tickets(alice).unwrap(), 1);
        assert_eq!(state.player_acorns(alice).unwrap(), 2);
        assert_eq!(state.player_velocity(alice).unwrap(), 3);
        assert!(state.has_player_counter(alice, &velocity).unwrap());
        assert_eq!(state.player_counter_total(alice).unwrap(), 20);
        assert!(!state.has_lethal_poison(alice).unwrap());
        assert!(state.lethal_poison_seats().is_empty());
        assert!(state.add_player_counters(alice, &rad, u32::MAX).is_err());
        state.validate_player_counters().unwrap();

        assert_eq!(state.set_player_counters(alice, &poison, 10).unwrap(), 3);
        assert!(state.has_lethal_poison(alice).unwrap());
        assert_eq!(state.lethal_poison_seats(), vec![alice]);
        assert_eq!(state.set_player_counters(alice, &poison, 3).unwrap(), 10);
        assert!(!state.has_lethal_poison(alice).unwrap());

        assert_eq!(state.remove_player_counters(alice, &energy, 2).unwrap(), 2);
        assert_eq!(state.player_energy(alice).unwrap(), 3);
        assert_eq!(state.remove_player_counters(alice, &rad, 99).unwrap(), 4);
        assert_eq!(state.player_rad(alice).unwrap(), 0);
        assert_eq!(state.all_player_counters(alice).unwrap().len(), 6);

        let cleared = state.remove_all_player_counters(alice).unwrap();
        assert_eq!(cleared.get(&poison).copied(), Some(3));
        assert_eq!(cleared.get(&energy).copied(), Some(3));
        assert_eq!(cleared.get(&exp).copied(), Some(2));
        assert_eq!(cleared.get(&ticket).copied(), Some(1));
        assert_eq!(cleared.get(&acorn).copied(), Some(2));
        assert_eq!(cleared.get(&velocity).copied(), Some(3));
        assert!(state.all_player_counters(alice).unwrap().is_empty());
        state.validate_player_counters().unwrap();

        // Non-canonical JSON fails closed.
        assert!(serde_json::from_str::<PlayerCounterName>("\"Poison\"").is_err());
    }
}
