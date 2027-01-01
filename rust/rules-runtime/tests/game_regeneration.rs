#![cfg(feature = "native-game")]

use _np_rules_native::game::Game;
use _np_rules_native::game::artifacts::Catalog;
use _np_rules_native::game::events::{
    self, CommittedTapCause, DepartureCause, DestructionCause, EventId, EventKind,
    PaidDepartureKind,
};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(rows: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("approved M2.3 artifact");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let cards = rows
        .iter()
        .map(|&(name, owner, zone)| FixtureCard {
            definition: catalog
                .cards()
                .find(|definition| definition.name == name)
                .unwrap_or_else(|| panic!("missing approved real card {name}"))
                .id
                .clone(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .collect();
    let game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "regenerated-real-sources".into(),
            seed: 11,
            config: GameConfig::default(),
            first_player: A,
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
    .unwrap();
    (catalog, game)
}

fn reference(game: &Game, seat: SeatId, name: &str) -> ObjectRef {
    let view = game.observe(Viewer::Seat(seat)).unwrap();
    let player = view.player(seat).unwrap();
    player
        .hand
        .iter()
        .chain(&player.battlefield)
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap()
        .reference
}

fn issue(game: &mut Game, action: impl Fn(&Action) -> bool, values: &[ChoiceValue]) -> Transition {
    let seat = game.decision_owner().expect("actual decision");
    let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| action(&offer.action))
        .unwrap_or_else(|| panic!("missing action in {:?}", decision.offers));
    let choices = values
        .iter()
        .map(|value| {
            let slot = offer
                .choices
                .iter()
                .find(|slot| slot.accepts(value))
                .unwrap();
            ChoiceInput {
                slot: slot.id.clone(),
                values: vec![value.clone()],
            }
        })
        .collect();
    game.submit(&Command {
        pilot: seat,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    })
    .unwrap()
}

fn pass(game: &mut Game) -> Transition {
    issue(game, |action| *action == Action::Pass, &[])
}

fn target(object: ObjectRef) -> ChoiceValue {
    ChoiceValue::Target {
        target: Target::Object { object },
    }
}

fn advance(game: &mut Game, action: Action) {
    for _ in 0..16 {
        let owner = game.decision_owner().expect("game has a current decision");
        let view = game.observe(Viewer::Seat(owner)).unwrap();
        if view
            .decision
            .unwrap()
            .offers
            .iter()
            .any(|offer| offer.action == action)
        {
            return;
        }
        pass(game);
    }
    panic!("missing requested combat decision");
}

fn grant(game: &mut Game, source: ObjectRef, goblin: ObjectRef, subject: ObjectRef) -> EventId {
    assert_eq!(game.decision_owner(), Some(B));
    let activation = issue(
        game,
        |action| matches!(action, Action::Activate {source: actual, ..} if *actual == source),
        &[target(subject), ChoiceValue::CostObject { object: goblin }],
    );
    let activated = activation
        .events
        .iter()
        .find(|row| {
            matches!(&row.kind,
        EventKind::AbilityActivated { seat: B, source: actual, targets, .. }
            if *actual == source && targets.as_slice() == [Target::Object { object: subject }])
        })
        .unwrap()
        .id;
    {
        let snapshot = game.snapshot();
        let paid = events::departure(snapshot.state(), goblin).unwrap();
        assert!(matches!(
            &paid.cause,
            DepartureCause::PaidCost {
                payer: B,
                operation: PaidDepartureKind::Sacrifice,
                ..
            }
        ));
        assert_eq!(paid.destination, Zone::Graveyard);
        assert!(!snapshot.state().object(subject).unwrap().tapped);
    }
    pass(game);
    let resolved = pass(game);
    let shield = resolved.events.iter().find(|row| matches!(row.kind,
        EventKind::RegenerationShieldCreated { subject: actual, creator: B, .. } if actual == subject)).unwrap();
    assert_eq!(shield.cause, Some(activated));
    assert!(!game.snapshot().state().object(subject).unwrap().tapped);
    shield.id
}

#[test]
#[ignore = "requires the exact approved M2.3 artifact with Goblin Chirurgeon"]
fn chirurgeon_shields_replace_day_but_not_wrath_or_exile() {
    for (name, gone) in [
        ("Day of Judgment", None),
        ("Wrath of God", Some(Zone::Graveyard)),
        ("Swords to Plowshares", Some(Zone::Exile)),
    ] {
        let (catalog, mut game) = fixture(&[
            (name, A, Zone::Hand),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Plains", A, Zone::Battlefield),
            ("Goblin Chirurgeon", B, Zone::Battlefield),
            ("Mogg Fanatic", B, Zone::Battlefield),
            ("Fanatical Firebrand", B, Zone::Battlefield),
            ("Grizzly Bears", B, Zone::Battlefield),
        ]);
        let spell = reference(&game, A, name);
        let surgeon = reference(&game, B, "Goblin Chirurgeon");
        let first = reference(&game, B, "Mogg Fanatic");
        let second = reference(&game, B, "Fanatical Firebrand");
        let subject = reference(&game, B, "Grizzly Bears");
        let picks = if gone == Some(Zone::Exile) {
            vec![target(subject)]
        } else {
            vec![]
        };
        issue(
            &mut game,
            |action| matches!(action, Action::Cast {source, ..} if *source == spell),
            &picks,
        );
        pass(&mut game);
        let first_shield = grant(&mut game, surgeon, first, subject);
        pass(&mut game);
        let second_shield = grant(&mut game, surgeon, second, subject);
        assert_ne!(first_shield, second_shield);

        let held = serde_json::to_vec(&game.snapshot()).unwrap();
        game = Game::restore(catalog, serde_json::from_slice(&held).unwrap()).unwrap();
        pass(&mut game);
        let resolved = pass(&mut game);
        let used: Vec<_> = resolved
            .events
            .iter()
            .filter_map(|row| match row.kind {
                EventKind::RegenerationApplied {
                    subject: actual,
                    shield,
                    ..
                } if actual == subject => Some((row.id, shield)),
                _ => None,
            })
            .collect();
        let snapshot = game.snapshot();
        if let Some(zone) = gone {
            assert!(used.is_empty());
            assert!(snapshot.state().object(subject).is_err());
            assert_eq!(snapshot.state().card(subject.id).unwrap().zone, zone);
        } else {
            let [(replacement, consumed)] = used.as_slice() else {
                panic!("one actual destruction replacement");
            };
            assert_eq!(*consumed, first_shield);
            let current = snapshot.state().object(subject).unwrap();
            assert_eq!(current.zone, Zone::Battlefield);
            assert!(current.tapped);
            assert!(
                resolved
                    .events
                    .iter()
                    .any(|row| row.cause == Some(*replacement)
                        && matches!(&row.kind, EventKind::TapChanged { before, tapped: true,
                    cause: CommittedTapCause::Regeneration { receipt }, .. }
                        if before.reference == subject && *receipt == *replacement))
            );
            assert!(!resolved.events.iter().any(|row| matches!(row.kind,
                EventKind::ZoneChanged { from: Some(actual), .. } if actual == subject)));
        }
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 artifact with Goblin Chirurgeon"]
fn lethal_and_deathtouch_share_the_same_regeneration_commit() {
    for (attacker_name, blocker_name, expected_deathtouch) in [
        ("Grizzly Bears", "Runeclaw Bear", false),
        ("Vampire Nighthawk", "Seraph of Dawn", true),
    ] {
        let (_, mut game) = fixture(&[
            (attacker_name, A, Zone::Battlefield),
            (blocker_name, B, Zone::Battlefield),
            ("Goblin Chirurgeon", B, Zone::Battlefield),
            ("Mogg Fanatic", B, Zone::Battlefield),
            ("Plains", A, Zone::Library),
            ("Plains", B, Zone::Library),
        ]);
        let attacker = reference(&game, A, attacker_name);
        let subject = reference(&game, B, blocker_name);
        let surgeon = reference(&game, B, "Goblin Chirurgeon");
        let goblin = reference(&game, B, "Mogg Fanatic");
        advance(&mut game, Action::DeclareAttackers);
        issue(
            &mut game,
            |action| *action == Action::DeclareAttackers,
            &[ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        );
        advance(&mut game, Action::DeclareBlockers);
        issue(
            &mut game,
            |action| *action == Action::DeclareBlockers,
            &[target(attacker)],
        );
        pass(&mut game);
        let shield = grant(&mut game, surgeon, goblin, subject);
        let mut replaced = None;
        for _ in 0..8 {
            let step = pass(&mut game);
            replaced = step.events.into_iter().find(|row| {
                matches!(row.kind,
                EventKind::RegenerationApplied { subject: actual, .. } if actual == subject)
            });
            if replaced.is_some() {
                break;
            }
        }
        let row = replaced.expect("actual lethal SBA must consume the prepared regeneration");
        let EventKind::RegenerationApplied {
            shield: used,
            cause,
            marked_damage,
            deathtouch_damage,
            removed_from_combat,
            ..
        } = row.kind
        else {
            unreachable!()
        };
        assert_eq!(used, shield);
        assert_eq!(
            cause,
            if expected_deathtouch {
                DestructionCause::Deathtouch
            } else {
                DestructionCause::LethalDamage
            }
        );
        assert_eq!(marked_damage, 2);
        assert_eq!(deathtouch_damage, expected_deathtouch);
        assert!(removed_from_combat);
        let snapshot = game.snapshot();
        let current = snapshot.state().object(subject).unwrap();
        assert!(current.tapped);
        assert_eq!(current.marked_damage, 0);
        assert!(!current.deathtouch_damage);
        if expected_deathtouch {
            assert_eq!(snapshot.state().player(A).unwrap().life, 42);
            assert_eq!(snapshot.state().player(B).unwrap().life, 42);
            assert!(snapshot.state().object(attacker).is_ok());
        } else {
            assert!(snapshot.state().object(attacker).is_err());
            assert_eq!(
                snapshot.state().card(attacker.id).unwrap().zone,
                Zone::Graveyard
            );
        }
    }
}

fn v6_canonical_json(value: &serde_json::Value, out: &mut Vec<u8>) {
    match value {
        serde_json::Value::Object(map) => {
            out.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, key).unwrap();
                out.push(b':');
                v6_canonical_json(value, out);
            }
            out.push(b'}');
        }
        serde_json::Value::Array(items) => {
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                v6_canonical_json(item, out);
            }
            out.push(b']');
        }
        _ => serde_json::to_writer(out, value).unwrap(),
    }
}

fn v6_sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn build_v6_catalog(cards: Vec<serde_json::Value>) -> Arc<Catalog> {
    use serde_json::{Value, json};

    let pin = "1".repeat(64);
    let programs: Vec<Value> = cards
        .iter()
        .map(|card| {
            json!([
                card["id"].clone(),
                card["source"]["card_program_fingerprint"].clone()
            ])
        })
        .collect();
    let mut program_bytes = Vec::new();
    v6_canonical_json(
        &json!({ "profile": "commander_review", "programs": programs }),
        &mut program_bytes,
    );
    let card_programs_sha256 = v6_sha256_hex(&program_bytes);

    let slot_cards: Vec<Value> = cards
        .iter()
        .map(|card| {
            let id = card["id"].as_str().unwrap();
            let mut slots = Vec::new();
            for ability in card["abilities"].as_array().unwrap() {
                let mut raw = Vec::new();
                v6_canonical_json(ability, &mut raw);
                slots.push(json!({
                    "key": ability["id"].clone(),
                    "face_id": "front",
                    "source_line": Value::Null,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": v6_sha256_hex(&raw)
                    }
                }));
            }
            if let Some(keywords) = card["keywords"].as_array()
                && !keywords.is_empty()
            {
                slots.push(json!({
                    "key": format!("{id}:keywords:front"),
                    "face_id": "front",
                    "source_line": Value::Null,
                    "representation": {
                        "kind": "printed_keywords",
                        "keywords": keywords,
                        "equip": false
                    }
                }));
            }
            json!({
                "oracle_id": id,
                "card_program_fingerprint": card["source"]["card_program_fingerprint"].clone(),
                "stock_preflight_program_fingerprint": pin,
                "implicit_permanent_spell": false,
                "slots": slots
            })
        })
        .collect();
    let mut source_slots = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": "commander_review",
        "cards": slot_cards
    });
    let mut slot_bytes = Vec::new();
    v6_canonical_json(&source_slots, &mut slot_bytes);
    source_slots["receipt_sha256"] = json!(v6_sha256_hex(&slot_bytes));

    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v60",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": pin,
            "oracle_source_sha256": pin,
            "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin,
            "capability_evidence_fingerprint": pin,
            "authoring_inputs_sha256": pin,
            "producer_extension_sha256": pin,
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": card_programs_sha256
            }
        },
        "cards": cards,
        "decks": [],
        "token_definitions": [],
        "source_slots": source_slots
    });
    let mut pack_bytes = Vec::new();
    v6_canonical_json(&pack, &mut pack_bytes);
    pack["fingerprint"] = json!(v6_sha256_hex(&pack_bytes));
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn v6_creature_def(
    id: &str,
    name: &str,
    power: i32,
    toughness: i32,
    keywords: &[&str],
    extra_abilities: Vec<serde_json::Value>,
) -> serde_json::Value {
    let pin = "1".repeat(64);
    let mut abilities = vec![serde_json::json!({
        "id": format!("{id}:spell:front"),
        "kind": { "kind": "spell" },
        "targets": [],
        "instructions": []
    })];
    abilities.extend(extra_abilities);
    serde_json::json!({
        "id": id,
        "name": name,
        "card_types": ["creature"],
        "legendary": false,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": power,
        "toughness": toughness,
        "keywords": keywords,
        "colors": [],
        "color_identity": [],
        "mana_cost": { "generic": 2, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": abilities,
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn v6_forest_def(id: &str) -> serde_json::Value {
    let pin = "1".repeat(64);
    serde_json::json!({
        "id": id,
        "name": "Forest",
        "card_types": ["land"],
        "legendary": false,
        "basic": true,
        "token": false,
        "subtypes": ["forest"],
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": null,
        "abilities": [{
            "id": format!("{id}:mana:front:0"),
            "kind": {
                "kind": "activated",
                "activation": {
                    "timing": "priority",
                    "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                    "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
                }
            },
            "targets": [],
            "instructions": []
        }],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn v6_game(catalog: Arc<Catalog>, cards: &[(&str, SeatId, Zone, bool)]) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "v6-regeneration".into(),
            seed: 91,
            config: GameConfig::default(),
            first_player: A,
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
            cards: cards
                .iter()
                .map(|&(def, owner, zone, tapped)| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap()
}

fn add_counters(
    state: &mut _np_rules_native::game::state::State,
    object: ObjectRef,
    counter: _np_rules_native::game::artifacts::CounterKind,
    amount: u32,
) {
    let prepared = events::prepare_resolved_counters(
        state,
        vec![events::ResolvedCounterLeg {
            object,
            counter,
            direction: events::CounterDirection::Place,
            amount,
            cause: None,
        }],
    )
    .unwrap();
    events::commit_counters(state, prepared).unwrap();
}

fn qb_prohibit_prevention_ability(id: &str) -> serde_json::Value {
    serde_json::json!({
        "id": format!("{id}:static:front:no-prevent"),
        "kind": {
            "kind": "damage_rule",
            "rule": {
                "kind": "prohibit_prevention",
                "source": {
                    "zones": ["battlefield"],
                    "controller": "context_controller",
                    "types_all": ["creature"],
                    "types_any": []
                },
                "combat_only": true
            }
        },
        "targets": [],
        "instructions": []
    })
}

#[test]
fn v6_shield_counter_prevents_damage_only_when_prevented_gt_zero_and_replaces_destruction() {
    use _np_rules_native::game::artifacts::CounterKind;
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use _np_rules_native::game::events::{
        DamageProgress, DamageProposal, DamageTarget, DestructionProposal,
        commit_damage_with_catalog, commit_destructions, damage_source_for_object,
        prepare_damage_with_catalog, prepare_destructions,
    };

    let qb_id = "70000000-0000-4000-8000-000000000001";
    let body_id = "70000000-0000-4000-8000-000000000002";
    let catalog = build_v6_catalog(vec![
        v6_creature_def(
            qb_id,
            "Questing Beast",
            4,
            4,
            &["vigilance", "deathtouch"],
            vec![qb_prohibit_prevention_ability(qb_id)],
        ),
        v6_creature_def(body_id, "Shielded Bear", 2, 4, &[], vec![]),
    ]);

    let game = v6_game(
        Arc::clone(&catalog),
        &[
            (qb_id, A, Zone::Battlefield, false),
            (body_id, B, Zone::Battlefield, false),
        ],
    );
    let qb = reference(&game, A, "Questing Beast");
    let shielded = reference(&game, B, "Shielded Bear");

    // Case A: preventable damage consumes the shield counter (prevented > 0).
    let mut preventable = game.snapshot().restore(&catalog).unwrap();
    add_counters(&mut preventable, shielded, CounterKind::Shield, 1);
    let source = damage_source_for_object(&preventable, &catalog, qb).unwrap().unwrap();
    let DamageProgress::Complete(draft) = prepare_damage_with_catalog(
        &preventable,
        &catalog,
        vec![DamageProposal {
            source,
            target: DamageTarget::Object(shielded),
            amount: 3,
            combat: false,
        }],
    )
    .unwrap() else {
        panic!("single shield counter applies deterministically");
    };
    commit_damage_with_catalog(&mut preventable, &catalog, draft).unwrap();
    assert_eq!(preventable.counter_count(shielded, "shield").unwrap(), 0);
    assert_eq!(preventable.object(shielded).unwrap().marked_damage, 0);
    assert!(events::journal(&preventable).iter().any(|row| matches!(
        row.kind,
        EventKind::DamagePrevented { target: DamageTarget::Object(obj), amount: 3, .. } if obj == shielded
    )));
    assert!(events::journal(&preventable).iter().any(|row| matches!(
        &row.kind,
        EventKind::CounterRemoved { subject, counter, amount: 1, .. }
            if *subject == shielded && counter == "shield"
    )));

    // Case B: Questing Beast combat damage prohibits prevention -> shield counter is NOT spent (CR 122.1c).
    let mut unpreventable = game.snapshot().restore(&catalog).unwrap();
    add_counters(&mut unpreventable, shielded, CounterKind::Shield, 1);
    let source = damage_source_for_object(&unpreventable, &catalog, qb).unwrap().unwrap();
    let DamageProgress::Complete(draft) = prepare_damage_with_catalog(
        &unpreventable,
        &catalog,
        vec![DamageProposal {
            source,
            target: DamageTarget::Object(shielded),
            amount: 3,
            combat: true,
        }],
    )
    .unwrap() else {
        panic!("unpreventable damage resolves deterministically");
    };
    commit_damage_with_catalog(&mut unpreventable, &catalog, draft).unwrap();
    assert_eq!(unpreventable.counter_count(shielded, "shield").unwrap(), 1);
    assert_eq!(unpreventable.object(shielded).unwrap().marked_damage, 3);
    assert!(!events::journal(&unpreventable).iter().any(|row| matches!(
        row.kind,
        EventKind::DamagePrevented { .. }
    )));

    // Case C: effect destruction removes one shield counter and preserves marked damage (CR 122.1c).
    let draft = prepare_destructions(
        &unpreventable,
        &catalog,
        vec![DestructionProposal {
            subject: shielded,
            cause: DestructionCause::Effect { event: None },
            regeneration: RegenerationPolicy::Allowed,
        }],
        vec![],
    )
    .unwrap();
    let outcome = commit_destructions(&mut unpreventable, &catalog, draft).unwrap();
    assert_eq!(outcome.shield_protected, vec![shielded]);
    assert_eq!(unpreventable.counter_count(shielded, "shield").unwrap(), 0);
    assert_eq!(unpreventable.object(shielded).unwrap().zone, Zone::Battlefield);
    assert_eq!(unpreventable.object(shielded).unwrap().marked_damage, 3);
}

#[test]
fn v6_source_sacrifice_search_uses_a_separate_private_reflexive_choice() {
    let land_id = "70000000-0000-4000-8000-000000000069";
    let forest_id = "70000000-0000-4000-8000-000000000070";
    let mut source = v6_forest_def(land_id);
    source["name"] = serde_json::json!("Reflexive Search Land");
    source["basic"] = serde_json::json!(false);
    source["subtypes"] = serde_json::json!([]);
    source["abilities"] = serde_json::json!([{
        "id": format!("{land_id}:trigger:front:search"),
        "kind": { "kind": "triggered", "event": "self_entered_battlefield" },
        "targets": [],
        "instructions": [{
            "op": "sacrifice_source_for_land_search",
            "subtypes": ["forest", "mountain", "plains"]
        }]
    }]);
    let catalog = build_v6_catalog(vec![source, v6_forest_def(forest_id)]);
    let mut game = v6_game(Arc::clone(&catalog), &[
        (land_id, A, Zone::Hand, false),
        (forest_id, A, Zone::Library, false),
    ]);
    let source = reference(&game, A, "Reflexive Search Land");
    let forest = {
        let snapshot = game.snapshot();
        let state = snapshot.state();
        state.card(state.objects_in(A, Zone::Library)[0]).unwrap().reference()
    };
    issue(&mut game, |action| matches!(action, Action::PlayLand { source: card } if *card == source), &[]);
    pass(&mut game);
    pass(&mut game);

    let snapshot = game.snapshot();
    assert_eq!(snapshot.state().card(source.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(snapshot.state().player(A).unwrap().life, 40);
    pass(&mut game);
    pass(&mut game);
    assert_eq!(game.decision_owner(), Some(A));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let held = game.snapshot();
    game = Game::restore(Arc::clone(&catalog), held).unwrap();
    issue(&mut game, |action| *action == Action::Choose, &[target(forest)]);
    let snapshot = game.snapshot();
    let found = snapshot.state().card(forest.id).unwrap();
    assert_eq!(found.zone, Zone::Battlefield);
    assert!(found.tapped);
    assert_eq!(snapshot.state().player(A).unwrap().life, 41);
}

#[test]
fn v6_defender_untap_uses_the_committed_player_and_current_creature_cohort() {
    verify_defender_untap_from_attack_event(serde_json::json!({"subscription":{
        "source":"battlefield","timing":{"kind":"attack","subject":"source"},
        "cardinality":"each_member","limit":null,"intervening":null
    }}));
}

#[test]
fn v6_legacy_defender_untap_uses_the_committed_attack_receipt() {
    verify_defender_untap_from_attack_event(serde_json::json!("self_attacked"));
}

fn verify_defender_untap_from_attack_event(attack_event: serde_json::Value) {
    let source_id = "70000000-0000-4000-8000-000000000077";
    let creature_id = "70000000-0000-4000-8000-000000000078";
    let forest_id = "70000000-0000-4000-8000-000000000079";
    let trigger = serde_json::json!({
        "id":format!("{source_id}:trigger:front:untap"),
        "kind":{"kind":"triggered","event":attack_event},"targets":[],
        "instructions":[{"op":"set_public_tap_state","tapped":false,"exclude_source":false,
            "target_player":null,"predicate":{"zones":["battlefield"],"types_all":["creature"],
                "controller_seat":"defending_player"}}],
    });
    let catalog = build_v6_catalog(vec![
        v6_creature_def(source_id, "Untap Source", 2, 2, &[], vec![trigger]),
        v6_creature_def(creature_id, "Defending Bear", 2, 2, &[], vec![]),
        v6_forest_def(forest_id),
    ]);
    let mut game = v6_game(Arc::clone(&catalog), &[
        (source_id, A, Zone::Battlefield, false),
        (creature_id, B, Zone::Battlefield, true),
        (forest_id, B, Zone::Battlefield, true),
    ]);
    let source = reference(&game, A, "Untap Source");
    let creature = reference(&game, B, "Defending Bear");
    let forest = reference(&game, B, "Forest");
    advance(&mut game, Action::DeclareAttackers);
    issue(&mut game, |action| *action == Action::DeclareAttackers,
        &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
    pass(&mut game);
    pass(&mut game);
    let restored = game.snapshot().restore(&catalog).unwrap();
    assert!(!restored.object(creature).unwrap().tapped);
    assert!(restored.object(forest).unwrap().tapped);
    assert!(restored.object(source).unwrap().tapped);
}

#[test]
fn v6_attack_or_block_subtype_guard_checks_the_controller_at_trigger_time() {
    use _np_rules_native::game::artifacts::TriggerEvent;
    use _np_rules_native::game::layers;

    let source_id = "70000000-0000-4000-8000-000000000075";
    let dinosaur_id = "70000000-0000-4000-8000-000000000076";
    let branch = |timing| serde_json::json!({
        "source":"battlefield", "timing":timing, "cardinality":"each_member", "limit":null,
        "intervening":{"kind":"battlefield_count_at_least","minimum":1,"quantity":{
            "domain":"battlefield","reduction":"count",
            "predicate":{"zones":["battlefield"],"controller":"context_controller",
                "subtypes_all":["dinosaur"]}
        }}
    });
    let event = serde_json::json!({"subscriptions":[
        branch(serde_json::json!({"kind":"attack","subject":"source"})),
        branch(serde_json::json!({"kind":"block","subject":"source"})),
    ]});
    assert!(serde_json::from_value::<TriggerEvent>(event.clone()).unwrap().is_closed());
    let trigger = serde_json::json!({
        "id":format!("{source_id}:trigger:front:guard"),
        "kind":{"kind":"triggered","event":event},"targets":[],
        "instructions":[{"op":"modify_source","modifier":{"power":1,"toughness":1,"keywords":[]}}],
    });
    let mut dinosaur = v6_creature_def(dinosaur_id, "Dinosaur", 4, 4, &["defender"], vec![]);
    dinosaur["subtypes"] = serde_json::json!(["dinosaur"]);
    let catalog = build_v6_catalog(vec![
        v6_creature_def(source_id, "Guarded Source", 2, 2, &[], vec![trigger]), dinosaur,
    ]);
    for (dinosaur_controller, expected_power) in [(A, 3), (B, 2)] {
        let mut game = v6_game(Arc::clone(&catalog), &[
            (source_id, A, Zone::Battlefield, false), (dinosaur_id, dinosaur_controller, Zone::Battlefield, false),
        ]);
        let source = reference(&game, A, "Guarded Source");
        advance(&mut game, Action::DeclareAttackers);
        issue(&mut game, |action| *action == Action::DeclareAttackers,
            &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
        if dinosaur_controller == A {
            pass(&mut game);
            pass(&mut game);
        }
        let restored = game.snapshot().restore(&catalog).unwrap();
        let facts = layers::current_characteristics(&restored, &catalog, source).unwrap().unwrap();
        assert_eq!(facts.power, Some(expected_power));
    }
}

#[test]
fn v6_opponent_combat_prevention_applies_only_to_the_chosen_sources_after_restore() {
    let spell_id = "72000000-0000-4000-8000-000000000077";
    let attacker_id = "72000000-0000-4000-8000-000000000078";
    let blocker_id = "72000000-0000-4000-8000-000000000079";
    let mut spell = v6_creature_def(spell_id, "Opponent Combat Prevention", 0, 0, &[], vec![]);
    spell["card_types"] = serde_json::json!(["instant"]);
    spell["power"] = serde_json::Value::Null;
    spell["toughness"] = serde_json::Value::Null;
    spell["mana_cost"] = serde_json::json!({"generic":0,"colored":[0,0,0,0,0,0]});
    spell["abilities"][0]["targets"] = serde_json::json!(["opponent_player"]);
    spell["abilities"][0]["instructions"] = serde_json::json!([
        {"op":"prevent_combat_damage_from_target_players_creatures"},
    ]);
    let catalog = build_v6_catalog(vec![
        spell, v6_creature_def(attacker_id, "Unaffected Attacker", 2, 2, &[], vec![]),
        v6_creature_def(blocker_id, "Affected Blocker", 2, 2, &[], vec![]),
    ]);
    let mut game = v6_game(Arc::clone(&catalog), &[
        (spell_id, A, Zone::Hand, false), (attacker_id, A, Zone::Battlefield, false),
        (blocker_id, B, Zone::Battlefield, false),
    ]);
    let attacker = reference(&game, A, "Unaffected Attacker");
    let blocker = reference(&game, B, "Affected Blocker");
    issue(&mut game, |action| matches!(action, Action::Cast { .. }),
        &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
    pass(&mut game);
    pass(&mut game);
    let mut game = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
    advance(&mut game, Action::DeclareAttackers);
    issue(&mut game, |action| *action == Action::DeclareAttackers,
        &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
    advance(&mut game, Action::DeclareBlockers);
    issue(&mut game, |action| *action == Action::DeclareBlockers, &[target(attacker)]);
    pass(&mut game);
    pass(&mut game);
    let state = game.snapshot().restore(&catalog).unwrap();
    assert_eq!(state.object(attacker).unwrap().marked_damage, 0);
    assert!(state.object(blocker).is_err());
    assert!(state.cards().any(|card| card.id == blocker.id && card.zone == Zone::Graveyard));
}

#[test]
fn v6_blocked_attacker_choice_preserves_damage_and_same_turn_suppression() {
    use _np_rules_native::game::combat::CombatEvent;
    let attacker_id = "70000000-0000-4000-8000-000000000071";
    let blocker_id = "70000000-0000-4000-8000-000000000072";
    let trigger = serde_json::json!({
        "id": format!("{attacker_id}:trigger:front:blocked"),
        "kind": { "kind": "triggered", "event": { "subscription": {
            "source":"battlefield", "timing":{"kind":"becomes_blocked","subject":"source"},
            "cardinality":"each_member", "limit":null, "intervening":null,
        }}},
        "targets":["creature"],
        "instructions":[{"op":"optional_controlled","optional":{"actor":"controller","body":[
            {"op":"damage_from_blocked_attacker","target":0},
            {"op":"suppress_occurrence_combat_damage"},
        ]}}],
    });
    let catalog = build_v6_catalog(vec![
        v6_creature_def(attacker_id,"Blocked Source",2,2,&[],vec![trigger]),
        v6_creature_def(blocker_id,"Large Blocker",3,3,&[],vec![]),
    ]);
    for (answer, applied) in [("apply",true),("decline",false)] {
        let mut game = v6_game(Arc::clone(&catalog), &[
            (attacker_id,A,Zone::Battlefield,false), (blocker_id,B,Zone::Battlefield,false),
        ]);
        let attacker = reference(&game,A,"Blocked Source");
        let blocker = reference(&game,B,"Large Blocker");
        advance(&mut game, Action::DeclareAttackers);
        issue(&mut game, |action| *action == Action::DeclareAttackers,
            &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
        advance(&mut game, Action::DeclareBlockers);
        issue(&mut game, |action| *action == Action::DeclareBlockers, &[target(attacker)]);
        issue(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }), &[target(blocker)]);
        pass(&mut game);
        pass(&mut game);
        let result = issue(&mut game, |action| *action == Action::Choose,
            &[ChoiceValue::Option { id: answer.into() }]);
        assert_eq!(result.events.iter().any(|event| matches!(event.kind,
            EventKind::Combat(CombatEvent::DamageAssignmentSuppressed { source, .. }) if source == attacker)),
            applied);
        let restore = game.snapshot().restore(&catalog).unwrap();
        assert_eq!(restore.object(blocker).unwrap().marked_damage, if applied { 2 } else { 0 });
        assert_eq!(_np_rules_native::game::combat::damage_suppression_this_turn(&restore).contains(&attacker), applied);
    }
}

#[test]
fn v6_reanimate_target_to_owner_uses_the_graveyard_cards_owner() {
    let actor_id = "70000000-0000-4000-8000-000000000064";
    let target_id = "70000000-0000-4000-8000-000000000065";
    let activation = serde_json::json!({
        "id": format!("{actor_id}:activated:front:reanimate-owner"),
        "kind": {
            "kind": "activated",
            "activation": {
                "timing": "priority",
                "cost": {
                    "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                    "tap_source": true,
                    "sacrifice_source": false
                },
                "result": { "kind": "stack" }
            }
        },
        "targets": [{ "object": { "predicate": { "zones": ["graveyard"], "types_any": ["creature"] }}}],
        "instructions": [{ "op": "reanimate_target_to_owner", "target": 0 }]
    });
    let catalog = build_v6_catalog(vec![
        v6_creature_def(actor_id, "Reanimate Source", 2, 2, &[], vec![activation]),
        v6_creature_def(target_id, "Departed Creature", 2, 2, &[], vec![]),
    ]);
    let mut game = v6_game(
        Arc::clone(&catalog),
        &[(actor_id, A, Zone::Battlefield, false), (target_id, B, Zone::Graveyard, false)],
    );
    let source = reference(&game, A, "Reanimate Source");
    let snapshot = game.snapshot();
    let id = snapshot.state().objects_in(B, Zone::Graveyard)[0];
    let departed = snapshot.state().card(id).unwrap().reference();
    issue(&mut game, |action| matches!(action, Action::Activate { source: card, .. } if *card == source), &[target(departed)]);
    pass(&mut game);
    pass(&mut game);
    let snapshot = game.snapshot();
    let returned = snapshot.state().card(id).unwrap();
    assert_eq!(returned.zone, Zone::Battlefield);
    assert_eq!(returned.controller, B);
    assert_eq!(returned.owner, B);
    assert_ne!(returned.reference(), departed);
}

#[test]
fn v6_targeted_destruction_counts_only_destroyed_subjects_for_actor_life_loss() {
    let spell_id = "70000000-0000-4000-8000-000000000066";
    let creature_id = "70000000-0000-4000-8000-000000000067";
    let protected_id = "70000000-0000-4000-8000-000000000068";
    let mut spell = v6_creature_def(spell_id, "Opponent Sweep", 1, 1, &[], vec![]);
    spell["card_types"] = serde_json::json!(["sorcery"]);
    spell["power"] = serde_json::Value::Null;
    spell["toughness"] = serde_json::Value::Null;
    spell["mana_cost"] = serde_json::json!({ "generic": 0, "colored": [0, 0, 0, 0, 0, 0] });
    spell["abilities"][0]["targets"] = serde_json::json!(["opponent_player"]);
    spell["abilities"][0]["instructions"] = serde_json::json!([{
        "op": "destroy_all_with_followup",
        "batch": {
            "recipients": { "battlefield_controlled_by_target": {
                "slot": 0, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
            }},
            "regeneration": "allowed"
        },
        "scope": { "zones": ["battlefield"], "types_all": ["creature"] },
        "followup": { "kind": "lose_life_per_destroyed", "multiplier": 2 }
    }]);
    let catalog = build_v6_catalog(vec![
        spell,
        v6_creature_def(creature_id, "Ordinary Creature", 2, 2, &[], vec![]),
        v6_creature_def(protected_id, "Indestructible Creature", 2, 2, &["indestructible"], vec![]),
    ]);
    let mut game = v6_game(Arc::clone(&catalog), &[
        (spell_id, A, Zone::Hand, false),
        (creature_id, A, Zone::Battlefield, false),
        (creature_id, B, Zone::Battlefield, false),
        (protected_id, B, Zone::Battlefield, false),
    ]);
    let spell = reference(&game, A, "Opponent Sweep");
    let own = reference(&game, A, "Ordinary Creature");
    let opposing = reference(&game, B, "Ordinary Creature");
    let protected = reference(&game, B, "Indestructible Creature");
    issue(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == spell),
        &[ChoiceValue::Target { target: Target::Player { seat: B } }]);
    pass(&mut game);
    pass(&mut game);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(A).unwrap().life, 38);
    assert_eq!(state.player(B).unwrap().life, 40);
    assert_eq!(state.object(own).unwrap().zone, Zone::Battlefield);
    assert_eq!(state.object(protected).unwrap().zone, Zone::Battlefield);
    assert_eq!(state.card(opposing.id).unwrap().zone, Zone::Graveyard);
}

#[test]
fn v6_same_name_destruction_binds_a_live_anchor_and_preserves_the_type_scope() {
    let spell_id = "70000000-0000-4000-8000-000000000061";
    let anchor_id = "70000000-0000-4000-8000-000000000062";
    let other_id = "70000000-0000-4000-8000-000000000063";
    let mut spell = v6_creature_def(spell_id, "Echoing Effect", 1, 1, &[], vec![]);
    spell["card_types"] = serde_json::json!(["sorcery"]);
    spell["power"] = serde_json::Value::Null;
    spell["toughness"] = serde_json::Value::Null;
    spell["mana_cost"] = serde_json::json!({ "generic": 0, "colored": [0, 0, 0, 0, 0, 0] });
    spell["abilities"][0]["targets"] =
        serde_json::json!([{ "object": { "predicate": {
            "zones": ["battlefield"], "types_any": ["artifact"]
        }}}]);
    spell["abilities"][0]["instructions"] = serde_json::json!([{
        "op": "destruction_batch",
        "batch": {
            "recipients": { "battlefield_same_name": { "slot": 0, "permanent_type": "artifact" }},
            "regeneration": "allowed"
        }
    }]);
    let mut anchor_definition =
        v6_creature_def(anchor_id, "Shared Name", 2, 2, &[], vec![]);
    anchor_definition["card_types"] = serde_json::json!(["creature", "artifact"]);
    let catalog = build_v6_catalog(vec![
        spell,
        anchor_definition,
        v6_creature_def(other_id, "Shared Name", 2, 2, &[], vec![]),
    ]);
    let mut game = v6_game(
        Arc::clone(&catalog),
        &[
            (spell_id, A, Zone::Hand, false),
            (anchor_id, A, Zone::Battlefield, false),
            (anchor_id, B, Zone::Battlefield, false),
            (other_id, B, Zone::Battlefield, false),
        ],
    );
    let state = game.snapshot().restore(&catalog).unwrap();
    let source = reference(&game, A, "Echoing Effect");
    let anchor = reference(&game, A, "Shared Name");
    let opponents = state.objects_in(B, Zone::Battlefield).to_vec();
    issue(&mut game, |action| matches!(action, Action::Cast { source: card, .. } if *card == source), &[target(anchor)]);
    pass(&mut game);
    pass(&mut game);

    let state = game.snapshot().restore(&catalog).unwrap();
    assert_eq!(state.card(anchor.id).unwrap().zone, Zone::Graveyard);
    let matching_zones: Vec<_> = opponents.iter().map(|object| {
        state.card(*object).unwrap().zone
    }).collect();
    assert_eq!(matching_zones.iter().filter(|zone| **zone == Zone::Graveyard).count(), 1);
    assert_eq!(matching_zones.iter().filter(|zone| **zone == Zone::Battlefield).count(), 1);
}

#[test]
fn v6_finality_counter_exiles_destroyed_permanent_instead_of_graveyard() {
    use _np_rules_native::game::artifacts::CounterKind;
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use _np_rules_native::game::events::{
        DestructionProposal, commit_destructions, prepare_destructions,
    };

    let body_id = "70000000-0000-4000-8000-000000000003";
    let catalog = build_v6_catalog(vec![v6_creature_def(
        body_id,
        "Finality Creature",
        2,
        2,
        &[],
        vec![],
    )]);
    let game = v6_game(
        Arc::clone(&catalog),
        &[
            (body_id, A, Zone::Battlefield, false),
            (body_id, B, Zone::Battlefield, false),
        ],
    );
    let with_finality = reference(&game, A, "Finality Creature");
    let ordinary = reference(&game, B, "Finality Creature");
    let mut state = game.snapshot().restore(&catalog).unwrap();
    add_counters(&mut state, with_finality, CounterKind::Finality, 1);
    assert!(state.has_finality_counter(with_finality));

    let draft = prepare_destructions(
        &state,
        &catalog,
        vec![
            DestructionProposal {
                subject: with_finality,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: ordinary,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
        ],
        vec![],
    )
    .unwrap();
    commit_destructions(&mut state, &catalog, draft).unwrap();
    assert_eq!(state.card(with_finality.id).unwrap().zone, Zone::Exile);
    assert_eq!(state.card(ordinary.id).unwrap().zone, Zone::Graveyard);
}

#[test]
fn v6_stun_counter_replaces_untap_with_counter_removal_until_depleted() {
    use _np_rules_native::game::artifacts::CounterKind;

    let body_id = "70000000-0000-4000-8000-000000000004";
    let catalog = build_v6_catalog(vec![v6_creature_def(
        body_id,
        "Stunned Creature",
        2,
        2,
        &[],
        vec![],
    )]);
    let game = v6_game(Arc::clone(&catalog), &[(body_id, A, Zone::Battlefield, true)]);
    let creature = reference(&game, A, "Stunned Creature");
    let mut state = game.snapshot().restore(&catalog).unwrap();
    add_counters(&mut state, creature, CounterKind::Stun, 2);

    // First untap removes 1 stun counter instead of untapping.
    events::commit_ordinary_tap(&mut state, &catalog, creature, false, CommittedTapCause::UntapStep)
        .unwrap();
    assert!(state.object(creature).unwrap().tapped);
    assert_eq!(state.counter_count(creature, "stun").unwrap(), 1);

    // Second untap removes the last stun counter instead of untapping.
    events::commit_ordinary_tap(&mut state, &catalog, creature, false, CommittedTapCause::UntapStep)
        .unwrap();
    assert!(state.object(creature).unwrap().tapped);
    assert_eq!(state.counter_count(creature, "stun").unwrap(), 0);

    // Third untap actually untaps the creature.
    let untap_event = events::commit_ordinary_tap(
        &mut state,
        &catalog,
        creature,
        false,
        CommittedTapCause::UntapStep,
    )
    .unwrap()
    .unwrap();
    assert!(!state.object(creature).unwrap().tapped);
    assert!(matches!(
        events::event_at(&state, untap_event).unwrap().kind,
        EventKind::TapChanged {
            tapped: false,
            cause: CommittedTapCause::UntapStep,
            ..
        }
    ));
}

#[test]
fn v6_prohibit_prevention_questing_beast_scopes_combat_controller_and_creature() {
    use _np_rules_native::game::events::{
        DamageModifierEffect, DamageProgress, DamageProposal, DamageScope, DamageTarget,
        NewDamageModifier, PreventionAmount, commit_damage_with_catalog, damage_source_for_object,
        prepare_damage_with_catalog, register_damage_modifier,
    };

    let qb_id = "70000000-0000-4000-8000-000000000005";
    let opp_id = "70000000-0000-4000-8000-000000000006";
    let catalog = build_v6_catalog(vec![
        v6_creature_def(
            qb_id,
            "Questing Beast",
            4,
            4,
            &["vigilance", "deathtouch"],
            vec![qb_prohibit_prevention_ability(qb_id)],
        ),
        v6_creature_def(opp_id, "Opposing Creature", 4, 4, &[], vec![]),
    ]);
    let game = v6_game(
        Arc::clone(&catalog),
        &[
            (qb_id, A, Zone::Battlefield, false),
            (opp_id, B, Zone::Battlefield, false),
        ],
    );
    let qb = reference(&game, A, "Questing Beast");
    let opp = reference(&game, B, "Opposing Creature");

    let shield = |seat| NewDamageModifier {
        scope: DamageScope::Target(DamageTarget::Player(seat)),
        effect: DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit: Some(4) },
            aftermath: None,
        },
        label: "Fog shield".into(),
        expires_after_turn: None,
        combat: None,
        application_group: None,
        source: None,
        scope_filter: None,
        aftermath_token: None,
    };

    // Questing Beast controller's combat damage ignores the prevention shield.
    let mut combat_state = game.snapshot().restore(&catalog).unwrap();
    register_damage_modifier(&mut combat_state, shield(B)).unwrap();
    let qb_src = damage_source_for_object(&combat_state, &catalog, qb).unwrap().unwrap();
    let DamageProgress::Complete(draft) = prepare_damage_with_catalog(
        &combat_state,
        &catalog,
        vec![DamageProposal {
            source: qb_src,
            target: DamageTarget::Player(B),
            amount: 4,
            combat: true,
        }],
    )
    .unwrap() else {
        panic!("single shield applies deterministically");
    };
    commit_damage_with_catalog(&mut combat_state, &catalog, draft).unwrap();
    assert_eq!(combat_state.player(B).unwrap().life, 36);
    assert!(!events::journal(&combat_state).iter().any(|row| matches!(
        row.kind,
        EventKind::DamagePrevented { .. }
    )));

    // Same creature's NON-combat damage IS prevented.
    let mut noncombat_state = game.snapshot().restore(&catalog).unwrap();
    register_damage_modifier(&mut noncombat_state, shield(B)).unwrap();
    let DamageProgress::Complete(draft) = prepare_damage_with_catalog(
        &noncombat_state,
        &catalog,
        vec![DamageProposal {
            source: qb_src,
            target: DamageTarget::Player(B),
            amount: 4,
            combat: false,
        }],
    )
    .unwrap() else {
        panic!("single shield applies deterministically");
    };
    commit_damage_with_catalog(&mut noncombat_state, &catalog, draft).unwrap();
    assert_eq!(noncombat_state.player(B).unwrap().life, 40);
    assert!(events::journal(&noncombat_state).iter().any(|row| matches!(
        row.kind,
        EventKind::DamagePrevented { target: DamageTarget::Player(B), amount: 4, .. }
    )));

    // Opponent's combat damage IS prevented (rule only applies to controller's creatures).
    let mut opp_state = game.snapshot().restore(&catalog).unwrap();
    register_damage_modifier(&mut opp_state, shield(A)).unwrap();
    let opp_src = damage_source_for_object(&opp_state, &catalog, opp).unwrap().unwrap();
    let DamageProgress::Complete(draft) = prepare_damage_with_catalog(
        &opp_state,
        &catalog,
        vec![DamageProposal {
            source: opp_src,
            target: DamageTarget::Player(A),
            amount: 4,
            combat: true,
        }],
    )
    .unwrap() else {
        panic!("single shield applies deterministically");
    };
    commit_damage_with_catalog(&mut opp_state, &catalog, draft).unwrap();
    assert_eq!(opp_state.player(A).unwrap().life, 40);
    assert!(events::journal(&opp_state).iter().any(|row| matches!(
        row.kind,
        EventKind::DamagePrevented { target: DamageTarget::Player(A), amount: 4, .. }
    )));
}

#[test]
fn regenerated_shield_cannot_replace_destruction_while_prohibited() {
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use _np_rules_native::game::events::{DestructionProposal, commit_destructions, prepare_destructions};
    let creature_id = "70000000-0000-4000-8000-000000000031";
    let prohibitor_id = "70000000-0000-4000-8000-000000000032";
    let forest_id = "70000000-0000-4000-8000-000000000033";
    let activation = |id: &str, tap: bool, targets: Vec<&str>, op: serde_json::Value| serde_json::json!({
        "id": format!("{id}:activated:front:n1"),
        "kind": {"kind":"activated","activation":{
            "timing":"priority", "cost":{
                "mana":{"generic": if tap { 0 } else { 1 }, "colored":[0,0,0,0,0,0]},
                "tap_source":tap,"sacrifice_source":false
            },
            "result":{"kind":"stack"}
        }},
        "targets":targets, "instructions":[op]
    });
    let catalog = build_v6_catalog(vec![
        v6_creature_def(creature_id,"Regenerator",2,2,&[],vec![activation(
            creature_id,false,vec![],serde_json::json!({"op":"regenerate_source"}),
        )]),
        v6_creature_def(prohibitor_id,"Prohibitor",2,2,&["haste"],vec![activation(
            prohibitor_id,true,vec!["creature"],serde_json::json!({"op":"prohibit_regeneration_this_turn","target":0}),
        )]),
        v6_forest_def(forest_id),
    ]);
    let mut game = v6_game(Arc::clone(&catalog), &[
        (creature_id,A,Zone::Battlefield,false),
        (prohibitor_id,A,Zone::Battlefield,false),
        (forest_id,A,Zone::Battlefield,false),
    ]);
    let subject = reference(&game, A, "Regenerator");
    let prohibitor = reference(&game, A, "Prohibitor");
    let land = reference(&game, A, "Forest");
    for source_ref in [land, subject] {
        issue(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == source_ref), &[]);
    }
    pass(&mut game);
    let granted = pass(&mut game);
    assert!(granted.events.iter().any(|row| matches!(
        row.kind, EventKind::RegenerationSourceShieldCreated { subject: protected, .. } if protected == subject
    )));
    issue(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == prohibitor), &[target(subject)]);
    pass(&mut game);
    pass(&mut game);
    let mut state = game.snapshot().restore(&catalog).unwrap();
    let draft = prepare_destructions(&state, &catalog, vec![DestructionProposal {
        subject, cause: DestructionCause::Effect { event: None },
        regeneration: RegenerationPolicy::Allowed,
    }], vec![]).unwrap();
    let result = commit_destructions(&mut state, &catalog, draft).unwrap();
    assert!(result.regenerated.is_empty());
    assert!(state.object(subject).is_err());
}

#[test]
fn v6_regeneration_taps_clears_damage_and_removes_attacker_from_combat() {
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use _np_rules_native::game::events::{
        DamageProgress, DamageProposal, DamageTarget, DestructionProposal,
        commit_damage_with_catalog, commit_destructions, damage_source_for_object,
        prepare_damage_with_catalog, prepare_destructions,
    };

    let regen_id = "70000000-0000-4000-8000-000000000007";
    let forest_id = "70000000-0000-4000-8000-000000000008";
    let catalog = build_v6_catalog(vec![
        v6_creature_def(
            regen_id,
            "Vigilant Regenerator",
            2,
            2,
            &["vigilance"],
            vec![serde_json::json!({
                "id": format!("{regen_id}:activated:front:regen"),
                "kind": {
                    "kind": "activated",
                    "activation": {
                        "timing": "priority",
                        "cost": {
                            "mana": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
                            "tap_source": false,
                            "sacrifice_source": false
                        },
                        "result": { "kind": "stack" }
                    }
                },
                "targets": [],
                "instructions": [{ "op": "regenerate_source" }]
            })],
        ),
        v6_forest_def(forest_id),
    ]);
    let mut game = v6_game(
        Arc::clone(&catalog),
        &[
            (regen_id, A, Zone::Battlefield, false),
            (forest_id, A, Zone::Battlefield, false),
        ],
    );
    let attacker = reference(&game, A, "Vigilant Regenerator");
    let land = reference(&game, A, "Forest");

    issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        &[],
    );
    issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == attacker),
        &[],
    );
    pass(&mut game);
    let shielded = pass(&mut game);
    assert!(shielded.events.iter().any(|row| matches!(
        row.kind,
        EventKind::RegenerationSourceShieldCreated { subject, creator: A, .. } if subject == attacker
    )));

    advance(&mut game, Action::DeclareAttackers);
    issue(
        &mut game,
        |action| *action == Action::DeclareAttackers,
        &[ChoiceValue::Target {
            target: Target::Player { seat: B },
        }],
    );
    assert!(game.snapshot().state().combat().is_attacking(attacker));
    assert!(!game.snapshot().state().object(attacker).unwrap().tapped);

    let mut state = game.snapshot().restore(&catalog).unwrap();
    let src = damage_source_for_object(&state, &catalog, attacker).unwrap().unwrap();
    let DamageProgress::Complete(dmg) = prepare_damage_with_catalog(
        &state,
        &catalog,
        vec![DamageProposal {
            source: src,
            target: DamageTarget::Object(attacker),
            amount: 1,
            combat: false,
        }],
    )
    .unwrap() else {
        panic!("non-lethal mark prepares cleanly");
    };
    commit_damage_with_catalog(&mut state, &catalog, dmg).unwrap();
    assert_eq!(state.object(attacker).unwrap().marked_damage, 1);

    let draft = prepare_destructions(
        &state,
        &catalog,
        vec![DestructionProposal {
            subject: attacker,
            cause: DestructionCause::Effect { event: None },
            regeneration: RegenerationPolicy::Allowed,
        }],
        vec![],
    )
    .unwrap();
    let outcome = commit_destructions(&mut state, &catalog, draft).unwrap();
    assert_eq!(outcome.regenerated, vec![attacker]);
    let saved = state.object(attacker).unwrap();
    assert_eq!(saved.zone, Zone::Battlefield);
    assert!(saved.tapped);
    assert_eq!(saved.marked_damage, 0);
    assert!(!saved.deathtouch_damage);
    assert!(!state.combat().is_attacking(attacker));

    let applied = events::journal(&state)
        .iter()
        .find(|row| {
            matches!(
                row.kind,
                EventKind::RegenerationApplied {
                    subject,
                    removed_from_combat: true,
                    ..
                } if subject == attacker
            )
        })
        .expect("regeneration applied while attacking must remove from combat")
        .id;
    assert!(events::journal(&state).iter().any(|row| {
        row.cause == Some(applied)
            && matches!(
                &row.kind,
                EventKind::TapChanged {
                    before,
                    tapped: true,
                    cause: CommittedTapCause::Regeneration { receipt },
                    ..
                } if before.reference == attacker && *receipt == applied
            )
    }));
}

#[test]
fn v6_sweep2_prohibit_prevention_scoped_global_all_combat_self_predicate_matrix() {
    use _np_rules_native::game::artifacts::damage_rules::{
        DamageRule, DamageRuleContext, PreventionProhibitionScope,
    };
    use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::state::Zone;

    let ctrl_creatures = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let combat_ctx = DamageRuleContext {
        rule_controller: A,
        target_controller: B,
        target_is_player: true,
        target_types: &[],
        is_combat: true,
        linked: Default::default(),
        source_matches_predicate: true,
        source_is_self: false,
        source_untapped: false,
        is_rule_controller_turn: true,
    };
    let noncombat_self_ctx = DamageRuleContext {
        is_combat: false,
        source_is_self: true,
        source_matches_predicate: false,
        ..combat_ctx
    };

    // Global: valid without source/combat_only, rejects source or combat_only.
    let global = DamageRule::ProhibitPreventionScoped {
        scope: PreventionProhibitionScope::Global,
        source: None,
        combat_only: false,
    };
    assert!(global.validate_for_version(5).is_err());
    assert!(global.validate_for_version(6).is_ok());
    assert!(global.eval_prevention_prohibition(combat_ctx));
    assert!(global.eval_prevention_prohibition(noncombat_self_ctx));
    assert!(
        DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::Global,
            source: None,
            combat_only: true,
        }
        .validate()
        .is_err()
    );

    // AllCombat: requires combat_only == true and no source predicate.
    let all_combat = DamageRule::ProhibitPreventionScoped {
        scope: PreventionProhibitionScope::AllCombat,
        source: None,
        combat_only: true,
    };
    assert!(all_combat.validate().is_ok());
    assert!(all_combat.eval_prevention_prohibition(combat_ctx));
    assert!(!all_combat.eval_prevention_prohibition(noncombat_self_ctx));
    assert!(
        DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::AllCombat,
            source: None,
            combat_only: false,
        }
        .validate()
        .is_err()
    );

    // SelfSource: matches only when source_is_self.
    let self_rule = DamageRule::ProhibitPreventionScoped {
        scope: PreventionProhibitionScope::SelfSource,
        source: None,
        combat_only: false,
    };
    assert!(self_rule.validate().is_ok());
    assert!(!self_rule.eval_prevention_prohibition(combat_ctx));
    assert!(self_rule.eval_prevention_prohibition(noncombat_self_ctx));

    // ControllerCreatures: closed predicate required.
    let cc_ok = DamageRule::ProhibitPreventionScoped {
        scope: PreventionProhibitionScope::ControllerCreatures,
        source: Some(ctrl_creatures.clone()),
        combat_only: true,
    };
    assert!(cc_ok.validate().is_ok());
    assert!(cc_ok.eval_prevention_prohibition(combat_ctx));
    assert!(!cc_ok.eval_prevention_prohibition(noncombat_self_ctx));
    assert!(
        DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::ControllerCreatures,
            source: None,
            combat_only: false,
        }
        .validate()
        .is_err()
    );

    // Predicate: requires explicit source predicate.
    let pred_ok = DamageRule::ProhibitPreventionScoped {
        scope: PreventionProhibitionScope::Predicate,
        source: Some(ctrl_creatures),
        combat_only: false,
    };
    assert!(pred_ok.validate().is_ok());
    assert!(
        DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::Predicate,
            source: None,
            combat_only: false,
        }
        .validate()
        .is_err()
    );
}
