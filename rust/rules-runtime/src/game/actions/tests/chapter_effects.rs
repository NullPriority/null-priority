use super::*;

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
