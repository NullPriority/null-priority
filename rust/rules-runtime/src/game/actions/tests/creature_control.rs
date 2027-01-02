#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, Action, Arc, B, BOLT, CardType, ChoiceValue, CostSpec, ELVES, ErrorCode, FixtureCard, Game,
    ISAMARU, MOUNTAIN, ManaColor, ManaCost, ObjectPredicate, ObjectRef, Operation, PLAINS, Target,
    TargetRequirement, Zone, card, choice, command, current_characteristics, decision,
    fixture_card, pass, reject_unchanged, snapshot, stable_object, v6_game,
};

#[test]
fn announced_opponent_creature_control_retains_distinct_roles_and_applies_all_three_clauses() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::ControllerRelation;
    const SPELL: &str = "46000000-0000-4000-8000-0000000001c1";
    let mut spell = card(SPELL, "Announced creature control", CardType::Sorcery, ManaColor::Red);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    spell.abilities[0].target_groups = vec![TargetGroup {
        distinct_controllers: true,
        ..TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature], controller: ControllerRelation::Opponent,
                ..Default::default() },
        }, TargetCount::AnyNumber { minimum: 0 })
    }];
    spell.abilities[0].instructions = vec![Operation::GainControlAnnouncedCreatures];
    let mut game = v6_game(vec![
        spell, card(ELVES,"Chosen Creature",CardType::Creature,ManaColor::Green),
        card(ISAMARU,"Other Creature",CardType::Creature,ManaColor::White),
    ], vec![
        fixture_card(SPELL,A,Zone::Hand),
        FixtureCard { tapped: true, ..fixture_card(ELVES,B,Zone::Battlefield) },
        FixtureCard { tapped: true, ..fixture_card(ISAMARU,B,Zone::Battlefield) },
    ]);
    let chosen = stable_object(&game, ELVES);
    let other = stable_object(&game, ISAMARU);
    let cast = |game: &Game, choices: Vec<ObjectRef>| command(game,A,
        |action| matches!(action, Action::Cast { .. }),
        vec![choice(&super::super::grouped_targets::target_slot(TargetGroupId(0)),
            choices.into_iter().map(|object| ChoiceValue::Target { target: Target::Object { object } }).collect())]);
    let before = snapshot(&game);
    assert!(game.submit(&cast(&game,vec![chosen,other])).is_err());
    assert_eq!(snapshot(&game),before);
    game.submit(&cast(&game,vec![chosen])).unwrap();
    let mut replay = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
    }
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(game.state.object(chosen).unwrap().controller,A);
    assert!(!game.state.object(chosen).unwrap().tapped);
    assert!(current_characteristics(&game.state,&game.catalog,chosen).unwrap().unwrap()
        .keywords.contains(&crate::game::artifacts::Keyword::Haste));
    assert_eq!(game.state.object(other).unwrap().controller,B);
    assert!(game.state.object(other).unwrap().tapped);
}

#[test]
fn paid_announced_creature_control_charges_each_target_after_the_first() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::PerTargetManaCost;
    let mut spell = card(BOLT, "Paid creature control", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 0 },
    )];
    spell.abilities[0].instructions = vec![Operation::GainControlAnnouncedCreatures];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![spell.clone()]).is_err());
    spell.abilities[0].costs = Some(CostSpec {
        per_target_mana: Some(PerTargetManaCost { mana: ManaCost { generic: 2, colored: [0, 0, 0, 1, 0, 0] }}),
        ..Default::default()
    });
    let mut fixtures = vec![fixture_card(BOLT, A, Zone::Hand)];
    fixtures.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
    fixtures.extend((0..3).map(|_| fixture_card(ISAMARU, B, Zone::Battlefield)));
    let mut game = v6_game(vec![spell, card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),
        card(ISAMARU,"Creature",CardType::Creature,ManaColor::White)], fixtures);
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let offer = decision(&game,A).offers.into_iter().find(|offer| cast(&offer.action)).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.id == "target_group_0").unwrap();
    let over = command(&game,A,cast,vec![choice("target_group_0",slot.options[..3].to_vec())]);
    let before = snapshot(&game);
    assert!(game.submit(&over).is_err());
    assert_eq!(snapshot(&game),before);
    let paid = command(&game,A,cast,vec![choice("target_group_0",slot.options[..2].to_vec())]);
    game.submit(&paid).unwrap();
    let receipt = crate::game::scheduler::stack(&game.state)[0].paid_cost.as_ref().unwrap();
    assert_eq!(receipt.declaration.target_groups[0].count,2);
    assert_eq!(receipt.mana_spent[ManaColor::Red.index()],4);
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut restored,seat).events);
    }
    assert_eq!(snapshot(&game),snapshot(&restored));
    assert_eq!(game.state.battlefield().filter(|card| card.definition == ISAMARU && card.controller == A).count(),2);
}

#[test]
fn paid_x_control_keeps_the_exact_indefinite_targets_without_untapping_them() {
    use crate::game::artifacts::TargetGroup;
    let mut spell = card(BOLT,"Announced indefinite control",CardType::Sorcery,ManaColor::Blue);
    spell.mana_cost = Some(ManaCost {generic:0, colored:[0,4,0,0,0,0]});
    spell.abilities[0].target_groups = vec![TargetGroup::paid_x_control_cohort()];
    spell.abilities[0].costs = Some(CostSpec {x_units:2,..Default::default()});
    spell.abilities[0].instructions = vec![Operation::GainControlAnnouncedPermanents];
    let mut rows = vec![fixture_card(BOLT,A,Zone::Hand),
        FixtureCard {tapped:true,..fixture_card(ELVES,B,Zone::Battlefield)},
        fixture_card(ISAMARU,B,Zone::Battlefield)];
    rows.extend((0..6).map(|_|fixture_card(PLAINS,A,Zone::Battlefield)));
    let mut game = v6_game(vec![
        spell, card(PLAINS,"Island",CardType::Land,ManaColor::Blue),
        card(ELVES,"First",CardType::Creature,ManaColor::Green),
        card(ISAMARU,"Second",CardType::Creature,ManaColor::White),
    ],rows);
    let first = stable_object(&game,ELVES);
    let second = stable_object(&game,ISAMARU);
    let declare = |game: &Game, objects: &[ObjectRef]| command(game,A,
        |action|matches!(action,Action::Cast{..}),vec![
            choice("x",vec![ChoiceValue::Number {value:1}]),
            choice("target_group_0",objects.iter().copied().map(|object|
                ChoiceValue::Target {target:Target::Object {object}}).collect()),
        ]);
    let refused = declare(&game,&[first,second]);
    reject_unchanged(&mut game,&refused,ErrorCode::InvalidSelection);
    let paid = declare(&game,&[first]);
    game.submit(&paid).unwrap();
    let mut replay = Game::restore(game.catalog.clone(),game.snapshot()).unwrap();
    for seat in [A,B] {
        assert_eq!(pass(&mut game,seat).events,pass(&mut replay,seat).events);
    }
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(game.state.object(first).unwrap().controller,A);
    assert!(game.state.object(first).unwrap().tapped);
    assert_eq!(game.state.object(second).unwrap().controller,B);
}
