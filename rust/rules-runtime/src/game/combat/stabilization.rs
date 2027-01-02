//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, EntryRule, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens, instruction::CounterKind,
    };
    use crate::game::combat::{
        Attack, AttackAssignment, AttackRecipient, AttackedPermanent, AttackedPermanentKind,
        Block, BlockAssignment, begin_combat, reconcile_after_departure,
    };
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, State, Zone,
    };
    use std::collections::BTreeSet;
    use crate::game::artifacts::Catalog;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn test_uuid(id: &str) -> String {
        let mut hex = String::with_capacity(32);
        for byte in id.bytes().chain(std::iter::repeat(0u8)).take(16) {
            use std::fmt::Write;
            let _ = write!(hex, "{byte:02x}");
        }
        format!(
            "{}-{}-{}-{}-{}",
            &hex[0..8],
            &hex[8..12],
            &hex[12..16],
            &hex[16..20],
            &hex[20..32]
        )
    }

    fn creature_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn planeswalker_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Planeswalker],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(format!("{uuid}:spell"), AbilityKind::Spell, vec![], vec![]),
                fixture_ability(
                    format!("{uuid}:loyalty"),
                    AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Loyalty,
                            amount: 4,
                            required_type: None,
                        },
                    },
                    vec![],
                    vec![],
                ),
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup_three_player() -> (Catalog, State, ObjectRef, ObjectRef, ObjectRef, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                creature_def("atk_b"),
                creature_def("atk_pw"),
                creature_def("atk_c"),
                creature_def("blk_b"),
                planeswalker_def("pw_b"),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-stabilization-tests".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("atk_b"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("atk_pw"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("atk_c"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("blk_b"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("pw_b"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |def: &str| {
            let uuid = test_uuid(def);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let atk_b = find("atk_b");
        let atk_pw = find("atk_pw");
        let atk_c = find("atk_c");
        let blk_b = find("blk_b");
        let pw_b = find("pw_b");
        (catalog, state, atk_b, atk_pw, atk_c, blk_b, pw_b)
    }

    #[test]
    fn effect_block_preserves_attack_and_does_not_invent_blockers() {
        let (catalog, mut state, attacker, _, _, _, _) = setup_three_player();
        begin_combat(&mut state);
        state.combat.attackers_declared = true;
        state.combat.had_attackers = true;
        state.combat.attacks = vec![Attack {
            assignment: AttackAssignment { attacker, defender: B, permanent: None },
            was_blocked: false, recipient_removed: false, entry_receipt: None,
        }];
        let resolve = |state: &mut State|
            crate::game::combat::become_blocked_by_effect(state, &catalog, attacker, None).unwrap();
        assert!(!resolve(&mut state));
        state.combat.blockers_declared.insert(B);
        assert!(resolve(&mut state));
        assert!(state.combat.is_blocked_attacker(attacker));
        assert!(state.combat.is_attacking(attacker));
        assert!(state.combat.blocks().next().is_none());
        assert!(!resolve(&mut state));
        let wire = serde_json::to_vec(&state.combat).unwrap();
        let restored: crate::game::combat::CombatState = serde_json::from_slice(&wire).unwrap();
        assert!(restored.is_blocked_attacker(attacker));
    }

    #[test]
    fn defender_elimination_cleans_player_attacks_blockers_and_marks_removed_pw_aim() {
        let (catalog, mut state, atk_b, atk_pw, atk_c, blk_b, pw_b) = setup_three_player();
        begin_combat(&mut state);
        state.combat.attackers_declared = true;
        state.combat.had_attackers = true;
        state.combat.blockers_declared.insert(B);
        state.combat.attacks = vec![
            Attack {
                assignment: AttackAssignment {
                    attacker: atk_b,
                    defender: B,
                    permanent: None,
                },
                was_blocked: true,
                recipient_removed: false,
                entry_receipt: None,
            },
            Attack {
                assignment: AttackAssignment {
                    attacker: atk_pw,
                    defender: B,
                    permanent: Some(AttackedPermanent {
                        object: pw_b,
                        kind: AttackedPermanentKind::Planeswalker,
                    }),
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            },
            Attack {
                assignment: AttackAssignment {
                    attacker: atk_c,
                    defender: C,
                    permanent: None,
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            },
        ];
        state.combat.blocks = vec![Block {
            assignment: BlockAssignment {
                blocker: blk_b,
                attacker: atk_b,
            },
            controller: B,
        }];
        state
            .combat
            .ordinary_second_damage
            .extend([atk_b, atk_pw, atk_c, blk_b]);

        state.eliminate_many(&[B]).unwrap();
        reconcile_after_departure(&catalog, &mut state).unwrap();

        // Player-directed attack on B and B's blocker are removed.
        assert!(!state.combat.is_attacking(atk_b));
        assert!(!state.combat.is_blocking(blk_b));
        // Attack on B's departed planeswalker remains attacking with recipient_removed = true.
        let pw_attack = state
            .combat
            .attacks
            .iter()
            .find(|row| row.assignment.attacker == atk_pw)
            .expect("planeswalker attacker remains attacking");
        assert!(pw_attack.recipient_removed);
        // Attack on surviving player C is unaffected.
        assert!(state.combat.is_attacking(atk_c));
        // Departed combatants are pruned from ordinary_second_damage.
        assert_eq!(
            state.combat.ordinary_second_damage,
            BTreeSet::from([atk_pw, atk_c])
        );
    }

    #[test]
    fn attacker_elimination_clears_all_attacks_and_ordinary_second_damage() {
        let (catalog, mut state, atk_b, _atk_pw, atk_c, _blk_b, _pw_b) = setup_three_player();
        begin_combat(&mut state);
        state.combat.attackers_declared = true;
        state.combat.had_attackers = true;
        state.combat.attacks = vec![
            Attack {
                assignment: AttackAssignment {
                    attacker: atk_b,
                    defender: B,
                    permanent: None,
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            },
            Attack {
                assignment: AttackAssignment {
                    attacker: atk_c,
                    defender: C,
                    permanent: None,
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            },
        ];
        state.combat.ordinary_second_damage.extend([atk_b, atk_c]);

        state.eliminate_many(&[A]).unwrap();
        reconcile_after_departure(&catalog, &mut state).unwrap();

        assert!(state.combat.attacks.is_empty());
        assert!(state.combat.ordinary_second_damage.is_empty());
    }
}
