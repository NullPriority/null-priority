#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;



pub(super) fn activation_regression_fixture(
    id: &str,
    kind: CardType,
    access: crate::game::artifacts::ActivationAccess,
    tap: bool,
    generic: u16,
    targets: Vec<TargetRequirement>,
    operation: Operation,
) -> CardDefinition {
    let mut creature = card(id, "Activation Fixture", kind, ManaColor::Green);
    creature
        .abilities
        .push(crate::game::artifacts::fixture_ability(
            format!("{id}:activation"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: fixed_cost(generic),
                        tap_source: tap,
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
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets,
            vec![operation],
        ));
    creature
}

#[test]
fn public_power_double_uses_noncontroller_mana_and_restores_its_stack() {
    use crate::game::artifacts::{
        ActivationAccess,
        instruction::{MultipliedStat, MultiplyStatsTarget},
    };
    let source = activation_regression_fixture(
        ISAMARU,
        CardType::Creature,
        ActivationAccess::BattlefieldAnyPlayer,
        false,
        4,
        vec![],
        Operation::MultiplyStats {
            target: MultiplyStatsTarget::Source,
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: vec![],
        },
    );
    let mut wrong = source.clone();
    wrong.abilities.last_mut().unwrap().instructions = vec![Operation::DestroySource];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
    let mut game = v6_game(
        vec![
            source,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        std::iter::once(fixture_card(ISAMARU, B, Zone::Battlefield))
            .chain((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)))
            .collect(),
    );
    let source = stable_object(&game, ISAMARU);
    let forests: Vec<_> = game.state.battlefield()
        .filter(|card| card.definition == FOREST)
        .map(|card| card.reference())
        .collect();
    let activate = |action: &Action| {
        matches!(action,
        Action::Activate { source: actual, .. } if *actual == source)
    };
    for forest in forests {
        let mana = command(&game, A, |action| matches!(action,
            Action::Activate { source: actual, .. } if *actual == forest), vec![]);
        game.submit(&mana).unwrap();
    }
    assert_eq!(game.state.player(A).unwrap().mana[ManaColor::Green.index()], 4);
    assert_eq!(game.state.player(B).unwrap().mana, [0; 6]);
    let order = command(&game, A, activate, vec![]);
    game.submit(&order).unwrap();
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let facts = current_characteristics(&game.state, &game.catalog, source)
        .unwrap()
        .unwrap();
    assert_eq!(
        (facts.controller, facts.power, facts.toughness),
        (B, Some(4), Some(2))
    );
}

#[test]
fn activated_growth_reads_target_power_after_restore_and_rejects_land() {
    use crate::game::artifacts::{
        ActivationAccess,
        quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic},
    };
    let amount = AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
        slot: 0,
        characteristic: PaidObjectCharacteristic::Power,
    });
    let source = activation_regression_fixture(
        ISAMARU,
        CardType::Creature,
        ActivationAccess::BattlefieldController,
        true,
        0,
        vec![TargetRequirement::Creature],
        Operation::ModifyTargetDynamic {
            target: 0,
            power: amount.clone(),
            toughness: amount,
            keywords: vec![],
            up_to: None,
            condition: None,
        },
    );
    let mut game = v6_game(
        vec![
            source,
            card(
                ELVES,
                "Target Fixture",
                CardType::Creature,
                ManaColor::Green,
            ),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(FOREST, B, Zone::Battlefield),
        ],
    );
    let source = stable_object(&game, ISAMARU);
    let creature = stable_object(&game, ELVES);
    let land = stable_object(&game, FOREST);
    let activate = |action: &Action| {
        matches!(action,
        Action::Activate { source: actual, .. } if *actual == source)
    };
    let wrong = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: land })],
    );
    let before = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), before);
    let order = command(
        &game,
        A,
        activate,
        vec![target(Target::Object { object: creature })],
    );
    game.submit(&order).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let facts = current_characteristics(&game.state, &game.catalog, creature)
        .unwrap()
        .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(4), Some(4)));
}

#[test]
fn two_x_tap_shield_prevents_only_announced_x_after_restore() {
    use crate::game::artifacts::{
        ActivationAccess,
        instruction::{DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject},
        quantity::{AmountExpr, BoundAmountRef},
    };
    let mut shield = activation_regression_fixture(
        ISAMARU,
        CardType::Artifact,
        ActivationAccess::BattlefieldController,
        true,
        0,
        vec![TargetRequirement::AnyTarget],
        Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Target { slot: 0 },
            mode: DamagePreventionMode::Amount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
            aftermath: None,
        },
    );
    shield.abilities[1].costs = Some(CostSpec {
        x_units: 2,
        ..Default::default()
    });
    let mut damage = card(BOLT, "Damage Fixture", CardType::Instant, ManaColor::Red);
    damage.mana_cost = Some(fixed_cost(0));
    damage.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    damage.abilities[0].instructions = vec![Operation::Damage {
        amount: 2,
        target: 0,
    }];
    let mut game = v6_game(
        vec![
            shield,
            damage,
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield),
        ],
    );
    let forests: Vec<_> = game
        .state
        .battlefield()
        .filter(|card| card.definition == FOREST)
        .map(|card| card.reference())
        .collect();
    for forest in forests {
        let mana = command(
            &game,
            A,
            |action| {
                matches!(action,
            Action::Activate { source, .. } if *source == forest)
            },
            vec![],
        );
        game.submit(&mana).unwrap();
    }
    let cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Player { seat: A })],
    );
    game.submit(&cast).unwrap();
    let source = stable_object(&game, ISAMARU);
    let order = command(
        &game,
        A,
        |action| {
            matches!(action,
        Action::Activate { source: actual, .. } if *actual == source)
        },
        vec![
            target(Target::Player { seat: A }),
            choice("x", vec![ChoiceValue::Number { value: 1 }]),
        ],
    );
    game.submit(&order).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    assert_eq!(game.state.player(A).unwrap().mana, [0; 6]);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(game.state.player(A).unwrap().life, 39);
}

#[test]
fn defender_activation_grants_snapshot_permission_and_exact_blocker_exception() {
    use crate::game::artifacts::{ActivationAccess, ControllerRelation, Keyword};
    use crate::game::combat::declaration_rules::DeclarationRestriction;
    let allow = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Defender],
        ..Default::default()
    };
    let own_defenders = ObjectPredicate {
        controller: ControllerRelation::ContextController,
        ..allow.clone()
    };
    let grant = DeclarationRestriction::CanAttackWithDefender;
    let source = activation_regression_fixture(
        ISAMARU,
        CardType::Creature,
        ActivationAccess::BattlefieldController,
        false,
        0,
        vec![],
        Operation::GrantSetDeclarationRestriction {
            predicate: own_defenders,
            restriction: grant.clone(),
        },
    );
    let evasion = DeclarationRestriction::CantBeBlockedExcept { allow };
    let runner = activation_regression_fixture(
        ELVES,
        CardType::Creature,
        ActivationAccess::BattlefieldController,
        false,
        0,
        vec![],
        Operation::GrantSelfDeclarationRestriction {
            restriction: evasion.clone(),
        },
    );
    let wall_id = "40000000-0000-0000-0000-000000000084";
    let mut wall = card(
        wall_id,
        "Defender Fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    wall.keywords = vec![Keyword::Defender];
    let mut game = v6_game(
        vec![source, runner, wall],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(wall_id, A, Zone::Battlefield),
            fixture_card(wall_id, B, Zone::Battlefield),
        ],
    );
    let own = game
        .state
        .battlefield()
        .find(|card| card.definition == wall_id && card.controller == A)
        .unwrap()
        .reference();
    let other = game
        .state
        .battlefield()
        .find(|card| card.definition == wall_id && card.controller == B)
        .unwrap()
        .reference();
    let source = stable_object(&game, ISAMARU);
    let runner = stable_object(&game, ELVES);
    for permanent in [source, runner] {
        let order = command(
            &game,
            A,
            |action| {
                matches!(action,
            Action::Activate { source, .. } if *source == permanent)
            },
            vec![],
        );
        game.submit(&order).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
    }
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let facts = |object| {
        current_characteristics(&game.state, &game.catalog, object)
            .unwrap()
            .unwrap()
    };
    assert!(facts(own).declaration_rules.contains(&grant));
    assert!(!facts(other).declaration_rules.contains(&grant));
    assert!(!facts(source).declaration_rules.contains(&grant));
    assert!(facts(runner).declaration_rules.contains(&evasion));
}

#[test]
fn activated_draw_reveals_only_its_committed_card_and_discards_only_nonland() {
    use crate::game::artifacts::ActivationAccess;
    for (drawn, destination) in [(FOREST, Zone::Hand), (ELVES, Zone::Graveyard)] {
        let source = activation_regression_fixture(
            ISAMARU,
            CardType::Creature,
            ActivationAccess::BattlefieldController,
            true,
            0,
            vec![],
            Operation::DrawRevealDiscardNonland,
        );
        let mut hidden = card(BOLT, "Hidden Fixture", CardType::Instant, ManaColor::Red);
        hidden.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        let mut game = v6_game(
            vec![
                source,
                hidden,
                card(
                    ELVES,
                    "Nonland Fixture",
                    CardType::Creature,
                    ManaColor::Green,
                ),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            vec![
                fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(drawn, A, Zone::Library),
            ],
        );
        let source = stable_object(&game, ISAMARU);
        let order = command(
            &game,
            A,
            |action| {
                matches!(action,
            Action::Activate { source: actual, .. } if *actual == source)
            },
            vec![],
        );
        game.submit(&order).unwrap();
        game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        let result = pass(&mut game, B);
        let reveals: Vec<_> = result
            .events
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::HandRevealed { owner: A, contents } => Some(contents),
                _ => None,
            })
            .collect();
        assert_eq!(reveals.len(), 1);
        assert_eq!(reveals[0].len(), 1);
        assert_eq!(reveals[0][0].definition, drawn);
        assert!(
            game.state
                .cards()
                .any(|card| card.definition == drawn && card.zone == destination)
        );
        assert!(
            game.state
                .cards()
                .any(|card| card.definition == BOLT && card.zone == Zone::Hand)
        );
        assert_eq!(
            result
                .events
                .iter()
                .filter(|row| matches!(&row.kind, EventKind::EffectDiscarded {
            owner: A, members, .. } if members.len() == 1))
                .count(),
            usize::from(destination == Zone::Graveyard)
        );
    }
}

#[test]
fn paid_aura_shield_and_redirection_bind_the_current_enchanted_incarnation() {
    use crate::game::artifacts::activation_requirements::SourceCounterCost;
    use crate::game::artifacts::attachment::{AuraEnchant, creature_predicate};
    use crate::game::artifacts::instruction::{
        DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
        DamageRedirectionDestination, DamageRedirectionScope,
    };
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::{ControllerRelation, CounterKind, fixture_ability};
    use crate::game::events::{
        self, CounterDirection, DamageKeywords, DamageProgress, DamageProposal, DamageSource,
        DamageTarget, ResolvedCounterLeg,
    };
    const AURA: &str = "a73f837c-31c9-4d1b-af94-6ca2392baab2";
    for redirect in [false, true] {
        let mut aura = v6_card(
            AURA,
            "Paid attachment effect",
            CardType::Enchantment,
            ManaColor::White,
            Some(fixed_cost(0)),
        );
        aura.subtypes.push("aura".into());
        let enchant = AuraEnchant {
            ability: format!("{AURA}:static:front:n1"),
            predicate: Some(creature_predicate(ControllerRelation::Any, true)),
            player: None,
        };
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
        activation.result = ActivationResult::Stack;
        activation.cost.tap_source = false;
        let plan = if redirect {
            activation.cost.mana = ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            };
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::EnchantedCreature,
                },
                destination: DamageRedirectionDestination::Target { slot: 0 },
                maximum_damage: Some(1),
                consume_on_application: true,
            }
        } else {
            activation.requirements.source_counter = Some(SourceCounterCost {
                counter: CounterKind::Healing,
                amount: 1,
                any_kind: false,
            });
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::EnchantedCreature,
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(1),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        };
        aura.abilities.push(fixture_ability(
            format!("{AURA}:activate"),
            AbilityKind::Activated { activation },
            if redirect {
                vec![TargetRequirement::AnyTarget]
            } else {
                vec![]
            },
            vec![plan],
        ));
        let mut game = v6_game(
            vec![
                aura,
                card(
                    ELVES,
                    "Enchanted creature",
                    CardType::Creature,
                    ManaColor::Green,
                ),
                card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            ],
            vec![
                fixture_card(AURA, A, Zone::Hand),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(PLAINS, A, Zone::Battlefield),
                fixture_card(PLAINS, A, Zone::Battlefield),
            ],
        );
        let host = stable_object(&game, ELVES);
        let cast = command(
            &game,
            A,
            |a| matches!(a, Action::Cast { .. }),
            vec![target(Target::Object { object: host })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let source = stable_object(&game, AURA);
        if !redirect {
            let gate = |a: &Action| matches!(a, Action::Activate { source: subject, .. } if *subject == source);
            assert!(
                !decision(&game, A)
                    .offers
                    .iter()
                    .any(|offer| gate(&offer.action))
            );
            let draft = events::prepare_resolved_counters(
                &game.state,
                vec![ResolvedCounterLeg {
                    object: source,
                    counter: CounterKind::Healing,
                    direction: CounterDirection::Place,
                    amount: 1,
                    cause: None,
                }],
            )
            .unwrap();
            events::commit_counters_with_catalog(&mut game.state, &game.catalog, draft).unwrap();
            // Reissue the offer at the next priority window after committing fixture setup.
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let act = command(
            &game,
            A,
            |a| matches!(a, Action::Activate { source: subject, .. } if *subject == source),
            if redirect {
                vec![target(Target::Player { seat: B })]
            } else {
                vec![]
            },
        );
        game.submit(&act).unwrap();
        if redirect {
            assert_eq!(
                game.state.battlefield()
                    .filter(|card| card.definition == PLAINS && card.tapped)
                    .count(),
                2
            );
        } else {
            assert_eq!(
                game.state.object(source).unwrap().counters
                    .get(CounterKind::Healing.name()).copied().unwrap_or(0),
                0
            );
        }
        pass(&mut game, A);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, B);
        pass(&mut restored, B);
        assert_eq!(snapshot(&game), snapshot(&restored));
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: B,
                keywords: DamageKeywords::default(),
                colors: Default::default(),
                protection_creature: None,
            },
            target: DamageTarget::Object(host),
            amount: 1,
            combat: false,
        };
        let DamageProgress::Complete(damage) =
            events::prepare_damage_with_catalog(&game.state, &game.catalog, vec![proposal])
                .unwrap()
        else {
            panic!("expected the single authored damage modifier");
        };
        events::commit_damage_with_catalog(&mut game.state, &game.catalog, damage).unwrap();
        assert_eq!(game.state.object(host).unwrap().marked_damage, 0);
        assert_eq!(
            game.state.player(B).unwrap().life,
            if redirect { 39 } else { 40 }
        );
    }
}


#[test]
fn tap_activation_marks_the_unblocked_attacker_after_blockers_and_restore() {
    use crate::game::artifacts::object_predicate::CombatStateFilter;
    use crate::game::artifacts::{ActivationAccess, Keyword, quantity::PublicCondition};
    use crate::game::combat::declaration_slot_id;
    let mut source = activation_regression_fixture(
        ISAMARU,
        CardType::Creature,
        ActivationAccess::BattlefieldController,
        true,
        0,
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                combat_state: Some(CombatStateFilter::UnblockedAttacking),
                ..Default::default()
            },
        }],
        Operation::BecomeBlocked { target: 0 },
    );
    source.keywords.push(Keyword::Haste);
    let AbilityKind::Activated { activation } = &mut source.abilities.last_mut().unwrap().kind
    else {
        panic!("missing activation");
    };
    activation.requirements.condition = Some(PublicCondition::CurrentCombatAfterBlockers);
    let mut attacker = card(
        ELVES,
        "Unblocked attacker",
        CardType::Creature,
        ManaColor::Green,
    );
    attacker.keywords.push(Keyword::Haste);
    let mut game = v6_game(
        vec![source, attacker],
        vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, A, Zone::Battlefield),
        ],
    );
    let source = stable_object(&game, ISAMARU);
    let attacker = stable_object(&game, ELVES);
    let activates = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    assert!(
        !decision(&game, A)
            .offers
            .iter()
            .any(|offer| activates(&offer.action))
    );
    for _ in 0..24 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor)
            .offers
            .iter()
            .any(|offer| offer.action == Action::DeclareAttackers)
        {
            break;
        }
        pass(&mut game, actor);
    }
    let attack = command(
        &game,
        A,
        |action| *action == Action::DeclareAttackers,
        vec![choice(
            &declaration_slot_id(attacker),
            vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        )],
    );
    game.submit(&attack).unwrap();
    for _ in 0..12 {
        let actor = game.decision_owner().unwrap();
        let offers = decision(&game, actor).offers;
        if offers.iter().any(|offer| activates(&offer.action)) {
            break;
        }
        if offers
            .iter()
            .any(|offer| offer.action == Action::DeclareBlockers)
        {
            let blockers = command(
                &game,
                actor,
                |action| *action == Action::DeclareBlockers,
                vec![],
            );
            game.submit(&blockers).unwrap();
        } else {
            pass(&mut game, actor);
        }
    }
    let wrong = command(
        &game,
        A,
        activates,
        vec![target(Target::Object { object: source })],
    );
    let saved = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), saved);
    let activation = command(
        &game,
        A,
        activates,
        vec![target(Target::Object { object: attacker })],
    );
    game.submit(&activation).unwrap();
    assert!(game.state.object(source).unwrap().tapped);
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for _ in 0..2 {
        let actor = game.decision_owner().unwrap();
        pass(&mut game, actor);
    }
    assert!(game.state.combat().is_blocked_attacker(attacker));
}






#[test]
fn additive_activation_retains_color_types_and_rejects_foreign_target() {
    use crate::game::artifacts::{ActivationAccess, ControllerRelation};
    let source = activation_regression_fixture(ISAMARU, CardType::Creature,
        ActivationAccess::BattlefieldController, false, 1,
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..ObjectPredicate::default()
        }}],
        Operation::add_artifact_and_color(ManaColor::Blue));
    let mut game = v6_game(vec![source,
        card(ELVES, "Green creature", CardType::Creature, ManaColor::Green),
        card(BOLT, "Foreign creature", CardType::Creature, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield), fixture_card(FOREST, A, Zone::Battlefield)]);
    let source = stable_object(&game, ISAMARU);
    let own = stable_object(&game, ELVES);
    let rival = stable_object(&game, BOLT);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let wrong = command(&game, A, activate, vec![target(Target::Object { object: rival })]);
    let before = game.snapshot();
    assert!(game.submit(&wrong).is_err());
    assert_eq!(game.snapshot(), before);
    let legal = command(&game, A, activate, vec![target(Target::Object { object: own })]);
    game.submit(&legal).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    let now = current_characteristics(&game.state, &game.catalog, own).unwrap().unwrap();
    assert!(now.has_type(CardType::Artifact) && now.has_type(CardType::Creature));
    assert!(now.colors.contains(&ManaColor::Blue) && now.colors.contains(&ManaColor::Green));
    assert_eq!(game.snapshot(), replay.snapshot());
}

#[test]
fn tapped_source_cohort_adds_both_stats_to_each_existing_creature() {
    use crate::game::artifacts::ActivationAccess;
    use crate::game::layers::Modifier;
    let source = activation_regression_fixture(ISAMARU, CardType::Artifact,
        ActivationAccess::BattlefieldController, true, 2, vec![],
        Operation::ModifyCreatureSelectionWhileSourceTapped {
            modifier: Modifier { power: 2, toughness: 2, ..Modifier::default() }
        });
    let mut game = v6_game(vec![source,
        card(ELVES, "Our creature", CardType::Creature, ManaColor::Green),
        card(BOLT, "Their creature", CardType::Creature, ManaColor::Red),
        card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
        vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield), fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(FOREST, A, Zone::Battlefield)]);
    let source = stable_object(&game, ISAMARU);
    let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
    let wrong = command(&game, A, activate, vec![target(Target::Player { seat: B })]);
    let before = game.snapshot();
    assert!(game.submit(&wrong).is_err());
    assert_eq!(game.snapshot(), before);
    let legal = command(&game, A, activate, vec![]);
    game.submit(&legal).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
    }
    assert!(game.state.object(source).unwrap().tapped);
    for id in [ELVES, BOLT] {
        let now = current_characteristics(&game.state, &game.catalog,
            stable_object(&game, id)).unwrap().unwrap();
        assert_eq!((now.power, now.toughness), (Some(4), Some(4)));
    }
    assert_eq!(game.snapshot(), replay.snapshot());
}

#[test]
fn opposing_pilot_pays_to_suspend_only_the_source_self_prevention_through_restore() {
    use crate::game::artifacts::{ActivationAccess, DamageRule, fixture_ability};
    use crate::game::artifacts::damage_rules::DamageRecipientPredicate;
    for generic in [2, 3] {
        let rule = format!("{ELVES}:static:front:n1");
        let mut source = activation_regression_fixture(ELVES, CardType::Creature,
            ActivationAccess::BattlefieldAnyPlayer, false, generic, vec![],
            Operation::SuppressSourceSelfPrevention { ability: rule.clone() });
        source.abilities.push(fixture_ability(rule, AbilityKind::DamageRule {
            rule: DamageRule::PreventAll {
                source: ObjectPredicate::default(), recipient: DamageRecipientPredicate::SelfSource,
                combat: None, source_controller_turn_only: false, application_group: None,
            }
        }, vec![], vec![]));
        let mut burn = card(BOLT, "Damage fixture", CardType::Instant, ManaColor::Red);
        burn.abilities[0].targets = vec![TargetRequirement::Creature];
        burn.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];
        let mut cards = vec![fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(BOLT, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand)];
        cards.extend((0..generic+2).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = v6_game(vec![source, burn, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
        let source = stable_object(&game, ELVES);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let activate = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
        let first = command(&game, A, cast, vec![target(Target::Object { object: source })]);
        game.submit(&first).unwrap();
        for seat in [A, B] { pass(&mut game, seat); }
        assert_eq!(game.state.object(source).unwrap().marked_damage, 0);
        let wrong = command(&game, A, activate, vec![target(Target::Player { seat: B })]);
        let before = game.snapshot();
        assert!(game.submit(&wrong).is_err());
        assert_eq!(game.snapshot(), before);
        let paid = command(&game, A, activate, vec![]);
        game.submit(&paid).unwrap();
        for seat in [A, B] { pass(&mut game, seat); }
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let second = command(&game, A, cast, vec![target(Target::Object { object: source })]);
        assert_eq!(game.submit(&second).unwrap().events, replay.submit(&second).unwrap().events);
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut replay, seat).events);
        }
        assert_eq!(game.state.object(source).unwrap().marked_damage, 1);
        assert_eq!(game.snapshot(), replay.snapshot());
    }
}
