//! Committed Goad designations on the current permanent incarnation.

use crate::ext_prelude::*;
pub use np_game_state::goad::{GoadExpiry, GoadDesignation};

use serde::{Deserialize, Serialize};

use super::{ObjectRef, RulesEdition, SeatId, State, StateError, Zone};
use crate::host::{
    DepartedTurnBoundary, StateHost, event_at, event_tail as tail, event_time_turn_sequence,
};
use np_rules_state_data::events::{EventId, EventKind};

pub trait StateGoadPureExt: Sized {
    fn clear_goad_designations(&mut self, object: ObjectRef) -> Result<(), StateError>;
    fn is_goaded(&self, object: ObjectRef) -> bool;
    fn is_goaded_by(&self, object: ObjectRef, goader: SeatId) -> bool;
    fn is_goaded_by_multiple(&self, object: ObjectRef) -> bool;
    fn goad_designation_count(&self, object: ObjectRef) -> usize;
    fn goad_designations_for(&self, object: ObjectRef) -> &[GoadDesignation];
    fn goad_expiry_for(&self, object: ObjectRef, goader: SeatId) -> Option<GoadExpiry>;
    fn goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_;
    fn active_goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_;
    fn prepare_goad_designation(&self, object: ObjectRef, goader: SeatId, rest_of_game: bool) -> Result<Option<GoadExpiry>, StateError>;
    fn commit_goad_designation(&mut self, object: ObjectRef, designation: GoadDesignation) -> Result<(), StateError>;
    fn expire_goad_at_departed_turn(&mut self, boundary: DepartedTurnBoundary) -> Result<Vec<ObjectRef>, StateError>;
    fn has_goad_expiring_for(&self, owner: SeatId) -> bool;
    fn expire_goad_designations(&mut self, goader: SeatId, turns_begun: u64) -> Vec<ObjectRef>;
    fn goad_receipt_matches(&self, object: ObjectRef, designation: GoadDesignation) -> bool;
}

pub trait StateGoadExt: StateGoadPureExt {
    fn attached_goaders_with_read(
        _host: &impl StateHost,
        state: &State,
        catalog: &np_rules_state_data::artifacts::Catalog,
        card: &super::Card,
    ) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error>;
    fn attached_goaders(
        &self,
        host: &impl StateHost,
        catalog: &np_rules_state_data::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error>;
    fn is_goaded_including_attached(
        &self,
        host: &impl StateHost,
        catalog: &np_rules_state_data::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<bool, np_rules_state_data::wire::Error>;
    fn validate_goad_designations(&self, host: &impl StateHost, card: &super::Card) -> Result<(), StateError>;
    fn goad_expiry_is_current(&self, host: &impl StateHost, entry: GoadDesignation) -> bool;
}

impl StateGoadPureExt for State {
    fn clear_goad_designations(&mut self, object: ObjectRef) -> Result<(), StateError> {
        self.require_battlefield_object(object)?;
        self.object_mut(object)?.goad_designations.clear();
        Ok(())
    }
    fn is_goaded(&self, object: ObjectRef) -> bool {
        self.require_battlefield_object(object)
            .is_ok_and(|card| !card.goad_designations.is_empty())
    }
    fn is_goaded_by(&self, object: ObjectRef, goader: SeatId) -> bool {
        self.goad_expiry_for(object, goader).is_some()
    }
    fn is_goaded_by_multiple(&self, object: ObjectRef) -> bool {
        self.goad_designation_count(object) >= 2
    }
    fn goad_designation_count(&self, object: ObjectRef) -> usize {
        self.goad_designations_for(object).len()
    }
    fn goad_designations_for(&self, object: ObjectRef) -> &[GoadDesignation] {
        self.require_battlefield_object(object)
            .map_or(&[], |card| card.goad_designations.as_slice())
    }
    fn goad_expiry_for(&self, object: ObjectRef, goader: SeatId) -> Option<GoadExpiry> {
        let entries = self.goad_designations_for(object);
        let index = entries
            .binary_search_by_key(&goader, |entry| entry.goader)
            .ok()?;
        Some(entries[index].expiry)
    }
    fn goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_ {
        self.goad_designations_for(object)
            .iter()
            .map(|entry| entry.goader)
    }
    fn active_goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_ {
        self.goaders(object)
            .filter(|&seat| self.player(seat).is_ok_and(|player| player.in_game))
    }
    fn prepare_goad_designation(&self, object: ObjectRef, goader: SeatId, rest_of_game: bool) -> Result<Option<GoadExpiry>, StateError> {
        let card = self.require_present_permanent(
            object,
            "goad requires a present exact permanent and active goader",
        )?;
        let player = self.require_live_seat(
            goader,
            "goad requires a present exact permanent and active goader",
        )?;
        if self.rules_profile().edition() != RulesEdition::StateAuthority {
            return Err(StateError::InvalidMutation("goad requires a present exact permanent and active goader"));
        }
        let expiry = if rest_of_game {
            GoadExpiry::RestOfGame
        } else {
            GoadExpiry::NextTurn {
                turns_begun: player
                    .turns_begun
                    .checked_add(1)
                    .ok_or(StateError::Limit("goad expiration turn"))?,
            }
        };
        let already = card.goad_designations.iter().any(|entry| {
            entry.goader == goader
                && (entry.expiry == GoadExpiry::RestOfGame || entry.expiry == expiry)
        });
        Ok((!already).then_some(expiry))
    }
    fn commit_goad_designation(&mut self, object: ObjectRef, designation: GoadDesignation) -> Result<(), StateError> {
        if self.prepare_goad_designation(
            object,
            designation.goader,
            designation.expiry == GoadExpiry::RestOfGame,
        )? != Some(designation.expiry)
            || tail(self) != designation.created
            || !self.goad_receipt_matches(object, designation)
        {
            return Err(StateError::InvalidMutation("goad lacks its actual current designation event"));
        }
        let entries = &mut self.object_mut(object)?.goad_designations;
        match entries.binary_search_by_key(&designation.goader, |entry| entry.goader) {
            Ok(index) => entries[index] = designation,
            Err(index) => entries.insert(index, designation),
        }
        Ok(())
    }
    fn expire_goad_at_departed_turn(&mut self, boundary: DepartedTurnBoundary) -> Result<Vec<ObjectRef>, StateError> {
        let owner = boundary.owner();
        let player = self.player(owner)?;
        if player.in_game {
            return Err(StateError::InvalidMutation("departed goad expiry requires a departed seat"));
        }
        let due = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("departed goad expiry turn"))?;
        Ok(self.expire_goad_designations(owner, due))
    }
    fn has_goad_expiring_for(&self, owner: SeatId) -> bool {
        let Some(turns_begun) = self
            .player(owner)
            .ok()
            .and_then(|player| player.turns_begun.checked_add(1))
        else {
            return false;
        };
        self.battlefield().any(|card| {
            card.goad_designations
                .iter()
                .any(|entry| entry.goader == owner && entry.expiry.expired_at(turns_begun))
        })
    }
    fn expire_goad_designations(&mut self, goader: SeatId, turns_begun: u64) -> Vec<ObjectRef> {
        let affected = self
            .battlefield()
            .filter(|card| {
                card.goad_designations
                    .iter()
                    .any(|entry| entry.goader == goader && entry.expiry.expired_at(turns_begun))
            })
            .map(super::Card::reference)
            .collect::<Vec<_>>();
        for &object in &affected {
            self.object_mut(object)
                .expect("goad expiry matches the current incarnation")
                .goad_designations
                .retain(|entry| entry.goader != goader || !entry.expiry.expired_at(turns_begun));
        }
        affected
    }
    fn goad_receipt_matches(&self, object: ObjectRef, designation: GoadDesignation) -> bool {
        event_time_turn_sequence(self, designation.created).is_some_and(|turn_seq| {
            turn_seq > 0 && turn_seq <= self.turn_sequence()
        }) && matches!(
            event_at(self, designation.created).map(|event| &event.kind),
            Some(EventKind::PermanentGoaded { permanent, goader, expiry })
                if (*permanent, *goader, *expiry) == (object, designation.goader, designation.expiry)
        )
    }
}

impl StateGoadExt for State {
    fn attached_goaders_with_read(
        host: &impl StateHost,
        state: &State,
        catalog: &np_rules_state_data::artifacts::Catalog,
        card: &super::Card,
    ) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error> {
        host.attached_goaders(state, catalog, card.reference())
    }
    fn attached_goaders(
        &self,
        host: &impl StateHost,
        catalog: &np_rules_state_data::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error> {
        host.attached_goaders(self, catalog, object)
    }
    fn is_goaded_including_attached(
        &self,
        host: &impl StateHost,
        catalog: &np_rules_state_data::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<bool, np_rules_state_data::wire::Error> {
        if self.is_goaded(object) || !self.attached_goaders(host, catalog, object)?.is_empty() {
            return Ok(true);
        }
        Ok(host
            .current_characteristics(self, catalog, object)?
            .is_some_and(|facts| {
                facts.declaration_rules.contains(
                    &np_rules_state_data::combat::declaration_rules::DeclarationRestriction::GoadedWithoutGoader,
                )
            }))
    }
    fn validate_goad_designations(&self, host: &impl StateHost, card: &super::Card) -> Result<(), StateError> {
        if card.goad_designations.is_empty() {
            return Ok(());
        }
        if self.rules_profile().edition() != RulesEdition::StateAuthority
            || card.zone != Zone::Battlefield
            || card
                .goad_designations
                .windows(2)
                .any(|pair| pair[0].goader >= pair[1].goader)
            || card.goad_designations.iter().any(|&entry| {
                !self.goad_expiry_is_current(host, entry)
                    || !self.goad_receipt_matches(card.reference(), entry)
            })
        {
            return Err(StateError::InvalidSnapshot("invalid retained goad designation"));
        }
        Ok(())
    }
    fn goad_expiry_is_current(&self, host: &impl StateHost, entry: GoadDesignation) -> bool {
        let Ok(player) = self.player(entry.goader) else {
            return false;
        };
        match entry.expiry {
            GoadExpiry::NextTurn { turns_begun } => {
                player.turns_begun.checked_add(1) == Some(turns_begun)
                    && (player.in_game
                        || !host.has_departed_turn_visit_after(self, entry.goader, entry.created))
            }
            GoadExpiry::RestOfGame => true,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{FixtureCard, ObjectKind};

    fn permanent(state: &mut State, owner: SeatId) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn goad_expires_on_goaders_next_turn_and_preserves_rest_of_game_and_serde() {
        let mut state = super::super::tests::match_state(801, 3);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let creature = permanent(&mut state, carol);

        let d_alice = GoadDesignation {
            goader: alice,
            expiry: GoadExpiry::NextTurn { turns_begun: 1 },
            created: EventId(1),
        };
        let d_bob = GoadDesignation {
            goader: bob,
            expiry: GoadExpiry::RestOfGame,
            created: EventId(2),
        };
        for d in [d_alice, d_bob] {
            let json = serde_json::to_string(&d).unwrap();
            let round: GoadDesignation = serde_json::from_str(&json).unwrap();
            assert_eq!(round, d);
        }

        state
            .object_mut(creature)
            .unwrap()
            .goad_designations
            .extend([d_alice, d_bob]);
        assert!(state.is_goaded(creature));
        assert!(state.is_goaded_by(creature, alice));
        assert!(state.is_goaded_by(creature, bob));
        assert!(!state.is_goaded_by(creature, carol));
        assert!(state.has_goad_expiring_for(alice));
        assert!(!state.has_goad_expiring_for(bob));

        // Carol's turn does not expire Alice's goad.
        let expired_carol = state.begin_player_turn(carol).unwrap();
        assert!(expired_carol.is_empty());
        assert!(state.is_goaded_by(creature, alice));

        // Alice's next turn expires Alice's NextTurn goad but keeps Bob's RestOfGame.
        let expired_alice = state.begin_player_turn(alice).unwrap();
        assert_eq!(expired_alice, vec![creature]);
        assert!(!state.is_goaded_by(creature, alice));
        assert!(state.is_goaded_by(creature, bob));

        // Zone change clears remaining goad designations.
        let exiled = state.move_object(&crate::host::StubHost, creature, Zone::Exile, None).unwrap();
        assert!(!state.is_goaded(creature));
        assert!(!state.is_goaded(exiled));
    }

    #[test]
    fn multiplayer_goad_by_multiple_tracks_active_goaders_and_departed_expiry() {
        let mut state = super::super::tests::match_state(802, 4);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let dave = SeatId(3);
        let creature = permanent(&mut state, dave);

        state
            .object_mut(creature)
            .unwrap()
            .goad_designations
            .extend([
                GoadDesignation {
                    goader: alice,
                    expiry: GoadExpiry::NextTurn { turns_begun: 1 },
                    created: EventId(1),
                },
                GoadDesignation {
                    goader: bob,
                    expiry: GoadExpiry::NextTurn { turns_begun: 1 },
                    created: EventId(2),
                },
                GoadDesignation {
                    goader: carol,
                    expiry: GoadExpiry::RestOfGame,
                    created: EventId(3),
                },
            ]);
        assert!(state.is_goaded_by_multiple(creature));
        assert_eq!(state.goad_designation_count(creature), 3);
        assert_eq!(
            state.goaders(creature).collect::<Vec<_>>(),
            vec![alice, bob, carol]
        );
        assert_eq!(
            state.goad_expiry_for(creature, carol),
            Some(GoadExpiry::RestOfGame)
        );

        // Departing bob removes him from active_goaders while preserving the retained
        // designation until bob's departed turn boundary fires.
        state.player_mut(bob).unwrap().in_game = false;
        assert_eq!(
            state.active_goaders(creature).collect::<Vec<_>>(),
            vec![alice, carol]
        );
        assert!(state.is_goaded_by(creature, bob));
        assert!(state.has_goad_expiring_for(bob));

        // Alice's turn expires only alice's NextTurn goad.
        assert_eq!(state.begin_player_turn(alice).unwrap(), vec![creature]);
        assert!(state.is_goaded_by_multiple(creature));
        assert_eq!(
            state.goaders(creature).collect::<Vec<_>>(),
            vec![bob, carol]
        );

        // Expire bob's departed turn goad directly; carol's RestOfGame survives.
        assert_eq!(state.expire_goad_designations(bob, 1), vec![creature]);
        assert!(!state.is_goaded_by_multiple(creature));
        assert_eq!(state.goaders(creature).collect::<Vec<_>>(), vec![carol]);
    }

    #[test]
    #[ignore = "requires np-rules-native layers CharacteristicRead and game-catalog fixture_catalog_v6"]
    fn attached_goad_follows_aura_and_equipment_lifetime_and_phasing() {}
}
