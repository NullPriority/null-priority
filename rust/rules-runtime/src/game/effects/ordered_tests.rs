//! Real V4 commands for ordered target and departure effects.

#[allow(unused_imports)] use crate::game::ext_prelude::*;
use super::stateful_tests::{
    A, B, cast, command, fixture_card, game, named_option, object, pass, pass_round, rejected, tap,
    target,
};
use crate::game::Game;
use crate::game::artifacts::{Catalog, quantity::EffectiveStat};
use crate::game::events::{self, EventKind, QuantityDemand};
use crate::game::state::Zone;
use crate::game::wire::{Action, ErrorCode, Target, Viewer};
use std::sync::Arc;

fn pack() -> Arc<Catalog> {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("set the audited V4 compiled pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires real Swords to Plowshares and Giant Growth in NP_NATIVE_GAME_PACK_V4"]
fn real_exile_gain_reads_the_departed_affected_controller_and_current_power() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Plains", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Swords to Plowshares", A, A, Zone::Hand),
            fixture_card(&catalog, "Forest", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Giant Growth", B, B, Zone::Hand),
            fixture_card(&catalog, "Grizzly Bears", A, B, Zone::Battlefield),
        ],
    );
    let white = object(&game, &catalog, A, Zone::Battlefield, "Plains");
    let green = object(&game, &catalog, B, Zone::Battlefield, "Forest");
    let bears = object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears");
    let victim = Some(Target::Object { object: bears });
    let removal = object(&game, &catalog, A, Zone::Hand, "Swords to Plowshares");
    let boost = object(&game, &catalog, B, Zone::Hand, "Giant Growth");
    tap(&mut game, A, white);
    cast(&mut game, A, removal, victim);
    pass(&mut game);
    tap(&mut game, B, green);
    cast(&mut game, B, boost, victim);
    pass_round(&mut game);
    let transition = pass_round(&mut game);
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert_eq!(game.state.player(B).unwrap().life, 45);
    let exile = game.state.card(bears.id).unwrap();
    assert_eq!(exile.zone, Zone::Exile);
    assert_eq!(exile.owner, A);
    assert_ne!(exile.reference(), bears);
    let departure = events::departure(&game.state, bears).unwrap();
    assert_eq!(departure.before.controller, B);
    assert_eq!(
        departure
            .quantity(&QuantityDemand::SourceStat(EffectiveStat::Power))
            .unwrap()
            .value,
        Some(5)
    );
    assert!(transition.events.iter().any(|event| matches!(
        event.kind,
        EventKind::LifeGained {
            seat: B,
            amount: 5,
            ..
        }
    )));
}

#[test]
#[ignore = "requires real Reclamation Sage in NP_NATIVE_GAME_PACK_V4"]
fn real_targeted_may_destruction_holds_and_restores_both_outcomes() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Forest", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Plains", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Reclamation Sage", A, A, Zone::Hand),
            fixture_card(&catalog, "Sol Ring", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Grizzly Bears", B, B, Zone::Battlefield),
        ],
    );
    for name in ["Forest", "Mountain", "Plains"] {
        let mana = object(&game, &catalog, A, Zone::Battlefield, name);
        tap(&mut game, A, mana);
    }
    let sage = object(&game, &catalog, A, Zone::Hand, "Reclamation Sage");
    let ring = object(&game, &catalog, B, Zone::Battlefield, "Sol Ring");
    let bears = object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears");
    cast(&mut game, A, sage, None);
    pass_round(&mut game);
    let choose_target = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
    let wrong_target = command(
        &game,
        A,
        choose_target,
        target(Target::Object { object: bears }),
    );
    assert_eq!(
        rejected(&mut game, &wrong_target).code,
        ErrorCode::InvalidSelection
    );
    let bound = command(
        &game,
        A,
        choose_target,
        target(Target::Object { object: ring }),
    );
    game.submit(&bound).unwrap();
    pass_round(&mut game);
    assert_eq!(game.state.object(ring).unwrap().zone, Zone::Battlefield);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let saved = game.snapshot();
    for (choice, destination) in [("apply", Zone::Graveyard), ("decline", Zone::Battlefield)] {
        let mut replay = Game::restore(catalog.clone(), saved.clone()).unwrap();
        let decide = |action: &Action| *action == Action::Choose;
        let bad = command(&replay, A, decide, named_option("optional_effect", "other"));
        assert_eq!(
            rejected(&mut replay, &bad).code,
            ErrorCode::InvalidSelection
        );
        let valid = command(&replay, A, decide, named_option("optional_effect", choice));
        replay.submit(&valid).unwrap();
        assert_eq!(replay.state.card(ring.id).unwrap().zone, destination);
        assert_eq!(rejected(&mut replay, &valid).code, ErrorCode::StaleRevision);
        assert_eq!(replay.state.object(bears).unwrap().zone, Zone::Battlefield);
    }
}

#[test]
#[ignore = "requires real Into the Roil and Loran's Escape in NP_NATIVE_GAME_PACK_V4"]
fn real_kicked_bounce_draws_only_for_paid_kicker_and_a_legal_target() {
    let catalog = pack();
    for (kicked, responds) in [(false, false), (true, false), (true, true)] {
        let mut game = game(
            &catalog,
            2,
            vec![
                fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
                fixture_card(&catalog, "Island", A, A, Zone::Battlefield),
                fixture_card(&catalog, "Forest", A, A, Zone::Battlefield),
                fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
                fixture_card(&catalog, "Grizzly Bears", A, A, Zone::Library),
                fixture_card(&catalog, "Into the Roil", A, A, Zone::Hand),
                fixture_card(&catalog, "Sol Ring", B, B, Zone::Battlefield),
                fixture_card(&catalog, "Plains", B, B, Zone::Battlefield),
                fixture_card(&catalog, "Loran's Escape", B, B, Zone::Hand),
            ],
        );
        let preexisting: Vec<_> = game
            .state
            .objects_in(A, Zone::Battlefield)
            .iter()
            .map(|id| game.state.card(*id).unwrap().reference())
            .collect();
        for source in preexisting {
            tap(&mut game, A, source);
        }
        let ring = object(&game, &catalog, B, Zone::Battlefield, "Sol Ring");
        let protection = object(&game, &catalog, B, Zone::Hand, "Loran's Escape");
        let white = object(&game, &catalog, B, Zone::Battlefield, "Plains");
        let blue_spell = object(&game, &catalog, A, Zone::Hand, "Into the Roil");
        let chooses = |action: &Action| matches!(action, Action::Cast { source, .. } if *source == blue_spell);
        let bad = command(&game, A, chooses, target(Target::Object { object: white }));
        assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
        let mut selection = target(Target::Object { object: ring });
        if kicked {
            selection
                .choices
                .extend(named_option("kicker", "pay").choices);
        }
        let action = command(&game, A, chooses, selection);
        game.submit(&action).unwrap();
        if responds {
            pass(&mut game);
            tap(&mut game, B, white);
            cast(
                &mut game,
                B,
                protection,
                Some(Target::Object { object: ring }),
            );
            pass_round(&mut game);
        }
        pass_round(&mut game);
        assert_eq!(
            game.state.card(ring.id).unwrap().zone,
            if responds {
                Zone::Battlefield
            } else {
                Zone::Hand
            }
        );
        assert_eq!(
            game.state.objects_in(A, Zone::Hand).len(),
            usize::from(kicked && !responds)
        );
    }
}

#[test]
#[ignore = "requires real Magma Jet and Loran's Escape in NP_NATIVE_GAME_PACK_V4"]
fn real_magma_jet_scries_after_prevention_but_not_after_losing_its_only_target() {
    use crate::game::events::{
        DamageModifierEffect, DamageScope, DamageTarget, NewDamageModifier, PreventionAmount,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};

    let catalog = pack();
    let mut initial = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Mountain", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Forest", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Magma Jet", A, A, Zone::Hand),
            fixture_card(&catalog, "Forest", A, A, Zone::Library),
            fixture_card(&catalog, "Island", A, A, Zone::Library),
            fixture_card(&catalog, "Plains", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Grizzly Bears", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Loran's Escape", B, B, Zone::Hand),
        ],
    );
    let bears = object(&initial, &catalog, B, Zone::Battlefield, "Grizzly Bears");
    let first = object(&initial, &catalog, A, Zone::Library, "Island");
    let second = object(&initial, &catalog, A, Zone::Library, "Forest");
    let chosen = Some(Target::Object { object: bears });
    events::register_damage_modifier(
        &mut initial.state,
        NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Object(bears)),
            scope_filter: None,
            combat: None,
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::Shield { remaining: 2 },
                aftermath: None,
            },
            label: "Prevent the next 2 damage".into(),
            expires_after_turn: None,
            application_group: None,
            source: None,
            aftermath_token: None,
        },
    )
    .unwrap();
    for name in ["Mountain", "Forest"] {
        let mana = object(&initial, &catalog, A, Zone::Battlefield, name);
        tap(&mut initial, A, mana);
    }
    let jet = object(&initial, &catalog, A, Zone::Hand, "Magma Jet");
    cast(&mut initial, A, jet, chosen);
    let response = initial.snapshot();
    for responds in [false, true] {
        let mut replay = Game::restore(catalog.clone(), response.clone()).unwrap();
        if responds {
            pass(&mut replay);
            let white = object(&replay, &catalog, B, Zone::Battlefield, "Plains");
            let protection = object(&replay, &catalog, B, Zone::Hand, "Loran's Escape");
            tap(&mut replay, B, white);
            cast(&mut replay, B, protection, chosen);
            pass_round(&mut replay);
        }
        let transition = pass_round(&mut replay);
        assert_eq!(
            transition
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::DamagePrevented { .. })),
            !responds
        );
        assert_eq!(replay.state.library_known_to(A, first), !responds);
        assert_eq!(replay.state.library_known_to(A, second), !responds);
        if !responds {
            let scry = command(
                &replay,
                A,
                |action| *action == Action::Choose,
                Selection {
                    choices: vec![ChoiceInput {
                        slot: "scry_top".into(),
                        values: [first, second]
                            .into_iter()
                            .map(|object| ChoiceValue::Target {
                                target: Target::Object { object },
                            })
                            .collect(),
                    }],
                },
            );
            replay.submit(&scry).unwrap();
        }
        assert!(crate::game::scheduler::stack(&replay.state).is_empty());
        assert_eq!(replay.state.object(bears).unwrap().marked_damage, 0);
    }
}

#[test]
#[ignore = "requires real Swords to Plowshares in NP_NATIVE_GAME_PACK_V4"]
fn real_retained_gain_requires_the_same_prior_exile_and_target_controller() {
    use crate::game::artifacts::{
        Operation, RecipientRef,
        quantity::{AmountExpr, BoundAmountRef},
    };

    let catalog = pack();
    let definition = catalog
        .cards()
        .find(|card| card.name == "Swords to Plowshares")
        .unwrap();
    let original = definition.spell_ability().unwrap();
    super::validate_ability_operations(&catalog, original).unwrap();
    for (slot, recipient) in [
        (1, RecipientRef::TargetController { slot: 0 }),
        (0, RecipientRef::Controller),
        (0, RecipientRef::TargetController { slot: 1 }),
    ] {
        let mut wrong = original.clone();
        wrong.instructions[1] = Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot,
                characteristic: EffectiveStat::Power,
            }),
            recipient,
        };
        assert_eq!(
            super::validate_ability_operations(&catalog, &wrong)
                .unwrap_err()
                .code,
            ErrorCode::InvalidArtifact
        );
    }
    let mut wrong = original.clone();
    wrong.instructions.insert(1, Operation::Draw { amount: 1 });
    assert_eq!(
        super::validate_ability_operations(&catalog, &wrong)
            .unwrap_err()
            .code,
        ErrorCode::InvalidArtifact
    );
}

#[test]
#[ignore = "requires real City of Brass in the widened NP_NATIVE_GAME_PACK_V4"]
fn real_self_tap_damage_uses_the_trigger_controller_and_exact_old_source() {
    use crate::game::events::{DamageTarget, TriggerContext};
    use crate::game::scheduler;
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};

    let catalog = pack();
    let mut initial = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "City of Brass", B, A, Zone::Battlefield),
            fixture_card(&catalog, "Forest", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Mountain", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Plains", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Beast Within", B, B, Zone::Hand),
        ],
    );
    let city = object(&initial, &catalog, A, Zone::Battlefield, "City of Brass");
    let decision = initial.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let activates =
        |action: &Action| matches!(action, Action::Activate { source, .. } if *source == city);
    let offer = decision
        .offers
        .iter()
        .find(|offer| activates(&offer.action))
        .unwrap();
    let output = offer
        .choices
        .iter()
        .find(|slot| {
            slot.options
                .iter()
                .any(|value| matches!(value, ChoiceValue::ManaOutput { .. }))
        })
        .unwrap();
    let tap_city = command(
        &initial,
        A,
        activates,
        Selection {
            choices: vec![ChoiceInput {
                slot: output.id.clone(),
                values: vec![output.options[0].clone()],
            }],
        },
    );
    initial.submit(&tap_city).unwrap();
    assert_eq!(initial.state.player(A).unwrap().life, 40);
    let stack = scheduler::stack(&initial.state);
    assert_eq!(stack.len(), 1);
    let occurrence = stack[0].trigger_occurrence.unwrap();
    assert!(
        matches!(stack[0].trigger_context, TriggerContext::Tap { event } if event == occurrence.cause)
    );
    assert_eq!(stack[0].trigger_source_damage.unwrap().object, Some(city));
    let pending = initial.snapshot();
    for departed in [false, true] {
        let mut replay = Game::restore(catalog.clone(), pending.clone()).unwrap();
        if departed {
            pass(&mut replay);
            for name in ["Forest", "Mountain", "Plains"] {
                let mana = object(&replay, &catalog, B, Zone::Battlefield, name);
                tap(&mut replay, B, mana);
            }
            let beast = object(&replay, &catalog, B, Zone::Hand, "Beast Within");
            cast(&mut replay, B, beast, Some(Target::Object { object: city }));
            pass_round(&mut replay);
            assert_eq!(replay.state.card(city.id).unwrap().zone, Zone::Graveyard);
        }
        let result = pass_round(&mut replay);
        assert_eq!(replay.state.player(A).unwrap().life, 39);
        assert_eq!(replay.state.player(B).unwrap().life, 40);
        assert_eq!(result.events.iter().filter(|event| matches!(&event.kind,
            EventKind::Damage {
                source, target: DamageTarget::Player(A), attempted: 1, dealt: 1, combat: false, ..
            } if source.object == Some(city)
                && event.cause == Some(occurrence.discovery.unwrap_or(occurrence.cause))
        )).count(), 1);
    }
}

#[test]
#[ignore = "requires real Swords to Plowshares and Unsummon in NP_NATIVE_GAME_PACK_V4"]
fn real_retained_gain_has_no_result_after_the_only_target_leaves_in_response() {
    let catalog = pack();
    let mut game = game(
        &catalog,
        2,
        vec![
            fixture_card(&catalog, "Plains", A, A, Zone::Battlefield),
            fixture_card(&catalog, "Swords to Plowshares", A, A, Zone::Hand),
            fixture_card(&catalog, "Island", B, B, Zone::Battlefield),
            fixture_card(&catalog, "Unsummon", B, B, Zone::Hand),
            fixture_card(&catalog, "Grizzly Bears", B, B, Zone::Battlefield),
        ],
    );
    let white = object(&game, &catalog, A, Zone::Battlefield, "Plains");
    let blue = object(&game, &catalog, B, Zone::Battlefield, "Island");
    let target = object(&game, &catalog, B, Zone::Battlefield, "Grizzly Bears");
    let removal = object(&game, &catalog, A, Zone::Hand, "Swords to Plowshares");
    let response = object(&game, &catalog, B, Zone::Hand, "Unsummon");
    let selected = Some(Target::Object { object: target });
    tap(&mut game, A, white);
    cast(&mut game, A, removal, selected);
    let resolving = crate::game::scheduler::stack(&game.state)
        .last()
        .unwrap()
        .id;
    pass(&mut game);
    tap(&mut game, B, blue);
    cast(&mut game, B, response, selected);
    let bounce = pass_round(&mut game);
    assert_eq!(
        bounce
            .events
            .iter()
            .filter(|event| matches!(event.kind,
                EventKind::ZoneChanged {
                    from: Some(departed), origin: Zone::Battlefield, destination: Zone::Hand, ..
                } if departed == target
            ))
            .count(),
        1
    );
    let result = pass_round(&mut game);
    assert!(result.events.iter().any(|event| matches!(event.kind,
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackFizzled { stack })
            if stack == resolving
    )));
    assert_eq!(game.state.card(target.id).unwrap().zone, Zone::Hand);
    assert!(game.state.object(target).is_err());
    assert_eq!(game.state.player(B).unwrap().life, 40);
    assert_eq!(game.state.player(A).unwrap().life, 40);
    assert!(
        !result
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::LifeGained { .. }))
    );
    assert!(
        events::departure(&game.state, target)
            .and_then(
                |departure| departure.quantity(&QuantityDemand::SourceStat(EffectiveStat::Power))
            )
            .is_none()
    );
}
