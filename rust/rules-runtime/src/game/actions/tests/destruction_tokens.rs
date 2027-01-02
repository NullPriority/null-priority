#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::TriggerEvent;
use super::*;
use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::recipient::OptionalControlled;
use crate::game::artifacts::{CounterKind, RecipientRef, TokenDefinition, fixture_ability, fixture_catalog_v6_with_tokens};

#[test]
fn optional_destruction_creates_tokens_only_for_targets_actually_moved_to_graveyard() {
    const PLAIN: &str = "46000000-0000-4000-8000-000000000301";
    const EXILING: &str = "46000000-0000-4000-8000-000000000302";
    let mut source = card(ELVES, "Destruction source", CardType::Creature, ManaColor::Green);
    source.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let parent = format!("{ELVES}:trigger:front:n1");
    let path = InstructionPath::flat(0).unwrap().child(InstructionBranch::Optional, 0).unwrap();
    let token = crate::game::artifacts::derivative_id(&parent, &path).unwrap();
    let mut trigger = fixture_ability(
        &parent, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }, vec![],
        vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::DestroyForControllerTokens { token: token.clone(),
                destroyed_only: true, graveyard_only: true }],
        }}],
    );
    trigger.target_groups = vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_none: vec![CardType::Creature],
            ..Default::default() },
    }, TargetCount::up_to(3))];
    source.abilities.push(trigger);
    let definition = TokenDefinition {
        id: token.clone(), parent_card: ELVES.into(), parent_ability: parent,
        instruction_path: Some(path), definition_sha256: String::new(),
        name: "Elephant Token".into(), card_types: vec![CardType::Creature], legendary: false,
        colors: vec![ManaColor::Green], subtypes: vec!["elephant".into()], power: Some(3), toughness: Some(3),
        keywords: vec![], abilities: vec![],
    };
    let mut mark = card(BOLT, "Place finality", CardType::Sorcery, ManaColor::Black);
    mark.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    mark.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() } }];
    mark.abilities[0].instructions = vec![Operation::AddCounters { target: 0, kind: CounterKind::Finality, count: 1 }];
    let mut wrong_group = source.clone();
    wrong_group.abilities[1].target_groups[0].count = TargetCount::up_to(2);
    assert!(fixture_catalog_v6_with_tokens(vec![wrong_group], vec![definition.clone()]).is_err());
    let mut wrong_occurrence = source.clone();
    wrong_occurrence.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    assert!(fixture_catalog_v6_with_tokens(vec![wrong_occurrence], vec![definition.clone()]).is_err());
    let catalog = Arc::new(fixture_catalog_v6_with_tokens(vec![source, mark,
        card(PLAIN, "Artifact", CardType::Artifact, ManaColor::Green),
        card(EXILING, "Enchantment", CardType::Enchantment, ManaColor::Green),
    ], vec![definition]).unwrap());
    let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
        game_id: "graveyard-only-destruction-tokens".into(), seed: 17, first_player: A, config: GameConfig::default(),
        players: [A, B].into_iter().map(|seat| FixturePlayer { label: format!("Player {}", seat.0), life: 40 }).collect(),
        cards: vec![fixture_card(ELVES,A,Zone::Hand), fixture_card(BOLT,A,Zone::Hand),
            fixture_card(PLAIN,B,Zone::Battlefield), fixture_card(EXILING,A,Zone::Battlefield)],
    }).unwrap();
    let would_exile = stable_object(&game, EXILING);
    let other = stable_object(&game, PLAIN);
    let entering = stable_object(&game, ELVES);
    let mark = stable_object(&game, BOLT);
    let cast_mark = command(&game,A,|action| matches!(action, Action::Cast { source, .. } if *source == mark),
        vec![choice("target_0",vec![ChoiceValue::Target { target: Target::Object { object: would_exile } }])]);
    game.submit(&cast_mark).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let cast_source = command(&game,A,|action| matches!(action, Action::Cast { source, .. } if *source == entering), vec![]);
    game.submit(&cast_source).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let view = decision(&game, A);
    let target = |object| ChoiceValue::Target { target: Target::Object { object } };
    let offer = view.offers.iter().find(|offer| offer.choices.iter().any(|slot| slot.options.contains(&target(other)))).unwrap();
    let slot = offer.choices.iter().find(|slot| slot.options.contains(&target(other))).unwrap();
    let select = |game: &Game, values| command(game, A, |action| *action == offer.action, vec![choice(&slot.id, values)]);
    let before = snapshot(&game);
    assert!(game.submit(&select(&game, vec![target(other), target(other)])).is_err());
    assert_eq!(snapshot(&game), before);
    game.submit(&select(&game, vec![target(other), target(would_exile)])).unwrap();
    pass(&mut game,A);
    pass(&mut game,B);
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    let choice_for = |game: &Game, id: &str| command(game,A,|action| *action == Action::Choose,
        vec![choice("optional_effect",vec![ChoiceValue::Option { id:id.into() }])]);
    let mut declined = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    declined.submit(&choice_for(&declined, "decline")).unwrap();
    assert!(declined.state.object(other).is_ok() && declined.state.object(would_exile).is_ok());
    let applied = game.submit(&choice_for(&game, "apply")).unwrap();
    assert_eq!(applied.events,replay.submit(&choice_for(&replay,"apply")).unwrap().events);
    assert_eq!(snapshot(&game),snapshot(&replay));
    assert_eq!(game.state.objects_in(B, Zone::Graveyard).len(),1);
    assert_eq!(game.state.objects_in(A, Zone::Exile).len(),1);
    let tokens: Vec<_> = game.state.battlefield().filter(|object| object.definition == token).collect();
    assert_eq!(tokens.len(),1);
    assert_eq!(tokens[0].controller,B);
}
