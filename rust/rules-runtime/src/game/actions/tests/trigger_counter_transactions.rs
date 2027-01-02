#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::{
    ControllerRelation, CounterKind, TriggerEvent,
    action_targets::{TargetCount, TargetGroup, TargetGroupId},
    fixture_ability,
    quantity::{AmountExpr, BoundAmountRef},
    trigger::PlayerRelation,
};
use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

const SOURCE: &str = "51ba9e83-a493-4ddd-bf45-000000000001";
const CRAFT: &str = "51ba9e83-a493-4ddd-bf45-000000000002";

fn triggered(timing: Timing, operations: Vec<Operation>) -> AbilityDefinition {
    fixture_ability(
        format!("{SOURCE}:trigger"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        Vec::new(),
        operations,
    )
}

#[test]
fn committed_creature_counter_batch_grows_source_by_its_actual_amount() {
    let mut ascent = card(
        SOURCE,
        "Growth observer",
        CardType::Enchantment,
        ManaColor::Red,
    );
    ascent.abilities.push(triggered(
        Timing::CounterPlaced {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            },
            counter: Some("+1/+1".into()),
            per_counter: false,
            threshold: None,
            actor_controller: false,
        },
        vec![Operation::AddSourceCountersAmount {
            kind: CounterKind::Growth,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        }],
    ));
    for (owner, expected_growth) in [(A, 3), (B, 0)] {
        let mut spell = card(BOLT, "Counter producer", CardType::Instant, ManaColor::Red);
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 3,
        }];
        let mut game = v6_game(
            vec![
                ascent.clone(),
                spell,
                card(ELVES, "Creature", CardType::Creature, ManaColor::Green),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(SOURCE, A, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(ELVES, owner, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let subject = stable_object(&game, ELVES);
        let source = stable_object(&game, SOURCE);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: subject })],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(game.state.counter_count(subject, "+1/+1").unwrap(), 3);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        if owner == A {
            pass(&mut restored, A);
            pass(&mut restored, B);
        }
        assert_eq!(
            restored.state.counter_count(source, "growth").unwrap(),
            expected_growth
        );
    }
}

#[test]
fn opponent_draw_outside_draw_step_puts_counter_but_own_draw_does_not() {
    let mut observer = card(
        SOURCE,
        "Opponent draw observer",
        CardType::Creature,
        ManaColor::Green,
    );
    observer.abilities.push(triggered(
        Timing::OpponentDrawExceptFirstDrawStep,
        vec![Operation::AddSourceCounters {
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    ));
    for (drawer, count) in [(A, 0), (B, 1)] {
        let mut draw = card(BOLT, "Draw spell", CardType::Instant, ManaColor::Red);
        draw.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        let mut game = v6_game(
            vec![
                observer.clone(),
                draw,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(SOURCE, A, Zone::Battlefield),
                fixture_card(BOLT, drawer, Zone::Hand),
                fixture_card(MOUNTAIN, drawer, Zone::Battlefield),
                fixture_card(MOUNTAIN, drawer, Zone::Library),
            ],
        );
        if drawer == B {
            pass(&mut game, A);
        }
        let cast = command(
            &game,
            drawer,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, drawer);
        pass(&mut game, if drawer == A { B } else { A });
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        if drawer == B {
            pass(&mut restored, A);
            pass(&mut restored, B);
        }
        assert_eq!(
            restored
                .state
                .counter_count(stable_object(&restored, SOURCE), "+1/+1")
                .unwrap(),
            count
        );
    }
}

#[test]
fn second_draw_preserves_independent_optional_creature_and_spacecraft_groups() {
    let mut observer = card(
        SOURCE,
        "Second draw watcher",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut clause = triggered(
        Timing::Draw {
            player: PlayerRelation::Controller,
            ordinal: Some(2),
        },
        vec![Operation::PlaceCounterGroups {
            placements: [(CounterKind::PlusOnePlusOne, 1), (CounterKind::Charge, 2)],
        }],
    );
    clause.target_groups = vec![
        TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    exclude_source: true,
                    ..Default::default()
                },
            },
            TargetCount::up_to(1),
        ),
        TargetGroup::new(
            TargetGroupId(1),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["spacecraft".into()],
                    ..Default::default()
                },
            },
            TargetCount::up_to(1),
        ),
    ];
    observer.abilities.push(clause);
    let mut spacecraft = card(
        CRAFT,
        "Spacecraft target",
        CardType::Artifact,
        ManaColor::Colorless,
    );
    spacecraft.subtypes = vec!["spacecraft".into()];
    let mut draw = card(BOLT, "Draw two", CardType::Instant, ManaColor::Red);
    draw.abilities[0].instructions = vec![Operation::Draw { amount: 2 }];
    for creature_selected in [false, true] {
        let mut game = v6_game(
            vec![
                observer.clone(),
                spacecraft.clone(),
                draw.clone(),
                card(
                    ELVES,
                    "Other creature",
                    CardType::Creature,
                    ManaColor::Green,
                ),
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(SOURCE, A, Zone::Battlefield),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(CRAFT, A, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        let source = stable_object(&game, SOURCE);
        let other = stable_object(&game, ELVES);
        let craft = stable_object(&game, CRAFT);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let select = |creature| {
            let mut values = vec![choice(
                "target_group_1",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: craft },
                }],
            )];
            if let Some(object) = creature {
                values.insert(
                    0,
                    choice(
                        "target_group_0",
                        vec![ChoiceValue::Target {
                            target: Target::Object { object },
                        }],
                    ),
                );
            }
            command(
                &game,
                A,
                |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                values,
            )
        };
        let wrong = select(Some(source));
        let legal = select(creature_selected.then_some(other));
        reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
        game.submit(&legal).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(restored.state.counter_count(craft, "charge").unwrap(), 2);
        assert_eq!(
            restored.state.counter_count(other, "+1/+1").unwrap(),
            u32::from(creature_selected)
        );
    }
}

#[test]
fn noncreature_cast_amass_reads_printed_value_and_rejects_creature_cast() {
    let mut observer = card(
        SOURCE,
        "Cast observer",
        CardType::Creature,
        ManaColor::Green,
    );
    let mut timing = Timing::colored_cast_by_controller(ManaColor::Red);
    let Timing::SpellCast { predicate, .. } = &mut timing else {
        unreachable!()
    };
    predicate.colors_any.clear();
    predicate.types_none.push(CardType::Creature);
    observer.abilities.push(triggered(
        timing,
        vec![Operation::Amass {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
            subtype: "Orc".into(),
        }],
    ));
    for (kind, expected) in [(CardType::Instant, 3), (CardType::Creature, 0)] {
        let mut offered = card(BOLT, "Three mana spell", kind, ManaColor::Red);
        offered.mana_cost.as_mut().unwrap().generic = 2;
        if kind == CardType::Instant {
            offered.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut army = card(ELVES, "Army creature", CardType::Creature, ManaColor::Green);
        army.subtypes = vec!["army".into()];
        let mut game = v6_game(
            vec![
                observer.clone(),
                offered,
                army,
                card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
            ],
            vec![
                fixture_card(SOURCE, A, Zone::Battlefield),
                fixture_card(ELVES, A, Zone::Battlefield),
                fixture_card(BOLT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let army = stable_object(&game, ELVES);
        let cast = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        let paid = game.state.scheduler.stack.iter().find(|entry| entry.object.program.card == BOLT)
            .and_then(|entry| entry.paid_cost.as_ref()).unwrap();
        assert_eq!(paid.mana_spent[ManaColor::Red.index()], 3);
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(
            restored.state.counter_count(army, "+1/+1").unwrap(),
            expected
        );
    }
}
