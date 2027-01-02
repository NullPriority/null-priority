#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::scheduler;
use super::{
    A, AbilityKind, Action, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    Arc, B, BOLT, CardType, ChoiceValue, CostSpec, ELVES, EventKind, FOREST, Fixture,
    FixturePlayer, Game, GameConfig, ISAMARU, MOUNTAIN, ManaColor, ObjectCost, Operation, SeatId,
    SelectedCost, Target, TargetRequirement, Viewer, Zone, card, choice, command, decision, events,
    fixed_cost, fixture_card, pass, snapshot, stable_object, target, v6_card, v6_game,
};

#[test]
fn max_speed_selected_discard_pays_then_replays_the_draw() {
    use crate::game::artifacts::{ActivationAccess, ActivationRequirements, fixture_ability};
    use crate::game::artifacts::quantity::PublicCondition;
    const ROAD: &str = "dc552ca8-76f8-42f1-88e6-7d22f5ea3460";
    let mut road = card(ROAD,"Speed land",CardType::Land,ManaColor::Colorless);
    road.basic = false;
    road.subtypes.clear();
    road.abilities.push(fixture_ability(format!("{ROAD}:speed"), AbilityKind::StartYourEngines, vec![], vec![]));
    let ability = format!("{ROAD}:draw");
    let mut draw = fixture_ability(
        ability.clone(),
        AbilityKind::Activated { activation: ActivationSpec {
            access:ActivationAccess::BattlefieldController, spend_restriction:None,
            requirements:ActivationRequirements {
                condition:Some(PublicCondition::ControllerMaxSpeed), ..Default::default()
            },
            timing:ActivationTiming::Priority, result:ActivationResult::Stack,
            cost:ActivationCost { mana:fixed_cost(3), tap_source:true, ..ActivationSpec::from_v1(ManaColor::Colorless).cost },
        }},
        vec![], vec![Operation::Draw { amount:1 }],
    );
    draw.costs = Some(CostSpec {
        objects:vec![ObjectCost::Selected {
            term:SelectedCost::discard_multiple(1, crate::game::artifacts::selected_cost::SourceRelation::Eligible,None)
        }],
        ..Default::default()
    });
    road.abilities.push(draw);
    let mut pinger = card(ELVES,"Speed starter",CardType::Creature,ManaColor::Red);
    pinger.abilities.push(fixture_ability(
        format!("{ELVES}:ping"),
        AbilityKind::Activated { activation: ActivationSpec {
            access:ActivationAccess::BattlefieldController, spend_restriction:None,
            requirements:Default::default(), timing:ActivationTiming::Priority,
            result:ActivationResult::Stack,
            cost:ActivationCost { mana:fixed_cost(0), tap_source:false, ..ActivationSpec::from_v1(ManaColor::Colorless).cost },
        }},
        vec![TargetRequirement::Player], vec![Operation::Damage { target:0, amount:1 }],
    ));
    let mut cards = vec![fixture_card(ROAD,A,Zone::Hand),fixture_card(ELVES,A,Zone::Battlefield),
        fixture_card(FOREST,B,Zone::Hand), fixture_card(FOREST,A,Zone::Hand)];
    cards.extend((0..3).map(|_|fixture_card(FOREST,A,Zone::Battlefield)));
    for side in [A,B] { cards.extend((0..8).map(|_|fixture_card(FOREST,side,Zone::Library))); }
    let mut game = v6_game(
        vec![road,pinger,card(FOREST,"Forest",CardType::Land,ManaColor::Green)],cards);
    let road = stable_object(&game,ROAD);
    let play = command(&game,A,|action| matches!(action,Action::PlayLand { source, .. } if *source == road),vec![]);
    game.submit(&play).unwrap();
    assert_eq!(game.state.player(A).unwrap().speed,Some(1));
    let draw = |action: &Action| matches!(action,Action::Activate { ability: candidate, .. } if candidate == &ability);
    let pinger = stable_object(&game,ELVES);
    let select_ping = |action: &Action| matches!(action,Action::Activate { source, .. } if *source == pinger);
    for expected_speed in 2..=4 {
        assert_eq!(game.decision_owner(),Some(A));
        assert!(!decision(&game,A).offers.iter().any(|offer|draw(&offer.action)));
        let ping = command(&game,A,select_ping,vec![target(Target::Player { seat:B })]);
        game.submit(&ping).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        let increase = scheduler::stack(&game.state).last().expect("life loss triggered speed");
        assert!(events::player_speed::is_inherent_program(&increase.object.program));
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.player(A).unwrap().speed, Some(expected_speed));
        if expected_speed == 4 { break; }
        let current_turn = crate::game::scheduler::turn(&game.state).number;
        for _ in 0..96 {
            let turn = crate::game::scheduler::turn(&game.state);
            if turn.number > current_turn && turn.active == A && turn.priority == Some(A) { break; }
            let actor = game.decision_owner().unwrap();
            let advance = command(&game,actor,|action|matches!(action,
                Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),vec![]);
            game.submit(&advance).unwrap();
        }
        let turn = crate::game::scheduler::turn(&game.state);
        assert!(turn.number > current_turn && turn.active == A);
    }
    assert_eq!(game.state.player(A).unwrap().speed,Some(4));
    let current_hand_card = |g: &Game, actor| {
        let id = g.state.objects_in(actor,Zone::Hand)[0];
        g.state.card(id).unwrap().reference()
    };
    let discard = |game: &Game, seat| command(game,A,draw,vec![choice("cost_0",
        vec![ChoiceValue::CostObject { object:current_hand_card(game,seat) }])]);
    let invalid = discard(&game,B);
    let before = game.snapshot();
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before);
    let initial_hand = game.state.objects_in(A,Zone::Hand).len();
    game.submit(&discard(&game,A)).unwrap();
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),initial_hand-1);
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut restored,A);
    pass(&mut restored,B);
    assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),initial_hand);
}

#[test]
fn optional_whole_hand_redraw_collects_apnap_choices_before_private_moves_and_hits_empty_hands() {
    use crate::game::artifacts::instruction::OptionalHandRedrawPlan;
    use crate::game::events::{DamageTarget, EventKind};
    const C: SeatId = SeatId(2);
    const D: SeatId = SeatId(3);
    let mut wheel = card(BOLT, "Table redraw", CardType::Sorcery, ManaColor::Red);
    wheel.mana_cost = Some(fixed_cost(0));
    wheel.abilities[0].instructions = vec![Operation::OptionalWholeHandRedraw {
        plan: OptionalHandRedrawPlan::Table { draw: 5, damage_to_discarding_opponents: Some(5) },
    }];
    let catalog = Arc::new(crate::game::artifacts::fixture_catalog_v6(vec![
        wheel, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ]).unwrap());
    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
    for seat in [A, B, D] {
        fixtures.push(fixture_card(FOREST, seat, Zone::Hand));
    }
    for seat in [A, B, C, D] {
        fixtures.extend((0..5).map(|_| fixture_card(FOREST, seat, Zone::Library)));
    }
    let mut game = Game::from_checked_fixture(catalog, Fixture {
        game_id: "optional-redraw-table".into(), seed: 918, first_player: A, config: GameConfig::default(),
        players: [A, B, C, D].into_iter().map(|seat| FixturePlayer {
            label: format!("Seat {}", seat.0), life: 40,
        }).collect(),
        cards: fixtures,
    }).unwrap();
    let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&cast).unwrap();
    for seat in [A, B, C, D] { pass(&mut game, seat); }
    let answer = |game: &Game, seat, yes| command(game, seat, |action| *action == Action::Choose, vec![
        choice("optional_hand_redraw", vec![ChoiceValue::Option { id: if yes { "redraw" } else { "decline" }.into() }]),
    ]);
    for seat in [A, B, C] {
        assert_eq!(game.decision_owner(), Some(seat));
        assert_eq!(game.observe(Viewer::Seat(D)).unwrap().decision, None);
        let accepted = answer(&game, seat, true);
        game.submit(&accepted).unwrap();
        assert_eq!(game.state.objects_in(A, Zone::Hand).len(), 1);
        assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 1);
        assert!(game.state.objects_in(C, Zone::Hand).is_empty());
    }
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reject = answer(&restored, D, false);
    let mut forged = reject.clone();
    forged.pilot = B;
    let before = snapshot(&restored);
    assert!(restored.submit(&forged).is_err());
    assert_eq!(snapshot(&restored), before);
    let left = game.submit(&reject).unwrap();
    let replayed = restored.submit(&reject).unwrap();
    assert_eq!(left.events, replayed.events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    for (seat, hand, life) in [(A, 5, 40), (B, 5, 35), (C, 5, 35), (D, 1, 40)] {
        assert_eq!(game.state.objects_in(seat, Zone::Hand).len(), hand);
        assert_eq!(game.state.player(seat).unwrap().life, life);
    }
    let mut discards = left.events.iter().filter_map(|row| match &row.kind {
        EventKind::EffectDiscarded { owner, members, .. } => Some((*owner, members.len(), row.id)),
        _ => None,
    });
    let (ao, ac, first) = discards.next().unwrap();
    let (bo, bc, last) = discards.next().unwrap();
    assert_eq!((ao, ac, bo, bc), (A, 1, B, 1));
    assert!(first < last && discards.next().is_none());
    let drawn: Vec<_> = left.events.iter().filter_map(|row| match row.kind {
        EventKind::CardDrawn { seat, .. } if row.id > last => Some(seat),
        _ => None,
    }).collect();
    assert_eq!(drawn, [vec![A; 5], vec![B; 5], vec![C; 5]].concat());
    assert!(left.events.iter().any(|row| matches!(&row.kind,
        EventKind::Damage { target: DamageTarget::Player(C), dealt: 5, .. })));
}

#[test]
fn public_count_spells_use_the_announced_player_and_stop_on_new_hexproof() {
    use crate::game::artifacts::{fixture_catalog_v6, instruction::PublicDrawCount};
    use crate::game::scheduler::SchedulerEvent;
    const SPELL: &str = "46000000-0000-4000-8000-0000000026a1";
    const SHIELD: &str = "46000000-0000-4000-8000-0000000026a2";
    const ROCK: &str = "46000000-0000-4000-8000-0000000026a3";

    for (quantity, draws, life) in [
        (PublicDrawCount::TargetBasicLandTypes, 2, 40),
        (PublicDrawCount::ControllerArtifactsThenTargetLifeLoss, 1, 39),
        (PublicDrawCount::TargetHalfLibraryThenHalfLife, 3, 20),
    ] {
        let mut spell = v6_card(SPELL, "Public count fixture", CardType::Sorcery, ManaColor::Blue, Some(fixed_cost(0)));
        spell.abilities[0].targets = vec![TargetRequirement::Player];
        spell.abilities[0].instructions = vec![Operation::DrawByPublicCount { quantity }];
        let mut wrong = spell.clone();
        wrong.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        assert!(fixture_catalog_v6(vec![wrong]).is_err());

        let mut shield = v6_card(SHIELD, "Reply hexproof", CardType::Instant, ManaColor::White, Some(fixed_cost(0)));
        shield.abilities[0].instructions = vec![Operation::ControllerHexproofUntilEndOfTurn];
        let mut cards = vec![fixture_card(SPELL,A,Zone::Hand), fixture_card(SHIELD,B,Zone::Hand),
            fixture_card(ROCK,A,Zone::Battlefield), fixture_card(FOREST,B,Zone::Battlefield),
            fixture_card(MOUNTAIN,B,Zone::Battlefield)];
        cards.extend((0..5).map(|_| fixture_card(FOREST,B,Zone::Library)));
        let mut game = v6_game(vec![spell, shield, card(ROCK,"Counted artifact",CardType::Artifact,ManaColor::Colorless),
            card(FOREST,"Forest",CardType::Land,ManaColor::Green),card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],cards);
        let cast = command(&game,A,|action| matches!(action,Action::Cast { .. }),
            vec![target(Target::Player { seat:B })]);
        game.submit(&cast).unwrap();
        let mut protected = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        assert_eq!(game.state.objects_in(A,Zone::Hand).len(),0);
        assert_eq!(game.state.objects_in(B,Zone::Hand).len(),1+draws);
        assert_eq!(game.state.player(B).unwrap().life,life);
        assert_eq!(game.state.player(A).unwrap().life,40);
        assert_eq!(events::journal(&game.state).iter().filter(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { seat:B, .. }))).count(),1);

        pass(&mut protected,A);
        let reply = command(&protected,B,|action| matches!(action,Action::Cast { .. }),vec![]);
        protected.submit(&reply).unwrap();
        pass(&mut protected,B);
        pass(&mut protected,A);
        assert!(protected.state.player(B).unwrap().hexproof_until_end_of_turn);
        let mut restored = Game::restore(Arc::clone(&protected.catalog),protected.snapshot()).unwrap();
        for seat in [A,B] {
            assert_eq!(pass(&mut protected,seat).events,pass(&mut restored,seat).events);
        }
        assert_eq!(snapshot(&protected),snapshot(&restored));
        assert!(scheduler::stack(&restored.state).is_empty());
        assert_eq!(restored.state.objects_in(B,Zone::Library).len(),5);
        assert_eq!(restored.state.player(B).unwrap().life,40);
        assert!(!events::journal(&restored.state).iter().any(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::PublicDrawCountSealed { .. }))));
    }
}

#[test]
fn targeted_entry_draw_offer_does_not_draw_if_its_opponent_gains_hexproof() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    const SOURCE: &str = "46000000-0000-4000-8000-0000000026a4";
    const SHIELD: &str = "46000000-0000-4000-8000-0000000026a5";
    let mut source=v6_card(SOURCE,"Entry offer",CardType::Creature,ManaColor::White,Some(fixed_cost(0)));
    source.abilities.push(fixture_ability(format!("{SOURCE}:trigger:front:n1"),
        AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield },
        vec![TargetRequirement::OpponentPlayer],vec![Operation::Draw { amount:1 },Operation::OfferSeatDraw {
            offer:DrawOffer { seats:DrawOfferSeats::TargetOpponent, result:DrawOfferResult::Draw },
        }]));
    let mut shield=v6_card(SHIELD,"Reply hexproof",CardType::Instant,ManaColor::White,Some(fixed_cost(0)));
    shield.abilities[0].instructions=vec![Operation::ControllerHexproofUntilEndOfTurn];
    let mut game=v6_game(vec![source,shield,card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
        fixture_card(SOURCE,A,Zone::Hand),fixture_card(SHIELD,B,Zone::Hand),
        fixture_card(FOREST,A,Zone::Library),fixture_card(FOREST,B,Zone::Library),
    ]);
    let cast=command(&game,A,|action| matches!(action,Action::Cast { .. }),vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let targeting=|action:&Action| matches!(action,Action::ChooseTriggerTargets { .. });
    let target_self=command(&game,A,targeting,vec![target(Target::Player { seat:A })]);
    let unchanged=snapshot(&game);
    assert!(game.submit(&target_self).is_err());
    assert_eq!(snapshot(&game),unchanged);
    let announced=command(&game,A,targeting,vec![target(Target::Player { seat:B })]);
    game.submit(&announced).unwrap();
    let mut protected=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),1);
    assert_eq!(game.decision_owner(),Some(B));
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let accept=command(&game,B,|action| *action == Action::Choose,vec![
        choice("seat_draw_offer",vec![ChoiceValue::Option { id:"accept".into() }]),
    ]);
    assert_eq!(game.submit(&accept).unwrap().events,restored.submit(&accept).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(restored.state.objects_in(B,Zone::Hand).len(),2);

    pass(&mut protected,A);
    let cast_shield=command(&protected,B,|action| matches!(action,Action::Cast { .. }),vec![]);
    protected.submit(&cast_shield).unwrap();
    pass(&mut protected,B);
    pass(&mut protected,A);
    pass(&mut protected,A);
    pass(&mut protected,B);
    assert!(scheduler::stack(&protected.state).is_empty());
    assert_eq!(protected.state.objects_in(A,Zone::Hand).len(),0);
    assert_eq!(protected.state.objects_in(B,Zone::Library).len(),1);
}

#[test]
fn dying_draw_source_counts_the_targets_graveyard_but_draws_for_its_controller() {
    use crate::game::artifacts::{ObjectPredicate, TriggerEvent, fixture_ability};
    use crate::game::artifacts::instruction::PublicDrawCount;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    const SOURCE:&str="46000000-0000-4000-8000-0000000026a6";
    const DESTROY:&str="46000000-0000-4000-8000-0000000026a7";
    let mut corpse=card(SOURCE,"Death draw fixture",CardType::Creature,ManaColor::Black);
    corpse.abilities.push(fixture_ability(format!("{SOURCE}:trigger:front:n1"),AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,cardinality:Cardinality::EachMember,
            limit:None,intervening:None,timing:Timing::Zone {
                transition:ZoneTiming::Dies,subject:SubjectRelation::Source,
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],..Default::default() },
                token:None,mana_value_at_most:None,equipped:None,
            },
        }),
    },vec![TargetRequirement::Player],vec![Operation::DrawByPublicCount {
        quantity:PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss,
    }]));
    let mut destroy=v6_card(DESTROY,"Destroy the draw source",CardType::Instant,ManaColor::Black,Some(fixed_cost(0)));
    destroy.abilities[0].targets=vec![TargetRequirement::Creature];
    destroy.abilities[0].instructions=vec![Operation::Destroy { target:0 }];
    let mut game=v6_game(vec![corpse,destroy,card(ELVES,"Buried creature",CardType::Creature,ManaColor::Green),
        card(FOREST,"Forest",CardType::Land,ManaColor::Green)],vec![
        fixture_card(SOURCE,A,Zone::Battlefield),fixture_card(DESTROY,B,Zone::Hand),
        fixture_card(ELVES,A,Zone::Graveyard),fixture_card(ELVES,B,Zone::Graveyard),
        fixture_card(FOREST,A,Zone::Library),fixture_card(FOREST,A,Zone::Library),
    ]);
    let source=stable_object(&game,SOURCE);
    pass(&mut game,A);
    let cast=command(&game,B,|action| matches!(action,Action::Cast { .. }),
        vec![target(Target::Object { object:source })]);
    game.submit(&cast).unwrap();
    pass(&mut game,B);
    pass(&mut game,A);
    let choose=command(&game,A,|action| matches!(action,Action::ChooseTriggerTargets { .. }),
        vec![target(Target::Player { seat:B })]);
    game.submit(&choose).unwrap();
    let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut restored,seat).events);
    }
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(restored.state.objects_in(A,Zone::Hand).len(),1);
    assert_eq!(restored.state.objects_in(B,Zone::Hand).len(),0);
    assert_eq!(restored.state.player(A).unwrap().life,39);
    assert_eq!(restored.state.player(B).unwrap().life,40);
}

#[test]
fn optional_damage_redraw_uses_only_the_announced_opponents_damage() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};
    use crate::game::artifacts::instruction::OptionalHandRedrawPlan;
    let mut damage = card(BOLT, "Earlier damage", CardType::Instant, ManaColor::Red);
    damage.mana_cost = Some(fixed_cost(0));
    damage.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    damage.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 3 }];
    let mut dragon = card(ELVES, "Target damage redraw", CardType::Creature, ManaColor::Red);
    dragon.mana_cost = Some(fixed_cost(0));
    dragon.abilities.push(fixture_ability(format!("{ELVES}:redraw"),
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![TargetRequirement::OpponentPlayer], vec![Operation::OptionalWholeHandRedraw {
            plan: OptionalHandRedrawPlan::ControllerForTargetDamage { target: 0 },
        }]));
    const SHIELD: &str = "46000000-0000-4000-8000-0000000026a8";
    let mut shield=v6_card(SHIELD,"Reply hexproof",CardType::Instant,ManaColor::White,Some(fixed_cost(0)));
    shield.abilities[0].instructions=vec![Operation::ControllerHexproofUntilEndOfTurn];
    let mut fixtures = vec![
        fixture_card(SHIELD,B,Zone::Hand),
        fixture_card(BOLT, A, Zone::Hand), fixture_card(ELVES, A, Zone::Hand),
        fixture_card(FOREST, A, Zone::Hand), fixture_card(FOREST, B, Zone::Hand),
    ];
    fixtures.extend((0..3).map(|_| fixture_card(FOREST, A, Zone::Library)));
    let mut game = v6_game(vec![damage, dragon, shield, card(FOREST, "Forest", CardType::Land, ManaColor::Green)], fixtures);
    let hit = stable_object(&game, BOLT);
    let creature = stable_object(&game, ELVES);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == hit),
        vec![target(Target::Player { seat: B })]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let cast_dragon = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == creature),
        vec![]);
    game.submit(&cast_dragon).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let target_trigger = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    let wrong = command(&game, A, target_trigger, vec![target(Target::Player { seat: A })]);
    let before = snapshot(&game);
    assert!(game.submit(&wrong).is_err());
    assert_eq!(snapshot(&game), before);
    let announced = command(&game, A, target_trigger, vec![target(Target::Player { seat: B })]);
    game.submit(&announced).unwrap();
    let mut protected = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = command(&restored, A, |action| *action == Action::Choose, vec![
        choice("optional_hand_redraw", vec![ChoiceValue::Option { id: "redraw".into() }]),
    ]);
    restored.submit(&reply).unwrap();
    assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), 3);
    assert_eq!(restored.state.objects_in(B, Zone::Hand).len(), 2);

    pass(&mut protected,A);
    let protect=command(&protected,B,|action| matches!(action,Action::Cast { .. }),vec![]);
    protected.submit(&protect).unwrap();
    pass(&mut protected,B);
    pass(&mut protected,A);
    pass(&mut protected,A);
    pass(&mut protected,B);
    assert!(scheduler::stack(&protected.state).is_empty());
    assert_eq!(protected.state.objects_in(A,Zone::Hand).len(),1);
    assert_eq!(protected.state.objects_in(A,Zone::Library).len(),3);
    assert!(!events::journal(&protected.state).iter().any(|row|
        matches!(row.kind,EventKind::OptionalHandRedrawDecision { .. })));
}

#[test]
fn optional_redraw_modal_flashback_keeps_the_announced_grant_mode_after_restore() {
    use crate::game::artifacts::{ModeDefinition, cost::{CastModeLimitCondition, CastModeLimitSpec, ModeId}};
    use crate::game::artifacts::instruction::{CastPermissionGrant, OptionalHandRedrawPlan};
    use crate::game::actions::{OfferedCastRoute, offered_cast_route};
    const MODAL: &str = "46000000-0000-4000-8000-000000000752";

    let mut spell = card(MODAL, "Commander mode redraw", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(fixed_cost(0));
    let ability = &mut spell.abilities[0];
    ability.costs = Some(CostSpec {
        cast_mode_limit: Some(CastModeLimitSpec { condition: CastModeLimitCondition::ControlsCommander }),
        ..Default::default()
    });
    ability.min_modes = Some(1);
    ability.max_modes = Some(2);
    ability.modes = vec![
        ModeDefinition { id: ModeId(0), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![Operation::OptionalWholeHandRedraw {
                plan: OptionalHandRedrawPlan::Table { draw: 5, damage_to_discarding_opponents: None },
            }] },
        ModeDefinition { id: ModeId(1), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![Operation::GrantCastPermission {
                grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target: None },
            }] },
    ];
    let mut commander = card(ISAMARU, "Commander", CardType::Creature, ManaColor::White);
    commander.legendary = true;
    let mut subject = card(BOLT, "Spell available for flashback", CardType::Sorcery, ManaColor::Red);
    subject.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    for grant in [false, true] {
        let mut command_fixture = fixture_card(ISAMARU, A, Zone::Battlefield);
        command_fixture.commander = true;
        let mut game = v6_game(vec![spell.clone(), commander.clone(), subject.clone(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], vec![
                command_fixture, fixture_card(BOLT, A, Zone::Graveyard), fixture_card(MODAL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ]);
        let wheel = stable_object(&game, MODAL);
        let victim = stable_object(&game, BOLT);
        let modes = if grant { vec!["mode_0", "mode_1"] } else { vec!["mode_0"] };
        let cast = command(&game, A, |action| matches!(action, Action::Cast { source, .. } if *source == wheel),
            vec![choice("mode", modes.into_iter().map(|id| ChoiceValue::Option { id: id.into() }).collect())]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let mut game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            let refuse = command(&game, seat, |action| *action == Action::Choose,
                vec![choice("optional_hand_redraw", vec![ChoiceValue::Option { id: "decline".into() }])]);
            game.submit(&refuse).unwrap();
        }
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let available = decision(&restored, A).offers.iter().any(|offer|
            matches!(&offer.action, Action::Cast { source, .. } if *source == victim)
                && offered_cast_route(offer) == Some(OfferedCastRoute::GrantedFlashback));
        assert_eq!(available, grant);
        if grant {
            let flashback = command(&restored, A,
                |action| matches!(action, Action::Cast { source, .. } if *source == victim), vec![]);
            restored.submit(&flashback).unwrap();
            let mut replayed = Game::restore(Arc::clone(&restored.catalog), restored.snapshot()).unwrap();
            pass(&mut replayed, A);
            pass(&mut replayed, B);
            assert_eq!(replayed.state.player(A).unwrap().life, 41);
            assert!(replayed.state.objects_in(A, Zone::Exile).contains(&victim.id));
        }
    }
}

#[test]
fn off_turn_opponent_draw_observer_creates_one_tapped_token_for_a_two_draw_spell() {
    use crate::game::artifacts::{TokenDefinition, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens};
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing, UsageLimit};
    const WATCH: &str = "46000000-0000-4000-8000-0000000008d2";
    const SPELL: &str = "46000000-0000-4000-8000-0000000008d3";
    let id = format!("{WATCH}:trigger:front:n1");
    let token_id = format!("token:{id}:0");
    let mut watcher = card(WATCH, "Off-turn draw watcher", CardType::Creature, ManaColor::White);
    watcher.abilities.push(fixture_ability(id.clone(), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember,
            timing:Timing::OpponentOffTurnDraw, limit:Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening:None,
        }),
    }, vec![], vec![Operation::CreateToken {
        token:token_id.clone(), count:1, recipient:None, tapped:true, attacking:false, cleanup:None,
    }]));
    let token = TokenDefinition {
        id:token_id.clone(), parent_card:WATCH.into(), parent_ability:id.clone(),
        instruction_path:None, definition_sha256:String::new(), name:"Witness token".into(),
        card_types:vec![CardType::Creature], subtypes:vec!["rat".into()], colors:vec![ManaColor::Black],
        power:Some(1), toughness:Some(1), keywords:vec![], abilities:vec![], legendary:false,
    };
    let mut draw = v6_card(SPELL, "Opponent draws two", CardType::Sorcery, ManaColor::Blue, Some(fixed_cost(0)));
    draw.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
    draw.abilities[0].instructions = vec![Operation::DrawFor {
        amount:2, recipient:crate::game::artifacts::RecipientRef::AnnouncedTarget { slot:0 },
    }];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![
        watcher, draw, card(ELVES, "Draw card fixture", CardType::Creature, ManaColor::Green),
    ],vec![token]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id:"off-turn-draw-tapped-token".into(), seed:61, first_player:A, config:GameConfig::default(),
        players:[A,B].into_iter().map(|seat| FixturePlayer {
            label:format!("Seat {}",seat.0), life:40,
        }).collect(),
        cards:vec![fixture_card(WATCH,A,Zone::Battlefield),fixture_card(SPELL,A,Zone::Hand),
            fixture_card(ELVES,B,Zone::Library),fixture_card(ELVES,B,Zone::Library)],
    }).unwrap();
    let cast = command(&game,A,|action| matches!(action,Action::Cast { .. }),vec![
        choice("target_0",vec![ChoiceValue::Target { target:Target::Player { seat:B } }]),
    ]);
    game.submit(&cast).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    assert_eq!(game.state.objects_in(B,Zone::Hand).len(),2);
    assert_eq!(events::journal(&game.state).iter().filter(|row| matches!(&row.kind,
        EventKind::TriggerDiscovered { occurrence } if occurrence.ability == id)).count(),1);
    let mut restored = Game::restore(Arc::clone(&catalog),game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut restored,seat).events);
    }
    let activated = restored.state.battlefield().filter(|card| card.definition == token_id).collect::<Vec<_>>();
    assert!(matches!(activated.as_slice(),[card] if card.controller == A && card.tapped));
    assert_eq!(snapshot(&game),snapshot(&restored));
}

#[test]
fn matching_draw_and_token_offer_repeats_each_accepted_caster_reward() {
    use crate::game::artifacts::{TokenDefinition, fixture_catalog_v6_with_tokens};
    use crate::game::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    const SPELL: &str = "46000000-0000-4000-8000-0000000008d4";
    const C: SeatId = SeatId(2);
    let mut spell = v6_card(SPELL, "Matching draw offer fixture", CardType::Sorcery, ManaColor::White, Some(fixed_cost(0)));
    let parent = spell.abilities[0].id.clone();
    let token = |index| TokenDefinition {
        id:format!("token:{parent}:{index}"),parent_card:SPELL.into(),parent_ability:parent.clone(),
        instruction_path:None,definition_sha256:String::new(),name:"Offer Rabbit".into(),
        card_types:vec![CardType::Creature],subtypes:vec!["rabbit".into()],colors:vec![ManaColor::White],
        power:Some(1),toughness:Some(1),keywords:vec![],abilities:vec![],legendary:false,
    };
    let initial = token(1);
    let matching = token(2);
    spell.abilities[0].instructions = vec![
        Operation::Draw { amount:1 },
        Operation::CreateToken { token:initial.id.clone(),count:1,recipient:None,tapped:false,attacking:false,cleanup:None },
        Operation::OfferSeatDraw { offer:DrawOffer {
            seats:DrawOfferSeats::ControllerOpponents,
            result:DrawOfferResult::MatchedDrawAndTokens { token:matching.id.clone() },
        }},
    ];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![spell,
        card(ELVES, "Draw card fixture", CardType::Creature, ManaColor::Green),
    ],vec![initial, matching.clone()]).unwrap());
    let mut cards = vec![fixture_card(SPELL,A,Zone::Hand)];
    cards.extend([A,A,A,B,C].map(|seat| fixture_card(ELVES,seat,Zone::Library)));
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog),Fixture {
        game_id:"matching-draw-and-token-offer".into(), seed:54, first_player:A, config:GameConfig::default(),
        players:[A,B,C].into_iter().map(|seat| FixturePlayer {
            label:format!("Seat {}",seat.0),life:40,
        }).collect(),
        cards,
    }).unwrap();
    let cast = command(&game,A,|action| matches!(action,Action::Cast { .. }),vec![]);
    game.submit(&cast).unwrap();
    for seat in [A,B,C] { pass(&mut game, seat); }
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),1);
    let accept = |game:&Game, seat| command(game,seat,|action| *action == Action::Choose,
        vec![choice("seat_draw_offer",vec![ChoiceValue::Option { id:"accept".into() }])]);
    game.submit(&accept(&game,B)).unwrap();
    assert_eq!(game.state.objects_in(B,Zone::Hand).len(),0);
    let mut restored = Game::restore(Arc::clone(&catalog),game.snapshot()).unwrap();
    let mut declined = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    let no = command(&declined, C, |action| *action == Action::Choose,
        vec![choice("seat_draw_offer", vec![ChoiceValue::Option { id:"decline".into() }])]);
    declined.submit(&no).unwrap();
    for (seat, hand, matched) in [(A, 2, 1), (B, 1, 1), (C, 0, 0)] {
        assert_eq!(declined.state.objects_in(seat, Zone::Hand).len(), hand);
        assert_eq!(declined.state.battlefield().filter(|card|
            card.controller == seat && card.definition == matching.id).count(), matched);
    }

    let last = accept(&game,C);
    let resolved = game.submit(&last).unwrap();
    assert_eq!(resolved.events,restored.submit(&last).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&restored));
    let batches = resolved.events.iter().filter_map(|row| match &row.kind {
        EventKind::TokensCreated { creator:A, objects, .. } => Some(objects.len()),
        _ => None,
    }).collect::<Vec<_>>();
    assert_eq!(batches,[1,1]);
    for (seat, hand, tokens) in [(A,3,2),(B,1,1),(C,1,1)] {
        assert_eq!(restored.state.objects_in(seat,Zone::Hand).len(),hand);
        assert_eq!(restored.state.battlefield().filter(|card|
            card.controller == seat && card.definition == matching.id).count(),tokens);
    }
}

#[test]
fn apnap_optional_draws_prompt_every_seat_and_reward_actual_draws_after_restore() {
    use crate::game::artifacts::{ActivationAccess, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    const SOURCE: &str = "46000000-0000-4000-8000-0000000008d1";
    const C: SeatId = SeatId(2);
    let mut source = card(SOURCE, "Seat offer fixture", CardType::Artifact, ManaColor::Blue);
    source.abilities.push(fixture_ability(format!("{SOURCE}:ability:ab1"), AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController, timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: fixed_cost(0), tap_source:true, untap_source:false, sacrifice_source:false,
                exile_source:false, discard_source:false, life_payment:0,
                loyalty_delta:None, crew_power:None, energy_payment:0, selected_cost:None, station:None,
            },
            result:ActivationResult::Stack, spend_restriction:None, requirements:Default::default(),
        },
    }, vec![], vec![Operation::OfferSeatDraw { offer:DrawOffer {
        seats:DrawOfferSeats::All, result:DrawOfferResult::DrawThenGainLife,
    }}]));
    let catalog = Arc::new(fixture_catalog_v6(vec![source,
        card(ELVES, "Draw card fixture", CardType::Creature, ManaColor::Green),
    ]).unwrap());
    let mut cards = vec![fixture_card(SOURCE,A,Zone::Battlefield)];
    cards.extend([A,B,C].map(|seat| fixture_card(ELVES,seat,Zone::Library)));
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id:"apnap-seat-draw-offer".into(), seed:41, first_player:A, config:GameConfig::default(),
        players:[A,B,C].into_iter().map(|seat| FixturePlayer {
            label:format!("Seat {}",seat.0), life:40,
        }).collect(),
        cards,
    }).unwrap();
    let activate = command(&game,A,|action| matches!(action,Action::Activate { .. }),vec![]);
    game.submit(&activate).unwrap();
    for seat in [A,B,C] {
        pass(&mut game,seat);
    }
    let answer = |game:&Game, seat, id:&str| command(game,seat,|action| *action == Action::Choose,
        vec![choice("seat_draw_offer",vec![ChoiceValue::Option { id:id.into() }])]);
    assert_eq!(game.decision_owner(),Some(A));
    let before = snapshot(&game);
    assert!(game.submit(&answer(&game,A,"unknown")).is_err());
    assert_eq!(snapshot(&game), before);
    game.submit(&answer(&game,A,"accept")).unwrap();
    assert_eq!(game.decision_owner(),Some(B));
    assert_eq!(game.state.objects_in(A,Zone::Hand).len(),0);
    assert_eq!(game.state.player(A).unwrap().life,40);
    let mut restored = Game::restore(Arc::clone(&catalog),game.snapshot()).unwrap();
    for (seat,id) in [(B,"decline"),(C,"accept")] {
        let reply = answer(&game,seat,id);
        let left = game.submit(&reply).unwrap().events;
        let right = restored.submit(&reply).unwrap().events;
        assert_eq!(left,right);
    }
    assert_eq!(snapshot(&game),snapshot(&restored));
    for (seat,life,hand) in [(A,41,1),(B,40,0),(C,41,1)] {
        assert_eq!(restored.state.player(seat).unwrap().life,life);
        assert_eq!(restored.state.objects_in(seat,Zone::Hand).len(),hand);
    }
}

#[test]
fn first_draw_reveals_only_one_card_and_queues_the_paired_trigger_across_restore() {
    use crate::game::artifacts::{EntryRule, TriggerEvent, fixture_ability, fixture_catalog_v6};

    const REVEALER: &str = "46000000-0000-4000-8000-0000000005d1";
    const DRAW_SPELL: &str = "46000000-0000-4000-8000-0000000005d2";
    let reveal_trigger = format!("{REVEALER}:trigger:front:n1");
    for (basic_land, library, qualifies) in [
        (false, ELVES, true), (true, FOREST, true), (true, ELVES, false)
    ] {
        let mut source = card(REVEALER, "First draw revealer", CardType::Enchantment, ManaColor::Green);
        source.abilities.push(fixture_ability(
            format!("{REVEALER}:static:front:n1"),
            AbilityKind::Entry { rule: EntryRule::RevealFirstDraw }, vec![], vec![],
        ));
        source.abilities.push(fixture_ability(reveal_trigger.clone(), AbilityKind::Triggered {
            event: TriggerEvent::FirstDrawRevealed { basic_land },
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let mut unpaired = source.clone();
        unpaired.abilities.pop();
        assert!(fixture_catalog_v6(vec![unpaired]).is_err());
        let mut spell = card(DRAW_SPELL, "Draw twice", CardType::Sorcery, ManaColor::Blue);
        spell.mana_cost = Some(fixed_cost(0));
        spell.abilities[0].instructions = vec![Operation::Draw { amount: 2 }];
        let catalog = Arc::new(fixture_catalog_v6(vec![
            source, spell, card(ELVES, "Drawn creature", CardType::Creature, ManaColor::Green),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ]).unwrap());
        let mut cards = vec![
            fixture_card(REVEALER, A, Zone::Battlefield), fixture_card(DRAW_SPELL, A, Zone::Hand),
        ];
        cards.extend((0..4).map(|_| fixture_card(library, A, Zone::Library)));
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: format!("first-draw-reveal-{basic_land}-{qualifies}"), seed: 19,
            first_player: A, config: GameConfig::default(),
            players: vec![FixturePlayer { label: "Drawer".into(), life: 40 },
                FixturePlayer { label: "Opponent".into(), life: 40 }],
            cards,
        }).unwrap();
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);

        let reveals: Vec<_> = events::journal(&game.state).iter().filter(|row| matches!(&row.kind,
            EventKind::HandRevealed { owner: A, contents }
                if matches!(contents.as_slice(), [face] if face.definition == library))).collect();
        let [reveal] = reveals.as_slice() else { panic!("expected just the first draw to be public") };
        assert!(matches!(reveal.cause.and_then(|event| events::event_at(&game.state, event))
            .map(|row| &row.kind), Some(EventKind::CardDrawn { seat: A, facts: Some(facts) })
                if facts.ordinal == 1));
        let trigger_present = scheduler::stack(&game.state).last().is_some_and(|entry|
            entry.object.program.ability.as_deref() == Some(reveal_trigger.as_str()));
        assert_eq!(trigger_present, qualifies);

        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        if qualifies {
            pass(&mut restored, A);
            pass(&mut restored, B);
        }
        assert_eq!(restored.state.objects_in(A, Zone::Hand).len(), if qualifies { 3 } else { 2 });
        assert_eq!(events::journal(&restored.state).iter().filter(|row|
            matches!(row.kind, EventKind::HandRevealed { .. })).count(), 1);
    }
}


#[test]
fn matching_token_offer_uses_committed_x_for_each_accepted_player() {
    use crate::game::artifacts::{Keyword, TokenDefinition, fixture_catalog_v6_with_tokens};
    use crate::game::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    const SPELL: &str = "46000000-0000-4000-8000-0000000008e7";
    const C: SeatId = SeatId(2);
    let mut spell = v6_card(SPELL, "Matching X offer fixture", CardType::Sorcery, ManaColor::Red, Some(fixed_cost(0)));
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let parent = spell.abilities[0].id.clone();
    let token = |index| TokenDefinition {
        id: format!("token:{parent}:{index}"), parent_card: SPELL.into(), parent_ability: parent.clone(),
        instruction_path: None, definition_sha256: String::new(), name: "Offer creature".into(),
        card_types: vec![CardType::Creature], subtypes: vec!["elemental".into()], colors: vec![ManaColor::Red],
        power: Some(1), toughness: Some(1), keywords: vec![Keyword::Haste], abilities: vec![], legendary: false,
    };
    let opening = token(0);
    let matched = token(1);
    spell.abilities[0].instructions = vec![
        Operation::CreateTokenAmount {
            token: opening.id.clone(), amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            recipient: None, tapped: false, attacking: false, cleanup: None,
        },
        Operation::OfferSeatDraw { offer: DrawOffer {
            seats: DrawOfferSeats::ControllerOpponents,
            result: DrawOfferResult::MatchedTokens { token: matched.id.clone(), paid_x: true },
        }},
    ];
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![
        spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ], vec![opening.clone(), matched.clone()]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "matching-X-token-offer".into(), seed: 82, first_player: A, config: GameConfig::default(),
        players: [A, B, C].into_iter().map(|seat| FixturePlayer {
            label: format!("Seat {}", seat.0), life: 40,
        }).collect(),
        cards: vec![fixture_card(SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield)],
    }).unwrap();
    let cast = |game: &Game, x| command(game, A, |action| matches!(action, Action::Cast { .. }), vec![
        choice("x", vec![ChoiceValue::Number { value: x }]),
    ]);
    let before = snapshot(&game);
    let overpay = cast(&game, 3);
    assert!(game.submit(&overpay).is_err());
    assert_eq!(snapshot(&game), before);
    let legal = cast(&game, 2);
    game.submit(&legal).unwrap();
    for seat in [A, B, C] { pass(&mut game, seat); }
    let count = |game: &Game, seat, definition: &str| game.state.battlefield()
        .filter(|card| card.controller == seat && card.definition == definition).count();
    assert_eq!(count(&game, A, &opening.id), 2);
    assert_eq!(count(&game, A, &matched.id), 0);
    let respond = |game: &Game, seat, id: &str| command(game, seat, |action| *action == Action::Choose, vec![
        choice("seat_draw_offer", vec![ChoiceValue::Option { id: id.into() }]),
    ]);
    let accept = respond(&game, B, "accept");
    game.submit(&accept).unwrap();
    assert_eq!(count(&game, B, &matched.id), 0);
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    let no = respond(&restored, C, "decline");
    assert_eq!(restored.submit(&no).unwrap().events, game.submit(&no).unwrap().events);
    assert_eq!(snapshot(&restored), snapshot(&game));
    for (seat, expected) in [(A, 2), (B, 2), (C, 0)] {
        assert_eq!(count(&restored, seat, &matched.id), expected);
    }
}
