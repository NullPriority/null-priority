#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::TriggerEvent;
use super::*;
use crate::game::combat::declaration_slot_id;
use crate::game::artifacts::action_targets::StackAbilityKind;
use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
use crate::game::artifacts::token_die::D20TokenResult;
use crate::game::artifacts::{Keyword, TokenDefinition, fixture_ability, fixture_catalog_v6_with_tokens};
use crate::game::events::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};

#[test]
fn each_committed_combat_trigger_rolls_once_and_replays_its_token_count() {
    let mut creature = card(ELVES, "Combat roller", CardType::Creature, ManaColor::Green);
    creature.keywords.push(Keyword::Haste);
    let mut derivatives = Vec::new();
    for (ordinal, result, event) in [
        (0, D20TokenResult::ThreeBands, TriggerEvent::SelfAttacked),
        (1, D20TokenResult::FaceValue, TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })),
    ] {
        let id = format!("{ELVES}:trigger:{ordinal}");
        let token = format!("token:{id}:0");
        let abilities = if result == D20TokenResult::ThreeBands {
            let mut activation = ActivationSpec::from_v1(ManaColor::Red);
            activation.cost.sacrifice_source = true;
            activation.result = ActivationResult::Mana(ManaOutput::OneFrom(
                ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
            ));
            vec![fixture_ability(format!("{token}:mana:0"), AbilityKind::Activated { activation },
                vec![], vec![])]
        } else {
            vec![]
        };
        derivatives.push(TokenDefinition {
            id: token.clone(), parent_card: ELVES.into(), parent_ability: id.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: if ordinal == 0 { "Treasure Token" } else { "Bird Token" }.into(),
            card_types: vec![if ordinal == 0 { CardType::Artifact } else { CardType::Creature }],
            legendary: false, subtypes: vec![if ordinal == 0 { "treasure" } else { "bird" }.into()],
            colors: vec![], power: (ordinal == 1).then_some(1), toughness: (ordinal == 1).then_some(1),
            keywords: vec![], abilities,
        });
        creature.abilities.push(fixture_ability(
            &id, AbilityKind::Triggered { event }, vec![],
            vec![Operation::CreateTokensFromD20 { token, result }],
        ));
    }
    let mut wrong = creature.clone();
    wrong.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(fixture_catalog_v6_with_tokens(vec![wrong], derivatives.clone()).is_err());
    let mut copier = card(BOLT, "Copy trigger", CardType::Instant, ManaColor::Red);
    copier.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    copier.abilities[0].targets = vec![TargetRequirement::StackAbility {
        kind: StackAbilityKind::Triggered, source_predicate: None,
    }];
    copier.abilities[0].instructions = vec![Operation::CopyStackItem {
        source: StackCopySource::Target { slot: 0 }, target_mode: StackCopyTargetMode::RetainTargetsOnly,
    }];
    let mut watcher = card(ISAMARU, "Dice observer", CardType::Creature, ManaColor::White);
    let observer = format!("{ISAMARU}:observe");
    let response_token = format!("token:{observer}:0");
    watcher.abilities.push(fixture_ability(&observer,
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::ControllerRolledDice,
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }, vec![], vec![Operation::CreateToken { token: response_token.clone(), count: 1,
            recipient: None, tapped: false, attacking: false, cleanup: None }]));
    let mut definitions = derivatives.clone();
    definitions.push(TokenDefinition {
        id: response_token.clone(), parent_card: ISAMARU.into(), parent_ability: observer,
        instruction_path: None, definition_sha256: String::new(),
        name: "Observer Token".into(), card_types: vec![CardType::Creature], legendary: false,
        subtypes: vec!["faerie".into(), "dragon".into()], colors: vec![], power: Some(1),
        toughness: Some(1), keywords: vec![], abilities: vec![],
    });
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![creature, copier, watcher], definitions).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "combat-d20-token-count".into(), seed: 37, first_player: A, config: GameConfig::default(),
        players: [A, B].into_iter().map(|seat| FixturePlayer { label: format!("Player {}", seat.0), life: 40 }).collect(),
        cards: vec![fixture_card(ELVES, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(ISAMARU, B, Zone::Battlefield)],
    }).unwrap();
    for _ in 0..20 {
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, actor);
    }
    let attacker = stable_object(&game, ELVES);
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers, vec![
        choice(&declaration_slot_id(attacker), vec![ChoiceValue::Target { target: Target::Player { seat: B } }]),
    ]);
    let announced = game.submit(&attack).unwrap();
    assert!(!announced.events.iter().any(|row| matches!(row.kind, EventKind::DieRolled { .. })));
    assert_eq!(game.state.rng_position(Some("combat-token-d20")), 0);
    let original = crate::game::scheduler::stack(&game.state).last().unwrap().id;
    let copy = command(&game, A, |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Stack { stack: original })]);
    game.submit(&copy).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert!(crate::game::scheduler::stack(&game.state).last().unwrap().is_copy);
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    let mut rolls = Vec::new();
    for _ in 0..20 {
        let actor = game.decision_owner().unwrap();
        let action = command(&game, actor, |action|
            matches!(action, Action::Pass | Action::DeclareBlockers), vec![]);
        let transition = game.submit(&action).unwrap();
        assert_eq!(transition.events, replay.submit(&action).unwrap().events);
        for event in transition.events {
            if let EventKind::DieRolled { source, roller, sides, result, .. } = event.kind {
                assert_eq!((source, roller, sides), (attacker, A, 20));
                assert!(event.cause.is_some());
                assert!((1..=20).contains(&result));
                rolls.push(u32::from(result));
            }
        }
        if rolls.len() == 3 && game.state.battlefield().filter(|object| object.definition == response_token).count() >= 3 {
            break;
        }
    }
    let observed: Vec<_> = game.state.battlefield().filter(|object| object.definition == response_token).collect();
    assert_eq!(observed.len(), 3);
    assert!(observed.iter().all(|object| object.controller == A));
    assert_eq!(rolls.len(), 3);
    assert_eq!(snapshot(&game), snapshot(&replay));
    let first_two = D20TokenResult::ThreeBands.quantity(rolls[0])
        + D20TokenResult::ThreeBands.quantity(rolls[1]);
    for (definition, count) in derivatives.iter().zip([first_two, rolls[2]]) {
        assert_eq!(game.state.battlefield().filter(|object|
            object.definition == definition.id && object.controller == A).count(), count as usize);
    }
    assert_eq!([1, 9, 10, 19, 20].map(|face| D20TokenResult::ThreeBands.quantity(face)), [1, 1, 2, 2, 3]);
}
