use super::*;
use crate::game::artifacts::{CounterKind, fixture_ability};
use crate::game::scheduler::{StackKind, Step};
use crate::game::wire::ExileForLaterKind;

const SPELL: &str = "46000000-0000-0000-0000-000000000092";
const TAX: &str = "46000000-0000-0000-0000-000000000093";

fn fixture(targeted: bool, tax_amount: u16) -> Game {
    fixture_with_extra(targeted, tax_amount, None)
}

fn fixture_with_extra(targeted: bool, tax_amount: u16, extra: Option<CardDefinition>) -> Game {
    let mut spell = card(
        SPELL,
        "Time test sorcery",
        CardType::Sorcery,
        ManaColor::Red,
    );
    spell.mana_cost = None;
    if targeted {
        spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        spell.abilities[0].instructions = vec![Operation::Damage {
            target: 0,
            amount: 2,
        }];
    } else {
        spell.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
    }
    spell.abilities.push(fixture_ability(
        format!("{SPELL}:suspend"),
        AbilityKind::CastPermission {
            permission: CastPermission::Suspend {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                time_counters: 1,
            },
        },
        vec![],
        vec![],
    ));
    let mut tax = card(
        TAX,
        "Universal test tax",
        CardType::Creature,
        ManaColor::White,
    );
    tax.abilities.push(fixture_ability(
        format!("{TAX}:tax"),
        AbilityKind::CastCost {
            modifier: CastCostModifier {
                rule: None,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..ObjectPredicate::default()
                },
                generic_reduction: 0,
                generic_increase: tax_amount,
                affected_controller: AffectedSpellController::Opponents,
                quantity: None,
                applies_to_self: false,
                condition: None,
                target_condition: None,
            },
        },
        vec![],
        vec![],
    ));
    let mut cards = vec![
        fixture_card(SPELL, A, Zone::Hand),
        fixture_card(MOUNTAIN, A, Zone::Battlefield),
        fixture_card(TAX, B, Zone::Battlefield),
        fixture_card(SPELL, A, Zone::Exile),
    ];
    for seat in [A, B] {
        cards.extend((0..5).map(|_| fixture_card(MOUNTAIN, seat, Zone::Library)));
    }
    let mut definitions = vec![
        spell,
        tax,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ];
    if let Some(extra) = extra {
        cards.push(fixture_card(&extra.id, A, Zone::Hand));
        cards.push(fixture_card(MOUNTAIN, A, Zone::Battlefield));
        definitions.push(extra);
    }
    v6_game(definitions, cards)
}

fn advance_until(game: &mut Game, ready: impl Fn(&Game) -> bool) {
    for _ in 0..128 {
        if ready(game) {
            return;
        }
        let actor = game.decision_owner().unwrap();
        let advance = command(
            game,
            actor,
            |action| {
                matches!(
                    action,
                    Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                )
            },
            vec![],
        );
        game.submit(&advance).unwrap();
    }
    panic!("Suspend state not reached");
}

fn exile_from_hand(game: &mut Game) -> (ObjectRef, ObjectRef) {
    let hand = game
        .state
        .card(game.state.objects_in(A, Zone::Hand)[0])
        .unwrap()
        .reference();
    let cmd = command(
        game,
        A,
        |action| {
            matches!(action,
        Action::ExileForLater { source, designation: ExileForLaterKind::Suspend }
            if *source == hand)
        },
        vec![],
    );
    let mut forged = cmd.clone();
    forged.pilot = B;
    reject_unchanged(game, &forged, ErrorCode::ForeignPilot);
    let transition = game.submit(&cmd).unwrap();
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert!(
        !transition
            .events
            .iter()
            .any(|row| matches!(row.kind, EventKind::SpellCast { .. }))
    );
    let exile = game.state.card(hand.id).unwrap().reference();
    assert_eq!(exile.incarnation, hand.incarnation + 1);
    assert!(game.state.object(hand).is_err());
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(1)
    );
    assert_eq!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(exile)
            .unwrap()
            .definition
            .as_deref(),
        Some(SPELL)
    );
    (hand, exile)
}

#[test]
fn suspended_target_uses_live_time_counter_and_owner_zone_transition() {
    use crate::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    let mut bounce = card(
        BOLT,
        "Nonland or suspended return",
        CardType::Instant,
        ManaColor::Blue,
    );
    bounce.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    bounce.abilities[0].targets = vec![TargetRequirement::PermanentOrSuspended {
        battlefield: Branch::NonlandPermanent,
    }];
    bounce.abilities[0].instructions = vec![Operation::ReturnToHandTargets { targets: vec![0] }];
    let mut game = fixture_with_extra(false, 1, Some(bounce));
    let (_, exile) = exile_from_hand(&mut game);
    let source = game
        .state
        .cards()
        .find(|card| card.definition == BOLT)
        .unwrap()
        .reference();
    let other = game
        .state
        .cards()
        .find(|card| {
            card.definition == SPELL && card.zone == Zone::Exile && card.reference() != exile
        })
        .unwrap()
        .reference();
    let pick =
        |action: &Action| matches!(action, Action::Cast { source: exact, .. } if *exact == source);
    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| pick(&offer.action))
        .unwrap();
    let targets = &offer
        .choices
        .iter()
        .find(|slot| slot.id == "target_0")
        .unwrap()
        .options;
    assert!(targets.contains(&ChoiceValue::Target {
        target: Target::Object { object: exile }
    }));
    assert!(!targets.contains(&ChoiceValue::Target {
        target: Target::Object { object: other }
    }));
    let forged = command(
        &game,
        A,
        pick,
        vec![target(Target::Object { object: other })],
    );
    let before = snapshot(&game);
    assert!(game.submit(&forged).is_err());
    assert_eq!(snapshot(&game), before);

    let valid = command(
        &game,
        A,
        pick,
        vec![target(Target::Object { object: exile })],
    );
    game.submit(&valid).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut restored, A);
    pass(&mut restored, B);
    let moved = restored.state.card(exile.id).unwrap();
    assert_eq!(moved.zone, Zone::Hand);
    assert_eq!(moved.owner, A);
    assert_ne!(moved.reference(), exile);
    assert_eq!(restored.state.object(other).unwrap().zone, Zone::Exile);
}

#[test]
fn removing_time_from_suspended_target_enqueues_its_cast_trigger() {
    use crate::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    let mut remove = card(BOLT, "Remove time", CardType::Instant, ManaColor::Blue);
    remove.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [0; 6],
    });
    remove.abilities[0].targets = vec![TargetRequirement::PermanentOrSuspended {
        battlefield: Branch::AnyPermanent,
    }];
    remove.abilities[0].instructions = vec![Operation::RemoveCounters {
        target: Some(0),
        kind: CounterKind::Time,
        count: 2,
    }];
    let mut game = fixture_with_extra(false, 1, Some(remove));
    let (_, exile) = exile_from_hand(&mut game);
    let source = game
        .state
        .cards()
        .find(|card| card.definition == BOLT)
        .unwrap()
        .reference();
    let cmd = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source: exact, .. } if *exact == source),
        vec![target(Target::Object { object: exile })],
    );
    game.submit(&cmd).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(0)
    );
    assert!(
        crate::game::scheduler::stack(&game.state)
            .iter()
            .any(|entry| entry.object.source == Some(exile)
                && entry.object.kind == StackKind::TriggeredAbility)
    );
}

#[test]
fn fixed_suspend_target_tax_and_saved_choice_replay() {
    let mut game = fixture(true, 1);
    let (_, exile) = exile_from_hand(&mut game);
    advance_until(&mut game, |game| {
        crate::game::scheduler::turn(&game.state).step == Step::Upkeep
            && crate::game::scheduler::stack(&game.state)
                .last()
                .is_some_and(|entry| {
                    matches!(
                        entry.trigger_context,
                        crate::game::events::TriggerContext::ActualStep { .. }
                    )
                })
    });
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(1)
    );
    advance_until(&mut game, |game| {
        crate::game::scheduler::stack(&game.state)
            .last()
            .is_some_and(|entry| {
                matches!(
                    entry.trigger_context,
                    crate::game::events::TriggerContext::CounterRemoved { .. }
                ) && entry.targets_checked
            })
    });
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(0)
    );
    let cast = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == exile);
    let wrong = command(&game, A, cast, vec![target(Target::Player { seat: A })]);
    reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);

    let offer = decision(&game, A)
        .offers
        .into_iter()
        .find(|offer| cast(&offer.action))
        .unwrap();
    let quote = current_quote(&game, A, &offer, vec![target(Target::Player { seat: B })]).unwrap();
    assert!(quote.can_finish);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = command(&game, A, cast, vec![target(Target::Player { seat: B })]);
    let result = game.submit(&reply).unwrap();
    let replay = restored.submit(&reply).unwrap();
    assert_eq!(result.events, replay.events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let cast_top = crate::game::scheduler::stack(&game.state).last().unwrap();
    assert_eq!(cast_top.object.kind, StackKind::Spell);
    assert_eq!(
        cast_top.object.source.unwrap().incarnation,
        exile.incarnation + 1
    );
    assert_eq!(
        cast_top
            .paid_cost
            .as_ref()
            .unwrap()
            .mana_spent
            .iter()
            .sum::<u32>(),
        1
    );
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn declined_suspend_remains_in_exile_without_an_open_cast_permission() {
    let mut game = fixture(false, 1);
    let (_, exile) = exile_from_hand(&mut game);
    advance_until(&mut game, |game| {
        crate::game::scheduler::stack(&game.state)
            .last()
            .is_some_and(|entry| {
                matches!(
                    entry.trigger_context,
                    crate::game::events::TriggerContext::CounterRemoved { .. }
                ) && entry.targets_checked
            })
    });
    let decline = command(
        &game,
        A,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: crate::game::scheduler::suspend::DECLINE_SLOT.into(),
            values: vec![ChoiceValue::Option {
                id: "decline".into(),
            }],
        }],
    );
    game.submit(&decline).unwrap();
    assert_eq!(game.state.object(exile).unwrap().zone, Zone::Exile);
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(0)
    );
    for actor in [A, B] {
        assert!(
            game.observe(Viewer::Seat(actor))
                .unwrap()
                .decision
                .is_none_or(|decision| decision.offers.iter().all(
                    |offer| !matches!(offer.action, Action::Cast { source, .. } if source == exile)
                ))
        );
    }
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn suspend_import_rejects_missing_action_receipt_and_forged_counter_count() {
    let mut game = fixture(false, 1);
    let (_, exile) = exile_from_hand(&mut game);
    let mut wrong_count = serde_json::to_value(game.snapshot()).unwrap();
    let card = wrong_count["state"]["cards"]
        .as_object_mut()
        .unwrap()
        .values_mut()
        .find(|row| row["id"] == serde_json::to_value(exile.id).unwrap())
        .unwrap();
    card["counters"]["time"] = serde_json::json!(2);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(wrong_count).unwrap(),
        )
        .is_err()
    );

    let mut stale = serde_json::to_value(game.snapshot()).unwrap();
    let stale_row = stale["state"]["play_permissions"]["exile_designations"]
        .as_object_mut()
        .unwrap()
        .values_mut()
        .find(|row| serde_json::from_value::<ObjectRef>(row["object"].clone()).ok() == Some(exile))
        .unwrap();
    stale_row["object"]["incarnation"] = serde_json::json!(exile.incarnation - 1);
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(stale).unwrap()
        )
        .is_err()
    );

    let mut saved = serde_json::to_value(game.snapshot()).unwrap();
    let designations = saved["state"]["play_permissions"]["exile_designations"]
        .as_object_mut()
        .unwrap();
    let designation = designations
        .values_mut()
        .find(|row| serde_json::from_value::<ObjectRef>(row["object"].clone()).ok() == Some(exile))
        .unwrap();
    designation.as_object_mut().unwrap().remove("action_event");
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(saved).unwrap()
        )
        .is_err()
    );
}

#[test]
fn fixed_suspend_cannot_cast_when_mandatory_tax_is_unpayable() {
    let mut game = fixture(true, 2);
    let (_, exile) = exile_from_hand(&mut game);
    advance_until(&mut game, |game| {
        crate::game::scheduler::stack(&game.state)
            .last()
            .is_some_and(|entry| {
                matches!(
                    entry.trigger_context,
                    crate::game::events::TriggerContext::CounterRemoved { .. }
                )
            })
    });
    advance_until(&mut game, |game| {
        crate::game::scheduler::stack(&game.state).is_empty()
    });
    assert_eq!(game.state.object(exile).unwrap().zone, Zone::Exile);
    assert_eq!(
        game.state.counter_kind_count(exile, CounterKind::Time),
        Ok(0)
    );
    assert!(
        !crate::game::events::journal(&game.state)
            .iter()
            .any(|row| matches!(row.kind, EventKind::SpellCast { .. }))
    );
}
