#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::scheduler;
use crate::game::artifacts::{ControllerRelation, Keyword};
use super::{
    A, AbilityKind, Action, ActivationSpec, Arc, B, BOLT, EventKind, CLAW, COUNTERSPELL, CardType, ChoiceValue, ELVES,
    Fixture, FixturePlayer, Game, GameConfig, ISAMARU, MOUNTAIN, ManaColor, ManaCost,
    ObjectPredicate, Operation, PLAINS, Target, TargetRequirement, Zone, card, choice, command,
    decision, events, fixed_cost, fixture_card, pass, snapshot, stable_object, target, v6_card,
    v6_game,
};

#[test]
fn modal_token_count_reads_announced_player_but_keeps_casting_controller() {
    use crate::game::artifacts::{ControllerRelation, CostSpec, ModeDefinition, TokenDefinition,
        fixture_catalog_v6_with_tokens};
    use crate::game::artifacts::cost::{CastModeLimitCondition, CastModeLimitSpec, ModeId};
    use crate::game::artifacts::derivative_id_for_mode;
    use crate::game::artifacts::instruction_path::InstructionPath;
    use crate::game::artifacts::quantity::AmountExpr;
    const SPELL: &str = "46000000-0000-4000-8000-0000000001c2";
    let mut spell = card(SPELL, "Mode-local token count", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let ability = &mut spell.abilities[0];
    ability.costs = Some(CostSpec {
        cast_mode_limit: Some(CastModeLimitSpec { condition: CastModeLimitCondition::ControlsCommander }),
        ..Default::default()
    });
    ability.min_modes = Some(1);
    ability.max_modes = Some(2);
    let path = InstructionPath::flat(0).unwrap();
    let token = derivative_id_for_mode(&ability.id, 0, &path).unwrap();
    ability.modes = vec![
        ModeDefinition {
            id: ModeId(0), targets: vec![TargetRequirement::Player], target_groups: vec![],
            instructions: vec![Operation::CreateTokenAmount {
                token: token.clone(),
                amount: AmountExpr::TargetPlayerBattlefieldCount { slot: 0, predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..Default::default()
                }},
                recipient: None, tapped: false, attacking: false, cleanup: None,
            }],
            distinct_this_turn: false,
        },
        ModeDefinition {
            id: ModeId(1), targets: vec![], target_groups: vec![],
            instructions: vec![Operation::GainLife { amount: 1 }], distinct_this_turn: false,
        },
    ];
    let definition = TokenDefinition {
        id: token.clone(), parent_card: SPELL.into(), parent_ability: ability.id.clone(),
        instruction_path: Some(path), definition_sha256: String::new(),
        name: "Warrior Token".into(), card_types: vec![CardType::Creature],
        legendary: false, subtypes: vec!["warrior".into()], colors: vec![ManaColor::Red],
        power: Some(1), toughness: Some(1), keywords: vec![], abilities: vec![],
    };
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![
        spell, card(ELVES, "Counted creatures", CardType::Creature, ManaColor::Green),
    ], vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "mode-local-token-count".into(), seed: 69, first_player: A,
        config: GameConfig::default(),
        players: [A,B].into_iter().map(|seat| FixturePlayer {
            label: format!("Pilot {}",seat.0), life:40,
        }).collect(),
        cards: vec![fixture_card(SPELL,A,Zone::Hand), fixture_card(ELVES,B,Zone::Battlefield),
            fixture_card(ELVES,B,Zone::Battlefield)],
    }).unwrap();
    let cast = |game: &Game, slot: &str| command(game,A,|action|matches!(action,Action::Cast{..}),vec![
        choice("mode",vec![ChoiceValue::Option { id:"mode_0".into() }]),
        choice(slot,vec![ChoiceValue::Target { target:Target::Player { seat:B } }]),
    ]);
    let before = snapshot(&game);
    assert!(game.submit(&cast(&game,"mode_1_target_0")).is_err());
    assert_eq!(snapshot(&game),before);
    game.submit(&cast(&game,"mode_0_target_0")).unwrap();
    let mut replay = Game::restore(catalog,game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
    }
    assert_eq!(snapshot(&game),snapshot(&replay));
    let created: Vec<_> = game.state.battlefield().filter(|card| card.definition == token).collect();
    assert_eq!(created.len(),2);
    assert!(created.iter().all(|card| card.controller == A && card.owner == A));
    assert_eq!(game.state.player(A).unwrap().life,40);
}

#[test]
fn end_step_mill_uses_departed_player_aura_and_committed_graveyard_arrivals() {
    use crate::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::artifacts::{LibraryInstruction, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::{self, Step};

    let aura_id = "6c8865e1-3bde-4645-b434-e80faf346611";
    let mut aura = card(aura_id, "End step graveyard Aura", CardType::Enchantment, ManaColor::Blue);
    aura.mana_cost = Some(fixed_cost(0));
    aura.subtypes = vec!["aura".into()];
    let enchant = AuraEnchant {
        ability: format!("{aura_id}:static:front:n1"), predicate: None, player: Some(PlayerEnchant::Any),
    };
    aura.abilities[0].targets = vec![enchant.target_requirement()];
    aura.aura_enchant = Some(enchant);
    let trigger = fixture_ability(format!("{aura_id}:end"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    }, vec![], vec![Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals }]);
    aura.abilities.push(trigger);
    let mut wrong_source = card(aura_id, "No player attachment", CardType::Enchantment, ManaColor::Blue);
    wrong_source.abilities.push(aura.abilities[1].clone());
    assert!(fixture_catalog_v6(vec![wrong_source]).is_err());

    let removal = |id, name, requirement| {
        let mut spell = card(id, name, CardType::Instant, ManaColor::Red);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].targets = vec![requirement];
        spell.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
        spell
    };
    let mut game = v6_game(vec![aura, removal(BOLT, "Creature removal", TargetRequirement::Creature),
        removal(COUNTERSPELL, "Aura removal", TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment],
            ..Default::default()
        }}),
        card(ELVES, "Opposing creature", CardType::Creature, ManaColor::Green),
        card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(aura_id, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
             fixture_card(COUNTERSPELL, A, Zone::Hand), fixture_card(ELVES, B, Zone::Battlefield),
             fixture_card(PLAINS, B, Zone::Library), fixture_card(PLAINS, A, Zone::Battlefield),
             fixture_card(PLAINS, B, Zone::Battlefield)]);
    let cast = |game: &mut Game, id, subject| {
        let object = stable_object(game, id);
        let submit = command(game, A,
            |action| matches!(action, Action::Cast { source, .. } if *source == object),
            vec![target(subject)]);
        game.submit(&submit).unwrap();
        pass(game, A);
        pass(game, B);
    };
    cast(&mut game, aura_id, Target::Player { seat: B });
    let creature = stable_object(&game, ELVES);
    cast(&mut game, BOLT, Target::Object { object: creature });

    for _ in 0..35 {
        if scheduler::turn(&game.state).step == Step::End && !scheduler::stack(&game.state).is_empty() {
            break;
        }
        let actor = game.decision_owner().unwrap();
        let advance = command(&game, actor, |action| matches!(
            action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
        ), vec![]);
        game.submit(&advance).unwrap();
    }
    assert_eq!(scheduler::turn(&game.state).step, Step::End);
    let source = stable_object(&game, aura_id);
    cast(&mut game, COUNTERSPELL, Target::Object { object: source });
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 1);
    let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(), 2);
    assert!(game.state.objects_in(B, Zone::Library).is_empty());
}

#[test]
fn token_departure_branches_on_its_sealed_attacking_state_after_exile() {
    use crate::game::artifacts::{
        TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::artifacts::instruction::PublicDrawCount;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    const WATCH: &str = "46000000-0000-4000-8000-0000000007d1";
    const CREATE: &str = "46000000-0000-4000-8000-0000000007d2";
    const EXILE: &str = "46000000-0000-4000-8000-0000000007d3";
    let mut watcher = card(WATCH, "Token departure watcher", CardType::Creature, ManaColor::Red);
    let watch_id = format!("{WATCH}:trigger:front:n1");
    watcher.abilities.push(fixture_ability(watch_id.clone(), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Zone {
                transition: ZoneTiming::Leave, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones:vec![Zone::Battlefield], types_any:vec![CardType::Creature],
                    controller:ControllerRelation::ContextController, ..Default::default()
                }, token:Some(true), mana_value_at_most:None, equipped:None,
            },
        }),
    }, vec![], vec![Operation::DrawByPublicCount { quantity:PublicDrawCount::DepartingCreatureToken }]));
    let mut creator = v6_card(CREATE, "Create creature token", CardType::Sorcery, ManaColor::Red, Some(fixed_cost(0)));
    let token_id = format!("token:{}:0", creator.abilities[0].id);
    let token = TokenDefinition {
        id:token_id.clone(), parent_card:CREATE.into(), parent_ability:creator.abilities[0].id.clone(),
        instruction_path:None, definition_sha256:String::new(), name:"Attacking witness".into(),
        card_types:vec![CardType::Creature], subtypes:vec!["warrior".into()], colors:vec![ManaColor::Red],
        power:Some(1), toughness:Some(1), keywords:vec![Keyword::Haste], abilities:vec![], legendary:false,
    };
    creator.abilities[0].instructions = vec![Operation::CreateToken {
        token:token_id.clone(),count:1,recipient:None,tapped:false,attacking:false,cleanup:None,
    }];
    let mut exile = v6_card(EXILE, "Exile creature", CardType::Instant, ManaColor::White, Some(fixed_cost(0)));
    exile.abilities[0].targets = vec![TargetRequirement::Creature];
    exile.abilities[0].instructions = vec![Operation::Exile { target:0 }];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![
        watcher, creator, exile, card(ELVES, "Drawn card", CardType::Creature, ManaColor::Green),
    ], vec![token]).unwrap());
    for attacking in [false,true] {
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id:format!("leave-combat-{attacking}"), seed:32, first_player:A, config:GameConfig::default(),
            players:[A,B].into_iter().map(|seat| FixturePlayer {
                label:format!("Seat {}",seat.0),life:40,
            }).collect(),
            cards:vec![fixture_card(WATCH,A,Zone::Battlefield), fixture_card(CREATE,A,Zone::Hand),
                fixture_card(EXILE,B,Zone::Hand), fixture_card(ELVES,A,Zone::Library)],
        }).unwrap();
        let cast = command(&game,A,|action| matches!(action,Action::Cast { .. }),vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        let token = stable_object(&game,&token_id);
        if attacking {
            for _ in 0..24 {
                let seat = game.decision_owner().unwrap();
                if decision(&game, seat).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
                    break;
                }
                pass(&mut game,seat);
            }
            let attack = command(&game,A,|action| *action == Action::DeclareAttackers,vec![
                choice(&crate::game::combat::declaration_slot_id(token),
                    vec![ChoiceValue::Target { target:Target::Player { seat:B } }]),
            ]);
            game.submit(&attack).unwrap();
        }
        pass(&mut game,A);
        let cast = command(&game,B,|action| matches!(action,Action::Cast { .. }),vec![
            choice("target_0",vec![ChoiceValue::Target { target:Target::Object { object:token } }]),
        ]);
        game.submit(&cast).unwrap();
        pass(&mut game,B);
        pass(&mut game,A);
        let departure = events::departure(&game.state, token).unwrap();
        assert_eq!(departure.destination, Zone::Exile);
        assert_eq!(departure.attacking_before(), Some(attacking));
        assert!(scheduler::stack(&game.state).last().is_some_and(|entry|
            entry.object.program.ability.as_deref() == Some(watch_id.as_str())));
        let mut restored = Game::restore(Arc::clone(&catalog),game.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut game,seat).events, pass(&mut restored,seat).events);
        }
        assert_eq!(snapshot(&game),snapshot(&restored));
        assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),usize::from(attacking));
        assert_eq!(restored.state.player(B).unwrap().life,if attacking {40} else {39});
    }
}

#[test]
fn attached_death_returns_the_exact_aura_transformed_through_restore() {
    assert_attachment_death_return(false);
}

#[test]
fn attachment_death_returns_host_before_the_aura_lands_under_trigger_controller() {
    assert_attachment_death_return(true);
}

fn assert_attachment_death_return(return_host: bool) {
    use crate::game::artifacts::{
        AuraEnchant, CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability,
        instruction::{AttachmentReturnGraveyardScope, AttachmentReturnTiming},
    };
    use crate::game::events::{SourceRoster, death_observers::{DiesObserverFilter, DiesSubjectFilter}};
    use crate::game::state::FaceState;

    let mut aura = card(ISAMARU, "Transforming Aura fixture", CardType::Enchantment, ManaColor::Red);
    aura.mana_cost = Some(fixed_cost(0));
    aura.layout = CardLayout::Transform;
    aura.subtypes = vec!["aura".into()];
    let enchant = AuraEnchant {
        ability: format!("{ISAMARU}:static:front:n1"),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: if return_host { crate::game::artifacts::ControllerRelation::ContextController }
                else { crate::game::artifacts::ControllerRelation::Any },
            exclude_source: true, ..Default::default()
        }),
        player: None,
    };
    aura.abilities[0].targets = vec![enchant.target_requirement()];
    aura.aura_enchant = Some(enchant);
    aura.secondary_face = Some(CardFaceDefinition {
        face_id: "reverse".into(), name: "Reverse permanent".into(),
        card_types: vec![if return_host { CardType::Land } else { CardType::Creature }],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: (!return_host).then_some(3), toughness: (!return_host).then_some(4), loyalty: None, defense: None, keywords: vec![],
        colors: if return_host { vec![] } else { vec![ManaColor::Red] },
        mana_cost: None, aura_enchant: None, saga_final_chapter: None,
        abilities: if return_host {
            vec![fixture_ability(format!("{ISAMARU}:reverse:mana"),
                AbilityKind::Activated { activation: ActivationSpec::from_v1(ManaColor::Red) }, vec![], vec![])]
        } else { vec![] },
    });
    let mut body = Vec::new();
    if return_host {
        body.push(Operation::ReanimateContextCardLki {
            controller: crate::game::artifacts::instruction::ReanimateReturnController::Controller,
            tapped: false, entry_counter: None, return_as_enchantment: false, transformed_entry: false,
        });
    }
    body.push(Operation::ReanimateAttachmentDeparture {
        graveyard_scope: AttachmentReturnGraveyardScope::Any, timing: AttachmentReturnTiming::Immediate,
        transformed: true,
    });
    aura.abilities.push(fixture_ability(
        format!("{ISAMARU}:death"),
        AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield,
            filter: DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource, ..Default::default() },
            intervening: None,
        }},
        vec![], body,
    ));
    let mut impossible = aura.clone();
    impossible.secondary_face = None;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![impossible]).is_err());
    let mut spell = card(BOLT, "Damage fixture", CardType::Instant, ManaColor::Red);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::Damage { amount: 3, target: 0 }];

    let mut host_fixture = fixture_card(ELVES, B, Zone::Battlefield);
    if return_host {
        host_fixture.controller = A;
    }
    let mut game = v6_game(
        vec![aura, spell, card(ELVES, "Host creature", CardType::Creature, ManaColor::Green)],
        vec![fixture_card(ISAMARU, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand), host_fixture],
    );
    let host = stable_object(&game, ELVES);
    for definition in [ISAMARU, BOLT] {
        let source = stable_object(&game, definition);
        let cast = command(&game, A,
            |action| matches!(action, Action::Cast { source: object, .. } if *object == source),
            vec![target(Target::Object { object: host })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
    }
    let departed = stable_object(&game, ISAMARU);
    assert_eq!(game.state.object(departed).unwrap().zone, Zone::Graveyard);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut restored, A);
    let resolved = pass(&mut game, B);
    assert_eq!(resolved.events, pass(&mut restored, B).events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    if return_host {
        let returned = game.state.card(host.id).unwrap();
        assert_eq!((returned.zone, returned.owner, returned.controller), (Zone::Battlefield, B, A));
        let arrival_index = |id| resolved.events.iter().position(|row| matches!(
            row.kind, EventKind::ZoneChanged { to: Some(object), destination: Zone::Battlefield, .. }
                if object.id == id
        )).unwrap();
        assert!(arrival_index(host.id) < arrival_index(departed.id));
    }
    let arrival = game.state.card(departed.id).unwrap();
    assert_eq!(arrival.zone, Zone::Battlefield);
    assert_eq!(arrival.face_state(), FaceState::Back);
    assert_eq!(arrival.reference().incarnation, departed.incarnation + 1);
    assert!(arrival.attached_to.is_none());
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn mixed_owner_move_from_entry_bounces_a_live_spell_without_countering_it() {
    use crate::game::artifacts::instruction::MixedOwnerDestination;
    use crate::game::artifacts::{CastPermission, TriggerEvent, fixture_ability};

    let mut entrant = v6_card(CLAW, "Flash entrant", CardType::Creature, ManaColor::Blue, Some(fixed_cost(0)));
    entrant.abilities.push(fixture_ability(
        format!("{CLAW}:flash"), AbilityKind::CastPermission { permission: CastPermission::PrintedFlash },
        vec![], vec![],
    ));
    entrant.abilities.push(fixture_ability(
        format!("{CLAW}:entry-return"), AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default() },
        }],
        vec![Operation::MoveSpellOrPermanent { destination: MixedOwnerDestination::Hand }],
    ));
    let mut other = v6_card(BOLT, "Pending instant", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    other.abilities[0].instructions = vec![Operation::GainLife { amount: 4 }];
    let mut game = v6_game(vec![entrant, other, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(CLAW, B, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    let original = crate::game::scheduler::stack(&game.state)[0].id;
    pass(&mut game, A);
    let flash = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&flash).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    let pending = decision(&game, B);
    let offer = pending.offers.iter().find(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.id == "target_0").unwrap();
    let spell = stable_object(&game, BOLT);
    assert!(slot.options.contains(&ChoiceValue::Target { target: Target::Stack { stack: original } }));
    assert!(!slot.options.contains(&ChoiceValue::Target { target: Target::Object { object: spell } }));
    let choose = command(&game, B, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Stack { stack: original })]);
    game.submit(&choose).unwrap();
    pass(&mut game, A);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut restored, B).events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.card(spell.id).unwrap().zone, Zone::Hand);
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert!(crate::game::events::journal(&game.state).iter().any(|row| matches!(row.kind,
        crate::game::events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackRemovedByEffect {
            stack, ..
        }) if stack == original)));
}

#[test]
fn mixed_owner_library_move_keeps_the_top_card_for_a_spell_and_a_permanent() {
    use crate::game::artifacts::instruction::MixedOwnerDestination;

    let mut mover = v6_card(CLAW, "Ordered move", CardType::Instant, ManaColor::Blue, Some(fixed_cost(0)));
    mover.abilities[0].targets = vec![TargetRequirement::spell_or_nonland_permanent()];
    mover.abilities[0].instructions = vec![
        Operation::MoveSpellOrPermanent { destination: MixedOwnerDestination::LibrarySecondFromTop },
    ];
    let mut contender = v6_card(BOLT, "Pending instant", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    contender.abilities[0].instructions = vec![Operation::GainLife { amount: 4 }];
    for stack_branch in [false, true] {
        let owner = if stack_branch { A } else { B };
        let mut game = v6_game(vec![
            mover.clone(), contender.clone(), card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ], vec![
            fixture_card(CLAW, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(PLAINS, owner, Zone::Library), fixture_card(PLAINS, owner, Zone::Library),
        ]);
        let top = game.state.top_of_library(owner).unwrap();
        let moved = stable_object(&game, if stack_branch { BOLT } else { ELVES });
        let chosen = if stack_branch {
            let contender = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == moved), vec![]);
            game.submit(&contender).unwrap();
            Target::Stack { stack: crate::game::scheduler::stack(&game.state)[0].id }
        } else {
            Target::Object { object: moved }
        };
        let source = stable_object(&game, CLAW);
        let pick = |action: &Action| matches!(action, Action::Cast { source: object, .. } if *object == source);
        let bad = command(&game, A, pick, vec![target(Target::Object { object: stable_object(&game, MOUNTAIN) })]);
        let before = snapshot(&game);
        assert!(game.submit(&bad).is_err());
        assert_eq!(snapshot(&game), before);
        let cast = command(&game, A, pick, vec![target(chosen)]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(pass(&mut game, B).events, pass(&mut restored, B).events);
        assert_eq!(snapshot(&game), snapshot(&restored));
        let library = game.state.library_objects(owner).unwrap();
        assert_eq!(library[0], top);
        assert_eq!(library[1].id, moved.id);
        assert_eq!(game.state.player(A).unwrap().life, 40);
    }
}


#[test]
fn own_death_returns_tapped_land_to_owner_and_replays_exact_incarnation() {
    use crate::game::artifacts::{
        CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability,
        instruction::ReanimateReturnController,
    };
    use crate::game::events::death_observers::{DiesObserverFilter, DiesSubjectFilter};
    use crate::game::state::FaceState;

    let mut front = card(ISAMARU, "Transforming creature", CardType::Creature, ManaColor::Red);
    front.layout = CardLayout::Transform;
    front.secondary_face = Some(CardFaceDefinition {
        face_id: "reverse".into(), name: "Reverse land".into(), card_types: vec![CardType::Land],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![],
        colors: vec![], mana_cost: None, aura_enchant: None, saga_final_chapter: None,
        abilities: vec![fixture_ability(format!("{ISAMARU}:reverse:mana"),
            AbilityKind::Activated { activation: ActivationSpec::from_v1(ManaColor::Red) }, vec![], vec![])],
    });
    front.abilities.push(fixture_ability(format!("{ISAMARU}:death"),
        AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: crate::game::events::SourceRoster::Battlefield,
            filter: DiesObserverFilter { subject: DiesSubjectFilter::SelfIncarnation, ..Default::default() },
            intervening: None,
        }}, vec![], vec![Operation::ReanimateContextCardLki {
            controller: ReanimateReturnController::ContextOwner, tapped: true,
            entry_counter: None, return_as_enchantment: false, transformed_entry: true,
        }]));
    let mut invalid = front.clone();
    invalid.secondary_face = None;
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());
    let mut bolt = v6_card(BOLT, "Damage fixture", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    bolt.abilities[0].targets = vec![TargetRequirement::Creature];
    bolt.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
    let mut stolen = fixture_card(ISAMARU, B, Zone::Battlefield);
    stolen.controller = A;
    let mut game = v6_game(vec![front, bolt], vec![stolen, fixture_card(BOLT, A, Zone::Hand)]);
    let target_ref = stable_object(&game, ISAMARU);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: target_ref })]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let departed = stable_object(&game, ISAMARU);
    assert_eq!(game.state.object(departed).unwrap().zone, Zone::Graveyard);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        assert_eq!(pass(&mut game, actor).events, pass(&mut replay, actor).events);
    }
    let back = game.state.card(departed.id).unwrap();
    assert_eq!((back.zone, back.face_state(), back.controller, back.tapped),
        (Zone::Battlefield, FaceState::Back, B, true));
    assert_eq!(back.reference().incarnation, departed.incarnation + 1);
    assert_eq!(game.snapshot(), replay.snapshot());
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}
