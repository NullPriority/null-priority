#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::*;
use crate::game::artifacts::fixture_ability;
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
use crate::game::scheduler::{Step, stack};
use crate::game::state::FaceDownForm;

const BLOOM_KIN: &str = "66e74e8f-036e-4b26-a4a8-2365891765bc";
const BRANCH: &str = "7a30316b-dcd5-4a4b-b959-eecde7ca92e7";

fn disguise_game(id: &str, printed_type: CardType, turn_price: ManaCost) -> Game {
    disguise_game_with_cast_reducer(id, printed_type, turn_price, false)
}

fn disguise_game_with_cast_reducer(id: &str, printed_type: CardType, turn_price: ManaCost, reduce: bool) -> Game {
    let mut source = card(
        id,
        if printed_type == CardType::Land {
            "Branch of Vitu-Ghazi"
        } else {
            "Flourishing Bloom-Kin"
        },
        printed_type,
        if printed_type == CardType::Land {
            ManaColor::Colorless
        } else {
            ManaColor::Green
        },
    );
    if printed_type == CardType::Land {
        source.basic = false;
        source.subtypes.clear();
    }
    source.abilities.extend([
        fixture_ability(
            format!("{id}:static"),
            AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: turn_price,
                    extended_mana: None,
                },
            },
            vec![],
            vec![],
        ),
        fixture_ability(
            format!("{id}:turn_up"),
            AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::TurnedFaceUp {
                        subject: SubjectRelation::Source,
                        actor: PlayerRelation::Controller,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![printed_type],
                            ..ObjectPredicate::default()
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ),
    ]);
    let mut bolt = card(BOLT, "Lightning Bolt", CardType::Instant, ManaColor::Red);
    bolt.abilities[0].targets = vec![TargetRequirement::AnyTarget];
    bolt.abilities[0].instructions = vec![Operation::Damage {
        amount: 3,
        target: 0,
    }];
    let mut cards = vec![
        fixture_card(id, A, Zone::Hand),
        fixture_card(BOLT, B, Zone::Hand),
        fixture_card(MOUNTAIN, B, Zone::Battlefield),
    ];
    cards.extend((0..9).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    for seat in [A, B] {
        cards.extend((0..4).map(|_| fixture_card(FOREST, seat, Zone::Library)));
    }
    let mut definitions = vec![source, bolt,
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red),
    ];
    if reduce {
        let mut reducer = card(ISAMARU, "Face-down reducer", CardType::Creature, ManaColor::Green);
        reducer.abilities.push(fixture_ability(format!("{ISAMARU}:reduction"),
            AbilityKind::CastCost { modifier: crate::game::artifacts::CastCostModifier {
                rule: Some(crate::game::artifacts::action_targets::CastPriceRule::FirstFaceDownCreature),
                predicate: ObjectPredicate { zones: vec![Zone::Stack], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default() },
                generic_reduction: 3, generic_increase: 0,
                affected_controller: crate::game::artifacts::action_targets::AffectedSpellController::SourceController,
                quantity: None, applies_to_self: false, condition: None, target_condition: None,
            } }, vec![], vec![]));
        definitions.push(reducer);
        cards.push(fixture_card(ISAMARU, A, Zone::Battlefield));
        cards.push(fixture_card(id, A, Zone::Hand));
    }
    v6_game(definitions, cards)
}

#[test]
fn face_up_growth_pumps_the_turned_creature_but_ignores_a_revealed_land() {
    use crate::game::artifacts::{ControllerRelation, TriggerEvent};
    for (kind, expected) in [(CardType::Creature, Some(4)), (CardType::Land, None)] {
        let mut flipper = v6_card(BLOOM_KIN, "Face-up witness", kind, ManaColor::Green,
            (kind == CardType::Creature).then(|| fixed_cost(0)));
        if kind == CardType::Land {
            flipper.basic = false;
            flipper.subtypes.clear();
        }
        flipper.abilities.push(fixture_ability(format!("{BLOOM_KIN}:disguise"), AbilityKind::CastPermission {
            permission: CastPermission::Disguise { mana: fixed_cost(1), extended_mana: None },
        }, vec![], vec![]));
        let mut observer = v6_card(STONE, "Face-up observer", CardType::Enchantment, ManaColor::Green,
            Some(fixed_cost(0)));
        observer.abilities.push(fixture_ability(format!("{STONE}:growth"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Any, actor: PlayerRelation::Any,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController, types_all: vec![CardType::Creature],
                        ..Default::default() },
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::ModifyTurnedFaceUpCreature { power: 2, toughness: 2 }]));
        let mut fixtures = vec![fixture_card(BLOOM_KIN, A, Zone::Hand), fixture_card(STONE, A, Zone::Battlefield)];
        fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        let mut game = v6_game(vec![
            flipper, observer, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        ], fixtures);
        let forests: Vec<_> = game.state.battlefield().filter(|card| card.definition == FOREST)
            .map(|card| card.reference()).collect();
        let fund = |game: &mut Game, forest| {
            let mana = command(game, A, |action| matches!(action,
                Action::Activate { source, .. } if *source == forest), vec![]);
            game.submit(&mana).unwrap();
        };
        for &forest in &forests[..3] {
            fund(&mut game, forest);
        }
        let concealed = command(&game, A, |action| matches!(action,
            Action::Cast { ability, .. } if ability == crate::game::actions::disguise::PROGRAM), vec![]);
        game.submit(&concealed).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        fund(&mut game, forests[3]);
        let source = stable_object(&game, BLOOM_KIN);
        let turn = command(&game, A, |action| *action == (Action::TurnFaceUp { source }), vec![]);
        game.submit(&turn).unwrap();
        assert_eq!(stack(&game.state).len(), usize::from(expected.is_some()));
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        if expected.is_some() {
            pass(&mut game, A);
            pass(&mut replay, A);
            assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
        }
        let facts = current_characteristics(&game.state, &game.catalog, source).unwrap().unwrap();
        assert_eq!((facts.power, facts.toughness), (expected, expected));
        assert_eq!(snapshot(&game), snapshot(&replay));
    }
}

#[test]
fn face_up_ability_sweep_spares_spells_and_the_controllers_own_ability_after_restore() {
    use crate::game::artifacts::TriggerEvent;

    let mut flipper = v6_card(BLOOM_KIN, "Face-up witness", CardType::Creature, ManaColor::Green,
        Some(fixed_cost(0)));
    flipper.abilities.extend([
        fixture_ability(format!("{BLOOM_KIN}:disguise"), AbilityKind::CastPermission {
            permission: CastPermission::Disguise { mana: fixed_cost(1), extended_mana: None },
        }, vec![], vec![]),
        fixture_ability(format!("{BLOOM_KIN}:face_up"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::TurnedFaceUp {
                    subject: SubjectRelation::Source, actor: PlayerRelation::Any,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::CounterOpponentsStackAbilities]),
    ]);
    let mut provider = v6_card(STONE, "Stack witness", CardType::Artifact, ManaColor::Colorless,
        Some(fixed_cost(0)));
    let mut price = ActivationSpec::from_v1(ManaColor::Green);
    price.cost.tap_source = false;
    price.result = ActivationResult::Stack;
    let ability = format!("{STONE}:stack");
    provider.abilities.push(fixture_ability(ability.clone(),
        AbilityKind::Activated { activation: price }, vec![], vec![Operation::GainLife { amount: 1 }]));
    let mut spell = v6_card(BOLT, "Spell control", CardType::Instant, ManaColor::Red, Some(fixed_cost(0)));
    spell.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut fixtures = vec![fixture_card(BLOOM_KIN, A, Zone::Hand),
        fixture_card(STONE, A, Zone::Battlefield), fixture_card(STONE, B, Zone::Battlefield),
        fixture_card(BOLT, B, Zone::Hand)];
    fixtures.extend((0..4).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
    let mut game = v6_game(vec![
        flipper, provider, spell, card(FOREST, "Forest", CardType::Land, ManaColor::Green),
    ], fixtures);
    let forests: Vec<_> = game.state.battlefield().filter(|card| card.definition == FOREST)
        .map(|card| card.reference()).collect();
    let fund = |game: &mut Game, forest| {
        let mana = command(game, A, |action| matches!(action,
            Action::Activate { source, .. } if *source == forest), vec![]);
        game.submit(&mana).unwrap();
    };
    for &forest in &forests[..3] {
        fund(&mut game, forest);
    }
    let concealed = command(&game, A, |action| matches!(action,
        Action::Cast { ability, .. } if ability == crate::game::actions::disguise::PROGRAM), vec![]);
    game.submit(&concealed).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, BLOOM_KIN);
    fund(&mut game, forests[3]);
    pass(&mut game, A);

    let spell = command(&game, B, |action| matches!(action, Action::Cast { .. }), vec![]);
    game.submit(&spell).unwrap();
    let activate = |game: &mut Game, seat| {
        let selected = command(game, seat, |action| matches!(action,
            Action::Activate { ability: id, .. } if *id == ability), vec![]);
        game.submit(&selected).unwrap();
        stack(&game.state).last().unwrap().id
    };
    let opposing = activate(&mut game, B);
    pass(&mut game, B);
    let own = activate(&mut game, A);
    let turn = command(&game, A, |action| *action == (Action::TurnFaceUp { source }), vec![]);
    game.submit(&turn).unwrap();
    pass(&mut game, A);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(pass(&mut game, B).events, pass(&mut replay, B).events);
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(stack(&game.state).iter().all(|entry| entry.id != opposing));
    assert!(stack(&game.state).iter().any(|entry| entry.id == own));
    assert!(stack(&game.state).iter().any(|entry| entry.object.kind == crate::game::scheduler::StackKind::Spell));
}

#[test]
fn first_concealed_creature_discount_consumes_only_committed_cast_and_survives_restore() {
    let mut game = disguise_game_with_cast_reducer(BLOOM_KIN, CardType::Creature,
        ManaCost { generic: 1, colored: [0; 6] }, true);
    let quote = |game: &Game, route| {
        let offers = decision(game, A).offers;
        let offer = offers.iter().find(|offer| offered_cast_route(offer) == Some(route)).unwrap();
        current_quote(game, A, offer, vec![]).unwrap().price.unwrap()
    };
    assert_ne!(quote(&game, OfferedCastRoute::Printed).colored, [0; 6]);
    assert_eq!(quote(&game, OfferedCastRoute::Disguise).generic, 0);
    assert_eq!(quote(&game, OfferedCastRoute::Disguise).generic, 0);
    let cast = command(&game, A, |action| matches!(action, Action::Cast { ability, .. }
        if ability == crate::game::actions::disguise::PROGRAM), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    assert_eq!(quote(&game, OfferedCastRoute::Disguise).generic, 3);
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert_eq!(quote(&restored, OfferedCastRoute::Disguise).generic, 3);
}

fn exercise(id: &str, printed_type: CardType, turn_price: ManaCost) {
    let mut game = disguise_game(id, printed_type, turn_price);
    let offers = decision(&game, A).offers;
    assert!(
        offers
            .iter()
            .any(|offer| if printed_type == CardType::Land {
                matches!(offer.action, Action::PlayLand { .. })
            } else {
                offered_cast_route(offer) == Some(OfferedCastRoute::Printed)
            })
    );
    let disguise = offers
        .iter()
        .find(|offer| offered_cast_route(offer) == Some(OfferedCastRoute::Disguise))
        .unwrap();
    let price = current_quote(&game, A, disguise, vec![])
        .unwrap()
        .price
        .unwrap();
    assert_eq!((price.generic, price.colored), (3, [0; 6]));
    let mut cast = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { ability, .. } if ability == crate::game::actions::disguise::PROGRAM),
        vec![],
    );
    let mut forged = cast.clone();
    forged.selection.choices.push(ChoiceInput {
        slot: "cast_method".into(),
        values: vec![ChoiceValue::Option {
            id: "printed".into(),
        }],
    });
    reject_unchanged(&mut game, &forged, ErrorCode::InvalidSelection);
    cast.pilot = B;
    reject_unchanged(&mut game, &cast, ErrorCode::ForeignPilot);
    cast.pilot = A;
    let announced = game.submit(&cast).unwrap();
    assert!(
        !serde_json::to_string(&announced.events)
            .unwrap()
            .contains(id)
    );
    let spell = stack(&game.state).last().unwrap().object.source.unwrap();
    let hidden = game.observe(Viewer::Seat(B)).unwrap();
    let anonymous = &hidden.stack[0];
    assert!(anonymous.definition.is_none());
    assert_eq!(anonymous.name.as_deref(), Some("Face-down creature spell"));
    let current = crate::game::layers::current_characteristics(&game.state, &game.catalog, spell)
        .unwrap()
        .unwrap();
    assert_eq!(
        (current.mana_value, current.power, current.toughness),
        (Some(0), Some(2), Some(2))
    );
    assert_eq!(current.types, vec![CardType::Creature]);
    assert!(current.name.is_empty() && current.colors.is_empty());

    let mut terminal = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut terminal, A);
    let concede = command(
        &terminal,
        B,
        |action| *action == Action::Concede,
        vec![ChoiceInput {
            slot: "concede".into(),
            values: vec![ChoiceValue::Option {
                id: "confirm".into(),
            }],
        }],
    );
    let terminal_events = terminal.submit(&concede).unwrap().events;
    assert!(terminal_events.iter().any(|row| matches!(&row.kind,
        EventKind::DisguiseRevealed { owner: A, contents }
            if contents.iter().any(|face| face.object == spell && face.definition == id))));
    Game::restore(Arc::clone(&terminal.catalog), terminal.snapshot()).unwrap();

    let before = game.snapshot();
    let mut invalid_state = serde_json::to_value(&before).unwrap();
    let stack_object =
        &mut invalid_state["state"]["scheduler"]["stack"][0]["paid_cost"]["declaration"];
    assert_eq!(stack_object["cast_method"], "disguise");
    stack_object["cast_method"] = serde_json::json!("printed");
    assert!(
        Game::restore(
            Arc::clone(&game.catalog),
            serde_json::from_value(invalid_state).unwrap()
        )
        .is_err()
    );
    let mut restored = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    for seat in [A, B] {
        let order = command(&game, seat, |action| *action == Action::Pass, vec![]);
        assert_eq!(
            game.submit(&order).unwrap().events,
            restored.submit(&order).unwrap().events
        );
    }
    assert_eq!(snapshot(&game), snapshot(&restored));
    let permanent = game.state.card(spell.id).unwrap().reference();
    assert_eq!(
        game.state.face_down_form(permanent),
        Some(FaceDownForm::Disguise)
    );
    assert_eq!(game.state.turn_face_up_cost(permanent), Some(turn_price));
    let hidden = game.observe(Viewer::Seat(B)).unwrap();
    let view = hidden.visible_card(permanent).unwrap();
    assert!(view.definition.is_none() && view.name.is_none() && view.ward_two);
    assert_eq!((view.power, view.toughness), (Some(2), Some(2)));

    let mut ward = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut ward, A);
    let bolt = command(
        &ward,
        B,
        |action| matches!(action, Action::Cast { .. }),
        vec![target(Target::Object { object: permanent })],
    );
    ward.submit(&bolt).unwrap();
    assert!(
        stack(&ward.state)
            .iter()
            .any(|entry| entry.ward_payment.is_some())
    );

    if printed_type == CardType::Land {
        for _ in 0..85 {
            if game.decision_owner() == Some(A)
                && decision(&game, A)
                    .offers
                    .iter()
                    .any(|offer| offer.action == Action::DeclareAttackers)
                && game.observe(Viewer::Seat(A)).unwrap().turn.number == 3
            {
                break;
            }
            let actor = game.decision_owner().unwrap();
            let advance = command(
                &game,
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
        let attack = command(
            &game,
            A,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: crate::game::combat::declaration_slot_id(permanent),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        game.submit(&attack).unwrap();
        assert_eq!(
            game.observe(Viewer::Seat(A)).unwrap().turn.step,
            Step::DeclareAttackers
        );
        assert!(game.state.combat().is_attacking(permanent));
    }
    let turn = command(
        &game,
        A,
        |action| *action == (Action::TurnFaceUp { source: permanent }),
        vec![],
    );
    let wrong_pilot = Command {
        pilot: B,
        ..turn.clone()
    };
    reject_unchanged(&mut game, &wrong_pilot, ErrorCode::ForeignPilot);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let outcome = game.submit(&turn).unwrap();
    assert_eq!(outcome.events, replay.submit(&turn).unwrap().events);
    assert!(
        outcome
            .events
            .iter()
            .any(|row| matches!(&row.kind, EventKind::TurnedFaceUp {
        permanent: source, controller: A, facts, ..
    } if *source == permanent && facts.has_type(printed_type)))
    );
    assert!(outcome.events.iter().any(
        |row| matches!(&row.kind, EventKind::TriggerDiscovered { occurrence }
        if occurrence.source == Some(permanent))
    ));
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert!(!game.state.object(permanent).unwrap().face_down);
    assert_eq!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .visible_card(permanent)
            .unwrap()
            .definition
            .as_deref(),
        Some(id)
    );
    if printed_type == CardType::Land {
        assert!(!game.state.combat().is_attacking(permanent));
        assert!(game.state.object(permanent).unwrap().tapped);
    }
    Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
}

#[test]
fn disguise_branch_and_bloom_have_exact_anonymous_cast_and_turn_routes() {
    exercise(
        BRANCH,
        CardType::Land,
        ManaCost {
            generic: 3,
            colored: [0; 6],
        },
    );
    exercise(
        BLOOM_KIN,
        CardType::Creature,
        ManaCost {
            generic: 4,
            colored: [0, 0, 0, 0, 1, 0],
        },
    );
}
