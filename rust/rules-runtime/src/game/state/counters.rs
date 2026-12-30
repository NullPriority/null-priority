//! Check exact counter transitions before applying the whole final batch.

use std::collections::BTreeSet;

use super::{State, StateError, Zone};
use crate::game::events::{CounterAmountUpdate, counter_name};

impl State {
    pub(crate) fn commit_counter_amounts(
        &mut self,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError> {
        let mut seen = BTreeSet::new();
        for update in updates {
            let subject = self.object(update.object)?;
            let name = counter_name(update.counter);
            if subject.zone != Zone::Battlefield || subject.phased_out {
                return Err(StateError::InvalidMutation(
                    "counter subject is not a present permanent",
                ));
            }
            if !seen.insert((update.object, name)) {
                return Err(StateError::InvalidMutation(
                    "counter batch repeats a final subject and kind",
                ));
            }
            if subject.counters.get(name).copied().unwrap_or(0) != update.before {
                return Err(StateError::InvalidMutation(
                    "counter amount changed before commit",
                ));
            }
        }
        for update in updates
            .iter()
            .filter(|update| update.before != update.after)
        {
            let name = counter_name(update.counter);
            let counters = &mut self
                .object_mut(update.object)
                .expect("checked counter subject")
                .counters;
            if update.after == 0 {
                counters.remove(name);
            } else {
                counters.insert(name.into(), update.after);
            }
        }
        Ok(())
    }
}
