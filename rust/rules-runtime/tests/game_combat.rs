#![cfg(feature = "native-game")]

use _quorune_rules_native::game::combat::{
    AttackRecipient, CombatEvent, attack_recipient_for_declaration, declaration_slot_id,
    public_damage_step,
};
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
use std::collections::BTreeSet;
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
fn fight_gathers_both_participants_before_damage_and_combines_a_self_fight() {
    use _quorune_rules_native::game::combat::creature_damage::{
        CreatureDamageMode, prepare_creature_damage,
    };

    let catalog = catalog();
    let game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(VENOM, B, B, false),
        ],
    );
    let first = object(&game, A, BODY);
    let second = object(&game, B, VENOM);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    let fight = |first, second| {
        prepare_creature_damage(state, &catalog, first, second, CreatureDamageMode::Fight).unwrap()
    };
    let proposals = fight(Some(first), Some(second));
    assert_eq!(
        proposals
            .iter()
            .map(|hit| (hit.source.object, hit.target, hit.amount, hit.combat))
            .collect::<Vec<_>>(),
        vec![
            (Some(first), DamageTarget::Object(second), 2, false),
            (Some(second), DamageTarget::Object(first), 1, false),
        ]
    );
    let self_fight = fight(Some(first), Some(first));
    assert_eq!(self_fight.len(), 1);
    assert_eq!(self_fight[0].source.object, Some(first));
    assert_eq!(self_fight[0].target, DamageTarget::Object(first));
    assert_eq!(self_fight[0].amount, 4);
    assert!(fight(Some(first), None).is_empty());
    assert_eq!(state.object(first).unwrap().marked_damage, 0);
    assert_eq!(state.object(second).unwrap().marked_damage, 0);
}

#[test]
fn saved_combat_rejects_an_unattested_current_defender() {
    let catalog = catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40, 40],
        vec![battlefield(BODY, A, A, false)],
    );
    let attacker = object(&game, A, BODY);
    attack(&mut game, &[(attacker, B)]);
    let snapshot = game.snapshot();
    assert!(Game::restore(Arc::clone(&catalog), snapshot.clone()).is_ok());
    let mut encoded = serde_json::to_value(snapshot).unwrap();
    encoded["state"]["combat"]["attacks"][0]["assignment"]["defender"] = json!(C);
    let invalid: Snapshot = serde_json::from_value(encoded).unwrap();
    assert!(Game::restore(catalog, invalid).is_err());
}

#[test]
fn ordinary_combat_damage_is_simultaneous_and_grants_priority_after_both_deaths() {
    let catalog = catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(BODY, B, B, false),
        ],
    );
    let (attacker, blocker) = (object(&game, A, BODY), object(&game, B, BODY));
    attack(&mut game, &[(attacker, B)]);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert!(state.object(attacker).unwrap().tapped);
    let declarations: Vec<_> = journal(state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared { declaration, .. }) => {
                Some((event.id, declaration))
            }
            _ => None,
        })
        .collect();
    assert_eq!(declarations.len(), 1);
    let (declaration_id, facts) = declarations[0];
    let facts = facts
        .as_ref()
        .expect("V1 artifacts normalize to the current declaration runtime");
    assert_eq!(facts.members.len(), 1);
    let member = &facts.members[0];
    assert_eq!(member.facts.reference, attacker);
    assert_eq!(member.facts.power, Some(2));
    assert_eq!(member.recipient, AttackRecipient::Player(B));
    assert_eq!(
        attack_recipient_for_declaration(state, declaration_id, attacker).unwrap(),
        Some(member.recipient)
    );
    let mut forged: Value = serde_json::to_value(snapshot).unwrap();
    forged["state"]["combat"]["declaration"] = Value::Null;
    let restored: Snapshot = serde_json::from_value(forged).unwrap();
    assert!(Game::restore(catalog, restored).is_err());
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
    assert_eq!(public_damage_step(game.snapshot().state()), (0, false));
    attack(&mut game, &[(commander, B), (double, B), (body, B)]);
    block(&mut game, &[(knight, commander)]);
    advance_to_damage(&mut game);
    assert_eq!(public_damage_step(game.snapshot().state()), (1, true));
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
    assert_eq!(public_damage_step(game.snapshot().state()), (2, false));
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

fn real_combat_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("set the audited M2 combat pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn named_definition(catalog: &Catalog, name: &str) -> String {
    catalog
        .cards()
        .find(|definition| definition.name == name)
        .unwrap_or_else(|| panic!("{name} is absent from the audited combat pack"))
        .id
        .clone()
}

fn command_matching(
    game: &Game,
    matches_action: impl Fn(&Action) -> bool,
    choices: Vec<ChoiceInput>,
) -> Command {
    let actor = game.decision_owner().unwrap();
    let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches_action(&offer.action))
        .unwrap_or_else(|| panic!("missing command in {:?}", decision.offers));
    Command {
        pilot: actor,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection: Selection { choices },
    }
}

#[test]
#[ignore = "requires the audited native V2 mechanic roster"]
fn real_goreclaw_and_nighthawk_trample_damage_preserves_offsetting_life_events() {
    let catalog = real_combat_catalog();
    let goreclaw = named_definition(&catalog, "Goreclaw, Terror of Qal Sisma");
    let nighthawk = named_definition(&catalog, "Vampire Nighthawk");
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(&goreclaw, A, A, false),
            battlefield(&nighthawk, B, B, false),
        ],
    );
    let (attacker, blocker) = (object(&game, A, &goreclaw), object(&game, B, &nighthawk));
    attack(&mut game, &[(attacker, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let checkpoint = game.snapshot();
    let facts = _quorune_rules_native::game::layers::current_characteristics(
        checkpoint.state(),
        &catalog,
        attacker,
    )
    .unwrap()
    .unwrap();
    assert_eq!((facts.power, facts.toughness), (Some(5), Some(4)));
    assert!(
        facts
            .keywords
            .contains(&_quorune_rules_native::game::artifacts::Keyword::Trample)
    );
    block(&mut game, &[(blocker, attacker)]);
    advance_to_offer(&mut game, &Action::AssignCombatDamage);
    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let assignments = decision.offers[0]
        .choices
        .iter()
        .map(|slot| ChoiceInput {
            slot: slot.id.clone(),
            values: vec![ChoiceValue::Number {
                value: if slot.id.contains(":player:") { 2 } else { 3 },
            }],
        })
        .collect();
    let submit = command_matching(
        &game,
        |action| *action == Action::AssignCombatDamage,
        assignments,
    );
    let transition = game.submit(&submit).unwrap();
    let snapshot = game.snapshot();
    assert_eq!(
        snapshot.state().player(B).unwrap().life,
        40,
        "incoming damage and lifelink offset"
    );
    assert!(transition.events.iter().any(|event| matches!(
        event.kind, EventKind::LifeGained { seat: B, amount: 2, source: Some(source) }
        if source.object == Some(blocker)
    )));
    assert!(transition.events.iter().any(|event| matches!(
        event.kind, EventKind::LifeLost { seat: B, amount: 2, source }
        if source.object == Some(attacker)
    )));
    assert_eq!(
        snapshot.state().card(attacker.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(
        snapshot.state().card(blocker.id).unwrap().zone,
        Zone::Graveyard
    );
}

#[test]
#[ignore = "requires the audited native V2 mechanic roster"]
fn real_raid_keeps_distinct_attackers_and_uses_departed_incarnation_recipient() {
    let catalog = real_combat_catalog();
    let nighthawk = named_definition(&catalog, "Vampire Nighthawk");
    let raid = named_definition(&catalog, "Raid Bombardment");
    let unsummon = named_definition(&catalog, "Unsummon");
    let island = named_definition(&catalog, "Island");
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40, 40, 40],
        vec![
            battlefield(&nighthawk, A, A, false),
            battlefield(&nighthawk, A, A, false),
            battlefield(&raid, A, A, false),
            battlefield(&island, B, B, false),
            battlefield(&nighthawk, C, C, false),
            FixtureCard {
                definition: unsummon.clone(),
                owner: B,
                controller: B,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            },
        ],
    );
    let original = game.snapshot();
    let attackers: Vec<_> = original
        .state()
        .cards()
        .filter(|card| card.definition == nighthawk && card.controller == A)
        .map(|card| card.reference())
        .collect();
    let [bounced, stays] = *attackers.as_slice() else {
        panic!("expected two distinct attackers");
    };
    let raid_ref = object(&game, A, &raid);
    let blocker = object(&game, C, &nighthawk);
    attack(&mut game, &[(bounced, B), (stays, C)]);
    let declaration_snapshot = game.snapshot();
    let state = declaration_snapshot.state();
    let declarations: Vec<_> = journal(state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared {
                declaration: Some(declaration),
                ..
            }) => Some((event.id, declaration)),
            _ => None,
        })
        .collect();
    assert_eq!(declarations.len(), 1);
    let (id, declaration) = declarations[0];
    assert_eq!(declaration.members.len(), 2);
    for (attacker, recipient) in [(bounced, B), (stays, C)] {
        let member = declaration
            .members
            .iter()
            .find(|member| member.facts.reference == attacker)
            .unwrap();
        assert_eq!(member.facts.power, Some(2));
        assert_eq!(member.recipient, AttackRecipient::Player(recipient));
        assert_eq!(
            attack_recipient_for_declaration(state, id, attacker).unwrap(),
            Some(member.recipient)
        );
    }
    assert_eq!(
        attack_recipient_for_declaration(
            state,
            _quorune_rules_native::game::events::EventId(0),
            bounced
        )
        .unwrap(),
        None
    );
    let mut forged: Value = serde_json::to_value(declaration_snapshot).unwrap();
    forged["state"]["combat"]["declaration"] = Value::Null;
    let invalid: Snapshot = serde_json::from_value(forged).unwrap();
    assert!(Game::restore(Arc::clone(&catalog), invalid).is_err());
    let ordering = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let slot = ordering.offers[0]
        .choices
        .iter()
        .find(|slot| slot.id == "trigger_order")
        .expect("different Raid recipients require a trigger-order choice");
    assert_eq!(slot.options.len(), 2);
    let order = command_matching(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: slot.id.clone(),
            values: slot.options.clone(),
        }],
    );
    game.submit(&order).unwrap();
    let pass = command(&game, &Action::Pass);
    game.submit(&pass).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let mana_source = object(&game, B, &island);
    let mana = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == mana_source),
        vec![],
    );
    game.submit(&mana).unwrap();

    let spell = object(&game, B, &unsummon);
    let bounce = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == spell),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object: bounced },
            }],
        }],
    );
    game.submit(&bounce).unwrap();
    for _ in 0..8 {
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
        if game.snapshot().state().card(bounced.id).unwrap().zone == Zone::Hand {
            break;
        }
    }
    assert_eq!(
        game.snapshot().state().card(bounced.id).unwrap().zone,
        Zone::Hand
    );
    let checkpoint: Snapshot = serde_json::from_slice(&snapshot_bytes(&game)).unwrap();
    let mut restored = Game::restore(catalog, checkpoint).unwrap();
    for _ in 0..12 {
        if _quorune_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
            break;
        }
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
        restored.submit(&pass).unwrap();
    }
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&restored));
    let snapshot = game.snapshot();
    let state = snapshot.state();
    let raided: Vec<_> = journal(state)
        .iter()
        .filter_map(|event| match event.kind {
            EventKind::Damage {
                source,
                target: DamageTarget::Player(seat),
                dealt: 1,
                combat: false,
                ..
            } if source.object == Some(raid_ref) => Some(seat),
            _ => None,
        })
        .collect();
    assert_eq!(raided.len(), 2);
    assert!(raided.contains(&B) && raided.contains(&C));
    assert_eq!(state.player(B).unwrap().life, 39);
    assert_eq!(state.player(C).unwrap().life, 39);
    assert_eq!(state.player(D).unwrap().life, 40);
    assert_eq!(
        state
            .combat()
            .attacks()
            .map(|attack| attack.attacker)
            .collect::<Vec<_>>(),
        [stays]
    );

    use _quorune_rules_native::game::combat::{
        blocker_cursor, current_attackers, declared_attacked_players, defenders,
        defending_players, last_declared_attacks,
    };

    assert_eq!(defending_players(state), [B, C, D]);
    assert_eq!(defenders(state), [C]);
    assert_eq!(current_attackers(state).collect::<Vec<_>>(), [stays]);
    assert_eq!(declared_attacked_players(state), Some(BTreeSet::from([B, C])));
    let initial = last_declared_attacks(state).unwrap();
    assert!(initial.iter().any(|attack| attack.attacker == bounced && attack.defender == B));
    assert!(initial.iter().any(|attack| attack.attacker == stays && attack.defender == C));
    assert_eq!(blocker_cursor(state), 0);

    advance_to_offer(&mut game, &Action::DeclareBlockers);
    advance_to_offer(&mut restored, &Action::DeclareBlockers);
    let decision = game.observe(Viewer::Seat(C)).unwrap().decision.unwrap();
    assert_eq!(game.decision_owner(), Some(C));
    let slot = decision.offers[0]
        .choices
        .iter()
        .find(|slot| slot.id == declaration_slot_id(blocker))
        .unwrap();
    assert_eq!(
        slot.options,
        [ChoiceValue::Target {
            target: Target::Object { object: stays }
        }]
    );
    block(&mut game, &[(blocker, stays)]);
    block(&mut restored, &[(blocker, stays)]);
    let after = game.snapshot();
    assert_eq!(blocker_cursor(after.state()), 1);
    assert!(after.state().combat().is_blocking(blocker));
    assert!(after.state().combat().is_attacking(stays));
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&restored));
}

#[test]
#[ignore = "requires the audited native V2 mechanic roster"]
fn raid_pins_the_attacked_player_when_a_borrowed_attackers_owner_leaves() {
    let catalog = real_combat_catalog();
    let nighthawk = named_definition(&catalog, "Vampire Nighthawk");
    let raid = named_definition(&catalog, "Raid Bombardment");
    let bolt = named_definition(&catalog, "Lightning Bolt");
    let mountain = named_definition(&catalog, "Mountain");
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 3, 40, 40],
        vec![
            battlefield(&nighthawk, B, A, false),
            battlefield(&raid, A, A, false),
            battlefield(&mountain, A, A, false),
            FixtureCard {
                definition: bolt.clone(),
                owner: A,
                controller: A,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            },
        ],
    );
    let borrowed = object(&game, A, &nighthawk);
    let bombardment = object(&game, A, &raid);
    attack(&mut game, &[(borrowed, C)]);
    assert_eq!(game.decision_owner(), Some(A));
    let spell = object(&game, A, &bolt);
    let red_land = object(&game, A, &mountain);
    let mana = command_matching(
        &game,
        |action| {
            matches!(action, Action::Activate { source, .. }
        if *source == red_land)
        },
        vec![],
    );
    game.submit(&mana).unwrap();
    let eliminate_owner = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == spell),
        vec![ChoiceInput {
            slot: "target_0".into(),
            values: vec![ChoiceValue::Target {
                target: Target::Player { seat: B },
            }],
        }],
    );
    game.submit(&eliminate_owner).unwrap();
    for _ in 0..8 {
        if !game.snapshot().state().player(B).unwrap().in_game {
            break;
        }
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    let snapshot = game.snapshot();
    assert!(!snapshot.state().player(B).unwrap().in_game);
    assert_eq!(
        snapshot.state().card(borrowed.id).unwrap().zone,
        Zone::Outside
    );
    assert!(snapshot.state().combat().attacks().next().is_none());
    let events = journal(snapshot.state());
    let eliminated = events
        .iter()
        .find(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(
                    _quorune_rules_native::game::scheduler::SchedulerEvent::PlayerEliminated {
                        seat: B,
                    }
                )
            )
        })
        .unwrap()
        .id;
    let exits: Vec<_> = events
        .iter()
        .filter(|row| {
            matches!(
                row.kind,
                EventKind::ZoneChanged {
                    from: Some(source),
                    origin: Zone::Battlefield,
                    to: None,
                    destination: Zone::Outside,
                    ..
                } if source == borrowed
            )
        })
        .collect();
    assert_eq!(exits.len(), 1);
    assert_eq!(exits[0].cause, Some(eliminated));
    let mut restored = Game::restore(
        catalog,
        serde_json::from_slice::<Snapshot>(&snapshot_bytes(&game)).unwrap(),
    )
    .unwrap();
    for _ in 0..12 {
        if _quorune_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
            break;
        }
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
        restored.submit(&pass).unwrap();
    }
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&restored));
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(C).unwrap().life, 39);
    assert_eq!(state.player(D).unwrap().life, 40);
    assert_eq!(
        journal(state)
            .iter()
            .filter(|row| matches!(
                row.kind, EventKind::Damage {
                    source, target: DamageTarget::Player(C), dealt: 1, combat: false, ..
                } if source.object == Some(bombardment)
            ))
            .count(),
        1
    );
}

#[test]
#[ignore = "requires the audited V4 Bite Down witness"]
fn bite_down_commits_one_sided_noncombat_damage_and_nothing_if_a_member_becomes_illegal() {
    let catalog = v4_combat_catalog();
    let bite = named_definition(&catalog, "Bite Down");
    let striker = named_definition(&catalog, "Vampire Nighthawk");
    let recipient = named_definition(&catalog, "Grizzly Bears");
    let forest = named_definition(&catalog, "Forest");
    let plains = named_definition(&catalog, "Plains");
    let skill = named_definition(&catalog, "Blacksmith's Skill");
    let in_hand = |definition: &str, owner| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone: Zone::Hand,
        tapped: false,
        commander: false,
    };
    for give_hexproof in [false, true] {
        let mut game = fixture(
            Arc::clone(&catalog),
            &[40, 40],
            vec![
                battlefield(&striker, A, A, false),
                battlefield(&recipient, B, B, false),
                battlefield(&forest, A, A, false),
                battlefield(&forest, A, A, false),
                battlefield(&plains, B, B, false),
                in_hand(&bite, A),
                in_hand(&skill, B),
            ],
        );
        let dealer = object(&game, A, &striker);
        let victim = object(&game, B, &recipient);
        let bite_card = object(&game, A, &bite);
        let forests: Vec<_> = game
            .snapshot()
            .state()
            .cards()
            .filter(|card| card.definition == forest && card.controller == A)
            .map(|card| card.reference())
            .collect();
        assert_eq!(forests.len(), 2);
        for land in forests {
            let mana = command_matching(
                &game,
                |action| {
                    matches!(
                        action, Action::Activate { source, .. } if *source == land
                    )
                },
                vec![],
            );
            game.submit(&mana).unwrap();
        }
        let intended = |slot: &str, object| ChoiceInput {
            slot: slot.into(),
            values: vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        };
        let cast_bite = command_matching(
            &game,
            |action| {
                matches!(
                    action, Action::Cast { source, .. } if *source == bite_card
                )
            },
            vec![intended("target_0", dealer), intended("target_1", victim)],
        );
        game.submit(&cast_bite).unwrap();
        let bite_stack = _quorune_rules_native::game::scheduler::stack(game.snapshot().state())
            .last()
            .unwrap()
            .id;
        if give_hexproof {
            let offer = command(&game, &Action::Pass);
            game.submit(&offer).unwrap();
            assert_eq!(game.decision_owner(), Some(B));
            let land = object(&game, B, &plains);
            let mana = command_matching(
                &game,
                |action| {
                    matches!(
                        action, Action::Activate { source, .. } if *source == land
                    )
                },
                vec![],
            );
            game.submit(&mana).unwrap();
            let response = object(&game, B, &skill);
            let cast = command_matching(
                &game,
                |action| {
                    matches!(
                        action, Action::Cast { source, .. } if *source == response
                    )
                },
                vec![intended("target_0", victim)],
            );
            game.submit(&cast).unwrap();
        }
        for _ in 0..12 {
            if _quorune_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
                break;
            }
            let offer = command(&game, &Action::Pass);
            game.submit(&offer).unwrap();
        }
        let snapshot = game.snapshot();
        let state = snapshot.state();
        assert!(_quorune_rules_native::game::scheduler::stack(state).is_empty());
        assert!(
            journal(state).iter().any(|event| matches!(
                event.kind,
                EventKind::Scheduler(
                    _quorune_rules_native::game::scheduler::SchedulerEvent::StackResolved { stack }
                ) if stack == bite_stack
            )),
            "one remaining legal target keeps the spell resolving"
        );
        assert_eq!(
            state.object(dealer).unwrap().marked_damage,
            0,
            "bite does not make the recipient strike back"
        );
        assert_eq!(
            state.player(A).unwrap().life,
            if give_hexproof { 40 } else { 42 }
        );
        assert_eq!(
            state.card(victim.id).unwrap().zone,
            if give_hexproof {
                Zone::Battlefield
            } else {
                Zone::Graveyard
            }
        );
        assert_eq!(journal(state).iter().filter(|event| matches!(
            event.kind, EventKind::Damage { source, target: DamageTarget::Object(to), dealt: 2, combat: false, .. }
            if source.object == Some(dealer) && to == victim
        )).count(), usize::from(!give_hexproof));
    }
}

#[test]
#[ignore = "requires the audited V4 Spirit Mantle protection witness"]
fn spirit_mantle_restricts_blocks_and_prevents_combat_damage_to_a_blocker() {
    let catalog = v4_combat_catalog();
    let mantle = named_definition(&catalog, "Spirit Mantle");
    let nighthawk = named_definition(&catalog, "Vampire Nighthawk");
    let plains = named_definition(&catalog, "Plains");
    for enchanted_attacks in [true, false] {
        let mut game = fixture(
            Arc::clone(&catalog),
            &[40, 40],
            vec![
                battlefield(&nighthawk, A, A, false),
                battlefield(&nighthawk, B, B, false),
                battlefield(&plains, A, A, false),
                battlefield(&plains, A, A, false),
                FixtureCard {
                    definition: plains.clone(),
                    owner: B,
                    controller: B,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: mantle.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let enchanted = object(&game, A, &nighthawk);
        let opponent = object(&game, B, &nighthawk);
        let aura = object(&game, A, &mantle);
        let lands: Vec<_> = game
            .snapshot()
            .state()
            .cards()
            .filter(|card| card.definition == plains && card.controller == A)
            .map(|card| card.reference())
            .collect();
        for land in lands {
            let mana = command_matching(
                &game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                vec![],
            );
            game.submit(&mana).unwrap();
        }
        let cast = command_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == aura),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object: enchanted },
                }],
            }],
        );
        game.submit(&cast).unwrap();

        let destination = if enchanted_attacks {
            attack(&mut game, &[(enchanted, B)]);
            DamageTarget::Player(B)
        } else {
            attack(&mut game, &[]);
            attack(&mut game, &[(opponent, A)]);
            block(&mut game, &[(enchanted, opponent)]);
            DamageTarget::Object(opponent)
        };
        let entry = advance_to_damage(&mut game);
        let snapshot = game.snapshot();
        let state = snapshot.state();
        assert!(entry.events.iter().any(|event| matches!(
            event.kind,
            EventKind::Damage { source, target, dealt: 3, combat: true, .. }
                if source.object == Some(enchanted) && target == destination
        )));
        assert_eq!(state.player(A).unwrap().life, 43);
        assert_eq!(
            state.player(B).unwrap().life,
            if enchanted_attacks { 37 } else { 40 }
        );
        assert_eq!(
            state.card(opponent.id).unwrap().zone,
            if enchanted_attacks {
                Zone::Battlefield
            } else {
                Zone::Graveyard
            }
        );
        let protected = state.object(enchanted).unwrap();
        assert_eq!(protected.zone, Zone::Battlefield);
        assert_eq!(protected.marked_damage, 0);
        assert!(!protected.deathtouch_damage);
    }
}

fn v4_combat_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V4")
        .expect("set the wider audited V4 combat witness pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires the audited wider V4 blocker restriction witness"]
fn steel_leaf_uses_current_blocker_power_and_preserves_other_legal_choices() {
    let catalog = v4_combat_catalog();
    let champion = named_definition(&catalog, "Steel Leaf Champion");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let goreclaw = named_definition(&catalog, "Goreclaw, Terror of Qal Sisma");
    let forest = named_definition(&catalog, "Forest");
    let veil = named_definition(&catalog, "Snakeskin Veil");
    for increase_power in [false, true] {
        let mut game = fixture(
            Arc::clone(&catalog),
            &[40, 40],
            vec![
                battlefield(&champion, A, A, false),
                battlefield(&bear, B, B, false),
                battlefield(&goreclaw, B, B, false),
                battlefield(&forest, B, B, false),
                FixtureCard {
                    definition: veil.clone(),
                    owner: B,
                    controller: B,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let champion = object(&game, A, &champion);
        let bear = object(&game, B, &bear);
        let goreclaw = object(&game, B, &goreclaw);
        attack(&mut game, &[(champion, B)]);
        if increase_power {
            let pass = command(&game, &Action::Pass);
            game.submit(&pass).unwrap();
            assert_eq!(game.decision_owner(), Some(B));
            let forest = object(&game, B, &forest);
            let veil = object(&game, B, &veil);
            let mana = command_matching(
                &game,
                |action| matches!(action, Action::Activate { source, .. } if *source == forest),
                vec![],
            );
            game.submit(&mana).unwrap();
            let cast = command_matching(
                &game,
                |action| matches!(action, Action::Cast { source, .. } if *source == veil),
                vec![ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Object { object: bear },
                    }],
                }],
            );
            game.submit(&cast).unwrap();
        }
        advance_to_offer(&mut game, &Action::DeclareBlockers);
        let decision = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
        let choice = decision
            .offers
            .iter()
            .find(|offer| offer.action == Action::DeclareBlockers)
            .unwrap();
        let is_offered = |source| {
            choice.choices.iter().any(|slot| {
                slot.id == declaration_slot_id(source)
                    && slot.accepts(&ChoiceValue::Target {
                        target: Target::Object { object: champion },
                    })
            })
        };
        assert!(is_offered(goreclaw));
        assert_eq!(is_offered(bear), increase_power);
        if !increase_power {
            let mut illegal = command(&game, &Action::DeclareBlockers);
            select_target(&mut illegal, bear, Target::Object { object: champion });
            let checkpoint = game.snapshot();
            assert!(game.submit(&illegal).is_err());
            assert_eq!(game.snapshot(), checkpoint);
        }

        let blocker = if increase_power { bear } else { goreclaw };
        block(&mut game, &[(blocker, champion)]);
        let transition = advance_to_damage(&mut game);
        assert!(transition.events.iter().any(|event| matches!(
            event.kind, EventKind::Damage { source, target: DamageTarget::Object(recipient), dealt: 5, combat: true, .. }
                if source.object == Some(champion) && recipient == blocker
        )));
        assert_eq!(game.snapshot().state().player(B).unwrap().life, 40);
    }
}

fn target_choice(slot: &str, object: ObjectRef) -> ChoiceInput {
    ChoiceInput {
        slot: slot.into(),
        values: vec![ChoiceValue::Target {
            target: Target::Object { object },
        }],
    }
}

fn resolve_combat_test_stack(game: &mut Game) {
    for _ in 0..12 {
        if _quorune_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
            return;
        }
        let pass = command(game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    panic!("the normal priority round did not resolve the test stack");
}

fn combat_cohort_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V5")
        .expect("set the audited combat and regeneration cohort pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires the reviewed M2.3 Legion Warboss source"]
fn warboss_beginning_creates_a_required_attacker_and_mentor_targets_lesser_active_power() {
    use _quorune_rules_native::game::artifacts::Keyword;
    use _quorune_rules_native::game::layers::current_characteristics;
    use _quorune_rules_native::game::state::ObjectKind;

    let catalog = combat_cohort_catalog();
    let warboss = named_definition(&catalog, "Legion Warboss");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(&warboss, A, A, false),
            battlefield(&bear, A, A, false),
        ],
    );
    let mentor = object(&game, A, &warboss);
    let equal = object(&game, A, &bear);
    advance_to_offer(&mut game, &Action::DeclareAttackers);
    let checkpoint = game.snapshot();
    let token = checkpoint
        .state()
        .battlefield()
        .find(|card| card.kind == ObjectKind::Token && card.controller == A)
        .expect("real beginning-of-combat trigger created one token")
        .reference();
    assert!(!checkpoint.state().object(token).unwrap().tapped);
    assert!(
        current_characteristics(checkpoint.state(), &catalog, token)
            .unwrap()
            .unwrap()
            .has_keyword(Keyword::Haste)
    );

    let declaration = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let attack_offer = declaration
        .offers
        .iter()
        .find(|row| row.action == Action::DeclareAttackers)
        .unwrap();
    assert_eq!(
        attack_offer
            .choices
            .iter()
            .find(|slot| slot.id == declaration_slot_id(token))
            .unwrap()
            .min,
        1
    );
    let mut omitted = command(&game, &Action::DeclareAttackers);
    select_target(&mut omitted, mentor, Target::Player { seat: B });
    assert!(game.submit(&omitted).is_err());
    assert_eq!(game.snapshot(), checkpoint);

    let mut missing_grant: Value = serde_json::to_value(checkpoint.clone()).unwrap();
    missing_grant["state"]["combat"]["required_attackers"] = json!([]);
    let missing_grant: Snapshot = serde_json::from_value(missing_grant).unwrap();
    assert!(Game::restore(catalog.clone(), missing_grant).is_err());
    let mut game = Game::restore(catalog.clone(), checkpoint).unwrap();
    attack(&mut game, &[(mentor, B), (token, B), (equal, B)]);
    let state = game.snapshot();
    for reference in [mentor, token, equal] {
        assert!(state.state().object(reference).unwrap().tapped);
    }
    assert_eq!(game.decision_owner(), Some(A));
    let trigger_target = |game: &Game, recipient| {
        command_matching(
            game,
            |action| matches!(action, Action::ChooseTriggerTargets { .. }),
            vec![target_choice("target_0", recipient)],
        )
    };
    let invalid = trigger_target(&game, equal);
    let before_target = game.snapshot();
    assert!(game.submit(&invalid).is_err());
    assert_eq!(game.snapshot(), before_target);
    let valid = trigger_target(&game, token);
    let mut wrong_pilot = valid.clone();
    wrong_pilot.pilot = B;
    assert!(game.submit(&wrong_pilot).is_err());
    assert_eq!(game.snapshot(), before_target);
    game.submit(&valid).unwrap();
    let held = game.snapshot();
    let mut reopened = Game::restore(catalog, held).unwrap();
    resolve_combat_test_stack(&mut game);
    resolve_combat_test_stack(&mut reopened);
    assert_eq!(game.snapshot(), reopened.snapshot());
    assert_eq!(
        game.snapshot()
            .state()
            .object(token)
            .unwrap()
            .counters
            .get("+1/+1"),
        Some(&1)
    );
    advance_to_damage(&mut game);
    let snapshot = game.snapshot();
    let mut expected = vec![mentor, token, equal];
    expected.sort_unstable();
    let receipts: Vec<_> = journal(snapshot.state())
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::AttackersUnblocked {
                declaration,
                attackers,
            }) if event.cause == Some(*declaration) => Some(attackers.as_slice()),
            _ => None,
        })
        .collect();
    assert_eq!(receipts, [expected.as_slice()]);
    let positive: Vec<_> = journal(snapshot.state()).iter()
        .filter(|event| matches!(event.kind, EventKind::Damage { combat: true, dealt, .. } if dealt > 0))
        .map(|event| event.id)
        .collect();
    assert_eq!(positive.len(), 3);
    let motion: Vec<_> = journal(snapshot.state())
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::DamageCommitted {
                turn,
                step,
                first_strike,
                damage,
            }) => Some((*turn, *step, *first_strike, damage.as_slice())),
            _ => None,
        })
        .collect();
    assert_eq!(motion, [(1, 1, false, positive.as_slice())]);
}

#[test]
#[ignore = "requires the reviewed M2.3 Goblin Chirurgeon and destroy sources"]
fn paid_goblin_regeneration_only_replaces_permitted_destruction() {
    use _quorune_rules_native::game::events::DestructionCause;
    use _quorune_rules_native::game::scheduler::stack;

    let catalog = combat_cohort_catalog();
    let chirurgeon = named_definition(&catalog, "Goblin Chirurgeon");
    let fodder = named_definition(&catalog, "Goblin Balloon Brigade");
    let bear = named_definition(&catalog, "Grizzly Bears");
    for (result, spell_name, land_name, lands) in [
        ("allowed", Some("Day of Judgment"), "Plains", 4),
        ("denied", Some("Wrath of God"), "Plains", 4),
        ("toughness", None, "Plains", 0),
        ("combat", None, "Plains", 0),
    ] {
        let land = named_definition(&catalog, land_name);
        let spell = spell_name.map(|name| named_definition(&catalog, name));
        let mut cards = vec![
            battlefield(&chirurgeon, A, A, false),
            battlefield(&fodder, A, A, false),
            battlefield(&bear, A, A, false),
            battlefield(&bear, B, B, false),
        ];
        cards.extend((0..lands).map(|_| battlefield(&land, A, A, false)));
        if let Some(definition) = &spell {
            cards.push(FixtureCard {
                definition: definition.clone(),
                owner: A,
                controller: A,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            });
        }
        let mut game = fixture(Arc::clone(&catalog), &[40, 40], cards);
        let ability = object(&game, A, &chirurgeon);
        let paid = object(&game, A, &fodder);
        let saved = object(&game, A, &bear);
        let opponent = object(&game, B, &bear);
        let activation = |game: &Game, cost| {
            command_matching(
                game,
                |action| matches!(action, Action::Activate { source, .. } if *source == ability),
                vec![
                    ChoiceInput {
                        slot: "cost_0".into(),
                        values: vec![ChoiceValue::CostObject { object: cost }],
                    },
                    target_choice("target_0", saved),
                ],
            )
        };
        let invalid = activation(&game, opponent);
        let before = game.snapshot();
        assert!(game.submit(&invalid).is_err());
        assert_eq!(game.snapshot(), before);
        let command = activation(&game, paid);
        game.submit(&command).unwrap();
        let held = game.snapshot();
        assert_eq!(held.state().card(paid.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            stack(held.state())
                .last()
                .unwrap()
                .paid_cost
                .as_ref()
                .unwrap()
                .objects[0]
                .object,
            paid
        );
        let mut game = Game::restore(catalog.clone(), held).unwrap();
        resolve_combat_test_stack(&mut game);

        if result == "toughness" {
            // Verify the real paid shield through the shared SBA independently
            // of the current artifact roster's printed toughness effects.
            use _quorune_rules_native::game::layers::{Modifier, add_until_end_of_turn};
            use _quorune_rules_native::game::sba::{self, SbaProgress};
            let mut state = game.snapshot().state().clone();
            add_until_end_of_turn(
                &mut state,
                &catalog,
                saved,
                Modifier {
                    power: 0,
                    toughness: -2,
                    keywords: vec![],
                },
            )
            .unwrap();
            let apnap = _quorune_rules_native::game::scheduler::apnap_order(&state);
            let SbaProgress::Ready(draft) = sba::prepare(&catalog, &state, &apnap).unwrap() else {
                panic!("zero toughness must have a direct state-based result");
            };
            assert!(sba::commit(&catalog, &mut state, draft).unwrap().performed);
            assert_eq!(state.card(saved.id).unwrap().zone, Zone::Graveyard);
            assert!(!journal(&state).iter().any(|event| matches!(
                event.kind, EventKind::RegenerationApplied { subject, .. } if subject == saved
            )));
            continue;
        }
        if let Some(definition) = &spell {
            let actual_lands: Vec<_> = game
                .snapshot()
                .state()
                .battlefield()
                .filter(|card| card.definition == land && card.controller == A)
                .map(|card| card.reference())
                .collect();
            for land in actual_lands {
                let mana = command_matching(
                    &game,
                    |action| matches!(action, Action::Activate { source, .. } if *source == land),
                    vec![],
                );
                game.submit(&mana).unwrap();
            }
            let source = object(&game, A, definition);
            let cast = command_matching(
                &game,
                |action| matches!(action, Action::Cast { source: current, .. } if *current == source),
                vec![],
            );
            game.submit(&cast).unwrap();
            resolve_combat_test_stack(&mut game);
        } else {
            attack(&mut game, &[(saved, B)]);
            block(&mut game, &[(opponent, saved)]);
            advance_to_damage(&mut game);
        }
        let snapshot = game.snapshot();
        let state = snapshot.state();
        let results: Vec<_> = journal(state)
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::RegenerationApplied {
                    subject,
                    cause,
                    removed_from_combat,
                    ..
                } if subject == saved => Some((cause, removed_from_combat)),
                _ => None,
            })
            .collect();
        if matches!(result, "allowed" | "combat") {
            let same = state.object(saved).unwrap();
            assert_eq!(same.zone, Zone::Battlefield);
            assert!(same.tapped);
            assert_eq!(same.marked_damage, 0);
            assert!(!same.deathtouch_damage);
            assert_eq!(results.len(), 1);
            assert_eq!(results[0].1, result == "combat");
            if result == "combat" {
                assert_eq!(results[0].0, DestructionCause::LethalDamage);
                assert!(!state.combat().attacks().any(|row| row.attacker == saved));
            }
        } else {
            assert!(results.is_empty());
            assert_eq!(state.card(saved.id).unwrap().zone, Zone::Graveyard);
            assert!(state.object(saved).is_err());
        }
        assert_eq!(state.card(opponent.id).unwrap().zone, Zone::Graveyard);
    }
}

#[test]
#[ignore = "requires the reviewed M2.3 Goblin Chirurgeon source"]
fn regeneration_of_an_opponents_creature_expires_at_the_actual_activating_turn_cleanup() {
    let catalog = combat_cohort_catalog();
    let chirurgeon = named_definition(&catalog, "Goblin Chirurgeon");
    let fodder = named_definition(&catalog, "Goblin Balloon Brigade");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let plains = named_definition(&catalog, "Plains");
    let day = named_definition(&catalog, "Day of Judgment");
    let fixture_card = |definition: &str, owner, zone| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut cards = vec![
        battlefield(&chirurgeon, A, A, false),
        battlefield(&fodder, A, A, false),
        battlefield(&bear, B, B, false),
        fixture_card(&plains, A, Zone::Library),
        fixture_card(&plains, B, Zone::Library),
        fixture_card(&day, A, Zone::Hand),
    ];
    cards.extend((0..4).map(|_| battlefield(&plains, A, A, false)));
    let mut game = fixture(catalog, &[40, 40], cards);
    let source = object(&game, A, &chirurgeon);
    let payment = object(&game, A, &fodder);
    let target = object(&game, B, &bear);

    let advance = |game: &mut Game, wanted_turn, wanted_actor| {
        for _ in 0..48 {
            let snapshot = game.snapshot();
            let current = turn(snapshot.state());
            if current.active == wanted_turn
                && current.step == Step::PrecombatMain
                && game.decision_owner() == Some(wanted_actor)
            {
                return;
            }
            let observer = game.decision_owner().unwrap();
            let offers = game
                .observe(Viewer::Seat(observer))
                .unwrap()
                .decision
                .unwrap()
                .offers;
            let action = if offers
                .iter()
                .any(|offer| offer.action == Action::DeclareAttackers)
            {
                Action::DeclareAttackers
            } else {
                Action::Pass
            };
            let decision = command(game, &action);
            game.submit(&decision).unwrap();
        }
        panic!("did not reach the live main-phase priority scope");
    };
    advance(&mut game, B, A);
    let shield_turn = turn(game.snapshot().state()).number;
    let activate = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source: current, .. } if *current == source),
        vec![
            ChoiceInput {
                slot: "cost_0".into(),
                values: vec![ChoiceValue::CostObject { object: payment }],
            },
            target_choice("target_0", target),
        ],
    );
    game.submit(&activate).unwrap();
    resolve_combat_test_stack(&mut game);
    assert!(
        journal(game.snapshot().state())
            .iter()
            .any(|event| matches!(
                event.kind, EventKind::RegenerationShieldCreated { subject, expires_in_turn, .. }
                    if subject == target && expires_in_turn == shield_turn
            ))
    );

    advance(&mut game, A, A);
    assert!(turn(game.snapshot().state()).number > shield_turn);
    let resources: Vec<_> = game
        .snapshot()
        .state()
        .battlefield()
        .filter(|card| card.definition == plains && card.controller == A)
        .map(|card| card.reference())
        .collect();
    for land in resources {
        let mana = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&mana).unwrap();
    }
    let day = object(&game, A, &day);
    let cast = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == day),
        vec![],
    );
    game.submit(&cast).unwrap();
    resolve_combat_test_stack(&mut game);
    let snapshot = game.snapshot();
    assert_eq!(
        snapshot.state().card(target.id).unwrap().zone,
        Zone::Graveyard
    );
    assert!(!journal(snapshot.state()).iter().any(|event| matches!(
        event.kind, EventKind::RegenerationApplied { subject, .. } if subject == target
    )));
}

#[test]
#[ignore = "requires the reviewed V5 Goblin Shortcutter source"]
fn shortcutter_denies_only_the_chosen_blocker_through_the_normal_combat_grant() {
    let catalog = combat_cohort_catalog();
    let shortcutter = named_definition(&catalog, "Goblin Shortcutter");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let nighthawk = named_definition(&catalog, "Vampire Nighthawk");
    let mountain = named_definition(&catalog, "Mountain");
    let mut game = fixture(
        catalog,
        &[40, 40],
        vec![
            battlefield(&bear, A, A, false),
            battlefield(&bear, B, B, false),
            battlefield(&nighthawk, B, B, false),
            battlefield(&mountain, A, A, false),
            battlefield(&mountain, A, A, false),
            FixtureCard {
                definition: shortcutter.clone(),
                owner: A,
                controller: A,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            },
        ],
    );
    let attacker = object(&game, A, &bear);
    let restricted = object(&game, B, &bear);
    let permitted = object(&game, B, &nighthawk);
    let mountains: Vec<_> = game
        .snapshot()
        .state()
        .battlefield()
        .filter(|card| card.definition == mountain && card.controller == A)
        .map(|card| card.reference())
        .collect();
    for land in mountains {
        let activate = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&activate).unwrap();
    }
    let source = object(&game, A, &shortcutter);
    let cast = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source: candidate, .. } if *candidate == source),
        vec![],
    );
    game.submit(&cast).unwrap();
    resolve_combat_test_stack(&mut game);
    let nominate = command_matching(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target_choice("target_0", restricted)],
    );
    game.submit(&nominate).unwrap();
    resolve_combat_test_stack(&mut game);

    attack(&mut game, &[(attacker, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let before = game.snapshot();
    let blocking = game.observe(Viewer::Seat(B)).unwrap().decision.unwrap();
    let offer = blocking
        .offers
        .iter()
        .find(|offer| offer.action == Action::DeclareBlockers)
        .unwrap();
    assert!(
        offer
            .choices
            .iter()
            .any(|slot| slot.id == declaration_slot_id(permitted))
    );
    assert!(
        !offer
            .choices
            .iter()
            .any(|slot| slot.id == declaration_slot_id(restricted))
    );
    let mut reject = command(&game, &Action::DeclareBlockers);
    select_target(&mut reject, restricted, Target::Object { object: attacker });
    assert!(game.submit(&reject).is_err());
    assert_eq!(game.snapshot(), before);

    block(&mut game, &[(permitted, attacker)]);
    advance_to_damage(&mut game);
    assert!(
        journal(game.snapshot().state())
            .iter()
            .any(|event| matches!(
                event.kind, EventKind::Damage {
                    source, target: DamageTarget::Object(target), dealt: 2, combat: true, ..
                } if source.object == Some(permitted) && target == attacker
            ))
    );
}

#[test]
#[ignore = "requires the reviewed V5 Sword of the Animist source"]
fn sword_of_the_animist_keeps_its_attack_trigger_after_the_wearer_leaves() {
    use _quorune_rules_native::game::attachments::current_object_attachment;

    let catalog = combat_cohort_catalog();
    let sword = named_definition(&catalog, "Sword of the Animist");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let island = named_definition(&catalog, "Island");
    let plains = named_definition(&catalog, "Plains");
    let mountain = named_definition(&catalog, "Mountain");
    let forest = named_definition(&catalog, "Forest");
    let unsummon = named_definition(&catalog, "Unsummon");
    let fixture_card = |definition: &str, owner, zone| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = fixture(
        catalog.clone(),
        &[40, 40],
        vec![
            battlefield(&sword, A, A, false),
            battlefield(&bear, A, A, false),
            battlefield(&plains, A, A, false),
            battlefield(&plains, A, A, false),
            battlefield(&island, B, B, false),
            fixture_card(&unsummon, B, Zone::Hand),
            fixture_card(&mountain, A, Zone::Library),
            fixture_card(&forest, A, Zone::Library),
            fixture_card(&island, A, Zone::Library),
        ],
    );
    let equipment = object(&game, A, &sword);
    let wearer = object(&game, A, &bear);
    let lands: Vec<_> = game
        .snapshot()
        .state()
        .battlefield()
        .filter(|card| card.definition == plains && card.controller == A)
        .map(|card| card.reference())
        .collect();
    for land in lands {
        let mana = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&mana).unwrap();
    }
    let equip = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
        vec![target_choice("target_0", wearer)],
    );
    game.submit(&equip).unwrap();
    resolve_combat_test_stack(&mut game);
    let link = current_object_attachment(game.snapshot().state(), equipment)
        .unwrap()
        .unwrap();
    assert_eq!(link.recipient, wearer);
    attack(&mut game, &[(wearer, B)]);
    assert!(
        journal(game.snapshot().state())
            .iter()
            .any(|event| matches!(
                &event.kind,
                EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(row), .. })
                    if row.members.iter().any(|member| member.facts.reference == wearer &&
                        member.equipment.iter().any(|binding| binding.equipment == equipment
                            && binding.controller == A && binding.wearer == wearer
                            && Some(binding.timestamp) == link.timestamp))
            ))
    );
    let pass = command(&game, &Action::Pass);
    game.submit(&pass).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let land = object(&game, B, &island);
    let mana = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        vec![],
    );
    game.submit(&mana).unwrap();
    let bounce = object(&game, B, &unsummon);
    let cast = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == bounce),
        vec![target_choice("target_0", wearer)],
    );
    game.submit(&cast).unwrap();
    for _ in 0..8 {
        let seat = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(seat)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| {
            offer
                .choices
                .iter()
                .any(|slot| slot.id == "optional_effect")
        }) {
            break;
        }
        let next = command(&game, &Action::Pass);
        game.submit(&next).unwrap();
    }
    let before_choice = game.snapshot();
    assert!(before_choice.state().object(wearer).is_err());
    assert!(
        current_object_attachment(before_choice.state(), equipment)
            .unwrap()
            .is_none()
    );
    assert_eq!(game.decision_owner(), Some(A));
    let apply = command_matching(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "optional_effect".into(),
            values: vec![ChoiceValue::Option { id: "apply".into() }],
        }],
    );
    game.submit(&apply).unwrap();
    let own_view = game.observe(Viewer::Seat(A)).unwrap();
    let choice = own_view
        .library_advice()
        .unwrap()
        .options
        .iter()
        .find(|view| view.title == "Mountain")
        .unwrap()
        .issued
        .clone();
    let other = game.observe(Viewer::Seat(B)).unwrap();
    assert!(other.library_advice().is_none() && other.decision.is_none());
    let pick = command_matching(
        &game,
        |action| *action == Action::Choose,
        vec![ChoiceInput {
            slot: "search_cards".into(),
            values: vec![choice],
        }],
    );
    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    replay.submit(&pick).unwrap();
    game.submit(&pick).unwrap();
    assert_eq!(replay.snapshot(), game.snapshot());
    let searched = object(&game, A, &mountain);
    let snapshot = game.snapshot();
    let member = snapshot.state().object(searched).unwrap();
    assert_eq!(member.zone, Zone::Battlefield);
    assert!(member.tapped);
    assert_eq!(
        journal(snapshot.state())
            .iter()
            .filter(
                |event| matches!(event.kind, EventKind::LibraryShuffled { owner } if owner == A)
            )
            .count(),
        1,
    );
}

#[test]
#[ignore = "requires the reviewed V5 Mask of Memory source"]
fn mask_of_memory_resumes_one_private_discard_after_actual_combat_damage() {
    let catalog = combat_cohort_catalog();
    let mask = named_definition(&catalog, "Mask of Memory");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let forest = named_definition(&catalog, "Forest");
    let island = named_definition(&catalog, "Island");
    let mountain = named_definition(&catalog, "Mountain");
    let growth = named_definition(&catalog, "Giant Growth");
    let fixture_card = |definition: &str, zone| FixtureCard {
        definition: definition.into(),
        owner: A,
        controller: A,
        zone,
        tapped: false,
        commander: false,
    };
    let mut game = fixture(
        catalog.clone(),
        &[40, 40],
        vec![
            battlefield(&mask, A, A, false),
            battlefield(&bear, A, A, false),
            battlefield(&forest, A, A, false),
            fixture_card(&growth, Zone::Hand),
            fixture_card(&island, Zone::Library),
            fixture_card(&mountain, Zone::Library),
        ],
    );
    let equipment = object(&game, A, &mask);
    let wearer = object(&game, A, &bear);
    let land = object(&game, A, &forest);
    let discard = object(&game, A, &growth);
    let mana = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        vec![],
    );
    game.submit(&mana).unwrap();
    let equip = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
        vec![target_choice("target_0", wearer)],
    );
    game.submit(&equip).unwrap();
    resolve_combat_test_stack(&mut game);
    attack(&mut game, &[(wearer, B)]);
    advance_to_damage(&mut game);
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
    for _ in 0..6 {
        let owner = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(owner)).unwrap().decision.unwrap();
        if decision.offers.iter().any(|offer| {
            offer
                .choices
                .iter()
                .any(|slot| slot.id == "optional_effect")
        }) {
            break;
        }
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    let checkpoint = game.snapshot();
    let choose = |game: &Game, value: &str| {
        command_matching(
            game,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "optional_effect".into(),
                values: vec![ChoiceValue::Option { id: value.into() }],
            }],
        )
    };
    let mut decline = Game::restore(catalog.clone(), checkpoint).unwrap();
    let pass_effect = choose(&decline, "decline");
    decline.submit(&pass_effect).unwrap();
    assert_eq!(
        decline.snapshot().state().objects_in(A, Zone::Hand).len(),
        1
    );

    let apply = choose(&game, "apply");
    game.submit(&apply).unwrap();
    assert_eq!(game.snapshot().state().objects_in(A, Zone::Hand).len(), 3);
    let other = game.observe(Viewer::Seat(B)).unwrap();
    assert!(other.decision.is_none());
    assert!(
        other
            .player(A)
            .unwrap()
            .hand
            .iter()
            .all(|card| card.definition.is_none())
    );
    let finish = command_matching(
        &game,
        |action| *action == Action::Choose,
        vec![target_choice("selection_cards", discard)],
    );
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    restored.submit(&finish).unwrap();
    game.submit(&finish).unwrap();
    let completed = game.snapshot();
    assert_eq!(restored.snapshot(), completed);
    assert_eq!(
        completed.state().card(discard.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(completed.state().objects_in(A, Zone::Hand).len(), 2);
    assert_eq!(
        journal(completed.state())
            .iter()
            .filter(|event| matches!(
                event.kind, EventKind::CardDrawn { seat, .. } if seat == A
            ))
            .count(),
        2,
    );
}

#[test]
#[ignore = "requires the reviewed V5 Chirurgeon and Lightning Bolt sources"]
fn regenerating_the_last_blocker_preserves_blocked_status_through_damage() {
    let catalog = combat_cohort_catalog();
    let chirurgeon = named_definition(&catalog, "Goblin Chirurgeon");
    let goblin = named_definition(&catalog, "Goblin Balloon Brigade");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let bolt = named_definition(&catalog, "Lightning Bolt");
    let mountain = named_definition(&catalog, "Mountain");
    let mut game = fixture(
        catalog,
        &[40, 40],
        vec![
            battlefield(&chirurgeon, B, B, false),
            battlefield(&goblin, B, B, false),
            battlefield(&bear, A, A, false),
            battlefield(&bear, B, B, false),
            battlefield(&mountain, A, A, false),
            FixtureCard {
                definition: bolt.clone(),
                owner: A,
                controller: A,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            },
        ],
    );
    let attacker = object(&game, A, &bear);
    let blocker = object(&game, B, &bear);
    let source = object(&game, B, &chirurgeon);
    let payment = object(&game, B, &goblin);
    let next = command(&game, &Action::Pass);
    game.submit(&next).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let activate = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source: current, .. } if *current == source),
        vec![
            ChoiceInput {
                slot: "cost_0".into(),
                values: vec![ChoiceValue::CostObject { object: payment }],
            },
            target_choice("target_0", blocker),
        ],
    );
    game.submit(&activate).unwrap();
    resolve_combat_test_stack(&mut game);
    attack(&mut game, &[(attacker, B)]);
    block(&mut game, &[(blocker, attacker)]);

    let land = object(&game, A, &mountain);
    let mana = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source, .. } if *source == land),
        vec![],
    );
    game.submit(&mana).unwrap();
    let bolt = object(&game, A, &bolt);
    let cast = command_matching(
        &game,
        |action| matches!(action, Action::Cast { source, .. } if *source == bolt),
        vec![target_choice("target_0", blocker)],
    );
    game.submit(&cast).unwrap();
    resolve_combat_test_stack(&mut game);
    advance_to_damage(&mut game);

    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(B).unwrap().life, 40);
    let saved = state.object(blocker).unwrap();
    assert!(saved.tapped);
    assert_eq!(saved.marked_damage, 0);
    assert!(state.combat().attacks().any(|row| row.attacker == attacker));
    assert!(state.combat().blocks().all(|row| row.blocker != blocker));
    assert!(journal(state).iter().any(|event| matches!(
        event.kind,
        EventKind::RegenerationApplied { subject, removed_from_combat: true, .. } if subject == blocker
    )));
    assert!(!journal(state).iter().any(|event| matches!(
        &event.kind,
        EventKind::Combat(CombatEvent::AttackersUnblocked { attackers, .. }) if attackers.contains(&attacker)
    )));
}

#[test]
#[ignore = "requires the reviewed V5 Goldvein Pick and Treasure source"]
fn goldvein_pick_creates_one_spendable_treasure_only_after_combat_damage_to_a_player() {
    use _quorune_rules_native::game::artifacts::ManaColor;
    use _quorune_rules_native::game::state::ObjectKind;
    use _quorune_rules_native::game::wire::ManaModeId;

    let catalog = combat_cohort_catalog();
    let pick = named_definition(&catalog, "Goldvein Pick");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let forest = named_definition(&catalog, "Forest");
    for blocked in [false, true] {
        let mut cards = vec![
            battlefield(&pick, A, A, false),
            battlefield(&bear, A, A, false),
            battlefield(&forest, A, A, false),
        ];
        if blocked {
            cards.push(battlefield(&bear, B, B, false));
        }
        let mut game = fixture(catalog.clone(), &[40, 40], cards);
        let equipment = object(&game, A, &pick);
        let wearer = object(&game, A, &bear);
        let land = object(&game, A, &forest);
        let mana = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&mana).unwrap();
        let equip = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == equipment),
            vec![target_choice("target_0", wearer)],
        );
        game.submit(&equip).unwrap();
        resolve_combat_test_stack(&mut game);
        attack(&mut game, &[(wearer, B)]);
        if blocked {
            let blocker = object(&game, B, &bear);
            block(&mut game, &[(blocker, wearer)]);
        }
        advance_to_damage(&mut game);
        resolve_combat_test_stack(&mut game);
        let snapshot = game.snapshot();
        let treasures: Vec<_> = snapshot
            .state()
            .battlefield()
            .filter(|card| card.kind == ObjectKind::Token && card.controller == A)
            .map(|card| card.reference())
            .collect();
        if blocked {
            assert_eq!(snapshot.state().player(B).unwrap().life, 40);
            assert!(treasures.is_empty());
            continue;
        }
        assert_eq!(snapshot.state().player(B).unwrap().life, 37);
        let [treasure] = *treasures.as_slice() else {
            panic!("one actual positive player hit produces exactly one Treasure");
        };
        let card = snapshot.state().object(treasure).unwrap();
        assert!(card.physical.is_none());
        assert_eq!(
            catalog.token(&card.definition).unwrap().subtypes,
            ["treasure"]
        );
        let spend = command_matching(
            &game,
            |action| matches!(action, Action::Activate { source, .. } if *source == treasure),
            vec![ChoiceInput {
                slot: "mana_output".into(),
                values: vec![ChoiceValue::ManaOutput {
                    mode: ManaModeId::Color(ManaColor::Green),
                }],
            }],
        );
        let mut replay = Game::restore(catalog.clone(), snapshot).unwrap();
        replay.submit(&spend).unwrap();
        game.submit(&spend).unwrap();
        let settled = game.snapshot();
        assert_eq!(replay.snapshot(), settled);
        assert!(settled.state().object(treasure).is_err());
        assert_eq!(
            game.observe(Viewer::Seat(A))
                .unwrap()
                .player(A)
                .unwrap()
                .mana[ManaColor::Green.index()],
            1,
        );
    }
}

#[test]
#[ignore = "requires the reviewed V5 Warboss cards and source-change effects"]
fn mentor_rechecks_using_immediate_departure_power_after_the_source_leaves() {
    use _quorune_rules_native::game::artifacts::quantity::EffectiveStat;
    use _quorune_rules_native::game::events::{QuantityDemand, departure};
    use _quorune_rules_native::game::scheduler::stack;
    use _quorune_rules_native::game::state::ObjectKind;

    let catalog = combat_cohort_catalog();
    let mentor_card = named_definition(&catalog, "Legion Warboss");
    let pump = named_definition(&catalog, "Giant Growth");
    let raise_target = named_definition(&catalog, "Snakeskin Veil");
    let bounce = named_definition(&catalog, "Unsummon");
    let forest = named_definition(&catalog, "Forest");
    let island = named_definition(&catalog, "Island");
    let in_hand = |definition: &str, owner| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone: Zone::Hand,
        tapped: false,
        commander: false,
    };
    let mut game = fixture(
        catalog.clone(),
        &[40, 40],
        vec![
            battlefield(&mentor_card, A, A, false),
            battlefield(&forest, A, A, false),
            battlefield(&forest, A, A, false),
            battlefield(&island, B, B, false),
            in_hand(&pump, A),
            in_hand(&raise_target, A),
            in_hand(&bounce, B),
        ],
    );
    let mentor = object(&game, A, &mentor_card);
    advance_to_offer(&mut game, &Action::DeclareAttackers);
    let token = game
        .snapshot()
        .state()
        .battlefield()
        .find(|card| card.kind == ObjectKind::Token && card.controller == A)
        .unwrap()
        .reference();
    attack(&mut game, &[(mentor, B), (token, B)]);
    let trigger = command_matching(
        &game,
        |action| matches!(action, Action::ChooseTriggerTargets { .. }),
        vec![target_choice("target_0", token)],
    );
    game.submit(&trigger).unwrap();
    let resolve_top = |game: &mut Game| {
        let current = stack(game.snapshot().state()).last().unwrap().id;
        for _ in 0..8 {
            let pass = command(game, &Action::Pass);
            game.submit(&pass).unwrap();
            if !stack(game.snapshot().state())
                .iter()
                .any(|row| row.id == current)
            {
                return;
            }
        }
        panic!("response did not resolve");
    };
    let cast_targeted = |game: &mut Game, spell, target| {
        let cast = command_matching(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![target_choice("target_0", target)],
        );
        game.submit(&cast).unwrap();
        resolve_top(game);
    };
    let tap_land = |game: &mut Game, land| {
        let tap = command_matching(
            game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&tap).unwrap();
    };
    let forests: Vec<_> = game
        .snapshot()
        .state()
        .battlefield()
        .filter(|card| card.definition == forest && card.controller == A)
        .map(|card| card.reference())
        .collect();
    for land in forests {
        tap_land(&mut game, land);
    }
    let growth = object(&game, A, &pump);
    cast_targeted(&mut game, growth, mentor);
    let veil = object(&game, A, &raise_target);
    cast_targeted(&mut game, veil, token);
    let pass = command(&game, &Action::Pass);
    game.submit(&pass).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let land = object(&game, B, &island);
    tap_land(&mut game, land);
    let spell = object(&game, B, &bounce);
    cast_targeted(&mut game, spell, mentor);

    let held = game.snapshot();
    assert_eq!(held.state().card(mentor.id).unwrap().zone, Zone::Hand);
    assert_eq!(
        departure(held.state(), mentor)
            .and_then(|receipt| receipt.quantity(&QuantityDemand::SourceStat(EffectiveStat::Power)))
            .and_then(|fact| fact.value),
        Some(5)
    );
    assert_eq!(
        held.state().object(token).unwrap().counters.get("+1/+1"),
        Some(&1)
    );
    let mut restored = Game::restore(catalog, held).unwrap();
    resolve_combat_test_stack(&mut game);
    resolve_combat_test_stack(&mut restored);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(
        game.snapshot()
            .state()
            .object(token)
            .unwrap()
            .counters
            .get("+1/+1"),
        Some(&2)
    );
}

fn combat_v6_catalog() -> Arc<Catalog> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V6")
        .expect("set the admitted V6 original workload pack");
    Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap())
}

#[test]
#[ignore = "requires the reviewed V6 original sources"]
fn hyena_umbra_and_regeneration_offer_distinct_results_on_one_held_lethal_sba() {
    use _quorune_rules_native::game::attachments::current_object_attachment;

    let catalog = combat_v6_catalog();
    let hyena = named_definition(&catalog, "Hyena Umbra");
    let chirurgeon = named_definition(&catalog, "Goblin Chirurgeon");
    let fodder = named_definition(&catalog, "Goblin Balloon Brigade");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let plains = named_definition(&catalog, "Plains");
    let mountain = named_definition(&catalog, "Mountain");
    let bolt = named_definition(&catalog, "Lightning Bolt");
    let in_hand = |definition: &str, owner| FixtureCard {
        definition: definition.into(),
        owner,
        controller: owner,
        zone: Zone::Hand,
        tapped: false,
        commander: false,
    };
    let mut game = fixture(
        catalog.clone(),
        &[40, 40],
        vec![
            battlefield(&bear, A, A, false),
            battlefield(&plains, A, A, false),
            battlefield(&chirurgeon, A, A, false),
            battlefield(&fodder, A, A, false),
            battlefield(&mountain, B, B, false),
            in_hand(&hyena, A),
            in_hand(&bolt, B),
        ],
    );
    let wearer = object(&game, A, &bear);
    let tap = |game: &mut Game, land| {
        let activate = command_matching(
            game,
            |action| matches!(action, Action::Activate { source, .. } if *source == land),
            vec![],
        );
        game.submit(&activate).unwrap();
    };
    let target_spell = |game: &mut Game, card, target| {
        let cast = command_matching(
            game,
            |action| matches!(action, Action::Cast { source, .. } if *source == card),
            vec![target_choice("target_0", target)],
        );
        game.submit(&cast).unwrap();
    };
    let land = object(&game, A, &plains);
    tap(&mut game, land);
    let aura = object(&game, A, &hyena);
    target_spell(&mut game, aura, wearer);
    resolve_combat_test_stack(&mut game);
    let aura = object(&game, A, &hyena);
    let source = object(&game, A, &chirurgeon);
    let cost = object(&game, A, &fodder);
    let prepare = command_matching(
        &game,
        |action| matches!(action, Action::Activate { source: candidate, .. } if *candidate == source),
        vec![
            ChoiceInput {
                slot: "cost_0".into(),
                values: vec![ChoiceValue::CostObject { object: cost }],
            },
            target_choice("target_0", wearer),
        ],
    );
    game.submit(&prepare).unwrap();
    resolve_combat_test_stack(&mut game);
    attack(&mut game, &[(wearer, B)]);
    let give_priority = command(&game, &Action::Pass);
    game.submit(&give_priority).unwrap();
    assert_eq!(game.decision_owner(), Some(B));
    let land = object(&game, B, &mountain);
    tap(&mut game, land);
    let damage = object(&game, B, &bolt);
    target_spell(&mut game, damage, wearer);
    advance_to_offer(&mut game, &Action::Choose);
    let pending = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let options = pending
        .offers
        .iter()
        .find_map(|offer| {
            (offer.action == Action::Choose)
                .then(|| offer.choices.iter().find(|slot| slot.id == "replacement"))
                .flatten()
        })
        .expect("the actual lethal SBA must offer Umbra and regeneration")
        .options
        .clone();
    assert_eq!(options.len(), 2);
    assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
    let held = game.snapshot();
    assert_eq!(held.state().object(wearer).unwrap().marked_damage, 3);
    assert!(held.state().object(aura).is_ok());
    let mut seen = BTreeSet::new();
    for option in options {
        let mut resolved = Game::restore(catalog.clone(), held.clone()).unwrap();
        let reply = command_matching(
            &resolved,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: "replacement".into(),
                values: vec![option],
            }],
        );
        let mut foreign = reply.clone();
        foreign.pilot = B;
        assert!(resolved.submit(&foreign).is_err());
        assert_eq!(resolved.snapshot(), held);
        let mut replay = Game::restore(catalog.clone(), held.clone()).unwrap();
        let committed = resolved.submit(&reply).unwrap();
        replay.submit(&reply).unwrap();
        assert_eq!(resolved.snapshot(), replay.snapshot());
        let snapshot = resolved.snapshot();
        let state = snapshot.state();
        assert_eq!(state.object(wearer).unwrap().marked_damage, 0);
        assert!(state.object(wearer).unwrap().tapped);
        let umbra = committed.events.iter().any(|event| {
            matches!(
                event.kind,
                EventKind::UmbraArmorApplied { subject, aura: provider, .. }
                    if subject == wearer && provider == aura
            )
        });
        let regenerated = committed.events.iter().any(|event| {
            matches!(
                event.kind, EventKind::RegenerationApplied { subject, .. } if subject == wearer
            )
        });
        assert_ne!(umbra, regenerated);
        assert!(seen.insert(umbra));
        assert_eq!(
            state.combat().attacks().any(|row| row.attacker == wearer),
            umbra
        );
        if umbra {
            assert_eq!(state.card(aura.id).unwrap().zone, Zone::Graveyard);
            assert!(state.object(aura).is_err());
        } else {
            assert_eq!(
                current_object_attachment(state, aura)
                    .unwrap()
                    .unwrap()
                    .recipient,
                wearer
            );
        }
    }
    assert_eq!(seen, BTreeSet::from([false, true]));
}

#[test]
#[ignore = "requires the reviewed V6 original sources"]
fn ram_through_reads_live_goreclaw_trample_and_deals_exact_noncombat_excess() {
    let catalog = combat_v6_catalog();
    let goreclaw = named_definition(&catalog, "Goreclaw, Terror of Qal Sisma");
    let bear = named_definition(&catalog, "Grizzly Bears");
    let forest = named_definition(&catalog, "Forest");
    let ram = named_definition(&catalog, "Ram Through");
    for trample in [false, true] {
        let mut game = fixture(
            catalog.clone(),
            &[40, 40],
            vec![
                battlefield(&goreclaw, A, A, false),
                battlefield(&bear, B, B, false),
                battlefield(&forest, A, A, false),
                battlefield(&forest, A, A, false),
                FixtureCard {
                    definition: ram.clone(),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let striker = object(&game, A, &goreclaw);
        let recipient = object(&game, B, &bear);
        let spell = object(&game, A, &ram);
        if trample {
            attack(&mut game, &[(striker, B)]);
            resolve_combat_test_stack(&mut game);
        }
        let lands: Vec<_> = game
            .snapshot()
            .state()
            .battlefield()
            .filter(|card| card.definition == forest && card.controller == A)
            .map(|card| card.reference())
            .collect();
        for land in lands {
            let tap = command_matching(
                &game,
                |action| matches!(action, Action::Activate { source, .. } if *source == land),
                vec![],
            );
            game.submit(&tap).unwrap();
        }
        let cast = command_matching(
            &game,
            |action| matches!(action, Action::Cast { source, .. } if *source == spell),
            vec![
                target_choice("target_0", striker),
                target_choice("target_1", recipient),
            ],
        );
        game.submit(&cast).unwrap();
        resolve_combat_test_stack(&mut game);
        let snapshot = game.snapshot();
        let state = snapshot.state();
        assert_eq!(state.card(recipient.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.object(striker).unwrap().marked_damage, 0);
        assert_eq!(state.player(B).unwrap().life, if trample { 37 } else { 40 });
        let packets: Vec<_> = journal(state)
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::Damage {
                    source,
                    target,
                    dealt,
                    combat: false,
                    ..
                } if source.object == Some(striker) => Some((target, dealt)),
                _ => None,
            })
            .collect();
        let expected = if trample {
            vec![
                (DamageTarget::Object(recipient), 2),
                (DamageTarget::Player(B), 3),
            ]
        } else {
            vec![(DamageTarget::Object(recipient), 4)]
        };
        assert_eq!(packets, expected);
    }
}

#[test]
#[ignore = "requires the reviewed V6 original sources"]
fn rhonas_reads_another_controlled_creatures_completed_power_for_attack_and_block() {
    let catalog = combat_v6_catalog();
    let rhonas = named_definition(&catalog, "Rhonas the Indomitable");
    let helper = named_definition(&catalog, "Goblin Balloon Brigade");
    let enemy = named_definition(&catalog, "Goreclaw, Terror of Qal Sisma");
    let forest = named_definition(&catalog, "Forest");
    let growth = named_definition(&catalog, "Giant Growth");
    for blocking in [false, true] {
        for grow in [false, true] {
            let owner = if blocking { B } else { A };
            let opposition = if blocking { A } else { B };
            let mut game = fixture(
                catalog.clone(),
                &[40, 40],
                vec![
                    battlefield(&rhonas, owner, owner, false),
                    battlefield(&helper, owner, owner, false),
                    battlefield(&enemy, opposition, opposition, false),
                    battlefield(&forest, owner, owner, false),
                    FixtureCard {
                        definition: growth.clone(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            );
            let deity = object(&game, owner, &rhonas);
            let companion = object(&game, owner, &helper);
            let opposing = object(&game, opposition, &enemy);
            if blocking {
                attack(&mut game, &[(opposing, B)]);
                resolve_combat_test_stack(&mut game);
            }
            if grow {
                if blocking {
                    let pass = command(&game, &Action::Pass);
                    game.submit(&pass).unwrap();
                }
                assert_eq!(game.decision_owner(), Some(owner));
                let land = object(&game, owner, &forest);
                let mana = command_matching(
                    &game,
                    |action| matches!(action, Action::Activate { source, .. } if *source == land),
                    vec![],
                );
                game.submit(&mana).unwrap();
                let effect = object(&game, owner, &growth);
                let cast = command_matching(
                    &game,
                    |action| matches!(action, Action::Cast { source, .. } if *source == effect),
                    vec![target_choice("target_0", companion)],
                );
                game.submit(&cast).unwrap();
                resolve_combat_test_stack(&mut game);
            }
            let action = if blocking {
                Action::DeclareBlockers
            } else {
                Action::DeclareAttackers
            };
            advance_to_offer(&mut game, &action);
            let decision = game.observe(Viewer::Seat(owner)).unwrap().decision.unwrap();
            let offer = decision
                .offers
                .iter()
                .find(|offer| offer.action == action)
                .unwrap();
            let has_slot = |source| {
                offer
                    .choices
                    .iter()
                    .any(|slot| slot.id == declaration_slot_id(source))
            };
            assert!(has_slot(companion));
            assert_eq!(has_slot(deity), grow);
            let mut selection = command(&game, &action);
            let target = if blocking {
                Target::Object { object: opposing }
            } else {
                Target::Player { seat: B }
            };
            select_target(&mut selection, deity, target);
            if grow {
                game.submit(&selection).unwrap();
            } else {
                let untouched = game.snapshot();
                assert!(game.submit(&selection).is_err());
                assert_eq!(game.snapshot(), untouched);
            }
        }
    }
}
