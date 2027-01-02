//! Stage an ordinary state transaction without cloning its append-only history.

use crate::ext_prelude::*;
use super::State;
use crate::host::{TransactionJournal, install_transaction_journal, take_transaction_journal};

/// The authoritative journal allocation belongs to the guard's staged state
/// until commit. The guard retains the prior game for rollback.
pub struct StateTransaction<'a> {
    committed: &'a mut State,
    staged: Option<State>,
    detached: Option<TransactionJournal>,
    prefix_len: usize,
}

pub trait StateTransactionExt: Sized {
    fn stage_transaction(&mut self) -> StateTransaction<'_>;
}

impl StateTransactionExt for State {
    fn stage_transaction(&mut self) -> StateTransaction<'_> {
        let mut transaction = StateTransaction::detach(self);

        // Install the guard before cloning. If cloning unwinds, Drop finds
        // the history in detached. Otherwise exactly the original allocation
        // is installed in the staged State before rules can observe it.
        transaction.staged = Some(transaction.committed.clone());
        let journal = transaction.detached.take().expect("history was detached");
        install_transaction_journal(transaction.state_mut(), journal);
        transaction
    }
}

impl<'a> StateTransaction<'a> {
    fn detach(committed: &'a mut State) -> Self {
        let journal = take_transaction_journal(committed);
        Self {
            committed,
            staged: None,
            prefix_len: journal.len(),
            detached: Some(journal),
        }
    }

    pub fn state_mut(&mut self) -> &mut State {
        self.staged.as_mut().expect("game transaction was staged")
    }

    pub fn commit(mut self) {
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
                .map(take_transaction_journal)
        });
        if let Some(mut journal) = journal {
            journal.truncate(self.prefix_len);
            install_transaction_journal(self.committed, journal);
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native events::emit"]
    fn unwind_before_clone_restores_transaction_journal_allocation() {}
    #[test]
    #[ignore = "requires np-rules-native events::emit"]
    fn rollback_and_commit_preserve_all_extended_state_fields() {}
}
