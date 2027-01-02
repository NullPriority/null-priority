//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::Keyword;
    use crate::game::combat::{
        CombatDamageTraits, DamageAssignment, DamageOutcomeBreakdown, DamageRecipientKind,
        assign_damage, automatic_damage, begin_damage_step, compute_damage_outcome_breakdown,
        compute_damage_outcome_for_recipient, damage_actors, damage_offers, damage_proposals,
        damage_stage_facts, finish_damage_step, finish_damage_step_with_receipt,
        has_second_damage_step, in_first_strike_step, pending_damage_actor, public_damage_step,
    };
    use crate::game::events::{DamageSource, DamageTarget};
    use crate::game::layers::current_characteristics;
    use np_rules_combat::combat::damage::{
        can_assign_damage_as_unblocked, combat_damage_assignment_amount,
        damage_source_with_traits, has_first_strike, next_damage_step,
        participates_in_damage_step, remaining_creature_lethal, step_metadata,
    };
    use np_rules_combat::host::EffectiveCreature;
    use np_rules_state_data::combat::damage::{DamageStep, DamageStepState};
    use crate::game::state::{
        CommanderDesignationId, ObjectRef, PhysicalCardId, SeatId, State,
    };
    use std::collections::BTreeSet;

    #[test]
    fn damage_step_sequencing_handles_first_strike_and_ordinary_steps() {
        assert_eq!(next_damage_step(None, false).unwrap(), DamageStep::Ordinary);
        assert_eq!(next_damage_step(None, true).unwrap(), DamageStep::FirstStrike);
        assert_eq!(step_metadata(DamageStep::FirstStrike), (1, true));
        assert_eq!(step_metadata(DamageStep::Ordinary), (1, false));
        assert_eq!(step_metadata(DamageStep::OrdinaryAfterFirstStrike), (2, false));

        let done_first = DamageStepState {
            step: DamageStep::FirstStrike,
            actors: Vec::new(),
            cursor: 0,
            assignments: Vec::new(),
            finished: true,
            receipt: None,
        };
        assert_eq!(
            next_damage_step(Some(&done_first), true).unwrap(),
            DamageStep::OrdinaryAfterFirstStrike
        );
        let unfinished_first = DamageStepState {
            finished: false,
            ..done_first
        };
        assert!(next_damage_step(Some(&unfinished_first), true).is_err());
    }

    #[test]
    fn lethal_and_damage_outcome_breakdowns_cover_all_combat_keywords() {
        assert_eq!(remaining_creature_lethal(4, 0, false), 4);
        assert_eq!(remaining_creature_lethal(4, 2, false), 2);
        assert_eq!(remaining_creature_lethal(4, 0, true), 1);
        assert_eq!(remaining_creature_lethal(4, 4, true), 0);
        assert_eq!(remaining_creature_lethal(-1, 0, true), 0);

        let player = DamageTarget::Player(SeatId(1));
        let creature = DamageTarget::Object(crate::game::combat::test_obj(9, 1));
        let commander = CommanderDesignationId(PhysicalCardId(77));

        let infect_lifelink = CombatDamageTraits {
            lifelink: true,
            infect: true,
            toxic: 2,
            commander: Some(commander),
            ..CombatDamageTraits::default()
        };
        let to_player = compute_damage_outcome_breakdown(infect_lifelink, player, 3, true);
        assert_eq!(to_player.life_loss, 0);
        assert_eq!(to_player.poison_counters, 5);
        assert_eq!(to_player.lifelink_gain, 3);
        assert_eq!(to_player.commander_damage, Some((commander, 3)));

        let noncombat = compute_damage_outcome_breakdown(infect_lifelink, player, 3, false);
        assert_eq!(noncombat.poison_counters, 3);
        assert_eq!(noncombat.commander_damage, None);

        let to_creature = compute_damage_outcome_breakdown(infect_lifelink, creature, 3, true);
        assert_eq!(to_creature.marked_damage, 0);
        assert_eq!(to_creature.minus_one_counters, 3);
        assert_eq!(to_creature.lifelink_gain, 3);

        let wither = CombatDamageTraits {
            wither: true,
            deathtouch: true,
            ..CombatDamageTraits::default()
        };
        let withered = compute_damage_outcome_breakdown(wither, creature, 2, true);
        assert_eq!(withered.marked_damage, 0);
        assert_eq!(withered.minus_one_counters, 2);
        assert!(!withered.deathtouch_mark);

        let ordinary = CombatDamageTraits {
            deathtouch: true,
            ..CombatDamageTraits::default()
        };
        let hit = compute_damage_outcome_breakdown(ordinary, creature, 1, true);
        assert_eq!(hit.marked_damage, 1);
        assert!(hit.deathtouch_mark);

        assert_eq!(
            compute_damage_outcome_breakdown(infect_lifelink, player, 0, true),
            DamageOutcomeBreakdown::default()
        );

        let pw = compute_damage_outcome_for_recipient(
            infect_lifelink,
            creature,
            DamageRecipientKind::PLANESWALKER,
            3,
            true,
        );
        assert_eq!(pw.loyalty_counters_removed, 3);
        assert_eq!(pw.defense_counters_removed, 0);
        assert_eq!(pw.marked_damage, 0);
        assert_eq!(pw.minus_one_counters, 0);
        assert!(!pw.deathtouch_mark);
        assert_eq!(pw.lifelink_gain, 3);

        let battle = compute_damage_outcome_for_recipient(
            wither,
            creature,
            DamageRecipientKind::BATTLE,
            4,
            true,
        );
        assert_eq!(battle.defense_counters_removed, 4);
        assert_eq!(battle.loyalty_counters_removed, 0);
        assert_eq!(battle.marked_damage, 0);
        assert_eq!(battle.minus_one_counters, 0);
        assert!(!battle.deathtouch_mark);

        let animated_pw = compute_damage_outcome_for_recipient(
            ordinary,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: true,
                battle: false,
            },
            2,
            true,
        );
        assert_eq!(animated_pw.marked_damage, 2);
        assert!(animated_pw.deathtouch_mark);
        assert_eq!(animated_pw.loyalty_counters_removed, 2);

        let animated_battle = compute_damage_outcome_for_recipient(
            wither,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: false,
                battle: true,
            },
            2,
            true,
        );
        assert_eq!(animated_battle.minus_one_counters, 2);
        assert_eq!(animated_battle.marked_damage, 0);
        assert_eq!(animated_battle.defense_counters_removed, 2);

        // CR 120.3c/d/e/h: triple-type creature + planeswalker + battle applies all three.
        let tri_role = compute_damage_outcome_for_recipient(
            ordinary,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: true,
                battle: true,
            },
            3,
            true,
        );
        assert_eq!(tri_role.marked_damage, 3);
        assert!(tri_role.deathtouch_mark);
        assert_eq!(tri_role.loyalty_counters_removed, 3);
        assert_eq!(tri_role.defense_counters_removed, 3);
    }

    #[test]
    fn first_strike_double_strike_and_ordinary_step_participation() {
        let fs = crate::game::combat::test_obj(1, 1);
        let ds = crate::game::combat::test_obj(2, 1);
        let ordinary = crate::game::combat::test_obj(3, 1);
        let late_entrant = crate::game::combat::test_obj(4, 1);
        let ordinary_second_damage = BTreeSet::from([ordinary]);

        let fs_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![Keyword::FirstStrike],
        };
        let ds_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![Keyword::DoubleStrike],
        };
        let plain_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![],
        };

        assert!(has_first_strike(&fs_creature));
        assert!(has_first_strike(&ds_creature));
        assert!(!has_first_strike(&plain_creature));

        // First-strike step: only FirstStrike and DoubleStrike participate.
        assert!(participates_in_damage_step(&ordinary_second_damage, fs, &fs_creature, DamageStep::FirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ds, &ds_creature, DamageStep::FirstStrike));
        assert!(!participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::FirstStrike));

        // Ordinary-after-first-strike step: DoubleStrike and roster members participate.
        assert!(!participates_in_damage_step(&ordinary_second_damage, fs, &fs_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ds, &ds_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(!participates_in_damage_step(&ordinary_second_damage, late_entrant, &plain_creature, DamageStep::OrdinaryAfterFirstStrike));

        // Ordinary step without first strike: every combatant participates.
        assert!(participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::Ordinary));
        assert!(participates_in_damage_step(&ordinary_second_damage, late_entrant, &plain_creature, DamageStep::Ordinary));
    }

    #[test]
    fn combat_damage_traits_wire_infect_wither_and_toxic_from_effective() {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
            fixture_ability, fixture_catalog_v6_with_tokens,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

        let pin = "1".repeat(64);
        let uuid = "00000000-0000-0000-0000-000000000101".to_owned();
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: "toxic_striker".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(3),
            toughness: Some(3),
            keywords: vec![
                Keyword::Deathtouch,
                Keyword::Trample,
                Keyword::Lifelink,
                Keyword::Infect,
                Keyword::Wither,
                Keyword::Toxic,
            ],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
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
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "damage-traits-test".into(),
            seed: 1,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![FixtureCard {
                definition: uuid,
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        };
        let state = State::from_fixture(&catalog, fixture).unwrap();
        let card_ref = state.battlefield().next().unwrap().reference();
        let creature = EffectiveCreature {
            power: 3,
            toughness: 3,
            keywords: vec![
                Keyword::Deathtouch,
                Keyword::Trample,
                Keyword::Lifelink,
                Keyword::Infect,
                Keyword::Wither,
                Keyword::Toxic,
                Keyword::Toxic,
            ],
        };
        let traits = CombatDamageTraits::from_effective(&state, &creature, None);
        assert!(traits.deathtouch);
        assert!(traits.trample);
        assert!(traits.lifelink);
        assert!(traits.infect);
        assert!(traits.wither);
        assert_eq!(traits.toxic, 2);

        let facts = current_characteristics(&state, &catalog, card_ref).unwrap().unwrap();
        let src = damage_source_with_traits(
            &super::super::runtime_host::RuntimeCombatHost,
            &state,
            &catalog,
            &facts,
            None,
        )
        .unwrap();
        assert!(src.keywords.infect);
        assert!(src.keywords.wither);
        assert_eq!(src.keywords.toxic, 1);
    }

    #[test]
    fn temporary_combat_toughness_uses_current_toughness_without_setting_power() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::combat::declaration_rules::DeclarationRestriction;
        use crate::game::layers::{add_declaration_restriction_until_end_of_turn, effective_creature, expire_end_of_turn};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
        let id = "00000000-0000-0000-0000-000000000563";
        let catalog = fixture_catalog_v6(vec![as_unblocked_test_card(id,"Durable",1,4,vec![],false)]).unwrap();
        let actor = SeatId(0);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "temporary-combat-assignment".into(), seed: 1, first_player: actor,
            config: GameConfig::default(),
            players: ["A","B"].into_iter().map(|label|FixturePlayer { label:label.into(),life:40 }).collect(),
            cards: vec![FixtureCard { definition:id.into(),owner:actor,controller:actor,
                zone:Zone::Battlefield,tapped:false,commander:false }],
        }).unwrap();
        let object = state.battlefield().next().unwrap().reference();
        let amount = |state: &State| {
            let effective = effective_creature(state,&catalog,object).unwrap().unwrap();
            assert_eq!(effective.power,1);
            let effective = EffectiveCreature {
                power: effective.power,
                toughness: effective.toughness,
                keywords: effective.keywords,
            };
            combat_damage_assignment_amount(
                &super::super::runtime_host::RuntimeCombatHost,
                &catalog,
                state,
                object,
                &effective,
            )
            .unwrap()
        };
        assert_eq!(amount(&state),1);
        add_declaration_restriction_until_end_of_turn(&mut state,&catalog,object,
            DeclarationRestriction::AssignCombatDamageUsingToughness).unwrap();
        assert_eq!(amount(&state),4);
        crate::game::layers::add_until_end_of_turn(&mut state,&catalog,object,
            crate::game::layers::Modifier { toughness:2,..Default::default() }).unwrap();
        assert_eq!(amount(&state),6);
        expire_end_of_turn(&mut state);
        assert_eq!(amount(&state),1);
    }

    fn as_unblocked_test_card(
        uuid: &str,
        name: &str,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
        as_unblocked: bool,
    ) -> crate::game::artifacts::CardDefinition {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
            fixture_ability,
        };
        let pin = "1".repeat(64);
        let mut abilities = vec![fixture_ability(
            format!("{uuid}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        if as_unblocked {
            abilities.push(fixture_ability(
                format!("{uuid}:as_unblocked"),
                AbilityKind::AssignCombatDamageAsUnblocked,
                vec![],
                vec![],
            ));
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.to_owned(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 5,
                colored: [0, 0, 0, 0, 2, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn as_unblocked_assignment_allows_player_or_blocker_preserves_block_and_respects_phasing() {
        use super::super::{Attack, AttackAssignment, Block, BlockAssignment};
        use crate::game::artifacts::fixture_catalog_v6_with_tokens;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

        let wurm_id = "00000000-0000-0000-0000-000000000201";
        let blocker_id = "00000000-0000-0000-0000-000000000202";
        let trampler_id = "00000000-0000-0000-0000-000000000203";
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                as_unblocked_test_card(wurm_id, "Deathcoil Wurm", 7, 6, vec![], true),
                as_unblocked_test_card(blocker_id, "Blocker", 2, 3, vec![], false),
                as_unblocked_test_card(
                    trampler_id,
                    "As-Unblocked Trampler",
                    7,
                    6,
                    vec![Keyword::Trample],
                    true,
                ),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "as-unblocked-test".into(),
            seed: 1,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: wurm_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: blocker_id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: trampler_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find_ref = |definition: &str| {
            state
                .battlefield()
                .find(|card| card.definition == definition)
                .expect("fixture permanent on battlefield")
                .reference()
        };
        let wurm = find_ref(wurm_id);
        let blocker = find_ref(blocker_id);
        let trampler = find_ref(trampler_id);

        assert!(can_assign_damage_as_unblocked(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, wurm).unwrap());
        assert!(!can_assign_damage_as_unblocked(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, blocker).unwrap());

        // An acquired permission follows the current recipient, and expires.
        crate::game::layers::add_until_end_of_turn(&mut state, &catalog, blocker,
            crate::game::layers::Modifier {
                power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![],
                protection: vec![],
                granted_abilities: vec![
                    crate::game::artifacts::continuous::GrantedAbility::AssignCombatDamageAsUnblocked
                ],
            }).unwrap();
        assert!(can_assign_damage_as_unblocked(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, blocker).unwrap());
        crate::game::layers::expire_end_of_turn(&mut state);
        assert!(!can_assign_damage_as_unblocked(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, blocker).unwrap());

        // Set up blocked Deathcoil Wurm while preserving blocked status.
        state.combat.attacking_player = Some(SeatId(0));
        state.combat.attacks.push(Attack {
            assignment: AttackAssignment {
                attacker: wurm,
                defender: SeatId(1),
                permanent: None,
            },
            was_blocked: true,
            recipient_removed: false,
            entry_receipt: None,
        });
        state.combat.blocks.push(Block {
            assignment: BlockAssignment {
                blocker,
                attacker: wurm,
            },
            controller: SeatId(1),
        });
        state.combat.damage = Some(DamageStepState {
            step: DamageStep::Ordinary,
            actors: vec![SeatId(0), SeatId(1)],
            cursor: 0,
            assignments: Vec::new(),
            finished: false,
            receipt: None,
        });

        let options = damage_offers(&catalog, &state, SeatId(0)).unwrap();
        assert_eq!(options.len(), 1);
        assert_eq!(options[0].source, wurm);
        assert_eq!(options[0].amount, 7);
        assert_eq!(
            options[0].targets,
            vec![DamageTarget::Object(blocker), DamageTarget::Player(SeatId(1))]
        );

        // CR 510.1c without trample rejects partial split between blocker and player.
        let split_err = assign_damage(
            &catalog,
            &mut state,
            SeatId(0),
            &[
                DamageAssignment { source: wurm, target: DamageTarget::Object(blocker), amount: 3 },
                DamageAssignment { source: wurm, target: DamageTarget::Player(SeatId(1)), amount: 4 },
            ],
        );
        assert!(split_err.is_err());

        // Assigning all damage to the blocker remains legal.
        let mut to_blocker = state.clone();
        assign_damage(
            &catalog,
            &mut to_blocker,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Object(blocker),
                amount: 7,
            }],
        )
        .unwrap();

        // Assigning all damage to defending player is legal and preserves the block for blocker damage.
        let mut to_player = state.clone();
        assign_damage(
            &catalog,
            &mut to_player,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        assert!(to_player.combat.attacks[0].was_blocked);
        let blocker_offers = damage_offers(&catalog, &to_player, SeatId(1)).unwrap();
        assert_eq!(blocker_offers.len(), 1);
        assert_eq!(blocker_offers[0].source, blocker);
        assert_eq!(blocker_offers[0].targets, vec![DamageTarget::Object(wurm)]);

        // Departed blockers without trample leave an explicit choice of 0 or all damage.
        let mut departed = state.clone();
        departed.combat.blocks.clear();
        assert!(automatic_damage(&catalog, &departed, SeatId(0)).unwrap().is_none());
        let mut choose_zero = departed.clone();
        assign_damage(&catalog, &mut choose_zero, SeatId(0), &[]).unwrap();
        let mut choose_all = departed.clone();
        assign_damage(
            &catalog,
            &mut choose_all,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        assert!(
            assign_damage(
                &catalog,
                &mut departed,
                SeatId(0),
                &[DamageAssignment {
                    source: wurm,
                    target: DamageTarget::Player(SeatId(1)),
                    amount: 3,
                }],
            )
            .is_err()
        );

        // With trample, both full bypass and lethal-then-spill are legal; sub-lethal split fails.
        let mut trample_state = state.clone();
        trample_state.combat.attacks[0].assignment.attacker = trampler;
        trample_state.combat.blocks[0].assignment.attacker = trampler;
        let mut trample_bypass = trample_state.clone();
        assign_damage(
            &catalog,
            &mut trample_bypass,
            SeatId(0),
            &[DamageAssignment {
                source: trampler,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        let mut trample_split = trample_state.clone();
        assign_damage(
            &catalog,
            &mut trample_split,
            SeatId(0),
            &[
                DamageAssignment { source: trampler, target: DamageTarget::Object(blocker), amount: 3 },
                DamageAssignment { source: trampler, target: DamageTarget::Player(SeatId(1)), amount: 4 },
            ],
        )
        .unwrap();
        assert!(
            assign_damage(
                &catalog,
                &mut trample_state,
                SeatId(0),
                &[
                    DamageAssignment { source: trampler, target: DamageTarget::Object(blocker), amount: 2 },
                    DamageAssignment { source: trampler, target: DamageTarget::Player(SeatId(1)), amount: 5 },
                ],
            )
            .is_err()
        );

        // Phased-out source loses the static ability.
        state.object_mut(wurm).unwrap().phased_out = true;
        assert!(!can_assign_damage_as_unblocked(&super::super::runtime_host::RuntimeCombatHost, &catalog, &state, wurm).unwrap());
    }
}
