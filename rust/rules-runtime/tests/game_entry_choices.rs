#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::{Catalog, ManaColor};
use _np_rules_native::game::events::{
    self, EventKind, ZoneChoiceKind, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, State, Zone,
};

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(life: i32, specs: &[(&str, SeatId, Zone)]) -> (Catalog, State) {
    let input = std::env::var_os("NP_NATIVE_GAME_PACK_V5").expect("reviewed M2.3 artifact");
    let catalog = Catalog::from_json(&std::fs::read(input).unwrap()).unwrap();
    let cards = specs
        .iter()
        .map(|&(name, owner, zone)| FixtureCard {
            definition: catalog
                .cards()
                .find(|card| card.name == name)
                .unwrap()
                .id
                .clone(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        })
        .collect();
    let state = State::from_fixture(
        &catalog,
        Fixture {
            game_id: "m2-3-entry-canonical-witness".into(),
            seed: 11,
            config: GameConfig::default(),
            first_player: A,
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life,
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
    (catalog, state)
}

fn from_hand(state: &State, owner: SeatId, controller: SeatId) -> (ObjectRef, ZoneProposal) {
    let card = state
        .card(state.objects_in(owner, Zone::Hand)[0])
        .unwrap()
        .reference();
    (
        card,
        ZoneProposal::for_object(state, card, Zone::Battlefield, Some(controller)).unwrap(),
    )
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn shock_land_keeps_original_hand_incarnation_until_its_real_controller_answers() {
    for pay in [false, true] {
        let (catalog, mut state) = fixture(40, &[("Breeding Pool", B, Zone::Hand)]);
        let (old, proposal) = from_hand(&state, B, A);
        let ZoneProgress::Awaiting(held) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("an affordable authored life option must hold the actual move");
        };
        assert_eq!(held.choice().actor, A);
        assert_eq!(held.choice().object, old);
        assert_eq!(
            held.choice().kind,
            ZoneChoiceKind::EntryPayLife { amount: 2 }
        );
        assert_eq!(state.object(old).unwrap().zone, Zone::Hand);
        assert!(events::journal(&state).is_empty());

        let serialized = serde_json::to_vec(&held).unwrap();
        let held_state = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        state = serde_json::from_slice::<Snapshot>(&held_state)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        let mut forged = serde_json::to_value(&held).unwrap();
        forged["choice"]["actor"] = serde_json::to_value(B).unwrap();
        let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
        assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());
        let held = serde_json::from_slice::<ZoneContinuation>(&serialized).unwrap();
        let answer = if pay {
            ZoneSelection::PayLife
        } else {
            ZoneSelection::EnterTapped
        };
        let ZoneProgress::Complete(draft) =
            events::resume_zone_change(&state, &catalog, held, answer).unwrap()
        else {
            panic!("the accepted choice must produce exactly one prepared arrival");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        let arrived = state.object(arrivals[0].object).unwrap();
        assert_eq!((arrived.controller, arrived.tapped), (A, !pay));
        assert!(state.object(old).is_err());
        assert_eq!(state.player(A).unwrap().life, if pay { 38 } else { 40 });
        assert_eq!(state.player(B).unwrap().life, 40);
        let arrival = events::event_at(&state, arrivals[0].event).unwrap();
        assert_eq!(arrival.cause.is_some(), pay);
        if let Some(cause) = arrival.cause {
            assert!(matches!(
                events::event_at(&state, cause).unwrap().kind,
                EventKind::EntryLifePaid { seat: A, amount: 2 }
            ));
        }
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn simultaneous_entry_does_not_offer_the_same_life_twice() {
    let (catalog, mut state) = fixture(
        3,
        &[
            ("Breeding Pool", A, Zone::Hand),
            ("Breeding Pool", B, Zone::Hand),
        ],
    );
    let (first, first_move) = from_hand(&state, A, A);
    let (second, second_move) = from_hand(&state, B, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![first_move, second_move]).unwrap()
    else {
        panic!("there is enough life for one accepted payment");
    };
    assert_eq!(held.choice().object, first);
    let ZoneProgress::Complete(draft) =
        events::resume_zone_change(&state, &catalog, held, ZoneSelection::PayLife).unwrap()
    else {
        panic!("the second entry cannot reserve the same two life again");
    };
    assert_eq!(state.player(A).unwrap().life, 3);
    assert_eq!(state.object(first).unwrap().zone, Zone::Hand);
    assert_eq!(state.object(second).unwrap().zone, Zone::Hand);
    let events = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    assert_eq!(state.player(A).unwrap().life, 1);
    assert!(!state.object(events[0].object).unwrap().tapped);
    assert!(state.object(events[1].object).unwrap().tapped);
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn unaffordable_payment_and_other_players_land_do_not_offer_or_remove_tapped_entry() {
    for (name, life, extra, tapped) in [
        ("Breeding Pool", 1, ("Forest", A, Zone::Battlefield), true),
        (
            "Hinterland Harbor",
            40,
            ("Forest", B, Zone::Battlefield),
            true,
        ),
        (
            "Hinterland Harbor",
            40,
            ("Forest", A, Zone::Battlefield),
            false,
        ),
    ] {
        let (catalog, mut state) = fixture(life, &[(name, A, Zone::Hand), extra]);
        let (_, proposal) = from_hand(&state, A, A);
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("this entry outcome must be automatic");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.object(arrivals[0].object).unwrap().tapped, tapped);
        assert_eq!(state.player(A).unwrap().life, life);
    }
}

#[test]
#[ignore = "requires the exact approved M2.3 entry-choice pack"]
fn coldsteel_color_is_committed_to_the_new_incarnation_alongside_tapped_entry() {
    let (catalog, mut state) = fixture(40, &[("Coldsteel Heart", A, Zone::Hand)]);
    let (old, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("the entering player must choose a color");
    };
    assert!(
        matches!(held.choice().kind, ZoneChoiceKind::EntryColor { ref colors } if !colors.contains(&ManaColor::Colorless))
    );
    assert!(
        events::resume_zone_change(
            &state,
            &catalog,
            held.clone(),
            ZoneSelection::ChooseColor {
                color: ManaColor::Colorless
            }
        )
        .is_err()
    );
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseColor {
            color: ManaColor::Blue,
        },
    )
    .unwrap() else {
        panic!("color decision must conclude entry preparation");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    let current = arrivals[0].object;
    assert!(state.object(current).unwrap().tapped);
    assert_eq!(state.chosen_color(current), Some(ManaColor::Blue));
    assert_eq!(state.chosen_color(old), None);
    let left = ZoneProposal::for_object(&state, current, Zone::Graveyard, None).unwrap();
    let later = events::move_zone(&mut state, &catalog, left).unwrap();
    assert_eq!(state.chosen_color(later.object), None);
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

fn v6_pack_bytes(cards: Vec<serde_json::Value>) -> Vec<u8> {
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
                if let Some(kicker) = ability.get("costs").and_then(|c| c.get("kicker")) {
                    slots.push(json!({
                        "key": format!("{id}:cast-cost:kicker"),
                        "face_id": "front",
                        "source_line": Value::Null,
                        "representation": {
                            "kind": "cast_cost",
                            "ability": ability["id"].clone(),
                            "price": kicker.clone()
                        }
                    }));
                }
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
    serde_json::to_vec(&pack).unwrap()
}

fn build_v6_catalog(cards: Vec<serde_json::Value>) -> std::sync::Arc<Catalog> {
    std::sync::Arc::new(Catalog::from_json(&v6_pack_bytes(cards)).unwrap())
}

fn v6_land(
    id: &str,
    name: &str,
    subtypes: &[&str],
    bundle: [u32; 6],
    extra_abilities: Vec<serde_json::Value>,
) -> serde_json::Value {
    let pin = "1".repeat(64);
    let mut abilities = vec![serde_json::json!({
        "id": format!("{id}:mana:front:0"),
        "kind": {
            "kind": "activated",
            "activation": {
                "timing": "priority",
                "cost": {
                    "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                    "tap_source": true,
                    "sacrifice_source": false
                },
                "result": {
                    "kind": "mana",
                    "value": { "kind": "fixed_bundle", "value": bundle }
                }
            }
        },
        "targets": [],
        "instructions": []
    })];
    abilities.extend(extra_abilities);
    serde_json::json!({
        "id": id,
        "name": name,
        "card_types": ["land"],
        "legendary": false,
        "basic": subtypes.len() == 1 && matches!(subtypes[0], "plains" | "island" | "swamp" | "mountain" | "forest"),
        "token": false,
        "subtypes": subtypes,
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": null,
        "abilities": abilities,
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn v6_permanent(
    id: &str,
    name: &str,
    card_types: &[&str],
    subtypes: &[&str],
    power: Option<i32>,
    toughness: Option<i32>,
    generic: u16,
    kicker: Option<u16>,
    extra_abilities: Vec<serde_json::Value>,
) -> serde_json::Value {
    let pin = "1".repeat(64);
    let mut spell = serde_json::json!({
        "id": format!("{id}:spell:front"),
        "kind": { "kind": "spell" },
        "targets": [],
        "instructions": []
    });
    if let Some(kicker_generic) = kicker {
        spell["costs"] = serde_json::json!({
            "kicker": { "generic": kicker_generic, "colored": [0, 0, 0, 0, 0, 0] }
        });
    }
    let mut abilities = vec![spell];
    abilities.extend(extra_abilities);
    serde_json::json!({
        "id": id,
        "name": name,
        "card_types": card_types,
        "legendary": false,
        "basic": false,
        "token": false,
        "subtypes": subtypes,
        "power": power,
        "toughness": toughness,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": { "generic": generic, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": abilities,
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn v6_state(
    catalog: std::sync::Arc<Catalog>,
    life_a: i32,
    cards: &[(&str, SeatId, Zone)],
) -> State {
    let game = _np_rules_native::game::Game::from_checked_fixture(
        std::sync::Arc::clone(&catalog),
        Fixture {
            game_id: "v6-entry-choices".into(),
            seed: 29,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "A".into(),
                    life: life_a,
                },
                FixturePlayer {
                    label: "B".into(),
                    life: 40,
                },
            ],
            cards: cards
                .iter()
                .map(|&(def, owner, zone)| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap();
    game.snapshot().restore(&catalog).unwrap()
}

#[test]
fn v6_tapped_unless_life_paid_handles_pay_decline_unaffordable_and_tampered_actor() {
    use serde_json::json;

    let shock_id = "50000000-0000-4000-8000-000000000001";
    // Use the canonical basic-land-type intrinsic mana ability IDs required by v5+.
    let mut shock = v6_land(
        shock_id,
        "Shock Land",
        &["forest", "island"],
        [0, 1, 0, 0, 0, 0],
        vec![],
    );
    shock["abilities"] = json!([
        {
            "id": format!("{shock_id}:static:front:intrinsic-mana-forest"),
            "kind": {
                "kind": "activated",
                "activation": {
                    "timing": "priority",
                    "cost": {
                        "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                        "tap_source": true,
                        "sacrifice_source": false
                    },
                    "result": {
                        "kind": "mana",
                        "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] }
                    }
                }
            },
            "targets": [],
            "instructions": []
        },
        {
            "id": format!("{shock_id}:static:front:intrinsic-mana-island"),
            "kind": {
                "kind": "activated",
                "activation": {
                    "timing": "priority",
                    "cost": {
                        "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                        "tap_source": true,
                        "sacrifice_source": false
                    },
                    "result": {
                        "kind": "mana",
                        "value": { "kind": "fixed_bundle", "value": [0, 1, 0, 0, 0, 0] }
                    }
                }
            },
            "targets": [],
            "instructions": []
        },
        {
            "id": format!("{shock_id}:entry:front:shock"),
            "kind": {
                "kind": "entry",
                "rule": { "kind": "tapped_unless_life_paid", "amount": 2 }
            },
            "targets": [],
            "instructions": []
        }
    ]);
    let catalog = build_v6_catalog(vec![shock]);

    for pay in [false, true] {
        let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(shock_id, B, Zone::Hand)]);
        let (old, proposal) = from_hand(&state, B, A);
        let ZoneProgress::Awaiting(held) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("affordable shock entry must pause");
        };
        assert_eq!(held.choice().actor, A);
        assert_eq!(held.choice().object, old);
        assert_eq!(
            held.choice().kind,
            ZoneChoiceKind::EntryPayLife { amount: 2 }
        );

        let mut forged = serde_json::to_value(&held).unwrap();
        forged["choice"]["actor"] = serde_json::to_value(B).unwrap();
        let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
        assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());

        let answer = if pay {
            ZoneSelection::PayLife
        } else {
            ZoneSelection::EnterTapped
        };
        let ZoneProgress::Complete(draft) =
            events::resume_zone_change(&state, &catalog, held, answer).unwrap()
        else {
            panic!("answering shock entry must complete preparation");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        let arrived = state.object(arrivals[0].object).unwrap();
        assert_eq!((arrived.controller, arrived.tapped), (A, !pay));
        assert_eq!(state.player(A).unwrap().life, if pay { 38 } else { 40 });
        assert_eq!(state.player(B).unwrap().life, 40);
        let arrival = events::event_at(&state, arrivals[0].event).unwrap();
        assert_eq!(arrival.cause.is_some(), pay);
        if let Some(cause) = arrival.cause {
            assert!(matches!(
                events::event_at(&state, cause).unwrap().kind,
                EventKind::EntryLifePaid { seat: A, amount: 2 }
            ));
        }
    }

    // Unaffordable life enters tapped automatically without prompting.
    let mut low_life = v6_state(std::sync::Arc::clone(&catalog), 1, &[(shock_id, A, Zone::Hand)]);
    let (_, proposal) = from_hand(&low_life, A, A);
    let ZoneProgress::Complete(draft) =
        events::prepare_zone_change(&low_life, &catalog, vec![proposal]).unwrap()
    else {
        panic!("unaffordable shock land must enter tapped automatically");
    };
    let arrivals = events::commit_zone_change(&mut low_life, &catalog, draft).unwrap();
    assert!(low_life.object(arrivals[0].object).unwrap().tapped);
    assert_eq!(low_life.player(A).unwrap().life, 1);
}

#[test]
fn v6_tapped_unless_controlled_basic_type_checks_controller_lands_only() {
    use serde_json::json;

    let check_id = "50000000-0000-4000-8000-000000000002";
    let forest_id = "50000000-0000-4000-8000-000000000003";
    let catalog = build_v6_catalog(vec![
        v6_land(
            check_id,
            "Check Land",
            &[],
            [0, 1, 0, 0, 0, 0],
            vec![json!({
                "id": format!("{check_id}:entry:front:check"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "tapped_unless_controlled_basic_type",
                        "basic_land_types": ["forest", "island"]
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_land(forest_id, "Forest", &["forest"], [0, 0, 0, 0, 1, 0], vec![]),
    ]);

    for (extra, expected_tapped) in [
        (None, true),
        (Some((forest_id, B, Zone::Battlefield)), true),
        (Some((forest_id, A, Zone::Battlefield)), false),
    ] {
        let mut cards = vec![(check_id, A, Zone::Hand)];
        if let Some(row) = extra {
            cards.push(row);
        }
        let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &cards);
        let (_, proposal) = from_hand(&state, A, A);
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("check land outcome must be automatic");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.object(arrivals[0].object).unwrap().tapped, expected_tapped);
    }
}

#[test]
fn v6_choose_color_commits_valid_color_rejects_colorless_and_clears_on_exit() {
    use serde_json::json;

    let rock_id = "50000000-0000-4000-8000-000000000004";
    let catalog = build_v6_catalog(vec![v6_permanent(
        rock_id,
        "Color Rock",
        &["artifact"],
        &[],
        None,
        None,
        2,
        None,
        vec![
            json!({
                "id": format!("{rock_id}:entry:front:tapped"),
                "kind": { "kind": "entry", "rule": { "kind": "tapped" } },
                "targets": [],
                "instructions": []
            }),
            json!({
                "id": format!("{rock_id}:entry:front:color"),
                "kind": { "kind": "entry", "rule": { "kind": "choose_color" } },
                "targets": [],
                "instructions": []
            }),
        ],
    )]);

    let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(rock_id, A, Zone::Hand)]);
    let (old, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("choose_color must pause for color selection");
    };
    assert!(
        matches!(held.choice().kind, ZoneChoiceKind::EntryColor { ref colors } if !colors.contains(&ManaColor::Colorless))
    );
    assert!(
        events::resume_zone_change(
            &state,
            &catalog,
            held.clone(),
            ZoneSelection::ChooseColor {
                color: ManaColor::Colorless
            },
        )
        .is_err()
    );
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseColor {
            color: ManaColor::Blue,
        },
    )
    .unwrap() else {
        panic!("valid color must finish entry preparation");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    let current = arrivals[0].object;
    assert!(state.object(current).unwrap().tapped);
    assert_eq!(state.chosen_color(current), Some(ManaColor::Blue));
    assert_eq!(state.chosen_color(old), None);

    let leave = ZoneProposal::for_object(&state, current, Zone::Graveyard, None).unwrap();
    let departed = events::move_zone(&mut state, &catalog, leave).unwrap();
    assert_eq!(state.chosen_color(departed.object), None);
}

#[test]
fn v6_plus_one_counters_entry_places_counters_and_emits_receipt() {
    use serde_json::json;

    let id = "50000000-0000-4000-8000-000000000005";
    let catalog = build_v6_catalog(vec![v6_permanent(
        id,
        "Counter Creature",
        &["creature"],
        &[],
        Some(0),
        Some(0),
        2,
        None,
        vec![json!({
            "id": format!("{id}:entry:front:counters"),
            "kind": { "kind": "entry", "rule": { "kind": "plus_one_counters", "amount": 3 } },
            "targets": [],
            "instructions": []
        })],
    )]);

    let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(id, A, Zone::Hand)]);
    let (_, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Complete(draft) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("plus_one_counters must apply automatically");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    let arrived = arrivals[0].object;
    assert!(state.has_plus_one_counter(arrived));
    assert_eq!(state.counter_count(arrived, "+1/+1").unwrap(), 3);
    assert!(events::journal(&state).iter().any(|row| matches!(
        &row.kind,
        EventKind::CounterPlaced { subject, counter, amount: 3, .. }
            if *subject == arrived && counter == "+1/+1"
    )));
}

#[test]
fn v6_intrinsic_counter_handles_planeswalker_battle_and_saga_and_rejects_mismatch() {
    use serde_json::json;

    let pw_id = "50000000-0000-4000-8000-000000000006";
    let battle_id = "50000000-0000-4000-8000-000000000007";
    let saga_id = "50000000-0000-4000-8000-000000000008";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            pw_id,
            "Test Planeswalker",
            &["planeswalker"],
            &[],
            None,
            None,
            3,
            None,
            vec![json!({
                "id": format!("{pw_id}:entry:front:loyalty"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "intrinsic_counter",
                        "counter": "loyalty",
                        "amount": 4,
                        "required_type": "planeswalker"
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_permanent(
            battle_id,
            "Test Battle",
            &["battle"],
            &[],
            None,
            None,
            3,
            None,
            vec![json!({
                "id": format!("{battle_id}:entry:front:defense"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "intrinsic_counter",
                        "counter": "defense",
                        "amount": 5,
                        "required_type": "battle"
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_permanent(
            saga_id,
            "Test Saga",
            &["enchantment"],
            &["saga"],
            None,
            None,
            2,
            None,
            vec![json!({
                "id": format!("{saga_id}:entry:front:lore"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "intrinsic_counter",
                        "counter": "lore",
                        "amount": 1,
                        "required_type": "saga"
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
    ]);

    for (card_id, counter_name, expected) in [
        (pw_id, "loyalty", 4),
        (battle_id, "defense", 5),
        (saga_id, "lore", 1),
    ] {
        let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(card_id, A, Zone::Hand)]);
        let (_, proposal) = from_hand(&state, A, A);
        let arrived = events::move_zone(&mut state, &catalog, proposal).unwrap().object;
        assert_eq!(state.counter_count(arrived, counter_name).unwrap(), expected);
        assert!(events::journal(&state).iter().any(|row| matches!(
            &row.kind,
            EventKind::CounterPlaced { subject, counter, amount, .. }
                if *subject == arrived && counter == counter_name && *amount == expected
        )));
    }

    let bad_id = "50000000-0000-4000-8000-000000000009";
    let bad_bytes = v6_pack_bytes(vec![v6_permanent(
        bad_id,
        "Mismatched Battle",
        &["battle"],
        &[],
        None,
        None,
        3,
        None,
        vec![json!({
            "id": format!("{bad_id}:entry:front:bad"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "intrinsic_counter",
                    "counter": "loyalty",
                    "amount": 3,
                    "required_type": "planeswalker"
                }
            },
            "targets": [],
            "instructions": []
        })],
    )]);
    assert!(Catalog::from_json(&bad_bytes).is_err());
}

#[test]
fn v6_if_kicked_counters_casts_with_and_without_kicker_and_validates_bounds() {
    use _np_rules_native::game::Game;
    use _np_rules_native::game::artifacts::cost::KickerEntryCounterSpec;
    use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Viewer};
    use serde_json::json;

    assert!(
        KickerEntryCounterSpec {
            counter_amount: 0,
            keyword: None,
        }
        .validate()
        .is_err()
    );

    let kicker_id = "50000000-0000-4000-8000-000000000010";
    let forest_id = "50000000-0000-4000-8000-000000000011";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            kicker_id,
            "Kicker Flyer",
            &["creature"],
            &[],
            Some(2),
            Some(2),
            1,
            Some(2),
            vec![json!({
                "id": format!("{kicker_id}:entry:front:kicked"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "if_kicked_counters",
                        "spec": { "counter_amount": 2, "keyword": "flying" }
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_land(forest_id, "Forest", &["forest"], [0, 0, 0, 0, 1, 0], vec![]),
    ]);

    for kick in [false, true] {
        let mut game = Game::from_checked_fixture(
            std::sync::Arc::clone(&catalog),
            Fixture {
                game_id: "v6-kicker-entry".into(),
                seed: 71,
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
                cards: vec![
                    FixtureCard {
                        definition: kicker_id.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: forest_id.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: forest_id.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: forest_id.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let lands: Vec<_> = game
            .snapshot()
            .state()
            .battlefield()
            .filter(|card| card.definition == forest_id)
            .map(|card| card.reference())
            .collect();
        for land in lands.into_iter().take(if kick { 3 } else { 1 }) {
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision
                .offers
                .iter()
                .find(|offer| matches!(offer.action, Action::Activate { source, .. } if source == land))
                .unwrap();
            game.submit(&Command {
                pilot: A,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                selection: Selection::default(),
            })
            .unwrap();
        }
        let spell = game
            .snapshot()
            .state()
            .card(game.snapshot().state().objects_in(A, Zone::Hand)[0])
            .unwrap()
            .reference();
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { source, .. } if source == spell))
            .unwrap();
        let selection = if kick {
            Selection {
                choices: vec![ChoiceInput {
                    slot: "kicker".into(),
                    values: vec![ChoiceValue::Option { id: "pay".into() }],
                }],
            }
        } else {
            Selection::default()
        };
        game.submit(&Command {
            pilot: A,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection,
        })
        .unwrap();
        for _ in 0..2 {
            let actor = game.decision_owner().unwrap();
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let pass = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Pass)
                .unwrap();
            game.submit(&Command {
                pilot: actor,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: pass.id,
                selection: Selection::default(),
            })
            .unwrap();
        }
        let snapshot = game.snapshot();
        let arrived = snapshot
            .state()
            .battlefield()
            .find(|card| card.definition == kicker_id)
            .unwrap()
            .reference();
        assert_eq!(
            snapshot.state().counter_count(arrived, "+1/+1").unwrap(),
            if kick { 2 } else { 0 }
        );
        assert_eq!(
            snapshot.state().counter_count(arrived, "flying").unwrap(),
            if kick { 1 } else { 0 }
        );
    }
}

#[test]
fn v6_dynamic_counters_public_query_scales_with_coefficient_and_offset() {
    use _np_rules_native::game::artifacts::entry::compute_dynamic_entry_amount;
    use serde_json::json;

    assert_eq!(compute_dynamic_entry_amount(2, 2, 1).unwrap(), 5);
    assert!(compute_dynamic_entry_amount(-1, 2, 1).is_err());
    assert!(compute_dynamic_entry_amount(i64::from(u32::MAX), 2, 1).is_err());

    let dyn_id = "50000000-0000-4000-8000-000000000012";
    let bear_id = "50000000-0000-4000-8000-000000000013";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            dyn_id,
            "Dynamic Counter Creature",
            &["creature"],
            &[],
            Some(0),
            Some(0),
            3,
            None,
            vec![json!({
                "id": format!("{dyn_id}:entry:front:dyn"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "dynamic_counters",
                        "counter": "plus_one_plus_one",
                        "amount": {
                            "public_query": {
                                "quantity": {
                                    "domain": "battlefield",
                                    "predicate": {
                                        "zones": ["battlefield"],
                                        "controller": "context_controller",
                                        "types_all": ["creature"],
                                        "types_any": []
                                    },
                                    "reduction": "count"
                                },
                                "read": "current"
                            }
                        },
                        "coefficient": 2,
                        "offset": 1
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_permanent(bear_id, "Grizzly Bears", &["creature"], &[], Some(2), Some(2), 2, None, vec![]),
    ]);

    let mut state = v6_state(
        std::sync::Arc::clone(&catalog),
        40,
        &[
            (dyn_id, A, Zone::Hand),
            (bear_id, A, Zone::Battlefield),
            (bear_id, A, Zone::Battlefield),
            (bear_id, B, Zone::Battlefield),
        ],
    );
    let (_, proposal) = from_hand(&state, A, A);
    let arrived = events::move_zone(&mut state, &catalog, proposal).unwrap().object;
    // 2 controlled creatures * 2 + 1 = 5 (opponent's creature excluded).
    assert_eq!(state.counter_count(arrived, "+1/+1").unwrap(), 5);
}

#[test]
fn v6_opponent_discard_to_battlefield_fails_closed_without_valid_discard_origin() {
    use serde_json::json;

    let id = "50000000-0000-4000-8000-000000000014";
    let catalog = build_v6_catalog(vec![v6_permanent(
        id,
        "Discard Reentrant",
        &["creature"],
        &[],
        Some(1),
        Some(1),
        3,
        None,
        vec![json!({
            "id": format!("{id}:entry:front:discard"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "opponent_discard_to_battlefield",
                    "entry_counters": 2
                }
            },
            "targets": [],
            "instructions": []
        })],
    )]);

    let state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(id, A, Zone::Hand)]);
    let (card, proposal) = from_hand(&state, A, A);
    assert!(matches!(
        events::prepare_zone_change(&state, &catalog, vec![proposal]),
        Err(events::EventError::Unsupported(_))
    ));
    let invalid = ZoneProposal {
        object: card,
        origin: Zone::Hand,
        owner: A,
        destination: Zone::Battlefield,
        controller: Some(A),
        discard_actor: Some(A),
    };
    assert!(matches!(
        events::prepare_zone_change(&state, &catalog, vec![invalid]),
        Err(events::EventError::Invalid(_))
    ));
}

#[test]
fn v6_madness_discard_validation_fails_closed_and_discard_actor_tracks_opponent() {
    use _np_rules_native::game::artifacts::ManaCost;
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use serde_json::json;

    let rule = EntryRule::MadnessDiscard {
        mana: ManaCost {
            generic: 1,
            colored: [0, 0, 1, 0, 0, 0],
        },
    };
    assert!(rule.validate().is_ok());
    let zero_rule = EntryRule::MadnessDiscard {
        mana: ManaCost {
            generic: 0,
            colored: [0; 6],
        },
    };
    assert!(zero_rule.validate().is_ok());

    let madness_id = "50000000-0000-4000-8000-000000000015";
    let madness_bytes = v6_pack_bytes(vec![v6_permanent(
        madness_id,
        "Madness Card",
        &["creature"],
        &[],
        Some(2),
        Some(2),
        3,
        None,
        vec![json!({
            "id": format!("{madness_id}:entry:front:madness"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "madness_discard",
                    "mana": { "generic": 1, "colored": [0, 0, 1, 0, 0, 0] }
                }
            },
            "targets": [],
            "instructions": []
        })],
    )]);
    assert!(Catalog::from_json(&madness_bytes).is_ok());

    let plain_id = "50000000-0000-4000-8000-000000000016";
    let catalog = build_v6_catalog(vec![v6_permanent(
        plain_id,
        "Plain Card",
        &["creature"],
        &[],
        Some(2),
        Some(2),
        2,
        None,
        vec![],
    )]);
    let state = v6_state(catalog, 40, &[(plain_id, A, Zone::Hand)]);
    let card = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
    let gy_base = ZoneProposal::for_object(&state, card, Zone::Graveyard, None).unwrap();
    assert!(!gy_base.is_opponent_discard());
    assert!(!gy_base.with_discard_actor(A).unwrap().is_opponent_discard());
    assert!(gy_base.with_discard_actor(B).unwrap().is_opponent_discard());
    let bf_base = ZoneProposal::for_object(&state, card, Zone::Battlefield, Some(A)).unwrap();
    assert!(bf_base.with_discard_actor(B).is_err());
}

#[test]
fn v6_sweep2_choose_siege_mode_and_madness_discard_axis_and_validation() {
    use _np_rules_native::game::artifacts::ManaCost;
    use _np_rules_native::game::artifacts::entry::{EntryAxis, EntryRule};
    use _np_rules_native::game::state::SiegeMode;
    use _np_rules_native::game::wire::ErrorCode;

    let siege = EntryRule::ChooseSiegeMode;
    assert!(siege.requires_v6());
    assert!(!siege.is_fail_closed_unimplemented());
    assert!(siege.is_designation_choice());
    assert_eq!(siege.stacking_axis(), EntryAxis::SiegeMode);
    assert!(siege.validate().is_ok());
    assert_eq!(
        serde_json::from_value::<EntryRule>(serde_json::to_value(&siege).unwrap()).unwrap(),
        siege
    );

    let siege_id = "50000000-0000-4000-8000-000000000017";
    let battle_non_siege_id = "50000000-0000-4000-8000-000000000018";
    let creature_id = "50000000-0000-4000-8000-000000000019";
    let battle_entry = |id: &str| {
        vec![serde_json::json!({
            "id": format!("{id}:entry:front:defense"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "intrinsic_counter",
                    "counter": "defense",
                    "amount": 5,
                    "required_type": "battle"
                }
            },
            "targets": [],
            "instructions": []
        })]
    };
    let siege_catalog = build_v6_catalog(vec![
        v6_permanent(
            siege_id,
            "Siege Card",
            &["battle"],
            &["siege"],
            None,
            None,
            3,
            None,
            battle_entry(siege_id),
        ),
        v6_permanent(
            battle_non_siege_id,
            "Plain Battle",
            &["battle"],
            &[],
            None,
            None,
            3,
            None,
            battle_entry(battle_non_siege_id),
        ),
        v6_permanent(
            creature_id,
            "Plain Creature",
            &["creature"],
            &[],
            Some(2),
            Some(2),
            2,
            None,
            vec![],
        ),
    ]);
    let siege_def = siege_catalog.cards().find(|card| card.id == siege_id).unwrap();
    let battle_non_siege_def = siege_catalog
        .cards()
        .find(|card| card.id == battle_non_siege_id)
        .unwrap();
    let creature_def = siege_catalog.cards().find(|card| card.id == creature_id).unwrap();
    assert!(siege.validate_for_definition(siege_def).is_ok());
    assert_eq!(
        siege.validate_for_definition(battle_non_siege_def).unwrap_err().code,
        ErrorCode::InvalidArtifact
    );
    assert_eq!(
        siege.validate_for_definition(creature_def).unwrap_err().code,
        ErrorCode::InvalidArtifact
    );

    assert_eq!(
        serde_json::from_value::<SiegeMode>(serde_json::to_value(SiegeMode::Khans).unwrap())
            .unwrap(),
        SiegeMode::Khans
    );
    assert_eq!(
        serde_json::from_value::<SiegeMode>(serde_json::to_value(SiegeMode::Dragons).unwrap())
            .unwrap(),
        SiegeMode::Dragons
    );

    let r_cost = ManaCost {
        generic: 0,
        colored: [0, 0, 0, 1, 0, 0],
    };
    let zero = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let madness = EntryRule::MadnessDiscard { mana: r_cost };
    assert!(madness.requires_v6());
    assert!(!madness.is_fail_closed_unimplemented());
    assert!(madness.is_discard_replacement());
    assert_eq!(madness.stacking_axis(), EntryAxis::ZoneDestination);
    assert_eq!(madness.madness_mana_cost(), Some(r_cost));
    assert!(madness.validate().is_ok());
    assert!(EntryRule::MadnessDiscard { mana: zero }.validate().is_ok());
    assert!(EntryRule::validate_madness_mana_match(r_cost, r_cost).is_ok());
    assert!(EntryRule::validate_madness_mana_match(zero, zero).is_ok());
    assert!(EntryRule::validate_madness_mana_match(r_cost, zero).is_err());
}

const C: SeatId = SeatId(2);

fn v6_state_players(
    catalog: std::sync::Arc<Catalog>,
    players: &[(&str, i32)],
    cards: &[(&str, SeatId, Zone)],
) -> State {
    let game = _np_rules_native::game::Game::from_checked_fixture(
        std::sync::Arc::clone(&catalog),
        Fixture {
            game_id: "v6-entry-choices".into(),
            seed: 29,
            first_player: A,
            config: GameConfig::default(),
            players: players
                .iter()
                .map(|&(label, life)| FixturePlayer {
                    label: label.into(),
                    life,
                })
                .collect(),
            cards: cards
                .iter()
                .map(|&(def, owner, zone)| FixtureCard {
                    definition: def.into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        },
    )
    .unwrap();
    game.snapshot().restore(&catalog).unwrap()
}

fn v6_round_trip(state: &State, catalog: &Catalog) -> State {
    let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
    serde_json::from_slice::<Snapshot>(&bytes)
        .unwrap()
        .restore(catalog)
        .unwrap()
}

fn find_in_hand(state: &State, owner: SeatId, definition: &str) -> ObjectRef {
    state
        .objects_in(owner, Zone::Hand)
        .iter()
        .copied()
        .find_map(|id| {
            let card = state.card(id)?;
            (card.definition == definition).then_some(card.reference())
        })
        .unwrap()
}

#[test]
fn v6_choose_siege_mode_prompts_round_trips_validates_and_clears_on_exit() {
    use _np_rules_native::game::state::SiegeMode;
    use serde_json::json;

    let siege_id = "50000000-0000-4000-8000-000000000101";
    let plain_battle_id = "50000000-0000-4000-8000-000000000102";
    let battle_defense = |id: &str| {
        json!({
            "id": format!("{id}:entry:front:defense"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "intrinsic_counter",
                    "counter": "defense",
                    "amount": 5,
                    "required_type": "battle"
                }
            },
            "targets": [],
            "instructions": []
        })
    };
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            siege_id,
            "Choice Siege",
            &["battle"],
            &["siege"],
            None,
            None,
            3,
            None,
            vec![
                battle_defense(siege_id),
                json!({
                    "id": format!("{siege_id}:entry:front:mode"),
                    "kind": { "kind": "entry", "rule": { "kind": "choose_siege_mode" } },
                    "targets": [],
                    "instructions": []
                }),
            ],
        ),
        v6_permanent(
            plain_battle_id,
            "Invalid Non-Siege Battle",
            &["battle"],
            &[],
            None,
            None,
            3,
            None,
            vec![
                battle_defense(plain_battle_id),
                json!({
                    "id": format!("{plain_battle_id}:entry:front:mode"),
                    "kind": { "kind": "entry", "rule": { "kind": "choose_siege_mode" } },
                    "targets": [],
                    "instructions": []
                }),
            ],
        ),
    ]);

    for mode in [SiegeMode::Khans, SiegeMode::Dragons] {
        let mut state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(siege_id, A, Zone::Hand)]);
        let (old, proposal) = from_hand(&state, A, A);
        let ZoneProgress::Awaiting(held) =
            events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("choose_siege_mode must pause for mode selection");
        };
        assert_eq!(held.choice().actor, A);
        assert_eq!(held.choice().object, old);
        assert_eq!(held.choice().kind, ZoneChoiceKind::EntrySiegeMode);
        assert!(
            events::resume_zone_change(&state, &catalog, held.clone(), ZoneSelection::EnterTapped)
                .is_err()
        );

        let serialized = serde_json::to_vec(&held).unwrap();
        state = v6_round_trip(&state, &catalog);
        let mut forged = serde_json::to_value(&held).unwrap();
        forged["choice"]["actor"] = serde_json::to_value(B).unwrap();
        let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
        assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());

        let held: ZoneContinuation = serde_json::from_slice(&serialized).unwrap();
        let ZoneProgress::Complete(draft) = events::resume_zone_change(
            &state,
            &catalog,
            held,
            ZoneSelection::ChooseSiegeMode { mode },
        )
        .unwrap() else {
            panic!("valid Siege mode must complete entry preparation");
        };
        let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
        let arrived = arrivals[0].object;
        assert_eq!(state.chosen_siege_mode(arrived), Some(mode));
        assert_eq!(state.chosen_siege_mode(old), None);
        assert!(state.has_entry_designation(arrived));
        assert_eq!(state.counter_count(arrived, "defense").unwrap(), 5);
        assert_eq!(state.object(arrived).unwrap().battle_protector, Some(B));

        state = v6_round_trip(&state, &catalog);
        assert_eq!(state.chosen_siege_mode(arrived), Some(mode));

        let leave = ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
        let departed = events::move_zone(&mut state, &catalog, leave).unwrap();
        assert_eq!(state.chosen_siege_mode(departed.object), None);
    }

    let invalid = v6_state(
        std::sync::Arc::clone(&catalog),
        40,
        &[(plain_battle_id, A, Zone::Hand)],
    );
    let (_, bad_proposal) = from_hand(&invalid, A, A);
    assert!(events::prepare_zone_change(&invalid, &catalog, vec![bad_proposal]).is_err());
}

#[test]
fn v6_choose_creature_type_enforces_options_trims_persists_and_clears_on_exit() {
    use serde_json::json;

    let restricted_id = "50000000-0000-4000-8000-000000000103";
    let free_id = "50000000-0000-4000-8000-000000000104";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            restricted_id,
            "Restricted Type Permanent",
            &["artifact"],
            &[],
            None,
            None,
            2,
            None,
            vec![json!({
                "id": format!("{restricted_id}:entry:front:type"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "choose_creature_type",
                        "options": ["elf", "goblin"]
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_permanent(
            free_id,
            "Free Type Permanent",
            &["enchantment"],
            &[],
            None,
            None,
            2,
            None,
            vec![json!({
                "id": format!("{free_id}:entry:front:type"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "choose_creature_type",
                        "options": []
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
    ]);

    let mut state = v6_state(
        std::sync::Arc::clone(&catalog),
        40,
        &[(restricted_id, A, Zone::Hand)],
    );
    let (old, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("choose_creature_type must pause for selection");
    };
    assert_eq!(
        held.choice().kind,
        ZoneChoiceKind::EntryCreatureType {
            options: vec!["elf".into(), "goblin".into()]
        }
    );
    for invalid in ["   ", "el\nf", "wizard"] {
        assert!(
            events::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseCreatureType {
                    creature_type: invalid.into()
                },
            )
            .is_err()
        );
    }
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseCreatureType {
            creature_type: " Elf ".into(),
        },
    )
    .unwrap() else {
        panic!("valid restricted creature type must complete entry");
    };
    let arrived = events::commit_zone_change(&mut state, &catalog, draft).unwrap()[0].object;
    assert_eq!(state.chosen_creature_type(arrived), Some("Elf"));
    assert_eq!(state.chosen_creature_type(old), None);
    assert!(state.has_entry_designation(arrived));

    state = v6_round_trip(&state, &catalog);
    assert_eq!(state.chosen_creature_type(arrived), Some("Elf"));

    let leave = ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
    let departed = events::move_zone(&mut state, &catalog, leave).unwrap();
    assert_eq!(state.chosen_creature_type(departed.object), None);

    let mut free_state = v6_state(std::sync::Arc::clone(&catalog), 40, &[(free_id, A, Zone::Hand)]);
    let (_, free_proposal) = from_hand(&free_state, A, A);
    let ZoneProgress::Awaiting(free_held) =
        events::prepare_zone_change(&free_state, &catalog, vec![free_proposal]).unwrap()
    else {
        panic!("unrestricted choose_creature_type must pause for selection");
    };
    let ZoneProgress::Complete(free_draft) = events::resume_zone_change(
        &free_state,
        &catalog,
        free_held,
        ZoneSelection::ChooseCreatureType {
            creature_type: " Wizard ".into(),
        },
    )
    .unwrap() else {
        panic!("valid unrestricted creature type must complete entry");
    };
    let free_arrived = events::commit_zone_change(&mut free_state, &catalog, free_draft).unwrap()[0].object;
    free_state = v6_round_trip(&free_state, &catalog);
    assert_eq!(free_state.chosen_creature_type(free_arrived), Some("Wizard"));
}

#[test]
fn v6_choose_player_and_opponent_round_trip_and_survive_elimination() {
    use serde_json::json;

    let player_id = "50000000-0000-4000-8000-000000000105";
    let opponent_id = "50000000-0000-4000-8000-000000000106";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            player_id,
            "Player Choice Permanent",
            &["artifact"],
            &[],
            None,
            None,
            2,
            None,
            vec![json!({
                "id": format!("{player_id}:entry:front:player"),
                "kind": { "kind": "entry", "rule": { "kind": "choose_player", "count": 1 } },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_permanent(
            opponent_id,
            "Opponent Choice Permanent",
            &["artifact"],
            &[],
            None,
            None,
            2,
            None,
            vec![json!({
                "id": format!("{opponent_id}:entry:front:opponent"),
                "kind": { "kind": "entry", "rule": { "kind": "choose_opponent" } },
                "targets": [],
                "instructions": []
            })],
        ),
    ]);

    let players = [("A", 40), ("B", 40), ("C", 40)];

    // ChoosePlayer round-trip + elimination safety
    let mut state = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[(player_id, A, Zone::Hand)],
    );
    let (old, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("choose_player must pause for seat selection");
    };
    assert_eq!(
        held.choice().kind,
        ZoneChoiceKind::EntryPlayer {
            candidates: vec![A, B, C]
        }
    );
    assert!(
        events::resume_zone_change(
            &state,
            &catalog,
            held.clone(),
            ZoneSelection::ChoosePlayer { seat: SeatId(9) },
        )
        .is_err()
    );
    let serialized = serde_json::to_vec(&held).unwrap();
    state = v6_round_trip(&state, &catalog);
    let held: ZoneContinuation = serde_json::from_slice(&serialized).unwrap();
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChoosePlayer { seat: C },
    )
    .unwrap() else {
        panic!("valid chosen player must complete entry");
    };
    let arrived = events::commit_zone_change(&mut state, &catalog, draft).unwrap()[0].object;
    assert_eq!(state.chosen_player(arrived), Some(C));
    assert_eq!(state.chosen_player(old), None);

    let mut snap = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
    snap["state"]["players"][usize::from(C.0)]["in_game"] = json!(false);
    let after_elim = serde_json::from_value::<Snapshot>(snap)
        .unwrap()
        .restore(&catalog)
        .unwrap();
    assert!(!after_elim.player(C).unwrap().in_game);
    assert_eq!(after_elim.chosen_player(arrived), Some(C));

    let leave = ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
    let departed = events::move_zone(&mut state, &catalog, leave).unwrap();
    assert_eq!(state.chosen_player(departed.object), None);

    // ChooseOpponent round-trip + elimination safety
    let mut opp_state = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[(opponent_id, A, Zone::Hand)],
    );
    let (opp_old, opp_proposal) = from_hand(&opp_state, A, A);
    let ZoneProgress::Awaiting(opp_held) =
        events::prepare_zone_change(&opp_state, &catalog, vec![opp_proposal]).unwrap()
    else {
        panic!("choose_opponent must pause for opponent selection");
    };
    assert_eq!(
        opp_held.choice().kind,
        ZoneChoiceKind::EntryOpponent {
            candidates: vec![B, C]
        }
    );
    assert!(
        events::resume_zone_change(
            &opp_state,
            &catalog,
            opp_held.clone(),
            ZoneSelection::ChooseOpponent { seat: A },
        )
        .is_err()
    );
    let opp_serialized = serde_json::to_vec(&opp_held).unwrap();
    opp_state = v6_round_trip(&opp_state, &catalog);
    let opp_held: ZoneContinuation = serde_json::from_slice(&opp_serialized).unwrap();
    let ZoneProgress::Complete(opp_draft) = events::resume_zone_change(
        &opp_state,
        &catalog,
        opp_held,
        ZoneSelection::ChooseOpponent { seat: B },
    )
    .unwrap() else {
        panic!("valid chosen opponent must complete entry");
    };
    let opp_arrived = events::commit_zone_change(&mut opp_state, &catalog, opp_draft).unwrap()[0].object;
    assert_eq!(opp_state.chosen_opponent(opp_arrived), Some(B));
    assert_eq!(opp_state.chosen_opponent(opp_old), None);

    let mut opp_snap = serde_json::to_value(opp_state.snapshot(catalog.fingerprint())).unwrap();
    opp_snap["state"]["players"][usize::from(B.0)]["in_game"] = json!(false);
    let opp_after_elim = serde_json::from_value::<Snapshot>(opp_snap)
        .unwrap()
        .restore(&catalog)
        .unwrap();
    assert!(!opp_after_elim.player(B).unwrap().in_game);
    assert_eq!(opp_after_elim.chosen_opponent(opp_arrived), Some(B));
}

#[test]
fn v6_reveal_from_hand_entry_choice_controls_tap_and_opponent_privacy() {
    use _np_rules_native::game::view;
    use _np_rules_native::game::wire::Viewer;
    use serde_json::json;

    let reveal_land_id = "50000000-0000-4000-8000-000000000107";
    let island_id = "50000000-0000-4000-8000-000000000108";
    let forest_id = "50000000-0000-4000-8000-000000000109";
    let catalog = build_v6_catalog(vec![
        v6_land(
            reveal_land_id,
            "Reveal Land",
            &[],
            [0, 1, 0, 0, 0, 0],
            vec![json!({
                "id": format!("{reveal_land_id}:entry:front:reveal"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "tapped_unless_reveal_from_hand",
                        "subtypes_any": ["island"],
                        "unless_controls_subtype": false
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_land(island_id, "Island", &["island"], [0, 1, 0, 0, 0, 0], vec![]),
        v6_land(forest_id, "Forest", &["forest"], [0, 0, 0, 0, 1, 0], vec![]),
    ]);
    let players = [("A", 40), ("B", 40), ("C", 40)];

    // Reveal matching Island -> enters untapped, only Island is disclosed to opponents.
    let mut state = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[
            (reveal_land_id, A, Zone::Hand),
            (island_id, A, Zone::Hand),
            (forest_id, A, Zone::Hand),
        ],
    );
    let land = find_in_hand(&state, A, reveal_land_id);
    let island = find_in_hand(&state, A, island_id);
    let forest = find_in_hand(&state, A, forest_id);
    let proposal = ZoneProposal::for_object(&state, land, Zone::Battlefield, Some(A)).unwrap();
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("reveal-from-hand land must offer the matching Island");
    };
    assert_eq!(held.choice().actor, A);
    assert_eq!(
        held.choice().kind,
        ZoneChoiceKind::RevealFromHand {
            candidates: vec![island]
        }
    );
    assert!(
        events::resume_zone_change(
            &state,
            &catalog,
            held.clone(),
            ZoneSelection::RevealFromHand {
                object: Some(forest)
            },
        )
        .is_err()
    );
    let serialized = serde_json::to_vec(&held).unwrap();
    state = v6_round_trip(&state, &catalog);
    let mut forged = serde_json::to_value(&held).unwrap();
    forged["choice"]["actor"] = serde_json::to_value(B).unwrap();
    let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
    assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());

    let held: ZoneContinuation = serde_json::from_slice(&serialized).unwrap();
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::RevealFromHand {
            object: Some(island),
        },
    )
    .unwrap() else {
        panic!("revealing the matching Island must complete entry");
    };
    let arrived = events::commit_zone_change(&mut state, &catalog, draft).unwrap()[0].object;
    assert!(!state.object(arrived).unwrap().tapped);
    let revealed_to = &state.object(island).unwrap().revealed_to;
    assert!(revealed_to.contains(&B) && revealed_to.contains(&C));
    assert!(!revealed_to.contains(&A));
    assert!(state.object(forest).unwrap().revealed_to.is_empty());

    let owner_view = view::observe(&catalog, &state, Viewer::Seat(A), None).unwrap();
    assert_eq!(owner_view.players[0].hand.len(), 2);
    for opponent in [B, C] {
        let obs = view::observe(&catalog, &state, Viewer::Seat(opponent), None).unwrap();
        let hand_a = &obs.players[0];
        assert_eq!(hand_a.hand_count, 2);
        assert_eq!(hand_a.hand.len(), 1);
        assert_eq!(hand_a.hand[0].reference, island);
    }
    let spectator_view = view::observe(&catalog, &state, Viewer::Spectator, None).unwrap();
    assert_eq!(spectator_view.players[0].hand_count, 2);
    assert!(spectator_view.players[0].hand.is_empty());

    let to_library = ZoneProposal::for_object(&state, island, Zone::Library, None).unwrap();
    let tucked = events::move_zone(&mut state, &catalog, to_library).unwrap();
    assert!(state.object(tucked.object).unwrap().revealed_to.is_empty());

    // Decline reveal -> enters tapped, no card disclosed.
    let mut decline_state = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[(reveal_land_id, A, Zone::Hand), (island_id, A, Zone::Hand)],
    );
    let decline_land = find_in_hand(&decline_state, A, reveal_land_id);
    let decline_island = find_in_hand(&decline_state, A, island_id);
    let decline_proposal =
        ZoneProposal::for_object(&decline_state, decline_land, Zone::Battlefield, Some(A)).unwrap();
    let ZoneProgress::Awaiting(decline_held) =
        events::prepare_zone_change(&decline_state, &catalog, vec![decline_proposal]).unwrap()
    else {
        panic!("decline path must still offer the matching Island");
    };
    let ZoneProgress::Complete(decline_draft) = events::resume_zone_change(
        &decline_state,
        &catalog,
        decline_held,
        ZoneSelection::RevealFromHand { object: None },
    )
    .unwrap() else {
        panic!("declining to reveal must complete entry");
    };
    let decline_arrived =
        events::commit_zone_change(&mut decline_state, &catalog, decline_draft).unwrap()[0].object;
    assert!(decline_state.object(decline_arrived).unwrap().tapped);
    assert!(decline_state.object(decline_island).unwrap().revealed_to.is_empty());
    let obs_b = view::observe(&catalog, &decline_state, Viewer::Seat(B), None).unwrap();
    assert_eq!(obs_b.players[0].hand_count, 1);
    assert!(obs_b.players[0].hand.is_empty());
}

#[test]
fn v6_battle_protector_assigns_on_entry_and_validates_snapshots() {
    use serde_json::json;

    let battle_id = "50000000-0000-4000-8000-000000000110";
    let choosing_battle_id = "50000000-0000-4000-8000-000000000111";
    let artifact_id = "50000000-0000-4000-8000-000000000112";
    let defense = |id: &str| {
        json!({
            "id": format!("{id}:entry:front:defense"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "intrinsic_counter",
                    "counter": "defense",
                    "amount": 4,
                    "required_type": "battle"
                }
            },
            "targets": [],
            "instructions": []
        })
    };
    let catalog = build_v6_catalog(vec![
        v6_permanent(battle_id, "Auto Battle", &["battle"], &[], None, None, 3, None, vec![defense(battle_id)]),
        v6_permanent(
            choosing_battle_id,
            "Choosing Battle",
            &["battle"],
            &[],
            None,
            None,
            3,
            None,
            vec![
                defense(choosing_battle_id),
                json!({
                    "id": format!("{choosing_battle_id}:entry:front:opponent"),
                    "kind": { "kind": "entry", "rule": { "kind": "choose_opponent" } },
                    "targets": [],
                    "instructions": []
                }),
            ],
        ),
        v6_permanent(artifact_id, "Plain Artifact", &["artifact"], &[], None, None, 1, None, vec![]),
    ]);

    // 2-player game: sole live opponent B is auto-assigned as protector.
    let mut two_player = v6_state(std::sync::Arc::clone(&catalog), 40, &[(battle_id, A, Zone::Hand)]);
    let (_, proposal) = from_hand(&two_player, A, A);
    let arrived = events::move_zone(&mut two_player, &catalog, proposal).unwrap().object;
    assert_eq!(two_player.object(arrived).unwrap().battle_protector, Some(B));

    // Snapshot rejects protector == controller.
    let mut self_protector =
        serde_json::to_value(two_player.snapshot(catalog.fingerprint())).unwrap();
    self_protector["state"]["cards"][arrived.id.0.to_string()]["battle_protector"] = json!(A);
    assert!(
        serde_json::from_value::<Snapshot>(self_protector)
            .unwrap()
            .restore(&catalog)
            .is_err()
    );

    // Snapshot rejects eliminated protector.
    let mut dead_protector =
        serde_json::to_value(two_player.snapshot(catalog.fingerprint())).unwrap();
    dead_protector["state"]["players"][usize::from(B.0)]["in_game"] = json!(false);
    assert!(
        serde_json::from_value::<Snapshot>(dead_protector)
            .unwrap()
            .restore(&catalog)
            .is_err()
    );

    // Leaving the battlefield clears protector.
    let leave = ZoneProposal::for_object(&two_player, arrived, Zone::Graveyard, None).unwrap();
    let departed = events::move_zone(&mut two_player, &catalog, leave).unwrap();
    assert_eq!(two_player.object(departed.object).unwrap().battle_protector, None);

    // 3-player game without choose_opponent leaves protector unassigned; with choose_opponent assigns chosen seat.
    let players = [("A", 40), ("B", 40), ("C", 40)];
    let mut mp_auto = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[(battle_id, A, Zone::Hand)],
    );
    let (_, mp_proposal) = from_hand(&mp_auto, A, A);
    let mp_arrived = events::move_zone(&mut mp_auto, &catalog, mp_proposal).unwrap().object;
    assert_eq!(mp_auto.object(mp_arrived).unwrap().battle_protector, None);

    let mut mp_choice = v6_state_players(
        std::sync::Arc::clone(&catalog),
        &players,
        &[(choosing_battle_id, A, Zone::Hand)],
    );
    let (_, choice_proposal) = from_hand(&mp_choice, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&mp_choice, &catalog, vec![choice_proposal]).unwrap()
    else {
        panic!("choosing battle must prompt for an opponent");
    };
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &mp_choice,
        &catalog,
        held,
        ZoneSelection::ChooseOpponent { seat: C },
    )
    .unwrap() else {
        panic!("valid opponent choice must complete battle entry");
    };
    let chosen_arrived = events::commit_zone_change(&mut mp_choice, &catalog, draft).unwrap()[0].object;
    assert_eq!(mp_choice.chosen_opponent(chosen_arrived), Some(C));
    assert_eq!(mp_choice.object(chosen_arrived).unwrap().battle_protector, Some(C));

    // Snapshot rejects battle_protector on a non-Battle permanent.
    let mut non_battle = v6_state(std::sync::Arc::clone(&catalog), 40, &[(artifact_id, A, Zone::Battlefield)]);
    let art = non_battle
        .card(non_battle.objects_in(A, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    let mut bad_art = serde_json::to_value(non_battle.snapshot(catalog.fingerprint())).unwrap();
    bad_art["state"]["cards"][art.id.0.to_string()]["battle_protector"] = json!(B);
    assert!(
        serde_json::from_value::<Snapshot>(bad_art)
            .unwrap()
            .restore(&catalog)
            .is_err()
    );
    non_battle = v6_round_trip(&non_battle, &catalog);
    assert_eq!(non_battle.object(art).unwrap().battle_protector, None);
}

#[test]
fn v6_dynamic_counters_persist_through_cold_save_reopen_and_continuation() {
    use serde_json::json;

    let dyn_id = "50000000-0000-4000-8000-000000000113";
    let bear_id = "50000000-0000-4000-8000-000000000114";
    let catalog = build_v6_catalog(vec![
        v6_permanent(
            dyn_id,
            "Dynamic Color Creature",
            &["creature"],
            &[],
            Some(0),
            Some(0),
            3,
            None,
            vec![
                json!({
                    "id": format!("{dyn_id}:entry:front:dyn"),
                    "kind": {
                        "kind": "entry",
                        "rule": {
                            "kind": "dynamic_counters",
                            "counter": "plus_one_plus_one",
                            "amount": {
                                "public_query": {
                                    "quantity": {
                                        "domain": "battlefield",
                                        "predicate": {
                                            "zones": ["battlefield"],
                                            "controller": "context_controller",
                                            "types_all": ["creature"],
                                            "types_any": []
                                        },
                                        "reduction": "count"
                                    },
                                    "read": "current"
                                }
                            },
                            "coefficient": 2,
                            "offset": 1
                        }
                    },
                    "targets": [],
                    "instructions": []
                }),
                json!({
                    "id": format!("{dyn_id}:entry:front:color"),
                    "kind": { "kind": "entry", "rule": { "kind": "choose_color" } },
                    "targets": [],
                    "instructions": []
                }),
            ],
        ),
        v6_permanent(bear_id, "Bear", &["creature"], &[], Some(2), Some(2), 2, None, vec![]),
    ]);

    let mut state = v6_state(
        std::sync::Arc::clone(&catalog),
        40,
        &[
            (dyn_id, A, Zone::Hand),
            (bear_id, A, Zone::Battlefield),
            (bear_id, A, Zone::Battlefield),
            (bear_id, B, Zone::Battlefield),
        ],
    );
    let (_, proposal) = from_hand(&state, A, A);
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("choose_color alongside dynamic_counters must pause before commit");
    };
    let held_bytes = serde_json::to_vec(&held).unwrap();

    // Mutating the controlled creature count invalidates the held dynamic entry plan.
    let mut drifted = state.clone();
    let bear = drifted
        .card(drifted.objects_in(A, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    let kill = ZoneProposal::for_object(&drifted, bear, Zone::Graveyard, None).unwrap();
    events::move_zone(&mut drifted, &catalog, kill).unwrap();
    assert!(events::validate_zone_continuation(&drifted, &catalog, &held).is_err());

    // Cold save/reopen both state and continuation preserves the planned dynamic count (2 * 2 + 1 = 5).
    state = v6_round_trip(&state, &catalog);
    let held: ZoneContinuation = serde_json::from_slice(&held_bytes).unwrap();
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseColor {
            color: ManaColor::Green,
        },
    )
    .unwrap() else {
        panic!("resuming valid continuation must complete entry");
    };
    let arrived = events::commit_zone_change(&mut state, &catalog, draft).unwrap()[0].object;
    assert_eq!(state.counter_count(arrived, "+1/+1").unwrap(), 5);
    assert_eq!(state.chosen_color(arrived), Some(ManaColor::Green));
    assert!(events::journal(&state).iter().any(|row| matches!(
        &row.kind,
        EventKind::CounterPlaced { subject, counter, amount: 5, .. }
            if *subject == arrived && counter == "+1/+1"
    )));

    // Cold save/reopen after commit retains both counters and chosen color.
    state = v6_round_trip(&state, &catalog);
    assert_eq!(state.counter_count(arrived, "+1/+1").unwrap(), 5);
    assert_eq!(state.chosen_color(arrived), Some(ManaColor::Green));

    // Leaving battlefield clears both counters and designation.
    let leave = ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
    let departed = events::move_zone(&mut state, &catalog, leave).unwrap();
    assert_eq!(state.counter_count(departed.object, "+1/+1").unwrap(), 0);
    assert_eq!(state.chosen_color(departed.object), None);
}
