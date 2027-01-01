//! Committed Goad designations on the current permanent incarnation.

use serde::{Deserialize, Serialize};

use super::{ObjectRef, RulesEdition, SeatId, State, StateError, Zone};
use crate::game::{
    events::{EventId, EventKind, event_at, event_time, tail},
    scheduler::{DepartedTurnBoundary, has_departed_turn_visit_after},
};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GoadExpiry {
    NextTurn { turns_begun: u64 },
    RestOfGame,
}

impl GoadExpiry {
    fn expired_at(self, turn: u64) -> bool {
        matches!(self, Self::NextTurn { turns_begun } if turns_begun <= turn)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GoadDesignation {
    pub goader: SeatId,
    pub expiry: GoadExpiry,
    pub created: EventId,
}

impl State {
    pub(crate) fn clear_goad_designations(&mut self, object: ObjectRef) -> Result<(), StateError> {
        self.require_battlefield_object(object)?;
        self.object_mut(object)?.goad_designations.clear();
        Ok(())
    }

    pub fn is_goaded(&self, object: ObjectRef) -> bool {
        self.require_battlefield_object(object)
            .is_ok_and(|card| !card.goad_designations.is_empty())
    }

    pub fn is_goaded_by(&self, object: ObjectRef, goader: SeatId) -> bool {
        self.goad_expiry_for(object, goader).is_some()
    }

    pub fn is_goaded_by_multiple(&self, object: ObjectRef) -> bool {
        self.goad_designation_count(object) >= 2
    }

    pub fn goad_designation_count(&self, object: ObjectRef) -> usize {
        self.goad_designations_for(object).len()
    }

    pub fn goad_designations_for(&self, object: ObjectRef) -> &[GoadDesignation] {
        self.require_battlefield_object(object)
            .map_or(&[], |card| card.goad_designations.as_slice())
    }

    pub fn goad_expiry_for(&self, object: ObjectRef, goader: SeatId) -> Option<GoadExpiry> {
        let entries = self.goad_designations_for(object);
        let index = entries
            .binary_search_by_key(&goader, |entry| entry.goader)
            .ok()?;
        Some(entries[index].expiry)
    }

    pub fn goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_ {
        self.goad_designations_for(object)
            .iter()
            .map(|entry| entry.goader)
    }

    /// Goaders who are still in the game (departed goaders keep their retained
    /// designation until their would-be next turn boundary expires it).
    pub fn active_goaders(&self, object: ObjectRef) -> impl Iterator<Item = SeatId> + '_ {
        self.goaders(object)
            .filter(|&seat| self.player(seat).is_ok_and(|player| player.in_game))
    }

    /// CR 701.38: Live players continuously goading `card` via attached,
    /// unphased, face-up battlefield Auras or Equipment with
    /// `AbilityKind::AttachedGoad`. Callers must ensure `card` is a creature.
    pub(crate) fn attached_goaders_with_read(
        read: &crate::game::layers::CharacteristicRead<'_>,
        card: &super::Card,
    ) -> Result<Vec<SeatId>, crate::game::wire::Error> {
        if card.zone != Zone::Battlefield || card.phased_out || card.attachments.is_empty() {
            return Ok(Vec::new());
        }
        let state = read.state();
        let mut goaders = std::collections::BTreeSet::new();
        for &att_ref in &card.attachments {
            let Ok(att_card) = state.object(att_ref) else {
                continue;
            };
            if att_card.zone != Zone::Battlefield
                || att_card.phased_out
                || att_card.face_down
                || att_card.attached_to != Some(super::AttachmentTarget::Object(card.reference()))
                || !state.player(att_card.controller).is_ok_and(|p| p.in_game)
            {
                continue;
            }
            let Some(active) = crate::game::layers::active_source_abilities(read, att_ref)? else {
                continue;
            };
            let matched = active.programs.iter().any(|ability| {
                let crate::game::artifacts::AbilityKind::AttachedGoad { source_subtype } =
                    &ability.kind
                else {
                    return false;
                };
                let expected = match source_subtype {
                    crate::game::artifacts::AttachedGoadSubtype::Aura => "aura",
                    crate::game::artifacts::AttachedGoadSubtype::Equipment => "equipment",
                };
                active
                    .registry_owner
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(expected))
            });
            if matched {
                goaders.insert(att_card.controller);
            }
        }
        Ok(goaders.into_iter().collect())
    }

    /// CR 701.38: Live players continuously goading `object` via attached
    /// Auras or Equipment with `AbilityKind::AttachedGoad`.
    pub fn attached_goaders(
        &self,
        catalog: &crate::game::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<Vec<SeatId>, crate::game::wire::Error> {
        let Ok(card) = self.require_battlefield_object(object) else {
            return Ok(Vec::new());
        };
        if card.phased_out || card.attachments.is_empty() {
            return Ok(Vec::new());
        }
        let read = crate::game::layers::CharacteristicRead::new(self, catalog);
        let is_creature = read
            .current(object)?
            .is_some_and(|facts| facts.has_type(crate::game::artifacts::CardType::Creature));
        if !is_creature {
            return Ok(Vec::new());
        }
        Self::attached_goaders_with_read(&read, card)
    }

    /// CR 701.38: Whether `object` is currently goaded by either an
    /// event-committed designation or a live attached Aura/Equipment.
    pub fn is_goaded_including_attached(
        &self,
        catalog: &crate::game::artifacts::Catalog,
        object: ObjectRef,
    ) -> Result<bool, crate::game::wire::Error> {
        if self.is_goaded(object) || !self.attached_goaders(catalog, object)?.is_empty() {
            return Ok(true);
        }
        Ok(crate::game::layers::current_characteristics(self, catalog, object)?
            .is_some_and(|facts| facts.declaration_rules.contains(
                &crate::game::combat::declaration_rules::DeclarationRestriction::GoadedWithoutGoader,
            )))
    }


    /// Return the new applicable lifetime, or None if the same goader's
    /// existing designation already supplies this full duration.
    pub(crate) fn prepare_goad_designation(
        &self,
        object: ObjectRef,
        goader: SeatId,
        rest_of_game: bool,
    ) -> Result<Option<GoadExpiry>, StateError> {
        let card = self.require_present_permanent(
            object,
            "goad requires a present exact permanent and active goader",
        )?;
        let player = self.require_live_seat(
            goader,
            "goad requires a present exact permanent and active goader",
        )?;
        if self.rules_profile().edition() != RulesEdition::StateAuthority {
            return Err(StateError::InvalidMutation(
                "goad requires a present exact permanent and active goader",
            ));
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

    pub(crate) fn commit_goad_designation(
        &mut self,
        object: ObjectRef,
        designation: GoadDesignation,
    ) -> Result<(), StateError> {
        if self.prepare_goad_designation(
            object,
            designation.goader,
            designation.expiry == GoadExpiry::RestOfGame,
        )? != Some(designation.expiry)
            || tail(self) != designation.created
            || !self.goad_receipt_matches(object, designation)
        {
            return Err(StateError::InvalidMutation(
                "goad lacks its actual current designation event",
            ));
        }
        let entries = &mut self.object_mut(object)?.goad_designations;
        match entries.binary_search_by_key(&designation.goader, |entry| entry.goader) {
            Ok(index) => entries[index] = designation,
            Err(index) => entries.insert(index, designation),
        }
        Ok(())
    }

    pub(crate) fn expire_goad_at_departed_turn(
        &mut self,
        boundary: DepartedTurnBoundary,
    ) -> Result<Vec<ObjectRef>, StateError> {
        boundary.validate(self).map_err(|_| {
            StateError::InvalidMutation("goad expiry has no departed turn boundary")
        })?;
        let owner = boundary.owner();
        let player = self.player(owner)?;
        if player.in_game {
            return Err(StateError::InvalidMutation(
                "departed goad expiry requires a departed seat",
            ));
        }
        let due = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("departed goad expiry turn"))?;
        Ok(self.expire_goad_designations(owner, due))
    }

    pub(crate) fn has_goad_expiring_for(&self, owner: SeatId) -> bool {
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

    pub(super) fn expire_goad_designations(
        &mut self,
        goader: SeatId,
        turns_begun: u64,
    ) -> Vec<ObjectRef> {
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

    pub(super) fn validate_goad_designations(&self, card: &super::Card) -> Result<(), StateError> {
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
                !self.goad_expiry_is_current(entry)
                    || !self.goad_receipt_matches(card.reference(), entry)
            })
        {
            return Err(StateError::InvalidSnapshot(
                "invalid retained goad designation",
            ));
        }
        Ok(())
    }

    fn goad_expiry_is_current(&self, entry: GoadDesignation) -> bool {
        let Ok(player) = self.player(entry.goader) else {
            return false;
        };
        match entry.expiry {
            GoadExpiry::NextTurn { turns_begun } => {
                player.turns_begun.checked_add(1) == Some(turns_begun)
                    && (player.in_game
                        || !has_departed_turn_visit_after(self, entry.goader, entry.created))
            }
            GoadExpiry::RestOfGame => true,
        }
    }

    fn goad_receipt_matches(&self, object: ObjectRef, designation: GoadDesignation) -> bool {
        event_time(self, designation.created).is_some_and(|time| {
            time.turn_sequence > 0 && time.turn_sequence <= self.turn_sequence()
        }) && matches!(
            event_at(self, designation.created).map(|event| &event.kind),
            Some(EventKind::PermanentGoaded { permanent, goader, expiry })
                if (*permanent, *goader, *expiry) == (object, designation.goader, designation.expiry)
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind};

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
        let exiled = state.move_object(creature, Zone::Exile, None).unwrap();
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
    fn attached_goad_follows_aura_and_equipment_lifetime_and_phasing() {
        use crate::game::artifacts::{
            AbilityKind, AttachedGoadSubtype, CardDefinition, CardType, ManaCost,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::AttachmentTarget;

        let make_def = |id: &str, name: &str, card_types: Vec<CardType>, subtypes: Vec<String>, extra_abilities| {
            let is_creature = card_types.contains(&CardType::Creature);
            let mut abilities = vec![fixture_ability(
                &format!("{id}:fixture:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )];
            abilities.extend(extra_abilities);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types,
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes,
                power: is_creature.then_some(2),
                toughness: is_creature.then_some(2),
                keywords: Vec::new(),
                color_identity: Vec::new(),
                colors: Vec::new(),
                mana_cost: Some(ManaCost { generic: 1, colored: [0; 6] }),
                aura_enchant: None,
                abilities,
                source: fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };

        let creature_id = "00000000-0000-0000-0000-000000000201";
        let rock_id = "00000000-0000-0000-0000-000000000202";
        let aura_id = "00000000-0000-0000-0000-000000000203";
        let equip_id = "00000000-0000-0000-0000-000000000204";
        let bad_subtype_id = "00000000-0000-0000-0000-000000000205";

        let catalog = fixture_catalog_v6(vec![
            make_def(creature_id, "Fixture Bear", vec![CardType::Creature], Vec::new(), vec![]),
            make_def(rock_id, "Fixture Rock", vec![CardType::Artifact], Vec::new(), vec![]),
            make_def(
                aura_id,
                "Fixture Impetus",
                vec![CardType::Enchantment],
                vec!["Aura".into()],
                vec![fixture_ability(
                    &format!("{aura_id}:static:goad"),
                    AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura },
                    Vec::new(),
                    Vec::new(),
                )],
            ),
            make_def(
                equip_id,
                "Fixture Blade",
                vec![CardType::Artifact],
                vec!["Equipment".into()],
                vec![fixture_ability(
                    &format!("{equip_id}:static:goad"),
                    AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment },
                    Vec::new(),
                    Vec::new(),
                )],
            ),
            make_def(
                bad_subtype_id,
                "Mismatched Subtype Aura",
                vec![CardType::Enchantment],
                vec!["Aura".into()],
                vec![fixture_ability(
                    &format!("{bad_subtype_id}:static:goad"),
                    AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment },
                    Vec::new(),
                    Vec::new(),
                )],
            ),
        ])
        .unwrap();

        let mut state = super::super::tests::match_state(803, 3);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let insert = |state: &mut State, def: &str, owner: SeatId| {
            state
                .insert_card(
                    FixtureCard {
                        definition: def.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .unwrap()
        };
        let attach = |state: &mut State, att: ObjectRef, host: ObjectRef| {
            state.object_mut(att).unwrap().attached_to = Some(AttachmentTarget::Object(host));
            state.object_mut(host).unwrap().attachments.insert(att);
        };

        let bear = insert(&mut state, creature_id, bob);
        let rock = insert(&mut state, rock_id, bob);
        let aura = insert(&mut state, aura_id, alice);
        let equip = insert(&mut state, equip_id, carol);
        let mismatched = insert(&mut state, bad_subtype_id, carol);

        assert!(!state.is_goaded_including_attached(&catalog, bear).unwrap());
        attach(&mut state, aura, bear);
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![alice]);
        assert!(state.is_goaded_including_attached(&catalog, bear).unwrap());

        // Non-creature permanent is not goaded by attached Aura.
        let rock_aura = insert(&mut state, aura_id, alice);
        attach(&mut state, rock_aura, rock);
        assert!(state.attached_goaders(&catalog, rock).unwrap().is_empty());

        // Mismatched subtype does not goad.
        attach(&mut state, mismatched, bear);
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![alice]);

        // Equipment with matching subtype adds its controller.
        attach(&mut state, equip, bear);
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![alice, carol]);

        // Non-reciprocal attached_to stops goading.
        state.object_mut(equip).unwrap().attached_to = None;
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![alice]);
        state.object_mut(equip).unwrap().attached_to = Some(AttachmentTarget::Object(bear));

        // Phasing out or turning face-down releases attached goad.
        state.object_mut(aura).unwrap().phased_out = true;
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![carol]);
        state.object_mut(aura).unwrap().phased_out = false;
        state.object_mut(aura).unwrap().face_down = true;
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![carol]);
        state.object_mut(aura).unwrap().face_down = false;

        // Phasing out the creature releases attached goad.
        state.object_mut(bear).unwrap().phased_out = true;
        assert!(state.attached_goaders(&catalog, bear).unwrap().is_empty());
        state.object_mut(bear).unwrap().phased_out = false;

        // Moving attachments off the battlefield releases attached goad.
        state.move_object(aura, Zone::Graveyard, None).unwrap();
        assert_eq!(state.attached_goaders(&catalog, bear).unwrap(), vec![carol]);
        state.move_object(equip, Zone::Exile, None).unwrap();
        assert!(state.attached_goaders(&catalog, bear).unwrap().is_empty());
        assert!(!state.is_goaded_including_attached(&catalog, bear).unwrap());
    }
}
