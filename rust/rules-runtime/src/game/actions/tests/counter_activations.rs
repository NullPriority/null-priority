#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::RecipientRef;
use super::*;

#[test]
fn optional_counter_and_life_results_claim_usage_only_when_accepted() {
    use crate::game::artifacts::{CounterKind, RecipientRef, fixture_ability};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::recipient::OptionalControlled;
    use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, UsageLimit};

    let fixed = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    let any = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let creature = ObjectPredicate { types_any: vec![CardType::Creature], ..any.clone() };
    let controlled = ObjectPredicate { controller: crate::game::artifacts::ControllerRelation::ContextController,
        ..creature.clone() };
    let life = Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain };
    let placed = |subject, predicate| Timing::CounterPlaced {
        subject, predicate, counter: Some("+1/+1".into()), per_counter: false,
        threshold: None, actor_controller: true,
    };
    let cases = [
        (placed(SubjectRelation::Source, any.clone()), Operation::DrawAmount { amount: fixed.clone() }, true),
        (placed(SubjectRelation::Any, controlled), Operation::DrawAmount { amount: fixed.clone() }, true),
        (placed(SubjectRelation::Any, creature), Operation::GainLifeAmount {
            amount: fixed.clone(), recipient: RecipientRef::Controller,
        }, true),
        (life, Operation::PlaceCountersOnSetAmount {
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                controller: crate::game::artifacts::ControllerRelation::ContextController, ..any
            },
            amount: fixed, kind: CounterKind::PlusOnePlusOne,
        }, false),
    ];
    for (timing, result, place) in cases {
        let draws = matches!(result, Operation::DrawAmount { .. });
        let life_bonus = matches!(result, Operation::GainLifeAmount { .. });
        let mut observer = card(ISAMARU, "Public result observer", CardType::Creature, ManaColor::Green);
        observer.abilities.push(fixture_ability(
            format!("{ISAMARU}:result"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
                limit: Some(UsageLimit::OncePerTurnOptionalResult), intervening: None,
            })},
            vec![], vec![Operation::OptionalControlled { optional: OptionalControlled {
                actor: RecipientRef::Controller, body: vec![result],
            }}],
        ));
        let mut probe = card(BOLT, "Committed event probe", CardType::Instant, ManaColor::Green);
        probe.mana_cost = Some(fixed_cost(0));
        if place {
            probe.abilities[0].targets = vec![TargetRequirement::Creature];
            probe.abilities[0].instructions = vec![Operation::AddCounters {
                target: 0, kind: CounterKind::PlusOnePlusOne, count: 2,
            }];
        } else {
            probe.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
        }
        let mut cards = vec![
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(ELVES, B, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Hand),
        ];
        cards.extend((0..3).map(|_| fixture_card(BOLT, A, Zone::Hand)));
        cards.extend((0..5).map(|_| fixture_card(FOREST, A, Zone::Library)));
        let mut game = v6_game(vec![observer, probe, card(ELVES, "Opposing creature", CardType::Creature, ManaColor::Green),
            card(FOREST, "Forest", CardType::Land, ManaColor::Green)], cards);
        let observer = stable_object(&game, ISAMARU);
        let opposite = stable_object(&game, ELVES);
        let fire = |game: &mut Game, pilot, recipient| {
            let cast = command(game, pilot, |action| matches!(action, Action::Cast { .. }),
                if place { vec![target(Target::Object { object: recipient })] } else { vec![] });
            game.submit(&cast).unwrap();
            pass(game, pilot);
            pass(game, if pilot == A { B } else { A });
        };
        pass(&mut game, A);
        fire(&mut game, B, observer);
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        for pulse in 0..3 {
            fire(&mut game, A, if life_bonus { opposite } else { observer });
            assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
            pass(&mut game, A);
            pass(&mut game, B);
            if pulse == 2 {
                assert!(crate::game::scheduler::stack(&game.state).is_empty());
                continue;
            }
            let answer = if pulse == 0 { "decline" } else { "apply" };
            let reply = command(&game, A, |action| matches!(action, Action::Choose), vec![
                choice("optional_effect", vec![ChoiceValue::Option { id: answer.into() }]),
            ]);
            if pulse == 0 {
                let foreign = Command { pilot: B, ..reply.clone() };
                reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
                game.submit(&reply).unwrap();
                continue;
            }
            let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            assert_eq!(game.submit(&reply).unwrap().events, replay.submit(&reply).unwrap().events);
            assert_eq!(snapshot(&game), snapshot(&replay));
        }
        assert_eq!(game.state.objects_in(A, Zone::Hand).len(), if draws { 2 } else { 0 });
        assert_eq!(game.state.player(A).unwrap().life, if life_bonus { 42 } else if place { 40 } else { 46 });
        assert_eq!(game.state.counter_kind_count(opposite, CounterKind::PlusOnePlusOne),
            Ok(if life_bonus { 6 } else { 0 }));
        assert_eq!(game.state.counter_kind_count(observer, CounterKind::PlusOnePlusOne),
            Ok(if draws { 8 } else { 2 }));
    }
}

#[test]
fn cast_counter_counts_live_or_departed_spell_colors_for_its_own_caster() {
    use crate::game::artifacts::{CounterKind, fixture_ability};
    use crate::game::artifacts::instruction::{CounterTargetDestination, EventPlusOneCounterAmount};
    use crate::game::artifacts::trigger::TriggerEvent;
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};

    let mut observer = card(ISAMARU, "Cast color observer", CardType::Creature, ManaColor::Green);
    observer.abilities.push(fixture_ability(
        format!("{ISAMARU}:cast_colors"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::any_spell_cast_by_controller(),
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })},
        vec![], vec![Operation::AddEventPlusOneCounters { amount: EventPlusOneCounterAmount::CastSpellColors }],
    ));
    let mut blue_red = card(BOLT, "Two-color instant", CardType::Instant, ManaColor::Blue);
    blue_red.mana_cost = Some(fixed_cost(0));
    blue_red.colors.push(ManaColor::Red);
    blue_red.color_identity = blue_red.colors.clone();
    blue_red.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut counter = card(ELVES, "Counter test spell", CardType::Instant, ManaColor::Blue);
    counter.mana_cost = Some(fixed_cost(0));
    counter.abilities[0].targets = vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
    counter.abilities[0].instructions = vec![Operation::CounterStackTarget {
        target: 0, destination: CounterTargetDestination::Graveyard,
    }];
    for destroy_spell in [false, true] {
        let mut game = v6_game(vec![observer.clone(), blue_red.clone(), counter.clone()], vec![
            fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ELVES, B, Zone::Hand),
        ]);
        let observer = stable_object(&game, ISAMARU);
        let cast = |action: &Action| matches!(action, Action::Cast { .. });
        let spell = command(&game, A, cast, vec![]);
        game.submit(&spell).unwrap();
        assert_eq!(crate::game::scheduler::stack(&game.state).len(), 2);
        let original_spell = stable_object(&game, BOLT);
        if destroy_spell {
            let watched = crate::game::scheduler::stack(&game.state)[0].id;
            pass(&mut game, A);
            let counter = command(&game, B, cast, vec![target(Target::Stack { stack: watched })]);
            game.submit(&counter).unwrap();
            assert_eq!(crate::game::scheduler::stack(&game.state).len(), 3);
            pass(&mut game, B);
            pass(&mut game, A);
            assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
            let receipt = crate::game::events::departure(&game.state, original_spell).unwrap();
            assert_eq!(receipt.before.origin, Zone::Stack);
            let facts = receipt.effective().unwrap();
            assert_eq!(facts.reference, original_spell);
            assert_eq!(facts.controller, A);
            let mut colors = facts.colors.clone();
            colors.sort_unstable();
            assert_eq!(colors, [ManaColor::Blue, ManaColor::Red]);
        }
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        for pilot in [A, B] {
            assert_eq!(pass(&mut game, pilot).events, pass(&mut replay, pilot).events);
        }
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert_eq!(game.state.counter_kind_count(observer, CounterKind::PlusOnePlusOne), Ok(2));
    }
}

#[test]
fn combat_land_counter_uses_only_the_damaged_players_current_lands() {
    use crate::game::artifacts::{CounterKind, DamageDealtFilter, DamageRecipientFilter,
        DamageSourceRelation, fixture_ability};
    use crate::game::artifacts::instruction::EventPlusOneCounterAmount;
    use crate::game::artifacts::trigger::TriggerEvent;
    use crate::game::combat::declaration_slot_id;

    let mut creature = card(ISAMARU, "Combat land observer", CardType::Creature, ManaColor::Green);
    let trigger = |combat_only| AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
        filter: DamageDealtFilter { source_relation: DamageSourceRelation::Source, combat_only,
            recipient: DamageRecipientFilter::Player, ..Default::default() },
        batch: false, limit: None, intervening: None,
    }};
    let op = Operation::AddEventPlusOneCounters { amount: EventPlusOneCounterAmount::DamagedPlayerLands };
    let id = format!("{ISAMARU}:land_count");
    let mut invalid = creature.clone();
    invalid.abilities.push(fixture_ability(id.clone(), trigger(None), vec![], vec![op.clone()]));
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![invalid]).is_err());
    creature.abilities.push(fixture_ability(id, trigger(Some(true)), vec![], vec![op]));
    let mut game = v6_game(vec![creature,
        card(FOREST, "Forest", CardType::Land, ManaColor::Green),
        card(ELVES, "Opposing creature", CardType::Creature, ManaColor::Green),
    ], vec![
        fixture_card(ISAMARU, A, Zone::Battlefield), fixture_card(FOREST, A, Zone::Battlefield),
        fixture_card(FOREST, B, Zone::Battlefield), fixture_card(FOREST, B, Zone::Battlefield),
        fixture_card(ELVES, B, Zone::Battlefield),
    ]);
    let source = stable_object(&game, ISAMARU);
    for _ in 0..32 {
        let pilot = game.decision_owner().unwrap();
        if decision(&game, pilot).offers.iter().any(|offer| offer.action == Action::DeclareAttackers) {
            break;
        }
        pass(&mut game, pilot);
    }
    let attack = command(&game, A, |action| *action == Action::DeclareAttackers,
        vec![choice(&declaration_slot_id(source), vec![ChoiceValue::Target { target: Target::Player { seat: B } }])]);
    game.submit(&attack).unwrap();
    for _ in 0..32 {
        if !crate::game::scheduler::stack(&game.state).is_empty() {
            break;
        }
        let pilot = game.decision_owner().unwrap();
        let view = decision(&game, pilot);
        if view.offers.iter().any(|offer| offer.action == Action::DeclareBlockers) {
            let none = command(&game, pilot, |action| *action == Action::DeclareBlockers, vec![]);
            game.submit(&none).unwrap();
        } else {
            pass(&mut game, pilot);
        }
    }
    assert_eq!(game.state.player(B).unwrap().life, 38);
    assert_eq!(crate::game::scheduler::stack(&game.state).len(), 1);
    let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    for pilot in [A, B] {
        assert_eq!(pass(&mut game, pilot).events, pass(&mut replay, pilot).events);
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    assert_eq!(game.state.counter_kind_count(source, CounterKind::PlusOnePlusOne), Ok(2));
}

#[test]
fn clash_reveals_both_tops_collects_apnap_choices_and_replays_placement() {
    use crate::game::artifacts::{CounterKind, LibraryInstruction, TriggerEvent, fixture_ability};
    use crate::game::artifacts::library::ClashReward;

    let mut source = card(ISAMARU, "Clash creature", CardType::Creature, ManaColor::Green);
    source.mana_cost = Some(fixed_cost(0));
    source.abilities.push(fixture_ability(
        format!("{ISAMARU}:clash"), AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![], vec![Operation::Library { instruction: LibraryInstruction::Clash { reward: ClashReward::SourcePlusOneCounter } }],
    ));
    let mut high = card(BOLT, "Higher value", CardType::Instant, ManaColor::Red);
    high.mana_cost = Some(fixed_cost(5));
    high.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    let mut low = card(ELVES, "Lower value", CardType::Creature, ManaColor::Green);
    low.mana_cost = Some(fixed_cost(1));
    let reply = |game: &Game, actor, slot, value| command(game, actor,
        |action| *action == Action::Choose, vec![choice(slot, vec![value])]);
    let picked = |seat| ChoiceValue::Target { target: Target::Player { seat } };
    let destination = |id: &str| ChoiceValue::Option { id: id.into() };
    for (opponent_card, wins) in [(Some(ELVES), true), (Some(BOLT), false), (None, true)] {
        let mut cards = vec![fixture_card(ISAMARU, A, Zone::Hand),
            fixture_card(BOLT, A, Zone::Library), fixture_card(BOLT, A, Zone::Library)];
        if let Some(opponent_card) = opponent_card {
            cards.extend((0..2).map(|_| fixture_card(opponent_card, B, Zone::Library)));
        }
        let mut game = v6_game(vec![source.clone(), high.clone(), low.clone()], cards);
        let old_a = game.state.top_of_library(A).unwrap();
        let old_b = game.state.top_of_library(B);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }), vec![]);
        game.submit(&cast).unwrap();
        for _ in 0..2 {
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let wrong = reply(&game, A, "clash_opponent", picked(A));
        reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
        let choose = reply(&game, A, "clash_opponent", picked(B));
        let revealed = game.submit(&choose).unwrap();
        assert_eq!(revealed.events.iter().filter(|row| matches!(row.kind, EventKind::LibraryTopRevealed { .. })).count(),
            if old_b.is_some() { 2 } else { 1 });
        assert_eq!(game.state.top_of_library(A), Some(old_a));
        assert_eq!(game.state.top_of_library(B), old_b);
        let choose = reply(&game, A, "clash_placement", destination("bottom"));
        if old_b.is_some() {
            game.submit(&choose).unwrap();
            assert_eq!(game.state.top_of_library(A), Some(old_a));
            assert_eq!(game.decision_owner(), Some(B));
        }
        let finish = if old_b.is_some() {
            reply(&game, B, "clash_placement", destination("top"))
        } else {
            choose
        };
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        assert_eq!(game.submit(&finish).unwrap().events, replay.submit(&finish).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&replay));
        let source = stable_object(&game, ISAMARU);
        assert_eq!(game.state.counter_kind_count(source, CounterKind::PlusOnePlusOne),
            Ok(if wins { 1 } else { 0 }));
        assert_ne!(game.state.top_of_library(A), Some(old_a));
        assert_eq!(game.state.top_of_library(B), old_b);
        assert_eq!(game.state.objects_in(A, Zone::Library).first(), Some(&old_a.id));
        assert!(game.state.object(old_a).is_err());
        let held = snapshot(&game);
        assert!(game.submit(&finish).is_err());
        assert_eq!(snapshot(&game), held);
    }
}

#[test]
fn target_mana_value_energy_payment_quotes_actual_price_and_restores_once() {
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::layers::Duration;
    use crate::game::state::PlayerCounterName;

    let mut spell = card(BOLT, "Energy control spell", CardType::Sorcery, ManaColor::Blue);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact, CardType::Creature],
        ..Default::default()
    }}];
    spell.abilities[0].instructions = vec![
        Operation::PlacePlayerCounters { recipient: RecipientRef::Controller,
            counter: PlayerCounterName::energy(), amount: 4 },
        Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayEnergyForTargetManaValue,
            then_body: vec![Operation::GainControl { target: 0, duration: Duration::ZoneObject, source_bound: false }],
            else_body: vec![], mandatory: false,
        },
    ];
    let mut wrong = spell.clone();
    wrong.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(crate::game::artifacts::fixture_catalog_v6(vec![wrong]).is_err());

    for (value, answer) in [(0, Some("pay")), (3, Some("pay")), (3, Some("decline")), (5, None)] {
        let mut artifact = card(ISAMARU, "Target artifact", CardType::Artifact, ManaColor::Colorless);
        artifact.mana_cost = Some(fixed_cost(value));
        let mut game = v6_game(vec![spell.clone(), artifact], vec![
            fixture_card(BOLT, A, Zone::Hand), fixture_card(ISAMARU, B, Zone::Battlefield),
        ]);
        let subject = stable_object(&game, ISAMARU);
        let cast = command(&game, A, |action| matches!(action, Action::Cast { .. }),
            vec![target(Target::Object { object: subject })]);
        game.submit(&cast).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        let accepted = answer == Some("pay");
        if let Some(answer) = answer {
            let pay = command(&game, A, |action| matches!(action, Action::Choose), vec![
                choice("optional_payment", vec![ChoiceValue::Option { id: answer.into() }]),
            ]);
            let foreign = Command { pilot: B, ..pay.clone() };
            reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
            let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            assert_eq!(game.submit(&pay).unwrap().events, restored.submit(&pay).unwrap().events);
            assert_eq!(snapshot(&game), snapshot(&restored));
        }
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        assert_eq!(game.state.player_energy(A).unwrap(), if accepted { 4 - u32::from(value) } else { 4 });
        assert_eq!(game.state.object(subject).unwrap().controller, if accepted { A } else { B });
    }
}

#[test]
fn target_mana_value_energy_reanimation_keeps_gain_with_no_target() {
    use crate::game::artifacts::{TargetGroup, instruction::OptionalPaymentCost};
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use crate::game::state::PlayerCounterName;

    let mut spell = card(BOLT, "Energy return spell", CardType::Sorcery, ManaColor::White);
    spell.mana_cost = Some(fixed_cost(0));
    spell.abilities[0].target_groups = vec![TargetGroup::new(TargetGroupId(0),
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Artifact, CardType::Creature], ..Default::default() },
            maximum_mana_value: None,
        }, TargetCount::up_to(1))];
    spell.abilities[0].instructions = vec![
        Operation::PlacePlayerCounters { recipient: RecipientRef::Controller,
            counter: PlayerCounterName::energy(), amount: 2 },
        Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergyForTargetManaValue,
            then_body: vec![Operation::Reanimate { target: 0, entry_counter: None }],
            else_body: vec![], mandatory: false,
        },
    ];
    let mut candidate = card(ISAMARU, "Eligible graveyard creature", CardType::Creature, ManaColor::Green);
    candidate.mana_cost = Some(fixed_cost(2));
    for announce in [false, true] {
        let mut game = v6_game(vec![spell.clone(), candidate.clone()], vec![
            fixture_card(BOLT, A, Zone::Hand),
            fixture_card(ISAMARU, A, Zone::Graveyard), fixture_card(ISAMARU, B, Zone::Graveyard),
        ]);
        let object = |owner| game.state.cards().find(|card| card.definition == ISAMARU
            && card.owner == owner).unwrap().reference();
        let (own, foreign) = (object(A), object(B));
        let cast = |game: &Game, object: Option<ObjectRef>| command(game, A,
            |action| matches!(action, Action::Cast { .. }), vec![choice("target_group_0",
                object.into_iter().map(|object| ChoiceValue::Target { target: Target::Object { object } }).collect())]);
        let wrong = cast(&game, Some(foreign));
        reject_unchanged(&mut game, &wrong, ErrorCode::InvalidSelection);
        let spell = cast(&game, announce.then_some(own));
        game.submit(&spell).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        if announce {
            let pay = command(&game, A, |action| *action == Action::Choose,
                vec![choice("optional_payment", vec![ChoiceValue::Option { id: "pay".into() }])]);
            let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
            assert_eq!(game.submit(&pay).unwrap().events, restored.submit(&pay).unwrap().events);
            assert_eq!(snapshot(&game), snapshot(&restored));
        }
        assert!(crate::game::scheduler::stack(&game.state).is_empty());
        assert_eq!(game.state.player_energy(A).unwrap(), if announce { 0 } else { 2 });
        assert_eq!(game.state.card(own.id).unwrap().zone, if announce { Zone::Battlefield } else { Zone::Graveyard });
        assert_eq!(game.state.object(foreign).unwrap().zone, Zone::Graveyard);
    }
}

fn tap_counter_test_price(generic: u16) -> ActivationCost {
    ActivationCost {
        mana: fixed_cost(generic),
        tap_source: true,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        energy_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        selected_cost: None,
        station: None,
    }
}

#[test]
fn grouped_own_counter_after_opposing_graveyard_return_resolves_in_order() {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::object_predicate::SeatRelation;
    let mut source = card(
        ELVES,
        "Counter and return fixture",
        CardType::Creature,
        ManaColor::Green,
    );
    let groups = vec![
        TargetGroup {
            same_owner: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        owner: Some(SeatRelation::Opponent),
                        ..Default::default()
                    },
                    maximum_mana_value: None,
                },
                TargetCount::Fixed(1),
            )
        },
        TargetGroup::new(
            TargetGroupId(1),
            TargetRequirement::Creature,
            TargetCount::Fixed(1),
        ),
    ];
    let mut ability = activated(
        ELVES,
        "counter-return",
        tap_counter_test_price(0),
        ActivationResult::Stack,
        crate::game::artifacts::target_plan::opposing_return_body(&groups).unwrap().to_vec(),
    );
    ability.target_groups = groups;
    source.abilities.push(ability);
    let mut graveyard_card = card(BOLT, "Graveyard card", CardType::Instant, ManaColor::Red);
    graveyard_card.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
    let mut game = v6_game(
        vec![
            source,
            card(
                ISAMARU,
                "Counter recipient",
                CardType::Creature,
                ManaColor::White,
            ),
            graveyard_card,
        ],
        vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, B, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Graveyard),
            fixture_card(BOLT, A, Zone::Graveyard),
        ],
    );
    let actor = stable_object(&game, ELVES);
    let receiver = stable_object(&game, ISAMARU);
    let gy = |seat| {
        game.state
            .cards()
            .find(|card| card.definition == BOLT && card.owner == seat)
            .unwrap()
            .reference()
    };
    let (opposing, own) = (gy(B), gy(A));
    let activate =
        |action: &Action| matches!(action, Action::Activate { source, .. } if *source == actor);
    let binding = |id, object| {
        choice(
            &grouped_targets::target_slot(TargetGroupId(id)),
            vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        )
    };
    let bad = command(
        &game,
        A,
        activate,
        vec![binding(0, own), binding(1, receiver)],
    );
    let before = snapshot(&game);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), before);
    let order = command(
        &game,
        A,
        activate,
        vec![binding(0, opposing), binding(1, receiver)],
    );
    game.submit(&order).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    let events = pass(&mut game, B).events;
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(snapshot(&game), snapshot(&restored));
    let returned = events
        .iter()
        .position(|row| {
            matches!(row.kind, EventKind::ZoneChanged {
        from: Some(object), destination: Zone::Hand, .. } if object == opposing)
        })
        .unwrap();
    let counter = events
        .iter()
        .position(|row| {
            matches!(row.kind, EventKind::CounterPlaced {
        subject, amount: 1, .. } if subject == receiver)
        })
        .unwrap();
    assert!(returned < counter);
    assert_eq!(game.state.object(own).unwrap().zone, Zone::Graveyard);
}

#[test]
fn entered_creature_counters_unlock_draw_only_after_actual_paid_activation() {
    use crate::game::artifacts::instruction::CounterSetFollowup;
    for count in [1, 2] {
        let mut advisor = card(
            ELVES,
            "Entered creature counter fixture",
            CardType::Creature,
            ManaColor::Green,
        );
        advisor.abilities.push(activated(
            ELVES,
            "entered",
            tap_counter_test_price(1),
            ActivationResult::Stack,
            vec![Operation::PlaceCountersThenFollowup {
                followup: CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            }],
        ));
        let mut creature = card(ISAMARU, "Newcomer", CardType::Creature, ManaColor::White);
        creature.mana_cost = Some(fixed_cost(0));
        let mut fixtures = vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Battlefield),
            fixture_card(PLAINS, A, Zone::Library),
        ];
        fixtures.extend((0..count).map(|_| fixture_card(ISAMARU, A, Zone::Hand)));
        let mut game = v6_game(
            vec![
                advisor,
                creature,
                card(PLAINS, "Plains", CardType::Land, ManaColor::White),
            ],
            fixtures,
        );
        let source = stable_object(&game, ELVES);
        for _ in 0..count {
            let cast = command(
                &game,
                A,
                |action| matches!(action, Action::Cast { .. }),
                vec![],
            );
            game.submit(&cast).unwrap();
            pass(&mut game, A);
            pass(&mut game, B);
        }
        let use_ability = command(
            &game,
            A,
            |action| matches!(action,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&use_ability).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut restored, A);
        pass(&mut restored, B);
        assert_eq!(snapshot(&game), snapshot(&restored));
        assert_eq!(
            game.state.objects_in(A, Zone::Hand).len(),
            usize::from(count == 2)
        );
        assert_eq!(game.state.counter_count(source, "+1/+1").unwrap(), 0);
        assert!(
            game.state
                .cards()
                .filter(|card| card.definition == ISAMARU)
                .all(|card| game.state.counter_count(card.reference(), "+1/+1").unwrap() == 1)
        );
    }
}

#[test]
fn zero_loyalty_flying_uses_the_counter_cohort_and_activating_controllers_turn() {
    use crate::game::artifacts::{Keyword, instruction::CounterSetFollowup};
    let mut enchantment = card(
        BOLT,
        "Captured flying fixture",
        CardType::Planeswalker,
        ManaColor::White,
    );
    let mut price = tap_counter_test_price(0);
    price.tap_source = false;
    price.loyalty_delta = Some(0);
    let mut ability = activated(
        BOLT,
        "wing",
        price,
        ActivationResult::Stack,
        vec![Operation::PlaceCountersThenFollowup {
            followup: CounterSetFollowup::FlyingUntilNextTurn,
        }],
    );
    let AbilityKind::Activated { activation } = &mut ability.kind else {
        unreachable!()
    };
    activation.timing = ActivationTiming::Sorcery;
    enchantment.abilities.push(ability);
    let catalog = Arc::new(
        crate::game::artifacts::fixture_catalog_v6(vec![
            enchantment,
            card(
                ISAMARU,
                "Cohort member",
                CardType::Creature,
                ManaColor::White,
            ),
            card(
                ELVES,
                "Opponent creature",
                CardType::Creature,
                ManaColor::Green,
            ),
            card(PLAINS, "Plains", CardType::Land, ManaColor::White),
        ])
        .unwrap(),
    );
    let mut state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "flying-cohort".into(),
            seed: 950,
            first_player: A,
            config: GameConfig::default(),
            players: [A, B]
                .map(|seat| FixturePlayer {
                    label: format!("Pilot {}", seat.0),
                    life: 40,
                })
                .to_vec(),
            cards: vec![
                fixture_card(BOLT, A, Zone::Battlefield),
                fixture_card(ISAMARU, A, Zone::Battlefield),
                fixture_card(ELVES, B, Zone::Battlefield),
                fixture_card(PLAINS, A, Zone::Library),
                fixture_card(PLAINS, B, Zone::Library),
            ],
        },
    )
    .unwrap();
    let source = state
        .cards()
        .find(|card| card.definition == BOLT)
        .unwrap()
        .reference();
    state.add_counters(source, "loyalty", 4).unwrap();
    let mut game =
        Game::initialize(catalog, state, crate::game::scheduler::initialize_fixture).unwrap();
    let member = stable_object(&game, ISAMARU);
    let opponent = stable_object(&game, ELVES);
    let activation_command = command(
        &game,
        A,
        |action| matches!(action,Action::Activate { source: object, .. } if *object == source),
        vec![],
    );
    game.submit(&activation_command).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    pass(&mut restored, A);
    pass(&mut restored, B);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.counter_count(member, "+1/+1").unwrap(), 1);
    assert_eq!(game.state.counter_count(opponent, "+1/+1").unwrap(), 0);
    assert!(
        current_characteristics(&game.state, &game.catalog, member)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    assert!(
        !current_characteristics(&game.state, &game.catalog, opponent)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
    let starting_turns = game.state.player(A).unwrap().turns_begun;
    let mut witnessed_opponent_turn = false;
    for _ in 0..64 {
        if game.state.player(A).unwrap().turns_begun > starting_turns {
            break;
        }
        if game.state.active_player() == B {
            witnessed_opponent_turn = true;
            assert!(
                current_characteristics(&game.state, &game.catalog, member)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::Flying)
            );
        }
        let actor = game.decision_owner().unwrap();
        let next = command(
            &game,
            actor,
            |action| matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),
            vec![],
        );
        game.submit(&next).unwrap();
    }
    assert!(witnessed_opponent_turn && game.state.player(A).unwrap().turns_begun > starting_turns);
    assert!(
        !current_characteristics(&game.state, &game.catalog, member)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Flying)
    );
}

#[test]
fn counted_monstrosity_reads_live_creature_counters_and_designates_at_zero() {
    use crate::game::artifacts::CounterKind;
    for amount in [0, 2] {
        let mut source = card(
            ELVES,
            "Counted monstrosity fixture",
            CardType::Creature,
            ManaColor::Green,
        );
        let mut price = tap_counter_test_price(3);
        price.tap_source = false;
        price.mana.colored[ManaColor::Green.index()] = 2;
        source.abilities.push(activated(
            ELVES,
            "grow",
            price,
            ActivationResult::Stack,
            vec![Operation::MonstrosityFromControlledCreatureCounters],
        ));
        let mut fixtures = vec![
            fixture_card(ELVES, A, Zone::Battlefield),
            fixture_card(ISAMARU, A, Zone::Battlefield),
            fixture_card(BOLT, B, Zone::Battlefield),
        ];
        fixtures.extend((0..10).map(|_| fixture_card(FOREST, A, Zone::Battlefield)));
        let mut game = v6_game(
            vec![
                source,
                card(
                    ISAMARU,
                    "Controlled creature",
                    CardType::Creature,
                    ManaColor::White,
                ),
                card(
                    BOLT,
                    "Uncontrolled creature",
                    CardType::Creature,
                    ManaColor::Red,
                ),
                card(FOREST, "Forest", CardType::Land, ManaColor::Green),
            ],
            fixtures,
        );
        let controlled = stable_object(&game, ISAMARU);
        let opponent = stable_object(&game, BOLT);
        for (object, count) in [(controlled, amount), (opponent, 3)] {
            if count == 0 {
                continue;
            }
            let prepared = events::prepare_resolved_counters_with_actor(
                &game.state,
                vec![events::ResolvedCounterLeg {
                    object,
                    counter: CounterKind::Charge,
                    direction: events::CounterDirection::Place,
                    amount: count,
                    cause: None,
                }],
                Some(A),
            )
            .unwrap();
            events::commit_counters_with_catalog(&mut game.state, &game.catalog, prepared).unwrap();
        }
        let source = stable_object(&game, ELVES);
        let use_ability = command(
            &game,
            A,
            |a| matches!(a,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&use_ability).unwrap();
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut replay, A);
        pass(&mut replay, B);
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert!(game.state.is_monstrous(source));
        assert_eq!(
            game.state
                .counter_kind_count(source, CounterKind::PlusOnePlusOne)
                .unwrap(),
            amount
        );
        let again = command(
            &game,
            A,
            |a| matches!(a,Action::Activate { source: object, .. } if *object == source),
            vec![],
        );
        game.submit(&again).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        assert_eq!(
            game.state
                .counter_kind_count(source, CounterKind::PlusOnePlusOne)
                .unwrap(),
            amount
        );
    }
}
