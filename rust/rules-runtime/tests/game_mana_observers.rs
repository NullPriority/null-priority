#![cfg(feature = "native-game")]

use _np_rules_native::game::Game;
use _np_rules_native::game::artifacts::Catalog;
use _np_rules_native::game::events::{DamageTarget, EventKind};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
};
use _np_rules_native::game::wire::{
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
            let secondary = card.get("secondary_face").filter(|face| face.is_object());
            let primary_id = match secondary.and_then(|face| face["face_id"].as_str()) {
                None | Some("back") => "front",
                Some(_) => card["name"].as_str().unwrap().split_once(" // ").unwrap().0,
            };
            let mut add_face_slots = |face_id, face: &Value| {
                for ability in face["abilities"].as_array().unwrap() {
                    let mut raw = Vec::new();
                    v6_canonical_json(ability, &mut raw);
                    slots.push(json!({
                        "key": ability["id"].clone(),
                        "face_id": face_id,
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
                if let Some(enchant) = face.get("aura_enchant").filter(|rule| rule.is_object()) {
                    slots.push(json!({
                        "key": enchant["ability"].clone(),
                        "face_id": face_id,
                        "source_line": Value::Null,
                        "representation": { "kind": "aura_enchant" }
                    }));
                }
            };
            add_face_slots(primary_id, card);
            if let Some(face) = secondary {
                add_face_slots(face["face_id"].as_str().unwrap(), face);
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

#[test]
fn static_cast_payment_uses_live_scope_and_seals_actual_objects_through_restore() {
    use _np_rules_native::game::artifacts::{AbilityKind, Operation, static_payment::StaticCastPaymentGrant};
    use serde_json::json;
    const SOURCE: &str = "60000000-0000-4000-8000-000000000151";
    const PAYMENT: &str = "60000000-0000-4000-8000-000000000152";
    const SPELL: &str = "60000000-0000-4000-8000-000000000153";
    const WRONG: &str = "60000000-0000-4000-8000-000000000154";

    for (grant, payment_zone, slot_id) in [
        (StaticCastPaymentGrant::ImproviseNonartifact, Zone::Battlefield, "improvise_tap"),
        (StaticCastPaymentGrant::Delve, Zone::Graveyard, "delve_exile"),
    ] {
        let definition = |id:&str, name:&str, card_type:&str| {
            let mut result=v6_land_def(id,name,&[],false,json!({}));
            result["card_types"]=json!([card_type]);
            result["mana_cost"]=json!({"generic":1,"colored":[0,0,0,0,0,0]});
            let instructions = if card_type == "sorcery" {
                vec![Operation::GainLife { amount: 1 }]
            } else {
                Vec::new()
            };
            result["abilities"]=json!([{
                "id":format!("{id}:spell:front"),"kind":AbilityKind::Spell,
                "targets":[],"instructions":instructions
            }]);
            result
        };
        let mut source=definition(SOURCE,"Payment Grant","enchantment");
        let grant_id=format!("{SOURCE}:static:front:n1");
        source["abilities"].as_array_mut().unwrap().push(json!({
            "id":grant_id,"kind":AbilityKind::StaticCastPaymentGrant { grant },
            "targets":[],"instructions":[]
        }));
        let catalog=build_v6_catalog(vec![
            source, definition(PAYMENT,"Payment Object","artifact"),
            definition(SPELL,"Qualified Spell","sorcery"), definition(WRONG,"Artifact Spell","artifact"),
        ]);
        let mut game=v6_game(catalog.clone(), &[
            (SOURCE,A,Zone::Battlefield),(PAYMENT,A,payment_zone),(PAYMENT,B,payment_zone),
            (SPELL,A,Zone::Hand),(WRONG,A,Zone::Hand),
        ]);
        let pay=game.trusted_state().card(game.trusted_state().objects_in(A,payment_zone)
            .iter().copied().find(|id| game.trusted_state().card(*id).unwrap().definition==PAYMENT).unwrap())
            .unwrap().reference();
        let foreign=game.trusted_state().card(game.trusted_state().objects_in(B,payment_zone)[0]).unwrap().reference();
        let hand=game.observe(Viewer::Seat(A)).unwrap();
        let card=|name:&str| hand.player(A).unwrap().hand.iter()
            .find(|card| card.name.as_deref()==Some(name)).unwrap().reference;
        let qualified=card("Qualified Spell");
        let wrong=card("Artifact Spell");
        if grant==StaticCastPaymentGrant::ImproviseNonartifact {
            assert!(!hand.decision.as_ref().unwrap().offers.iter().any(|offer|
                matches!(offer.action,Action::Cast { source,.. } if source==wrong)));
        }
        let decision=hand.decision.as_ref().unwrap();
        let offer=decision.offers.iter().find(|offer|
            matches!(offer.action,Action::Cast {source,..} if source==qualified)).unwrap();
        let slot=offer.choices.iter().find(|slot| slot.id==slot_id).unwrap();
        assert_eq!(slot.options,[ChoiceValue::CostObject {object:pay}]);
        let command=|object| Command {
            pilot:A, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
            selection:Selection {choices:vec![ChoiceInput {slot:slot_id.into(),
                values:vec![ChoiceValue::CostObject {object}]}]},
        };
        let before=game.snapshot();
        assert!(game.submit(&command(foreign)).is_err());
        assert_eq!(before,game.snapshot());
        game.submit(&command(pay)).unwrap();

        let proof=_np_rules_native::game::events::journal(game.trusted_state()).iter()
            .find(|event| matches!(&event.kind,EventKind::StaticCastPaymentCommitted { payments,.. }
                if matches!(payments.as_slice(),[record] if record.authority.ability==grant_id
                    && record.paid.object==pay))).unwrap();
        let pending=game.snapshot();
        let mut tampered=serde_json::to_value(&pending).unwrap();
        let event=tampered["state"]["events"]["journal"].as_array_mut().unwrap().iter_mut()
            .find(|event| event["id"]==proof.id.0).unwrap();
        event["kind"]["data"]["payments"][0]["paid"]["object"]=json!(foreign);
        assert!(Game::restore(catalog.clone(),serde_json::from_value(tampered).unwrap()).is_err());

        let mut replay=Game::restore(catalog,pending).unwrap();
        for _ in 0..2 { assert_eq!(pass(&mut game).events,pass(&mut replay).events); }
        assert_eq!(game.snapshot(),replay.snapshot());
        assert_eq!(game.trusted_state().player(A).unwrap().life, 41);
        let payment=game.trusted_state().card(pay.id).unwrap();
        match payment_zone {
            Zone::Battlefield => assert!(payment.tapped),
            Zone::Graveyard => assert_eq!(payment.zone,Zone::Exile),
            _ => unreachable!(),
        }
    }
}

#[test]
fn untapped_spell_floor_preserves_colored_mana_and_stops_when_source_taps() {
    use _np_rules_native::game::artifacts::{AbilityKind, Operation};
    use serde_json::json;
    const FLOOR: &str = "60000000-0000-4000-8000-000000000161";
    const ISLAND: &str = "60000000-0000-4000-8000-000000000162";
    const SPELL: &str = "60000000-0000-4000-8000-000000000163";
    let blue = json!({"timing":"priority",
        "cost":{"mana":{"generic":0,"colored":[0,0,0,0,0,0]},"tap_source":true,"sacrifice_source":false},
        "result":{"kind":"mana","value":{"kind":"fixed_bundle","value":[0,1,0,0,0,0]}}});
    let island = v6_land_def(ISLAND,"Blue Source",&["island"],false,blue.clone());
    let mut floor = v6_land_def(FLOOR,"Untapped Floor Source",&[],false,blue.clone());
    floor["card_types"] = json!(["artifact"]);
    floor["mana_cost"] = json!({"generic":3,"colored":[0,0,0,0,0,0]});
    floor["abilities"].as_array_mut().unwrap().extend([
        json!({"id":format!("{FLOOR}:spell:front"),"kind":AbilityKind::Spell,"targets":[],"instructions":[]}),
        json!({"id":format!("{FLOOR}:static:front:n1"),
            "kind":AbilityKind::UntappedSpellManaFloor { minimum:3 },"targets":[],"instructions":[]}),
    ]);

    let mut spell = v6_land_def(SPELL,"One-Pip Spell",&[],false,blue);
    spell["card_types"] = json!(["instant"]);
    spell["colors"] = json!(["blue"]);
    spell["color_identity"] = json!(["blue"]);
    spell["mana_cost"] = json!({"generic":0,"colored":[0,1,0,0,0,0]});
    spell["abilities"] = json!([{"id":format!("{SPELL}:spell:front"),"kind":AbilityKind::Spell,
        "targets":[],"instructions":[Operation::GainLife { amount: 1 }]}]);
    let catalog = build_v6_catalog(vec![floor,island,spell]);
    for (tap_floor, expected) in [(false,3),(true,1)] {
        let mut game=v6_game(catalog.clone(), &[(FLOOR,B,Zone::Battlefield),
            (ISLAND,A,Zone::Battlefield),(ISLAND,A,Zone::Battlefield),
            (ISLAND,A,Zone::Battlefield),(SPELL,A,Zone::Hand)]);
        if tap_floor {
            pass(&mut game);
            let source=object(&game,B,"Untapped Floor Source");
            issue(&mut game, |action| matches!(action,Action::Activate { source:object,.. } if *object==source),
                |_| Selection::default());
            assert!(game.trusted_state().object(source).unwrap().tapped);
            pass(&mut game);
            // With an empty stack the prior passes advance to the next priority window.
            assert_eq!(game.decision_owner(),Some(A));
        }
        let cast = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand[0].reference;
        let result = issue(&mut game, |action| matches!(action,Action::Cast { source,.. } if *source==cast),
            |_| Selection::default());
        assert!(result.events.iter().any(|event| matches!(&event.kind,EventKind::SpellCast { seat,spent,.. }
            if *seat==A && spent==&[0,expected,0,0,0,0])));
        let saved=game.snapshot();
        let mut restored=Game::restore(catalog.clone(),saved.clone()).unwrap();
        assert_eq!(restored.snapshot(),saved);
        for _ in 0..2 { assert_eq!(pass(&mut game).events,pass(&mut restored).events); }
        assert_eq!(game.snapshot(),restored.snapshot());
        assert_eq!(game.trusted_state().player(A).unwrap().life, 41);
    }
}

#[test]
fn adventure_permanent_discount_applies_to_the_front_cast_not_the_adventure() {
    use _np_rules_native::game::artifacts::{AbilityKind, CardType, ObjectPredicate, Operation};
    use _np_rules_native::game::artifacts::action_targets::{AffectedSpellController, CastCostModifier, CastPriceRule};
    use serde_json::json;
    const REDUCER:&str="60000000-0000-4000-8000-000000000171";
    const ADVENTURE:&str="60000000-0000-4000-8000-000000000172";
    const LAND:&str="60000000-0000-4000-8000-000000000173";
    let output=json!({"timing":"priority","cost":{"mana":{"generic":0,"colored":[0,0,0,0,0,0]},
        "tap_source":true,"sacrifice_source":false},"result":{"kind":"mana",
        "value":{"kind":"fixed_bundle","value":[0,0,0,0,0,1]}}});
    let land=v6_land_def(LAND,"One Colorless Source",&[],false,output.clone());
    let mut reducer=v6_land_def(REDUCER,"Adventure Reducer",&[],false,output.clone());
    reducer["card_types"]=json!(["enchantment"]);
    reducer["mana_cost"]=json!({"generic":1,"colored":[0,0,0,0,0,0]});
    reducer["abilities"]=json!([
        {"id":format!("{REDUCER}:spell:front"),"kind":AbilityKind::Spell,"targets":[],"instructions":[]},
        {"id":format!("{REDUCER}:static:front:n1"),"kind":AbilityKind::CastCost {
            modifier:CastCostModifier {
                rule:Some(CastPriceRule::AdventurePermanent),
                predicate:ObjectPredicate {zones:vec![Zone::Stack],
                    types_any:vec![CardType::Artifact,CardType::Battle,CardType::Creature,
                        CardType::Enchantment,CardType::Planeswalker],..Default::default()},
                generic_reduction:1,generic_increase:0,affected_controller:AffectedSpellController::SourceController,
                condition:None,quantity:None,applies_to_self:false,target_condition:None,
            }
        },"targets":[],"instructions":[]}
    ]);
    let mut adventure=v6_land_def(ADVENTURE,"Permanent Half // Adventure Half",&[],false,output);
    adventure["layout"]=json!("adventure");
    adventure["card_types"]=json!(["creature"]);
    adventure["power"]=json!(2);
    adventure["toughness"]=json!(2);
    adventure["mana_cost"]=json!({"generic":1,"colored":[0,0,0,0,0,0]});
    adventure["abilities"]=json!([{"id":format!("{ADVENTURE}:spell:Permanent Half"),"kind":AbilityKind::Spell,
        "targets":[],"instructions":[]}]);
    adventure["secondary_face"]=json!({"face_id":"Adventure Half","name":"Adventure Half",
        "card_types":["instant"],"subtypes":["adventure"],"legendary":false,"basic":false,
        "snow":false,"world":false,"power":null,"toughness":null,"keywords":[],"colors":[],
        "mana_cost":{"generic":1,"colored":[0,0,0,0,0,0]},"aura_enchant":null,"saga_final_chapter":null,
        "abilities":[{"id":format!("{ADVENTURE}:spell:Adventure Half"),"kind":AbilityKind::Spell,
            "targets":[],"instructions":[Operation::GainLife { amount: 1 }]}]
    });
    let catalog=build_v6_catalog(vec![land,reducer,adventure]);
    for (face, expected_mana, expected_life) in [
        ("Permanent Half", [0; 6], 40),
        ("Adventure Half", [0, 0, 0, 0, 0, 1], 41),
    ] {
        let mut game = v6_game(catalog.clone(), &[
            (REDUCER, A, Zone::Battlefield), (LAND, A, Zone::Battlefield), (ADVENTURE, A, Zone::Hand),
        ]);
        let card = game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand[0].reference;
        let id = format!("{ADVENTURE}:spell:{face}");
        let cast = issue(&mut game, |action| matches!(action, Action::Cast { source, ability, .. }
            if *source == card && ability == &id), |_| Selection::default());
        assert!(cast.events.iter().any(|event| matches!(&event.kind, EventKind::SpellCast {
            ability, spent, .. } if ability == &id && spent == &expected_mana)));
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        for _ in 0..2 {
            assert_eq!(pass(&mut game).events, pass(&mut restored).events);
        }
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(game.observe(Viewer::Spectator).unwrap().stack.is_empty());
        assert_eq!(game.trusted_state().player(A).unwrap().life, expected_life);
    }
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
fn source_paid_mana_tap_queues_once_and_resolves_opponent_damage_after_restore() {
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
    use _np_rules_native::game::artifacts::{
        AbilityKind, ControllerRelation, ObjectPredicate, Operation, TriggerEvent,
    };
    use _np_rules_native::game::events::{
        Cardinality, CommittedTapCause, EventId, SourceRoster, SubjectRelation, Subscription,
        TapManaScope, Timing, commit_ordinary_tap, events_after,
    };
    use serde_json::json;

    let provider_id = "60000000-0000-4000-8000-000000000081";
    let other_id = "60000000-0000-4000-8000-000000000082";
    let mana = json!({
        "timing": "priority",
        "cost": { "tap_source": true, "sacrifice_source": false,
            "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] } },
        "result": { "kind": "mana",
            "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
    });
    let mut provider = v6_land_def(provider_id, "Observer Land", &[], false, mana.clone());
    provider["abilities"].as_array_mut().unwrap().push(json!({
        "id": format!("{provider_id}:triggered:front:1"),
        "kind": AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    becomes_tapped: true,
                    mana_scope: TapManaScope::PositivePaidMana,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        "targets": [],
        "instructions": [Operation::DamageBatch {
            batch: DamageBatch {
                amount: AmountExpr::Fixed(1),
                recipients: vec![RecipientRef::Opponents],
            }
        }],
    }));

    let catalog = build_v6_catalog(vec![provider, v6_land_def(other_id, "Other Land", &[], false, mana)]);
    let mut game = v6_game(
        Arc::clone(&catalog),
        &[(provider_id, A, Zone::Battlefield), (other_id, A, Zone::Battlefield)],
    );
    let source = object(&game, A, "Observer Land");
    let other = object(&game, A, "Other Land");
    let mut plain_tap = game.snapshot().restore(&catalog).unwrap();
    assert!(commit_ordinary_tap(&mut plain_tap, &catalog, source, true, CommittedTapCause::Effect)
        .unwrap().is_some());
    assert!(!events_after(&plain_tap, EventId(0)).iter()
        .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));

    let unrelated = issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == other),
        |_| Selection::default(),
    );
    assert!(!unrelated.events.iter()
        .any(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })));

    let actual = issue(
        &mut game,
        |action| matches!(action, Action::Activate { source: activated, .. } if *activated == source),
        |_| Selection::default(),
    );
    assert_eq!(actual.events.iter()
        .filter(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })).count(), 1);
    assert_eq!(game.observe(Viewer::Spectator).unwrap().stack.len(), 1);
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0, 0, 0, 0, 2, 0]);
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 40);

    let wire = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut restored = Game::restore(catalog, serde_json::from_slice(&wire).unwrap()).unwrap();
    pass(&mut restored);
    let resolved = pass(&mut restored);
    assert!(resolved.events.iter().any(|event| matches!(&event.kind,
        EventKind::Damage { source: dealer, target: DamageTarget::Player(B), dealt: 1, .. }
        if dealer.object == Some(source) && dealer.controller == A)));
    assert_eq!(restored.snapshot().state().player(A).unwrap().life, 40);
    assert_eq!(restored.snapshot().state().player(B).unwrap().life, 39);
}

#[test]
fn source_paid_mana_tap_targets_an_opponent_with_the_token_after_restore() {
    use _np_rules_native::game::artifacts::{
        AbilityKind, CardType, ControllerRelation, ObjectPredicate, Operation, RecipientRef,
        TargetRequirement, TokenDefinition, TriggerEvent,
    };
    use _np_rules_native::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, TapManaScope, Timing,
    };
    use serde_json::json;

    let provider = "60000000-0000-4000-8000-000000000083";
    let other = "60000000-0000-4000-8000-000000000084";
    let trigger = format!("{provider}:triggered:front:1");
    let token = format!("token:{trigger}:0");
    let mana = json!({
        "timing": "priority",
        "cost": { "tap_source": true, "sacrifice_source": false,
            "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] } },
        "result": { "kind": "mana",
            "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
    });
    let mut land = v6_land_def(provider, "Token Land", &[], false, mana.clone());
    land["abilities"].as_array_mut().unwrap().push(json!({
        "id": trigger,
        "kind": AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        ..Default::default()
                    },
                    becomes_tapped: true,
                    mana_scope: TapManaScope::PositivePaidMana,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })
        },
        "targets": [TargetRequirement::OpponentPlayer],
        "instructions": [Operation::CreateToken {
            token:token.clone(), count:1,
            recipient:Some(RecipientRef::AnnouncedTarget { slot:0 }),
            tapped:false, attacking:false, cleanup:None,
        }],
    }));
    let derivative = TokenDefinition {
        id: token.clone(),
        parent_card: provider.into(),
        parent_ability: trigger,
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Spirit Token".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec!["spirit".into()],
        colors: vec![],
        power: Some(1),
        toughness: Some(1),
        keywords: vec![],
        abilities: vec![],
    };
    let bytes = build_pack_bytes_with_version(6,
        vec![land, v6_land_def(other, "Other Land", &[], false, mana)],
        vec![stamp_token_value(derivative)]);
    let catalog = Arc::new(Catalog::from_json(&bytes).unwrap());
    let mut game = v6_game(catalog.clone(),
        &[(provider, A, Zone::Battlefield), (other, A, Zone::Battlefield)]);
    for (name, expected) in [("Other Land", 0), ("Token Land", 1)] {
        let source = object(&game, A, name);
        let activation = issue(&mut game,
            |action| matches!(action, Action::Activate { source: actual, .. } if *actual == source),
            |_| Selection::default());
        assert_eq!(activation.events.iter()
            .filter(|event| matches!(event.kind, EventKind::TriggerDiscovered { .. })).count(), expected);
    }
    assert_eq!(game.snapshot().state().player(A).unwrap().mana, [0, 0, 0, 0, 2, 0]);

    let wire = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut restored = Game::restore(catalog, serde_json::from_slice(&wire).unwrap()).unwrap();
    for current in [&mut game, &mut restored] {
        assert_eq!(current.decision_owner(), Some(A));
        issue(current, |action| matches!(action, Action::ChooseTriggerTargets { .. }), |offer| {
            let opponent = ChoiceValue::Target { target: Target::Player { seat:B } };
            let controller = ChoiceValue::Target { target: Target::Player { seat:A } };
            let slot = offer.choices.iter().find(|slot| slot.accepts(&opponent)).unwrap();
            assert!(!slot.accepts(&controller));
            Selection { choices: vec![ChoiceInput { slot:slot.id.clone(), values:vec![opponent] }] }
        });
        pass(current);
        pass(current);
        let snapshot = current.snapshot();
        let created: Vec<_> = snapshot.state().battlefield()
            .filter(|card| card.definition == token).collect();
        assert_eq!(created.len(), 1);
        assert_eq!((created[0].owner, created[0].controller), (B, B));
    }
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn cast_entry_returns_only_creatures_not_sacrificed_in_that_resolution_after_restore() {
    use _np_rules_native::game::artifacts::{
        AbilityKind, ObjectPredicate, Operation, TargetRequirement, TriggerEvent,
        action_targets::StackAbilityKind,
        instruction::{StackCopySource, StackCopyTargetMode},
    };
    use _np_rules_native::game::scheduler;
    use _np_rules_native::game::events::{
        Cardinality, CasterScope, InterveningCondition, SourceRoster, SubjectRelation, Subscription,
        Timing, ZoneTiming,
    };
    use serde_json::json;

    let source = "60000000-0000-4000-8000-000000000085";
    let victim = "60000000-0000-4000-8000-000000000086";
    let buried = "60000000-0000-4000-8000-000000000087";
    let copier = "60000000-0000-4000-8000-000000000088";
    let make_creature = |id: &str, name: &str| {
        let mut card = v6_land_def(id, name, &[], false, json!(null));
        card["card_types"] = json!(["creature"]);
        card["mana_cost"] = json!({ "generic":0, "colored":[0,0,0,0,0,0] });
        card["power"] = json!(3);
        card["toughness"] = json!(3);
        card["abilities"] = json!([{
            "id":format!("{id}:spell:front"),
            "kind":AbilityKind::Spell, "targets":[], "instructions":[],
        }]);
        card
    };
    let mut caster = make_creature(source, "Cast Exchange");
    caster["abilities"].as_array_mut().unwrap().push(json!({
        "id":format!("{source}:triggered:front:1"),
        "kind":AbilityKind::Triggered { event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,
            timing:Timing::Zone {
                transition:ZoneTiming::Enter, subject:SubjectRelation::Source,
                predicate:ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
                token:None, mana_value_at_most:None, equipped:None,
            },
            cardinality:Cardinality::EachMember,
            limit:None,
            intervening:Some(InterveningCondition::SourceEntryCast {
                origin:None, caster:CasterScope::Controller, spent_color:None, paid_treasure:false,
            }),
        })},
        "targets":[],
        "instructions":[Operation::SacrificeOtherBattlefieldCreatures,
            Operation::ReturnGraveyardCreaturesExceptSacrificed],
    }));
    let mut copy_spell = make_creature(copier, "Copy Trigger");
    copy_spell["card_types"] = json!(["instant"]);
    copy_spell["power"] = json!(null);
    copy_spell["toughness"] = json!(null);
    copy_spell["abilities"][0]["targets"] = json!([TargetRequirement::StackAbility {
        kind:StackAbilityKind::Triggered, source_predicate:None,
    }]);
    copy_spell["abilities"][0]["instructions"] = json!([Operation::CopyStackItem {
        source:StackCopySource::Target { slot:0 }, target_mode:StackCopyTargetMode::RetainTargetsOnly,
    }]);
    let catalog = build_v6_catalog(vec![caster, make_creature(victim, "Fresh Victim"),
        make_creature(buried, "Prior Burial"), copy_spell]);
    let mut game = v6_game(catalog.clone(), &[
        (source, A, Zone::Hand), (victim, A, Zone::Battlefield), (victim, B, Zone::Battlefield),
        (buried, A, Zone::Graveyard), (buried, B, Zone::Graveyard), (copier, A, Zone::Hand),
    ]);
    let card = object(&game, A, "Cast Exchange");
    issue(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == card),
        |_| Selection::default());
    pass(&mut game);
    pass(&mut game);
    assert_eq!(game.observe(Viewer::Spectator).unwrap().stack.len(), 1);

    let stack = scheduler::stack(game.trusted_state()).last().unwrap().id;
    let copy_spell = object(&game, A, "Copy Trigger");
    issue(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == copy_spell),
        |offer| {
            let value = ChoiceValue::Target { target: Target::Stack { stack } };
            let slot = offer.choices.iter().find(|slot| slot.accepts(&value)).unwrap();
            Selection { choices: vec![ChoiceInput { slot:slot.id.clone(), values:vec![value] }] }
        });
    pass(&mut game);
    pass(&mut game);
    assert_eq!(scheduler::stack(game.trusted_state()).len(), 2);

    let wire = serde_json::to_vec(&game.snapshot()).unwrap();
    let mut restored = Game::restore(catalog, serde_json::from_slice(&wire).unwrap()).unwrap();
    assert_eq!(pass(&mut game).events, pass(&mut restored).events);
    assert_eq!(pass(&mut game).events, pass(&mut restored).events);
    assert_eq!(game.snapshot(), restored.snapshot());

    let state = restored.trusted_state();
    assert_eq!(state.battlefield().count(), 3);
    assert!(state.battlefield().any(|card| card.definition == source));
    for owner in [A, B] {
        assert!(state.battlefield().any(|card|
            card.definition == buried && card.owner == owner && card.controller == owner));
        assert!(state.objects_in(owner, Zone::Graveyard).iter().any(|&id|
            state.card(id).unwrap().definition == victim));
    }

    assert_eq!(pass(&mut game).events, pass(&mut restored).events);
    assert_eq!(pass(&mut game).events, pass(&mut restored).events);
    assert_eq!(game.snapshot(), restored.snapshot());
    let state = restored.trusted_state();
    assert_eq!(state.battlefield().count(), 3);
    assert!(state.battlefield().any(|card| card.definition == source));
    for owner in [A, B] {
        assert!(state.battlefield().any(|card|
            card.definition == victim && card.owner == owner && card.controller == owner));
        assert!(state.objects_in(owner, Zone::Graveyard).iter().any(|&id|
            state.card(id).unwrap().definition == buried));
    }
}

#[test]
fn v6_mana_self_damage_deals_noncombat_damage_and_disables_undo_and_priority_ignore() {
    use _np_rules_native::game::events::{
        ManaProductionProposal, commit_mana_production_with_undo, prepare_mana_production,
    };
    use _np_rules_native::game::scheduler::Step;
    use _np_rules_native::game::state::ReversibleManaStamp;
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
    assert!(_np_rules_native::game::events::journal(&state).iter().any(|row| {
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
    use _np_rules_native::game::artifacts::activation::ManaOutput;
    use _np_rules_native::game::artifacts::quantity::{
        QueryDomain, QueryQuantity, QueryReduction,
    };
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
    use _np_rules_native::game::events::{
        EventError, ManaProductionProposal, prepare_mana_production,
    };
    use _np_rules_native::game::wire::ErrorCode;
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
    use _np_rules_native::game::artifacts::ManaColor;
    use _np_rules_native::game::attachments::{
        AuraEntry, AuraEntryProgress, prepare_aura_entry,
    };
    use _np_rules_native::game::events::{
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
    use _np_rules_native::game::events::{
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
    use _np_rules_native::game::artifacts::{ManaColor, ManaSpendRestriction};
    use _np_rules_native::game::events;
    use _np_rules_native::game::wire::ManaModeId;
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
    use _np_rules_native::game::artifacts::mana_rider::{
        ImmediateManaRider, ManaRiderSubject,
    };
    use _np_rules_native::game::artifacts::{CardType, ManaColor};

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

fn build_pack_bytes_with_version(
    schema_version: u16,
    cards: Vec<serde_json::Value>,
    token_definitions: Vec<serde_json::Value>,
) -> Vec<u8> {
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
        "token_definitions": token_definitions,
        "source_slots": source_slots
    });
    let mut pack_bytes = Vec::new();
    v6_canonical_json(&pack, &mut pack_bytes);
    pack["fingerprint"] = json!(v6_sha256_hex(&pack_bytes));
    serde_json::to_vec(&pack).unwrap()
}

fn stamp_token_value(
    mut token: _np_rules_native::game::artifacts::TokenDefinition,
) -> serde_json::Value {
    let mut value = serde_json::to_value(&token).unwrap();
    value.as_object_mut().unwrap().remove("definition_sha256");
    let mut canonical = Vec::new();
    v6_canonical_json(&value, &mut canonical);
    token.definition_sha256 = v6_sha256_hex(&canonical);
    serde_json::to_value(&token).unwrap()
}

#[test]
fn v6_restricted_mana_spends_on_creature_and_rejects_noncreature_with_mixed_pool() {
    use _np_rules_native::game::artifacts::{ManaColor, ManaSpendRestriction};
    use _np_rules_native::game::wire::ManaModeId;
    use serde_json::json;

    let pin = "1".repeat(64);
    let cavern_id = "60000000-0000-4000-8000-000000000101";
    let forest_id = "60000000-0000-4000-8000-000000000102";
    let creature_id = "60000000-0000-4000-8000-000000000103";
    let sorcery_id = "60000000-0000-4000-8000-000000000104";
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
        json!({
            "id": creature_id,
            "name": "Green Bear",
            "card_types": ["creature"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": 2,
            "toughness": 2,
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
        Arc::clone(&catalog),
        &[
            (cavern_id, A, Zone::Battlefield),
            (forest_id, A, Zone::Hand),
            (creature_id, A, Zone::Hand),
            (sorcery_id, A, Zone::Hand),
        ],
    );
    let cavern = object(&game, A, "Restricted Land");
    let forest_in_hand = object(&game, A, "Forest");
    let creature = object(&game, A, "Green Bear");
    let sorcery = object(&game, A, "Green Sorcery");

    issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == cavern),
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "mana_output".into(),
                values: vec![ChoiceValue::ManaOutput {
                    mode: ManaModeId::Color(ManaColor::Green),
                }],
            }],
        },
    );
    let after_restricted = serde_json::to_vec(&game.snapshot()).unwrap();
    let restricted_decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    assert!(restricted_decision.offers.iter().any(|offer| {
        matches!(offer.action, Action::Cast { source, .. } if source == creature)
    }));
    assert!(!restricted_decision.offers.iter().any(|offer| {
        matches!(offer.action, Action::Cast { source, .. } if source == sorcery)
    }));

    // Branch 1: spend restricted {G} directly on the creature spell.
    let mut creature_branch =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&after_restricted).unwrap())
            .unwrap();
    issue(
        &mut creature_branch,
        |action| matches!(action, Action::Cast { source, .. } if *source == creature),
        |_| Selection::default(),
    );
    assert_eq!(
        creature_branch.snapshot().state().player(A).unwrap().mana,
        [0; 6]
    );
    assert!(
        creature_branch
            .snapshot()
            .state()
            .mana_source_lots(A)
            .unwrap()
            .is_empty()
    );
    assert_eq!(creature_branch.observe(Viewer::Spectator).unwrap().stack.len(), 1);

    // Branch 2: play and tap Forest to add unrestricted {G}; casting the noncreature sorcery
    // must spend only the unrestricted lot and leave the restricted {G} lot intact for the creature.
    let mut mixed_branch =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&after_restricted).unwrap())
            .unwrap();
    issue(
        &mut mixed_branch,
        |action| matches!(action, Action::PlayLand { source } if *source == forest_in_hand),
        |_| Selection::default(),
    );
    let forest = object(&mixed_branch, A, "Forest");
    issue(
        &mut mixed_branch,
        |action| matches!(action, Action::Activate { source, .. } if *source == forest),
        |_| Selection::default(),
    );
    assert_eq!(
        mixed_branch.snapshot().state().mana_source_lots(A).unwrap().len(),
        2
    );
    issue(
        &mut mixed_branch,
        |action| matches!(action, Action::Cast { source, .. } if *source == sorcery),
        |_| Selection::default(),
    );
    pass(&mut mixed_branch);
    pass(&mut mixed_branch);
    assert_eq!(mixed_branch.snapshot().state().player(A).unwrap().life, 41);
    assert_eq!(
        mixed_branch.snapshot().state().player(A).unwrap().mana,
        [0, 0, 0, 0, 1, 0]
    );
    let mixed_branch_snap = mixed_branch.snapshot();
    let remaining_lots = mixed_branch_snap.state().mana_source_lots(A).unwrap();
    assert_eq!(remaining_lots.len(), 1);
    assert_eq!(remaining_lots[0].source, cavern);
    assert_eq!(
        remaining_lots[0].restriction,
        Some(ManaSpendRestriction::CreatureSpellOnly)
    );
    issue(
        &mut mixed_branch,
        |action| matches!(action, Action::Cast { source, .. } if *source == creature),
        |_| Selection::default(),
    );
    assert_eq!(
        mixed_branch.snapshot().state().player(A).unwrap().mana,
        [0; 6]
    );
    assert!(
        mixed_branch
            .snapshot()
            .state()
            .mana_source_lots(A)
            .unwrap()
            .is_empty()
    );
}

#[test]
fn v6_mana_self_damage_carve_out_admitted_in_v6_and_rejected_in_v5() {
    use _np_rules_native::game::artifacts::AbilityKind;
    use _np_rules_native::game::events::{
        ManaProductionProposal, commit_mana_production, prepare_mana_production,
    };
    use serde_json::json;
    use std::collections::BTreeSet;

    let forest_id = "60000000-0000-4000-8000-000000000201";
    let pain_id = "60000000-0000-4000-8000-000000000202";
    let plain_forest = v6_land_def(
        forest_id,
        "Forest",
        &["forest"],
        false,
        json!({
            "timing": "priority",
            "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
            "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
        }),
    );
    let pain_land = v6_land_def(
        pain_id,
        "Pain Land",
        &[],
        false,
        json!({
            "timing": "priority",
            "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
            "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } },
            "requirements": { "mana_self_damage": 1 }
        }),
    );

    // Control: schema v5 loads ordinary mana land cleanly.
    let v5_ok = build_pack_bytes_with_version(5, vec![plain_forest], Vec::new());
    assert!(Catalog::from_json(&v5_ok).is_ok());

    // Schema v5 must reject mana_self_damage.
    let v5_pain = build_pack_bytes_with_version(5, vec![pain_land.clone()], Vec::new());
    let err = Catalog::from_json(&v5_pain).unwrap_err();
    assert!(
        err.to_string().contains("schema-v6"),
        "unexpected v5 rejection error: {err}"
    );

    // Schema v6 admits the carve-out and commits both mana and noncombat self-damage.
    let v6_pain = build_pack_bytes_with_version(6, vec![pain_land], Vec::new());
    let catalog = Arc::new(Catalog::from_json(&v6_pain).unwrap());
    let ability_id = format!("{pain_id}:mana:front:0");
    let AbilityKind::Activated { activation } = &catalog.ability(&ability_id).unwrap().kind else {
        panic!("expected activated mana ability");
    };
    assert!(activation.requires_v6());
    assert!(activation.is_mana_self_damage());
    assert!(activation.validate(None).is_ok());

    let game = v6_game(Arc::clone(&catalog), &[(pain_id, A, Zone::Battlefield)]);
    let land = object(&game, A, "Pain Land");
    let mut state = game.snapshot().restore(&catalog).unwrap();
    let prepared = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: land,
            ability: ability_id,
            paid_tap: true,
            replaced_bundle: [0, 0, 0, 0, 1, 0],
            input_spent: None,
            restriction: None,
        },
        &BTreeSet::new(),
    )
    .unwrap();
    let receipt = commit_mana_production(&mut state, &catalog, prepared).unwrap();
    assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 0, 1, 0]);
    assert_eq!(state.player(A).unwrap().life, 39);
    assert!(_np_rules_native::game::events::journal(&state).iter().any(|row| {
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
fn v6_snow_mana_funding_allocates_snow_lot_and_preserves_non_snow_lot() {
    use _np_rules_native::game::artifacts::activation_requirements::{
        ActivationPriceOption, PriceOptionId,
    };
    use _np_rules_native::game::artifacts::ManaCost;
    use serde_json::json;

    let pin = "1".repeat(64);
    let snow_id = "60000000-0000-4000-8000-000000000301";
    let plain_id = "60000000-0000-4000-8000-000000000302";
    let relic_id = "60000000-0000-4000-8000-000000000303";
    let mana_spec = json!({
        "timing": "priority",
        "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
        "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
    });
    let snow_price = ActivationPriceOption {
        id: PriceOptionId(0),
        mana: ManaCost {
            generic: 0,
            colored: [0; 6],
        },
        life: 0,
        snow: 1,
    };
    let catalog = build_v6_catalog(vec![
        v6_land_def(snow_id, "Snow-Covered Forest", &["forest"], true, mana_spec.clone()),
        v6_land_def(plain_id, "Forest", &["forest"], false, mana_spec),
        json!({
            "id": relic_id,
            "name": "Snow Relic",
            "card_types": ["artifact"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": [],
            "color_identity": [],
            "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
            "abilities": [
                {
                    "id": format!("{relic_id}:spell:front"),
                    "kind": { "kind": "spell" },
                    "targets": [],
                    "instructions": []
                },
                {
                    "id": format!("{relic_id}:ab:snow"),
                    "kind": {
                        "kind": "activated",
                        "activation": {
                            "timing": "priority",
                            "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": false, "sacrifice_source": false },
                            "result": { "kind": "stack" },
                            "requirements": {
                                "price_options": [snow_price]
                            }
                        }
                    },
                    "targets": [],
                    "instructions": [{ "op": "gain_life", "amount": 1 }]
                }
            ],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
    ]);

    // Non-snow mana alone cannot fund the {S} activation.
    let non_snow_only = v6_game(
        Arc::clone(&catalog),
        &[(plain_id, A, Zone::Battlefield), (relic_id, A, Zone::Battlefield)],
    );
    let relic = object(&non_snow_only, A, "Snow Relic");
    let decision = non_snow_only.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    assert!(!decision.offers.iter().any(|offer| {
        matches!(&offer.action, Action::Activate { source, .. } if *source == relic)
    }));

    // With both snow and non-snow {G} in the pool, paying {S} must consume the snow
    // lot and preserve the non-snow lot.
    let mut mixed = v6_game(
        Arc::clone(&catalog),
        &[
            (snow_id, A, Zone::Battlefield),
            (plain_id, A, Zone::Battlefield),
            (relic_id, A, Zone::Battlefield),
        ],
    );
    let snow_land = object(&mixed, A, "Snow-Covered Forest");
    let plain_land = object(&mixed, A, "Forest");
    let relic = object(&mixed, A, "Snow Relic");
    issue(
        &mut mixed,
        |action| matches!(action, Action::Activate { source, .. } if *source == snow_land),
        |_| Selection::default(),
    );
    issue(
        &mut mixed,
        |action| matches!(action, Action::Activate { source, .. } if *source == plain_land),
        |_| Selection::default(),
    );
    assert_eq!(mixed.snapshot().state().player(A).unwrap().mana, [0, 0, 0, 0, 2, 0]);
    assert_eq!(mixed.snapshot().state().mana_source_lots(A).unwrap().len(), 2);

    issue(
        &mut mixed,
        |action| matches!(action, Action::Activate { source, ability } if *source == relic && ability.ends_with(":ab:snow")),
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "price_option".into(),
                values: vec![ChoiceValue::Option {
                    id: "price_0".into(),
                }],
            }],
        },
    );
    pass(&mut mixed);
    pass(&mut mixed);
    assert_eq!(mixed.snapshot().state().player(A).unwrap().life, 41);
    assert_eq!(mixed.snapshot().state().player(A).unwrap().mana, [0, 0, 0, 0, 1, 0]);
    let mixed_snap = mixed.snapshot();
    let remaining = mixed_snap.state().mana_source_lots(A).unwrap();
    assert_eq!(remaining.len(), 1);
    assert!(!remaining[0].snow);
    assert_eq!(remaining[0].source, plain_land);

    let saved = serde_json::to_vec(&mixed.snapshot()).unwrap();
    let reopened = Game::restore(catalog, serde_json::from_slice(&saved).unwrap()).unwrap();
    assert_eq!(
        reopened.snapshot().state().mana_source_lots(A).unwrap(),
        remaining
    );
}

#[test]
fn v6_gold_token_sacrifice_only_five_color_profile_and_runtime_gap() {
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardType, ManaColor, ManaColorDomain,
        ManaCost, ManaOutput, Operation, TokenDefinition,
    };
    use _np_rules_native::game::events::{
        EventError, ManaProductionProposal, prepare_mana_production,
    };
    use _np_rules_native::game::state::ObjectKind;
    use serde_json::json;
    use std::collections::BTreeSet;

    let pin = "1".repeat(64);
    let maker_id = "60000000-0000-4000-8000-000000000401";
    let spell_id = format!("{maker_id}:spell:front");
    let token_id = format!("token:{spell_id}:0");
    let ability_id = format!("{token_id}:mana:0");

    let gold_token = TokenDefinition {
        id: token_id.clone(),
        parent_card: maker_id.into(),
        parent_ability: spell_id.clone(),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Gold Token".into(),
        card_types: vec![CardType::Artifact],
        legendary: false,
        subtypes: vec!["gold".into()],
        colors: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        abilities: vec![AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::OneFrom(
                        ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                    )),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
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
    };
    assert!(!gold_token.validate_for_pack(4));
    assert!(gold_token.validate_for_pack(5));
    assert!(gold_token.validate_for_pack(6));

    let create_op = serde_json::to_value(Operation::CreateToken {
        token: token_id.clone(),
        count: 1,
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    })
    .unwrap();
    let maker_card = json!({
        "id": maker_id,
        "name": "Make Gold",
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
        "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": [{
            "id": spell_id,
            "kind": { "kind": "spell" },
            "targets": [],
            "instructions": [create_op]
        }],
        "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
    });
    let bytes = build_pack_bytes_with_version(6, vec![maker_card], vec![stamp_token_value(gold_token)]);
    let catalog = Arc::new(Catalog::from_json(&bytes).unwrap());
    let loaded = catalog.token(&token_id).unwrap();
    assert!(loaded.token);
    assert!(catalog.validate_deck(&[loaded.id.clone()], &[]).is_err());
    let AbilityKind::Activated { activation } = &loaded.abilities[0].kind else {
        panic!("Gold token must carry its activated mana ability");
    };
    assert!(activation.is_tap_sacrifice_mana());
    assert!(!activation.cost.tap_source);
    assert!(activation.cost.sacrifice_source);
    assert!(matches!(
        &activation.result,
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
            if colors.as_slice() == &ManaColor::ALL[..5]
    ));

    let mut game = v6_game(Arc::clone(&catalog), &[(maker_id, A, Zone::Hand)]);
    let make_gold = object(&game, A, "Make Gold");
    issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == make_gold),
        |_| Selection::default(),
    );
    pass(&mut game);
    pass(&mut game);
    let state = game.snapshot().restore(&catalog).unwrap();
    let gold = state
        .cards()
        .find(|card| {
            card.owner == A
                && card.zone == Zone::Battlefield
                && card.kind == ObjectKind::Token
                && card.definition == token_id
        })
        .unwrap()
        .reference();

    // Gold (`tap_source: false, sacrifice_source: true`) succeeds with `paid_tap: false`
    // and still fails closed with `Unsupported` if the caller falsely claims `paid_tap: true`.
    let prepared = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: gold,
            ability: ability_id.clone(),
            paid_tap: false,
            replaced_bundle: [0, 0, 0, 0, 1, 0],
            input_spent: None,
            restriction: None,
        },
        &BTreeSet::new(),
    )
    .expect("gold token sacrifice-only mana production should succeed");
    assert_eq!(prepared.recipient(), A);
    assert!(!prepared.can_ignore_in_priority());
    assert_eq!(prepared.lots().len(), 1);
    let lot = &prepared.lots()[0];
    assert_eq!(lot.provider, gold);
    assert_eq!(lot.ability, ability_id);
    assert_eq!(lot.bundle, [0, 0, 0, 0, 1, 0]);
    assert_eq!(lot.restriction, None);
    assert!(!lot.snow);
    assert!(!lot.treasure);

    let err = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: gold,
            ability: ability_id.clone(),
            paid_tap: true,
            replaced_bundle: [0, 0, 0, 0, 1, 0],
            input_spent: None,
            restriction: None,
        },
        &BTreeSet::new(),
    )
    .unwrap_err();
    assert!(matches!(err, EventError::Unsupported(_)));
}

#[test]
fn v6_mana_observer_resolution_payment_and_cold_save_reopen_consistency() {
    use _np_rules_native::game::artifacts::{
        ManaColor, ManaCost, ManaSpendRestriction, Operation, TargetRequirement,
    };
    use _np_rules_native::game::events;
    use _np_rules_native::game::scheduler::{SchedulerEvent, stack};
    use _np_rules_native::game::wire::ManaModeId;
    use serde_json::json;

    let pin = "1".repeat(64);
    let cavern_id = "60000000-0000-4000-8000-000000000501";
    let snow_id = "60000000-0000-4000-8000-000000000502";
    let island_id = "60000000-0000-4000-8000-000000000503";
    let bear_id = "60000000-0000-4000-8000-000000000504";
    let counter_id = "60000000-0000-4000-8000-000000000505";

    let stack_target = serde_json::to_value(TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    })
    .unwrap();
    let counter_op = serde_json::to_value(Operation::CounterUnlessPaid {
        target: 0,
        price: ManaCost {
            generic: 1,
            colored: [0; 6],
        },
    })
    .unwrap();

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
        v6_land_def(
            snow_id,
            "Snow-Covered Forest",
            &["forest"],
            true,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] } }
            }),
        ),
        v6_land_def(
            island_id,
            "Island",
            &["island"],
            false,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 1, 0, 0, 0, 0] } }
            }),
        ),
        json!({
            "id": bear_id,
            "name": "Zero Bear",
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
            "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{bear_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": []
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
        json!({
            "id": counter_id,
            "name": "Tax Counter",
            "card_types": ["instant"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": ["blue"],
            "color_identity": ["blue"],
            "mana_cost": { "generic": 0, "colored": [0, 1, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{counter_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [stack_target],
                "instructions": [counter_op]
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
    ]);

    let mut game = v6_game(
        Arc::clone(&catalog),
        &[
            (cavern_id, A, Zone::Battlefield),
            (snow_id, A, Zone::Battlefield),
            (bear_id, A, Zone::Hand),
            (island_id, B, Zone::Battlefield),
            (counter_id, B, Zone::Hand),
        ],
    );
    let cavern = object(&game, A, "Restricted Land");
    let snow_land = object(&game, A, "Snow-Covered Forest");
    let bear = object(&game, A, "Zero Bear");
    let counter = object(&game, B, "Tax Counter");

    // Hold a restricted {G} lot in A's pool while casting Zero Bear; Tax Counter's
    // resolution payment must not spend it and must instead tap Snow-Covered Forest.
    issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == cavern),
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "mana_output".into(),
                values: vec![ChoiceValue::ManaOutput {
                    mode: ManaModeId::Color(ManaColor::Green),
                }],
            }],
        },
    );
    issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == bear),
        |_| Selection::default(),
    );
    let bear_stack = stack(game.snapshot().state())[0].id;
    pass(&mut game);
    assert_eq!(game.decision_owner(), Some(B));
    issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == counter),
        |offer| {
            let value = ChoiceValue::Target {
                target: Target::Stack { stack: bear_stack },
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
    pass(&mut game);
    pass(&mut game);
    assert_eq!(game.decision_owner(), Some(A));

    let held = serde_json::to_vec(&game.snapshot()).unwrap();
    let expected_decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();

    // Branch 1: decline after cold save/reopen; Zero Bear is countered and restricted {G} stays.
    let mut declined =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&held).unwrap()).unwrap();
    assert_eq!(
        declined.observe(Viewer::Seat(A)).unwrap().decision.unwrap(),
        expected_decision
    );
    let decline_transition = issue(
        &mut declined,
        |action| *action == Action::Choose,
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option {
                    id: "decline".into(),
                }],
            }],
        },
    );
    assert!(decline_transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::Scheduler(SchedulerEvent::StackCountered { stack, .. }) if stack == bear_stack
    )));
    assert_eq!(
        declined.snapshot().state().card(bear.id).unwrap().zone,
        Zone::Graveyard
    );
    let declined_snap = declined.snapshot();
    let declined_lots = declined_snap.state().mana_source_lots(A).unwrap();
    assert_eq!(declined_lots.len(), 1);
    assert_eq!(declined_lots[0].source, cavern);
    assert_eq!(
        declined_lots[0].restriction,
        Some(ManaSpendRestriction::CreatureSpellOnly)
    );

    // Branch 2: pay after cold save/reopen; Snow-Covered Forest pays {1}, restricted {G} stays,
    // and a second cold save/reopen stays byte-for-byte consistent.
    let mut paid =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&held).unwrap()).unwrap();
    let pay_transition = issue(
        &mut paid,
        |action| *action == Action::Choose,
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: "pay".into() }],
            }],
        },
    );
    assert!(pay_transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::ManaProduced {
            seat: A,
            source,
            snow: true,
            bundle: [0, 0, 0, 0, 1, 0],
            ..
        } if source == snow_land
    )));
    assert!(pay_transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::ResolutionManaPaid {
            payer: A,
            spent: [0, 0, 0, 0, 1, 0],
            target_spell: Some(target),
            ..
        } if target == bear_stack
    )));
    let paid_snap = paid.snapshot();
    let paid_lots = paid_snap.state().mana_source_lots(A).unwrap();
    assert_eq!(paid_lots.len(), 1);
    assert_eq!(paid_lots[0].source, cavern);
    assert_eq!(
        paid_lots[0].restriction,
        Some(ManaSpendRestriction::CreatureSpellOnly)
    );

    let after_pay = serde_json::to_vec(&paid.snapshot()).unwrap();
    let mut reopened =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&after_pay).unwrap()).unwrap();
    assert_eq!(serde_json::to_vec(&reopened.snapshot()).unwrap(), after_pay);
    assert_eq!(
        reopened.snapshot().state().mana_source_lots(A).unwrap(),
        paid_lots
    );
    assert_eq!(
        events::journal(reopened.snapshot().state()),
        events::journal(paid.snapshot().state())
    );
    pass(&mut reopened);
    pass(&mut reopened);
    assert_eq!(
        reopened.snapshot().state().card(bear.id).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
fn counter_unless_paid_amount_dynamic_query_paid_declined_and_zero() {
    use _np_rules_native::game::artifacts::quantity::{
        AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
    };
    use _np_rules_native::game::artifacts::{
        ObjectPredicate, Operation, TargetRequirement,
    };
    use _np_rules_native::game::scheduler::{SchedulerEvent, stack};
    use serde_json::json;

    let pin = "2".repeat(64);
    let forest_id = "60000000-0000-4000-8000-000000000601";
    let island_id = "60000000-0000-4000-8000-000000000602";
    let bear_id = "60000000-0000-4000-8000-000000000603";
    let counter_id = "60000000-0000-4000-8000-000000000604";
    let gy_card_id = "60000000-0000-4000-8000-000000000605";

    let stack_target = serde_json::to_value(TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    })
    .unwrap();
    let counter_op = serde_json::to_value(Operation::CounterUnlessPaidAmount {
        target: 0,
        result: None,
        amount: AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        },
    })
    .unwrap();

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
            island_id,
            "Island",
            &["island"],
            false,
            json!({
                "timing": "priority",
                "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] }, "tap_source": true, "sacrifice_source": false },
                "result": { "kind": "mana", "value": { "kind": "fixed_bundle", "value": [0, 1, 0, 0, 0, 0] } }
            }),
        ),
        json!({
            "id": bear_id,
            "name": "Zero Bear",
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
            "mana_cost": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{bear_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": []
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
        json!({
            "id": gy_card_id,
            "name": "Spent Card",
            "card_types": ["sorcery"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": ["blue"],
            "color_identity": ["blue"],
            "mana_cost": { "generic": 0, "colored": [0, 1, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{gy_card_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [],
                "instructions": [Operation::Draw { amount: 1 }]
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
        json!({
            "id": counter_id,
            "name": "Dynamic Winds",
            "card_types": ["instant"],
            "legendary": false,
            "basic": false,
            "token": false,
            "subtypes": [],
            "power": null,
            "toughness": null,
            "keywords": [],
            "colors": ["blue"],
            "color_identity": ["blue"],
            "mana_cost": { "generic": 0, "colored": [0, 1, 0, 0, 0, 0] },
            "abilities": [{
                "id": format!("{counter_id}:spell:front"),
                "kind": { "kind": "spell" },
                "targets": [stack_target],
                "instructions": [counter_op]
            }],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
        }),
    ]);

    // Case 1: Controller B has 1 card in graveyard -> dynamic price {1} at resolution.
    let mut game = v6_game(
        Arc::clone(&catalog),
        &[
            (forest_id, A, Zone::Battlefield),
            (bear_id, A, Zone::Hand),
            (island_id, B, Zone::Battlefield),
            (counter_id, B, Zone::Hand),
            (gy_card_id, B, Zone::Graveyard),
        ],
    );
    let bear = object(&game, A, "Zero Bear");
    let counter = object(&game, B, "Dynamic Winds");
    issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == bear),
        |_| Selection::default(),
    );
    let bear_stack = stack(game.snapshot().state())[0].id;
    pass(&mut game);
    issue(
        &mut game,
        |action| matches!(action, Action::Cast { source, .. } if *source == counter),
        |offer| {
            let value = ChoiceValue::Target {
                target: Target::Stack { stack: bear_stack },
            };
            let slot = offer.choices.iter().find(|s| s.accepts(&value)).unwrap();
            Selection {
                choices: vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![value],
                }],
            }
        },
    );
    pass(&mut game);
    pass(&mut game);
    assert_eq!(game.decision_owner(), Some(A));

    let held = serde_json::to_vec(&game.snapshot()).unwrap();

    // Branch 1a: Decline -> Zero Bear is countered.
    let mut declined =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&held).unwrap()).unwrap();
    let decline_transition = issue(
        &mut declined,
        |action| *action == Action::Choose,
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option {
                    id: "decline".into(),
                }],
            }],
        },
    );
    assert!(decline_transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::Scheduler(SchedulerEvent::StackCountered { stack, .. }) if stack == bear_stack
    )));
    assert_eq!(
        declined.snapshot().state().card(bear.id).unwrap().zone,
        Zone::Graveyard
    );

    // Branch 1b: Pay -> Forest taps for {1}, Zero Bear resolves to battlefield.
    let mut paid =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&held).unwrap()).unwrap();
    let pay_transition = issue(
        &mut paid,
        |action| *action == Action::Choose,
        |_| Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: "pay".into() }],
            }],
        },
    );
    assert!(pay_transition.events.iter().any(|row| matches!(
        row.kind,
        EventKind::ResolutionManaPaid {
            payer: A,
            spent: [0, 0, 0, 0, 1, 0],
            target_spell: Some(target),
            ..
        } if target == bear_stack
    )));
    pass(&mut paid);
    pass(&mut paid);
    assert_eq!(
        paid.snapshot().state().card(bear.id).unwrap().zone,
        Zone::Battlefield
    );

    // Case 2: Controller B has 0 cards in graveyard -> dynamic price {0} still requires acknowledgment (CR 118.5).
    let mut zero_game = v6_game(
        Arc::clone(&catalog),
        &[
            (bear_id, A, Zone::Hand),
            (island_id, B, Zone::Battlefield),
            (counter_id, B, Zone::Hand),
        ],
    );
    let zero_bear = object(&zero_game, A, "Zero Bear");
    let zero_counter = object(&zero_game, B, "Dynamic Winds");
    issue(
        &mut zero_game,
        |action| matches!(action, Action::Cast { source, .. } if *source == zero_bear),
        |_| Selection::default(),
    );
    let zero_bear_stack = stack(zero_game.snapshot().state())[0].id;
    pass(&mut zero_game);
    issue(
        &mut zero_game,
        |action| matches!(action, Action::Cast { source, .. } if *source == zero_counter),
        |offer| {
            let value = ChoiceValue::Target {
                target: Target::Stack { stack: zero_bear_stack },
            };
            let slot = offer.choices.iter().find(|s| s.accepts(&value)).unwrap();
            Selection {
                choices: vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![value],
                }],
            }
        },
    );
    pass(&mut zero_game);
    pass(&mut zero_game);
    assert_eq!(zero_game.decision_owner(), Some(A));
    let snapshot = zero_game.snapshot();
    let pending_stack = stack(snapshot.state());
    assert_eq!(pending_stack.len(), 2);
    assert_eq!(pending_stack[0].id, zero_bear_stack);
    let saved = serde_json::to_vec(&snapshot).unwrap();
    let answer = |id: &str| Selection {
        choices: vec![ChoiceInput {
            slot: "resolution_payment".into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }],
    };

    let mut zero_declined =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&saved).unwrap()).unwrap();
    let declined = issue(
        &mut zero_declined, |action| *action == Action::Choose, |_| answer("decline"),
    );
    assert!(declined.events.iter().any(|row| matches!(
        row.kind,
        EventKind::Scheduler(SchedulerEvent::StackCountered { stack, .. }) if stack == zero_bear_stack
    )));
    assert_eq!(
        zero_declined.snapshot().state().card(zero_bear.id).unwrap().zone,
        Zone::Graveyard
    );

    let mut zero_game =
        Game::restore(Arc::clone(&catalog), serde_json::from_slice(&saved).unwrap()).unwrap();
    let paid = issue(&mut zero_game, |action| *action == Action::Choose, |_| answer("pay"));
    assert!(paid.events.iter().any(|row| matches!(
        row.kind,
        EventKind::ResolutionManaPaid {
            payer: A, spent: [0, 0, 0, 0, 0, 0], target_spell: Some(target), ..
        } if target == zero_bear_stack
    )));
    let snapshot = zero_game.snapshot();
    let remaining = stack(snapshot.state());
    assert_eq!(remaining.len(), 1);
    assert_eq!(remaining[0].id, zero_bear_stack);
    pass(&mut zero_game);
    pass(&mut zero_game);
    assert_eq!(
        zero_game.snapshot().state().card(zero_bear.id).unwrap().zone,
        Zone::Battlefield
    );
}

#[test]
fn v6_start_your_engines_damage_queues_source_free_speed_and_restores_before_resolution() {
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
    use _np_rules_native::game::artifacts::{AbilityKind, Operation};
    use serde_json::json;

    let id = "60000000-0000-4000-8000-000000000041";
    let mut starter = v6_land_def(id, "Starter", &[], false, json!({
        "timing": "priority",
        "cost": { "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
            "tap_source": true, "sacrifice_source": false },
        "result": { "kind": "stack" }
    }));
    starter["abilities"][0]["instructions"] = json!([Operation::DamageBatch {
        batch: DamageBatch {
            amount: AmountExpr::Fixed(1),
            recipients: vec![RecipientRef::Opponents],
        },
    }]);
    starter["abilities"].as_array_mut().unwrap().push(json!({
        "id": format!("{id}:static:starter"),
        "kind": AbilityKind::StartYourEngines,
        "targets": [],
        "instructions": [],
    }));
    // Like Rising Chicane, the land has its own printed mana ability.
    let damage_ability = format!("{id}:activated:front:0");
    starter["abilities"][0]["id"] = json!(damage_ability.clone());
    starter["abilities"].as_array_mut().unwrap().push(json!({
        "id": format!("{id}:mana:front:1"),
        "kind": {
            "kind": "activated",
            "activation": {
                "timing": "priority",
                "cost": {"mana":{"generic":0,"colored":[0,0,0,0,0,0]},"tap_source":true,"sacrifice_source":false},
                "result": {"kind":"mana","value":{"kind":"fixed_bundle","value":[0,0,0,0,0,1]}}
            }
        },
        "targets": [],
        "instructions": []
    }));
    let catalog = build_v6_catalog(vec![starter]);
    let mut game = v6_game(catalog.clone(), &[(id, A, Zone::Battlefield)]);
    assert_eq!(game.observe(Viewer::Spectator).unwrap().player(A).unwrap().speed, Some(1));
    let land = object(&game, A, "Starter");
    issue(&mut game, |action| matches!(
        action, Action::Activate { source, ability } if *source == land && *ability == damage_ability
    ), |_| Selection::default());
    pass(&mut game);
    let damage = pass(&mut game);
    assert!(damage.events.iter().any(|row| matches!(
        row.kind, EventKind::Damage { target: DamageTarget::Player(B), dealt: 1, .. }
    )));
    let observation = game.observe(Viewer::Spectator).unwrap();
    let [speed] = observation.stack.as_slice() else { panic!("one inherent speed trigger"); };
    assert_eq!(speed.source, None);
    assert_eq!(speed.name.as_deref(), Some("Increase speed"));
    assert_eq!(observation.player(A).unwrap().speed, Some(1));

    let wire = serde_json::to_value(game.snapshot()).unwrap();
    let assert_rejected = |tampered, expected| {
        let saved = serde_json::from_value(tampered).expect("the forged snapshot still decodes");
        let error = Game::restore(catalog.clone(), saved)
            .err()
            .expect("a malformed inherent trigger must fail restore");
        assert_eq!(error.code, _np_rules_native::game::wire::ErrorCode::InvalidState);
        assert!(error.detail.ends_with(expected), "unexpected refusal: {}", error.detail);
    };

    // The damage is a genuine event but is not the committed life-loss receipt
    // that authorized this inherent trigger.
    let damage_event = damage.events.iter().find(|row| matches!(
        row.kind, EventKind::Damage { target: DamageTarget::Player(B), dealt: 1, .. }
    )).unwrap().id;
    let mut wrong_life_receipt = wire.clone();
    wrong_life_receipt["state"]["scheduler"]["stack"][0]["trigger_context"]["event"] = json!(damage_event);
    assert_rejected(wrong_life_receipt, "inherent speed trigger has invalid provenance");

    // A scheduler-owned trigger cannot carry an authored instruction result,
    // even when the result's fields deserialize and point at real event IDs.
    let mut false_prior_result = wire.clone();
    let stack = &mut false_prior_result["state"]["scheduler"]["stack"][0];
    stack["previous_effect_result"] = json!({
        "stack": stack["id"],
        "actor": A,
        "authored": {"root": 0, "children": []},
        "result": {"owner_library_shuffle": {"departure": damage_event, "shuffle": damage_event}},
    });
    assert_rejected(false_prior_result, "invalid inherent speed stack entry");

    let mut wrong_program = wire.clone();
    wrong_program["state"]["scheduler"]["stack"][0]["object"]["program"]["ability"] = json!(damage_ability);
    assert_rejected(wrong_program, "invalid inherent speed stack entry");

    let mut restored = Game::restore(catalog, serde_json::from_value(wire).unwrap()).unwrap();
    assert_eq!(pass(&mut restored).events, pass(&mut game).events);
    let resolution = pass(&mut restored);
    assert_eq!(resolution.events, pass(&mut game).events);
    assert_eq!(serde_json::to_value(restored.snapshot()).unwrap(),
        serde_json::to_value(game.snapshot()).unwrap());
    assert!(resolution.events.iter().any(|row| matches!(
        row.kind, EventKind::PlayerSpeedChanged { seat: A, before: Some(1), after: 2 }
    )));
    assert_eq!(restored.observe(Viewer::Spectator).unwrap().player(A).unwrap().speed, Some(2));
    assert_eq!(restored.observe(Viewer::Spectator).unwrap().player(B).unwrap().speed, None);
}

#[test]
fn printed_graveyard_cast_appears_only_at_max_speed_and_survives_restore() {
    use _np_rules_native::game::artifacts::{AbilityKind, CastPermission, Operation};
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
    use _np_rules_native::game::scheduler::{self, Step};
    use serde_json::json;

    const STARTER: &str = "60000000-0000-4000-8000-000000000141";
    const SPELL: &str = "60000000-0000-4000-8000-000000000142";
    let activation = json!({
        "timing":"priority",
        "cost":{"mana":{"generic":0,"colored":[0,0,0,0,0,0]},"tap_source":true,"sacrifice_source":false},
        "result":{"kind":"stack"}
    });
    let mut starter = v6_land_def(STARTER, "Speed Starter", &[], false, activation.clone());
    let damage = format!("{STARTER}:activated:front:0");
    starter["abilities"][0]["id"] = json!(damage);
    starter["abilities"][0]["instructions"] = json!([Operation::DamageBatch {
        batch: DamageBatch { amount: AmountExpr::Fixed(1), recipients: vec![RecipientRef::Opponents] },
    }]);
    starter["abilities"].as_array_mut().unwrap().extend([
        json!({"id":format!("{STARTER}:static:starter"),"kind":AbilityKind::StartYourEngines,
            "targets":[],"instructions":[]}),
        json!({"id":format!("{STARTER}:mana:front:1"),"kind":{"kind":"activated","activation":{
            "timing":"priority","cost":{"mana":{"generic":0,"colored":[0,0,0,0,0,0]},
                "tap_source":true,"sacrifice_source":false},
            "result":{"kind":"mana","value":{"kind":"fixed_bundle","value":[0,0,0,0,0,1]}}
        }},"targets":[],"instructions":[]}),
    ]);
    // The graveyard permission is a scoped permanent ability, as on Lightwheel Enhancements.
    let mut spell = v6_land_def(SPELL, "Max Speed Enchantment", &[], false, activation);
    spell["card_types"] = json!(["enchantment"]);
    spell["mana_cost"] = json!({"generic":0,"colored":[0,0,0,0,0,0]});
    spell["abilities"] = json!([
        {"id":format!("{SPELL}:spell:front"),"kind":AbilityKind::Spell,"targets":[],"instructions":[]},
        {"id":format!("{SPELL}:static:cast"),"kind":AbilityKind::CastPermission {
            permission:CastPermission::PrintedPublicZones { zones:vec![Zone::Graveyard],requires_max_speed:true },
        },"targets":[],"instructions":[]},
        {"id":format!("{SPELL}:static:max-speed"),"kind":AbilityKind::MaxSpeedScope {
            child_ability_id: format!("{SPELL}:static:cast"),
        },"targets":[],"instructions":[]},
    ]);
    let catalog = build_v6_catalog(vec![starter,spell]);
    let mut cards = vec![(STARTER,A,Zone::Battlefield),(SPELL,A,Zone::Graveyard)];
    for seat in [A,B] {
        cards.extend(std::iter::repeat_n((STARTER,seat,Zone::Library), 5));
    }
    let mut game = v6_game(catalog.clone(), &cards);
    let land = object(&game,A,"Speed Starter");
    let exhumed = game.trusted_state().card(game.trusted_state().objects_in(A,Zone::Graveyard)[0])
        .unwrap().reference();
    let cast = |action: &Action| matches!(action, Action::Cast {source,..} if *source == exhumed);
    let offered = |game:&Game| game.observe(Viewer::Seat(A)).unwrap().decision
        .is_some_and(|d| d.offers.iter().any(|offer| cast(&offer.action)));
    assert_eq!(game.observe(Viewer::Spectator).unwrap().player(A).unwrap().speed, Some(1));
    assert!(!offered(&game));
    for speed in 2..=4 {
        let turn = scheduler::turn(game.trusted_state()).number;
        issue(&mut game, |action| matches!(action, Action::Activate {source,ability}
            if *source == land && ability == &damage), |_| Selection::default());
        pass(&mut game);
        pass(&mut game);
        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.observe(Viewer::Spectator).unwrap().player(A).unwrap().speed, Some(speed));
        assert_eq!(offered(&game), speed == 4);
        if speed != 4 {
            for _ in 0..75 {
                let next = scheduler::turn(game.trusted_state());
                if next.number > turn && next.active == A && next.step == Step::PrecombatMain {
                    break;
                }
                pass(&mut game);
            }
            let now = scheduler::turn(game.trusted_state());
            assert!(now.number > turn && now.active == A && now.step == Step::PrecombatMain);
        }
    }
    let announced = issue(&mut game, cast, |_| Selection::default());
    assert!(announced.events.iter().any(|event| matches!(&event.kind,
        EventKind::SpellCast { origin: Zone::Graveyard, ability, .. }
        if ability == &format!("{SPELL}:spell:front"))));
    let saved = game.snapshot();
    let mut restored = Game::restore(catalog, saved.clone()).unwrap();
    assert_eq!(restored.snapshot(),saved);
    for _ in 0..2 {
        assert_eq!(pass(&mut game).events,pass(&mut restored).events);
    }
    assert_eq!(game.snapshot(),restored.snapshot());
    assert_eq!(game.trusted_state().card(exhumed.id).unwrap().zone, Zone::Battlefield);
}

#[test]
fn v6_skip_actor_untap_adds_mana_skips_one_untap_then_untaps_normally() {
    use _np_rules_native::game::events::{
        ManaProductionProposal, commit_mana_production_with_undo, prepare_mana_production,
    };
    use _np_rules_native::game::scheduler::Step;
    use _np_rules_native::game::state::ReversibleManaStamp;
    use std::collections::BTreeSet;

    let land_id = "60000000-0000-4000-8000-000000000093";
    let catalog = build_v6_catalog(vec![v6_land_def(
        land_id,
        "Mogg Hollows",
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
                "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 1, 0, 0] }
            },
            "requirements": {
                "skip_actor_untap": true
            }
        }),
    )]);
    let mut cards = vec![(land_id, A, Zone::Battlefield)];
    for seat in [A, B] {
        cards.extend([(land_id, seat, Zone::Library); 3]);
    }
    let mut game = v6_game(Arc::clone(&catalog), &cards);
    let land = object(&game, A, "Mogg Hollows");
    let ability = format!("{land_id}:mana:front:0");
    let mut state = game.snapshot().restore(&catalog).unwrap();
    let prepared = prepare_mana_production(
        &state,
        &catalog,
        &ManaProductionProposal {
            actor: A,
            source: land,
            ability: ability.clone(),
            paid_tap: true,
            replaced_bundle: [0, 0, 0, 1, 0, 0],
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
    assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 1, 0, 0]);
    assert!(state.card(land.id).unwrap().tapped);
    assert_eq!(state.card(land.id).unwrap().skip_untap_for, BTreeSet::from([A]));

    // Use the normal activation path, then persist the pending untap skip.
    issue(
        &mut game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        |_| Selection::default(),
    );
    let snap = game.snapshot();
    assert_eq!(snap.state().card(land.id).unwrap().skip_untap_for, BTreeSet::from([A]));
    assert_eq!(snap.state().player(A).unwrap().mana, [0, 0, 0, 1, 0, 0]);
    game = Game::restore(Arc::clone(&catalog), snap).unwrap();

    // This fixture has two players, no extra turns, no attackers and no blockers.
    let next_own_turn = |game: &mut Game| {
        let expected = game.trusted_state().turn_sequence() + 2;
        for _ in 0..64 {
            if game.trusted_state().turn_sequence() == expected {
                assert_eq!(game.trusted_state().active_player(), A);
                return;
            }
            issue(
                game,
                |action| matches!(action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers),
                |_| Selection::default(),
            );
        }
        panic!("did not reach player A's expected turn {expected}");
    };
    next_own_turn(&mut game);
    let after_first = game.snapshot();
    assert!(
        after_first.state().card(land.id).unwrap().tapped,
        "land must stay tapped during controller's next untap step"
    );
    assert!(after_first.state().card(land.id).unwrap().skip_untap_for.is_empty());

    // Advance until player A begins the following turn (second untap step untaps normally).
    next_own_turn(&mut game);
    let after_second = game.snapshot();
    assert!(
        !after_second.state().card(land.id).unwrap().tapped,
        "land must untap normally on the following turn"
    );
}
