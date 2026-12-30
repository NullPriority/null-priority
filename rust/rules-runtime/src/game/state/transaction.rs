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
        artifacts::ManaColor,
        events::{self, EventKind},
        rules_profile::RulesProfile,
        state::{
            ExileLink, ExileLinkLifetime, FixtureCard, GoadDesignation, GoadExpiry, ObjectKind,
            PlayerCounterName, SeatId, SiegeMode, Zone,
        },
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

    #[test]
    fn rollback_and_commit_preserve_all_extended_state_fields() {
        let mut state = match_state(62, 3);
        state.config.rules_profile = RulesProfile::for_catalog_schema(6);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let hand_card = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let perm = state
            .move_object(hand_card, Zone::Battlefield, Some(alice))
            .unwrap();
        let top = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let exiled = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: bob,
                    controller: bob,
                    zone: Zone::Exile,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        // Seed one journal entry so `events::journal` owns a heap allocation before staging.
        events::emit(
            &mut state,
            EventKind::CardDrawn {
                seat: alice,
                facts: None,
            },
        )
        .unwrap();
        let before = serde_json::to_vec(&state).unwrap();
        let allocation = events::journal(&state).as_ptr();

        let mutate = |staged: &mut super::State| {
            staged.install_entry_color(perm, ManaColor::Green).unwrap();
            staged.install_entry_creature_type(perm, "Elf").unwrap();
            staged.install_entry_player(perm, carol).unwrap();
            staged.install_entry_opponent(perm, bob).unwrap();
            staged.install_entry_siege_mode(perm, SiegeMode::Dragons).unwrap();
            for name in ["lore", "finality", "stun", "defense", "shield", "oil", "time", "level"] {
                staged.add_counters(perm, name, 1).unwrap();
            }
            staged
                .add_player_counters(alice, &PlayerCounterName::poison(), 2)
                .unwrap();
            staged
                .add_player_counters(alice, &PlayerCounterName::energy(), 3)
                .unwrap();
            staged
                .add_player_counters(alice, &PlayerCounterName::rad(), 1)
                .unwrap();
            let reveal_event = events::emit(
                staged,
                EventKind::LibraryTopRevealed {
                    owner: alice,
                    object: top,
                    definition: "fixture-definition".into(),
                },
            )
            .unwrap();
            staged
                .reveal_exact_library_top(alice, top, reveal_event)
                .unwrap();
            staged.object_mut(perm).unwrap().goad_designations.push(GoadDesignation {
                goader: bob,
                expiry: GoadExpiry::NextTurn { turns_begun: 1 },
                created: reveal_event,
            });
            staged.exile_links.push(ExileLink {
                source: perm,
                subject: exiled,
                arrival_event: reveal_event,
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            });
        };

        // Rollback path: drop without commit.
        {
            let mut tx = state.stage_transaction();
            mutate(tx.state_mut());
            assert!(tx.state_mut().has_entry_designation(perm));
            assert!(tx.state_mut().is_goaded_by(perm, bob));
            assert!(tx.state_mut().library_top_is_revealed(top));
            assert_eq!(tx.state_mut().exile_links.len(), 1);
            assert_eq!(tx.state_mut().player_rad(alice).unwrap(), 1);
        }
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        assert!(std::ptr::eq(allocation, events::journal(&state).as_ptr()));

        // Commit path: persist every extended field and keep the journal allocation.
        {
            let mut tx = state.stage_transaction();
            mutate(tx.state_mut());
            tx.commit();
        }
        assert!(std::ptr::eq(allocation, events::journal(&state).as_ptr()));
        assert_eq!(state.chosen_color(perm), Some(ManaColor::Green));
        assert_eq!(state.chosen_creature_type(perm), Some("Elf"));
        assert_eq!(state.chosen_player(perm), Some(carol));
        assert_eq!(state.chosen_opponent(perm), Some(bob));
        assert_eq!(state.chosen_siege_mode(perm), Some(SiegeMode::Dragons));
        assert!(state.is_goaded_by(perm, bob));
        assert!(state.has_lore_counter(perm));
        assert!(state.has_shield_counter(perm));
        assert!(state.has_level_counter(perm));
        assert_eq!(state.player_poison(alice).unwrap(), 2);
        assert_eq!(state.player_energy(alice).unwrap(), 3);
        assert_eq!(state.player_rad(alice).unwrap(), 1);
        assert!(state.library_top_is_revealed(top));
        assert_eq!(state.exile_links.len(), 1);
    }
}
