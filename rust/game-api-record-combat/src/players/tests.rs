#![cfg(feature = "native-game")]

//! Independent unit tests for the 13 `players` continuation fields:
//! `departed_life`, `poison`, `energy`, `counters`, `zones`, `attachments`,
//! `commander_casts`, `commander_damage_received`, `draw_history`,
//! `decision_notes`, `rules_seen`, `stats`, and `counter_timestamps`.

use std::io::ErrorKind;

use serde_json::{Value, json};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_to_draft, project_player_for_viewer, verify_round_trip, write_players_state,
};
use super::read::{ensure_live_runtime_supported, read_players_state};

const GAME_ID: &str = "game-players-continuation-001";

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state JSON");
    test_verified_from_json(&text)
}

fn pod_4_to_2_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 9,
        "events": [],
        "capabilities": {},
        "timestamp_sequence": 12,
        "keyword_counter_timestamp_version": 2,
        "commander_damage_identity_version": 2,
        "departed_life": {
            "p2": 0,
            "p4": -5
        },
        "players": {
            "p1": {
                "seat": "p1",
                "in_game": true,
                "poison": 3,
                "energy": 4,
                "counters": {
                    "experience": 2
                },
                "counter_timestamps": {
                    "poison": 5,
                    "energy": 7,
                    "experience": 9
                },
                "zones": {
                    "library": ["card-p1-lib-1"],
                    "hand": ["card-p1-hand-1"],
                    "battlefield": ["card-p1-bf-1"],
                    "graveyard": [],
                    "exile": [],
                    "command": ["cmd-p1-a"],
                    "outside": []
                },
                "attachments": ["aura-1", "curse-2"],
                "commander_casts": {
                    "cmd-p1-a": 2
                },
                "commander_damage_received": {
                    "cmd-p3-a": 7
                },
                "draw_history": [
                    { "turn": 1, "card_id": "secret-card-p1" }
                ],
                "decision_notes": [
                    { "turn": 2, "note": "hold counterspell for p3" }
                ],
                "rules_seen": ["704.5", "303.4c"],
                "land_plays_remaining": 0,
                "stats": {
                    "shuffle_count": 3,
                    "land_play_accounting_v2": {
                        "version": 2,
                        "base_allowance": 1,
                        "played": 1
                    }
                }
            },
            "p2": {
                "seat": "p2",
                "in_game": false,
                "poison": 10,
                "energy": 0,
                "commander_casts": {
                    "cmd-p2-a": 1
                },
                "commander_damage_received": {
                    "cmd-p1-a": 21
                },
                "zones": {
                    "library": ["card-p2-lib-1"]
                }
            },
            "p3": {
                "seat": "p3",
                "in_game": true,
                "poison": 0,
                "energy": 1,
                "zones": {
                    "command": ["cmd-p3-a"]
                }
            },
            "p4": {
                "seat": "p4",
                "in_game": false,
                "poison": 0,
                "energy": 0,
                "commander_damage_received": {
                    "cmd-p1-a": 14
                }
            }
        }
    })
}

fn minimal_two_player_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 2,
        "events": [],
        "capabilities": {},
        "timestamp_sequence": 5,
        "keyword_counter_timestamp_version": 2,
        "commander_damage_identity_version": 2,
        "players": {
            "p1": {
                "seat": "p1",
                "in_game": true,
                "poison": 0,
                "energy": 0
            },
            "p2": {
                "seat": "p2",
                "in_game": true,
                "poison": 0,
                "energy": 0
            }
        }
    })
}

#[test]
fn players_round_trip_restores_dropped_fields_after_cold_reopen() {
    let original_verified = verified_from_value(&pod_4_to_2_state());
    let admitted =
        read_players_state(&original_verified).expect("full 4->2 pod state must admit");

    // Mutate a transient base checkpoint by dropping optional player fields.
    let mut stripped = pod_4_to_2_state();
    stripped.as_object_mut().unwrap().remove("departed_life");
    let p1 = stripped["players"]["p1"].as_object_mut().unwrap();
    p1.insert("poison".to_owned(), json!(0));
    p1.insert("energy".to_owned(), json!(0));
    for key in [
        "counters",
        "counter_timestamps",
        "attachments",
        "commander_casts",
        "commander_damage_received",
        "draw_history",
        "decision_notes",
        "rules_seen",
        "stats",
        "zones",
    ] {
        p1.remove(key);
    }
    let stripped_verified = verified_from_value(&stripped);

    let mut draft = stripped_verified.draft();
    apply_to_draft(&mut draft, &admitted).expect("apply_to_draft must restore all fields");
    let encoded = draft.encode().expect("encode restored checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen must succeed");

    verify_round_trip(&admitted, &reopened)
        .expect("reopened checkpoint must match admitted players state verbatim");
}

#[test]
fn players_write_omits_empty_optional_fields_for_canonical_hash_parity() {
    let verified = verified_from_value(&minimal_two_player_state());
    let admitted = read_players_state(&verified).expect("minimal 2p state must admit");

    let mut draft = verified.draft();
    write_players_state(&mut draft, &admitted).expect("write_players_state must succeed");
    let encoded = draft.encode().expect("encode minimal draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen must succeed");

    assert!(reopened.state_member("departed_life").is_none());
    let p1_raw = reopened.state_member("players").unwrap().get();
    for omitted in [
        "\"counters\"",
        "\"attachments\"",
        "\"counter_timestamps\"",
        "\"commander_casts\"",
        "\"commander_damage_received\"",
        "\"draw_history\"",
        "\"decision_notes\"",
        "\"rules_seen\"",
        "\"stats\"",
    ] {
        assert!(
            !p1_raw.contains(omitted),
            "empty field {omitted} must be omitted on write"
        );
    }
}

#[test]
fn players_4_to_2_pod_departed_life_preserves_zero_and_negative_totals() {
    let verified = verified_from_value(&pod_4_to_2_state());
    let admitted = read_players_state(&verified).expect("4->2 pod state must admit");

    assert_eq!(admitted.departed_life.get("p2"), Some(&0));
    assert_eq!(admitted.departed_life.get("p4"), Some(&-5));
    assert!(!admitted.departed_life.contains_key("p1"));
    assert!(!admitted.departed_life.contains_key("p3"));
    assert_eq!(
        admitted.players["p2"].commander_damage_received.get("cmd-p1-a"),
        Some(&21)
    );
    assert_eq!(
        admitted.players["p2"].commander_casts.get("cmd-p2-a"),
        Some(&1)
    );
}

#[test]
fn players_departed_life_rejects_live_seat_unknown_seat_and_non_integer() {
    let mut live_key = pod_4_to_2_state();
    live_key["departed_life"]["p1"] = json!(10);
    let err = read_players_state(&verified_from_value(&live_key)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut unknown_key = pod_4_to_2_state();
    unknown_key["departed_life"]["p9"] = json!(0);
    let err = read_players_state(&verified_from_value(&unknown_key)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    for bad in [json!(true), json!(1.5), json!("0"), json!(null)] {
        let mut state = pod_4_to_2_state();
        state["departed_life"]["p2"] = bad;
        let err = read_players_state(&verified_from_value(&state)).unwrap_err();
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn players_reject_poison_energy_duplication_and_casefold_counter_collisions() {
    for reserved in ["poison", "POISON", "energy", " Energy "] {
        let mut state = minimal_two_player_state();
        state["players"]["p1"]["counters"] = json!({ reserved: 1 });
        let err = read_players_state(&verified_from_value(&state)).unwrap_err();
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }

    let mut casefold_dup = minimal_two_player_state();
    casefold_dup["players"]["p1"]["counters"] = json!({ "Experience": 1, "experience": 2 });
    let err = read_players_state(&verified_from_value(&casefold_dup)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut zero_counter = minimal_two_player_state();
    zero_counter["players"]["p1"]["counters"] = json!({ "experience": 0 });
    let err = read_players_state(&verified_from_value(&zero_counter)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn players_counter_timestamps_enforce_version_sequence_and_snapshot() {
    let mut wrong_version = pod_4_to_2_state();
    wrong_version["keyword_counter_timestamp_version"] = json!(1);
    let err = read_players_state(&verified_from_value(&wrong_version)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut absent_version = pod_4_to_2_state();
    absent_version
        .as_object_mut()
        .unwrap()
        .remove("keyword_counter_timestamp_version");
    let err = read_players_state(&verified_from_value(&absent_version)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut exceeds_seq = pod_4_to_2_state();
    exceeds_seq["players"]["p1"]["counter_timestamps"]["poison"] = json!(13);
    let err = read_players_state(&verified_from_value(&exceeds_seq)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut zero_stamp = pod_4_to_2_state();
    zero_stamp["players"]["p1"]["counter_timestamps"]["poison"] = json!(0);
    let err = read_players_state(&verified_from_value(&zero_stamp)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);

    let mut orphan_stamp = minimal_two_player_state();
    orphan_stamp["players"]["p1"]["counter_timestamps"] = json!({ "poison": 1 });
    let err = read_players_state(&verified_from_value(&orphan_stamp)).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn players_attachments_zones_and_commander_validation() {
    let mut empty_att = minimal_two_player_state();
    empty_att["players"]["p1"]["attachments"] = json!([""]);
    assert_eq!(
        read_players_state(&verified_from_value(&empty_att))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut dup_att = minimal_two_player_state();
    dup_att["players"]["p1"]["attachments"] = json!(["aura-1", "aura-1"]);
    assert_eq!(
        read_players_state(&verified_from_value(&dup_att))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut bad_zone = minimal_two_player_state();
    bad_zone["players"]["p1"]["zones"] = json!({ "sideboard": ["card-1"] });
    assert_eq!(
        read_players_state(&verified_from_value(&bad_zone))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut dup_zone_obj = minimal_two_player_state();
    dup_zone_obj["players"]["p1"]["zones"] = json!({ "hand": ["shared-id"] });
    dup_zone_obj["players"]["p2"]["zones"] = json!({ "library": ["shared-id"] });
    assert_eq!(
        read_players_state(&verified_from_value(&dup_zone_obj))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut neg_cmd = minimal_two_player_state();
    neg_cmd["players"]["p1"]["commander_damage_received"] = json!({ "cmd-1": -1 });
    assert_eq!(
        read_players_state(&verified_from_value(&neg_cmd))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut legacy_oracle = minimal_two_player_state();
    legacy_oracle["players"]["p1"]["commander_casts"] = json!({ "oracle:1234": 1 });
    assert_eq!(
        read_players_state(&verified_from_value(&legacy_oracle))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn players_stats_reject_unknown_keys_and_mismatched_land_play_accounting() {
    let mut unknown_stat = minimal_two_player_state();
    unknown_stat["players"]["p1"]["stats"] = json!({ "unknown_key": 1 });
    assert_eq!(
        read_players_state(&verified_from_value(&unknown_stat))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut mismatch = minimal_two_player_state();
    mismatch["players"]["p1"]["land_plays_remaining"] = json!(1);
    mismatch["players"]["p1"]["stats"] = json!({
        "land_play_accounting_v2": {
            "version": 2,
            "base_allowance": 1,
            "played": 1
        }
    });
    assert_eq!(
        read_players_state(&verified_from_value(&mismatch))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn players_reject_duplicate_json_keys() {
    let raw = r#"{"game_id":"game-players-continuation-001","revision":1,"events":[],"capabilities":{},"players":{"p1":{"seat":"p1","in_game":true,"poison":1,"poison":2},"p2":{"seat":"p2","in_game":true}}}"#;
    let verified = test_verified_from_json(raw);
    let err = read_players_state(&verified).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
}

#[test]
fn players_live_runtime_gate_reports_unsupported_explicitly() {
    let verified = verified_from_value(&pod_4_to_2_state());
    let admitted = read_players_state(&verified).expect("admission must succeed");
    let err = ensure_live_runtime_supported(&admitted).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::Unsupported);

    let minimal = read_players_state(&verified_from_value(&minimal_two_player_state()))
        .expect("minimal admission must succeed");
    ensure_live_runtime_supported(&minimal)
        .expect("minimal state with no generic counters/draw_history is live-supported");
}

#[test]
fn players_apply_to_draft_rolls_back_without_mutating_state_hash_on_error() {
    let verified = verified_from_value(&minimal_two_player_state());
    let mut bad = read_players_state(&verified).expect("minimal admission must succeed");
    // Violate departed_life invariant: live seat p1 must not appear in departed_life.
    bad.departed_life.insert("p1".to_owned(), 5);

    let mut draft = verified.draft();
    let before = draft.encode().expect("encode baseline draft");
    let err = apply_to_draft(&mut draft, &bad).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    let after = draft.encode().expect("encode draft after failed apply");
    assert_eq!(before.state_hash, after.state_hash);
    assert_eq!(before.bytes, after.bytes);
}

#[test]
fn players_private_review_and_draw_history_do_not_leak_across_seats() {
    let verified = verified_from_value(&pod_4_to_2_state());
    let admitted = read_players_state(&verified).expect("4->2 pod state must admit");

    let owner_view = project_player_for_viewer(&admitted, "p1", Some("p1"))
        .expect("owner projection must exist");
    assert_eq!(owner_view.decision_notes_raw.len(), 1);
    assert_eq!(owner_view.rules_seen, vec!["704.5", "303.4c"]);
    assert_eq!(owner_view.draw_history_raw.len(), 1);
    assert!(owner_view.draw_history_raw[0].contains("secret-card-p1"));

    let opponent_view = project_player_for_viewer(&admitted, "p1", Some("p3"))
        .expect("opponent projection must exist");
    assert!(opponent_view.decision_notes_raw.is_empty());
    assert!(opponent_view.rules_seen.is_empty());
    assert!(opponent_view.draw_history_raw.is_empty());
    assert_eq!(opponent_view.draw_history_count, 1);

    let public_view =
        project_player_for_viewer(&admitted, "p1", None).expect("public projection must exist");
    assert!(public_view.decision_notes_raw.is_empty());
    assert!(public_view.rules_seen.is_empty());
    assert!(public_view.draw_history_raw.is_empty());
}

#[test]
fn players_accept_stock_opening_draw_history_and_terminal_stats() {
    let opening_draws = |prefix: &str, card: &str| -> Value {
        let rows: Vec<Value> = (1..=7)
            .map(|i| {
                json!({
                    "card": card,
                    "object": format!("{prefix}{i}"),
                    "reason": "opening hand",
                    "turn_sequence": 0
                })
            })
            .collect();
        Value::Array(rows)
    };

    let state = json!({
        "game_id": GAME_ID,
        "revision": 0,
        "events": [],
        "capabilities": {},
        "timestamp_sequence": 0,
        "keyword_counter_timestamp_version": 2,
        "commander_damage_identity_version": 2,
        "players": {
            "A": {
                "seat": "A",
                "in_game": true,
                "poison": 0,
                "energy": 0,
                "draw_history": opening_draws("A", "Plains"),
                "stats": {
                    "cards_drawn_by_turn": { "0": 7 },
                    "cards_drawn_in_draw_step_by_turn": {},
                    "last_active_turn_actions": {
                        "first_equip_activation": 1,
                        "spell_cast": 1
                    },
                    "tokens_created_by_turn": { "9": 1 }
                }
            },
            "B": {
                "seat": "B",
                "in_game": true,
                "poison": 0,
                "energy": 0,
                "draw_history": opening_draws("B", "Forest"),
                "stats": {
                    "cards_drawn_by_turn": { "0": 7 },
                    "cards_drawn_in_draw_step_by_turn": {},
                    "last_active_turn_actions": {
                        "creature_attacked": 2,
                        "spell_cast": 3
                    },
                    "tokens_created_by_turn": { "11": 2, "16": 0 }
                }
            }
        }
    });

    let verified = verified_from_value(&state);
    let admitted =
        read_players_state(&verified).expect("stock opening draws and terminal stats must admit");
    assert_eq!(admitted.players["A"].draw_history_count, 7);
    assert_eq!(admitted.players["B"].draw_history_count, 7);
    assert!(admitted.players["A"].stats.raw_entries.contains_key("last_active_turn_actions"));
    assert!(admitted.players["A"].stats.raw_entries.contains_key("tokens_created_by_turn"));
    assert!(admitted.players["B"].stats.raw_entries.contains_key("last_active_turn_actions"));
    assert!(admitted.players["B"].stats.raw_entries.contains_key("tokens_created_by_turn"));

    ensure_live_runtime_supported(&admitted)
        .expect("populated stock opening draw_history must be accepted without Unsupported");

    // Reject malformed values for the newly added stock stats keys.
    let mut bad_action = state.clone();
    bad_action["players"]["A"]["stats"]["last_active_turn_actions"] =
        json!({ "spell_cast": -1 });
    assert_eq!(
        read_players_state(&verified_from_value(&bad_action))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut bad_tokens = state;
    bad_tokens["players"]["B"]["stats"]["tokens_created_by_turn"] =
        json!({ "turn_9": 1 });
    assert_eq!(
        read_players_state(&verified_from_value(&bad_tokens))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn players_life_concession_and_eliminated_players_guards() {
    let mut state = pod_4_to_2_state();
    state["eliminated_players"] = json!(["p2", "p4"]);
    state["players"]["p1"]["life"] = json!(34);
    state["players"]["p1"]["counters"] = json!({
        "experience": 2,
        "rad": 3,
        "ticket": 1
    });
    state["players"]["p2"]["life"] = json!(0);
    state["players"]["p2"]["eliminated"] = json!(true);
    state["players"]["p3"]["life"] = json!(40);
    state["players"]["p4"]["life"] = json!(-5);
    state["players"]["p4"]["conceded"] = json!(true);

    let verified = verified_from_value(&state);
    let admitted = read_players_state(&verified).expect("valid life/elimination state admits");
    assert_eq!(admitted.players["p1"].life, Some(34));
    assert_eq!(admitted.players["p1"].counters.get("rad"), Some(&3));
    assert_eq!(admitted.players["p1"].counters.get("ticket"), Some(&1));
    assert_eq!(admitted.players["p2"].eliminated, Some(true));
    assert_eq!(admitted.players["p4"].conceded, Some(true));
    assert_eq!(
        admitted.eliminated_players.as_deref(),
        Some(&["p2".to_owned(), "p4".to_owned()][..])
    );

    // Public viewer projection keeps life/conceded/eliminated visible without leaking private fields.
    let opp = project_player_for_viewer(&admitted, "p1", Some("p3")).expect("opp view");
    assert_eq!(opp.life, Some(34));
    assert!(opp.decision_notes_raw.is_empty());
    assert!(opp.rules_seen.is_empty());
    assert!(opp.draw_history_raw.is_empty());

    // Round-trip preserves life, conceded, eliminated, and eliminated_players.
    let mut draft = verified.draft();
    draft.remove("eliminated_players").expect("drop eliminated_players");
    apply_to_draft(&mut draft, &admitted).expect("apply restores eliminated_players");
    let encoded = draft.encode().expect("encode draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen draft");
    verify_round_trip(&admitted, &reopened).expect("round-trip matches");

    // Live seat marked conceded or eliminated must fail closed.
    let mut live_conceded = state.clone();
    live_conceded["players"]["p1"]["conceded"] = json!(true);
    assert_eq!(
        read_players_state(&verified_from_value(&live_conceded))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    let mut live_eliminated = state.clone();
    live_eliminated["players"]["p3"]["eliminated"] = json!(true);
    assert_eq!(
        read_players_state(&verified_from_value(&live_eliminated))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // departed_life contradicting player.life must fail closed.
    let mut life_mismatch = state.clone();
    life_mismatch["players"]["p4"]["life"] = json!(1);
    assert_eq!(
        read_players_state(&verified_from_value(&life_mismatch))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );

    // eliminated_players mismatch / null / duplicate must fail closed.
    for bad_elim in [json!(["p2"]), json!(["p2", "p2", "p4"]), Value::Null] {
        let mut bad = state.clone();
        bad["eliminated_players"] = bad_elim;
        assert_eq!(
            read_players_state(&verified_from_value(&bad))
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
    }

    // Non-exact life literals must fail closed.
    for bad_life in [Value::Null, json!("40"), json!(40.0), json!(true)] {
        let mut bad = minimal_two_player_state();
        bad["players"]["p1"]["life"] = bad_life;
        assert_eq!(
            read_players_state(&verified_from_value(&bad))
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
    }

    // Control characters in counter names must fail closed via PlayerCounterName.
    let mut ctrl_counter = minimal_two_player_state();
    ctrl_counter["players"]["p1"]["counters"] = json!({ "rad\u{0000}": 1 });
    assert_eq!(
        read_players_state(&verified_from_value(&ctrl_counter))
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
}

#[test]
fn players_stats_validate_turn_count_maps_strictly() {
    for key in ["cards_drawn_by_turn", "cards_drawn_in_draw_step_by_turn"] {
        for bad_map in [
            json!({ "01": 1 }),
            json!({ "turn1": 1 }),
            json!({ "1": -1 }),
        ] {
            let mut state = minimal_two_player_state();
            state["players"]["p1"]["stats"] = json!({ key: bad_map });
            assert_eq!(
                read_players_state(&verified_from_value(&state))
                    .unwrap_err()
                    .kind(),
                ErrorKind::InvalidData
            );
        }
    }
}

#[test]
fn players_known_counters_and_clears_stale_eliminated_players() {
    for name in ["poison", "energy", "experience", "rad", "ticket", "acorn"] {
        assert!(super::read::is_known_player_counter(name), "counter: {name}");
    }
    assert!(!super::read::is_known_player_counter("unknown_custom_x"));
    assert!(!super::read::is_known_player_counter("rad\u{0000}"));

    let mut state = minimal_two_player_state();
    state["eliminated_players"] = json!(["p2"]);
    let verified = verified_from_value(&state);
    let mut draft = verified.draft();
    let mut clean = read_players_state(&verified_from_value(&minimal_two_player_state()))
        .expect("clean state admits");
    clean.eliminated_players = None;
    apply_to_draft(&mut draft, &clean).expect("apply removes stale eliminated_players");
    assert!(draft.state_member("eliminated_players").is_none());
}
