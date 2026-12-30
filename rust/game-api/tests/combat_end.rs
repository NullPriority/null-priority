mod common;

use common::sha256;
use null_priority_game_api::{
    GameRecordDirectory, JournalUpdate, RecordUpdate, StepManaBoundary, prepare_combat_end,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, io};

#[derive(Deserialize)]
struct Witness {
    name: String,
    state: Value,
    state_hash: String,
    after_hash: String,
    boundary: StepManaBoundary,
    sequence: u64,
    expiring_grant: Option<String>,
    expected: Value,
}

#[test]
fn combat_exit_matches_the_pinned_state_and_journal_event() {
    let Some(path) = std::env::var_os("NULL_PRIORITY_COMBAT_END_FIXTURES") else {
        return;
    };
    let cases: Vec<Witness> = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    assert!(!cases.is_empty());
    let root = tempfile::tempdir().unwrap();
    for (index, case) in cases.into_iter().enumerate() {
        let game_id = case.state["game_id"].as_str().unwrap();
        let records = root.path().join(index.to_string());
        let directory = records.join(game_id);
        fs::create_dir_all(&directory).unwrap();
        fs::write(
            directory.join("manifest.json"),
            json!({
                "schema_version":3, "game_id":game_id, "final_state_hash":case.state_hash
            })
            .to_string(),
        )
        .unwrap();
        fs::write(directory.join("checkpoint.json"), json!({
            "schema_version":3, "kind":"authoritative-checkpoint", "state_hash":case.state_hash, "state":case.state
        }).to_string()).unwrap();
        let records = GameRecordDirectory::open(&records, game_id).unwrap();
        let before = records.read_verified_checkpoint().unwrap();
        let prepared = prepare_combat_end(
            &before,
            &case.boundary,
            case.sequence,
            case.expiring_grant.as_deref(),
        )
        .unwrap_or_else(|error| panic!("{}: {error}", case.name));
        let snapshot = serde_json::to_value(&prepared).unwrap();
        for name in ["combat", "card_updates", "delayed_trigger_updates", "event"] {
            assert_eq!(snapshot[name], case.expected[name], "{}: {name}", case.name);
        }
        let mut draft = before.draft();
        prepared.apply(&before, &mut draft).unwrap();
        assert_eq!(
            draft.encode().unwrap().state_hash,
            case.after_hash,
            "{}",
            case.name
        );
        assert_eq!(
            records.read_verified_checkpoint().unwrap().state_hash(),
            case.state_hash
        );
    }
}

fn canonical_state_hash(state: &Value) -> String {
    let mut normalized = state.clone();
    let map = normalized.as_object_mut().unwrap();
    map.insert("events".into(), json!([]));
    map.insert("capabilities".into(), json!({}));
    if map.get("monarch").is_some_and(Value::is_null) {
        map.remove("monarch");
    }
    sha256(&serde_json::to_vec(&normalized).unwrap())
}

fn write_combat_record(
    root: &std::path::Path,
    game_id: &str,
    state: &Value,
) -> (GameRecordDirectory, String) {
    let dir = root.join(game_id);
    fs::create_dir_all(&dir).unwrap();
    let hash = canonical_state_hash(state);
    fs::write(
        dir.join("manifest.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "game_id": game_id,
            "final_state_hash": hash,
        }))
        .unwrap(),
    )
    .unwrap();
    fs::write(
        dir.join("checkpoint.json"),
        serde_json::to_vec(&json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": state,
        }))
        .unwrap(),
    )
    .unwrap();
    (GameRecordDirectory::open(root, game_id).unwrap(), hash)
}

fn combat_boundary(
    turn_sequence: u64,
    revision: u64,
    event_sequence: u64,
    active_player: Option<&str>,
    turn_order: &[&str],
) -> StepManaBoundary {
    StepManaBoundary {
        phase: "combat".into(),
        step: "end_combat".into(),
        turn_sequence,
        revision,
        event_sequence,
        active_player: active_player.map(str::to_owned),
        turn_order: turn_order.iter().map(|s| (*s).to_owned()).collect(),
        reason: "combat_end".into(),
    }
}

#[test]
fn combat_exit_clears_surviving_combatants_pw_battle_triggers_and_preserves_eliminated_defenders()
{
    let root = tempfile::tempdir().unwrap();
    let game_id = "combat-game-001";
    let state = json!({
        "game_id": game_id,
        "revision": 12,
        "turn_sequence": 4,
        "event_sequence": 50,
        "active_player": "A",
        "turn_order": ["A", "B", "C"],
        "phase": "combat",
        "step": "end_combat",
        "main_phase_extra_combats": {
            "engaged": true,
            "combat_grant": "grant-7",
        },
        "combat": {
            "attack_target_context": {"atk_pw": "pw1", "atk_bt": "bt1"},
            "attackers": {"atk_p": "B", "atk_pw": "pw1", "atk_bt": "bt1"},
            "attackers_declared": true,
            "blocker_cursor": 2,
            "blockers": {"atk_p": ["blk_1"], "atk_pw": ["blk_2"]},
            "blockers_declared": true,
            "damage_assignments": [{"source": "atk_p", "amount": 2}],
            "damage_step_index": 1,
            "damage_step_initialized": true,
            "defending_players": ["B", "C"],
            "detached_blocker_ids": ["blk_old_1", "blk_old_2"],
            "first_strike_step": false,
            "had_attacking_creature": true,
            "ordinary_second_damage_combatants": ["atk_p"],
        },
        "cards": {
            "atk_p": {"object_id": "atk_p", "ref": "r5", "attacking": "B", "blocking": null},
            "atk_pw": {"object_id": "atk_pw", "ref": "r2", "attacking": "pw1", "blocking": null},
            "atk_bt": {"object_id": "atk_bt", "ref": "r4", "attacking": "bt1", "blocking": null},
            "blk_1": {"object_id": "blk_1", "ref": "r3", "attacking": null, "blocking": "atk_p"},
            "blk_2": {"object_id": "blk_2", "ref": "r1", "attacking": null, "blocking": "atk_pw"},
            "pw1": {"object_id": "pw1", "ref": "r6", "attacking": null, "blocking": null, "loyalty": 3},
            "bt1": {"object_id": "bt1", "ref": "r7", "attacking": null, "blocking": null, "defense": 4},
        },
        "delayed_triggers": [
            {"active": true, "condition": {"main_phase_combat_grant": "grant-7"}},
            {"active": true, "condition": {"main_phase_combat_grant": "grant-other"}},
            {"active": false, "condition": {"main_phase_combat_grant": "grant-7"}},
        ],
        "players": {
            "A": {
                "in_game": true,
                "life": 40,
                "mana_pool": {"R": 2},
                "stats": {
                    "p2_b1_16_overencumbered_no_attacks": {"combat_active": true},
                    "untouched": 9,
                },
            },
            "B": {"in_game": false, "life": 0, "mana_pool": {}, "stats": {}},
            "C": {"in_game": true, "life": 28, "mana_pool": {}, "stats": {}},
        },
    });
    let (mut owner, before_hash) = write_combat_record(root.path(), game_id, &state);
    let before = owner.read_verified_checkpoint().unwrap();
    assert_eq!(before.state_hash(), before_hash);

    let boundary = combat_boundary(4, 12, 50, Some("A"), &["A", "B", "C"]);
    let prepared = prepare_combat_end(&before, &boundary, 52, Some("grant-7")).unwrap();

    // Only active attackers and blockers are updated; planeswalker and battle stay untouched.
    assert_eq!(prepared.card_updates.len(), 5);
    for id in ["atk_p", "atk_pw", "atk_bt", "blk_1", "blk_2"] {
        let updated: Value = serde_json::from_str(prepared.card_updates[id].get()).unwrap();
        assert!(updated["attacking"].is_null(), "{id}");
        assert!(updated["blocking"].is_null(), "{id}");
    }
    assert!(!prepared.card_updates.contains_key("pw1"));
    assert!(!prepared.card_updates.contains_key("bt1"));

    // Only the matching active delayed trigger (index 0) is deactivated.
    assert_eq!(prepared.delayed_trigger_updates.len(), 1);
    let deactivated: Value =
        serde_json::from_str(prepared.delayed_trigger_updates[&0].get()).unwrap();
    assert_eq!(deactivated["active"], false);

    // Combat state resets cleanly including detached_blocker_ids.
    assert_eq!(prepared.combat["attackers"], json!({}));
    assert_eq!(prepared.combat["blockers"], json!({}));
    assert_eq!(prepared.combat["defending_players"], json!([]));
    assert_eq!(prepared.combat["attack_target_context"], json!({}));
    assert_eq!(prepared.combat["detached_blocker_ids"], json!([]));
    assert_eq!(prepared.combat["had_attacking_creature"], false);

    // Event captures counts, eliminated defenders, visibility, and ref-sorted object IDs.
    assert_eq!(prepared.event.id, 53);
    assert_eq!(prepared.event.code, "combat.end");
    assert_eq!(prepared.event.details["attackers"], 3);
    assert_eq!(prepared.event.details["blockers"], 2);
    assert_eq!(prepared.event.details["defending_players"], json!(["B", "C"]));
    assert_eq!(
        prepared.event.visibility,
        vec!["A", "B", "C", "arbiter", "analyst", "spectator"]
    );
    assert_eq!(
        prepared.event.changed_objects,
        vec!["blk_2", "atk_pw", "blk_1", "atk_bt", "atk_p"]
    );

    // Pre-staged mana emptying in draft must be preserved when Overencumbered is cleared.
    let mut draft = before.draft();
    let mut staged_players = state["players"].clone();
    staged_players["A"]["mana_pool"] = json!({});
    draft.set("players", &staged_players).unwrap();
    prepared.apply(&before, &mut draft).unwrap();

    let encoded = draft.encode().unwrap();
    let next_manifest = serde_json::to_vec(&json!({
        "schema_version": 3,
        "game_id": game_id,
        "final_state_hash": encoded.state_hash,
    }))
    .unwrap();
    owner
        .commit(RecordUpdate {
            previous_state_hash: before.state_hash(),
            manifest: &next_manifest,
            checkpoint: &encoded.bytes,
            journals: std::array::from_fn(|_| JournalUpdate::Unchanged),
        })
        .unwrap();

    drop(owner);
    let reopened = GameRecordDirectory::open(root.path(), game_id)
        .unwrap()
        .read_verified_checkpoint()
        .unwrap();
    assert_eq!(reopened.state_hash(), encoded.state_hash);
    let players_after: Value =
        serde_json::from_str(reopened.state_member("players").unwrap().get()).unwrap();
    assert_eq!(players_after["A"]["mana_pool"], json!({}));
    assert!(
        players_after["A"]["stats"]
            .get("p2_b1_16_overencumbered_no_attacks")
            .is_none()
    );
    assert_eq!(players_after["A"]["stats"]["untouched"], 9);
    assert_eq!(players_after["B"]["in_game"], false);
    assert_eq!(
        reopened.state_member("event_sequence").unwrap().get(),
        "53"
    );
}

#[test]
fn combat_exit_without_grant_or_active_combatants_is_clean() {
    let root = tempfile::tempdir().unwrap();
    let game_id = "combat-game-002";
    let state = json!({
        "game_id": game_id,
        "revision": 3,
        "turn_sequence": 1,
        "event_sequence": 10,
        "active_player": "A",
        "turn_order": ["A", "B"],
        "phase": "combat",
        "step": "end_combat",
        "combat": {
            "attack_target_context": {},
            "attackers": {},
            "attackers_declared": false,
            "blocker_cursor": 0,
            "blockers": {},
            "blockers_declared": false,
            "damage_assignments": [],
            "damage_step_index": 0,
            "damage_step_initialized": false,
            "defending_players": [],
            "first_strike_step": false,
            "had_attacking_creature": false,
            "ordinary_second_damage_combatants": [],
        },
        "cards": {
            "c1": {"object_id": "c1", "ref": "r1", "attacking": null, "blocking": null},
        },
        "delayed_triggers": [],
    });
    let (owner, _) = write_combat_record(root.path(), game_id, &state);
    let before = owner.read_verified_checkpoint().unwrap();
    let boundary = combat_boundary(1, 3, 10, Some("A"), &["A", "B"]);
    let prepared = prepare_combat_end(&before, &boundary, 10, None).unwrap();
    assert!(prepared.card_updates.is_empty());
    assert!(prepared.delayed_trigger_updates.is_empty());
    assert_eq!(prepared.event.id, 11);
    assert_eq!(prepared.event.details["attackers"], 0);
    assert_eq!(prepared.event.details["blockers"], 0);
    assert!(prepared.event.changed_objects.is_empty());
}

#[test]
fn combat_exit_rejects_mismatched_boundary_grant_card_id_and_detached_blockers() {
    let root = tempfile::tempdir().unwrap();
    let base = json!({
        "game_id": "combat-game-003",
        "revision": 5,
        "turn_sequence": 2,
        "event_sequence": 20,
        "active_player": "A",
        "turn_order": ["A", "B"],
        "phase": "combat",
        "step": "end_combat",
        "main_phase_extra_combats": {"engaged": true, "combat_grant": "g1"},
        "combat": {
            "attack_target_context": {},
            "attackers": {},
            "attackers_declared": false,
            "blocker_cursor": 0,
            "blockers": {},
            "blockers_declared": false,
            "damage_assignments": [],
            "damage_step_index": 0,
            "damage_step_initialized": false,
            "defending_players": [],
            "first_strike_step": false,
            "had_attacking_creature": false,
            "ordinary_second_damage_combatants": [],
        },
        "cards": {},
        "delayed_triggers": [],
    });
    let (owner, _) = write_combat_record(root.path(), "combat-game-003", &base);
    let before = owner.read_verified_checkpoint().unwrap();
    let ok_boundary = combat_boundary(2, 5, 20, Some("A"), &["A", "B"]);

    // Wrong boundary step.
    let wrong_step = StepManaBoundary {
        step: "declare_blockers".into(),
        ..combat_boundary(2, 5, 20, Some("A"), &["A", "B"])
    };
    assert_eq!(
        prepare_combat_end(&before, &wrong_step, 20, Some("g1"))
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Sequence behind boundary event cursor.
    assert_eq!(
        prepare_combat_end(&before, &ok_boundary, 19, Some("g1"))
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Mismatched turn_sequence / active_player / turn_order.
    for bad in [
        combat_boundary(3, 5, 20, Some("A"), &["A", "B"]),
        combat_boundary(2, 5, 20, Some("B"), &["A", "B"]),
        combat_boundary(2, 5, 20, Some("A"), &["B", "A"]),
    ] {
        assert_eq!(
            prepare_combat_end(&before, &bad, 20, Some("g1"))
                .err()
                .unwrap()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }

    // Mismatched expiring grant.
    for grant in [None, Some("g2")] {
        assert_eq!(
            prepare_combat_end(&before, &ok_boundary, 20, grant)
                .err()
                .unwrap()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }

    // Card key / object_id mismatch.
    let mut bad_card = base.clone();
    bad_card["game_id"] = json!("combat-game-004");
    bad_card["cards"] = json!({
        "k1": {"object_id": "other", "ref": "r1", "attacking": "B", "blocking": null},
    });
    let (bad_card_owner, _) = write_combat_record(root.path(), "combat-game-004", &bad_card);
    assert_eq!(
        prepare_combat_end(
            &bad_card_owner.read_verified_checkpoint().unwrap(),
            &ok_boundary,
            20,
            Some("g1"),
        )
        .err()
        .unwrap()
        .kind(),
        io::ErrorKind::InvalidData
    );

    // Non-canonical detached_blocker_ids.
    for (idx, ids) in [
        json!(["z", "a"]),
        json!(["a", "a"]),
        json!([""]),
    ]
    .into_iter()
    .enumerate()
    {
        let id = format!("combat-game-00{}", 5 + idx);
        let mut bad_det = base.clone();
        bad_det["game_id"] = json!(id);
        bad_det["combat"]["detached_blocker_ids"] = ids;
        let (det_owner, _) = write_combat_record(root.path(), &id, &bad_det);
        assert_eq!(
            prepare_combat_end(
                &det_owner.read_verified_checkpoint().unwrap(),
                &ok_boundary,
                20,
                Some("g1"),
            )
            .err()
            .unwrap()
            .kind(),
            io::ErrorKind::InvalidData
        );
    }

    // Applying staged combat end to a different checkpoint draft fails closed.
    let valid_prepared = prepare_combat_end(&before, &ok_boundary, 20, Some("g1")).unwrap();
    let mut other_state = base.clone();
    other_state["game_id"] = json!("combat-game-009");
    other_state["revision"] = json!(6);
    let (other_owner, _) = write_combat_record(root.path(), "combat-game-009", &other_state);
    let other_before = other_owner.read_verified_checkpoint().unwrap();
    let mut other_draft = other_before.draft();
    assert_eq!(
        valid_prepared.apply(&before, &mut other_draft).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );
}
