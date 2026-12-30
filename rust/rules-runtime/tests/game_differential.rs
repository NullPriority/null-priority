#![cfg(feature = "native-game")]

use _quorune_rules_native::game::events::{DamageTarget, Event, EventKind};
use _quorune_rules_native::game::scheduler::{SchedulerEvent, Step};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, ErrorCode, Selection, Target, Transition,
    Viewer,
};
use _quorune_rules_native::game::{Catalog, Game, Observation};
use serde_json::{Value, json};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Arc;

const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const GRIZZLY_BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const RED: usize = 3;

fn catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_CERT_PACK")
        .expect("set NP_NATIVE_CERT_PACK to the real, frozen M1 artifact bundle");
    let contents = fs::read(path).expect("read the externally prepared card artifact");
    Arc::new(Catalog::from_json(&contents).expect("validate pinned card artifact"))
}

fn fixture_card(definition: &str, owner: SeatId, zone: Zone, commander: bool) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander,
    }
}

fn new_fixture(catalog: Arc<Catalog>, seats: u16, commander: bool, config: GameConfig) -> Game {
    let mut cards = vec![
        fixture_card(MOUNTAIN, A, Zone::Hand, false),
        fixture_card(BOLT, A, Zone::Hand, false),
        fixture_card(GRIZZLY_BEARS, B, Zone::Hand, false),
    ];
    if commander {
        cards.push(fixture_card(ISAMARU, B, Zone::Battlefield, true));
    } else {
        cards.extend([
            fixture_card(MOUNTAIN, B, Zone::Battlefield, false),
            fixture_card(BOLT, B, Zone::Hand, false),
        ]);
    }
    for card in &cards {
        assert!(
            catalog.card(&card.definition).is_some(),
            "missing real card {}",
            card.definition
        );
    }
    let fixture = Fixture {
        game_id: format!("m1-certify-{seats}-{commander}"),
        seed: 19357,
        first_player: A,
        config,
        players: (0..seats)
            .map(|id| FixturePlayer {
                label: ((b'A' + id as u8) as char).to_string(),
                life: 40,
            })
            .collect(),
        cards,
    };
    Game::from_checked_fixture(catalog, fixture).expect("normal native fixture scheduler")
}

fn observe(game: &Game, pilot: SeatId) -> Observation {
    game.observe(Viewer::Seat(pilot))
        .expect("player-scoped observation")
}

fn public(game: &Game) -> Observation {
    let observation = game
        .observe(Viewer::Spectator)
        .expect("spectator observation");
    assert!(observation.decision.is_none());
    observation
}

fn current(game: &Game, actor: SeatId) -> Decision {
    assert_eq!(
        game.decision_owner(),
        Some(actor),
        "priority/decision actor"
    );
    observe(game, actor)
        .decision
        .expect("visible actor decision")
}

fn command(game: &Game, actor: SeatId, action: impl Fn(&Action) -> bool) -> Command {
    let decision = current(game, actor);
    let offer = decision
        .offers
        .iter()
        .find(|offer| action(&offer.action))
        .unwrap_or_else(|| panic!("expected action missing from {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    }
}

fn submit(game: &mut Game, accepted: &mut Vec<Command>, command: Command) -> Transition {
    let transition = game.submit(&command).expect("normal native game command");
    assert_eq!(transition.revision, command.expected_revision + 1);
    accepted.push(command);
    transition
}

fn snapshot_bytes(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).expect("encode trusted snapshot")
}

fn reject_unchanged(game: &mut Game, command: &Command, code: ErrorCode) {
    let before = snapshot_bytes(game);
    let rejected = game.submit(command).expect_err("invalid command accepted");
    assert_eq!(rejected.code, code, "{rejected}");
    assert_eq!(
        snapshot_bytes(game),
        before,
        "rollback changed authoritative bytes"
    );
}

fn zone_object(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
    let view = observe(game, seat);
    let player = view.player(seat).expect("known seat");
    let cards = match zone {
        Zone::Hand => &player.hand,
        Zone::Battlefield => &player.battlefield,
        Zone::Graveyard => &player.graveyard,
        Zone::Command => &player.command,
        _ => panic!("unsupported test-visible zone {zone:?}"),
    };
    cards
        .iter()
        .find(|card| card.definition.as_deref() == Some(definition))
        .unwrap_or_else(|| panic!("card {definition} missing from {zone:?} for {seat:?}"))
        .reference
}

fn play_mountain(game: &mut Game, accepted: &mut Vec<Command>) {
    let source = zone_object(game, A, Zone::Hand, MOUNTAIN);
    let land = command(
        game,
        A,
        |action| matches!(action, Action::PlayLand { source: card } if *card == source),
    );
    let result = submit(game, accepted, land.clone());
    assert!(
        result
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::LandPlayed { seat: A, .. }))
    );
    reject_unchanged(game, &land, ErrorCode::StaleRevision);
    assert_ne!(zone_object(game, A, Zone::Battlefield, MOUNTAIN), source);
}

fn add_red_mana(game: &mut Game, accepted: &mut Vec<Command>, actor: SeatId) {
    let source = zone_object(game, actor, Zone::Battlefield, MOUNTAIN);
    let activate = command(
        game,
        actor,
        |action| matches!(action, Action::Activate { source: card, .. } if *card == source),
    );
    let result = submit(game, accepted, activate);
    assert!(result.events.iter().any(|event| matches!(
        event.kind, EventKind::ManaAdded { seat, amount: 1, .. } if seat == actor
    )));
    let observation = public(game);
    let player = observation.player(actor).unwrap();
    assert_eq!(player.mana[RED], 1);
    let mountain = player
        .battlefield
        .iter()
        .find(|card| card.reference == source)
        .unwrap();
    assert!(mountain.tapped);
}

fn bolt(game: &Game, actor: SeatId, target: Target) -> Command {
    let source = zone_object(game, actor, Zone::Hand, BOLT);
    let mut cast = command(
        game,
        actor,
        |action| matches!(action, Action::Cast { source: card, .. } if *card == source),
    );
    cast.selection.choices.push(ChoiceInput {
        slot: "target_0".into(),
        values: vec![ChoiceValue::Target { target }],
    });
    cast
}

fn pass(game: &mut Game, accepted: &mut Vec<Command>, actor: SeatId) -> Transition {
    let command = command(game, actor, |action| matches!(action, Action::Pass));
    let transition = submit(game, accepted, command);
    assert!(transition.events.iter().any(|event| matches!(
        event.kind, EventKind::Scheduler(SchedulerEvent::PriorityPassed { seat, .. }) if seat == actor
    )));
    transition
}

fn round(game: &mut Game, accepted: &mut Vec<Command>, first: SeatId, seats: u16) -> Transition {
    let initial_step = public(game).turn.step;
    let stack_height = public(game).stack.len();
    for offset in 0..seats - 1 {
        pass(game, accepted, SeatId((first.0 + offset) % seats));
        assert_eq!(public(game).turn.step, initial_step);
        assert_eq!(public(game).stack.len(), stack_height);
    }
    pass(game, accepted, SeatId((first.0 + seats - 1) % seats))
}

fn assert_damage_before_resolution(events: &[Event], target: DamageTarget) {
    let amount_index = events
        .iter()
        .position(|event| matches!(
            event.kind, EventKind::Damage { target: actual, attempted: 3, dealt: 3, combat: false, .. }
                if actual == target
        ))
        .expect("three damage from the ordinary spell effect");
    let resolution_index = events
        .iter()
        .position(|event| {
            matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::StackResolved { .. })
            )
        })
        .expect("terminal spell resolution event");
    assert!(amount_index < resolution_index);
}

fn public_row(game: &Game, step: &str) -> Value {
    let view = public(game);
    let names = |cards: &[_quorune_rules_native::game::view::CardView]| {
        cards
            .iter()
            .filter_map(|row| row.name.clone())
            .collect::<Vec<_>>()
    };
    json!({
        "label": step,
        "phase": view.turn.step,
        "active": view.turn.active,
        "priority": view.turn.priority,
        "life": view.players.iter().map(|row| row.life).collect::<Vec<_>>(),
        "hand_sizes": view.players.iter().map(|row| row.hand_count).collect::<Vec<_>>(),
        "red_mana": view.players.iter().map(|row| row.mana[RED]).collect::<Vec<_>>(),
        "battlefield": view.players.iter().map(|row| names(&row.battlefield)).collect::<Vec<_>>(),
        "graveyard": view.players.iter().map(|row| names(&row.graveyard)).collect::<Vec<_>>(),
        "stack": view.stack.iter().map(|row| json!([row.controller, row.name])).collect::<Vec<_>>(),
    })
}

fn save_new(path: &Path, value: &impl serde::Serialize) {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .unwrap_or_else(|error| panic!("create evidence {}: {error}", path.display()));
    serde_json::to_writer_pretty(&mut file, value).expect("write evidence");
    file.write_all(b"\n").expect("complete evidence");
}

fn play_bolt_exchange(
    catalog: Arc<Catalog>,
    seats: u16,
    receipts: Option<&Path>,
) -> (Value, Vec<Command>) {
    let mut game = new_fixture(Arc::clone(&catalog), seats, false, GameConfig::default());
    let start = game.snapshot();
    assert_eq!(public(&game).turn.step, Step::PrecombatMain);
    assert_eq!(public(&game).turn.active, A);
    assert_eq!(public(&game).turn.number, 1);
    let private = zone_object(&game, B, Zone::Hand, GRIZZLY_BEARS);
    assert!(observe(&game, B).visible_card(private).is_some());
    assert!(observe(&game, B).decision.is_none());
    assert!(observe(&game, A).visible_card(private).is_none());
    assert!(public(&game).visible_card(private).is_none());

    let mut commands = Vec::new();
    let mut rows = vec![public_row(&game, "start")];
    play_mountain(&mut game, &mut commands);
    rows.push(public_row(&game, "a_land"));
    add_red_mana(&mut game, &mut commands, A);
    rows.push(public_row(&game, "a_mana"));

    let cast = bolt(&game, A, Target::Player { seat: B });
    let mut wrong_pilot = cast.clone();
    wrong_pilot.pilot = B;
    reject_unchanged(&mut game, &wrong_pilot, ErrorCode::ForeignPilot);
    let wrong_target = bolt(
        &game,
        A,
        Target::Player {
            seat: SeatId(seats),
        },
    );
    reject_unchanged(&mut game, &wrong_target, ErrorCode::InvalidSelection);
    let cast_result = submit(&mut game, &mut commands, cast);
    assert!(cast_result.events.iter().any(|event| matches!(
        &event.kind, EventKind::SpellCast { seat: A, origin: Zone::Hand, spent, .. }
            if spent[RED] == 1
    )));
    rows.push(public_row(&game, "a_cast"));
    pass(&mut game, &mut commands, A);
    rows.push(public_row(&game, "offer_b"));

    add_red_mana(&mut game, &mut commands, B);
    rows.push(public_row(&game, "b_mana"));
    let response = bolt(&game, B, Target::Player { seat: A });
    submit(&mut game, &mut commands, response);
    assert_eq!(public(&game).stack.len(), 2);
    assert!(public(&game).players.iter().all(|row| row.life == 40));
    rows.push(public_row(&game, "b_cast"));
    let replay_from = commands.len();
    let mid_stack = snapshot_bytes(&game);

    let response_result = round(&mut game, &mut commands, B, seats);
    assert_damage_before_resolution(&response_result.events, DamageTarget::Player(A));
    assert_eq!(public(&game).player(A).unwrap().life, 37);
    assert_eq!(public(&game).player(B).unwrap().life, 40);
    assert_eq!(public(&game).stack.len(), 1);
    rows.push(public_row(&game, "response_resolved"));

    let original_result = round(&mut game, &mut commands, A, seats);
    assert_damage_before_resolution(&original_result.events, DamageTarget::Player(B));
    assert!(public(&game).stack.is_empty());
    for actor in [A, B] {
        assert_eq!(public(&game).player(actor).unwrap().life, 37);
        zone_object(&game, actor, Zone::Graveyard, BOLT);
    }
    assert!(
        public(&game)
            .players
            .iter()
            .skip(2)
            .all(|row| row.life == 40)
    );
    rows.push(public_row(&game, "original_resolved"));

    round(&mut game, &mut commands, A, seats);
    assert_eq!(public(&game).turn.step, Step::BeginningCombat);
    assert_eq!(game.decision_owner(), Some(A));
    rows.push(public_row(&game, "beginning_combat"));

    let mut replay = Game::restore(
        Arc::clone(&catalog),
        serde_json::from_slice::<Snapshot>(&mid_stack).expect("decode saved stack"),
    )
    .expect("reopen mid-stack native snapshot");
    for command in &commands[replay_from..] {
        replay
            .submit(command)
            .expect("replay accepted command through Game");
    }
    assert_eq!(
        snapshot_bytes(&replay),
        snapshot_bytes(&game),
        "snapshot, RNG, and event order"
    );
    let mut corrupted: Value = serde_json::from_slice(&mid_stack).expect("decode checkpoint JSON");
    corrupted["state"]["scheduler"]["stack"][0]["object"]["source"]["incarnation"] = json!(4711);
    let corrupted: Snapshot =
        serde_json::from_value(corrupted).expect("typed but stale stack input");
    let error = Game::restore(catalog, corrupted)
        .err()
        .expect("stale stack identity accepted");
    assert_eq!(error.code, ErrorCode::InvalidState);

    if let Some(directory) = receipts {
        save_new(
            &directory.join(format!("strict-start-{seats}.json")),
            &start,
        );
        save_new(
            &directory.join(format!("strict-commands-{seats}.json")),
            &commands,
        );
    }
    (json!({"seats": seats, "steps": rows}), commands)
}

#[test]
#[ignore = "requires the frozen real M1 card artifact in NP_NATIVE_CERT_PACK"]
fn native_real_bolt_exchange_in_duel_and_pod() {
    let catalog = catalog();
    let directory = std::env::var_os("NP_NATIVE_CERT_RECEIPT_DIR").map(PathBuf::from);
    let outcomes = [
        play_bolt_exchange(Arc::clone(&catalog), 2, directory.as_deref()).0,
        play_bolt_exchange(catalog, 4, directory.as_deref()).0,
    ];
    if let Some(directory) = directory {
        save_new(&directory.join("native-bolt-transcript.json"), &outcomes);
    }
}

#[test]
#[ignore = "requires the frozen real M1 card artifact in NP_NATIVE_CERT_PACK"]
fn registered_semantics_toggle_retains_configuration_without_changing_the_bolt_exchange() {
    let catalog = catalog();
    let (_, commands) = play_bolt_exchange(Arc::clone(&catalog), 2, None);
    let mut enabled = new_fixture(Arc::clone(&catalog), 2, false, GameConfig::default());
    let config = GameConfig {
        auto_resolve_registered_semantics: false,
        ..GameConfig::default()
    };
    let mut disabled = new_fixture(Arc::clone(&catalog), 2, false, config);
    let option = "auto_resolve_registered_semantics";
    let boot = serde_json::to_value(disabled.snapshot()).unwrap();
    assert_eq!(boot["state"]["config"][option], false);
    assert!(
        serde_json::to_value(enabled.snapshot()).unwrap()["state"]["config"]
            .get(option)
            .is_none()
    );
    let mut restored = false;
    let mut compared_events = 0;
    for command in &commands {
        assert_eq!(
            current(&enabled, command.pilot),
            current(&disabled, command.pilot)
        );
        let on = enabled
            .submit(command)
            .expect("default authoritative Bolt command");
        let off = disabled
            .submit(command)
            .expect("explicit false authoritative Bolt command");
        assert_eq!(on.revision, off.revision);
        assert_eq!(on.events, off.events);
        compared_events += off.events.len();
        assert_eq!(
            public_row(&enabled, "accepted"),
            public_row(&disabled, "accepted")
        );
        if !restored && public(&disabled).stack.len() == 2 {
            let held = snapshot_bytes(&disabled);
            disabled = Game::restore(Arc::clone(&catalog), serde_json::from_slice(&held).unwrap())
                .expect("restore real two-spell position with explicit false");
            assert_eq!(snapshot_bytes(&disabled), held);
            assert!(
                !disabled
                    .trusted_state()
                    .config()
                    .auto_resolve_registered_semantics
            );
            restored = true;
        }
    }
    assert!(restored);
    assert!(
        !disabled
            .trusted_state()
            .config()
            .auto_resolve_registered_semantics
    );
    let before_refusal = snapshot_bytes(&disabled);
    let mut malformed: Value = serde_json::from_slice(&before_refusal).unwrap();
    malformed["state"]["config"][option] = Value::Null;
    let refusal = serde_json::from_value::<Snapshot>(malformed).unwrap_err();
    assert!(refusal.is_data());
    assert_eq!(snapshot_bytes(&disabled), before_refusal);
    if let Some(directory) = std::env::var_os("NP_NATIVE_FIELD_EVIDENCE_DIR") {
        save_new(
            &PathBuf::from(directory).join("registered-semantics-toggle-bolt.json"),
            &json!({
                "artifact_fingerprint": catalog.fingerprint(),
                "requested": {"enabled": false},
                "boot": {"enabled": boot["state"]["config"][option], "default_omits_field": true},
                "play": {"commands": commands.len(), "equal_offers": true, "equal_events": true,
                         "compared_events": compared_events, "outcome": public_row(&disabled, "accepted")},
                "restored": {"enabled": disabled.trusted_state().config().auto_resolve_registered_semantics,
                             "held_snapshot_exact": restored},
                "refused": {"input": null, "error": refusal.to_string(), "state_unchanged": true}
            }),
        );
    }
}

#[test]
#[ignore = "requires the frozen real M1 card artifact including Isamaru"]
fn native_lethal_damage_choice_resumes_once_after_restore() {
    let catalog = catalog();
    let mut game = new_fixture(Arc::clone(&catalog), 4, true, GameConfig::default());
    let mut accepted = Vec::new();
    play_mountain(&mut game, &mut accepted);
    add_red_mana(&mut game, &mut accepted, A);
    let original = zone_object(&game, B, Zone::Battlefield, ISAMARU);
    let attack = bolt(&game, A, Target::Object { object: original });
    submit(&mut game, &mut accepted, attack);
    let resolved = round(&mut game, &mut accepted, A, 4);
    assert_damage_before_resolution(&resolved.events, DamageTarget::Object(original));
    assert!(observe(&game, A).decision.is_none());
    assert!(public(&game).stack.is_empty());
    let grave = zone_object(&game, B, Zone::Graveyard, ISAMARU);
    assert_ne!(original, grave);
    let mut choose = command(&game, B, |action| {
        matches!(
            action, Action::CommanderZone { source } if *source == grave
        )
    });
    let old = snapshot_bytes(&game);
    let mut restored = Game::restore(catalog, serde_json::from_slice::<Snapshot>(&old).unwrap())
        .expect("restore pending commander zone choice");
    reject_unchanged(&mut restored, &choose, ErrorCode::InvalidSelection);
    choose.selection.choices.push(ChoiceInput {
        slot: "commander_zone".into(),
        values: vec![ChoiceValue::Option {
            id: "command".into(),
        }],
    });
    let reference = game
        .submit(&choose)
        .expect("resolve pending commander choice");
    let reopened = restored.submit(&choose).expect("same choice after reload");
    assert_eq!(reference.events, reopened.events);
    assert_eq!(snapshot_bytes(&restored), snapshot_bytes(&game));
    assert_ne!(zone_object(&game, B, Zone::Command, ISAMARU), grave);
    assert_eq!(game.decision_owner(), Some(A));
    reject_unchanged(&mut restored, &choose, ErrorCode::StaleRevision);
}
