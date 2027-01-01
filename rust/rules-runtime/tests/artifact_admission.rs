#![cfg(feature = "native-game")]

use std::sync::Arc;

use _np_rules_native::game::artifacts::{
    CastPermission, Catalog, ManaColor, ManaCost, ObjectPredicate,
};
use _np_rules_native::game::events::{
    self, Cardinality, SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing,
    ZoneChoiceKind, ZoneContinuation, ZoneProgress, ZoneProposal, ZoneSelection,
};
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone,
};
use serde_json::{Value, json};

const A: SeatId = SeatId(0);

fn canonical_json(value: &Value, out: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            out.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, key).unwrap();
                out.push(b':');
                canonical_json(value, out);
            }
            out.push(b'}');
        }
        Value::Array(items) => {
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                canonical_json(item, out);
            }
            out.push(b']');
        }
        _ => serde_json::to_writer(out, value).unwrap(),
    }
}

fn sha256_hex(bytes: &[u8]) -> String {
    ring::digest::digest(&ring::digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn pack_bytes_at_version(schema_version: u16, cards: Vec<Value>) -> Vec<u8> {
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
    canonical_json(
        &json!({ "profile": "commander_review", "programs": programs }),
        &mut program_bytes,
    );
    let card_programs_sha256 = sha256_hex(&program_bytes);

    let slot_cards: Vec<Value> = cards
        .iter()
        .map(|card| {
            let id = card["id"].as_str().unwrap();
            let mut slots = Vec::new();
            for ability in card["abilities"].as_array().unwrap() {
                let mut raw = Vec::new();
                canonical_json(ability, &mut raw);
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
                        "wire_sha256": sha256_hex(&raw)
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
    canonical_json(&source_slots, &mut slot_bytes);
    source_slots["receipt_sha256"] = json!(sha256_hex(&slot_bytes));

    let mut pack = json!({
        "schema_version": schema_version,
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
    canonical_json(&pack, &mut pack_bytes);
    pack["fingerprint"] = json!(sha256_hex(&pack_bytes));
    serde_json::to_vec(&pack).unwrap()
}

fn spell_card(id: &str, name: &str, targets: Vec<Value>, instructions: Vec<Value>) -> Value {
    let pin = "1".repeat(64);
    json!({
        "id": id,
        "name": name,
        "card_types": ["sorcery"],
        "legendary": false,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": { "generic": 2, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": [{
            "id": format!("{id}:spell:front"),
            "kind": { "kind": "spell" },
            "targets": targets,
            "instructions": instructions
        }],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn thriving_land_card(id: &str, name: &str, excluded: &str, bundle: [u32; 6]) -> Value {
    let pin = "1".repeat(64);
    json!({
        "id": id,
        "name": name,
        "card_types": ["land"],
        "legendary": false,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": null,
        "abilities": [
            {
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
            },
            {
                "id": format!("{id}:entry:front:color"),
                "kind": {
                    "kind": "entry",
                    "rule": {
                        "kind": "choose_color_excluding",
                        "excluded": excluded
                    }
                },
                "targets": [],
                "instructions": []
            }
        ],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

fn state_for(catalog: Arc<Catalog>, cards: &[(&str, SeatId, Zone)]) -> State {
    let game = _np_rules_native::game::Game::from_checked_fixture(
        Arc::clone(&catalog),
        Fixture {
            game_id: "w8-mechanics-smoke".into(),
            seed: 41,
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
fn entry_color_accepts_thriving_four_color_subset_and_rejects_invalid_lists() {
    let four = ZoneChoiceKind::EntryColor {
        colors: vec![
            ManaColor::White,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ],
    };
    let encoded = serde_json::to_value(&four).unwrap();
    assert_eq!(
        encoded,
        json!({
            "entry_color": {
                "colors": ["white", "black", "red", "green"]
            }
        })
    );
    let decoded: ZoneChoiceKind = serde_json::from_value(encoded).unwrap();
    assert_eq!(decoded, four);

    let land_id = "80000000-0000-4000-8000-000000000001";
    let catalog = Arc::new(
        Catalog::from_json(&pack_bytes_at_version(
            6,
            vec![thriving_land_card(
                land_id,
                "Thriving Isle Fixture",
                "blue",
                [0, 1, 0, 0, 0, 0],
            )],
        ))
        .unwrap(),
    );
    let mut state = state_for(Arc::clone(&catalog), &[(land_id, A, Zone::Hand)]);
    let card = state
        .card(state.objects_in(A, Zone::Hand)[0])
        .unwrap()
        .reference();
    let proposal = ZoneProposal::for_object(&state, card, Zone::Battlefield, Some(A)).unwrap();
    let ZoneProgress::Awaiting(held) =
        events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
    else {
        panic!("Thriving land entry must pause for a 4-color EntryColor choice");
    };
    assert_eq!(held.choice().kind, four);

    // Excluded color and colorless fail closed.
    for rejected in [ManaColor::Blue, ManaColor::Colorless] {
        assert!(
            events::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseColor { color: rejected },
            )
            .is_err()
        );
    }

    // Empty, duplicate, colorless-containing, and >5-color EntryColor payloads fail validation.
    for invalid in [
        vec![],
        vec![ManaColor::White, ManaColor::White],
        vec![ManaColor::White, ManaColor::Colorless],
        vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
            ManaColor::White,
        ],
    ] {
        let mut forged = serde_json::to_value(&held).unwrap();
        forged["choice"]["kind"] = serde_json::to_value(ZoneChoiceKind::EntryColor {
            colors: invalid,
        })
        .unwrap();
        let forged: ZoneContinuation = serde_json::from_value(forged).unwrap();
        assert!(events::validate_zone_continuation(&state, &catalog, &forged).is_err());
    }

    // Allowed non-excluded color completes entry preparation and persists on the new incarnation.
    let ZoneProgress::Complete(draft) = events::resume_zone_change(
        &state,
        &catalog,
        held,
        ZoneSelection::ChooseColor {
            color: ManaColor::White,
        },
    )
    .unwrap() else {
        panic!("choosing an offered color must complete entry preparation");
    };
    let arrivals = events::commit_zone_change(&mut state, &catalog, draft).unwrap();
    assert_eq!(state.chosen_color(arrivals[0].object), Some(ManaColor::White));
}

#[test]
fn source_roster_command_serde_and_v6_subscription_gate() {
    for (roster, expected) in [
        (SourceRoster::Battlefield, "\"battlefield\""),
        (SourceRoster::Graveyard, "\"graveyard\""),
        (SourceRoster::Command, "\"command\""),
    ] {
        let encoded = serde_json::to_string(&roster).unwrap();
        assert_eq!(encoded, expected);
        let decoded: SourceRoster = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, roster);
    }
    assert_eq!(serde_json::to_string(&Zone::Command).unwrap(), "\"command\"");

    let spell_cast_command = Subscription {
        source: SourceRoster::Command,
        timing: Timing::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..Default::default()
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
    };
    assert!(spell_cast_command.requires_v6());
    assert!(spell_cast_command.validate().is_ok());

    let mut step_sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Owner,
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    assert!(!step_sub.requires_v6());
    step_sub.source = SourceRoster::Graveyard;
    assert!(!step_sub.requires_v6());
    step_sub.source = SourceRoster::Command;
    assert!(step_sub.requires_v6());
    assert!(step_sub.validate().is_ok());
}

#[test]
fn prohibit_next_untap_inside_sequence_validates_version_and_step_bounds() {
    let spell_id = "80000000-0000-4000-8000-000000000002";
    let make_card = |steps: u8| {
        spell_card(
            spell_id,
            "Freeze Sequence Fixture",
            vec![json!("creature")],
            vec![json!({
                "op": "sequence",
                "body": [
                    { "op": "tap_target", "target": 0 },
                    { "op": "prohibit_next_untap", "target": 0, "steps": steps }
                ]
            })],
        )
    };

    // Valid step counts (1 and 2) admitted on schema v6; rejected on schema v5.
    for ok_steps in [1u8, 2u8] {
        assert!(Catalog::from_json(&pack_bytes_at_version(6, vec![make_card(ok_steps)])).is_ok());
    }
    assert!(Catalog::from_json(&pack_bytes_at_version(5, vec![make_card(1)])).is_err());

    // Invalid step counts (0 and 3) rejected even on schema v6.
    for bad_steps in [0u8, 3u8] {
        assert!(Catalog::from_json(&pack_bytes_at_version(6, vec![make_card(bad_steps)])).is_err());
    }
}

#[test]
fn flashback_life_payment_serde_validation_and_v6_gate() {
    let blue_one = ManaCost {
        generic: 1,
        colored: [0, 1, 0, 0, 0, 0],
    };

    // Legacy mana-only Flashback defaults life_payment to 0 and stays v5-compatible.
    let legacy_json = r#"{"kind":"flashback","mana":{"generic":1,"colored":[0,1,0,0,0,0]}}"#;
    let legacy: CastPermission = serde_json::from_str(legacy_json).unwrap();
    assert_eq!(
        legacy,
        CastPermission::Flashback {
            mana: blue_one,
            life_payment: 0,
        }
    );
    assert!(!legacy.requires_v6());
    assert_eq!(legacy.flashback_life_payment(), 0);
    assert!(legacy.validate().is_ok());
    let reencoded = serde_json::to_string(&legacy).unwrap();
    assert!(!reencoded.contains("life_payment"));

    // Positive life_payment round-trips, validates, and requires schema v6.
    let with_life = CastPermission::Flashback {
        mana: blue_one,
        life_payment: 3,
    };
    assert!(with_life.requires_v6());
    assert_eq!(with_life.flashback_life_payment(), 3);
    assert_eq!(with_life.alternate_mana_cost(), Some(blue_one));
    assert!(with_life.validate().is_ok());
    let encoded = serde_json::to_string(&with_life).unwrap();
    assert!(encoded.contains(r#""life_payment":3"#));
    let decoded: CastPermission = serde_json::from_str(&encoded).unwrap();
    assert_eq!(decoded, with_life);
}
