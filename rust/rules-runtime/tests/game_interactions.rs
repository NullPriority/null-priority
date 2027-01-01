#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::{CapabilityProfile, CardType, Keyword, ManaColor};
use _np_rules_native::game::events::{DamageTarget, Event, EventId, EventKind};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, GameFormat, ObjectKind, ObjectRef, SeatId,
    Snapshot, Zone,
};
use _np_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, PaymentQuoteRequest, Selection, Target,
    Transition, Viewer,
};
use _np_rules_native::game::{Catalog, Game, Observation};
use serde_json::{Value, json};
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::sync::Arc;

#[path = "game_interactions/cda_pricing.rs"]
mod cda_pricing;
#[path = "game_interactions/cohort_interactions.rs"]
mod cohort_interactions;
#[path = "game_interactions/registered_constructed.rs"]
mod registered_constructed;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";
const ISLAND: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
const BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const UNSUMMON: &str = "837182db-1bf3-4a2c-bd01-1af9d9873561";
const TATYOVA: &str = "0715e860-3b3b-4331-9718-207973e94fee";
const TALRAND: &str = "ea1eb902-a23c-44ff-9169-19baf71de238";
const TORBRAN: &str = "8c3495bf-02e7-4ad9-949d-92eb3d2b662a";
const PRIVATE_DRAW: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
const GORECLAW: &str = "befb211f-37ca-4083-98d4-9ff1f28be3f2";
const BALOTH: &str = "3191c6ca-4d25-4ba3-bfe1-4aeab1295573";
const COURSER: &str = "e876d1fc-3acd-41a3-a34b-2bfa83204393";
const FOREST: &str = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6";
const ANTHEM: &str = "e3886fe8-9b76-4613-8891-4ec74657c087";

fn card(definition: &str, seat: SeatId, zone: Zone, commander: bool) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner: seat,
        controller: seat,
        zone,
        tapped: false,
        commander,
    }
}

fn fixture(catalog: Arc<Catalog>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "certify-m2-cast-trigger-replacement".into(),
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
            cards: vec![
                card(TATYOVA, A, Zone::Battlefield, false),
                card(TORBRAN, A, Zone::Battlefield, true),
                card(MOUNTAIN, A, Zone::Hand, false),
                card(BOLT, A, Zone::Hand, false),
                card(PRIVATE_DRAW, A, Zone::Library, false),
                card(TALRAND, B, Zone::Battlefield, true),
                card(ISLAND, B, Zone::Battlefield, false),
                card(UNSUMMON, B, Zone::Hand, false),
            ],
        },
    )
    .expect("real V2 interaction fixture")
}

fn observe(game: &Game, viewer: Viewer) -> Observation {
    game.observe(viewer).expect("authorized native observation")
}

fn find_object(game: &Game, viewer: SeatId, definition: &str) -> ObjectRef {
    let view = observe(game, Viewer::Seat(viewer));
    view.players
        .iter()
        .flat_map(|player| [&player.battlefield, &player.hand, &player.command])
        .flatten()
        .find(|item| item.definition.as_deref() == Some(definition))
        .unwrap_or_else(|| panic!("missing visible object {definition}"))
        .reference
}

fn command(
    game: &Game,
    actor: SeatId,
    predicate: impl Fn(&Action) -> bool,
    selection: Option<ChoiceValue>,
) -> Command {
    assert_eq!(game.decision_owner(), Some(actor));
    let decision = observe(game, Viewer::Seat(actor))
        .decision
        .expect("current native decision");
    let offer = decision
        .offers
        .iter()
        .find(|offer| predicate(&offer.action))
        .unwrap_or_else(|| panic!("missing offered action in {:?}", decision.offers));
    let choices = selection
        .map(|value| {
            let slot = offer
                .choices
                .iter()
                .find(|slot| slot.accepts(&value))
                .unwrap_or_else(|| panic!("selection {value:?} missing from {:?}", offer.choices));
            ChoiceInput {
                slot: slot.id.clone(),
                values: vec![value],
            }
        })
        .into_iter()
        .collect();
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

fn submit(game: &mut Game, commands: &mut Vec<Command>, input: Command) -> Transition {
    let response = game.submit(&input).expect("ordinary authoritative command");
    assert_eq!(response.revision, input.expected_revision + 1);
    commands.push(input);
    response
}

fn pay_and_cast(
    game: &mut Game,
    commands: &mut Vec<Command>,
    seat: SeatId,
    land: &str,
    spell: &str,
    target: Target,
) -> Transition {
    let mana_source = find_object(game, seat, land);
    let payment = command(
        game,
        seat,
        |action| matches!(action, Action::Activate { source, .. } if *source == mana_source),
        None,
    );
    submit(game, commands, payment);
    let spell_source = find_object(game, seat, spell);
    let cast = command(
        game,
        seat,
        |action| matches!(action, Action::Cast { source, .. } if *source == spell_source),
        Some(ChoiceValue::Target { target }),
    );
    submit(game, commands, cast)
}

fn pass(game: &mut Game, commands: &mut Vec<Command>, actor: SeatId) -> Transition {
    let input = command(game, actor, |action| matches!(action, Action::Pass), None);
    submit(game, commands, input)
}

fn pass_round(game: &mut Game, commands: &mut Vec<Command>, first: SeatId) -> Transition {
    pass(game, commands, first);
    let second = if first == A { B } else { A };
    pass(game, commands, second)
}

fn stack_names(game: &Game) -> Vec<String> {
    observe(game, Viewer::Spectator)
        .stack
        .into_iter()
        .map(|item| item.name.expect("public stack name"))
        .collect()
}

fn trigger_from(events: &[Event], card: &str, cause: EventId, controller: SeatId) {
    assert_eq!(
        events.iter().filter(
            |event| matches!(&event.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.card == card && occurrence.cause == cause && occurrence.controller == controller)
        ).count(),
        1,
        "one trigger attributed to the committed fact",
    );
}

fn snapshot(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).expect("serialize trusted fixture snapshot")
}

fn check_stale_public_disclosure(game: &Game, catalog: &Arc<Catalog>) {
    for viewer in [Viewer::Seat(B), Viewer::Spectator] {
        let view = observe(game, viewer);
        let announced = &view.stack[0];
        assert_eq!(announced.name.as_deref(), Some("Tatyova, Benthic Druid"));
        assert!(announced.source.is_none(), "no hidden hand reference");
        assert!(
            announced.definition.is_none(),
            "no live-card metadata for the departed source"
        );
    }

    let current: Value = serde_json::from_slice(&snapshot(game)).expect("decode trusted fixture");
    let mut stale_legacy = current.clone();
    let entry = stale_legacy["state"]["scheduler"]["stack"][0]
        .as_object_mut()
        .expect("saved trigger");
    let stamp = entry
        .remove("public_announcement")
        .expect("exact public announcement receipt");
    let event = stale_legacy["state"]["events"]["journal"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|event| event["id"] == stamp)
        .expect("existing announcement event");
    let removed = event["kind"]["data"]
        .as_object_mut()
        .unwrap()
        .remove("disclosure");
    assert!(
        removed.is_some(),
        "receipt contained the public disclosure proof"
    );

    let reopened = Game::restore(
        Arc::clone(catalog),
        serde_json::from_value(stale_legacy).unwrap(),
    )
    .expect("legacy stack state without an announcement receipt can still restore");
    let generic = &observe(&reopened, Viewer::Spectator).stack[0];
    assert!(generic.name.is_none());
    assert!(generic.definition.is_none());
    assert!(generic.source.is_none());

    let mut wrong = current;
    let bolt_stamp = wrong["state"]["scheduler"]["stack"][1]["public_announcement"].clone();
    assert_ne!(bolt_stamp, stamp);
    assert!(!bolt_stamp.is_null());
    wrong["state"]["scheduler"]["stack"][0]["public_announcement"] = bolt_stamp;
    let rejected = Game::restore(Arc::clone(catalog), serde_json::from_value(wrong).unwrap())
        .err()
        .expect("a different stack entry cannot authorize this disclosure");
    assert_eq!(rejected.code, ErrorCode::InvalidState);
}

fn reject_unchanged(game: &mut Game, input: &Command, expected: ErrorCode) {
    let before = snapshot(game);
    let rejection = game
        .submit(input)
        .expect_err("rejected command reached commit");
    assert_eq!(rejection.code, expected, "{rejection}");
    assert_eq!(snapshot(game), before);
}

fn store(path: &Path, value: &impl serde::Serialize) {
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .unwrap_or_else(|error| panic!("create {}: {error}", path.display()));
    serde_json::to_writer_pretty(&mut output, value).expect("write synthetic witness");
}

fn run(catalog: Arc<Catalog>, bounce_commander: bool) -> Value {
    let mut game = fixture(Arc::clone(&catalog));
    let initial = game.snapshot();
    let mut commands = Vec::new();
    let mountain = find_object(&game, A, MOUNTAIN);
    let land = command(
        &game,
        A,
        |action| matches!(action, Action::PlayLand { source } if *source == mountain),
        None,
    );
    let entry = submit(&mut game, &mut commands, land);
    let committed_entry = entry.events.iter().find(|event| matches!(
        &event.kind, EventKind::ZoneChanged { entry: Some(facts), origin: Zone::Hand, destination: Zone::Battlefield, .. }
            if facts.controller == A && facts.has_type(CardType::Land) && facts.name == "Mountain"
    )).expect("land arrival froze the public fact");
    trigger_from(&entry.events, TATYOVA, committed_entry.id, A);
    assert_eq!(stack_names(&game), ["Tatyova, Benthic Druid"]);

    let bolt = pay_and_cast(
        &mut game,
        &mut commands,
        A,
        MOUNTAIN,
        BOLT,
        Target::Player { seat: B },
    );
    assert!(bolt.events.iter().any(|event| matches!(
        &event.kind, EventKind::SpellCast { seat: A, facts: Some(facts), .. }
            if facts.colors == [ManaColor::Red]
    )));
    pass(&mut game, &mut commands, A);

    let target = if bounce_commander { TORBRAN } else { TATYOVA };
    let before_bounce = find_object(&game, A, target);
    let unsummon = pay_and_cast(
        &mut game,
        &mut commands,
        B,
        ISLAND,
        UNSUMMON,
        Target::Object {
            object: before_bounce,
        },
    );
    let cast = unsummon
        .events
        .iter()
        .find(|event| {
            matches!(&event.kind, EventKind::SpellCast { seat: B, facts: Some(facts), .. }
            if facts.colors == [ManaColor::Blue] && facts.name == "Unsummon")
        })
        .expect("Talrand's response uses the actual blue spell cast fact");
    trigger_from(&unsummon.events, TALRAND, cast.id, B);
    assert_eq!(
        stack_names(&game),
        [
            "Tatyova, Benthic Druid",
            "Lightning Bolt",
            "Unsummon",
            "Talrand, Sky Summoner"
        ],
    );

    pass_round(&mut game, &mut commands, B);
    assert_eq!(
        stack_names(&game),
        ["Tatyova, Benthic Druid", "Lightning Bolt", "Unsummon"]
    );
    let public = observe(&game, Viewer::Spectator);
    let player = public.player(B).expect("B observation");
    let trusted = game.snapshot();
    let token = player
        .battlefield
        .iter()
        .find(|item| {
            trusted
                .state()
                .object(item.reference)
                .is_ok_and(|object| object.kind == ObjectKind::Token)
        })
        .expect("actual child token on B's battlefield");
    assert_eq!((token.power, token.toughness), (Some(2), Some(2)));
    assert!(token.keywords.contains(&Keyword::Flying));
    assert_eq!(token.name.as_deref(), Some("Drake Token"));

    pass_round(&mut game, &mut commands, A);
    if bounce_commander {
        assert_eq!(
            stack_names(&game),
            ["Tatyova, Benthic Druid", "Lightning Bolt", "Unsummon"]
        );
        assert_eq!(find_object(&game, A, TORBRAN), before_bounce);
        assert!(observe(&game, Viewer::Seat(B)).decision.is_none());
        assert!(observe(&game, Viewer::Spectator).decision.is_none());

        let held = game.snapshot();
        let mut reopened = Game::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<Snapshot>(&snapshot(&game)).unwrap(),
        )
        .expect("restore the owner-bound, pre-movement replacement");
        let choose = command(
            &reopened,
            A,
            |action| matches!(action, Action::Choose),
            Some(ChoiceValue::Option {
                id: "command".into(),
            }),
        );
        let mut foreign = choose.clone();
        foreign.pilot = B;
        reject_unchanged(&mut reopened, &foreign, ErrorCode::ForeignPilot);
        let original = submit(&mut game, &mut commands, choose.clone());
        let restored = reopened
            .submit(&choose)
            .expect("resume exact checkpoint once");
        assert_eq!(restored.events, original.events);
        assert_eq!(snapshot(&reopened), snapshot(&game));
        let public = observe(&game, Viewer::Spectator);
        let commander = public
            .player(A)
            .unwrap()
            .command
            .iter()
            .find(|item| item.definition.as_deref() == Some(TORBRAN))
            .expect("the affected owner's chosen command-zone destination");
        assert_ne!(commander.reference, before_bounce);
        if let Some(directory) = std::env::var_os("NP_NATIVE_M2_CERT_RECEIPT_DIR") {
            let directory = PathBuf::from(directory);
            store(&directory.join("held-command-zone.json"), &held);
            store(&directory.join("held-command-response.json"), &choose);
        }
    } else {
        let public = observe(&game, Viewer::Spectator);
        let player = public.player(A).unwrap();
        assert!(
            !player
                .battlefield
                .iter()
                .any(|card| card.definition.as_deref() == Some(TATYOVA))
        );
        assert_eq!(observable_hand_count(&game, A), 1);
        check_stale_public_disclosure(&game, &catalog);
    }
    assert_eq!(
        stack_names(&game),
        ["Tatyova, Benthic Druid", "Lightning Bolt"]
    );

    let amount = if bounce_commander { 3 } else { 5 };
    let damage = pass_round(&mut game, &mut commands, A);
    assert!(damage.events.iter().any(|event| matches!(
        event.kind, EventKind::Damage { target: DamageTarget::Player(B), dealt, affected: Some(B), combat: false, .. }
            if dealt == amount
    )));
    assert_eq!(
        observe(&game, Viewer::Spectator).player(B).unwrap().life,
        40 - amount as i32
    );
    assert_eq!(stack_names(&game), ["Tatyova, Benthic Druid"]);

    let draw = pass_round(&mut game, &mut commands, A);
    let gain = draw
        .events
        .iter()
        .position(|event| {
            matches!(
                event.kind,
                EventKind::LifeGained {
                    seat: A,
                    amount: 1,
                    ..
                } | EventKind::LifeChanged { seat: A, delta: 1 }
            )
        })
        .expect("Tatyova's earlier trigger gains one first");
    let draw_event = draw
        .events
        .iter()
        .position(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
        .expect("Tatyova draws exactly one later in the resolution");
    assert!(gain < draw_event);
    assert_eq!(
        observe(&game, Viewer::Spectator).player(A).unwrap().life,
        41
    );
    assert!(stack_names(&game).is_empty());
    assert_eq!(game.decision_owner(), Some(A));
    let secret = find_object(&game, A, PRIVATE_DRAW);
    assert!(
        observe(&game, Viewer::Seat(B))
            .visible_card(secret)
            .is_none()
    );
    assert!(
        observe(&game, Viewer::Spectator)
            .visible_card(secret)
            .is_none()
    );
    let public_page = game
        .event_page(Viewer::Spectator, 0, 200, false, None)
        .unwrap();
    let history = serde_json::to_value(public_page).unwrap();
    assert!(
        history["events"]
            .as_array()
            .unwrap()
            .iter()
            .any(|row| row["code"] == "card.draw")
    );
    assert!(!history.to_string().contains("Grizzly Bears"));

    let mut replay = Game::restore(catalog, initial.clone()).expect("restore before interaction");
    for input in &commands {
        replay
            .submit(input)
            .expect("replay exact typed input in production Game");
    }
    assert_eq!(snapshot(&replay), snapshot(&game));
    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_CERT_RECEIPT_DIR") {
        let directory = PathBuf::from(directory);
        let name = if bounce_commander {
            "bounce-commander"
        } else {
            "bounce-trigger-source"
        };
        store(&directory.join(format!("{name}-start.json")), &initial);
        store(&directory.join(format!("{name}-commands.json")), &commands);
    }
    json!({
        "bounce_commander": bounce_commander,
        "commands": commands.len(),
        "life": [41, 40 - amount as i32],
        "token_count": 1,
        "draw_identity_public": false,
        "priority": A.0,
    })
}

fn observable_hand_count(game: &Game, seat: SeatId) -> usize {
    observe(game, Viewer::Spectator)
        .player(seat)
        .unwrap()
        .hand_count
}

#[test]
#[ignore = "requires the pinned V2 interaction pack in NP_NATIVE_GAME_PACK_V2"]
fn native_v2_held_cast_entry_token_and_live_damage_interaction() {
    let file = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("approved native V2 pack");
    let data = fs::read(file).expect("read prepared V2 pack");
    let wire: Value = serde_json::from_slice(&data).expect("read native pack header");
    assert_eq!(
        wire["schema_version"], 2,
        "this witness requires real V2 artifact admission"
    );
    let catalog = Arc::new(Catalog::from_json(&data).expect("load and validate the V2 artifacts"));
    let outcomes = [run(Arc::clone(&catalog), true), run(catalog, false)];
    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("m2-interactions.json"),
            &outcomes,
        );
    }
}

fn real_two_seat_fixture(game_id: String, config: GameConfig, cards: Vec<FixtureCard>) -> Fixture {
    let life = config.starting_life;
    Fixture {
        game_id,
        seed: 41,
        first_player: A,
        config,
        players: vec![
            FixturePlayer {
                label: "A".into(),
                life,
            },
            FixturePlayer {
                label: "B".into(),
                life,
            },
        ],
        cards,
    }
}

fn real_owner_hand_fixture(format: GameFormat, review_profile: CapabilityProfile) -> Fixture {
    let mut borrowed = card(PRIVATE_DRAW, A, Zone::Battlefield, false);
    borrowed.controller = B;
    let life = if format == GameFormat::Commander {
        40
    } else {
        20
    };
    real_two_seat_fixture(
        format!("real-unsummon-{}", review_profile.name()),
        GameConfig {
            format,
            review_profile,
            starting_life: life,
            ..GameConfig::default()
        },
        vec![
            card(UNSUMMON, A, Zone::Hand, false),
            card(ISLAND, A, Zone::Battlefield, false),
            card(MOUNTAIN, B, Zone::Battlefield, false),
            borrowed,
        ],
    )
}

fn exercise_owner_hand_return(catalog: Arc<Catalog>, mut game: Game) -> Value {
    let start = game.snapshot();
    let before = observe(&game, Viewer::Spectator);
    let bears = find_object(&game, A, PRIVATE_DRAW);
    let mountain = find_object(&game, A, MOUNTAIN);
    assert!(
        before
            .player(B)
            .unwrap()
            .battlefield
            .iter()
            .any(|item| item.reference == bears)
    );
    assert_eq!(before.player(A).unwrap().hand_count, 1);
    let island = find_object(&game, A, ISLAND);
    let payment = command(
        &game,
        A,
        |action| matches!(action, Action::Activate { source, .. } if *source == island),
        None,
    );
    let mut commands = Vec::new();
    submit(&mut game, &mut commands, payment);

    let source = find_object(&game, A, UNSUMMON);
    let legal = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source: card, .. } if *card == source),
        Some(ChoiceValue::Target {
            target: Target::Object { object: bears },
        }),
    );
    let decision = observe(&game, Viewer::Seat(A)).decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| offer.id == legal.offer_id)
        .unwrap();
    let land_value = ChoiceValue::Target {
        target: Target::Object { object: mountain },
    };
    let target_slot = &legal.selection.choices[0].slot;
    let slot = offer
        .choices
        .iter()
        .find(|slot| slot.id == *target_slot)
        .unwrap();
    assert!(!slot.accepts(&land_value));
    let mut illegal = legal.clone();
    illegal.selection.choices[0].values = vec![land_value];
    reject_unchanged(&mut game, &illegal, ErrorCode::InvalidSelection);
    let mut foreign = legal.clone();
    foreign.pilot = B;
    reject_unchanged(&mut game, &foreign, ErrorCode::ForeignPilot);
    assert_eq!(observe(&game, Viewer::Seat(A)).decision, Some(decision));

    let cast = submit(&mut game, &mut commands, legal.clone());
    assert!(cast.events.iter().any(|event| matches!(
        &event.kind,
        EventKind::SpellCast { seat: A, targets, spent: [0, 1, 0, 0, 0, 0], .. }
            if targets.as_slice() == [Target::Object { object: bears }]
    )));
    let held = game.snapshot();
    let mut restored =
        Game::restore(Arc::clone(&catalog), held.clone()).expect("restore paid Unsummon");
    reject_unchanged(&mut restored, &legal, ErrorCode::StaleRevision);
    let round = commands.len();
    let resolved = pass_round(&mut game, &mut commands, A);
    for input in &commands[round..] {
        restored.submit(input).expect("replay held response pass");
    }
    assert_eq!(snapshot(&restored), snapshot(&game));

    let returned: Vec<_> = resolved
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::ZoneChanged {
                from: Some(old),
                origin: Zone::Battlefield,
                to,
                destination: Zone::Hand,
                ..
            } if old == bears => Some((event.id, to)),
            _ => None,
        })
        .collect();
    let [(move_id, None)] = returned.as_slice() else {
        panic!("expected one actual return-to-hand move with its hidden arrival redacted")
    };
    let final_state = game.snapshot();
    assert!(final_state.state().object(bears).is_err());
    let physical = final_state.state().card(bears.id).unwrap();
    let original = start.state().object(bears).unwrap();
    assert!(original.physical.is_some());
    assert_eq!(physical.physical, original.physical);
    let in_hand = physical.reference();
    assert_eq!(in_hand.incarnation, bears.incarnation + 1);
    assert_eq!(
        (physical.owner, physical.controller, physical.zone),
        (A, A, Zone::Hand)
    );
    let private = observe(&game, Viewer::Seat(A));
    assert_eq!(
        private.visible_card(in_hand).unwrap().definition.as_deref(),
        Some(PRIVATE_DRAW)
    );
    for viewer in [Viewer::Seat(B), Viewer::Spectator] {
        let scoped = observe(&game, viewer);
        assert!(scoped.visible_card(bears).is_none());
        assert!(scoped.visible_card(in_hand).is_none());
        assert_eq!(scoped.player(A).unwrap().hand_count, 1);
        assert_eq!(scoped.player(B).unwrap().hand_count, 0);
        let history =
            serde_json::to_value(game.event_page(viewer, 0, 200, false, None).unwrap()).unwrap();
        let move_row = history["events"]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["id"] == json!(move_id.0))
            .expect("public receipt retains the move event");
        assert_eq!(move_row["code"], "zone.move");
        assert!(move_row.get("source_ref").is_none() && move_row.get("target_ref").is_none());
        assert!(!history.to_string().contains(&physical.public_ref));
    }
    assert_eq!(game.decision_owner(), Some(A));
    assert!(stack_names(&game).is_empty());
    let mut replay = Game::restore(Arc::clone(&catalog), start.clone())
        .expect("restore initial profile witness");
    for input in &commands {
        replay
            .submit(input)
            .expect("replay ordinary issued decision");
    }
    assert_eq!(snapshot(&game), snapshot(&replay));
    json!({
        "catalog_fingerprint": catalog.fingerprint(),
        "initial": start,
        "wrong_target": illegal,
        "wrong_target_error": ErrorCode::InvalidSelection,
        "foreign_pilot": foreign,
        "foreign_pilot_error": ErrorCode::ForeignPilot,
        "held": held,
        "commands": commands,
        "resolution_events": resolved.events,
        "terminal_snapshot": final_state,
    })
}

#[test]
#[ignore = "requires the three genuine profile-pinned V3 packs"]
fn native_v3_unsummon_profile_admission_and_owner_hand_return() {
    let profiles = [
        (
            "NP_NATIVE_TRADITIONAL_PACK_V3",
            CapabilityProfile::Traditional,
            GameFormat::Traditional,
        ),
        (
            "NP_NATIVE_COMMANDER_DUEL_PACK_V3",
            CapabilityProfile::CommanderDuel,
            GameFormat::Commander,
        ),
        (
            "NP_NATIVE_COMMANDER_REVIEW_PACK_V3",
            CapabilityProfile::CommanderReview,
            GameFormat::Commander,
        ),
    ];
    let mut observed = Vec::new();
    for (env, expected, format) in profiles {
        let path = std::env::var_os(env).unwrap_or_else(|| panic!("missing genuine {env} pack"));
        let bytes = fs::read(path).expect("read exact profile-specific artifact");
        let catalog = Arc::new(
            Catalog::from_json_for(&bytes, expected).expect("admit authentic matching profile"),
        );
        assert_eq!(catalog.schema_version(), 3);
        assert_eq!(catalog.profile(), expected);
        assert_eq!(catalog.card(UNSUMMON).unwrap().name, "Unsummon");
        assert!(catalog.decks().is_empty());
        let mut cards: Vec<_> = catalog.cards().map(|card| card.id.as_str()).collect();
        cards.sort_unstable();
        let mut expected_cards = [UNSUMMON, PRIVATE_DRAW, ISLAND, MOUNTAIN, FOREST];
        expected_cards.sort_unstable();
        assert_eq!(cards, expected_cards);
        let mismatches: Vec<_> = [
            CapabilityProfile::Traditional,
            CapabilityProfile::CommanderDuel,
            CapabilityProfile::CommanderReview,
        ]
        .into_iter()
        .filter(|profile| *profile != expected)
        .map(|wrong| {
            let error = Catalog::from_json_for(&bytes, wrong)
                .err()
                .expect("same unchanged pack cannot prove another profile");
            let detail = error.to_string();
            assert_eq!(
                detail,
                format!(
                    "Expected capability profile {} but pack proves {}",
                    wrong.name(),
                    expected.name()
                )
            );
            json!({"requested_profile": wrong, "reason": detail})
        })
        .collect();
        let wrong_game_profile = if expected == CapabilityProfile::CommanderReview {
            CapabilityProfile::CommanderDuel
        } else {
            CapabilityProfile::CommanderReview
        };
        let admission_error = Game::from_checked_fixture(
            Arc::clone(&catalog),
            real_owner_hand_fixture(GameFormat::Commander, wrong_game_profile),
        )
        .err()
        .expect("matched native setup must still enforce the configured review profile");
        assert_eq!(
            admission_error.code,
            ErrorCode::InvalidArtifact,
            "{admission_error}"
        );
        let positive = Game::from_checked_fixture(
            Arc::clone(&catalog),
            real_owner_hand_fixture(format, expected),
        );
        let runtime = match format {
            GameFormat::Commander => exercise_owner_hand_return(
                catalog.clone(),
                positive.expect("review-profile Game fixture"),
            ),
            GameFormat::Traditional => {
                let error = positive
                    .err()
                    .expect("alternate Native Game setup remains outside the admitted scope");
                assert_eq!(error.code, ErrorCode::UnsupportedCapability, "{error}");
                assert!(
                    error.detail.contains("no native setup and turn contract"),
                    "{error}"
                );
                json!({"setup_rejected": error})
            }
            GameFormat::Constructed => {
                unreachable!("no Constructed case uses the V3 profile fixture")
            }
        };
        observed.push(json!({
            "requested_review_profile": expected,
            "game_format": format,
            "catalog_fingerprint": catalog.fingerprint(),
            "mismatched_profile_denials": mismatches,
            "mismatched_game_review_profile_denial": admission_error,
            "runtime": runtime,
        }));
    }
    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_1_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("unsummon-profiles.json"),
            &observed,
        );
    }
}

fn real_pricing_fixture(catalog: Arc<Catalog>, forests: usize, reducer: bool) -> Game {
    let mut cards = vec![
        card(BALOTH, A, Zone::Hand, false),
        card(COURSER, A, Zone::Hand, false),
    ];
    if reducer {
        cards.push(card(GORECLAW, A, Zone::Battlefield, false));
    }
    cards.extend((0..forests).map(|_| card(FOREST, A, Zone::Battlefield, false)));
    Game::from_checked_fixture(
        catalog,
        real_two_seat_fixture(
            format!("real-goreclaw-{forests}-{reducer}"),
            GameConfig::default(),
            cards,
        ),
    )
    .expect("review-profile Game pricing fixture")
}

fn offered_creature_cast(game: &Game, definition: &str) -> bool {
    let source = find_object(game, A, definition);
    observe(game, Viewer::Seat(A))
        .decision
        .expect("initial priority")
        .offers
        .iter()
        .any(|offer| matches!(offer.action, Action::Cast { source: card, .. } if card == source))
}

fn assert_green_cast(accepted: &Transition, power: i32, green: u32) {
    assert!(accepted.events.iter().any(|event| matches!(
        &event.kind,
        EventKind::SpellCast { seat: A, facts: Some(facts), spent: [0, 0, 0, 0, paid, 0], .. }
            if facts.power == Some(power) && *paid == green
    )));
}

fn commit_green_price(
    catalog: Arc<Catalog>,
    mut game: Game,
    definition: &str,
    power: i32,
    green: u32,
) -> Value {
    let initial = game.snapshot();
    let source = find_object(&game, A, definition);
    let input = command(
        &game,
        A,
        |action| matches!(action, Action::Cast { source: card, .. } if *card == source),
        None,
    );
    let request = PaymentQuoteRequest {
        expected_revision: input.expected_revision,
        decision_id: input.decision_id,
        offer_id: input.offer_id,
        prefix: input.selection.clone(),
    };
    let before_quote = snapshot(&game);
    let quote = game
        .quote_payment(Viewer::Seat(A), &request)
        .expect("quote actual priority offer");
    assert!(quote.can_finish);
    assert_eq!(snapshot(&game), before_quote);
    let mut commands = Vec::new();
    let accepted = submit(&mut game, &mut commands, input.clone());
    assert_green_cast(&accepted, power, green);
    let mut restored =
        Game::restore(catalog, game.snapshot()).expect("restore paid creature spell");
    assert_eq!(
        restored
            .quote_payment(Viewer::Seat(A), &request)
            .unwrap_err()
            .code,
        ErrorCode::StaleRevision
    );
    reject_unchanged(&mut restored, &input, ErrorCode::StaleRevision);
    pass_round(&mut game, &mut commands, A);
    for input in &commands[1..] {
        restored
            .submit(input)
            .expect("resolve restored creature spell");
    }
    assert_eq!(snapshot(&restored), snapshot(&game));
    let visible = observe(&game, Viewer::Spectator);
    assert!(visible.player(A).unwrap().battlefield.iter().any(|item| {
        item.definition.as_deref() == Some(definition) && item.power == Some(power)
    }));
    json!({"initial": initial, "quote": quote, "commands": commands, "cast_events": accepted.events,
           "terminal_snapshot": game.snapshot()})
}

#[test]
#[ignore = "requires the unchanged real commander_review V2 mechanic artifact"]
fn native_v2_real_goreclaw_prices_prospective_power_threshold() {
    let path =
        std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("pinned review V2 mechanics artifact");
    let catalog =
        Arc::new(Catalog::from_json(&fs::read(path).unwrap()).expect("exact review V2 pack"));
    assert_eq!(
        (catalog.schema_version(), catalog.profile()),
        (2, CapabilityProfile::CommanderReview)
    );

    let threshold = real_pricing_fixture(Arc::clone(&catalog), 2, true);
    assert!(offered_creature_cast(&threshold, BALOTH));
    assert!(!offered_creature_cast(&threshold, COURSER));
    let discounted = commit_green_price(Arc::clone(&catalog), threshold, BALOTH, 4, 2);

    let normal_price = real_pricing_fixture(Arc::clone(&catalog), 3, true);
    assert!(offered_creature_cast(&normal_price, COURSER));
    let undiscounted = commit_green_price(Arc::clone(&catalog), normal_price, COURSER, 3, 3);

    let missing_source = real_pricing_fixture(Arc::clone(&catalog), 2, false);
    assert!(!offered_creature_cast(&missing_source, BALOTH));
    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_1_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("goreclaw-pricing.json"),
            &json!({
                "catalog_fingerprint": catalog.fingerprint(),
                "review_profile": catalog.profile(),
                "discounted_baloth": discounted,
                "undiscounted_courser": undiscounted,
                "two_forests_courser_offered": false,
                "two_forests_without_goreclaw_baloth_offered": false,
            }),
        );
    }
}

fn real_pricing_pod(catalog: Arc<Catalog>, forests: usize) -> Game {
    let mut cards = vec![
        card(GORECLAW, A, Zone::Battlefield, false),
        card(GORECLAW, B, Zone::Battlefield, false),
        card(ANTHEM, A, Zone::Battlefield, false),
        card(BALOTH, A, Zone::Hand, false),
        card(COURSER, A, Zone::Hand, false),
        card(UNSUMMON, B, Zone::Hand, false),
        card(ISLAND, B, Zone::Battlefield, false),
    ];
    cards.extend((0..forests).map(|_| card(FOREST, A, Zone::Battlefield, false)));
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: format!("goreclaw-pod-{forests}-forests"),
            seed: 41,
            config: GameConfig::default(),
            first_player: A,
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
    .expect("review-profile four-seat pricing fixture")
}

fn pass_pricing_pod(game: &mut Game, commands: &mut Vec<Command>, first: SeatId) -> Transition {
    let mut order = [A, B, SeatId(2), SeatId(3)];
    let start = order.iter().position(|seat| *seat == first).unwrap();
    order.rotate_left(start);
    let (&last, passes) = order.split_last().expect("four seats");
    for &seat in passes {
        pass(game, commands, seat);
    }
    pass(game, commands, last)
}

fn return_reducer(game: &mut Game, commands: &mut Vec<Command>, reducer: ObjectRef) {
    pass(game, commands, A);
    pay_and_cast(
        game,
        commands,
        B,
        ISLAND,
        UNSUMMON,
        Target::Object { object: reducer },
    );
}

fn resolve_reducer_return(game: &mut Game, commands: &mut Vec<Command>, reducer: ObjectRef) {
    let resolved = pass_pricing_pod(game, commands, B);
    assert!(resolved.events.iter().any(|event| matches!(
        event.kind,
        EventKind::ZoneChanged {
            from: Some(old), to: None, origin: Zone::Battlefield, destination: Zone::Hand, ..
        } if old == reducer
    )));
    assert!(
        !observe(game, Viewer::Spectator)
            .player(A)
            .unwrap()
            .hand
            .iter()
            .any(|item| { item.definition.as_deref() == Some(GORECLAW) })
    );
    let returned = find_object(game, A, GORECLAW);
    assert_eq!(returned.id, reducer.id);
    assert_ne!(returned, reducer);
    assert!(
        observe(game, Viewer::Spectator)
            .player(B)
            .unwrap()
            .battlefield
            .iter()
            .any(|item| { item.definition.as_deref() == Some(GORECLAW) })
    );
}

#[test]
#[ignore = "requires the reviewed real V4 pack with Goreclaw, Unsummon, and Glorious Anthem"]
fn native_v4_goreclaw_pod_prices_current_controller_and_keeps_paid_spell_after_response() {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("pinned V4 artifact");
    let catalog = Arc::new(
        Catalog::from_json_for(&fs::read(path).unwrap(), CapabilityProfile::CommanderReview)
            .expect("exact review pack"),
    );
    assert_eq!(catalog.schema_version(), 4);
    let mut paid = real_pricing_pod(catalog.clone(), 2);
    let initial = paid.snapshot();
    let reducer = find_object(&paid, A, GORECLAW);
    let baloth = find_object(&paid, A, BALOTH);
    assert!(!offered_creature_cast(&paid, COURSER));
    let cast = command(
        &paid,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == baloth),
        None,
    );
    let quote_request = PaymentQuoteRequest {
        expected_revision: cast.expected_revision,
        decision_id: cast.decision_id,
        offer_id: cast.offer_id,
        prefix: cast.selection.clone(),
    };
    let initial_bytes = snapshot(&paid);
    assert!(
        paid.quote_payment(Viewer::Seat(A), &quote_request)
            .unwrap()
            .can_finish
    );
    let mut foreign = cast.clone();
    foreign.pilot = SeatId(2);
    reject_unchanged(&mut paid, &foreign, ErrorCode::ForeignPilot);
    assert_eq!(snapshot(&paid), initial_bytes);

    let mut accepted = Vec::new();
    assert_green_cast(&submit(&mut paid, &mut accepted, cast.clone()), 4, 2);
    return_reducer(&mut paid, &mut accepted, reducer);
    let held = paid.snapshot();
    let held_index = accepted.len();
    resolve_reducer_return(&mut paid, &mut accepted, reducer);
    assert_eq!(stack_names(&paid), ["Rumbling Baloth"]);
    pass_pricing_pod(&mut paid, &mut accepted, A);
    assert!(stack_names(&paid).is_empty());
    let projected = observe(&paid, Viewer::Spectator);
    assert!(
        projected
            .player(A)
            .unwrap()
            .battlefield
            .iter()
            .any(|item| item.definition.as_deref() == Some(BALOTH) && item.power == Some(5))
    );

    let mut reopened = Game::restore(catalog.clone(), held.clone()).expect("held response restore");
    reject_unchanged(&mut reopened, &cast, ErrorCode::StaleRevision);
    for command in &accepted[held_index..] {
        reopened
            .submit(command)
            .expect("issued replay from held response");
    }
    assert_eq!(snapshot(&reopened), snapshot(&paid));

    let mut removed_first = Game::restore(catalog.clone(), initial.clone()).unwrap();
    let mut removed_commands = Vec::new();
    return_reducer(&mut removed_first, &mut removed_commands, reducer);
    resolve_reducer_return(&mut removed_first, &mut removed_commands, reducer);
    assert!(!offered_creature_cast(&removed_first, BALOTH));
    assert!(!offered_creature_cast(&removed_first, COURSER));
    assert_eq!(
        removed_first
            .quote_payment(Viewer::Seat(A), &quote_request)
            .unwrap_err()
            .code,
        ErrorCode::StaleRevision
    );

    let mut future_bonus = real_pricing_pod(catalog.clone(), 3);
    let courser = find_object(&future_bonus, A, COURSER);
    let cast_courser = command(
        &future_bonus,
        A,
        |action| matches!(action, Action::Cast { source, .. } if *source == courser),
        None,
    );
    let mut courser_commands = Vec::new();
    let cast_result = submit(&mut future_bonus, &mut courser_commands, cast_courser);
    assert_green_cast(&cast_result, 3, 3);
    pass_pricing_pod(&mut future_bonus, &mut courser_commands, A);
    assert!(
        observe(&future_bonus, Viewer::Spectator)
            .player(A)
            .unwrap()
            .battlefield
            .iter()
            .any(|item| item.definition.as_deref() == Some(COURSER) && item.power == Some(4))
    );

    if let Some(directory) = std::env::var_os("NP_NATIVE_M2_3_CERT_RECEIPT_DIR") {
        store(
            &PathBuf::from(directory).join("goreclaw-pod-pricing.json"),
            &json!({
                "catalog_fingerprint": catalog.fingerprint(),
                "review_profile": catalog.profile(),
                "initial": initial,
                "held": held,
                "commands_to_held": &accepted[..held_index],
                "commands_after_restore": &accepted[held_index..],
                "terminal_snapshot": paid.snapshot(),
                "removed_before_prompt": {"commands": removed_commands, "terminal": removed_first.snapshot()},
                "future_battlefield_bonus": {"commands": courser_commands, "cast_events": cast_result.events},
            }),
        );
    }
}

mod v6_interaction_witnesses {
    use _np_rules_native::game::artifacts::attachment::AuraEnchant;
    use _np_rules_native::game::artifacts::cast_permissions::CastPermission;
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::trigger::SoulbondRole;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog,
        ControllerRelation, Keyword, ManaColor, ManaCost, ManaOutput, ObjectPredicate, Operation,
        TargetRequirement, TriggerEvent,
    };
    use _np_rules_native::game::combat::declaration_slot_id;
    use _np_rules_native::game::events::{
        self, Cardinality, DamageKeywords, DamageModifierEffect, DamageProgress, DamageProposal,
        DamageScope, DamageSource, DamageTarget, DestructionCause, DestructionProposal,
        EventKind, InterveningCondition, MadnessRedirect, NewDamageModifier, PreventionAmount,
        SourceColors, SourceRoster, SubjectRelation, Subscription, Timing, ZoneProposal,
        ZoneTiming,
    };
    use _np_rules_native::game::sba::{self, SbaProgress};
    use _np_rules_native::game::scheduler::{self, Step};
    use _np_rules_native::game::state::{
        AttachmentTarget, ExileLink, ExileLinkLifetime, FaceDownForm, Fixture, FixtureCard,
        FixturePlayer, GameConfig, ObjectRef, SeatId, Snapshot, State, Zone,
    };
    use _np_rules_native::game::wire::{
        Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Transition, Viewer,
    };
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use _np_rules_native::game::Game;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    const AURA: &str = "62000000-0000-0000-0000-000000000001";
    const BEAR: &str = "62000000-0000-0000-0000-000000000002";
    const BLADE: &str = "62000000-0000-0000-0000-000000000003";
    const SOULBOND: &str = "62000000-0000-0000-0000-000000000004";
    const UNCOUNTERABLE: &str = "62000000-0000-0000-0000-000000000005";
    const COUNTERSPELL: &str = "62000000-0000-0000-0000-000000000006";
    const ISLAND: &str = "62000000-0000-0000-0000-000000000007";
    const MOUNTAIN: &str = "62000000-0000-0000-0000-000000000008";
    const VENOM_TRAMPLER: &str = "62000000-0000-0000-0000-000000000009";
    const INDESTRUCTIBLE_WALL: &str = "62000000-0000-0000-0000-00000000000a";
    const REGEN_BEAR: &str = "62000000-0000-0000-0000-00000000000b";
    const OBLIVION_SOURCE: &str = "62000000-0000-0000-0000-00000000000c";
    const MADNESS_CARD: &str = "62000000-0000-0000-0000-00000000000d";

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
        "2".repeat(64)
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

    fn spell_ability(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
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
                let source_line = match ability.instructions.as_slice() {
                    [Operation::ChooseChampionExile { pair, .. }]
                    | [Operation::ReturnLinkedExiled {
                        lifetime: ExileLinkLifetime::Champion { pair }, ..
                    }] => Some(pair.line()),
                    _ => None,
                };
                slots.push(json!({
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": source_line,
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
            if let Some(aura) = &card.aura_enchant {
                slots.push(json!({
                    "key": aura.ability,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "aura_enchant"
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
        power: i32,
        toughness: i32,
        color: ManaColor,
        keywords: Vec<Keyword>,
        extra: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        let mut abilities = vec![spell_ability(id, Vec::new(), Vec::new())];
        abilities.extend(extra);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost { generic: 0, colored }),
            aura_enchant: None,
            abilities,
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn basic_land_def(id: &str, name: &str, color: ManaColor) -> CardDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![name.into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:mana"),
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: Default::default(),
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
            source: provenance(),
            saga_final_chapter: None,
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
                spell_ability(id, Vec::new(), Vec::new()),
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

    fn game_with(catalog: Arc<Catalog>, cards: Vec<FixtureCard>) -> Game {
        Game::from_checked_fixture(
            catalog,
            Fixture {
                game_id: "v6-interaction-witness".into(),
                seed: 202,
                first_player: A,
                config: GameConfig {
                    rules_profile: _np_rules_native::game::rules_profile::RulesProfile::for_catalog_schema(6),
                    ..GameConfig::default()
                },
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

    fn submit_matching(
        game: &mut Game,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Transition {
        let actor = game.decision_owner().expect("current pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        game.submit(&Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        })
        .unwrap()
    }

    fn pass(game: &mut Game) -> Transition {
        submit_matching(game, |action| *action == Action::Pass, Vec::new())
    }

    fn pass_round(game: &mut Game, order: [SeatId; 2]) -> Transition {
        assert_eq!(game.decision_owner(), Some(order[0]));
        pass(game);
        assert_eq!(game.decision_owner(), Some(order[1]));
        pass(game)
    }

    fn find_ref(game: &Game, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.trusted_state()
            .cards()
            .find(|card| card.owner == owner && card.zone == zone && card.definition == definition)
            .unwrap()
            .reference()
    }

    fn resolve_stack(game: &mut Game) {
        for _ in 0..16 {
            if scheduler::stack(game.trusted_state()).is_empty() {
                return;
            }
            pass(game);
        }
        panic!("stack did not settle");
    }

    #[test]
    fn creature_window_draws_only_after_a_decline_and_restores_the_same_offer() {
        use _np_rules_native::game::artifacts::LibraryInstruction;
        use _np_rules_native::game::events::LibraryActionKind;
        const SPELL: &str = "00000000-0000-1000-8000-000000000881";
        const CREATURE: &str = "00000000-0000-1000-8000-000000000882";
        let mut spell = creature_def(SPELL,"Creature Window Spell",1,1,ManaColor::Blue,vec![],vec![]);
        spell.card_types = vec![CardType::Instant];
        spell.power = None;
        spell.toughness = None;
        spell.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
        spell.abilities = vec![spell_ability(SPELL,vec![],vec![Operation::Library {
            instruction:LibraryInstruction::LookCreatureToHandOrDraw,
        }])];
        let catalog = fixture_catalog_v6(vec![
            spell,creature_def(CREATURE,"Window Creature",1,1,ManaColor::Green,vec![],vec![]),
        ]);
        for choose_creature in [true,false] {
            let mut cards = vec![fixture_card(SPELL,A,Zone::Hand)];
            cards.extend((0..6).map(|_| fixture_card(CREATURE,A,Zone::Library)));
            let mut game = game_with(catalog.clone(),cards);
            let source = find_ref(&game,A,Zone::Hand,SPELL);
            submit_matching(&mut game,|action| matches!(action,Action::Cast { source:card,.. } if *card==source),vec![]);
            pass_round(&mut game,[A,B]);
            assert_eq!(game.decision_owner(),Some(A));
            assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            game = Game::restore(catalog.clone(),game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let slot = &decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap().choices[0];
            assert_eq!(slot.id,"selection_cards");
            assert_eq!(slot.options.len(),5);
            let chosen = if choose_creature { vec![slot.options[0].clone()] } else { vec![] };
            let result = submit_matching(&mut game, |action| *action == Action::Choose, vec![ChoiceInput{
                slot:"selection_cards".into(),values:chosen,
            }]);
            assert!(result.events.iter().any(|event| matches!(event.kind,EventKind::LibraryAction {
                actor, action:LibraryActionKind::LookedCreatureWindow { looked:5,into_hand,.. },..
            } if actor == A && into_hand == choose_creature)));
            assert_eq!(result.events.iter().any(|event| matches!(event.kind,EventKind::CardDrawn {seat,..} if seat==A)),
                !choose_creature);
            assert_eq!(game.trusted_state().objects_in(A,Zone::Hand).len(),1);
        }
    }

    #[test]
    fn revealed_search_partitions_bind_two_principals_and_restore_graveyard_order() {
        use _np_rules_native::game::artifacts::{LibraryInstruction, RevealedSearchPartition};

        const SEARCH: &str = "00000000-0000-1000-8000-000000000991";
        const FOUND: [(&str, &str); 4] = [
            ("00000000-0000-1000-8000-000000000992", "Amber Test"),
            ("00000000-0000-1000-8000-000000000993", "Blue Test"),
            ("00000000-0000-1000-8000-000000000994", "Copper Test"),
            ("00000000-0000-1000-8000-000000000995", "Dusk Test"),
        ];
        let cast_choice = || vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        }];
        let reply = |objects: &[ObjectRef]| vec![ChoiceInput {
            slot: "selection_cards".into(),
            values: objects.iter().copied().map(|object|
                ChoiceValue::Target { target: Target::Object { object } }).collect(),
        }];
        for (partition, count, choose) in [
            (RevealedSearchPartition::ThreeChooseOneForHand, 3, 1),
            (RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard, 4, 2),
        ] {
            let mut spell = creature_def(SEARCH, "Revealed Search Fixture", 0, 1,
                ManaColor::Blue, vec![], vec![]);
            spell.card_types = vec![CardType::Instant];
            spell.power = None;
            spell.toughness = None;
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            spell.abilities = vec![spell_ability(SEARCH, vec![TargetRequirement::OpponentPlayer],
                vec![Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } }])];
            let mut definitions = vec![spell];
            definitions.extend(FOUND.into_iter().map(|(id, name)|
                creature_def(id, name, 1, 1, ManaColor::Green, vec![], vec![])));
            let catalog = fixture_catalog_v6(definitions);
            let mut cards = vec![fixture_card(SEARCH, A, Zone::Hand)];
            cards.extend(FOUND.into_iter().map(|(id, _)| fixture_card(id, A, Zone::Library)));
            cards.push(fixture_card(FOUND[0].0, A, Zone::Library));
            let mut game = game_with(catalog.clone(), cards);
            let source = find_ref(&game, A, Zone::Hand, SEARCH);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source: current, .. }
                if *current == source), cast_choice());
            pass_round(&mut game, [A, B]);
            assert_eq!(game.decision_owner(), Some(A));
            assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
            game = Game::restore(catalog.clone(), game.snapshot()).unwrap();

            let found: Vec<_> = FOUND[..count].iter().map(|(id, _)| find_ref(&game, A, Zone::Library, id)).collect();
            let second_amber = game.trusted_state().cards().find(|card|
                card.owner == A && card.zone == Zone::Library && card.definition == FOUND[0].0
                    && card.reference() != found[0]).unwrap().reference();
            let bad_reply = if choose == 2 {
                vec![found[0], second_amber, found[1], found[2]]
            } else {
                vec![found[0], found[0], found[1]]
            };
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            assert!(game.submit(&Command {
                pilot: A, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
                selection: Selection { choices: reply(&bad_reply) },
            }).is_err());

            let reveal = submit_matching(&mut game, |action| *action == Action::Choose, reply(&found));
            assert_eq!(game.decision_owner(), Some(B));
            assert!(reveal.events.iter().any(|event| matches!(&event.kind,
                EventKind::SelectedLibraryRevealed { owner, contents } if *owner == A
                    && contents.len() == found.len() && contents.iter().all(|row| found.contains(&row.object)))));
            game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            assert!(!offer.choices.iter().flat_map(|slot| &slot.options).any(|value|
                *value == ChoiceValue::Target { target: Target::Object { object: second_amber } }));
            submit_matching(&mut game, |action| *action == Action::Choose, reply(&found[..choose]));
            assert_eq!(game.decision_owner(), Some(A));
            game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let (grave, hand) = if choose == 1 { (&found[1..], &found[..1]) }
                else { (&found[..2], &found[2..]) };
            let order = [grave[1], grave[0]];
            let committed = submit_matching(&mut game, |action| *action == Action::Choose, reply(&order));
            assert!(committed.events.iter().any(|event| matches!(event.kind, EventKind::LibraryShuffled { owner } if owner == A)));
            let actual_grave: Vec<_> = game.trusted_state().objects_in(A, Zone::Graveyard).iter().copied()
                .filter(|id| order.iter().any(|reference| reference.id == *id)).collect();
            assert_eq!(actual_grave, vec![order[1].id, order[0].id]);
            assert!(hand.iter().all(|reference| game.trusted_state().card(reference.id).unwrap().zone == Zone::Hand));
        }
    }

    #[test]
    fn aura_detaches_to_graveyard_after_control_change_violates_controller_enchant() {
        let enchant_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            exclude_source: true,
            ..ObjectPredicate::default()
        };
        let enchant = AuraEnchant {
            ability: format!("{AURA}:static:front:n1"),
            predicate: Some(enchant_predicate),
            player: None,
        };
        let aura = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: AURA.into(),
            name: "Control-Scoped Aura".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: Some(enchant.clone()),
            abilities: vec![spell_ability(AURA, vec![enchant.target_requirement()], Vec::new())],
            source: provenance(),
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![
            aura,
            creature_def(BEAR, "Enchanted Bear", 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
        ]);
        let base_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "v6-interaction-witness".into(),
                seed: 202,
                first_player: A,
                config: GameConfig {
                    rules_profile: _np_rules_native::game::rules_profile::RulesProfile::for_catalog_schema(6),
                    ..GameConfig::default()
                },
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
                    fixture_card(AURA, A, Zone::Battlefield),
                    fixture_card(BEAR, A, Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let aura_ref = base_state
            .cards()
            .find(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == AURA)
            .unwrap()
            .reference();
        let bear_ref = base_state
            .cards()
            .find(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == BEAR)
            .unwrap()
            .reference();
        let mut raw = serde_json::to_value(base_state.snapshot(catalog.fingerprint())).unwrap();
        raw["state"]["events"]["event_time"] = serde_json::json!({
            "version": "v1",
            "segments": []
        });
        let ts = raw["state"]["timestamp"].as_u64().unwrap().max(1);
        raw["state"]["timestamp"] = json!(ts);
        let aura_key = aura_ref.id.0.to_string();
        let bear_key = bear_ref.id.0.to_string();
        raw["state"]["cards"][&aura_key]["attached_to"] =
            serde_json::to_value(AttachmentTarget::Object(bear_ref)).unwrap();
        raw["state"]["cards"][&aura_key]["attachment_timestamp"] = json!(ts);
        raw["state"]["cards"][&bear_key]["attachments"] = json!([aura_ref]);
        let mut state: State = serde_json::from_value::<Snapshot>(raw)
            .unwrap()
            .restore(&catalog)
            .unwrap();

        events::change_permanent_control(&mut state, bear_ref, B).unwrap();
        assert_eq!(state.object(bear_ref).unwrap().controller, B);
        let apnap = scheduler::apnap_order(&state);
        let SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
            panic!("expected Aura SBA graveyard move after controller change");
        };
        sba::commit(&catalog, &mut state, plan).unwrap();
        assert_eq!(state.card(aura_ref.id).unwrap().zone, Zone::Graveyard);
        let bear_after = state.object(bear_ref).unwrap();
        assert_eq!(bear_after.zone, Zone::Battlefield);
        assert_eq!(bear_after.controller, B);
        assert!(bear_after.attachments.is_empty());
    }

    #[test]
    fn equipment_remains_on_battlefield_unattached_after_creature_dies() {
        let catalog = fixture_catalog_v6(vec![
            equipment_def(BLADE, "Test Blade"),
            creature_def(BEAR, "Wearer Bear", 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
        ]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(BLADE, A, Zone::Battlefield),
                fixture_card(BEAR, A, Zone::Battlefield),
            ],
        );
        let blade = find_ref(&game, A, Zone::Battlefield, BLADE);
        let bear = find_ref(&game, A, Zone::Battlefield, BEAR);
        let mut raw = serde_json::to_value(game.snapshot()).unwrap();
        let ts = raw["state"]["timestamp"].as_u64().unwrap().max(1);
        raw["state"]["timestamp"] = json!(ts);
        raw["state"]["cards"][&blade.id.0.to_string()]["attached_to"] =
            serde_json::to_value(AttachmentTarget::Object(bear)).unwrap();
        raw["state"]["cards"][&blade.id.0.to_string()]["attachment_timestamp"] = json!(ts);
        raw["state"]["cards"][&bear.id.0.to_string()]["attachments"] = json!([blade]);
        let mut state: State = serde_json::from_value::<Snapshot>(raw)
            .unwrap()
            .restore(&catalog)
            .unwrap();

        let prop = ZoneProposal::for_object(&state, bear, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, prop).unwrap();
        let blade_after = state.object(blade).unwrap();
        assert_eq!(blade_after.zone, Zone::Battlefield);
        assert!(blade_after.attached_to.is_none());
        let bear_after = state.card(bear.id).unwrap();
        assert_eq!(bear_after.zone, Zone::Graveyard);
        assert!(bear_after.attachments.is_empty());
    }

    #[test]
    fn soulbond_pair_forms_and_seals_the_damaged_partner_through_restore() {
        let own_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SoulbondOwnEntry),
        };
        let other_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SoulbondOtherEntry),
        };
        let soulbond_ev = TriggerEvent::Subscription(own_sub.clone());
        assert_eq!(soulbond_ev.soulbond_role(), Some(SoulbondRole::OwnEntry));
        let mut soulbond = creature_def(
            SOULBOND,
            "Soulbond Guide",
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            vec![
                AbilityDefinition {
                    id: format!("{SOULBOND}:sb_own"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(own_sub),
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::SoulbondChoice],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{SOULBOND}:sb_other"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(other_sub),
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::SoulbondChoice],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
        );
        use _np_rules_native::game::artifacts::{DamageDealtFilter, DamageRecipientFilter,
            quantity::{AmountExpr, BoundAmountRef}};
        const HIT: &str = "01d24d7e-b6cf-4cf7-b81b-d7ed9953e40a";
        const OUTSIDER: &str = "953fd056-adf4-49fc-9dbc-b4575e5c2b5f";
        let mut mirror = spell_ability(SOULBOND, vec![TargetRequirement::OpponentPlayer], vec![Operation::DamageAmount {
            target: 0, amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        }]);
        mirror.id = format!("{SOULBOND}:soulbond-hit");
        mirror.kind = AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter { recipient: DamageRecipientFilter::SourceOrSoulbondPartner,
                ..Default::default() }, batch: false, limit: None, intervening: None,
        } };
        soulbond.abilities.push(mirror);
        let mut strike = instant_or_sorcery_def(HIT, "One damage", CardType::Instant, ManaColor::Green,
            vec![], vec![TargetRequirement::Creature], vec![Operation::Damage { amount: 1, target: 0 }], None, vec![]);
        strike.mana_cost = Some(ManaCost { generic: 0, colored: [0;6] });
        let catalog = fixture_catalog_v6(vec![
            strike,
            creature_def(OUTSIDER, "Unpaired creature", 2, 2, ManaColor::Green, vec![], vec![]),
            soulbond,
            creature_def(BEAR, "Bond Partner", 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
            basic_land_def(MOUNTAIN, "Forest", ManaColor::Green),
        ]);
        let mut game = game_with(
            catalog.clone(),
            vec![
                fixture_card(SOULBOND, A, Zone::Battlefield),
                fixture_card(BEAR, A, Zone::Hand),
                fixture_card(OUTSIDER, A, Zone::Battlefield),
                fixture_card(HIT, A, Zone::Hand), fixture_card(HIT, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let partner_hand = find_ref(&game, A, Zone::Hand, BEAR);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == partner_hand),
            Vec::new(),
        );
        // Resolve the creature spell; soulbond trigger enters stack.
        pass_round(&mut game, [A, B]);
        let partner = find_ref(&game, A, Zone::Battlefield, BEAR);
        // Resolve soulbond trigger; choose partner in the offered soulbond_partner slot.
        pass_round(&mut game, [A, B]);
        submit_matching(
            &mut game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "soulbond_partner".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: partner },
                }],
            }],
        );
        assert_eq!(game.trusted_state().soulbond_pairs().len(), 1);
        assert_eq!(
            game.trusted_state().soulbond_pairs()[0].partner(partner),
            Some(find_ref(&game, A, Zone::Battlefield, SOULBOND))
        );

        let reflect_life = game.trusted_state().player(B).unwrap().life;
        let outsider = find_ref(&game, A, Zone::Battlefield, OUTSIDER);
        for recipient in [outsider, partner] {
            let source = find_ref(&game, A, Zone::Hand, HIT);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source: actual, .. } if *actual == source),
                vec![ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target { target:Target::Object { object:recipient } }] }]);
            pass_round(&mut game, [A,B]);
            if recipient == partner {
                submit_matching(&mut game, |action| matches!(action, Action::ChooseTriggerTargets { .. }),
                    vec![ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target { target:Target::Player { seat:B } }] }]);
                game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
                resolve_stack(&mut game);
            }
            assert_eq!(game.trusted_state().player(B).unwrap().life, reflect_life - i32::from(recipient == partner));
        }
        let mut departed = game.snapshot().restore(&catalog).unwrap();
        let prop = ZoneProposal::for_object(&departed, partner, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut departed, &catalog, prop).unwrap();
        assert!(departed.soulbond_pairs().is_empty());
    }

    #[test]
    fn champion_choices_and_owner_return_respect_early_and_late_departure() {
        use _np_rules_native::game::artifacts::instruction::LinkedReturnDestination;
        use _np_rules_native::game::state::ChampionPairKey;

        let pair = ChampionPairKey::new(SOULBOND, 1).unwrap();
        let battlefield = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
        let trigger = |role: &str, transition: ZoneTiming, operation: Operation| AbilityDefinition {
            id: format!("{SOULBOND}:trigger:front:n1:champion:{role}"),
            kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition, subject: SubjectRelation::Source, predicate: battlefield.clone(),
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }) },
            targets: vec![],
            instructions: vec![operation],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };
        let creature = creature_def(SOULBOND, "Fixture champion", 2, 2, ManaColor::Green, vec![], vec![
            trigger("enter", ZoneTiming::Enter, Operation::ChooseChampionExile {
                pair,
                predicate: ObjectPredicate {
                    types_all:vec![CardType::Creature],
                    controller:ControllerRelation::ContextController,
                    exclude_source:true,
                    ..battlefield.clone()
                },
            }),
            trigger("leave", ZoneTiming::Leave, Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::Champion { pair },
                destination:LinkedReturnDestination::BattlefieldOwner,
                tapped:false, transformed:false, delayed_next_end_step:false, entry_counters:vec![],
            }),
        ]);
        let mut destroy = creature_def(COUNTERSPELL, "Fixture removal", 2, 2, ManaColor::Black, vec![], vec![]);
        destroy.power = None;
        destroy.toughness = None;
        destroy.card_types = vec![CardType::Instant];
        destroy.abilities = vec![spell_ability(
            COUNTERSPELL, vec![TargetRequirement::Creature], vec![Operation::Destroy { target: 0 }],
        )];
        let catalog = fixture_catalog_v6(vec![
            creature,
            destroy,
            creature_def(BEAR, "Borrowed creature", 2, 2, ManaColor::Green, vec![], vec![]),
            creature_def(BLADE, "Other creature", 2, 2, ManaColor::Green, vec![], vec![]),
            basic_land_def(MOUNTAIN, "Forest", ManaColor::Green),
            basic_land_def(ISLAND, "Swamp", ManaColor::Black),
        ]);
        for (source_leaves_early, decline, eligible) in [
            (false, false, true), (true, false, true),
            (false, true, true), (false, false, false),
        ] {
            let mut borrowed = fixture_card(BEAR, B, Zone::Battlefield);
            borrowed.controller = if eligible { A } else { B };
            let mut game = game_with(catalog.clone(), vec![
                fixture_card(SOULBOND, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(COUNTERSPELL, B, Zone::Hand),
                fixture_card(ISLAND, B, Zone::Battlefield),
                fixture_card(BLADE, B, Zone::Battlefield),
                borrowed,
            ]);
            let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
            submit_matching(&mut game, |action| matches!(action, Action::Activate { source, .. } if *source == land), vec![]);
            let hand = find_ref(&game, A, Zone::Hand, SOULBOND);
            submit_matching(&mut game, |action| matches!(action, Action::Cast { source, .. } if *source == hand), vec![]);
            pass_round(&mut game, [A, B]);
            let source = find_ref(&game, A, Zone::Battlefield, SOULBOND);
            let remove_source = |game: &mut Game| {
                pass(game);
                let swamp = find_ref(game, B, Zone::Battlefield, ISLAND);
                submit_matching(game, |action| matches!(action, Action::Activate { source, .. } if *source == swamp), vec![]);
                let hand = find_ref(game, B, Zone::Hand, COUNTERSPELL);
                submit_matching(game, |action| matches!(action, Action::Cast { source, .. } if *source == hand), vec![
                    ChoiceInput { slot:"target_0".into(), values:vec![ChoiceValue::Target {
                        target:Target::Object { object:source },
                    }] },
                ]);
                pass(game);
                pass(game);
                assert_eq!(find_ref(game, A, Zone::Graveyard, SOULBOND).id, source.id);
                assert!(scheduler::stack(game.trusted_state()).last().is_some_and(|entry|
                    entry.object.program.ability.as_deref().is_some_and(|id| id.ends_with(":champion:leave"))));
            };
            if source_leaves_early {
                remove_source(&mut game);
                pass_round(&mut game, [A, B]); // Departure resolves with an empty link.
            }

            let candidate = find_ref(&game, B, Zone::Battlefield, BEAR);
            let opponent = find_ref(&game, B, Zone::Battlefield, BLADE);
            pass_round(&mut game, [A, B]);
            if !eligible {
                assert_eq!(find_ref(&game, A, Zone::Graveyard, SOULBOND).id, source.id);
                assert_eq!(find_ref(&game, B, Zone::Battlefield, BEAR), candidate);
                continue;
            }
            game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            if decline {
                submit_matching(&mut game, |action| *action == Action::Choose, vec![ChoiceInput {
                    slot:"champion_exile".into(), values:vec![ChoiceValue::Option { id:"decline".into() }],
                }]);
                assert_eq!(find_ref(&game, A, Zone::Graveyard, SOULBOND).id, source.id);
                assert_eq!(find_ref(&game, B, Zone::Battlefield, BEAR), candidate);
                continue;
            }
            let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| offer.action == Action::Choose).unwrap();
            let choice = |object| ChoiceInput { slot:"champion_exile".into(), values:vec![
                ChoiceValue::Target { target:Target::Object { object } },
            ] };
            assert!(game.submit(&Command {
                pilot:A, expected_revision:decision.revision, decision_id:decision.id, offer_id:offer.id,
                selection:Selection { choices:vec![choice(opponent)] },
            }).is_err());
            submit_matching(&mut game, |action| *action == Action::Choose, vec![choice(candidate)]);
            let exiled = find_ref(&game, B, Zone::Exile, BEAR);
            assert_eq!(exiled.id, candidate.id);
            assert_ne!(exiled, candidate);
            let snapshot = game.snapshot();
            let mut tampered = serde_json::to_value(&snapshot).unwrap();
            tampered["state"]["exile_links"][0]["lifetime"]["champion"]["pair"]["line"] = json!(2);
            assert!(Game::restore(catalog.clone(), serde_json::from_value(tampered).unwrap()).is_err());
            game = Game::restore(catalog.clone(), snapshot).unwrap();
            if source_leaves_early {
                // An already resolved departure cannot return a later exile.
                assert!(scheduler::stack(game.trusted_state()).is_empty());
                assert_eq!(find_ref(&game, B, Zone::Exile, BEAR), exiled);
            } else {
                remove_source(&mut game);
                assert_eq!(find_ref(&game, B, Zone::Exile, BEAR), exiled);
                pass_round(&mut game, [A, B]);
                let returned = find_ref(&game, B, Zone::Battlefield, BEAR);
                assert_eq!(returned.id, exiled.id);
                assert_ne!(returned, exiled);
                assert_eq!(game.trusted_state().object(returned).unwrap().controller, B);
            }
        }
    }

    #[test]
    fn uncounterable_spell_survives_counterspell_and_disguise_grants_ward_two() {
        assert!(FaceDownForm::Disguise.grants_ward_two());
        assert!(FaceDownForm::Cloak.grants_ward_two());
        assert!(!FaceDownForm::Morph.grants_ward_two());

        let uncounterable = creature_def(
            UNCOUNTERABLE,
            "Uncounterable Brute",
            3,
            3,
            ManaColor::Red,
            Vec::new(),
            vec![AbilityDefinition {
                id: format!("{UNCOUNTERABLE}:cant_counter"),
                kind: AbilityKind::CastPermission {
                    permission: CastPermission::CannotBeCountered,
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
        );
        let counter = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: COUNTERSPELL.into(),
            name: "Cancel Test".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(
                COUNTERSPELL,
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: None,
                }],
                vec![Operation::CounterStackTarget {
                    target: 0,
                    destination:
                        _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                }],
            )],
            source: provenance(),
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![
            uncounterable,
            counter,
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            basic_land_def(ISLAND, "Island", ManaColor::Blue),
        ]);
        let mut game = game_with(
            catalog,
            vec![
                fixture_card(UNCOUNTERABLE, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(COUNTERSPELL, B, Zone::Hand),
                fixture_card(ISLAND, B, Zone::Battlefield),
            ],
        );
        let mountain = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == mountain),
            Vec::new(),
        );
        let brute_hand = find_ref(&game, A, Zone::Hand, UNCOUNTERABLE);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == brute_hand),
            Vec::new(),
        );
        let brute_stack = scheduler::stack(game.trusted_state())[0].id;
        pass(&mut game);

        let island = find_ref(&game, B, Zone::Battlefield, ISLAND);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == island),
            Vec::new(),
        );
        let cancel_hand = find_ref(&game, B, Zone::Hand, COUNTERSPELL);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == cancel_hand),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Stack { stack: brute_stack },
                }],
            }],
        );
        resolve_stack(&mut game);
        assert!(
            game.trusted_state()
                .battlefield()
                .any(|card| card.definition == UNCOUNTERABLE)
        );
        assert!(
            !game
                .trusted_state()
                .cards()
                .any(|card| card.definition == UNCOUNTERABLE && card.zone == Zone::Graveyard)
        );
    }

    #[test]
    fn deathtouch_trample_assigns_one_to_indestructible_blocker_and_tramples_rest() {
        let catalog = fixture_catalog_v6(vec![
            creature_def(
                VENOM_TRAMPLER,
                "Venom Trampler",
                4,
                4,
                ManaColor::Green,
                vec![Keyword::Deathtouch, Keyword::Trample],
                Vec::new(),
            ),
            creature_def(
                INDESTRUCTIBLE_WALL,
                "Indestructible Wall",
                1,
                4,
                ManaColor::White,
                vec![Keyword::Indestructible],
                Vec::new(),
            ),
        ]);
        let mut game = game_with(
            catalog,
            vec![
                fixture_card(VENOM_TRAMPLER, A, Zone::Battlefield),
                fixture_card(INDESTRUCTIBLE_WALL, B, Zone::Battlefield),
            ],
        );
        let attacker = find_ref(&game, A, Zone::Battlefield, VENOM_TRAMPLER);
        let blocker = find_ref(&game, B, Zone::Battlefield, INDESTRUCTIBLE_WALL);
        while scheduler::turn(game.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut game, [A, B]);
        }
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(attacker),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareBlockers,
            vec![ChoiceInput {
                slot: declaration_slot_id(blocker),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: attacker },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let slots = &decision.offers[0].choices;
        let player_slot = slots.iter().find(|s| s.id.contains(":player:")).unwrap().id.clone();
        let blocker_slot = slots.iter().find(|s| s.id.contains(":object:")).unwrap().id.clone();
        submit_matching(
            &mut game,
            |action| *action == Action::AssignCombatDamage,
            vec![
                ChoiceInput {
                    slot: blocker_slot,
                    values: vec![ChoiceValue::Number { value: 1 }],
                },
                ChoiceInput {
                    slot: player_slot,
                    values: vec![ChoiceValue::Number { value: 3 }],
                },
            ],
        );
        assert_eq!(game.trusted_state().player(B).unwrap().life, 37);
        let wall = game.trusted_state().object(blocker).unwrap();
        assert_eq!(wall.zone, Zone::Battlefield);
        assert_eq!(wall.marked_damage, 1);
        assert!(!wall.deathtouch_damage);
    }

    #[test]
    fn finality_counter_and_regeneration_shield_preserve_then_exile_on_second_destroy() {
        let regen_bear = creature_def(
            REGEN_BEAR,
            "Regen Finality Bear",
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            vec![AbilityDefinition {
                id: format!("{REGEN_BEAR}:regen"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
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
                targets: Vec::new(),
                instructions: vec![Operation::RegenerateSource],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
        );
        let catalog = fixture_catalog_v6(vec![
            regen_bear,
            basic_land_def(MOUNTAIN, "Forest", ManaColor::Green),
        ]);
        let mut game = game_with(
            catalog.clone(),
            vec![
                fixture_card(REGEN_BEAR, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
            ],
        );
        let land = find_ref(&game, A, Zone::Battlefield, MOUNTAIN);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            Vec::new(),
        );
        let bear = find_ref(&game, A, Zone::Battlefield, REGEN_BEAR);
        // Activate regeneration shield through ordinary gameplay so its journal receipt is authentic.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == bear),
            Vec::new(),
        );
        resolve_stack(&mut game);

        // Attach a finality counter to the regenerated permanent with a valid timestamp.
        let mut raw = serde_json::to_value(game.snapshot()).unwrap();
        let ts = raw["state"]["timestamp"].as_u64().unwrap().max(1);
        raw["state"]["timestamp"] = json!(ts);
        let bear_key = bear.id.0.to_string();
        raw["state"]["cards"][&bear_key]["counters"] = json!({ "finality": 1 });
        raw["state"]["cards"][&bear_key]["counter_timestamps"] = json!({ "finality": ts });
        let mut state: State = serde_json::from_value::<Snapshot>(raw)
            .unwrap()
            .restore(&catalog)
            .unwrap();

        let destroy = DestructionProposal {
            subject: bear,
            cause: DestructionCause::Effect { event: None },
            regeneration: RegenerationPolicy::Allowed,
        };
        // First destruction is replaced by regeneration; finality counter remains intact.
        let first_draft =
            events::prepare_destructions(&state, &catalog, vec![destroy], Vec::new()).unwrap();
        let first_outcome = events::commit_destructions(&mut state, &catalog, first_draft).unwrap();
        assert_eq!(first_outcome.regenerated, vec![bear]);
        assert!(state.object(bear).unwrap().tapped);
        assert!(state.has_finality_counter(bear));

        // Second destruction has no shield left; CR 122.1h redirects it to exile.
        let second_draft =
            events::prepare_destructions(&state, &catalog, vec![destroy], Vec::new()).unwrap();
        let second_outcome =
            events::commit_destructions(&mut state, &catalog, second_draft).unwrap();
        assert!(second_outcome.regenerated.is_empty());
        assert_eq!(state.card(bear.id).unwrap().zone, Zone::Exile);
    }

    #[test]
    fn damage_shield_is_bypassed_and_preserved_when_prevention_is_prohibited() {
        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Target Body",
            2,
            2,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
        )]);
        let game = game_with(catalog.clone(), Vec::new());
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let target = DamageTarget::Player(B);
        events::register_damage_modifier(
            &mut state,
            NewDamageModifier {
                scope: DamageScope::Target(target),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::Shield { remaining: 5 },
                    aftermath: None,
                },
                label: "Shield 5".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .unwrap();

        let prohibited = DamageProposal {
            source: DamageSource {
                object: None,
                controller: A,
                keywords: DamageKeywords {
                    prevention_prohibited: true,
                    ..Default::default()
                },
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target,
            amount: 4,
            combat: false,
        };
        let DamageProgress::Complete(draft) =
            events::prepare_damage_with_catalog(&state, &catalog, vec![prohibited]).unwrap()
        else {
            panic!("prohibited prevention must bypass shield");
        };
        events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(B).unwrap().life, 36);
        assert!(
            !events::journal(&state)
                .iter()
                .any(|e| matches!(e.kind, EventKind::DamagePrevented { .. }))
        );

        // Shield was not consumed, so subsequent normal damage is prevented.
        let normal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: A,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target,
            amount: 3,
            combat: false,
        };
        let DamageProgress::Complete(draft2) =
            events::prepare_damage_with_catalog(&state, &catalog, vec![normal]).unwrap()
        else {
            panic!("unconsumed shield auto-applies");
        };
        events::commit_damage_with_catalog(&mut state, &catalog, draft2).unwrap();
        assert_eq!(state.player(B).unwrap().life, 36);
    }

    #[test]
    fn madness_discard_redirect_and_discard_actor_preserve_opponent_attribution() {
        let madness_cost = ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: MADNESS_CARD.into(),
            name: "Fiery Madness".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                spell_ability(MADNESS_CARD, Vec::new(), Vec::new()),
                AbilityDefinition {
                    id: format!("{MADNESS_CARD}:madness_entry"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: madness_cost },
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
                    id: format!("{MADNESS_CARD}:madness_cast"),
                    kind: AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: madness_cost },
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
        };
        let redirect = MadnessRedirect {
            mana: madness_cost,
            entry_ability: format!("{MADNESS_CARD}:madness_entry"),
            cast_ability: Some(format!("{MADNESS_CARD}:madness_cast")),
        };
        let encoded = serde_json::to_value(&redirect).unwrap();
        assert_eq!(serde_json::from_value::<MadnessRedirect>(encoded).unwrap(), redirect);
        assert_eq!(def.abilities.len(), 3);
        assert!(matches!(
            &def.abilities[1].kind,
            AbilityKind::Entry {
                rule: EntryRule::MadnessDiscard { mana }
            } if *mana == madness_cost
        ));
        assert!(matches!(
            &def.abilities[2].kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Madness { mana }
            } if *mana == madness_cost
        ));

        let catalog = fixture_catalog_v6(vec![creature_def(
            BEAR,
            "Holder",
            1,
            1,
            ManaColor::Red,
            Vec::new(),
            Vec::new(),
        )]);
        let game = game_with(
            catalog.clone(),
            vec![fixture_card(BEAR, A, Zone::Hand)],
        );
        let state = game.snapshot().restore(&catalog).unwrap();
        let card = find_ref(&game, A, Zone::Hand, BEAR);
        let base = ZoneProposal::for_object(&state, card, Zone::Graveyard, None).unwrap();
        let opp_discard = base.with_discard_actor(B).unwrap();
        assert!(opp_discard.is_opponent_discard());
        assert_eq!(opp_discard.discard_actor, Some(B));
        let self_discard = base.with_discard_actor(A).unwrap();
        assert!(!self_discard.is_opponent_discard());
        assert!(
            ZoneProposal::for_object(&state, card, Zone::Exile, None)
                .unwrap()
                .with_discard_actor(B)
                .is_err()
        );
    }

    #[test]
    fn linked_exile_validates_exact_arrival_and_blink_replaces_source_incarnation() {
        let catalog = fixture_catalog_v6(vec![
            creature_def(OBLIVION_SOURCE, "Exiler", 2, 2, ManaColor::White, Vec::new(), Vec::new()),
            creature_def(BEAR, "Exiled Bear", 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
        ]);
        let game = game_with(
            catalog.clone(),
            vec![
                fixture_card(OBLIVION_SOURCE, A, Zone::Battlefield),
                fixture_card(BEAR, B, Zone::Battlefield),
            ],
        );
        let source = find_ref(&game, A, Zone::Battlefield, OBLIVION_SOURCE);
        let bear = find_ref(&game, B, Zone::Battlefield, BEAR);
        let mut state = game.snapshot().restore(&catalog).unwrap();
        let prop = ZoneProposal::for_object(&state, bear, Zone::Exile, None).unwrap();
        let arrival = events::move_zone(&mut state, &catalog, prop).unwrap();
        let link = ExileLink {
            source,
            subject: arrival.object,
            arrival_event: arrival.event,
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        };
        let mut linked_raw = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
        linked_raw["state"]["exile_links"] = json!([link]);
        let mut linked_state: State = serde_json::from_value::<Snapshot>(linked_raw.clone())
            .unwrap()
            .restore(&catalog)
            .unwrap();

        // Tampered arrival_event is rejected by State::validate_exile_links.
        let mut bad_raw = linked_raw;
        bad_raw["state"]["exile_links"][0]["arrival_event"] = json!(arrival.event.0 + 99);
        assert!(
            serde_json::from_value::<Snapshot>(bad_raw)
                .unwrap()
                .restore(&catalog)
                .is_err()
        );

        // Blinking the source yields a brand-new incarnation distinct from the linked source.
        let prop = ZoneProposal::for_object(&linked_state, source, Zone::Exile, None).unwrap();
        let exiled_source = events::move_zone(&mut linked_state, &catalog, prop)
            .unwrap()
            .object;
        let prop =
            ZoneProposal::for_object(&linked_state, exiled_source, Zone::Battlefield, Some(A))
                .unwrap();
        let blinked_source = events::move_zone(&mut linked_state, &catalog, prop)
            .unwrap()
            .object;
        assert_eq!(blinked_source.id, source.id);
        assert_ne!(blinked_source.incarnation, source.incarnation);
    }

    #[test]
    fn v6_sweep2_linked_return_reanimate_cleanup_and_madness_cast_contracts() {
        use _np_rules_native::game::artifacts::instruction::{
            EntryCounterOperand, LinkedReturnDestination, TokenCleanup,
        };
        use _np_rules_native::game::artifacts::{CardType, CounterKind, ManaCost, Operation};
        use _np_rules_native::game::state::ExileLinkLifetime;

        assert!(LinkedReturnDestination::BattlefieldOwner.is_battlefield());
        assert!(LinkedReturnDestination::BattlefieldOwner.returns_to_owner());
        assert_eq!(LinkedReturnDestination::BattlefieldOwner.zone(), Zone::Battlefield);

        assert!(LinkedReturnDestination::BattlefieldController.is_battlefield());
        assert!(!LinkedReturnDestination::BattlefieldController.returns_to_owner());
        assert_eq!(LinkedReturnDestination::BattlefieldController.zone(), Zone::Battlefield);

        assert!(!LinkedReturnDestination::Hand.is_battlefield());
        assert!(LinkedReturnDestination::Hand.returns_to_owner());
        assert_eq!(LinkedReturnDestination::Hand.zone(), Zone::Hand);

        assert!(TokenCleanup::SacrificeAtEndStep.is_end_step());
        assert!(TokenCleanup::SacrificeAtEndStep.is_sacrifice());
        assert!(!TokenCleanup::SacrificeAtEndStep.is_exile());
        assert!(TokenCleanup::ExileAtEndOfCombat.is_end_of_combat());
        assert!(TokenCleanup::ExileAtEndOfCombat.is_exile());

        let ret_ok = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        };
        assert!(ret_ok.validate().is_ok());
        assert!(
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                destination: LinkedReturnDestination::Hand,
                tapped: true,
                delayed_next_end_step: false,
                entry_counters: Vec::new(),
                transformed: false,
            }
            .validate()
            .is_err()
        );

        let reanimate_ok = Operation::ReanimateTargets {
            targets: vec![0, 2],
            tapped: false,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::Finality,
                count: 1,
                required_type: CardType::Creature,
            }),
        };
        assert!(reanimate_ok.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&reanimate_ok).unwrap())
                .unwrap(),
            reanimate_ok
        );

        let madness_cast = Operation::MadnessCastChoice {
            mana: ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            },
        };
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&madness_cast).unwrap())
                .unwrap(),
            madness_cast
        );
    }

    const SYNTH_FOREST: &str = "62000000-0000-0000-0000-000000000010";
    const SYNTH_GEAR_SMITH: &str = "62000000-0000-0000-0000-000000000011";
    const SYNTH_FORGE_BLADE: &str = "62000000-0000-0000-0000-000000000012";
    const SYNTH_TRAMPLE_BEAR: &str = "62000000-0000-0000-0000-000000000013";
    const SYNTH_BLOCKER: &str = "62000000-0000-0000-0000-000000000014";
    const SYNTH_SENTINEL: &str = "62000000-0000-0000-0000-000000000015";
    const SYNTH_SENTINEL_TWO: &str = "62000000-0000-0000-0000-00000000001f";
    const SYNTH_CHOIR_SPAWNER: &str = "62000000-0000-0000-0000-000000000016";
    const SYNTH_CHOIR_BURN: &str = "62000000-0000-0000-0000-000000000017";
    const SYNTH_RUNE_MAGE: &str = "62000000-0000-0000-0000-000000000018";
    const SYNTH_RUNE_SPARK: &str = "62000000-0000-0000-0000-000000000020";
    const SYNTH_RUNE_BOLT: &str = "62000000-0000-0000-0000-000000000019";
    const SYNTH_STAMPEDE_GROWTH: &str = "62000000-0000-0000-0000-00000000001a";
    const SYNTH_STAMPEDE_RAMP: &str = "62000000-0000-0000-0000-00000000001b";
    const SYNTH_TIDE_BOUNCE: &str = "62000000-0000-0000-0000-00000000001c";
    const SYNTH_TIDE_SCRY: &str = "62000000-0000-0000-0000-00000000001d";
    const SYNTH_TIDE_DRAW: &str = "62000000-0000-0000-0000-00000000001e";
    const SYNTH_SENTINEL_NAME: &str = "PRIVACY_SENTINEL_CARD_9421";

    fn fixture_catalog_v6_with_tokens(
        cards: Vec<CardDefinition>,
        tokens: Vec<_np_rules_native::game::artifacts::TokenDefinition>,
    ) -> Arc<Catalog> {
        let hash = pin();
        let raw_cards = serde_json::to_value(&cards).unwrap();
        let raw_tokens = serde_json::to_value(&tokens).unwrap();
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
            if let Some(aura) = &card.aura_enchant {
                slots.push(json!({
                    "key": aura.ability,
                    "face_id": "front",
                    "source_line": null,
                    "representation": {
                        "kind": "aura_enchant"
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
            "token_definitions": raw_tokens,
            "source_slots": source_slots,
            "registered_decks": []
        });
        pack["fingerprint"] = canonical_sha256(&pack, "fingerprint").into();
        Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
    }

    fn snapshot_sha256(game: &Game) -> String {
        let bytes = serde_json::to_vec(&game.snapshot()).unwrap();
        digest(&SHA256, &bytes)
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }

    fn build_matching(
        game: &Game,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Command {
        let actor = game.decision_owner().expect("current pilot");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    }

    fn reject_unchanged_hash(
        game: &mut Game,
        command: &Command,
        expected: _np_rules_native::game::wire::ErrorCode,
    ) {
        let before_bytes = serde_json::to_vec(&game.snapshot()).unwrap();
        let before_hash = snapshot_sha256(game);
        let err = game.submit(command).expect_err("expected rejection");
        assert_eq!(err.code, expected, "{err}");
        assert_eq!(snapshot_sha256(game), before_hash);
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before_bytes);
    }

    fn assert_cold_reopen_equiv(catalog: &Arc<Catalog>, game: &Game) -> Game {
        let saved = serde_json::to_vec(&game.snapshot()).unwrap();
        let reopened = Game::restore(
            Arc::clone(catalog),
            serde_json::from_slice::<Snapshot>(&saved).unwrap(),
        )
        .expect("cold reopen from saved snapshot");
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(game));
        assert_eq!(serde_json::to_vec(&reopened.snapshot()).unwrap(), saved);
        reopened
    }

    fn assert_privacy_sentinel(game: &Game, secret: Option<ObjectRef>, sentinel_name: &str) {
        for viewer in [Viewer::Seat(B), Viewer::Spectator] {
            let view = game.observe(viewer).unwrap();
            if let Some(secret_ref) = secret {
                assert!(
                    view.visible_card(secret_ref).is_none(),
                    "secret leaked to {viewer:?}"
                );
            }
            let name_visible = view
                .players
                .iter()
                .flat_map(|player| {
                    [
                        &player.hand,
                        &player.known_library_top,
                        &player.battlefield,
                        &player.graveyard,
                        &player.exile,
                        &player.command,
                    ]
                })
                .flatten()
                .any(|card| card.name.as_deref() == Some(sentinel_name))
                || view
                    .stack
                    .iter()
                    .any(|item| item.name.as_deref() == Some(sentinel_name));
            assert!(
                !name_visible,
                "sentinel name {sentinel_name} visible to {viewer:?}"
            );
            let page_json =
                serde_json::to_string(&game.event_page(viewer, 0, 200, false, None).unwrap())
                    .unwrap();
            assert!(
                !page_json.contains(sentinel_name),
                "sentinel name {sentinel_name} leaked in event_page for {viewer:?}"
            );
        }
    }

    fn instant_or_sorcery_def(
        id: &str,
        name: &str,
        card_type: CardType,
        color: ManaColor,
        keywords: Vec<Keyword>,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
        costs: Option<_np_rules_native::game::artifacts::CostSpec>,
        extra_abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut colored = [0u16; 6];
        colored[color.index()] = 1;
        let mut spell = spell_ability(id, targets, instructions);
        spell.costs = costs;
        let mut abilities = vec![spell];
        abilities.extend(extra_abilities);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords,
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored,
            }),
            aura_enchant: None,
            abilities,
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn sentinel_def(id: &str) -> CardDefinition {
        creature_def(
            id,
            SYNTH_SENTINEL_NAME,
            1,
            1,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
        )
    }

    #[test]
    fn synthetic_equipment_cost_reduction_draw_trigger_and_trample_combat() {
        use _np_rules_native::game::artifacts::CastCostModifier;
        use _np_rules_native::game::artifacts::action_targets::AffectedSpellController;
        use _np_rules_native::game::wire::ErrorCode;

        let equip_predicate = ObjectPredicate {
            zones: vec![Zone::Stack],
            subtypes_any: vec!["equipment".into()],
            ..ObjectPredicate::default()
        };
        let gear_smith = creature_def(
            SYNTH_GEAR_SMITH,
            "Synthetic Forge Steward",
            2,
            2,
            ManaColor::White,
            Vec::new(),
            vec![
                AbilityDefinition {
                    id: format!("{SYNTH_GEAR_SMITH}:cost"),
                    kind: AbilityKind::CastCost {
                        modifier: CastCostModifier {
                            rule: None,
                            predicate: equip_predicate.clone(),
                            generic_reduction: 1,
                            generic_increase: 0,
                            affected_controller: AffectedSpellController::SourceController,
                            quantity: None,
                            applies_to_self: false,
                            condition: None,
                            target_condition: None,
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
                    id: format!("{SYNTH_GEAR_SMITH}:draw"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SpellCast {
                            predicate: ObjectPredicate {
                                controller: ControllerRelation::ContextController,
                                ..equip_predicate
                            },
                        },
                    },
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
        );
        let catalog = fixture_catalog_v6(vec![
            gear_smith,
            equipment_def(SYNTH_FORGE_BLADE, "Synthetic Forge Blade"),
            creature_def(
                SYNTH_TRAMPLE_BEAR,
                "Synthetic Trampler",
                4,
                4,
                ManaColor::Green,
                vec![Keyword::Trample],
                Vec::new(),
            ),
            creature_def(
                SYNTH_BLOCKER,
                "Synthetic Blocker",
                1,
                2,
                ManaColor::White,
                Vec::new(),
                Vec::new(),
            ),
            basic_land_def(SYNTH_FOREST, "Forest", ManaColor::Green),
            sentinel_def(SYNTH_SENTINEL),
        ]);
        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_GEAR_SMITH, A, Zone::Battlefield),
                fixture_card(SYNTH_FORGE_BLADE, A, Zone::Hand),
                fixture_card(SYNTH_TRAMPLE_BEAR, A, Zone::Battlefield),
                fixture_card(SYNTH_FOREST, A, Zone::Battlefield),
                fixture_card(SYNTH_SENTINEL, A, Zone::Library),
                fixture_card(SYNTH_BLOCKER, B, Zone::Battlefield),
            ],
        );

        let blade_hand = find_ref(&game, A, Zone::Hand, SYNTH_FORGE_BLADE);
        let forest = find_ref(&game, A, Zone::Battlefield, SYNTH_FOREST);
        let trampler = find_ref(&game, A, Zone::Battlefield, SYNTH_TRAMPLE_BEAR);
        let blocker = find_ref(&game, B, Zone::Battlefield, SYNTH_BLOCKER);
        let sentinel_lib = find_ref(&game, A, Zone::Library, SYNTH_SENTINEL);

        // Equipment cost {1} is reduced to {0} by the controlled reducer without tapping Forest.
        let cast_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == blade_hand),
            Vec::new(),
        );
        let mut foreign = cast_cmd.clone();
        foreign.pilot = B;
        reject_unchanged_hash(&mut game, &foreign, ErrorCode::ForeignPilot);
        assert_privacy_sentinel(&game, Some(sentinel_lib), SYNTH_SENTINEL_NAME);

        game.submit(&cast_cmd).unwrap();
        reject_unchanged_hash(&mut game, &cast_cmd, ErrorCode::StaleRevision);
        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        resolve_stack(&mut game);
        resolve_stack(&mut reopened);
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));

        let sentinel_hand = find_ref(&game, A, Zone::Hand, SYNTH_SENTINEL);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, 1);
        assert_eq!(game.observe(Viewer::Spectator).unwrap().player(A).unwrap().library_count, 0);
        assert_privacy_sentinel(&game, Some(sentinel_hand), SYNTH_SENTINEL_NAME);

        // Tap Forest and equip blade onto trampler; reject non-creature land target unchanged.
        let tap_forest = build_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == forest),
            Vec::new(),
        );
        game.submit(&tap_forest).unwrap();
        let blade = find_ref(&game, A, Zone::Battlefield, SYNTH_FORGE_BLADE);
        let equip_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == blade),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: trampler },
                }],
            }],
        );
        let mut bad_equip = equip_cmd.clone();
        bad_equip.selection.choices[0].values = vec![ChoiceValue::Target {
            target: Target::Object { object: forest },
        }];
        reject_unchanged_hash(&mut game, &bad_equip, ErrorCode::InvalidSelection);
        game.submit(&equip_cmd).unwrap();
        resolve_stack(&mut game);
        assert_eq!(
            game.trusted_state().object(blade).unwrap().attached_to,
            Some(AttachmentTarget::Object(trampler))
        );

        // Attack with 4/4 trample creature, block with 1/2, assign 2 lethal + 2 trample.
        while scheduler::turn(game.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut game, [A, B]);
        }
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(trampler),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareBlockers,
            vec![ChoiceInput {
                slot: declaration_slot_id(blocker),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: trampler },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let slots = &decision.offers[0].choices;
        let player_slot = slots.iter().find(|s| s.id.contains(":player:")).unwrap().id.clone();
        let blocker_slot = slots.iter().find(|s| s.id.contains(":object:")).unwrap().id.clone();
        submit_matching(
            &mut game,
            |action| *action == Action::AssignCombatDamage,
            vec![
                ChoiceInput {
                    slot: blocker_slot,
                    values: vec![ChoiceValue::Number { value: 2 }],
                },
                ChoiceInput {
                    slot: player_slot,
                    values: vec![ChoiceValue::Number { value: 2 }],
                },
            ],
        );
        assert_eq!(game.trusted_state().player(B).unwrap().life, 38);
        assert_eq!(game.trusted_state().card(blocker.id).unwrap().zone, Zone::Graveyard);
        let _ = assert_cold_reopen_equiv(&catalog, &game);
    }

    #[test]
    fn synthetic_sacrifice_burn_and_token_interaction() {
        use _np_rules_native::game::artifacts::cost::ObjectCost;
        use _np_rules_native::game::artifacts::{CostSpec, TokenDefinition};
        use _np_rules_native::game::state::ObjectKind;
        use _np_rules_native::game::wire::ErrorCode;

        let spawner_ability = format!("{SYNTH_CHOIR_SPAWNER}:spell");
        let token_id = format!("token:{spawner_ability}:0");
        let mut token = TokenDefinition {
            id: token_id.clone(),
            parent_card: SYNTH_CHOIR_SPAWNER.into(),
            parent_ability: spawner_ability,
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Synthetic Ember Token".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["elemental".into()],
            colors: vec![ManaColor::Red],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let raw_token = serde_json::to_value(&token).unwrap();
        token.definition_sha256 = canonical_sha256(&raw_token, "definition_sha256");

        let spawner = instant_or_sorcery_def(
            SYNTH_CHOIR_SPAWNER,
            "Synthetic Ember Summons",
            CardType::Sorcery,
            ManaColor::Red,
            Vec::new(),
            Vec::new(),
            vec![Operation::CreateToken {
                token: token_id,
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            None,
            Vec::new(),
        );
        let sacrifice_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let burn = instant_or_sorcery_def(
            SYNTH_CHOIR_BURN,
            "Synthetic Sacrifice Burn",
            CardType::Instant,
            ManaColor::Red,
            Vec::new(),
            vec![TargetRequirement::Player],
            vec![Operation::Damage {
                amount: 3,
                target: 0,
            }],
            Some(CostSpec {
                objects: vec![ObjectCost::Sacrifice {
                    predicate: sacrifice_predicate,
                }],
                x_units: 0,
                kicker: None,
                addons: Vec::new(),
                payment_modifiers: Vec::new(),
                extended_mana: None,
                ..Default::default()
            }),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                spawner,
                burn,
                basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
                sentinel_def(SYNTH_SENTINEL),
            ],
            vec![token],
        );
        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_CHOIR_SPAWNER, A, Zone::Hand),
                fixture_card(SYNTH_CHOIR_BURN, A, Zone::Hand),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(MOUNTAIN, A, Zone::Battlefield),
                fixture_card(SYNTH_SENTINEL, A, Zone::Hand),
            ],
        );

        let sentinel_hand = find_ref(&game, A, Zone::Hand, SYNTH_SENTINEL);
        let mountains: Vec<_> = game
            .trusted_state()
            .cards()
            .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == MOUNTAIN)
            .map(|card| card.reference())
            .collect();
        assert_eq!(mountains.len(), 2);

        // Tap Mountain 1, cast token spawner, resolve token onto A's battlefield.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == mountains[0]),
            Vec::new(),
        );
        let spawner_ref = find_ref(&game, A, Zone::Hand, SYNTH_CHOIR_SPAWNER);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spawner_ref),
            Vec::new(),
        );
        resolve_stack(&mut game);

        let token_ref = game
            .trusted_state()
            .battlefield()
            .find(|card| card.controller == A && card.kind == ObjectKind::Token)
            .expect("created elemental token")
            .reference();
        assert_privacy_sentinel(&game, Some(sentinel_hand), SYNTH_SENTINEL_NAME);

        // Tap Mountain 2, prepare burn sacrificing the token targeting B.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == mountains[1]),
            Vec::new(),
        );
        let burn_ref = find_ref(&game, A, Zone::Hand, SYNTH_CHOIR_BURN);
        let burn_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == burn_ref),
            vec![
                ChoiceInput {
                    slot: "cost_0".into(),
                    values: vec![ChoiceValue::CostObject { object: token_ref }],
                },
                ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: B },
                    }],
                },
            ],
        );
        let mut foreign = burn_cmd.clone();
        foreign.pilot = B;
        reject_unchanged_hash(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut bad_target = burn_cmd.clone();
        bad_target.selection.choices[1].values = vec![ChoiceValue::Target {
            target: Target::Object {
                object: mountains[0],
            },
        }];
        reject_unchanged_hash(&mut game, &bad_target, ErrorCode::InvalidSelection);

        game.submit(&burn_cmd).unwrap();
        reject_unchanged_hash(&mut game, &burn_cmd, ErrorCode::StaleRevision);
        assert!(game.trusted_state().object(token_ref).is_err());

        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        resolve_stack(&mut game);
        resolve_stack(&mut reopened);
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));
        assert_eq!(game.trusted_state().player(B).unwrap().life, 37);
        assert_privacy_sentinel(&game, Some(sentinel_hand), SYNTH_SENTINEL_NAME);
    }

    #[test]
    fn synthetic_spells_storm_rebound_keywords_and_cast_draw_chain() {
        use _np_rules_native::game::artifacts::CastPermission;
        use _np_rules_native::game::events::EventKind;
        use _np_rules_native::game::wire::ErrorCode;

        let rune_mage = creature_def(
            SYNTH_RUNE_MAGE,
            "Synthetic Rune Scholar",
            1,
            3,
            ManaColor::Blue,
            Vec::new(),
            vec![AbilityDefinition {
                id: format!("{SYNTH_RUNE_MAGE}:spell_draw"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Instant, CardType::Sorcery],
                            ..ObjectPredicate::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
        );
        let spark = instant_or_sorcery_def(
            SYNTH_RUNE_SPARK,
            "Synthetic Rune Spark",
            CardType::Instant,
            ManaColor::Blue,
            Vec::new(),
            vec![TargetRequirement::Player],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
            None,
            Vec::new(),
        );
        let storm_rebound_bolt = instant_or_sorcery_def(
            SYNTH_RUNE_BOLT,
            "Synthetic Echo Bolt",
            CardType::Instant,
            ManaColor::Blue,
            vec![Keyword::Storm, Keyword::Rebound],
            vec![TargetRequirement::Player],
            vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
            None,
            vec![AbilityDefinition {
                id: format!("{SYNTH_RUNE_BOLT}:rebound"),
                kind: AbilityKind::CastPermission {
                    permission: CastPermission::Rebound,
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
        );
        let catalog = fixture_catalog_v6(vec![
            rune_mage,
            spark,
            storm_rebound_bolt,
            basic_land_def(ISLAND, "Island", ManaColor::Blue),
            sentinel_def(SYNTH_SENTINEL),
            sentinel_def(SYNTH_SENTINEL_TWO),
        ]);
        let bolt_def = catalog.card(SYNTH_RUNE_BOLT).unwrap();
        assert!(bolt_def.keywords.contains(&Keyword::Storm));
        assert!(bolt_def.keywords.contains(&Keyword::Rebound));
        assert!(bolt_def.abilities.iter().any(|ability| matches!(
            ability.kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Rebound
            }
        )));

        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_RUNE_MAGE, A, Zone::Battlefield),
                fixture_card(SYNTH_RUNE_SPARK, A, Zone::Hand),
                fixture_card(SYNTH_RUNE_BOLT, A, Zone::Hand),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(SYNTH_SENTINEL, A, Zone::Library),
                fixture_card(SYNTH_SENTINEL_TWO, A, Zone::Library),
            ],
        );
        let islands: Vec<_> = game
            .trusted_state()
            .cards()
            .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == ISLAND)
            .map(|card| card.reference())
            .collect();
        assert_eq!(islands.len(), 2);

        // Spell 1 triggers Rune Scholar draw 1 and deals 1 damage to B.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == islands[0]),
            Vec::new(),
        );
        let spark_ref = find_ref(&game, A, Zone::Hand, SYNTH_RUNE_SPARK);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spark_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 39);
        assert_privacy_sentinel(&game, None, SYNTH_SENTINEL_NAME);

        // Spell 2 carries Storm+Rebound keywords and CastPermission::Rebound.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == islands[1]),
            Vec::new(),
        );
        let bolt_ref = find_ref(&game, A, Zone::Hand, SYNTH_RUNE_BOLT);
        let bolt_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == bolt_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        let mut foreign = bolt_cmd.clone();
        foreign.pilot = B;
        reject_unchanged_hash(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut bad_target = bolt_cmd.clone();
        bad_target.selection.choices[0].values = vec![ChoiceValue::Target {
            target: Target::Object { object: islands[0] },
        }];
        reject_unchanged_hash(&mut game, &bad_target, ErrorCode::InvalidSelection);

        game.submit(&bolt_cmd).unwrap();
        reject_unchanged_hash(&mut game, &bolt_cmd, ErrorCode::StaleRevision);

        let cast_events = events::journal(game.trusted_state())
            .iter()
            .filter(|event| matches!(event.kind, EventKind::SpellCast { seat: A, .. }))
            .count();
        assert_eq!(cast_events, 2);

        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        resolve_stack(&mut game);
        resolve_stack(&mut reopened);
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));
        // Storm (CR 702.40) copies SYNTH_RUNE_BOLT once (1 prior SpellCast),
        // dealing 2 extra damage to Seat B (37 without Storm -> 35 with copy).
        assert_eq!(game.trusted_state().player(B).unwrap().life, 35);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().library_count, 0);
        assert_eq!(game.observe(Viewer::Seat(A)).unwrap().player(A).unwrap().hand_count, 2);
        // Rebound (CR 702.88) exiles the hand-cast spell with ExileDesignationKind::Rebound on resolution.
        let exiled_bolt = game
            .trusted_state()
            .cards()
            .find(|card| card.definition == SYNTH_RUNE_BOLT && card.zone == Zone::Exile)
            .expect("Rebound spell must be exiled on resolution");
        let state_json = serde_json::to_value(game.trusted_state()).unwrap();
        let id_key = exiled_bolt.id.0.to_string();
        assert_eq!(
            state_json["play_permissions"]["exile_designations"][&id_key]["kind"].as_str(),
            Some("rebound"),
            "expected Rebound designation for {:?}, got {}",
            exiled_bolt.id,
            state_json["play_permissions"]["exile_designations"]
        );
        assert_privacy_sentinel(&game, None, SYNTH_SENTINEL_NAME);
    }

    #[test]
    fn synthetic_rebound_casts_free_on_next_upkeep_and_resolves_to_graveyard() {
        use _np_rules_native::game::actions::{OfferedCastRoute, offered_cast_route};
        use _np_rules_native::game::artifacts::CastPermission;

        const SYNTH_REBOUND_SORCERY: &str = "62000000-0000-0000-0000-000000000021";
        let rebound_sorcery = instant_or_sorcery_def(
            SYNTH_REBOUND_SORCERY,
            "Synthetic Rebound Pulse",
            CardType::Sorcery,
            ManaColor::Blue,
            vec![Keyword::Rebound],
            vec![TargetRequirement::Player],
            vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
            None,
            vec![AbilityDefinition {
                id: format!("{SYNTH_REBOUND_SORCERY}:rebound"),
                kind: AbilityKind::CastPermission {
                    permission: CastPermission::Rebound,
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
        );
        let catalog = fixture_catalog_v6(vec![
            rebound_sorcery,
            basic_land_def(ISLAND, "Island", ManaColor::Blue),
            sentinel_def(SYNTH_SENTINEL),
            sentinel_def(SYNTH_SENTINEL_TWO),
        ]);
        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_REBOUND_SORCERY, A, Zone::Hand),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(SYNTH_SENTINEL, A, Zone::Library),
                fixture_card(SYNTH_SENTINEL_TWO, A, Zone::Library),
                fixture_card(SYNTH_SENTINEL, B, Zone::Library),
                fixture_card(SYNTH_SENTINEL_TWO, B, Zone::Library),
            ],
        );

        // Turn 1: Cast Rebound sorcery from hand; resolves into Exile with designation + permission.
        let island = find_ref(&game, A, Zone::Battlefield, ISLAND);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == island),
            Vec::new(),
        );
        let hand_ref = find_ref(&game, A, Zone::Hand, SYNTH_REBOUND_SORCERY);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == hand_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().player(B).unwrap().life, 38);

        let exiled_ref = find_ref(&game, A, Zone::Exile, SYNTH_REBOUND_SORCERY);
        let state_json = serde_json::to_value(game.trusted_state()).unwrap();
        let id_key = exiled_ref.id.0.to_string();
        assert_eq!(
            state_json["play_permissions"]["exile_designations"][&id_key]["kind"].as_str(),
            Some("rebound"),
        );
        let has_rebound_grant = state_json["play_permissions"]["active"]
            .as_object()
            .is_some_and(|active| {
                active.values().any(|grant| {
                    grant["duration"].as_str() == Some("rebound_next_upkeep")
                        && grant["price"].as_str() == Some("printed_or_without_base_mana_cost")
                })
            });
        assert!(has_rebound_grant, "expected banked ReboundNextUpkeep grant");
        let turn1_offers = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        assert!(
            !turn1_offers
                .iter()
                .any(|offer| matches!(offer.action, Action::Cast { source, .. } if source == exiled_ref)),
            "Rebound spell must not be castable on the turn it was exiled"
        );
        let _ = assert_cold_reopen_equiv(&catalog, &game);

        // Turn 2 (opponent): permission stays inactive; advance to Turn 3 (A's Upkeep).
        let mut saw_opponent_turn = false;
        for _ in 0..64 {
            let turn_num = game.trusted_state().turn_sequence();
            let active = game.trusted_state().active_player();
            let step = scheduler::turn(game.trusted_state()).step;
            if active == B {
                saw_opponent_turn = true;
                if game.decision_owner() == Some(A) {
                    let opp_offers = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
                    assert!(
                        !opp_offers.iter().any(|offer| matches!(
                            offer.action,
                            Action::Cast { source, .. } if source == exiled_ref
                        )),
                        "Rebound spell must not be castable during opponent turn {turn_num} {step:?}"
                    );
                }
            }
            if turn_num == 3 && active == A && step == Step::Upkeep {
                break;
            }
            pass(&mut game);
        }
        assert!(saw_opponent_turn);
        assert_eq!(game.trusted_state().turn_sequence(), 3);
        assert_eq!(game.trusted_state().active_player(), A);
        assert_eq!(scheduler::turn(game.trusted_state()).step, Step::Upkeep);
        assert_eq!(game.decision_owner(), Some(A));

        // Turn 3 Upkeep: free cast from Exile is offered even for a Sorcery with 0 mana spent.
        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        let upkeep_offers = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap().offers;
        let rebound_offer = upkeep_offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { source, .. } if source == exiled_ref))
            .expect("expected Rebound free-cast offer during owner's next upkeep");
        assert_eq!(
            offered_cast_route(rebound_offer),
            Some(OfferedCastRoute::WithoutManaCost)
        );
        let target_choice = vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        }];
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == exiled_ref),
            target_choice.clone(),
        );
        submit_matching(
            &mut reopened,
            |action| matches!(action, Action::Cast { source, .. } if *source == exiled_ref),
            target_choice,
        );
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));
        let _ = assert_cold_reopen_equiv(&catalog, &game);

        // Resolving the Exile-cast Rebound spell sends it to Graveyard (NOT Exile again).
        resolve_stack(&mut game);
        resolve_stack(&mut reopened);
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));
        assert_eq!(game.trusted_state().player(B).unwrap().life, 36);
        assert!(
            game.trusted_state()
                .cards()
                .any(|card| card.definition == SYNTH_REBOUND_SORCERY && card.zone == Zone::Graveyard)
        );
        assert!(
            !game.trusted_state()
                .cards()
                .any(|card| card.definition == SYNTH_REBOUND_SORCERY && card.zone == Zone::Exile)
        );
        let after_json = serde_json::to_value(game.trusted_state()).unwrap();
        assert!(
            after_json["play_permissions"]["exile_designations"]
                .as_object()
                .is_none_or(|map| map.is_empty())
        );
        assert!(
            after_json["play_permissions"]["active"]
                .as_object()
                .is_none_or(|map| map.is_empty())
        );
        let _ = assert_cold_reopen_equiv(&catalog, &game);
    }

    #[test]
    fn synthetic_counters_trample_and_basic_land_ramp_interaction() {
        use _np_rules_native::game::artifacts::{CounterKind, LibraryInstruction};
        use _np_rules_native::game::wire::ErrorCode;

        let search_basic_tapped: LibraryInstruction = serde_json::from_value(json!({
            "kind": "search_basic_land",
            "destination": "battlefield_tapped"
        }))
        .unwrap();
        let growth = instant_or_sorcery_def(
            SYNTH_STAMPEDE_GROWTH,
            "Synthetic Stampede Growth",
            CardType::Sorcery,
            ManaColor::Green,
            Vec::new(),
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }],
            None,
            Vec::new(),
        );
        let ramp = instant_or_sorcery_def(
            SYNTH_STAMPEDE_RAMP,
            "Synthetic Frontier Ramp",
            CardType::Sorcery,
            ManaColor::Green,
            Vec::new(),
            Vec::new(),
            vec![Operation::Library {
                instruction: search_basic_tapped,
            }],
            None,
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            growth,
            ramp,
            creature_def(
                SYNTH_TRAMPLE_BEAR,
                "Synthetic Stampede Cub",
                2,
                2,
                ManaColor::Green,
                vec![Keyword::Trample],
                Vec::new(),
            ),
            creature_def(
                SYNTH_BLOCKER,
                "Synthetic Blocker",
                1,
                2,
                ManaColor::White,
                Vec::new(),
                Vec::new(),
            ),
            basic_land_def(SYNTH_FOREST, "Forest", ManaColor::Green),
            sentinel_def(SYNTH_SENTINEL),
        ]);
        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_STAMPEDE_GROWTH, A, Zone::Hand),
                fixture_card(SYNTH_STAMPEDE_RAMP, A, Zone::Hand),
                fixture_card(SYNTH_TRAMPLE_BEAR, A, Zone::Battlefield),
                fixture_card(SYNTH_FOREST, A, Zone::Battlefield),
                fixture_card(SYNTH_FOREST, A, Zone::Battlefield),
                fixture_card(SYNTH_FOREST, A, Zone::Library),
                fixture_card(SYNTH_SENTINEL, A, Zone::Library),
                fixture_card(SYNTH_BLOCKER, B, Zone::Battlefield),
            ],
        );
        let forests: Vec<_> = game
            .trusted_state()
            .cards()
            .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == SYNTH_FOREST)
            .map(|card| card.reference())
            .collect();
        let forest_lib = find_ref(&game, A, Zone::Library, SYNTH_FOREST);
        let sentinel_lib = find_ref(&game, A, Zone::Library, SYNTH_SENTINEL);
        let cub = find_ref(&game, A, Zone::Battlefield, SYNTH_TRAMPLE_BEAR);
        let blocker = find_ref(&game, B, Zone::Battlefield, SYNTH_BLOCKER);

        // Place two +1/+1 counters on the 2/2 trample creature -> 4/4 trample.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == forests[0]),
            Vec::new(),
        );
        let growth_ref = find_ref(&game, A, Zone::Hand, SYNTH_STAMPEDE_GROWTH);
        let growth_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == growth_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: cub },
                }],
            }],
        );
        let mut bad_growth = growth_cmd.clone();
        bad_growth.selection.choices[0].values = vec![ChoiceValue::Target {
            target: Target::Object { object: forests[0] },
        }];
        reject_unchanged_hash(&mut game, &bad_growth, ErrorCode::InvalidSelection);
        game.submit(&growth_cmd).unwrap();
        resolve_stack(&mut game);
        assert_eq!(game.trusted_state().counter_count(cub, "+1/+1").unwrap(), 2);
        let cub_view = game.observe(Viewer::Spectator).unwrap().visible_card(cub).unwrap().clone();
        assert_eq!((cub_view.power, cub_view.toughness), (Some(4), Some(4)));

        // Ramp searches basic Forest into battlefield tapped while keeping sentinel hidden.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == forests[1]),
            Vec::new(),
        );
        let ramp_ref = find_ref(&game, A, Zone::Hand, SYNTH_STAMPEDE_RAMP);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == ramp_ref),
            Vec::new(),
        );
        pass_round(&mut game, [A, B]);

        let search_cmd = build_matching(
            &game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "search_cards".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: forest_lib },
                }],
            }],
        );
        let mut foreign = search_cmd.clone();
        foreign.pilot = B;
        reject_unchanged_hash(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut illegal_search = search_cmd.clone();
        illegal_search.selection.choices[0].values = vec![ChoiceValue::Target {
            target: Target::Object { object: sentinel_lib },
        }];
        reject_unchanged_hash(&mut game, &illegal_search, ErrorCode::InvalidSelection);
        assert_privacy_sentinel(&game, Some(sentinel_lib), SYNTH_SENTINEL_NAME);

        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        game.submit(&search_cmd).unwrap();
        reopened.submit(&search_cmd).unwrap();
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));
        let ramped_forest = find_ref(&game, A, Zone::Battlefield, SYNTH_FOREST);
        assert_eq!(
            game.trusted_state()
                .cards()
                .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == SYNTH_FOREST)
                .count(),
            3
        );
        let _ = ramped_forest;
        assert!(
            game.trusted_state()
                .cards()
                .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == SYNTH_FOREST)
                .any(|card| card.tapped && card.id == forest_lib.id)
        );
        assert_privacy_sentinel(&game, Some(sentinel_lib), SYNTH_SENTINEL_NAME);

        // Combat with boosted 4/4 trample vs 1/2 blocker deals 2 trample to B.
        while scheduler::turn(game.trusted_state()).step != Step::DeclareAttackers {
            pass_round(&mut game, [A, B]);
        }
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareAttackers,
            vec![ChoiceInput {
                slot: declaration_slot_id(cub),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: B },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        submit_matching(
            &mut game,
            |action| *action == Action::DeclareBlockers,
            vec![ChoiceInput {
                slot: declaration_slot_id(blocker),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: cub },
                }],
            }],
        );
        pass_round(&mut game, [A, B]);
        let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
        let slots = &decision.offers[0].choices;
        let player_slot = slots.iter().find(|s| s.id.contains(":player:")).unwrap().id.clone();
        let blocker_slot = slots.iter().find(|s| s.id.contains(":object:")).unwrap().id.clone();
        submit_matching(
            &mut game,
            |action| *action == Action::AssignCombatDamage,
            vec![
                ChoiceInput {
                    slot: blocker_slot,
                    values: vec![ChoiceValue::Number { value: 2 }],
                },
                ChoiceInput {
                    slot: player_slot,
                    values: vec![ChoiceValue::Number { value: 2 }],
                },
            ],
        );
        assert_eq!(game.trusted_state().player(B).unwrap().life, 38);
        assert_eq!(game.trusted_state().card(blocker.id).unwrap().zone, Zone::Graveyard);
        let _ = assert_cold_reopen_equiv(&catalog, &game);
    }

    #[test]
    fn synthetic_bounce_scry_and_private_draw_interaction() {
        use _np_rules_native::game::artifacts::LibraryInstruction;
        use _np_rules_native::game::wire::ErrorCode;

        let bounce = instant_or_sorcery_def(
            SYNTH_TIDE_BOUNCE,
            "Synthetic Tide Bounce",
            CardType::Instant,
            ManaColor::Blue,
            Vec::new(),
            vec![TargetRequirement::Creature],
            vec![Operation::ReturnToHand { target: 0 }],
            None,
            Vec::new(),
        );
        let scry = instant_or_sorcery_def(
            SYNTH_TIDE_SCRY,
            "Synthetic Tide Look",
            CardType::Instant,
            ManaColor::Blue,
            Vec::new(),
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::Scry { count: 1 },
            }],
            None,
            Vec::new(),
        );
        let draw = instant_or_sorcery_def(
            SYNTH_TIDE_DRAW,
            "Synthetic Tide Draw",
            CardType::Instant,
            ManaColor::Blue,
            Vec::new(),
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
            None,
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            bounce,
            scry,
            draw,
            creature_def(BEAR, "Target Bear", 2, 2, ManaColor::Green, Vec::new(), Vec::new()),
            basic_land_def(ISLAND, "Island", ManaColor::Blue),
            sentinel_def(SYNTH_SENTINEL),
        ]);
        let mut game = game_with(
            Arc::clone(&catalog),
            vec![
                fixture_card(SYNTH_TIDE_BOUNCE, A, Zone::Hand),
                fixture_card(SYNTH_TIDE_SCRY, A, Zone::Hand),
                fixture_card(SYNTH_TIDE_DRAW, A, Zone::Hand),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(ISLAND, A, Zone::Battlefield),
                fixture_card(SYNTH_SENTINEL, A, Zone::Library),
                fixture_card(BEAR, B, Zone::Battlefield),
            ],
        );
        let islands: Vec<_> = game
            .trusted_state()
            .cards()
            .filter(|card| card.owner == A && card.zone == Zone::Battlefield && card.definition == ISLAND)
            .map(|card| card.reference())
            .collect();
        assert_eq!(islands.len(), 3);
        let bear = find_ref(&game, B, Zone::Battlefield, BEAR);
        let sentinel_lib = find_ref(&game, A, Zone::Library, SYNTH_SENTINEL);

        // Step 1: Bounce opponent's creature; reject foreign pilot & non-creature land target.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == islands[0]),
            Vec::new(),
        );
        let bounce_ref = find_ref(&game, A, Zone::Hand, SYNTH_TIDE_BOUNCE);
        let bounce_cmd = build_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == bounce_ref),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: bear },
                }],
            }],
        );
        let mut foreign = bounce_cmd.clone();
        foreign.pilot = B;
        reject_unchanged_hash(&mut game, &foreign, ErrorCode::ForeignPilot);
        let mut bad_target = bounce_cmd.clone();
        bad_target.selection.choices[0].values = vec![ChoiceValue::Target {
            target: Target::Object { object: islands[0] },
        }];
        reject_unchanged_hash(&mut game, &bad_target, ErrorCode::InvalidSelection);
        game.submit(&bounce_cmd).unwrap();
        resolve_stack(&mut game);
        assert!(game.trusted_state().object(bear).is_err());
        assert_eq!(game.observe(Viewer::Spectator).unwrap().player(B).unwrap().hand_count, 1);

        // Step 2: Scry 1 holds checkpoint with secret sentinel visible only to A.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == islands[1]),
            Vec::new(),
        );
        let scry_ref = find_ref(&game, A, Zone::Hand, SYNTH_TIDE_SCRY);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == scry_ref),
            Vec::new(),
        );
        pass_round(&mut game, [A, B]);
        assert_privacy_sentinel(&game, Some(sentinel_lib), SYNTH_SENTINEL_NAME);

        let scry_cmd = build_matching(
            &game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "scry_top".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object {
                        object: sentinel_lib,
                    },
                }],
            }],
        );
        let mut empty_scry = scry_cmd.clone();
        empty_scry.selection.choices.clear();
        reject_unchanged_hash(&mut game, &empty_scry, ErrorCode::InvalidSelection);
        let mut foreign_scry = scry_cmd.clone();
        foreign_scry.pilot = B;
        reject_unchanged_hash(&mut game, &foreign_scry, ErrorCode::ForeignPilot);

        let mut reopened = assert_cold_reopen_equiv(&catalog, &game);
        game.submit(&scry_cmd).unwrap();
        reopened.submit(&scry_cmd).unwrap();
        assert_eq!(snapshot_sha256(&reopened), snapshot_sha256(&game));

        // Step 3: Draw moves sentinel privately into A's hand.
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Activate { source, .. } if *source == islands[2]),
            Vec::new(),
        );
        let draw_ref = find_ref(&game, A, Zone::Hand, SYNTH_TIDE_DRAW);
        submit_matching(
            &mut game,
            |action| matches!(action, Action::Cast { source, .. } if *source == draw_ref),
            Vec::new(),
        );
        resolve_stack(&mut game);
        let sentinel_hand = find_ref(&game, A, Zone::Hand, SYNTH_SENTINEL);
        assert_eq!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .visible_card(sentinel_hand)
                .and_then(|card| card.name.as_deref()),
            Some(SYNTH_SENTINEL_NAME)
        );
        assert_eq!(game.observe(Viewer::Spectator).unwrap().player(A).unwrap().library_count, 0);
        assert_privacy_sentinel(&game, Some(sentinel_hand), SYNTH_SENTINEL_NAME);
        let _ = assert_cold_reopen_equiv(&catalog, &game);
    }

    #[test]
    fn ponder_four_seat_driver_resume() {
        use _np_rules_native::game::artifacts::recipient::OptionalControlled;
        use _np_rules_native::game::artifacts::{LibraryInstruction, RecipientRef};
        use _np_rules_native::game::events as game_events;
        use _np_rules_native::game::rules_profile::RulesProfile;
        use _np_rules_native::game::wire::ErrorCode;
        use _np_rules_native::game::{
            Budget, DRIVER_SNAPSHOT_VERSION, DecisionEngine, Driver, DriverSnapshot, StepError,
            Stop,
        };

        const C: SeatId = SeatId(2);
        const D: SeatId = SeatId(3);
        const SYNTH_PONDER: &str = "62000000-0000-0000-0000-000000000022";
        const PONDER_PLAINS: &str = "62000000-0000-0000-0000-000000000023";
        const PONDER_FOREST: &str = "62000000-0000-0000-0000-000000000024";

        let order_top_op: Operation = serde_json::from_value(json!({
            "op": "library",
            "instruction": {
                "kind": "selection",
                "selection": {
                    "kind": "order_top",
                    "count": 3
                }
            }
        }))
        .expect("LibrarySelection::OrderTop operation");
        let ponder_def = instant_or_sorcery_def(
            SYNTH_PONDER,
            "Synthetic Ponder",
            CardType::Sorcery,
            ManaColor::Blue,
            Vec::new(),
            Vec::new(),
            vec![
                order_top_op,
                Operation::OptionalControlled {
                    optional: OptionalControlled {
                        actor: RecipientRef::Controller,
                        body: vec![Operation::Library {
                            instruction: LibraryInstruction::Shuffle,
                        }],
                    },
                },
                Operation::Draw { amount: 1 },
            ],
            None,
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![
            ponder_def,
            basic_land_def(ISLAND, "Island", ManaColor::Blue),
            basic_land_def(MOUNTAIN, "Mountain", ManaColor::Red),
            basic_land_def(PONDER_PLAINS, "Plains", ManaColor::White),
            basic_land_def(PONDER_FOREST, "Forest", ManaColor::Green),
        ]);
        let game = Game::from_checked_fixture(
            Arc::clone(&catalog),
            Fixture {
                game_id: "ponder-four-seat-driver-resume".into(),
                seed: 2026,
                first_player: A,
                config: GameConfig {
                    rules_profile: RulesProfile::for_catalog_schema(6),
                    ..GameConfig::default()
                },
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "C".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "D".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    fixture_card(PONDER_FOREST, A, Zone::Library),
                    fixture_card(MOUNTAIN, A, Zone::Library),
                    fixture_card(PONDER_PLAINS, A, Zone::Library),
                    fixture_card(ISLAND, A, Zone::Battlefield),
                    fixture_card(SYNTH_PONDER, A, Zone::Hand),
                ],
            },
        )
        .expect("4-seat Ponder V6 fixture");

        let ample = Budget { work_units: 4096 };
        let build_cmd = |driver: &Driver,
                         seat: SeatId,
                         predicate: &dyn Fn(&Action) -> bool,
                         choices: Vec<ChoiceInput>|
         -> Command {
            let decision = driver
                .observe(seat)
                .unwrap()
                .decision
                .expect("decision for active pilot");
            let offer = decision
                .offers
                .iter()
                .find(|offer| predicate(&offer.action))
                .unwrap_or_else(|| panic!("missing offer in {:?}", decision.offers));
            Command {
                pilot: seat,
                expected_revision: decision.revision,
                decision_id: decision.id,
                offer_id: offer.id,
                selection: Selection { choices },
            }
        };
        let choose_cmd = |driver: &Driver, seat: SeatId, slot: &str, values: Vec<ChoiceValue>| {
            build_cmd(
                driver,
                seat,
                &|action| *action == Action::Choose,
                vec![ChoiceInput {
                    slot: slot.into(),
                    values,
                }],
            )
        };
        let drive_to_settle = |driver: &mut Driver| -> Transition {
            let mut committed = None;
            for _ in 0..4096 {
                let progress = driver.advance(Budget { work_units: 1 }).unwrap();
                match progress.stop {
                    Stop::Exhausted { used } => {
                        assert_eq!(used, 1);
                        assert!(progress.committed.is_none());
                        assert!(driver.is_exhausted());
                    }
                    Stop::Decision { .. } | Stop::Terminal(_) => {
                        assert!(!driver.is_exhausted());
                        committed = progress.committed;
                        break;
                    }
                }
            }
            committed.expect("settling advance commits exactly once")
        };

        let mut driver = Driver::from_game(game);
        let forest = find_ref(driver.game(), A, Zone::Library, PONDER_FOREST);
        let mountain = find_ref(driver.game(), A, Zone::Library, MOUNTAIN);
        let plains = find_ref(driver.game(), A, Zone::Library, PONDER_PLAINS);
        let island = find_ref(driver.game(), A, Zone::Battlefield, ISLAND);
        let ponder = find_ref(driver.game(), A, Zone::Hand, SYNTH_PONDER);

        // Tap Island and cast Synthetic Ponder via Driver::apply_decision.
        let tap_cmd = build_cmd(
            &driver,
            A,
            &|action| matches!(action, Action::Activate { source, .. } if *source == island),
            Vec::new(),
        );
        driver
            .apply_decision(A, &tap_cmd, ample.clone())
            .expect("tap island");
        let cast_cmd = build_cmd(
            &driver,
            A,
            &|action| matches!(action, Action::Cast { source, .. } if *source == ponder),
            Vec::new(),
        );
        driver
            .apply_decision(A, &cast_cmd, ample.clone())
            .expect("cast synthetic ponder");

        // All 4 seats pass priority in turn order.
        for seat in [A, B, C, D] {
            let pass_cmd = build_cmd(&driver, seat, &|action| *action == Action::Pass, Vec::new());
            let progress = driver
                .apply_decision(seat, &pass_cmd, ample.clone())
                .expect("seat pass");
            assert!(progress.committed.is_some());
        }

        // At reorder decision: ONLY A sees the 3 private library cards and decision.
        let a_obs = driver.observe(A).unwrap();
        let a_decision = a_obs.decision.expect("A holds reorder decision");
        assert_eq!(a_decision.actor, A);
        let selection_slot = a_decision.offers[0]
            .choices
            .iter()
            .find(|slot| slot.id == "selection_cards")
            .expect("selection_cards slot");
        assert_eq!(selection_slot.options.len(), 3);
        for hidden in [forest, mountain, plains] {
            assert!(selection_slot.options.contains(&ChoiceValue::Target {
                target: Target::Object { object: hidden },
            }));
        }
        for seat in [B, C, D] {
            let obs = driver.observe(seat).unwrap();
            assert!(obs.decision.is_none());
            assert_eq!(obs.player(A).unwrap().library_count, 3);
            for hidden in [forest, mountain, plains] {
                assert!(obs.visible_card(hidden).is_none());
            }
        }
        let spec_obs = driver.game().observe(Viewer::Spectator).unwrap();
        assert!(spec_obs.decision.is_none());
        assert_eq!(spec_obs.player(A).unwrap().library_count, 3);
        for hidden in [forest, mountain, plains] {
            assert!(spec_obs.visible_card(hidden).is_none());
        }
        assert!(
            driver
                .game()
                .trusted_state()
                .cards()
                .all(|card| !(card.owner == A && card.zone == Zone::Hand))
        );

        // Idempotent advance at a stable decision boundary consumes zero work.
        let idle = driver.advance(ample.clone()).unwrap();
        assert_eq!(idle.used, 0);
        assert!(idle.committed.is_none());
        assert_eq!(
            idle.stop,
            Stop::Decision {
                actor: A,
                id: a_decision.id,
                revision: a_decision.revision,
            }
        );

        // Build reorder and rejection commands.
        let reorder_cmd = choose_cmd(
            &driver,
            A,
            "selection_cards",
            [mountain, plains, forest]
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        );
        let duplicate_cmd = choose_cmd(
            &driver,
            A,
            "selection_cards",
            [mountain, mountain, forest]
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        );

        // Reject foreign-seat reply and duplicate selection with unchanged state/RNG/journal/hash.
        let before_rev = driver.game().trusted_state().revision();
        let before_event = game_events::tail(driver.game().trusted_state());
        let before_driver_json = serde_json::to_vec(&driver.snapshot()).unwrap();
        let before_game_hash = snapshot_sha256(driver.game());

        match driver.apply_decision(B, &reorder_cmd, ample.clone()) {
            Err(StepError::Rejected(err)) => assert_eq!(err.code, ErrorCode::ForeignPilot),
            other => panic!("expected ForeignPilot rejection, got {other:?}"),
        }
        let mut wrong_pilot = reorder_cmd.clone();
        wrong_pilot.pilot = B;
        match driver.apply_decision(B, &wrong_pilot, ample.clone()) {
            Err(StepError::Rejected(err)) => assert_eq!(err.code, ErrorCode::ForeignPilot),
            other => panic!("expected ForeignPilot rejection, got {other:?}"),
        }
        match driver.apply_decision(A, &duplicate_cmd, ample.clone()) {
            Err(StepError::Rejected(err)) => assert_eq!(err.code, ErrorCode::InvalidSelection),
            other => panic!("expected InvalidSelection rejection, got {other:?}"),
        }
        assert_eq!(driver.game().trusted_state().revision(), before_rev);
        assert_eq!(game_events::tail(driver.game().trusted_state()), before_event);
        assert_eq!(snapshot_sha256(driver.game()), before_game_hash);
        assert_eq!(
            serde_json::to_vec(&driver.snapshot()).unwrap(),
            before_driver_json
        );

        // Save DriverSnapshot at reorder; verify version mismatch refusal.
        let reorder_save = driver.snapshot();
        assert_eq!(reorder_save.version, DRIVER_SNAPSHOT_VERSION);
        let mut bad_version = reorder_save.clone();
        bad_version.version = DRIVER_SNAPSHOT_VERSION + 1;
        assert!(Driver::restore(Arc::clone(&catalog), bad_version, None).is_err());

        // Restore into a fresh Driver and reorder to [Mountain, Plains, Forest] (no draw yet!).
        let reorder_bytes = serde_json::to_vec(&reorder_save).unwrap();
        let mut restored = Driver::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<DriverSnapshot>(&reorder_bytes).unwrap(),
            None,
        )
        .expect("restore at reorder decision");
        let after_reorder = restored
            .apply_decision(A, &reorder_cmd, ample.clone())
            .expect("reorder top 3");
        assert!(after_reorder.committed.is_some());
        assert!(
            restored
                .game()
                .trusted_state()
                .cards()
                .all(|card| !(card.owner == A && card.zone == Zone::Hand))
        );
        assert_eq!(
            restored.game().trusted_state().top_of_library(A),
            Some(mountain)
        );

        // Save at optional shuffle and fork independent children.
        let shuffle_save = restored.snapshot();
        let mut child_decline = restored.fork().expect("fork decline child");
        let mut child_shuffle = restored.fork().expect("fork shuffle child");
        let mut child_shuffle_replay =
            Driver::restore(Arc::clone(&catalog), shuffle_save, None).expect("restore shuffle");

        let decline_cmd = choose_cmd(
            &restored,
            A,
            "optional_effect",
            vec![ChoiceValue::Option {
                id: "decline".into(),
            }],
        );
        let apply_cmd = choose_cmd(
            &child_shuffle,
            A,
            "optional_effect",
            vec![ChoiceValue::Option { id: "apply".into() }],
        );

        let parent_draw = restored
            .apply_decision(A, &decline_cmd, ample.clone())
            .expect("parent decline shuffle")
            .committed
            .expect("parent commit");
        let child_draw = child_decline
            .apply_decision(A, &decline_cmd, ample.clone())
            .expect("child decline shuffle")
            .committed
            .expect("child commit");
        assert_eq!(
            parent_draw
                .events
                .iter()
                .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
                .count(),
            1
        );
        assert_eq!(
            child_draw
                .events
                .iter()
                .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
                .count(),
            1
        );
        assert_eq!(
            restored.game().trusted_state().card(mountain.id).unwrap().zone,
            Zone::Hand
        );
        assert_eq!(
            restored.game().trusted_state().top_of_library(A),
            Some(plains)
        );
        let ample_final_hash = snapshot_sha256(restored.game());
        assert_eq!(snapshot_sha256(child_decline.game()), ample_final_hash);

        // Accepting shuffle on both children produces identical RNG/shuffle outcome without mutating parent.
        let shuffle_tx_a = child_shuffle
            .apply_decision(A, &apply_cmd, ample.clone())
            .expect("child shuffle")
            .committed
            .expect("shuffle commit");
        let shuffle_tx_b = child_shuffle_replay
            .apply_decision(A, &apply_cmd, ample.clone())
            .expect("replay shuffle")
            .committed
            .expect("replay shuffle commit");
        for tx in [&shuffle_tx_a, &shuffle_tx_b] {
            assert_eq!(
                tx.events
                    .iter()
                    .filter(|event| matches!(event.kind, EventKind::LibraryShuffled { owner: A }))
                    .count(),
                1
            );
            assert_eq!(
                tx.events
                    .iter()
                    .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: A, .. }))
                    .count(),
                1
            );
        }
        assert_eq!(
            snapshot_sha256(child_shuffle.game()),
            snapshot_sha256(child_shuffle_replay.game())
        );
        assert_eq!(snapshot_sha256(restored.game()), ample_final_hash);

        // Repeat from reorder snapshot with Budget { work_units: 0 } then Budget { work_units: 1 } per advance.
        let mut stepped = Driver::restore(Arc::clone(&catalog), reorder_save, None)
            .expect("restore reorder for budgeted stepping");
        let pre_rev = stepped.game().trusted_state().revision();
        let zero = stepped
            .apply_decision(A, &reorder_cmd, Budget { work_units: 0 })
            .expect("stage reorder with zero budget");
        assert_eq!(zero.stop, Stop::Exhausted { used: 0 });
        assert_eq!(zero.used, 0);
        assert!(zero.committed.is_none());
        assert!(stepped.is_exhausted());

        // While exhausted: fresh offers suppressed, committed revision unchanged, new apply_decision rejected.
        let exhausted_obs = stepped.observe(A).unwrap();
        assert!(exhausted_obs.decision.is_none());
        assert!(exhausted_obs.decision_role.is_none());
        assert_eq!(exhausted_obs.revision, pre_rev);
        match stepped.apply_decision(A, &reorder_cmd, Budget { work_units: 1 }) {
            Err(StepError::Rejected(err)) => assert_eq!(err.code, ErrorCode::IllegalAction),
            other => panic!("expected IllegalAction while exhausted, got {other:?}"),
        }

        // Persist and restore mid-advance DriverSnapshot, then settle 1 work unit at a time.
        let mid_bytes = serde_json::to_vec(&stepped.snapshot()).unwrap();
        let mut stepped = Driver::restore(
            Arc::clone(&catalog),
            serde_json::from_slice::<DriverSnapshot>(&mid_bytes).unwrap(),
            None,
        )
        .expect("restore mid-advance DriverSnapshot");
        assert!(stepped.is_exhausted());
        let stepped_reorder = drive_to_settle(&mut stepped);
        assert_eq!(stepped_reorder.revision, after_reorder.committed.unwrap().revision);
        assert_eq!(
            stepped.game().trusted_state().top_of_library(A),
            Some(mountain)
        );

        let zero_decline = stepped
            .apply_decision(A, &decline_cmd, Budget { work_units: 0 })
            .expect("stage decline with zero budget");
        assert_eq!(zero_decline.stop, Stop::Exhausted { used: 0 });
        let stepped_draw = drive_to_settle(&mut stepped);
        assert_eq!(stepped_draw.revision, parent_draw.revision);
        assert_eq!(snapshot_sha256(stepped.game()), ample_final_hash);
    }
}
