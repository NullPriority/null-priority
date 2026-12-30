#![cfg(feature = "native-game")]

use _quorune_rules_native::game::Game;
use _quorune_rules_native::game::artifacts::Catalog;
use _quorune_rules_native::game::events::{DamageTarget, EventKind};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Offer, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);

fn fixture(cards: &[(&str, SeatId, Zone)]) -> (Arc<Catalog>, Game) {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("set the reviewed M2.2 witness pack");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let card = |name: &str, owner, zone| FixtureCard {
        definition: catalog
            .cards()
            .find(|row| row.name == name)
            .unwrap_or_else(|| panic!("fixture pack lacks {name}"))
            .id
            .clone(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let game = Game::from_checked_fixture(
        catalog.clone(),
        Fixture {
            game_id: "m2-2-real-tap-events".into(),
            seed: 144,
            config: GameConfig::default(),
            first_player: A,
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: cards
                .iter()
                .map(|&(name, owner, zone)| card(name, owner, zone))
                .collect(),
        },
    )
    .unwrap();
    (catalog, game)
}

fn object(game: &Game, pilot: SeatId, name: &str) -> ObjectRef {
    let observed = game.observe(Viewer::Seat(pilot)).unwrap();
    let player = observed.player(pilot).unwrap();
    player
        .hand
        .iter()
        .chain(&player.battlefield)
        .find(|card| card.name.as_deref() == Some(name))
        .unwrap()
        .reference
}

fn issue(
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
        .unwrap_or_else(|| panic!("missing legal action: {:#?}", decision.offers));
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
    issue(
        game,
        |action| matches!(action, Action::Pass),
        |_| Selection::default(),
    )
}

fn announce_at(game: &mut Game, spell: ObjectRef, object: ObjectRef) {
    issue(
        game,
        |action| matches!(action, Action::Cast {source,..} if *source==spell),
        |offer| {
            let value = ChoiceValue::Target {
                target: Target::Object { object },
            };
            let slot = offer
                .choices
                .iter()
                .find(|slot| slot.accepts(&value))
                .unwrap();
            Selection {
                choices: vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![value],
                }],
            }
        },
    );
}

fn cast_at(game: &mut Game, spell: ObjectRef, object: ObjectRef) {
    announce_at(game, spell, object);
    pass(game);
    pass(game);
    assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
}

#[test]
#[ignore = "requires the approved M2.2 V4 real-card pack"]
fn attached_land_credits_its_activator_and_loses_bonus_after_aura_departure() {
    let (catalog, mut game) = fixture(&[
        ("Wild Growth", A, Zone::Hand),
        ("Into the Roil", A, Zone::Hand),
        ("Forest", A, Zone::Battlefield),
        ("Island", A, Zone::Battlefield),
        ("Island", A, Zone::Battlefield),
        ("Mountain", B, Zone::Battlefield),
    ]);
    let land = object(&game, B, "Mountain");
    let growth = object(&game, A, "Wild Growth");
    cast_at(&mut game, growth, land);
    let growth = object(&game, A, "Wild Growth");
    let held = serde_json::to_vec(&game.snapshot()).unwrap();

    // Replay both branches from the same exact attached position. The
    // bounce resolves before the future paid tap, not during a mana ability.
    for aura_departed in [false, true] {
        let mut replay =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        if aura_departed {
            let bounce = object(&replay, A, "Into the Roil");
            cast_at(&mut replay, bounce, growth);
            assert!(replay.snapshot().state().object(growth).is_err());
        }
        pass(&mut replay);
        assert_eq!(replay.decision_owner(), Some(B));
        let production = issue(
            &mut replay,
            |action| matches!(action,Action::Activate {source,..} if *source==land),
            |_| Selection::default(),
        );
        let to_b = replay.snapshot().state().player(B).unwrap().mana;
        assert_eq!(to_b, [0, 0, 0, 1, u32::from(!aura_departed), 0]);
        let base = production
            .events
            .iter()
            .find_map(|row| match row.kind {
                EventKind::ManaProduced {
                    seat: B,
                    source,
                    bundle: [0, 0, 0, 1, 0, 0],
                    ..
                } if source == land => Some(row),
                _ => None,
            })
            .expect("actual base lot goes to the activating land controller");
        assert!(
            production
                .events
                .iter()
                .any(|row| row.id == base.cause.unwrap()
                    && matches!(&row.kind,
            EventKind::TapChanged { before, tapped: true, .. } if before.reference==land))
        );
        assert_eq!(
            production
                .events
                .iter()
                .any(|row| row.cause == Some(base.id)
                    && matches!(&row.kind,
             EventKind::TriggeredManaProduced {seat:B,producer,provider,bundle:[0,0,0,0,1,0], ..}
              if *producer==land && *provider==growth)),
            !aura_departed
        );
        assert!(replay.observe(Viewer::Spectator).unwrap().stack.is_empty());
    }
}

#[test]
#[ignore = "requires reviewed City of Brass from the approved M2.2 V4 pack"]
fn city_of_brass_tap_has_mana_now_and_a_separate_stack_trigger() {
    let (catalog, mut game) = fixture(&[
        ("City of Brass", A, Zone::Battlefield),
        ("Beast Within", B, Zone::Hand),
        ("Forest", B, Zone::Battlefield),
        ("Forest", B, Zone::Battlefield),
        ("Forest", B, Zone::Battlefield),
    ]);
    let city = object(&game, A, "City of Brass");
    let transition = issue(
        &mut game,
        |action| matches!(action,Action::Activate {source,..} if *source==city),
        |offer| Selection {
            choices: offer
                .choices
                .iter()
                .filter(|slot| slot.min != 0)
                .map(|slot| ChoiceInput {
                    slot: slot.id.clone(),
                    values: slot
                        .options
                        .iter()
                        .take(usize::from(slot.min))
                        .cloned()
                        .collect(),
                })
                .collect(),
        },
    );
    assert_eq!(
        game.snapshot()
            .state()
            .player(A)
            .unwrap()
            .mana
            .iter()
            .sum::<u32>(),
        1
    );
    assert_eq!(game.snapshot().state().player(A).unwrap().life, 40);
    assert_eq!(game.observe(Viewer::Spectator).unwrap().stack.len(), 1);
    assert!(
        transition
            .events
            .iter()
            .any(|row| matches!(row.kind, EventKind::TriggerDiscovered { .. }))
    );
    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    for city_departed in [false, true] {
        let mut replay =
            Game::restore(catalog.clone(), serde_json::from_slice(&held).unwrap()).unwrap();
        if city_departed {
            pass(&mut replay);
            assert_eq!(replay.decision_owner(), Some(B));
            let response = object(&replay, B, "Beast Within");
            announce_at(&mut replay, response, city);
            pass(&mut replay);
            let removed = pass(&mut replay);
            assert!(removed.events.iter().any(|row| matches!(row.kind,
                EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield,
                    destination: Zone::Graveyard, .. } if from == city)));
            assert!(replay.snapshot().state().object(city).is_err());
            assert_eq!(replay.observe(Viewer::Spectator).unwrap().stack.len(), 1);
            let still_waiting = serde_json::to_vec(&replay.snapshot()).unwrap();
            replay = Game::restore(
                catalog.clone(),
                serde_json::from_slice(&still_waiting).unwrap(),
            )
            .unwrap();
        }
        assert_eq!(replay.snapshot().state().player(A).unwrap().life, 40);
        pass(&mut replay);
        let resolved = pass(&mut replay);
        assert!(resolved.events.iter().any(|row| matches!(&row.kind,
            EventKind::Damage { source, target: DamageTarget::Player(A), dealt: 1, .. }
                if source.object == Some(city) && source.controller == A)));
        assert_eq!(replay.snapshot().state().player(A).unwrap().life, 39);
        assert_eq!(replay.snapshot().state().player(B).unwrap().life, 40);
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
            if let Some(enchant) = card.get("aura_enchant") {
                slots.push(json!({
                    "key": enchant["ability"].clone(),
                    "face_id": "front",
                    "source_line": Value::Null,
                    "representation": { "kind": "aura_enchant" }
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

fn v6_game(catalog: Arc<Catalog>, cards: &[(&str, SeatId, Zone)]) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "v6-mana-observers".into(),
            seed: 55,
            config: GameConfig::default(),
            first_player: A,
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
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
    .unwrap()
}

fn v6_land_def(
    id: &str,
    name: &str,
    subtypes: &[&str],
    snow: bool,
    activation: serde_json::Value,
) -> serde_json::Value {
    let pin = "1".repeat(64);
    serde_json::json!({
        "id": id,
        "name": name,
        "card_types": ["land"],
        "legendary": false,
        "basic": !snow && subtypes.len() == 1,
        "snow": snow,
        "token": false,
        "subtypes": subtypes,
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
                "activation": activation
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

#[test]
fn v6_mana_self_damage_deals_noncombat_damage_and_disables_undo_and_priority_ignore() {
    use _quorune_rules_native::game::events::{
        ManaProductionProposal, commit_mana_production_with_undo, prepare_mana_production,
    };
    use _quorune_rules_native::game::scheduler::Step;
    use _quorune_rules_native::game::state::ReversibleManaStamp;
    use std::collections::BTreeSet;

    let pain_id = "60000000-0000-4000-8000-000000000001";
    let catalog = build_v6_catalog(vec![v6_land_def(
        pain_id,
        "Pain Land",
        &[],
        false,
        serde_json::json!({
            "timing": "priority",
            "cost": {
                "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                "tap_source": true,
                "sacrifice_source": false
            },
            "result": {
                "kind": "mana",
                "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] }
            },
            "requirements": {
                "mana_self_damage": 1
            }
        }),
    )]);
    let game = v6_game(Arc::clone(&catalog), &[(pain_id, A, Zone::Battlefield)]);
    let land = object(&game, A, "Pain Land");
    let mut state = game.snapshot().restore(&catalog).unwrap();
    let ability = format!("{pain_id}:mana:front:0");
    let prepared = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: land,
            ability: ability.clone(),
            paid_tap: true,
            replaced_bundle: [0, 0, 0, 0, 1, 0],
            input_spent: None,
            restriction: None,
        },
        &BTreeSet::new(),
    )
    .unwrap();
    assert!(!prepared.can_ignore_in_priority());
    let turn_sequence = state.turn_sequence();
    let receipt = commit_mana_production_with_undo(
        &mut state,
        &catalog,
        prepared,
        Some(ReversibleManaStamp {
            ability,
            turn_sequence,
            step: Step::PrecombatMain,
            priority_epoch: 0,
            before_pool: [0; 6],
            previous_activation_turn: None,
        }),
    )
    .unwrap();
    assert!(!receipt.preserves_ordinary_undo());
    assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 0, 1, 0]);
    assert_eq!(state.player(A).unwrap().life, 39);
    assert!(_quorune_rules_native::game::events::journal(&state).iter().any(|row| {
        row.cause == Some(receipt.base)
            && matches!(
                row.kind,
                EventKind::Damage {
                    source,
                    target: DamageTarget::Player(A),
                    dealt: 1,
                    combat: false,
                    ..
                } if source.object == Some(land)
            )
    }));
}

#[test]
fn v6_mana_output_quantity_admits_in_v6_and_fails_closed_in_mana_production() {
    use _quorune_rules_native::game::artifacts::activation::ManaOutput;
    use _quorune_rules_native::game::artifacts::quantity::{
        QueryDomain, QueryQuantity, QueryReduction,
    };
    use _quorune_rules_native::game::artifacts::{CardType, ObjectPredicate};
    use _quorune_rules_native::game::events::{
        EventError, ManaProductionProposal, prepare_mana_production,
    };
    use _quorune_rules_native::game::wire::ErrorCode;
    use std::collections::BTreeSet;

    let dynamic = ManaOutput::Quantity {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
    };
    assert!(dynamic.requires_v6());

    let cradle_id = "60000000-0000-4000-8000-000000000002";
    let catalog = build_v6_catalog(vec![v6_land_def(
        cradle_id,
        "Dynamic Land",
        &[],
        false,
        serde_json::json!({
            "timing": "priority",
            "cost": {
                "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                "tap_source": true,
                "sacrifice_source": false
            },
            "result": {
                "kind": "mana",
                "value": dynamic
            }
        }),
    )]);
    let game = v6_game(Arc::clone(&catalog), &[(cradle_id, A, Zone::Battlefield)]);
    let state = game.snapshot().restore(&catalog).unwrap();
    let land = state
        .cards()
        .find(|card| {
            card.owner == A && card.zone == Zone::Battlefield && card.definition == cradle_id
        })
        .unwrap()
        .reference();
    let err = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: land,
            ability: format!("{cradle_id}:mana:front:0"),
            paid_tap: true,
            replaced_bundle: [0, 0, 0, 0, 1, 0],
            input_spent: None,
            restriction: None,
        },
        &BTreeSet::new(),
    )
    .unwrap_err();
    assert!(matches!(
        err,
        EventError::Dependency(dep) if dep.code == ErrorCode::UnsupportedCapability
    ));
}

#[test]
fn v6_immediate_mana_rider_attached_chosen_color_utopia_sprawl_for_forest_and_land() {
    use _quorune_rules_native::game::artifacts::ManaColor;
    use _quorune_rules_native::game::attachments::{
        AuraEntry, AuraEntryProgress, prepare_aura_entry,
    };
    use _quorune_rules_native::game::events::{
        self, ManaProductionProposal, ZoneProgress, ZoneProposal, ZoneSelection,
        commit_mana_production, commit_zone_change_attached, prepare_mana_production,
        prepare_zone_change, resume_zone_change,
    };
    use serde_json::json;
    use std::collections::BTreeSet;

    let pin = "1".repeat(64);
    let forest_id = "60000000-0000-4000-8000-000000000003";
    let mountain_id = "60000000-0000-4000-8000-000000000004";
    let sprawl_id = "60000000-0000-4000-8000-000000000005";
    let market_id = "60000000-0000-4000-8000-000000000006";

    let aura_card = |id: &str, name: &str, subject: &str, amount: u32, subtypes_any: &[&str]| {
        let mut pred = json!({
            "zones": ["battlefield"],
            "controller": "any",
            "types_all": ["land"],
            "types_any": [],
            "exclude_source": true
        });
        if !subtypes_any.is_empty() {
            pred["subtypes_any"] = json!(subtypes_any);
        }
        let enchant_key = format!("{id}:static:front:n1");
        json!({
            "id": id,
            "name": name,
            "card_types": ["enchantment"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": ["aura"],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": ["green"],
            "color_identity": ["green"],
            "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 1, 0] },
            "aura_enchant": {
                "ability": enchant_key,
                "predicate": pred
            },
            "abilities": [
                {
                    "id": format!("{id}:spell:front"),
                    "kind": { "kind": "spell" },
                    "targets": [{ "object": { "predicate": pred } }],
                    "instructions": []
                },
                {
                    "id": format!("{id}:entry:front:color"),
                    "kind": { "kind": "entry", "rule": { "kind": "choose_color" } },
                    "targets": [],
                    "instructions": []
                },
                {
                    "id": format!("{id}:static:front:rider"),
                    "kind": {
                        "kind": "immediate_mana_rider",
                        "rider": {
                            "kind": "attached_chosen_color",
                            "subject": subject,
                            "amount": amount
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
    };

    let catalog = build_v6_catalog(vec![
        v6_land_def(
            forest_id,
            "Forest",
            &["forest"],
            false,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
            }),
        ),
        v6_land_def(
            mountain_id,
            "Mountain",
            &["mountain"],
            false,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 1, 0, 0] } }
            }),
        ),
        aura_card(sprawl_id, "Utopia Sprawl", "forest", 1, &["forest"]),
        aura_card(market_id, "Land Sprawl", "land", 2, &[]),
    ]);

    for (land_id, land_name, aura_id, aura_name, color, base_bundle, rider_bundle) in [
        (forest_id, "Forest", sprawl_id, "Utopia Sprawl", ManaColor::Red, [0, 0, 0, 0, 1, 0], [0, 0, 0, 1, 0, 0]),
        (mountain_id, "Mountain", market_id, "Land Sprawl", ManaColor::Blue, [0, 0, 0, 1, 0, 0], [0, 2, 0, 0, 0, 0]),
    ] {
        let game = v6_game(
            Arc::clone(&catalog),
            &[(land_id, A, Zone::Battlefield), (aura_id, A, Zone::Hand)],
        );
        let land = object(&game, A, land_name);
        let aura = object(&game, A, aura_name);
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let enchant = catalog.card(aura_id).unwrap().aura_enchant.as_ref().unwrap();
        let AuraEntryProgress::Attach(prepared_aura) =
            prepare_aura_entry(&state, &catalog, enchant, aura, A, AuraEntry::EffectRecipient(land))
                .unwrap()
        else {
            panic!("Aura should legally attach to its matching land");
        };
        let proposal = ZoneProposal::for_object(&state, aura, Zone::Battlefield, Some(A)).unwrap();
        let ZoneProgress::Awaiting(held) =
            prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("choose_color aura must pause for color selection");
        };
        let ZoneProgress::Complete(draft) =
            resume_zone_change(&state, &catalog, held, ZoneSelection::ChooseColor { color }).unwrap()
        else {
            panic!("chosen color must complete aura entry");
        };
        let arrived_aura = commit_zone_change_attached(&mut state, &catalog, draft, enchant, prepared_aura)
            .unwrap()
            .object;
        assert_eq!(state.chosen_color(arrived_aura), Some(color));

        let prepared = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: A,
                source: land,
                ability: format!("{land_id}:mana:front:0"),
                paid_tap: true,
                replaced_bundle: base_bundle,
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
        let expected_total: [u32; 6] = std::array::from_fn(|i| base_bundle[i] + rider_bundle[i]);
        assert_eq!(state.player(A).unwrap().mana, expected_total);
        assert!(events::journal(&state).iter().any(|row| {
            row.cause == Some(receipt.base)
                && matches!(
                    &row.kind,
                    EventKind::TriggeredManaProduced { seat: A, producer, provider, bundle, .. }
                        if *producer == land && *provider == arrived_aura && *bundle == rider_bundle
                )
        }));
    }
}

#[test]
fn v6_snow_mana_provenance_records_snow_flag_on_events_and_lots() {
    use _quorune_rules_native::game::events::{
        self, ManaProductionProposal, commit_mana_production, prepare_mana_production,
    };
    use std::collections::BTreeSet;

    let snow_id = "60000000-0000-4000-8000-000000000007";
    let plain_id = "60000000-0000-4000-8000-000000000008";
    let mana_spec = serde_json::json!({
        "timing": "priority",
        "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
        "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
    });
    let catalog = build_v6_catalog(vec![
        v6_land_def(snow_id, "Snow-Covered Forest", &["forest"], true, mana_spec.clone()),
        v6_land_def(plain_id, "Forest", &["forest"], false, mana_spec),
    ]);
    let game = v6_game(
        Arc::clone(&catalog),
        &[(snow_id, A, Zone::Battlefield), (plain_id, A, Zone::Battlefield)],
    );
    let snow_land = object(&game, A, "Snow-Covered Forest");
    let plain_land = object(&game, A, "Forest");
    let mut state = game.snapshot().restore(&catalog).unwrap();

    for (source, def_id, expect_snow) in [(snow_land, snow_id, true), (plain_land, plain_id, false)] {
        let prepared = prepare_mana_production(
            &state,
            &catalog,
            &ManaProductionProposal {
                actor: A,
                source,
                ability: format!("{def_id}:mana:front:0"),
                paid_tap: true,
                replaced_bundle: [0, 0, 0, 0, 1, 0],
                input_spent: None,
                restriction: None,
            },
            &BTreeSet::new(),
        )
        .unwrap();
        let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
        assert!(matches!(
            events::event_at(&state, receipt.base).unwrap().kind,
            EventKind::ManaProduced { snow, .. } if snow == expect_snow
        ));
    }
    let lots = state.mana_source_lots(A).unwrap();
    assert_eq!(lots.len(), 2);
    assert!(lots[0].snow && lots[0].source == snow_land);
    assert!(!lots[1].snow && lots[1].source == plain_land);
}

#[test]
fn v6_mana_spend_restriction_creature_spell_only_gates_casts_and_tags_lots() {
    use _quorune_rules_native::game::artifacts::{ManaColor, ManaSpendRestriction};
    use _quorune_rules_native::game::events;
    use _quorune_rules_native::game::wire::ManaModeId;
    use serde_json::json;

    let pin = "1".repeat(64);
    let cavern_id = "60000000-0000-4000-8000-000000000009";
    let creature_id = "60000000-0000-4000-8000-000000000010";
    let sorcery_id = "60000000-0000-4000-8000-000000000011";
    let catalog = build_v6_catalog(vec![
        v6_land_def(
            cavern_id,
            "Restricted Land",
            &[],
            false,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "spend_restriction": "creature_spell_only",
                "result": {
                    "kind": "mana",
                    "value": {
                        "kind": "one_from",
                        "value": { "kind": "fixed_colors", "value": ["white", "blue", "black", "red", "green"] }
                    }
                }
            }),
        ),
        json!({
            "id": creature_id,
            "name": "Green Bear",
            "card_types": ["creature"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "colors": ["green"],
            "color_identity": ["green"],
            "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 1, 0] },
            "abilities": [{
                "id": format!("{creature_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": []
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
        json!({
            "id": sorcery_id,
            "name": "Green Sorcery",
            "card_types": ["sorcery"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": ["green"],
            "color_identity": ["green"],
            "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 1, 0] },
            "abilities": [{
                "id": format!("{sorcery_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": [{ "op": "gain_life", "amount": 1 }]
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
    ]);

    let mut game = v6_game(
        catalog,
        &[
            (cavern_id, A, Zone::Battlefield),
            (creature_id, A, Zone::Hand),
            (sorcery_id, A, Zone::Hand),
        ],
    );
    let land = object(&game, A, "Restricted Land");
    let creature = object(&game, A, "Green Bear");
    let sorcery = object(&game, A, "Green Sorcery");

    let transition = issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "mana_output".into(),
                values: vec![ChoiceValue::ManaOutput {
                    mode: ManaModeId::Color(ManaColor::Green),
                }],
            }],
        },
    );
    assert!(transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::ManaProduced {
            seat: A,
            restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
            bundle: [0, 0, 0, 0, 1, 0],
            ..
        }
    )));
    let snapshot = game.snapshot();
    let lots = snapshot.state().mana_source_lots(A).unwrap();
    assert_eq!(lots.len(), 1);
    assert_eq!(lots[0].restriction, Some(ManaSpendRestriction::CreatureSpellOnly));

    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    assert!(decision.offers.iter().any(|offer| {
        matches!(offer.action, Action::Cast { source, .. } if source == creature)
    }));
    assert!(!decision.offers.iter().any(|offer| {
        matches!(offer.action, Action::Cast { source, .. } if source == sorcery)
    }));
    assert!(events::journal(snapshot.state()).iter().any(|row| matches!(
        row.kind,
        EventKind::ManaProduced { restriction: Some(ManaSpendRestriction::CreatureSpellOnly), .. }
    )));
}

#[test]
fn v6_sweep2_mana_rider_snow_amount_and_basic_only_matching() {
    use _quorune_rules_native::game::artifacts::mana_rider::{
        ImmediateManaRider, ManaRiderSubject,
    };
    use _quorune_rules_native::game::artifacts::{CardType, ManaColor};

    let snow_basic_rider = ImmediateManaRider::AttachedLand {
        fixed_bundle: [0, 0, 0, 0, 1, 0],
        snow_amount: 1,
        subject: ManaRiderSubject::Forest,
        basic_only: true,
    };
    assert!(snow_basic_rider.requires_v6());
    assert_eq!(snow_basic_rider.snow_amount(), 1);
    assert!(snow_basic_rider.basic_only());
    assert!(snow_basic_rider.produces_snow());
    assert!(snow_basic_rider.validate().is_ok());
    assert_eq!(snow_basic_rider.total_output().unwrap(), 2);
    assert!(snow_basic_rider.is_multi_mana());
    assert_eq!(
        snow_basic_rider.split_output_lots(None, false),
        vec![([0, 0, 0, 0, 1, 0], false), ([0, 0, 0, 0, 0, 1], true)]
    );
    // Basic forest matches; nonbasic forest rejected when basic_only is true; snow-less non-forest rejected.
    assert!(snow_basic_rider.matches_subject(&[CardType::Land], &["Forest".into()], false, true));
    assert!(!snow_basic_rider.matches_subject(&[CardType::Land], &["Forest".into()], true, false));
    assert!(!snow_basic_rider.matches_subject(&[CardType::Land], &["Mountain".into()], true, true));
    assert_eq!(
        serde_json::from_value::<ImmediateManaRider>(
            serde_json::to_value(&snow_basic_rider).unwrap()
        )
        .unwrap(),
        snow_basic_rider
    );

    // SnowLand subject matches only snow lands.
    assert!(ManaRiderSubject::SnowLand.matches_permanent(&[CardType::Land], &[], true, false, false));
    assert!(!ManaRiderSubject::SnowLand.matches_permanent(&[CardType::Land], &[], false, true, false));

    // AttachedChosenColor with snow_amount: amount == 0 fails closed even when snow_amount > 0.
    let chosen_ok = ImmediateManaRider::AttachedChosenColor {
        subject: ManaRiderSubject::Land,
        amount: 1,
        include_colorless: false,
        snow_amount: 1,
        basic_only: true,
    };
    assert!(chosen_ok.validate().is_ok());
    assert_eq!(
        chosen_ok.resolve_base_bundle(Some(ManaColor::Blue)),
        Some([0, 1, 0, 0, 0, 0])
    );
    assert_eq!(chosen_ok.resolve_base_bundle(Some(ManaColor::Colorless)), None);

    let chosen_zero = ImmediateManaRider::AttachedChosenColor {
        subject: ManaRiderSubject::Land,
        amount: 0,
        include_colorless: false,
        snow_amount: 1,
        basic_only: false,
    };
    assert!(chosen_zero.validate().is_err());
}
