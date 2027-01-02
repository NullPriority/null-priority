#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, Arc, B, BOLT, COUNTERSPELL, CardType, ChoiceValue, CostSpec, ELVES,
    EventKind, FOREST, Game, ISAMARU, MOUNTAIN, ManaColor, ManaOutput, ObjectPredicate, Operation,
    PLAINS, Target, TargetRequirement, Zone, card, choice, command, decision, fixed_cost,
    fixture_card, mana_activation, pass, snapshot, stable_object, target, v6_game,
};

#[test]
fn other_spell_draw_excludes_own_cast_but_counts_copy_controllers_cast() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
    use crate::game::artifacts::instruction_path::EffectCondition;

    let mut spell = card(BOLT, "Damage and other-spell draw", CardType::Instant, ManaColor::Red);
    spell.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    spell.abilities[0].instructions = vec![
        Operation::Damage { target: 0, amount: 2 },
        Operation::Conditional {
            condition: EffectCondition::OtherSpellCastThisTurn,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        },
    ];
    let mut wrong_target = spell.clone();
    wrong_target.abilities[0].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![wrong_target]).is_err());

    let mut copier = card(COUNTERSPELL, "Spell copier", CardType::Instant, ManaColor::Blue);
    copier.abilities[0].targets = vec![TargetRequirement::StackSpell {
        exclude_self: true, predicate: None,
    }];
    copier.abilities[0].instructions = vec![Operation::CopyStackItem {
        source: StackCopySource::Target { slot: 0 },
        target_mode: StackCopyTargetMode::RetainTargetsOnly,
    }];
    let mut game = v6_game(
        vec![spell, copier, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            card(PLAINS, "Island", CardType::Land, ManaColor::Blue)],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(COUNTERSPELL, B, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(PLAINS, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(PLAINS, B, Zone::Library)],
    );
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    game.submit(&command(&game, A, cast, vec![target(Target::Player { seat: B })])).unwrap();
    let original = crate::game::scheduler::stack(&game.state)[0].id;
    pass(&mut game, A);
    game.submit(&command(&game, B, cast, vec![target(Target::Stack { stack: original })])).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert!(crate::game::scheduler::stack(&game.state).last().unwrap().is_copy);

    let mut restored = Game::restore(game.catalog.clone(), game.snapshot()).unwrap();
    for _ in 0..2 {
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.player(B).unwrap().life, 36);
    assert!(game.state.objects_in(A, Zone::Hand).is_empty());
    assert_eq!(game.state.objects_in(B, Zone::Hand).len(), 1);
}

#[test]
fn paid_self_kicker_alone_offers_land_exile_and_replays_the_bound_cast() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability};

    for pay in [false, true] {
        let mut creature = card(BOLT, "Self cast exile", CardType::Creature, ManaColor::Green);
        creature.mana_cost = Some(fixed_cost(0));
        let mut price = fixed_cost(1);
        price.colored[ManaColor::Colorless.index()] = 1;
        creature.abilities[0].costs = Some(CostSpec { kicker: Some(price), ..Default::default() });
        creature.abilities.push(fixture_ability(
            format!("{BOLT}:trigger:front:n2"),
            AbilityKind::Triggered { event: TriggerEvent::SelfKickedSpellCast },
            vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
            }}],
            vec![Operation::Exile { target: 0 }],
        ));
        let mut rock = card(ISAMARU, "Colorless fixture", CardType::Artifact, ManaColor::Colorless);
        rock.abilities.push(mana_activation(ISAMARU, ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])));
        let mut game = v6_game(
            vec![creature, rock, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
            vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Battlefield)],
        );
        let rock = stable_object(&game, ISAMARU);
        let land = stable_object(&game, MOUNTAIN);
        if pay {
            for mana_source in [rock, stable_object(&game, FOREST)] {
                let tap = command(&game, A,
                    |action| matches!(action, Action::Activate { source, .. } if *source == mana_source),
                    vec![]);
                game.submit(&tap).unwrap();
            }
        }
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
            if pay { vec![choice("kicker", vec![ChoiceValue::Option { id: "pay".into() }])] }
            else { vec![] });
        let committed = game.submit(&cast).unwrap();
        assert!(committed.events.iter().any(|event|
            matches!(event.kind, EventKind::SpellCast { kicker_paid, .. } if kicker_paid == pay)));
        if !pay {
            assert!(decision(&game, A).offers.iter().all(|offer|
                !matches!(offer.action, Action::ChooseTriggerTargets { .. })));
            assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
            continue;
        }
        let target_land = |object| command(&game, A,
            |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![target(Target::Object { object })]);
        let wrong = target_land(rock);
        let right = target_land(land);
        let before = snapshot(&game);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(snapshot(&game), before);
        game.submit(&right).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for actor in [A, B] {
            assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.card(land.id).unwrap().zone, Zone::Exile);
        assert_eq!(game.state.card(rock.id).unwrap().zone, Zone::Battlefield);
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    }
}

#[test]
fn fixed_cast_results_use_committed_payment_and_permanent_targets() {
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::{CounterKind, TriggerEvent, fixture_ability};
    use crate::game::combat::declaration_rules::DeclarationRestriction;
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};

    for (paid_evasion, qualified) in [(true, false), (true, true), (false, false), (false, true)] {
        let mut observer = card(ISAMARU, "Cast observer", CardType::Creature, ManaColor::White);
        let (event, body) = if paid_evasion {
            (TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                timing: Timing::paid_noncreature_cast_by_controller(4), limit: None, intervening: None,
            }), vec![
                Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 },
                Operation::GrantSelfDeclarationRestriction { restriction: DeclarationRestriction::CantBeBlocked },
            ])
        } else {
            (TriggerEvent::ControllerCastTargetingPermanent,
                vec![Operation::Incubate { amount: AmountExpr::Fixed(2), repetitions: 1 }])
        };
        observer.abilities.push(fixture_ability(
            format!("{ISAMARU}:trigger:front:n1"), AbilityKind::Triggered { event }, vec![], body,
        ));
        let mut spell = card(BOLT, "Ordinary test spell", CardType::Instant, ManaColor::Red);
        spell.mana_cost = Some(fixed_cost(if paid_evasion && qualified { 4 } else { 0 }));
        if !paid_evasion && qualified {
            spell.abilities[0].targets = vec![TargetRequirement::Creature];
            spell.abilities[0].instructions = vec![Operation::TapTarget { target: 0 }];
        } else {
            spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield)];
        fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        let mut game = v6_game(vec![observer, spell, card(ELVES, "Creature decoy", CardType::Creature, ManaColor::Green),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)], fixtures);
        let observer = stable_object(&game, ISAMARU);
        let subject = stable_object(&game, ELVES);
        let choices = if !paid_evasion && qualified { vec![target(Target::Object { object: subject })] }
            else { vec![] };
        let spell = command(&game, A, |act| matches!(act, Action::Cast { .. }), choices);
        game.submit(&spell).unwrap();
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), if qualified { 2 } else { 1 });
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for actor in [A, B] {
            assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
        }
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(game.state.counter_kind_count(observer, CounterKind::PlusOnePlusOne).unwrap(),
            u32::from(paid_evasion && qualified));
        let tokens: Vec<_> = game.state.battlefield().filter(|card|
            game.state.synthetic_token_form(card.reference()).is_some()).collect();
        assert_eq!(tokens.len(), usize::from(!paid_evasion && qualified));
        if let [token] = tokens.as_slice() {
            assert_eq!(token.controller, A);
            assert_eq!(game.state.counter_kind_count(token.reference(), CounterKind::PlusOnePlusOne).unwrap(), 2);
        }
    }
}

#[test]
fn named_hand_cast_checks_previous_committed_cast_and_restores_before_win() {
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::RecipientRef;
    use crate::game::state::LibraryPosition;

    let name = "Named hand spell fixture";
    let mut spell = card(BOLT, name, CardType::Sorcery, ManaColor::White);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].instructions = vec![Operation::Conditional {
        condition: EffectCondition::NamedHandCastAfterAnother { name: name.into() },
        then_body: vec![Operation::WinGame { recipient: RecipientRef::Controller }],
        else_body: vec![Operation::MoveSourceToOwnerZone { destination: Zone::Library,
            position: Some(LibraryPosition::FromTop(7)) }, Operation::GainLife { amount: 7 }],
    }];
    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(BOLT, A, Zone::Hand)];
    fixtures.extend((0..8).map(|_| fixture_card(FOREST, A, Zone::Library)));
    let mut game = v6_game(vec![spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green)], fixtures);
    let cast = |game: &Game| command(game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
    let first = cast(&game);
    let first_source = decision(&game, A).offers.iter().find(|offer| offer.id == first.offer_id)
        .and_then(|offer| match offer.action { Action::Cast { source, .. } => Some(source), _ => None }).unwrap();
    game.submit(&first).unwrap();
    let resolving = game.state.card(first_source.id).unwrap().reference();
    pass(&mut game, A);
    let first_resolution = pass(&mut game, B);
    let events = &first_resolution.events;
    let exits: Vec<_> = events.iter().enumerate().filter_map(|(index, event)| match event.kind {
        EventKind::ZoneChanged { from: Some(source), origin: Zone::Stack, destination, .. }
            if source == resolving => Some((index, destination)),
        _ => None,
    }).collect();
    let [(moved, Zone::Library)] = exits.as_slice() else { panic!("named spell must leave the stack exactly once"); };
    assert!(events.iter().skip(*moved + 1).any(|event|
        matches!(event.kind, EventKind::LifeGained { seat: A, amount: 7, .. })));
    assert!(game.state.result().is_none());
    assert_eq!(game.state.player(A).unwrap().life, 47);
    let library = game.state.objects_in(A, Zone::Library);
    assert_eq!(library.iter().rev().nth(6), Some(&first_source.id));

    let second = cast(&game);
    game.submit(&second).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for actor in [A, B] {
        assert_eq!(pass(&mut game, actor).events, pass(&mut restored, actor).events);
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.result(), Some(crate::game::state::GameResult::Winner(A)));
}
