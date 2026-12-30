#![cfg(feature = "native-game")]

use _quorune_rules_native::game::events::{EventKind, journal};
use _quorune_rules_native::game::sba::SbaEvent;
use _quorune_rules_native::game::state::{
    AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef,
    SeatId, Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, Selection, Target,
};
use _quorune_rules_native::game::{Catalog, ErrorCode, Game, Viewer};
use ring::digest::{SHA256, digest};
use serde_json::json;
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const LEGEND: &str = "41000000-0000-0000-0000-000000000001";
const ZERO: &str = "41000000-0000-0000-0000-000000000002";

fn fixture_catalog() -> Arc<Catalog> {
    let pin = "1".repeat(64);
    let creature = |id: &str, name: &str, legendary: bool, toughness: i32, keywords: &[&str]| {
        json!({
            "id": id, "name": name, "card_types": ["creature"], "legendary": legendary,
            "basic": false, "token": false, "subtypes": [], "power": 2, "toughness": toughness,
            "keywords": keywords, "color_identity": [],
            "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
            "abilities": [{ "id": format!("{id}:spell"), "kind": { "kind": "spell" },
                            "targets": [], "instructions": [] }],
            "static_modifiers": [],
            "source": { "oracle_source_hash": pin, "rulings_source_hash": pin,
                        "card_program_fingerprint": pin, "commander_legal": true }
        })
    };
    let mut pack = json!({
        "schema_version": 1,
        "provenance": {
            "source_revision": "0".repeat(40), "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2, "profile": "commander_review",
            "rules_source_sha256": pin, "oracle_source_sha256": pin, "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin, "capability_evidence_fingerprint": pin
        },
        "cards": [creature(LEGEND, "Legend witness", true, 2, &["indestructible"]),
                  creature(ZERO, "Zero toughness witness", false, 0, &["indestructible"])],
        "decks": []
    });
    let bytes = serde_json::to_vec(&pack).unwrap();
    let fingerprint: String = digest(&SHA256, &bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    pack["fingerprint"] = fingerprint.into();
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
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

fn fixture(catalog: Arc<Catalog>, cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "native-sba-witness".into(),
            seed: 27,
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

fn current(game: &Game) -> Decision {
    let actor = game
        .decision_owner()
        .expect("live mandatory choice or priority");
    game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap()
}

fn command(game: &Game, matching: impl Fn(&Action) -> bool, choices: Vec<ChoiceInput>) -> Command {
    let current = current(game);
    let offer = current
        .offers
        .iter()
        .find(|offer| matching(&offer.action))
        .unwrap_or_else(|| panic!("missing action in {:?}", current.offers));
    Command {
        pilot: current.actor,
        decision_id: current.id,
        expected_revision: current.revision,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn choose_object(slot: &str, object: ObjectRef) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: vec![ChoiceValue::Target {
            target: Target::Object { object },
        }],
    }
}

fn bytes(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).unwrap()
}

#[test]
fn state_based_legend_choices_are_apnap_and_commit_with_other_mandatory_moves() {
    let catalog = fixture_catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        vec![
            fixture_card(LEGEND, A, Zone::Battlefield),
            fixture_card(LEGEND, A, Zone::Battlefield),
            fixture_card(LEGEND, B, Zone::Battlefield),
            fixture_card(LEGEND, B, Zone::Battlefield),
            fixture_card(ZERO, B, Zone::Battlefield),
        ],
    );
    let state = game.snapshot();
    let a_cards: Vec<_> = state
        .state()
        .cards()
        .filter(|c| c.owner == A)
        .map(|c| c.reference())
        .collect();
    let b_cards: Vec<_> = state
        .state()
        .cards()
        .filter(|c| c.owner == B && c.definition == LEGEND)
        .map(|c| c.reference())
        .collect();
    let zero = state
        .state()
        .cards()
        .find(|c| c.definition == ZERO)
        .unwrap()
        .reference();
    assert_eq!(game.decision_owner(), Some(A));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());

    let wrong = command(
        &game,
        |action| *action == Action::Choose,
        vec![choose_object("keep_legend", b_cards[0])],
    );
    let before = bytes(&game);
    assert_eq!(
        game.submit(&wrong).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(bytes(&game), before);

    let a_keeps = command(
        &game,
        |action| *action == Action::Choose,
        vec![choose_object("keep_legend", a_cards[1])],
    );
    let alias = state.state().object(a_cards[1]).unwrap().public_ref.clone();
    game.submit(&a_keeps).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    assert!(game.observe(Viewer::Seat(A)).unwrap().decision.is_none());

    let page_before_b = serde_json::to_value(
        game.event_page(Viewer::Seat(B), 0, 200, false, None)
            .unwrap(),
    )
    .unwrap();
    let announcement = page_before_b["events"]
        .as_array()
        .unwrap()
        .iter()
        .find(|event| event["code"] == "state_based.choice_announced")
        .expect("B can observe A's public keep before choosing");
    assert_eq!(announcement["actor"], "A");
    assert_eq!(announcement["public_ref"], alias);
    assert_eq!(announcement["selection"], "keep_legend");
    assert!(announcement.get("object").is_none());

    let before_stale = bytes(&game);
    assert_eq!(
        game.submit(&a_keeps).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    assert_eq!(bytes(&game), before_stale);
    for object in [a_cards[0], b_cards[0], zero] {
        assert_eq!(
            game.snapshot().state().object(object).unwrap().zone,
            Zone::Battlefield
        );
    }
    let checkpoint: Snapshot = serde_json::from_slice(&bytes(&game)).unwrap();
    let mut restored = Game::restore(catalog, checkpoint).unwrap();
    assert_eq!(restored.decision_owner(), Some(B));
    let restored_page = serde_json::to_value(
        restored
            .event_page(Viewer::Seat(B), 0, 200, false, None)
            .unwrap(),
    )
    .unwrap();
    assert_eq!(restored_page, page_before_b);
    let b_keeps = command(
        &game,
        |action| *action == Action::Choose,
        vec![choose_object("keep_legend", b_cards[1])],
    );
    let transition = game.submit(&b_keeps).unwrap();
    restored.submit(&b_keeps).unwrap();
    assert_eq!(bytes(&game), bytes(&restored));
    let actual_moves: Vec<_> = transition
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::ZoneChanged {
                from: Some(object),
                destination: Zone::Graveyard,
                ..
            } => Some(object),
            _ => None,
        })
        .collect();
    assert_eq!(actual_moves, [a_cards[0], b_cards[0], zero]);
    for object in [a_cards[1], b_cards[1]] {
        assert_eq!(
            game.snapshot().state().object(object).unwrap().zone,
            Zone::Battlefield
        );
    }
    assert_eq!(game.decision_owner(), Some(A));
    assert!(
        current(&game)
            .offers
            .iter()
            .any(|offer| offer.action == Action::Pass)
    );
}

fn real_pack() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("set the pinned M2 card pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn named(catalog: &Catalog, name: &str) -> String {
    catalog
        .cards()
        .find(|definition| definition.name == name)
        .unwrap_or_else(|| panic!("{name} is absent from the pinned M2 pack"))
        .id
        .clone()
}

fn activate_mana(game: &mut Game, source: ObjectRef) {
    let activation = command(
        game,
        |action| {
            matches!(
                action, Action::Activate { source: offered, .. } if *offered == source
            )
        },
        Vec::new(),
    );
    game.submit(&activation).unwrap();
}

fn cast_and_resolve(game: &mut Game, definition: &str, target: Option<ObjectRef>) {
    let state = game.snapshot();
    let source = state
        .state()
        .cards()
        .find(|card| {
            card.controller == A && card.zone == Zone::Hand && card.definition == definition
        })
        .unwrap()
        .reference();
    let choices = target
        .into_iter()
        .map(|object| choose_object("target_0", object))
        .collect();
    let cast = command(
        game,
        |action| matches!(action, Action::Cast { source: offered, .. } if *offered == source),
        choices,
    );
    game.submit(&cast).unwrap();
    resolve_stack(game);
}

fn resolve_stack(game: &mut Game) {
    for _ in 0..8 {
        let pass = command(game, |action| *action == Action::Pass, Vec::new());
        game.submit(&pass).unwrap();
        if game.snapshot().state().player(A).unwrap().in_game
            && _quorune_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty()
        {
            return;
        }
    }
    panic!("fixture spell failed to settle");
}

#[test]
#[ignore = "requires the audited native V2 mechanic roster"]
fn real_goblin_and_soldier_deaths_cease_without_a_second_zone_move() {
    let catalog = real_pack();
    for (producer, token_type, mana) in [
        ("Dragon Fodder", "goblin", "Mountain"),
        ("Raise the Alarm", "soldier", "Plains"),
    ] {
        let producer = named(&catalog, producer);
        let bolt = named(&catalog, "Lightning Bolt");
        let mountain = named(&catalog, "Mountain");
        let producer_land = named(&catalog, mana);
        let mut game = fixture(
            Arc::clone(&catalog),
            vec![
                fixture_card(&producer, A, Zone::Hand),
                fixture_card(&bolt, A, Zone::Hand),
                fixture_card(&producer_land, A, Zone::Battlefield),
                fixture_card(&producer_land, A, Zone::Battlefield),
                fixture_card(&mountain, A, Zone::Battlefield),
            ],
        );
        let starting = game.snapshot();
        let lands: Vec<_> = starting
            .state()
            .cards()
            .filter(|card| card.zone == Zone::Battlefield && card.controller == A)
            .map(|card| card.reference())
            .collect();
        assert_eq!(lands.len(), 3);
        activate_mana(&mut game, lands[0]);
        activate_mana(&mut game, lands[1]);
        cast_and_resolve(&mut game, &producer, None);
        let state = game.snapshot();
        let tokens: Vec<_> = state
            .state()
            .cards()
            .filter(|card| {
                card.kind == ObjectKind::Token && card.zone == Zone::Battlefield && card.owner == A
            })
            .collect();
        assert_eq!(tokens.len(), 2);
        assert_ne!(tokens[0].reference(), tokens[1].reference());
        for token in &tokens {
            let definition = catalog.card(&token.definition).unwrap();
            assert!(
                definition
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(token_type))
            );
            assert_eq!((definition.power, definition.toughness), (Some(1), Some(1)));
        }
        let first = tokens[0].reference();
        let second = tokens[1].reference();
        activate_mana(&mut game, lands[2]);
        let before = game.snapshot().state().timestamp();
        cast_and_resolve(&mut game, &bolt, Some(first));
        let snapshot = game.snapshot();
        let state = snapshot.state();
        assert!(state.card(first.id).is_none());
        assert!(state.object(second).is_ok());
        assert_eq!(
            state.timestamp(),
            before + 3,
            "cast, target death and spell arrival only"
        );
        let arrivals: Vec<_> = journal(state)
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::ZoneChanged {
                    from: Some(prev),
                    to: Some(to),
                    destination: Zone::Graveyard,
                    ..
                } if prev == first => Some(to),
                _ => None,
            })
            .collect();
        assert_eq!(arrivals.len(), 1);
        let death = arrivals[0];
        assert_eq!(death.incarnation, first.incarnation + 1);
        assert!(journal(state).iter().any(|event| matches!(event.kind,
            EventKind::StateBased(SbaEvent::ObjectCeased {
                object, owner: A, origin: Zone::Graveyard,
            }) if object == death)));
        assert!(!journal(state).iter().any(|event| matches!(event.kind,
            EventKind::ZoneChanged { from: Some(object), destination: Zone::Outside, .. } if object == death)));
        Game::restore(Arc::clone(&catalog), snapshot).unwrap();
    }
}

#[test]
#[ignore = "requires the audited native V2 mechanic roster"]
fn real_bonesplitter_remains_on_the_battlefield_after_its_creature_dies() {
    let catalog = real_pack();
    let bonesplitter = named(&catalog, "Bonesplitter");
    let nighthawk = named(&catalog, "Vampire Nighthawk");
    let mountain = named(&catalog, "Mountain");
    let bolt = named(&catalog, "Lightning Bolt");
    let mut game = fixture(
        Arc::clone(&catalog),
        vec![
            fixture_card(&bonesplitter, A, Zone::Battlefield),
            fixture_card(&nighthawk, A, Zone::Battlefield),
            fixture_card(&mountain, A, Zone::Battlefield),
            fixture_card(&mountain, A, Zone::Battlefield),
            fixture_card(&bolt, A, Zone::Hand),
        ],
    );
    let initial = game.snapshot();
    let state = initial.state();
    let equipment = state
        .cards()
        .find(|card| card.definition == bonesplitter)
        .unwrap()
        .reference();
    let creature = state
        .cards()
        .find(|card| card.definition == nighthawk)
        .unwrap()
        .reference();
    let lands: Vec<_> = state
        .cards()
        .filter(|card| card.definition == mountain)
        .map(|card| card.reference())
        .collect();
    activate_mana(&mut game, lands[0]);
    let equip = command(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
        vec![choose_object("target_0", creature)],
    );
    game.submit(&equip).unwrap();
    resolve_stack(&mut game);
    let equipped = game.snapshot();
    assert_eq!(
        equipped.state().object(equipment).unwrap().attached_to,
        Some(AttachmentTarget::Object(creature))
    );
    assert!(
        equipped
            .state()
            .object(creature)
            .unwrap()
            .attachments
            .contains(&equipment)
    );
    let stats = _quorune_rules_native::game::layers::current_characteristics(
        equipped.state(),
        &catalog,
        creature,
    )
    .unwrap()
    .unwrap();
    assert_eq!((stats.power, stats.toughness), (Some(4), Some(3)));
    activate_mana(&mut game, lands[1]);
    cast_and_resolve(&mut game, &bolt, Some(creature));
    let snapshot = game.snapshot();
    let state = snapshot.state();
    let equipment_after = state.object(equipment).unwrap();
    assert_eq!(equipment_after.zone, Zone::Battlefield);
    assert!(equipment_after.attached_to.is_none());
    let creature_after = state.card(creature.id).unwrap();
    assert_eq!(creature_after.zone, Zone::Graveyard);
    assert!(creature_after.attachments.is_empty());
    assert!(
        !journal(state)
            .iter()
            .any(|event| matches!(event.kind, EventKind::StateBased(
        SbaEvent::Detached { object, .. }) if object == equipment))
    );
    Game::restore(catalog, snapshot).unwrap();
}
