#![cfg(feature = "native-game")]

use _np_rules_native::game::combat::{
    AttackRecipient, CombatEvent, attack_recipient_for_declaration, declaration_slot_id,
    public_damage_step,
};
use _np_rules_native::game::events::{DamageTarget, EventKind, journal};
use _np_rules_native::game::scheduler::{Step, turn};
use _np_rules_native::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult, ObjectRef, SeatId, Snapshot, Zone,
};
use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Target};
use _np_rules_native::game::{Catalog, Game, Transition, Viewer};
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
const SMALL_FLYER: &str = "40000000-0000-0000-0000-00000000000b";
const GUARD: &str = "40000000-0000-0000-0000-00000000000c";
const LARGE_GUARD: &str = "40000000-0000-0000-0000-00000000000d";
const MEDIUM: &str = "40000000-0000-0000-0000-00000000000e";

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
            creature(VENOM, "Deathtouch attacker", 1, 2, false, &["deathtouch"]),
            creature(SMALL_FLYER,"Small flyer",1,1,false,&["flying"]),
            creature(GUARD,"Flying guard",3,3,false,&["flying"]),
            creature(LARGE_GUARD,"Large blocker",6,6,false,&[]),
            creature(MEDIUM,"Ordinary attacker",3,3,false,&[])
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
fn defense_spends_the_ground_block_on_a_ground_attack() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let cat = catalog();
    let mut game = fixture(
        cat.clone(),
        &[40, 3, 40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(SMALL_FLYER, A, A, false),
            battlefield(GUARD, B, B, false),
            battlefield(LARGE_GUARD, B, B, false),
        ],
    );
    let ground = object(&game, A, BODY);
    let flying = object(&game, A, SMALL_FLYER);
    let guard = object(&game, B, GUARD);
    let wall = object(&game, B, LARGE_GUARD);
    attack(&mut game, &[(ground, B), (flying, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let before = game.snapshot();
    let mut legacy = Game::restore(cat.clone(), before.clone()).unwrap();
    let original = legacy
        .submit_pilot_with_command(B, &mut Policy::with_version(B, 17, PolicyVersion::V8))
        .unwrap()
        .unwrap()
        .0;
    assert_eq!(original.selection.choices.len(), 1);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V12);
    pilot.enable_decision_trace();
    let (cmd, events) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    for (blocker, attacker) in [(guard, flying), (wall, ground)] {
        let chosen = cmd
            .selection
            .choices
            .iter()
            .find(|c| c.slot == declaration_slot_id(blocker))
            .unwrap();
        assert_eq!(
            chosen.values,
            [ChoiceValue::Target {
                target: Target::Object { object: attacker }
            }]
        );
    }
    let mut replay = Game::restore(cat, before).unwrap();
    assert_eq!(
        serde_json::to_value(replay.submit(&cmd).unwrap()).unwrap(),
        serde_json::to_value(events).unwrap()
    );
    assert_eq!(game.snapshot(), replay.snapshot());
    assert_eq!(
        pilot
            .take_decision_trace()
            .unwrap()
            .details
            .iter()
            .filter(|d| d.selected)
            .count(),
        2
    );
}

#[test]
fn defense_can_trade_two_smaller_blockers_for_one_threat() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let mut game = fixture(
        catalog(),
        &[40, 40, 40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(REACH, B, B, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let ground = object(&game, A, BODY);
    attack(&mut game, &[(ground, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V12);
    pilot.enable_decision_trace();
    let cmd = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    // Two fragile 1/1s would both die and lose material. No pressure justifies that.
    assert!(cmd.selection.choices.is_empty());
    let mut game = fixture(
        catalog(),
        &[40, 40, 40, 40],
        vec![
            battlefield(LARGE_GUARD, A, A, false),
            battlefield(GUARD, B, B, false),
            battlefield(GUARD, B, B, false),
        ],
    );
    // Both would also die against an ordinary 6/6.
    let x = object(&game, A, LARGE_GUARD);
    attack(&mut game, &[(x, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    assert!(
        game.submit_pilot_with_command(B, &mut pilot)
            .unwrap()
            .unwrap()
            .0
            .selection
            .choices
            .is_empty()
    );
    let mut game = fixture(
        catalog(),
        &[40, 40, 40, 40],
        vec![
            battlefield(MEDIUM, A, A, false),
            battlefield(BODY, B, B, false),
            battlefield(BODY, B, B, false),
        ],
    );
    let target = object(&game, A, MEDIUM);
    attack(&mut game, &[(target, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V12);
    pilot.enable_decision_trace();
    let cmd = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap()
        .0;
    assert_eq!(cmd.selection.choices.len(), 2);
    assert!(
        pilot
            .take_decision_trace()
            .unwrap()
            .details
            .iter()
            .all(|d| d.selected && d.reason == "joint_removal")
    );
    // Whatever the attacker's legal split, at least one blocker survives.
    for _ in 0..32 {
        let v = game.observe(Viewer::Seat(B)).unwrap();
        if !v.player(A).unwrap().graveyard.is_empty() {
            break;
        }
        let seat = game.decision_owner().unwrap();
        let mut p = Policy::with_version(seat, 17, PolicyVersion::V12);
        game.submit_pilot(seat, &mut p).unwrap().unwrap();
    }
    let end = game.observe(Viewer::Seat(B)).unwrap();
    assert_eq!(
        end.player(A).unwrap().graveyard[0].name.as_deref(),
        Some("Ordinary attacker")
    );
    assert!(!end.player(B).unwrap().battlefield.is_empty());
    assert_eq!(end.player(B).unwrap().life, 40);
}

#[test]
fn threat_prefers_open_danger_over_a_small_life_gap_but_always_takes_a_kill() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (life, expected, tag) in [(38, C, "pressure_open_lane"), (2, B, "coordinated_lethal")] {
        let mut game = fixture(
            catalog(),
            &[40, life, 40, 40],
            vec![
                battlefield(BODY, A, A, false),
                FixtureCard {
                    tapped: true,
                    ..battlefield(HEAVY, C, C, false)
                },
            ],
        );
        advance_to_offer(&mut game, &Action::DeclareAttackers);
        let pilot = Policy::with_version(A, 17, PolicyVersion::V13);
        let (forecast, _, trace) = game
            .preview_ranker(A, &pilot, PolicyVersion::V14)
            .unwrap()
            .unwrap();
        assert_eq!(forecast.selection.choices.len(), 1);
        assert_eq!(
            forecast.selection.choices[0].values,
            vec![ChoiceValue::Target {
                target: Target::Player { seat: expected }
            }]
        );
        assert!(trace.details.iter().any(|d| d.selected && d.reason == tag));
        let (played, _) = game
            .submit_pilot_with_command(
                A,
                &mut pilot.fork_for_comparison(PolicyVersion::V14).unwrap(),
            )
            .unwrap()
            .unwrap();
        assert_eq!(forecast, played);
    }
}

fn strategy_attack_trace(
    game: &mut Game,
) -> (Command, _np_rules_native::game::policy::DecisionTrace) {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    advance_to_offer(game, &Action::DeclareAttackers);
    let mut pilot = Policy::with_version(A, 17, PolicyVersion::V8);
    pilot.enable_decision_trace();
    let (cmd, _) = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap();
    let trace = pilot.take_decision_trace().unwrap();
    (cmd, trace)
}

#[test]
fn strategy_attack_preserves_two_bodies_against_first_strike_and_replays() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let cat = catalog();
    let mut game = fixture(
        cat.clone(),
        &[40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(REACH, A, A, false),
            battlefield(KNIGHT, B, B, false),
            battlefield(KNIGHT, B, B, false),
        ],
    );
    advance_to_offer(&mut game, &Action::DeclareAttackers);
    let before = game.snapshot();
    let observation = game.observe(Viewer::Seat(A)).unwrap();
    let legacy = Policy::with_version(A, 17, PolicyVersion::V7)
        .choose(&observation)
        .unwrap()
        .unwrap();
    assert_eq!(legacy.selection.choices.len(), 2);
    let (cmd, trace) = strategy_attack_trace(&mut game);
    assert!(cmd.selection.choices.is_empty());
    assert_eq!(trace.details.len(), 2);
    assert!(
        trace
            .details
            .iter()
            .all(|d| d.reason == "losing_attack" && !d.selected)
    );
    let mut restored = Game::restore(cat, before).unwrap();
    restored.submit(&cmd).unwrap();
    assert_eq!(game.snapshot(), restored.snapshot());
}

#[test]
fn strategy_attack_overloads_one_blocker_to_finish_the_game() {
    let mut game = fixture(
        catalog(),
        &[40, 1],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(REACH, A, A, false),
            battlefield(KNIGHT, B, B, false),
        ],
    );
    let (cmd, trace) = strategy_attack_trace(&mut game);
    assert_eq!(cmd.selection.choices.len(), 2);
    assert_eq!(
        trace
            .details
            .iter()
            .filter(|d| d.reason == "coordinated_lethal" && d.selected)
            .count(),
        2
    );
    let body = object(&game, A, BODY);
    let defender = object(&game, B, KNIGHT);
    block(&mut game, &[(defender, body)]);
    advance_to_damage(&mut game);
    if !game.is_over() {
        advance_next_damage(&mut game);
    }
    assert_eq!(game.trusted_state().result(), Some(GameResult::Winner(A)));
}

#[test]
fn strategy_attack_does_not_send_two_evasive_lethals_at_the_same_player() {
    let mut game = fixture(
        catalog(),
        &[40, 4, 3, 40],
        vec![
            battlefield(FLIER, A, A, false),
            battlefield(FLIER, A, A, false),
        ],
    );
    let (cmd, trace) = strategy_attack_trace(&mut game);
    let destinations: BTreeSet<_> = cmd
        .selection
        .choices
        .iter()
        .map(|c| {
            let ChoiceValue::Target {
                target: Target::Player { seat },
            } = &c.values[0]
            else {
                panic!("expected a player")
            };
            *seat
        })
        .collect();
    assert_eq!(destinations, BTreeSet::from([B, C]));
    assert_eq!(
        trace
            .details
            .iter()
            .filter(|d| d.selected && d.reason == "coordinated_lethal")
            .count(),
        2
    );
}

#[test]
fn strategy_attack_saves_the_larger_hit_for_the_second_lethal() {
    let mut game = fixture(
        catalog(),
        &[40, 1, 2, 40],
        vec![battlefield(BODY, A, A, false), battlefield(REACH, A, A, false)],
    );
    let small = declaration_slot_id(object(&game, A, REACH));
    let large = declaration_slot_id(object(&game, A, BODY));
    let (cmd, _) = strategy_attack_trace(&mut game);
    for (id, seat) in [(small, B), (large, C)] {
        let activation = cmd.selection.choices.iter().find(|c| c.slot == id).unwrap();
        assert_eq!(
            activation.values,
            vec![ChoiceValue::Target { target: Target::Player { seat } }]
        );
    }
}

#[test]
fn strategy_attack_holds_the_cheaper_blocker_only_against_actual_lethal_pressure() {
    for (life, held) in [(21, true), (22, false)] {
        let mut game = fixture(
            catalog(),
            &[life, 40, 40, 40],
            vec![
                battlefield(BODY, A, A, false),
                battlefield(FLIER, A, A, false),
                battlefield(HEAVY, B, B, false),
            ],
        );
        let body = object(&game, A, BODY);
        let flier = object(&game, A, FLIER);
        let (cmd, trace) = strategy_attack_trace(&mut game);
        let attacks = |source| {
            cmd.selection
                .choices
                .iter()
                .any(|c| c.slot == declaration_slot_id(source))
        };
        assert!(attacks(flier));
        assert_eq!(attacks(body), !held);
        assert_eq!(
            trace
                .details
                .iter()
                .any(|d| !d.selected && d.reason == "hold_against_lethal"),
            held
        );
    }
}

#[test]
fn strategy_attack_only_reserves_a_guard_that_can_stop_the_visible_threat() {
    // The only prospective guard is grounded. The opposing flier is
    // lethal, but it has flying, trample and menace.
    let mut game = fixture(
        catalog(),
        &[4, 40, 40, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(FLIER, B, B, false),
        ],
    );
    let (cmd, trace) = strategy_attack_trace(&mut game);
    assert_eq!(cmd.selection.choices.len(), 1);
    assert!(
        trace
            .details
            .iter()
            .any(|d| d.selected && d.reason == "open_lane")
    );
}

#[test]
fn bounded_combat_blocks_combined_lethal_and_can_replay_the_issued_command() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    let catalog = catalog();
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 3],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(BODY, A, A, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let attacks: Vec<_> = game
        .snapshot()
        .state()
        .cards()
        .filter(|card| card.controller == A)
        .map(|card| (card.reference(), B))
        .collect();
    attack(&mut game, &attacks);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let view = game.observe(Viewer::Seat(B)).unwrap();
    // Neither 2/2 is lethal alone. V6 declines to trade a 1/1 for two life.
    let legacy = Policy::with_version(B, 17, PolicyVersion::V6)
        .choose(&view)
        .unwrap()
        .unwrap();
    assert!(legacy.selection.choices.is_empty());

    let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V7);
    pilot.enable_decision_trace();
    let (chosen, _) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    assert_eq!(chosen.selection.choices.len(), 1);
    let trace = pilot.take_decision_trace().unwrap();
    let edges: Vec<_> = trace
        .details
        .iter()
        .filter(|r| r.stage == "block_pair")
        .collect();
    assert_eq!(edges.len(), 2);
    assert_eq!(edges.iter().filter(|edge| edge.selected).count(), 1);
    let picked = edges.iter().find(|edge| edge.selected).unwrap();
    let slot =
        &view.decision.as_ref().unwrap().offers[trace.chosen_index].choices[picked.slot.unwrap()];
    let block = &chosen.selection.choices[0];
    assert_eq!(slot.id, block.slot);
    assert_eq!(slot.options[picked.candidate], block.values[0]);
    assert_eq!(picked.reason, "prevent_lethal");
    replay.submit(&chosen).unwrap();
    advance_to_damage(&mut game);
    advance_to_damage(&mut replay);
    assert_eq!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .player(B)
            .unwrap()
            .life,
        1
    );
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&replay));
}

#[test]
fn bounded_combat_never_sacrifices_to_prevent_damage_aimed_at_another_seat() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    let mut game = fixture(
        catalog(),
        &[40, 3, 40],
        vec![
            battlefield(BODY, A, A, false),
            battlefield(HEAVY, A, A, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let body = object(&game, A, BODY);
    let heavy = object(&game, A, HEAVY);
    attack(&mut game, &[(body, B), (heavy, C)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V7);
    let (chosen, _) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    assert!(chosen.selection.choices.is_empty());
}

#[test]
fn bounded_combat_pairs_both_eligible_menace_blockers_against_trample() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    let mut game = fixture(
        catalog(),
        &[40, 3],
        vec![
            battlefield(FLIER, A, A, false),
            battlefield(REACH, B, B, false),
            battlefield(REACH, B, B, false),
            battlefield(BODY, B, B, false),
        ],
    );
    let attacker = object(&game, A, FLIER);
    attack(&mut game, &[(attacker, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V7);
    let (chosen, _) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    let ground = declaration_slot_id(object(&game, B, BODY));
    assert_eq!(chosen.selection.choices.len(), 2);
    assert!(
        chosen
            .selection
            .choices
            .iter()
            .all(|input| input.slot != ground)
    );
    assert_eq!(game.observe(Viewer::Seat(B)).unwrap().blocks.len(), 2);
}

#[test]
fn bounded_combat_prefers_open_lethal_through_flying_and_menace() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    let mut game = fixture(
        catalog(),
        &[40, 40, 4, 2],
        vec![
            battlefield(FLIER, A, A, false),
            battlefield(BODY, C, C, false),
            battlefield(REACH, C, C, false),
            battlefield(REACH, D, D, false),
            battlefield(REACH, D, D, false),
        ],
    );
    advance_to_offer(&mut game, &Action::DeclareAttackers);
    let attacker = object(&game, A, FLIER);
    let legacy = Policy::with_version(A, 17, PolicyVersion::V6)
        .choose(&game.observe(Viewer::Seat(A)).unwrap())
        .unwrap()
        .unwrap();
    let mut old_aim = command(&game, &Action::DeclareAttackers);
    select_target(&mut old_aim, attacker, Target::Player { seat: B });
    assert_eq!(old_aim, legacy);
    let version = PolicyVersion::from_id("bounded-combat-v7").unwrap();
    assert_eq!(version, PolicyVersion::V7);
    let mut pilot = Policy::with_version(A, 17, version);
    pilot.enable_decision_trace();
    let view = game.observe(Viewer::Seat(A)).unwrap();
    let (chosen, _) = game
        .submit_pilot_with_command(A, &mut pilot)
        .unwrap()
        .unwrap();
    // C controls two creatures, but only one can block a flier. D has two.
    let mut expected = old_aim;
    expected.selection.choices.clear();
    select_target(&mut expected, attacker, Target::Player { seat: C });
    assert_eq!(chosen, expected);
    let trace = pilot.take_decision_trace().unwrap();
    let lanes: Vec<_> = trace
        .details
        .iter()
        .filter(|r| r.stage == "attack_lane")
        .collect();
    assert_eq!(lanes.len(), 3);
    assert_eq!(lanes.iter().filter(|lane| lane.selected).count(), 1);
    let best = lanes.iter().max_by_key(|lane| lane.score).unwrap();
    assert!(best.selected);
    assert_eq!(best.reason, "open_lethal");
    let slot =
        &view.decision.as_ref().unwrap().offers[trace.chosen_index].choices[best.slot.unwrap()];
    assert_eq!(
        slot.options[best.candidate],
        ChoiceValue::Target {
            target: Target::Player { seat: C }
        }
    );
}

#[test]
fn bounded_combat_holds_a_lone_attacker_only_for_an_unfavorable_optional_exchange() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for (opposition, hold) in [(KNIGHT, true), (TOUGH, true), (REACH, false)] {
        let mut game = fixture(
            catalog(),
            &[40, 40],
            vec![
                battlefield(REACH, A, A, false),
                battlefield(opposition, B, B, false),
            ],
        );
        advance_to_offer(&mut game, &Action::DeclareAttackers);
        let mut view = game.observe(Viewer::Seat(A)).unwrap();
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V7);
        pilot.enable_decision_trace();
        let (cmd, _) = game
            .submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap();
        assert_eq!(cmd.selection.choices.is_empty(), hold);
        let report = pilot.take_decision_trace().unwrap();
        let lane = report
            .details
            .iter()
            .find(|r| r.stage == "attack_lane")
            .unwrap();
        assert_eq!(lane.selected, !hold);
        assert_eq!(lane.score < 0, hold);
        if hold {
            assert_eq!(lane.reason, "losing_attack");
            // Probe the mandatory branch without submitting the altered observation.
            view.decision.as_mut().unwrap().offers[report.chosen_index].choices[0].min = 1;
            let mut forced = Policy::with_version(A, 17, PolicyVersion::V7);
            assert_eq!(
                forced
                    .choose(&view)
                    .unwrap()
                    .unwrap()
                    .selection
                    .choices
                    .len(),
                1
            );
        }
    }
}

#[test]
fn bounded_combat_saves_the_second_blocker_when_one_nontrample_block_is_enough() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let mut game = fixture(
        catalog(),
        &[40, 5],
        vec![
            battlefield(FLIER, A, A, false),
            battlefield(BODY, A, A, false),
            battlefield(REACH, B, B, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let body = object(&game, A, BODY);
    let flier = object(&game, A, FLIER);
    attack(&mut game, &[(flier, B), (body, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V7);
    let (cmd, _) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    assert_eq!(cmd.selection.choices.len(), 1);
    assert_eq!(
        cmd.selection.choices[0].values,
        [ChoiceValue::Target {
            target: Target::Object { object: body },
        }]
    );
    advance_to_damage(&mut game);
    assert_eq!(
        game.observe(Viewer::Seat(B))
            .unwrap()
            .player(B)
            .unwrap()
            .life,
        1
    );
}

#[test]
fn bounded_combat_prevents_lethal_infect_before_larger_nonlethal_damage() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let infect = "40000000-0000-4000-8000-000000000871";
    let bodies = [
        (infect, "Poison", 10, vec!["infect"]),
        (HEAVY, "Big", 21, vec![]),
        (REACH, "Small", 1, vec![]),
    ];
    let pack = build_v6_catalog(
        bodies
            .into_iter()
            .map(|(id, name, n, keywords)| {
                v6_creature(id, name, &["creature"], n, n, false, &[], &keywords, vec![])
            })
            .collect(),
    );
    let mut game = fixture(
        pack,
        &[40, 40],
        vec![
            battlefield(infect, A, A, false),
            battlefield(HEAVY, A, A, false),
            battlefield(REACH, B, B, false),
        ],
    );
    let poison = object(&game, A, infect);
    let heavy = object(&game, A, HEAVY);
    attack(&mut game, &[(heavy, B), (poison, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);
    let mut pilot = Policy::with_version(B, 17, PolicyVersion::V7);
    let (cmd, _) = game
        .submit_pilot_with_command(B, &mut pilot)
        .unwrap()
        .unwrap();
    assert_eq!(cmd.selection.choices.len(), 1);
    assert_eq!(
        cmd.selection.choices[0].values,
        [ChoiceValue::Target {
            target: Target::Object { object: poison },
        }]
    );
    advance_to_damage(&mut game);
    let view = game.observe(Viewer::Seat(B)).unwrap();
    let defender = view.player(B).unwrap();
    assert_eq!((defender.life, defender.poison), (19, 0));
}

#[test]
fn fight_gathers_both_participants_before_damage_and_combines_a_self_fight() {
    use _np_rules_native::game::combat::creature_damage::{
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
fn nonlethal_commander_damage_preserves_pressure_on_a_wounded_opponent() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};

    // First attack by a two-power commander. Both players would need to
    // take another 19 from this physical commander before that path wins.
    let mut game = fixture(
        catalog(),
        &[40, 40, 27, 40],
        vec![battlefield(LIGHT_COMMANDER, A, A, true)],
    );
    advance_to_offer(&mut game, &Action::DeclareAttackers);
    let pilot = Policy::with_version(A, 17, PolicyVersion::V15);
    for (preset, defender) in [(PolicyVersion::V18, B), (PolicyVersion::V19, C)] {
        let (cmd, _, _) = game.preview_ranker(A, &pilot, preset).unwrap().unwrap();
        assert_eq!(
            cmd.selection.choices[0].values,
            vec![ChoiceValue::Target {
                target: Target::Player { seat: defender }
            }]
        );
    }
    let mut candidate = Policy::with_version(A, 17, PolicyVersion::V19);
    game.submit_pilot(A, &mut candidate).unwrap().unwrap();
    advance_to_damage(&mut game);
    let after = game.snapshot();
    assert_eq!(after.state().player(C).unwrap().life, 25);
    assert_eq!(after.state().player(B).unwrap().life, 40);
}

#[test]
fn commander_pilot_distinguishes_a_designated_attacker_from_the_same_printed_creature() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    for designated in [true, false] {
        let mut game = fixture(
            catalog(),
            &[40, 40, 40, 40],
            vec![battlefield(COMMANDER, A, A, designated)],
        );
        advance_to_offer(&mut game, &Action::DeclareAttackers);
        let mut pilot = Policy::with_version(A, 17, PolicyVersion::V18);
        pilot.enable_decision_trace();
        let (issued, _) = game
            .submit_pilot_with_command(A, &mut pilot)
            .unwrap()
            .unwrap();
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(issued.selection.choices.len(), 1);
        assert_eq!(
            trace
                .details
                .iter()
                .any(|d| d.selected && d.reason == "commander_lethal"),
            designated
        );
        let target = match issued.selection.choices[0].values[0] {
            ChoiceValue::Target {
                target: Target::Player { seat },
            } => seat,
            _ => panic!("expected a player lane"),
        };
        // No blockers are available, so the engine advances on priority passes.
        advance_to_damage(&mut game);
        let state = game.snapshot();
        let defender = state.state().player(target).unwrap();
        assert_eq!(defender.life, 19);
        assert_eq!(defender.in_game, !designated);
    }
}

#[test]
fn commander_pilot_trades_a_guard_to_survive_a_commander_hit_at_high_life() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let catalog = catalog();
    for (threshold, must_stop) in [(2, true), (3, false)] {
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "commander-defense".into(),
                seed: 418,
                first_player: A,
                config: GameConfig {
                    commander_damage_to_lose: threshold,
                    ..GameConfig::default()
                },
                players: (0..4)
                    .map(|i| FixturePlayer {
                        label: format!("P{i}"),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    battlefield(LIGHT_COMMANDER, A, A, true),
                    battlefield(REACH, B, B, false),
                ],
            },
        )
        .unwrap();
        let attacker = object(&game, A, LIGHT_COMMANDER);
        attack(&mut game, &[(attacker, B)]);
        advance_to_offer(&mut game, &Action::DeclareBlockers);
        let mut pilot = Policy::with_version(B, 17, PolicyVersion::V18);
        pilot.enable_decision_trace();
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let (issued, events) = game
            .submit_pilot_with_command(B, &mut pilot)
            .unwrap()
            .unwrap();
        let repeated = replay.submit(&issued).unwrap();
        assert_eq!(
            serde_json::to_value(events).unwrap(),
            serde_json::to_value(repeated).unwrap()
        );
        assert_eq!(game.snapshot(), replay.snapshot());
        let trace = pilot.take_decision_trace().unwrap();
        assert_eq!(
            trace
                .details
                .iter()
                .any(|d| d.selected && d.reason == "stop_commander_lethal"),
            must_stop
        );
        if must_stop {
            assert_eq!(issued.selection.choices.len(), 1);
            advance_to_damage(&mut game);
            let state = game.snapshot();
            let target = state.state().player(B).unwrap();
            assert!(target.in_game);
            assert_eq!(target.life, 40);
            assert!(target.commander_damage.is_empty());
        }
    }
}

#[test]
fn commander_pilot_tracks_previous_combat_only_against_the_damaged_player() {
    use _np_rules_native::game::policy::{Policy, PolicyVersion};
    let mut cards = vec![battlefield(LIGHT_COMMANDER, A, A, true)];
    for seat in [A, B, C, D] {
        for _ in 0..3 {
            cards.push(FixtureCard {
                zone: Zone::Library,
                ..battlefield(BODY, seat, seat, false)
            });
        }
    }
    let mut game = Game::from_checked_fixture(
        catalog(),
        Fixture {
            game_id: "commander-history".into(),
            seed: 613,
            first_player: A,
            config: GameConfig {
                commander_damage_to_lose: 4,
                ..GameConfig::default()
            },
            players: [40, 12, 40, 40]
                .into_iter()
                .enumerate()
                .map(|(i, life)| FixturePlayer {
                    label: format!("P{i}"),
                    life,
                })
                .collect(),
            cards,
        },
    )
    .unwrap();
    let attacker = object(&game, A, LIGHT_COMMANDER);
    attack(&mut game, &[(attacker, C)]);
    // Take only ordinary priority and declaration actions around the table.
    for _ in 0..512 {
        let actor = game.decision_owner().unwrap();
        let d = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        if actor == A
            && d.offers
                .iter()
                .any(|o| o.action == Action::DeclareAttackers)
        {
            break;
        }
        let offer = d
            .offers
            .iter()
            .find(|o| {
                matches!(
                    o.action,
                    Action::DeclareBlockers | Action::DeclareAttackers | Action::Pass
                )
            })
            .unwrap();
        let issued = command(&game, &offer.action);
        game.submit(&issued).unwrap();
    }
    let before = game.snapshot();
    assert_eq!(before.state().player(C).unwrap().life, 38);
    assert_eq!(
        before
            .state()
            .player(C)
            .unwrap()
            .commander_damage
            .values()
            .copied()
            .sum::<u32>(),
        2
    );
    let incumbent = Policy::with_version(A, 17, PolicyVersion::V13);
    for (preset, defender) in [
        (PolicyVersion::V15, B),
        (PolicyVersion::V18, C),
        (PolicyVersion::V19, C),
    ] {
        let (proposal, _, _) = game.preview_ranker(A, &incumbent, preset).unwrap().unwrap();
        assert_eq!(
            proposal.selection.choices[0].values,
            vec![ChoiceValue::Target {
                target: Target::Player { seat: defender }
            }]
        );
    }
    assert_eq!(game.snapshot(), before);
    game.submit_pilot(A, &mut Policy::with_version(A, 17, PolicyVersion::V18))
        .unwrap()
        .unwrap();
    // No blockers are available, so the engine advances on priority passes.
    advance_to_damage(&mut game);
    let end = game.snapshot();
    assert!(!end.state().player(C).unwrap().in_game);
    assert_eq!(end.state().player(C).unwrap().life, 36);
    assert_eq!(end.state().player(B).unwrap().life, 12);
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
    let facts = _np_rules_native::game::layers::current_characteristics(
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
            .contains(&_np_rules_native::game::artifacts::Keyword::Trample)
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
            _np_rules_native::game::events::EventId(0),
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
        if _np_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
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

    use _np_rules_native::game::combat::{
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
                    _np_rules_native::game::scheduler::SchedulerEvent::PlayerEliminated {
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
        if _np_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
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
        let bite_stack = _np_rules_native::game::scheduler::stack(game.snapshot().state())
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
            if _np_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
                break;
            }
            let offer = command(&game, &Action::Pass);
            game.submit(&offer).unwrap();
        }
        let snapshot = game.snapshot();
        let state = snapshot.state();
        assert!(_np_rules_native::game::scheduler::stack(state).is_empty());
        assert!(
            journal(state).iter().any(|event| matches!(
                event.kind,
                EventKind::Scheduler(
                    _np_rules_native::game::scheduler::SchedulerEvent::StackResolved { stack }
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
        if _np_rules_native::game::scheduler::stack(game.snapshot().state()).is_empty() {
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
    use _np_rules_native::game::artifacts::Keyword;
    use _np_rules_native::game::layers::current_characteristics;
    use _np_rules_native::game::state::ObjectKind;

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
    use _np_rules_native::game::events::DestructionCause;
    use _np_rules_native::game::scheduler::stack;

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
            use _np_rules_native::game::layers::{Modifier, add_until_end_of_turn};
            use _np_rules_native::game::sba::{self, SbaProgress};
            let mut state = game.snapshot().state().clone();
            add_until_end_of_turn(
                &mut state,
                &catalog,
                saved,
                Modifier {
                    granted_abilities: Vec::new(),
                    power: 0,
                    toughness: -2,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )
            .unwrap();
            let apnap = _np_rules_native::game::scheduler::apnap_order(&state);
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
    use _np_rules_native::game::attachments::current_object_attachment;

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
    use _np_rules_native::game::artifacts::ManaColor;
    use _np_rules_native::game::state::ObjectKind;
    use _np_rules_native::game::wire::ManaModeId;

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
    use _np_rules_native::game::artifacts::quantity::EffectiveStat;
    use _np_rules_native::game::events::{QuantityDemand, departure};
    use _np_rules_native::game::scheduler::stack;
    use _np_rules_native::game::state::ObjectKind;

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
    use _np_rules_native::game::attachments::current_object_attachment;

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

fn v6_canonical_json(value: &Value, out: &mut Vec<u8>) {
    match value {
        Value::Object(map) => {
            out.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, key).unwrap();
                out.push(b':');
                v6_canonical_json(value, out);
            }
            out.push(b'}');
        }
        Value::Array(items) => {
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    out.push(b',');
                }
                v6_canonical_json(item, out);
            }
            out.push(b']');
        }
        _ => serde_json::to_writer(out, value).unwrap(),
    }
}

fn v6_sha256_hex(bytes: &[u8]) -> String {
    digest(&SHA256, bytes)
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn build_v6_catalog(cards: Vec<Value>) -> Arc<Catalog> {
    let pin = "1".repeat(64);
    let programs: Vec<Value> = cards
        .iter()
        .map(|card| {
            json!([
                card["id"].clone(),
                card["source"]["card_program_fingerprint"].clone()
            ])
        })
        .collect();
    let mut program_bytes = Vec::new();
    v6_canonical_json(
        &json!({ "profile": "commander_review", "programs": programs }),
        &mut program_bytes,
    );
    let card_programs_sha256 = v6_sha256_hex(&program_bytes);

    let slot_cards: Vec<Value> = cards
        .iter()
        .map(|card| {
            let id = card["id"].as_str().unwrap();
            let mut slots = Vec::new();
            for ability in card["abilities"].as_array().unwrap() {
                let mut raw = Vec::new();
                v6_canonical_json(ability, &mut raw);
                slots.push(json!({
                    "key": ability["id"].clone(),
                    "face_id": "front",
                    "source_line": Value::Null,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": v6_sha256_hex(&raw)
                    }
                }));
            }
            if let Some(keywords) = card["keywords"].as_array()
                && !keywords.is_empty()
            {
                slots.push(json!({
                    "key": format!("{id}:keywords:front"),
                    "face_id": "front",
                    "source_line": Value::Null,
                    "representation": {
                        "kind": "printed_keywords",
                        "keywords": keywords,
                        "equip": false
                    }
                }));
            }
            json!({
                "oracle_id": id,
                "card_program_fingerprint": card["source"]["card_program_fingerprint"].clone(),
                "stock_preflight_program_fingerprint": pin,
                "implicit_permanent_spell": false,
                "slots": slots
            })
        })
        .collect();
    let mut source_slots = json!({
        "schema_version": 1,
        "stock_preflight_schema_version": 3,
        "profile": "commander_review",
        "cards": slot_cards
    });
    let mut slot_bytes = Vec::new();
    v6_canonical_json(&source_slots, &mut slot_bytes);
    source_slots["receipt_sha256"] = json!(v6_sha256_hex(&slot_bytes));

    let mut pack = json!({
        "schema_version": 6,
        "provenance": {
            "source_revision": "0".repeat(40),
            "compiler_version": "oracle-ir-v60",
            "card_program_schema_version": 2,
            "profile": "commander_review",
            "rules_source_sha256": pin,
            "oracle_source_sha256": pin,
            "rulings_source_sha256": pin,
            "capability_registry_fingerprint": pin,
            "capability_evidence_fingerprint": pin,
            "authoring_inputs_sha256": pin,
            "producer_extension_sha256": pin,
            "profile_receipt": {
                "profile": "commander_review",
                "card_programs_sha256": card_programs_sha256
            }
        },
        "cards": cards,
        "decks": [],
        "token_definitions": [],
        "source_slots": source_slots
    });
    let mut pack_bytes = Vec::new();
    v6_canonical_json(&pack, &mut pack_bytes);
    pack["fingerprint"] = json!(v6_sha256_hex(&pack_bytes));
    Arc::new(Catalog::from_json(&serde_json::to_vec(&pack).unwrap()).unwrap())
}

fn v6_color_index(color: &str) -> usize {
    match color {
        "white" => 0,
        "blue" => 1,
        "black" => 2,
        "red" => 3,
        "green" => 4,
        _ => panic!("unexpected color {color}"),
    }
}

fn v6_creature(
    id: &str,
    name: &str,
    card_types: &[&str],
    power: i32,
    toughness: i32,
    legendary: bool,
    colors: &[&str],
    keywords: &[&str],
    extra_abilities: Vec<Value>,
) -> Value {
    let pin = "1".repeat(64);
    let mut colored = [0u16; 6];
    for color in colors {
        colored[v6_color_index(color)] = 1;
    }
    let mut abilities = vec![json!({
        "id": format!("{id}:spell:front"),
        "kind": { "kind": "spell" },
        "targets": [],
        "instructions": []
    })];
    abilities.extend(extra_abilities);
    json!({
        "id": id,
        "name": name,
        "card_types": card_types,
        "legendary": legendary,
        "basic": false,
        "token": false,
        "subtypes": [],
        "power": power,
        "toughness": toughness,
        "keywords": keywords,
        "colors": colors,
        "color_identity": colors,
        "mana_cost": { "generic": 1, "colored": colored },
        "abilities": abilities,
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    })
}

#[test]
fn v6_evasion_matrix_covers_flying_reach_menace_shadow_horsemanship_fear_intimidate_skulk_and_landwalk() {
    use _np_rules_native::game::artifacts::protection::ProtectionQuality;
    use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, ObjectPredicate};
    use _np_rules_native::game::combat::declaration_rules::{
        BlockPairInput, BlockRejection, DeclarationRestriction, block_evasion_rejection,
        evaluate_block_pair, has_flying, has_horsemanship, has_shadow, menace_satisfied,
    };
    use _np_rules_native::game::layers::CharacteristicFacts;
    use _np_rules_native::game::state::ObjectId;

    let make = |id: u64,
                controller: u16,
                power: i32,
                colors: Vec<ManaColor>,
                types: Vec<CardType>,
                keywords: Vec<Keyword>,
                protection: Vec<ProtectionQuality>,
                declaration_rules: Vec<DeclarationRestriction>| CharacteristicFacts {
        reference: ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        },
        zone: Zone::Battlefield,
        controller: SeatId(controller),
        name: format!("Test {id}"),
        types,
        subtypes: Vec::new(),
        all_creature_types: false,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        colors,
        mana_value: Some(2),
        power: Some(power),
        toughness: Some(2),
        keywords,
        protection,
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        toxic_value: 0,
        declaration_rules,
        band_qualities: Vec::new(),
    };
    let no_lands = BTreeSet::new();
    let ground = make(1, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![], vec![], vec![]);
    let reach = make(2, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![Keyword::Reach], vec![], vec![]);
    let flier = make(3, 0, 2, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Flying], vec![], vec![]);
    assert!(has_flying(&flier) && !has_flying(&ground));
    assert_eq!(block_evasion_rejection(&flier, &ground, &no_lands), Some(BlockRejection::Flying));
    assert_eq!(block_evasion_rejection(&flier, &reach, &no_lands), None);
    assert_eq!(block_evasion_rejection(&flier, &flier, &no_lands), None);

    let menace = make(4, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Menace], vec![], vec![]);
    assert!(menace_satisfied(&menace, 0));
    assert!(!menace_satisfied(&menace, 1));
    assert!(menace_satisfied(&menace, 2));

    let shadow_a = make(5, 0, 2, vec![], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Shadow]);
    let shadow_b = make(6, 1, 2, vec![], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Shadow]);
    assert!(has_shadow(&shadow_a) && !has_shadow(&ground));
    assert_eq!(block_evasion_rejection(&shadow_a, &ground, &no_lands), Some(BlockRejection::Shadow));
    assert_eq!(block_evasion_rejection(&ground, &shadow_b, &no_lands), Some(BlockRejection::Shadow));
    assert_eq!(block_evasion_rejection(&shadow_a, &shadow_b, &no_lands), None);

    let horse_a = make(7, 0, 2, vec![], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Horsemanship]);
    let horse_b = make(8, 1, 2, vec![], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Horsemanship]);
    assert!(has_horsemanship(&horse_a) && !has_horsemanship(&ground));
    assert_eq!(block_evasion_rejection(&horse_a, &ground, &no_lands), Some(BlockRejection::Horsemanship));
    assert_eq!(block_evasion_rejection(&horse_a, &horse_b, &no_lands), None);
    assert_eq!(block_evasion_rejection(&ground, &horse_b, &no_lands), None);

    let fear = make(9, 0, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Fear]);
    let black = make(10, 1, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![], vec![]);
    let artifact = make(11, 1, 2, vec![], vec![CardType::Artifact, CardType::Creature], vec![], vec![], vec![]);
    assert_eq!(block_evasion_rejection(&fear, &ground, &no_lands), Some(BlockRejection::Fear));
    assert_eq!(block_evasion_rejection(&fear, &black, &no_lands), None);
    assert_eq!(block_evasion_rejection(&fear, &artifact, &no_lands), None);

    let intimidate = make(12, 0, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Intimidate]);
    let red = make(13, 1, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![], vec![]);
    assert_eq!(block_evasion_rejection(&intimidate, &black, &no_lands), Some(BlockRejection::Intimidate));
    assert_eq!(block_evasion_rejection(&intimidate, &red, &no_lands), None);
    assert_eq!(block_evasion_rejection(&intimidate, &artifact, &no_lands), None);

    let skulk = make(14, 0, 2, vec![], vec![CardType::Creature], vec![], vec![], vec![DeclarationRestriction::Skulk]);
    let big = make(15, 1, 3, vec![], vec![CardType::Creature], vec![], vec![], vec![]);
    assert_eq!(block_evasion_rejection(&skulk, &big, &no_lands), Some(BlockRejection::Skulk));
    assert_eq!(block_evasion_rejection(&skulk, &ground, &no_lands), None);

    let swampwalk = make(
        16,
        0,
        2,
        vec![],
        vec![CardType::Creature],
        vec![],
        vec![],
        vec![DeclarationRestriction::Landwalk {
            land_type: "Swamp".into(),
        }],
    );
    let swamps = BTreeSet::from(["swamp".to_owned()]);
    assert_eq!(
        block_evasion_rejection(&swampwalk, &ground, &swamps),
        Some(BlockRejection::Landwalk("Swamp".into()))
    );
    assert_eq!(block_evasion_rejection(&swampwalk, &ground, &no_lands), None);

    let protected = make(17, 0, 2, vec![], vec![CardType::Creature], vec![], vec![ProtectionQuality::Color(ManaColor::Green)], vec![]);
    assert_eq!(
        evaluate_block_pair(&BlockPairInput {
            attacker: &protected,
            blocker: &ground,
            attacker_abilities: &[],
            defender_land_subtypes: &no_lands,
        })
        .unwrap(),
        Some(BlockRejection::Protection)
    );
    let qb_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        power: Some(_np_rules_native::game::artifacts::PowerBound::AtMost(2)),
        ..ObjectPredicate::default()
    };
    let qb_attacker = make(
        18,
        0,
        4,
        vec![ManaColor::Green],
        vec![CardType::Creature],
        vec![],
        vec![],
        vec![DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum: 2 }],
    );
    assert_eq!(
        block_evasion_rejection(&qb_attacker, &ground, &no_lands),
        Some(BlockRejection::CantBeBlockedByPowerAtMost(2))
    );
    assert_eq!(block_evasion_rejection(&qb_attacker, &big, &no_lands), None);
    let ginger = make(
        19,
        0,
        1,
        vec![],
        vec![CardType::Artifact, CardType::Creature],
        vec![Keyword::Haste],
        vec![],
        vec![DeclarationRestriction::CantBeBlockedExcept {
            allow: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Haste],
                ..ObjectPredicate::default()
            },
        }],
    );
    let hasty = make(20, 1, 1, vec![], vec![CardType::Creature], vec![Keyword::Haste], vec![], vec![]);
    assert_eq!(block_evasion_rejection(&ginger, &ground, &no_lands), Some(BlockRejection::CantBeBlockedExcept));
    assert_eq!(block_evasion_rejection(&ginger, &hasty, &no_lands), None);
    assert!(qb_predicate.validate().is_ok());
}

#[test]
fn v6_questing_beast_blocker_restriction_and_gingerbrute_haste_exception_gate_live_blocks() {
    use _np_rules_native::game::artifacts::{CardType, Keyword, ObjectPredicate};
    use _np_rules_native::game::combat::{blocker_offers, declare_blockers, BlockAssignment};
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
    use _np_rules_native::game::layers::add_declaration_restriction_until_end_of_turn;

    let qb_id = "40000000-0000-4000-8000-000000000101";
    let ginger_id = "40000000-0000-4000-8000-000000000102";
    let small_id = "40000000-0000-4000-8000-000000000103";
    let big_id = "40000000-0000-4000-8000-000000000104";
    let hasty_id = "40000000-0000-4000-8000-000000000105";
    let catalog = build_v6_catalog(vec![
        v6_creature(
            qb_id,
            "Questing Beast Proxy",
            &["creature"],
            4,
            4,
            true,
            &["green"],
            &["vigilance", "deathtouch"],
            vec![json!({
                "id": format!("{qb_id}:static:front:restrict"),
                "kind": {
                    "kind": "blocker_restriction",
                    "restriction": {
                        "predicate": {
                            "zones": ["battlefield"],
                            "controller": "any",
                            "types_all": ["creature"],
                            "types_any": [],
                            "power": { "at_most": 2 }
                        }
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_creature(ginger_id, "Gingerbrute Proxy", &["artifact", "creature"], 1, 1, false, &[], &["haste"], vec![]),
        v6_creature(small_id, "Small Blocker", &["creature"], 2, 2, false, &[], &[], vec![]),
        v6_creature(big_id, "Big Blocker", &["creature"], 3, 3, false, &[], &[], vec![]),
        v6_creature(hasty_id, "Hasty Blocker", &["creature"], 2, 2, false, &["red"], &["haste"], vec![]),
    ]);
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(qb_id, A, A, false),
            battlefield(ginger_id, A, A, false),
            battlefield(small_id, B, B, false),
            battlefield(big_id, B, B, false),
            battlefield(hasty_id, B, B, false),
        ],
    );
    let qb = object(&game, A, qb_id);
    let ginger = object(&game, A, ginger_id);
    let small = object(&game, B, small_id);
    let big = object(&game, B, big_id);
    let hasty = object(&game, B, hasty_id);
    attack(&mut game, &[(qb, B), (ginger, B)]);
    advance_to_offer(&mut game, &Action::DeclareBlockers);

    let offers = blocker_offers(&catalog, game.snapshot().state(), B).unwrap();
    let can_block = |blocker, attacker| {
        offers
            .iter()
            .any(|row| row.blocker == blocker && row.attackers.contains(&attacker))
    };
    assert!(!can_block(small, qb));
    assert!(!can_block(hasty, qb));
    assert!(can_block(big, qb));

    let before = snapshot_bytes(&game);
    let mut illegal = command(&game, &Action::DeclareBlockers);
    select_target(&mut illegal, small, Target::Object { object: qb });
    assert!(game.submit(&illegal).is_err());
    assert_eq!(snapshot_bytes(&game), before);

    // Gingerbrute: only creatures with haste can block.
    let mut ginger_state = game.snapshot().restore(&catalog).unwrap();
    add_declaration_restriction_until_end_of_turn(
        &mut ginger_state,
        &catalog,
        ginger,
        DeclarationRestriction::CantBeBlockedExcept {
            allow: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Haste],
                ..ObjectPredicate::default()
            },
        },
    )
    .unwrap();
    let ginger_offers = blocker_offers(&catalog, &ginger_state, B).unwrap();
    let ginger_can = |blocker| {
        ginger_offers
            .iter()
            .any(|row| row.blocker == blocker && row.attackers.contains(&ginger))
    };
    assert!(!ginger_can(small));
    assert!(!ginger_can(big));
    assert!(ginger_can(hasty));
    assert!(
        declare_blockers(
            &catalog,
            &mut ginger_state,
            B,
            &[BlockAssignment {
                blocker: big,
                attacker: ginger,
            }],
        )
        .is_err()
    );

    // Questing Beast declaration rule: can't be blocked by creatures with power <= 2.
    let mut power_state = game.snapshot().restore(&catalog).unwrap();
    add_declaration_restriction_until_end_of_turn(
        &mut power_state,
        &catalog,
        ginger,
        DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum: 2 },
    )
    .unwrap();
    let power_offers = blocker_offers(&catalog, &power_state, B).unwrap();
    let power_can = |blocker| {
        power_offers
            .iter()
            .any(|row| row.blocker == blocker && row.attackers.contains(&ginger))
    };
    assert!(!power_can(small));
    assert!(!power_can(hasty));
    assert!(power_can(big));
}

#[test]
fn v6_dual_role_planeswalker_battle_aims_and_combat_damage_routing() {
    use _np_rules_native::game::combat::{
        AttackedPermanentKind, CombatDamageTraits, DamageRecipientKind, attack_aim_option_id,
        compute_damage_outcome_for_recipient, parse_attack_aim_option_id,
    };
    use _np_rules_native::game::state::ObjectId;

    let hybrid_id = "40000000-0000-4000-8000-000000000201";
    let mut hybrid_card = v6_creature(
        hybrid_id,
        "Dual Role Permanent",
        &["planeswalker", "battle"],
        0,
        0,
        true,
        &["blue"],
        &[],
        vec![json!({
            "id": format!("{hybrid_id}:entry:front:loyalty"),
            "kind": {
                "kind": "entry",
                "rule": {
                    "kind": "intrinsic_counter",
                    "counter": "loyalty",
                    "amount": 4,
                    "required_type": "planeswalker"
                }
            },
            "targets": [],
            "instructions": []
        })],
    );
    hybrid_card["power"] = Value::Null;
    hybrid_card["toughness"] = Value::Null;
    let catalog = build_v6_catalog(vec![hybrid_card]);
    assert!(catalog.card(hybrid_id).is_some());

    let hybrid = ObjectRef {
        id: ObjectId(42),
        incarnation: 3,
    };
    let pw_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Planeswalker);
    let battle_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Battle);
    assert_ne!(pw_id, battle_id);
    assert_eq!(
        parse_attack_aim_option_id(&pw_id),
        Some((hybrid, AttackedPermanentKind::Planeswalker))
    );
    assert_eq!(
        parse_attack_aim_option_id(&battle_id),
        Some((hybrid, AttackedPermanentKind::Battle))
    );
    assert_eq!(parse_attack_aim_option_id("aim:42:3:player"), None);
    assert_eq!(parse_attack_aim_option_id("aim:42:3:battle:extra"), None);

    let traits = CombatDamageTraits {
        deathtouch: true,
        lifelink: true,
        ..CombatDamageTraits::default()
    };
    let pw_hit = compute_damage_outcome_for_recipient(
        traits,
        DamageTarget::Object(hybrid),
        DamageRecipientKind::PLANESWALKER,
        3,
        true,
    );
    assert_eq!(pw_hit.loyalty_counters_removed, 3);
    assert_eq!(pw_hit.defense_counters_removed, 0);
    assert_eq!(pw_hit.lifelink_gain, 3);

    let battle_hit = compute_damage_outcome_for_recipient(
        traits,
        DamageTarget::Object(hybrid),
        DamageRecipientKind::BATTLE,
        4,
        true,
    );
    assert_eq!(battle_hit.defense_counters_removed, 4);
    assert_eq!(battle_hit.loyalty_counters_removed, 0);

    let triple_hit = compute_damage_outcome_for_recipient(
        traits,
        DamageTarget::Object(hybrid),
        DamageRecipientKind {
            creature: true,
            planeswalker: true,
            battle: true,
        },
        2,
        true,
    );
    assert_eq!(triple_hit.marked_damage, 2);
    assert!(triple_hit.deathtouch_mark);
    assert_eq!(triple_hit.loyalty_counters_removed, 2);
    assert_eq!(triple_hit.defense_counters_removed, 2);
}

#[test]
fn v6_goad_expiry_serde_and_live_game_default_state() {
    use _np_rules_native::game::state::GoadExpiry;

    for expiry in [
        GoadExpiry::NextTurn { turns_begun: 2 },
        GoadExpiry::RestOfGame,
    ] {
        let encoded = serde_json::to_value(expiry).unwrap();
        assert_eq!(serde_json::from_value::<GoadExpiry>(encoded).unwrap(), expiry);
    }

    let body_id = "40000000-0000-4000-8000-000000000301";
    let catalog = build_v6_catalog(vec![v6_creature(
        body_id,
        "Ordinary Body",
        &["creature"],
        2,
        2,
        false,
        &[],
        &[],
        vec![],
    )]);
    let game = fixture(catalog, &[40, 40], vec![battlefield(body_id, A, A, false)]);
    let body = object(&game, A, body_id);
    let snapshot = game.snapshot();
    assert!(!snapshot.state().is_goaded(body));
    assert!(!snapshot.state().is_goaded_by(body, B));
    assert!(snapshot.state().object(body).unwrap().goad_designations().is_empty());
}

#[test]
fn v6_first_strike_and_double_strike_execute_two_damage_steps() {
    let first_id = "40000000-0000-4000-8000-000000000401";
    let double_id = "40000000-0000-4000-8000-000000000402";
    let body_id = "40000000-0000-4000-8000-000000000403";
    let catalog = build_v6_catalog(vec![
        v6_creature(first_id, "First Striker", &["creature"], 2, 1, false, &["white"], &["first_strike"], vec![]),
        v6_creature(double_id, "Double Striker", &["creature"], 1, 1, false, &["red"], &["double_strike"], vec![]),
        v6_creature(body_id, "Ordinary Blocker", &["creature"], 2, 2, false, &[], &[], vec![]),
    ]);
    let mut game = fixture(
        catalog,
        &[40, 40],
        vec![
            battlefield(first_id, A, A, false),
            battlefield(double_id, A, A, false),
            battlefield(body_id, B, B, false),
        ],
    );
    let first = object(&game, A, first_id);
    let double = object(&game, A, double_id);
    let blocker = object(&game, B, body_id);
    attack(&mut game, &[(first, B), (double, B)]);
    block(&mut game, &[(blocker, first)]);

    advance_to_damage(&mut game);
    assert_eq!(public_damage_step(game.snapshot().state()), (1, true));
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 39);
    assert_eq!(
        game.snapshot().state().card(blocker.id).unwrap().zone,
        Zone::Graveyard
    );
    assert_eq!(game.snapshot().state().object(first).unwrap().marked_damage, 0);

    advance_next_damage(&mut game);
    assert_eq!(public_damage_step(game.snapshot().state()), (2, false));
    assert_eq!(game.snapshot().state().player(B).unwrap().life, 38);
    assert_eq!(game.snapshot().state().object(first).unwrap().zone, Zone::Battlefield);
}

#[test]
fn v6_trample_deathtouch_against_indestructible_needs_only_one_lethal_damage() {
    let attacker_id = "40000000-0000-4000-8000-000000000501";
    let blocker_id = "40000000-0000-4000-8000-000000000502";
    let catalog = build_v6_catalog(vec![
        v6_creature(
            attacker_id,
            "Trample Deathtouch",
            &["creature"],
            4,
            2,
            false,
            &["green"],
            &["trample", "deathtouch"],
            vec![],
        ),
        v6_creature(
            blocker_id,
            "Indestructible Wall",
            &["creature"],
            1,
            4,
            false,
            &["white"],
            &["indestructible"],
            vec![],
        ),
    ]);
    let mut game = fixture(
        catalog,
        &[40, 40],
        vec![
            battlefield(attacker_id, A, A, false),
            battlefield(blocker_id, B, B, false),
        ],
    );
    let attacker = object(&game, A, attacker_id);
    let blocker = object(&game, B, blocker_id);
    attack(&mut game, &[(attacker, B)]);
    block(&mut game, &[(blocker, attacker)]);
    advance_to_offer(&mut game, &Action::AssignCombatDamage);

    let decision = game.observe(Viewer::Seat(A)).unwrap().decision.unwrap();
    let slots = &decision.offers[0].choices;
    let player_slot = slots
        .iter()
        .find(|slot| slot.id.contains(":player:"))
        .unwrap();
    let blocker_slot = slots
        .iter()
        .find(|slot| slot.id.contains(":object:"))
        .unwrap();

    // Assigning 0 to the blocker and 4 to the defending player violates trample+deathtouch.
    let mut illegal = command(&game, &Action::AssignCombatDamage);
    illegal.selection.choices = vec![
        ChoiceInput {
            slot: blocker_slot.id.clone(),
            values: vec![ChoiceValue::Number { value: 0 }],
        },
        ChoiceInput {
            slot: player_slot.id.clone(),
            values: vec![ChoiceValue::Number { value: 4 }],
        },
    ];
    let before = snapshot_bytes(&game);
    assert!(game.submit(&illegal).is_err());
    assert_eq!(snapshot_bytes(&game), before);

    // Deathtouch makes 1 damage lethal even against indestructible toughness 4 (CR 702.2c / 702.19b).
    let mut legal = command(&game, &Action::AssignCombatDamage);
    legal.selection.choices = vec![
        ChoiceInput {
            slot: blocker_slot.id.clone(),
            values: vec![ChoiceValue::Number { value: 1 }],
        },
        ChoiceInput {
            slot: player_slot.id.clone(),
            values: vec![ChoiceValue::Number { value: 3 }],
        },
    ];
    game.submit(&legal).unwrap();
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(B).unwrap().life, 37);
    let saved_blocker = state.object(blocker).unwrap();
    assert_eq!(saved_blocker.zone, Zone::Battlefield);
    assert_eq!(saved_blocker.marked_damage, 1);
    assert!(!saved_blocker.deathtouch_damage);
}

#[test]
fn v6_lifelink_infect_wither_toxic_and_commander_combat_damage() {
    use _np_rules_native::game::combat::{
        CombatDamageTraits, DamageOutcomeBreakdown, compute_damage_outcome_breakdown,
    };
    use _np_rules_native::game::state::{CommanderDesignationId, ObjectId, PhysicalCardId};

    let designation = CommanderDesignationId(PhysicalCardId(9));
    let traits = CombatDamageTraits {
        lifelink: true,
        infect: true,
        toxic: 2,
        commander: Some(designation),
        ..CombatDamageTraits::default()
    };
    let player_hit = compute_damage_outcome_breakdown(traits, DamageTarget::Player(B), 3, true);
    assert_eq!(player_hit.life_loss, 0);
    assert_eq!(player_hit.poison_counters, 5);
    assert_eq!(player_hit.lifelink_gain, 3);
    assert_eq!(player_hit.commander_damage, Some((designation, 3)));

    let noncombat = compute_damage_outcome_breakdown(traits, DamageTarget::Player(B), 3, false);
    assert_eq!(noncombat.poison_counters, 3);
    assert_eq!(noncombat.commander_damage, None);

    let wither_hit = compute_damage_outcome_breakdown(
        CombatDamageTraits {
            wither: true,
            deathtouch: true,
            ..CombatDamageTraits::default()
        },
        DamageTarget::Object(ObjectRef {
            id: ObjectId(7),
            incarnation: 1,
        }),
        2,
        true,
    );
    assert_eq!(wither_hit.marked_damage, 0);
    assert_eq!(wither_hit.minus_one_counters, 2);
    assert!(!wither_hit.deathtouch_mark);
    assert_eq!(
        compute_damage_outcome_breakdown(traits, DamageTarget::Player(B), 0, true),
        DamageOutcomeBreakdown::default()
    );

    let cmd_id = "40000000-0000-4000-8000-000000000601";
    let catalog = build_v6_catalog(vec![v6_creature(
        cmd_id,
        "Lifelink Commander",
        &["creature"],
        3,
        3,
        true,
        &["white"],
        &["lifelink"],
        vec![],
    )]);
    let mut game = fixture(catalog, &[40, 40], vec![battlefield(cmd_id, A, A, true)]);
    let commander = object(&game, A, cmd_id);
    let physical = game
        .snapshot()
        .state()
        .object(commander)
        .unwrap()
        .commander
        .unwrap();
    attack(&mut game, &[(commander, B)]);
    advance_to_damage(&mut game);
    let snapshot = game.snapshot();
    let state = snapshot.state();
    assert_eq!(state.player(A).unwrap().life, 43);
    assert_eq!(state.player(B).unwrap().life, 37);
    assert_eq!(state.player(B).unwrap().commander_damage.get(&physical), Some(&3));
}

#[test]
fn v6_sweep2_attack_tax_scopes_quotes_and_affordability() {
    use _np_rules_native::game::combat::restrictions::{
        AttackTaxQuote, AttackTaxScope, AttackTaxSource, attack_tax_per_attacker,
        calculate_attack_tax, can_afford_attack_tax, ghostly_prison_tax, propaganda_tax,
        sphere_of_safety_tax,
    };
    use _np_rules_native::game::combat::{
        AttackAssignment, AttackedObject, AttackedPermanent, AttackedPermanentKind,
    };
    use _np_rules_native::game::state::ObjectId;

    let prison = ghostly_prison_tax(B);
    let prop = propaganda_tax(B);
    let sphere = sphere_of_safety_tax(B, 3);
    let battle_tax = AttackTaxSource {
        defender: B,
        scope: AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
        generic_mana_per_attacker: 1,
    };
    let taxes = [prison, prop, sphere, battle_tax];

    let player_b = AttackRecipient::Player(B);
    let pw_b = AttackRecipient::Object(AttackedObject {
        permanent: AttackedPermanent {
            object: ObjectRef {
                id: ObjectId(10),
                incarnation: 1,
            },
            kind: AttackedPermanentKind::Planeswalker,
        },
        defending_player: B,
    });
    let battle_b = AttackRecipient::Object(AttackedObject {
        permanent: AttackedPermanent {
            object: ObjectRef {
                id: ObjectId(11),
                incarnation: 1,
            },
            kind: AttackedPermanentKind::Battle,
        },
        defending_player: B,
    });
    let player_c = AttackRecipient::Player(C);

    // Ghostly Prison + Propaganda tax only Player(B); Sphere adds 3 on Player/PW; battle_tax adds 1 on all 3.
    assert_eq!(attack_tax_per_attacker(&taxes, player_b), 2 + 2 + 3 + 1);
    assert_eq!(attack_tax_per_attacker(&taxes, pw_b), 3 + 1);
    assert_eq!(attack_tax_per_attacker(&taxes, battle_b), 1);
    // Defender isolation: Seat C is untaxed.
    assert_eq!(attack_tax_per_attacker(&taxes, player_c), 0);

    let assignments = [
        AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            defender: B,
            permanent: None,
        },
        AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            defender: B,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(10),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        },
        AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            defender: B,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(11),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            }),
        },
        AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            defender: C,
            permanent: None,
        },
    ];

    let quote = calculate_attack_tax(&taxes, &assignments);
    assert_eq!(
        quote,
        AttackTaxQuote {
            generic_mana: 13,
            taxed_attackers: 3,
        }
    );
    assert!(can_afford_attack_tax(&taxes, &assignments, 13));
    assert!(!can_afford_attack_tax(&taxes, &assignments, 12));

    let rt: AttackTaxSource =
        serde_json::from_value(serde_json::to_value(battle_tax).unwrap()).unwrap();
    assert_eq!(rt, battle_tax);
}

#[test]
fn v6_sweep2_combat_damage_breakdown_infect_wither_toxic_and_lifelink() {
    use _np_rules_native::game::combat::{
        CombatDamageTraits, DamageRecipientKind, compute_damage_outcome_for_recipient,
    };
    use _np_rules_native::game::state::ObjectId;

    let player = DamageTarget::Player(B);
    let obj = DamageTarget::Object(ObjectRef {
        id: ObjectId(42),
        incarnation: 1,
    });

    let infect_toxic = CombatDamageTraits {
        deathtouch: true,
        lifelink: true,
        infect: true,
        toxic: 2,
        ..CombatDamageTraits::default()
    };
    // Combat hit on player: infect replaces life loss with poison, plus toxic 2, plus lifelink gain.
    let combat_player = compute_damage_outcome_for_recipient(
        infect_toxic,
        player,
        DamageRecipientKind::default(),
        3,
        true,
    );
    assert_eq!(combat_player.life_loss, 0);
    assert_eq!(combat_player.poison_counters, 5);
    assert_eq!(combat_player.lifelink_gain, 3);

    // Noncombat hit on player: toxic does NOT trigger outside combat; infect still deals poison.
    let noncombat_player = compute_damage_outcome_for_recipient(
        infect_toxic,
        player,
        DamageRecipientKind::default(),
        3,
        false,
    );
    assert_eq!(noncombat_player.poison_counters, 3);
    assert_eq!(noncombat_player.life_loss, 0);

    // Zero damage produces zero outcome.
    assert_eq!(
        compute_damage_outcome_for_recipient(
            infect_toxic,
            player,
            DamageRecipientKind::default(),
            0,
            true
        ),
        Default::default()
    );

    // Wither vs creature places -1/-1 counters instead of marked damage or deathtouch mark.
    let wither = CombatDamageTraits {
        deathtouch: true,
        wither: true,
        ..CombatDamageTraits::default()
    };
    let creature_hit =
        compute_damage_outcome_for_recipient(wither, obj, DamageRecipientKind::CREATURE, 2, true);
    assert_eq!(creature_hit.minus_one_counters, 2);
    assert_eq!(creature_hit.marked_damage, 0);
    assert!(!creature_hit.deathtouch_mark);

    // Planeswalker and Battle counter removal.
    let pw_hit = compute_damage_outcome_for_recipient(
        wither,
        obj,
        DamageRecipientKind::PLANESWALKER,
        4,
        true,
    );
    assert_eq!(pw_hit.loyalty_counters_removed, 4);
    let battle_hit =
        compute_damage_outcome_for_recipient(wither, obj, DamageRecipientKind::BATTLE, 3, true);
    assert_eq!(battle_hit.defense_counters_removed, 3);
}

#[test]
fn b04_attack_tax_payment_restricted_mana_and_insufficient_rejection() {
    use _np_rules_native::game::combat::restrictions::{
        AttackTaxScope, AttackTaxSource, attack_tax_per_attacker, ghostly_prison_tax,
    };
    use _np_rules_native::game::combat::{AttackAssignment, attacker_offers, declare_attackers};

    let pin = "1".repeat(64);
    let prison_id = "40000000-0000-4000-8000-000000000701";
    let sphere_id = "40000000-0000-4000-8000-000000000702";
    let body_id = "40000000-0000-4000-8000-000000000703";
    let forest_id = "40000000-0000-4000-8000-000000000704";

    let mut prison = v6_creature(
        prison_id,
        "Ghostly Prison Proxy",
        &["enchantment"],
        0,
        0,
        false,
        &["white"],
        &[],
        vec![json!({
            "id": format!("{prison_id}:static:front:tax"),
            "kind": {
                "kind": "attack_tax",
                "scope": "player_only",
                "generic_per_attacker": 2
            },
            "targets": [],
            "instructions": []
        })],
    );
    prison["power"] = Value::Null;
    prison["toughness"] = Value::Null;

    let mut sphere = v6_creature(
        sphere_id,
        "Sphere of Safety Proxy",
        &["enchantment"],
        0,
        0,
        false,
        &["white"],
        &[],
        vec![json!({
            "id": format!("{sphere_id}:static:front:tax"),
            "kind": {
                "kind": "attack_tax",
                "scope": "player_or_planeswalker",
                "enchantment_count": true
            },
            "targets": [],
            "instructions": []
        })],
    );
    sphere["power"] = Value::Null;
    sphere["toughness"] = Value::Null;

    let forest = json!({
        "id": forest_id,
        "name": "Forest",
        "card_types": ["land"],
        "legendary": false,
        "basic": true,
        "token": false,
        "subtypes": ["forest"],
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": null,
        "abilities": [{
            "id": format!("{forest_id}:mana:front:0"),
            "kind": {
                "kind": "activated",
                "activation": {
                    "timing": "priority",
                    "cost": {
                        "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                        "tap_source": true,
                        "sacrifice_source": false
                    },
                    "result": {
                        "kind": "mana",
                        "value": { "kind": "fixed_bundle", "value": [0, 0, 0, 0, 1, 0] }
                    }
                }
            },
            "targets": [],
            "instructions": []
        }],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    });

    let catalog = build_v6_catalog(vec![
        prison,
        sphere,
        v6_creature(body_id, "Taxed Attacker", &["creature"], 2, 2, false, &[], &[], vec![]),
        forest,
    ]);

    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40, 40],
        vec![
            battlefield(body_id, A, A, false),
            battlefield(body_id, A, A, false),
            battlefield(forest_id, A, A, false),
            battlefield(prison_id, B, B, false),
        ],
    );
    let attackers: Vec<_> = game
        .snapshot()
        .state()
        .cards()
        .filter(|card| card.definition == body_id && card.controller == A)
        .map(|card| card.reference())
        .collect();
    let [atk1, atk2] = *attackers.as_slice() else {
        panic!("expected two attackers");
    };
    let forest_ref = object(&game, A, forest_id);

    advance_to_offer(&mut game, &Action::DeclareAttackers);
    assert_eq!(
        game.snapshot().state().combat().attack_taxes(),
        &[ghostly_prison_tax(B)]
    );

    // Zero mana: Seat B is excluded from attacker_offers and rejected on live submit.
    let zero_offers = attacker_offers(&catalog, game.snapshot().state(), A).unwrap();
    for option in &zero_offers {
        assert!(!option.aims.contains(&AttackRecipient::Player(B)));
        assert!(option.aims.contains(&AttackRecipient::Player(C)));
    }
    let before = snapshot_bytes(&game);
    let mut illegal = command(&game, &Action::DeclareAttackers);
    select_target(&mut illegal, atk1, Target::Player { seat: B });
    assert!(game.submit(&illegal).is_err());
    assert_eq!(snapshot_bytes(&game), before);

    // Restricted creature-spell-only mana cannot satisfy attack taxes.
    let mut restricted_json = serde_json::to_value(game.snapshot()).unwrap();
    restricted_json["state"]["players"][0]["mana"] = json!([0, 0, 0, 0, 2, 0]);
    restricted_json["state"]["players"][0]["mana_lots"] = json!([{
        "source": forest_ref,
        "bundle": [0, 0, 0, 0, 2, 0],
        "restriction": "creature_spell_only"
    }]);
    let restricted_snapshot: Snapshot = serde_json::from_value(restricted_json).unwrap();
    let mut restricted_state = restricted_snapshot.restore(&catalog).unwrap();
    let restricted_offers = attacker_offers(&catalog, &restricted_state, A).unwrap();
    for option in &restricted_offers {
        assert!(!option.aims.contains(&AttackRecipient::Player(B)));
    }
    assert!(
        declare_attackers(
            &catalog,
            &mut restricted_state,
            A,
            &[AttackAssignment {
                attacker: atk1,
                defender: B,
                permanent: None,
            }],
        )
        .is_err()
    );
    assert_eq!(restricted_state.player(A).unwrap().mana, [0, 0, 0, 0, 2, 0]);
    assert!(!restricted_state.combat().attackers_declared());

    // Three unrestricted mana (1W + 2G): attacking B with two creatures (4 owed) fails atomically;
    // attacking B with one and C with one (2 owed) pays W first then G.
    let mut funded_json = serde_json::to_value(game.snapshot()).unwrap();
    funded_json["state"]["players"][0]["mana"] = json!([1, 0, 0, 0, 2, 0]);
    funded_json["state"]["players"][0]["mana_lots"] = json!([]);
    let funded_snapshot: Snapshot = serde_json::from_value(funded_json).unwrap();
    let mut funded_state = funded_snapshot.restore(&catalog).unwrap();
    assert!(
        declare_attackers(
            &catalog,
            &mut funded_state,
            A,
            &[
                AttackAssignment {
                    attacker: atk1,
                    defender: B,
                    permanent: None,
                },
                AttackAssignment {
                    attacker: atk2,
                    defender: B,
                    permanent: None,
                },
            ],
        )
        .is_err()
    );
    assert_eq!(funded_state.player(A).unwrap().mana, [1, 0, 0, 0, 2, 0]);
    assert!(!funded_state.combat().attackers_declared());
    assert!(!funded_state.object(atk1).unwrap().tapped);
    assert!(!funded_state.object(atk2).unwrap().tapped);

    declare_attackers(
        &catalog,
        &mut funded_state,
        A,
        &[
            AttackAssignment {
                attacker: atk1,
                defender: B,
                permanent: None,
            },
            AttackAssignment {
                attacker: atk2,
                defender: C,
                permanent: None,
            },
        ],
    )
    .unwrap();
    assert_eq!(funded_state.player(A).unwrap().mana, [0, 0, 0, 0, 1, 0]);
    assert!(funded_state.combat().attackers_declared());
    assert!(funded_state.object(atk1).unwrap().tapped);
    assert!(funded_state.object(atk2).unwrap().tapped);

    // Sphere of Safety scales with Seat B's live enchantments (Prison + Sphere = 2).
    let mut sphere_game = fixture(
        catalog,
        &[40, 40, 40],
        vec![
            battlefield(body_id, A, A, false),
            battlefield(prison_id, B, B, false),
            battlefield(sphere_id, B, B, false),
        ],
    );
    advance_to_offer(&mut sphere_game, &Action::DeclareAttackers);
    let sphere_snap = sphere_game.snapshot();
    let taxes = sphere_snap.state().combat().attack_taxes();
    assert_eq!(taxes.len(), 2);
    assert!(taxes.contains(&AttackTaxSource {
        defender: B,
        scope: AttackTaxScope::PlayerOnly,
        generic_mana_per_attacker: 2,
    }));
    assert!(taxes.contains(&AttackTaxSource {
        defender: B,
        scope: AttackTaxScope::PlayerOrPlaneswalker,
        generic_mana_per_attacker: 2,
    }));
    assert_eq!(attack_tax_per_attacker(taxes, AttackRecipient::Player(B)), 4);
    assert_eq!(attack_tax_per_attacker(taxes, AttackRecipient::Player(C)), 0);
}

#[test]
fn b04_flanking_penalizes_non_flanking_blocker_and_stacks_multiple_instances() {
    use _np_rules_native::game::artifacts::{CardType, Keyword};
    use _np_rules_native::game::combat::declaration_rules::{
        flanking_trigger_count, has_flanking,
    };
    use _np_rules_native::game::layers::{CharacteristicFacts, current_characteristics};
    use _np_rules_native::game::state::ObjectId;

    let flanker_id = "40000000-0000-4000-8000-000000000801";
    let plain_id = "40000000-0000-4000-8000-000000000802";
    let catalog = build_v6_catalog(vec![
        v6_creature(
            flanker_id,
            "Flanking Knight",
            &["creature"],
            2,
            2,
            false,
            &["white"],
            &["flanking"],
            vec![],
        ),
        v6_creature(
            plain_id,
            "Plain Blocker",
            &["creature"],
            2,
            2,
            false,
            &[],
            &[],
            vec![],
        ),
    ]);

    // Non-flanking blocker gets -1/-1 until end of turn, so it dies while the flanker survives.
    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(flanker_id, A, A, false),
            battlefield(plain_id, B, B, false),
        ],
    );
    let flanker = object(&game, A, flanker_id);
    let plain = object(&game, B, plain_id);
    attack(&mut game, &[(flanker, B)]);
    block(&mut game, &[(plain, flanker)]);
    let post_block = game.snapshot();
    let plain_facts = current_characteristics(post_block.state(), &catalog, plain)
        .unwrap()
        .unwrap();
    let flanker_facts = current_characteristics(post_block.state(), &catalog, flanker)
        .unwrap()
        .unwrap();
    assert_eq!((plain_facts.power, plain_facts.toughness), (Some(1), Some(1)));
    assert_eq!((flanker_facts.power, flanker_facts.toughness), (Some(2), Some(2)));
    advance_to_damage(&mut game);
    let after = game.snapshot();
    assert_eq!(after.state().object(flanker).unwrap().zone, Zone::Battlefield);
    assert_eq!(after.state().object(flanker).unwrap().marked_damage, 1);
    assert_eq!(after.state().card(plain.id).unwrap().zone, Zone::Graveyard);

    // Blocker with flanking does not trigger attacker's flanking; both 2/2 creatures trade.
    let mut mirror = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(flanker_id, A, A, false),
            battlefield(flanker_id, B, B, false),
        ],
    );
    let atk = object(&mirror, A, flanker_id);
    let blk = object(&mirror, B, flanker_id);
    attack(&mut mirror, &[(atk, B)]);
    block(&mut mirror, &[(blk, atk)]);
    let mirror_post_block = mirror.snapshot();
    let blk_facts = current_characteristics(mirror_post_block.state(), &catalog, blk)
        .unwrap()
        .unwrap();
    assert_eq!((blk_facts.power, blk_facts.toughness), (Some(2), Some(2)));
    advance_to_damage(&mut mirror);
    let mirror_after = mirror.snapshot();
    assert_eq!(mirror_after.state().card(atk.id).unwrap().zone, Zone::Graveyard);
    assert_eq!(mirror_after.state().card(blk.id).unwrap().zone, Zone::Graveyard);

    // Multiple instances of flanking stack against a non-flanking blocker (CR 702.25a-b).
    let double_flanker = CharacteristicFacts {
        reference: ObjectRef {
            id: ObjectId(901),
            incarnation: 1,
        },
        zone: Zone::Battlefield,
        controller: A,
        name: "Double Flanker".into(),
        types: vec![CardType::Creature],
        subtypes: Vec::new(),
        all_creature_types: false,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        colors: Vec::new(),
        mana_value: Some(2),
        power: Some(2),
        toughness: Some(2),
        keywords: vec![Keyword::Flanking, Keyword::Flanking],
        protection: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        toxic_value: 0,
        declaration_rules: Vec::new(),
        band_qualities: Vec::new(),
    };
    assert!(has_flanking(&double_flanker));
    assert_eq!(flanking_trigger_count(&double_flanker, &plain_facts), 2);
    assert_eq!(flanking_trigger_count(&double_flanker, &blk_facts), 0);
}

#[test]
fn b04_evasion_pairs_live_blocker_offers_and_rejections() {
    use _np_rules_native::game::combat::blocker_offers;
    use _np_rules_native::game::combat::declaration_rules::{
        BlockRejection, block_evasion_rejection,
    };
    use _np_rules_native::game::layers::current_characteristics;

    let pin = "1".repeat(64);
    let vanilla_id = "40000000-0000-4000-8000-000000000901";
    let shadow_id = "40000000-0000-4000-8000-000000000902";
    let horse_id = "40000000-0000-4000-8000-000000000903";
    let fear_id = "40000000-0000-4000-8000-000000000904";
    let intimidate_id = "40000000-0000-4000-8000-000000000905";
    let skulk_id = "40000000-0000-4000-8000-000000000906";
    let swampwalk_id = "40000000-0000-4000-8000-000000000907";
    let ground_id = "40000000-0000-4000-8000-000000000908";
    let big_id = "40000000-0000-4000-8000-000000000909";
    let black_id = "40000000-0000-4000-8000-00000000090a";
    let red_id = "40000000-0000-4000-8000-00000000090b";
    let artifact_id = "40000000-0000-4000-8000-00000000090c";
    let swamp_id = "40000000-0000-4000-8000-00000000090d";

    let swamp = json!({
        "id": swamp_id,
        "name": "Swamp",
        "card_types": ["land"],
        "legendary": false,
        "basic": true,
        "token": false,
        "subtypes": ["swamp"],
        "power": null,
        "toughness": null,
        "keywords": [],
        "colors": [],
        "color_identity": [],
        "mana_cost": null,
        "abilities": [{
            "id": format!("{swamp_id}:mana:front:0"),
            "kind": {
                "kind": "activated",
                "activation": {
                    "timing": "priority",
                    "cost": {
                        "mana": { "generic": 0, "colored": [0, 0, 0, 0, 0, 0] },
                        "tap_source": true,
                        "sacrifice_source": false
                    },
                    "result": {
                        "kind": "mana",
                        "value": { "kind": "fixed_bundle", "value": [0, 0, 1, 0, 0, 0] }
                    }
                }
            },
            "targets": [],
            "instructions": []
        }],
        "source": {
            "oracle_source_hash": pin,
            "rulings_source_hash": pin,
            "card_program_fingerprint": pin,
            "commander_legal": true
        }
    });

    let catalog = build_v6_catalog(vec![
        v6_creature(vanilla_id, "Vanilla", &["creature"], 2, 2, false, &[], &[], vec![]),
        v6_creature(shadow_id, "Shadow Body", &["creature"], 2, 2, false, &[], &["shadow"], vec![]),
        v6_creature(horse_id, "Horsemanship Body", &["creature"], 2, 2, false, &[], &["horsemanship"], vec![]),
        v6_creature(fear_id, "Fear Body", &["creature"], 2, 2, false, &["black"], &["fear"], vec![]),
        v6_creature(intimidate_id, "Intimidate Body", &["creature"], 2, 2, false, &["red"], &["intimidate"], vec![]),
        v6_creature(skulk_id, "Skulk Body", &["creature"], 2, 2, false, &[], &["skulk"], vec![]),
        v6_creature(swampwalk_id, "Swampwalk Body", &["creature"], 2, 2, false, &[], &["swampwalk"], vec![]),
        v6_creature(ground_id, "Green Blocker", &["creature"], 2, 2, false, &["green"], &[], vec![]),
        v6_creature(big_id, "Big Green Blocker", &["creature"], 3, 3, false, &["green"], &[], vec![]),
        v6_creature(black_id, "Black Blocker", &["creature"], 2, 2, false, &["black"], &[], vec![]),
        v6_creature(red_id, "Red Blocker", &["creature"], 2, 2, false, &["red"], &[], vec![]),
        v6_creature(artifact_id, "Artifact Blocker", &["artifact", "creature"], 2, 2, false, &[], &[], vec![]),
        swamp,
    ]);

    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(vanilla_id, A, A, false),
            battlefield(shadow_id, A, A, false),
            battlefield(horse_id, A, A, false),
            battlefield(fear_id, A, A, false),
            battlefield(intimidate_id, A, A, false),
            battlefield(skulk_id, A, A, false),
            battlefield(swampwalk_id, A, A, false),
            battlefield(ground_id, B, B, false),
            battlefield(big_id, B, B, false),
            battlefield(shadow_id, B, B, false),
            battlefield(horse_id, B, B, false),
            battlefield(black_id, B, B, false),
            battlefield(red_id, B, B, false),
            battlefield(artifact_id, B, B, false),
            battlefield(swamp_id, B, B, false),
        ],
    );
    let vanilla_atk = object(&game, A, vanilla_id);
    let shadow_atk = object(&game, A, shadow_id);
    let horse_atk = object(&game, A, horse_id);
    let fear_atk = object(&game, A, fear_id);
    let intimidate_atk = object(&game, A, intimidate_id);
    let skulk_atk = object(&game, A, skulk_id);
    let swampwalk_atk = object(&game, A, swampwalk_id);
    let ground_blk = object(&game, B, ground_id);
    let big_blk = object(&game, B, big_id);
    let shadow_blk = object(&game, B, shadow_id);
    let horse_blk = object(&game, B, horse_id);
    let black_blk = object(&game, B, black_id);
    let red_blk = object(&game, B, red_id);
    let artifact_blk = object(&game, B, artifact_id);

    attack(
        &mut game,
        &[
            (vanilla_atk, B),
            (shadow_atk, B),
            (horse_atk, B),
            (fear_atk, B),
            (intimidate_atk, B),
            (skulk_atk, B),
            (swampwalk_atk, B),
        ],
    );
    advance_to_offer(&mut game, &Action::DeclareBlockers);

    let snap = game.snapshot();
    let offers = blocker_offers(&catalog, snap.state(), B).unwrap();
    let can_block = |blocker, attacker| {
        offers
            .iter()
            .any(|row| row.blocker == blocker && row.attackers.contains(&attacker))
    };

    // Shadow: only shadow <-> shadow.
    assert!(can_block(shadow_blk, shadow_atk));
    assert!(!can_block(ground_blk, shadow_atk));
    assert!(!can_block(shadow_blk, vanilla_atk));

    // Horsemanship: one-way evasion; horsemanship blocker can still block non-horsemanship.
    assert!(can_block(horse_blk, horse_atk));
    assert!(!can_block(ground_blk, horse_atk));
    assert!(!can_block(shadow_blk, horse_atk));
    assert!(can_block(horse_blk, vanilla_atk));

    // Fear: only black or artifact creatures.
    assert!(can_block(black_blk, fear_atk));
    assert!(can_block(artifact_blk, fear_atk));
    assert!(!can_block(ground_blk, fear_atk));
    assert!(!can_block(red_blk, fear_atk));

    // Intimidate: only creatures sharing a color (red) or artifacts.
    assert!(can_block(red_blk, intimidate_atk));
    assert!(can_block(artifact_blk, intimidate_atk));
    assert!(!can_block(ground_blk, intimidate_atk));
    assert!(!can_block(black_blk, intimidate_atk));

    // Skulk: power <= attacker power (2 <= 2 allowed; 3 > 2 forbidden).
    assert!(can_block(ground_blk, skulk_atk));
    assert!(!can_block(big_blk, skulk_atk));
    assert!(can_block(big_blk, vanilla_atk));

    // Swampwalk: unblockable while B controls a Swamp.
    for blocker in [ground_blk, big_blk, shadow_blk, horse_blk, black_blk, red_blk, artifact_blk] {
        assert!(!can_block(blocker, swampwalk_atk));
    }

    // Live illegal block submissions reject and roll back cleanly.
    for (blocker, attacker) in [(big_blk, skulk_atk), (ground_blk, shadow_atk)] {
        let before = snapshot_bytes(&game);
        let mut illegal = command(&game, &Action::DeclareBlockers);
        select_target(&mut illegal, blocker, Target::Object { object: attacker });
        assert!(game.submit(&illegal).is_err());
        assert_eq!(snapshot_bytes(&game), before);
    }

    let sw_facts = current_characteristics(snap.state(), &catalog, swampwalk_atk)
        .unwrap()
        .unwrap();
    let gr_facts = current_characteristics(snap.state(), &catalog, ground_blk)
        .unwrap()
        .unwrap();
    assert_eq!(
        block_evasion_rejection(&sw_facts, &gr_facts, &BTreeSet::from(["swamp".to_owned()])),
        Some(BlockRejection::Landwalk("Swamp".into()))
    );

    // Without a Swamp on B's battlefield, swampwalk can be blocked normally.
    let mut no_swamp = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(swampwalk_id, A, A, false),
            battlefield(ground_id, B, B, false),
        ],
    );
    let sw = object(&no_swamp, A, swampwalk_id);
    let gr = object(&no_swamp, B, ground_id);
    attack(&mut no_swamp, &[(sw, B)]);
    advance_to_offer(&mut no_swamp, &Action::DeclareBlockers);
    let no_swamp_offers = blocker_offers(&catalog, no_swamp.snapshot().state(), B).unwrap();
    assert!(
        no_swamp_offers
            .iter()
            .any(|row| row.blocker == gr && row.attackers.contains(&sw))
    );
}

#[test]
fn b04_infect_wither_toxic_live_damage_no_double_counting() {
    use _np_rules_native::game::combat::{CombatDamageTraits, compute_damage_outcome_breakdown};
    use _np_rules_native::game::layers::current_characteristics;

    let infect_wither_id = "40000000-0000-4000-8000-000000000a01";
    let infect_toxic_id = "40000000-0000-4000-8000-000000000a02";
    let toxic_only_id = "40000000-0000-4000-8000-000000000a03";
    let wall_id = "40000000-0000-4000-8000-000000000a04";

    let catalog = build_v6_catalog(vec![
        v6_creature(
            infect_wither_id,
            "Infect Wither",
            &["creature"],
            3,
            3,
            false,
            &["black"],
            &["infect", "wither"],
            vec![],
        ),
        v6_creature(
            infect_toxic_id,
            "Infect Toxic Two",
            &["creature"],
            3,
            3,
            false,
            &["green"],
            &["infect", "toxic"],
            vec![json!({
                "id": format!("{infect_toxic_id}:static:front:toxic"),
                "kind": {
                    "kind": "qualified_continuous",
                    "modifier": {
                        "base": {
                            "recipients": {
                                "kind": "source_object",
                                "predicate": {
                                    "zones": ["battlefield"],
                                    "controller": "any",
                                    "types_all": ["creature"],
                                    "types_any": []
                                }
                            },
                            "modifier": { "power": 0, "toughness": 0, "keywords": [] }
                        },
                        "granted_abilities": [{ "kind": "toxic", "value": 2 }]
                    }
                },
                "targets": [],
                "instructions": []
            })],
        ),
        v6_creature(
            toxic_only_id,
            "Toxic One",
            &["creature"],
            2,
            2,
            false,
            &["green"],
            &["toxic"],
            vec![],
        ),
        v6_creature(wall_id, "Blocker Wall", &["creature"], 2, 4, false, &[], &[], vec![]),
    ]);

    // Infect + Wither vs blocker: exactly 3 -1/-1 counters (not 6), 0 marked damage.
    let mut blocked = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![
            battlefield(infect_wither_id, A, A, false),
            battlefield(wall_id, B, B, false),
        ],
    );
    let atk = object(&blocked, A, infect_wither_id);
    let wall = object(&blocked, B, wall_id);
    attack(&mut blocked, &[(atk, B)]);
    block(&mut blocked, &[(wall, atk)]);
    advance_to_damage(&mut blocked);
    let snap = blocked.snapshot();
    let saved_wall = snap.state().object(wall).unwrap();
    assert_eq!(saved_wall.zone, Zone::Battlefield);
    assert_eq!(saved_wall.counters.get("-1/-1"), Some(&3));
    assert_eq!(saved_wall.marked_damage, 0);
    assert!(!saved_wall.deathtouch_damage);
    let wall_facts = current_characteristics(snap.state(), &catalog, wall)
        .unwrap()
        .unwrap();
    assert_eq!((wall_facts.power, wall_facts.toughness), (Some(-1), Some(1)));

    // Infect + Wither vs player: exactly 3 poison (wither does not double poison), 0 life loss.
    let mut vs_player = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![battlefield(infect_wither_id, A, A, false)],
    );
    let atk = object(&vs_player, A, infect_wither_id);
    attack(&mut vs_player, &[(atk, B)]);
    advance_to_damage(&mut vs_player);
    assert_eq!(vs_player.snapshot().state().player(B).unwrap().life, 40);
    assert_eq!(vs_player.snapshot().state().player(B).unwrap().poison, 3);

    // Infect + Toxic(2) with printed Keyword::Toxic does not double-count the keyword (3 + 2 = 5, not 6).
    let mut it_game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![battlefield(infect_toxic_id, A, A, false)],
    );
    let it_atk = object(&it_game, A, infect_toxic_id);
    let it_facts = current_characteristics(it_game.snapshot().state(), &catalog, it_atk)
        .unwrap()
        .unwrap();
    assert_eq!(it_facts.toxic_value, 2);
    attack(&mut it_game, &[(it_atk, B)]);
    advance_to_damage(&mut it_game);
    assert_eq!(it_game.snapshot().state().player(B).unwrap().life, 40);
    assert_eq!(it_game.snapshot().state().player(B).unwrap().poison, 5);

    // Pure Toxic(1) deals normal life loss (2) plus 1 poison counter.
    let mut toxic_game = fixture(
        Arc::clone(&catalog),
        &[40, 40],
        vec![battlefield(toxic_only_id, A, A, false)],
    );
    let t_atk = object(&toxic_game, A, toxic_only_id);
    attack(&mut toxic_game, &[(t_atk, B)]);
    advance_to_damage(&mut toxic_game);
    assert_eq!(toxic_game.snapshot().state().player(B).unwrap().life, 38);
    assert_eq!(toxic_game.snapshot().state().player(B).unwrap().poison, 1);

    // Noncombat damage from Infect + Wither + Toxic(2) omits the combat-only toxic bonus.
    let noncombat = compute_damage_outcome_breakdown(
        CombatDamageTraits {
            infect: true,
            wither: true,
            toxic: 2,
            ..CombatDamageTraits::default()
        },
        DamageTarget::Player(B),
        3,
        false,
    );
    assert_eq!(noncombat.life_loss, 0);
    assert_eq!(noncombat.poison_counters, 3);
}

#[test]
fn b04_mid_combat_four_player_elimination_persists_through_save_reopen() {
    let atk_id = "40000000-0000-4000-8000-000000000b01";
    let blk_id = "40000000-0000-4000-8000-000000000b02";
    let borrowed_id = "40000000-0000-4000-8000-000000000b03";
    let catalog = build_v6_catalog(vec![
        v6_creature(atk_id, "Pod Attacker", &["creature"], 2, 2, false, &[], &[], vec![]),
        v6_creature(blk_id, "Pod Blocker", &["creature"], 1, 3, false, &[], &[], vec![]),
        v6_creature(borrowed_id, "Borrowed Creature", &["creature"], 1, 1, false, &[], &[], vec![]),
    ]);

    let mut game = fixture(
        Arc::clone(&catalog),
        &[40, 40, 40, 40],
        vec![
            battlefield(atk_id, A, A, false),
            battlefield(atk_id, A, A, false),
            battlefield(atk_id, A, A, false),
            battlefield(blk_id, C, C, false),
            battlefield(blk_id, D, D, false),
            battlefield(borrowed_id, B, C, false),
        ],
    );
    let attackers: Vec<_> = game
        .snapshot()
        .state()
        .cards()
        .filter(|card| card.definition == atk_id && card.controller == A)
        .map(|card| card.reference())
        .collect();
    let [atk_b, atk_c, atk_d] = *attackers.as_slice() else {
        panic!("expected three attackers");
    };
    let blk_c = object(&game, C, blk_id);
    let blk_d = object(&game, D, blk_id);
    let borrowed = object(&game, C, borrowed_id);

    attack(&mut game, &[(atk_b, B), (atk_c, C), (atk_d, D)]);
    // B controls no creatures (`borrowed_id` is controlled by C), so B's empty
    // blocker declaration is automatic and C receives the first prompt.
    block(&mut game, &[(blk_c, atk_c)]);
    block(&mut game, &[(blk_d, atk_d)]);

    // Pass priority from A to B inside DeclareBlockers, then B concedes mid-combat.
    for _ in 0..8 {
        if game.decision_owner() == Some(B) {
            break;
        }
        let pass = command(&game, &Action::Pass);
        game.submit(&pass).unwrap();
    }
    assert_eq!(game.decision_owner(), Some(B));
    assert_eq!(turn(game.snapshot().state()).step, Step::DeclareBlockers);

    let concede = command_matching(
        &game,
        |action| *action == Action::Concede,
        vec![ChoiceInput {
            slot: "concede".into(),
            values: vec![ChoiceValue::Option {
                id: "confirm".into(),
            }],
        }],
    );
    game.submit(&concede).unwrap();

    // Save and reopen immediately after mid-combat elimination.
    let saved: Snapshot = serde_json::from_slice(&snapshot_bytes(&game)).unwrap();
    let mut reopened = Game::restore(catalog, saved).unwrap();
    assert_eq!(snapshot_bytes(&reopened), snapshot_bytes(&game));

    for snap in [game.snapshot(), reopened.snapshot()] {
        let state = snap.state();
        assert!(!state.player(B).unwrap().in_game);
        assert!(state.player(C).unwrap().in_game);
        assert!(state.player(D).unwrap().in_game);
        assert_eq!(state.card(borrowed.id).unwrap().zone, Zone::Outside);
        assert!(!state.combat().is_attacking(atk_b));
        assert!(state.combat().is_attacking(atk_c));
        assert!(state.combat().is_attacking(atk_d));
        assert!(state.combat().is_blocking(blk_c));
        assert!(state.combat().is_blocking(blk_d));
        assert!(state.result().is_none());
    }

    advance_to_damage(&mut game);
    advance_to_damage(&mut reopened);
    assert_eq!(snapshot_bytes(&game), snapshot_bytes(&reopened));

    let final_snap = game.snapshot();
    let final_state = final_snap.state();
    assert_eq!(final_state.player(B).unwrap().life, 40);
    assert_eq!(final_state.player(C).unwrap().life, 40);
    assert_eq!(final_state.player(D).unwrap().life, 40);
    assert_eq!(final_state.object(atk_b).unwrap().marked_damage, 0);
    assert_eq!(final_state.object(atk_c).unwrap().marked_damage, 1);
    assert_eq!(final_state.object(blk_c).unwrap().marked_damage, 2);
    assert_eq!(final_state.object(atk_d).unwrap().marked_damage, 1);
    assert_eq!(final_state.object(blk_d).unwrap().marked_damage, 2);
    assert!(final_state.result().is_none());
}
