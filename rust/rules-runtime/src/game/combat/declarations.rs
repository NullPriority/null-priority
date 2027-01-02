//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, Catalog, ExertAsAttacksSpec,
        Keyword, ManaColor, ManaCost, TriggerEvent, fixture_ability,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::combat::{
        Attack, AttackAssignment, AttackRecipient, AttackedPermanent, AttackedPermanentKind,
        BlockAssignment, BlockOption, CombatEvent, attacker_offers, begin_combat, blocker_offers,
        declare_attackers, declare_attackers_with_exert, declare_blockers, exert_offers,
    };
    use crate::game::layers::{CharacteristicRead, add_declaration_restriction_until_end_of_turn};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, State, Zone,
    };
    use crate::game::wire::ChoiceValue;
    use np_card_program::combat_spec::DeclarationRestriction;
    use np_rules_combat::combat::constraints::Restriction;
    use np_rules_combat::combat::declaration_rules::attacker_allows_own_declaration;
    use np_rules_combat::combat::declarations::{
        blocking_problem_with_costs, source_attack_rule_controllers,
    };
    use np_rules_combat::combat::enlist::slot as enlist_slot;
    use np_rules_combat::combat::exert_slot_id;
    use std::collections::BTreeSet;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    #[test]
    fn a_bound_player_attack_requirement_restricts_the_actual_combat_assignment() {
        let creature = creature_def("required-attacker", 2, 2);
        let catalog = fixture_catalog_v6_with_tokens(vec![creature.clone()], vec![]).unwrap();
        let c = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "bound-attack-player".into(), seed: 4, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard { definition: creature.id, owner: A, controller: A,
                zone: Zone::Battlefield, tapped: false, commander: false }],
        }).unwrap();
        let attacker = state.battlefield().next().unwrap().reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attacker,
            DeclarationRestriction::BoundAttackPlayer { defender: c }).unwrap();
        let offer = &attacker_offers(&catalog, &state, A).unwrap()[0];
        assert!(offer.required);
        assert_eq!(offer.aims, [AttackRecipient::Player(c)]);
        assert!(declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: B, permanent: None,
        }]).is_err());
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: c, permanent: None,
        }]).unwrap();
    }

    #[test]
    fn participant_counts_keep_each_defender_and_the_actual_attacking_player() {
        let source = creature_def("counted-source", 2, 3);
        let helper = creature_def("counted-helper", 1, 1);
        let catalog = fixture_catalog_v6_with_tokens(vec![source.clone(), helper.clone()], vec![]).unwrap();
        let c = SeatId(2);
        let card = |definition: &CardDefinition, seat| FixtureCard {
            definition: definition.id.clone(), owner: seat, controller: seat,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "participant-count-combat".into(), seed: 5, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![card(&source, A), card(&helper, A), card(&helper, B), card(&helper, B), card(&source, c)],
        }).unwrap();
        let a = state.battlefield().find(|card| card.controller == A && card.definition == source.id).unwrap().reference();
        let blocker = state.battlefield().find(|card| card.controller == c).unwrap().reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, a,
            DeclarationRestriction::AttackOnlyIfMorePermanents { card_type: CardType::Creature }).unwrap();
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker,
            DeclarationRestriction::BlockOnlyIfMorePermanents { card_type: CardType::Creature }).unwrap();
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.iter().find(|slot| slot.attacker == a).unwrap().aims, [AttackRecipient::Player(c)]);
        assert!(declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker: a, defender: B, permanent: None,
        }]).is_err());
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker: a, defender: c, permanent: None,
        }]).unwrap();
        assert!(blocker_offers(&catalog, &state, c).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, c, &[BlockAssignment {
            attacker: a, blocker,
        }]).is_err());
        declare_blockers(&catalog, &mut state, c, &[]).unwrap();
    }

    #[test]
    fn source_power_grant_checks_a_different_attacker_and_allows_equal_power() {
        use crate::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
        use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
        let mut grant = creature_def("grant-source", 3, 3);
        grant.abilities.push(fixture_ability(format!("{}:static", grant.id), AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController, ..Default::default()
                    }},
                    modifier: Default::default(),
                },
                declaration_rules: vec![DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower],
                condition: None, quantity: None, exclude_recipient_from_quantity: false,
                recipient_quantity: None, protection: vec![], form: None, form_changes: vec![],
                hexproof_from: vec![], hexproof_from_qualities: vec![], granted_abilities: vec![],
                all_creature_types: false, leveler_bands: None, station_symbols: None,
                control_change: None,
            }
        }, vec![], vec![]));
        let small = creature_def("two-power", 2, 3);
        let equal = creature_def("three-power", 3, 3);
        let catalog = fixture_catalog_v6_with_tokens(vec![grant.clone(), small.clone(), equal.clone()], vec![]).unwrap();
        let card = |def: &CardDefinition, seat| FixtureCard {
            definition: def.id.clone(), owner: seat, controller: seat,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "source-power-blocking".into(), seed: 7, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![card(&grant, A), card(&small, A), card(&small, B), card(&equal, B)],
        }).unwrap();
        let reference = |state: &State, def: &CardDefinition, owner| state.battlefield()
            .find(|card| card.definition == def.id && card.controller == owner).unwrap().reference();
        let attacker = reference(&state, &small, A);
        let ineligible = reference(&state, &small, B);
        let legal = reference(&state, &equal, B);
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: B, permanent: None,
        }]).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers, [BlockOption { blocker: legal, attackers: vec![attacker] }]);
        assert!(declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            attacker, blocker: ineligible,
        }]).is_err());
        declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            attacker, blocker: legal,
        }]).unwrap();
    }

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

    fn creature_def(id: &str, power: i32, toughness: i32) -> CardDefinition {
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
            power: Some(power),
            toughness: Some(toughness),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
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
        }
    }

    fn setup_block_step(
        attackers: &[(&str, i32, i32)],
        blockers: &[(&str, i32, i32, bool)],
    ) -> (Catalog, State, Vec<ObjectRef>, Vec<ObjectRef>) {
        setup_block_step_with_players(attackers, blockers, false)
    }

    fn setup_block_step_with_players(
        attackers: &[(&str, i32, i32)],
        blockers: &[(&str, i32, i32, bool)],
        third_player: bool,
    ) -> (Catalog, State, Vec<ObjectRef>, Vec<ObjectRef>) {
        let mut defs = Vec::with_capacity(attackers.len() + blockers.len());
        let mut cards = Vec::with_capacity(attackers.len() + blockers.len());
        for &(id, power, toughness) in attackers {
            defs.push(creature_def(id, power, toughness));
            cards.push(FixtureCard {
                definition: test_uuid(id),
                owner: A,
                controller: A,
                zone: Zone::Battlefield,
                tapped: true,
                commander: false,
            });
        }
        for &(id, power, toughness, tapped) in blockers {
            defs.push(creature_def(id, power, toughness));
            cards.push(FixtureCard {
                definition: test_uuid(id),
                owner: B,
                controller: B,
                zone: Zone::Battlefield,
                tapped,
                commander: false,
            });
        }
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let mut fixture = Fixture {
            game_id: "combat-declarations-wave7ac".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
            ],
            cards,
        };
        if third_player {
            fixture.players.push(FixturePlayer { label: "C".into(), life: 40 });
        }
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |id: &str| {
            let uuid = test_uuid(id);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let attacker_refs: Vec<ObjectRef> = attackers.iter().map(|&(id, _, _)| find(id)).collect();
        let blocker_refs: Vec<ObjectRef> = blockers.iter().map(|&(id, _, _, _)| find(id)).collect();
        begin_combat(&mut state);
        state.combat.attackers_declared = true;
        state.combat.had_attackers = !attacker_refs.is_empty();
        state.combat.attacks = attacker_refs
            .iter()
            .copied()
            .map(|attacker| Attack {
                assignment: AttackAssignment {
                    attacker,
                    defender: B,
                    permanent: None,
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            })
            .collect();
        (catalog, state, attacker_refs, blocker_refs)
    }

    #[test]
    fn directed_blocking_respects_defenders_and_other_permissions() {
        let (catalog, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("away", 2, 2), ("here", 2, 2)],
            &[("tapped", 2, 2, true)],
            true,
        );
        let other = SeatId(2);
        state.combat.attacks[0].assignment.defender = other;
        let blocker = blockers[0];
        for rule in [
            DeclarationRestriction::CanBlockTapped,
            DeclarationRestriction::BoundBlockPair { attacker: attackers[0], required: true },
        ] {
            add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker, rule).unwrap();
        }
        assert!(blocker_offers(&catalog, &state, other).unwrap().is_empty());
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap(), vec![BlockOption {
            blocker,
            attackers: vec![attackers[1]],
        }]);
        let illegal = BlockAssignment { blocker, attacker: attackers[0] };
        assert!(declare_blockers(&catalog, &mut state, B, &[illegal]).is_err());
        // The directed requirement cannot force the blocker to block another attacker.
        declare_blockers(&catalog, &mut state, B, &[]).unwrap();
        assert!(state.object(blocker).unwrap().tapped);
    }

    #[test]
    fn tapped_block_permission_changes_offers_without_untapping() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)],
            &[("allowed", 2, 2, true), ("other", 2, 2, true)],
        );
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::CanBlockTapped,
        ).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap(), vec![BlockOption {
            blocker: blockers[0],
            attackers: vec![attackers[0]],
        }]);
        assert!(state.object(blockers[0]).unwrap().tapped);
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::CantBlock,
        ).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
    }

    #[test]
    fn directed_block_pairs_bind_only_one_edge_and_expire() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("first", 2, 2), ("second", 2, 2)],
            &[("bound", 2, 2, false), ("free", 2, 2, false)],
        );
        let pair = |required| DeclarationRestriction::BoundBlockPair {
            attacker: attackers[0], required,
        };
        assert!(pair(true).validate(6).is_err());
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blockers[0], pair(true)).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[0]).unwrap().attackers, vec![attackers[0]]);
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[1]).unwrap().attackers.len(), 2);
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_err());
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blockers[0], pair(false)).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[0]).unwrap().attackers, vec![attackers[1]]);
        crate::game::layers::expire_end_of_turn(&mut state);
        assert!(blocker_offers(&catalog, &state, B).unwrap().iter().all(|o| o.attackers.len() == 2));
    }

    #[test]
    fn attack_count_rules_apply_to_distinct_attackers_across_defenders() {
        let (catalog, mut state, attackers, _) = setup_block_step_with_players(
            &[("solo", 2, 2), ("troop", 2, 2), ("third", 2, 2)], &[], true,
        );
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        for &attacker in &attackers {
            state.set_tapped(attacker, false).unwrap();
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, attacker, DeclarationRestriction::MaxTotalAttackers { maximum: 2 },
            ).unwrap();
        }
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attackers[0], DeclarationRestriction::AttackOnlyAlone,
        ).unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attackers[1], DeclarationRestriction::RequiresTwoOtherAttackers,
        ).unwrap();
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 2);
        assert!(!offers.iter().any(|o| o.attacker == attackers[1]));
        let solo = AttackAssignment { attacker: attackers[0], defender: B, permanent: None };
        let other = AttackAssignment { attacker: attackers[2], defender: SeatId(2), permanent: None };
        assert!(declare_attackers(&catalog, &mut state, A, &[solo, other]).is_err());
        assert!(!state.object(attackers[0]).unwrap().tapped);
        declare_attackers(&catalog, &mut state, A, &[solo]).unwrap();
    }

    #[test]
    fn global_block_cap_counts_previous_defenders() {
        let (catalog, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("away", 2, 2), ("here", 2, 2)],
            &[("one", 2, 2, false), ("two", 2, 2, false)],
            true,
        );
        let other = SeatId(2);
        state.combat.attacks[0].assignment.defender = other;
        state.object_mut(blockers[0]).unwrap().controller = other;
        for &blocker in &blockers {
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, blocker, DeclarationRestriction::MaxTotalBlockers { maximum: 1 },
            ).unwrap();
        }
        declare_blockers(&catalog, &mut state, B, &[
            BlockAssignment { blocker: blockers[1], attacker: attackers[1] },
        ]).unwrap();
        assert!(blocker_offers(&catalog, &state, other).unwrap().is_empty());
    }

    #[test]
    fn declaration_count_limits_apply_before_block_commit() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("first", 2, 2), ("second", 2, 2)],
            &[("one", 2, 2, false), ("two", 2, 2, false), ("three", 2, 2, false)],
        );
        for maximum in [0, 3] {
            assert!(DeclarationRestriction::MaxTotalAttackers { maximum }.validate(6).is_err());
            assert!(DeclarationRestriction::MaxTotalBlockers { maximum }.validate(6).is_err());
        }
        let rule = DeclarationRestriction::MaxTotalBlockers { maximum: 2 };
        assert!(rule.validate(5).is_err());
        for &blocker in &blockers {
            add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker, rule.clone()).unwrap();
        }
        let attempts: Vec<_> = blockers.iter().enumerate().map(|(i, &blocker)| BlockAssignment {
            blocker, attacker: attackers[i % 2],
        }).collect();
        assert!(declare_blockers(&catalog, &mut state, B, &attempts).is_err());
        assert_eq!(state.combat.blocks().count(), 0);
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::RequiresTwoOtherBlockers,
        ).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.len(), 2);
        assert!(!offers.iter().any(|o| o.blocker == blockers[0]));
        declare_blockers(&catalog, &mut state, B, &attempts[1..]).unwrap();
    }

    #[test]
    fn attacking_alone_evasion_tracks_live_attackers_at_block_declaration() {
        let (catalog, mut state, attackers, _) = setup_block_step(
            &[("solo", 2, 1), ("other", 2, 2)], &[("guard", 1, 1, false)],
        );
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0],
            DeclarationRestriction::CantBeBlockedWhileAttackingAlone).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert!(offers[0].attackers.contains(&attackers[0]));
        let second = state.combat.attacks.pop().unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.combat.attacks.push(second);
        assert!(blocker_offers(&catalog, &state, B).unwrap()[0].attackers.contains(&attackers[0]));
    }

    #[test]
    fn must_be_blocked_by_all_requires_all_eligible_blockers_and_respects_eligibility() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("lure", 2, 2), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b_tapped", 2, 2, true),
                ("b_cant", 2, 2, false),
            ],
        );
        let (lure, plain) = (attackers[0], attackers[1]);
        let (b1, b2, b_tapped, b_cant) = (blockers[0], blockers[1], blockers[2], blockers[3]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::MustBeBlockedByAllIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            b_cant,
            DeclarationRestriction::CantBlock,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![lure],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![lure],
                },
            ]
        );
        assert!(
            offers
                .iter()
                .all(|opt| opt.blocker != b_tapped && opt.blocker != b_cant)
        );
        let problem = blocking_problem_with_costs(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, &offers, BTreeSet::new())
            .unwrap();
        assert_eq!(problem.requirements.len(), 2);

        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_err());
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: b1,
                    attacker: lure,
                }],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: lure,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: plain,
                    },
                ],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: lure,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: lure,
                    },
                ],
            )
            .is_ok()
        );

        // Evasion: flying lure only requires flyers to block; ground blocker stays free.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("lure", 2, 2), ("plain", 2, 2)],
            &[("b_fly", 2, 2, false), ("b_ground", 2, 2, false)],
        );
        let (lure, plain) = (attackers[0], attackers[1]);
        let (b_fly, b_ground) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::MustBeBlockedByAllIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::Flying,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            b_fly,
            DeclarationRestriction::Flying,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b_fly,
                    attackers: vec![lure],
                },
                BlockOption {
                    blocker: b_ground,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: b_fly,
                    attacker: lure,
                }],
            )
            .is_ok()
        );
    }

    #[test]
    fn conditional_evasion_rechecks_untapped_lands_for_actual_defender() {
        use crate::game::artifacts::ObjectPredicate;
        let (_, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("attacker", 2, 2)], &[("defender", 2, 2, false)], true,
        );
        // Use a separate noncreature land to keep the possible blocker unchanged.
        let mut land = permanent_def("pool", vec![CardType::Land], vec!["island"]);
        land.abilities.push(fixture_ability(
            format!("{}:mana", land.id),
            AbilityKind::Activated {
                activation: crate::game::artifacts::ActivationSpec {
                    access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                    timing: crate::game::artifacts::ActivationTiming::Priority,
                    cost: crate::game::artifacts::ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: true, untap_source: false, sacrifice_source: false,
                        exile_source: false, discard_source: false, life_payment: 0,
                        loyalty_delta: None, crew_power: None, energy_payment: 0, selected_cost: None, station: None,
                    },
                    result: crate::game::artifacts::ActivationResult::Mana(
                        crate::game::artifacts::ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0])),
                    spend_restriction: None, requirements: Default::default(),
                },
            }, vec![], vec![],
        ));
        land.color_identity = vec![ManaColor::Blue];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            creature_def("attacker", 2, 2), creature_def("defender", 2, 2), land,
        ], vec![]).unwrap();
        let add_land = |state: &mut State, owner, tapped| state.insert_card(FixtureCard {
            definition: test_uuid("pool"), owner, controller: owner, zone: Zone::Battlefield,
            tapped, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        add_land(&mut state, SeatId(2), false);
        let pool = add_land(&mut state, B, true);
        let rule = DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], tapped: Some(false),
                ..ObjectPredicate::default()
            }],
            minimum: 1, blocker_filter: None,
        };
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0], rule).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
        state.set_tapped(pool, false).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            blocker: blockers[0], attacker: attackers[0],
        }]).is_err());
        state.object_mut(pool).unwrap().phased_out = true;
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
    }

    #[test]
    fn defender_evasion_rechecks_tied_creature_counts_and_rad_counters() {
        use np_card_program::combat_spec::DefendingPlayerEvasion;
        use crate::game::state::PlayerCounterName;

        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)], &[("first", 2, 2, false)],
        );
        let attack = attackers[0];
        let assignment = BlockAssignment { blocker: blockers[0], attacker: attack };
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attack, DeclarationRestriction::CantBeBlockedForDefendingPlayer {
                condition: DefendingPlayerEvasion::ControlsMostCreatures,
            },
        ).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, B, &[assignment.clone()]).is_err());
        let source = state.object(attack).unwrap().definition.clone();
        state.insert_card(FixtureCard {
            definition: source, owner: A, controller: A, zone: Zone::Battlefield,
            tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);

        let rad = PlayerCounterName::new("rad").unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attack, DeclarationRestriction::CantBeBlockedForDefendingPlayer {
                condition: DefendingPlayerEvasion::HasCounter { counter: rad.clone() },
            },
        ).unwrap();
        state.add_player_counters(A, &rad, 1).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
        state.add_player_counters(B, &rad, 1).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.remove_player_counters(B, &rad, 1).unwrap();
        declare_blockers(&catalog, &mut state, B, &[assignment]).unwrap();
    }

    #[test]
    fn completed_attack_gate_rechecks_other_live_creatures() {
        use np_card_program::combat_spec::ControllerCreatureStatRequirement;
        let (catalog, mut state, attackers, _) = setup_block_step(
            &[("attack-gate", 4, 4)], &[("opponent-large", 5, 5, false)],
        );
        let attacker = attackers[0];
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attacker,
            DeclarationRestriction::CantAttackUnlessControllerHasCreature {
                stat: ControllerCreatureStatRequirement::MinimumPower { minimum: 4 },
                exclude_source: true,
            },
        ).unwrap();
        let allows = |state: &State| {
            let read = np_rules_combat::host::CharacteristicRead::new(
                state,
                &catalog,
                &super::super::runtime_host::RuntimeCombatHost,
            );
            let facts = read.current(attacker).unwrap().unwrap();
            attacker_allows_own_declaration(&read, &facts).unwrap()
        };
        assert!(!allows(&state));
        let ally = state.insert_card(FixtureCard {
            definition: test_uuid("attack-gate"), owner: A, controller: A,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        assert!(allows(&state));
        state.object_mut(ally).unwrap().phased_out = true;
        assert!(!allows(&state));
    }

    #[test]
    fn conditional_evasion_counts_live_defender_objects_once() {
        use crate::game::artifacts::{CardType, ObjectPredicate};
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)],
            &[("first", 1, 1, false), ("second", 1, 1, true)],
        );
        let rule = DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }],
            minimum: 2,
            blocker_filter: None,
        };
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0], rule).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.object_mut(blockers[1]).unwrap().phased_out = true;
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
    }

    #[test]
    fn minimum_blockers_prunes_impossible_menace_and_conflicts_with_block_cap() {
        // Only 2 blockers available against MinimumBlockers(3) + MustBeBlockedIfAble.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[("b1", 2, 2, false), ("b2", 2, 2, false)],
        );
        let (triple, plain) = (attackers[0], attackers[1]);
        let (b1, b2) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());

        // With 3 eligible blockers, MinimumWhenUsed(3) + MustBeBlockedIfAble forces all 3.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b3", 2, 2, false),
            ],
        );
        let (triple, _plain) = (attackers[0], attackers[1]);
        let (b1, b2, b3) = (blockers[0], blockers[1], blockers[2]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![triple],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![triple],
                },
                BlockOption {
                    blocker: b3,
                    attackers: vec![triple],
                },
            ]
        );
        let problem = blocking_problem_with_costs(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, &offers, BTreeSet::new())
            .unwrap();
        assert!(problem.restrictions.contains(&Restriction::MinimumWhenUsed {
            opponent: triple,
            minimum: 3,
        }));
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: triple,
                    },
                ],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b3,
                        attacker: triple,
                    },
                ],
            )
            .is_ok()
        );

        // Adding BlockCap(2) conflicts with MinimumBlockers(3) even with 3 blockers available.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b3", 2, 2, false),
            ],
        );
        let (triple, plain) = (attackers[0], attackers[1]);
        let (b1, b2, b3) = (blockers[0], blockers[1], blockers[2]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::BlockCap { maximum: 2 },
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b3,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());
    }

    #[test]
    fn cant_attack_source_controller_blocks_aura_controller_but_allows_third_player() {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::{AuraEnchant, ObjectPredicate};
        use crate::game::layers::Modifier;
        use crate::game::state::AttachmentTarget;

        const C: SeatId = SeatId(2);
        let pin = "1".repeat(64);
        let vow_uuid = test_uuid("vow_of_test");
        let enchant_creature = AuraEnchant {
            ability: format!("{vow_uuid}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let vow_def = CardDefinition {
            id: vow_uuid.clone(),
            name: "vow_of_test".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: Some(enchant_creature.clone()),
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(
                    format!("{vow_uuid}:spell"),
                    AbilityKind::Spell,
                    vec![enchant_creature.target_requirement()],
                    vec![],
                ),
                fixture_ability(
                    format!("{vow_uuid}:static"),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![CardType::Creature],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: vec![
                                DeclarationRestriction::CantAttackSourceController,
                                DeclarationRestriction::CantBlockSourceControllerCreatures,
                            ],
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            station_symbols: None,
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
            layout: Default::default(),
            secondary_face: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![creature_def("attacker", 2, 2), vow_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-declarations-vow".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "C".into(),
                    life: 40,
                },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("attacker"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: vow_uuid.clone(),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let attacker = state
            .battlefield()
            .find(|card| card.definition == test_uuid("attacker"))
            .unwrap()
            .reference();
        let vow = state
            .battlefield()
            .find(|card| card.definition == vow_uuid)
            .unwrap()
            .reference();
        state.object_mut(attacker).unwrap().attachments.insert(vow);
        state.object_mut(vow).unwrap().attached_to = Some(AttachmentTarget::Object(attacker));
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, attacker);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);
        let read = np_rules_combat::host::CharacteristicRead::new(
            &state,
            &catalog,
            &super::super::runtime_host::RuntimeCombatHost,
        );
        let facts = read.current(attacker).unwrap().unwrap();
        let controllers = source_attack_rule_controllers(&read, state.object(attacker).unwrap(), &facts, |rule| {
            matches!(rule, DeclarationRestriction::CantBlockSourceControllerCreatures)
        }).unwrap();
        assert_eq!(controllers, vec![(B, DeclarationRestriction::CantBlockSourceControllerCreatures)]);
        drop(read);

        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker,
                    defender: B,
                    permanent: None,
                }],
            )
            .is_err()
        );
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker,
                    defender: C,
                    permanent: None,
                }],
            )
            .is_ok()
        );
    }

    fn permanent_def(id: &str, card_types: Vec<CardType>, subtypes: Vec<&str>) -> CardDefinition {
        use crate::game::artifacts::entry::IntrinsicCounterType;
        use crate::game::artifacts::{CounterKind, EntryRule};

        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        let is_land = card_types.contains(&CardType::Land);
        let mut abilities = if is_land {
            Vec::new()
        } else {
            vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )]
        };
        if card_types.contains(&CardType::Battle) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                vec![],
                vec![],
            ));
        } else if card_types.contains(&CardType::Planeswalker) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                vec![],
                vec![],
            ));
        }
        let mana_cost = (!is_land).then_some(ManaCost {
            generic: 2,
            colored: [0; 6],
        });
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    #[test]
    fn red_cliffs_armada_requires_defending_player_to_control_island() {
        use crate::game::artifacts::ObjectPredicate;

        const C: SeatId = SeatId(2);
        let armada_def = creature_def("red_cliffs_armada", 5, 4);
        let mut island_def = permanent_def("island", vec![CardType::Land], vec!["island"]);
        let mut forest_def = permanent_def("forest", vec![CardType::Land], vec!["forest"]);
        let land_mana_ability = |card_id: &str| {
            use crate::game::artifacts::{
                ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
                ActivationSpec, ActivationTiming, ManaCost, ManaOutput,
            };
            fixture_ability(
                format!("{card_id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![],
            )
        };
        island_def.abilities.push(land_mana_ability(&island_def.id));
        forest_def.abilities.push(land_mana_ability(&forest_def.id));
        let catalog =
            fixture_catalog_v6_with_tokens(vec![armada_def, island_def, forest_def], vec![])
                .unwrap();
        let fixture = Fixture {
            game_id: "combat-red-cliffs-armada".into(),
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
                    definition: test_uuid("red_cliffs_armada"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("forest"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("island"),
                    owner: C,
                    controller: C,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let armada = state
            .battlefield()
            .find(|card| card.definition == test_uuid("red_cliffs_armada"))
            .unwrap()
            .reference();
        let c_island = state
            .battlefield()
            .find(|card| card.definition == test_uuid("island"))
            .unwrap()
            .reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            armada,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 1,
                maximum: None,
            },
        )
        .unwrap();

        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, armada);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: armada,
                    defender: B,
                    permanent: None,
                }],
            )
            .is_err()
        );

        // Phased-out Island does not satisfy the condition.
        state.object_mut(c_island).unwrap().phased_out = true;
        assert!(attacker_offers(&catalog, &state, A).unwrap().is_empty());

        // Restoring the Island allows attacking C.
        state.object_mut(c_island).unwrap().phased_out = false;
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: armada,
                    defender: C,
                    permanent: None,
                }],
            )
            .is_ok()
        );
    }

    #[test]
    fn godhunter_octopus_two_predicate_or_counts_each_permanent_once() {
        use crate::game::artifacts::{ObjectPredicate, PowerBound};

        const C: SeatId = SeatId(2);
        let octo_def = creature_def("godhunter_octopus", 5, 5);
        let small_def = creature_def("small_creature", 2, 2);
        let ench_def = permanent_def("enchantment", vec![CardType::Enchantment], vec![]);
        let mut both_def = creature_def("ench_giant", 4, 4);
        both_def.card_types.push(CardType::Enchantment);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![octo_def, small_def, ench_def, both_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-godhunter-octopus".into(),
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
                    definition: test_uuid("godhunter_octopus"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("small_creature"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("enchantment"),
                    owner: C,
                    controller: C,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let octo = state
            .battlefield()
            .find(|card| card.definition == test_uuid("godhunter_octopus"))
            .unwrap()
            .reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let predicates_any = vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Enchantment],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                power: Some(PowerBound::AtLeast(4)),
                ..ObjectPredicate::default()
            },
        ];
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            octo,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: predicates_any.clone(),
                minimum: 1,
                maximum: None,
            },
        )
        .unwrap();

        // B only has a 2/2 creature; C has an enchantment -> only C is attackable.
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);

        // Swapping B's 2/2 for a 4/4 enchantment creature satisfies minimum=1 for B
        // but must NOT double-count as 2 permanents for minimum=2.
        let b_card = state
            .battlefield()
            .find(|card| card.controller == B)
            .unwrap()
            .reference();
        state.object_mut(b_card).unwrap().definition = test_uuid("ench_giant");
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(
            offers[0].aims,
            vec![AttackRecipient::Player(B), AttackRecipient::Player(C)]
        );

        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            octo,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any,
                minimum: 2,
                maximum: None,
            },
        )
        .unwrap();
        assert!(attacker_offers(&catalog, &state, A).unwrap().is_empty());
    }

    #[test]
    fn temporary_block_capacity_stacks_then_expires_independently_of_other_creatures() {
        use crate::game::combat::declaration_rules::blocker_capacity;
        use crate::game::layers::{current_characteristics, expire_end_of_turn};

        let (catalog, mut state, _, blockers) = setup_block_step(
            &[("attacker", 2, 2)], &[("chosen", 2, 2, false), ("other", 2, 2, false)],
        );
        let (chosen, other) = (blockers[0], blockers[1]);
        let capacity = |state: &State, object| {
            blocker_capacity(&current_characteristics(state, &catalog, object).unwrap().unwrap())
        };
        for _ in 0..2 {
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, chosen, DeclarationRestriction::AdditionalBlockCapacity { count: 1 },
            ).unwrap();
        }
        assert_eq!(capacity(&state, chosen), Some(3));
        assert_eq!(capacity(&state, other), Some(1));
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, chosen, DeclarationRestriction::UnlimitedBlockCapacity,
        ).unwrap();
        assert_eq!(capacity(&state, chosen), None);
        expire_end_of_turn(&mut state);
        assert_eq!(capacity(&state, chosen), Some(1));
    }

    #[test]
    fn cant_attack_source_controller_global_battlefield_blocks_controller_and_planeswalker_only() {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        use crate::game::layers::Modifier;

        const C: SeatId = SeatId(2);
        let pin = "1".repeat(64);
        let ward_uuid = test_uuid("global_attack_ban");
        let ward_def = CardDefinition {
            id: ward_uuid.clone(),
            name: "global_attack_ban".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(
                    format!("{ward_uuid}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                ),
                fixture_ability(
                    format!("{ward_uuid}:static"),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::Battlefield {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![CardType::Creature],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier::default(),
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: vec![
                                DeclarationRestriction::CantAttackSourceController,
                            ],
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            station_symbols: None,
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
            layout: Default::default(),
            secondary_face: None,
        };
        let pw_def = permanent_def("b_planeswalker", vec![CardType::Planeswalker], vec![]);
        let battle_def = permanent_def("b_battle", vec![CardType::Battle], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![creature_def("attacker", 2, 2), ward_def, pw_def, battle_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-declarations-global-vow".into(),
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
                    definition: test_uuid("attacker"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: ward_uuid,
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("b_planeswalker"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("b_battle"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let attacker = state
            .battlefield()
            .find(|card| card.definition == test_uuid("attacker"))
            .unwrap()
            .reference();
        let b_battle = state
            .battlefield()
            .find(|card| card.definition == test_uuid("b_battle"))
            .unwrap()
            .reference();
        state.object_mut(b_battle).unwrap().battle_protector = Some(B);
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: b_battle,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: B,
        });
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, attacker);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C), battle_aim]);
        state.player_mut(C).unwrap().attack_truces.insert(A);
        assert_eq!(attacker_offers(&catalog, &state, A).unwrap()[0].aims, vec![battle_aim]);
        state.begin_player_turn(B).unwrap();
        assert!(state.player(C).unwrap().attack_truces.contains(&A));
        state.begin_player_turn(C).unwrap();
        assert!(state.player(C).unwrap().attack_truces.is_empty());
    }

    #[test]
    fn requires_another_blocker_rejects_solo_and_allows_paired_and_unrelated() {
        // Solo blocker with RequiresAnotherBlocker is pruned from offers and rejected.
        let (catalog, mut state, attackers, blockers) =
            setup_block_step(&[("a1", 2, 2)], &[("lonely", 2, 2, false)]);
        let a1 = attackers[0];
        let lonely = blockers[0];
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert!(offers.is_empty());
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: lonely,
                    attacker: a1,
                }],
            )
            .is_err()
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());

        // Paired block with another creature is allowed; solo block by lonely is still rejected;
        // solo block by the unrelated creature is unaffected.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("a1", 2, 2), ("a2", 2, 2)],
            &[("lonely", 2, 2, false), ("partner", 2, 2, false)],
        );
        let (a1, _a2) = (attackers[0], attackers[1]);
        let (lonely, partner) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.len(), 2);
        let problem =
            blocking_problem_with_costs(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, &offers, BTreeSet::new()).unwrap();
        assert!(
            problem
                .restrictions
                .contains(&Restriction::RequiresAnother { source: lonely })
        );
        assert!(
            !problem
                .restrictions
                .contains(&Restriction::RequiresAnother { source: partner })
        );

        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: lonely,
                    attacker: a1,
                }],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: partner,
                    attacker: a1,
                }],
            )
            .is_ok()
        );

        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("a1", 2, 2), ("a2", 2, 2)],
            &[("lonely", 2, 2, false), ("partner", 2, 2, false)],
        );
        let (a1, a2) = (attackers[0], attackers[1]);
        let (lonely, partner) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: lonely,
                        attacker: a1,
                    },
                    BlockAssignment {
                        blocker: partner,
                        attacker: a2,
                    },
                ],
            )
            .is_ok()
        );
    }

    #[test]
    fn enlist_declaration_reserves_distinct_donors_and_preserves_receipts() {
        use crate::game::artifacts::{Operation, fixture_catalog_v6, quantity::{
            AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, PaidObjectCharacteristic,
        }};
        use crate::game::combat::{self, CombatPrompt, enlist};
        use crate::game::events::{self, Cardinality, EventKind, SourceRoster, Subscription, Timing,
            TriggerReceiptId, ZoneProposal};
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject, Step};
        use crate::game::wire::{ChoiceInput, Selection, Target};

        let build = |name: &str, observe: bool| {
            let mut card = creature_def(name, 2, 3);
            card.keywords.extend([Keyword::Haste, Keyword::Vigilance]);
            let trigger = format!("{}:trigger:front:n1", card.id);
            card.abilities.push(fixture_ability(
                format!("{}:static:front:n1", card.id), AbilityKind::EnlistAsAttacks { linked_program: trigger.clone() },
                vec![], vec![],
            ));
            let kind = |reflexive| AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::SelfEnlisted { reflexive },
                cardinality: Cardinality::EachMember, intervening: None, limit: None,
            }) };
            card.abilities.push(fixture_ability(trigger, kind(true), vec![], vec![Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power, read: ObjectRead::CurrentOrDeparture,
                }),
                toughness: AmountExpr::Fixed(0), keywords: vec![],
            }]));
            if observe {
                card.abilities.push(fixture_ability(format!("{}:trigger:front:n2", card.id), kind(false), vec![],
                    vec![Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::Scry { count: 2 } }]));
            }
            card
        };
        let first = build("enlist_first", true);
        let second = build("enlist_second", false);
        let mut donor_definition = creature_def("enlist_donor", 4, 5);
        donor_definition.keywords.extend([Keyword::Haste, Keyword::Defender]);
        let away_definition = creature_def("enlist_away", 5, 5);
        let catalog = fixture_catalog_v6(vec![first, second, donor_definition, away_definition]).unwrap();
        let make_card = |name, seat| FixtureCard {
            definition: test_uuid(name), owner: seat, controller: seat, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "enlist-receipt".into(), seed: 1, first_player: A, config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![make_card("enlist_first", A), make_card("enlist_second", A),
                make_card("enlist_donor", A), make_card("enlist_away", B)],
        }).unwrap();
        let find = |name| state.battlefield().find(|card| card.definition == test_uuid(name)).unwrap().reference();
        let (first, second, donor, away) = (find("enlist_first"), find("enlist_second"), find("enlist_donor"), find("enlist_away"));
        state.scheduler.turn.step = Step::DeclareAttackers;
        begin_combat(&mut state);
        let prompt = CombatPrompt::Attackers;
        let issued = combat::offer(&catalog, &state, A, prompt).unwrap();
        let donor_target = |object| ChoiceValue::Target { target: Target::Object { object } };
        let donor_slot = issued.choices.iter().find(|slot| slot.id == enlist_slot(first, 0)).unwrap();
        assert!(donor_slot.options.contains(&donor_target(donor)));
        assert!(!donor_slot.options.contains(&donor_target(away)));
        assert!(!donor_slot.options.contains(&donor_target(first)));
        let attack = |object| ChoiceInput {
            slot: combat::declaration_slot_id(object),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        };
        let enlist = |object, donor| ChoiceInput { slot: enlist_slot(object, 0), values: vec![donor_target(donor)] };
        let checkpoint = state.clone();
        for choices in [
            vec![attack(first), enlist(first, away)],
            vec![attack(first), enlist(second, donor)],
            vec![attack(first), attack(second), enlist(first, second)],
            vec![attack(first), attack(second), enlist(first, donor), enlist(second, donor)],
        ] {
            assert!(combat::submit(&catalog, &mut state, A, prompt, &Selection { choices }).is_err());
            assert_eq!(state, checkpoint);
        }
        let mut selection = Selection { choices: vec![attack(first), enlist(first, donor)] };
        let mut replay = checkpoint;
        combat::submit(&catalog, &mut state, A, prompt, &selection).unwrap();
        selection.choices.reverse();
        combat::submit(&catalog, &mut replay, A, prompt, &selection).unwrap();
        assert_eq!(state, replay);
        assert!(!state.object(first).unwrap().tapped);
        assert!(state.object(donor).unwrap().tapped);
        assert!(!combat::current_attackers(&state).any(|object| object == donor));
        enlist::validate_restored(&catalog, &state).unwrap();
        let receipt = events::journal(&state).iter().find_map(|row| match &row.kind {
            EventKind::Combat(CombatEvent::Enlisted { receipt }) => Some((row.id, receipt.clone())),
            _ => None,
        }).unwrap();
        let discoveries = events::journal(&state).iter().filter_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } if occurrence.cause == receipt.0 => Some(occurrence.clone()),
            _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(discoveries.len(), 2);
        for occurrence in &discoveries {
            events::validate_trigger_receipt(&state, &catalog, occurrence).unwrap();
        }
        let reflexive = discoveries.iter().find(|trigger| trigger.ability == receipt.1.program).unwrap();
        assert_eq!(events::bound_enlist_donor(&state, &catalog, receipt.0, first, A, &reflexive.card,
            &reflexive.ability, true), Some(donor));
        assert!(events::bound_enlist_donor(&state, &catalog, receipt.0, second, A, &reflexive.card,
            &reflexive.ability, true).is_none());
        assert!(events::bound_enlist_donor(&state, &catalog, receipt.0, first, B, &reflexive.card,
            &reflexive.ability, true).is_none());

        // The donor changes after payment and then leaves. The pump uses its
        // actual last-known power and keeps the source's original incarnation.
        crate::game::layers::add_until_end_of_turn_set(&mut state, &catalog, &[donor],
            crate::game::layers::Modifier { power: -1, ..Default::default() }).unwrap();
        let proposal = ZoneProposal::for_object(&state, donor, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(events::departure(&state, donor).unwrap()
            .quantity(&events::QuantityDemand::SourceStat(EffectiveStat::Power)).unwrap().value, Some(3));
        let frame = StackEntry {
            id: crate::game::state::StackId(1), note: None, public_announcement: None,
            paid_cost: None, previous_effect_result: None, action_announcement: None,
            counter_target_snapshot: None, is_copy: false, ward_payment: None,
            trigger_context: reflexive.context, trigger_source_damage: reflexive.source_damage,
            triggered_modes: vec![], triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, trigger_occurrence: Some(TriggerReceiptId {
                id: reflexive.id, cause: reflexive.cause, discovery: reflexive.discovery,
            }),
            object: StackObject { controller: A, kind: StackKind::TriggeredAbility, source: Some(first),
                program: ProgramRef { card: reflexive.card.clone(), ability: Some(reflexive.ability.clone()) },
                targets: vec![] },
            instruction: 0, targets_checked: true, reflexive_body: vec![], reflexive_paid_x: None,
        };
        state.scheduler.stack.push(frame.clone());
        crate::game::effects::resolve_next_instruction(&mut state, &catalog, &frame).unwrap();
        assert_eq!(crate::game::layers::read_target_stat(&state, &catalog, first, EffectiveStat::Power).unwrap(),
            Some(5));
    }

    #[test]
    fn exert_on_attack_skips_next_untap_fires_linked_trigger_and_enforces_v2_once_per_turn() {
        use crate::game::artifacts::{Operation, fixture_catalog_v6};
        use crate::game::events::{Cardinality, EventKind, SourceRoster, Subscription, Timing};

        let make_exerter = |id: &str, key: &str, requires_unexerted_this_turn: bool, vigilance: bool| {
            let mut def = creature_def(id, 2, 1);
            def.keywords.push(Keyword::Haste);
            if vigilance {
                def.keywords.push(Keyword::Vigilance);
            }
            def.abilities.push(fixture_ability(
                format!("{}:exert_static", def.id),
                AbilityKind::ExertAsAttacks {
                    spec: ExertAsAttacksSpec {
                        result_semantic_key: key.to_owned(),
                        requires_unexerted_this_turn,
                    },
                },
                vec![],
                vec![],
            ));
            def.abilities.push(fixture_ability(
                key.to_owned(),
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::SelfExerted {
                            linked_program: key.to_owned(),
                        },
                        cardinality: Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }),
                },
                vec![],
                vec![Operation::Draw { amount: 1 }],
            ));
            def
        };

        let key_nef = format!("{}:trigger:front:n2", test_uuid("nef"));
        let key_cel = format!("{}:trigger:front:n1", test_uuid("cel"));
        let catalog = fixture_catalog_v6(vec![
            make_exerter("nef", &key_nef, false, false),
            make_exerter("cel", &key_cel, true, true),
            creature_def("idle", 2, 2),
        ])
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-exert-wave8".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("nef"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("cel"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("idle"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |id: &str| {
            let uuid = test_uuid(id);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let nef = find("nef");
        let cel = find("cel");
        let idle = find("idle");
        begin_combat(&mut state);

        // Offers exist for both before exerting.
        assert_eq!(exert_offers(&catalog, &state, nef).unwrap().len(), 1);
        assert_eq!(exert_offers(&catalog, &state, cel).unwrap().len(), 1);

        let assignments = [
            AttackAssignment {
                attacker: nef,
                defender: B,
                permanent: None,
            },
            AttackAssignment {
                attacker: cel,
                defender: B,
                permanent: None,
            },
        ];

        // Reject exerting a non-attacker, duplicate exert, or wrong linked key atomically.
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(idle, key_nef.to_owned())],
            )
            .is_err()
        );
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(nef, key_nef.to_owned()), (nef, key_nef.to_owned())],
            )
            .is_err()
        );
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(nef, key_cel.to_owned())],
            )
            .is_err()
        );
        assert!(!state.combat.attackers_declared);
        assert!(!state.exerted_this_turn(nef));

        // Exercise the same combat offer and submission as the scheduler.
        use crate::game::combat::{self, CombatPrompt};
        use crate::game::wire::{ChoiceInput, Selection, Target};
        let prompt = CombatPrompt::Attackers;
        let issued = combat::offer(&catalog, &state, A, prompt).unwrap();
        let exert = |object| {
            let slot = issued.choices.iter()
                .find(|slot| slot.id == exert_slot_id(object)).unwrap();
            assert_eq!((slot.min, slot.max, slot.options.len()), (0, 1, 1));
            ChoiceInput { slot: slot.id.clone(), values: slot.options.clone() }
        };
        let attack = |object| ChoiceInput {
            slot: combat::declaration_slot_id(object),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        };
        let mut forged = exert(nef);
        forged.values = vec![ChoiceValue::Option { id: "exert:01".to_owned() }];
        let before = crate::game::events::journal(&state).len();
        for choices in [
            vec![attack(nef), forged],
            vec![attack(nef), exert(cel)],
            vec![attack(nef), exert(nef), exert(nef)],
            vec![attack(nef), ChoiceInput {
                slot: exert_slot_id(idle), values: vec![],
            }],
        ] {
            assert!(combat::submit(&catalog, &mut state, A, prompt, &Selection { choices }).is_err());
            assert!(!state.combat.attackers_declared);
            assert_eq!(crate::game::events::journal(&state).len(), before);
            assert!(!state.exerted_this_turn(nef) && !state.exerted_this_turn(cel));
        }
        let mut declined = state.clone();
        combat::submit(&catalog, &mut declined, A, prompt, &Selection {
            choices: vec![attack(nef), attack(cel)],
        }).unwrap();
        assert!(!declined.exerted_this_turn(nef) && !declined.exerted_this_turn(cel));

        // Reversing the submitted slots must preserve the same ordered receipts.
        let mut replay = state.clone();
        let mut selection = Selection { choices: vec![attack(nef), attack(cel), exert(nef), exert(cel)] };
        combat::submit(&catalog, &mut state, A, prompt, &selection).unwrap();
        selection.choices.reverse();
        combat::submit(&catalog, &mut replay, A, prompt, &selection).unwrap();
        assert_eq!(crate::game::events::journal(&state), crate::game::events::journal(&replay));
        assert!(state.object(nef).unwrap().tapped);
        assert!(!state.object(cel).unwrap().tapped);
        assert!(state.exerted_this_turn(nef));
        assert!(state.exerted_this_turn(cel));
        assert!(state.object(nef).unwrap().skip_untap_for.contains(&A));
        assert!(state.object(cel).unwrap().skip_untap_for.contains(&A));
        assert_eq!(state, replay, "reordered inputs must retain actor-bound durations");
        for source in [nef, cel] {
            assert!(declined.object(source).unwrap().skip_untap_for.is_empty());
            assert_eq!(state.object(source).unwrap().next_untap_skip_steps, 0);
        }
        // Probe expiry on a fork. The next combat below is still on this
        // turn, before the player gets an untap step.
        let mut expiration = state.clone();
        assert!(expiration.expire_actor_untap(B).is_empty());
        assert_eq!(expiration.expire_actor_untap(A), BTreeSet::from([nef, cel]));
        assert!(expiration.expire_actor_untap(A).is_empty());

        let triggered_abilities: BTreeSet<String> = crate::game::events::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence.ability.clone()),
                _ => None,
            })
            .collect();
        assert!(triggered_abilities.contains(&key_nef));
        assert!(triggered_abilities.contains(&key_cel));

        // Re-open combat on the same turn: v1 (nef) stays legal, v2 (cel) is blocked.
        state.set_tapped(nef, false).unwrap();
        begin_combat(&mut state);
        assert_eq!(exert_offers(&catalog, &state, nef).unwrap().len(), 1);
        assert!(exert_offers(&catalog, &state, cel).unwrap().is_empty());
        let next = combat::offer(&catalog, &state, A, prompt).unwrap();
        assert!(next.choices.iter().any(|slot| slot.id == exert_slot_id(nef)));
        assert!(!next.choices.iter().any(|slot| slot.id == exert_slot_id(cel)));
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: cel,
                    defender: B,
                    permanent: None,
                }],
                &[(cel, key_cel.to_owned())],
            )
            .is_err()
        );
    }
}
