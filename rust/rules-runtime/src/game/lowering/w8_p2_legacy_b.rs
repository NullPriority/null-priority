//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile submodule covering 40 distinct uncovered
//! `p2_b[5-9]_` legacy custom-op `blocked_native` families mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined 40/40 against
//! `corpus_enriched_jsonl` (see `w8_reports/w8s_06_p2_legacy_b.json`).
//!
//! Each legacy marker is classified strictly into a neutral shared-mechanic
//! target family (`P2LegacyTargetFamily`) — NEVER by card name.
//!
//! Wire shapes represented across the 40 families:
//! - `MarkerV1` (32 families): `{"op", "<p2_b5_XX_version>", "player"}`
//! - `TeamworkThresholdV1` (7 families): `{"op", "<p2_b5_XX_version>", "player", "threshold"}`
//! - `ModalChoiceOp` (1 family): `{"effect_index", "operation"}`
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_p2_legacy_b;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      If `super::w8_p2_legacy_b::lookup_p2_legacy_b_descriptor(op).is_some()`,
//!      call `super::w8_p2_legacy_b::parse_p2_legacy_b_spec(ctx.schema_version, node)`.
//! 3. In modal effect dispatch when `ctx.schema_version >= 6`:
//!      If `node.get("operation").and_then(Value::as_str) == Some("p2_b5_17_scout_the_city_choose_one")`,
//!      call `super::w8_p2_legacy_b::parse_p2_legacy_b_modal_choice(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_P2_LEGACY_B_SCHEMA_VERSION: u16 = 6;
pub const P2_LEGACY_B_FAMILY_COUNT: usize = 40;

const MODAL_CHOICE_KEYS: &[&str] = &["effect_index", "operation"];

// ---------------------------------------------------------------------------
// Local Exact-Key Helper (2-arg convention)
// ---------------------------------------------------------------------------

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_P2_LEGACY_B_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_P2_LEGACY_B_SCHEMA_VERSION}, got {schema_version}"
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
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(s.to_owned())
}

fn exact_expected_u16(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    let val = u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} out of range for u16: {raw}")))?;
    if val != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {val}"
        )));
    }
    Ok(val)
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} out of range for u32: {raw}")))
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Target Families & Wire Shapes
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2LegacyTargetFamily {
    ClashAndDeferredMana,
    DelayedExileCounterReturn,
    ClashBounceOrTopLibrary,
    ConditionalPaidSpellCopy,
    ConditionalLandSearchAndCycling,
    GraveyardUpkeepReturnToHand,
    ExileAndControllerBasicLandSearch,
    PumpWithDiesDrawDelayedTrigger,
    PowerThresholdCombatBonus,
    MultiCreatureBiteDamage,
    EtbCounterScalingEnchantment,
    BlockedCreaturePingBlockers,
    CopyBaseStatsUntilEot,
    UntapPumpConditionalAttach,
    TeamworkThresholdPumpKeyword,
    TeamworkThresholdRemoval,
    ModalMillOrRemovalChoice,
    TuckAndConnive,
    EtbLifeAndSubtypeCounter,
    LandfallCounterSacrificePayoff,
    TapStunCounterImpulseExile,
    EtbAndActivatedAbilityCounter,
    InvestigatePumpFlyingUntap,
    PumpFlyingConditionalLife,
    OptionalSacOrDiscardDraw,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2LegacyWireShape {
    MarkerV1,
    TeamworkThresholdV1,
    ModalChoiceOp,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct P2LegacyBDescriptor {
    pub legacy_op: &'static str,
    pub version_key: Option<&'static str>,
    pub version_value: Option<u16>,
    pub target_family: P2LegacyTargetFamily,
    pub wire_shape: P2LegacyWireShape,
    pub expected_threshold: Option<u32>,
    pub expected_effect_index: Option<u32>,
}

pub const P2_LEGACY_B_DESCRIPTORS: &[P2LegacyBDescriptor] = &[
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_01_scattering_stroke",
        version_key: Some("p2_b5_01_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ClashAndDeferredMana,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_02_all_hallows_eve_exile",
        version_key: Some("p2_b5_02_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::DelayedExileCounterReturn,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_02_all_hallows_eve_upkeep",
        version_key: Some("p2_b5_02_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::DelayedExileCounterReturn,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_02_whirlpool_whelm",
        version_key: Some("p2_b5_02_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ClashBounceOrTopLibrary,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_03_chain_lightning",
        version_key: Some("p2_b5_03_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ConditionalPaidSpellCopy,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_03_edge_of_autumn",
        version_key: Some("p2_b5_03_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ConditionalLandSearchAndCycling,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_04_genesis",
        version_key: Some("p2_b5_04_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::GraveyardUpkeepReturnToHand,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_04_light_years",
        version_key: Some("p2_b5_04_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ExileAndControllerBasicLandSearch,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_05_a_good_day_to_die",
        version_key: Some("p2_b5_05_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::PumpWithDiesDrawDelayedTrigger,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_05_cantankerous_captain",
        version_key: Some("p2_b5_05_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::PowerThresholdCombatBonus,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_06_common_goal",
        version_key: Some("p2_b5_06_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::MultiCreatureBiteDamage,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_08_laan_noonien_singh_security",
        version_key: Some("p2_b5_08_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::PowerThresholdCombatBonus,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_09_support_mission",
        version_key: Some("p2_b5_09_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::EtbCounterScalingEnchantment,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_10_battle_scarred_goblin",
        version_key: Some("p2_b5_10_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::BlockedCreaturePingBlockers,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_10_tactical_officer",
        version_key: Some("p2_b5_10_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::PowerThresholdCombatBonus,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_11_galion_elvenkings_butler",
        version_key: Some("p2_b5_11_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::CopyBaseStatsUntilEot,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_13_vow_to_erebor",
        version_key: Some("p2_b5_13_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::UntapPumpConditionalAttach,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_14_beast_mode",
        version_key: Some("p2_b5_14_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(1),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_14_beast_mode_keyword",
        version_key: Some("p2_b5_14_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(1),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_14_heroic_teamwork",
        version_key: Some("p2_b5_14_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(3),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_14_heroic_teamwork_keyword",
        version_key: Some("p2_b5_14_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(3),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_15_cruel_alliance",
        version_key: Some("p2_b5_15_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdRemoval,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_16_helicarrier_strike",
        version_key: Some("p2_b5_16_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdRemoval,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_17_scout_the_city_bring_down",
        version_key: Some("p2_b5_17_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ModalMillOrRemovalChoice,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_17_scout_the_city_choose_one",
        version_key: None,
        version_value: None,
        target_family: P2LegacyTargetFamily::ModalMillOrRemovalChoice,
        wire_shape: P2LegacyWireShape::ModalChoiceOp,
        expected_threshold: None,
        expected_effect_index: Some(0),
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_17_scout_the_city_look_around",
        version_key: Some("p2_b5_17_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::ModalMillOrRemovalChoice,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_17_tricksters_stratagem",
        version_key: Some("p2_b5_17_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TuckAndConnive,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_18_unstable_experiment",
        version_key: Some("p2_b5_18_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TuckAndConnive,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_18_we_say_thee_nay",
        version_key: Some("p2_b5_18_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdRemoval,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_19_aunt_may_etb",
        version_key: Some("p2_b5_19_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::EtbLifeAndSubtypeCounter,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_20_claim_the_kingdom_fourth_plan",
        version_key: Some("p2_b5_20_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::LandfallCounterSacrificePayoff,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_20_claim_the_kingdom_landfall",
        version_key: Some("p2_b5_20_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::LandfallCounterSacrificePayoff,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_21_jessica_jones_impulse",
        version_key: Some("p2_b5_21_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TapStunCounterImpulseExile,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_22_marvel_boy_counter",
        version_key: Some("p2_b5_22_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::EtbAndActivatedAbilityCounter,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_22_panther_pounce",
        version_key: Some("p2_b5_22_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::InvestigatePumpFlyingUntap,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_24_thwip",
        version_key: Some("p2_b5_24_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::PumpFlyingConditionalLife,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_25_vision_of_love",
        version_key: Some("p2_b5_25_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::OptionalSacOrDiscardDraw,
        wire_shape: P2LegacyWireShape::MarkerV1,
        expected_threshold: None,
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_25_widows_bite",
        version_key: Some("p2_b5_25_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(3),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_25_widows_bite_deathtouch",
        version_key: Some("p2_b5_25_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(3),
        expected_effect_index: None,
    },
    P2LegacyBDescriptor {
        legacy_op: "p2_b5_25_widows_bite_keyword",
        version_key: Some("p2_b5_25_version"),
        version_value: Some(1),
        target_family: P2LegacyTargetFamily::TeamworkThresholdPumpKeyword,
        wire_shape: P2LegacyWireShape::TeamworkThresholdV1,
        expected_threshold: Some(3),
        expected_effect_index: None,
    },
];

pub fn lookup_p2_legacy_b_descriptor(op: &str) -> Option<&'static P2LegacyBDescriptor> {
    P2_LEGACY_B_DESCRIPTORS
        .iter()
        .find(|d| d.legacy_op == op)
}

pub fn classify_p2_legacy_b_op(op: &str) -> Option<P2LegacyTargetFamily> {
    lookup_p2_legacy_b_descriptor(op).map(|d| d.target_family)
}

// ---------------------------------------------------------------------------
// Strict Typed Specs (#[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyOpMarkerSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub target_family: P2LegacyTargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyTeamworkThresholdSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub threshold: u32,
    pub target_family: P2LegacyTargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyModalChoiceOpSpec {
    pub operation: String,
    pub effect_index: u32,
    pub target_family: P2LegacyTargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum P2LegacyBSpec {
    Marker(LegacyOpMarkerSpec),
    TeamworkThreshold(LegacyTeamworkThresholdSpec),
    ModalChoice(LegacyModalChoiceOpSpec),
}

// ---------------------------------------------------------------------------
// Public Validators & Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_p2_legacy_b_marker(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LegacyOpMarkerSpec> {
    let label = "p2_legacy_b.marker";
    require_schema_v6(schema_version, label)?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    let op = exact_nonempty_str(obj, "op", label)?;
    let desc = lookup_p2_legacy_b_descriptor(&op)
        .ok_or_else(|| LoweringError::native(format!("{label}: unknown legacy op {op:?}")))?;
    if desc.wire_shape != P2LegacyWireShape::MarkerV1 {
        return Err(LoweringError::native(format!(
            "{label}: op {op:?} has wire shape {:?}, expected MarkerV1",
            desc.wire_shape
        )));
    }
    let version_key = desc
        .version_key
        .ok_or_else(|| LoweringError::native(format!("{label}: missing version_key for {op:?}")))?;
    let version_value = desc
        .version_value
        .ok_or_else(|| LoweringError::native(format!("{label}: missing version_value for {op:?}")))?;
    let expected = ["op", version_key, "player"];
    let map = expect_exact_object(value, &expected, &op)?;
    let version = exact_expected_u16(map, version_key, version_value, &op)?;
    let player = exact_nonempty_str(map, "player", &op)?;
    Ok(LegacyOpMarkerSpec {
        op,
        version_key: version_key.to_owned(),
        version,
        player,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_legacy_b_teamwork_threshold(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LegacyTeamworkThresholdSpec> {
    let label = "p2_legacy_b.teamwork_threshold";
    require_schema_v6(schema_version, label)?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    let op = exact_nonempty_str(obj, "op", label)?;
    let desc = lookup_p2_legacy_b_descriptor(&op)
        .ok_or_else(|| LoweringError::native(format!("{label}: unknown legacy op {op:?}")))?;
    if desc.wire_shape != P2LegacyWireShape::TeamworkThresholdV1 {
        return Err(LoweringError::native(format!(
            "{label}: op {op:?} has wire shape {:?}, expected TeamworkThresholdV1",
            desc.wire_shape
        )));
    }
    let version_key = desc
        .version_key
        .ok_or_else(|| LoweringError::native(format!("{label}: missing version_key for {op:?}")))?;
    let version_value = desc
        .version_value
        .ok_or_else(|| LoweringError::native(format!("{label}: missing version_value for {op:?}")))?;
    let expected = ["op", version_key, "player", "threshold"];
    let map = expect_exact_object(value, &expected, &op)?;
    let version = exact_expected_u16(map, version_key, version_value, &op)?;
    let player = exact_nonempty_str(map, "player", &op)?;
    let threshold = exact_u32(map, "threshold", &op)?;
    if let Some(exp_t) = desc.expected_threshold {
        if threshold != exp_t {
            return Err(LoweringError::native(format!(
                "{op}.threshold must be {exp_t}, got {threshold}"
            )));
        }
    }
    Ok(LegacyTeamworkThresholdSpec {
        op,
        version_key: version_key.to_owned(),
        version,
        player,
        threshold,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_legacy_b_modal_choice(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LegacyModalChoiceOpSpec> {
    let label = "p2_legacy_b.modal_choice";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MODAL_CHOICE_KEYS, label)?;
    let operation = exact_nonempty_str(map, "operation", label)?;
    let desc = lookup_p2_legacy_b_descriptor(&operation).ok_or_else(|| {
        LoweringError::native(format!("{label}: unknown legacy operation {operation:?}"))
    })?;
    if desc.wire_shape != P2LegacyWireShape::ModalChoiceOp {
        return Err(LoweringError::native(format!(
            "{label}: operation {operation:?} has wire shape {:?}, expected ModalChoiceOp",
            desc.wire_shape
        )));
    }
    let effect_index = exact_u32(map, "effect_index", &operation)?;
    if let Some(exp_idx) = desc.expected_effect_index {
        if effect_index != exp_idx {
            return Err(LoweringError::native(format!(
                "{operation}.effect_index must be {exp_idx}, got {effect_index}"
            )));
        }
    }
    Ok(LegacyModalChoiceOpSpec {
        operation,
        effect_index,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_legacy_b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2LegacyBSpec> {
    let label = "p2_legacy_b";
    require_schema_v6(schema_version, label)?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if let Some(op) = obj.get("op").and_then(Value::as_str) {
        let desc = lookup_p2_legacy_b_descriptor(op)
            .ok_or_else(|| LoweringError::native(format!("{label}: unknown legacy op {op:?}")))?;
        return match desc.wire_shape {
            P2LegacyWireShape::MarkerV1 => {
                parse_p2_legacy_b_marker(schema_version, value).map(P2LegacyBSpec::Marker)
            }
            P2LegacyWireShape::TeamworkThresholdV1 => {
                parse_p2_legacy_b_teamwork_threshold(schema_version, value)
                    .map(P2LegacyBSpec::TeamworkThreshold)
            }
            P2LegacyWireShape::ModalChoiceOp => Err(LoweringError::native(format!(
                "{label}: op {op:?} must use modal choice shape with \"operation\" key"
            ))),
        };
    }
    if obj.contains_key("operation") {
        return parse_p2_legacy_b_modal_choice(schema_version, value)
            .map(P2LegacyBSpec::ModalChoice);
    }
    Err(LoweringError::native(format!(
        "{label}: expected either \"op\" or \"operation\" discriminator"
    )))
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (10)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::collections::HashSet;

    #[test]
    fn descriptor_table_has_forty_unique_families() {
        assert_eq!(P2_LEGACY_B_DESCRIPTORS.len(), P2_LEGACY_B_FAMILY_COUNT);
        let mut seen = HashSet::new();
        for desc in P2_LEGACY_B_DESCRIPTORS {
            assert!(
                seen.insert(desc.legacy_op),
                "duplicate legacy op {}",
                desc.legacy_op
            );
            assert!(desc.legacy_op.starts_with("p2_b5_"));
        }
    }

    #[test]
    fn rejects_schema_version_below_six() {
        let marker = json!({
            "op": "p2_b5_01_scattering_stroke",
            "p2_b5_01_version": 1,
            "player": "$controller"
        });
        assert!(parse_p2_legacy_b_spec(5, &marker).is_err());
        assert!(parse_p2_legacy_b_marker(0, &marker).is_err());

        let tw = json!({
            "op": "p2_b5_14_beast_mode",
            "p2_b5_14_version": 1,
            "player": "$controller",
            "threshold": 1
        });
        assert!(parse_p2_legacy_b_teamwork_threshold(5, &tw).is_err());

        let modal = json!({
            "effect_index": 0,
            "operation": "p2_b5_17_scout_the_city_choose_one"
        });
        assert!(parse_p2_legacy_b_modal_choice(5, &modal).is_err());
    }

    #[test]
    fn parses_clash_and_delayed_exile_markers() {
        for (op, vkey, fam) in [
            (
                "p2_b5_01_scattering_stroke",
                "p2_b5_01_version",
                P2LegacyTargetFamily::ClashAndDeferredMana,
            ),
            (
                "p2_b5_02_all_hallows_eve_exile",
                "p2_b5_02_version",
                P2LegacyTargetFamily::DelayedExileCounterReturn,
            ),
            (
                "p2_b5_02_all_hallows_eve_upkeep",
                "p2_b5_02_version",
                P2LegacyTargetFamily::DelayedExileCounterReturn,
            ),
            (
                "p2_b5_02_whirlpool_whelm",
                "p2_b5_02_version",
                P2LegacyTargetFamily::ClashBounceOrTopLibrary,
            ),
        ] {
            let node = json!({
                "op": op,
                vkey: 1,
                "player": "$controller"
            });
            let parsed = parse_p2_legacy_b_spec(6, &node).expect("valid marker");
            match parsed {
                P2LegacyBSpec::Marker(m) => {
                    assert_eq!(m.op, op);
                    assert_eq!(m.version_key, vkey);
                    assert_eq!(m.version, 1);
                    assert_eq!(m.player, "$controller");
                    assert_eq!(m.target_family, fam);
                }
                other => panic!("expected Marker, got {other:?}"),
            }
        }
    }

    #[test]
    fn parses_copy_search_graveyard_and_dies_markers() {
        let cases = [
            (
                "p2_b5_03_chain_lightning",
                "p2_b5_03_version",
                P2LegacyTargetFamily::ConditionalPaidSpellCopy,
            ),
            (
                "p2_b5_03_edge_of_autumn",
                "p2_b5_03_version",
                P2LegacyTargetFamily::ConditionalLandSearchAndCycling,
            ),
            (
                "p2_b5_04_genesis",
                "p2_b5_04_version",
                P2LegacyTargetFamily::GraveyardUpkeepReturnToHand,
            ),
            (
                "p2_b5_04_light_years",
                "p2_b5_04_version",
                P2LegacyTargetFamily::ExileAndControllerBasicLandSearch,
            ),
            (
                "p2_b5_05_a_good_day_to_die",
                "p2_b5_05_version",
                P2LegacyTargetFamily::PumpWithDiesDrawDelayedTrigger,
            ),
        ];
        for (op, vkey, fam) in cases {
            let node = json!({
                "op": op,
                vkey: 1,
                "player": "$controller"
            });
            let parsed = parse_p2_legacy_b_marker(6, &node).expect("marker ok");
            assert_eq!(parsed.target_family, fam);
        }
    }

    #[test]
    fn parses_all_seven_teamwork_threshold_specs() {
        let cases = [
            ("p2_b5_14_beast_mode", "p2_b5_14_version", 1),
            ("p2_b5_14_beast_mode_keyword", "p2_b5_14_version", 1),
            ("p2_b5_14_heroic_teamwork", "p2_b5_14_version", 3),
            ("p2_b5_14_heroic_teamwork_keyword", "p2_b5_14_version", 3),
            ("p2_b5_25_widows_bite", "p2_b5_25_version", 3),
            ("p2_b5_25_widows_bite_deathtouch", "p2_b5_25_version", 3),
            ("p2_b5_25_widows_bite_keyword", "p2_b5_25_version", 3),
        ];
        for (op, vkey, threshold) in cases {
            let node = json!({
                "op": op,
                vkey: 1,
                "player": "$controller",
                "threshold": threshold
            });
            let parsed = parse_p2_legacy_b_spec(6, &node).expect("teamwork ok");
            match parsed {
                P2LegacyBSpec::TeamworkThreshold(tw) => {
                    assert_eq!(tw.op, op);
                    assert_eq!(tw.threshold, threshold);
                    assert_eq!(
                        tw.target_family,
                        P2LegacyTargetFamily::TeamworkThresholdPumpKeyword
                    );
                }
                other => panic!("expected TeamworkThreshold, got {other:?}"),
            }
        }
    }

    #[test]
    fn rejects_mismatched_threshold_or_version() {
        let bad_threshold = json!({
            "op": "p2_b5_14_beast_mode",
            "p2_b5_14_version": 1,
            "player": "$controller",
            "threshold": 9
        });
        assert!(parse_p2_legacy_b_teamwork_threshold(6, &bad_threshold).is_err());

        let bad_version = json!({
            "op": "p2_b5_25_widows_bite",
            "p2_b5_25_version": 2,
            "player": "$controller",
            "threshold": 3
        });
        assert!(parse_p2_legacy_b_teamwork_threshold(6, &bad_version).is_err());
    }

    #[test]
    fn parses_modal_choice_op_and_rejects_bad_index() {
        let ok = json!({
            "effect_index": 0,
            "operation": "p2_b5_17_scout_the_city_choose_one"
        });
        let parsed = parse_p2_legacy_b_spec(6, &ok).expect("modal ok");
        match parsed {
            P2LegacyBSpec::ModalChoice(mc) => {
                assert_eq!(mc.operation, "p2_b5_17_scout_the_city_choose_one");
                assert_eq!(mc.effect_index, 0);
                assert_eq!(
                    mc.target_family,
                    P2LegacyTargetFamily::ModalMillOrRemovalChoice
                );
            }
            other => panic!("expected ModalChoice, got {other:?}"),
        }

        let bad_idx = json!({
            "effect_index": 1,
            "operation": "p2_b5_17_scout_the_city_choose_one"
        });
        assert!(parse_p2_legacy_b_modal_choice(6, &bad_idx).is_err());
    }

    #[test]
    fn rejects_extra_keys_and_empty_player() {
        let extra = json!({
            "op": "p2_b5_25_vision_of_love",
            "p2_b5_25_version": 1,
            "player": "$controller",
            "unexpected": true
        });
        assert!(parse_p2_legacy_b_marker(6, &extra).is_err());

        let empty_player = json!({
            "op": "p2_b5_24_thwip",
            "p2_b5_24_version": 1,
            "player": "   "
        });
        assert!(parse_p2_legacy_b_marker(6, &empty_player).is_err());
    }

    #[test]
    fn rejects_unknown_op_and_missing_discriminator() {
        let unknown = json!({
            "op": "p2_b5_99_not_registered",
            "p2_b5_99_version": 1,
            "player": "$controller"
        });
        assert!(parse_p2_legacy_b_spec(6, &unknown).is_err());

        let missing = json!({ "player": "$controller" });
        assert!(parse_p2_legacy_b_spec(6, &missing).is_err());
    }

    #[test]
    fn all_descriptors_roundtrip_via_strict_serde() {
        for desc in P2_LEGACY_B_DESCRIPTORS {
            assert_eq!(classify_p2_legacy_b_op(desc.legacy_op), Some(desc.target_family));
            let node = match desc.wire_shape {
                P2LegacyWireShape::MarkerV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key.unwrap(): desc.version_value.unwrap(),
                    "player": "$controller"
                }),
                P2LegacyWireShape::TeamworkThresholdV1 => json!({
                    "op": desc.legacy_op,
                    desc.version_key.unwrap(): desc.version_value.unwrap(),
                    "player": "$controller",
                    "threshold": desc.expected_threshold.unwrap()
                }),
                P2LegacyWireShape::ModalChoiceOp => json!({
                    "effect_index": desc.expected_effect_index.unwrap(),
                    "operation": desc.legacy_op
                }),
            };
            let parsed = parse_p2_legacy_b_spec(6, &node).expect("descriptor parses");
            let encoded = serde_json::to_value(&parsed).expect("serialize");
            let decoded: P2LegacyBSpec = serde_json::from_value(encoded).expect("deserialize");
            assert_eq!(parsed, decoded);
        }
    }
}
