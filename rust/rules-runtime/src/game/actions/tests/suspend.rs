#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::artifacts::TriggerEvent;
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
    if tax_amount > 0 {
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
    }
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
fn selected_time_counter_price_offers_owned_suspended_card_and_replays_payment() {
    use crate::game::artifacts::cost::{CostSpec, ObjectCost};
    use crate::game::artifacts::selected_cost::SourceRelation;

    let mut source = card(BOLT, "Time counter price", CardType::Artifact, ManaColor::Red);
    let mut activation = mana_activation(BOLT, ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]));
    if let AbilityKind::Activated { activation: spec } = &mut activation.kind {
        spec.cost.tap_source = false;
        spec.result = ActivationResult::Stack;
    }
    activation.instructions = vec![Operation::GainLife { amount: 1 }];
    activation.costs = Some(CostSpec {
        objects: vec![ObjectCost::RemoveCounter {
            counter: Some(CounterKind::Time), amount: 1, distributed: false,
            allowed_counters: vec![], include_suspended_exile: true,
            source_relation: SourceRelation::Eligible, predicate: None,
        }],
        ..Default::default()
    });
    source.abilities.push(activation);
    let mut game = fixture_with_extra(false, 1, Some(source));
    let (_, suspended) = exile_from_hand(&mut game);
    let source = stable_object(&game, BOLT);
    let source = game.state.move_object(source, Zone::Battlefield, Some(A)).unwrap();
    let own = game.state.cards().find(|card| card.definition == MOUNTAIN
        && card.zone == Zone::Battlefield && card.controller == A).unwrap().reference();
    let other = stable_object(&game, TAX);
    game.state.add_counters(own, "time", 1).unwrap();
    game.state.add_counters(other, "time", 1).unwrap();
    let ordinary_exile = game.state.cards().find(|card| card.zone == Zone::Exile
        && card.reference() != suspended).unwrap().reference();
    assert_eq!(game.state.counter_kind_count(ordinary_exile, CounterKind::Time), Ok(0));

    let activates_source = |action: &Action| matches!(action,
        Action::Activate { source: exact, .. } if *exact == source);
    let view = decision(&game, A);
    let offer = view.offers.iter().find(|offer| activates_source(&offer.action)).unwrap();
    let payment = offer.choices.iter().find(|slot| slot.id == "cost_0").unwrap();
    assert_eq!((payment.min, payment.max), (1, 1));
    assert_eq!(payment.options.len(), 2);
    assert!(payment.options.contains(&ChoiceValue::CostObject { object: own }));
    assert!(payment.options.contains(&ChoiceValue::CostObject { object: suspended }));

    let submit = |game: &Game, object| command(game, A,
        activates_source,
        vec![choice("cost_0", vec![ChoiceValue::CostObject { object }])]);
    let before = snapshot(&game);
    for wrong in [other, ordinary_exile] {
        let invalid = submit(&game, wrong);
        assert!(game.submit(&invalid).is_err());
        assert_eq!(snapshot(&game), before);
    }
    for valid in [own, suspended] {
        let mut original = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let command = submit(&original, valid);
        let result = original.submit(&command).unwrap();
        assert_eq!(result.events, restored.submit(&command).unwrap().events);
        assert!(result.events.iter().any(|event| matches!(&event.kind,
            EventKind::CounterRemoved { subject, counter, amount: 1, payment: Some(cause), .. }
                if *subject == valid && counter == "time" && cause.payer == A)));
        assert_eq!(snapshot(&original), snapshot(&restored));
        assert_eq!(original.state.counter_kind_count(valid, CounterKind::Time), Ok(0));
        assert_eq!(original.state.counter_kind_count(other, CounterKind::Time), Ok(1));
        let stack = crate::game::scheduler::stack(&original.state);
        assert!(stack.iter().any(|entry|
            entry.object.kind == StackKind::ActivatedAbility && entry.object.source == Some(source)));
        assert_eq!(stack.iter().any(|entry| entry.object.kind == StackKind::TriggeredAbility
            && entry.object.source == Some(suspended)), valid == suspended);
        let resumed = Game::restore(Arc::clone(&original.catalog), original.snapshot()).unwrap();
        assert_eq!(snapshot(&original), snapshot(&resumed));
    }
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
fn time_travel_commands_restore_public_choices_and_release_only_the_suspended_card() {
    let mut travel = card(BOLT, "Time travel", CardType::Instant, ManaColor::Blue);
    travel.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    travel.abilities[0].instructions = vec![Operation::TimeTravel];
    let mut game = fixture_with_extra(false, 1, Some(travel));
    let (_, suspended) = exile_from_hand(&mut game);
    let own = game.state.cards().find(|card| card.definition == MOUNTAIN
        && card.controller == A && card.zone == Zone::Battlefield).unwrap().reference();
    let other = stable_object(&game, TAX);
    game.state.add_counters(own, "time", 2).unwrap();
    game.state.add_counters(other, "time", 1).unwrap();
    let source = stable_object(&game, BOLT);
    let cast = command(&game, A,
        |action| matches!(action, Action::Cast { source: exact, .. } if *exact == source), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let choose = |game: &Game, add, remove| command(game, A,
        |action| *action == Action::Choose,
        vec![choice("time_travel_add", vec![ChoiceValue::CostObject { object: add }]),
            choice("time_travel_remove", vec![ChoiceValue::CostObject { object: remove }])]);
    let original = snapshot(&game);
    let bad = choose(&game, own, own);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), original);
    let bad = choose(&game, other, suspended);
    assert!(game.submit(&bad).is_err());
    assert_eq!(snapshot(&game), original);

    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let reply = choose(&game, own, suspended);
    assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.counter_kind_count(own, CounterKind::Time), Ok(3));
    assert_eq!(game.state.counter_kind_count(other, CounterKind::Time), Ok(1));
    assert_eq!(game.state.counter_kind_count(suspended, CounterKind::Time), Ok(0));
    let [trigger] = crate::game::scheduler::stack(&game.state) else { panic!("one suspend trigger"); };
    assert_eq!(trigger.object.kind, StackKind::TriggeredAbility);
    assert_eq!(trigger.object.source, Some(suspended));
}

#[test]
fn tapped_time_counter_artifact_adds_only_its_live_colorless_mana_after_restore() {
    use crate::game::artifacts::activation::ScalarManaAmount;
    use crate::game::artifacts::EntryRule;
    use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};

    let mut hearth = card(BOLT, "Time counter artifact", CardType::Artifact, ManaColor::Colorless);
    hearth.mana_cost = Some(fixed_cost(0));
    for (suffix, rule) in [
        ("tapped", EntryRule::Tapped),
        ("counter", EntryRule::Counters { counter: CounterKind::Time, amount: 1 }),
    ] {
        hearth.abilities.push(fixture_ability(
            format!("{BOLT}:entry:{suffix}"), AbilityKind::Entry { rule }, vec![], vec![],
        ));
    }
    let mana = mana_activation(BOLT, ManaOutput::Scalar {
        amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
            domain: QueryDomain::SourceCounter { counter: CounterKind::Time },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }},
        domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
        per_unit: 1,
    });
    let mana_id = mana.id.clone();
    hearth.abilities.push(mana);
    let mut game = fixture_with_extra(false, 0, Some(hearth));
    let hand = stable_object(&game, BOLT);
    let cast = command(&game, A, |action| matches!(action,
        Action::Cast { source, .. } if *source == hand), vec![]);
    game.submit(&cast).unwrap();
    pass(&mut game, A);
    pass(&mut game, B);
    let source = stable_object(&game, BOLT);
    assert_ne!(source, hand);
    assert!(game.state.card(source.id).unwrap().tapped);
    assert_eq!(game.state.counter_kind_count(source, CounterKind::Time).unwrap(), 1);
    let is_mana = |action: &Action| matches!(action,
        Action::Activate { source: exact, ability } if *exact == source && *ability == mana_id);
    assert!(!game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers.iter()
        .any(|offer| is_mana(&offer.action)));

    game.state.set_tapped(source, false).unwrap();
    game.state.add_counters(source, "time", 2).unwrap();
    let decoy = stable_object(&game, TAX);
    game.state.add_counters(decoy, "time", 7).unwrap();
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let activate = command(&game, A, is_mana, vec![]);
    let mut forged = activate.clone();
    forged.pilot = B;
    reject_unchanged(&mut game, &forged, ErrorCode::ForeignPilot);
    assert_eq!(game.submit(&activate).unwrap().events, restored.submit(&activate).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert_eq!(game.state.player(A).unwrap().mana[ManaColor::Colorless.index()], 3);
    assert_eq!(game.state.counter_kind_count(source, CounterKind::Time).unwrap(), 3);
    assert!(game.state.card(source.id).unwrap().tapped);
}

#[test]
fn global_time_counter_modes_apply_to_both_players_without_targeting() {
    use crate::game::artifacts::{ModeDefinition, cost::ModeId};
    // Printed clause order is remove then add. Native mode IDs are zero-based.
    let modes = [(ModeId(0), false), (ModeId(1), true)];
    for (selected, add) in modes {
        let mut moments = card(BOLT, "Time counter modes", CardType::Instant, ManaColor::Blue);
        moments.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        moments.abilities[0].mode_count = Some(1);
        moments.abilities[0].modes = modes.into_iter().map(|(id, add)| ModeDefinition {
            id, targets: vec![],
            instructions: vec![Operation::AdjustTimeCountersAcrossZones { add, amount: 2 }],
            target_groups: vec![], distinct_this_turn: false,
        }).collect();
        let mut game = fixture_with_extra(false, 1, Some(moments));
        let (_, suspended) = exile_from_hand(&mut game);
        let own_lands: Vec<_> = game.state.cards().filter(|card| card.definition == MOUNTAIN
            && card.controller == A && card.zone == Zone::Battlefield).map(|card| card.reference()).collect();
        let [own, untouched] = own_lands.as_slice() else { panic!("expected the two fixture lands"); };
        let other = stable_object(&game,TAX);
        game.state.add_counters(*own,"time",2).unwrap();
        game.state.add_counters(other,"time",3).unwrap();
        let spell = stable_object(&game,BOLT);
        let cast_spell = |action: &Action|
            matches!(action, Action::Cast { source, .. } if *source == spell);
        let choice_for = |id: ModeId| ChoiceValue::Option { id: format!("mode_{}", id.0) };
        let view = decision(&game, A);
        let offered = view.offers.iter().find(|offer| cast_spell(&offer.action)).unwrap();
        let mode_slot = offered.choices.iter().find(|slot| slot.id == "mode").unwrap();
        assert!(!offered.choices.iter().flat_map(|slot| &slot.options)
            .any(|option| matches!(option, ChoiceValue::Target { .. })));
        assert_eq!((mode_slot.min, mode_slot.max), (1, 1));
        assert_eq!(mode_slot.options, modes.map(|(id, _)| choice_for(id)));
        let cast = command(&game, A, cast_spell, vec![choice("mode", vec![choice_for(selected)])]);
        game.submit(&cast).unwrap();
        pass(&mut game,A);
        pass(&mut game,B);
        assert_eq!(game.state.counter_kind_count(*own,CounterKind::Time), Ok(if add {4} else {0}));
        assert_eq!(game.state.counter_kind_count(other,CounterKind::Time), Ok(if add {5} else {1}));
        assert_eq!(game.state.counter_kind_count(*untouched,CounterKind::Time), Ok(0));
        assert_eq!(game.state.counter_kind_count(suspended,CounterKind::Time), Ok(if add {3} else {0}));
        assert_eq!(crate::game::scheduler::stack(&game.state).iter().any(|entry|
            entry.object.source == Some(suspended) && entry.object.kind == StackKind::TriggeredAbility), !add);
    }
}

#[test]
fn owner_time_counter_surveillance_requires_the_actual_removing_player() {
    use crate::game::artifacts::LibraryInstruction;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

    // Use the admitted hand-Suspend spell form for the exile trigger and counter lifecycle.
    let mut source = card(SPELL, "Exile counter observer", CardType::Sorcery, ManaColor::Red);
    source.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
    source.abilities.push(fixture_ability(
        format!("{SPELL}:suspend"),
        AbilityKind::CastPermission { permission: CastPermission::Suspend {
            mana: ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] }, time_counters: 3,
        }},
        vec![], vec![],
    ));
    let watch = format!("{SPELL}:watch");
    source.abilities.push(fixture_ability(
        watch.clone(),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Exile,
            timing: Timing::CounterRemoved {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Exile], ..Default::default() },
                counter: Some("time".into()), last_only: false, exile_source: true, owner_only: true,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })},
        vec![], vec![Operation::Library { instruction: LibraryInstruction::Surveil { count: 1 } }],
    ));
    let mut remove = card(BOLT, "Public time removal", CardType::Instant, ManaColor::Blue);
    remove.mana_cost = Some(fixed_cost(0));
    for remover in [A, B] {
        let mut remove = remove.clone();
        if remover == A {
            remove.abilities[0].instructions = vec![Operation::TimeTravel];
        } else {
            remove.abilities[0].targets = vec![TargetRequirement::PermanentOrSuspended {
                battlefield: crate::game::artifacts::action_targets::SuspendedBattlefieldBranch::AnyPermanent,
            }];
            remove.abilities[0].instructions = vec![Operation::RemoveCounters {
                target: Some(0), kind: CounterKind::Time, count: 2,
            }];
        }
        let mut cards = vec![fixture_card(SPELL, A, Zone::Hand), fixture_card(BOLT, remover, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield)];
        cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Library)));
        let mut game = v6_game(vec![source.clone(), remove.clone(),
            card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
        let suspend = command(&game, A,
            |action| matches!(action, Action::ExileForLater { designation: ExileForLaterKind::Suspend, .. }),
            vec![]);
        game.submit(&suspend).unwrap();
        let exile = stable_object(&game, SPELL);
        assert_eq!(game.state.counter_kind_count(exile, CounterKind::Time), Ok(3));
        let targets = if remover == B {
            pass(&mut game, A);
            vec![target(Target::Object { object: exile })]
        } else {
            vec![]
        };
        let cast = command(&game, remover, |action| matches!(action, Action::Cast { .. }), targets);
        game.submit(&cast).unwrap();
        pass(&mut game, remover);
        pass(&mut game, if remover == A { B } else { A });
        if remover == A {
            let travel = command(&game, A, |action| matches!(action, Action::Choose), vec![
                choice("time_travel_remove", vec![ChoiceValue::CostObject { object: exile }]),
            ]);
            game.submit(&travel).unwrap();
        }
        let removed = if remover == A { 1 } else { 2 };
        assert_eq!(game.state.counter_kind_count(exile, CounterKind::Time), Ok(3 - removed));
        assert!(crate::game::events::journal(&game.state).iter().any(|row|
            matches!(&row.kind, EventKind::CounterRemoved {
                subject, counter, amount, actor: Some(actor), ..
            } if *subject == exile && counter == "time" && *amount == removed && *actor == remover)));
        let stack = crate::game::scheduler::stack(&game.state);
        if remover == B {
            assert!(stack.is_empty());
            continue;
        }
        assert_eq!(stack.len(), 1);
        assert_eq!(stack[0].object.program.ability.as_deref(), Some(watch.as_str()));
        let mut replay = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        pass(&mut game, A);
        pass(&mut game, B);
        pass(&mut replay, A);
        pass(&mut replay, B);
        let top = game.state.top_of_library(A).unwrap();
        let choose = command(&game, A, |action| matches!(action, Action::Choose), vec![
            choice("surveil_top", vec![]),
            choice("surveil_graveyard", vec![ChoiceValue::Target { target: Target::Object { object: top } }]),
        ]);
        let foreign = Command { pilot: B, ..choose.clone() };
        reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
        assert_eq!(game.submit(&choose).unwrap().events, replay.submit(&choose).unwrap().events);
        assert_eq!(snapshot(&game), snapshot(&replay));
        assert_eq!(game.state.card(top.id).unwrap().zone, Zone::Graveyard);
    }
}

#[test]
fn creature_suspend_pays_exile_casts_from_the_last_counter_and_keeps_only_original_haste() {
    use crate::game::artifacts::{Keyword, LibraryInstruction};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
    use crate::game::layers::Duration;

    const CONTROL: &str = "46000000-0000-0000-0000-000000000094";
    let mut watcher = card(SPELL, "Creature Suspend observer", CardType::Creature, ManaColor::Red);
    watcher.abilities.push(fixture_ability(format!("{SPELL}:suspend"),
        AbilityKind::CastPermission { permission: CastPermission::Suspend {
            mana: ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] },
            time_counters: 1,
        } }, vec![], vec![]));
    watcher.abilities.push(fixture_ability(format!("{SPELL}:surveil"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Exile,
            timing: Timing::CounterRemoved {
                owner_only: true, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Exile], ..Default::default() },
                counter: Some("time".into()), last_only: false, exile_source: true,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })}, vec![], vec![Operation::Library { instruction: LibraryInstruction::Surveil { count: 1 } }]));
    let mut control = card(CONTROL, "One-turn control", CardType::Instant, ManaColor::Blue);
    control.mana_cost = Some(fixed_cost(0));
    control.abilities[0].targets = vec![TargetRequirement::Creature];
    control.abilities[0].instructions = vec![Operation::GainControl {
        target: 0, duration: Duration::UntilEndOfTurn, source_bound: false,
    }];
    let mut bounce = card(BOLT, "Ordinary bounce", CardType::Instant, ManaColor::Blue);
    bounce.mana_cost = Some(fixed_cost(0));
    bounce.abilities[0].targets = vec![TargetRequirement::Creature];
    bounce.abilities[0].instructions = vec![Operation::ReturnToHand { target: 0 }];

    let mut cards = vec![fixture_card(SPELL, A, Zone::Hand), fixture_card(SPELL, A, Zone::Exile),
        fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(CONTROL, B, Zone::Hand),
        fixture_card(BOLT, B, Zone::Hand)];
    for seat in [A, B] {
        cards.extend((0..6).map(|_| fixture_card(MOUNTAIN, seat, Zone::Library)));
    }
    let mut game = v6_game(vec![watcher, control, bounce,
        card(MOUNTAIN, "Mountain", CardType::Land, ManaColor::Red)], cards);
    let ordinary = game.state.card(game.state.objects_in(A, Zone::Exile)[0]).unwrap().reference();
    let land = game.state.card(game.state.objects_in(A, Zone::Battlefield)[0]).unwrap().reference();
    let (_, suspended) = exile_from_hand(&mut game);
    assert!(game.state.object(land).unwrap().tapped);
    assert!(!game.state.has_live_suspended(A, ordinary));

    let is_suspend_cast = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == suspended);
    let mut ordered = false;
    let mut surveilled = false;
    for _ in 0..160 {
        let actor = game.decision_owner().unwrap();
        let view = decision(&game, actor);
        if view.offers.iter().any(|offer| is_suspend_cast(&offer.action)) {
            break;
        }
        let choices: Vec<ChoiceInput> = if let Some(slot) = view.offers.iter()
            .flat_map(|offer| &offer.choices).find(|slot| slot.id == "trigger_order")
        {
            ordered = true;
            let watch = crate::game::events::journal(&game.state).iter().find_map(|row| {
                match &row.kind {
                    EventKind::TriggerDiscovered { occurrence }
                        if occurrence.source == Some(suspended) && occurrence.ability.ends_with(":surveil") =>
                        Some(format!("trigger:{}", occurrence.id.0)),
                    _ => None,
                }
            }).unwrap();
            let mut choices = slot.options.clone();
            // The scheduler places the last selected trigger on top.
            choices.sort_by_key(|value| matches!(value, ChoiceValue::Option { id } if id == &watch));
            vec![choice("trigger_order", choices)]
        } else if view.offers.iter().any(|offer| offer.choices.iter().any(|slot| slot.id == "surveil_top")) {
            surveilled = true;
            let top = game.state.top_of_library(A).unwrap();
            vec![choice("surveil_top", vec![ChoiceValue::Target { target: Target::Object { object: top } }]),
                choice("surveil_graveyard", vec![])]
        } else {
            vec![]
        };
        let order = command(&game, actor, |action| {
            if choices.is_empty() {
                matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers)
            } else {
                *action == Action::Choose
            }
        }, choices.clone());
        game.submit(&order).unwrap();
    }
    assert!(ordered);
    assert_eq!(game.state.counter_kind_count(suspended, CounterKind::Time), Ok(0));
    let open = decision(&game, A);
    assert!(!open.offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == ordinary)));
    let cast = command(&game, A, is_suspend_cast, vec![]);
    let foreign = Command { pilot: B, ..cast.clone() };
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    let mut restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    let transition = game.submit(&cast).unwrap();
    assert_eq!(transition.events, restored.submit(&cast).unwrap().events);
    assert_eq!(snapshot(&game), snapshot(&restored));
    assert!(transition.events.iter().any(|event| matches!(event.kind,
        EventKind::SpellCast { origin: Zone::Exile, spent: [0, 0, 0, 0, 0, 0], .. })));
    let stack_form = game.state.card(suspended.id).unwrap().reference();
    let has_haste = |game: &Game, object| current_characteristics(&game.state, &game.catalog, object)
        .unwrap().unwrap().keywords.contains(&Keyword::Haste);
    assert!(has_haste(&game, stack_form));
    let restored = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert!(has_haste(&restored, stack_form));
    let mut forged = serde_json::to_value(game.snapshot()).unwrap();
    let haste = forged["state"]["continuous_effects"].as_array_mut().unwrap().iter_mut()
        .find(|effect| !effect["duration"]["until_suspend_control_changes"].is_null()).unwrap();
    haste["duration"]["until_suspend_control_changes"]["receipt"] = serde_json::json!(0);
    assert!(Game::restore(Arc::clone(&game.catalog), serde_json::from_value(forged).unwrap()).is_err());
    for _ in 0..16 {
        if game.state.card(suspended.id).unwrap().zone != Zone::Stack {
            break;
        }
        let actor = game.decision_owner().unwrap();
        if decision(&game, actor).offers.iter().any(|offer|
            offer.choices.iter().any(|slot| slot.id == "surveil_top"))
        {
            surveilled = true;
            let top = game.state.top_of_library(A).unwrap();
            let choose = command(&game, A, |action| *action == Action::Choose, vec![
                choice("surveil_top", vec![ChoiceValue::Target { target: Target::Object { object: top } }]),
                choice("surveil_graveyard", vec![]),
            ]);
            game.submit(&choose).unwrap();
        } else {
            pass(&mut game, actor);
        }
    }
    assert!(surveilled);
    let permanent = game.state.card(suspended.id).unwrap().reference();
    assert_eq!(game.state.object(permanent).unwrap().zone, Zone::Battlefield);
    assert!(has_haste(&game, permanent));
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    assert!(has_haste(&game, permanent));

    let mut attacks = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    advance_until(&mut attacks, |game| game.decision_owner() == Some(A)
        && decision(game, A).offers.iter().any(|offer| offer.action == Action::DeclareAttackers));
    let attack = command(&attacks, A, |action| *action == Action::DeclareAttackers, vec![
        choice(&crate::game::combat::declaration_slot_id(permanent),
            vec![ChoiceValue::Target { target: Target::Player { seat: B } }]),
    ]);
    attacks.submit(&attack).unwrap();
    assert!(attacks.state.object(permanent).unwrap().tapped);

    let cast_at = |game: &Game, actor, id| {
        let source = stable_object(game, id);
        command(game, actor, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
            vec![target(Target::Object { object: permanent })])
    };
    pass(&mut game, A);
    let steal = cast_at(&game, B, CONTROL);
    game.submit(&steal).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert_eq!(game.state.object(permanent).unwrap().controller, B);
    assert!(!has_haste(&game, permanent));
    advance_until(&mut game, |game| game.state.object(permanent).unwrap().controller == A);
    assert!(!has_haste(&game, permanent));
    let before = game.snapshot();
    game = Game::restore(Arc::clone(&game.catalog), before).unwrap();
    assert!(!has_haste(&game, permanent));

    advance_until(&mut game, |game| game.decision_owner() == Some(B)
        && decision(game, B).offers.iter().any(|offer| matches!(offer.action, Action::Cast { source, .. }
            if source == stable_object(game, BOLT))));
    let leave = cast_at(&game, B, BOLT);
    game.submit(&leave).unwrap();
    pass(&mut game, B);
    pass(&mut game, A);
    assert!(game.state.object(permanent).is_err());
    let returned = game.state.card(suspended.id).unwrap().reference();
    assert_eq!(game.state.object(returned).unwrap().zone, Zone::Hand);
    assert!(!has_haste(&game, returned));
    game = Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    // The same card cast normally gets a new incarnation and no Suspend grant.
    let normal = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == returned);
    advance_until(&mut game, |game| game.decision_owner() == Some(A)
        && decision(game, A).offers.iter().any(|offer| normal(&offer.action)));
    let cast = command(&game, A, normal, vec![]);
    game.submit(&cast).unwrap();
    assert!(!has_haste(&game, game.state.card(returned.id).unwrap().reference()));
    pass(&mut game, A);
    pass(&mut game, B);
    let ordinary_arrival = game.state.card(returned.id).unwrap().reference();
    assert_eq!(game.state.object(ordinary_arrival).unwrap().zone, Zone::Battlefield);
    assert!(!has_haste(&game, ordinary_arrival));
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
