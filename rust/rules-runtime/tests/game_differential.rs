#![cfg(feature = "native-game")]

use _np_rules_native::game::events::{DamageTarget, Event, EventKind};
use _np_rules_native::game::scheduler::{SchedulerEvent, Step};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Decision, ErrorCode, Selection, Target, Transition,
    Viewer,
};
use _np_rules_native::game::{Catalog, Game, Observation};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};
use std::collections::BTreeSet;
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
    let names = |cards: &[_np_rules_native::game::view::CardView]| {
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

fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key).expect("encode key");
                bytes.push(b':');
                write_canonical_json(value, bytes);
            }
            bytes.push(b'}');
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, value) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(value, bytes);
            }
            bytes.push(b']');
        }
        _ => serde_json::to_writer(bytes, value).expect("encode scalar"),
    }
}

fn canonical_sha256_hex(value: &Value) -> String {
    use std::fmt::Write as _;
    let mut bytes = Vec::new();
    write_canonical_json(value, &mut bytes);
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, &bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("format digest");
    }
    hex
}

fn state_hash(game: &Game) -> String {
    canonical_sha256_hex(&serde_json::to_value(game.snapshot()).expect("serialize snapshot"))
}

fn legal_choice_set(decision: &Decision) -> BTreeSet<String> {
    let mut offers = BTreeSet::new();
    for offer in &decision.offers {
        let mut slots: Vec<Value> = offer
            .choices
            .iter()
            .map(|slot| {
                let mut options: Vec<String> = slot
                    .options
                    .iter()
                    .map(|value| {
                        let mut bytes = Vec::new();
                        write_canonical_json(
                            &serde_json::to_value(value).expect("encode option"),
                            &mut bytes,
                        );
                        String::from_utf8(bytes).expect("utf8 option")
                    })
                    .collect();
                options.sort();
                json!({
                    "id": slot.id,
                    "min": slot.min,
                    "max": slot.max,
                    "options": options,
                })
            })
            .collect();
        slots.sort_by(|left, right| left["id"].as_str().cmp(&right["id"].as_str()));
        let mut bytes = Vec::new();
        write_canonical_json(
            &json!({
                "action": offer.action,
                "choices": slots,
            }),
            &mut bytes,
        );
        offers.insert(String::from_utf8(bytes).expect("utf8 offer"));
    }
    offers
}

fn event_sequence_signature(events: &[Event]) -> Vec<Value> {
    events
        .iter()
        .map(|event| {
            json!({
                "id": event.id,
                "cause": event.cause,
                "kind": event.kind,
            })
        })
        .collect()
}

fn card_view_digest(card: &_np_rules_native::game::view::CardView) -> Value {
    let mut protection: Vec<String> = card.protection.iter().map(|p| format!("{p:?}")).collect();
    protection.sort();
    json!({
        "reference": card.reference,
        "public_ref": card.public_ref,
        "definition": card.definition,
        "name": card.name,
        "owner": card.owner,
        "controller": card.controller,
        "tapped": card.tapped,
        "face_down": card.face_down,
        "card_types": card.card_types,
        "power": card.power,
        "toughness": card.toughness,
        "keywords": card.keywords,
        "colors": card.colors,
        "protection": protection,
    })
}

fn player_view_digest(view: &Observation) -> Value {
    let map_cards = |cards: &[_np_rules_native::game::view::CardView]| {
        cards.iter().map(card_view_digest).collect::<Vec<_>>()
    };
    json!({
        "viewer": view.viewer,
        "revision": view.revision,
        "event": view.event,
        "passes": view.passes,
        "turn": view.turn,
        "attacks": view.attacks,
        "blocks": view.blocks,
        "result": view.result,
        "decision_actor": view.decision.as_ref().map(|decision| decision.actor),
        "decision": view.decision,
        "stack": view.stack.iter().map(|item| json!({
            "id": item.id,
            "kind": format!("{:?}", item.kind),
            "controller": item.controller,
            "definition": item.definition,
            "name": item.name,
            "source": item.source,
            "targets": item.targets,
        })).collect::<Vec<_>>(),
        "players": view.players.iter().map(|player| json!({
            "seat": player.seat,
            "label": player.label,
            "life": player.life,
            "poison": player.poison,
            "energy": player.energy,
            "turns_begun": player.turns_begun,
            "land_plays_remaining": player.land_plays_remaining,
            "eliminated": player.eliminated,
            "mana": player.mana,
            "hand_count": player.hand_count,
            "library_count": player.library_count,
            "hand": map_cards(&player.hand),
            "known_library_top": map_cards(&player.known_library_top),
            "battlefield": map_cards(&player.battlefield),
            "graveyard": map_cards(&player.graveyard),
            "exile": map_cards(&player.exile),
            "command": map_cards(&player.command),
        })).collect::<Vec<_>>(),
    })
}

fn assert_differential_step(
    left: &Game,
    right: &Game,
    left_events: &[Event],
    right_events: &[Event],
    seats: u16,
    label: &str,
) {
    assert_eq!(
        state_hash(left),
        state_hash(right),
        "{label}: state hash diverged"
    );
    assert_eq!(
        left.decision_owner(),
        right.decision_owner(),
        "{label}: decision owner diverged"
    );
    assert_eq!(
        event_sequence_signature(left_events),
        event_sequence_signature(right_events),
        "{label}: event sequence diverged"
    );
    for seat_idx in 0..seats {
        let seat = SeatId(seat_idx);
        let left_view = observe(left, seat);
        let right_view = observe(right, seat);
        assert_eq!(
            player_view_digest(&left_view),
            player_view_digest(&right_view),
            "{label}: player view diverged for seat {seat:?}"
        );
        if let (Some(ld), Some(rd)) = (&left_view.decision, &right_view.decision) {
            assert_eq!(
                legal_choice_set(ld),
                legal_choice_set(rd),
                "{label}: legal choice set diverged for seat {seat:?}"
            );
        }
    }
    assert_eq!(
        player_view_digest(&public(left)),
        player_view_digest(&public(right)),
        "{label}: spectator view diverged"
    );
}

fn collect_json_strings(value: &Value, out: &mut BTreeSet<String>) {
    match value {
        Value::String(text) => {
            out.insert(text.clone());
        }
        Value::Array(items) => {
            for item in items {
                collect_json_strings(item, out);
            }
        }
        Value::Object(map) => {
            for item in map.values() {
                collect_json_strings(item, out);
            }
        }
        _ => {}
    }
}

fn visible_public_refs(view: &Observation) -> BTreeSet<String> {
    let mut refs = BTreeSet::new();
    for player in &view.players {
        for card in player
            .hand
            .iter()
            .chain(&player.known_library_top)
            .chain(&player.battlefield)
            .chain(&player.graveyard)
            .chain(&player.exile)
            .chain(&player.command)
        {
            refs.insert(card.public_ref.clone());
        }
    }
    refs
}

fn assert_hidden_info_privacy_sentinels(game: &Game, seats: u16) {
    let seat_views: Vec<Observation> = (0..seats)
        .map(|seat| observe(game, SeatId(seat)))
        .collect();
    let spectator = public(game);
    assert!(spectator.library_advice().is_none());
    let decision_owner = game.decision_owner();
    let state = game.trusted_state();

    for (idx, view) in seat_views.iter().enumerate() {
        let seat = SeatId(idx as u16);
        if decision_owner != Some(seat) {
            assert!(
                view.decision.is_none(),
                "non-actor seat {seat:?} received a decision"
            );
            assert!(
                view.library_advice().is_none(),
                "non-actor seat {seat:?} received library advice"
            );
        }
    }

    let spectator_refs = visible_public_refs(&spectator);
    let mut spectator_event_strings = BTreeSet::new();
    collect_json_strings(
        &serde_json::to_value(
            game.event_page(Viewer::Spectator, 0, 200, false, None)
                .expect("spectator event page"),
        )
        .expect("serialize spectator events"),
        &mut spectator_event_strings,
    );

    for owner_idx in 0..usize::from(seats) {
        let owner = SeatId(owner_idx as u16);
        let owner_player = seat_views[owner_idx].player(owner).expect("owner seat");
        assert_eq!(
            spectator.player(owner).expect("spectator owner").hand_count,
            owner_player.hand.len()
        );
        let sentinels: Vec<_> = owner_player
            .hand
            .iter()
            .chain(&owner_player.known_library_top)
            .collect();

        for viewer_idx in 0..usize::from(seats) {
            if viewer_idx == owner_idx {
                continue;
            }
            let viewer = SeatId(viewer_idx as u16);
            let viewer_view = &seat_views[viewer_idx];
            assert_eq!(
                viewer_view.player(owner).expect("viewer owner").hand_count,
                owner_player.hand.len()
            );
            let viewer_refs = visible_public_refs(viewer_view);
            let mut viewer_event_strings = BTreeSet::new();
            collect_json_strings(
                &serde_json::to_value(
                    game.event_page(Viewer::Seat(viewer), 0, 200, false, None)
                        .expect("viewer event page"),
                )
                .expect("serialize viewer events"),
                &mut viewer_event_strings,
            );
            let mut viewer_decision_strings = BTreeSet::new();
            if let Some(decision) = &viewer_view.decision {
                collect_json_strings(
                    &serde_json::to_value(decision).expect("serialize decision"),
                    &mut viewer_decision_strings,
                );
            }
            for sentinel in &sentinels {
                let stored = state.card(sentinel.reference.id).expect("stored sentinel");
                if stored.known_to.contains(&viewer) || stored.revealed_to.contains(&viewer) {
                    continue;
                }
                assert!(
                    viewer_view.visible_card(sentinel.reference).is_none(),
                    "seat {viewer:?} leaked sentinel ref {:?} from {owner:?}",
                    sentinel.reference
                );
                assert!(
                    !viewer_refs.contains(&sentinel.public_ref),
                    "seat {viewer:?} leaked sentinel public_ref {} from {owner:?}",
                    sentinel.public_ref
                );
                assert!(
                    !viewer_event_strings.contains(&sentinel.public_ref),
                    "seat {viewer:?} event page leaked sentinel {} from {owner:?}",
                    sentinel.public_ref
                );
                assert!(
                    !viewer_decision_strings.contains(&sentinel.public_ref),
                    "seat {viewer:?} decision leaked sentinel {} from {owner:?}",
                    sentinel.public_ref
                );
            }
        }

        for sentinel in &sentinels {
            let stored = state.card(sentinel.reference.id).expect("stored sentinel");
            if !stored.revealed_to.is_empty() {
                continue;
            }
            assert!(
                spectator.visible_card(sentinel.reference).is_none(),
                "spectator leaked sentinel ref {:?} from {owner:?}",
                sentinel.reference
            );
            assert!(
                !spectator_refs.contains(&sentinel.public_ref),
                "spectator leaked sentinel public_ref {} from {owner:?}",
                sentinel.public_ref
            );
            assert!(
                !spectator_event_strings.contains(&sentinel.public_ref),
                "spectator event page leaked sentinel {} from {owner:?}",
                sentinel.public_ref
            );
        }
    }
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
    assert_hidden_info_privacy_sentinels(&game, seats);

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
    assert_hidden_info_privacy_sentinels(&game, seats);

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
    assert_hidden_info_privacy_sentinels(&game, seats);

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
    assert_differential_step(&game, &replay, &[], &[], seats, "mid_stack_replay");
    assert_hidden_info_privacy_sentinels(&replay, seats);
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
        assert_eq!(
            legal_choice_set(&current(&enabled, command.pilot)),
            legal_choice_set(&current(&disabled, command.pilot))
        );
        let on = enabled
            .submit(command)
            .expect("default authoritative Bolt command");
        let off = disabled
            .submit(command)
            .expect("explicit false authoritative Bolt command");
        assert_eq!(on.revision, off.revision);
        assert_eq!(on.events, off.events);
        assert_eq!(
            event_sequence_signature(&on.events),
            event_sequence_signature(&off.events)
        );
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

#[test]
fn differential_helpers_verify_hash_choices_events_and_all_seat_privacy() {
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CapabilityProfile, CardDefinition,
        CardProvenance, CardType, ManaColor, ManaCost, ManaOutput,
    };

    let prov = CardProvenance {
        oracle_source_hash: "a".repeat(64),
        rulings_source_hash: "b".repeat(64),
        card_program_fingerprint: "c".repeat(64),
        commander_legal: true,
    };
    let mut red_bundle = [0u32; 6];
    red_bundle[ManaColor::Red.index()] = 1;
    let mountain_def = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: MOUNTAIN.into(),
        name: "Mountain".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["mountain".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Red],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{MOUNTAIN}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(red_bundle)),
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
        source: prov.clone(),
        saga_final_chapter: None,
    };
    let mut green_colored = [0u16; 6];
    green_colored[ManaColor::Green.index()] = 1;
    let bear_def = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: GRIZZLY_BEARS.into(),
        name: "Grizzly Bears".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: vec![ManaColor::Green],
        color_identity: vec![ManaColor::Green],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: green_colored,
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{GRIZZLY_BEARS}:spell"),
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
        }],
        source: prov,
        saga_final_chapter: None,
    };
    let cards = vec![mountain_def, bear_def];
    let programs: Vec<(&str, &str)> = cards
        .iter()
        .map(|card| (card.id.as_str(), card.source.card_program_fingerprint.as_str()))
        .collect();
    let profile_sha = canonical_sha256_hex(&json!({
        "profile": CapabilityProfile::CommanderReview,
        "programs": programs,
    }));
    let mut pack = json!({
        "schema_version": 3,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-test-fixture",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": "0".repeat(64),
            "oracle_source_sha256": "0".repeat(64),
            "rulings_source_sha256": "0".repeat(64),
            "capability_registry_fingerprint": "0".repeat(64),
            "capability_evidence_fingerprint": "0".repeat(64),
            "authoring_inputs_sha256": "0".repeat(64),
            "producer_extension_sha256": "0".repeat(64),
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": profile_sha,
            },
        },
        "cards": cards,
        "decks": [],
        "token_definitions": [],
    });
    let fp = canonical_sha256_hex(&pack);
    pack["fingerprint"] = json!(fp);
    let catalog = Arc::new(
        Catalog::from_json(&serde_json::to_vec(&pack).expect("encode synthetic catalog"))
            .expect("validate synthetic catalog"),
    );

    let make_game = |catalog: Arc<Catalog>| {
        let fixture = Fixture {
            game_id: "differential-4p-sentinel".into(),
            seed: 4242,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C", "D"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: vec![
                fixture_card(MOUNTAIN, A, Zone::Hand, false),
                fixture_card(GRIZZLY_BEARS, A, Zone::Hand, false),
                fixture_card(GRIZZLY_BEARS, B, Zone::Hand, false),
                fixture_card(GRIZZLY_BEARS, SeatId(2), Zone::Hand, false),
                fixture_card(GRIZZLY_BEARS, SeatId(3), Zone::Hand, false),
            ],
        };
        Game::from_checked_fixture(catalog, fixture).expect("create 4p sentinel fixture")
    };

    let mut left = make_game(Arc::clone(&catalog));
    let mut right = make_game(Arc::clone(&catalog));
    assert_differential_step(&left, &right, &[], &[], 4, "initial");
    assert_hidden_info_privacy_sentinels(&left, 4);

    let start_hash = state_hash(&left);
    let mut commands = Vec::new();
    let source = zone_object(&left, A, Zone::Hand, MOUNTAIN);
    let play = command(
        &left,
        A,
        |action| matches!(action, Action::PlayLand { source: card } if *card == source),
    );
    let lt = submit(&mut left, &mut commands, play.clone());
    let rt = right.submit(&play).expect("mirror land play");
    assert_ne!(state_hash(&left), start_hash, "state hash must reflect mutation");
    assert_differential_step(&left, &right, &lt.events, &rt.events, 4, "after_play_land");
    assert_hidden_info_privacy_sentinels(&left, 4);

    let mut saved = snapshot_bytes(&left);
    let mut restored = Game::restore(
        Arc::clone(&catalog),
        serde_json::from_slice::<Snapshot>(&saved).expect("decode mid-game snapshot"),
    )
    .expect("restore mid-game snapshot");
    assert_differential_step(&left, &restored, &[], &[], 4, "after_restore");
    assert_hidden_info_privacy_sentinels(&restored, 4);

    let mut dummy = Vec::new();
    let pass_l = round(&mut left, &mut commands, A, 4);
    let pass_r = round(&mut right, &mut dummy, A, 4);
    let mut dummy_restored = Vec::new();
    let pass_s = round(&mut restored, &mut dummy_restored, A, 4);
    assert_differential_step(
        &left,
        &right,
        &pass_l.events,
        &pass_r.events,
        4,
        "after_round_twin",
    );
    assert_differential_step(
        &left,
        &restored,
        &pass_l.events,
        &pass_s.events,
        4,
        "after_round_restored",
    );
    assert_hidden_info_privacy_sentinels(&left, 4);

    // Ensure raw snapshot hash sensitivity via mutation of a cloned JSON field.
    let mut modified: Value = serde_json::from_slice(&saved).expect("decode saved JSON");
    modified["state"]["players"][0]["life"] = json!(39);
    assert_ne!(
        canonical_sha256_hex(&modified),
        canonical_sha256_hex(&serde_json::from_slice::<Value>(&saved).expect("orig JSON"))
    );
    saved.clear();
}

#[test]
fn v6_sweep2_mana_output_and_damage_rule_serde_hash_determinism() {
    use _np_rules_native::game::artifacts::damage_rules::{
        DamageRecipientPredicate, DamageRule,
    };
    use _np_rules_native::game::artifacts::quantity::{
        QueryDomain, QueryQuantity, QueryReduction,
    };
    use _np_rules_native::game::artifacts::{CardType, ManaColor, ManaOutput, ObjectPredicate};

    let outputs = vec![
        ManaOutput::ControlledLandSubtypePair {
            subtypes: ["island".into(), "swamp".into()],
            output: [0, 1, 1, 0, 0, 0],
        },
        ManaOutput::ControlledCreatureThreshold {
            minimum_count: 2,
            output: [0, 0, 0, 0, 2, 0],
            predicate: None,
        },
        ManaOutput::PublicBoard {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            color: ManaColor::Green,
            per_unit: 1,
        },
        ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Red,
            per_opponent: 1,
        },
    ];
    for output in outputs {
        assert!(output.validate().is_ok());
        let wire1 = serde_json::to_value(&output).unwrap();
        let decoded: ManaOutput = serde_json::from_value(wire1.clone()).unwrap();
        assert_eq!(decoded, output);
        let wire2 = serde_json::to_value(&decoded).unwrap();
        assert_eq!(canonical_sha256_hex(&wire1), canonical_sha256_hex(&wire2));
    }

    let double = DamageRule::Multiply {
        factor: 2,
        source: ObjectPredicate::default(),
        recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
        combat: Some(true),
    };
    let triple = DamageRule::Multiply {
        factor: 3,
        source: ObjectPredicate::default(),
        recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
        combat: Some(true),
    };
    assert_ne!(
        canonical_sha256_hex(&serde_json::to_value(&double).unwrap()),
        canonical_sha256_hex(&serde_json::to_value(&triple).unwrap())
    );
}

fn synthetic_catalog() -> Arc<Catalog> {
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CapabilityProfile, CardDefinition,
        CardProvenance, CardType, ManaColor, ManaCost, ManaOutput,
    };

    let prov = CardProvenance {
        oracle_source_hash: "a".repeat(64),
        rulings_source_hash: "b".repeat(64),
        card_program_fingerprint: "c".repeat(64),
        commander_legal: true,
    };
    let mut red_bundle = [0u32; 6];
    red_bundle[ManaColor::Red.index()] = 1;
    let mountain_def = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: MOUNTAIN.into(),
        name: "Mountain".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["mountain".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Red],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{MOUNTAIN}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(red_bundle)),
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
        source: prov.clone(),
        saga_final_chapter: None,
    };
    let mut green_colored = [0u16; 6];
    green_colored[ManaColor::Green.index()] = 1;
    let bear_def = CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: GRIZZLY_BEARS.into(),
        name: "Grizzly Bears".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["bear".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: Vec::new(),
        colors: vec![ManaColor::Green],
        color_identity: vec![ManaColor::Green],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: green_colored,
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{GRIZZLY_BEARS}:spell"),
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
        }],
        source: prov,
        saga_final_chapter: None,
    };
    let cards = vec![mountain_def, bear_def];
    let programs: Vec<(&str, &str)> = cards
        .iter()
        .map(|card| (card.id.as_str(), card.source.card_program_fingerprint.as_str()))
        .collect();
    let profile_sha = canonical_sha256_hex(&json!({
        "profile": CapabilityProfile::CommanderReview,
        "programs": programs,
    }));
    let mut pack = json!({
        "schema_version": 3,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v0-test-fixture",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": "0".repeat(64),
            "oracle_source_sha256": "0".repeat(64),
            "rulings_source_sha256": "0".repeat(64),
            "capability_registry_fingerprint": "0".repeat(64),
            "capability_evidence_fingerprint": "0".repeat(64),
            "authoring_inputs_sha256": "0".repeat(64),
            "producer_extension_sha256": "0".repeat(64),
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": profile_sha,
            },
        },
        "cards": cards,
        "decks": [],
        "token_definitions": [],
    });
    let fp = canonical_sha256_hex(&pack);
    pack["fingerprint"] = json!(fp);
    Arc::new(
        Catalog::from_json(&serde_json::to_vec(&pack).expect("encode synthetic catalog"))
            .expect("validate synthetic catalog"),
    )
}

fn synthetic_4p_game(catalog: Arc<Catalog>, game_id: &str, seed: u64) -> Game {
    let fixture = Fixture {
        game_id: game_id.into(),
        seed,
        first_player: A,
        config: GameConfig::default(),
        players: ["A", "B", "C", "D"]
            .into_iter()
            .map(|label| FixturePlayer {
                label: label.into(),
                life: 40,
            })
            .collect(),
        cards: vec![
            fixture_card(MOUNTAIN, A, Zone::Hand, false),
            fixture_card(GRIZZLY_BEARS, A, Zone::Hand, false),
            fixture_card(GRIZZLY_BEARS, B, Zone::Hand, false),
            fixture_card(GRIZZLY_BEARS, SeatId(2), Zone::Hand, false),
            fixture_card(GRIZZLY_BEARS, SeatId(3), Zone::Hand, false),
        ],
    };
    Game::from_checked_fixture(catalog, fixture).expect("create synthetic 4p game")
}

fn concede(game: &Game, actor: SeatId) -> Command {
    let mut cmd = command(game, actor, |action| matches!(action, Action::Concede));
    cmd.selection.choices.push(ChoiceInput {
        slot: "concede".into(),
        values: vec![ChoiceValue::Option {
            id: "confirm".into(),
        }],
    });
    cmd
}

#[test]
fn stale_revision_and_foreign_pilot_rejections_preserve_state_hash() {
    let catalog = synthetic_catalog();
    let mut game = synthetic_4p_game(catalog, "diff-rejection-invariants", 9001);
    let initial_hash = state_hash(&game);
    let mut accepted = Vec::new();

    let source = zone_object(&game, A, Zone::Hand, MOUNTAIN);
    let old_play = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { source: card } if *card == source),
    );
    submit(&mut game, &mut accepted, old_play.clone());
    let after_land_hash = state_hash(&game);
    assert_ne!(after_land_hash, initial_hash);

    reject_unchanged(&mut game, &old_play, ErrorCode::StaleRevision);
    assert_eq!(state_hash(&game), after_land_hash);

    let pass_a = command(&game, A, |action| matches!(action, Action::Pass));
    let mut future_rev = pass_a.clone();
    future_rev.expected_revision = pass_a.expected_revision + 1;
    reject_unchanged(&mut game, &future_rev, ErrorCode::StaleRevision);
    assert_eq!(state_hash(&game), after_land_hash);

    for pilot in [B, SeatId(2), SeatId(3), SeatId(4)] {
        let mut foreign = pass_a.clone();
        foreign.pilot = pilot;
        reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
        assert_eq!(state_hash(&game), after_land_hash);
    }

    pass(&mut game, &mut accepted, A);
    let after_pass_hash = state_hash(&game);
    let mut stale_actor_pass = command(&game, B, |action| matches!(action, Action::Pass));
    stale_actor_pass.pilot = A;
    reject_unchanged(&mut game, &stale_actor_pass, ErrorCode::ForeignPilot);
    assert_eq!(state_hash(&game), after_pass_hash);
}

#[test]
fn hidden_info_privacy_sentinels_hold_for_all_seats_spectator_and_eliminated_seat() {
    let catalog = synthetic_catalog();
    let mut game = synthetic_4p_game(catalog, "diff-privacy-eliminated", 9002);
    let mut accepted = Vec::new();
    let b_hand_ref = zone_object(&game, B, Zone::Hand, GRIZZLY_BEARS);

    assert_hidden_info_privacy_sentinels(&game, 4);
    assert!(observe(&game, B).visible_card(b_hand_ref).is_some());
    for viewer in [A, SeatId(2), SeatId(3)] {
        assert!(observe(&game, viewer).visible_card(b_hand_ref).is_none());
    }
    assert!(public(&game).visible_card(b_hand_ref).is_none());

    pass(&mut game, &mut accepted, A);
    assert_hidden_info_privacy_sentinels(&game, 4);

    let cmd = concede(&game, B);
    let transition = submit(&mut game, &mut accepted, cmd);
    assert!(transition.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == B
    )));

    let b_view = observe(&game, B);
    let b_player = b_view.player(B).expect("eliminated seat row");
    assert!(b_player.eliminated);
    assert_eq!(b_player.hand_count, 0);
    assert!(b_player.hand.is_empty());
    assert!(b_view.visible_card(b_hand_ref).is_none());
    assert!(b_view.decision.is_none());
    for viewer in [A, SeatId(2), SeatId(3)] {
        assert!(observe(&game, viewer).visible_card(b_hand_ref).is_none());
    }
    assert!(public(&game).visible_card(b_hand_ref).is_none());
    assert_hidden_info_privacy_sentinels(&game, 4);
}

#[test]
fn deterministic_rng_and_replay_equivalence_across_cold_save_reopen_mid_game() {
    let catalog = synthetic_catalog();
    let mut live = synthetic_4p_game(Arc::clone(&catalog), "diff-cold-replay", 9003);
    let mut twin = synthetic_4p_game(Arc::clone(&catalog), "diff-cold-replay", 9003);
    let mut commands = Vec::new();
    let mut twin_commands = Vec::new();

    let source = zone_object(&live, A, Zone::Hand, MOUNTAIN);
    let play = command(
        &live,
        A,
        |action| matches!(action, Action::PlayLand { source: card } if *card == source),
    );
    submit(&mut live, &mut commands, play.clone());
    submit(&mut twin, &mut twin_commands, play);

    let bf_mountain = zone_object(&live, A, Zone::Battlefield, MOUNTAIN);
    let tap = command(
        &live,
        A,
        |action| matches!(action, Action::Activate { source: card, .. } if *card == bf_mountain),
    );
    submit(&mut live, &mut commands, tap.clone());
    submit(&mut twin, &mut twin_commands, tap);
    assert_eq!(public(&live).player(A).unwrap().mana[RED], 1);

    let pass_a = command(&live, A, |action| matches!(action, Action::Pass));
    submit(&mut live, &mut commands, pass_a.clone());
    submit(&mut twin, &mut twin_commands, pass_a);

    let replay_from = commands.len();
    let saved = snapshot_bytes(&live);
    let saved_json: Value = serde_json::from_slice(&saved).expect("decode mid-game JSON");

    let live_events = {
        let mut events = Vec::new();
        for actor in [B, SeatId(2), SeatId(3)] {
            events.extend(pass(&mut live, &mut commands, actor).events);
        }
        assert_eq!(public(&live).turn.step, Step::BeginningCombat);
        for actor in [A, B, SeatId(2), SeatId(3)] {
            events.extend(pass(&mut live, &mut commands, actor).events);
        }
        events
    };
    let twin_events = {
        let mut events = Vec::new();
        for actor in [B, SeatId(2), SeatId(3)] {
            events.extend(pass(&mut twin, &mut twin_commands, actor).events);
        }
        for actor in [A, B, SeatId(2), SeatId(3)] {
            events.extend(pass(&mut twin, &mut twin_commands, actor).events);
        }
        events
    };

    let mut reopened = Game::restore(
        Arc::clone(&catalog),
        serde_json::from_slice::<Snapshot>(&saved).expect("decode snapshot for cold reopen"),
    )
    .expect("cold reopen mid-game snapshot");
    let reopened_json: Value = serde_json::to_value(reopened.snapshot()).expect("encode reopened");
    assert_eq!(reopened_json["state"]["rng"], saved_json["state"]["rng"]);

    let mut reopened_events = Vec::new();
    for cmd in &commands[replay_from..] {
        reopened_events.extend(
            reopened
                .submit(cmd)
                .expect("replay post-checkpoint command")
                .events,
        );
    }

    assert_eq!(snapshot_bytes(&reopened), snapshot_bytes(&live));
    assert_eq!(snapshot_bytes(&twin), snapshot_bytes(&live));
    assert_differential_step(&live, &reopened, &live_events, &reopened_events, 4, "cold_reopen");
    assert_differential_step(&live, &twin, &live_events, &twin_events, 4, "twin_replay");
    assert_hidden_info_privacy_sentinels(&reopened, 4);
}

#[test]
fn four_player_commander_elimination_continues_turn_and_priority_order() {
    let catalog = synthetic_catalog();
    let mut game = synthetic_4p_game(Arc::clone(&catalog), "diff-4p-elimination", 9004);
    let mut accepted = Vec::new();

    assert_eq!(public(&game).turn.number, 1);
    assert_eq!(public(&game).turn.step, Step::PrecombatMain);
    assert_eq!(public(&game).turn.active, A);
    assert_eq!(game.decision_owner(), Some(A));

    pass(&mut game, &mut accepted, A);
    assert_eq!(game.decision_owner(), Some(B));

    let concede_b = concede(&game, B);
    let elim = submit(&mut game, &mut accepted, concede_b);
    assert!(elim.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == B
    )));
    assert!(!game.is_over());
    let pub_after_elim = public(&game);
    assert!(pub_after_elim.player(B).unwrap().eliminated);
    for seat in [A, SeatId(2), SeatId(3)] {
        assert!(!pub_after_elim.player(seat).unwrap().eliminated);
    }
    assert_eq!(pub_after_elim.turn.step, Step::PrecombatMain);
    assert_eq!(pub_after_elim.turn.active, A);
    assert_eq!(game.decision_owner(), Some(SeatId(2)));

    let mut eliminated_attempt = command(&game, SeatId(2), |action| matches!(action, Action::Pass));
    eliminated_attempt.pilot = B;
    reject_unchanged(&mut game, &eliminated_attempt, ErrorCode::ForeignPilot);

    pass(&mut game, &mut accepted, SeatId(2));
    assert_eq!(game.decision_owner(), Some(SeatId(3)));
    pass(&mut game, &mut accepted, SeatId(3));
    assert_eq!(game.decision_owner(), Some(A));
    pass(&mut game, &mut accepted, A);

    assert_eq!(public(&game).turn.step, Step::BeginningCombat);
    assert_eq!(public(&game).turn.active, A);
    assert_eq!(game.decision_owner(), Some(A));

    let saved = snapshot_bytes(&game);
    let mut reopened = Game::restore(
        catalog,
        serde_json::from_slice::<Snapshot>(&saved).expect("decode post-elimination snapshot"),
    )
    .expect("restore post-elimination state");

    let mut live_events = Vec::new();
    let mut reopened_events = Vec::new();
    let mut reopened_accepted = Vec::new();
    for seat in [A, SeatId(2), SeatId(3)] {
        live_events.extend(pass(&mut game, &mut accepted, seat).events);
        reopened_events.extend(pass(&mut reopened, &mut reopened_accepted, seat).events);
    }
    assert_ne!(public(&game).turn.step, Step::BeginningCombat);
    assert_eq!(public(&game).turn.active, A);
    assert_differential_step(
        &game,
        &reopened,
        &live_events,
        &reopened_events,
        4,
        "post_elim_continue",
    );
}
