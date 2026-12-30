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
