#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{CapabilityProfile, CardType, Keyword, ManaColor};
use _quorune_rules_native::game::events::{DamageTarget, Event, EventId, EventKind};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, GameFormat, ObjectKind, ObjectRef, SeatId,
    Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, PaymentQuoteRequest, Selection, Target,
    Transition, Viewer,
};
use _quorune_rules_native::game::{Catalog, Game, Observation};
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
