#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _quorune_rules_native::game::events::{DamageTarget, Event, EventId, EventKind};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, ObjectRef, SeatId, Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Transition, Viewer,
};
use _quorune_rules_native::game::{Catalog, Game, Observation};
use serde_json::{Value, json};
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::sync::Arc;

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
        .position(|event| matches!(event.kind, EventKind::CardDrawn { seat: A }))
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
