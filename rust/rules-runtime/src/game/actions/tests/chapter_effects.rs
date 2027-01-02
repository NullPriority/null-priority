#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;

#[test]
fn granted_read_ahead_offers_only_to_the_saga_controller_and_replays_the_selected_chapter() {
    use crate::game::artifacts::{CounterKind, QualifiedContinuousModifier, TriggerEvent, fixture_ability};
    use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
    use serde_json::json;

    const PROVIDER: &str = "a725db14-23f3-4c51-af79-3d21fdee5306";
    const SAGA: &str = "a725db14-23f3-4c51-af79-3d21fdee5307";
    for provider in [A,B] {
        let mut teacher = card(PROVIDER,"Read ahead grant fixture",CardType::Creature,ManaColor::White);
        let kind = serde_json::from_value(json!({"kind":"qualified_continuous","modifier":{
            "base":{"recipients":{"kind":"battlefield","predicate":QualifiedContinuousModifier::read_ahead_saga_predicate()},
                "modifier":{"power":0,"toughness":0}},
            "granted_abilities":[{"kind":"saga_read_ahead"}]
        }})).unwrap();
        teacher.abilities.push(fixture_ability(format!("{PROVIDER}:static:front:n1"),kind,vec![],vec![]));
        let mut saga = v6_card(SAGA,"Saga fixture",CardType::Enchantment,ManaColor::White,Some(fixed_cost(0)));
        saga.subtypes = vec!["saga".into()];
        saga.saga_final_chapter = Some(3);
        saga.abilities.push(fixture_ability(format!("{SAGA}:entry:lore"),AbilityKind::Entry {
            rule:EntryRule::IntrinsicCounter {counter:CounterKind::Lore,amount:1,required_type:Some(IntrinsicCounterType::Saga)},
        },vec![],vec![]));
        for chapter in 1..=3 {
            saga.abilities.push(fixture_ability(format!("{SAGA}:trigger:front:n{chapter}"),AbilityKind::Triggered {
                event:TriggerEvent::SagaChapter {chapter},
            },vec![],vec![Operation::GainLife {amount:u32::from(chapter)}]));
        }
        let mut game=v6_game(vec![teacher,saga],vec![
            fixture_card(PROVIDER,provider,Zone::Battlefield),fixture_card(SAGA,A,Zone::Hand),
        ]);
        let cast=command(&game,A,|action|matches!(action,Action::Cast {..}),vec![]);
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        if provider == B {
            let saga=stable_object(&game,SAGA);
            assert_eq!(game.state.counter_count(saga,"lore").unwrap(),1);
            assert!(!decision(&game,A).offers.iter().any(|offer|offer.action==Action::Choose));
            continue;
        }
        let choose=|id:&str|command(&game,A,|action|*action==Action::Choose,
            vec![choice("entry_read_ahead",vec![ChoiceValue::Option {id:id.into()}])]);
        let wrong=choose("4");
        let right=choose("2");
        let before=snapshot(&game);
        assert!(game.submit(&wrong).is_err());
        assert_eq!(snapshot(&game),before);
        let mut restored=Game::restore(Arc::clone(&game.catalog),game.snapshot()).unwrap();
        assert_eq!(game.submit(&right).unwrap().events,restored.submit(&right).unwrap().events);
        assert_eq!(snapshot(&game),snapshot(&restored));
        let object=stable_object(&restored,SAGA);
        assert_eq!(restored.state.counter_count(object,"lore").unwrap(),2);
        let stack=crate::game::scheduler::stack(&restored.state);
        assert_eq!(stack.len(),1);
        assert!(stack[0].object.program.ability.as_ref().unwrap().ends_with(":n2"));
    }
}

#[test]
fn saga_damage_uses_only_other_controlled_permanents_mana_values() {
    use crate::game::artifacts::quantity::{
        AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::recipient::DamageBatch;
    use crate::game::artifacts::{
        ControllerRelation, CounterKind, RecipientRef, TriggerEvent, fixture_ability,
    };
    const SAGA: &str = "a725db14-23f3-4c51-af79-3d21fdee5302";
    const LORE: &str = "a725db14-23f3-4c51-af79-3d21fdee5303";
    for with_other in [true, false] {
        let mut saga = card(SAGA, "Damage Saga", CardType::Enchantment, ManaColor::Red);
        saga.subtypes = vec!["saga".into()];
        saga.mana_cost = Some(ManaCost {
            generic: 5,
            colored: [0; 6],
        });
        saga.abilities.push(fixture_ability(
            format!("{SAGA}:trigger:front:n4"),
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 4 },
            },
            vec![],
            vec![Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::PublicQuery {
                        read: ObjectRead::Current,
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                exclude_source: true,
                                ..Default::default()
                            },
                            reduction: QueryReduction::SumManaValue,
                        },
                    },
                    recipients: vec![RecipientRef::Opponents],
                },
            }],
        ));
        let mut lore = card(LORE, "Add lore", CardType::Sorcery, ManaColor::Red);
        lore.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        lore.abilities[0].targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        }];
        lore.abilities[0].instructions = vec![Operation::AddCounters {
            target: 0,
            kind: CounterKind::Lore,
            count: 4,
        }];
        let mut other = card(
            ISAMARU,
            "Other creature",
            CardType::Creature,
            ManaColor::White,
        );
        other.mana_cost = Some(ManaCost {
            generic: 3,
            colored: [0; 6],
        });
        let mut cards = vec![
            fixture_card(SAGA, A, Zone::Battlefield),
            fixture_card(LORE, A, Zone::Hand),
            fixture_card(ISAMARU, B, Zone::Battlefield),
        ];
        if with_other {
            cards.push(fixture_card(ISAMARU, A, Zone::Battlefield));
        }
        let mut game = v6_game(vec![saga, lore, other], cards);
        let source = stable_object(&game, SAGA);
        game.state
            .set_saga_final_chapter(&game.catalog, source, 4)
            .unwrap();
        let lore = stable_object(&game, LORE);
        let action = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == lore),
            vec![choice(
                "target_0",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: source },
                }],
            )],
        );
        game.submit(&action).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut game, A);
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let result = pass(&mut game, B);
        assert_eq!(result.events, pass(&mut replay, B).events);
        let damage: Vec<_> = result
            .events
            .iter()
            .filter_map(|row| match &row.kind {
                events::EventKind::Damage {
                    source,
                    target,
                    dealt,
                    ..
                } => Some((source.object, *target, *dealt)),
                _ => None,
            })
            .collect();
        assert_eq!(
            damage,
            if with_other {
                vec![(Some(source), events::DamageTarget::Player(B), 3)]
            } else {
                Vec::new()
            }
        );
    }
}

#[test]
fn saga_cast_rider_uses_its_committed_chapter_and_the_correct_spell_scope() {
    use crate::game::artifacts::cast_watch::SagaCastRider;
    use crate::game::artifacts::instruction::DelayedScheduleTiming;
    use crate::game::artifacts::{CounterKind, TriggerEvent, fixture_ability};
    const SAGA_ID: &str = "a725db14-23f3-4c51-af79-2d21fdee5302";
    const LORE_ID: &str = "a725db14-23f3-4c51-af79-2d21fdee5303";
    const PROBE: &str = "a725db14-23f3-4c51-af79-2d21fdee5304";
    for (rider, cast_type, should_fire) in [
        (SagaCastRider::Counter, CardType::Creature, true),
        (SagaCastRider::DoubleStrike, CardType::Creature, false),
        (SagaCastRider::DoubleStrike, CardType::Sorcery, true),
    ] {
        let mut saga = card(
            SAGA_ID,
            "Recurring Saga",
            CardType::Enchantment,
            ManaColor::Red,
        );
        saga.subtypes = vec!["saga".into()];
        let chapter = format!("{SAGA_ID}:trigger:front:n3");
        let companion = format!("{chapter}:delayed:0");
        saga.abilities.push(fixture_ability(
            chapter,
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 3 },
            },
            vec![],
            vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SagaCastRider { rider },
                ability_id: companion.clone(),
                bind_source: false,
                object_binding: None,
            }],
        ));
        saga.abilities.push(fixture_ability(
            companion.clone(),
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            },
            vec![rider.target()],
            vec![rider.effect()],
        ));

        let mut lore = card(
            LORE_ID,
            "Add lore to a permanent",
            CardType::Sorcery,
            ManaColor::Red,
        );
        lore.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        lore.abilities[0].targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        }];
        lore.abilities[0].instructions = vec![Operation::AddCounters {
            target: 0,
            kind: CounterKind::Lore,
            count: 3,
        }];
        let mut probe = card(PROBE, "The monitored spell", cast_type, ManaColor::Red);
        probe.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0; 6],
        });
        probe.abilities[0].targets.clear();
        if cast_type == CardType::Sorcery {
            probe.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        }
        let mut game = v6_game(
            vec![
                saga,
                lore,
                probe,
                card(
                    ISAMARU,
                    "Controlled creature",
                    CardType::Creature,
                    ManaColor::White,
                ),
            ],
            vec![
                fixture_card(SAGA_ID, A, Zone::Battlefield),
                fixture_card(LORE_ID, A, Zone::Hand),
                fixture_card(PROBE, A, Zone::Hand),
                fixture_card(ISAMARU, A, Zone::Battlefield),
            ],
        );
        let source = stable_object(&game, SAGA_ID);
        game.state
            .set_saga_final_chapter(&game.catalog, source, 3)
            .unwrap();
        let lore = stable_object(&game, LORE_ID);
        let add_lore = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == lore),
            vec![choice(
                "target_0",
                vec![ChoiceValue::Target {
                    target: Target::Object { object: source },
                }],
            )],
        );
        game.submit(&add_lore).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut game, A);
        pass(&mut game, B);
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let probe = stable_object(&game, PROBE);
        let action = command(
            &game,
            A,
            |action| matches!(action, Action::Cast { source, .. } if *source == probe),
            vec![],
        );
        let result = game.submit(&action).unwrap();
        assert_eq!(result.events, replay.submit(&action).unwrap().events);
        assert_eq!(
            result.events.iter().any(
                |event| matches!(&event.kind, EventKind::TriggerDiscovered { occurrence }
            if occurrence.ability == companion)
            ),
            should_fire
        );
    }
}
