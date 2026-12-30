#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::events::{
    self, DamageContinuation, DamageModifierEffect, DamageProgress, DamageProposal, DamageScope,
    DamageSource, DamageTarget, DelayClock, EventKind, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementSelection, TriggerId, TriggerProgress,
    TriggerSpec, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
};
use _quorune_rules_native::game::scheduler::apnap_order;
use _quorune_rules_native::game::state::{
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

fn commit(state: &mut State, result: DamageProgress) {
    let DamageProgress::Complete(draft) = result else {
        panic!("expected a complete damage draft");
    };
    events::commit_damage(state, draft).unwrap();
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
    let continuation =
        awaiting(events::prepare_damage(&state, vec![damage(B, target, 3)]).unwrap());
    assert_eq!(continuation.choice().actor, A);
    assert_eq!(state.object(recipient).unwrap().owner, D);
    assert_eq!(state.object(recipient).unwrap().marked_damage, 0);
    assert!(events::journal(&state).is_empty());
    for (first, expected) in [(half, 2), (double, 3)] {
        let mut state = original.clone();
        let result =
            events::resume_damage(&state, continuation.clone(), choose(&continuation, first))
                .unwrap();
        commit(&mut state, result);
        assert_eq!(state.object(recipient).unwrap().marked_damage, expected);
        let events = events::journal(&state);
        assert_eq!(events.len(), 3);
        assert_eq!(events[1].cause, Some(events[0].id));
        assert_eq!(events[2].cause, Some(events[0].id));
    }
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
    let proposals = vec![damage(B, target, 1), damage(C, target, 4)];
    let continuation = awaiting(events::prepare_damage(&state, proposals.clone()).unwrap());
    let choices = &continuation.choice().alternatives;
    assert_eq!(choices.len(), 2);
    assert!(
        choices
            .iter()
            .all(|choice| choice.selection.modifier == shield)
    );
    assert_ne!(choices[0].selection.event, choices[1].selection.event);
    let selected = choices[1].selection;
    let result = events::resume_damage(&state, continuation, selected).unwrap();
    commit(&mut state, result);
    assert_eq!(state.player(A).unwrap().life, 39);
    let result = events::prepare_damage(&state, vec![damage(B, target, 2)]).unwrap();
    commit(&mut state, result);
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
        events::prepare_damage(
            &state,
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
    events::validate_damage_continuation(&restored, &continuation).unwrap();
    let rejected = ReplacementSelection {
        event: choose(&continuation, first_reflection_shield).event,
        modifier: reflection,
    };
    assert!(events::resume_damage(&restored, continuation.clone(), rejected).is_err());
    assert_eq!(
        serde_json::to_vec(&restored.snapshot(catalog.fingerprint())).unwrap(),
        checkpoint
    );

    let accepted = choose(&continuation, first_reflection_shield);
    let result = events::resume_damage(&restored, continuation.clone(), accepted).unwrap();
    let DamageProgress::Complete(draft) = result else {
        panic!("reflection must be complete");
    };
    events::commit_damage(&mut restored, draft.clone()).unwrap();
    assert!(events::commit_damage(&mut restored, draft).is_err());
    assert!(events::validate_damage_continuation(&restored, &continuation).is_err());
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
    let cause = events::emit(&mut state, EventKind::CardDrawn { seat: A }).unwrap();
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
    let ZoneProgress::Awaiting(first) = events::prepare_zone_change(&state, proposals).unwrap()
    else {
        panic!("commander replacement belongs to the owner");
    };
    assert_eq!(first.choice().actor, B);
    assert_eq!(first.choice().object, b);
    assert_eq!(first.choice().destination, Zone::Library);

    let mut tampered = serde_json::to_value(&first).unwrap();
    tampered["choice"]["actor"] = serde_json::to_value(A).unwrap();
    let tampered: ZoneContinuation = serde_json::from_value(tampered).unwrap();
    assert!(events::resume_zone_change(&state, tampered, ZoneSelection::Command).is_err());
    let mut tampered = serde_json::to_value(&first).unwrap();
    tampered["proposals"][0]["origin"] = json!("hand");
    let tampered: ZoneContinuation = serde_json::from_value(tampered).unwrap();
    assert!(events::validate_zone_continuation(&state, &tampered).is_err());
    assert_eq!(
        serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap(),
        checkpoint
    );

    let ZoneProgress::Awaiting(second) =
        events::resume_zone_change(&state, first, ZoneSelection::Normal).unwrap()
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
    events::validate_zone_continuation(&restored, &second).unwrap();

    let ZoneProgress::Complete(draft) =
        events::resume_zone_change(&state, second, ZoneSelection::Command).unwrap()
    else {
        panic!("both options are now bound");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft.clone()).unwrap();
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
