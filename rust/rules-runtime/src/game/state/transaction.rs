//! Stage an ordinary state transaction without cloning its append-only history.

use super::State;
use crate::game::events::TransactionJournal;

/// The authoritative journal allocation belongs to the guard's staged state
/// until commit. The guard retains the prior game for rollback.
pub(in crate::game) struct StateTransaction<'a> {
    committed: &'a mut State,
    staged: Option<State>,
    detached: Option<TransactionJournal>,
    prefix_len: usize,
}

impl State {
    pub(in crate::game) fn stage_transaction(&mut self) -> StateTransaction<'_> {
        let mut transaction = StateTransaction::detach(self);

        // Install the guard before cloning. If cloning unwinds, Drop finds
        // the history in detached. Otherwise exactly the original allocation
        // is installed in the staged State before rules can observe it.
        transaction.staged = Some(transaction.committed.clone());
        let journal = transaction.detached.take().expect("history was detached");
        transaction
            .state_mut()
            .events
            .install_transaction_journal(journal);
        transaction
    }
}

impl<'a> StateTransaction<'a> {
    fn detach(committed: &'a mut State) -> Self {
        let journal = committed.events.take_transaction_journal();
        Self {
            committed,
            staged: None,
            prefix_len: journal.len(),
            detached: Some(journal),
        }
    }

    pub(in crate::game) fn state_mut(&mut self) -> &mut State {
        self.staged.as_mut().expect("game transaction was staged")
    }

    pub(in crate::game) fn commit(mut self) {
        // The old State here has an empty journal. Taking staged also tells
        // Drop there is no transaction left to roll back.
        *self.committed = self.staged.take().expect("game transaction was staged");
    }
}

impl Drop for StateTransaction<'_> {
    fn drop(&mut self) {
        let journal = self.detached.take().or_else(|| {
            self.staged
                .as_mut()
                .map(|state| state.events.take_transaction_journal())
        });
        if let Some(mut journal) = journal {
            journal.truncate(self.prefix_len);
            self.committed.events.install_transaction_journal(journal);
        }
    }
}

#[cfg(test)]
mod tests {
    use std::panic::{AssertUnwindSafe, catch_unwind};

    use super::{super::tests::match_state, StateTransaction};
    use crate::game::{
        events::{self, EventKind},
        state::SeatId,
    };

    #[test]
    fn unwind_before_clone_restores_transaction_journal_allocation() {
        let mut state = match_state(61, 2);
        let seat = SeatId(0);
        events::emit(&mut state, EventKind::CardDrawn { seat, facts: None }).unwrap();
        let before = serde_json::to_vec(&state).unwrap();
        let allocation = events::journal(&state).as_ptr();

        let raised = catch_unwind(AssertUnwindSafe(|| {
            let detached = StateTransaction::detach(&mut state);
            assert!(events::journal(detached.committed).is_empty());
            panic!("pre-clone unwind witness");
        }));

        assert_eq!(
            raised.unwrap_err().downcast_ref::<&str>(),
            Some(&"pre-clone unwind witness")
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        assert!(std::ptr::eq(allocation, events::journal(&state).as_ptr()));
    }
}
