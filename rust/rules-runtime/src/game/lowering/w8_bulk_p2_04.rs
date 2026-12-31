//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile submodule covering 45 distinct uncovered
//! `p2_b*` legacy custom-op `blocked_native` cards (`oracle_id` hex prefix `9`/`a`/`b`)
//! mined from `np_project_v6_wave7_final/results.jsonl` and joined 45/45 against
//! `corpus_enriched_jsonl` (see `w8_reports/w8t_12_bulk_p2_04.json`).
//!
//! Each legacy marker is classified strictly into a neutral shared-mechanic
//! target family (`P2Bulk04TargetFamily`) — NEVER by card name.
//!
//! Wire shapes represented across the 45 cards:
//! - `FlagTappedV1` (1 cards)
//! - `MarkerV1` (34 cards)
//! - `NoArgVersionedV1` (5 cards)
//! - `PlayerCopyCountV1` (1 cards)
//! - `PlayerThresholdV1` (1 cards)
//! - `SubtypeFilterV1` (1 cards)
//! - `TargetCounterV1` (1 cards)
//! - `TargetVersionedV1` (1 cards)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_04;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      If `super::w8_bulk_p2_04::lookup_p2_bulk_04_descriptor(op).is_some()`,
//!      call `super::w8_bulk_p2_04::parse_p2_bulk_04_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_BULK_P2_04_SCHEMA_VERSION: u16 = 6;
pub const P2_BULK_04_CARD_COUNT: usize = 45;

// ---------------------------------------------------------------------------
// Local Exact-Key Helper (2-arg convention)
// ---------------------------------------------------------------------------

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_04_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_P2_04_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} key mismatch: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let s = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if s.trim().is_empty() {
        return Err(LoweringError::native(format!("{label}.{key} must be non-empty")));
    }
    Ok(s.to_owned())
}

fn exact_expected_u16(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    if n != u64::from(expected) {
        return Err(LoweringError::native(format!(
            "{label}.{key} expected {expected}, got {n}"
        )));
    }
    Ok(expected)
}

fn exact_expected_bool(
    map: &Map<String, Value>,
    key: &str,
    expected: bool,
    label: &str,
) -> LoweringResult<bool> {
    let b = map
        .get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))?;
    if b != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} expected {expected}, got {b}"
        )));
    }
    Ok(expected)
}

fn exact_expected_str(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<String> {
    let s = exact_nonempty_str(map, key, label)?;
    if s != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} expected {expected:?}, got {s:?}"
        )));
    }
    Ok(s)
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Target Families & Wire Shapes
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2Bulk04TargetFamily {
    ActivatedSelfAndTargetBounce,
    AttackExileCloneDelayedReturn,
    AttackHistoricPumpAndIndestructible,
    AttackTapAndStunCounter,
    ChosenColorCreatureBoardDamage,
    CombatCoinFlipControllerDamageRedirect,
    CombatDamageExileOpponentTopCast,
    CombatDamageMutualDrawScaling,
    CombatDamageMutualGraveyardReturn,
    CommanderCombatDamageMonarchGrant,
    ConditionalBasicLandSearchRamp,
    CreatureAndControllerDamageWithExile,
    CreatureDamageAndOptionalHandTuckDraw,
    CreatureDamageWithExcessControllerBurn,
    DamageWithDiesControllerBurn,
    DeathTriggerReanimateTransformed,
    DelayedNextSpellOrLoyaltyCopy,
    DieRollBoardDamageAndTreasure,
    DieRollReanimateWithCounters,
    DistributePlusCountersAndGrantKeywords,
    DrawEqualGreatestHistoricMv,
    EndStepCounterAndUntapRecentEntrants,
    EtbOrAttackCreateGoadAuraToken,
    ExaltedSelfBounceOpponentDrain,
    FaceUpCombatDamageDrawPayoff,
    GraveyardCountScalingDebuffAndExile,
    GraveyardReturnPerPermanentType,
    ImprintArtifactLinkedStatsAndAbilities,
    LandSubtypeCountMvExileAndLife,
    LibraryTopLookRevealLowMvCreature,
    MultiCreatureBiteDamage,
    MultiTargetConniveAndOptionalPhaseOut,
    OpponentGraveyardReanimateWithCounter,
    OpponentNoncreatureDestructionRetaliation,
    OpponentOffturnDrawTokenAndLoot,
    PostVoteMatchingChoiceTokenAndDraw,
    ReplicateTapSubtypeCopySpell,
    SymmetricalMillAndGraveyardToHand,
    TeamKeywordGrantUntilEot,
    TeamPumpWithSubtypeBonus,
    TeamworkThresholdCombatBonus,
    TurnScopedEtbAdditionalCounter,
    TypedSpellCastIncubateScaling,
    UpkeepExileAndDieRollCast,
    VanishingTimeCounterExilePayoff,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2Bulk04WireShape {
    FlagTappedV1,
    MarkerV1,
    NoArgVersionedV1,
    PlayerCopyCountV1,
    PlayerThresholdV1,
    SubtypeFilterV1,
    TargetCounterV1,
    TargetVersionedV1,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct P2Bulk04Descriptor {
    pub legacy_op: &'static str,
    pub oracle_id: &'static str,
    pub target_family: P2Bulk04TargetFamily,
    pub wire_shape: P2Bulk04WireShape,
    pub version_key: &'static str,
    pub version_value: u16,
    pub expected_u16_param: Option<u16>,
    pub expected_bool_param: Option<bool>,
    pub expected_str_param: Option<&'static str>,
}

pub const P2_BULK_04_DESCRIPTORS: &[P2Bulk04Descriptor; 45] = &[
    P2Bulk04Descriptor {
        legacy_op: "p2_b7_04_searing_blood",
        oracle_id: "902b82fd-bb18-4833-b427-af8c9751f870",
        target_family: P2Bulk04TargetFamily::DamageWithDiesControllerBurn,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b7_04_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_14_missy_cyberman_return",
        oracle_id: "905610cd-1461-4f5a-b9c8-19b193b9d513",
        target_family: P2Bulk04TargetFamily::DeathTriggerReanimateTransformed,
        wire_shape: P2Bulk04WireShape::FlagTappedV1,
        version_key: "p2_b2_14_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: Some(true),
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b7_33_combine_guildmage_etb_counter",
        oracle_id: "90abb55d-5c05-453f-b4a6-c0741dc36694",
        target_family: P2Bulk04TargetFamily::TurnScopedEtbAdditionalCounter,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b7_33_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_34_exterminate_replicate_trigger",
        oracle_id: "90b540ab-b05a-4d29-b896-7ff5da0b101d",
        target_family: P2Bulk04TargetFamily::ReplicateTapSubtypeCopySpell,
        wire_shape: P2Bulk04WireShape::SubtypeFilterV1,
        version_key: "p2_b2_34_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: Some("dalek"),
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b4_22_revival_experiment",
        oracle_id: "913ec957-5f4e-46b4-a819-9448837f72a3",
        target_family: P2Bulk04TargetFamily::GraveyardReturnPerPermanentType,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b4_22_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b4_14_grave_endeavor",
        oracle_id: "917dc5a0-071d-4658-ab58-29ac841260f7",
        target_family: P2Bulk04TargetFamily::DieRollReanimateWithCounters,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b4_14_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b4_16_reckless_endeavor",
        oracle_id: "928bf0d9-89be-462d-aeb7-74a65e95535c",
        target_family: P2Bulk04TargetFamily::DieRollBoardDamageAndTreasure,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b4_16_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_48_goblin_psychopath",
        oracle_id: "9369f131-3356-4926-9a9f-88a636305bd0",
        target_family: P2Bulk04TargetFamily::CombatCoinFlipControllerDamageRedirect,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_48_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_35_neyam_shai_murad_combat_damage",
        oracle_id: "9466cfc1-a8fe-44a0-abd2-5d2dfe7110e0",
        target_family: P2Bulk04TargetFamily::CombatDamageMutualGraveyardReturn,
        wire_shape: P2Bulk04WireShape::NoArgVersionedV1,
        version_key: "p2_b3_35_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_02_recruitment_officer",
        oracle_id: "97dfc025-afc2-42d8-a20a-f29d60754a2e",
        target_family: P2Bulk04TargetFamily::LibraryTopLookRevealLowMvCreature,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_02_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_25_sergeant_john_benton_draw",
        oracle_id: "987a0b61-2ce4-47bd-8f5e-1e7bf01d0869",
        target_family: P2Bulk04TargetFamily::CombatDamageMutualDrawScaling,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b2_25_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b5_33_team_tactics",
        oracle_id: "98b99d7c-d006-471a-8583-0468743c1597",
        target_family: P2Bulk04TargetFamily::TeamworkThresholdCombatBonus,
        wire_shape: P2Bulk04WireShape::PlayerThresholdV1,
        version_key: "p2_b5_33_version",
        version_value: 1,
        expected_u16_param: Some(1),
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_17_fifth_doctor_end_step",
        oracle_id: "992ddd9f-e0db-4383-909c-6dacca41d188",
        target_family: P2Bulk04TargetFamily::EndStepCounterAndUntapRecentEntrants,
        wire_shape: P2Bulk04WireShape::NoArgVersionedV1,
        version_key: "p2_b2_17_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_10_repeated_reverberation_schedule",
        oracle_id: "9a664735-6e38-407f-9d2f-a6d279cd6309",
        target_family: P2Bulk04TargetFamily::DelayedNextSpellOrLoyaltyCopy,
        wire_shape: P2Bulk04WireShape::PlayerCopyCountV1,
        version_key: "p2_b3_10_version",
        version_value: 1,
        expected_u16_param: Some(2),
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b5_26_bob_reluctant_hydra_agent",
        oracle_id: "9caa490e-dc28-4069-9ffb-4b1afd8fdd54",
        target_family: P2Bulk04TargetFamily::ExaltedSelfBounceOpponentDrain,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b5_26_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b4_47_karmic_justice_trigger",
        oracle_id: "9ea58595-fcb9-455c-9558-b6a3fb2b83c5",
        target_family: P2Bulk04TargetFamily::OpponentNoncreatureDestructionRetaliation,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b4_47_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_11_archivist_commander_monarch",
        oracle_id: "a086f7a5-1319-4c5d-b23f-41bec2f81027",
        target_family: P2Bulk04TargetFamily::CommanderCombatDamageMonarchGrant,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_11_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_33_regenerations_check_exile",
        oracle_id: "a1e691f3-a3e9-4cfa-a761-d7e020364dfa",
        target_family: P2Bulk04TargetFamily::VanishingTimeCounterExilePayoff,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b2_33_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_50_wizard_mentor",
        oracle_id: "a1fb1b77-a49f-4447-bbe0-156407f192e2",
        target_family: P2Bulk04TargetFamily::ActivatedSelfAndTargetBounce,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_50_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_46_identity_thief_attack",
        oracle_id: "a200daec-983c-4ea6-ae98-1c963b50fbb1",
        target_family: P2Bulk04TargetFamily::AttackExileCloneDelayedReturn,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_46_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_03_necrotic_wound",
        oracle_id: "a30159ae-f6a6-4e29-bca2-769d3657d310",
        target_family: P2Bulk04TargetFamily::GraveyardCountScalingDebuffAndExile,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_03_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_34_ramirez_pirate_exile_cast",
        oracle_id: "a3b8690e-ac47-444f-924e-ab2a12a85431",
        target_family: P2Bulk04TargetFamily::CombatDamageExileOpponentTopCast,
        wire_shape: P2Bulk04WireShape::NoArgVersionedV1,
        version_key: "p2_b2_34_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_41_journey_to_the_lost_city_upkeep",
        oracle_id: "a5f5e662-b32c-44f1-848d-0228f0fe1eb6",
        target_family: P2Bulk04TargetFamily::UpkeepExileAndDieRollCast,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_41_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_20_brimaz_incubate",
        oracle_id: "a6e7cbfc-6d5a-4a67-9dad-d512d3c97bda",
        target_family: P2Bulk04TargetFamily::TypedSpellCastIncubateScaling,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_20_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_52_zurzoth_draw_devil",
        oracle_id: "a7da9ec5-f82f-4a6d-9737-06a1556e2dd6",
        target_family: P2Bulk04TargetFamily::OpponentOffturnDrawTokenAndLoot,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_52_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b5_60_band_together",
        oracle_id: "a8631e87-bfc3-463b-bdd1-974ea1d79ae4",
        target_family: P2Bulk04TargetFamily::MultiCreatureBiteDamage,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b5_60_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_34_lay_down_arms",
        oracle_id: "aa91d092-7f4a-4e4d-85db-e200692f3d9d",
        target_family: P2Bulk04TargetFamily::LandSubtypeCountMvExileAndLife,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_34_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b5_58_judgment_bolt",
        oracle_id: "aad9f9f2-4c6b-48d0-80bd-77b73a9ea5f1",
        target_family: P2Bulk04TargetFamily::CreatureDamageWithExcessControllerBurn,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b5_58_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_33_idris_imprint_etb",
        oracle_id: "abb5210f-597c-450d-9239-6253a9136680",
        target_family: P2Bulk04TargetFamily::ImprintArtifactLinkedStatsAndAbilities,
        wire_shape: P2Bulk04WireShape::NoArgVersionedV1,
        version_key: "p2_b2_33_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_22_tegan_brave_heart",
        oracle_id: "ac46f435-5b25-4b46-b89f-175bca81b9ad",
        target_family: P2Bulk04TargetFamily::AttackHistoricPumpAndIndestructible,
        wire_shape: P2Bulk04WireShape::NoArgVersionedV1,
        version_key: "p2_b2_22_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_05_traverse_eternity_draw",
        oracle_id: "ac5c2975-6a56-42c7-97c5-6a0e75c000bb",
        target_family: P2Bulk04TargetFamily::DrawEqualGreatestHistoricMv,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_05_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_01_the_rani_mark_token",
        oracle_id: "ac9b0bdf-caf8-4dba-a900-e59de35e77d7",
        target_family: P2Bulk04TargetFamily::EtbOrAttackCreateGoadAuraToken,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_01_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_45_rampaging_growth",
        oracle_id: "acd81d2c-e438-44db-86eb-32fc9cb3fd8f",
        target_family: P2Bulk04TargetFamily::ConditionalBasicLandSearchRamp,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_45_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b5_57_vengeful_villagers",
        oracle_id: "ad6442c2-7aa2-4c24-8133-f679a3499bde",
        target_family: P2Bulk04TargetFamily::AttackTapAndStunCounter,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b5_57_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_30_storm_the_seedcore",
        oracle_id: "ae7643ea-ef1c-43a3-9605-4e8585239ea3",
        target_family: P2Bulk04TargetFamily::DistributePlusCountersAndGrantKeywords,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_30_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_04_kaust_turn_face_up",
        oracle_id: "af78c13f-67f8-42bf-b012-482a48af4f31",
        target_family: P2Bulk04TargetFamily::FaceUpCombatDamageDrawPayoff,
        wire_shape: P2Bulk04WireShape::TargetVersionedV1,
        version_key: "p2_b2_04_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_51_viviens_stampede_grant",
        oracle_id: "b0700c79-f948-4235-ad87-f8c6079a368a",
        target_family: P2Bulk04TargetFamily::TeamKeywordGrantUntilEot,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_51_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_42_change_of_plans",
        oracle_id: "b2f43df5-ec64-4375-b67f-b198732ab0b1",
        target_family: P2Bulk04TargetFamily::MultiTargetConniveAndOptionalPhaseOut,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_42_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b2_04_immortal_obligation_reanimate",
        oracle_id: "b34080fe-69d1-4cc9-9feb-c37762f26a23",
        target_family: P2Bulk04TargetFamily::OpponentGraveyardReanimateWithCounter,
        wire_shape: P2Bulk04WireShape::TargetCounterV1,
        version_key: "p2_b2_04_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: Some("duty"),
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b4_55_sudden_demise",
        oracle_id: "b34b5b3f-7f17-4292-814e-634408a5d7a5",
        target_family: P2Bulk04TargetFamily::ChosenColorCreatureBoardDamage,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b4_55_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b7_01_take_to_the_streets",
        oracle_id: "b3606b80-8d1b-4417-8902-a7ccf6b97cbb",
        target_family: P2Bulk04TargetFamily::TeamPumpWithSubtypeBonus,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b7_01_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_35_unseal_the_necropolis",
        oracle_id: "b3ea71d2-6298-452a-9c54-7c880b7e9cc0",
        target_family: P2Bulk04TargetFamily::SymmetricalMillAndGraveyardToHand,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_35_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b7_02_burn_the_accursed",
        oracle_id: "b5aae42b-3fde-4f10-b85e-882c528badef",
        target_family: P2Bulk04TargetFamily::CreatureAndControllerDamageWithExile,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b7_02_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b6_03_fire_prophecy",
        oracle_id: "b5e51171-2e36-4b09-b43d-e5d437a19305",
        target_family: P2Bulk04TargetFamily::CreatureDamageAndOptionalHandTuckDraw,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b6_03_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
    P2Bulk04Descriptor {
        legacy_op: "p2_b3_13_erestor_voting_finished",
        oracle_id: "b65e1dff-9423-4840-a6af-78cb3e6f4f31",
        target_family: P2Bulk04TargetFamily::PostVoteMatchingChoiceTokenAndDraw,
        wire_shape: P2Bulk04WireShape::MarkerV1,
        version_key: "p2_b3_13_version",
        version_value: 1,
        expected_u16_param: None,
        expected_bool_param: None,
        expected_str_param: None,
    },
];

pub fn lookup_p2_bulk_04_descriptor(op: &str) -> Option<&'static P2Bulk04Descriptor> {
    P2_BULK_04_DESCRIPTORS.iter().find(|d| d.legacy_op == op)
}

pub fn classify_p2_bulk_04_op(op: &str) -> Option<P2Bulk04TargetFamily> {
    lookup_p2_bulk_04_descriptor(op).map(|d| d.target_family)
}

// ---------------------------------------------------------------------------
// Strict Parsed Spec Types (`deny_unknown_fields`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04MarkerSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04NoArgVersionedSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04PlayerU16Spec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub param_key: String,
    pub param_value: u16,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04FlagTappedSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub tapped: bool,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04SubtypeFilterSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub subtype: String,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk04TargetSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub target: String,
    pub counter: Option<String>,
    pub target_family: P2Bulk04TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum P2Bulk04Spec {
    Marker(P2Bulk04MarkerSpec),
    NoArgVersioned(P2Bulk04NoArgVersionedSpec),
    PlayerU16(P2Bulk04PlayerU16Spec),
    FlagTapped(P2Bulk04FlagTappedSpec),
    SubtypeFilter(P2Bulk04SubtypeFilterSpec),
    Target(P2Bulk04TargetSpec),
}

// ---------------------------------------------------------------------------
// Strict Parsers (`schema_version >= 6`)
// ---------------------------------------------------------------------------

fn require_descriptor(op: &str, expected_shape: P2Bulk04WireShape) -> LoweringResult<&'static P2Bulk04Descriptor> {
    let desc = lookup_p2_bulk_04_descriptor(op)
        .ok_or_else(|| LoweringError::native(format!("unknown w8_bulk_p2_04 op: {op}")))?;
    if desc.wire_shape != expected_shape {
        return Err(LoweringError::native(format!(
            "op {op} expected wire shape {:?}, got {expected_shape:?}", desc.wire_shape
        )));
    }
    Ok(desc)
}

pub fn parse_p2_bulk_04_marker(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04MarkerSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.marker")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.marker requires string op"))?;
    let desc = require_descriptor(op, P2Bulk04WireShape::MarkerV1)?;
    let expected = ["op", desc.version_key, "player"];
    let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.marker")?;
    let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.marker")?;
    let player = exact_nonempty_str(map, "player", "w8_bulk_p2_04.marker")?;
    Ok(P2Bulk04MarkerSpec {
        op: op.to_owned(),
        version_key: desc.version_key.to_owned(),
        version,
        player,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_04_no_arg(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04NoArgVersionedSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.no_arg")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.no_arg requires string op"))?;
    let desc = require_descriptor(op, P2Bulk04WireShape::NoArgVersionedV1)?;
    let expected = ["op", desc.version_key];
    let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.no_arg")?;
    let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.no_arg")?;
    Ok(P2Bulk04NoArgVersionedSpec {
        op: op.to_owned(),
        version_key: desc.version_key.to_owned(),
        version,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_04_player_u16(
    schema_version: u16,
    node: &Value,
    expected_shape: P2Bulk04WireShape,
    param_key: &str,
) -> LoweringResult<P2Bulk04PlayerU16Spec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.player_u16")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.player_u16 requires string op"))?;
    let desc = require_descriptor(op, expected_shape)?;
    let expected_val = desc.expected_u16_param.ok_or_else(|| {
        LoweringError::native(format!("descriptor {op} missing expected_u16_param"))
    })?;
    let expected = ["op", desc.version_key, "player", param_key];
    let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.player_u16")?;
    let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.player_u16")?;
    let player = exact_nonempty_str(map, "player", "w8_bulk_p2_04.player_u16")?;
    let param_value = exact_expected_u16(map, param_key, expected_val, "w8_bulk_p2_04.player_u16")?;
    Ok(P2Bulk04PlayerU16Spec {
        op: op.to_owned(),
        version_key: desc.version_key.to_owned(),
        version,
        player,
        param_key: param_key.to_owned(),
        param_value,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_04_flag_tapped(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04FlagTappedSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.flag_tapped")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.flag_tapped requires string op"))?;
    let desc = require_descriptor(op, P2Bulk04WireShape::FlagTappedV1)?;
    let expected_flag = desc.expected_bool_param.ok_or_else(|| {
        LoweringError::native(format!("descriptor {op} missing expected_bool_param"))
    })?;
    let expected = ["op", desc.version_key, "tapped"];
    let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.flag_tapped")?;
    let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.flag_tapped")?;
    let tapped = exact_expected_bool(map, "tapped", expected_flag, "w8_bulk_p2_04.flag_tapped")?;
    Ok(P2Bulk04FlagTappedSpec {
        op: op.to_owned(),
        version_key: desc.version_key.to_owned(),
        version,
        tapped,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_04_subtype_filter(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04SubtypeFilterSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.subtype_filter")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.subtype_filter requires string op"))?;
    let desc = require_descriptor(op, P2Bulk04WireShape::SubtypeFilterV1)?;
    let expected_sub = desc.expected_str_param.ok_or_else(|| {
        LoweringError::native(format!("descriptor {op} missing expected_str_param"))
    })?;
    let expected = ["op", desc.version_key, "subtype"];
    let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.subtype_filter")?;
    let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.subtype_filter")?;
    let subtype = exact_expected_str(map, "subtype", expected_sub, "w8_bulk_p2_04.subtype_filter")?;
    Ok(P2Bulk04SubtypeFilterSpec {
        op: op.to_owned(),
        version_key: desc.version_key.to_owned(),
        version,
        subtype,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_04_target(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04TargetSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04.target")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04.target requires string op"))?;
    let desc = lookup_p2_bulk_04_descriptor(op)
        .ok_or_else(|| LoweringError::native(format!("unknown w8_bulk_p2_04 op: {op}")))?;
    match desc.wire_shape {
        P2Bulk04WireShape::TargetVersionedV1 => {
            let expected = ["op", desc.version_key, "target"];
            let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.target")?;
            let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.target")?;
            let target = exact_nonempty_str(map, "target", "w8_bulk_p2_04.target")?;
            Ok(P2Bulk04TargetSpec {
                op: op.to_owned(),
                version_key: desc.version_key.to_owned(),
                version,
                target,
                counter: None,
                target_family: desc.target_family,
            })
        }
        P2Bulk04WireShape::TargetCounterV1 => {
            let expected_counter = desc.expected_str_param.ok_or_else(|| {
                LoweringError::native(format!("descriptor {op} missing expected_str_param"))
            })?;
            let expected = ["op", desc.version_key, "target", "counter"];
            let map = expect_exact_object(node, &expected, "w8_bulk_p2_04.target_counter")?;
            let version = exact_expected_u16(map, desc.version_key, desc.version_value, "w8_bulk_p2_04.target_counter")?;
            let target = exact_nonempty_str(map, "target", "w8_bulk_p2_04.target_counter")?;
            let counter = exact_expected_str(map, "counter", expected_counter, "w8_bulk_p2_04.target_counter")?;
            Ok(P2Bulk04TargetSpec {
                op: op.to_owned(),
                version_key: desc.version_key.to_owned(),
                version,
                target,
                counter: Some(counter),
                target_family: desc.target_family,
            })
        }
        other => Err(LoweringError::native(format!(
            "op {op} has non-target wire shape {other:?}"
        ))),
    }
}

pub fn parse_p2_bulk_04_spec(schema_version: u16, node: &Value) -> LoweringResult<P2Bulk04Spec> {
    require_schema_v6(schema_version, "w8_bulk_p2_04")?;
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_04 node missing string op discriminator"))?;
    let desc = lookup_p2_bulk_04_descriptor(op)
        .ok_or_else(|| LoweringError::native(format!("unknown w8_bulk_p2_04 op: {op}")))?;
    match desc.wire_shape {
        P2Bulk04WireShape::MarkerV1 => Ok(P2Bulk04Spec::Marker(parse_p2_bulk_04_marker(schema_version, node)?)),
        P2Bulk04WireShape::NoArgVersionedV1 => Ok(P2Bulk04Spec::NoArgVersioned(parse_p2_bulk_04_no_arg(schema_version, node)?)),
        P2Bulk04WireShape::PlayerThresholdV1 => Ok(P2Bulk04Spec::PlayerU16(parse_p2_bulk_04_player_u16(schema_version, node, P2Bulk04WireShape::PlayerThresholdV1, "threshold")?)),
        P2Bulk04WireShape::PlayerCopyCountV1 => Ok(P2Bulk04Spec::PlayerU16(parse_p2_bulk_04_player_u16(schema_version, node, P2Bulk04WireShape::PlayerCopyCountV1, "copy_count")?)),
        P2Bulk04WireShape::FlagTappedV1 => Ok(P2Bulk04Spec::FlagTapped(parse_p2_bulk_04_flag_tapped(schema_version, node)?)),
        P2Bulk04WireShape::SubtypeFilterV1 => Ok(P2Bulk04Spec::SubtypeFilter(parse_p2_bulk_04_subtype_filter(schema_version, node)?)),
        P2Bulk04WireShape::TargetVersionedV1 | P2Bulk04WireShape::TargetCounterV1 => {
            Ok(P2Bulk04Spec::Target(parse_p2_bulk_04_target(schema_version, node)?))
        }
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::collections::HashSet;

    #[test]
    fn descriptor_table_has_45_unique_cards_in_9ab_bucket() {
        assert_eq!(P2_BULK_04_DESCRIPTORS.len(), P2_BULK_04_CARD_COUNT);
        let mut ops = HashSet::new();
        let mut oids = HashSet::new();
        for desc in P2_BULK_04_DESCRIPTORS {
            assert!(ops.insert(desc.legacy_op), "duplicate op {}", desc.legacy_op);
            assert!(oids.insert(desc.oracle_id), "duplicate oid {}", desc.oracle_id);
            let first = desc.oracle_id.as_bytes()[0];
            assert!(matches!(first, b'9' | b'a' | b'b'), "oid out of range: {}", desc.oracle_id);
        }
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let node = json!({
            "op": "p2_b7_04_searing_blood",
            "p2_b7_04_version": 1,
            "player": "$controller"
        });
        assert!(parse_p2_bulk_04_spec(5, &node).is_err());
        assert!(parse_p2_bulk_04_spec(6, &node).is_ok());
    }

    #[test]
    fn parses_marker_v1_and_rejects_extra_keys() {
        let ok = json!({
            "op": "p2_b6_02_recruitment_officer",
            "p2_b6_02_version": 1,
            "player": "$controller"
        });
        let spec = parse_p2_bulk_04_spec(6, &ok).expect("marker ok");
        assert!(matches!(spec, P2Bulk04Spec::Marker(_)));
        let bad = json!({
            "op": "p2_b6_02_recruitment_officer",
            "p2_b6_02_version": 1,
            "player": "$controller",
            "extra": 1
        });
        assert!(parse_p2_bulk_04_marker(6, &bad).is_err());
    }

    #[test]
    fn parses_no_arg_versioned_v1() {
        let ok = json!({
            "op": "p2_b3_35_neyam_shai_murad_combat_damage",
            "p2_b3_35_version": 1
        });
        let spec = parse_p2_bulk_04_spec(6, &ok).expect("no_arg ok");
        assert!(matches!(spec, P2Bulk04Spec::NoArgVersioned(_)));
        let bad = json!({
            "op": "p2_b3_35_neyam_shai_murad_combat_damage",
            "p2_b3_35_version": 1,
            "player": "$controller"
        });
        assert!(parse_p2_bulk_04_no_arg(6, &bad).is_err());
    }

    #[test]
    fn parses_player_threshold_and_copy_count() {
        let th = json!({
            "op": "p2_b5_33_team_tactics",
            "p2_b5_33_version": 1,
            "player": "$controller",
            "threshold": 1
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &th).expect("th ok"), P2Bulk04Spec::PlayerU16(_)));
        let cc = json!({
            "op": "p2_b3_10_repeated_reverberation_schedule",
            "p2_b3_10_version": 1,
            "player": "$controller",
            "copy_count": 2
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &cc).expect("cc ok"), P2Bulk04Spec::PlayerU16(_)));
    }

    #[test]
    fn parses_flag_tapped_and_rejects_wrong_flag() {
        let ok = json!({
            "op": "p2_b2_14_missy_cyberman_return",
            "p2_b2_14_version": 1,
            "tapped": true
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &ok).expect("tapped ok"), P2Bulk04Spec::FlagTapped(_)));
        let bad = json!({
            "op": "p2_b2_14_missy_cyberman_return",
            "p2_b2_14_version": 1,
            "tapped": false
        });
        assert!(parse_p2_bulk_04_flag_tapped(6, &bad).is_err());
    }

    #[test]
    fn parses_subtype_filter_and_rejects_mismatch() {
        let ok = json!({
            "op": "p2_b2_34_exterminate_replicate_trigger",
            "p2_b2_34_version": 1,
            "subtype": "dalek"
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &ok).expect("sub ok"), P2Bulk04Spec::SubtypeFilter(_)));
        let bad = json!({
            "op": "p2_b2_34_exterminate_replicate_trigger",
            "p2_b2_34_version": 1,
            "subtype": "human"
        });
        assert!(parse_p2_bulk_04_subtype_filter(6, &bad).is_err());
    }

    #[test]
    fn parses_target_and_target_counter_shapes() {
        let t = json!({
            "op": "p2_b2_04_kaust_turn_face_up",
            "p2_b2_04_version": 1,
            "target": "$target.0"
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &t).expect("target ok"), P2Bulk04Spec::Target(_)));
        let tc = json!({
            "op": "p2_b2_04_immortal_obligation_reanimate",
            "p2_b2_04_version": 1,
            "target": "$target.0",
            "counter": "duty"
        });
        assert!(matches!(parse_p2_bulk_04_spec(6, &tc).expect("tc ok"), P2Bulk04Spec::Target(_)));
    }

    #[test]
    fn rejects_unknown_op_empty_player_and_bad_version() {
        let unknown = json!({ "op": "p2_b9_99_unknown", "p2_b9_99_version": 1, "player": "$controller" });
        assert!(parse_p2_bulk_04_spec(6, &unknown).is_err());
        let empty_player = json!({ "op": "p2_b7_04_searing_blood", "p2_b7_04_version": 1, "player": "  " });
        assert!(parse_p2_bulk_04_marker(6, &empty_player).is_err());
        let bad_ver = json!({ "op": "p2_b7_04_searing_blood", "p2_b7_04_version": 99, "player": "$controller" });
        assert!(parse_p2_bulk_04_marker(6, &bad_ver).is_err());
    }

    #[test]
    fn all_45_descriptors_roundtrip_via_strict_serde() {
        for desc in P2_BULK_04_DESCRIPTORS {
            assert_eq!(classify_p2_bulk_04_op(desc.legacy_op), Some(desc.target_family));
            let node = match desc.wire_shape {
                P2Bulk04WireShape::MarkerV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "player": "$controller"
                }),
                P2Bulk04WireShape::NoArgVersionedV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value
                }),
                P2Bulk04WireShape::PlayerThresholdV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "player": "$controller",
                    "threshold": desc.expected_u16_param.unwrap()
                }),
                P2Bulk04WireShape::PlayerCopyCountV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "player": "$controller",
                    "copy_count": desc.expected_u16_param.unwrap()
                }),
                P2Bulk04WireShape::FlagTappedV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "tapped": desc.expected_bool_param.unwrap()
                }),
                P2Bulk04WireShape::SubtypeFilterV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "subtype": desc.expected_str_param.unwrap()
                }),
                P2Bulk04WireShape::TargetVersionedV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "target": "$target.0"
                }),
                P2Bulk04WireShape::TargetCounterV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key: desc.version_value,
                    "target": "$target.0",
                    "counter": desc.expected_str_param.unwrap()
                }),
            };
            let parsed = parse_p2_bulk_04_spec(6, &node).expect("descriptor parses");
            let encoded = serde_json::to_value(&parsed).expect("serialize");
            let decoded: P2Bulk04Spec = serde_json::from_value(encoded).expect("deserialize");
            assert_eq!(parsed, decoded);
        }
    }
}
