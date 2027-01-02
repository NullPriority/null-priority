#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::{
    A, AbilityKind, Action, ActivationCost, ActivationResult, ActivationTiming, Arc, B, BOLT,
    CardType, ChoiceValue, ELVES, FOREST, Game, ISAMARU, MOUNTAIN, ManaColor, Operation, Target,
    TargetRequirement, Zone, activated, card, choice, command, fixed_cost, fixture_card, pass,
    stable_object, target, v6_card, v6_game,
};
use super::activated_effects::activation_regression_fixture;

#[test]
fn counter_growth_uses_committed_plus_counters_and_replays_the_real_spell() {
    use crate::game::artifacts::CounterKind;
    let mut spell = v6_card(BOLT, "Counter growth", CardType::Sorcery, ManaColor::Green, Some(fixed_cost(0)));
    spell.abilities[0].targets = vec![TargetRequirement::Creature];
    spell.abilities[0].instructions = vec![Operation::AddDoublePlusCountersAndGainLife { target: 0 }];
    let mut invalid = spell.clone();
    invalid.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());
    let mut game = v6_game(
        vec![spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            card(ISAMARU, "Creature", CardType::Creature, ManaColor::Green)],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(FOREST, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield)],
    );
    let subject = stable_object(&game, ISAMARU);
    let land = stable_object(&game, FOREST);
    game.state.add_counters(subject, "+1/+1", 2).unwrap();
    game.state.add_counters(subject, "stun", 1).unwrap();
    let life = game.state.player(A).unwrap().life;
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let invalid = command(&game, A, cast, vec![target(Target::Object { object: land })]);
    assert!(game.submit(&invalid).is_err());
    let good = command(&game, A, cast, vec![target(Target::Object { object: subject })]);
    game.submit(&good).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        pass(&mut game, seat);
        pass(&mut restored, seat);
    }
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(game.state.counter_kind_count(subject, CounterKind::PlusOnePlusOne).unwrap(), 6);
    assert_eq!(game.state.counter_count(subject, "stun").unwrap(), 1);
    assert_eq!(game.state.player(A).unwrap().life, life + 6);
}

#[test]
fn creature_arrival_proliferate_consumes_each_reply_once_across_restore() {
    use crate::game::artifacts::{EntryRule, fixture_ability};
    use crate::game::artifacts::entry::ExternalEntryCounterAmount;
    let source = "40000000-0000-0000-0000-000000000195";
    let mut observer = card(source, "Arrival repeater", CardType::Creature, ManaColor::Green);
    observer.abilities.push(fixture_ability(format!("{source}:entry"), AbilityKind::Entry {
        rule: EntryRule::ExternalEntryCounters {
            amount_source: ExternalEntryCounterAmount::FixedOneCreature,
            required_subtype: None, excluded_subtype: None, add_mutant: false, nontoken_only: true,
        },
    }, vec![], vec![]));
    observer.abilities.push(activated(source, "repeat", ActivationCost {
        mana: fixed_cost(0), tap_source: true, untap_source: false, sacrifice_source: false,
        exile_source: false, discard_source: false, life_payment: 0, loyalty_delta: None,
        crew_power: None, energy_payment: 0, selected_cost: None, station: None,
    }, ActivationResult::Stack, vec![Operation::ProliferateForCreatureArrivals]));
    let mut elf = card(ELVES, "Arrival witness", CardType::Creature, ManaColor::Green);
    elf.mana_cost = Some(fixed_cost(0));
    let mut game = v6_game(vec![observer, elf],
        vec![fixture_card(source, A, Zone::Battlefield), fixture_card(ELVES, A, Zone::Hand),
             fixture_card(ELVES, A, Zone::Hand)]);
    let source = stable_object(&game, source);
    for _ in 0..2 {
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
    }
    let activate = command(&game, A, |action| matches!(action,
        Action::Activate { source: active, .. } if *active == source), vec![]);
    game.submit(&activate).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let choose = |game: &Game, values| command(game, A,
        |action| matches!(action, Action::Choose), vec![choice("proliferate_subjects", values)]);
    let decline = choose(&game, vec![]);
    game.submit(&decline).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let arrivals: Vec<_> = restored.state.objects_in(A, Zone::Battlefield).iter()
        .map(|id| restored.state.card(*id).unwrap().reference())
        .filter(|object| *object != source).collect();
    assert_eq!(arrivals.len(), 2);
    let reply = choose(&restored, arrivals.iter().map(|&object|
        ChoiceValue::Target { target: Target::Object { object } }).collect());
    assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
    assert!(crate::game::scheduler::stack(&restored.state).is_empty());
    for object in arrivals {
        assert_eq!(restored.state.object(object).unwrap().counters.get("+1/+1"), Some(&2));
    }
}

#[test]
fn opponent_counter_sweep_is_bound_to_its_chosen_mode_through_restore() {
    use crate::game::artifacts::cost::ModeId;
    use crate::game::artifacts::ModeDefinition;
    use crate::game::state::PlayerCounterName;
    let mut spell = card(BOLT, "Counter sweep fixture", CardType::Sorcery, ManaColor::Red);
    spell.abilities[0].mode_count = Some(1);
    spell.abilities[0].modes = vec![
        ModeDefinition { id: ModeId(0), targets: vec![], target_groups: vec![],
            distinct_this_turn: false, instructions: vec![Operation::GainLife { amount: 1 }] },
        ModeDefinition { id: ModeId(1), targets: vec![], target_groups: vec![],
            distinct_this_turn: false, instructions: vec![Operation::RemoveAllOpponentPlayerCounters] },
    ];
    let mut game = v6_game(vec![spell, card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)],
        vec![fixture_card(BOLT, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield)]);
    for seat in [A, B] {
        for counter in [PlayerCounterName::poison(), PlayerCounterName::energy(), PlayerCounterName::experience()] {
            game.state.set_player_counters(seat, &counter, 2).unwrap();
        }
    }
    let cast = |action: &Action| matches!(action, Action::Cast { .. });
    let sweep = || ChoiceValue::Option { id: "mode_1".into() };
    let bad = command(&game, A, cast, vec![choice("mode", vec![sweep(), sweep()])]);
    let before = game.snapshot();
    assert!(game.submit(&bad).is_err());
    assert_eq!(game.snapshot(), before);
    let own_counters = game.state.all_player_counters(A).unwrap();
    let good = command(&game, A, cast, vec![choice("mode", vec![sweep()])]);
    game.submit(&good).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for seat in [A, B] {
        assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
    }
    assert_eq!(game.state.all_player_counters(A).unwrap(), own_counters);
    assert!(game.state.all_player_counters(B).unwrap().is_empty());
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn sorcery_counter_kind_activation_increments_each_live_kind_on_either_target_domain() {
    use crate::game::artifacts::ActivationAccess;
    use crate::game::state::PlayerCounterName;
    for player_target in [false, true] {
        let mut source = activation_regression_fixture(ISAMARU, CardType::Creature,
            ActivationAccess::BattlefieldController, true, 0, vec![TargetRequirement::PermanentOrPlayer],
            Operation::IncrementTargetCounterKinds { target: 0 });
        let AbilityKind::Activated { activation } = &mut source.abilities[1].kind else { unreachable!() };
        activation.timing = ActivationTiming::Sorcery;
        let mut game = v6_game(vec![source, card(ELVES, "Creature fixture", CardType::Creature, ManaColor::Green),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)],
            vec![fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ELVES, B, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Graveyard)]);
        let source = stable_object(&game, ISAMARU);
        let creature = stable_object(&game, ELVES);
        game.state.add_counters(creature, "+1/+1", 2).unwrap();
        game.state.add_counters(creature, "charge", 1).unwrap();
        game.state.add_player_counters(B, &PlayerCounterName::poison(), 1).unwrap();
        game.state.add_player_counters(B, &PlayerCounterName::energy(), 2).unwrap();
        let casts = |action: &Action| matches!(action, Action::Activate { source: actual, .. } if *actual == source);
        let wrong = command(&game, A, casts,
            vec![target(Target::Object { object: stable_object(&game, FOREST) })]);
        let before = game.snapshot();
        assert!(game.submit(&wrong).is_err());
        assert_eq!(game.snapshot(), before);
        let role = if player_target {Target::Player { seat: B }} else {Target::Object { object: creature }};
        let legal = command(&game, A, casts, vec![target(role)]);
        game.submit(&legal).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for seat in [A, B] {
            assert_eq!(pass(&mut game, seat).events, pass(&mut restored, seat).events);
        }
        assert_eq!(game.state.counter_count(creature, "+1/+1").unwrap(), 2 + u32::from(!player_target));
        assert_eq!(game.state.counter_count(creature, "charge").unwrap(), 1 + u32::from(!player_target));
        assert_eq!(game.state.player_counter(B, &PlayerCounterName::poison()).unwrap(), 1 + u32::from(player_target));
        assert_eq!(game.state.player_counter(B, &PlayerCounterName::energy()).unwrap(), 2 + u32::from(player_target));
        assert_eq!(game.snapshot(), restored.snapshot());
    }
}
