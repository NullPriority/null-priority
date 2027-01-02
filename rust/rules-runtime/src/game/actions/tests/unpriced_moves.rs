#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
use crate::game::artifacts::instruction::AnnouncedTargetMove;
use crate::game::artifacts::object_predicate::{
    CounterMinimumFilter, ObjectStatePredicate, SeatRelation,
};

#[test]
fn zero_or_more_moves_check_owner_and_counter_at_offer_and_after_restore() {
    for marked in [false, true] {
        let mut spell = card(BOLT, "Group move", CardType::Sorcery, ManaColor::Red);
        spell.mana_cost = Some(fixed_cost(0));
        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        let movement = if marked {
            predicate.types_any = vec![CardType::Creature];
            predicate.state_predicate = Some(ObjectStatePredicate {
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "-1/-1".into(),
                    minimum: 1,
                }),
                ..Default::default()
            });
            AnnouncedTargetMove::BattlefieldToExile
        } else {
            predicate.owner = Some(SeatRelation::ContextController);
            AnnouncedTargetMove::BattlefieldToOwnerHand
        };
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate },
            TargetCount::AnyNumber { minimum: 0 },
        )];
        spell.abilities[0].instructions = vec![Operation::MoveAnnouncedTargets { movement }];
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[0].requirement = TargetRequirement::Creature;
        assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());
        let catalog = Arc::new(
            crate::game::artifacts::fixture_catalog_v6(vec![
                spell,
                card(ISAMARU, "First", CardType::Creature, ManaColor::White),
                card(ELVES, "Second", CardType::Creature, ManaColor::Green),
            ])
            .unwrap(),
        );
        let mut own = fixture_card(ISAMARU, A, Zone::Battlefield);
        own.controller = B;
        let mut foreign = fixture_card(ELVES, B, Zone::Battlefield);
        foreign.controller = A;
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "unpriced-group".into(),
                seed: 603,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B]
                    .map(|seat| FixturePlayer {
                        label: format!("Player {}", seat.0),
                        life: 40,
                    })
                    .to_vec(),
                cards: vec![fixture_card(BOLT, A, Zone::Hand), own, foreign],
            },
        )
        .unwrap();
        let object = |definition: &str| {
            state
                .cards()
                .find(|c| c.definition == definition)
                .unwrap()
                .reference()
        };
        let (owned, controlled) = (object(ISAMARU), object(ELVES));
        if marked {
            state.add_counters(controlled, "-1/-1", 1).unwrap();
        }
        let mut game = Game::initialize(
            catalog.clone(),
            state,
            crate::game::scheduler::initialize_fixture,
        )
        .unwrap();
        let (legal, illegal) = if marked {
            (controlled, owned)
        } else {
            (owned, controlled)
        };
        let cast = |game: &Game, targets: Vec<ObjectRef>| {
            command(
                game,
                A,
                |action| matches!(action, Action::Cast { .. }),
                vec![choice(
                    &super::super::grouped_targets::target_slot(TargetGroupId(0)),
                    targets
                        .into_iter()
                        .map(|object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                )],
            )
        };
        let before = snapshot(&game);
        for targets in [vec![illegal], vec![legal, legal]] {
            assert!(game.submit(&cast(&game, targets)).is_err());
            assert_eq!(snapshot(&game), before);
        }
        let mut zero = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        zero.submit(&cast(&zero, vec![])).unwrap();
        pass(&mut zero, A);
        pass(&mut zero, B);
        assert_eq!(zero.state.object(legal).unwrap().zone, Zone::Battlefield);
        game.submit(&cast(&game, vec![legal])).unwrap();
        let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
        for actor in [A, B] {
            assert_eq!(
                pass(&mut game, actor).events,
                pass(&mut replay, actor).events
            );
        }
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert_eq!(
            game.state.card(legal.id).unwrap().zone,
            if marked { Zone::Exile } else { Zone::Hand }
        );
        assert_eq!(game.state.object(illegal).unwrap().zone, Zone::Battlefield);
    }
}
