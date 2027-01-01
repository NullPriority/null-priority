#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::Catalog;
use _np_rules_native::game::events::{
    self, DamageContinuation, DamageModifierEffect, DamageProgress, DamageProposal, DamageScope,
    DamageSource, DamageTarget, DelayClock, EventId, EventKind, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementSelection, SourceColors, TriggerId,
    TriggerProgress, TriggerSpec, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
};
use _np_rules_native::game::scheduler::apnap_order;
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Snapshot, State, Zone,
};
use ring::digest::{SHA256, digest};
use serde_json::json;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const C: SeatId = SeatId(2);
const D: SeatId = SeatId(3);
const PERMANENT: &str = "50000000-0000-0000-0000-000000000001";

fn catalog() -> Catalog {
    let pin = "1".repeat(64);
    let mut pack = json!({
        "schema_version": 1,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": pin,
            "oracle_source_sha256": pin,
            "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin,
            "capability_evidence_fingerprint": pin
        },
        "cards": [{
            "id": PERMANENT,
            "name": "Event witness permanent",
            "card_types": ["creature"],
            "legendary": true,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": 6,
            "toughness": 6,
            "keywords": [],
            "color_identity": [],
            "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{PERMANENT}:spell"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": []
            }, {
                "id": format!("{PERMANENT}:trigger"),
                "kind": { "kind": "triggered", "event": "self_entered_battlefield" },
                "targets": [],
                "instructions": [{"op": "draw", "amount": 1}]
            }],
            "static_modifiers": [],
            "source": {
                "oracle_source_hash": pin,
                "rulings_source_hash": pin,
                "card_program_fingerprint": pin,
                "commander_legal": true
            }
        }],
        "decks": []
    });
    let payload = serde_json::to_vec(&pack).unwrap();
    let fingerprint: String = digest(&SHA256, &payload)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    pack["fingerprint"] = fingerprint.into();
    Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap()
}

fn fixture(catalog: &Catalog) -> State {
    fixture_with(catalog, vec![fixture_permanent(D, A, false)])
}

fn fixture_permanent(owner: SeatId, controller: SeatId, commander: bool) -> FixtureCard {
    FixtureCard {
        definition: PERMANENT.into(),
        owner,
        controller,
        zone: Zone::Battlefield,
        tapped: false,
        commander,
    }
}

fn fixture_with(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
    State::from_fixture(
        catalog,
        Fixture {
            game_id: "event-witness".into(),
            seed: 17,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C", "D"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn source(controller: SeatId) -> DamageSource {
    DamageSource {
        object: None,
        controller,
        keywords: Default::default(),
        colors: SourceColors::default(),
        protection_creature: None,
    }
}

fn damage(controller: SeatId, target: DamageTarget, amount: u32) -> DamageProposal {
    DamageProposal {
        source: source(controller),
        target,
        amount,
        combat: false,
    }
}

fn modifier(
    state: &mut State,
    scope: DamageScope,
    effect: DamageModifierEffect,
    label: &str,
) -> ModifierId {
    events::register_damage_modifier(
        state,
        NewDamageModifier {
            scope,
            effect,
            label: label.into(),
            expires_after_turn: None,
            combat: None,
            application_group: None,
            source: None,
            scope_filter: None,
            aftermath_token: None,
        },
    )
    .unwrap()
}

fn awaiting(progress: DamageProgress) -> DamageContinuation {
    let DamageProgress::Awaiting(continuation) = progress else {
        panic!("expected a replacement choice");
    };
    continuation
}

fn choose(continuation: &DamageContinuation, modifier: ModifierId) -> ReplacementSelection {
    continuation
        .choice()
        .alternatives
        .iter()
        .find(|candidate| candidate.selection.modifier == modifier)
        .expect("expected a legal replacement option")
        .selection
}

fn commit(state: &mut State, catalog: &Catalog, result: DamageProgress) {
    let DamageProgress::Complete(draft) = result else {
        panic!("expected a complete damage draft");
    };
    events::commit_damage_with_catalog(state, catalog, draft).unwrap();
}

#[test]
fn affected_controller_orders_half_prevention_and_doubling() {
    let catalog = catalog();
    let mut state = fixture(&catalog);
    let recipient = state.cards().next().unwrap().reference();
    let target = DamageTarget::Object(recipient);
    let half = modifier(
        &mut state,
        DamageScope::ControlledBy(A),
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::HalfRoundedUp,
            aftermath: None,
        },
        "Prevent half, rounded up",
    );
    let double = modifier(
        &mut state,
        DamageScope::Any,
        DamageModifierEffect::Multiply { factor: 2 },
        "Double the damage",
    );
    let original = state.clone();
    let continuation = awaiting(
        events::prepare_damage_with_catalog(&state, &catalog, vec![damage(B, target, 3)]).unwrap(),
    );
    assert_eq!(continuation.choice().actor, A);
    assert_eq!(state.object(recipient).unwrap().owner, D);
    assert_eq!(state.object(recipient).unwrap().marked_damage, 0);
    assert!(events::journal(&state).is_empty());
    for (first, expected) in [(half, 2), (double, 3)] {
        let mut state = original.clone();
        let result = events::resume_damage_with_catalog(
            &state,
            &catalog,
            continuation.clone(),
            choose(&continuation, first),
        )
        .unwrap();
        commit(&mut state, &catalog, result);
        assert_eq!(state.object(recipient).unwrap().marked_damage, expected);
        let events = events::journal(&state);
        assert_eq!(events.len(), 3);
        assert_eq!(events[1].cause, Some(events[0].id));
        assert_eq!(events[2].cause, Some(events[0].id));
    }
}

#[test]
fn initially_zero_damage_preserves_the_exact_state_and_rejects_signed_wire_amounts() {
    let catalog = catalog();
    let mut state = fixture(&catalog);
    let target = DamageTarget::Player(A);
    modifier(
        &mut state,
        DamageScope::Target(target),
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit: None },
            aftermath: None,
        },
        "Prevent the next actual instance",
    );
    let before = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let zero = damage(B, target, 0);
    let progress = events::prepare_damage_with_catalog(&state, &catalog, vec![zero]).unwrap();
    commit(&mut state, &catalog, progress);
    assert_eq!(
        before,
        serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
    );
    assert!(events::journal(&state).is_empty());
    let mut negative = serde_json::to_value(zero).unwrap();
    negative["amount"] = json!(-1);
    assert!(serde_json::from_value::<DamageProposal>(negative).is_err());
}

#[test]
fn next_instance_shield_requires_selecting_the_simultaneous_event() {
    let catalog = catalog();
    let mut state = fixture(&catalog);
    let target = DamageTarget::Player(A);
    let shield = modifier(
        &mut state,
        DamageScope::Target(target),
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit: None },
            aftermath: None,
        },
        "Prevent the next instance",
    );
    let proposals = vec![
        damage(B, target, 1),
        damage(B, target, 0),
        damage(C, target, 4),
    ];
    let continuation =
        awaiting(events::prepare_damage_with_catalog(&state, &catalog, proposals.clone()).unwrap());
    let choices = &continuation.choice().alternatives;
    assert_eq!(choices.len(), 2);
    assert!(
        choices
            .iter()
            .all(|choice| choice.selection.modifier == shield)
    );
    assert_eq!(choices[0].selection.event, EventId(1));
    assert_eq!(choices[1].selection.event, EventId(3));
    let selected = choices[1].selection;
    let result =
        events::resume_damage_with_catalog(&state, &catalog, continuation, selected).unwrap();
    commit(&mut state, &catalog, result);
    assert_eq!(state.player(A).unwrap().life, 39);
    assert!(
        !events::journal(&state)
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { attempted: 0, .. }))
    );
    assert!(events::journal(&state).iter().any(|event| matches!(
        event.kind,
        EventKind::Damage {
            attempted: 4,
            dealt: 0,
            ..
        }
    )));
    assert!(events::journal(&state).iter().any(|event| matches!(event.kind, EventKind::DamagePrevented { modifier, amount:4, .. } if modifier==shield)));
    let result =
        events::prepare_damage_with_catalog(&state, &catalog, vec![damage(B, target, 2)]).unwrap();
    commit(&mut state, &catalog, result);
    assert_eq!(state.player(A).unwrap().life, 37);
}

#[test]
fn nested_reflection_resumes_before_any_original_result_commits() {
    let catalog = catalog();
    let mut state = fixture(&catalog);
    let prevention = |aftermath| DamageModifierEffect::Prevent {
        amount: PreventionAmount::NextInstance { limit: None },
        aftermath,
    };
    modifier(
        &mut state,
        DamageScope::Target(DamageTarget::Player(A)),
        prevention(Some(PreventionAftermath::GainLife { seat: A })),
        "Gain life for the damage prevented",
    );
    let reflection = modifier(
        &mut state,
        DamageScope::Target(DamageTarget::Player(B)),
        prevention(Some(PreventionAftermath::Reflect {
            source: source(B),
            target: DamageTarget::Player(C),
        })),
        "Reflect the damage prevented",
    );
    let first_reflection_shield = modifier(
        &mut state,
        DamageScope::Target(DamageTarget::Player(C)),
        prevention(None),
        "First reflection shield",
    );
    modifier(
        &mut state,
        DamageScope::Target(DamageTarget::Player(C)),
        prevention(None),
        "Second reflection shield",
    );

    let checkpoint = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    let continuation = awaiting(
        events::prepare_damage_with_catalog(
            &state,
            &catalog,
            [A, B, D]
                .map(|seat| damage(C, DamageTarget::Player(seat), 2))
                .to_vec(),
        )
        .unwrap(),
    );
    assert_eq!(continuation.choice().actor, C);
    assert_eq!(continuation.choice().alternatives.len(), 2);
    assert_eq!(
        serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap(),
        checkpoint
    );

    let saved = serde_json::to_vec(&continuation).unwrap();
    let mut restored = serde_json::from_slice::<Snapshot>(&checkpoint)
        .unwrap()
        .restore(&catalog)
        .unwrap();
    let continuation: DamageContinuation = serde_json::from_slice(&saved).unwrap();
    events::validate_damage_continuation_with_catalog(&restored, &catalog, &continuation).unwrap();
    let rejected = ReplacementSelection {
        event: choose(&continuation, first_reflection_shield).event,
        modifier: reflection,
    };
    assert!(
        events::resume_damage_with_catalog(&restored, &catalog, continuation.clone(), rejected)
            .is_err()
    );
    assert_eq!(
        serde_json::to_vec(&restored.snapshot(catalog.fingerprint())).unwrap(),
        checkpoint
    );

    let accepted = choose(&continuation, first_reflection_shield);
    let result =
        events::resume_damage_with_catalog(&restored, &catalog, continuation.clone(), accepted)
            .unwrap();
    let DamageProgress::Complete(draft) = result else {
        panic!("reflection must be complete");
    };
    events::commit_damage_with_catalog(&mut restored, &catalog, draft.clone()).unwrap();
    assert!(events::commit_damage_with_catalog(&mut restored, &catalog, draft).is_err());
    assert!(
        events::validate_damage_continuation_with_catalog(&restored, &catalog, &continuation)
            .is_err()
    );
    assert_eq!(
        [A, B, C, D].map(|seat| restored.player(seat).unwrap().life),
        [42, 40, 40, 38]
    );

    let journal = events::journal(&restored);
    let reflected = journal
        .iter()
        .find(|event| {
            matches!(
                event.kind,
                EventKind::Damage {
                    target: DamageTarget::Player(C),
                    source: DamageSource { controller: B, .. },
                    ..
                }
            )
        })
        .unwrap();
    let receipt = journal.iter().find(|event| matches!(
        event.kind, EventKind::DamagePrevented { modifier, target: DamageTarget::Player(B), .. } if modifier == reflection
    )).unwrap();
    assert_eq!(reflected.cause, Some(receipt.id));
}

#[test]
fn delayed_work_places_apnap_and_keeps_a_started_batch_closed() {
    let catalog = catalog();
    let mut state = fixture(&catalog);
    let source = state.cards().next().unwrap().reference();
    let cause = events::emit(
        &mut state,
        EventKind::CardDrawn {
            seat: A,
            facts: None,
        },
    )
    .unwrap();
    let spec = |controller| TriggerSpec {
        source: Some(source),
        controller,
        card: PERMANENT.into(),
        ability: format!("{PERMANENT}:trigger"),
    };
    let clock = DelayClock::EndStep { turn: 2 };
    for seat in [C, A, A] {
        events::schedule_trigger(&mut state, &catalog, clock, spec(seat), cause).unwrap();
    }
    let order = apnap_order(&state);
    events::advance_delays(&mut state, DelayClock::EndStep { turn: 1 }).unwrap();
    assert_eq!(
        events::next_triggers(&mut state, &order).unwrap(),
        TriggerProgress::Ready(vec![])
    );
    events::advance_delays(&mut state, clock).unwrap();
    let TriggerProgress::Awaiting(pending) = events::next_triggers(&mut state, &order).unwrap()
    else {
        panic!("A must order both triggers");
    };
    assert_eq!(pending.actor, A);
    assert_eq!(pending.triggers.len(), 2);
    events::schedule_trigger(&mut state, &catalog, clock, spec(B), cause).unwrap();
    assert!(
        events::order_triggers(&mut state, &pending, &[TriggerId(99), TriggerId(100)]).is_err()
    );

    events::advance_delays(&mut state, DelayClock::EndStep { turn: 3 }).unwrap();
    let selected: Vec<_> = pending
        .triggers
        .iter()
        .rev()
        .map(|trigger| trigger.id)
        .collect();
    let ordered = events::order_triggers(&mut state, &pending, &selected).unwrap();
    assert_eq!(
        ordered.iter().map(|trigger| trigger.id).collect::<Vec<_>>(),
        selected
    );
    for expected in [C, B] {
        let TriggerProgress::Ready(group) = events::next_triggers(&mut state, &order).unwrap()
        else {
            panic!("singleton must be ready");
        };
        assert_eq!(group.len(), 1);
        assert_eq!(group[0].controller, expected);
    }
    events::advance_delays(&mut state, DelayClock::EndStep { turn: 4 }).unwrap();
    assert_eq!(
        events::next_triggers(&mut state, &order).unwrap(),
        TriggerProgress::Ready(vec![])
    );
    assert_eq!(events::journal(&state).len(), 5);
}

#[test]
fn commander_library_batch_waits_for_all_owners_then_commits_only_actual_arrivals() {
    let catalog = catalog();
    // D's object was proposed first, but B chooses first in APNAP order.
    let mut state = fixture_with(
        &catalog,
        vec![fixture_permanent(D, C, true), fixture_permanent(B, A, true)],
    );
    let (d, b) = {
        let mut objects = state.cards().map(|card| card.reference());
        (objects.next().unwrap(), objects.next().unwrap())
    };
    let proposals = [d, b]
        .into_iter()
        .map(|object| ZoneProposal::for_object(&state, object, Zone::Library, None).unwrap())
        .collect::<Vec<_>>();
    let checkpoint = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();

    assert!(events::move_zones(&mut state, &catalog, proposals.clone()).is_err());
    let ZoneProgress::Awaiting(first) =
        events::prepare_zone_change(&state, &catalog, proposals).unwrap()
    else {
        panic!("commander replacement belongs to the owner");
    };
    assert_eq!(first.choice().actor, B);
    assert_eq!(first.choice().object, b);
    assert_eq!(first.choice().destination, Zone::Library);

    let mut tampered = serde_json::to_value(&first).unwrap();
    tampered["choice"]["actor"] = serde_json::to_value(A).unwrap();
    let tampered: ZoneContinuation = serde_json::from_value(tampered).unwrap();
    assert!(
        events::resume_zone_change(&state, &catalog, tampered, ZoneSelection::Command).is_err()
    );
    let mut tampered = serde_json::to_value(&first).unwrap();
    tampered["proposals"][0]["origin"] = json!("hand");
    let tampered: ZoneContinuation = serde_json::from_value(tampered).unwrap();
    assert!(events::validate_zone_continuation(&state, &catalog, &tampered).is_err());
    assert_eq!(
        serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap(),
        checkpoint
    );

    let ZoneProgress::Awaiting(second) =
        events::resume_zone_change(&state, &catalog, first, ZoneSelection::Normal).unwrap()
    else {
        panic!("the other commander owner still has a decision");
    };
    assert_eq!(second.choice().actor, D);
    assert_eq!(second.choice().object, d);
    assert_eq!(state.object(b).unwrap().zone, Zone::Battlefield);
    assert!(events::journal(&state).is_empty());
    let restored = serde_json::from_slice::<Snapshot>(&checkpoint)
        .unwrap()
        .restore(&catalog)
        .unwrap();
    let encoded = serde_json::to_vec(&second).unwrap();
    let second: ZoneContinuation = serde_json::from_slice(&encoded).unwrap();
    events::validate_zone_continuation(&restored, &catalog, &second).unwrap();

    let ZoneProgress::Complete(draft) =
        events::resume_zone_change(&state, &catalog, second, ZoneSelection::Command).unwrap()
    else {
        panic!("both options are now bound");
    };
    let power = events::QuantityDemand::SourceStat(
        _np_rules_native::game::artifacts::quantity::EffectiveStat::Power,
    );
    let demand = events::DepartureDemand {
        quantities: vec![power.clone()],
        ..Default::default()
    };
    let stale = _np_rules_native::game::state::ObjectRef {
        incarnation: d.incarnation + 1,
        ..d
    };
    assert!(
        events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft.clone(),
            std::collections::BTreeMap::from([(stale, demand.clone())]),
        )
        .is_err()
    );
    assert!(events::journal(&state).is_empty());
    assert_eq!(state.object(d).unwrap().zone, Zone::Battlefield);
    let arrivals = events::commit_zone_change_with_demands(
        &mut state,
        &catalog,
        draft.clone(),
        std::collections::BTreeMap::from([(d, demand)]),
    )
    .unwrap();
    let prior = events::departure(&state, d).unwrap();
    assert_eq!(prior.event, arrivals[0].event);
    assert_eq!(prior.quantity(&power).and_then(|seal| seal.value), Some(6));
    assert_eq!(
        arrivals
            .iter()
            .map(|arrival| (arrival.previous, arrival.destination))
            .collect::<Vec<_>>(),
        vec![(d, Zone::Command), (b, Zone::Library)]
    );
    assert_eq!(
        (
            arrivals[1].departure.owner,
            arrivals[1].departure.controller
        ),
        (B, A)
    );
    assert!(state.object(d).is_err() && state.object(b).is_err());
    assert_eq!(state.top_of_library(B), Some(arrivals[1].object));
    assert!(state.top_of_library(D).is_none());
    assert_eq!(state.object(arrivals[0].object).unwrap().controller, D);
    let journal = events::journal(&state);
    assert_eq!(journal.len(), 2);
    assert!(matches!(
        journal[0].kind,
        EventKind::ZoneChanged {
            destination: Zone::Command,
            ..
        }
    ));
    assert!(matches!(
        journal[1].kind,
        EventKind::ZoneChanged {
            to: None,
            destination: Zone::Library,
            ..
        }
    ));
    assert!(events::commit_zone_change(&mut state, &catalog, draft).is_err());
    assert_eq!(events::journal(&state).len(), 2);
}

#[test]
fn simultaneous_lifelink_emits_each_source_even_if_its_controller_nets_zero() {
    let catalog = catalog();
    let mut state = fixture_with(
        &catalog,
        vec![
            fixture_permanent(A, A, false),
            fixture_permanent(A, A, false),
        ],
    );
    let (first, second) = {
        let mut cards = state.cards().map(|card| card.reference());
        (cards.next().unwrap(), cards.next().unwrap())
    };
    let lifelink = |object| DamageSource {
        object: Some(object),
        keywords: events::DamageKeywords {
            lifelink: true,
            ..Default::default()
        },
        ..source(A)
    };
    let proposals = vec![
        DamageProposal {
            source: lifelink(first),
            target: DamageTarget::Player(B),
            amount: 2,
            combat: true,
        },
        DamageProposal {
            source: lifelink(first),
            target: DamageTarget::Object(second),
            amount: 1,
            combat: true,
        },
        DamageProposal {
            source: lifelink(second),
            target: DamageTarget::Player(B),
            amount: 2,
            combat: true,
        },
        DamageProposal {
            source: source(B),
            target: DamageTarget::Player(A),
            amount: 5,
            combat: true,
        },
    ];
    let DamageProgress::Complete(draft) =
        events::prepare_damage_with_catalog(&state, &catalog, proposals).unwrap()
    else {
        panic!("no competing damage replacements");
    };
    events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
    assert_eq!(state.player(A).unwrap().life, 40);
    assert_eq!(state.player(B).unwrap().life, 36);
    let journal = events::journal(&state);
    let gains: Vec<_> = journal
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::LifeGained {
                seat: A,
                amount,
                source: Some(source),
            } => Some((source.object.unwrap(), amount, event.cause)),
            _ => None,
        })
        .collect();
    assert_eq!(
        gains
            .iter()
            .map(|(source, amount, _)| (*source, *amount))
            .collect::<Vec<_>>(),
        [(first, 3), (second, 2)]
    );
    for (source, _, cause) in gains {
        assert!(journal.iter().any(|event| Some(event.id) == cause && matches!(
            event.kind,
            EventKind::Damage { source: DamageSource { object: Some(object), .. }, dealt: 2, .. } if object == source
        )));
    }
    assert!(journal.iter().any(|event| matches!(
        event.kind,
        EventKind::LifeLost {
            seat: A,
            amount: 5,
            ..
        }
    )));
}

#[test]
fn exile_zone_change_redacts_to_only_when_face_down() {
    let catalog = catalog();
    let mut state = fixture_with(
        &catalog,
        vec![
            fixture_permanent(A, A, false),
            fixture_permanent(A, A, false),
        ],
    );
    let (face_up_perm, face_down_perm) = {
        let mut cards = state.cards().map(|card| card.reference());
        (cards.next().unwrap(), cards.next().unwrap())
    };
    let mut face_down_state = state.clone();

    let face_up_proposal = ZoneProposal::for_object(&state, face_up_perm, Zone::Exile, None).unwrap();
    let face_up_arrival = events::move_zone(&mut state, &catalog, face_up_proposal).unwrap();
    let face_up_event = events::journal(&state)
        .iter()
        .find(|event| event.id == face_up_arrival.event)
        .unwrap();
    assert!(matches!(
        face_up_event.kind,
        EventKind::ZoneChanged {
            origin: Zone::Battlefield,
            destination: Zone::Exile,
            to: Some(target),
            ..
        } if target == face_up_arrival.object
    ));

    let moved_proposal =
        ZoneProposal::for_object(&face_down_state, face_down_perm, Zone::Exile, None).unwrap();
    let moved = events::move_zone(&mut face_down_state, &catalog, moved_proposal).unwrap();
    let mut raw = serde_json::to_value(&face_down_state).unwrap();
    let id_key = moved.object.id.0.to_string();
    raw["cards"][&id_key]["face_down"] = json!(true);
    let mut face_down_state: State = serde_json::from_value(raw).unwrap();
    assert!(face_down_state.object(moved.object).unwrap().face_down);

    let redacted_event = events::publish_zone_change(
        &mut face_down_state,
        &catalog,
        face_down_perm,
        Zone::Battlefield,
        moved.object,
    )
    .unwrap();
    let face_down_event = events::journal(&face_down_state)
        .iter()
        .find(|event| event.id == redacted_event)
        .unwrap();
    assert!(matches!(
        face_down_event.kind,
        EventKind::ZoneChanged {
            origin: Zone::Battlefield,
            destination: Zone::Exile,
            to: None,
            ..
        }
    ));
}

#[test]
#[ignore = "requires the externally prepared M2 artifact pack"]
fn real_sram_binds_to_equipment_cast_but_not_an_unqualified_artifact_spell() {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::wire::{Action, Command, Selection, Transition, Viewer};
    use std::sync::Arc;

    fn issue(game: &mut Game, choose: impl Fn(&Action) -> bool) -> Transition {
        let actor = game.decision_owner().expect("current pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| choose(&offer.action))
            .unwrap_or_else(|| panic!("expected legal action among {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        })
        .unwrap()
    }

    fn finish_stack(game: &mut Game) {
        for _ in 0..16 {
            if game.observe(Viewer::Spectator).unwrap().stack.is_empty() {
                return;
            }
            issue(game, |action| matches!(action, Action::Pass));
        }
        panic!("queue did not settle within the witness pass cycle");
    }

    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("set the approved M2 artifact pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let card = |name: &str, zone: Zone| FixtureCard {
        definition: catalog
            .cards()
            .find(|definition| definition.name == name)
            .unwrap_or_else(|| panic!("M2 pack has no {name}"))
            .id
            .clone(),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let fixture = Fixture {
        game_id: "m2-sram-cast-witness".into(),
        seed: 29,
        first_player: A,
        config: GameConfig::default(),
        players: ["A", "B"]
            .into_iter()
            .map(|label| FixturePlayer {
                label: label.into(),
                life: 40,
            })
            .collect(),
        cards: vec![
            card("Sram, Senior Edificer", Zone::Battlefield),
            card("Sol Ring", Zone::Hand),
            card("Bonesplitter", Zone::Hand),
            card("Mountain", Zone::Battlefield),
            card("Mountain", Zone::Battlefield),
            card("Mountain", Zone::Library),
        ],
    };
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture).unwrap();
    let view = game.observe(Viewer::Seat(A)).unwrap();
    let hand = &view.player(A).unwrap().hand;
    let sol_ring = hand
        .iter()
        .find(|card| card.name.as_deref() == Some("Sol Ring"))
        .unwrap()
        .reference;
    let equipment = hand
        .iter()
        .find(|card| card.name.as_deref() == Some("Bonesplitter"))
        .unwrap()
        .reference;

    let negative = issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == sol_ring),
    );
    assert!(
        negative
            .events
            .iter()
            .all(|event| !matches!(event.kind, EventKind::TriggerDiscovered { .. }))
    );
    finish_stack(&mut game);

    let positive = issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == equipment),
    );
    let cast = positive.events.iter().find(|event| matches!(&event.kind,
        EventKind::SpellCast { facts: Some(facts), .. } if facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
    )).expect("committed equipment cast");
    let trigger = positive
        .events
        .iter()
        .find(|event| {
            matches!(&event.kind,
                EventKind::TriggerDiscovered { occurrence } if matches!(
                    occurrence.context, events::TriggerContext::Cast { caster: A, .. }
                )
            )
        })
        .expect("Sram's typed cast occurrence");
    assert_eq!(trigger.cause, Some(cast.id));
    assert_eq!(game.observe(Viewer::Spectator).unwrap().stack.len(), 2);
    let saved = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut restored = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
    finish_stack(&mut restored);
    assert!(
        restored
            .observe(Viewer::Seat(A))
            .unwrap()
            .player(A)
            .unwrap()
            .hand
            .iter()
            .any(|card| card.name.as_deref() == Some("Mountain"))
    );
}

#[test]
#[ignore = "requires the audited development artifact pack in NP_NATIVE_DEVELOPMENT_PACK_V2"]
fn kavu_damage_uses_actual_departure_lifelink_and_live_additive_replacement() {
    use _np_rules_native::game::artifacts::{Keyword, ManaColor, Operation};
    use _np_rules_native::game::layers::{Modifier, add_until_end_of_turn};

    let path = std::env::var_os("NP_NATIVE_DEVELOPMENT_PACK_V2")
        .expect("set the approved M2 development artifact pack");
    let catalog = Catalog::from_json(&std::fs::read(path).unwrap()).unwrap();
    let by_name = |name: &str| {
        catalog
            .cards()
            .find(|card| card.name == name)
            .unwrap_or_else(|| panic!("development pack has no {name}"))
            .id
            .clone()
    };
    let kavu_id = by_name("Flametongue Kavu");
    let torbran_id = by_name("Torbran, Thane of Red Fell");
    let bears_id = by_name("Grizzly Bears");
    let cards = [
        (kavu_id.as_str(), D, Zone::Hand),
        (torbran_id.as_str(), A, Zone::Battlefield),
        (bears_id.as_str(), B, Zone::Battlefield),
    ]
    .map(|(definition, owner, zone)| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    });
    let mut state = fixture_with(&catalog, cards.to_vec());
    let reference = |state: &State, id: &str| {
        state
            .cards()
            .find(|card| card.definition == id)
            .unwrap()
            .reference()
    };
    let old_hand = reference(&state, &kavu_id);
    let target = reference(&state, &bears_id);
    let torbran = reference(&state, &torbran_id);

    // A gains control on entry of a permanent card owned by D. The newly
    // discovered ability and later damage source must follow that control.
    let entry = ZoneProposal::for_object(&state, old_hand, Zone::Battlefield, Some(A)).unwrap();
    let kavu = events::move_zone(&mut state, &catalog, entry)
        .unwrap()
        .object;
    let trigger = events::journal(&state)
        .iter()
        .find_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence } if occurrence.source == Some(kavu) => {
                Some(occurrence.clone())
            }
            _ => None,
        })
        .expect("real entry trigger");
    let occurrence_seal = trigger.source_damage.expect("sealed original source");
    assert_eq!(trigger.controller, A);
    assert_eq!(occurrence_seal.controller, A);
    assert!(occurrence_seal.colors.contains(ManaColor::Red));
    assert!(!occurrence_seal.keywords.lifelink);
    assert!(
        events::damage_source_for_resolution(
            &state,
            &catalog,
            kavu,
            Some(DamageSource {
                object: Some(target),
                ..occurrence_seal
            })
        )
        .is_err()
    );

    add_until_end_of_turn(
        &mut state,
        &catalog,
        kavu,
        Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Lifelink],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    )
    .unwrap();
    let live = events::damage_source_for_resolution(&state, &catalog, kavu, Some(occurrence_seal))
        .unwrap()
        .unwrap();
    assert!(live.keywords.lifelink);

    assert_eq!(state.object(kavu).unwrap().owner, D);
    let printed = catalog.ability(&trigger.ability).unwrap();
    let [Operation::Damage { amount, .. }] = printed.instructions.as_slice() else {
        panic!("expected printed Kavu damage instruction");
    };
    assert_eq!(*amount, 4);

    // The ability still waits in the normal trigger queue. A canonical
    // return-to-hand commits its current lifelink facts before clearing them.
    let bounce = ZoneProposal::for_object(&state, kavu, Zone::Hand, None).unwrap();
    let bounced = events::move_zone(&mut state, &catalog, bounce).unwrap();
    assert_eq!(state.object(bounced.object).unwrap().controller, D);
    assert!(state.object(kavu).is_err());

    let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    for (provider_survives, expected) in [(true, 6), (false, 4)] {
        let mut restored = serde_json::from_slice::<Snapshot>(&saved)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        events::validate_trigger_receipt(&restored, &catalog, &trigger).unwrap();
        if !provider_survives {
            let remove_provider =
                ZoneProposal::for_object(&restored, torbran, Zone::Hand, None).unwrap();
            events::move_zone(&mut restored, &catalog, remove_provider).unwrap();
        }
        let source =
            events::damage_source_for_resolution(&restored, &catalog, kavu, Some(occurrence_seal))
                .unwrap()
                .unwrap();
        assert_eq!(source, live);
        assert_eq!(source.controller, A);
        assert!(source.keywords.lifelink);
        let DamageProgress::Complete(draft) = events::prepare_damage_with_catalog(
            &restored,
            &catalog,
            vec![DamageProposal {
                source,
                target: DamageTarget::Object(target),
                amount: *amount,
                combat: false,
            }],
        )
        .unwrap() else {
            panic!("one static addition creates no replacement choice");
        };
        events::commit_damage_with_catalog_cause(&mut restored, &catalog, draft, trigger.discovery)
            .unwrap();
        assert_eq!(restored.object(target).unwrap().marked_damage, expected);
        assert_eq!(restored.player(A).unwrap().life, 40 + expected as i32);
        assert_eq!(restored.player(D).unwrap().life, 40);
        let receipt = events::journal(&restored)
            .iter()
            .find(|event| {
                matches!(
                    event.kind, EventKind::Damage { source: actual, dealt, combat: false, .. }
                        if actual == source && dealt == expected
                )
            })
            .expect("positive actual source damage");
        assert_eq!(receipt.cause, trigger.discovery);
        assert!(events::journal(&restored).iter().any(|event| {
            event.cause == Some(receipt.id)
                && matches!(
                    event.kind, EventKind::LifeGained { seat: A, amount, source: Some(actual) }
                        if amount == expected && actual == source
                )
        }));
    }
}

#[cfg(feature = "native-game")]
mod stateful_receipts {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::artifacts::Catalog;
    use _np_rules_native::game::events::EventKind;
    use _np_rules_native::game::scheduler::{SchedulerEvent, Step};
    use _np_rules_native::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, Offer, Selection, Target, Transition, Viewer,
    };
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn game(active: SeatId, cards: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
        game_from_pack("NP_NATIVE_GAME_PACK_V3", active, cards)
    }

    fn game_from_pack(pack: &str, active: SeatId, cards: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
        let path = std::env::var_os(pack).expect("set the reviewed mechanic pack");
        let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
        let cards = cards
            .iter()
            .map(|(name, owner, zone)| FixtureCard {
                definition: catalog
                    .cards()
                    .find(|card| card.name == *name)
                    .unwrap_or_else(|| panic!("stateful pack has no {name}"))
                    .id
                    .clone(),
                owner: *owner,
                controller: *owner,
                zone: *zone,
                tapped: false,
                commander: false,
            })
            .collect();
        let game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "stateful-event-witness".into(),
                seed: 19,
                first_player: active,
                config: GameConfig::default(),
                players: [A, B]
                    .into_iter()
                    .map(|id| FixturePlayer {
                        label: format!("Seat {}", id.0),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        (catalog, game)
    }

    fn submit(
        game: &mut Game,
        action: impl Fn(&Action) -> bool,
        select: impl Fn(&Offer) -> Selection,
    ) -> Transition {
        let actor = game.decision_owner().expect("current pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| action(&offer.action))
            .unwrap_or_else(|| panic!("missing matching action: {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: select(offer),
        })
        .unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit(
            game,
            |action| matches!(action, Action::Pass),
            |_| Selection::default(),
        )
    }

    fn hand_card(game: &Game, seat: SeatId, name: &str) -> ObjectRef {
        game.observe(Viewer::Seat(seat))
            .unwrap()
            .player(seat)
            .unwrap()
            .hand
            .iter()
            .find(|card| card.name.as_deref() == Some(name))
            .unwrap()
            .reference
    }

    #[test]
    #[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
    fn one_real_destruction_cohort_seals_dies_leave_and_limited_other_observers() {
        let (catalog, mut game) = game(
            B,
            &[
                ("Doomed Dissenter", A, Zone::Battlefield),
                ("Thragtusk", A, Zone::Battlefield),
                ("Morbid Opportunist", A, Zone::Battlefield),
                ("Forest", A, Zone::Library),
                ("Day of Judgment", B, Zone::Hand),
                ("Plains", B, Zone::Battlefield),
                ("Plains", B, Zone::Battlefield),
                ("Plains", B, Zone::Battlefield),
                ("Plains", B, Zone::Battlefield),
            ],
        );
        let day = hand_card(&game, B, "Day of Judgment");
        submit(
            &mut game,
            |action| matches!(action, Action::Cast {source, ..} if *source == day),
            |_| Selection::default(),
        );
        let disaster = (0..8)
            .find_map(|_| {
                let transition = pass(&mut game);
                transition
                    .events
                    .iter()
                    .any(|event| matches!(event.kind, EventKind::ZoneCohort { .. }))
                    .then_some(transition)
            })
            .expect("real stack resolution and committed death cohort");
        let names: Vec<_> = disaster
            .events
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } => {
                    assert_eq!(occurrence.controller, A);
                    Some(catalog.card(&occurrence.card).unwrap().name.as_str())
                }
                _ => None,
            })
            .collect();
        assert_eq!(names.len(), 3);
        assert!(names.contains(&"Doomed Dissenter"));
        assert!(names.contains(&"Thragtusk"));
        assert!(names.contains(&"Morbid Opportunist"));
        let cohort = disaster
            .events
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::ZoneCohort { members } => Some(members),
                _ => None,
            })
            .unwrap();
        assert_eq!(cohort.len(), 2);
        assert!(
            cohort
                .iter()
                .all(|member| disaster.events.iter().any(|event| {
                    event.id == member.event
                        && matches!(
                            event.kind,
                            EventKind::ZoneChanged {
                                origin: Zone::Battlefield,
                                destination: Zone::Graveyard,
                                ..
                            }
                        )
                }))
        );

        let saved = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut game = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
        submit(
            &mut game,
            |action| matches!(action, Action::Choose),
            |offer| {
                let slot = offer
                    .choices
                    .iter()
                    .find(|slot| slot.id == "trigger_order")
                    .expect("exact admitted same-controller order");
                assert_eq!(slot.options.len(), 3);
                Selection {
                    choices: vec![ChoiceInput {
                        slot: slot.id.clone(),
                        values: slot.options.clone(),
                    }],
                }
            },
        );
        for _ in 0..14 {
            if game.observe(Viewer::Spectator).unwrap().stack.is_empty() {
                break;
            }
            pass(&mut game);
        }
        let observed = game.observe(Viewer::Seat(A)).unwrap();
        assert!(observed.stack.is_empty());
        let player = observed.player(A).unwrap();
        assert_eq!(player.battlefield.len(), 2);
        assert!(
            player
                .hand
                .iter()
                .any(|row| row.name.as_deref() == Some("Forest"))
        );
    }

    #[test]
    #[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
    fn real_step_owner_controls_luminarchs_target_nomination() {
        let cards = [
            ("Luminarch Aspirant", A, Zone::Battlefield),
            ("Grizzly Bears", A, Zone::Battlefield),
        ];
        for active in [A, B] {
            let (_, mut game) = game(active, &cards);
            let beginning = (0..8).find_map(|_| {
                let transition = pass(&mut game);
                transition.events.iter().any(|event| matches!(event.kind,
                    EventKind::Scheduler(SchedulerEvent::StepBegan {active: actual, step:Step::BeginningCombat})
                    if actual == active)).then_some(transition)
            }).expect("the actual committed combat step");
            let held = beginning
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. }));
            assert_eq!(held, active == A);
            if active != A {
                continue;
            }

            let bears = game
                .observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .battlefield
                .iter()
                .find(|card| card.name.as_deref() == Some("Grizzly Bears"))
                .unwrap()
                .reference;
            let target = ChoiceValue::Target {
                target: Target::Object { object: bears },
            };
            submit(
                &mut game,
                |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                |offer| {
                    let slot = offer
                        .choices
                        .iter()
                        .find(|slot| slot.accepts(&target))
                        .expect("real accepted creature target");
                    Selection {
                        choices: vec![ChoiceInput {
                            slot: slot.id.clone(),
                            values: vec![target.clone()],
                        }],
                    }
                },
            );
            for _ in 0..8 {
                if game.observe(Viewer::Spectator).unwrap().stack.is_empty() {
                    break;
                }
                pass(&mut game);
            }
            let projected = game.observe(Viewer::Seat(A)).unwrap();
            assert_eq!(projected.visible_card(bears).unwrap().power, Some(3));
        }
    }

    #[test]
    #[ignore = "requires actual Disciplined Duelist and Lightning Bolt in the reviewed V6 pack"]
    fn shield_entry_preserves_first_damage_result_and_expires_before_the_second() {
        use _np_rules_native::game::events::{self, DamageTarget};
        use _np_rules_native::game::scheduler::stack;
        use serde_json::json;

        let (catalog, mut game) = game_from_pack("NP_NATIVE_GAME_PACK_V6", A, &[
            ("Disciplined Duelist", A, Zone::Hand),
            ("Plains", A, Zone::Battlefield),
            ("Island", A, Zone::Battlefield),
            ("Forest", A, Zone::Battlefield),
            ("Lightning Bolt", B, Zone::Hand),
            ("Lightning Bolt", B, Zone::Hand),
            ("Mountain", B, Zone::Battlefield),
            ("Mountain", B, Zone::Battlefield),
        ]);
        let owned = |game: &Game, owner, zone, name: &str, untapped: bool| {
            game.trusted_state().cards().find(|card| {
                card.owner == owner && card.zone == zone
                    && (!untapped || !card.tapped)
                    && catalog.card(&card.definition).is_some_and(|definition| definition.name == name)
            }).expect("actual authorized named card").reference()
        };
        let tap = |game: &mut Game, source| {
            submit(game, |action| matches!(action, Action::Activate { source: actual, .. } if *actual == source),
                |_| Selection::default());
        };
        let resolve = |game: &mut Game| {
            for _ in 0..8 {
                if stack(game.trusted_state()).is_empty() {
                    return;
                }
                pass(game);
            }
            panic!("real stack item failed to resolve");
        };
        for name in ["Plains", "Island", "Forest"] {
            let source = owned(&game, A, Zone::Battlefield, name, true);
            tap(&mut game, source);
        }
        let duelist = hand_card(&game, A, "Disciplined Duelist");
        submit(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == duelist),
            |_| Selection::default());
        resolve(&mut game);
        let duelist = owned(&game, A, Zone::Battlefield, "Disciplined Duelist", false);
        let subject = game.trusted_state().object(duelist).unwrap();
        assert_eq!(subject.counters.get("shield"), Some(&1));
        assert_eq!(subject.marked_damage, 0);
        let before_shield = subject.counters.get("shield").copied();
        let initial = game.snapshot();

        let bolt = |game: &mut Game| {
            if game.decision_owner() == Some(A) {
                pass(game);
            }
            let mountain = owned(game, B, Zone::Battlefield, "Mountain", true);
            tap(game, mountain);
            let bolt = hand_card(game, B, "Lightning Bolt");
            submit(game, |action| matches!(action, Action::Cast { source, .. } if *source == bolt),
                |_| Selection {
                    choices: vec![ChoiceInput {
                        slot: "target_0".into(),
                        values: vec![ChoiceValue::Target { target: Target::Object { object: duelist } }],
                    }],
                });
            resolve(game);
        };
        let before_damage = events::tail(game.trusted_state());
        bolt(&mut game);
        let state = game.trusted_state();
        let subject = state.object(duelist).unwrap();
        assert!(subject.counters.get("shield").is_none());
        assert_eq!(subject.marked_damage, 0);
        let after_shield = subject.counters.get("shield").copied();
        let first = events::events_after(state, before_damage).iter().find(|row| {
            matches!(row.kind, EventKind::Damage { target: DamageTarget::Object(actual), attempted: 3, dealt: 0, .. }
                if actual == duelist)
        }).expect("positive attempted damage fully prevented").id;
        let prevention = events::events_after(state, first).iter().find(|row| {
            row.cause == Some(first) && matches!(row.kind,
                EventKind::DamagePrevented { target: DamageTarget::Object(actual), amount: 3, .. } if actual == duelist)
        }).expect("actual shield prevention").id;
        assert!(events::events_after(state, prevention).iter().any(|row| {
            row.cause == Some(prevention) && matches!(&row.kind,
                EventKind::CounterRemoved { subject, counter, amount: 1, payment: None }
                    if *subject == duelist && counter == "shield")
        }));
        let outcome = events::damage_outcome(state, first).expect("verified damage outcome");
        assert_eq!(outcome.assigned, DamageTarget::Object(duelist));
        assert_eq!(outcome.recipient, outcome.assigned);
        assert_eq!((outcome.attempted, outcome.dealt, outcome.prevented), (3, 0, 3));
        assert_eq!(outcome.replacements, [prevention]);
        let first_checkpoint = game.snapshot();
        let restored = Game::restore(catalog.clone(), first_checkpoint.clone()).unwrap();
        assert_eq!(restored.snapshot(), first_checkpoint);
        assert_eq!(events::damage_outcome(restored.trusted_state(), first), Some(outcome));

        let mut bad_outcome = serde_json::to_value(&first_checkpoint).unwrap();
        let rows = bad_outcome["state"]["events"]["journal"].as_array_mut().unwrap();
        let damage = rows.iter_mut().find(|row| row["id"] == json!(first)).unwrap();
        damage["kind"]["data"]["assigned_target"] = json!(DamageTarget::Player(A));
        let bad_outcome: super::Snapshot = serde_json::from_value(bad_outcome).unwrap();
        let rejected = Game::restore(catalog.clone(), bad_outcome).err().expect("wrong original target");

        let before_second = events::tail(game.trusted_state());
        bolt(&mut game);
        let state = game.trusted_state();
        assert!(events::events_after(state, before_second).iter().any(|row|
            matches!(row.kind, EventKind::Damage { target: DamageTarget::Object(actual), dealt: 3, .. } if actual == duelist)
        ));
        assert!(state.object(duelist).is_err());
        assert_eq!(owned(&game, A, Zone::Graveyard, "Disciplined Duelist", false).id, duelist.id);
        assert_ne!(game.snapshot(), initial);
        if let Some(output) = std::env::var_os("NP_NATIVE_FIELD_EVIDENCE_DIR") {
            use std::io::Write;
            let path = std::path::PathBuf::from(output).join("shield-damage-outcomes.json");
            let restored = events::damage_outcome(restored.trusted_state(), first).unwrap();
            let raw = json!({
                "entry": { "shield": before_shield },
                "current": { "shield": after_shield, "attempted": restored.attempted,
                    "dealt": restored.dealt, "prevented": restored.prevented },
                "restored": { "same_assigned_recipient": restored.assigned == restored.recipient },
                "refused": { "original_recipient": rejected.code },
            });
            std::fs::OpenOptions::new().create_new(true).write(true).open(path).unwrap()
                .write_all(&serde_json::to_vec_pretty(&raw).unwrap()).unwrap();
        }
    }

    #[test]
    #[ignore = "requires the reviewed real-card V3 pack in NP_NATIVE_GAME_PACK_V3"]
    fn real_tapped_entry_is_committed_before_any_mana_offer() {
        let (_, mut game) = game(
            A,
            &[
                ("Fire Diamond", A, Zone::Hand),
                ("Mountain", A, Zone::Battlefield),
                ("Mountain", A, Zone::Battlefield),
            ],
        );
        let diamond = hand_card(&game, A, "Fire Diamond");
        submit(
            &mut game,
            |action| matches!(action, Action::Cast {source, ..} if *source == diamond),
            |_| Selection::default(),
        );
        let entered = (0..8)
            .find_map(|_| {
                let transition = pass(&mut game);
                transition
                    .events
                    .iter()
                    .find_map(|event| match &event.kind {
                        EventKind::ZoneChanged {
                            destination: Zone::Battlefield,
                            entry: Some(entry),
                            ..
                        } if entry.name == "Fire Diamond" => Some(entry.reference),
                        _ => None,
                    })
            })
            .expect("actual Fire Diamond arrival");
        let visible = game.observe(Viewer::Seat(A)).unwrap();
        assert!(visible.visible_card(entered).unwrap().tapped);
        assert!(
            visible
                .decision
                .unwrap()
                .offers
                .iter()
                .all(|offer| !matches!(
                    offer.action, Action::Activate { source, .. } if source == entered
                ))
        );
    }
}

#[test]
#[ignore = "requires the reviewed actual V6 Commander registrations"]
fn registered_opening_and_draw_seal_the_actual_event_clock_and_private_owner() {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::scheduler::{SchedulerEvent, Step};
    use _np_rules_native::game::state::{RegisteredMatchSetup, RegisteredSeatSetup};
    use _np_rules_native::game::wire::{Action, Command, Selection, Viewer};
    use std::sync::Arc;

    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6").expect("exact V6 reviewed pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let players = [(A, "The Runebinder"), (B, "The Wild Stampede")]
        .into_iter()
        .map(|(seat, deck)| RegisteredSeatSetup {
            label: format!("Seat {}", seat.0),
            registration_id: catalog
                .registered_decks()
                .iter()
                .find(|registration| registration.name == deck)
                .expect("ordinary registered Commander deck")
                .id.clone(),
        })
        .collect();
    let mut game = Game::create_registered(catalog.clone(), RegisteredMatchSetup {
        game_id: "registered-event-clock-and-draw".into(),
        seed: 6173001,
        first_player: A,
        config: GameConfig {
            first_player_draws_on_turn_one: Some(true),
            auto_pass_empty_priority: Some(false),
            ..GameConfig::default()
        },
        players,
    }).unwrap();

    let initial = events::journal(game.trusted_state()).iter().find(|row|
        matches!(row.kind, EventKind::CardDrawn { seat: A, facts: None })
    ).expect("actual opening deal");
    let opening = initial.id;
    let setup_time = events::event_time(game.trusted_state(), opening).unwrap();
    let setup_draw = events::owner_draw_occurrence(game.trusted_state(), &Viewer::Seat(A), opening).unwrap();
    assert_eq!((setup_time.revision, setup_time.turn_sequence, setup_time.step_occurrence), (0, 0, 0));
    assert_eq!((setup_time.active_player, setup_time.phase, setup_time.step),
        (None, events::EventTimePhase::Setup, Step::Opening));
    assert_eq!(setup_draw.reason, events::DrawReason::Opening(events::OpeningDrawReason::OpeningHand));
    assert!(setup_draw.facts.is_none());

    fn offered(game: &Game, action: impl Fn(&Action) -> bool) -> Command {
        let pilot = game.decision_owner().expect("current actual actor");
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        Command {
            pilot,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: decision.offers.iter().find(|row| action(&row.action)).unwrap().id,
            selection: Selection::default(),
        }
    }
    for _ in 0..2 {
        game.submit(&offered(&game, |action| matches!(action, Action::Keep))).unwrap();
    }

    let mut last = None;
    for _ in 0..6 {
        if events::journal(game.trusted_state()).iter().any(|row|
            matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) })) {
            break;
        }
        let command = offered(&game, |action| matches!(action, Action::Pass));
        game.submit(&command).unwrap();
        last = Some(command);
    }
    let state = game.trusted_state();
    let draw = events::journal(state).iter().find(|row|
        matches!(row.kind, EventKind::CardDrawn { seat: A, facts: Some(_) })
    ).expect("actual in-game draw");
    let movement = events::event_at(state, draw.cause.unwrap()).unwrap();
    let step = events::event_at(state, movement.cause.unwrap()).unwrap();
    assert!(matches!(step.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::Draw })));
    let draw_time = events::event_time(state, draw.id).unwrap();
    assert_eq!(draw_time, events::event_time(state, step.id).unwrap());
    assert_eq!((draw_time.turn_sequence, draw_time.active_player, draw_time.step, draw_time.phase),
        (1, Some(A), Step::Draw, events::EventTimePhase::Beginning));
    assert!(draw_time.step_occurrence > setup_time.step_occurrence && draw_time.revision > setup_time.revision);
    assert_eq!(events::event_time(state, opening), Some(setup_time));

    let owner = events::owner_draw_occurrence(state, &Viewer::Seat(A), draw.id).unwrap();
    let facts = owner.facts.unwrap();
    assert_eq!((facts.turn, facts.ordinal, facts.own_step_ordinal), (1, 1, Some(1)));
    assert_eq!(owner.reason, events::DrawReason::Occurrence(Some(step.id)));
    let opponent_has_draw = events::owner_draw_occurrence(state, &Viewer::Seat(B), draw.id).is_some();
    let spectator_has_draw = events::owner_draw_occurrence(state, &Viewer::Spectator, draw.id).is_some();
    assert!(!opponent_has_draw);
    assert!(!spectator_has_draw);
    assert!(game.observe(Viewer::Seat(B)).unwrap().visible_card(owner.object).is_none());
    assert!(game.observe(Viewer::Seat(A)).unwrap().visible_card(owner.object).is_some());
    let event_changes = events::event_changes(state, movement.id).unwrap();
    assert_eq!(event_changes.players, [A]);
    assert!(event_changes.objects.is_empty());
    assert_eq!(events::hand_change_owner(state, movement.id), Some(A));

    let draw_id = draw.id;
    let movement_id = movement.id;
    let checkpoint = game.snapshot();
    let restored = Game::restore(catalog.clone(), checkpoint.clone()).unwrap();
    assert_eq!(restored.snapshot(), checkpoint);
    assert_eq!(events::event_time(restored.trusted_state(), draw_id), Some(draw_time));
    let restored_owner = events::owner_draw_occurrence(restored.trusted_state(), &Viewer::Seat(A), draw_id);
    assert_eq!(restored_owner.as_ref(), Some(&owner));
    let mut bad_clock = serde_json::to_value(&checkpoint).unwrap();
    bad_clock["state"]["events"]["event_time"]["segments"][0]["time"]["step_occurrence"] = json!(1);
    let bad_clock: Snapshot = serde_json::from_value(bad_clock).unwrap();
    let refused_clock = Game::restore(catalog.clone(), bad_clock).err().expect("tampered clock is refused");

    let mut bad_owner = serde_json::to_value(&checkpoint).unwrap();
    bad_owner["state"]["events"]["private_zone_links"][movement_id.0.to_string().as_str()]["owner"] = json!(B);
    let bad_owner: Snapshot = serde_json::from_value(bad_owner).unwrap();
    let refused_owner = Game::restore(catalog, bad_owner).err().expect("tampered owner is refused");
    let stale = last.expect("actual command before the in-game draw");
    let refused_stale = game.submit(&stale).err().expect("actual stale command is refused");
    let unchanged = game.snapshot() == checkpoint;
    assert!(unchanged);

    if let Some(output) = std::env::var_os("NP_NATIVE_FIELD_EVIDENCE_DIR") {
        let raw = json!({
            "opening": {
                "event_id": opening,
                "time": setup_time,
                "draw_ordinal": setup_draw.facts,
            },
            "current": {
                "event_id": draw_id,
                "time": draw_time,
                "draw_ordinal": facts,
                "movement": movement_id,
                "changed_players": event_changes.players,
                "changed_objects": event_changes.objects,
            },
            "outside_scope": {
                "opponent_has_draw": opponent_has_draw,
                "spectator_has_draw": spectator_has_draw,
            },
            "restored": {
                "time": events::event_time(restored.trusted_state(), draw_id),
                "draw_ordinal": restored_owner.and_then(|draw| draw.facts),
            },
            "refused": {
                "clock": refused_clock.code,
                "owner": refused_owner.code,
                "stale_command": refused_stale.code,
                "unchanged": unchanged,
            },
        });
        use std::io::Write;
        let path = std::path::PathBuf::from(output).join("registered-event-clock-draw.json");
        std::fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(path)
            .unwrap()
            .write_all(&serde_json::to_vec_pretty(&raw).unwrap())
            .unwrap();
    }
}

mod v6_event_witnesses {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::artifacts::trigger::PlayerRelation;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog,
        ControllerRelation, Keyword, ManaColor, ManaCost, ObjectPredicate, Operation,
        TargetRequirement, TriggerEvent,
    };
    use _np_rules_native::game::combat::declaration_slot_id;
    use _np_rules_native::game::events::{
        self, Cardinality, DamageModifierEffect, DamageProgress, DamageProposal, DamageScope,
        DamageSource, DamageTarget, EventKind, InterveningCondition, NewDamageModifier,
        PreventionAmount, SelfCombatDamageRecipient, SourceColors, SourceRoster, StepPlayer,
        SubjectRelation, Subscription, Timing, TriggerContext, UsageLimit, ZoneProposal,
        ZoneTiming,
    };
    use _np_rules_native::game::scheduler::{self, SchedulerEvent, Step};
    use _np_rules_native::game::state::{
        AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId,
        Snapshot, State, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Transition, Viewer,
    };
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    const WATCHER: &str = "61000000-0000-0000-0000-000000000001";
    const INSTANT_SPELL: &str = "61000000-0000-0000-0000-000000000002";
    const CREATURE_A: &str = "61000000-0000-0000-0000-000000000003";
    const CREATURE_B: &str = "61000000-0000-0000-0000-000000000004";
    const EQUIPMENT: &str = "61000000-0000-0000-0000-000000000005";
    const MOUNTAIN: &str = "61000000-0000-0000-0000-000000000006";
    const FOREST: &str = "61000000-0000-0000-0000-000000000007";
    const GOBLIN: &str = "61000000-0000-0000-0000-000000000008";
    const ELF: &str = "61000000-0000-0000-0000-000000000009";
    const BLINK_WATCHER: &str = "61000000-0000-0000-0000-00000000000a";
    const BLOCKER: &str = "61000000-0000-0000-0000-00000000000b";
    const OBJECT_AURA: &str = "61000000-0000-0000-0000-00000000000c";
    const PLAYER_AURA: &str = "61000000-0000-0000-0000-00000000000d";

    fn write_canonical(value: &Value, bytes: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                bytes.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
                for (index, (key, value)) in fields.into_iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    serde_json::to_writer(&mut *bytes, key).unwrap();
                    bytes.push(b':');
                    write_canonical(value, bytes);
                }
                bytes.push(b'}');
            }
            Value::Array(values) => {
                bytes.push(b'[');
                for (index, value) in values.iter().enumerate() {
                    if index != 0 {
                        bytes.push(b',');
                    }
                    write_canonical(value, bytes);
                }
                bytes.push(b']');
            }
            _ => serde_json::to_writer(bytes, value).unwrap(),
        }
    }

    fn canonical_sha256(value: &Value, omitted_field: &str) -> String {
        let mut payload = value.clone();
        if !omitted_field.is_empty() {
            payload.as_object_mut().unwrap().remove(omitted_field);
        }
        let mut bytes = Vec::new();
        write_canonical(&payload, &mut bytes);
        digest(&SHA256, &bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }

    fn pin() -> String {
        "1".repeat(64)
    }

    fn card_provenance() -> CardProvenance {
        let hash = pin();
        CardProvenance {
            oracle_source_hash: hash.clone(),
            rulings_source_hash: hash.clone(),
            card_program_fingerprint: hash,
            commander_legal: true,
        }
    }

    fn spell_ability(id: &str, targets: Vec<TargetRequirement>, instructions: Vec<Operation>) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn triggered_ability(id: &str, suffix: &str, subscription: Subscription, instructions: Vec<Operation>) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:{suffix}"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            },
            targets: Vec::new(),
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn is_ordinary_equip(ability: &AbilityDefinition) -> bool {
        let expected_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery
                && activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack
                && !activation.cost.tap_source
                && !activation.cost.sacrifice_source
                && activation.requirements.is_empty()
                && activation.spend_restriction.is_none())
            && ability.targets.as_slice() == [expected_target]
            && matches!(ability.instructions.as_slice(), [Operation::AttachSource { target: 0 }])
    }

    fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Arc<Catalog> {
        fixture_catalog_v6_with_tokens(cards, vec![])
    }

    fn fixture_catalog_v6_with_tokens(
        cards: Vec<CardDefinition>,
        tokens: Vec<_np_rules_native::game::artifacts::TokenDefinition>,
    ) -> Arc<Catalog> {
        let hash = pin();
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_card_rows = raw_cards.as_array().unwrap();
        let mut slot_cards = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(raw_card_rows) {
            let raw_abilities = raw_card["abilities"].as_array().unwrap();
            let mut slots = Vec::new();
            for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                let cycling = matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::CyclingHand
                );
                let linked_boundary = ability.instructions.iter().any(|operation| matches!(operation,
                    Operation::ScheduleDelayedTrigger { timing:
                        _np_rules_native::game::artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextEndStep
                        | _np_rules_native::game::artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextCombat, .. }
                    | Operation::ReturnDelayedLinkedCohort { .. }
                ));
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": linked_boundary.then_some(1u32),
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": cycling,
                        "wire_sha256": canonical_sha256(raw_ability, "")
                    }
                }));
            }
            let has_equip = card.abilities.iter().any(is_ordinary_equip);
            if !card.keywords.is_empty() || has_equip {
                slots.push(json!({
                    "key": format!("{}:keywords", card.id),
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "printed_keywords",
                        "keywords": card.keywords,
                        "equip": has_equip
                    }
                }));
            }
            if let Some(aura) = &card.aura_enchant {
                slots.push(json!({
                    "key": aura.ability,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "aura_enchant"
                    }
                }));
            }
            slot_cards.push(json!({
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": hash,
                "implicit_permanent_spell": false,
                "slots": slots
            }));
        }
        let mut source_slots = json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": slot_cards
        });
        source_slots["receipt_sha256"] = canonical_sha256(&source_slots, "receipt_sha256").into();
        let programs: Vec<_> = cards
            .iter()
            .map(|card| json!([card.id, card.source.card_program_fingerprint]))
            .collect();
        let card_programs_sha256 = canonical_sha256(
            &json!({ "profile": "commander_review", "programs": programs }),
            "",
        );
        let mut pack = json!({
            "schema_version": 6,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v54",
                "card_program_schema_version": 2,
                "profile": "commander_review",
                "rules_source_sha256": hash,
                "oracle_source_sha256": hash,
                "rulings_source_sha256": hash,
                "capability_registry_fingerprint": hash,
                "capability_evidence_fingerprint": hash,
                "authoring_inputs_sha256": hash,
                "producer_extension_sha256": hash,
                "profile_receipt": {
                    "profile": "commander_review",
                    "card_programs_sha256": card_programs_sha256
                }
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": tokens,
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn creature_def(
        id: &str,
        name: &str,
        subtypes: &[&str],
        power: i32,
        toughness: i32,
        color: ManaColor,
        keywords: Vec<Keyword>,
        extra_abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        let mut abilities = vec![spell_ability(id, Vec::new(), Vec::new())];
        abilities.extend(extra_abilities);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.iter().map(|s| (*s).into()).collect(),
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost { generic: 0, colored }),
            aura_enchant: None,
            abilities,
            source: card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn basic_land_def(id: &str, name: &str, color: ManaColor) -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![name.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(
                            _np_rules_native::game::artifacts::ManaOutput::FixedBundle(bundle),
                        ),
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn equipment_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            saga_final_chapter: None,
            subtypes: vec!["equipment".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell_ability(id, Vec::new(), Vec::new()),
                AbilityDefinition {
                    id: format!("{id}:equip"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Sorcery,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 1,
                                    colored: [0; 6],
                                },
                                tap_source: false,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: vec![TargetRequirement::Object {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    }],
                    instructions: vec![Operation::AttachSource { target: 0 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: card_provenance(),
        }
    }

    fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn game_with(catalog: Arc<Catalog>, cards: Vec<FixtureCard>) -> Game {
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "v6-event-witness".into(),
                seed: 101,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Transition {
        let actor = game.decision_owner().expect("current pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        })
        .unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit_matching(game, |action| *action == Action::Pass, Vec::new())
    }

    fn pass_round(game: &mut Game, order: [SeatId; 2]) -> Transition {
        assert_eq!(game.decision_owner(), Some(order[0]));
        pass(game);
        assert_eq!(game.decision_owner(), Some(order[1]));
        pass(game)
    }

    fn find_ref(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|card| card.owner == seat && card.zone == zone && card.definition == definition)
            .unwrap()
            .reference()
    }

    fn resolve_stack(game: &mut Game) {
        for _ in 0..16 {
            if scheduler::stack(game.trusted_state()).is_empty() {
                return;
            }
            pass(game);
        }
        panic!("stack did not settle");
    }


    #[test]
    fn entrant_power_draw_or_counters_uses_the_entrant_and_replays() {
        use _np_rules_native::game::artifacts::instruction::{CounterKind, EntrantPowerEffect};
        let trigger = triggered_ability(WATCHER, "entrant-power", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, intervening: None, limit: None,
        }, vec![Operation::EntrantPower {
            effect: EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters,
        }]);
        let catalog = fixture_catalog_v6(vec![
            creature_def(WATCHER, "Entry watcher", &[], 1, 1, ManaColor::Red, vec![], vec![trigger]),
            creature_def(CREATURE_A, "Low power", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "High power", &[], 3, 2, ManaColor::Red, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        for (entrant, expect_draw) in [(CREATURE_A, false), (CREATURE_B, true)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(entrant, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            fund_red_casts(&mut game, 1);
            let source = find_ref(&game, A, Zone::Hand, entrant);
            submit_matching(&mut game, |action|
                matches!(action, Action::Cast { source: announced, .. } if *announced == source),
                Vec::new());
            pass_round(&mut game, [A, B]);
            let [trigger] = scheduler::stack(game.trusted_state()) else {
                panic!("missing entrant trigger")
            };
            assert!(matches!(trigger.trigger_context, TriggerContext::SubscribedZone { subject, .. }
                if subject.id == source.id));
            let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut replay);
            assert_eq!(game.snapshot(), replay.snapshot());
            let current = find_ref(&game, A, Zone::Battlefield, entrant);
            assert_eq!(game.trusted_state().counter_kind_count(current, CounterKind::PlusOnePlusOne).unwrap(),
                if expect_draw { 0 } else { 2 });
            assert_eq!(game.trusted_state().objects_in(A, Zone::Hand).len(), usize::from(expect_draw));
        }
    }

    #[test]
    fn entry_adjusts_each_existing_counter_kind_once_and_replays() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::wire::ErrorCode;
        let mut builder = red_untargeted_instant(0);
        builder.abilities[0].targets = vec![TargetRequirement::Creature];
        builder.abilities[0].instructions = vec![
            Operation::AddCounters { target: 0, kind: CounterKind::PlusOnePlusOne, count: 1 },
            Operation::AddCounters { target: 0, kind: CounterKind::Charge, count: 1 },
        ];
        let mut trigger = triggered_ability(CREATURE_A, "adjust-entry", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, intervening: None, limit: None,
        }, vec![Operation::AdjustTargetCounterKinds]);
        trigger.targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
        }];
        let catalog = fixture_catalog_v6(vec![
            builder,
            creature_def(CREATURE_A, "Adjust counters", &[], 1, 1, ManaColor::Red, vec![], vec![trigger]),
            creature_def(CREATURE_B, "Target", &[], 3, 3, ManaColor::Red, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(CREATURE_A, A, Zone::Hand),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(CREATURE_B, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        let target = find_ref(&game, B, Zone::Battlefield, CREATURE_B);
        let target_input = || ChoiceInput {
            slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Object { object: target } }],
        };
        fund_red_casts(&mut game, 2);
        let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        submit_matching(&mut game, |action|
            matches!(action, Action::Cast { source: announced, .. } if *announced == source),
            vec![target_input()]);
        resolve_stack(&mut game);
        let entrant = find_ref(&game, A, Zone::Hand, CREATURE_A);
        submit_matching(&mut game, |action|
            matches!(action, Action::Cast { source: announced, .. } if *announced == entrant), Vec::new());
        pass_round(&mut game, [A, B]);
        submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }), vec![target_input()]);
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let [offer] = decision.offers.as_slice() else { panic!("missing counter-kind reply") };
        let [slot] = offer.choices.as_slice() else { panic!("expected one counter-kind selection") };
        assert_eq!((slot.min, slot.max, slot.options.len()), (2, 2, 4));
        let command = |ids: [&str; 2]| Command {
            pilot: A, decision_id: decision.id, expected_revision: decision.revision, offer_id: offer.id,
            selection: Selection { choices: vec![ChoiceInput {
                slot: slot.id.clone(),
                values: ids.into_iter().map(|id| ChoiceValue::Option { id:id.into() }).collect(),
            }] },
        };
        let held = game.snapshot();
        assert_eq!(game.submit(&command(["add:charge", "remove:charge"])).unwrap_err().code,
            ErrorCode::InvalidSelection);
        assert_eq!(held, game.snapshot());
        let mut replay = Game::restore(catalog, held).unwrap();
        let choose = command(["add:charge", "remove:+1/+1"]);
        game.submit(&choose).unwrap();
        replay.submit(&choose).unwrap();
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.trusted_state().counter_kind_count(target, CounterKind::Charge).unwrap(), 2);
        assert_eq!(game.trusted_state().counter_kind_count(target, CounterKind::PlusOnePlusOne).unwrap(), 0);
    }

    #[test]
    fn delayed_linked_blink_uses_actual_boundary_and_counter_on_returned_creatures() {
        use _np_rules_native::game::artifacts::instruction::{LinkedBlinkSubject, LinkedExileSubject};
        use _np_rules_native::game::state::ExileLinkLifetime;

        let selection = LinkedBlinkSubject::ControlledPermanent;
        let mut spell = red_untargeted_instant(0);
        let parent = format!("{INSTANT_SPELL}:spell:front");
        let child = format!("{parent}:delayed:1");
        let mut schedule = spell_ability(INSTANT_SPELL, vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
        }], vec![
            Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::DelayedBlinkSet { selection } },
            Operation::ScheduleDelayedTrigger { timing: selection.timing(), ability_id: child.clone(),
                bind_source: true, object_binding: None },
        ]);
        schedule.id = parent;
        let mut companion = spell_ability(INSTANT_SPELL, vec![],
            vec![Operation::ReturnDelayedLinkedCohort { arrival: selection.arrival() }]);
        companion.id = child;
        companion.kind = AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary };
        spell.abilities = vec![schedule, companion];
        let catalog = fixture_catalog_v6(vec![
            spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            equipment_def(EQUIPMENT, "Equipment"),
            creature_def(CREATURE_A, "Creature", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        for (id, expected_counters) in [(CREATURE_A, 1), (EQUIPMENT, 0)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(id, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Battlefield),
            ]);
            let before = find_ref(&game, A, Zone::Battlefield, id);
            let opponent = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
            let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            fund_red_casts(&mut game, 1);
            let actor = game.observe(Viewer::Seat(A)).unwrap();
            let offer = actor.decision.unwrap().offers.into_iter().find(|offer|
                matches!(offer.action, Action::Cast { source: candidate, .. } if candidate == source)).unwrap();
            assert!(!offer.choices[0].options.contains(&ChoiceValue::Target {
                target: Target::Object { object: opponent },
            }));
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source: candidate, .. }
                if *candidate == source), vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: before } }],
            }]);
            resolve_stack(&mut game);
            let exiled = find_ref(&game, A, Zone::Exile, id);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            for _ in 0..32 {
                if !scheduler::stack(game.trusted_state()).is_empty() {
                    break;
                }
                let actor = game.decision_owner().unwrap();
                let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
                if decision.offers.iter().any(|offer| offer.action == Action::Pass) {
                    pass(&mut game);
                } else {
                    submit_matching(&mut game, |action| matches!(action,
                        Action::DeclareAttackers | Action::DeclareBlockers), vec![]);
                }
            }
            assert!(!scheduler::stack(game.trusted_state()).is_empty());
            assert_eq!(find_ref(&game, A, Zone::Exile, id), exiled);
            resolve_stack(&mut game);
            let after = find_ref(&game, A, Zone::Battlefield, id);
            assert_ne!(after, before);
            assert_ne!(after, exiled);
            assert_eq!(game.trusted_state().counter_count(after, "+1/+1").unwrap(), expected_counters);
            assert_eq!(find_ref(&game, B, Zone::Battlefield, CREATURE_A), opponent);
        }
    }

    #[test]
    fn entrant_linked_exile_requires_two_other_creatures_and_returns_on_departure() {
        use _np_rules_native::game::artifacts::instruction::LinkedExileSubject;
        use _np_rules_native::game::events::EntryComparison;
        use _np_rules_native::game::state::ExileLinkLifetime;

        let mut watcher = equipment_def(WATCHER, "Entrant watcher");
        watcher.abilities.truncate(1);
        watcher.subtypes.clear();
        watcher.abilities.push(triggered_ability(WATCHER, "watch_entry",
            EntryComparison::TwoOtherCreatures.subscription(),
            vec![Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::ZoneEntrant }]));
        let mut removal = red_untargeted_instant(0);
        removal.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        removal.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() } }];
        removal.abilities[0].instructions = vec![Operation::Destroy { target: 0 }];
        let catalog = fixture_catalog_v6(vec![
            watcher, removal, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Entering creature", &[], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Other creature", &[], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        for others in [1, 2] {
            let mut cards = vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Hand),
            ];
            cards.extend((0..others).map(|_| fixture_card(CREATURE_B, B, Zone::Battlefield)));
            let mut game = game_with(catalog.clone(), cards);
            fund_red_casts(&mut game, 1);
            let entrant = find_ref(&game, A, Zone::Hand, CREATURE_A);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. }
                if *source == entrant), vec![]);
            pass_round(&mut game, [A, B]);
            if others == 1 {
                assert!(scheduler::stack(game.trusted_state()).is_empty());
                find_ref(&game, A, Zone::Battlefield, CREATURE_A);
                continue;
            }
            assert!(!scheduler::stack(game.trusted_state()).is_empty());
            let arrival = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            resolve_stack(&mut game);
            find_ref(&game, A, Zone::Exile, CREATURE_A);
            let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let removal = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. }
                if *source == removal), vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: watcher } }],
            }]);
            resolve_stack(&mut game);
            assert_ne!(find_ref(&game, A, Zone::Battlefield, CREATURE_A), arrival);
            assert_eq!(game.trusted_state().cards().filter(|card|
                card.zone == Zone::Battlefield && card.definition == CREATURE_B).count(), 2);
        }
    }

    #[test]
    fn immediate_linked_blink_draws_only_for_the_qualifying_arrival() {
        use _np_rules_native::game::artifacts::instruction::LinkedExileSubject;
        use _np_rules_native::game::state::ExileLinkLifetime;

        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            },
        }];
        spell.abilities[0].instructions = vec![
            Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] } },
            Operation::ReturnLinkedWithSubtypeDraw {
                subtypes: ["bird", "frog", "otter", "rat"].map(str::to_owned).to_vec(),
            },
        ];
        let catalog = fixture_catalog_v6(vec![
            spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Bird", &["bird"], 2, 2, ManaColor::Red, vec![], vec![]),
            creature_def(CREATURE_B, "Bear", &["bear"], 2, 2, ManaColor::Red, vec![], vec![]),
        ]);
        for (id, expected_cards) in [(CREATURE_A, 1), (CREATURE_B, 0)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(id, A, Zone::Battlefield),
            ]);
            let before = find_ref(&game, A, Zone::Battlefield, id);
            let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            fund_red_casts(&mut game, 1);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source: candidate, .. }
                if *candidate == source), vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: before } }],
            }]);
            let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut replay);
            assert_eq!(game.snapshot(), replay.snapshot());
            let returned = find_ref(&game, A, Zone::Battlefield, id);
            assert_eq!(returned.incarnation, before.incarnation + 2);
            assert!(events::journal(game.trusted_state()).iter().any(|row| matches!(&row.kind,
                EventKind::ZoneChanged { from: None, origin: Zone::Exile, to: Some(object),
                    destination: Zone::Battlefield, .. } if *object == returned)));
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, expected_cards);
        }
    }

    #[test]
    fn qualified_recipient_attack_preserves_distinct_opponents() {
        use _np_rules_native::game::artifacts::object_predicate::PowerBound;
        use _np_rules_native::game::events::AttackSubject;

        let watcher = creature_def(
            WATCHER, "Recipient Watcher", &[], 2, 4, ManaColor::White, Vec::new(),
            vec![triggered_ability(WATCHER, "watch_attacked_recipient",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedPlayerOrPlaneswalker {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                power: Some(PowerBound::AtMost(1)),
                                ..ObjectPredicate::default()
                            },
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let small = creature_def(
            CREATURE_A, "Small Scout", &[], 1, 1, ManaColor::White, Vec::new(), Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            watcher, small, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let third = SeatId(2);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "qualified-attack-recipient".into(),
            seed: 101,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        }).unwrap();
        let mut scouts = game.trusted_state().cards()
            .filter(|card| card.definition == CREATURE_A)
            .map(|card| card.reference())
            .collect::<Vec<_>>();
        scouts.sort_unstable();
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        for _ in 0..20 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers {
                break;
            }
            pass(&mut game);
        }
        let hand_before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
        let receipt = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            [(watcher, B), (scouts[0], B), (scouts[1], B), (scouts[2], third)]
                .into_iter().map(|(attacker, seat)| ChoiceInput {
                    slot: declaration_slot_id(attacker),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
                }).collect(),
        );
        let declaration = receipt.events.iter().find(|event|
            matches!(event.kind, EventKind::Combat(_np_rules_native::game::combat::CombatEvent::AttackersDeclared { .. })))
            .unwrap();
        let mut seen = Vec::new();
        for event in &receipt.events {
            let EventKind::TriggerDiscovered { occurrence } = &event.kind else {
                continue;
            };
            let TriggerContext::Attack { attacker, recipient, .. } = occurrence.context else {
                panic!("attack trigger requires its first qualifying member");
            };
            assert_eq!(event.cause, Some(declaration.id));
            assert_ne!(attacker, watcher);
            _np_rules_native::game::events::validate_trigger_receipt(game.trusted_state(), &catalog, occurrence).unwrap();
            seen.push(recipient.defending_player());
        }
        seen.sort_unstable();
        assert_eq!(seen, [B, third]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        if let Some(slot) = decision.offers.iter().find(|offer| offer.action == Action::Choose)
            .and_then(|offer| offer.choices.iter().find(|slot| slot.id == "trigger_order"))
        {
            assert_eq!(slot.options.len(), 2);
            submit_matching(&mut game, |action| *action == Action::Choose, vec![ChoiceInput {
                slot: slot.id.clone(),
                values: slot.options.clone(),
            }]);
        }
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 2);
        resolve_stack(&mut game);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, hand_before + 2);
    }

    #[test]
    fn command_attack_observer_uses_exact_zone_and_declaration_receipt() {
        use _np_rules_native::game::events::AttackSubject;

        let watcher = creature_def(
            WATCHER, "Command Attack Watcher", &[], 3, 3, ManaColor::White, Vec::new(),
            vec![triggered_ability(WATCHER, "command_attack",
                Subscription {
                    source: SourceRoster::Command,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedDeclaration {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                subtypes_all: vec!["knight".into()],
                                ..ObjectPredicate::default()
                            },
                            minimum: 1,
                        },
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceInZone { zone: Zone::Command }),
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let knight = creature_def(
            CREATURE_A, "Fixture Knight", &["knight"], 1, 1, ManaColor::White, Vec::new(), Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            watcher, knight, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);

        for zone in [Zone::Command, Zone::Battlefield, Zone::Graveyard] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, zone),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            let source = find_ref(&game, A, zone, WATCHER);
            let attacks = game.trusted_state().cards()
                .filter(|card| card.definition == CREATURE_A)
                .map(|card| ChoiceInput {
                    slot: declaration_slot_id(card.reference()),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
                }).collect();
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers {
                    break;
                }
                pass_round(&mut game, [A, B]);
            }
            let receipt = submit_matching(&mut game, |action| *action == Action::DeclareAttackers, attacks);
            let occurrences = receipt.events.iter().filter_map(|event| {
                if let EventKind::TriggerDiscovered { occurrence } = &event.kind {
                    Some(occurrence)
                } else {
                    None
                }
            }).collect::<Vec<_>>();
            assert_eq!(occurrences.len(), usize::from(zone == Zone::Command));
            if let [occurrence] = occurrences.as_slice() {
                assert_eq!(occurrence.source, Some(source));
                assert_eq!(occurrence.controller, A);
                _np_rules_native::game::events::validate_trigger_receipt(game.trusted_state(), &catalog, occurrence).unwrap();
                let mut forged = (**occurrence).clone();
                let TriggerContext::Attack { member, .. } = &mut forged.context else {
                    panic!("expected attack context");
                };
                *member += 1;
                assert!(_np_rules_native::game::events::validate_trigger_receipt(
                    game.trusted_state(), &catalog, &forged,
                ).is_err());
                let hand_before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
                let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
                resolve_stack(&mut game);
                assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, hand_before + 1);
            }
        }
    }






    #[test]
    fn combat_prevention_freeze_keeps_vigilant_attacker_untapped_and_seals_only_combat_members() {
        use _np_rules_native::game::artifacts::instruction::{
            DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject, UntapSnapshotScope,
        };
        let mut spell=red_untargeted_instant(0);
        spell.mana_cost=Some(ManaCost { generic: 0, colored: [0; 6] });
        let id=spell.id.clone();
        spell.abilities=vec![spell_ability(&id,vec![],vec![
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any, mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat, application_group: None, scope: None,
                aftermath: None,
            },
            Operation::ProhibitUntapSnapshot { scope: UntapSnapshotScope::AttackingCreatures },
        ])];
        let creature=creature_def(CREATURE_A,"Vigilance Witness",&[],1,3,ManaColor::Green,
            vec![Keyword::Vigilance],Vec::new());
        let catalog=fixture_catalog_v6(vec![spell,creature,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut game=game_with(catalog.clone(),vec![
            fixture_card(&id,A,Zone::Hand), fixture_card(CREATURE_A,A,Zone::Battlefield),
            fixture_card(CREATURE_A,B,Zone::Battlefield), fixture_card(MOUNTAIN,A,Zone::Library),
        ]);
        let attacker=find_ref(&game,A,Zone::Battlefield,CREATURE_A);
        let idle=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game,[A,B]);
        }
        submit_matching(&mut game,|action| *action == Action::DeclareAttackers,
            vec![ChoiceInput { slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }]);
        let source=find_ref(&game,A,Zone::Hand,&id);
        submit_matching(&mut game,|action| matches!(action,Action::Cast { source: actual, .. } if *actual==source),vec![]);
        resolve_stack(&mut game);
        let game=Game::restore(catalog,game.snapshot()).unwrap();
        let attacker=game.trusted_state().object(attacker).unwrap();
        assert_eq!(attacker.next_untap_skip_steps,1);
        assert!(!attacker.tapped);
        assert_eq!(game.trusted_state().object(idle).unwrap().next_untap_skip_steps,0);
    }

    #[test]
    fn fixed_color_mana_reads_the_sacrificed_creatures_cast_receipt_after_restore() {
        use _np_rules_native::game::artifacts::cost::{CostSlotId, CostSpec, ObjectCost};
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
        use _np_rules_native::game::artifacts::ManaRetention;

        let mut spell = red_untargeted_instant(0);
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let id = spell.id.clone();
        let mut ability = spell_ability(&id, vec![], vec![Operation::AddMana {
            color: ManaColor::Black,
            amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::ManaValue,
            }),
            retain_until: ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        }]);
        ability.costs = Some(CostSpec {
            objects: vec![ObjectCost::Sacrifice { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, ..Default::default()
            } }],
            ..Default::default()
        });
        spell.abilities = vec![ability];

        let mut creature = creature_def(CREATURE_A, "Mana Value Witness", &[], 1, 3,
            ManaColor::Green, Vec::new(), Vec::new());
        creature.mana_cost.as_mut().unwrap().generic = 2;
        let catalog = fixture_catalog_v6(vec![spell, creature]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(&id, A, Zone::Hand), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(CREATURE_A, B, Zone::Battlefield),
        ]);
        let creature = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let opposing_creature = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let spell = find_ref(&game, A, Zone::Hand, &id);
        submit_matching(&mut game, |action| matches!(action,
            Action::Cast { source, .. } if *source == spell), vec![
            ChoiceInput { slot: "cost_0".into(),
                values: vec![ChoiceValue::CostObject { object: creature }] },
        ]);
        assert_eq!(game.trusted_state().card(creature.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(game.trusted_state().player(A).unwrap().mana, [0; 6]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        let game = Game::restore(catalog, game.snapshot()).unwrap();
        let state = game.trusted_state();
        assert_eq!(state.player(A).unwrap().mana, [0, 0, 3, 0, 0, 0]);
        assert_eq!(state.player(B).unwrap().mana, [0; 6]);
        assert_eq!(state.object(opposing_creature).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn targeted_land_tap_empties_only_that_players_mana_after_restore() {
        let mut spell = red_untargeted_instant(0);
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let id = spell.id.clone();
        spell.abilities = vec![spell_ability(&id, vec![TargetRequirement::Player], vec![
            Operation::TapTargetPlayerLandsAndEmptyMana { target: 0 },
        ])];
        let creature = creature_def(CREATURE_A, "Pool Witness", &[], 1, 3, ManaColor::Green,
            Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![
            spell, creature, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            basic_land_def(FOREST, "Forest", ManaColor::Green),
        ]);
        for untapped_target_land in [false, true] {
            let mut cards = vec![
                fixture_card(&id, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Battlefield),
            ];
            if untapped_target_land {
                cards.push(fixture_card(FOREST, B, Zone::Battlefield));
            }
            let mut game = game_with(catalog.clone(), cards);
            let own_source = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
            let opposing_source = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
            let spell = find_ref(&game, A, Zone::Hand, &id);
            submit_matching(&mut game, |action| matches!(action,
                Action::Activate { source, .. } if *source == own_source), vec![]);
            submit_matching(&mut game, |action| matches!(action,
                Action::Cast { source, .. } if *source == spell), vec![
                ChoiceInput { slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] },
            ]);
            pass(&mut game);
            submit_matching(&mut game, |action| matches!(action,
                Action::Activate { source, .. } if *source == opposing_source), vec![]);
            let a_mana = game.trusted_state().player(A).unwrap().mana;
            assert_ne!(a_mana, [0; 6]);
            assert_ne!(game.trusted_state().player(B).unwrap().mana, [0; 6]);

            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            let game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let state = game.trusted_state();
            assert_eq!(state.player(A).unwrap().mana, a_mana);
            assert_eq!(state.player(B).unwrap().mana, [0; 6]);
            for (owner, definition) in [(A, FOREST), (B, CREATURE_A)] {
                let object = find_ref(&game, owner, Zone::Battlefield, definition);
                assert!(!state.object(object).unwrap().tapped);
            }
            if untapped_target_land {
                let object = find_ref(&game, B, Zone::Battlefield, FOREST);
                assert!(state.object(object).unwrap().tapped);
            }
        }
    }

    #[test]
    fn controlled_land_types_and_creature_colors_both_required_for_spell_win() {
        use _np_rules_native::game::artifacts::RecipientRef;
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
        };
        use _np_rules_native::game::state::GameResult;

        let mut spell = red_untargeted_instant(0);
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        spell.card_types = vec![CardType::Sorcery];
        spell.color_identity.clear();
        spell.colors.clear();
        let id = spell.id.clone();
        spell.abilities = vec![spell_ability(&id, vec![], vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::All {
                conditions: vec![
                    PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source, minimum: 5,
                        quantity: QueryQuantity {
                            domain: QueryDomain::BasicLandTypes { scope: ZoneScope::Controller },
                            predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Land], ..Default::default() },
                            reduction: QueryReduction::Count,
                        },
                    },
                    PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source, minimum: 5,
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature], ..Default::default() },
                            reduction: QueryReduction::DistinctColors,
                        },
                    },
                ],
            }),
            then_body: vec![Operation::WinGame { recipient: RecipientRef::Controller }],
            else_body: vec![],
        }])];

        let intrinsic_mana = [
            ("plains", ManaColor::White),
            ("island", ManaColor::Blue),
            ("swamp", ManaColor::Black),
            ("mountain", ManaColor::Red),
            ("forest", ManaColor::Green),
        ];
        let mut land = basic_land_def(FOREST, "Nonbasic Coverage", ManaColor::Green);
        land.basic = false;
        land.subtypes = intrinsic_mana.map(|(subtype, _)| subtype.to_owned()).to_vec();
        land.color_identity = intrinsic_mana.map(|(_, color)| color).to_vec();
        land.abilities = intrinsic_mana
            .into_iter()
            .map(|(subtype, color)| {
                let mut ability = basic_land_def(FOREST, subtype, color).abilities.pop().unwrap();
                ability.id = format!("{FOREST}:static:front:intrinsic-mana-{subtype}");
                ability
            })
            .collect();
        let mut creature = creature_def(CREATURE_A, "Color Coverage", &[], 1, 4,
            ManaColor::Green, Vec::new(), Vec::new());
        creature.colors = vec![ManaColor::White, ManaColor::Blue, ManaColor::Black,
            ManaColor::Red, ManaColor::Green];
        creature.color_identity = creature.colors.clone();
        let catalog = fixture_catalog_v6(vec![
            spell, land, creature, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        for (land_owner, creature_owner, result) in [
            (A, A, Some(GameResult::Winner(A))), (A, B, None), (B, A, None),
        ] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(&id, A, Zone::Hand),
                fixture_card(FOREST, land_owner, Zone::Battlefield),
                fixture_card(CREATURE_A, creature_owner, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain {
                    break;
                }
                pass_round(&mut game, [A, B]);
            }
            assert_eq!(scheduler::turn(game.trusted_state()).step, Step::PrecombatMain);
            let spell = find_ref(&game, A, Zone::Hand, &id);
            submit_matching(&mut game, |action| matches!(action,
                Action::Cast { source, .. } if *source == spell), vec![]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            pass_round(&mut game, [A, B]);
            assert_eq!(game.trusted_state().result(), result);
        }
    }

    #[test]
    fn untap_snapshot_spell_freezes_only_the_issued_player_cohort_without_tapping_it() {
        use _np_rules_native::game::artifacts::instruction::UntapSnapshotScope;
        for (scope, target_scope, creatures) in [
            (UntapSnapshotScope::TargetPlayerLands, TargetRequirement::Player, false),
            (UntapSnapshotScope::TargetOpponentCreaturesAndLands, TargetRequirement::OpponentPlayer, true),
        ] {
            let mut spell = red_untargeted_instant(0);
            spell.mana_cost=Some(ManaCost { generic: 0, colored: [0; 6] });
            let id=spell.id.clone();
            spell.abilities=vec![spell_ability(&id,vec![target_scope],vec![
                Operation::ProhibitUntapSnapshot { scope }
            ])];
            let creature=creature_def(CREATURE_A,"Untap Witness",&[],1,3,ManaColor::Green,Vec::new(),Vec::new());
            let catalog=fixture_catalog_v6(vec![spell,creature,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(&id,A,Zone::Hand),
                fixture_card(CREATURE_A,A,Zone::Battlefield), fixture_card(CREATURE_A,B,Zone::Battlefield),
                fixture_card(MOUNTAIN,A,Zone::Battlefield), fixture_card(MOUNTAIN,B,Zone::Battlefield),
                fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            let land=find_ref(&game,B,Zone::Battlefield,MOUNTAIN);
            let creature=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
            let other=find_ref(&game,A,Zone::Battlefield,MOUNTAIN);
            let source=find_ref(&game,A,Zone::Hand,&id);
            submit_matching(&mut game,|action| matches!(action,Action::Cast { source: actual, .. } if *actual==source),
                vec![ChoiceInput { slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }]);
            resolve_stack(&mut game);
            let game=Game::restore(catalog,game.snapshot()).unwrap();
            assert!(game.trusted_state().object(land).unwrap().skip_untap_for.contains(&B));
            assert_eq!(game.trusted_state().object(creature).unwrap().skip_untap_for.contains(&B),creatures);
            assert!(game.trusted_state().object(other).unwrap().skip_untap_for.is_empty());
            for object in [land,creature,other] {
                assert!(!game.trusted_state().object(object).unwrap().tapped);
            }
        }
    }








    #[test]
    fn controlled_entry_damage_gives_the_source_power_only_after_damaging_a_dinosaur() {
        let source=creature_def(WATCHER,"Entry Damage Source",&[],2,4,ManaColor::Red,Vec::new(),
            vec![triggered_ability(WATCHER,"entry_damage",Subscription {
                source:SourceRoster::Battlefield,
                timing:Timing::Zone {
                    transition:ZoneTiming::Enter,subject:SubjectRelation::Other,
                    predicate:ObjectPredicate {zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
                        controller:ControllerRelation::ContextController,..Default::default()},
                    token:None,mana_value_at_most:None,equipped:None,
                },
                cardinality:Cardinality::EachMember,limit:None,intervening:None,
            },vec![Operation::DamageEntrantWithDinosaurPower])]);
        let creature=|id,kind| {
            let mut card=creature_def(id,"Entry Damage Target",&[kind],2,4,ManaColor::Red,Vec::new(),Vec::new());
            card.mana_cost=Some(ManaCost{generic:0,colored:[0;6]});
            card
        };
        let catalog=fixture_catalog_v6(vec![source,creature(CREATURE_A,"dinosaur"),
            creature(CREATURE_B,"soldier"),basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (definition, expected_power) in [(CREATURE_A,4),(CREATURE_B,2)] {
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(WATCHER,A,Zone::Battlefield),fixture_card(definition,A,Zone::Hand),
                fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let source=find_ref(&game,A,Zone::Battlefield,WATCHER);
            let hand=find_ref(&game,A,Zone::Hand,definition);
            submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source == hand),vec![]);
            pass_round(&mut game,[A,B]);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            resolve_stack(&mut game);
            let entrant=find_ref(&game,A,Zone::Battlefield,definition);
            assert_eq!(game.trusted_state().object(entrant).unwrap().marked_damage,2);
            assert_eq!(_np_rules_native::game::layers::current_characteristics(
                game.trusted_state(),&catalog,source).unwrap().unwrap().power,Some(expected_power));
        }
    }

    #[test]
    fn entry_player_amounts_use_independent_nonbasic_counts_and_the_controllers_party() {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr,ObjectRead,QueryDomain,QueryQuantity,QueryReduction};
        use _np_rules_native::game::artifacts::recipient::{CompanionGain,LifeBatch,RecipientRef};
        use _np_rules_native::game::artifacts::AbilityKind;
        let count=AmountExpr::PublicQuery {quantity:QueryQuantity {
            domain:QueryDomain::PartySize,predicate:ObjectPredicate::default(),reduction:QueryReduction::Count,
        },read:ObjectRead::Current};
        let group=LifeBatch {losers:RecipientRef::Opponents,amount:count.clone(),
            gain:CompanionGain::Simultaneous{amount:count,recipient:RecipientRef::Controller}};
        let mut nonbasic=basic_land_def(FOREST,"Nonbasic Land",ManaColor::Red);
        nonbasic.basic=false;
        nonbasic.subtypes.clear();
        let cleric=creature_def(CREATURE_A,"Cleric Witness",&["cleric"],1,2,ManaColor::White,Vec::new(),Vec::new());
        let rogue=creature_def(CREATURE_B,"Rogue Witness",&["rogue"],1,2,ManaColor::Black,Vec::new(),Vec::new());
        let c=SeatId(2);
        for (operation, expected) in [
            (Operation::DamageByPlayerCount {
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Land],
                    controller:ControllerRelation::ContextController,supertypes_none:vec!["basic".into()],
                    ..Default::default() },
                multiplier:1,opponents_only:false,
            },[39,38,40]),
            (Operation::LifeBatch { batch:group },[42,38,38]),
        ] {
            let mut body=spell_ability(WATCHER,vec![],vec![operation]);
            body.id=format!("{WATCHER}:entry");
            body.kind=AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
            let mut source=creature_def(WATCHER,"Counted Entrant",&["cleric"],2,3,ManaColor::Red,Vec::new(),vec![body]);
            source.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
            let catalog=fixture_catalog_v6(vec![source,nonbasic.clone(),cleric.clone(),rogue.clone(),
                basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
            let mut game=Game::from_checked_fixture(catalog.clone(),Fixture {
                game_id:"entry-player-amounts".into(),seed:202,first_player:A,
                config:GameConfig::default(),
                players:["A","B","C"].into_iter().map(|label|FixturePlayer {label:label.into(),life:40}).collect(),
                cards:vec![
                    fixture_card(WATCHER,A,Zone::Hand),fixture_card(FOREST,A,Zone::Battlefield),
                    fixture_card(FOREST,B,Zone::Battlefield),fixture_card(FOREST,B,Zone::Battlefield),
                    fixture_card(MOUNTAIN,c,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Library),
                    fixture_card(CREATURE_A,A,Zone::Battlefield),fixture_card(CREATURE_B,A,Zone::Battlefield),
                    fixture_card(CREATURE_B,B,Zone::Battlefield),
                ],
            }).unwrap();
            for _ in 0..20 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass(&mut game);
            }
            let entrant=find_ref(&game,A,Zone::Hand,WATCHER);
            submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source==entrant),vec![]);
            for _ in 0..3 { pass(&mut game); }
            let mut game=Game::restore(catalog,game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!([A,B,c].map(|seat| game.trusted_state().player(seat).unwrap().life),expected);
        }
    }

    #[test]
    fn attacking_demon_entry_removal_exiles_and_destroys_the_other_attacker() {
        use _np_rules_native::game::artifacts::CastPermission;
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        use _np_rules_native::game::artifacts::CombatStateFilter;
        let mut body=spell_ability(WATCHER,vec![TargetRequirement::Object {predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
            combat_state:Some(CombatStateFilter::Attacking),..Default::default()
        }}],vec![Operation::Conditional {
            condition:EffectCondition::PublicCondition(PublicCondition::TargetMatches {slot:0,
                predicate:ObjectPredicate {zones:vec![Zone::Battlefield],subtypes_all:vec!["demon".into()],
                    ..Default::default()}}),
            then_body:vec![Operation::Exile {target:0}],else_body:vec![Operation::Destroy {target:0}],
        }]);
        body.id=format!("{WATCHER}:entry");
        body.kind=AbilityKind::Triggered {event:TriggerEvent::SelfEnteredBattlefield};
        let mut flash = spell_ability(WATCHER, vec![], vec![]);
        flash.id = format!("{WATCHER}:static:front:n1:flash");
        flash.kind = AbilityKind::CastPermission { permission: CastPermission::PrintedFlash };
        let mut source=creature_def(WATCHER,"Attacker Removal",&[],2,3,ManaColor::White,vec![Keyword::Flash],vec![flash,body]);
        source.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
        let catalog=fixture_catalog_v6(vec![source,
            creature_def(CREATURE_A,"Demon Case",&["demon"],2,3,ManaColor::Black,Vec::new(),Vec::new()),
            creature_def(CREATURE_B,"Soldier Case",&["soldier"],2,3,ManaColor::White,Vec::new(),Vec::new()),
            basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (definition, destination) in [(CREATURE_A,Zone::Exile),(CREATURE_B,Zone::Graveyard)] {
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(WATCHER,B,Zone::Hand),fixture_card(CREATURE_A,A,Zone::Battlefield),
                fixture_card(CREATURE_B,A,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            let attacker=find_ref(&game,A,Zone::Battlefield,definition);
            let idle=find_ref(&game,A,Zone::Battlefield,if definition==CREATURE_A {CREATURE_B}else{CREATURE_A});
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step==Step::DeclareAttackers{break}
                pass_round(&mut game,[A,B]);
            }
            submit_matching(&mut game,|action|*action==Action::DeclareAttackers,vec![
                ChoiceInput {slot:declaration_slot_id(attacker),values:vec![ChoiceValue::Target {target:Target::Player {seat:B}}]},
            ]);
            pass(&mut game);
            let source=find_ref(&game,B,Zone::Hand,WATCHER);
            submit_matching(&mut game,|action|matches!(action,Action::Cast {source:actual,..} if *actual==source),vec![]);
            pass_round(&mut game,[B,A]);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            let decision=game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
            let offer=decision.offers.iter().find(|offer|matches!(offer.action,Action::ChooseTriggerTargets{..})).unwrap();
            let value=|object| ChoiceValue::Target {target:Target::Object {object}};
            let slot=&offer.choices[0];
            assert!(slot.options.contains(&value(attacker)));
            assert!(!slot.options.contains(&value(idle)));
            submit_matching(&mut game,|action|matches!(action,Action::ChooseTriggerTargets {..}),vec![
                ChoiceInput {slot:slot.id.clone(),values:vec![value(attacker)]},
            ]);
            resolve_stack(&mut game);
            assert_eq!(find_ref(&game,A,destination,definition).id,attacker.id);
            assert_eq!(game.trusted_state().object(idle).unwrap().zone,Zone::Battlefield);
        }
    }

    #[test]
    fn modal_entry_life_modes_use_largest_shared_type_instead_of_total_creatures() {
        use _np_rules_native::game::artifacts::{ModeDefinition, ModeId, RecipientRef};
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch};
        let amount = AmountExpr::PublicQuery {
            quantity: QueryQuantity { domain: QueryDomain::ControllerLargestCreatureTypeGroup,
                predicate:ObjectPredicate::default(),reduction:QueryReduction::Count },
            read:ObjectRead::Current,
        };
        let mut modal=spell_ability(WATCHER,vec![],vec![]);
        modal.id=format!("{WATCHER}:entry");
        modal.kind=AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
        modal.mode_count=Some(1);
        modal.modes=vec![
            ModeDefinition { id:ModeId(0), targets:vec![], target_groups:vec![], distinct_this_turn:false,
                instructions:vec![Operation::LifeBatch {batch:LifeBatch {
                    losers:RecipientRef::Opponents,amount:amount.clone(),gain:CompanionGain::None,
                }}] },
            ModeDefinition { id:ModeId(1), targets:vec![], target_groups:vec![], distinct_this_turn:false,
                instructions:vec![Operation::GainLifeAmount {amount,recipient:RecipientRef::Controller}] },
        ];
        let mut source=creature_def(WATCHER,"Modal Creature",&["vampire"],2,3,ManaColor::Black,
            Vec::new(),vec![modal]);
        source.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
        let elf=creature_def(CREATURE_A,"Counting Elf",&["elf"],1,1,ManaColor::Green,Vec::new(),Vec::new());
        let catalog=fixture_catalog_v6(vec![source,elf,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (mode, expected_a, expected_b) in [(0,40,38),(1,42,40)] {
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(WATCHER,A,Zone::Hand),fixture_card(CREATURE_A,A,Zone::Battlefield),
                fixture_card(CREATURE_A,A,Zone::Battlefield),fixture_card(CREATURE_A,B,Zone::Battlefield),
                fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let source=find_ref(&game,A,Zone::Hand,WATCHER);
            submit_matching(&mut game,|action|matches!(action,Action::Cast {source:actual,..} if *actual==source),vec![]);
            pass_round(&mut game,[A,B]);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            submit_matching(&mut game,|action|matches!(action,Action::ChooseTriggerTargets {..}),vec![
                ChoiceInput {slot:"mode".into(),values:vec![ChoiceValue::Option {id:format!("mode_{mode}")}]},
            ]);
            resolve_stack(&mut game);
            assert_eq!(game.trusted_state().player(A).unwrap().life,expected_a);
            assert_eq!(game.trusted_state().player(B).unwrap().life,expected_b);
        }
    }

    #[test]
    fn entry_damage_taps_original_flyers_even_when_the_damage_is_prevented() {
        use _np_rules_native::game::artifacts::instruction::{DamagePreventionKind,
            DamagePreventionMode, DamagePreventionSubject};
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::artifacts::recipient::{DamageBatch, DamageBatchFollowup, RecipientRef};
        let batch=DamageBatch { amount:AmountExpr::Fixed(1),recipients:vec![RecipientRef::Battlefield {
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
                controller:ControllerRelation::Opponent, keywords_all:vec![Keyword::Flying],
                ..Default::default() },
        }]};
        let mut ability=spell_ability(WATCHER,vec![],vec![Operation::DamageBatchWithFollowup {
            batch, followup:DamageBatchFollowup::TapOriginalRecipients,
        }]);
        ability.id=format!("{WATCHER}:entry");
        ability.kind=AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
        let mut source=creature_def(WATCHER,"Cohort Damage Entrant",&[],3,5,ManaColor::Red,
            Vec::new(),vec![ability]);
        source.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
        let flyer=creature_def(CREATURE_A,"Flyer",&[],2,4,ManaColor::White,vec![Keyword::Flying],Vec::new());
        let ground=creature_def(CREATURE_B,"Ground Creature",&[],2,4,ManaColor::White,Vec::new(),Vec::new());
        let mut prevention=red_untargeted_instant(0);
        prevention.mana_cost=Some(ManaCost {generic:0,colored:[0;6]});
        let id=prevention.id.clone();
        prevention.abilities=vec![spell_ability(&id,vec![TargetRequirement::Creature],
            vec![Operation::CreateDamagePreventionShield {
                subject:DamagePreventionSubject::Target {slot:0},mode:DamagePreventionMode::All,
                damage_kind:DamagePreventionKind::Any,application_group:None,scope:None,aftermath:None,
            }])];
        let catalog=fixture_catalog_v6(vec![source,flyer,ground,prevention,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut game=game_with(catalog.clone(),vec![
            fixture_card(WATCHER,A,Zone::Hand),fixture_card(&id,A,Zone::Hand),
            fixture_card(CREATURE_A,A,Zone::Battlefield),fixture_card(CREATURE_A,B,Zone::Battlefield),
            fixture_card(CREATURE_B,B,Zone::Battlefield),fixture_card(MOUNTAIN,A,Zone::Library),
        ]);
        let flyer=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
        let ally=find_ref(&game,A,Zone::Battlefield,CREATURE_A);
        let ground=find_ref(&game,B,Zone::Battlefield,CREATURE_B);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
            pass_round(&mut game,[A,B]);
        }
        let shield=find_ref(&game,A,Zone::Hand,&id);
        submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source==shield),vec![
            ChoiceInput {slot:"target_0".into(),values:vec![ChoiceValue::Target {
                target:Target::Object {object:flyer},
            }]},
        ]);
        resolve_stack(&mut game);
        let source=find_ref(&game,A,Zone::Hand,WATCHER);
        submit_matching(&mut game, |action| matches!(action,Action::Cast {source:actual,..} if *actual==source),vec![]);
        pass_round(&mut game,[A,B]);
        let mut game=Game::restore(catalog,game.snapshot()).unwrap();
        resolve_stack(&mut game);
        let object=|reference| game.trusted_state().object(reference).unwrap();
        assert!(object(flyer).tapped);
        assert_eq!(object(flyer).marked_damage,0);
        assert!(!object(ally).tapped && !object(ground).tapped);
    }

    #[test]
    fn nonhand_entry_haste_uses_reanimated_target_and_excludes_ordinary_casts() {
        use _np_rules_native::game::events::EntryComparison;
        let watcher=creature_def(WATCHER,"Haste Observer",&[],1,4,ManaColor::Black,Vec::new(),
            vec![triggered_ability(WATCHER,"nonhand_haste",
                EntryComparison::ControlledNontokenNotCastFromOwnHand.subscription(),
                vec![Operation::GrantBoundEntrantHasteUntilNextTurn])]);
        let mut entrant=creature_def(CREATURE_A,"Entry Haste Subject",&[],2,2,ManaColor::Black,Vec::new(),Vec::new());
        entrant.mana_cost=Some(ManaCost{generic:0,colored:[0;6]});
        let mut reanimate=red_untargeted_instant(0);
        reanimate.mana_cost=Some(ManaCost{generic:0,colored:[0;6]});
        let id=reanimate.id.clone();
        reanimate.abilities=vec![spell_ability(&id,vec![TargetRequirement::Object {
            predicate:ObjectPredicate { zones:vec![Zone::Graveyard],types_all:vec![CardType::Creature],
                ..Default::default() },
        }],vec![Operation::Reanimate {target:0,entry_counter:None}])];
        let catalog=fixture_catalog_v6(vec![watcher,entrant,reanimate,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for origin in [Zone::Hand,Zone::Graveyard] {
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(WATCHER,A,Zone::Battlefield),fixture_card(CREATURE_A,A,origin),
                fixture_card(&id,A,Zone::Hand),fixture_card(MOUNTAIN,A,Zone::Library), fixture_card(MOUNTAIN,B,Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let subject=find_ref(&game,A,origin,CREATURE_A);
            if origin == Zone::Hand {
                submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source==subject),vec![]);
            } else {
                let spell=find_ref(&game,A,Zone::Hand,&id);
                submit_matching(&mut game,|action|matches!(action,Action::Cast {source,..} if *source==spell),vec![
                    ChoiceInput {slot:"target_0".into(),values:vec![ChoiceValue::Target {
                        target:Target::Object {object:subject},
                    }]},
                ]);
            }
            resolve_stack(&mut game);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            let entrant=find_ref(&game,A,Zone::Battlefield,CREATURE_A);
            let haste=|game:&Game| _np_rules_native::game::layers::current_characteristics(
                game.trusted_state(),&catalog,entrant).unwrap().unwrap().has_keyword(Keyword::Haste);
            assert_eq!(haste(&game),origin==Zone::Graveyard);
            for _ in 0..60 {
                if scheduler::turn(game.trusted_state()).number >= 3 { break }
                submit_matching(&mut game,|action| matches!(action,
                    Action::Pass|Action::DeclareAttackers|Action::DeclareBlockers),vec![]);
            }
            assert!(scheduler::turn(game.trusted_state()).number>=3);
            assert!(!haste(&game));
        }
    }

    #[test]
    fn entrant_sacrifice_choice_belongs_to_the_entering_creatures_controller() {
        use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, RecipientRef};
        let watcher=creature_def(WATCHER,"Sacrifice Observer",&[],1,3,ManaColor::Black,Vec::new(),
            vec![triggered_ability(WATCHER,"entrant_sacrifice",Subscription {
                source:SourceRoster::Battlefield,
                timing: Timing::Zone { transition: ZoneTiming::Enter, subject:SubjectRelation::Any,
                    predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],
                        ..Default::default() },
                    token:None,mana_value_at_most:None,equipped:None },
                cardinality:Cardinality::EachMember,limit:None,intervening:None,
            }, vec![Operation::ChooseCardsApnap { selection: ApnapSelection {
                players:RecipientRef::OccurrenceController,zone:ApnapZone::Battlefield,
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield],
                    types_any:vec![CardType::Creature,CardType::Land],..Default::default() },
                count:1,count_expr:None,alternative_discard:None,minimum:None,hidden:false,
                action:ApnapAction::Sacrifice,
            }}])]);
        let mut entrant=creature_def(CREATURE_A,"Entering Creature",&[],2,2,ManaColor::White,Vec::new(),Vec::new());
        entrant.mana_cost=Some(ManaCost { generic:0,colored:[0;6] });
        let catalog=fixture_catalog_v6(vec![watcher,entrant,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut game=Game::from_checked_fixture(catalog.clone(),Fixture {
            game_id:"affected-entrant-sacrifice".into(), seed:121, first_player:B,
            config:GameConfig::default(), players:["A","B"].into_iter()
                .map(|label| FixturePlayer {label:label.into(),life:40}).collect(),
            cards:vec![fixture_card(WATCHER,A,Zone::Battlefield),
                fixture_card(CREATURE_A,B,Zone::Hand), fixture_card(MOUNTAIN,B,Zone::Battlefield),
                fixture_card(MOUNTAIN,B,Zone::Library)],
        }).unwrap();
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
            pass_round(&mut game,[B,A]);
        }
        let source=find_ref(&game,B,Zone::Hand,CREATURE_A);
        submit_matching(&mut game, |action| matches!(action,Action::Cast { source:actual,.. } if *actual == source),vec![]);
        pass_round(&mut game,[B,A]);
        let entrant=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
        let victim=find_ref(&game,B,Zone::Battlefield,MOUNTAIN);
        let watcher=find_ref(&game,A,Zone::Battlefield,WATCHER);
        pass_round(&mut game,[B,A]);
        let mut game=Game::restore(catalog,game.snapshot()).unwrap();
        assert_eq!(game.decision_owner(),Some(B));
        let decision=game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let offer=decision.offers.iter().find(|offer| offer.action==Action::Choose).unwrap();
        let object=|object| ChoiceValue::Target { target:Target::Object { object } };
        let slot=offer.choices.iter().find(|slot|slot.options.contains(&object(victim))).unwrap();
        assert!(slot.options.contains(&object(entrant)));
        assert!(!slot.options.contains(&object(watcher)));
        submit_matching(&mut game,|action| *action==Action::Choose,vec![ChoiceInput {
            slot:slot.id.clone(), values:vec![object(victim)],
        }]);
        assert_eq!(find_ref(&game,B,Zone::Graveyard,MOUNTAIN).id,victim.id);
        assert_eq!(game.trusted_state().object(entrant).unwrap().zone,Zone::Battlefield);
    }

    #[test]
    fn source_entry_surge_reads_only_the_selected_alternative_route() {
        use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
        use _np_rules_native::game::artifacts::cast_permissions::{AlternativeCastCondition, CastPermission};
        let mut entrant = creature_def(WATCHER, "Surged Entrant", &[], 2, 2, ManaColor::Red,
            Vec::new(), vec![triggered_ability(WATCHER, "surge_entry",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        token: None, mana_value_at_most: None, equipped: None },
                    cardinality: Cardinality::EachMember, limit: None,
                    intervening: Some(InterveningCondition::SourceSurgePaid),
                }, vec![Operation::Draw { amount: 1 }],
            )]);
        let cost = entrant.mana_cost.unwrap();
        let mut permission = spell_ability(WATCHER, Vec::new(), Vec::new());
        permission.id = format!("{WATCHER}:surge");
        permission.kind = AbilityKind::CastPermission { permission: CastPermission::AlternativeFixedMana {
            mana: cost, condition: AlternativeCastCondition::ControllerCastAnotherSpell,
        }};
        entrant.abilities.push(permission);
        let mut prior = red_untargeted_instant(0);
        prior.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let prior_id = prior.id.clone();
        prior.abilities = vec![spell_ability(&prior_id, Vec::new(), vec![Operation::GainLife { amount: 1 }])];
        let catalog = fixture_catalog_v6(vec![entrant, prior,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for (route, expected) in [(OfferedCastRoute::Printed, false), (OfferedCastRoute::AlternativeFixedMana, true)] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Hand), fixture_card(&prior_id,A,Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let source = find_ref(&game,A,Zone::Hand,WATCHER);
            let before = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            assert!(before.offers.iter().all(|offer| offered_cast_route(offer)
                != Some(OfferedCastRoute::AlternativeFixedMana)));
            let spell = find_ref(&game,A,Zone::Hand,&prior_id);
            submit_matching(&mut game, |action| matches!(action,Action::Cast { source,.. } if *source == spell), vec![]);
            resolve_stack(&mut game);
            fund_red_casts(&mut game, 1);
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| matches!(offer.action, Action::Cast { source: actual, .. }
                if actual == source)
                && offered_cast_route(offer) == Some(route)).unwrap();
            game.submit(&Command { pilot: A, expected_revision: decision.revision,
                decision_id: decision.id, offer_id: offer.id, selection: Selection::default(),
            }).unwrap();
            let result = pass_round(&mut game,[A,B]);
            let discovery = result.events.iter().find_map(|row| match &row.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
            });
            assert_eq!(discovery.is_some(),expected);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            if let Some(receipt)=discovery {
                events::validate_trigger_receipt(game.trusted_state(),&catalog,receipt).unwrap();
            }
            let before=game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
            resolve_stack(&mut game);
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count,before+usize::from(expected));
        }
    }

    #[test]
    fn source_entry_escape_exception_is_bound_to_the_paid_arrival() {
        use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
        use _np_rules_native::game::artifacts::cast_permissions::CastPermission;
        let mut entrant = creature_def(WATCHER, "Escape Entrant", &[], 2, 2, ManaColor::Red,
            Vec::new(), Vec::new());
        let mut entry = spell_ability(WATCHER, Vec::new(), vec![Operation::SacrificeSourceUnlessEscaped]);
        entry.id = format!("{WATCHER}:entry");
        entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let mut permission = spell_ability(WATCHER, Vec::new(), Vec::new());
        permission.id = format!("{WATCHER}:escape");
        permission.kind = AbilityKind::CastPermission { permission: CastPermission::Escape {
            mana: entrant.mana_cost.unwrap(), exile_other_count: 1,
        }};
        entrant.abilities.extend([entry, permission]);
        let other = creature_def(CREATURE_A,"Escape Exile Payment",&[],1,1,ManaColor::Red,Vec::new(),Vec::new());
        let catalog = fixture_catalog_v6(vec![entrant, other, basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (origin, route, expected) in [(Zone::Hand, OfferedCastRoute::Printed, Zone::Graveyard),
            (Zone::Graveyard, OfferedCastRoute::Escape, Zone::Battlefield)]
        {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER,A,origin), fixture_card(MOUNTAIN,A,Zone::Battlefield),
                fixture_card(CREATURE_A,A,Zone::Graveyard), fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            fund_red_casts(&mut game,1);
            let source=find_ref(&game,A,origin,WATCHER);
            let decision=game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer=decision.offers.iter().find(|offer| matches!(offer.action,Action::Cast { source:actual,.. }
                if actual == source) && offered_cast_route(offer)==Some(route)).unwrap();
            let choices=if route == OfferedCastRoute::Escape {
                let payment=find_ref(&game,A,Zone::Graveyard,CREATURE_A);
                let value = ChoiceValue::CostObject { object: payment };
                let slot = offer.choices.iter().find(|slot| slot.options.contains(&value)).unwrap();
                assert_eq!((slot.min, slot.max), (1, 1));
                assert!(!slot.options.contains(&ChoiceValue::CostObject { object: source }));
                vec![ChoiceInput { slot:slot.id.clone(),values:vec![value] }]
            } else { Vec::new() };
            game.submit(&Command { pilot:A, expected_revision:decision.revision, decision_id:decision.id,
                offer_id:offer.id, selection:Selection { choices } }).unwrap();
            pass_round(&mut game,[A,B]);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(find_ref(&game,A,expected,WATCHER).id,source.id);
            if route==OfferedCastRoute::Escape {
                find_ref(&game,A,Zone::Exile,CREATURE_A);
            }
        }
    }

    #[test]
    fn graveyard_subtype_cast_population_ignores_the_other_players_lesson() {
        use _np_rules_native::game::events::EntryCastPopulation;
        let mut entrant = creature_def(WATCHER, "Graveyard Population Observer", &[], 3, 3,
            ManaColor::Red, Vec::new(), vec![triggered_ability(WATCHER,"graveyard_population",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        token: None, mana_value_at_most: None, equipped: None },
                    cardinality: Cardinality::EachMember, limit: None,
                    intervening: Some(InterveningCondition::SourceEntryCastPopulation {
                        population: EntryCastPopulation::ControllerGraveyardSubtypes {
                            minimum: 3, subtypes: vec!["dragon".into(),"lesson".into()],
                        },
                    }),
                }, vec![Operation::Draw { amount: 1 }],
            )]);
        entrant.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let dragon=creature_def(CREATURE_A,"Dragon Remains",&["dragon"],2,2,
            ManaColor::Red,Vec::new(),Vec::new());
        let mut lesson=red_untargeted_instant(0);
        lesson.card_types=vec![CardType::Sorcery];
        lesson.subtypes=vec!["lesson".into()];
        let id=lesson.id.clone();
        let catalog=fixture_catalog_v6(vec![entrant,dragon,lesson,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (owner, expected) in [(A,true),(B,false)] {
            let mut game=game_with(catalog.clone(),vec![
                fixture_card(WATCHER,A,Zone::Hand),
                fixture_card(CREATURE_A,A,Zone::Graveyard), fixture_card(CREATURE_A,A,Zone::Graveyard),
                fixture_card(&id,owner,Zone::Graveyard), fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let source=find_ref(&game,A,Zone::Hand,WATCHER);
            submit_matching(&mut game,|action| matches!(action,Action::Cast { source: actual, .. } if *actual==source),vec![]);
            let receipt=pass_round(&mut game,[A,B]);
            assert_eq!(receipt.events.iter().any(|row| matches!(row.kind,EventKind::TriggerDiscovered { .. })),expected);
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            let before=game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
            resolve_stack(&mut game);
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count,before+usize::from(expected));
        }
    }

    #[test]
    fn hand_cast_population_excludes_its_source_and_rechecks_after_responses() {
        use _np_rules_native::game::artifacts::{RecipientRef, recipient::{DestructionBatch, RegenerationPolicy}};
        use _np_rules_native::game::events::EntryCastPopulation;

        let guard = InterveningCondition::SourceEntryCastPopulation {
            population: EntryCastPopulation::OtherBattlefieldCreatures { minimum: 5 },
        };
        let creature = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            exclude_source: true, ..Default::default()
        };
        let mut entrant = creature_def(WATCHER, "Population Regent", &[], 4, 4,
            ManaColor::Black, Vec::new(), vec![triggered_ability(WATCHER, "population",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        token: None, mana_value_at_most: None, equipped: None,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: Some(guard),
                },
                vec![Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { predicate: creature },
                    regeneration: RegenerationPolicy::Allowed,
                }}],
            )]);
        entrant.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let follower = creature_def(CREATURE_A, "Population Member", &[], 2, 2,
            ManaColor::White, Vec::new(), Vec::new());
        let mut removal = red_untargeted_instant(0);
        removal.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        removal.abilities = vec![spell_ability(&removal.id, vec![TargetRequirement::Creature],
            vec![Operation::Destroy { target: 0 }])];
        let removal_id=removal.id.clone();
        let catalog=fixture_catalog_v6(vec![entrant,follower,removal,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for (count, respond, expected_graveyard) in [(4,false,0),(5,false,5),(5,true,1)] {
            let mut cards=vec![
                fixture_card(WATCHER,A,Zone::Hand), fixture_card(&removal_id,A,Zone::Hand),
                fixture_card(MOUNTAIN,A,Zone::Library),
            ];
            cards.extend((0..count).map(|_| fixture_card(CREATURE_A,B,Zone::Battlefield)));
            let mut game=game_with(catalog.clone(),cards);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            let source=find_ref(&game,A,Zone::Hand,WATCHER);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
                Vec::new());
            let entered=pass_round(&mut game,[A,B]);
            let triggered=entered.events.iter().any(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. }));
            assert_eq!(triggered,count == 5);
            if respond {
                let spell=find_ref(&game,A,Zone::Hand,&removal_id);
                let target=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
                submit_matching(&mut game, |action| matches!(action,Action::Cast{source,..} if *source==spell),
                    vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                        target: Target::Object { object: target }
                    }] }]);
            }
            let mut game=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            resolve_stack(&mut game);
            let actual=game.trusted_state().cards().filter(|card|
                card.definition == CREATURE_A && card.zone == Zone::Graveyard).count();
            assert_eq!(actual,expected_graveyard);
            assert_eq!(find_ref(&game,A,Zone::Battlefield,WATCHER).id,source.id);
        }
    }

    #[test]
    fn attached_attack_counter_threshold_sacrifices_and_discoveries_use_the_original_host() {
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, enchant_predicate};
        use _np_rules_native::game::artifacts::instruction::EventCounterBinding;
        use _np_rules_native::game::artifacts::CounterKind;
        use _np_rules_native::game::events::AttackSubject;

        let enchant = AuraEnchant {
            ability: format!("{OBJECT_AURA}:static:front:n1"),
            predicate: Some(enchant_predicate(CardType::Creature, ControllerRelation::Any, true)),
            player: None,
        };
        let trigger = |kind| Subscription {
            source: SourceRoster::Battlefield, timing: kind, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let mut aura = creature_def(OBJECT_AURA, "Threshold Aura", &["aura"], 1, 1,
            ManaColor::Blue, Vec::new(), Vec::new());
        aura.card_types = vec![CardType::Enchantment];
        aura.power = None;
        aura.toughness = None;
        aura.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        aura.abilities = vec![
            spell_ability(OBJECT_AURA, vec![enchant.target_requirement()], Vec::new()),
            triggered_ability(OBJECT_AURA, "sealed_attack", trigger(Timing::Attack {
                subject: AttackSubject::SealedAttachedCreature,
            }), vec![
                Operation::AddEventObjectCounters {
                    binding: EventCounterBinding::CounterObject, kind: CounterKind::PlusOnePlusOne, count: 1,
                },
                Operation::SacrificeSourceAtAttackerCounterThreshold { minimum: 3 }
            ]),
            triggered_ability(OBJECT_AURA, "sacrifice", trigger(Timing::Sacrificed {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], subtypes_all: vec!["aura".into()],
                    types_all: vec![CardType::Enchantment], ..ObjectPredicate::default() },
                previous_controller: PlayerRelation::Controller, token: None, during_own_turn: false,
            }), vec![Operation::Draw { amount: 1 }]),
        ];
        aura.aura_enchant = Some(enchant);
        let make = |id, name| creature_def(id,name,&[], 2, 3, ManaColor::Blue,
            Vec::new(), Vec::new());
        for initial in [1, 2] {
            let mut grow = red_untargeted_instant(0);
            grow.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            let growth_id = grow.id.clone();
            grow.abilities = vec![spell_ability(&growth_id, vec![TargetRequirement::Creature],
                vec![Operation::AddCounters { target: 0, count: initial, kind: CounterKind::PlusOnePlusOne }])];
            let catalog = fixture_catalog_v6(vec![aura.clone(), make(CREATURE_A,"Enchanted Attacker"),
                make(WATCHER,"Other Attacker"), grow, basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(OBJECT_AURA,A,Zone::Hand), fixture_card(&growth_id,A,Zone::Hand),
                fixture_card(CREATURE_A,A,Zone::Battlefield), fixture_card(WATCHER,A,Zone::Battlefield),
                fixture_card(MOUNTAIN,A,Zone::Library),
            ]);
            let host = find_ref(&game,A,Zone::Battlefield,CREATURE_A);
            let other = find_ref(&game,A,Zone::Battlefield,WATCHER);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
                pass_round(&mut game,[A,B]);
            }
            for definition in [&growth_id[..], OBJECT_AURA] {
                let source=find_ref(&game,A,Zone::Hand,definition);
                submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
                    vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                        target: Target::Object { object: host },
                    }] }]);
                resolve_stack(&mut game);
            }
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
                pass_round(&mut game,[A,B]);
            }
            let attacks=submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                [other,host].into_iter().map(|attacker| ChoiceInput { slot: declaration_slot_id(attacker),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] }).collect());
            let receipt=attacks.events.iter().find_map(|row| match &row.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
            }).unwrap();
            assert!(matches!(receipt.context, TriggerContext::Attack { attacker, .. } if attacker == host));
            let hand=game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
            let mut game=Game::restore(catalog,game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(game.trusted_state().counter_count(host,"+1/+1").unwrap(), initial + 1);
            assert_eq!(game.trusted_state().counter_count(other,"+1/+1").unwrap(), 0);
            let expected=if initial == 2 { Zone::Graveyard } else { Zone::Battlefield };
            assert_eq!(game.trusted_state().cards().find(|card| card.definition == OBJECT_AURA).unwrap().zone, expected);
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, hand + usize::from(initial == 2));
        }
    }

    #[test]
    fn haunt_game_action_links_the_selected_host_and_draws_after_its_death() {
        let mut haunted = triggered_ability(WATCHER, "haunted_death", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate::default(), token: None, mana_value_at_most: None, equipped: None },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }, vec![Operation::Draw { amount: 1 }]);
        let mut enters = haunted.clone();
        enters.id = format!("{WATCHER}:entry");
        enters.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        haunted.kind = AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied };
        let mut setup = triggered_ability(WATCHER, "haunt", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone { transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }, vec![Operation::Haunt { target: 0 }]);
        setup.targets = vec![TargetRequirement::Creature];
        let watcher = creature_def(WATCHER, "Haunt Fixture", &[], 2, 2,
            ManaColor::White, Vec::new(), vec![setup, enters, haunted]);
        let host = creature_def(CREATURE_A, "Haunt Host", &[], 2, 2,
            ManaColor::Red, Vec::new(), Vec::new());
        let mut removal = red_untargeted_instant(0);
        removal.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        removal.abilities = vec![spell_ability(&removal.id, vec![TargetRequirement::Creature],
            vec![Operation::Destroy { target: 0 }])];
        let removal_id = removal.id.clone();
        let catalog = fixture_catalog_v6(vec![watcher, host, removal,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(CREATURE_A, B, Zone::Battlefield),
            fixture_card(&removal_id, A, Zone::Hand), fixture_card(&removal_id, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let host = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let destroy = |game: &mut Game, object| {
            let spell = find_ref(game, A, Zone::Hand, &removal_id);
            submit_matching(game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }] }]);
            pass_round(game, [A, B]);
        };
        destroy(&mut game, source);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer|
            matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
        let slot = &offer.choices[0];
        assert!(!slot.options.contains(&ChoiceValue::Target { target: Target::Object { object: source } }));
        submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![ChoiceInput { slot: slot.id.clone(), values: vec![ChoiceValue::Target {
                target: Target::Object { object: host },
            }] }]);
        resolve_stack(&mut game);
        let exiled = find_ref(&game, A, Zone::Exile, WATCHER);
        assert_eq!(exiled.id, source.id);
        assert_ne!(exiled, source);
        let before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
        destroy(&mut game, host);
        assert_eq!(find_ref(&game, B, Zone::Graveyard, CREATURE_A).id, host.id);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        // The second removal leaves hand, then the haunting trigger draws exactly one.
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, before);
    }

    #[test]
    fn spell_cast_subscription_triggers_only_for_matching_stack_predicate() {
        let watcher = creature_def(
            WATCHER,
            "Instant Watcher",
            &[],
            1,
            2,
            ManaColor::Blue,
            Vec::new(),
            vec![triggered_ability(
                WATCHER,
                "cast_instant",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            types_all: vec![CardType::Instant],
                            ..ObjectPredicate::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let instant = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: INSTANT_SPELL.into(),
            name: "Red Spark".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                INSTANT_SPELL,
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Damage {
                    amount: 1,
                    target: 0,
                }],
            )],
            source: card_provenance(),
            saga_final_chapter: None,
        };
        let creature = creature_def(
            CREATURE_A,
            "Green Bear",
            &["bear"],
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            watcher,
            instant,
            creature,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            basic_land_def(FOREST, "Forest", ManaColor::Green),
        ]);
        let mut game = game_with(
            catalog,
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Hand),
                fixture_card(INSTANT_SPELL, A, Zone::Hand),
                fixture_card(FOREST, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );

        let forest = find_ref(&game, A, Zone::Battlefield, FOREST);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == forest),
            Vec::new(),
        );
        let bear = find_ref(&game, A, Zone::Hand, CREATURE_A);
        let non_matching = submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == bear),
            Vec::new(),
        );
        assert!(
            !non_matching
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. }))
        );
        resolve_stack(&mut game);

        let mountain = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == mountain),
            Vec::new(),
        );
        let spark = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let matching = submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spark),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        let cast_event = matching
            .events
            .iter()
            .find(|event| matches!(event.kind, EventKind::SpellCast { seat: A, .. }))
            .expect("instant cast event")
            .id;
        let discovered = matching
            .events
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } => Some((event.cause, occurrence)),
                _ => None,
            })
            .expect("matching spell.cast trigger");
        assert_eq!(discovered.0, Some(cast_event));
        assert!(matches!(
            discovered.1.context,
            TriggerContext::Cast { caster: A, .. }
        ));
        assert_eq!(scheduler::stack(game.trusted_state()).len(), 2);
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 39);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, 1);
    }

    fn red_untargeted_instant(generic: u16) -> CardDefinition {
        let mut spell = creature_def(INSTANT_SPELL, "Red instant", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        spell.card_types = vec![CardType::Instant];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].instructions = vec![Operation::Library {
            instruction: _np_rules_native::game::artifacts::LibraryInstruction::Scry { count: 1 },
        }];
        spell.mana_cost.as_mut().unwrap().generic = generic;
        spell
    }

    fn fund_red_casts(game: &mut Game, count: usize) {
        let lands = game.trusted_state().cards().filter_map(|card| {
            (card.definition == MOUNTAIN && card.zone == Zone::Battlefield && card.controller == A)
                .then(|| card.reference())
        }).collect::<Vec<_>>();
        assert_eq!(lands.len(), count);
        for land in lands {
            submit_matching(game, |action| {
                matches!(action, Action::Activate { source, .. } if *source == land)
            }, Vec::new());
        }
    }

    fn cast_red_instant(game: &mut Game) -> Transition {
        let spell = find_ref(game, A, Zone::Hand, INSTANT_SPELL);
        submit_matching(game, |action| {
            matches!(action, Action::Cast { source, .. } if *source == spell)
        }, Vec::new())
    }

    #[test]
    fn ordered_hand_redraw_keeps_the_private_order_and_draws_after_movement() {
        use _np_rules_native::game::artifacts::HandSelection;
        use _np_rules_native::game::wire::ErrorCode;

        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].instructions = vec![Operation::SelectFromHand {
            instruction: HandSelection::BottomThenDraw { all: false, event_player: false, draw_offset: 1 },
        }];
        let filler = creature_def(WATCHER, "Hand card", &[], 2, 2, ManaColor::Blue, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, filler, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for put_back in [false, true] {
            let cards = vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(WATCHER, A, Zone::Hand), fixture_card(WATCHER, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ];
            let mut game = game_with(catalog.clone(), cards);
            let mut selected: Vec<_> = game.trusted_state().cards().filter_map(|card| {
                (card.definition == WATCHER && card.zone == Zone::Hand).then(|| card.reference())
            }).collect();
            selected.reverse();
            fund_red_casts(&mut game, 1);
            cast_red_instant(&mut game);
            pass_round(&mut game, [A, B]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let value = |object| ChoiceValue::Target { target: Target::Object { object } };
            let reply = |values| Command {
                pilot: A, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection {
                    choices: vec![ChoiceInput { slot: "selection_cards".into(), values }],
                },
            };
            let duplicate = reply(vec![value(selected[0]), value(selected[0])]);
            assert_eq!(game.submit(&duplicate).unwrap_err().code, ErrorCode::InvalidSelection);
            let values = if put_back { selected.iter().copied().map(value).collect() } else { vec![] };
            let accepted = game.submit(&reply(values)).unwrap();
            let draws = accepted.events.iter().filter(|row| {
                matches!(row.kind, EventKind::CardDrawn { seat: A, .. })
            }).count();
            assert_eq!(draws, if put_back { 3 } else { 1 });
            let remaining = game.trusted_state().objects_in(A, Zone::Library);
            if put_back {
                assert_eq!(remaining, selected.iter().map(|reference| reference.id).collect::<Vec<_>>());
            } else {
                assert_eq!(remaining.len(), 2);
            }
        }
    }

    #[test]
    fn cast_counter_awards_tokens_to_the_caster_from_the_committed_mana_value() {
        use _np_rules_native::game::artifacts::instruction::CounterTargetDestination;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::recipient::RecipientRef;
        use _np_rules_native::game::artifacts::TokenDefinition;
        use _np_rules_native::game::state::ObjectKind;

        let parent_ability = format!("{WATCHER}:caster-tokens");
        let token_id = format!("token:{parent_ability}:1");
        let mut token = TokenDefinition {
            id: token_id.clone(), parent_card: WATCHER.into(), parent_ability,
            instruction_path: None, definition_sha256: String::new(),
            name: "Bird Token".into(), card_types: vec![CardType::Creature],
            subtypes: vec!["bird".into()], colors: vec![ManaColor::White, ManaColor::Blue],
            power: Some(1), toughness: Some(1), keywords: vec![Keyword::Flying],
            abilities: vec![], legendary: false,
        };
        token.definition_sha256 = canonical_sha256(&serde_json::to_value(&token).unwrap(), "definition_sha256");
        let predicate = ObjectPredicate {
            zones: vec![Zone::Stack], types_none: vec![CardType::Creature], ..Default::default()
        };
        let mut trigger = triggered_ability(WATCHER, "caster-tokens", Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::colored_cast_by_controller(ManaColor::Red),
            cardinality: Cardinality::EachMember, intervening: None, limit: None,
        }, vec![
            Operation::CounterContextStack { destination: CounterTargetDestination::Graveyard },
            Operation::CreateTokenAmount {
                token: token_id.clone(),
                amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
                recipient: Some(RecipientRef::ContextPlayer), tapped: false, attacking: false, cleanup: None,
            },
        ]);
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SpellCast { predicate } };
        let watcher = creature_def(WATCHER, "Bird watcher", &[], 1, 1, ManaColor::Blue, vec![], vec![trigger]);
        let creature = creature_def(CREATURE_A, "Creature to ignore", &[], 1, 1, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            watcher, creature, red_untargeted_instant(1), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ], vec![token]);
        let mut cards = vec![
            fixture_card(WATCHER, B, Zone::Battlefield), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(CREATURE_A, A, Zone::Hand),
        ];
        cards.extend((0..3).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        fund_red_casts(&mut game, 3);
        let creature = find_ref(&game, A, Zone::Hand, CREATURE_A);
        let plain = submit_matching(&mut game, |action| {
            matches!(action, Action::Cast { source, .. } if *source == creature)
        }, Vec::new());
        assert!(!plain.events.iter().any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));
        resolve_stack(&mut game);
        cast_red_instant(&mut game);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        pass_round(&mut game, [A, B]);
        assert!(scheduler::stack(game.trusted_state()).is_empty());
        assert_eq!(find_ref(&game, A, Zone::Graveyard, INSTANT_SPELL).id,
            game.trusted_state().cards().find(|card| card.definition == INSTANT_SPELL).unwrap().id);
        let birds: Vec<_> = game.trusted_state().battlefield().filter(|card| {
            card.kind == ObjectKind::Token && card.definition == token_id
        }).collect();
        assert_eq!(birds.len(), 2);
        assert!(birds.iter().all(|bird| bird.controller == A));
    }

    #[test]
    fn saga_announces_one_nonsaga_per_player_and_returns_them_after_its_departure() {
        use _np_rules_native::game::artifacts::action_targets::TargetGroup;
        use _np_rules_native::game::artifacts::entry::IntrinsicCounterType;
        use _np_rules_native::game::artifacts::instruction::LinkedExileSubject;
        use _np_rules_native::game::artifacts::{CounterKind, EntryRule};
        use _np_rules_native::game::state::ExileLinkLifetime;
        use _np_rules_native::game::wire::ErrorCode;

        let mut saga = creature_def(WATCHER, "Source Saga", &["saga"], 1, 1, ManaColor::Red, vec![], vec![]);
        saga.card_types = vec![CardType::Enchantment];
        saga.power = None;
        saga.toughness = None;
        saga.saga_final_chapter = Some(1);
        let mut lore = spell_ability(WATCHER, vec![], vec![]);
        lore.id = format!("{WATCHER}:static:front:n1");
        lore.kind = AbilityKind::Entry {
            rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Lore, amount:1, required_type:Some(IntrinsicCounterType::Saga),
            },
        };
        let mut chapter = spell_ability(WATCHER, vec![], vec![Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            subject: LinkedExileSubject::AnnouncedNonSagaNonlands,
        }]);
        chapter.id = format!("{WATCHER}:trigger:front:n2");
        chapter.kind = AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter:1 } };
        chapter.target_groups = vec![TargetGroup::nonsaga_nonlands_per_controller()];
        saga.abilities.extend([lore, chapter]);
        let catalog = fixture_catalog_v6(vec![saga, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Permanent", &[], 2, 2, ManaColor::Green, vec![], vec![])]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_A, B, Zone::Battlefield),
            fixture_card(CREATURE_A, B, Zone::Battlefield),
        ]);
        let spell = find_ref(&game, A, Zone::Hand, WATCHER);
        let friendly = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let opposing = game.trusted_state().cards().filter_map(|card| {
            (card.definition == CREATURE_A && card.owner == B).then(||card.reference())
        }).collect::<Vec<_>>();
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell), vec![]);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
        let object_value = |object| ChoiceValue::Target { target: Target::Object { object } };
        let slot = offer.choices.iter().find(|slot| slot.options.contains(&object_value(friendly))).unwrap();
        assert!(!slot.options.iter().any(|value| matches!(value, ChoiceValue::Target { target: Target::Object { object } } if object.id == spell.id)));
        let reply = |first, second| Command {
            pilot:A, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
            selection:Selection { choices:vec![ChoiceInput {slot:slot.id.clone(),
                values:vec![object_value(first),object_value(second)]}] },
        };
        let held = game.snapshot();
        assert_eq!(game.submit(&reply(opposing[0],opposing[1])).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), held);
        game.submit(&reply(friendly, opposing[0])).unwrap();
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        assert_eq!(game.trusted_state().saga_lore_counters(source), 1);
        let [chapter] = scheduler::stack(game.trusted_state())
            else { panic!("expected the exact final chapter on the stack"); };
        assert_eq!(chapter.object.source, Some(source));
        assert_eq!(chapter.object.targets, [
            Target::Object { object: friendly }, Target::Object { object: opposing[0] },
        ]);
        let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        resolve_stack(&mut replay);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.trusted_state().card(spell.id).unwrap().zone, Zone::Graveyard);
        let journal = events::journal(game.trusted_state());
        let departure = journal.iter().find(|row| matches!(row.kind, EventKind::ZoneChanged {
            from: Some(object), origin: Zone::Battlefield, destination: Zone::Graveyard, ..
        } if object == source)).unwrap().id;
        for target in [friendly, opposing[0]] {
            let card = game.trusted_state().card(target.id).unwrap();
            assert_eq!(card.reference().incarnation, target.incarnation + 2);
            assert_eq!(card.zone, Zone::Battlefield);
            assert_eq!(card.owner, card.controller);
            assert!(journal.iter().any(|row| row.id < departure && matches!(row.kind, EventKind::ZoneChanged {
                from: Some(object), destination: Zone::Exile, ..
            } if object == target)));
            assert!(journal.iter().any(|row| row.id > departure && matches!(row.kind, EventKind::ZoneChanged {
                origin: Zone::Exile, to: Some(object), destination: Zone::Battlefield, ..
            } if object == card.reference())));
        }
        assert_eq!(game.trusted_state().object(opposing[1]).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn paid_source_color_and_stat_bonus_resolve_together() {
        use _np_rules_native::game::artifacts::cost::{CostSpec, ObjectCost};
        use _np_rules_native::game::artifacts::selected_cost::{
            PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
        };
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        let mut source = creature_def(WATCHER, "Discard creature", &[], 2, 2, ManaColor::Green, vec![], vec![]);
        let mut equipment = equipment_def(EQUIPMENT, "Temporary fixture");
        let mut program = equipment.abilities.pop().unwrap();
        program.id = format!("{WATCHER}:activate:front:n1");
        let AbilityKind::Activated { activation } = &mut program.kind else { unreachable!() };
        activation.timing = ActivationTiming::Priority;
        activation.cost.mana.generic = 0;
        program.costs = Some(CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost {
                    operation: SelectedOperation::Discard,
                    access: PayerAccess::OwnHand,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: None,
                },
            }],
            ..Default::default()
        });
        program.targets.clear();
        program.instructions = vec![Operation::Sequence { body: vec![
            Operation::ModifySourceCharacteristics {
                base_power:None, base_toughness:None, card_types:None, colors:Some(vec![ManaColor::Red]),
                subtypes:None, keywords:vec![], retain_types:false, retain_creature_subtypes:false,
                remove_all_abilities:false, persistent:false,
            },
            Operation::ModifySource { modifier: Modifier {power:1,toughness:1,..Default::default()} },
        ]}];
        source.abilities.push(program);
        let catalog = fixture_catalog_v6(vec![source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Hand),
        ]);
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let card = find_ref(&game, A, Zone::Hand, MOUNTAIN);
        let activates = |action: &Action| {
            matches!(action, Action::Activate { source: object, .. } if *object == source)
        };
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| activates(&offer.action)).unwrap();
        let slot = offer.choices.iter().find(|slot| slot.id == "cost_0").unwrap();
        let discard = ChoiceValue::CostObject { object: card };
        assert_eq!((slot.min, slot.max, slot.options.as_slice()), (1, 1, std::slice::from_ref(&discard)));
        submit_matching(&mut game, activates, vec![ChoiceInput {
            slot: slot.id.clone(),
            values: vec![discard],
        }]);
        assert!(game.trusted_state().object(card).is_err());
        assert_eq!(find_ref(&game, A, Zone::Graveyard, MOUNTAIN).id, card.id);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let before = current_characteristics(game.trusted_state(), &catalog, source).unwrap().unwrap();
        assert_eq!((before.power, before.toughness, before.colors), (Some(2),Some(2),vec![ManaColor::Green]));
        resolve_stack(&mut game);
        let game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let after = current_characteristics(game.trusted_state(), &catalog, source).unwrap().unwrap();
        assert_eq!((after.power, after.toughness, after.colors), (Some(3),Some(3),vec![ManaColor::Red]));
    }

    #[test]
    fn attached_cast_restriction_applies_to_opponents_only_after_equip_resolves() {
        use _np_rules_native::game::effects::cast_permissions::{
            SpellQuery, StaticCastCondition, StaticCastPlayerScope, StaticCastRuleKind,
            StaticCastRuleSpec, StaticPlayerRestrictionKind,
        };
        let mut equipment = equipment_def(EQUIPMENT, "Cast restriction equipment");
        let mut rule = spell_ability(EQUIPMENT, vec![], vec![]);
        rule.id = format!("{EQUIPMENT}:static:front:n1");
        rule.kind = AbilityKind::CastStaticRule { rule: StaticCastRuleSpec {
            kind:StaticCastRuleKind::CastProhibition, player_scope:StaticCastPlayerScope::SourceOpponents,
            spell_queries:vec![SpellQuery::nonland()], condition:StaticCastCondition::Always,
            origin_zones:Default::default(), maximum_per_turn:None, chosen_name:false, affects_abilities:false,
            required_enchant_spec:None,
            player_restriction:Some(StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature),
        }};
        equipment.abilities.push(rule);
        let catalog = fixture_catalog_v6(vec![equipment, red_untargeted_instant(0),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Wearer", &[], 2, 2, ManaColor::Green, vec![], vec![])]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield), fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, B, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, B, Zone::Hand),
        ]);
        fund_red_casts(&mut game, 1);
        let equipment = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let wearer = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let answer = find_ref(&game, B, Zone::Hand, INSTANT_SPELL);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
            vec![ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target{target:Target::Object{object:wearer}}] }]);
        pass(&mut game);
        let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == land), vec![]);
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.unwrap().offers.iter()
            .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == answer)));
        // Activating the land restarted the consecutive-pass round.
        pass_round(&mut game, [B, A]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        assert_eq!(game.trusted_state().object(equipment).unwrap().attached_to, Some(AttachmentTarget::Object(wearer)));
        pass(&mut game);
        assert_eq!(game.trusted_state().player(B).unwrap().mana[ManaColor::Red.index()], 1);
        assert!(!game.observe(Viewer::Seat(B)).unwrap().decision.unwrap().offers.iter()
            .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == answer)));
    }

    #[test]
    fn nonland_recycle_gains_life_from_the_committed_library_arrivals() {
        use _np_rules_native::game::artifacts::instruction::RecycleLibraryPlacement;
        use _np_rules_native::game::artifacts::recipient::RecipientRef;
        let mut device = equipment_def(EQUIPMENT, "Graveyard recycler");
        let mut effect = device.abilities.pop().unwrap();
        effect.id = format!("{EQUIPMENT}:activate:front:n1");
        let AbilityKind::Activated { activation } = &mut effect.kind else { unreachable!() };
        activation.cost.mana.generic = 5;
        activation.cost.tap_source = true;
        activation.cost.exile_source = true;
        effect.targets.clear();
        effect.instructions = vec![Operation::RecycleGraveyardsIntoLibraries {
            players:RecipientRef::Controller, include_hand:false, include_source:false,
            nonland_only:true, return_owned_commanders:false,
            placement:RecycleLibraryPlacement::ShuffleGainLifePerArrival,
        }];
        device.subtypes.clear();
        device.abilities.push(effect);
        let catalog = fixture_catalog_v6(vec![device, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Nonland", &[], 2, 2, ManaColor::Green, vec![], vec![])]);
        let mut cards = vec![
            fixture_card(EQUIPMENT, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Graveyard),
            fixture_card(CREATURE_A, A, Zone::Graveyard),
            fixture_card(CREATURE_A, B, Zone::Graveyard),
            fixture_card(MOUNTAIN, A, Zone::Graveyard),
        ];
        cards.extend((0..5).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        let device = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        fund_red_casts(&mut game, 5);
        submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == device), vec![]);
        assert!(game.trusted_state().object(device).is_err());
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().objects_in(A, Zone::Library).len(), 2);
        assert_eq!(game.trusted_state().objects_in(A, Zone::Graveyard).len(), 1);
        assert_eq!(game.trusted_state().objects_in(B, Zone::Graveyard).len(), 1);
        assert_eq!(game.trusted_state().player(A).unwrap().life, 42);
    }

    #[test]
    fn current_target_branch_reads_the_live_creature_after_a_restored_cast() {
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};

        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].targets = vec![TargetRequirement::Creature];
        spell.abilities[0].instructions = vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0, predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], subtypes_any: vec!["human".into()], ..Default::default()
                },
            }),
            then_body: vec![Operation::ModifyTarget {
                condition: None,
                target: 0, modifier: Modifier { power: 3, toughness: 3, keywords: vec![Keyword::Indestructible], ..Default::default() },
            }],
            else_body: vec![Operation::ModifyTarget {
                condition: None,
                target: 0, modifier: Modifier { power: 2, toughness: 2, ..Default::default() },
            }],
        }];
        for subtype in ["human", "elf"] {
            let catalog = fixture_catalog_v6(vec![
                spell.clone(), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
                creature_def(CREATURE_A, "Subject", &[subtype], 2, 2, ManaColor::Green, vec![], vec![]),
            ]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Battlefield),
            ]);
            let target = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
            let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            fund_red_casts(&mut game, 1);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Object { object: target },
                }]}]);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            let facts = current_characteristics(game.trusted_state(), &catalog, target).unwrap().unwrap();
            assert_eq!(facts.power, Some(if subtype == "human" {5} else {4}));
            assert_eq!(facts.toughness, facts.power);
            assert_eq!(facts.keywords.contains(&Keyword::Indestructible), subtype == "human");
        }
    }

    #[test]
    fn resolution_control_recipient_is_a_nontargeted_choice_for_another_live_player() {
        use _np_rules_native::game::artifacts::instruction::ControlTarget;
        use _np_rules_native::game::wire::ErrorCode;
        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        }}];
        spell.abilities[0].instructions = vec![Operation::ChooseControlRecipient {
            target: ControlTarget::Target { slot: 0 },
        }];
        let catalog = fixture_catalog_v6(vec![spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Gift", &[], 2, 2, ManaColor::Green, vec![], vec![])]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield), fixture_card(CREATURE_A, B, Zone::Battlefield),
        ]);
        fund_red_casts(&mut game, 1);
        let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let subject = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![ChoiceInput { slot: "target_0".into(), values: vec![ChoiceValue::Target {
                target: Target::Object { object: subject },
            }]}]);
        pass_round(&mut game, [A, B]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
        let command = |seat| Command {
            pilot: A, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
            selection: Selection { choices: vec![ChoiceInput { slot:"control_recipient".into(),
                values: vec![ChoiceValue::Target { target: Target::Player { seat } }] }] },
        };
        assert_eq!(offer.choices[0].options, [ChoiceValue::Target { target: Target::Player { seat:B } }]);
        assert_eq!(game.submit(&command(A)).unwrap_err().code, ErrorCode::InvalidSelection);
        assert_eq!(game.trusted_state().object(subject).unwrap().controller, A);
        game.submit(&command(B)).unwrap();
        assert_eq!(game.trusted_state().object(subject).unwrap().controller, B);
        assert_eq!(game.trusted_state().object(subject).unwrap().owner, A);
    }

    #[test]
    fn ordered_reanimation_uses_the_moved_graveyard_incarnation_for_life_loss() {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature], ..Default::default()
        }}];
        spell.abilities[0].instructions = vec![
            Operation::ReanimateTargets { targets: vec![0], tapped:false, entry_counter:None },
            Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
                losers: RecipientRef::Controller, gain: CompanionGain::None,
            }},
        ];
        let mut creature = creature_def(CREATURE_A, "Grave card", &[], 2, 2, ManaColor::Green, vec![], vec![]);
        creature.mana_cost.as_mut().unwrap().generic = 3;
        let catalog = fixture_catalog_v6(vec![spell, creature, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, B, Zone::Graveyard),
        ]);
        let original = find_ref(&game, B, Zone::Graveyard, CREATURE_A);
        let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        fund_red_casts(&mut game, 1);
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target {
                target: Target::Object { object:original },
            }]}]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert!(game.trusted_state().object(original).is_err());
        let card = game.trusted_state().card(original.id).unwrap();
        assert_eq!((card.zone, card.owner, card.controller), (Zone::Battlefield, B, A));
        assert_eq!(game.trusted_state().player(A).unwrap().life, 36);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 40);
    }

    #[test]
    fn first_cast_damage_can_target_the_watcher_controller_and_excludes_the_caster() {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;

        let mut watcher = creature_def(WATCHER, "First cast watcher", &[], 2, 2, ManaColor::Blue,
            vec![], vec![]);
        watcher.abilities.push(AbilityDefinition {
            id: format!("{WATCHER}:caster-damage"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Any, targets_source: false,
                    spell_number: Some(1), spell_number_min: None, off_turn: false,
                    caster_not_active_player: false, caster_is_active_player: false, own_turn: false,
                },
            },
            targets: vec![TargetRequirement::PlayerOtherThanCastActor],
            instructions: vec![Operation::DamageAmount {
                target: 0, amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
            }],
            costs: None, modes: Vec::new(), mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: Vec::new(),
        });
        let catalog = fixture_catalog_v6(vec![
            watcher, red_untargeted_instant(1), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut cards = vec![fixture_card(WATCHER, B, Zone::Battlefield)];
        cards.extend((0..2).map(|_| fixture_card(INSTANT_SPELL, A, Zone::Hand)));
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        fund_red_casts(&mut game, 4);
        cast_red_instant(&mut game);
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let offer = decision.offers.iter()
            .find(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })).unwrap();
        let allowed = ChoiceValue::Target { target: Target::Player { seat: B } };
        assert_eq!(offer.choices[0].options, [allowed.clone()]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![ChoiceInput { slot: offer.choices[0].id.clone(), values: vec![allowed] }]);
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(A).unwrap().life, 40);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 38);
        let second = cast_red_instant(&mut game);
        assert!(!second.events.iter().any(|event|
            matches!(event.kind, EventKind::TriggerDiscovered { .. })));
    }

    #[test]
    fn controlled_noncreature_cast_modifies_and_untaps_only_matching_controlled_subtypes() {
        use _np_rules_native::game::layers::current_characteristics;
        let predicate = ObjectPredicate {
            zones: vec![Zone::Stack],
            controller: ControllerRelation::ContextController,
            types_none: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let operation = Operation::ModifyControllerSubtypesThenUntap {
            subtypes: vec!["bird".into(), "frog".into(), "otter".into(), "rat".into()],
            power: 1, toughness: 1,
        };
        let mut ability = triggered_ability(WATCHER, "subtype-untap", Subscription {
            source: SourceRoster::Battlefield,
            timing: serde_json::from_value(json!({
                "kind":"spell_cast","subject":"any","predicate":predicate
            })).unwrap(),
            cardinality: Cardinality::EachMember, intervening: None, limit: None,
        }, vec![operation]);
        ability.kind = AbilityKind::Triggered {
            event: TriggerEvent::SpellCast { predicate },
        };
        let watcher = creature_def(WATCHER, "Subtype watcher", &[], 2, 2, ManaColor::Blue,
            vec![], vec![ability]);
        let catalog = fixture_catalog_v6(vec![
            watcher, red_untargeted_instant(0), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            creature_def(CREATURE_A, "Bird Frog", &["bird", "frog"], 2, 2, ManaColor::Green, vec![], vec![]),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            FixtureCard { tapped: true, ..fixture_card(CREATURE_A, A, Zone::Battlefield) },
            FixtureCard { tapped: true, ..fixture_card(CREATURE_A, B, Zone::Battlefield) },
        ]);
        let ours = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let theirs = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        fund_red_casts(&mut game, 1);
        cast_red_instant(&mut game);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        for (object, stats, tapped) in [(ours, 3, false), (theirs, 2, true), (watcher, 2, false)] {
            let facts = current_characteristics(game.trusted_state(), &catalog, object).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness, game.trusted_state().object(object).unwrap().tapped), (Some(stats), Some(stats), tapped));
        }
    }

    #[test]
    fn first_qualifying_opponent_cast_loses_its_own_captured_mana_value() {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};

        let predicate = ObjectPredicate {
            zones: vec![Zone::Stack],
            controller: ControllerRelation::Opponent,
            types_none: vec![CardType::Creature],
            ..Default::default()
        };
        let timing = serde_json::from_value(json!({
            "kind":"spell_cast","subject":"any","predicate":predicate,"qualified_spell_cast_number":1
        })).unwrap();
        let watcher = creature_def(
            WATCHER, "First cast watcher", &[], 2, 2, ManaColor::Blue, vec![],
            vec![triggered_ability(WATCHER, "caster-loss", Subscription {
                source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
                intervening: None, limit: None,
            }, vec![Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
                losers: RecipientRef::ContextPlayer, gain: CompanionGain::None,
            }}])],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher, red_untargeted_instant(1), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut cards = vec![fixture_card(WATCHER, B, Zone::Battlefield)];
        cards.extend((0..2).map(|_| fixture_card(INSTANT_SPELL, A, Zone::Hand)));
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        fund_red_casts(&mut game, 4);
        let first = cast_red_instant(&mut game);
        assert!(first.events.iter().any(|event| matches!(&event.kind,
            EventKind::TriggerDiscovered { occurrence } if occurrence.controller == B
            && matches!(occurrence.context, TriggerContext::Cast { caster: A, .. }))));
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(A).unwrap().life, 38);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 40);
        let later = cast_red_instant(&mut game);
        assert!(!later.events.iter().any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(A).unwrap().life, 38);
    }

    #[test]
    fn cast_source_counter_threshold_rechecks_two_queued_triggers() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        use _np_rules_native::game::artifacts::quantity::{
            PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        let watcher = creature_def(
            WATCHER, "Counter watcher", &[], 1, 1, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "growth", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::colored_cast_by_controller(ManaColor::Red),
                cardinality: Cardinality::EachMember,
                intervening: Some(InterveningCondition::Public {
                    condition: PublicCondition::QuantityAtMost {
                        quantity: QueryQuantity {
                            domain: QueryDomain::SourceCounter {counter: CounterKind::PlusOnePlusOne},
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        maximum: 2,
                    },
                }),
                limit: None,
            }, vec![Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }])],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher, red_untargeted_instant(0), basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut cards = vec![fixture_card(WATCHER, A, Zone::Battlefield)];
        cards.extend((0..5).map(|_| fixture_card(INSTANT_SPELL, A, Zone::Hand)));
        cards.extend((0..5).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        fund_red_casts(&mut game, 5);
        for expected in 1..=2 {
            cast_red_instant(&mut game);
            resolve_stack(&mut game);
            assert_eq!(game.trusted_state().counter_count(source, "+1/+1").unwrap(), expected);
        }
        for _ in 0..2 {
            assert!(cast_red_instant(&mut game).events.iter()
                .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));
        }
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().counter_count(source, "+1/+1").unwrap(), 3);
        assert!(!cast_red_instant(&mut game).events.iter()
            .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));
    }

    #[test]
    fn creature_cast_power_threshold_binds_the_caster_and_updates_its_source() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        let predicate = ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() };
        let timing = serde_json::from_value(json!({
            "kind": "spell_cast",
            "subject": "any",
            "predicate": predicate,
            "controller_cast_creature_spell_power_min": 5
        })).unwrap();
        let watcher = creature_def(
            WATCHER, "Creature Cast Watcher", &[], 2, 2, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "growth", Subscription {
                source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
                intervening: None, limit: None,
            }, vec![
                Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 },
                Operation::UntapSource,
            ])],
        );
        let weak = creature_def(CREATURE_A, "Below Threshold", &[], 4, 5, ManaColor::Red, vec![], vec![]);
        let fit = creature_def(CREATURE_B, "At Threshold", &[], 5, 2, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![watcher, weak, fit, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut a_watcher = fixture_card(WATCHER, A, Zone::Battlefield);
        a_watcher.tapped = true;
        let mut b_watcher = fixture_card(WATCHER, B, Zone::Battlefield);
        b_watcher.tapped = true;
        let mut game = game_with(catalog, vec![
            a_watcher, b_watcher, fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Hand), fixture_card(CREATURE_B, A, Zone::Hand),
        ]);
        let own_source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let other_source = find_ref(&game, B, Zone::Battlefield, WATCHER);
        let lands = game.trusted_state().cards().filter_map(|card| {
            (card.definition == MOUNTAIN).then(|| card.reference())
        }).collect::<Vec<_>>();
        for land in lands {
            submit_matching(&mut game, |action| {
                matches!(action, Action::Activate { source, .. } if *source == land)
            }, Vec::new());
        }
        for (definition, expected) in [(CREATURE_A, 0), (CREATURE_B, 1)] {
            let spell = find_ref(&game, A, Zone::Hand, definition);
            let transition = submit_matching(&mut game, |action| {
                matches!(action, Action::Cast { source, .. } if *source == spell)
            }, Vec::new());
            assert_eq!(transition.events.iter().filter(|row| {
                matches!(row.kind, EventKind::TriggerDiscovered { .. })
            }).count(), expected as usize);
            resolve_stack(&mut game);
            let state = game.trusted_state();
            assert_eq!(state.counter_count(own_source, "+1/+1").unwrap(), expected);
            assert_eq!(state.object(own_source).unwrap().tapped, expected == 0);
            assert_eq!(state.counter_count(other_source, "+1/+1").unwrap(), 0);
            assert!(state.object(other_source).unwrap().tapped);
        }
    }

    #[test]
    fn expend_queues_only_the_cast_crossing_and_restores_its_receipt() {
        use _np_rules_native::game::artifacts::cost::{CostSpec, ObjectCost};
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};

        for sacrifice_watcher in [false, true] {
            let watcher = creature_def(
                WATCHER, "Expend Watcher", &[], 2, 2, ManaColor::Red, vec![],
                vec![triggered_ability(
                    WATCHER, "expend", Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Expend { threshold: 4 },
                        cardinality: Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }, vec![Operation::DamageBatch { batch: DamageBatch {
                        recipients: vec![RecipientRef::Opponents],
                        amount: AmountExpr::Fixed(2),
                    }}],
                )],
            );
            let one = creature_def(CREATURE_A, "One Mana", &[], 1, 1, ManaColor::Red, vec![], vec![]);
            let mut three = creature_def(CREATURE_B, "Three Mana", &[], 1, 1, ManaColor::Red, vec![], vec![]);
            three.mana_cost.as_mut().unwrap().generic = 2;
            if sacrifice_watcher {
                three.abilities[0].costs = Some(CostSpec {
                    objects: vec![ObjectCost::Sacrifice { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature], ..Default::default()
                    }}],
                    ..Default::default()
                });
            }
            let catalog = fixture_catalog_v6(vec![
                watcher, one, three, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            ]);
            let mut cards = vec![fixture_card(WATCHER, A, Zone::Battlefield), fixture_card(WATCHER, B, Zone::Battlefield)];
            for definition in [CREATURE_A, CREATURE_B, CREATURE_A] {
                cards.push(fixture_card(definition, A, Zone::Hand));
            }
            for _ in 0..5 {
                cards.push(fixture_card(MOUNTAIN, A, Zone::Battlefield));
            }
            let mut game = game_with(catalog.clone(), cards);
            let watcher_ref = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let lands = game.trusted_state().cards().filter_map(|card| {
                (card.definition == MOUNTAIN && card.zone == Zone::Battlefield)
                    .then(|| card.reference())
            }).collect::<Vec<_>>();
            for land in lands {
                submit_matching(&mut game, |action| {
                    matches!(action, Action::Activate { source, .. } if *source == land)
                }, Vec::new());
            }

            for (definition, expect_trigger) in [(CREATURE_A, false), (CREATURE_B, true), (CREATURE_A, false)] {
                let spell = find_ref(&game, A, Zone::Hand, definition);
                let choices = if sacrifice_watcher && expect_trigger {
                    vec![ChoiceInput {
                        slot: "cost_0".into(),
                        values: vec![ChoiceValue::CostObject { object: watcher_ref }],
                    }]
                } else {
                    Vec::new()
                };
                let transition = submit_matching(&mut game, |action| {
                    matches!(action, Action::Cast { source, .. } if *source == spell)
                }, choices);
                let discoveries = transition.events.iter().filter(|event| {
                    matches!(event.kind, EventKind::TriggerDiscovered { .. })
                }).collect::<Vec<_>>();
                assert_eq!(discoveries.len(), usize::from(expect_trigger));
                if expect_trigger {
                    let cast = transition.events.iter().find(|row| {
                        matches!(row.kind, EventKind::SpellCast { seat: A, .. })
                    }).unwrap();
                    let committed_payment = events::event_at(
                        game.trusted_state(), discoveries[0].cause.expect("payment cause"),
                    ).unwrap();
                    assert!(matches!(committed_payment.kind, EventKind::SpellManaPaid { seat: A, .. }));
                    assert!(committed_payment.id < cast.id);
                    let EventKind::TriggerDiscovered { occurrence } = &discoveries[0].kind else {
                        unreachable!();
                    };
                    assert_eq!(occurrence.controller, A);
                    assert_eq!(occurrence.source, Some(watcher_ref));
                    if sacrifice_watcher {
                        assert!(game.trusted_state().object(watcher_ref).is_err());
                        let departure = transition.events.iter().find(|row| {
                            matches!(row.kind, EventKind::ZoneChanged { from: Some(source), .. }
                                if source == watcher_ref)
                        }).unwrap();
                        assert!(committed_payment.id < departure.id && departure.id < cast.id);
                    }
                    let mut bad = occurrence.clone();
                    let TriggerContext::Cast { spell, .. } = bad.context else { unreachable!(); };
                    bad.context = TriggerContext::Cast { spell, caster: B };
                    assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &bad).is_err());
                    game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
                }
                resolve_stack(&mut game);
                if expect_trigger {
                    assert_eq!(game.trusted_state().player(B).unwrap().life, 38);
                }
            }
            assert_eq!(game.trusted_state().player(B).unwrap().life, 38);
        }
    }

    #[test]
    fn step_begin_intervening_if_checks_at_trigger_and_rechecks_on_resolution() {
        let watcher = creature_def(
            WATCHER,
            "Charge Upkeep Watcher",
            &[],
            1,
            3,
            ManaColor::White,
            Vec::new(),
            vec![triggered_ability(
                WATCHER,
                "upkeep_charge",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "charge".into(),
                        minimum: 1,
                    }),
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(
            catalog.clone(),
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, B, Zone::Library),
                fixture_card(MOUNTAIN, B, Zone::Library),
            ],
        );
        let start_snapshot = serde_json::to_value(game.snapshot()).unwrap();

        fn advance_without_attacking(game: &mut Game) -> Transition {
            submit_matching(
                game,
                |action| {
                    matches!(
                        action,
                        Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers
                    )
                },
                Vec::new(),
            )
        }

        // Without a charge counter, A's next upkeep does not trigger.
        let mut seen_trigger = false;
        while scheduler::turn(game.trusted_state()).number < 3 {
            let actor = game.decision_owner().unwrap();
            let tr = advance_without_attacking(&mut game);
            if tr.events.iter().any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. })) {
                seen_trigger = true;
            }
            let _ = actor;
        }
        assert_eq!(scheduler::turn(game.trusted_state()).step, Step::Upkeep);
        assert!(!seen_trigger);

        // With a charge counter present at upkeep, the trigger fires.
        let mut charged_json = start_snapshot;
        let ts = charged_json["state"]["timestamp"].as_u64().unwrap().max(1);
        charged_json["state"]["timestamp"] = json!(ts);
        let watcher_id = game.trusted_state().objects_in(A, Zone::Battlefield)[0];
        let watcher_key = watcher_id.0.to_string();
        let watcher_card = &mut charged_json["state"]["cards"][&watcher_key];
        watcher_card["counters"] = json!({ "charge": 1 });
        watcher_card["counter_timestamps"] = json!({ "charge": ts });
        let mut charged =
            Game::restore(catalog.clone(), serde_json::from_value(charged_json).unwrap()).unwrap();
        let mut triggered = false;
        while scheduler::stack(charged.trusted_state()).is_empty() {
            let tr = advance_without_attacking(&mut charged);
            if tr.events.iter().any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. })) {
                triggered = true;
            }
            if scheduler::turn(charged.trusted_state()).number > 4 {
                break;
            }
        }
        assert!(triggered);
        let entry = &scheduler::stack(charged.trusted_state())[0];
        assert!(events::intervening_condition_holds(charged.trusted_state(), &catalog, entry).unwrap());

        // Removing the charge counter before resolution causes the intervening-if recheck to fail.
        let mut drained_json = serde_json::to_value(charged.snapshot()).unwrap();
        let drained_card = &mut drained_json["state"]["cards"][&watcher_key];
        drained_card["counters"] = json!({});
        drained_card["counter_timestamps"] = json!({});
        let mut drained =
            Game::restore(catalog.clone(), serde_json::from_value(drained_json).unwrap()).unwrap();
        let drained_entry = &scheduler::stack(drained.trusted_state())[0];
        assert!(!events::intervening_condition_holds(drained.trusted_state(), &catalog, drained_entry).unwrap());
        let hand_before = drained.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
        resolve_stack(&mut drained);
        assert_eq!(
            drained.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count,
            hand_before
        );
    }



    #[test]
    fn declared_attacker_token_uses_the_committed_player_in_multiplayer() {
        assert_declared_attacker_token_receipts(false);
    }

    #[test]
    fn own_direct_attack_creates_one_glimmer_for_each_committed_player_after_restore() {
        assert_declared_attacker_token_receipts(true);
    }

    fn assert_declared_attacker_token_receipts(own_attack: bool) {
        use _np_rules_native::game::artifacts::TokenDefinition;
        use _np_rules_native::game::combat::{self, AttackRecipient};
        use _np_rules_native::game::events::{AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender};

        let parent_ability = format!("{WATCHER}:declared-attacker-token");
        let token_id = format!("token:{parent_ability}:0");
        let mut token = TokenDefinition {
            id: token_id.clone(), parent_card: WATCHER.into(), parent_ability,
            instruction_path: None, definition_sha256: String::new(),
            name: "Inkling Token".into(), card_types: vec![CardType::Creature],
            subtypes: vec!["inkling".into()], colors: vec![ManaColor::White, ManaColor::Black],
            power: Some(2), toughness: Some(1), keywords: vec![Keyword::Flying],
            abilities: vec![], legendary: false,
        };
        if own_attack {
            token.name = "Glimmer Token".into();
            token.card_types.push(CardType::Enchantment);
            token.subtypes = vec!["glimmer".into()];
            token.colors = vec![ManaColor::White];
            token.power = Some(1);
            token.keywords.clear();
        }
        token.definition_sha256 = canonical_sha256(
            &serde_json::to_value(&token).unwrap(), "definition_sha256",
        );
        let watcher = creature_def(WATCHER, "Observer", &[], 1, 4, ManaColor::Black, vec![],
            vec![triggered_ability(WATCHER, "declared-attacker-token", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::PlayerAttacked {
                    attacker: if own_attack { PlayerAttackedAttacker::Controller } else { PlayerAttackedAttacker::Any },
                    defender: if own_attack { PlayerAttackedDefender::AnyPlayer } else { PlayerAttackedDefender::Opponent },
                    min_attackers: 1, per_player: true,
                }},
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }, vec![Operation::CreateDeclaredAttackerToken { token: token_id.clone(), attacking: true }])]);
        let attacker = creature_def(CREATURE_A, "Scout", &[], 2, 2,
            ManaColor::White, vec![], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            watcher, attacker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ], vec![token]);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "bound-declared-attacker-token".into(), seed: 102, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![
                fixture_card(WATCHER, if own_attack { A } else { B }, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        }).unwrap();
        let mut attackers = game.trusted_state().cards().filter(|card| card.definition == CREATURE_A)
            .map(|card| card.reference()).collect::<Vec<_>>();
        attackers.sort_unstable();
        let c = SeatId(2);
        for _ in 0..20 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass(&mut game);
        }
        let declared = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            attackers.iter().zip([B, c, c]).map(|(&object, seat)| ChoiceInput {
                slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
            }).collect());
        let receipts = declared.events.iter().filter_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).collect::<Vec<_>>();
        let expected_seats = if own_attack { vec![B, c] } else { vec![c] };
        assert_eq!(receipts.len(), expected_seats.len());
        for receipt in receipts {
            let mut forged = receipt.clone();
            let TriggerContext::Attack { recipient, .. } = &mut forged.context
                else { panic!("expected an attack receipt"); };
            *recipient = AttackRecipient::Player(A);
            assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &forged).is_err());
            events::validate_trigger_receipt(game.trusted_state(), &catalog, receipt).unwrap();
        }

        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        if own_attack {
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let slot = decision.offers.iter().find(|offer| offer.action == Action::Choose)
                .and_then(|offer| offer.choices.iter().find(|slot| slot.id == "trigger_order"))
                .expect("the attacking player orders both direct-attack triggers");
            assert_eq!(slot.options.len(), expected_seats.len());
            submit_matching(&mut game, |action| *action == Action::Choose, vec![ChoiceInput {
                slot: slot.id.clone(),
                values: slot.options.clone(),
            }]);
        }
        assert_eq!(scheduler::stack(game.trusted_state()).len(), expected_seats.len());
        resolve_stack(&mut game);
        let state = game.trusted_state();
        let created = state.battlefield().filter(|card| card.definition == token_id).collect::<Vec<_>>();
        assert_eq!(created.len(), expected_seats.len());
        for seat in expected_seats {
            let mut aimed = created.iter().filter(|created| {
                combat::attack_recipient(state, created.reference()) == Some(AttackRecipient::Player(seat))
            });
            let token = aimed.next().expect("token for original defending player");
            assert_eq!((token.owner, token.controller, token.tapped), (A, A, true));
            assert!(aimed.next().is_none());
        }
    }

    #[test]
    fn attached_player_attack_token_offers_the_choice_to_the_attacker_after_restore() {
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, PlayerEnchant};
        use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};
        use _np_rules_native::game::artifacts::TokenDefinition;
        use _np_rules_native::game::attachments::{self, AuraEntry, AuraEntryProgress};
        use _np_rules_native::game::combat;
        use _np_rules_native::game::events::{AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender};

        let enchant = AuraEnchant {
            ability: format!("{PLAYER_AURA}:static:front:n1"), predicate: None,
            player: Some(PlayerEnchant::Any),
        };
        use _np_rules_native::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
        let parent_ability = format!("{PLAYER_AURA}:optional-attack-token");
        let child_path = InstructionPath::flat(0).unwrap().child(InstructionBranch::Optional, 0).unwrap();
        let address = json!({
            "kind": "native-nested-token-v4", "ability": &parent_ability, "path": &child_path
        });
        let token_id = format!("token:v4:{}", canonical_sha256(&address, ""));
        let mut token = TokenDefinition {
            id: token_id.clone(), parent_card: PLAYER_AURA.into(), parent_ability,
            instruction_path: Some(child_path), definition_sha256: String::new(),
            name: "Zombie Token".into(), card_types: vec![CardType::Creature],
            subtypes: vec!["zombie".into()], colors: vec![ManaColor::Black],
            power: Some(2), toughness: Some(2), keywords: vec![], abilities: vec![], legendary: false,
        };
        token.definition_sha256 = canonical_sha256(
            &serde_json::to_value(&token).unwrap(), "definition_sha256",
        );
        let aura = CardDefinition {
            layout: Default::default(), secondary_face: None, id: PLAYER_AURA.into(),
            name: "Attack observer Aura".into(), card_types: vec![CardType::Enchantment],
            legendary: false, basic: false, snow: false, world: false, token: false,
            subtypes: vec!["aura".into()], power: None, toughness: None, keywords: vec![],
            colors: vec![], color_identity: vec![],
            mana_cost: Some(ManaCost { generic: 1, colored: [0; 6] }),
            abilities: vec![
                spell_ability(PLAYER_AURA, vec![enchant.target_requirement()], vec![]),
                triggered_ability(PLAYER_AURA, "optional-attack-token", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::PlayerAttacked {
                        attacker: PlayerAttackedAttacker::Any,
                        defender: PlayerAttackedDefender::AttachedPlayer,
                        min_attackers: 1, per_player: true,
                    }},
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }, vec![Operation::OptionalControlled { optional: OptionalControlled {
                    actor: RecipientRef::ContextPlayer,
                    body: vec![Operation::CreateDeclaredAttackerToken { token: token_id.clone(), attacking: false }],
                }}]),
            ],
            aura_enchant: Some(enchant.clone()), source: card_provenance(), saga_final_chapter: None,
        };
        let attacker = creature_def(CREATURE_A, "Scout", &[], 2, 2,
            ManaColor::White, vec![], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            aura, attacker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ], vec![token]);
        let game = game_with(catalog.clone(), vec![
            fixture_card(PLAYER_AURA, B, Zone::Hand),
            fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let source = find_ref(&game, B, Zone::Hand, PLAYER_AURA);
        let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let AuraEntryProgress::Attach(attachment) = attachments::prepare_aura_entry(
            &state, &catalog, &enchant, source, B, AuraEntry::EffectPlayer(B),
        ).unwrap() else { panic!("player Aura must have a legal fixture attachment"); };
        let proposal = ZoneProposal::for_object(&state, source, Zone::Battlefield, Some(B)).unwrap();
        events::move_zone_attached(&mut state, &catalog, proposal, &enchant, attachment).unwrap();
        let mut game = Game::restore(catalog.clone(), state.snapshot(catalog.fingerprint())).unwrap();

        for _ in 0..20 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
            pass(&mut game);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
        pass_round(&mut game, [A, B]);
        assert_eq!(game.decision_owner(), Some(A));
        let before_choice = game.snapshot();

        for (answer, expected) in [("apply", 1), ("decline", 0)] {
            let mut replay = Game::restore(catalog.clone(), before_choice.clone()).unwrap();
            let decision = replay.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let value = ChoiceValue::Option { id: answer.into() };
            let slot = offer.choices.iter().find(|slot| slot.options.contains(&value)).unwrap();
            let input = ChoiceInput { slot: slot.id.clone(), values: vec![value] };
            let forged = Command {
                pilot: B, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices: vec![input.clone()] },
            };
            assert!(replay.submit(&forged).is_err());
            submit_matching(&mut replay, |action| *action == Action::Choose, vec![input]);
            let state = replay.trusted_state();
            let created = state.battlefield().filter(|card| card.definition == token_id)
                .collect::<Vec<_>>();
            assert_eq!(created.len(), expected);
            for token in created {
                assert_eq!((token.owner, token.controller, token.tapped), (A, A, true));
                assert_eq!(combat::attack_recipient(state, token.reference()), None);
            }
        }
    }

    #[test]
    fn self_attack_power_condition_reads_the_declared_sources_live_power() {
        use _np_rules_native::game::artifacts::quantity::{
            ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        use _np_rules_native::game::events::{AttackSubject, InterveningCondition};

        let guard = PublicCondition::All { conditions: vec![
            PublicCondition::ObjectMatches {
                subject: ConditionSubject::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                },
            },
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, minimum: 6,
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceStat { characteristic: EffectiveStat::Power },
                    predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
                },
            },
        ]};
        for (power, expected) in [(5, false), (6, true)] {
            let source = creature_def(WATCHER, "Attack draw observer", &[], power, 4,
                ManaColor::White, Vec::new(), vec![triggered_ability(WATCHER, "power-draw", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::Source },
                    cardinality: Cardinality::EachMember, limit: None,
                    intervening: Some(InterveningCondition::Public { condition: guard.clone() }),
                }, vec![Operation::Draw { amount: 1 }])]);
            let catalog = fixture_catalog_v6(vec![
                source, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            ]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ]);
            let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
            for _ in 0..20 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass(&mut game);
            }
            let hand_before = game.trusted_state().objects_in(A, Zone::Hand).len();
            let attack = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                vec![ChoiceInput {
                    slot: declaration_slot_id(source),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
                }]);
            assert_eq!(attack.events.iter().any(|event| matches!(event.kind,
                EventKind::TriggerDiscovered { .. })), expected);
            let mut game = Game::restore(catalog, game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(game.trusted_state().objects_in(A, Zone::Hand).len(),
                       hand_before + usize::from(expected));
        }
    }

    #[test]
    fn opponent_attack_group_binds_only_creatures_aimed_at_that_opponent() {
        use _np_rules_native::game::events::AttackSubject;
        use _np_rules_native::game::layers::current_characteristics;

        let watcher = creature_def(WATCHER, "Opponent Attack Observer", &[], 1, 4,
            ManaColor::Red, Vec::new(), vec![triggered_ability(
                WATCHER, "opponent_group", Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::OpponentAttackRecipientGroup },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                },
                vec![Operation::GrantMenaceToAttackRecipientGroup],
            )]);
        let attacker = creature_def(CREATURE_A, "Opponent Scout", &[], 2, 2,
            ManaColor::White, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![watcher, attacker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let c = SeatId(2);
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "opponent-group-modifier".into(), seed: 102, first_player: A, config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                label: label.into(), life: 40,
            }).collect(),
            cards: vec![
                fixture_card(WATCHER, B, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        }).unwrap();
        let mut attackers = game.trusted_state().cards().filter(|card| card.definition == CREATURE_A)
            .map(|card| card.reference()).collect::<Vec<_>>();
        attackers.sort_unstable();
        for _ in 0..20 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers {
                break;
            }
            pass(&mut game);
        }
        let declaration = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
            attackers.iter().zip([B, c, c]).map(|(&object, seat)| ChoiceInput {
                slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
            }).collect());
        let receipts = declaration.events.iter().filter_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).collect::<Vec<_>>();
        let [receipt] = receipts.as_slice() else { panic!("expected one qualifying attack group"); };
        assert_eq!(receipt.controller, B);
        assert!(matches!(receipt.context, TriggerContext::Attack { recipient, .. }
            if recipient.defending_player() == c));
        events::validate_trigger_receipt(game.trusted_state(), &catalog, receipt).unwrap();
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        for (&attacker, expected) in attackers.iter().zip([false, true, true]) {
            let facts = current_characteristics(game.trusted_state(), &catalog, attacker)
                .unwrap().unwrap();
            assert_eq!(facts.has_keyword(Keyword::Menace), expected);
        }
    }


    #[test]
    fn legendary_band_grant_issues_real_band_and_rejects_nonlegendary_member() {
        use _np_rules_native::game::artifacts::continuous::RecipientBinding;
        use _np_rules_native::game::combat::{BandQuality, CombatEvent};

        let mut grant = basic_land_def(MOUNTAIN, "Band Grant Land", ManaColor::Red);
        grant.basic = false;
        grant.subtypes.clear();
        grant.color_identity.clear();
        grant.abilities.clear();
        let mut static_program = spell_ability(MOUNTAIN, Vec::new(), Vec::new());
        static_program.id = format!("{MOUNTAIN}:bands");
        static_program.kind = AbilityKind::BandsWithOther {
            recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, colors_all: vec![ManaColor::Red],
                legendary: Some(true), ..ObjectPredicate::default()
            } },
            quality: BandQuality::Legendary,
        };
        grant.abilities.push(static_program);
        let make = |id, name, color, legendary| {
            let mut creature = creature_def(id, name, &[], 2, 2, color, Vec::new(), Vec::new());
            creature.legendary = legendary;
            creature
        };
        let catalog = fixture_catalog_v6(vec![
            grant,
            make(CREATURE_A, "Matching Legendary Creature", ManaColor::Red, true),
            make(CREATURE_B, "Uncolored for Grant Legendary Creature", ManaColor::Green, true),
            make(WATCHER, "Nonlegendary Creature", ManaColor::Red, false),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(MOUNTAIN, A, Zone::Hand),
            fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(CREATURE_B, A, Zone::Battlefield),
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let leader = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let second = find_ref(&game, A, Zone::Battlefield, CREATURE_B);
        let nonlegend = find_ref(&game, A, Zone::Battlefield, WATCHER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::PrecombatMain { break }
            pass_round(&mut game, [A, B]);
        }
        let land = find_ref(&game, A, Zone::Hand, MOUNTAIN);
        submit_matching(&mut game, |action| matches!(action, Action::PlayLand { source } if *source == land),
            Vec::new());
        let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        let observation = game.observe(Viewer::Seat(A)).unwrap();
        let decision = observation.decision.unwrap();
        assert!(!decision.offers.iter().any(|offer|
            matches!(offer.action, Action::Activate { source, .. } if source == land)));
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| offer.action == Action::DeclareAttackers).unwrap();
        let ordered_band = |follower| [leader, follower].into_iter().flat_map(|object| [
            ChoiceInput { slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }] },
            ChoiceInput { slot: format!("band:{}", declaration_slot_id(object)),
                values: vec![ChoiceValue::Number { value: 1 }] },
        ]).collect();
        let rejected = Command {
            pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices: ordered_band(nonlegend) },
        };
        assert!(game.submit(&rejected).is_err());
        let receipt = submit_matching(&mut game, |action| *action == Action::DeclareAttackers, ordered_band(second));
        assert!(receipt.events.iter().any(|row| matches!(&row.kind,
            EventKind::Combat(CombatEvent::AttackBandsDeclared { bands, .. })
                if matches!(bands.as_slice(), [band] if band.members.contains(&leader) && band.members.contains(&second)
                    && band.members.len() == 2))));
        Game::restore(catalog, game.snapshot()).unwrap();
    }


    fn awaken_test_spell() -> CardDefinition {
        use _np_rules_native::game::artifacts::{CounterKind, ManaCost, awaken};
        let mut spell = red_untargeted_instant(0);
        let ordinary = &mut spell.abilities[0];
        ordinary.targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
        }];
        ordinary.instructions = vec![Operation::AddCounters {
            target: 0, kind: CounterKind::PlusOnePlusOne, count: 2,
        }];
        let paid_id = format!("{}:awaken", ordinary.id);
        let paid = awaken::paid_program(ordinary, paid_id, ManaCost { generic: 2,
            colored: [0,0,0,1,0,0] }, 3).unwrap();
        spell.abilities.push(paid);
        spell
    }

    fn awaken_target(slot: &str, object: ObjectRef) -> ChoiceInput {
        ChoiceInput { slot:slot.into(), values:vec![ChoiceValue::Target { target:Target::Object { object } }] }
    }

    #[test]
    fn awaken_cast_validates_additional_land_price_and_retains_its_form_after_restore() {
        use _np_rules_native::game::artifacts::CounterKind;
        let spell = awaken_test_spell();
        let normal = spell.abilities[0].id.clone();
        let awakened = spell.abilities[1].id.clone();
        let catalog = fixture_catalog_v6(vec![spell, basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        for awake in [false,true] {
            let mut cards = vec![fixture_card(INSTANT_SPELL,A,Zone::Hand),
                fixture_card(MOUNTAIN,B,Zone::Battlefield)];
            cards.extend((0..3).map(|_| fixture_card(MOUNTAIN,A,Zone::Battlefield)));
            let mut game=game_with(catalog.clone(),cards);
            fund_red_casts(&mut game,3);
            let source=find_ref(&game,A,Zone::Hand,INSTANT_SPELL);
            let land=find_ref(&game,A,Zone::Battlefield,MOUNTAIN);
            let wrong=find_ref(&game,B,Zone::Battlefield,MOUNTAIN);
            let decision=game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer=decision.offers.iter().find(|offer| matches!(&offer.action,
                Action::Cast{source:actual,ability} if *actual==source && ability==if awake {&awakened}else{&normal}
            )).unwrap();
            let extra=offer.choices.iter().find(|slot|slot.id=="target_1");
            assert_eq!(extra.is_some(),awake);
            if let Some(extra)=extra {
                assert!(extra.options.contains(&ChoiceValue::Target {target:Target::Object {object:land}}));
                assert!(!extra.options.contains(&ChoiceValue::Target {target:Target::Object {object:wrong}}));
                let choice=ChoiceInput {slot:"cast_method".into(),values:vec![ChoiceValue::Option {id:"awaken".into()}]};
                let mut bad=Command {pilot:A,expected_revision:decision.revision,decision_id:decision.id,
                    offer_id:offer.id,selection:Selection {choices:vec![choice,awaken_target("target_0",land)]}};
                let saved=game.snapshot();
                assert!(game.submit(&bad).is_err());
                assert_eq!(game.snapshot(),saved);
                bad.selection.choices.push(awaken_target("target_1",wrong));
                assert!(game.submit(&bad).is_err());
                assert_eq!(game.snapshot(),saved);
            }
            let mut choices=vec![awaken_target("target_0",land)];
            if awake {
                choices.push(awaken_target("target_1",land));
                choices.push(ChoiceInput {slot:"cast_method".into(),values:vec![ChoiceValue::Option {id:"awaken".into()}]});
            }
            let transition=submit_matching(&mut game,|action|matches!(action,Action::Cast{source:actual,ability}
                if *actual==source && ability==if awake {&awakened}else{&normal}),choices);
            let spent=transition.events.iter().find_map(|event| match &event.kind {
                EventKind::SpellCast {ability,spent,..} if ability==if awake {&awakened}else{&normal} =>
                    Some(spent.iter().sum::<u32>()), _=>None,
            }).unwrap();
            assert_eq!(spent,if awake {3}else{1});
            let mut restored=Game::restore(catalog.clone(),game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(),restored.snapshot());
            let restored=Game::restore(catalog.clone(),restored.snapshot()).unwrap();
            let state=restored.trusted_state();
            assert_eq!(state.counter_kind_count(land,CounterKind::PlusOnePlusOne).unwrap(),if awake {5}else{2});
            let facts=_np_rules_native::game::layers::current_characteristics(state,&catalog,land).unwrap().unwrap();
            assert!(facts.has_type(CardType::Land));
            assert_eq!(facts.has_type(CardType::Creature),awake);
            assert_eq!(facts.has_keyword(Keyword::Haste),awake);
            if awake {
                assert!(facts.subtypes.contains(&"elemental".to_owned()));
                assert_eq!((facts.power,facts.toughness),(Some(5),Some(5)));
            }
        }
    }

    #[test]
    fn awaken_losing_the_land_still_resolves_a_legal_ordinary_target() {
        use _np_rules_native::game::artifacts::CounterKind;
        let spell=awaken_test_spell();
        let awakened=spell.abilities[1].id.clone();
        let reply_id="2a2555a4-a06a-4268-bc4b-ae58b29b19af";
        let mut reply=red_untargeted_instant(0);
        reply.id=reply_id.into();
        reply.abilities[0]=spell_ability(reply_id,vec![TargetRequirement::Object {predicate:ObjectPredicate{
            zones:vec![Zone::Battlefield],types_any:vec![CardType::Land],..Default::default()
        }}],vec![Operation::ReturnToHand{target:0}]);
        let catalog=fixture_catalog_v6(vec![
            spell,reply,creature_def(CREATURE_A,"Ordinary target",&[],2,2,ManaColor::Red,vec![],vec![]),
            basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red),
        ]);
        let mut cards=vec![fixture_card(INSTANT_SPELL,A,Zone::Hand),fixture_card(reply_id,B,Zone::Hand),
            fixture_card(MOUNTAIN,B,Zone::Battlefield),fixture_card(CREATURE_A,B,Zone::Battlefield)];
        cards.extend((0..3).map(|_|fixture_card(MOUNTAIN,A,Zone::Battlefield)));
        let mut game=game_with(catalog.clone(),cards);
        fund_red_casts(&mut game,3);
        let own_land=find_ref(&game,A,Zone::Battlefield,MOUNTAIN);
        let theirs=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
        let source=find_ref(&game,A,Zone::Hand,INSTANT_SPELL);
        submit_matching(&mut game,|action|matches!(action,Action::Cast{source:actual,ability}
            if *actual==source&&ability==&awakened),vec![
            awaken_target("target_0",theirs),awaken_target("target_1",own_land),
            ChoiceInput{slot:"cast_method".into(),values:vec![ChoiceValue::Option{id:"awaken".into()}]},
        ]);
        if game.decision_owner()==Some(A) { pass(&mut game); }
        let land=find_ref(&game,B,Zone::Battlefield,MOUNTAIN);
        submit_matching(&mut game,|action|matches!(action,Action::Activate{source,..}if *source==land),vec![]);
        let source=find_ref(&game,B,Zone::Hand,reply_id);
        submit_matching(&mut game,|action|matches!(action,Action::Cast{source:actual,..}if *actual==source),
            vec![awaken_target("target_0",own_land)]);
        let mut game=Game::restore(catalog,game.snapshot()).unwrap();
        resolve_stack(&mut game);
        let state=game.trusted_state();
        assert_eq!(state.counter_kind_count(theirs,CounterKind::PlusOnePlusOne).unwrap(),2);
        assert!(state.object(own_land).is_err());
        assert_eq!(state.card(own_land.id).unwrap().zone,Zone::Hand);
    }

    #[test]
    fn copied_awaken_spell_keeps_the_alternate_body_without_paying_again() {
        use _np_rules_native::game::artifacts::{CounterKind,instruction::{StackCopySource,StackCopyTargetMode}};
        let awaken=awaken_test_spell();
        let awakened=awaken.abilities[1].id.clone();
        let copy_id="8bbb2418-b882-4c99-b6b0-49cfa1b44068";
        let mut duplicate=red_untargeted_instant(0);
        duplicate.id=copy_id.into();
        duplicate.abilities[0]=spell_ability(copy_id,vec![TargetRequirement::StackSpell {
            exclude_self:true,predicate:None,
        }],vec![Operation::CopyStackItem {
            source:StackCopySource::Target{slot:0},target_mode:StackCopyTargetMode::RetainTargetsOnly,
        }]);
        let catalog=fixture_catalog_v6(vec![awaken,duplicate,basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red)]);
        let mut cards=vec![fixture_card(INSTANT_SPELL,A,Zone::Hand),fixture_card(copy_id,A,Zone::Hand)];
        cards.extend((0..4).map(|_|fixture_card(MOUNTAIN,A,Zone::Battlefield)));
        let mut game=game_with(catalog.clone(),cards);
        fund_red_casts(&mut game,4);
        let land=find_ref(&game,A,Zone::Battlefield,MOUNTAIN);
        let spell=find_ref(&game,A,Zone::Hand,INSTANT_SPELL);
        submit_matching(&mut game,|action|matches!(action,Action::Cast{source,ability,..}
            if *source==spell&&ability==&awakened),vec![
            awaken_target("target_0",land),awaken_target("target_1",land),
            ChoiceInput{slot:"cast_method".into(),values:vec![ChoiceValue::Option{id:"awaken".into()}]},
        ]);
        let stack=scheduler::stack(game.trusted_state()).last().unwrap().id;
        let spell=find_ref(&game,A,Zone::Hand,copy_id);
        if game.decision_owner()==Some(B) { pass(&mut game); }
        submit_matching(&mut game,|action|matches!(action,Action::Cast{source,..}if *source==spell),
            vec![ChoiceInput{slot:"target_0".into(),values:vec![ChoiceValue::Target{target:Target::Stack{stack}}]}]);
        for _ in 0..6 {
            if scheduler::stack(game.trusted_state()).iter().any(|entry|
                entry.object.source.is_some_and(|source|game.trusted_state().object(source)
                    .is_ok_and(|card|card.kind==_np_rules_native::game::state::ObjectKind::Copy))) { break; }
            pass(&mut game);
        }
        let [original, copied] = scheduler::stack(game.trusted_state()) else {
            panic!("the paid original and its unpaid copy must both remain");
        };
        let copy_source = copied.object.source.unwrap();
        let copy_stack = copied.id;
        let copy_added = copied.public_announcement.unwrap();
        let copied_card = game.trusted_state().object(copy_source).unwrap();
        assert_eq!(copied_card.kind, _np_rules_native::game::state::ObjectKind::Copy);
        assert!(copied.paid_cost.is_none() && copied.action_announcement.is_none());
        assert_eq!(copied.object.program.ability.as_ref(), Some(&awakened));

        let mut wrong_origin = serde_json::to_value(game.snapshot()).unwrap();
        let copy_placement = serde_json::to_value(copied.public_announcement.unwrap()).unwrap();
        let original_cast = serde_json::to_value(original.action_announcement.unwrap()).unwrap();
        let copy_announcement = wrong_origin["state"]["events"]["journal"].as_array_mut().unwrap()
            .iter_mut().find(|row| row["id"] == copy_placement).unwrap();
        copy_announcement["cause"] = original_cast;
        assert!(Game::restore(catalog.clone(), serde_json::from_value(wrong_origin).unwrap()).is_err());

        let other = game.trusted_state().battlefield().find(|card| {
            card.definition == MOUNTAIN && card.controller == A && card.reference() != land
        }).unwrap().reference();
        let mut altered = serde_json::to_value(game.snapshot()).unwrap();
        let copy = altered["state"]["scheduler"]["stack"].as_array_mut().unwrap().iter_mut()
            .find(|row| row["is_copy"] == true).unwrap();
        copy["object"]["targets"][1] = serde_json::to_value(Target::Object {object:other}).unwrap();
        assert!(Game::restore(catalog.clone(),serde_json::from_value(altered).unwrap()).is_err());

        let mut game=Game::restore(catalog,game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().counter_kind_count(land,CounterKind::PlusOnePlusOne).unwrap(),10);
        let state = game.trusted_state();
        let conclusion = events::journal(state).iter().find_map(|row| match &row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::StackConcluded { conclusion })
                if conclusion.stack == copy_stack => Some(conclusion),
            _ => None,
        }).expect("the copy must retire with its original public announcement");
        assert_eq!(conclusion.announcement, Some(copy_added));
        assert_eq!(conclusion.source, Some(copy_source));
        assert!(matches!(events::event_at(state, conclusion.arrival.unwrap()).map(|event| &event.kind),
            Some(EventKind::ZoneChanged {
                from: Some(previous), origin: Zone::Stack, destination: Zone::Graveyard, ..
            }) if *previous == copy_source));
    }


    #[test]
    fn optional_blocked_attacker_return_preserves_owner_and_saved_choice() {
        use _np_rules_native::game::artifacts::RecipientRef;
        use _np_rules_native::game::artifacts::recipient::OptionalControlled;
        use _np_rules_native::game::events::BecomesBlockedSubject;

        let watcher = creature_def(WATCHER, "Optional Return Observer", &[], 1, 4, ManaColor::Blue,
            Vec::new(), vec![triggered_ability(WATCHER, "return_blocked",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::BecomesBlocked { subject: BecomesBlockedSubject::Controlled },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                },
                vec![Operation::OptionalControlled { optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::MoveEventCardToOwnerZone {
                        destination: Zone::Hand, position: None, require_zone_change_counter: true,
                    }],
                }}],
            )]);
        let attacker = creature_def(CREATURE_A, "Borrowed Attacker", &[], 3, 4, ManaColor::Red,
            vec![Keyword::Haste], Vec::new());
        let blocker = creature_def(BLOCKER, "Blocker", &[], 2, 3, ManaColor::White, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![
            watcher, attacker, blocker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut fixture_attacker = fixture_card(CREATURE_A, B, Zone::Battlefield);
        fixture_attacker.controller = A;
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield), fixture_attacker,
            fixture_card(BLOCKER, B, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let attacker = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let blocker = find_ref(&game, B, Zone::Battlefield, BLOCKER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(attacker),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        pass_round(&mut game, [A, B]);
        let blocked = submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
            slot: declaration_slot_id(blocker),
            values: vec![ChoiceValue::Target { target: Target::Object { object: attacker } }],
        }]);
        let receipt = blocked.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        assert_eq!(receipt.controller, A);
        assert!(matches!(receipt.context, TriggerContext::BlockPair { .. }));
        pass_round(&mut game, [A, B]);
        for (answer, expected_zone) in [("apply", Zone::Hand), ("decline", Zone::Battlefield)] {
            let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let decision = replay.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let slot = decision.offers.iter().find(|offer| offer.action == Action::Choose)
                .unwrap().choices.iter().find(|slot| slot.options.contains(
                    &ChoiceValue::Option { id: answer.to_owned() }
                )).unwrap();
            submit_matching(&mut replay, |action| *action == Action::Choose, vec![ChoiceInput {
                slot: slot.id.clone(), values: vec![ChoiceValue::Option { id: answer.to_owned() }],
            }]);
            let found = replay.trusted_state().cards().find(|card| card.definition == CREATURE_A).unwrap();
            assert_eq!(found.zone, expected_zone);
            assert_eq!(found.owner, B);
            if answer == "apply" { assert_eq!(found.controller, B); }
            assert_eq!(replay.trusted_state().object(blocker).unwrap().zone, Zone::Battlefield);
        }
    }


    #[test]
    fn combat_participant_damage_hits_the_attacker_then_the_blocker() {
        assert_combat_participant_damage(true);
    }

    #[test]
    fn opponent_entry_life_loss_resumes_the_watchers_choice_and_original_player() {
        use _np_rules_native::game::artifacts::recipient::OptionalControlled;
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
        use _np_rules_native::game::events::{SubjectRelation, ZoneTiming};

        let watcher = creature_def(WATCHER, "Life watcher", &[], 1, 1, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "opponent-entry-loss", Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Opponent, types_any: vec![CardType::Creature],
                        ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                intervening: None, limit: None,
            }, vec![Operation::OptionalControlled { optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::LifeBatch { batch: LifeBatch {
                    amount: AmountExpr::Fixed(1), losers: RecipientRef::ContextPlayer,
                    gain: CompanionGain::None,
                }}],
            }}])]);
        let entering = creature_def(CREATURE_A, "Entering creature", &[], 2, 2, ManaColor::Red, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![watcher, entering,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        for owner in [A, B] {
            let mut cards = vec![fixture_card(WATCHER, owner, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Hand)];
            cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
            let mut game = game_with(catalog.clone(), cards);
            fund_red_casts(&mut game, 4);
            let creature = find_ref(&game, A, Zone::Hand, CREATURE_A);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == creature),
                Vec::new());
            let completed = pass_round(&mut game, [A, B]);
            let found = completed.events.iter().any(|row| matches!(&row.kind,
                EventKind::TriggerDiscovered { occurrence } if occurrence.controller == B));
            assert_eq!(found, owner == B);
            if owner == A {
                assert!(scheduler::stack(game.trusted_state()).is_empty());
                assert_eq!(game.trusted_state().player(A).unwrap().life, 40);
                continue;
            }
            pass_round(&mut game, [A, B]);
            assert_eq!(game.decision_owner(), Some(B));
            for (answer, life) in [("apply", 39), ("decline", 40)] {
                let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
                let choice = ChoiceValue::Option { id: answer.into() };
                let decision = replay.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
                let slot = decision.offers.iter().find(|offer| offer.action == Action::Choose)
                    .unwrap().choices.iter().find(|slot| slot.options.contains(&choice)).unwrap();
                submit_matching(&mut replay, |action| *action == Action::Choose,
                    vec![ChoiceInput { slot: slot.id.clone(), values: vec![choice] }]);
                assert_eq!(replay.trusted_state().player(A).unwrap().life, life);
                assert_eq!(replay.trusted_state().player(B).unwrap().life, 40);
            }
        }
    }


    #[test]
    fn tapped_creature_uses_its_own_power_and_controller_after_the_committed_tap() {
        use _np_rules_native::game::artifacts::instruction::PowerDamageParticipantRef;
        use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;
        use _np_rules_native::game::events::DamageTarget;
        let creature = creature_def(CREATURE_A, "Damage source creature", &[], 4, 5, ManaColor::Red, vec![], vec![]);
        let mut spell = red_untargeted_instant(1);
        spell.abilities[0].targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], tapped: Some(false),
            ..Default::default()
        }}];
        spell.abilities[0].instructions = vec![Operation::TapTarget { target: 0 },
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Target { slot: 0 },
                recipient: PowerDamageParticipantRef::ControllerOfTarget { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }];
        let catalog = fixture_catalog_v6(vec![creature, spell, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut tapped = fixture_card(CREATURE_A, A, Zone::Battlefield);
        tapped.tapped = true;
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(CREATURE_A, B, Zone::Battlefield), tapped,
            fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Battlefield),
        ]);
        fund_red_casts(&mut game, 2);
        let source = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let legal = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
        let already_tapped = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer|
            matches!(offer.action, Action::Cast { source: offered, .. } if offered == source)).unwrap();
        assert!(!offer.choices.iter().any(|slot| slot.options.contains(
            &ChoiceValue::Target { target: Target::Object { object: already_tapped } }
        )));
        submit_matching(&mut game, |action| matches!(action, Action::Cast { source: cast, .. } if *cast == source),
            vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: legal } }]
            }]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert!(game.trusted_state().object(legal).unwrap().tapped);
        assert_eq!(game.trusted_state().player(A).unwrap().life, 40);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 36);
        assert!(events::journal(game.trusted_state()).iter().any(|event| matches!(&event.kind,
            EventKind::Damage { source, target: DamageTarget::Player(seat), .. }
                if source.object == Some(legal) && *seat == B)));
    }


    #[test]
    fn selected_damage_role_mode_restores_the_original_optional_targets() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use _np_rules_native::game::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};
        use _np_rules_native::game::artifacts::cost::ModeId;
        use _np_rules_native::game::artifacts::ModeDefinition;
        let mut spell = red_untargeted_instant(0);
        let group = TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2));
        spell.abilities[0].instructions.clear();
        spell.abilities[0].modes = vec![
            ModeDefinition {
                id: ModeId(0), targets: vec![], target_groups: vec![group],
                instructions: vec![Operation::AllocatedDamage {
                    allocation: AllocatedDamage::FixedTargetRoles {
                        roles: vec![RoleDamage { group: TargetGroupId(0), amount: 1 }],
                    },
                }],
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(1), targets: vec![], target_groups: vec![],
                instructions: vec![Operation::GainLife { amount: 2 }],
                distinct_this_turn: false,
            },
        ];
        let catalog = fixture_catalog_v6(vec![
            spell,
            creature_def(CREATURE_A, "First creature", &[], 2, 4, ManaColor::Red, vec![], vec![]),
            creature_def(BLOCKER, "Other creature", &[], 2, 4, ManaColor::Red, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        for number in [0usize, 1, 2] {
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(CREATURE_A, B, Zone::Battlefield), fixture_card(BLOCKER, B, Zone::Battlefield),
            ]);
            fund_red_casts(&mut game, 1);
            let spell = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
            let first = find_ref(&game, B, Zone::Battlefield, CREATURE_A);
            let second = find_ref(&game, B, Zone::Battlefield, BLOCKER);
            let picks = [first,second].into_iter().take(number)
                .map(|object| ChoiceValue::Target { target: Target::Object { object } }).collect::<Vec<_>>();
            let mut choices = vec![ChoiceInput {slot:"mode".into(),values:vec![ChoiceValue::Option{id:"mode_0".into()}]}];
            if !picks.is_empty() {
                choices.push(ChoiceInput { slot: "mode_0_target_group_0".into(), values: picks });
            }
            submit_matching(&mut game, |a| matches!(a, Action::Cast {source, ..} if *source == spell), choices);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            resolve_stack(&mut restored);
            assert_eq!(game.snapshot(),restored.snapshot());
            assert_eq!(game.trusted_state().object(first).unwrap().marked_damage, u32::from(number >= 1));
            assert_eq!(game.trusted_state().object(second).unwrap().marked_damage, u32::from(number == 2));
            assert_eq!(game.trusted_state().player(A).unwrap().life, 40);
        }
    }

    #[test]
    fn target_player_and_current_creatures_take_distinct_doses_from_one_spell() {
        let mut spell = red_untargeted_instant(0);
        spell.abilities[0].targets = vec![TargetRequirement::Player];
        spell.abilities[0].instructions = vec![Operation::DamagePlayerAndCreatures {
            target: 0, player_damage: 3, creature_damage: 1,
        }];
        let creature = |id, name| creature_def(id,name,&[],2,4,ManaColor::Red,vec![],vec![]);
        let catalog = fixture_catalog_v6(vec![
            spell, creature(CREATURE_A,"Cohort creature"), creature(BLOCKER,"Other controller creature"),
            basic_land_def(MOUNTAIN,"Mountain",ManaColor::Red),
        ]);
        let mut game=game_with(catalog.clone(),vec![
            fixture_card(INSTANT_SPELL,A,Zone::Hand), fixture_card(MOUNTAIN,A,Zone::Battlefield),
            fixture_card(CREATURE_A,B,Zone::Battlefield), fixture_card(BLOCKER,A,Zone::Battlefield),
        ]);
        fund_red_casts(&mut game,1);
        let from=find_ref(&game,A,Zone::Hand,INSTANT_SPELL);
        let affected=find_ref(&game,B,Zone::Battlefield,CREATURE_A);
        let unaffected=find_ref(&game,A,Zone::Battlefield,BLOCKER);
        submit_matching(&mut game,|a|matches!(a,Action::Cast{source,..}if *source==from),vec![
            ChoiceInput {slot:"target_0".into(),values:vec![ChoiceValue::Target{target:Target::Player{seat:B}}]},
        ]);
        let mut game=Game::restore(catalog,game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(B).unwrap().life,37);
        assert_eq!(game.trusted_state().player(A).unwrap().life,40);
        assert_eq!(game.trusted_state().object(affected).unwrap().marked_damage,1);
        assert_eq!(game.trusted_state().object(unaffected).unwrap().marked_damage,0);
        let rows=events::journal(game.trusted_state());
        let sources:Vec<_>=rows.iter().filter_map(|row| match &row.kind {
            EventKind::Damage{source,dealt:1|3,..} if source.object.is_some_and(|object| object.id==from.id) => Some(row.cause),
            _=>None,
        }).collect();
        assert_eq!(sources.len(),2);
        assert_eq!(sources[0],sources[1]);
    }


    #[test]
    fn attack_only_damage_ignores_the_blocker_after_restoring_combat() {
        assert_combat_participant_damage(false);
    }

    fn assert_combat_participant_damage(observes_blocking: bool) {
        use _np_rules_native::game::events::{AttackSubject, BlockSubject};

        let observe = |timing| Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let attacker_trigger = observe(Timing::Attack { subject: AttackSubject::QualifiedBatch {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }, controller_only: false,
        }});
        let blocker_trigger = observe(Timing::Block { subject: BlockSubject::Any });
        let mut program = triggered_ability(WATCHER, "combat_participant", attacker_trigger.clone(),
            vec![Operation::DamageCombatParticipant { amount: 2 }]);
        if observes_blocking {
            program.kind = AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(vec![attacker_trigger, blocker_trigger]),
            };
        }
        let make = |id, name, programs| creature_def(id, name, &[], 2, 4, ManaColor::Red, Vec::new(), programs);
        let catalog = fixture_catalog_v6(vec![
            make(WATCHER, "Combat Damage Observer", vec![program]),
            make(CREATURE_A, "Attacker", Vec::new()), make(BLOCKER, "Blocker", Vec::new()),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, B, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(BLOCKER, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let source = find_ref(&game, B, Zone::Battlefield, WATCHER);
        let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let blocker = find_ref(&game, B, Zone::Battlefield, BLOCKER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(attacker),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().object(attacker).unwrap().marked_damage, 2);
        assert_eq!(game.trusted_state().object(blocker).unwrap().marked_damage, 0);
        pass_round(&mut game, [A, B]);
        submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
            slot: declaration_slot_id(blocker),
            values: vec![ChoiceValue::Target { target: Target::Object { object: attacker } }],
        }]);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().object(blocker).unwrap().marked_damage, if observes_blocking { 2 } else { 0 });
        assert_eq!(game.trusted_state().object(attacker).unwrap().marked_damage, 2);
        assert_eq!(game.trusted_state().object(source).unwrap().marked_damage, 0);
    }


    #[test]
    fn other_attack_draw_depends_on_the_whole_declaration_not_its_first_member() {
        use _np_rules_native::game::events::{AttackSubject, PlayerAttackedAttacker};

        let watcher = creature_def(WATCHER, "Attack Result Observer", &[], 1, 3, ManaColor::White,
            Vec::new(), vec![triggered_ability(WATCHER, "other_attack",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Opponent, min_attackers: 2,
                    }},
                    cardinality: Cardinality::OneOrMore, limit: None, intervening: None,
                },
                vec![Operation::DrawForAttackAvoidingController],
            )]);
        let attacker = creature_def(CREATURE_A, "Attacker", &[], 2, 2, ManaColor::Red, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![
            watcher, attacker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let c = SeatId(2);
        for (second_defender, expected_draws) in [(c, 1), (B, 0)] {
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id: "whole-declaration-attack-draw".into(), seed: 107, first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards: vec![
                    fixture_card(WATCHER, B, Zone::Battlefield),
                    fixture_card(CREATURE_A, A, Zone::Battlefield),
                    fixture_card(CREATURE_A, A, Zone::Battlefield),
                    fixture_card(MOUNTAIN, A, Zone::Library),
                    fixture_card(MOUNTAIN, A, Zone::Library),
                ],
            }).unwrap();
            let mut attackers = game.trusted_state().cards().filter(|card| card.definition == CREATURE_A)
                .map(|card| card.reference()).collect::<Vec<_>>();
            attackers.sort_unstable();
            for _ in 0..20 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
                pass(&mut game);
            }
            let resolution = submit_matching(&mut game, |action| *action == Action::DeclareAttackers,
                attackers.into_iter().zip([c, second_defender]).map(|(object, seat)| ChoiceInput {
                    slot: declaration_slot_id(object),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat } }],
                }).collect());
            assert_eq!(resolution.events.iter().filter(|row| matches!(row.kind,
                EventKind::TriggerDiscovered { .. })).count(), 1);
            let a_hand = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
            let b_hand = game.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().hand_count;
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            resolve_stack(&mut game);
            assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, a_hand + expected_draws);
            assert_eq!(game.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().hand_count, b_hand);
        }
    }

    #[test]
    fn attack_or_spell_target_trigger_has_independent_canonical_receipts() {
        use _np_rules_native::game::events::{AttackSubject, BecameTargetSubject, StackKindFilter};

        let subscription = |timing| Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let attack = subscription(Timing::Attack { subject: AttackSubject::Source });
        let targeted = subscription(Timing::BecameTarget {
            subject: BecameTargetSubject::Source, stack_controller: PlayerRelation::Any,
            stack_kinds: vec![StackKindFilter::Spell, StackKindFilter::SpellCopy],
            first_time_each_turn: false,
        });
        let mut trigger = triggered_ability(WATCHER, "attack_or_spell_target", attack.clone(),
            vec![Operation::Draw { amount: 1 }]);
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscriptions(vec![attack, targeted]),
        };
        let watcher = creature_def(WATCHER, "Attack or Target Observer", &[], 3, 4,
            ManaColor::Red, vec![Keyword::Haste], vec![trigger]);
        let mut instant = creature_def(INSTANT_SPELL, "Target Spell", &[], 1, 1,
            ManaColor::Red, Vec::new(), Vec::new());
        instant.card_types = vec![CardType::Instant];
        instant.power = None;
        instant.toughness = None;
        instant.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        instant.abilities = vec![spell_ability(INSTANT_SPELL, vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage { target: 0, amount: 1 }])];
        let catalog = fixture_catalog_v6(vec![
            watcher, instant, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand), fixture_card(INSTANT_SPELL, A, Zone::Hand),
            fixture_card(MOUNTAIN, A, Zone::Library), fixture_card(MOUNTAIN, A, Zone::Library),
        ]);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break }
            pass_round(&mut game, [A, B]);
        }
        let attack = submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(watcher),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        let attack_receipt = attack.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        assert!(matches!(attack_receipt.context, TriggerContext::Attack { .. }));
        events::validate_trigger_receipt(game.trusted_state(), &catalog, attack_receipt).unwrap();
        let instant = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let cast = submit_matching(&mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == instant),
            vec![ChoiceInput { slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: watcher } }] }]);
        let target_receipt = cast.events.iter().find_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).unwrap();
        assert_eq!(target_receipt.source, Some(watcher));
        assert_ne!(target_receipt.cause, attack_receipt.cause);
        events::validate_trigger_receipt(game.trusted_state(), &catalog, target_receipt).unwrap();
        let mut substituted = target_receipt.clone();
        substituted.cause = attack_receipt.cause;
        assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &substituted).is_err());
        let before = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count;
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, before + 2);

        let instant = find_ref(&game, A, Zone::Hand, INSTANT_SPELL);
        let other_target = submit_matching(&mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == instant),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
        assert!(other_target.events.iter().all(|row| !matches!(&row.kind,
            EventKind::TriggerDiscovered { occurrence } if occurrence.source == Some(watcher))));
    }

    #[test]
    fn block_pair_results_resolve_distinct_roles_without_repeating_attacker() {
        use _np_rules_native::game::events::BecomesBlockedSubject;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};
        use _np_rules_native::game::artifacts::RecipientRef;

        let sub = |timing| Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        };
        let watcher = creature_def(WATCHER, "Blocked Attacker Watcher", &[], 1, 4,
            ManaColor::Green, Vec::new(), vec![triggered_ability(
                WATCHER, "blocked_attacker", sub(Timing::BecomesBlocked {
                    subject: BecomesBlockedSubject::Controlled,
                }),
                vec![Operation::ModifyBlockedAttacker {
                    modifier: Modifier { power: 1, toughness: 1, ..Modifier::default() },
                }],
            )]);
        let blocker_filter = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let subject = creature_def(CREATURE_A, "Pair Watcher", &[], 2, 6, ManaColor::White,
            Vec::new(), vec![
                triggered_ability(
                    CREATURE_A, "counterpart", sub(Timing::BecomesBlockedBy {
                        blocker: Some(blocker_filter.clone()),
                    }),
                    vec![Operation::ModifyBlockCounterpart {
                        modifier: Modifier { power: -1, toughness: -1, ..Modifier::default() },
                    }],
                ),
                triggered_ability(
                    CREATURE_A, "blocker_draw", sub(Timing::BecomesBlockedBy {
                        blocker: Some(blocker_filter),
                    }),
                    vec![Operation::DrawFor { amount: 1, recipient: RecipientRef::OccurrenceController }],
                ),
            ]);
        let blocker = creature_def(BLOCKER, "Blocker", &[], 2, 3, ManaColor::Red, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![
            watcher, subject, blocker, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);
        let mut game = game_with(catalog.clone(), vec![
            fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(CREATURE_A, A, Zone::Battlefield),
            fixture_card(BLOCKER, B, Zone::Battlefield),
            fixture_card(BLOCKER, B, Zone::Battlefield),
            fixture_card(MOUNTAIN, A, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
            fixture_card(MOUNTAIN, B, Zone::Library),
        ]);
        let watcher = find_ref(&game, A, Zone::Battlefield, WATCHER);
        let subject = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let blockers = game.trusted_state().cards().filter(|card| card.definition == BLOCKER)
            .map(|card| card.reference()).collect::<Vec<_>>();
        for _ in 0..10 {
            if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers {
                break;
            }
            pass_round(&mut game, [A, B]);
        }
        submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
            slot: declaration_slot_id(subject),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }]);
        pass_round(&mut game, [A, B]);
        let resolved = submit_matching(&mut game, |action| *action == Action::DeclareBlockers,
            blockers.iter().map(|&object| ChoiceInput {
                slot: declaration_slot_id(object),
                values: vec![ChoiceValue::Target { target: Target::Object { object: subject } }],
            }).collect(),
        );
        let occurrences = resolved.events.iter().filter_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence } => Some(occurrence), _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(occurrences.iter().filter(|trigger| trigger.source == Some(watcher)).count(), 1);
        assert_eq!(occurrences.iter().filter(|trigger| trigger.source == Some(subject)).count(), 4);
        for occurrence in occurrences {
            events::validate_trigger_receipt(game.trusted_state(), &catalog, occurrence).unwrap();
            let mut shifted = occurrence.clone();
            if let TriggerContext::BlockPair { pair, .. } = &mut shifted.context {
                *pair ^= 1;
            } else {
                panic!("block result must name its exact pair");
            }
            assert!(events::validate_trigger_receipt(game.trusted_state(), &catalog, &shifted).is_err());
        }
        let player_b_hand = game.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().hand_count;
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let slot = decision.offers.iter().find(|offer| offer.action == Action::Choose)
            .and_then(|offer| offer.choices.iter().find(|slot| slot.id == "trigger_order"))
            .expect("controller orders its five block triggers");
        assert_eq!(slot.options.len(), 5);
        submit_matching(&mut game, |action| *action == Action::Choose, vec![ChoiceInput {
            slot: slot.id.clone(), values: slot.options.clone(),
        }]);
        resolve_stack(&mut game);
        let power = |object| current_characteristics(game.trusted_state(), &catalog, object)
            .unwrap().unwrap().power.unwrap();
        assert_eq!(power(subject), 3);
        assert_eq!(power(watcher), 1);
        assert_eq!(blockers.iter().map(|&object| power(object)).collect::<Vec<_>>(), [1, 1]);
        assert_eq!(game.observe(Viewer::Seat(B)).unwrap().player(B).unwrap().hand_count, player_b_hand + 2);
    }

    #[test]
    fn creature_dies_equipped_filter_matches_only_when_equipment_was_attached() {
        let watcher = creature_def(
            WATCHER,
            "Equip Death Watcher",
            &[],
            1,
            3,
            ManaColor::White,
            Vec::new(),
            vec![triggered_ability(
                WATCHER,
                "equipped_dies",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: Some(true),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher,
            creature_def(CREATURE_A, "Equipped Victim", &[], 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
            creature_def(CREATURE_B, "Bare Victim", &[], 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
            equipment_def(EQUIPMENT, "Test Blade"),
        ]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_B, A, Zone::Battlefield),
                fixture_card(EQUIPMENT, A, Zone::Battlefield),
            ],
        );
        let eq = find_ref(&game, A, Zone::Battlefield, EQUIPMENT);
        let equipped_victim = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let bare_victim = find_ref(&game, A, Zone::Battlefield, CREATURE_B);

        let mut attached_json = serde_json::to_value(game.snapshot()).unwrap();
        let ts = attached_json["state"]["timestamp"].as_u64().unwrap().max(1);
        attached_json["state"]["timestamp"] = json!(ts);
        let eq_key = eq.id.0.to_string();
        let victim_key = equipped_victim.id.0.to_string();
        attached_json["state"]["cards"][&eq_key]["attached_to"] =
            serde_json::to_value(AttachmentTarget::Object(equipped_victim)).unwrap();
        attached_json["state"]["cards"][&eq_key]["attachment_timestamp"] = json!(ts);
        attached_json["state"]["cards"][&victim_key]["attachments"] = json!([eq]);
        let mut state: State = serde_json::from_value::<Snapshot>(attached_json)
            .unwrap()
            .restore(&catalog)
            .unwrap();

        let bare_move = ZoneProposal::for_object(&state, bare_victim, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, bare_move).unwrap();
        assert!(!events::journal(&state).iter().any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. })));

        let eq_move = ZoneProposal::for_object(&state, equipped_victim, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, eq_move).unwrap();
        let triggers: Vec<_> = events::journal(&state)
            .iter()
            .filter(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. }))
            .collect();
        assert_eq!(triggers.len(), 1);
    }

    #[test]
    fn self_combat_damage_triggers_only_on_opponent_hit_not_on_blocker() {
        let saboteur = creature_def(
            WATCHER,
            "Combat Saboteur",
            &["rogue"],
            2,
            2,
            ManaColor::Blue,
            Vec::new(),
            vec![triggered_ability(
                WATCHER,
                "hit_player",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let catalog = fixture_catalog_v6(vec![
            saboteur,
            creature_def(BLOCKER, "Chump Blocker", &[], 1, 3, ManaColor::Green, Vec::new(), Vec::new()),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);

        // Unblocked hit on opponent B fires SelfCombatDamage.
        let mut unblocked = game_with(
            catalog.clone(),
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        let attacker = find_ref(&unblocked, A, Zone::Battlefield, WATCHER);
        while scheduler::turn(unblocked.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut unblocked, [A, B]);
        }
        submit_matching(
            &mut unblocked,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut unblocked, [A, B]);
        let damage_tr = pass_round(&mut unblocked, [A, B]);
        assert!(
            damage_tr
                .events
                .iter()
                .any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. }))
        );
        assert_eq!(unblocked.trusted_state().player(B).unwrap().life, 38);

        // Blocked attack dealing damage only to a creature does NOT fire SelfCombatDamage.
        let mut blocked = game_with(
            catalog,
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(BLOCKER, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        let attacker = find_ref(&blocked, A, Zone::Battlefield, WATCHER);
        let blocker = find_ref(&blocked, B, Zone::Battlefield, BLOCKER);
        while scheduler::turn(blocked.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut blocked, [A, B]);
        }
        submit_matching(
            &mut blocked,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut blocked, [A, B]);
        submit_matching(
            &mut blocked,
            |action| *action == Action::DeclareBlockers,
            vec![ChoiceInput {
                slot: declaration_slot_id(blocker),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: attacker },
                }],
            }],
        );
        let blocked_tr = pass_round(&mut blocked, [A, B]);
        assert!(
            !blocked_tr
                .events
                .iter()
                .any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. }))
        );
        assert_eq!(blocked.trusted_state().player(B).unwrap().life, 40);
    }

    #[test]
    fn controlled_combat_damage_to_player_excludes_matching_subtype() {
        let watcher = creature_def(
            WATCHER,
            "Non-Goblin Raid Watcher",
            &[],
            1,
            3,
            ManaColor::Green,
            Vec::new(),
            vec![triggered_ability(
                WATCHER,
                "nongoblin_hit",
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ControlledCombatDamageToPlayer {
                        excluded_subtype: Some("goblin".into()),
                        required_subtype: None,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                },
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher,
            creature_def(GOBLIN, "Goblin Raider", &["goblin"], 2, 1, ManaColor::Red, Vec::new(), Vec::new()),
            creature_def(ELF, "Elf Scout", &["elf"], 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
        ]);

        // Goblin-only combat damage must NOT trigger.
        let mut goblin_only = game_with(
            catalog.clone(),
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(GOBLIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        let goblin = find_ref(&goblin_only, A, Zone::Battlefield, GOBLIN);
        while scheduler::turn(goblin_only.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut goblin_only, [A, B]);
        }
        submit_matching(
            &mut goblin_only,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(goblin),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut goblin_only, [A, B]);
        let gob_tr = pass_round(&mut goblin_only, [A, B]);
        assert!(
            !gob_tr
                .events
                .iter()
                .any(|e| matches!(e.kind, EventKind::TriggerDiscovered { .. }))
        );

        // Goblin + Elf hitting B produces exactly ONE grouped trigger for recipient B.
        let mut mixed = game_with(
            catalog,
            vec![
                fixture_card(WATCHER, A, Zone::Battlefield),
                fixture_card(GOBLIN, A, Zone::Battlefield),
                fixture_card(ELF, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Library),
            ],
        );
        let goblin = find_ref(&mixed, A, Zone::Battlefield, GOBLIN);
        let elf = find_ref(&mixed, A, Zone::Battlefield, ELF);
        while scheduler::turn(mixed.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut mixed, [A, B]);
        }
        submit_matching(
            &mut mixed,
            |action| *action == Action::DeclareAttackers,
            vec![
                ChoiceInput {
                    slot: declaration_slot_id(goblin),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                },
                ChoiceInput {
                    slot: declaration_slot_id(elf),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                },
            ],
        );
        pass_round(&mut mixed, [A, B]);
        let mixed_tr = pass_round(&mut mixed, [A, B]);
        let hits: Vec<_> = mixed_tr
            .events
            .iter()
            .filter_map(|e| match &e.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence),
                _ => None,
            })
            .collect();
        assert_eq!(hits.len(), 1);
        assert!(matches!(
            hits[0].context,
            TriggerContext::CombatHits { recipient: B, .. }
        ));
    }

    #[test]
    fn trigger_limit_separates_live_incarnation_and_event_incarnation() {
        let watcher = creature_def(
            BLINK_WATCHER,
            "Limited Watcher",
            &[],
            2,
            2,
            ManaColor::Black,
            Vec::new(),
            vec![
                triggered_ability(
                    BLINK_WATCHER,
                    "once_enter",
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Any,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                        intervening: None,
                    },
                    vec![Operation::Draw { amount: 1 }],
                ),
                triggered_ability(
                    BLINK_WATCHER,
                    "once_dies",
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Dies,
                            subject: SubjectRelation::Any,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: Some(UsageLimit::OncePerTurnEventIncarnation),
                        intervening: None,
                    },
                    vec![Operation::Draw { amount: 1 }],
                ),
            ],
        );
        let catalog = fixture_catalog_v6(vec![
            watcher,
            creature_def(CREATURE_A, "First Body", &[], 1, 1, ManaColor::Green, Vec::new(), Vec::new()),
            creature_def(CREATURE_B, "Second Body", &[], 1, 1, ManaColor::Green, Vec::new(), Vec::new()),
        ]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(BLINK_WATCHER, A, Zone::Battlefield),
                fixture_card(CREATURE_A, A, Zone::Hand),
                fixture_card(CREATURE_B, A, Zone::Hand),
            ],
        );
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let watcher_ref = find_ref(&game, A, Zone::Battlefield, BLINK_WATCHER);
        let body_a = find_ref(&game, A, Zone::Hand, CREATURE_A);
        let body_b = find_ref(&game, A, Zone::Hand, CREATURE_B);

        // Two creatures enter while watcher stays on the same incarnation: once_enter fires once.
        let prop_a = ZoneProposal::for_object(&state, body_a, Zone::Battlefield, Some(A)).unwrap();
        let entered_a = events::move_zone(&mut state, &catalog, prop_a)
            .unwrap()
            .object;
        let prop_b = ZoneProposal::for_object(&state, body_b, Zone::Battlefield, Some(A)).unwrap();
        let entered_b = events::move_zone(&mut state, &catalog, prop_b)
            .unwrap()
            .object;
        let enter_triggers = events::journal(&state)
            .iter()
            .filter(|e| matches!(&e.kind, EventKind::TriggerDiscovered { occurrence } if occurrence.ability.ends_with(":once_enter")))
            .count();
        assert_eq!(enter_triggers, 1);

        // Simultaneous death of body_a and watcher_ref: once_dies uses event incarnation (fires once),
        // even though watcher itself leaves the battlefield.
        let dying = vec![
            ZoneProposal::for_object(&state, entered_a, Zone::Graveyard, None).unwrap(),
            ZoneProposal::for_object(&state, watcher_ref, Zone::Graveyard, None).unwrap(),
        ];
        events::move_zones(&mut state, &catalog, dying).unwrap();
        let dies_triggers = events::journal(&state)
            .iter()
            .filter(|e| matches!(&e.kind, EventKind::TriggerDiscovered { occurrence } if occurrence.ability.ends_with(":once_dies")))
            .count();
        assert_eq!(dies_triggers, 1);
        let _ = entered_b;
    }

    #[test]
    fn cr616_affected_controller_orders_add_multiply_and_shield_prevention() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            CREATURE_A,
            "Recipient",
            &[],
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
        )]);
        let game = game_with(catalog.clone(), Vec::new());
        let base_state = game.snapshot().restore(&catalog).unwrap();
        let target = DamageTarget::Player(B);
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: A,
                keywords: Default::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target,
            amount: 4,
            combat: false,
        };

        let mut setup = base_state;
        let add = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(target),
                effect: DamageModifierEffect::Add { amount: 2 },
                label: "Add 2".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let mul = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(target),
                effect: DamageModifierEffect::Multiply { factor: 2 },
                label: "Double".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let shield = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(target),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::Shield { remaining: 3 },
                    aftermath: None,
                },
                label: "Prevent 3".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();

        let cases = [
            ([add, mul, shield], 9_i32),    // (4 + 2) * 2 - 3 = 9
            ([shield, mul, add], 4_i32),    // (4 - 3) * 2 + 2 = 4
            ([mul, shield, add], 7_i32),    // (4 * 2) - 3 + 2 = 7
        ];
        for (order, expected_dealt) in cases {
            let mut state = setup.clone();
            let mut progress =
                events::prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap();
            for &chosen_id in &order[..order.len() - 1] {
                let DamageProgress::Awaiting(continuation) = progress else {
                    panic!("expected CR 616 choice for {chosen_id:?}");
                };
                assert_eq!(continuation.choice().actor, B);
                let selection = continuation
                    .choice()
                    .alternatives
                    .iter()
                    .find(|alt| alt.selection.modifier == chosen_id)
                    .expect("modifier option must be offered")
                    .selection;
                progress = events::resume_damage_with_catalog(
                    &state,
                    &catalog,
                    continuation,
                    selection,
                )
                .unwrap();
            }
            let DamageProgress::Complete(draft) = progress else {
                panic!("all three replacements applied (final modifier auto-applied)");
            };
            events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
            assert_eq!(state.player(B).unwrap().life, 40 - expected_dealt);
        }
    }

    #[test]
    fn v6_sweep2_damage_rule_multiply_prevent_amount_and_prevent_all_evaluation() {
        use _np_rules_native::game::artifacts::damage_rules::{
            DamageRecipientPredicate, DamageRule, DamageRuleContext,
        };

        let ctx_opp_player = DamageRuleContext {
            rule_controller: A,
            target_controller: B,
            target_is_player: true,
            target_types: &[],
            is_combat: true,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: true,
        };
        let ctx_self_creature = DamageRuleContext {
            rule_controller: A,
            target_controller: A,
            target_is_player: false,
            target_types: &[CardType::Creature],
            is_combat: false,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: false,
            is_rule_controller_turn: false,
        };

        let double = DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            combat: Some(true),
        };
        assert!(double.validate_for_version(5).is_err());
        assert!(double.validate_for_version(6).is_ok());
        assert_eq!(double.eval_amount(3, ctx_opp_player), 6);
        assert_eq!(double.eval_amount(3, ctx_self_creature), 3);

        let bad_factor = DamageRule::Multiply {
            factor: 1,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        };
        assert!(bad_factor.validate().is_err());

        let prevent_two = DamageRule::PreventAmount {
            amount: 2,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: None,
            source_untapped: true,
        };
        assert!(prevent_two.validate_for_version(6).is_ok());
        assert_eq!(prevent_two.eval_amount(5, ctx_opp_player), 3);
        assert_eq!(prevent_two.eval_amount(5, ctx_self_creature), 5);
        assert!(
            DamageRule::PreventAmount {
                amount: 0,
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Any,
                combat: None,
                source_untapped: false,
            }
            .validate()
            .is_err()
        );

        let prevent_all = DamageRule::PreventAll {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Opponent,
            combat: Some(true),
            source_controller_turn_only: true,
            application_group: Some("fog".into()),
        };
        assert!(prevent_all.validate_for_version(6).is_ok());
        assert_eq!(prevent_all.eval_amount(7, ctx_opp_player), 0);
        assert_eq!(prevent_all.eval_amount(7, ctx_self_creature), 7);
        assert!(
            DamageRule::PreventAll {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Any,
                combat: None,
                source_controller_turn_only: false,
                application_group: Some("   ".into()),
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn controller_turn_pair_changes_live_player_and_creature_target_offers() {
        use _np_rules_native::game::artifacts::continuous::{QualifiedContinuousModifier, ContinuousModifier, RecipientBinding};
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        use _np_rules_native::game::artifacts::PlayerTargetProtection;
        use _np_rules_native::game::layers::Modifier;

        let mut watcher = creature_def(WATCHER, "Turn guardian", &[], 3, 3, ManaColor::Red, vec![], vec![]);
        let mut player = spell_ability(WATCHER, vec![], vec![]);
        player.id = format!("{WATCHER}:static:front:n1");
        player.kind = AbilityKind::ControllerPlayerTargetProtection {
            protection: PlayerTargetProtection::HexproofDuringControllerTurn,
        };
        let mut object = spell_ability(WATCHER, vec![], vec![]);
        object.id = format!("{WATCHER}:static:front:n2");
        object.kind = AbilityKind::QualifiedContinuous { modifier: QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients: RecipientBinding::SourceObject {
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                },
                modifier: Modifier { keywords: vec![Keyword::Hexproof], ..Default::default() },
            },
            protection: vec![], condition: Some(PublicCondition::ControllerTurn), quantity: None,
            exclude_recipient_from_quantity:false, recipient_quantity:None, declaration_rules:vec![],
            form:None, form_changes:vec![], hexproof_from:vec![], hexproof_from_qualities:vec![],
            granted_abilities:vec![], all_creature_types:false,
            leveler_bands:None, station_symbols:None, control_change:None,
        }};
        watcher.abilities.extend([player, object]);
        let mut instant = red_untargeted_instant(0);
        instant.abilities[0].targets = vec![TargetRequirement::AnyTarget];
        instant.abilities[0].instructions = vec![Operation::Damage { amount: 1, target: 0 }];
        let catalog = fixture_catalog_v6(vec![watcher, instant, basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);

        for active in [A, B] {
            let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
                game_id: "controller-turn-hexproof".into(), seed: 101, first_player: active,
                config: GameConfig::default(),
                players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
                cards: vec![fixture_card(WATCHER, A, Zone::Battlefield),
                    fixture_card(INSTANT_SPELL, B, Zone::Hand),
                    fixture_card(MOUNTAIN, B, Zone::Battlefield)],
            }).unwrap();
            if active == A {
                pass(&mut game);
            }
            assert_eq!(game.decision_owner(), Some(B));
            let land = find_ref(&game, B, Zone::Battlefield, MOUNTAIN);
            submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == land), vec![]);
            let subject = find_ref(&game, A, Zone::Battlefield, WATCHER);
            let spell = find_ref(&game, B, Zone::Hand, INSTANT_SPELL);
            let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
            let slot = decision.offers.iter().find(|offer| matches!(offer.action, Action::Cast { source, .. } if source == spell))
                .unwrap().choices.iter().find(|slot| slot.id == "target_0").unwrap();
            let player = ChoiceValue::Target { target: Target::Player { seat: A } };
            let creature = ChoiceValue::Target { target: Target::Object { object: subject } };
            assert_eq!(slot.options.contains(&player), active == B);
            assert_eq!(slot.options.contains(&creature), active == B);
            if active == B {
                submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
                    vec![ChoiceInput { slot: "target_0".into(), values: vec![player] }]);
                resolve_stack(&mut game);
                assert_eq!(game.trusted_state().player(A).unwrap().life, 39);
            }
        }
    }

    #[test]
    fn snow_forestwalk_does_not_combine_snow_and_forest_from_two_defender_lands() {
        for snow_forest in [false, true] {
            let walker = creature_def(CREATURE_A, "Snow walker", &[], 2, 2, ManaColor::Green,
                vec![Keyword::SnowForestwalk], vec![]);
            let blocker = creature_def(BLOCKER, "Blocker", &[], 2, 2, ManaColor::Green, vec![], vec![]);
            let mut forest = basic_land_def(FOREST, "forest", ManaColor::Green);
            forest.snow = snow_forest;
            let mut snow_mountain = basic_land_def(MOUNTAIN, "mountain", ManaColor::Red);
            snow_mountain.snow = true;
            let catalog = fixture_catalog_v6(vec![walker, blocker, forest, snow_mountain]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(BLOCKER, B, Zone::Battlefield),
                fixture_card(FOREST, B, Zone::Battlefield),
                fixture_card(MOUNTAIN, B, Zone::Battlefield),
            ]);
            let attacker = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            let block = find_ref(&game, B, Zone::Battlefield, BLOCKER);
            for _ in 0..10 {
                if scheduler::turn(game.trusted_state()).step == Step::DeclareAttackers { break; }
                pass_round(&mut game, [A, B]);
            }
            submit_matching(&mut game, |action| *action == Action::DeclareAttackers, vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
            }]);
            pass_round(&mut game, [A, B]);
            let mut game = Game::restore(catalog, game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(B)).unwrap().decision;
            let block_target = ChoiceValue::Target { target: Target::Object { object: attacker } };
            let slot_id = declaration_slot_id(block);
            let can_block = decision.as_ref().is_some_and(|decision| {
                decision.offers.iter().filter(|offer| offer.action == Action::DeclareBlockers)
                    .flat_map(|offer| &offer.choices)
                    .any(|slot| slot.id == slot_id && slot.options.contains(&block_target))
            });
            assert_eq!(can_block, !snow_forest);
            if !snow_forest {
                submit_matching(&mut game, |action| *action == Action::DeclareBlockers, vec![ChoiceInput {
                    slot: slot_id, values: vec![block_target],
                }]);
            }
        }
    }

    #[test]
    fn expend_source_counter_resolves_once_after_actual_mana_payment() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;
        let watcher = creature_def(WATCHER, "Expend counter watcher", &[], 2, 2, ManaColor::Red, vec![],
            vec![triggered_ability(WATCHER, "expend-growth", Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Expend { threshold: 4 },
                cardinality: Cardinality::EachMember, intervening: None, limit: None,
            }, vec![Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }])],
        );
        let catalog = fixture_catalog_v6(vec![watcher, red_untargeted_instant(3),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red)]);
        let mut cards = vec![fixture_card(WATCHER, A, Zone::Battlefield),
            fixture_card(INSTANT_SPELL, A, Zone::Hand)];
        cards.extend((0..4).map(|_| fixture_card(MOUNTAIN, A, Zone::Battlefield)));
        let mut game = game_with(catalog.clone(), cards);
        let source = find_ref(&game, A, Zone::Battlefield, WATCHER);
        fund_red_casts(&mut game, 4);
        assert_eq!(game.trusted_state().counter_count(source, "+1/+1").unwrap(), 0);
        let receipt = cast_red_instant(&mut game);
        assert!(receipt.events.iter().any(|event| matches!(event.kind, EventKind::SpellManaPaid { seat: A, .. })));
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().counter_count(source, "+1/+1").unwrap(), 1);
    }

    #[test]
    fn aura_exempts_only_its_own_attachment_while_protection_still_blocks_a_second_cast() {
        use _np_rules_native::game::artifacts::attachment::{AuraEnchant, enchant_predicate};
        use _np_rules_native::game::artifacts::continuous::{QualifiedContinuousModifier, ContinuousModifier, RecipientBinding};
        use _np_rules_native::game::artifacts::protection::ProtectionQuality;
        use _np_rules_native::game::layers::{Modifier, current_characteristics};

        for (quality, expected, bonus) in [
            (ProtectionQuality::AttachedSourceFixedColor(ManaColor::Red), ProtectionQuality::Color(ManaColor::Red), 0),
            (ProtectionQuality::AttachedSourceEnchantment, ProtectionQuality::Enchantment, 1),
        ] {
            let enchant = AuraEnchant {
                ability: format!("{OBJECT_AURA}:static:front:n1"),
                predicate: Some(enchant_predicate(CardType::Creature, ControllerRelation::Any, true)),
                player: None,
            };
            let mut aura = creature_def(OBJECT_AURA, "Protective Aura", &["aura"], 1, 1, ManaColor::Red,
                vec![], vec![]);
            aura.card_types = vec![CardType::Enchantment];
            aura.power = None;
            aura.toughness = None;
            aura.abilities[0].targets = vec![enchant.target_requirement()];
            aura.aura_enchant = Some(enchant);
            let modifier = QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: enchant_predicate(CardType::Creature, ControllerRelation::Any, false),
                    },
                    modifier: Modifier { power: bonus, toughness: bonus, ..Default::default() },
                },
                protection: vec![quality], condition: None, quantity: None, exclude_recipient_from_quantity: false,
                recipient_quantity: None, declaration_rules: vec![], form: None, form_changes: vec![],
                hexproof_from: vec![], hexproof_from_qualities: vec![], granted_abilities: vec![],
                all_creature_types: false, leveler_bands: None, station_symbols: None, control_change: None,
            };
            let mut grant = spell_ability(OBJECT_AURA, vec![], vec![]);
            grant.id = format!("{OBJECT_AURA}:static:front:n2");
            grant.kind = AbilityKind::QualifiedContinuous { modifier };
            aura.abilities.push(grant);
            let catalog = fixture_catalog_v6(vec![aura,
                creature_def(CREATURE_A, "Host", &[], 2, 2, ManaColor::Green, vec![], vec![]),
                basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            ]);
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(OBJECT_AURA, A, Zone::Hand), fixture_card(OBJECT_AURA, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield), fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ]);
            let target = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
            let first = find_ref(&game, A, Zone::Hand, OBJECT_AURA);
            fund_red_casts(&mut game, 2);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == first),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Object { object: target } }],
                }]);
            resolve_stack(&mut game);
            let game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let aura = find_ref(&game, A, Zone::Battlefield, OBJECT_AURA);
            let facts = current_characteristics(game.trusted_state(), &catalog, target).unwrap().unwrap();
            assert_eq!(facts.protection, [expected]);
            assert_eq!((facts.power, facts.toughness), (Some(2 + bonus), Some(2 + bonus)));
            assert_eq!(game.trusted_state().object(aura).unwrap().attached_to, Some(AttachmentTarget::Object(target)));
            let second = find_ref(&game, A, Zone::Hand, OBJECT_AURA);
            assert!(!game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers.iter()
                .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == second)));
        }
    }

    #[test]
    fn aura_arrival_emits_attachment_changed_and_player_attachment_changed() {
        use _np_rules_native::game::artifacts::attachment::{
            AuraEnchant, PlayerEnchant, enchant_predicate,
        };
        use _np_rules_native::game::attachments::{self, AuraEntry, AuraEntryProgress};

        let aura_def = |id: &str, name: &str, enchant: AuraEnchant| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            abilities: vec![spell_ability(
                id,
                vec![enchant.target_requirement()],
                Vec::new(),
            )],
            aura_enchant: Some(enchant),
            source: card_provenance(),
            saga_final_chapter: None,
        };

        let object_enchant = AuraEnchant {
            ability: format!("{OBJECT_AURA}:static:front:n1"),
            predicate: Some(enchant_predicate(
                CardType::Creature,
                ControllerRelation::Any,
                true,
            )),
            player: None,
        };
        let player_enchant = AuraEnchant {
            ability: format!("{PLAYER_AURA}:static:front:n1"),
            predicate: None,
            player: Some(PlayerEnchant::Any),
        };
        let catalog = fixture_catalog_v6(vec![
            creature_def(
                CREATURE_A,
                "Enchantable Bear",
                &["bear"],
                2,
                2,
                ManaColor::Green,
                Vec::new(),
                Vec::new(),
            ),
            aura_def(OBJECT_AURA, "Object Witness Aura", object_enchant.clone()),
            aura_def(PLAYER_AURA, "Player Witness Aura", player_enchant.clone()),
        ]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(OBJECT_AURA, A, Zone::Hand),
                fixture_card(PLAYER_AURA, A, Zone::Hand),
            ],
        );
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let creature = find_ref(&game, A, Zone::Battlefield, CREATURE_A);
        let obj_aura = find_ref(&game, A, Zone::Hand, OBJECT_AURA);
        let player_aura = find_ref(&game, A, Zone::Hand, PLAYER_AURA);

        let AuraEntryProgress::Attach(prepared_obj) = attachments::prepare_aura_entry(
            &state,
            &catalog,
            &object_enchant,
            obj_aura,
            A,
            AuraEntry::EffectRecipient(creature),
        )
        .unwrap() else {
            panic!("object aura should prepare attachment to creature");
        };
        let obj_proposal =
            ZoneProposal::for_object(&state, obj_aura, Zone::Battlefield, Some(A)).unwrap();
        let obj_arrival = events::move_zone_attached(
            &mut state,
            &catalog,
            obj_proposal,
            &object_enchant,
            prepared_obj,
        )
        .unwrap();
        assert!(events::journal(&state).iter().any(|event| {
            event.cause == Some(obj_arrival.event)
                && matches!(
                    event.kind,
                    EventKind::AttachmentChanged {
                        source,
                        target,
                        previous: None,
                    } if source == obj_arrival.object && target == creature
                )
        }));

        let AuraEntryProgress::Attach(prepared_player) = attachments::prepare_aura_entry(
            &state,
            &catalog,
            &player_enchant,
            player_aura,
            A,
            AuraEntry::EffectPlayer(B),
        )
        .unwrap() else {
            panic!("player aura should prepare attachment to seat B");
        };
        let player_proposal =
            ZoneProposal::for_object(&state, player_aura, Zone::Battlefield, Some(A)).unwrap();
        let player_arrival = events::move_zone_attached(
            &mut state,
            &catalog,
            player_proposal,
            &player_enchant,
            prepared_player,
        )
        .unwrap();
        assert!(events::journal(&state).iter().any(|event| {
            event.cause == Some(player_arrival.event)
                && matches!(
                    event.kind,
                    EventKind::PlayerAttachmentChanged {
                        source,
                        target,
                        previous: None,
                    } if source == player_arrival.object && target == B
                )
        }));
    }

    #[test]
    fn prevention_prohibition_preserves_pre_seal_source_matching() {
        use _np_rules_native::game::artifacts::damage_rules::{
            DamageRecipientPredicate, DamageRule, PreventionProhibitionScope,
        };

        let static_damage_rule = |id: &str, suffix: &str, rule: DamageRule| AbilityDefinition {
            id: format!("{id}:{suffix}"),
            kind: AbilityKind::DamageRule { rule },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let adder = creature_def(
            CREATURE_A,
            "Red Damage Booster",
            &[],
            2,
            2,
            ManaColor::Red,
            Vec::new(),
            vec![static_damage_rule(
                CREATURE_A,
                "add_red",
                DamageRule::AddAmount {
                    source: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        colors_all: vec![ManaColor::Red],
                        ..ObjectPredicate::default()
                    },
                    recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
                    combat: None,
                    amount: 2,
                },
            )],
        );
        let prohibitor = creature_def(
            CREATURE_B,
            "Prevention Prohibitor",
            &[],
            2,
            2,
            ManaColor::Red,
            Vec::new(),
            vec![static_damage_rule(
                CREATURE_B,
                "no_prevent",
                DamageRule::ProhibitPreventionScoped {
                    scope: PreventionProhibitionScope::Global,
                    source: None,
                    combat_only: false,
                },
            )],
        );
        let catalog = fixture_catalog_v6(vec![adder, prohibitor]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(CREATURE_A, A, Zone::Battlefield),
                fixture_card(CREATURE_B, A, Zone::Battlefield),
            ],
        );
        let mut setup = game.snapshot().restore(&catalog).unwrap();
        let shield = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(B)),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::Shield { remaining: 5 },
                    aftermath: None,
                },
                label: "Blocked shield".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: A,
                keywords: Default::default(),
                colors: SourceColors::from_colors(&[ManaColor::Red]),
                protection_creature: None,
            },
            target: DamageTarget::Player(B),
            amount: 3,
            combat: false,
        };

        for choose_shield_first in [true, false] {
            let mut state = setup.clone();
            let mut progress =
                events::prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap();
            if let DamageProgress::Awaiting(continuation) = progress {
                let selection = continuation
                    .choice()
                    .alternatives
                    .iter()
                    .find(|alt| {
                        let is_shield = alt.selection.modifier == shield;
                        is_shield == choose_shield_first
                    })
                    .expect("expected competing damage replacement")
                    .selection;
                progress = events::resume_damage_with_catalog(
                    &state,
                    &catalog,
                    continuation,
                    selection,
                )
                .unwrap();
            }
            let DamageProgress::Complete(draft) = progress else {
                panic!("remaining modifier should settle the single row");
            };
            events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
            assert_eq!(state.player(B).unwrap().life, 35);
            assert!(
                !events::journal(&state)
                    .iter()
                    .any(|event| matches!(event.kind, EventKind::DamagePrevented { .. }))
            );
        }
    }

    #[test]
    fn cr616_1_affected_event_ordering_across_two_competing_replacements() {
        use _np_rules_native::game::events::ReplacementClass;

        assert!(ReplacementClass::SelfReplacement < ReplacementClass::EntersControl);
        assert!(ReplacementClass::EntersControl < ReplacementClass::EntersCopy);
        assert!(ReplacementClass::EntersCopy < ReplacementClass::EntersBackFace);
        assert!(ReplacementClass::EntersBackFace < ReplacementClass::Other);

        let catalog = fixture_catalog_v6(vec![creature_def(
            CREATURE_A,
            "Ordering Witness",
            &[],
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
        )]);
        let game = game_with(catalog.clone(), Vec::new());
        let mut setup = game.snapshot().restore(&catalog).unwrap();
        let add_a = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(A)),
                effect: DamageModifierEffect::Add { amount: 2 },
                label: "A add 2".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let mul_a = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(A)),
                effect: DamageModifierEffect::Multiply { factor: 2 },
                label: "A double".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let add_b = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(B)),
                effect: DamageModifierEffect::Add { amount: 1 },
                label: "B add 1".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        let mul_b = events::register_damage_modifier(
            &mut setup,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(B)),
                effect: DamageModifierEffect::Multiply { factor: 2 },
                label: "B double".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();
        // Reverse APNAP order: B's event is proposed first (EventId(1)), A's second (EventId(2)).
        let proposals = vec![
            DamageProposal {
                source: DamageSource {
                    object: None,
                    controller: A,
                    keywords: Default::default(),
                    colors: SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Player(B),
                amount: 3,
                combat: false,
            },
            DamageProposal {
                source: DamageSource {
                    object: None,
                    controller: B,
                    keywords: Default::default(),
                    colors: SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Player(A),
                amount: 3,
                combat: false,
            },
        ];

        for (first_a, first_b, expected_a, expected_b) in [
            (mul_a, add_b, 8_i32, 8_i32),
            (add_a, mul_b, 10_i32, 7_i32),
        ] {
            let mut state = setup.clone();
            let DamageProgress::Awaiting(wait_a) =
                events::prepare_damage_with_catalog(&state, &catalog, proposals.clone()).unwrap()
            else {
                panic!("active player A must choose first");
            };
            assert_eq!(wait_a.choice().actor, A);
            assert_eq!(wait_a.choice().alternatives.len(), 2);
            let sel_a = wait_a
                .choice()
                .alternatives
                .iter()
                .find(|alt| alt.selection.modifier == first_a)
                .expect("A replacement option must be offered")
                .selection;
            let DamageProgress::Awaiting(wait_b) =
                events::resume_damage_with_catalog(&state, &catalog, wait_a, sel_a).unwrap()
            else {
                panic!("non-active player B must choose second");
            };
            assert_eq!(wait_b.choice().actor, B);
            assert_eq!(wait_b.choice().alternatives.len(), 2);
            let sel_b = wait_b
                .choice()
                .alternatives
                .iter()
                .find(|alt| alt.selection.modifier == first_b)
                .expect("B replacement option must be offered")
                .selection;
            let DamageProgress::Complete(draft) =
                events::resume_damage_with_catalog(&state, &catalog, wait_b, sel_b).unwrap()
            else {
                panic!("both affected events should now be completely ordered");
            };
            events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
            assert_eq!(state.player(A).unwrap().life, 40 - expected_a);
            assert_eq!(state.player(B).unwrap().life, 40 - expected_b);
        }
    }

    #[test]
    fn graveyard_departure_forgets_object_play_permissions() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            CREATURE_A,
            "Graveyard Witness",
            &[],
            2,
            2,
            ManaColor::Black,
            Vec::new(),
            Vec::new(),
        )]);
        let game = game_with(
            catalog.clone(),
            vec![fixture_card(CREATURE_A, A, Zone::Graveyard)],
        );
        let base_state = game.snapshot().restore(&catalog).unwrap();
        let gy_card = find_ref(&game, A, Zone::Graveyard, CREATURE_A);
        let turn = base_state.turn_sequence();
        let own_turn = base_state.player(A).unwrap().turns_begun;
        assert!(turn > 0 && own_turn > 0);

        let mut raw = serde_json::to_value(&base_state).unwrap();
        let id_key = gy_card.id.0.to_string();
        raw["play_permissions"] = json!({
            "next_id": 0,
            "active": {},
            "graveyard_designations": {}
        });
        raw["play_permissions"]["graveyard_designations"][&id_key] = json!({
            "actor": A,
            "object": gy_card,
            "kind": "flashback",
            "issued_own_turn": own_turn,
            "issued_turn": turn
        });
        let mut state: State = serde_json::from_value(raw).unwrap();
        state
            .snapshot(catalog.fingerprint())
            .restore(&catalog)
            .expect("injected graveyard designation must be valid before departure");

        let gy_proposal = ZoneProposal::for_object(&state, gy_card, Zone::Exile, None).unwrap();
        let arrival = events::move_zone(&mut state, &catalog, gy_proposal).unwrap();
        assert_eq!(state.object(arrival.object).unwrap().zone, Zone::Exile);

        let after = serde_json::to_value(&state).unwrap();
        assert!(after.get("play_permissions").is_none());
        state
            .snapshot(catalog.fingerprint())
            .restore(&catalog)
            .unwrap();
    }
}
