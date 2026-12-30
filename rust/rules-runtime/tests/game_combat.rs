#![cfg(feature = "native-game")]

use _quorune_rules_native::game::combat::{CombatEvent, declaration_slot_id};
use _quorune_rules_native::game::events::{DamageTarget, EventKind, journal};
use _quorune_rules_native::game::scheduler::{Step, turn};
use _quorune_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult, ObjectRef, SeatId, Snapshot, Zone,
};
use _quorune_rules_native::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, Selection, Target,
};
use _quorune_rules_native::game::{Catalog, Game, Transition, Viewer};
use ring::digest::{SHA256, digest};
use serde_json::{Value, json};
use std::sync::Arc;

const A: SeatId = SeatId(0);
const B: SeatId = SeatId(1);
const C: SeatId = SeatId(2);
const D: SeatId = SeatId(3);
const BODY: &str = "40000000-0000-0000-0000-000000000001";
const REACH: &str = "40000000-0000-0000-0000-000000000002";
const FLIER: &str = "40000000-0000-0000-0000-000000000003";
const COMMANDER: &str = "40000000-0000-0000-0000-000000000004";
const HEAVY: &str = "40000000-0000-0000-0000-000000000005";
const KNIGHT: &str = "40000000-0000-0000-0000-000000000006";
const DOUBLE: &str = "40000000-0000-0000-0000-000000000007";
const LIGHT_COMMANDER: &str = "40000000-0000-0000-0000-000000000008";
const TOUGH: &str = "40000000-0000-0000-0000-000000000009";
const VENOM: &str = "40000000-0000-0000-0000-00000000000a";

fn creature(
    id: &str,
    name: &str,
    power: i32,
    toughness: i32,
    legendary: bool,
    keywords: &[&str],
) -> Value {
    let pin = "1".repeat(64);
    json!({
        "id": id,
        "name": name,
        "card_types": ["creature"],
        "legendary": legendary,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": power,
        "toughness": toughness,
        "keywords": keywords,
        "color_identity": [],
        "mana_cost": { "generic": 1, "colored": [0, 0, 0, 0, 0, 0] },
        "abilities": [{ "id": format!("{id}:spell"), "kind": { "kind": "spell" }, "targets": [], "instructions": [] }],
        "static_modifiers": [],
        "source": { "oracle_source_hash": pin, "rulings_source_hash": pin, "card_program_fingerprint": pin, "commander_legal": true }
    })
}

fn catalog() -> Arc<Catalog> {
    let pin = "1".repeat(64);
    let mut pack = json!({
        "schema_version": 1,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v54",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": pin,
            "oracle_source_sha256": pin,
            "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin,
            "capability_evidence_fingerprint": pin
        },
        "cards": [
            creature(BODY, "Ordinary body", 2, 2, false, &[]),
            creature(REACH, "Reach body", 1, 1, false, &["reach"]),
            creature(FLIER, "Evasive trampler", 4, 2, false, &["flying", "menace", "trample"]),
            creature(COMMANDER, "Large commander", 21, 2, true, &[]),
            creature(HEAVY, "Large ordinary creature", 21, 2, false, &[]),
            creature(KNIGHT, "First striker", 2, 1, false, &["first_strike"]),
            creature(DOUBLE, "Double striker", 1, 1, false, &["double_strike"]),
            creature(LIGHT_COMMANDER, "Ordinary commander", 2, 2, true, &[]),
            creature(TOUGH, "Indestructible blocker", 1, 4, false, &["indestructible"]),
            creature(VENOM, "Deathtouch attacker", 1, 2, false, &["deathtouch"])
        ],
        "decks": []
    });
    let payload = serde_json::to_vec(&pack).unwrap();
    let fingerprint: String = digest(&SHA256, &payload)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    pack["fingerprint"] = fingerprint.into();
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn battlefield(
    definition: &str,
    owner: SeatId,
    controller: SeatId,
    commander: bool,
) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller,
        zone: Zone::Battlefield,
        tapped: false,
        commander,
    }
}

fn fixture(catalog: Arc<Catalog>, life: &[i32], cards: Vec<FixtureCard>) -> Game {
    Game::from_checked_fixture(
        catalog,
        Fixture {
            game_id: "combat-fixture".into(),
            seed: 417,
            first_player: A,
            config: GameConfig::default(),
            players: life
                .iter()
                .enumerate()
                .map(|(index, life)| FixturePlayer {
                    label: format!("Seat {index}"),
                    life: *life,
                })
                .collect(),
            cards,
        },
    )
    .unwrap()
}

fn snapshot_bytes(game: &Game) -> Vec<u8> {
    serde_json::to_vec(&game.snapshot()).unwrap()
}
fn object(game: &Game, controller: SeatId, definition: &str) -> ObjectRef {
    game.snapshot()
        .state()
        .cards()
        .find(|card| card.definition == definition && card.controller == controller)
        .unwrap()
        .reference()
}

fn command(game: &Game, action: &Action) -> Command {
    let actor = game.decision_owner().expect("a live decision");
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| &offer.action == action)
        .unwrap_or_else(|| panic!("{action:?} missing from {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection::default(),
    }
}

fn advance_to_offer(game: &mut Game, action: &Action) {
    for _ in 0..32 {
        let actor = game.decision_owner().expect("an actor during combat");
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| &offer.action == action) {
            return;
        }
        let pass = command(game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    panic!("combat offer {action:?} did not arrive");
}

fn advance_to_damage(game: &mut Game) -> Transition {
    for _ in 0..16 {
        let pass = command(game, &Action::Pass);
        let transition = game.submit(&pass).unwrap();
        if turn(game.snapshot().state()).step == Step::CombatDamage
            || game.decision_owner().is_none()
        {
            return transition;
        }
    }
    panic!("combat damage step did not open");
}

fn advance_next_damage(game: &mut Game) -> Transition {
    for _ in 0..12 {
        let pass = command(game, &Action::Pass);
        let transition = game.submit(&pass).unwrap();
        if transition
            .events
            .iter()
            .any(|event| matches!(event.kind, EventKind::Damage { combat: true, .. }))
        {
            return transition;
        }
    }
    panic!("second combat damage step did not deal damage");
}

fn select_target(command: &mut Command, source: ObjectRef, target: Target) {
    command.selection.choices.push(ChoiceInput {
        slot: declaration_slot_id(source),
        values: vec![ChoiceValue::Target { target }],
    });
}

fn attack(game: &mut Game, assignments: &[(ObjectRef, SeatId)]) {
    advance_to_offer(game, &Action::DeclareAttackers);
    let mut command = command(game, &Action::DeclareAttackers);
    for &(source, seat) in assignments {
        select_target(&mut command, source, Target::Player { seat });
    }
    game.submit(&command).unwrap();
}

fn block(game: &mut Game, assignments: &[(ObjectRef, ObjectRef)]) {
    advance_to_offer(game, &Action::DeclareBlockers);
    let mut command = command(game, &Action::DeclareBlockers);
    for &(source, object) in assignments {
        select_target(&mut command, source, Target::Object { object });
    }
    game.submit(&command).unwrap();
}

#[test]
fn ordinary_combat_damage_is_simultaneous_and_grants_priority_after_both_deaths() {
    let mut game = fixture(
        catalog(),
        &[40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(BODY, B, B, false),
        ],
    );
    let (attacker, blocker) = (object(&game, A, BODY), object(&game, B, BODY));
    attack(&mut game, &[(attacker, B)]);
    assert!(game.snapshot().state().object(attacker).unwrap().tapped);
    block(&mut game, &[(blocker, attacker)]);
    let transition = advance_to_damage(&mut game);
    let damage_entries: Vec<_> = transition
        .events
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Damage {
                source,
                target: DamageTarget::Object(target),
                dealt: 2,
                combat: true,
                ..
            } => Some((source.object.unwrap(), target)),
            _ => None,
        })
        .collect();
    assert_eq!(damage_entries, [(attacker, blocker), (blocker, attacker)]);
    let state = game.snapshot();
    assert_eq!(
        state.state().card(attacker.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        state.state().card(blocker.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(game.decision_owner(), Some(A));
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
}

#[test]
fn flying_menace_and_trample_share_closed_legality_and_rollback() {
    let catalog = catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(FLIER, A, A, false),
            battlefield(BODY, B, B, false),
            battlefield(REACH, B, B, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let attacker = object(&game, A, FLIER);
    let ground = object(&game, B, BODY);
    let reach: Vec<_> = game
        .snapshot()
        .state()
        .cards()
        .filter(|card| card.definition == REACH)
        .map(|card| card.reference())
        .collect();
    attack(&mut game, &[(attacker, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    assert!(
        !decision.offers[0]
            .choices
            .iter()
            .any(|slot| slot.id == declaration_slot_id(ground))
    );
    let mut lone_block = command(&game, &Action::DeclareBlockers);
    select_target(
        &mut lone_block,
        reach[0],
        Target::Object { object: attacker },
    );
    let before = snapshot_bytes(&game);
    assert!(game.submit(&lone_block).is_err());
    assert_eq!(snapshot_bytes(&game), before);
    block(&mut game, &[(reach[0], attacker), (reach[1], attacker)]);
    advance_to_offer(&mut game, &Action::AssignCombatDamage);

    let mut tampered: Value = serde_json::to_value(game.snapshot()).unwrap();
    tampered["state"]["combat"]["damage"]["assignments"] = json!([{
        "source": attacker,
        "target": DamageTarget::Player(B),
        "amount": 4
    }]);
    let forged: Snapshot = serde_json::from_value(tampered).unwrap();
    assert!(
        Game::restore(catalog, forged).is_err(),
        "unannounced damage survived restore"
    );

    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let slots = &decision.offers[0].choices;
    let mut assignment = command(&game, &Action::AssignCombatDamage);
    let player_slot = slots
        .iter()
        .find(|slot| slot.id.contains(":player:"))
        .unwrap();
    assignment.selection.choices.push(ChoiceInput {
        slot: player_slot.id.clone(),
        values: vec![ChoiceValue::Number { value: 4 }],
    });
    let before = snapshot_bytes(&game);
    assert!(game.submit(&assignment).is_err());
    assert_eq!(snapshot_bytes(&game), before);

    assignment.selection.choices = slots
        .iter()
        .map(|slot| ChoiceInput {
            slot: slot.id.clone(),
            values: vec![ChoiceValue::Number {
                value: if slot.id == player_slot.id { 2 } else { 1 },
            }],
        })
        .collect();
    let transition = game.submit(&assignment).unwrap();
    assert!(transition.events.iter().any(|event| matches!(
        event.kind,
        EventKind::Damage {
            target: DamageTarget::Player(B),
            dealt: 2,
            combat: true,
            ..
        }
    )));
    let snapshot = game.snapshot();
    assert_eq!(snapshot.state().player(B).unwrap().life, 38);
    assert_eq!(
        snapshot.state().card(attacker.id).unwrap().zone,
        Zone::Graveyard
    );
    for blocker in reach {
        assert_eq!(
            snapshot.state().card(blocker.id).unwrap().zone,
            Zone::Graveyard
        );
    }
}

#[test]
fn four_player_commander_damage_eliminates_by_physical_designation() {
    let mut game = fixture(
        catalog(),
        &[40, 40, 40, 10],
        vec![
            battlefield(COMMANDER, A, A, true),
            battlefield(HEAVY, A, A, false),
            battlefield(BODY, A, A, false),
            battlefield(LIGHT_COMMANDER, D, D, true),
            battlefield(REACH, B, C, false),
            battlefield(TOUGH, A, B, false),
        ],
    );
    let commander = object(&game, A, COMMANDER);
    let ordinary = object(&game, A, HEAVY);
    let body = object(&game, A, BODY);
    let borrowed = object(&game, C, REACH);
    let returned = object(&game, B, TOUGH);
    let physical = game
        .snapshot()
        .state()
        .object(commander)
        .unwrap()
        .commander
        .unwrap();
    attack(&mut game, &[(commander, B), (ordinary, C), (body, D)]);
    for expected_actor in [B, C, D] {
        advance_to_offer(&mut game, &Action::DeclareBlockers);
        assert_eq!(game.decision_owner(), Some(expected_actor));
        block(&mut game, &[]);
    }
    advance_to_damage(&mut game);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(B).unwrap().life, 19);
    assert_eq!(
        state.player(B).unwrap().commander_damage.get(&physical),
        Some(&21)
    );
    assert!(!state.player(B).unwrap().in_game);
    assert_eq!(state.player(C).unwrap().life, 19);
    assert!(state.player(C).unwrap().commander_damage.is_empty());
    assert_eq!(state.player(D).unwrap().life, 8);
    assert!(state.player(D).unwrap().commander_damage.is_empty());
    assert_eq!(state.card(borrowed.id).unwrap().zone, Zone::Outside);
    assert_eq!(state.card(returned.id).unwrap().controller, A);
    assert!(state.result().is_none());
    assert_eq!(game.decision_owner(), Some(A));
}

#[test]
fn first_strike_commander_choice_resumes_then_ordinary_damage_replays_once() {
    let catalog = catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 10],
        vec![
            battlefield(LIGHT_COMMANDER, A, A, true),
            battlefield(DOUBLE, A, A, false),
            battlefield(BODY, A, A, false),
            battlefield(KNIGHT, B, B, false),
        ],
    );
    let (commander, double, body, knight) = (
        object(&game, A, LIGHT_COMMANDER),
        object(&game, A, DOUBLE),
        object(&game, A, BODY),
        object(&game, B, KNIGHT),
    );
    attack(&mut game, &[(commander, B), (double, B), (body, B)]);
    block(&mut game, &[(knight, commander)]);
    advance_to_damage(&mut game);
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 9);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::CommanderZone { .. }))
        .unwrap();
    let mut remain = command(&game, &offer.action);
    remain.selection.choices.push(ChoiceInput {
        slot: offer.choices[0].id.clone(),
        values: vec![ChoiceValue::Option {
            id: "remain".into(),
        }],
    });
    let checkpoint: Snapshot =
        serde_json::from_slice(&serde_json::to_vec(&game.snapshot()).unwrap()).unwrap();
    let mut replay = Game::restore(catalog, checkpoint).unwrap();
    game.submit(&remain).unwrap();
    replay.submit(&remain).unwrap();
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&replay));
    assert_eq!(
        game.snapshot().state().card(commander.id).unwrap().zone,
        Zone::Graveyard
    );
    advance_next_damage(&mut game);
    advance_next_damage(&mut replay);
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&replay));
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 6);
}

#[test]
fn indestructible_creature_keeps_marked_damage_and_consumes_the_deathtouch_check() {
    let mut game = fixture(
        catalog(),
        &[40, 40],
        vec![
            battlefield(VENOM, A, A, false),
            battlefield(TOUGH, B, B, false),
        ],
    );
    let attacker = object(&game, A, VENOM);
    let blocker = object(&game, B, TOUGH);
    attack(&mut game, &[(attacker, B)]);
    block(&mut game, &[(blocker, attacker)]);
    advance_to_damage(&mut game);
    let snapshot = game.snapshot();
    let card = snapshot.state().object(blocker).unwrap();
    assert_eq!(card.zone, Zone::Battlefield);
    assert_eq!(card.marked_damage, 1);
    assert!(!card.deathtouch_damage);
}

#[test]
fn unblocked_lethal_damage_closes_the_duel_through_normal_priority() {
    let mut game = fixture(catalog(), &[40, 2], vec![battlefield(BODY, A, A, false)]);
    let attacker = object(&game, A, BODY);
    attack(&mut game, &[(attacker, B)]);
    advance_to_damage(&mut game);
    let snapshot = game.snapshot();
    assert_eq!(snapshot.state().result(), Some(GameResult::Winner(A)));
    assert!(journal(snapshot.state()).iter().any(|event| matches!(
        event.kind,
        EventKind::Combat(CombatEvent::BlockersDeclared {
            player: B,
            automatic: true,
            ..
        })
    )));
    assert!(game.decision_owner().is_none());
}
