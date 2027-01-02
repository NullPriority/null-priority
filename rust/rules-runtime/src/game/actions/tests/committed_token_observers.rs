#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{
    ActivationAccess, CastPermission, TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
};
use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing, UsageLimit};

fn subscription(timing: Timing) -> Subscription {
    Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    }
}

fn cast_free(game: &mut Game, seat: SeatId, definition: &str) {
    let cast = stable_object(game, definition);
    let order = command(
        game, seat, |action| matches!(action, Action::Cast { source, .. } if *source == cast),
        vec![],
    );
    game.submit(&order).unwrap();
}

fn replay_passes(game: &mut Game, seats: &[SeatId]) {
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for &seat in seats {
        assert_eq!(pass(game, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(snapshot(game), snapshot(&restored));
}

#[test]
fn outside_own_hand_observes_flashback_and_excludes_ordinary_hand_actions() {
    use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction};
    const OBSERVER: &str = "46000000-0000-4000-8000-000000000380";
    let mut observer = card(OBSERVER, "Origin observer", CardType::Enchantment, ManaColor::Green);
    observer.abilities.push(fixture_ability(
        format!("{OBSERVER}:observe"),
        AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
            subscription(Timing::CastOutsideOwnHand),
            subscription(Timing::LandEnteredOutsideOwnHand),
        ]) }, vec![], vec![Operation::GainLife { amount: 1 }],
    ));
    let mut flashback = card(BOLT, "Library search", CardType::Sorcery, ManaColor::Green);
    flashback.mana_cost = Some(fixed_cost(0));
    flashback.abilities[0].instructions = vec![Operation::Library {
        instruction: LibraryInstruction::SearchBasicLand {
            destination: BasicLandDestination::BattlefieldTapped,
        },
    }];
    flashback.abilities.push(fixture_ability(
        format!("{BOLT}:flashback"),
        AbilityKind::CastPermission { permission: CastPermission::Flashback {
            mana: fixed_cost(0), life_payment: 0,
        }}, vec![], vec![],
    ));
    let forest = card(FOREST, "Forest", CardType::Land, ManaColor::Green);
    let mut game = v6_game(vec![observer, flashback, forest], vec![
        fixture_card(OBSERVER, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Graveyard),
        fixture_card(FOREST, A, Zone::Hand), fixture_card(FOREST, A, Zone::Library),
    ]);
    let initial_life = game.state.player(A).unwrap().life;
    let play_land = command(&game, A, |action| matches!(action, Action::PlayLand { .. }), vec![]);
    game.submit(&play_land).unwrap();
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    cast_free(&mut game, A, BOLT);
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 2);
    replay_passes(&mut game, &[A, B]);
    replay_passes(&mut game, &[A, B]);
    let forest = game.state.card(game.state.objects_in(A, Zone::Library)[0]).unwrap().reference();
    let visible = decision(&game, A);
    let pick = ChoiceValue::Target { target: Target::Object { object: forest } };
    let offer = visible.offers.iter().find(|offer| offer.choices.iter().any(|slot| slot.options.contains(&pick))).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.options.contains(&pick)).unwrap();
    let choose = command(&game, A, |action| *action == offer.action, vec![choice(&slot.id, vec![pick])]);
    game.submit(&choose).unwrap();
    replay_passes(&mut game, &[A,B]);
    assert_eq!(game.state.player(A).unwrap().life, initial_life + 2);
}

#[test]
fn loyalty_observer_uses_committed_fixed_loyalty_activation_and_skips_an_ordinary_activation() {
    const WALKER: &str = "46000000-0000-4000-8000-000000000381";
    let mut walker = card(WALKER, "Loyalty observer", CardType::Planeswalker, ManaColor::White);
    walker.mana_cost = Some(fixed_cost(0));
    walker.abilities.push(fixture_ability(
        format!("{WALKER}:entry"),
        AbilityKind::Entry {
            rule: crate::game::artifacts::EntryRule::IntrinsicCounter {
                counter: crate::game::artifacts::CounterKind::Loyalty,
                amount: 3,
                required_type: Some(crate::game::artifacts::entry::IntrinsicCounterType::Planeswalker),
            },
        },
        vec![], vec![],
    ));
    let mut loyalty = ActivationSpec::from_v1(ManaColor::White);
    loyalty.access = ActivationAccess::BattlefieldController;
    loyalty.cost.mana = fixed_cost(0);
    loyalty.cost.tap_source = false;
    loyalty.cost.loyalty_delta = Some(1);
    loyalty.timing = ActivationTiming::Sorcery;
    loyalty.result = ActivationResult::Stack;
    walker.abilities.push(fixture_ability(format!("{WALKER}:loyalty"),
        AbilityKind::Activated { activation: loyalty.clone() }, vec![], vec![Operation::GainLife { amount: 1 }]));
    let mut ordinary = loyalty;
    ordinary.cost.loyalty_delta = None;
    walker.abilities.push(fixture_ability(format!("{WALKER}:ordinary"),
        AbilityKind::Activated { activation: ordinary }, vec![], vec![Operation::GainLife { amount: 1 }]));
    walker.abilities.push(fixture_ability(format!("{WALKER}:observer"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription(Timing::ControllerActivatedLoyalty)) },
        vec![], vec![Operation::GainLife { amount: 2 }]));
    let mut game = v6_game(vec![walker], vec![fixture_card(WALKER, A, Zone::Hand)]);
    cast_free(&mut game, A, WALKER);
    replay_passes(&mut game, &[A,B]);
    let activate = |game: &Game, kind: &str| command(game,A,|action|
        matches!(action, Action::Activate { ability, .. } if ability.ends_with(kind)), vec![]);
    game.submit(&activate(&game, ":ordinary")).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    replay_passes(&mut game, &[A,B]);
    let before = game.state.player(A).unwrap().life;
    game.submit(&activate(&game, ":loyalty")).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 2);
    replay_passes(&mut game, &[A,B]);
    assert_eq!(game.state.player(A).unwrap().life, before + 2);
}

#[test]
fn subtype_less_fixed_mana_token_resolves_once_and_sacrifices_for_three_of_one_color() {
    use crate::game::artifacts::exact_three_of_one_color;
    use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation};
    let mut observer = card(ELVES, "Life observer", CardType::Creature, ManaColor::Green);
    let id = format!("{ELVES}:observe");
    let token = format!("token:{id}:0");
    let mut timing = subscription(Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain });
    timing.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
    observer.abilities.push(fixture_ability(
        &id, AbilityKind::Triggered { event: TriggerEvent::Subscription(timing) }, vec![],
        vec![Operation::CreateToken { token: token.clone(), count: 1, recipient: None,
            tapped: false, attacking: false, cleanup: None }],
    ));
    let mut mana = ActivationSpec::from_v1(ManaColor::Red);
    mana.cost.mana = fixed_cost(0);
    mana.cost.tap_source = true;
    mana.cost.sacrifice_source = true;
    mana.result = exact_three_of_one_color();
    let definition = TokenDefinition {
        id: token.clone(), parent_card: ELVES.into(), parent_ability: id, instruction_path: None,
        definition_sha256: String::new(), name: "Lotus".into(), card_types: vec![CardType::Artifact],
        subtypes: vec![], colors: vec![], power: None, toughness: None, keywords: vec![], legendary: false,
        abilities: vec![fixture_ability(format!("{token}:mana:0"), AbilityKind::Activated { activation: mana }, vec![], vec![])],
    };
    let mut life = card(BOLT, "Life effect", CardType::Sorcery, ManaColor::Red);
    life.mana_cost = Some(fixed_cost(0));
    life.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![observer, life], vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(catalog, Fixture {
        game_id: "subtype-less-exact-mana-token".into(), seed: 21, first_player: A, config: GameConfig::default(),
        players: [A,B].into_iter().map(|seat| FixturePlayer { label: format!("Player {}",seat.0), life:40 }).collect(),
        cards: vec![fixture_card(ELVES,A,Zone::Battlefield),fixture_card(BOLT,A,Zone::Hand),
            fixture_card(BOLT,A,Zone::Hand)],
    }).unwrap();
    let cast = |game: &Game| command(game,A,|action|matches!(action,Action::Cast{..}),vec![]);
    game.submit(&cast(&game)).unwrap();
    replay_passes(&mut game,&[A,B]);
    replay_passes(&mut game,&[A,B]);
    game.submit(&cast(&game)).unwrap();
    replay_passes(&mut game,&[A,B]);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    let minted: Vec<_> = game.state.battlefield().filter(|object| object.definition == token).collect();
    assert_eq!(minted.len(),1);
    let source = minted[0].reference();
    let choose_mana = |color| command(&game,A,|action|matches!(action,
        Action::Activate { source: object, .. } if *object == source),vec![
        choice("mana_output",vec![ChoiceValue::ManaOutput { mode: ManaModeId::Color(color) }]),
    ]);
    let wrong = choose_mana(ManaColor::Colorless);
    let valid = choose_mana(ManaColor::Blue);
    let before = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game),before);
    game.submit(&valid).unwrap();
    assert_eq!(game.state.player(A).unwrap().mana,[0,3,0,0,0,0]);
    assert!(game.state.object(source).is_err());
}

#[test]
fn attacking_the_initiative_holder_is_one_observation_and_uses_the_declaration_after_restore() {
    use crate::game::artifacts::Keyword;
    use crate::game::combat::declaration_slot_id;
    use crate::game::events::{AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender};
    let mut take = card(BOLT,"Take initiative",CardType::Instant,ManaColor::Green);
    take.mana_cost = Some(fixed_cost(0));
    take.abilities[0].instructions = vec![Operation::TakeInitiative];
    let mut attacker = card(ELVES,"Attacker",CardType::Creature,ManaColor::Green);
    attacker.keywords.push(Keyword::Haste);
    let mut observer = card(ISAMARU,"Attack observer",CardType::Enchantment,ManaColor::Green);
    observer.abilities.push(fixture_ability(
        format!("{ISAMARU}:observe"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription(Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                attacker: PlayerAttackedAttacker::Controller, defender: PlayerAttackedDefender::InitiativeHolder,
                min_attackers: 1, per_player: true,
            },
        })) },
        vec![], vec![Operation::GainLife { amount: 1 }],
    ));
    for has_initiative in [false,true] {
        let mut game = v6_game(vec![
            take.clone(), attacker.clone(), observer.clone(),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ],vec![
            fixture_card(PLAINS,B,Zone::Library),
            fixture_card(BOLT,B,Zone::Hand),fixture_card(ELVES,A,Zone::Battlefield),
            fixture_card(ELVES,A,Zone::Battlefield),fixture_card(ISAMARU,A,Zone::Battlefield),
        ]);
        if has_initiative {
            pass(&mut game,A);
            cast_free(&mut game,B,BOLT);
        }
        for _ in 0..36 {
            let actor = game.decision_owner().unwrap();
            let frame = decision(&game, actor);
            if frame.offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                break;
            }
            if let Some(offer) = frame.offers.iter().find(|offer| offer.action == Action::Choose) {
                assert!(has_initiative);
                assert_eq!(actor, B);
                let [slot] = offer.choices.as_slice() else {
                    panic!("Secret Entrance should request one private search selection");
                };
                assert_eq!(slot.id, "selection_cards");
                assert_eq!(slot.options.len(), 1);
                let choose = command(&game, actor, |action| *action == Action::Choose,
                    vec![choice(&slot.id, slot.options.clone())]);
                let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
                assert_eq!(game.submit(&choose).unwrap().events, restored.submit(&choose).unwrap().events);
                assert_eq!(snapshot(&game), snapshot(&restored));
            } else {
                pass(&mut game,actor);
            }
        }
        assert_eq!(game.state.initiative(), has_initiative.then_some(B));
        assert_eq!(game.state.object(stable_object(&game, PLAINS)).unwrap().zone,
            if has_initiative { Zone::Hand } else { Zone::Library });
        let attackers: Vec<_> = game.state.battlefield().filter(|object| object.definition == ELVES)
            .map(|object| choice(&declaration_slot_id(object.reference()),
                vec![ChoiceValue::Target { target: Target::Player { seat:B } }])).collect();
        let declare = command(&game,A,|action| *action == Action::DeclareAttackers,attackers);
        game.submit(&declare).unwrap();
        let before = game.state.player(A).unwrap().life;
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), usize::from(has_initiative));
        if has_initiative {
            replay_passes(&mut game,&[A,B]);
            assert_eq!(game.state.player(A).unwrap().life,before+1);
        }
    }
}

#[test]
fn attacking_with_source_and_own_commander_uses_one_declaration_for_tokens() {
    use crate::game::artifacts::instruction::{AttackDestinationScope, AttackingTokenSource};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::Keyword;
    use crate::game::combat::declaration_slot_id;
    use crate::game::events::AttackSubject;
    let mut leader = card(ELVES,"Leader",CardType::Creature,ManaColor::Red);
    leader.keywords.push(Keyword::Haste);
    let id = format!("{ELVES}:trigger:front:n1");
    let token = format!("token:{id}:0");
    let mut timing = subscription(Timing::Attack { subject: AttackSubject::SourceOrControlledCommander });
    timing.cardinality = Cardinality::OneOrMore;
    let mut bad = timing.clone();
    bad.cardinality = Cardinality::EachMember;
    assert!(bad.validate().is_err());
    leader.abilities.push(fixture_ability(&id,
        AbilityKind::Triggered { event: TriggerEvent::Subscription(timing) },vec![],
        vec![Operation::ChooseAttackingTokenDestinations {
            source: AttackingTokenSource::Fixed { token: token.clone() },
            amount: AmountExpr::Fixed(1), tapped: true, cleanup: None,
            destination_scope: AttackDestinationScope::EachOpponentPlayer,
            declared_defender_token: false, other_attacker_token_result: false,
        }],
    ));
    let mut commander = card(ISAMARU,"Commander",CardType::Creature,ManaColor::White);
    commander.legendary = true;
    commander.keywords.push(Keyword::Haste);
    let definition = TokenDefinition {
        id: token.clone(), parent_card: ELVES.into(), parent_ability: id,
        instruction_path: None, definition_sha256: String::new(),
        name: "Attacking Token".into(), card_types: vec![CardType::Creature],
        subtypes: vec!["goblin".into()], colors: vec![ManaColor::Red], power: Some(1), toughness: Some(1),
        keywords: vec![], legendary: false, abilities: vec![],
    };
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![leader,commander],vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(catalog,Fixture {
        game_id:"source-and-own-commander".into(),seed:5,first_player:A,config:GameConfig::default(),
        players:[A,B].into_iter().map(|seat|FixturePlayer {label:format!("Player {}",seat.0),life:40}).collect(),
        cards:vec![fixture_card(ELVES,A,Zone::Battlefield),
            FixtureCard { commander:true,..fixture_card(ISAMARU,A,Zone::Battlefield) }],
    }).unwrap();
    for _ in 0..20 {
        let actor=game.decision_owner().unwrap();
        if decision(&game,actor).offers.iter().any(|offer|offer.action==Action::DeclareAttackers) { break; }
        pass(&mut game,actor);
    }
    let choices = [ELVES,ISAMARU].into_iter().map(|id|
        choice(&declaration_slot_id(stable_object(&game,id)),vec![ChoiceValue::Target { target:Target::Player { seat:B } }]))
        .collect();
    let attack = command(&game,A,|action| *action==Action::DeclareAttackers,choices);
    game.submit(&attack).unwrap();
    assert_eq!(crate::game::scheduler::stack(&game.state).len(),1);
    replay_passes(&mut game,&[A,B]);
    let created: Vec<_>=game.state.battlefield().filter(|object|object.definition==token).collect();
    assert_eq!(created.len(),1);
    assert!(created[0].tapped);
    assert!(game.state.combat().attacks().any(|row|
        row.attacker==created[0].reference() && row.defender==B));
}


#[test]
fn controller_exile_observer_uses_actual_spell_and_land_origins() {
    use crate::game::artifacts::LibraryInstruction;
    use crate::game::events::{SubjectRelation, ZoneTiming};

    const OBSERVER: &str = "46000000-0000-4000-8000-000000000398";
    for (definition, origin) in [(ELVES, Zone::Library), (FOREST, Zone::Library),
        (ELVES, Zone::Hand), (FOREST, Zone::Hand)] {
        let mut observer = card(OBSERVER, "Exact exile observer", CardType::Enchantment, ManaColor::Green);
        observer.abilities.push(fixture_ability(
            format!("{OBSERVER}:observe"),
            AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
                subscription(Timing::CastFromExile),
                subscription(Timing::ZoneFiltered {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                    from_zone: Some(Zone::Exile), exclude_from_zone: None,
                    to_zones: vec![], active_player_only: false,
                }),
            ]) }, vec![], vec![Operation::GainLife { amount: 1 }],
        ));
        let mut impulse = card(BOLT, "Exile permission fixture", CardType::Sorcery, ManaColor::Red);
        impulse.mana_cost = Some(fixed_cost(0));
        impulse.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 1, graveyard_free: false, duration: Default::default(),
            },
        }];
        let mut child = card(ELVES, "Playable creature", CardType::Creature, ManaColor::Green);
        child.mana_cost = Some(fixed_cost(0));
        let mut game = v6_game(
            vec![observer, impulse, child, card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
            vec![fixture_card(OBSERVER, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
                fixture_card(definition, A, origin)],
        );
        if origin == Zone::Library {
            cast_free(&mut game, A, BOLT);
            replay_passes(&mut game, &[A, B]);
        }
        if definition == ELVES {
            cast_free(&mut game, A, ELVES);
        } else {
            let land = stable_object(&game, FOREST);
            let play = command(&game, A,
                |action| matches!(action, Action::PlayLand { source } if *source == land), vec![]);
            game.submit(&play).unwrap();
        }
        let grants = usize::from(origin == Zone::Library);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), grants + usize::from(definition == ELVES));
        if grants == 1 {
            replay_passes(&mut game, &[A, B]);
            assert_eq!(game.state.player(A).unwrap().life, 41);
        } else {
            assert_eq!(game.state.player(A).unwrap().life, 40);
        }
    }
}


#[test]
fn optional_death_clue_replays_decline_and_uses_the_dying_creatures_controller() {
    use crate::game::artifacts::{RecipientRef, derivative_id, recipient::OptionalControlled};
    use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
    use crate::game::events::death_observers::{DiesControllerRelation, DiesObserverFilter, DiesSubjectFilter};

    const SOURCE: &str = "46000000-0000-4000-8000-000000000399";
    let mut watcher = card(SOURCE, "Death observer", CardType::Creature, ManaColor::Blue);
    let parent = format!("{SOURCE}:death");
    let path = InstructionPath::flat(0).unwrap().child(InstructionBranch::Optional, 0).unwrap();
    let token = derivative_id(&parent, &path).unwrap();
    watcher.abilities.push(fixture_ability(parent.clone(),
        AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield, filter: DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                types_any: vec![CardType::Artifact], ..Default::default()
            }, intervening: None,
        }}, vec![], vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor: RecipientRef::Controller, body: vec![Operation::InvestigateSequential {
                clue_token: token.clone(),
                count: crate::game::artifacts::instruction::InvestigateCount::Amount {
                    expr: crate::game::artifacts::quantity::AmountExpr::Fixed(1),
                },
            }],
        }}]));
    let mut action = ActivationSpec::from_v1(ManaColor::Colorless);
    action.cost.mana = fixed_cost(2);
    action.cost.tap_source = false;
    action.cost.sacrifice_source = true;
    action.result = ActivationResult::Stack;
    let clue = TokenDefinition {
        id: token.clone(), parent_card: SOURCE.into(), parent_ability: parent, instruction_path: Some(path),
        definition_sha256: String::new(), name: "Clue Token".into(), card_types: vec![CardType::Artifact],
        legendary: false, subtypes: vec!["clue".into()], colors: vec![], power: None, toughness: None,
        keywords: vec![], abilities: vec![fixture_ability(format!("{token}:activated:0"),
            AbilityKind::Activated { activation: action }, vec![], vec![Operation::Draw { amount: 1 }])],
    };
    let mut artifact = card(ELVES, "Artifact creature", CardType::Creature, ManaColor::Green);
    artifact.card_types = vec![CardType::Artifact, CardType::Creature];
    let mut kill = v6_card(BOLT, "Damage fixture", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    kill.abilities[0].targets = vec![TargetRequirement::Creature];
    kill.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![watcher, artifact, kill], vec![clue]).unwrap());
    for controller in [A, B] {
        let mut subject = fixture_card(ELVES, B, Zone::Battlefield);
        subject.controller = controller;
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: format!("exact-clue-{}", controller.0), seed: 8, first_player: A,
            config: GameConfig::default(),
            players: [A, B].into_iter().map(|seat| FixturePlayer { label: seat.0.to_string(), life: 40 }).collect(),
            cards: vec![fixture_card(SOURCE, A, Zone::Battlefield), subject, fixture_card(BOLT, A, Zone::Hand)],
        }).unwrap();
        let victim = stable_object(&game, ELVES);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: victim })]);
        game.submit(&cast).unwrap();
        replay_passes(&mut game, &[A, B]);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), usize::from(controller == A));
        if controller == A {
            replay_passes(&mut game, &[A, B]);
            let answer = |id: &str| command(&game, A, |action| *action == Action::Choose,
                vec![choice("optional_effect", vec![ChoiceValue::Option { id: id.into() }])]);
            let apply = answer("apply");
            let decline = answer("decline");
            let state = game.snapshot();
            let mut replay = Game::restore(Arc::clone(&catalog), state.clone()).unwrap();
            let mut refused = Game::restore(Arc::clone(&catalog), state).unwrap();
            refused.submit(&decline).unwrap();
            assert!(refused.state.battlefield().all(|card| card.definition != token));
            assert_eq!(game.submit(&apply).unwrap().events, replay.submit(&apply).unwrap().events);
            assert_eq!(game.snapshot(), replay.snapshot());
            assert_eq!(game.state.battlefield().filter(|card| card.definition == token && card.controller == A).count(), 1);
        }
    }
}
