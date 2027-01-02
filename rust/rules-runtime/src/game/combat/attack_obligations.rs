//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::CardType;
    use crate::game::combat::{
        AttackRecipient, AttackedObject, AttackedPermanent, AttackedPermanentKind,
    };
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::{ObjectId, ObjectKind, ObjectRef, SeatId, State, Zone};
    use np_rules_combat::combat::attack_obligations::{
        AttackDuty, attack_objective, best_independent_attack_aims,
        declared_required_attackers_snapshot, required_attack_duties_with_read,
        required_attack_is_satisfied,
    };
    use std::collections::BTreeSet;

    #[test]
    fn only_required_members_of_the_current_legal_domain_are_mandatory() {
        let token = ObjectRef {
            id: ObjectId(1),
            incarnation: 5,
        };
        let old = ObjectRef {
            incarnation: 4,
            ..token
        };
        assert!(required_attack_is_satisfied([], &BTreeSet::new()).is_ok());
        assert!(required_attack_is_satisfied([token], &BTreeSet::from([old])).is_err());
        assert!(required_attack_is_satisfied([token], &BTreeSet::from([token])).is_ok());
    }

    #[test]
    fn a_goaded_creature_attacking_a_battle_does_not_attest_a_player_attack() {
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let battle = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(2),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });
        let choices = [
            AttackRecipient::Player(SeatId(1)),
            AttackRecipient::Player(SeatId(2)),
            battle,
        ];
        let debts = attack_objective(source, &choices, [AttackDuty::GoadedBy(SeatId(1))]);
        assert_eq!(debts[0].acceptable.len(), 3);
        assert_eq!(
            debts[1]
                .acceptable
                .iter()
                .map(|edge| edge.opponent)
                .collect::<Vec<_>>(),
            [AttackRecipient::Player(SeatId(2))]
        );
    }

    #[test]
    fn goad_handles_two_player_fallback_multi_goad_and_duties() {
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let pw_b = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(20),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let battle_c = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(21),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });

        // 2-player fallback: when only the goader exists, creature must still attack
        // the goader or the goader's planeswalker.
        let duel_choices = [AttackRecipient::Player(SeatId(1)), pw_b];
        let duel_debts = attack_objective(source, &duel_choices, [AttackDuty::GoadedBy(SeatId(1))]);
        let (duel_aims, duel_required) =
            best_independent_attack_aims(source, &duel_choices, &duel_debts);
        assert!(duel_required);
        assert_eq!(duel_aims, vec![AttackRecipient::Player(SeatId(1)), pw_b]);

        // 3-player single goad: only attacking player C satisfies both requirements.
        let three_choices = [
            AttackRecipient::Player(SeatId(1)),
            AttackRecipient::Player(SeatId(2)),
            pw_b,
            battle_c,
        ];
        let single_goad =
            attack_objective(source, &three_choices, [AttackDuty::GoadedBy(SeatId(1))]);
        let (single_aims, single_required) =
            best_independent_attack_aims(source, &three_choices, &single_goad);
        assert!(single_required);
        assert_eq!(single_aims, vec![AttackRecipient::Player(SeatId(2))]);

        // 3-player double goad (both B and C goaded it): either player ties at score 3.
        let double_goad = attack_objective(
            source,
            &three_choices,
            [AttackDuty::GoadedBy(SeatId(1)), AttackDuty::GoadedBy(SeatId(2))],
        );
        let (double_aims, double_required) =
            best_independent_attack_aims(source, &three_choices, &double_goad);
        assert!(double_required);
        assert_eq!(
            double_aims,
            vec![
                AttackRecipient::Player(SeatId(1)),
                AttackRecipient::Player(SeatId(2)),
            ]
        );

        // Combining goad by B with AttacksPlayerIfAble(B) still allows either player
        // to hit the maximum score (3 duties met by both B and C).
        let combined = attack_objective(
            source,
            &three_choices,
            [
                AttackDuty::GoadedBy(SeatId(1)),
                AttackDuty::AttacksPlayerIfAble(SeatId(1)),
            ],
        );
        let (combined_aims, combined_required) =
            best_independent_attack_aims(source, &three_choices, &combined);
        assert!(combined_required);
        assert_eq!(
            combined_aims,
            vec![
                AttackRecipient::Player(SeatId(1)),
                AttackRecipient::Player(SeatId(2)),
            ]
        );
    }

    #[test]
    fn goad_four_player_pod_targets_non_goaders_and_excludes_planeswalkers() {
        let source = ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        };
        let pw_b = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(30),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let choices = [
            AttackRecipient::Player(SeatId(1)),
            AttackRecipient::Player(SeatId(2)),
            AttackRecipient::Player(SeatId(3)),
            pw_b,
        ];

        // Goaded by B and C with D un-goaded: must attack player D.
        let bc_goad = attack_objective(
            source,
            &choices,
            [AttackDuty::GoadedBy(SeatId(1)), AttackDuty::GoadedBy(SeatId(2))],
        );
        let (bc_aims, bc_required) = best_independent_attack_aims(source, &choices, &bc_goad);
        assert!(bc_required);
        assert_eq!(bc_aims, vec![AttackRecipient::Player(SeatId(3))]);

        // Goaded by B, C, and D: all three players tie, planeswalker is excluded.
        let all_goad = attack_objective(
            source,
            &choices,
            [
                AttackDuty::GoadedBy(SeatId(1)),
                AttackDuty::GoadedBy(SeatId(2)),
                AttackDuty::GoadedBy(SeatId(3)),
            ],
        );
        let (all_aims, all_required) = best_independent_attack_aims(source, &choices, &all_goad);
        assert!(all_required);
        assert_eq!(
            all_aims,
            vec![
                AttackRecipient::Player(SeatId(1)),
                AttackRecipient::Player(SeatId(2)),
                AttackRecipient::Player(SeatId(3)),
            ]
        );
    }

    #[test]
    fn attached_goad_forces_attack_on_other_opponent_and_releases_on_leave_or_phase_out() {
        use crate::game::artifacts::{
            AbilityKind, AttachedGoadSubtype, CardDefinition, ManaCost,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{AttachmentTarget, FixtureCard, GameConfig};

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
                power: is_creature.then_some(3),
                toughness: is_creature.then_some(3),
                keywords: Vec::new(),
                color_identity: Vec::new(),
                colors: Vec::new(),
                mana_cost: Some(ManaCost { generic: 2, colored: [0; 6] }),
                aura_enchant: None,
                abilities,
                source: fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };

        let creature_id = "00000000-0000-0000-0000-000000000301";
        let aura_id = "00000000-0000-0000-0000-000000000302";
        let catalog = fixture_catalog_v6(vec![
            make_def(creature_id, "Fixture Creature", vec![CardType::Creature], Vec::new(), vec![]),
            make_def(
                aura_id,
                "Fixture Goad Aura",
                vec![CardType::Enchantment],
                vec!["Aura".into()],
                vec![fixture_ability(
                    &format!("{aura_id}:static:goad"),
                    AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura },
                    Vec::new(),
                    Vec::new(),
                )],
            ),
        ])
        .unwrap();

        let mut state = State::empty(
            "attached-goad-combat".into(),
            701,
            SeatId(1),
            GameConfig::default(),
            [("alice".into(), 40), ("bob".into(), 40), ("carol".into(), 40)],
        )
        .unwrap();
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let creature = state
            .insert_card(
                FixtureCard {
                    definition: creature_id.into(),
                    owner: bob,
                    controller: bob,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let aura = state
            .insert_card(
                FixtureCard {
                    definition: aura_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        state.object_mut(aura).unwrap().attached_to = Some(AttachmentTarget::Object(creature));
        state.object_mut(creature).unwrap().attachments.insert(aura);

        let choices = [AttackRecipient::Player(alice), AttackRecipient::Player(carol)];
        {
            let read = np_rules_combat::host::CharacteristicRead::new(&state, &catalog, &super::super::runtime_host::RuntimeCombatHost);
            let card = state.object(creature).unwrap();
            let duties = required_attack_duties_with_read(&read, card, false, &[]).unwrap();
            assert_eq!(duties, vec![AttackDuty::GoadedBy(alice)]);
            let objective = attack_objective(creature, &choices, duties);
            let (aims, required) = best_independent_attack_aims(creature, &choices, &objective);
            assert!(required);
            assert_eq!(aims, vec![AttackRecipient::Player(carol)]);
            let snap = declared_required_attackers_snapshot(&read, bob, &BTreeSet::new()).unwrap();
            assert!(snap.contains(&creature));
        }

        // Two attached Auras controlled by Alice deduplicate to one GoadedBy(alice) duty.
        let aura2 = state
            .insert_card(
                FixtureCard {
                    definition: aura_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        state.object_mut(aura2).unwrap().attached_to = Some(AttachmentTarget::Object(creature));
        state.object_mut(creature).unwrap().attachments.insert(aura2);
        {
            let read = np_rules_combat::host::CharacteristicRead::new(&state, &catalog, &super::super::runtime_host::RuntimeCombatHost);
            let card = state.object(creature).unwrap();
            let duties = required_attack_duties_with_read(&read, card, false, &[]).unwrap();
            assert_eq!(duties, vec![AttackDuty::GoadedBy(alice)]);
        }

        // Phasing out both Auras releases the duty.
        state.object_mut(aura).unwrap().phased_out = true;
        state.object_mut(aura2).unwrap().phased_out = true;
        {
            let read = np_rules_combat::host::CharacteristicRead::new(&state, &catalog, &super::super::runtime_host::RuntimeCombatHost);
            let card = state.object(creature).unwrap();
            assert!(required_attack_duties_with_read(&read, card, false, &[]).unwrap().is_empty());
            let snap = declared_required_attackers_snapshot(&read, bob, &BTreeSet::new()).unwrap();
            assert!(!snap.contains(&creature));
        }

        // Unphasing one restores it; moving it to the graveyard releases it.
        state.object_mut(aura).unwrap().phased_out = false;
        {
            let read = np_rules_combat::host::CharacteristicRead::new(&state, &catalog, &super::super::runtime_host::RuntimeCombatHost);
            let card = state.object(creature).unwrap();
            assert_eq!(
                required_attack_duties_with_read(&read, card, false, &[]).unwrap(),
                vec![AttackDuty::GoadedBy(alice)]
            );
        }
        state.move_object(aura, Zone::Graveyard, None).unwrap();
        {
            let read = np_rules_combat::host::CharacteristicRead::new(&state, &catalog, &super::super::runtime_host::RuntimeCombatHost);
            let card = state.object(creature).unwrap();
            assert!(required_attack_duties_with_read(&read, card, false, &[]).unwrap().is_empty());
            let snap = declared_required_attackers_snapshot(&read, bob, &BTreeSet::new()).unwrap();
            assert!(!snap.contains(&creature));
        }
    }
}
