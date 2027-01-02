#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{CounterKind, fixture_ability, action_targets::SuspendedBattlefieldBranch as Branch};

const BUG: &str = "8b85a5a1-423a-40e3-a9c7-83f4cad37cb7";

fn counter_seed() -> CardDefinition {
    let mut seed = card(BOLT,"Two counter kinds",CardType::Instant,ManaColor::Red);
    seed.abilities[0].targets = vec![TargetRequirement::Creature];
    seed.abilities[0].instructions = vec![
        Operation::AddCounters { target:0,kind:CounterKind::Time,count:1 },
        Operation::AddCounters { target:0,kind:CounterKind::PlusOnePlusOne,count:1 },
    ];
    seed
}

fn seed_counters(game:&mut Game, object:ObjectRef) {
    let seed = stable_object(game,BOLT);
    let cast_seed = command(game,A,|action| matches!(action,Action::Cast { source,.. } if *source==seed),
        vec![target(Target::Object { object })]);
    game.submit(&cast_seed).unwrap();
    pass(game,A);
    pass(game,B);
    assert_eq!(game.state.counter_count(object,"time").unwrap(),1);
    assert_eq!(game.state.counter_count(object,"+1/+1").unwrap(),1);
}

#[test]
fn one_counter_adjustment_does_not_require_other_kinds_and_honors_buyback() {
    let mut spin = card(COUNTERSPELL,"One counter choice",CardType::Instant,ManaColor::Blue);
    spin.abilities[0].id = format!("{COUNTERSPELL}:spell:front");
    spin.abilities[0].targets = vec![TargetRequirement::PermanentOrSuspended { battlefield:Branch::AnyPermanent }];
    spin.abilities[0].instructions = vec![Operation::AdjustOneTargetCounter { time_only_optional:false }];
    spin.abilities.push(fixture_ability(format!("{COUNTERSPELL}:static:front:n1"),
        AbilityKind::CastPermission { permission:CastPermission::Buyback { mana:fixed_cost(3),additional_costs:vec![] } },
        vec![],vec![]));
    let mut fixtures = vec![fixture_card(BOLT,A,Zone::Hand),fixture_card(COUNTERSPELL,A,Zone::Hand),
        fixture_card(ELVES,B,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Battlefield)];
    fixtures.extend((0..4).map(|_|fixture_card(PLAINS,A,Zone::Battlefield)));
    let mut game = v6_game(vec![spin,counter_seed(),card(ELVES,"Creature",CardType::Creature,ManaColor::Green),
        card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red),card(PLAINS,"Island",CardType::Land,ManaColor::Blue)],fixtures);
    let object = stable_object(&game,ELVES);
    seed_counters(&mut game,object);
    let spell = stable_object(&game,COUNTERSPELL);
    let command = command(&game,A,|action| matches!(action,Action::Cast { source,.. } if *source==spell),
        vec![choice("buyback",vec![ChoiceValue::Option { id:"pay".into() }]),
            target(Target::Object { object })]);
    game.submit(&command).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let choose = |values| super::command(&restored,A,|action| *action==Action::Choose,
        vec![choice("adjust_counter_kinds",values)]);
    let time = ChoiceValue::Option { id:"remove:time".into() };
    let other = ChoiceValue::Option { id:"add:+1/+1".into() };
    let both = choose(vec![time.clone(),other]);
    let legal = choose(vec![time]);
    reject_unchanged(&mut restored,&both,ErrorCode::InvalidSelection);
    restored.submit(&legal).unwrap();
    assert_eq!(restored.state.counter_count(object,"time").unwrap(),0);
    assert_eq!(restored.state.counter_count(object,"+1/+1").unwrap(),1);
    assert_eq!(restored.state.card(spell.id).unwrap().zone,Zone::Hand);
}

#[test]
fn optional_time_adjustment_filters_foreign_and_nontime_targets_and_restores() {
    let mut bug = card(BUG,"Optional time choice",CardType::Artifact,ManaColor::Colorless);
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result = ActivationResult::Stack;
    bug.abilities.push(fixture_ability(format!("{BUG}:adjust"),AbilityKind::Activated { activation },
        vec![TargetRequirement::PermanentOrSuspended { battlefield:Branch::ControlledPermanentOrOwnedSuspended }],
        vec![Operation::AdjustOneTargetCounter { time_only_optional:true }]));
    for accept in [false,true] {
        let mut game = v6_game(vec![bug.clone(),counter_seed(),
            card(ELVES,"Controlled creature",CardType::Creature,ManaColor::Green),
            card(ISAMARU,"Opposing creature",CardType::Creature,ManaColor::White),
            card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],vec![
            fixture_card(BUG,A,Zone::Battlefield),fixture_card(BOLT,A,Zone::Hand),
            fixture_card(ELVES,A,Zone::Battlefield),fixture_card(ISAMARU,B,Zone::Battlefield),
            fixture_card(MOUNTAIN,A,Zone::Battlefield)]);
        let object = stable_object(&game,ELVES);
        let foreign = stable_object(&game,ISAMARU);
        seed_counters(&mut game,object);
        let activate = |object| command(&game,A,|action| matches!(action,Action::Activate { ability,.. } if ability.ends_with(":adjust")),
            vec![target(Target::Object { object })]);
        let denied = activate(foreign);
        let valid = activate(object);
        reject_unchanged(&mut game,&denied,ErrorCode::InvalidSelection);
        game.submit(&valid).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        let choose = |values| command(&restored,A,|action| *action==Action::Choose,vec![choice("adjust_counter_kinds",values)]);
        let bad = choose(vec![ChoiceValue::Option { id:"add:+1/+1".into() }]);
        let valid = choose(if accept { vec![ChoiceValue::Option { id:"add:time".into() }] } else { vec![] });
        reject_unchanged(&mut restored,&bad,ErrorCode::InvalidSelection);
        restored.submit(&valid).unwrap();
        assert_eq!(restored.state.counter_count(object,"time").unwrap(),if accept {2} else {1});
        assert_eq!(restored.state.counter_count(object,"+1/+1").unwrap(),1);
    }
}

#[test]
fn optional_time_adjustment_uses_only_the_committed_suspended_incarnation() {
    use crate::game::wire::ExileForLaterKind;
    let mut bug = card(BUG,"Time keeper",CardType::Artifact,ManaColor::Colorless);
    let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
    activation.result = ActivationResult::Stack;
    bug.abilities.push(fixture_ability(format!("{BUG}:adjust"),AbilityKind::Activated { activation },
        vec![TargetRequirement::PermanentOrSuspended { battlefield:Branch::ControlledPermanentOrOwnedSuspended }],
        vec![Operation::AdjustOneTargetCounter { time_only_optional:true }]));
    let mut spell = card(BOLT,"Suspend witness",CardType::Sorcery,ManaColor::Red);
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    spell.abilities.push(fixture_ability(format!("{BOLT}:suspend"),
        AbilityKind::CastPermission { permission:CastPermission::Suspend {
            mana:ManaCost { generic:0,colored:[0,0,0,1,0,0] },
            time_counters:2,
        }},vec![],vec![]));
    let mut game = v6_game(vec![bug,spell,card(MOUNTAIN,"Mountain",CardType::Land,ManaColor::Red)],
        vec![fixture_card(BUG,A,Zone::Battlefield),fixture_card(BOLT,A,Zone::Hand),
            fixture_card(BOLT,A,Zone::Exile),fixture_card(MOUNTAIN,A,Zone::Battlefield)]);
    let ordinary = game.state.card(game.state.objects_in(A,Zone::Exile)[0]).unwrap().reference();
    let suspend = command(&game,A,|action| matches!(action,Action::ExileForLater { designation:ExileForLaterKind::Suspend,.. }),vec![]);
    game.submit(&suspend).unwrap();
    let suspended = game.state.objects_in(A,Zone::Exile).iter().filter_map(|&id|game.state.card(id))
        .map(|card|card.reference()).find(|&card|card!=ordinary).unwrap();
    assert_eq!(game.state.counter_count(suspended,"time").unwrap(),2);
    let activate = |object| command(&game,A,|action| matches!(action,Action::Activate { ability,.. } if ability.ends_with(":adjust")),
        vec![target(Target::Object { object })]);
    let denied = activate(ordinary);
    let accepted = activate(suspended);
    reject_unchanged(&mut game,&denied,ErrorCode::InvalidSelection);
    game.submit(&accepted).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let mut restored = Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
    let remove = command(&restored,A,|action| *action==Action::Choose,
        vec![choice("adjust_counter_kinds",vec![ChoiceValue::Option { id:"remove:time".into() }])]);
    restored.submit(&remove).unwrap();
    assert_eq!(restored.state.counter_count(suspended,"time").unwrap(),1);
    assert_eq!(restored.state.counter_count(ordinary,"time").unwrap(),0);
}
