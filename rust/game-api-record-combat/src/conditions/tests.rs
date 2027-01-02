use std::io;

use _np_rules_native::game::artifacts::object_predicate::{
    ManaValueFilter, ObjectPredicate, ObjectStatePredicate, TargetPredicateFilter, PowerBound,
};
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::{CardType, CounterKind, Keyword, ManaColor};
use _np_rules_native::game::events::{InterveningCondition, PreventionAmount};
use _np_rules_native::game::layers::Duration;
use _np_rules_native::game::state::Zone;

use null_priority_record_cohort1::characteristics::read::ValidatedCounterTimestamps;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};

use super::apply::{
    apply_condition_card_facts_to_draft, apply_to_draft, from_verified, round_trip_verify,
    verify_restored_condition_facts,
};
use super::read::{
    counter_is_absent, evaluate_restored_public_condition, matches_mana_value,
    read_condition_card_facts, read_conditions, validate_intervening_condition,
    validate_public_condition,
};

fn base_state_json(extra_top: &str, player_extra: &str, card_extra: &str) -> String {
    format!(
        r#"{{
  "game_id": "g-conditions",
  "revision": 1,
  "players": {{
    "p1": {{"seat": "p1", "life": 40{player_extra}}}
  }},
  "cards": {{
    "c1": {{"object_id": "c1", "zone": "battlefield", "phased_out": false{card_extra}}}
  }}{extra_top}
}}"#
    )
}

fn empty_timestamps() -> ValidatedCounterTimestamps {
    ValidatedCounterTimestamps::default()
}

#[test]
fn damage_prevention_shields_round_trip_and_reject_invalid_or_extended() {
    let shield_json = r#",[
      {
        "shield_id": "shield-1",
        "source_id": "source",
        "controller": "p1",
        "subject": {
          "ref": "p1",
          "kind": "player",
          "controller": "p1",
          "object_id": null,
          "logical_object_id": null,
          "owner": null
        },
        "mode": "amount",
        "remaining": 2,
        "duration": "until_end_of_turn",
        "created_turn_sequence": 1,
        "chosen_source": null,
        "label": ""
      }
    ]"#;
    let verified = test_verified_from_json(&base_state_json(
        &format!(r#", "damage_prevention_shields": {}"#, &shield_json[1..]),
        "",
        "",
    ));
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("valid stock shield");
    assert_eq!(admitted.damage_prevention_shields.len(), 1);
    let shield = &admitted.damage_prevention_shields[0];
    assert_eq!(shield.shield_id, "shield-1");
    assert_eq!(shield.subject.reference, "p1");
    assert_eq!(shield.subject.kind, "player");
    assert_eq!(shield.subject.controller, "p1");
    assert_eq!(shield.damage_kind, "any");
    assert_eq!(shield.recipient_kind, "any");
    assert!(shield.scope_json.is_none());
    assert!(!shield.planar_origin);
    assert_eq!(shield.amount, PreventionAmount::Shield { remaining: 2 });
    assert_eq!(shield.duration, Duration::UntilEndOfTurn);

    // Cold reopen round-trip
    let mut draft = verified.draft();
    let projection = from_verified(admitted.clone());
    apply_to_draft(&projection, &mut draft).expect("apply shield");
    let encoded = draft.encode().expect("encode");
    let reopened = test_reopen_encoded(&encoded, "g-conditions").expect("reopen");
    let after = round_trip_verify(&reopened, &empty_timestamps()).expect("re-read");
    assert_eq!(after.damage_prevention_shields, admitted.damage_prevention_shields);

    // Legacy `subject.id` without stock DamageSubject fields -> InvalidData
    let legacy_subject = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {"kind": "player", "id": "p1"},
          "mode": "amount", "remaining": 2,
          "duration": "until_end_of_turn"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&legacy_subject, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Player subject with object identity -> InvalidData
    let bad_player_subject = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": "obj-1", "logical_object_id": null, "owner": null
          },
          "mode": "all",
          "duration": "until_end_of_turn"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&bad_player_subject, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Zero remaining -> InvalidData
    let zero_remaining = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "amount", "remaining": 0,
          "duration": "until_end_of_turn"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&zero_remaining, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // String scope instead of object -> InvalidData
    let string_scope = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "all",
          "duration": "until_end_of_turn",
          "scope": "target"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&string_scope, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Nontrivial scope object -> Unsupported
    let object_scope = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "all",
          "duration": "until_end_of_turn",
          "scope": {"source_controller_relation": "opponent"}
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&object_scope, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    // Extended planar_origin: true -> Unsupported
    let planar_shield = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "all",
          "duration": "until_end_of_turn",
          "planar_origin": true
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&planar_shield, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    // Extended chosen_source -> Unsupported
    let chosen_source = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "all",
          "duration": "until_end_of_turn",
          "chosen_source": "src2"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&chosen_source, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );
}

#[test]
fn damage_redirections_round_trip_and_reject_invalid_or_extended() {
    let verified = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "redirection-1",
          "source_id": "source",
          "controller": "p1",
          "subject": {
            "ref": "p1",
            "kind": "player",
            "controller": "p1",
            "object_id": null,
            "logical_object_id": null,
            "owner": null
          },
          "destination": {
            "ref": "C1",
            "kind": "permanent",
            "controller": "p2",
            "object_id": "object-1",
            "logical_object_id": "logical-1",
            "owner": "p2"
          },
          "duration": "until_end_of_turn",
          "created_turn_sequence": 1,
          "chosen_source": null,
          "consume_on_application": true,
          "label": ""
        }]"#,
        "",
        "",
    ));
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("valid stock redirection");
    assert_eq!(admitted.damage_redirections.len(), 1);
    let redir = &admitted.damage_redirections[0];
    assert_eq!(redir.subject.reference, "p1");
    assert_eq!(redir.subject.kind, "player");
    assert_eq!(redir.destination.reference, "C1");
    assert_eq!(redir.destination.object_id.as_deref(), Some("object-1"));
    assert_eq!(redir.destination.logical_object_id.as_deref(), Some("logical-1"));
    assert!(redir.consume_on_application);
    assert!(!redir.creature_destination_only);

    // Cold reopen round-trip
    let mut draft = verified.draft();
    let projection = from_verified(admitted.clone());
    apply_to_draft(&projection, &mut draft).expect("apply redirection");
    let encoded = draft.encode().expect("encode");
    let reopened = test_reopen_encoded(&encoded, "g-conditions").expect("reopen");
    let after = round_trip_verify(&reopened, &empty_timestamps()).expect("re-read");
    assert_eq!(after.damage_redirections, admitted.damage_redirections);

    // Omitted consume_on_application and creature_destination_only default to true/false.
    let defaults_redir = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r-def",
          "source_id": "source",
          "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "C1", "kind": "permanent", "controller": "p2",
            "object_id": "object-1", "logical_object_id": "logical-1", "owner": "p2"
          },
          "duration": "until_end_of_turn"
        }]"#,
        "",
        "",
    ));
    let def_admitted = read_conditions(&defaults_redir, &empty_timestamps()).expect("defaults valid");
    assert!(def_admitted.damage_redirections[0].consume_on_application);
    assert!(!def_admitted.damage_redirections[0].creature_destination_only);

    // destination.kind == "any" -> InvalidData
    let any_dest = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "*", "kind": "any", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "duration": "until_end_of_turn",
          "consume_on_application": false
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&any_dest, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Permanent destination missing identity fields -> InvalidData
    let incomplete_perm = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "C1", "kind": "permanent", "controller": "p2",
            "object_id": "object-1", "logical_object_id": null, "owner": "p2"
          },
          "duration": "until_end_of_turn"
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&incomplete_perm, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // creature_destination_only without maximum_damage -> InvalidData
    let creature_only_no_max = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "C1", "kind": "permanent", "controller": "p2",
            "object_id": "object-1", "logical_object_id": "logical-1", "owner": "p2"
          },
          "duration": "until_end_of_turn",
          "consume_on_application": true,
          "creature_destination_only": true
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&creature_only_no_max, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // maximum_damage != 1 -> InvalidData
    let bad_max = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "C1", "kind": "permanent", "controller": "p2",
            "object_id": "object-1", "logical_object_id": "logical-1", "owner": "p2"
          },
          "duration": "until_end_of_turn",
          "consume_on_application": true, "creature_destination_only": false,
          "maximum_damage": 2
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&bad_max, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Valid maximum_damage == 1 -> Unsupported (no core owner)
    let ext_max = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": [{
          "redirection_id": "r1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "destination": {
            "ref": "C1", "kind": "permanent", "controller": "p2",
            "object_id": "object-1", "logical_object_id": "logical-1", "owner": "p2"
          },
          "duration": "until_end_of_turn",
          "consume_on_application": true, "creature_destination_only": false,
          "maximum_damage": 1
        }]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&ext_max, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );
}

#[test]
fn counters_temporary_keywords_and_annotations_round_trip() {
    let verified = test_verified_from_json(&base_state_json(
        r#", "annotations": []"#,
        r#", "dungeon_journey": null"#,
        r#", "counters": {"+1/+1": 2}, "temporary_keywords": ["flying", "haste"], "annotations": {"last_activation_turn": 4, "chosen_color": "blue"}"#,
    ));
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("valid conditions");
    assert_eq!(admitted.counters["c1"]["+1/+1"], 2);
    assert_eq!(admitted.temporary_keywords.len(), 2);
    assert_eq!(admitted.temporary_keywords[0].keyword, Keyword::Flying);
    assert_eq!(admitted.temporary_keywords[1].keyword, Keyword::Haste);
    assert_eq!(admitted.last_activation_turns["c1"], 4);
    assert_eq!(admitted.chosen_colors["c1"], ManaColor::Blue);

    // Cold reopen round-trip
    let mut draft = verified.draft();
    let projection = from_verified(admitted.clone());
    apply_to_draft(&projection, &mut draft).expect("apply conditions");
    let encoded = draft.encode().expect("encode");
    let reopened = test_reopen_encoded(&encoded, "g-conditions").expect("reopen");
    let after = round_trip_verify(&reopened, &empty_timestamps()).expect("re-read");
    assert_eq!(after.counters, admitted.counters);
    assert_eq!(after.temporary_keywords, admitted.temporary_keywords);
    assert_eq!(after.last_activation_turns, admitted.last_activation_turns);
    assert_eq!(after.chosen_colors, admitted.chosen_colors);

    // Zero counter amount -> InvalidData
    let zero_counter = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "counters": {"+1/+1": 0}"#,
    ));
    assert_eq!(
        read_conditions(&zero_counter, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Chosen color colorless -> InvalidData
    let colorless = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "annotations": {"chosen_color": "colorless"}"#,
    ));
    assert_eq!(
        read_conditions(&colorless, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Unknown card annotation key -> Unsupported
    let unknown_ann = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "annotations": {"custom_flag": true}"#,
    ));
    assert_eq!(
        read_conditions(&unknown_ann, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    // Non-empty game-level annotations -> Unsupported
    let game_ann = test_verified_from_json(&base_state_json(
        r#", "annotations": [{"kind": "mystery"}]"#,
        "",
        "",
    ));
    assert_eq!(
        read_conditions(&game_ann, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    // Unknown temporary keyword -> Unsupported
    let unknown_kw = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "temporary_keywords": ["horsemanship"]"#,
    ));
    assert_eq!(
        read_conditions(&unknown_kw, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );
}

#[test]
fn apply_to_draft_restores_dropped_and_mutated_fields_on_transient_draft() {
    let original = test_verified_from_json(&base_state_json(
        r#", "damage_prevention_shields": [{
          "shield_id": "s1", "source_id": "src1", "controller": "p1",
          "subject": {
            "ref": "p1", "kind": "player", "controller": "p1",
            "object_id": null, "logical_object_id": null, "owner": null
          },
          "mode": "amount", "remaining": 2,
          "duration": "until_end_of_turn"
        }], "damage_redirections": [], "monarch": null, "monarch_exiles": [], "initiative": null, "day_night": null, "annotations": [], "planar_table": null"#,
        r#", "dungeon_journey": null"#,
        r#", "counters": {"+1/+1": 3}, "temporary_keywords": ["vigilance"], "annotations": {"last_activation_turn": 2, "chosen_color": "red"}"#,
    ));
    let admitted = read_conditions(&original, &empty_timestamps()).expect("read original");
    let projection = from_verified(admitted.clone());

    // Mutate and drop fields on a transient draft before restoring
    let mut draft = original.draft();
    draft
        .remove("damage_prevention_shields")
        .expect("drop shields");
    draft.remove("monarch").expect("drop monarch");
    draft.remove("initiative").expect("drop initiative");
    draft.remove("day_night").expect("drop day_night");
    draft.remove("planar_table").expect("drop planar_table");
    draft
        .set(
            "cards",
            &serde_json::json!({"c1": {"object_id": "c1", "zone": "battlefield", "phased_out": false}}),
        )
        .expect("strip card fields");

    apply_to_draft(&projection, &mut draft).expect("restore onto transient draft");
    let encoded = draft.encode().expect("encode restored");
    let reopened = test_reopen_encoded(&encoded, "g-conditions").expect("cold reopen");
    let after = round_trip_verify(&reopened, &empty_timestamps()).expect("re-read restored");
    assert_eq!(after.damage_prevention_shields, admitted.damage_prevention_shields);
    assert_eq!(after.counters["c1"]["+1/+1"], 3);
    assert_eq!(after.temporary_keywords[0].keyword, Keyword::Vigilance);
    assert_eq!(after.last_activation_turns["c1"], 2);
    assert_eq!(after.chosen_colors["c1"], ManaColor::Red);
    assert!(after.initiative_present_as_null);
    assert!(after.day_night_present_as_null);
    assert!(after.planar_table_present_as_null);
}

#[test]
fn missing_core_owners_return_explicit_unsupported() {
    let cases = [
        (r#", "monarch": "p1""#, "", ""),
        (r#", "monarch_exiles": [{"card": "c1"}]"#, "", ""),
        (r#", "initiative": "p1""#, "", ""),
        (r#", "day_night": "day""#, "", ""),
        (r#", "planar_table": {"game_id": "g-conditions"}"#, "", ""),
        ("", r#", "dungeon_journey": {"completed": 1, "active": {"incarnation": 2}}"#, ""),
        ("", "", r#", "goaded_by": [{"player": "p2"}]"#),
        ("", "", r#", "suspected_at": 10"#),
        ("", "", r#", "monstrous_value": 3"#),
        ("", "", r#", "renowned": true"#),
        ("", "", r#", "harnessed": true"#),
        ("", "", r#", "class_level": 2"#),
        ("", "", r#", "unearthed": true"#),
        ("", "", r#", "counters": {"flying": 1}, "keyword_counter_timestamps": {"flying": 5}"#),
    ];

    for (top, player, card) in cases {
        let verified = test_verified_from_json(&base_state_json(top, player, card));
        let err = read_conditions(&verified, &empty_timestamps())
            .expect_err("expected Unsupported for missing core owner");
        assert_eq!(
            err.kind(),
            io::ErrorKind::Unsupported,
            "unexpected error for ({top}, {player}, {card}): {err}"
        );
    }

    // Malformed day_night string -> InvalidData
    let bad_day_night = test_verified_from_json(&base_state_json(r#", "day_night": "twilight""#, "", ""));
    assert_eq!(
        read_conditions(&bad_day_night, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Malformed dungeon_journey (active.incarnation != completed + 1) -> InvalidData
    let bad_dungeon = test_verified_from_json(&base_state_json(
        "",
        r#", "dungeon_journey": {"completed": 1, "active": {"incarnation": 4}}"#,
        "",
    ));
    assert_eq!(
        read_conditions(&bad_dungeon, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // Orphaned keyword_counter_timestamps without matching counter -> InvalidData
    let orphan_stamp = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "keyword_counter_timestamps": {"flying": 5}"#,
    ));
    assert_eq!(
        read_conditions(&orphan_stamp, &empty_timestamps())
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );
}

#[test]
fn apply_to_draft_rolls_back_on_error() {
    let verified = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": []"#,
        r#", "dungeon_journey": null"#,
        r#", "counters": {"+1/+1": 1}"#,
    ));
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("read valid");
    let projection = from_verified(admitted);

    let mut draft = verified.draft();
    let corrupted_players = serde_json::json!({});
    draft
        .set("players", &corrupted_players)
        .expect("set empty players");
    let before_cards = draft
        .state_member("cards")
        .expect("cards present")
        .get()
        .to_owned();
    let before_redirs = draft
        .state_member("damage_redirections")
        .expect("redirs present")
        .get()
        .to_owned();

    let err = apply_to_draft(&projection, &mut draft)
        .expect_err("missing player p1 must fail before committing edits");
    assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    assert_eq!(
        draft.state_member("cards").expect("cards unchanged").get(),
        before_cards
    );
    assert_eq!(
        draft
            .state_member("damage_redirections")
            .expect("redirs unchanged")
            .get(),
        before_redirs
    );
}

#[test]
fn apply_to_draft_rolls_back_when_admitted_card_disappears() {
    let verified = test_verified_from_json(&base_state_json(
        r#", "damage_redirections": []"#,
        r#", "dungeon_journey": null"#,
        r#", "counters": {"+1/+1": 2}"#,
    ));
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("read valid");
    let projection = from_verified(admitted);

    let mut draft = verified.draft();
    draft
        .set("cards", &serde_json::json!({}))
        .expect("drop cards");
    let before_players = draft
        .state_member("players")
        .expect("players present")
        .get()
        .to_owned();

    let err = apply_to_draft(&projection, &mut draft)
        .expect_err("missing card with counters must fail before committing edits");
    assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    assert_eq!(
        draft.state_member("players").expect("players unchanged").get(),
        before_players
    );
}

#[test]
fn public_source_counter_commander_attached_counter_absence_and_mana_value_conditions() {
    let state_json = r#"{
  "game_id": "g-cond-eval",
  "revision": 2,
  "players": {
    "p1": {"seat": "p1", "life": 40},
    "p2": {"seat": "p2", "life": 40}
  },
  "cards": {
    "cmd": {
      "object_id": "cmd",
      "zone": "battlefield",
      "controller": "p1",
      "owner": "p1",
      "phased_out": false,
      "is_commander": true,
      "is_token": false,
      "tapped": false,
      "mana_value": 3,
      "card_types": ["creature"],
      "subtypes": ["elf"],
      "counters": {"+1/+1": 2},
      "attachments": ["eq1", "au1"]
    },
    "eq1": {
      "object_id": "eq1",
      "zone": "battlefield",
      "controller": "p1",
      "owner": "p1",
      "phased_out": false,
      "mana_value": 2,
      "card_types": ["artifact"],
      "subtypes": ["equipment"],
      "attached_to": "cmd"
    },
    "au1": {
      "object_id": "au1",
      "zone": "battlefield",
      "controller": "p1",
      "owner": "p1",
      "phased_out": false,
      "mana_value": 1,
      "card_types": ["enchantment"],
      "subtypes": ["aura"],
      "attached_to": "cmd"
    }
  }
}"#;
    let verified = test_verified_from_json(state_json);
    let admitted = read_conditions(&verified, &empty_timestamps()).expect("read conditions");
    let facts = read_condition_card_facts(&verified).expect("read condition facts");
    assert!(facts["cmd"].is_equipped(&facts));
    assert!(facts["cmd"].is_enchanted(&facts));
    assert!(!facts["eq1"].is_equipped(&facts));

    // SourceCounterAtLeast
    let enough_counters = PublicCondition::SourceCounterAtLeast {
        counter: CounterKind::PlusOnePlusOne,
        minimum: 2,
    };
    let too_many_counters = PublicCondition::SourceCounterAtLeast {
        counter: CounterKind::PlusOnePlusOne,
        minimum: 3,
    };
    assert!(
        evaluate_restored_public_condition(&enough_counters, &admitted, &facts, "cmd", None, None)
            .expect("eval >= 2")
    );
    assert!(
        !evaluate_restored_public_condition(
            &too_many_counters,
            &admitted,
            &facts,
            "cmd",
            None,
            None
        )
        .expect("eval >= 3")
    );
    assert_eq!(
        validate_public_condition(&PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 0,
        })
        .unwrap_err()
        .kind(),
        io::ErrorKind::Unsupported
    );

    // ControllerControlsOwnCommander
    assert!(
        evaluate_restored_public_condition(
            &PublicCondition::ControllerControlsOwnCommander,
            &admitted,
            &facts,
            "cmd",
            None,
            None
        )
        .expect("controls own commander")
    );

    // Counter absence (present -> false, absent -> true, bad token -> InvalidData)
    assert!(!counter_is_absent(&admitted, "cmd", "+1/+1").expect("check present"));
    assert!(counter_is_absent(&admitted, "cmd", "stun").expect("check absent"));
    assert_eq!(
        counter_is_absent(&admitted, "cmd", "Stun")
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // ManaValueFilter strict matching & absent rejection
    assert!(matches_mana_value(ManaValueFilter::Equal(3), facts["cmd"].mana_value, "mv").unwrap());
    assert!(matches_mana_value(ManaValueFilter::AtMost(3), facts["cmd"].mana_value, "mv").unwrap());
    assert!(!matches_mana_value(ManaValueFilter::AtLeast(4), facts["cmd"].mana_value, "mv").unwrap());
    assert_eq!(
        matches_mana_value(ManaValueFilter::Equal(0), None, "state.cards.x.mana_value")
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidData
    );

    // ObjectMatches with equipped + enchanted + counter_absence + mana_value
    let equipped_cond = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Source,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            mana_value: Some(ManaValueFilter::Equal(3)),
            counter_absence: Some("stun".to_owned()),
            state_predicate: Some(ObjectStatePredicate {
                equipped: Some(true),
                enchanted: Some(true),
                has_any_counter: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
    };
    assert!(
        evaluate_restored_public_condition(&equipped_cond, &admitted, &facts, "cmd", None, None)
            .expect("equipped+enchanted creature matches")
    );

    // QueryDomain::AttachedToSource count
    let attached_count = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::AttachedToSource,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 2,
    };
    assert!(
        evaluate_restored_public_condition(&attached_count, &admitted, &facts, "cmd", None, None)
            .expect("2 attachments match")
    );

    // Unsupported predicate axis (`power`) and unmodeled `goaded` fail closed
    let devotion = PublicCondition::ControllerDevotionAtLeastLibrarySize {
        color: ManaColor::Blue,
    };
    validate_public_condition(&devotion).expect("valid colored devotion condition");
    let error = evaluate_restored_public_condition(&devotion, &admitted, &facts, "cmd", None, None)
        .expect_err("restored facts cannot evaluate devotion");
    assert_eq!(error.kind(), io::ErrorKind::Unsupported);
    assert!(error.to_string().contains("controller_devotion_at_least_library_size"));
    assert!(validate_public_condition(&PublicCondition::ControllerDevotionAtLeastLibrarySize {
        color: ManaColor::Colorless,
    }).is_err());

    let power_cond = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Source,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            power: Some(PowerBound::AtLeast(2)),
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(
        evaluate_restored_public_condition(&power_cond, &admitted, &facts, "cmd", None, None)
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    let target_cond = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Source,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            target_predicate: Some(TargetPredicateFilter::ControllerControlsIsland),
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(
        evaluate_restored_public_condition(&target_cond, &admitted, &facts, "cmd", None, None)
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    let goaded_cond = PublicCondition::ObjectMatches {
        subject: ConditionSubject::Source,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                goaded: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(
        evaluate_restored_public_condition(&goaded_cond, &admitted, &facts, "cmd", None, None)
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );

    // Cold reopen round-trip of condition card facts
    let mut draft = verified.draft();
    apply_condition_card_facts_to_draft(&facts, &mut draft).expect("apply facts");
    let encoded = draft.encode().expect("encode facts");
    let reopened = test_reopen_encoded(&encoded, "g-cond-eval").expect("reopen facts");
    verify_restored_condition_facts(&reopened, &facts).expect("verify facts round-trip");
}

#[test]
fn condition_card_facts_reject_self_attach_dangling_and_mismatch_and_intervening_checks() {
    let self_attach = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "attached_to": "c1""#,
    ));
    assert_eq!(
        read_condition_card_facts(&self_attach).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );

    let dangling = test_verified_from_json(&base_state_json(
        "",
        "",
        r#", "attached_to": "missing-card""#,
    ));
    assert_eq!(
        read_condition_card_facts(&dangling).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );

    let bad_mv = test_verified_from_json(&base_state_json("", "", r#", "mana_value": -1"#));
    assert_eq!(
        read_condition_card_facts(&bad_mv).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );

    let mismatch = test_verified_from_json(
        r#"{
  "game_id": "g-cond-mismatch",
  "revision": 1,
  "players": {"p1": {"seat": "p1", "life": 40}},
  "cards": {
    "a": {"object_id": "a", "zone": "battlefield", "phased_out": false, "attached_to": "b"},
    "b": {"object_id": "b", "zone": "battlefield", "phased_out": false, "attachments": []}
  }
}"#,
    );
    assert_eq!(
        read_condition_card_facts(&mismatch).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );

    // InterveningCondition validation
    let valid_intervening = InterveningCondition::BattlefieldCountAtLeast {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 1,
    };
    validate_intervening_condition(&valid_intervening).expect("valid intervening");
    validate_intervening_condition(&InterveningCondition::OpponentHasMoreLands)
        .expect("opponent has more lands valid");
    validate_intervening_condition(&InterveningCondition::EntrantNameAbsent)
        .expect("entrant name absent valid");
    validate_intervening_condition(&InterveningCondition::OtherEnteredLandSubtypeCount {
        subtype: "forest".into(), minimum: 5,
    }).expect("entrant-relative land count valid");
    for (subtype, minimum) in [("forest", 0), ("Forest", 5)] {
        assert!(validate_intervening_condition(&InterveningCondition::OtherEnteredLandSubtypeCount {
            subtype: subtype.into(), minimum,
        }).is_err());
    }
    validate_intervening_condition(&InterveningCondition::SourceInZone {
        zone: Zone::Graveyard,
    })
    .expect("source zone valid");
    validate_intervening_condition(&InterveningCondition::SourceHasTypes {
        zone: Zone::Battlefield,
        types_all: vec![CardType::Enchantment],
    })
    .expect("source types valid");
    validate_intervening_condition(&InterveningCondition::SourceCounterAtLeast {
        counter: "+1/+1".to_owned(),
        minimum: 1,
    })
    .expect("valid source counter at least");
    validate_intervening_condition(&InterveningCondition::SourceCounterAbsent {
        counter: "stun".to_owned(),
    })
    .expect("valid source counter absent");

    for bad in [
        InterveningCondition::SourceHasTypes {
            zone: Zone::Battlefield,
            types_all: vec![],
        },
        InterveningCondition::SourceCounterAtLeast {
            counter: "+1/+1".to_owned(),
            minimum: 0,
        },
        InterveningCondition::SourceCounterAtLeast {
            counter: "Charge".to_owned(),
            minimum: 1,
        },
        InterveningCondition::SourceCounterAbsent {
            counter: "  ".to_owned(),
        },
        InterveningCondition::SourceCounterAbsent {
            counter: "Stun".to_owned(),
        },
        InterveningCondition::SourceCounterAbsent {
            counter: "a".repeat(65),
        },
    ] {
        assert_eq!(
            validate_intervening_condition(&bad).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
    }

    let negative_bound = InterveningCondition::BattlefieldCountAtLeast {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: -1,
    };
    assert_eq!(
        validate_intervening_condition(&negative_bound)
            .unwrap_err()
            .kind(),
        io::ErrorKind::Unsupported
    );
}

#[test]
fn case_thresholds_and_surge_use_native_condition_shapes() {
    use _np_rules_native::game::events::CaseSolveCondition;
    let colors = |minimum| InterveningCondition::ToSolveCase {
        condition: CaseSolveCondition::ControlledPermanentColors { minimum },
    };
    validate_intervening_condition(&colors(5)).unwrap();
    for invalid in [0, 6] {
        assert!(validate_intervening_condition(&colors(invalid)).is_err());
    }
    validate_intervening_condition(&InterveningCondition::SourceSurgePaid).unwrap();
}
