#![cfg(feature = "native-game")]

use _np_rules_native::game::events::{EventKind, journal};
use _np_rules_native::game::sba::SbaEvent;
use _np_rules_native::game::state::{
    AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef,
    SeatId, Snapshot, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, Selection, Target,
};
use _np_rules_native::game::{Catalog, ErrorCode, Game, Viewer};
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
            && _np_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty()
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
    let stats = _np_rules_native::game::layers::current_characteristics(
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

mod v6_sba_witnesses {
    use _np_rules_native::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog,
        ControllerRelation, CounterKind, Keyword, ManaCost, ObjectPredicate, Operation,
        TargetRequirement, TriggerEvent,
    };
    use _np_rules_native::game::events::{
        self, Cardinality, EventKind, SourceRoster, SubjectRelation, Subscription, Timing,
        TriggerProgress, ZoneProposal, ZoneTiming, journal,
    };
    use _np_rules_native::game::sba::{self, SbaChoice, SbaEvent, SbaProgress, SbaSelection};
    use _np_rules_native::game::scheduler::apnap_order;
    use _np_rules_native::game::state::{
        AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult, ObjectKind,
        ObjectRef, SeatId, Snapshot, State, Zone,
    };
    use _np_rules_native::game::Game;
    use _np_rules_native::state_based;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const D: SeatId = SeatId(3);

    const BEAR: &str = "63000000-0000-0000-0000-000000000001";
    const INDESTRUCTIBLE: &str = "63000000-0000-0000-0000-000000000002";
    const ZERO_TOUGH: &str = "63000000-0000-0000-0000-000000000003";
    const LEGEND_A: &str = "63000000-0000-0000-0000-000000000004";
    const LEGEND_B: &str = "63000000-0000-0000-0000-000000000005";
    const WORLD_A: &str = "63000000-0000-0000-0000-000000000006";
    const WORLD_B: &str = "63000000-0000-0000-0000-000000000007";
    const PLANESWALKER: &str = "63000000-0000-0000-0000-000000000008";
    const BATTLE: &str = "63000000-0000-0000-0000-000000000009";
    const EQUIPMENT: &str = "63000000-0000-0000-0000-00000000000a";
    const SAGA: &str = "63000000-0000-0000-0000-00000000000b";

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
        "3".repeat(64)
    }

    fn provenance() -> CardProvenance {
        let hash = pin();
        CardProvenance {
            oracle_source_hash: hash.clone(),
            rulings_source_hash: hash.clone(),
            card_program_fingerprint: hash,
            commander_legal: true,
        }
    }

    fn spell_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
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
        let expected = TargetRequirement::Object {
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
            && ability.targets.as_slice() == [expected]
            && matches!(ability.instructions.as_slice(), [Operation::AttachSource { target: 0 }])
    }

    fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Arc<Catalog> {
        let hash = pin();
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_card_rows = raw_cards.as_array().unwrap();
        let mut slot_cards = Vec::with_capacity(cards.len());
        for (card, raw_card) in cards.iter().zip(raw_card_rows) {
            let raw_abilities = raw_card["abilities"].as_array().unwrap();
            let mut slots = Vec::new();
            for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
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
            "token_definitions": [],
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn creature_def(
        id: &str,
        name: &str,
        legendary: bool,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(id)],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn world_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: true,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(id)],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn planeswalker_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Planeswalker],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell_ability(id),
                AbilityDefinition {
                    id: format!("{id}:loyalty"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Loyalty,
                            amount: 3,
                            required_type: Some(IntrinsicCounterType::Planeswalker),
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
                },
            ],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn battle_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Battle],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            saga_final_chapter: None,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell_ability(id),
                AbilityDefinition {
                    id: format!("{id}:defense"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Defense,
                            amount: 3,
                            required_type: Some(IntrinsicCounterType::Battle),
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
                },
                AbilityDefinition {
                    id: format!("{id}:etb"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Zone {
                                transition: ZoneTiming::Enter,
                                subject: SubjectRelation::Source,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    ..ObjectPredicate::default()
                                },
                                token: None,
                                mana_value_at_most: None,
                                equipped: None,
                            },
                            cardinality: Cardinality::EachMember,
                            limit: None,
                            intervening: None,
                        }),
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::GainLife { amount: 1 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: provenance(),
        }
    }

    fn saga_def(id: &str, name: &str) -> CardDefinition {
        CardDefinition {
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
            saga_final_chapter: None,
            subtypes: vec!["saga".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell_ability(id),
                AbilityDefinition {
                    id: format!("{id}:lore"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Lore,
                            amount: 1,
                            required_type: Some(IntrinsicCounterType::Saga),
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
                },
                AbilityDefinition {
                    id: format!("{id}:etb"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Zone {
                                transition: ZoneTiming::Enter,
                                subject: SubjectRelation::Source,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    ..ObjectPredicate::default()
                                },
                                token: None,
                                mana_value_at_most: None,
                                equipped: None,
                            },
                            cardinality: Cardinality::EachMember,
                            limit: None,
                            intervening: None,
                        }),
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::GainLife { amount: 1 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: provenance(),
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
                spell_ability(id),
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
            source: provenance(),
        }
    }

    fn card(definition: &str, owner: SeatId, zone: Zone, commander: bool) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander,
        }
    }

    fn make_state(catalog: &Arc<Catalog>, seats: usize, cards: Vec<FixtureCard>) -> State {
        let labels = ["A", "B", "C", "D"];
        let game = Game::from_checked_fixture(
            Arc::clone(catalog),
            Fixture {
                game_id: "v6-sba-witness".into(),
                seed: 303,
                first_player: A,
                config: GameConfig::default(),
                players: (0..seats)
                    .map(|idx| FixturePlayer {
                        label: labels[idx].into(),
                        life: 40,
                    })
                    .collect(),
                cards,
            },
        )
        .unwrap();
        game.snapshot().restore(catalog).unwrap()
    }

    fn mutate_state(catalog: &Catalog, state: &State, edit: impl FnOnce(&mut Value)) -> State {
        let mut raw = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
        edit(&mut raw["state"]);
        serde_json::from_value::<Snapshot>(raw)
            .unwrap()
            .restore(catalog)
            .unwrap()
    }

    fn set_counters(state_json: &mut Value, object: ObjectRef, counters: Value) {
        let ts = state_json["timestamp"].as_u64().unwrap().max(1);
        state_json["timestamp"] = json!(ts);
        let key = object.id.0.to_string();
        let mut stamps = serde_json::Map::new();
        for name in counters.as_object().unwrap().keys() {
            stamps.insert(name.clone(), json!(ts));
        }
        state_json["cards"][&key]["counters"] = counters;
        state_json["cards"][&key]["counter_timestamps"] = Value::Object(stamps);
    }

    fn drive_elimination(catalog: &Arc<Catalog>, state: &State, seats: usize) -> Game {
        let mut game =
            Game::restore(Arc::clone(catalog), state.snapshot(catalog.fingerprint())).unwrap();
        for _ in 0..seats {
            if game.decision_owner().is_none() {
                break;
            }
            let pass = super::command(
                &game,
                |action| matches!(action, super::Action::Pass | super::Action::DeclareAttackers),
                Vec::new(),
            );
            game.submit(&pass).unwrap();
        }
        game
    }

    #[test]
    fn player_loss_checks_zero_life_empty_draw_poison_and_commander_damage() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            LEGEND_A,
            "Commander Body",
            true,
            2,
            2,
            Vec::new(),
        )]);
        let base = make_state(
            &catalog,
            2,
            vec![card(LEGEND_A, A, Zone::Battlefield, true)],
        );
        let cmd_id = base
            .cards()
            .next()
            .unwrap()
            .commander
            .expect("commander designation");

        // Zero or negative life defeats.
        let mut zero_life = mutate_state(&catalog, &base, |s| {
            s["players"][1]["life"] = json!(0);
        });
        let zero_life_before = zero_life.clone();
        let apnap = apnap_order(&zero_life);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &zero_life, &apnap).unwrap() else {
            panic!("0 life must defeat player");
        };
        assert_eq!(sba::commit(&catalog, &mut zero_life, plan).unwrap().defeated, vec![B]);
        let eliminated = drive_elimination(&catalog, &zero_life_before, 2);
        assert!(eliminated.snapshot().state().player(A).unwrap().in_game);
        assert!(!eliminated.snapshot().state().player(B).unwrap().in_game);

        // Attempted empty-library draw defeats.
        let mut empty_draw = mutate_state(&catalog, &base, |s| {
            s["players"][1]["attempted_empty_draw"] = json!(true);
        });
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &empty_draw, &apnap).unwrap() else {
            panic!("empty draw must defeat player");
        };
        assert_eq!(sba::commit(&catalog, &mut empty_draw, plan).unwrap().defeated, vec![B]);

        // Poison 9 is stable; poison 10 defeats.
        let poison_9 = mutate_state(&catalog, &base, |s| {
            s["players"][1]["poison"] = json!(9);
        });
        assert_eq!(sba::prepare(&catalog, &poison_9, &apnap).unwrap(), SbaProgress::Stable);
        let mut poison_10 = mutate_state(&catalog, &base, |s| {
            s["players"][1]["poison"] = json!(10);
        });
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &poison_10, &apnap).unwrap() else {
            panic!("10 poison must defeat player");
        };
        assert_eq!(sba::commit(&catalog, &mut poison_10, plan).unwrap().defeated, vec![B]);

        // Commander damage 20 is stable; 21 defeats.
        let cmd_key = cmd_id.0.0.to_string();
        let cmd_20 = mutate_state(&catalog, &base, |s| {
            s["players"][1]["commander_damage"] = json!({ cmd_key.clone(): 20 });
        });
        assert_eq!(sba::prepare(&catalog, &cmd_20, &apnap).unwrap(), SbaProgress::Stable);
        let mut cmd_21 = mutate_state(&catalog, &base, |s| {
            s["players"][1]["commander_damage"] = json!({ cmd_key: 21 });
        });
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &cmd_21, &apnap).unwrap() else {
            panic!("21 commander damage must defeat player");
        };
        assert_eq!(sba::commit(&catalog, &mut cmd_21, plan).unwrap().defeated, vec![B]);
    }

    #[test]
    fn simultaneous_multiplayer_elimination_removes_all_defeated_seats_in_apnap_order() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Filler",
            false,
            2,
            2,
            Vec::new(),
        )]);
        let base = make_state(&catalog, 4, Vec::new());
        let mut state = mutate_state(&catalog, &base, |s| {
            s["players"][1]["life"] = json!(0);
            s["players"][2]["poison"] = json!(10);
            s["players"][3]["attempted_empty_draw"] = json!(true);
        });
        let state_before = state.clone();
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("simultaneous losses must be ready");
        };
        let committed = sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(committed.defeated, vec![B, C, D]);
        let eliminated = drive_elimination(&catalog, &state_before, 4);
        assert!(eliminated.snapshot().state().player(A).unwrap().in_game);
        for seat in [B, C, D] {
            assert!(!eliminated.snapshot().state().player(seat).unwrap().in_game);
        }
    }

    #[test]
    fn token_cleanup_ceases_off_battlefield_token_with_object_ceased_event() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Token Body",
            false,
            1,
            1,
            Vec::new(),
        )]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(BEAR, A, Zone::Battlefield, false),
                card(BEAR, A, Zone::Graveyard, false),
            ],
        );
        let source_ref = base
            .cards()
            .find(|c| c.zone == Zone::Battlefield)
            .unwrap()
            .reference();
        let token_ref = base
            .cards()
            .find(|c| c.zone == Zone::Graveyard)
            .unwrap()
            .reference();
        let mut state = mutate_state(&catalog, &base, |s| {
            let key = token_ref.id.0.to_string();
            s["cards"][&key]["kind"] = serde_json::to_value(ObjectKind::Token).unwrap();
            s["cards"][&key]["physical"] = Value::Null;
            s["cards"][&key]["copied_token_form"] = json!({
                "definition": BEAR,
                "source": source_ref,
            });
        });
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("token in graveyard must cease");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert!(state.card(token_ref.id).is_none());
        assert!(journal(&state).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::ObjectCeased {
                object,
                origin: Zone::Graveyard,
                owner: A,
            }) if object == token_ref
        )));
    }

    #[test]
    fn zero_toughness_lethal_and_deathtouch_respect_indestructible() {
        let catalog = fixture_catalog_v6(vec![
            creature_def(BEAR, "Normal Bear", false, 2, 2, Vec::new()),
            creature_def(
                INDESTRUCTIBLE,
                "Indestructible Bear",
                false,
                2,
                2,
                vec![Keyword::Indestructible],
            ),
            creature_def(
                ZERO_TOUGH,
                "Indestructible Zero",
                false,
                2,
                0,
                vec![Keyword::Indestructible],
            ),
        ]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(BEAR, A, Zone::Battlefield, false),
                card(INDESTRUCTIBLE, A, Zone::Battlefield, false),
                card(ZERO_TOUGH, A, Zone::Battlefield, false),
            ],
        );
        let refs: Vec<_> = base.cards().map(|c| c.reference()).collect();
        let (normal, indest, zero) = (refs[0], refs[1], refs[2]);
        let mut state = mutate_state(&catalog, &base, |s| {
            s["cards"][&normal.id.0.to_string()]["marked_damage"] = json!(1);
            s["cards"][&normal.id.0.to_string()]["deathtouch_damage"] = json!(true);
            s["cards"][&indest.id.0.to_string()]["marked_damage"] = json!(5);
            s["cards"][&indest.id.0.to_string()]["deathtouch_damage"] = json!(true);
        });
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("expected lethal/deathtouch/0-toughness SBA");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(state.card(normal.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.card(zero.id).unwrap().zone, Zone::Graveyard);
        let indest_after = state.object(indest).unwrap();
        assert_eq!(indest_after.zone, Zone::Battlefield);
        assert!(!indest_after.deathtouch_damage);
    }

    #[test]
    fn planeswalker_zero_loyalty_goes_to_graveyard_and_one_loyalty_survives() {
        let catalog = fixture_catalog_v6(vec![planeswalker_def(PLANESWALKER, "Test PW")]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(PLANESWALKER, A, Zone::Hand, false),
                card(PLANESWALKER, B, Zone::Hand, false),
            ],
        );
        let pw_a_hand = base.cards().find(|c| c.owner == A).unwrap().reference();
        let pw_b_hand = base.cards().find(|c| c.owner == B).unwrap().reference();
        let mut entered = base.clone();
        let prop_a =
            ZoneProposal::for_object(&entered, pw_a_hand, Zone::Battlefield, Some(A)).unwrap();
        let pw_a = events::move_zone(&mut entered, &catalog, prop_a)
            .unwrap()
            .object;
        let prop_b =
            ZoneProposal::for_object(&entered, pw_b_hand, Zone::Battlefield, Some(B)).unwrap();
        let pw_b = events::move_zone(&mut entered, &catalog, prop_b)
            .unwrap()
            .object;
        let mut state = mutate_state(&catalog, &entered, |s| {
            set_counters(s, pw_a, json!({}));
            set_counters(s, pw_b, json!({ "loyalty": 1 }));
        });
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("0-loyalty PW must go to graveyard");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(state.card(pw_a.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.object(pw_b).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn distinct_legend_names_do_not_collide_under_legend_rule() {
        let catalog = fixture_catalog_v6(vec![
            creature_def(LEGEND_A, "Legend One", true, 2, 2, Vec::new()),
            creature_def(LEGEND_B, "Legend Two", true, 2, 2, Vec::new()),
        ]);
        let state = make_state(
            &catalog,
            2,
            vec![
                card(LEGEND_A, A, Zone::Battlefield, false),
                card(LEGEND_B, A, Zone::Battlefield, false),
            ],
        );
        let apnap = apnap_order(&state);
        assert_eq!(sba::prepare(&catalog, &state, &apnap).unwrap(), SbaProgress::Stable);
    }

    #[test]
    fn world_rule_keeps_newest_removes_ties_and_ignores_phased_out() {
        let catalog = fixture_catalog_v6(vec![
            world_def(WORLD_A, "World A"),
            world_def(WORLD_B, "World B"),
        ]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(WORLD_A, A, Zone::Hand, false),
                card(WORLD_B, B, Zone::Hand, false),
            ],
        );
        let wa_hand = base.cards().find(|c| c.definition == WORLD_A).unwrap().reference();
        let wb_hand = base.cards().find(|c| c.definition == WORLD_B).unwrap().reference();
        let mut entered = base.clone();
        let prop_a =
            ZoneProposal::for_object(&entered, wa_hand, Zone::Battlefield, Some(A)).unwrap();
        let wa = events::move_zone(&mut entered, &catalog, prop_a)
            .unwrap()
            .object;
        let prop_b =
            ZoneProposal::for_object(&entered, wb_hand, Zone::Battlefield, Some(B)).unwrap();
        let wb = events::move_zone(&mut entered, &catalog, prop_b)
            .unwrap()
            .object;

        // Distinct timestamps: newer survives, older goes to graveyard.
        let mut ordered = mutate_state(&catalog, &entered, |s| {
            let ts = s["timestamp"].as_u64().unwrap().max(1);
            s["timestamp"] = json!(ts + 10);
            s["cards"][&wa.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 3);
            s["cards"][&wb.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 7);
        });
        let apnap = apnap_order(&ordered);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &ordered, &apnap).unwrap() else {
            panic!("older world must leave");
        };
        sba::commit(&catalog, &mut ordered, plan).unwrap();
        assert_eq!(ordered.card(wa.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(ordered.object(wb).unwrap().zone, Zone::Battlefield);

        // Exact tie removes both.
        let mut tied = mutate_state(&catalog, &entered, |s| {
            let ts = s["timestamp"].as_u64().unwrap().max(1);
            s["timestamp"] = json!(ts + 10);
            s["cards"][&wa.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 5);
            s["cards"][&wb.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 5);
        });
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &tied, &apnap).unwrap() else {
            panic!("tied worlds must both leave");
        };
        sba::commit(&catalog, &mut tied, plan).unwrap();
        assert_eq!(tied.card(wa.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(tied.card(wb.id).unwrap().zone, Zone::Graveyard);

        // Phased-out world is ignored.
        let phased = mutate_state(&catalog, &entered, |s| {
            let ts = s["timestamp"].as_u64().unwrap().max(1);
            s["timestamp"] = json!(ts + 10);
            s["cards"][&wa.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 3);
            s["cards"][&wb.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 7);
            s["cards"][&wb.id.0.to_string()]["phased_out"] = json!(true);
            s["cards"][&wb.id.0.to_string()]["phasing_record"] = json!({
                "return_seat": B.0,
                "remembered_attachment": null,
                "return_rule": { "kind": "untap" },
                "departed_ready": false,
            });
        });
        assert_eq!(sba::prepare(&catalog, &phased, &apnap).unwrap(), SbaProgress::Stable);
    }

    #[test]
    fn illegal_equipment_detaches_without_leaving_battlefield() {
        let catalog = fixture_catalog_v6(vec![
            equipment_def(EQUIPMENT, "Bad Equip"),
            creature_def(BEAR, "Target Bear", false, 2, 2, Vec::new()),
            world_def(WORLD_A, "Noncreature Permanent"),
        ]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(EQUIPMENT, A, Zone::Battlefield, false),
                card(BEAR, A, Zone::Battlefield, false),
                card(WORLD_A, A, Zone::Battlefield, false),
            ],
        );
        let eq = base.cards().find(|c| c.definition == EQUIPMENT).unwrap().reference();
        let bear = base.cards().find(|c| c.definition == BEAR).unwrap().reference();
        let noncreature = base.cards().find(|c| c.definition == WORLD_A).unwrap().reference();
        let mut state = mutate_state(&catalog, &base, |s| {
            let ts = s["timestamp"].as_u64().unwrap().max(1);
            s["timestamp"] = json!(ts);
            // Equipment attached to a noncreature permanent is illegal and must detach (CR 704.5n).
            s["cards"][&eq.id.0.to_string()]["attached_to"] =
                serde_json::to_value(AttachmentTarget::Object(noncreature)).unwrap();
            s["cards"][&eq.id.0.to_string()]["attachment_timestamp"] = json!(ts);
            s["cards"][&noncreature.id.0.to_string()]["attachments"] = json!([eq]);
        });
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("equipment attached to noncreature permanent must detach");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(state.object(eq).unwrap().zone, Zone::Battlefield);
        assert!(state.object(eq).unwrap().attached_to.is_none());
        assert_eq!(state.object(bear).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.object(noncreature).unwrap().zone, Zone::Battlefield);
        assert!(state.object(noncreature).unwrap().attachments.is_empty());
        assert!(journal(&state).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::Detached { object, target })
                if object == eq && target == AttachmentTarget::Object(noncreature)
        )));
    }

    #[test]
    fn opposed_plus_one_and_minus_one_counters_annihilate_in_pairs() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Counter Bear",
            false,
            2,
            2,
            Vec::new(),
        )]);
        let base = make_state(&catalog, 2, vec![card(BEAR, A, Zone::Battlefield, false)]);
        let bear = base.cards().next().unwrap().reference();
        let mut state = mutate_state(&catalog, &base, |s| {
            set_counters(s, bear, json!({ "+1/+1": 3, "-1/-1": 2 }));
        });
        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("opposing counters must annihilate");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(state.counter_count(bear, "+1/+1").unwrap(), 1);
        assert_eq!(state.counter_count(bear, "-1/-1").unwrap(), 0);
        assert!(journal(&state).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::OpposedCountersCanceled { object, each: 2 })
                if object == bear
        )));
    }

    #[test]
    fn saga_final_chapter_sacrifice_waits_for_pending_trigger() {
        assert!(!state_based::saga_final_chapter_sacrifice(2, 3, false));
        assert!(!state_based::saga_final_chapter_sacrifice(3, 3, true));
        assert!(state_based::saga_final_chapter_sacrifice(3, 3, false));
        assert!(state_based::saga_final_chapter_sacrifice(4, 3, false));
        assert!(!state_based::saga_final_chapter_sacrifice(3, 0, false));
    }

    #[test]
    fn battle_zero_defense_waits_for_pending_trigger_and_reassigns_protector() {
        let catalog = fixture_catalog_v6(vec![battle_def(BATTLE, "Test Siege")]);
        let base = make_state(&catalog, 3, vec![card(BATTLE, A, Zone::Hand, false)]);
        let battle_hand = base.cards().next().unwrap().reference();
        let mut entered = base.clone();
        let prop =
            ZoneProposal::for_object(&entered, battle_hand, Zone::Battlefield, Some(A)).unwrap();
        let battle = events::move_zone(&mut entered, &catalog, prop)
        .unwrap()
        .object;
        assert!(events::has_waiting_trigger_from(&entered, battle));

        // Drop defense to 0 while keeping the authentic waiting ETB trigger in the queue.
        let mut with_trigger = mutate_state(&catalog, &entered, |s| {
            set_counters(s, battle, json!({}));
            s["cards"][&battle.id.0.to_string()]["battle_protector"] = json!(B.0);
        });
        let apnap = apnap_order(&with_trigger);
        // CR 704.5w: battle with 0 defense stays while its waiting trigger is pending.
        assert_eq!(
            sba::prepare(&catalog, &with_trigger, &apnap).unwrap(),
            SbaProgress::Stable
        );

        let TriggerProgress::Ready(drained) =
            events::next_triggers(&mut with_trigger, &apnap).unwrap()
        else {
            panic!("single waiting trigger should drain cleanly");
        };
        assert_eq!(drained.len(), 1);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &with_trigger, &apnap).unwrap() else {
            panic!("battle with 0 defense and no pending trigger must go to graveyard");
        };
        sba::commit(&catalog, &mut with_trigger, plan).unwrap();
        assert_eq!(with_trigger.card(battle.id).unwrap().zone, Zone::Graveyard);

        // Battle with positive defense and missing protector prompts protector assignment.
        let mut unassigned = mutate_state(&catalog, &entered, |s| {
            set_counters(s, battle, json!({ "defense": 3 }));
            s["cards"][&battle.id.0.to_string()]["battle_protector"] = Value::Null;
        });
        let apnap = apnap_order(&unassigned);
        let SbaProgress::Awaiting(cont) = sba::prepare(&catalog, &unassigned, &apnap).unwrap() else {
            panic!("missing battle protector must prompt controller");
        };
        assert_eq!(
            sba::choice(&cont),
            &SbaChoice::BattleProtector {
                controller: A,
                object: battle,
                options: vec![B, C],
            }
        );
        let SbaProgress::Ready(plan) = sba::resume(
            &catalog,
            &mut unassigned,
            &apnap,
            *cont,
            SbaSelection::BattleProtector { protector: C },
        )
        .unwrap() else {
            panic!("protector choice completes SBA pass");
        };
        sba::commit(&catalog, &mut unassigned, plan).unwrap();
        assert_eq!(unassigned.object(battle).unwrap().battle_protector, Some(C));
        assert!(journal(&unassigned).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::BattleProtectorAssigned {
                object,
                protector: C,
            }) if object == battle
        )));
    }

    #[test]
    fn v6_sweep2_copy_ceases_saga_final_chapter_and_poison_threshold() {
        use _np_rules_native::state_based::{
            card_copy_ceases, poison_defeats, saga_final_chapter_sacrifice, spell_copy_ceases,
        };

        // CR 704.5e: spell copies cease only off the stack; card copies cease outside stack/battlefield
        // unless they are retained prepare spells in exile.
        assert!(!spell_copy_ceases(true, false));
        assert!(spell_copy_ceases(false, false));
        assert!(!spell_copy_ceases(false, true));

        assert!(!card_copy_ceases(true, false, false, false, false));
        assert!(!card_copy_ceases(false, true, false, false, false));
        assert!(card_copy_ceases(false, false, false, false, false));
        assert!(!card_copy_ceases(false, false, false, true, true));
        assert!(card_copy_ceases(false, false, false, true, false));
        assert!(!card_copy_ceases(false, false, true, false, false));

        // CR 704.5s / 714.4: Saga sacrifice requires lore >= final_chapter > 0 and no pending trigger.
        assert!(!saga_final_chapter_sacrifice(2, 3, false));
        assert!(!saga_final_chapter_sacrifice(3, 3, true));
        assert!(saga_final_chapter_sacrifice(3, 3, false));
        assert!(saga_final_chapter_sacrifice(4, 3, false));
        assert!(!saga_final_chapter_sacrifice(1, 0, false));

        // CR 704.5c: poison threshold boundary (9 survives, 10 defeats, threshold 0 disables).
        assert!(!poison_defeats(9, 10));
        assert!(poison_defeats(10, 10));
        assert!(poison_defeats(12, 10));
        assert!(!poison_defeats(100, 0));
    }

    #[test]
    fn object_kind_copy_persists_on_battlefield_and_ceases_off_battlefield_across_restore() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Copy Witness",
            false,
            2,
            2,
            Vec::new(),
        )]);
        let base = make_state(
            &catalog,
            2,
            vec![
                card(BEAR, A, Zone::Battlefield, false),
                card(BEAR, A, Zone::Battlefield, false),
                card(BEAR, A, Zone::Graveyard, false),
                card(BEAR, B, Zone::Exile, false),
            ],
        );
        let bf_cards: Vec<_> = base
            .cards()
            .filter(|c| c.zone == Zone::Battlefield)
            .map(|c| c.reference())
            .collect();
        let source_ref = bf_cards[0];
        let bf_copy = bf_cards[1];
        let gy_copy = base
            .cards()
            .find(|c| c.zone == Zone::Graveyard)
            .unwrap()
            .reference();
        let ex_copy = base
            .cards()
            .find(|c| c.zone == Zone::Exile)
            .unwrap()
            .reference();

        let mut state = mutate_state(&catalog, &base, |s| {
            for copy_ref in [bf_copy, gy_copy, ex_copy] {
                let key = copy_ref.id.0.to_string();
                s["cards"][&key]["kind"] = serde_json::to_value(ObjectKind::Copy).unwrap();
                s["cards"][&key]["physical"] = Value::Null;
                s["cards"][&key]["copied_token_form"] = json!({
                    "definition": BEAR,
                    "source": source_ref,
                });
            }
        });
        assert!(!state.should_copy_cease(bf_copy));
        assert!(state.should_copy_cease(gy_copy));
        assert!(state.should_copy_cease(ex_copy));

        let apnap = apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("off-battlefield ObjectKind::Copy objects must cease");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();

        assert_eq!(state.object(bf_copy).unwrap().kind, ObjectKind::Copy);
        assert_eq!(state.object(bf_copy).unwrap().zone, Zone::Battlefield);
        assert!(state.object(bf_copy).unwrap().physical.is_none());
        assert!(state.card(gy_copy.id).is_none());
        assert!(state.card(ex_copy.id).is_none());
        assert!(journal(&state).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::ObjectCeased {
                object,
                origin: Zone::Graveyard,
                owner: A,
            }) if object == gy_copy
        )));
        assert!(journal(&state).iter().any(|e| matches!(
            e.kind,
            EventKind::StateBased(SbaEvent::ObjectCeased {
                object,
                origin: Zone::Exile,
                owner: B,
            }) if object == ex_copy
        )));

        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let reopened =
            Game::restore(Arc::clone(&catalog), serde_json::from_slice(&saved).unwrap()).unwrap();
        let snap = reopened.snapshot();
        let restored = snap.state();
        assert_eq!(restored.object(bf_copy).unwrap().kind, ObjectKind::Copy);
        assert_eq!(restored.object(bf_copy).unwrap().zone, Zone::Battlefield);
        assert_eq!(restored.object_lki(gy_copy).unwrap().kind, ObjectKind::Copy);
        assert_eq!(
            restored.object_lki(gy_copy).unwrap().zone,
            Zone::Graveyard
        );
        assert_eq!(restored.object_lki(ex_copy).unwrap().kind, ObjectKind::Copy);
        assert_eq!(restored.object_lki(ex_copy).unwrap().zone, Zone::Exile);
        assert_eq!(
            sba::prepare(&catalog, restored, &apnap).unwrap(),
            SbaProgress::Stable
        );
    }

    #[test]
    fn saga_final_chapter_waits_for_pending_trigger_and_persists_across_restore() {
        let mut definition = saga_def(SAGA, "Test Saga");
        let mut chapter = definition.abilities.last().unwrap().clone();
        chapter.id = format!("{SAGA}:chapter:3");
        chapter.kind = AbilityKind::Triggered {
            event: TriggerEvent::SagaChapter { chapter: 3 },
        };
        definition.abilities.push(chapter);
        let catalog = fixture_catalog_v6(vec![definition]);
        let base = make_state(&catalog, 2, vec![card(SAGA, A, Zone::Hand, false)]);
        let saga_hand = base.cards().next().unwrap().reference();
        let mut entered = base.clone();
        let prop =
            ZoneProposal::for_object(&entered, saga_hand, Zone::Battlefield, Some(A)).unwrap();
        let saga = events::move_zone(&mut entered, &catalog, prop)
            .unwrap()
            .object;
        assert!(events::has_waiting_trigger_from(&entered, saga));

        // Below final chapter stays on battlefield even after pending trigger drains.
        let mut below_final = mutate_state(&catalog, &entered, |s| {
            set_counters(s, saga, json!({ "lore": 2 }));
            s["cards"][&saga.id.0.to_string()]["saga_final_chapter"] = json!(3);
        });
        let apnap = apnap_order(&below_final);
        let TriggerProgress::Ready(drained) =
            events::next_triggers(&mut below_final, &apnap).unwrap()
        else {
            panic!("below-final Saga trigger should drain cleanly");
        };
        assert_eq!(drained.len(), 1);
        assert_eq!(
            sba::prepare(&catalog, &below_final, &apnap).unwrap(),
            SbaProgress::Stable
        );

        // A waiting non-chapter entry trigger cannot postpone sacrifice.
        let unrelated = mutate_state(&catalog, &entered, |s| {
            set_counters(s, saga, json!({ "lore": 3 }));
            s["cards"][&saga.id.0.to_string()]["saga_final_chapter"] = json!(3);
        });
        assert!(events::has_waiting_trigger_from(&unrelated, saga));
        assert!(matches!(
            sba::prepare(&catalog, &unrelated, &apnap).unwrap(),
            SbaProgress::Ready(_)
        ));

        // Cross the actual chapter threshold, then save while it is waiting.
        let mut at_final_waiting = below_final;
        let third_lore = events::prepare_resolved_counters(
            &at_final_waiting,
            vec![events::ResolvedCounterLeg {
                object: saga,
                counter: CounterKind::Lore,
                direction: events::CounterDirection::Place,
                amount: 1,
                cause: None,
            }],
        ).unwrap();
        events::commit_counters_with_catalog(&mut at_final_waiting, &catalog, third_lore).unwrap();
        assert!(events::has_waiting_trigger_from(&at_final_waiting, saga));
        assert_eq!(
            sba::prepare(&catalog, &at_final_waiting, &apnap).unwrap(),
            SbaProgress::Stable
        );
        let waiting_bytes =
            serde_json::to_vec(&at_final_waiting.snapshot(catalog.fingerprint())).unwrap();
        let mut restored = serde_json::from_slice::<Snapshot>(&waiting_bytes)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        assert_eq!(restored.saga_final_chapter(saga), Some(3));
        assert_eq!(restored.saga_lore_counters(saga), 3);
        assert!(events::has_waiting_trigger_from(&restored, saga));
        assert_eq!(
            sba::prepare(&catalog, &restored, &apnap).unwrap(),
            SbaProgress::Stable
        );

        // Once the pending trigger leaves, SBA sacrifices the Saga to graveyard.
        let TriggerProgress::Ready(drained) =
            events::next_triggers(&mut restored, &apnap).unwrap()
        else {
            panic!("at-final Saga trigger should drain cleanly");
        };
        assert_eq!(drained.len(), 1);
        assert_eq!(drained[0].ability, format!("{SAGA}:chapter:3"));
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &restored, &apnap).unwrap() else {
            panic!("Saga at final chapter with no pending trigger must go to graveyard");
        };
        sba::commit(&catalog, &mut restored, plan).unwrap();
        assert_eq!(restored.card(saga.id).unwrap().zone, Zone::Graveyard);
        assert!(restored.card(saga.id).unwrap().saga_final_chapter().is_none());

        let after_bytes = serde_json::to_vec(&restored.snapshot(catalog.fingerprint())).unwrap();
        let reopened_after = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice(&after_bytes).unwrap(),
        )
        .unwrap();
        let snap_after = reopened_after.snapshot();
        assert_eq!(snap_after.state().card(saga.id).unwrap().zone, Zone::Graveyard);
        assert!(
            snap_after
                .state()
                .card(saga.id)
                .unwrap()
                .saga_final_chapter()
                .is_none()
        );
        assert_eq!(
            sba::prepare(&catalog, snap_after.state(), &apnap).unwrap(),
            SbaProgress::Stable
        );
    }

    #[test]
    fn battle_zero_defense_waits_across_restore_then_leaves_battlefield() {
        let catalog = fixture_catalog_v6(vec![battle_def(BATTLE, "Persisted Siege")]);
        let base = make_state(&catalog, 3, vec![card(BATTLE, A, Zone::Hand, false)]);
        let battle_hand = base.cards().next().unwrap().reference();
        let mut entered = base.clone();
        let prop =
            ZoneProposal::for_object(&entered, battle_hand, Zone::Battlefield, Some(A)).unwrap();
        let battle = events::move_zone(&mut entered, &catalog, prop)
            .unwrap()
            .object;

        // Defense 1 with an eligible live protector survives with no pending trigger.
        let mut defense_one = mutate_state(&catalog, &entered, |s| {
            set_counters(s, battle, json!({ "defense": 1 }));
            s["cards"][&battle.id.0.to_string()]["battle_protector"] = json!(B.0);
        });
        let apnap = apnap_order(&defense_one);
        let TriggerProgress::Ready(drained) =
            events::next_triggers(&mut defense_one, &apnap).unwrap()
        else {
            panic!("battle ETB trigger should drain");
        };
        assert_eq!(drained.len(), 1);
        assert_eq!(
            sba::prepare(&catalog, &defense_one, &apnap).unwrap(),
            SbaProgress::Stable
        );

        // Defense 0 waits while the ETB trigger is pending, even across restore.
        let zero_waiting = mutate_state(&catalog, &entered, |s| {
            set_counters(s, battle, json!({}));
            s["cards"][&battle.id.0.to_string()]["battle_protector"] = json!(B.0);
        });
        let saved_waiting =
            serde_json::to_vec(&zero_waiting.snapshot(catalog.fingerprint())).unwrap();
        let mut restored = serde_json::from_slice::<Snapshot>(&saved_waiting)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        assert_eq!(
            sba::prepare(&catalog, &restored, &apnap).unwrap(),
            SbaProgress::Stable
        );

        let TriggerProgress::Ready(drained) =
            events::next_triggers(&mut restored, &apnap).unwrap()
        else {
            panic!("battle ETB trigger should drain after restore");
        };
        assert_eq!(drained.len(), 1);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &restored, &apnap).unwrap() else {
            panic!("0-defense battle must move to graveyard once trigger leaves");
        };
        sba::commit(&catalog, &mut restored, plan).unwrap();
        assert_eq!(restored.card(battle.id).unwrap().zone, Zone::Graveyard);

        let saved_after = serde_json::to_vec(&restored.snapshot(catalog.fingerprint())).unwrap();
        let reopened_after = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice(&saved_after).unwrap(),
        )
        .unwrap();
        assert_eq!(
            reopened_after.snapshot().state().card(battle.id).unwrap().zone,
            Zone::Graveyard
        );
    }

    #[test]
    fn world_supertype_timestamp_dominance_removes_multiple_older_worlds_across_restore() {
        let catalog = fixture_catalog_v6(vec![
            world_def(WORLD_A, "World Alpha"),
            world_def(WORLD_B, "World Beta"),
        ]);
        let base = make_state(
            &catalog,
            3,
            vec![
                card(WORLD_A, A, Zone::Hand, false),
                card(WORLD_A, B, Zone::Hand, false),
                card(WORLD_B, C, Zone::Hand, false),
            ],
        );
        let hands: Vec<_> = base.cards().map(|c| c.reference()).collect();
        let mut entered = base.clone();
        let prop_1 =
            ZoneProposal::for_object(&entered, hands[0], Zone::Battlefield, Some(A)).unwrap();
        let oldest = events::move_zone(&mut entered, &catalog, prop_1)
            .unwrap()
            .object;
        let prop_2 =
            ZoneProposal::for_object(&entered, hands[1], Zone::Battlefield, Some(B)).unwrap();
        let middle = events::move_zone(&mut entered, &catalog, prop_2)
            .unwrap()
            .object;
        let prop_3 =
            ZoneProposal::for_object(&entered, hands[2], Zone::Battlefield, Some(C)).unwrap();
        let newest = events::move_zone(&mut entered, &catalog, prop_3)
            .unwrap()
            .object;

        let mut ordered = mutate_state(&catalog, &entered, |s| {
            let ts = s["timestamp"].as_u64().unwrap().max(1);
            s["timestamp"] = json!(ts + 12);
            s["cards"][&oldest.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 2);
            s["cards"][&middle.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 5);
            s["cards"][&newest.id.0.to_string()]["world_supertype_timestamp"] = json!(ts + 9);
        });
        let apnap = apnap_order(&ordered);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &ordered, &apnap).unwrap() else {
            panic!("older World permanents must be put into graveyards");
        };
        sba::commit(&catalog, &mut ordered, plan).unwrap();
        assert_eq!(ordered.card(oldest.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(ordered.card(middle.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(ordered.object(newest).unwrap().zone, Zone::Battlefield);

        let saved = serde_json::to_vec(&ordered.snapshot(catalog.fingerprint())).unwrap();
        let reopened =
            Game::restore(Arc::clone(&catalog), serde_json::from_slice(&saved).unwrap()).unwrap();
        let snap = reopened.snapshot();
        let restored = snap.state();
        assert_eq!(restored.card(oldest.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(restored.card(middle.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(restored.object(newest).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            sba::prepare(&catalog, restored, &apnap).unwrap(),
            SbaProgress::Stable
        );
    }

    #[test]
    fn four_player_pod_eliminations_keep_remaining_seats_intact_across_save_reopen() {
        let catalog = fixture_catalog_v6(vec![
            creature_def(LEGEND_A, "Pod Commander", true, 3, 3, Vec::new()),
            creature_def(BEAR, "Seat D Witness", false, 2, 2, Vec::new()),
        ]);
        let base = make_state(
            &catalog,
            4,
            vec![
                card(LEGEND_A, A, Zone::Battlefield, true),
                card(BEAR, D, Zone::Battlefield, false),
            ],
        );
        let cmd_card = base.cards().find(|c| c.definition == LEGEND_A).unwrap();
        let cmd_ref = cmd_card.reference();
        let cmd_key = cmd_card.commander.expect("commander designation").0.0.to_string();
        let d_bear = base
            .cards()
            .find(|c| c.definition == BEAR)
            .unwrap()
            .reference();

        // Eliminate B via poison and C via commander damage while A and D stay live.
        let two_down = mutate_state(&catalog, &base, |s| {
            s["players"][1]["poison"] = json!(10);
            s["players"][2]["commander_damage"] = json!({ cmd_key: 21 });
        });
        let mut check_two = two_down.clone();
        let apnap_four = apnap_order(&check_two);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &check_two, &apnap_four).unwrap()
        else {
            panic!("poison and commander damage must defeat B and C");
        };
        assert_eq!(
            sba::commit(&catalog, &mut check_two, plan).unwrap().defeated,
            vec![B, C]
        );

        let mid_game = drive_elimination(&catalog, &two_down, 4);
        let mid_saved = serde_json::to_vec(&mid_game.snapshot()).unwrap();
        let mut mid_reopened = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice(&mid_saved).unwrap(),
        )
        .unwrap();
        {
            let mid_snap = mid_reopened.snapshot();
            let mid_state = mid_snap.state();
            assert!(mid_state.player(A).unwrap().in_game);
            assert!(mid_state.player(D).unwrap().in_game);
            assert!(!mid_state.player(B).unwrap().in_game);
            assert!(!mid_state.player(C).unwrap().in_game);
            assert_eq!(mid_state.result(), None);
            assert_eq!(mid_state.object(cmd_ref).unwrap().zone, Zone::Battlefield);
            assert_eq!(mid_state.object(d_bear).unwrap().zone, Zone::Battlefield);
            let apnap_two = apnap_order(mid_state);
            assert_eq!(apnap_two.len(), 2);
            assert_eq!(
                sba::prepare(&catalog, mid_state, &apnap_two).unwrap(),
                SbaProgress::Stable
            );
        }
        assert!(matches!(mid_reopened.decision_owner(), Some(A | D)));
        let advance = super::command(
            &mid_reopened,
            |action| matches!(action, super::Action::Pass | super::Action::DeclareAttackers),
            Vec::new(),
        );
        mid_reopened.submit(&advance).unwrap();

        // Eliminate final opponent D via attempted empty-library draw; A wins and persists.
        let mid_after_pass = mid_reopened.snapshot();
        let final_loss = mutate_state(&catalog, mid_after_pass.state(), |s| {
            s["players"][3]["attempted_empty_draw"] = json!(true);
        });
        let finished = drive_elimination(&catalog, &final_loss, 2);
        let final_saved = serde_json::to_vec(&finished.snapshot()).unwrap();
        let final_reopened = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice(&final_saved).unwrap(),
        )
        .unwrap();
        let final_snap = final_reopened.snapshot();
        let final_state = final_snap.state();
        assert!(final_state.player(A).unwrap().in_game);
        for seat in [B, C, D] {
            assert!(!final_state.player(seat).unwrap().in_game);
        }
        assert_eq!(final_state.result(), Some(GameResult::Winner(A)));
        assert_eq!(final_reopened.decision_owner(), None);
        assert_eq!(final_state.object(cmd_ref).unwrap().zone, Zone::Battlefield);
    }
}
