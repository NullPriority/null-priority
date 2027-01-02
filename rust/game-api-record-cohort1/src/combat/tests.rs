//! Unit tests for the 10 saved-game v3 combat and commander-provenance fields
//! handled by `native_record::admission::combat`.
//!
//! All tests use real `record_state::decode_verified` admission/reopen via
//! `test_verified_from_json` and `test_reopen_encoded` with zero `#[ignore]`
//! stubs.

use std::collections::BTreeMap;
use std::io::{self, ErrorKind};

use serde_json::{Value, json, value::RawValue};

use null_priority_record_codec::VerifiedCheckpoint;
use null_priority_record_codec::native_record::admission::{test_reopen_encoded, test_verified_from_json};
use null_priority_record_codec::native_record::dialect::MarkerPresence;

use super::read::{
    AttackingEntryPublicationMode, BattleCryResolutionMode, BlockAssignmentPair,
    BlockCharacteristicsMode, BlockPairEventKind, BlockParticipant, CombatDialect,
    CommanderDamageIdentityMode, EnlistOfferMode, NinjutsuBandRetentionMode, NinjutsuRevealMode,
    ParticipantIncarnation, QualifiedAttackFactsMode, SealedBlockCharacteristics,
    TokenAttackHistoryMode, UnblockedAttackerEventMode, read_combat, verify_block_pair_binding,
};
use super::write::{
    allows_ninjutsu_reveal, apply_to_draft, emits_player_attacked_unblocked, from_verified,
    preserves_ninjutsu_bands, verify_round_trip,
};

const GAME_ID: &str = "game-combat-test-001";

/// The 3 markers whose committed Python readers reject explicit JSON `null`
/// on `state` or `config` (so Rust must fail closed with `ErrorKind::InvalidData`).
const NULL_REJECTED_STATE_MARKERS: [&str; 2] = [
    "ninjutsu_reveal_version",
    "enlist_offer_version",
];

/// The 7 state markers that accept explicit JSON `null` as historical `None`
/// on checkpoint load (while `manifest.format` still rejects explicit `null`).
const NULL_TOLERANT_STATE_MARKERS: [&str; 7] = [
    "commander_damage_identity_version",
    "qualified_attack_facts_version",
    "battle_cry_resolution_version",
    "ninjutsu_band_retention_version",
    "attacking_entry_publication_version",
    "block_characteristics_version",
    "unblocked_attacker_event_version",
];

/// All 9 `GameState` version markers owned by the `combat` admission module.
const ALL_COMBAT_STATE_MARKERS: [&str; 9] = [
    "commander_damage_identity_version",
    "ninjutsu_reveal_version",
    "qualified_attack_facts_version",
    "battle_cry_resolution_version",
    "ninjutsu_band_retention_version",
    "attacking_entry_publication_version",
    "enlist_offer_version",
    "block_characteristics_version",
    "unblocked_attacker_event_version",
];

/// Manifest-validated markers (note: `qualified_attack_facts_version` and
/// `token_attack_history_version` are not checked in `record_state_provenance.py`).
const MANIFEST_VALIDATED_MARKERS: [&str; 8] = [
    "commander_damage_identity_version",
    "ninjutsu_reveal_version",
    "battle_cry_resolution_version",
    "ninjutsu_band_retention_version",
    "attacking_entry_publication_version",
    "enlist_offer_version",
    "block_characteristics_version",
    "unblocked_attacker_event_version",
];

fn verified_from_value(state: &Value) -> VerifiedCheckpoint {
    let text = serde_json::to_string(state).expect("serialize test state");
    test_verified_from_json(&text)
}

fn manifest_format_map(value: Value) -> BTreeMap<String, Box<RawValue>> {
    serde_json::from_value(value).expect("valid manifest format map")
}

fn raw_config_map(verified: &VerifiedCheckpoint) -> BTreeMap<String, Box<RawValue>> {
    match verified.state_member("config") {
        Some(config_raw) => {
            serde_json::from_str(config_raw.get()).expect("config JSON object")
        }
        None => BTreeMap::new(),
    }
}

fn raw_config_out(config_out: &BTreeMap<String, Value>) -> BTreeMap<String, Box<RawValue>> {
    config_out
        .iter()
        .map(|(k, v)| {
            (
                k.clone(),
                serde_json::value::to_raw_value(v).expect("raw config value"),
            )
        })
        .collect()
}

fn read_from_verified(
    verified: &VerifiedCheckpoint,
    manifest: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<CombatDialect> {
    let config_raw = raw_config_map(verified);
    Ok(read_combat(verified, &config_raw, manifest)?.dialect)
}

fn full_current_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "commander_damage_identity_version": 2,
        "ninjutsu_reveal_version": 1,
        "qualified_attack_facts_version": 3,
        "battle_cry_resolution_version": 1,
        "ninjutsu_band_retention_version": 1,
        "attacking_entry_publication_version": 2,
        "enlist_offer_version": 1,
        "block_characteristics_version": 1,
        "unblocked_attacker_event_version": 2,
        "config": {
            "token_attack_history_version": 1
        }
    })
}

fn full_current_manifest() -> BTreeMap<String, Box<RawValue>> {
    manifest_format_map(json!({
        "commander_damage_identity_version": 2,
        "ninjutsu_reveal_version": 1,
        "battle_cry_resolution_version": 1,
        "ninjutsu_band_retention_version": 1,
        "attacking_entry_publication_version": 2,
        "enlist_offer_version": 1,
        "block_characteristics_version": 1,
        "unblocked_attacker_event_version": 2
    }))
}

fn absent_state() -> Value {
    json!({
        "game_id": GAME_ID,
        "revision": 1,
        "events": [],
        "capabilities": {},
        "config": {}
    })
}

fn assert_invalid_data<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(context);
    assert_eq!(err.kind(), ErrorKind::InvalidData, "{context}: {err}");
}

fn assert_unsupported<T: std::fmt::Debug>(result: io::Result<T>, context: &str) {
    let err = result.expect_err(context);
    assert_eq!(err.kind(), ErrorKind::Unsupported, "{context}: {err}");
}

// 1. Full 10-field current round-trip -> apply_to_draft -> encode -> test_reopen_encoded -> verify_round_trip
#[test]
fn combat_full_10_field_current_round_trip_verifies_after_cold_reopen() {
    let state = full_current_state();
    let manifest = full_current_manifest();
    let verified = verified_from_value(&state);

    let dialect = read_from_verified(&verified, Some(&manifest))
        .expect("current 10-field combat dialect should read cleanly");

    assert_eq!(
        dialect.commander_damage_identity,
        CommanderDamageIdentityMode::V2Designation
    );
    assert_eq!(dialect.ninjutsu_reveal, NinjutsuRevealMode::V1PerActivation);
    assert_eq!(
        dialect.qualified_attack_facts,
        QualifiedAttackFactsMode::V3EffectiveStatsAndKeywords
    );
    assert_eq!(
        dialect.battle_cry_resolution,
        BattleCryResolutionMode::V1LiveAttackers
    );
    assert_eq!(
        dialect.ninjutsu_band_retention,
        NinjutsuBandRetentionMode::V1Retain
    );
    assert_eq!(
        dialect.attacking_entry_publication,
        AttackingEntryPublicationMode::V2Simultaneous
    );
    assert_eq!(dialect.enlist_offer, EnlistOfferMode::V1PostFix);
    assert_eq!(
        dialect.block_characteristics,
        BlockCharacteristicsMode::V1Sealed
    );
    assert_eq!(
        dialect.unblocked_attacker_event,
        UnblockedAttackerEventMode::V2CreatureAndPlayerPair
    );
    assert_eq!(
        dialect.token_attack_history,
        TokenAttackHistoryMode::V1TurnHistory
    );

    let projection = from_verified(dialect);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out)
        .expect("apply combat projection to draft");

    let encoded = draft.encode().expect("encode checkpoint draft");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("cold reopen checkpoint");
    verify_round_trip(&projection, &reopened, &raw_config_out(&config_out), Some(&manifest))
        .expect("verify combat round-trip after cold reopen");

    for (key, expected) in [
        ("commander_damage_identity_version", "2"),
        ("ninjutsu_reveal_version", "1"),
        ("qualified_attack_facts_version", "3"),
        ("battle_cry_resolution_version", "1"),
        ("ninjutsu_band_retention_version", "1"),
        ("attacking_entry_publication_version", "2"),
        ("enlist_offer_version", "1"),
        ("block_characteristics_version", "1"),
        ("unblocked_attacker_event_version", "2"),
    ] {
        assert_eq!(
            reopened.state_member(key).map(RawValue::get),
            Some(expected),
            "reopened state must preserve {key}={expected}"
        );
    }
    assert_eq!(config_out.get("token_attack_history_version"), Some(&json!(1)));
}

// 2. Absent markers stay absent and omit keys on projection
#[test]
fn combat_absent_markers_stay_absent_and_omit_keys() {
    let verified = verified_from_value(&absent_state());
    let manifest = manifest_format_map(json!({}));

    let dialect = read_from_verified(&verified, Some(&manifest))
        .expect("all-absent combat dialect must validate as historical None");

    assert_eq!(
        dialect.commander_damage_identity,
        CommanderDamageIdentityMode::LegacyOracleId
    );
    assert_eq!(dialect.ninjutsu_reveal, NinjutsuRevealMode::LegacyUnscoped);
    assert_eq!(
        dialect.qualified_attack_facts,
        QualifiedAttackFactsMode::LegacyNone
    );
    assert_eq!(
        dialect.battle_cry_resolution,
        BattleCryResolutionMode::LegacyDeclaredSet
    );
    assert_eq!(
        dialect.ninjutsu_band_retention,
        NinjutsuBandRetentionMode::LegacyClearBands
    );
    assert_eq!(
        dialect.attacking_entry_publication,
        AttackingEntryPublicationMode::LegacyNone
    );
    assert_eq!(dialect.enlist_offer, EnlistOfferMode::LegacyPreFix);
    assert_eq!(
        dialect.block_characteristics,
        BlockCharacteristicsMode::LegacyNone
    );
    assert_eq!(
        dialect.unblocked_attacker_event,
        UnblockedAttackerEventMode::LegacyNone
    );
    assert_eq!(
        dialect.token_attack_history,
        TokenAttackHistoryMode::LegacyDisabled
    );

    let projection = from_verified(dialect);
    let mut draft = verified.draft();
    let mut config_out = BTreeMap::new();
    apply_to_draft(&projection, &mut draft, &mut config_out).expect("apply absent projection");

    let encoded = draft.encode().expect("encode absent checkpoint");
    let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen absent checkpoint");
    verify_round_trip(&projection, &reopened, &raw_config_out(&config_out), Some(&manifest))
        .expect("verify absent round-trip");

    for key in ALL_COMBAT_STATE_MARKERS {
        assert!(
            reopened.state_member(key).is_none(),
            "absent marker {key} must remain omitted on reopen"
        );
    }
    assert!(!config_out.contains_key("token_attack_history_version"));
}

// 3. Historical preservation without silent rewrite
#[test]
fn combat_historical_versions_preserved_without_silent_upgrade() {
    for qaf_ver in [1u64, 2u64] {
        let mut state = absent_state();
        let obj = state.as_object_mut().expect("state object");
        obj.insert("qualified_attack_facts_version".to_owned(), json!(qaf_ver));
        obj.insert("attacking_entry_publication_version".to_owned(), json!(1));
        obj.insert("unblocked_attacker_event_version".to_owned(), json!(1));
        // commander_damage_identity_version intentionally omitted -> legacy oracle-id (manifest 1)

        let manifest = manifest_format_map(json!({
            "commander_damage_identity_version": 1,
            "attacking_entry_publication_version": 1,
            "unblocked_attacker_event_version": 1
        }));

        let verified = verified_from_value(&state);
        let dialect = read_from_verified(&verified, Some(&manifest))
            .expect("historical combat marker combination must validate");

        assert_eq!(
            dialect.commander_damage_identity,
            CommanderDamageIdentityMode::LegacyOracleId
        );
        assert_eq!(
            dialect.qualified_attack_facts,
            if qaf_ver == 1 {
                QualifiedAttackFactsMode::V1
            } else {
                QualifiedAttackFactsMode::V2
            }
        );
        assert_eq!(
            dialect.attacking_entry_publication,
            AttackingEntryPublicationMode::V1SubscriberSimultaneous
        );
        assert_eq!(
            dialect.unblocked_attacker_event,
            UnblockedAttackerEventMode::V1CreatureOnly
        );

        let projection = from_verified(dialect);
        let mut draft = verified.draft();
        let mut config_out = BTreeMap::new();
        apply_to_draft(&projection, &mut draft, &mut config_out)
            .expect("apply historical projection");
        let encoded = draft.encode().expect("encode historical checkpoint");
        let reopened = test_reopen_encoded(&encoded, GAME_ID).expect("reopen historical checkpoint");
        verify_round_trip(&projection, &reopened, &raw_config_out(&config_out), Some(&manifest))
            .expect("historical round-trip must preserve exact versions");

        assert!(reopened.state_member("commander_damage_identity_version").is_none());
        assert_eq!(
            reopened
                .state_member("qualified_attack_facts_version")
                .map(RawValue::get),
            Some(qaf_ver.to_string()).as_deref()
        );
        assert_eq!(
            reopened
                .state_member("attacking_entry_publication_version")
                .map(RawValue::get),
            Some("1")
        );
        assert_eq!(
            reopened
                .state_member("unblocked_attacker_event_version")
                .map(RawValue::get),
            Some("1")
        );
    }

    // All 7 null-tolerant state markers accept explicit null on checkpoint load as historical None.
    let mut null_tolerant_state = absent_state();
    for key in NULL_TOLERANT_STATE_MARKERS {
        null_tolerant_state
            .as_object_mut()
            .expect("state object")
            .insert(key.to_owned(), Value::Null);
    }
    let verified_null = verified_from_value(&null_tolerant_state);
    let dialect_null = read_from_verified(&verified_null, None)
        .expect("7 null-tolerant state markers must accept explicit null as None");
    assert_eq!(
        dialect_null.commander_damage_identity,
        CommanderDamageIdentityMode::LegacyOracleId
    );
    assert_eq!(
        dialect_null.qualified_attack_facts,
        QualifiedAttackFactsMode::LegacyNone
    );
    assert_eq!(
        dialect_null.battle_cry_resolution,
        BattleCryResolutionMode::LegacyDeclaredSet
    );
    assert_eq!(
        dialect_null.ninjutsu_band_retention,
        NinjutsuBandRetentionMode::LegacyClearBands
    );
    assert_eq!(
        dialect_null.attacking_entry_publication,
        AttackingEntryPublicationMode::LegacyNone
    );
    assert_eq!(
        dialect_null.block_characteristics,
        BlockCharacteristicsMode::LegacyNone
    );
    assert_eq!(
        dialect_null.unblocked_attacker_event,
        UnblockedAttackerEventMode::LegacyNone
    );
}

// 4. Explicit null rejected on ninjutsu_reveal_version, enlist_offer_version, token_attack_history_version
#[test]
fn combat_explicit_null_rejected_on_three_strict_markers() {
    for key in NULL_REJECTED_STATE_MARKERS {
        let mut state = full_current_state();
        state
            .as_object_mut()
            .expect("state object")
            .insert(key.to_owned(), Value::Null);
        assert_invalid_data(
            read_from_verified(&verified_from_value(&state), None),
            &format!("explicit null must reject on state.{key}"),
        );
    }

    let mut cfg_null_state = full_current_state();
    cfg_null_state["config"]["token_attack_history_version"] = Value::Null;
    assert_invalid_data(
        read_from_verified(&verified_from_value(&cfg_null_state), None),
        "explicit null must reject on config.token_attack_history_version",
    );

    // manifest.format rejects explicit null on all manifest-validated combat markers.
    let valid_verified = verified_from_value(&absent_state());
    for key in MANIFEST_VALIDATED_MARKERS {
        let mut manifest_obj = serde_json::Map::new();
        manifest_obj.insert(key.to_owned(), Value::Null);
        let manifest = manifest_format_map(Value::Object(manifest_obj));
        assert_invalid_data(
            read_from_verified(&valid_verified, Some(&manifest)),
            &format!("explicit null must reject on manifest.format.{key}"),
        );
    }
}

// 5. commander_damage_identity_version: 1 rejected on state + manifest parity (None -> 1, 2 -> 2)
#[test]
fn combat_commander_damage_identity_v1_rejected_on_state_and_manifest_parity() {
    // State value 1 is illegal at runtime in GameState (commander.py:96-98).
    let mut state_v1 = full_current_state();
    state_v1["commander_damage_identity_version"] = json!(1);
    let err = read_from_verified(&verified_from_value(&state_v1), None)
        .expect_err("commander_damage_identity_version: 1 must be rejected on state");
    assert!(
        matches!(err.kind(), ErrorKind::InvalidData | ErrorKind::Unsupported),
        "expected InvalidData or Unsupported for state commander_damage_identity_version=1, got {err}"
    );

    // Parity: state None -> manifest absent or 1 OK; manifest 2 fails.
    let legacy_verified = verified_from_value(&absent_state());
    assert!(read_from_verified(&legacy_verified, Some(&manifest_format_map(json!({})))).is_ok());
    assert!(
        read_from_verified(
            &legacy_verified,
            Some(&manifest_format_map(json!({ "commander_damage_identity_version": 1 })))
        )
        .is_ok()
    );
    assert_invalid_data(
        read_from_verified(
            &legacy_verified,
            Some(&manifest_format_map(json!({ "commander_damage_identity_version": 2 }))),
        ),
        "state None must reject manifest commander_damage_identity_version=2",
    );

    // Parity: state 2 -> manifest 2 OK; manifest 1 or absent fails.
    let v2_verified = verified_from_value(&full_current_state());
    assert!(
        read_from_verified(
            &v2_verified,
            Some(&manifest_format_map(json!({
                "commander_damage_identity_version": 2,
                "ninjutsu_reveal_version": 1,
                "battle_cry_resolution_version": 1,
                "ninjutsu_band_retention_version": 1,
                "attacking_entry_publication_version": 2,
                "enlist_offer_version": 1,
                "block_characteristics_version": 1,
                "unblocked_attacker_event_version": 2
            })))
        )
        .is_ok()
    );
    for bad_manifest_val in [None, Some(json!(1))] {
        let mut manifest_val = json!({
            "ninjutsu_reveal_version": 1,
            "battle_cry_resolution_version": 1,
            "ninjutsu_band_retention_version": 1,
            "attacking_entry_publication_version": 2,
            "enlist_offer_version": 1,
            "block_characteristics_version": 1,
            "unblocked_attacker_event_version": 2
        });
        if let Some(v) = bad_manifest_val {
            manifest_val["commander_damage_identity_version"] = v;
        }
        assert_invalid_data(
            read_from_verified(&v2_verified, Some(&manifest_format_map(manifest_val))),
            "state commander_damage_identity_version=2 must reject manifest != 2",
        );
    }

    // Unsupported manifest values 0 and 3.
    for bad_ver in [0, 3] {
        let manifest = manifest_format_map(json!({
            "commander_damage_identity_version": bad_ver
        }));
        assert_unsupported(
            read_from_verified(&legacy_verified, Some(&manifest)),
            &format!("unsupported manifest commander_damage_identity_version={bad_ver}"),
        );
    }
}

// 6. Simultaneous attacking entry (pub == 2 && retention == 1)
#[test]
fn combat_simultaneous_attacking_entry_requires_pub_v2_and_retention_v1() {
    let mut base = read_from_verified(&verified_from_value(&full_current_state()), Some(&full_current_manifest()))
        .expect("current combat dialect");
    assert!(preserves_ninjutsu_bands(&base));

    base.ninjutsu_band_retention = NinjutsuBandRetentionMode::LegacyClearBands;
    assert!(!preserves_ninjutsu_bands(&base));

    base.attacking_entry_publication = AttackingEntryPublicationMode::V1SubscriberSimultaneous;
    base.ninjutsu_band_retention = NinjutsuBandRetentionMode::V1Retain;
    assert!(!preserves_ninjutsu_bands(&base));

    base.attacking_entry_publication = AttackingEntryPublicationMode::LegacyNone;
    assert!(!preserves_ninjutsu_bands(&base));
}

// 7. emits_player_attacked_unblocked (v2 only)
#[test]
fn combat_emits_player_attacked_unblocked_only_for_v2() {
    let mut dialect = read_from_verified(&verified_from_value(&full_current_state()), Some(&full_current_manifest()))
        .expect("current combat dialect");
    assert!(emits_player_attacked_unblocked(&dialect));

    dialect.unblocked_attacker_event = UnblockedAttackerEventMode::V1CreatureOnly;
    assert!(!emits_player_attacked_unblocked(&dialect));

    dialect.unblocked_attacker_event = UnblockedAttackerEventMode::LegacyNone;
    assert!(!emits_player_attacked_unblocked(&dialect));

    let absent = read_from_verified(&verified_from_value(&absent_state()), None)
        .expect("absent combat dialect");
    assert!(!emits_player_attacked_unblocked(&absent));

    let mut null_state = absent_state();
    null_state["unblocked_attacker_event_version"] = Value::Null;
    let null_dialect = read_from_verified(&verified_from_value(&null_state), None)
        .expect("null unblocked_attacker_event_version dialect");
    assert!(!emits_player_attacked_unblocked(&null_dialect));
}

// 8. verify_block_pair_binding stale incarnation / mismatched pair
#[test]
fn combat_verify_block_pair_binding_rejects_stale_incarnation_and_swapped_defender() {
    let attacker = BlockParticipant {
        reference: "ref-atk-1".to_owned(),
        incarnation: ParticipantIncarnation {
            object_id: "obj-atk-1".to_owned(),
            logical_object_id: "obj-atk-1@1".to_owned(),
        },
    };
    let blocker = BlockParticipant {
        reference: "ref-blk-1".to_owned(),
        incarnation: ParticipantIncarnation {
            object_id: "obj-blk-1".to_owned(),
            logical_object_id: "obj-blk-1@1".to_owned(),
        },
    };
    let participants = [attacker.clone(), blocker.clone()];
    let assignments = [BlockAssignmentPair {
        attacker_object_id: "obj-atk-1".to_owned(),
        blocker_object_id: "obj-blk-1".to_owned(),
    }];
    let facts = SealedBlockCharacteristics {
        schema_version: 1,
        object_id: "obj-blk-1".to_owned(),
        reference: "ref-blk-1".to_owned(),
        logical_object_id: "obj-blk-1@1".to_owned(),
        owner: "p2".to_owned(),
        controller: "p2".to_owned(),
        power: Some(2),
        toughness: Some(3),
        types: vec!["creature".to_owned()],
        subtypes: vec!["human".to_owned()],
        supertypes: vec![],
        colors: vec!["W".to_owned()],
        keywords: vec!["vigilance".to_owned()],
    };

    // Exact match passes.
    verify_block_pair_binding(
        BlockPairEventKind::CreatureBecomesBlockedBy,
        "ref-atk-1",
        "ref-blk-1",
        &participants,
        &assignments,
        &facts,
    )
    .expect("matching attacker/blocker incarnations and pair must pass");

    // Stale blocker incarnation rejected.
    let mut stale_blocker_facts = facts.clone();
    stale_blocker_facts.logical_object_id = "obj-blk-1@0".to_owned();
    assert_invalid_data(
        verify_block_pair_binding(
            BlockPairEventKind::CreatureBecomesBlockedBy,
            "ref-atk-1",
            "ref-blk-1",
            &participants,
            &assignments,
            &stale_blocker_facts,
        ),
        "stale blocker logical_object_id must fail closed",
    );

    // Mismatched counterpart object_id rejected.
    let mut wrong_oid_facts = facts.clone();
    wrong_oid_facts.object_id = "obj-blk-2".to_owned();
    assert_invalid_data(
        verify_block_pair_binding(
            BlockPairEventKind::CreatureBecomesBlockedBy,
            "ref-atk-1",
            "ref-blk-1",
            &participants,
            &assignments,
            &wrong_oid_facts,
        ),
        "mismatched blocker object_id must fail closed",
    );

    // Mismatched counterpart reference rejected.
    assert_invalid_data(
        verify_block_pair_binding(
            BlockPairEventKind::CreatureBecomesBlockedBy,
            "ref-atk-1",
            "ref-blk-other",
            &participants,
            &assignments,
            &facts,
        ),
        "mismatched counterpart reference must fail closed",
    );

    // Swapped event kind without matching assignment pair rejected.
    assert_invalid_data(
        verify_block_pair_binding(
            BlockPairEventKind::CreatureBlocks,
            "ref-atk-1",
            "ref-blk-1",
            &participants,
            &assignments,
            &facts,
        ),
        "swapped block pair event kind must fail closed",
    );

    // Missing assignment pair rejected.
    assert_invalid_data(
        verify_block_pair_binding(
            BlockPairEventKind::CreatureBecomesBlockedBy,
            "ref-atk-1",
            "ref-blk-1",
            &participants,
            &[],
            &facts,
        ),
        "missing assignment pair must fail closed",
    );
}

// 9. allows_ninjutsu_reveal privacy
#[test]
fn combat_allows_ninjutsu_reveal_enforces_owner_scope_and_privacy() {
    // Allowed only for exact original object, same logical incarnation, while still in hand.
    assert!(allows_ninjutsu_reveal(true, true, true));

    // Different object denies reveal.
    assert!(!allows_ninjutsu_reveal(false, true, true));

    // Different/stale logical incarnation denies reveal.
    assert!(!allows_ninjutsu_reveal(true, false, true));

    // Card no longer in hand denies reveal.
    assert!(!allows_ninjutsu_reveal(true, true, false));

    // All false denies reveal.
    assert!(!allows_ninjutsu_reveal(false, false, false));
}

// 10. Wrong types / future versions + rollback unchanged
#[test]
fn combat_rejects_wrong_types_and_future_versions_with_rollback_unchanged() {
    let future_cases = [
        ("commander_damage_identity_version", 3u64),
        ("ninjutsu_reveal_version", 2),
        ("qualified_attack_facts_version", 4),
        ("battle_cry_resolution_version", 2),
        ("ninjutsu_band_retention_version", 2),
        ("attacking_entry_publication_version", 3),
        ("enlist_offer_version", 2),
        ("block_characteristics_version", 2),
        ("unblocked_attacker_event_version", 3),
    ];

    for (key, future_ver) in future_cases {
        // Wrong scalar types -> InvalidData.
        for bad in [json!(true), json!(false), json!("1"), json!(1.0), json!(-1)] {
            let mut state = full_current_state();
            state
                .as_object_mut()
                .expect("state object")
                .insert(key.to_owned(), bad.clone());
            assert_invalid_data(
                read_from_verified(&verified_from_value(&state), None),
                &format!("wrong type {bad} on state.{key}"),
            );
        }

        // Zero and future versions -> Unsupported.
        for bad_ver in [0u64, future_ver] {
            let mut state = full_current_state();
            state
                .as_object_mut()
                .expect("state object")
                .insert(key.to_owned(), json!(bad_ver));
            assert_unsupported(
                read_from_verified(&verified_from_value(&state), None),
                &format!("unsupported version {bad_ver} on state.{key}"),
            );
        }
    }

    // Config marker: wrong types -> InvalidData, 0 / 2 -> Unsupported.
    for bad in [json!(true), json!(false), json!("1"), json!(1.0), json!(-1)] {
        let mut state = full_current_state();
        state["config"]["token_attack_history_version"] = bad.clone();
        assert_invalid_data(
            read_from_verified(&verified_from_value(&state), None),
            &format!("wrong type {bad} on config.token_attack_history_version"),
        );
    }
    for bad_ver in [0u64, 2] {
        let mut state = full_current_state();
        state["config"]["token_attack_history_version"] = json!(bad_ver);
        assert_unsupported(
            read_from_verified(&verified_from_value(&state), None),
            &format!("unsupported version {bad_ver} on config.token_attack_history_version"),
        );
    }

    // Rollback invariant: failed read and failed apply_to_draft leave prior VerifiedCheckpoint unchanged.
    let valid = verified_from_value(&full_current_state());
    let before_hash = valid.state_hash().to_owned();
    let before_marker = valid
        .state_member("qualified_attack_facts_version")
        .map(|raw| raw.get().to_owned());

    let dialect = read_from_verified(&valid, None).expect("baseline valid");
    let mut bad_projection = from_verified(dialect);
    bad_projection.qualified_attack_facts_version = MarkerPresence::Version(4);
    let mut draft = valid.draft();
    let mut config_out = BTreeMap::new();
    assert_unsupported(
        apply_to_draft(&bad_projection, &mut draft, &mut config_out),
        "apply_to_draft must reject unsupported qualified_attack_facts_version=4",
    );
    drop(draft);

    assert_eq!(valid.state_hash(), before_hash);
    assert_eq!(
        valid
            .state_member("qualified_attack_facts_version")
            .map(|raw| raw.get().to_owned()),
        before_marker
    );

    let mut bad_state = full_current_state();
    bad_state["enlist_offer_version"] = Value::Null;
    let bad_verified = verified_from_value(&bad_state);
    let bad_hash = bad_verified.state_hash().to_owned();
    assert_invalid_data(
        read_from_verified(&bad_verified, None),
        "null enlist_offer_version fails closed",
    );
    assert_eq!(bad_verified.state_hash(), bad_hash);
}

// 11. Manifest parity rejects mismatched non-commander combat markers
#[test]
fn combat_manifest_parity_rejects_mismatched_non_commander_markers() {
    let valid = verified_from_value(&full_current_state());
    let mismatch_cases = [
        ("ninjutsu_reveal_version", json!(0)),
        ("battle_cry_resolution_version", json!(0)),
        ("ninjutsu_band_retention_version", json!(0)),
        ("attacking_entry_publication_version", json!(1)),
        ("enlist_offer_version", json!(0)),
        ("block_characteristics_version", json!(0)),
        ("unblocked_attacker_event_version", json!(1)),
    ];

    for (key, wrong_val) in mismatch_cases {
        let mut manifest = full_current_manifest();
        manifest.insert(
            key.to_owned(),
            serde_json::value::to_raw_value(&wrong_val).expect("raw json value"),
        );
        let err = read_from_verified(&valid, Some(&manifest))
            .expect_err(&format!("manifest mismatch on {key} must fail closed"));
        assert!(
            matches!(err.kind(), ErrorKind::InvalidData | ErrorKind::Unsupported),
            "expected InvalidData or Unsupported for manifest mismatch on {key}, got {err}"
        );
    }
}
