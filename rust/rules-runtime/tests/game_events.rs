#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::events::{
    self, DamageContinuation, DamageModifierEffect, DamageProgress, DamageProposal, DamageScope,
    DamageSource, DamageTarget, DelayClock, EventId, EventKind, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementSelection, SourceColors, TriggerId,
    TriggerProgress, TriggerSpec, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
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
        _quorune_rules_native::game::artifacts::quantity::EffectiveStat::Power,
    );
    let demand = events::DepartureDemand {
        quantities: vec![power.clone()],
        ..Default::default()
    };
    let stale = _quorune_rules_native::game::state::ObjectRef {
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
#[ignore = "requires the externally prepared M2 artifact pack"]
fn real_sram_binds_to_equipment_cast_but_not_an_unqualified_artifact_spell() {
    use _quorune_rules_native::game::Game;
    use _quorune_rules_native::game::wire::{Action, Command, Selection, Transition, Viewer};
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
    use _quorune_rules_native::game::artifacts::{Keyword, ManaColor, Operation};
    use _quorune_rules_native::game::layers::{Modifier, add_until_end_of_turn};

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
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Lifelink],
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
    use _quorune_rules_native::game::Game;
    use _quorune_rules_native::game::artifacts::Catalog;
    use _quorune_rules_native::game::events::EventKind;
    use _quorune_rules_native::game::scheduler::{SchedulerEvent, Step};
    use _quorune_rules_native::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
    };
    use _quorune_rules_native::game::wire::{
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
        use _quorune_rules_native::game::events::{self, DamageTarget};
        use _quorune_rules_native::game::scheduler::stack;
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
    use _quorune_rules_native::game::Game;
    use _quorune_rules_native::game::scheduler::{SchedulerEvent, Step};
    use _quorune_rules_native::game::state::{RegisteredMatchSetup, RegisteredSeatSetup};
    use _quorune_rules_native::game::wire::{Action, Command, Selection, Viewer};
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
