//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `p2_b*` legacy custom-op cards whose `oracle_id` starts
//! with hex `e` or `f`, mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined 45/45 against `corpus_enriched_jsonl` (see
//! `w8_reports/w8t_14_bulk_p2_06.json`).
//!
//! Neutral shared-mechanic dispatch only: ZERO card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered cards: 45 distinct `oracle_id`s (hex e=34, f=11)
//! Distinct `p2_b*` opcodes indexed: 57
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_06;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      If `super::w8_bulk_p2_06::lookup_w8_bulk_p2_06_op(op).is_some()`,
//!      call `super::w8_bulk_p2_06::parse_w8_bulk_p2_06_spec(ctx.schema_version, node)`.
//! 3. In modal effect dispatch when `ctx.schema_version >= 6`:
//!      If `node.get("operation").and_then(Value::as_str)` matches a modal descriptor,
//!      call `super::w8_bulk_p2_06::parse_w8_bulk_p2_06_modal_choice(ctx.schema_version, node)`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_BULK_P2_06_SCHEMA_VERSION: u16 = 6;
pub const W8_BULK_P2_06_CARD_COUNT: usize = 45;
pub const W8_BULK_P2_06_OP_COUNT: usize = 57;

const MODAL_CHOICE_KEYS: &[&str] = &["effect_index", "operation"];

// ---------------------------------------------------------------------------
// Local Exact-Key Helper (2-arg convention)
// ---------------------------------------------------------------------------

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_06_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_P2_06_SCHEMA_VERSION}, got {schema_version}"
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

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Taxonomy & Strict Wire Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SharedMechanicFamily {
    CardDrawOrDiscard,
    CombatOrDirectDamage,
    CombatStepModifier,
    CounterPlacementOrScaling,
    ElementalBendAction,
    ExileOrImpulseAction,
    GenericCustomLegacyEffect,
    GraveyardReanimationOrReturn,
    GraveyardToLibraryAndToken,
    KeywordGrantOrModifier,
    LibrarySearchOrRamp,
    ManaProductionOrResource,
    MillAndZonePayoff,
    ModalChoiceResolution,
    RemovalOrSacrifice,
    ScryThresholdOrBonus,
    SecretVoteOrCouncil,
    StatModificationOrPump,
    TokenCreationOrCopy,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum WireShapeKind {
    ExtendedCustomObjectV1,
    MarkerMinimalV1,
    MarkerPlayerV1,
    ModalChoiceOp,
    NamedQuantityV1,
    ThresholdPlayerV1,
    TokenCharacteristicsQtyV1,
    TokenCharacteristicsV1,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct W8BulkP206OpDescriptor {
    pub op: &'static str,
    pub oracle_id: &'static str,
    pub shared_mechanic_family: SharedMechanicFamily,
    pub wire_shape: WireShapeKind,
    pub exact_keys: &'static [&'static str],
    pub version_key: Option<&'static str>,
    pub expected_version: Option<u16>,
    pub is_modal_op: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkMarkerPlayerV1Spec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub family: SharedMechanicFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkMarkerMinimalV1Spec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub family: SharedMechanicFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkThresholdPlayerV1Spec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub threshold: u64,
    pub family: SharedMechanicFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkModalChoiceOpSpec {
    pub operation: String,
    pub effect_index: u64,
    pub family: SharedMechanicFamily,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkExtendedCustomSpec {
    pub op: String,
    pub version_key: Option<String>,
    pub version: Option<u16>,
    pub family: SharedMechanicFamily,
    pub wire_shape: WireShapeKind,
    pub payload: BTreeMap<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkP206ParsedSpec {
    MarkerPlayerV1(BulkMarkerPlayerV1Spec),
    MarkerMinimalV1(BulkMarkerMinimalV1Spec),
    ThresholdPlayerV1(BulkThresholdPlayerV1Spec),
    ModalChoiceOp(BulkModalChoiceOpSpec),
    Extended(BulkExtendedCustomSpec),
}

// ---------------------------------------------------------------------------
// Static Registry (45 Distinct e/f Cards)
// ---------------------------------------------------------------------------

pub static W8_BULK_P2_06_CARD_ORACLE_IDS: &[&str] = &[
    "e0fa6d08-1808-4a29-b1e4-5cec9d31d798",
    "e16cbcbd-b03a-404c-8d1e-0a05848181d9",
    "e29be33c-e5b0-428d-a057-b1cd61127557",
    "e2c00aff-696c-4b20-acd4-95b71b5f8b10",
    "e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60",
    "e3b4314b-e7a2-449a-af5a-817c8260adf1",
    "e4fb15b6-02bb-4923-953a-69784ca780b8",
    "e507df33-d150-4b21-8ddb-90799f412dd8",
    "e50fecff-8872-42f5-8882-41ad13d9d1ae",
    "e5659c45-e064-4690-b90a-24ffe3793d4d",
    "e5e2e4ef-1d78-41eb-b634-1a90d4cb7125",
    "e93782e3-1b93-459a-a7de-06c3b6591e6f",
    "edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3",
    "eeb50bfc-8443-482b-bfc1-ea96b37809cd",
    "ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4",
    "f20a5297-31ba-4bbd-810e-be23175a116f",
    "f2bf5014-677a-4880-b926-d93457348bdc",
    "f5a74cee-6b17-4ed4-bc05-94fac53f87d7",
    "f76bcbfe-483f-4e63-8425-76feca1abf3e",
    "f88b0634-144a-4a33-a369-62df8edf05fe",
    "fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
    "e7828284-543d-4f8b-9c5e-a8f082010398",
    "e7dfe47f-41fc-4071-9ad3-96cd8d9be52e",
    "e8b0edb8-6a69-4760-9bcd-969c6c898a16",
    "e99c088e-1326-4844-b932-fb51802656f5",
    "e9c9a445-4386-4616-ad00-f08064d73dcd",
    "ea480035-9f1b-40c9-a3a5-ce7cd093dfcf",
    "ead0820e-fc6b-4ab2-9110-048d6d53985d",
    "eb5afbd7-4d21-4449-9204-eeb4ebf6a72a",
    "eb77f7dc-e9e4-44ef-8616-9f4e737e8ca5",
    "ebd6a3a0-ae8d-44e6-8d0b-048da6dd1f03",
    "ebec9957-b777-42ae-a394-85c7ed84d00a",
    "ebed900f-6de3-4ae7-9795-fae34882298d",
    "ec714e79-10ec-43ea-a0ff-f8c9083fe015",
    "ecb8e283-5cdb-4e6a-bdff-546c1617363c",
    "ecf1e378-d6bc-4ee0-800e-eb8a955d781f",
    "ed3b80eb-8915-4428-89b8-90f4278f2733",
    "edc6db57-3519-4649-9c4a-5cf264cce26f",
    "ef72af33-37fc-48ed-90d8-547c90e1609d",
    "ef764497-800e-4cbd-805e-7635919a983c",
    "f04a7763-5fba-42e5-a45a-b3dc2daba902",
    "f0bcdc43-c43d-4ce7-a283-b8dcab4fc497",
    "f386bca6-a08e-462b-b1d9-c3b03929c68d",
    "f38a6cb4-79dd-4c12-9896-8c6655e275f8",
    "f5fba11b-7669-40a0-97c7-6cb7c13acedd",
];

pub static W8_BULK_P2_06_OPS: &[W8BulkP206OpDescriptor] = &[
    W8BulkP206OpDescriptor {
        op: "p2_b6_49_not_forgotten",
        oracle_id: "e0fa6d08-1808-4a29-b1e4-5cec9d31d798",
        shared_mechanic_family: SharedMechanicFamily::GraveyardToLibraryAndToken,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_49_version", "player"],
        version_key: Some("p2_b6_49_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_06_showstopping_surprise",
        oracle_id: "e16cbcbd-b03a-404c-8d1e-0a05848181d9",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["op", "p2_b2_06_version", "target"],
        version_key: Some("p2_b2_06_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_28_cavalcade_of_calamity",
        oracle_id: "e29be33c-e5b0-428d-a057-b1cd61127557",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b7_28_version", "player"],
        version_key: Some("p2_b7_28_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_03_vault_11_chapter_1",
        oracle_id: "e2c00aff-696c-4b20-acd4-95b71b5f8b10",
        shared_mechanic_family: SharedMechanicFamily::SecretVoteOrCouncil,
        wire_shape: WireShapeKind::TokenCharacteristicsV1,
        exact_keys: &["characteristics", "name", "op", "p2_b2_03_version"],
        version_key: Some("p2_b2_03_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_03_vault_11_secret_vote",
        oracle_id: "e2c00aff-696c-4b20-acd4-95b71b5f8b10",
        shared_mechanic_family: SharedMechanicFamily::SecretVoteOrCouncil,
        wire_shape: WireShapeKind::ModalChoiceOp,
        exact_keys: &["effect_index", "operation"],
        version_key: None,
        expected_version: None,
        is_modal_op: true,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_39_fertilids_favor",
        oracle_id: "e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60",
        shared_mechanic_family: SharedMechanicFamily::LibrarySearchOrRamp,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_39_version", "player"],
        version_key: Some("p2_b6_39_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_23_dinosaurs_token",
        oracle_id: "e3b4314b-e7a2-449a-af5a-817c8260adf1",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::TokenCharacteristicsQtyV1,
        exact_keys: &["characteristics", "name", "op", "p2_b2_23_version", "quantity"],
        version_key: Some("p2_b2_23_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_53_sierra_combat_damage",
        oracle_id: "e4fb15b6-02bb-4923-953a-69784ca780b8",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_53_version"],
        version_key: Some("p2_b2_53_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_25_wayta_fight",
        oracle_id: "e507df33-d150-4b21-8ddb-90799f412dd8",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b2_25_version", "player"],
        version_key: Some("p2_b2_25_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_34_too_evil_to_stay_dead",
        oracle_id: "e50fecff-8872-42f5-8882-41ad13d9d1ae",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::ThresholdPlayerV1,
        exact_keys: &["op", "p2_b5_34_version", "player", "threshold"],
        version_key: Some("p2_b5_34_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_34_too_evil_to_stay_dead_keyword",
        oracle_id: "e50fecff-8872-42f5-8882-41ad13d9d1ae",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::ThresholdPlayerV1,
        exact_keys: &["op", "p2_b5_34_version", "player", "threshold"],
        version_key: Some("p2_b5_34_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_46_rokus_mastery",
        oracle_id: "e5659c45-e064-4690-b90a-24ffe3793d4d",
        shared_mechanic_family: SharedMechanicFamily::ScryThresholdOrBonus,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["op", "p2_b5_46_version", "player", "scry_amount", "scry_threshold"],
        version_key: Some("p2_b5_46_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_18_master_gallifrey_make_them_pay",
        oracle_id: "e5e2e4ef-1d78-41eb-b634-1a90d4cb7125",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["life_loss", "op", "optional", "p2_b2_18_version"],
        version_key: Some("p2_b2_18_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_47_turtle_duck",
        oracle_id: "e93782e3-1b93-459a-a7de-06c3b6591e6f",
        shared_mechanic_family: SharedMechanicFamily::KeywordGrantOrModifier,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["base_power", "keyword", "op", "p2_b5_47_version", "player"],
        version_key: Some("p2_b5_47_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_28_grim_reaper_attacks",
        oracle_id: "edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["counter", "mana_cost", "op", "p2_b5_28_version", "player"],
        version_key: Some("p2_b5_28_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_09_demilich_attack",
        oracle_id: "eeb50bfc-8443-482b-bfc1-ea96b37809cd",
        shared_mechanic_family: SharedMechanicFamily::ExileOrImpulseAction,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b7_09_version", "player"],
        version_key: Some("p2_b7_09_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_17_curse_of_fenric_ch1",
        oracle_id: "ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_17_version"],
        version_key: Some("p2_b2_17_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_17_curse_of_fenric_ch2",
        oracle_id: "ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_17_version"],
        version_key: Some("p2_b2_17_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_17_curse_of_fenric_ch3",
        oracle_id: "ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_17_version"],
        version_key: Some("p2_b2_17_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_38_casey_raph_exile_top",
        oracle_id: "f20a5297-31ba-4bbd-810e-be23175a116f",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_38_version", "player"],
        version_key: Some("p2_b5_38_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_38_casey_raph_hotheads",
        oracle_id: "f20a5297-31ba-4bbd-810e-be23175a116f",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_38_version", "player"],
        version_key: Some("p2_b5_38_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_38_casey_raph_treasures",
        oracle_id: "f20a5297-31ba-4bbd-810e-be23175a116f",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_38_version", "player"],
        version_key: Some("p2_b5_38_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_12_death_in_heaven_mill_exile",
        oracle_id: "f2bf5014-677a-4880-b926-d93457348bdc",
        shared_mechanic_family: SharedMechanicFamily::MillAndZonePayoff,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["mill_count", "op", "p2_b2_12_version"],
        version_key: Some("p2_b2_12_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_12_death_in_heaven_reanimate_cybermen",
        oracle_id: "f2bf5014-677a-4880-b926-d93457348bdc",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_12_version"],
        version_key: Some("p2_b2_12_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b4_46_grave_peril_etb",
        oracle_id: "f5a74cee-6b17-4ed4-bc05-94fac53f87d7",
        shared_mechanic_family: SharedMechanicFamily::RemovalOrSacrifice,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b4_46_version", "player"],
        version_key: Some("p2_b4_46_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b4_21_pyromancers_goggles_mana",
        oracle_id: "f76bcbfe-483f-4e63-8425-76feca1abf3e",
        shared_mechanic_family: SharedMechanicFamily::ManaProductionOrResource,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b4_21_version", "player"],
        version_key: Some("p2_b4_21_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_01_battlefield_scavenger_loot",
        oracle_id: "f88b0634-144a-4a33-a369-62df8edf05fe",
        shared_mechanic_family: SharedMechanicFamily::CardDrawOrDiscard,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_01_version", "player"],
        version_key: Some("p2_b6_01_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_19_kaervek_the_punisher",
        oracle_id: "fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_19_version", "player"],
        version_key: Some("p2_b6_19_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_18_master_formed_anew_body_thief",
        oracle_id: "e7828284-543d-4f8b-9c5e-a8f082010398",
        shared_mechanic_family: SharedMechanicFamily::CounterPlacementOrScaling,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["counter", "op", "optional", "p2_b2_18_version"],
        version_key: Some("p2_b2_18_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b3_07_gylwain_etb_role",
        oracle_id: "e7dfe47f-41fc-4071-9ad3-96cd8d9be52e",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b3_07_version"],
        version_key: Some("p2_b3_07_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_40_tandem_takedown",
        oracle_id: "e8b0edb8-6a69-4760-9bcd-969c6c898a16",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_40_version", "player"],
        version_key: Some("p2_b6_40_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_23_misthioss_fury",
        oracle_id: "e99c088e-1326-4844-b932-fb51802656f5",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_23_version", "player"],
        version_key: Some("p2_b6_23_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_35_wisecrack",
        oracle_id: "e9c9a445-4386-4616-ad00-f08064d73dcd",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_35_version", "player"],
        version_key: Some("p2_b5_35_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_23_riddle_of_lightning",
        oracle_id: "ea480035-9f1b-40c9-a3a5-ce7cd093dfcf",
        shared_mechanic_family: SharedMechanicFamily::ScryThresholdOrBonus,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["op", "p2_b7_23_version", "player", "scry_amount"],
        version_key: Some("p2_b7_23_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_22_panther_pounce",
        oracle_id: "ead0820e-fc6b-4ab2-9110-048d6d53985d",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_22_version", "player"],
        version_key: Some("p2_b5_22_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_44_razor_rings",
        oracle_id: "eb5afbd7-4d21-4449-9204-eeb4ebf6a72a",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["damage", "op", "p2_b5_44_version", "player"],
        version_key: Some("p2_b5_44_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b1_w02_breeches_pirate_impulse",
        oracle_id: "eb77f7dc-e9e4-44ef-8616-9f4e737e8ca5",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b1_w02_version"],
        version_key: Some("p2_b1_w02_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_33_ugluk_dies",
        oracle_id: "ebd6a3a0-ae8d-44e6-8d0b-048da6dd1f03",
        shared_mechanic_family: SharedMechanicFamily::CounterPlacementOrScaling,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_33_version", "player"],
        version_key: Some("p2_b6_33_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_15_rassilon_upkeep",
        oracle_id: "ebec9957-b777-42ae-a394-85c7ed84d00a",
        shared_mechanic_family: SharedMechanicFamily::ExileOrImpulseAction,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["count", "life_loss", "op", "p2_b2_15_version"],
        version_key: Some("p2_b2_15_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_02_all_hallows_eve_exile",
        oracle_id: "ebed900f-6de3-4ae7-9795-fae34882298d",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_02_version", "player"],
        version_key: Some("p2_b5_02_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_02_all_hallows_eve_upkeep",
        oracle_id: "ebed900f-6de3-4ae7-9795-fae34882298d",
        shared_mechanic_family: SharedMechanicFamily::GraveyardReanimationOrReturn,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_02_version", "player"],
        version_key: Some("p2_b5_02_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_30_growth_cycle",
        oracle_id: "ec714e79-10ec-43ea-a0ff-f8c9083fe015",
        shared_mechanic_family: SharedMechanicFamily::StatModificationOrPump,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b7_30_version", "player"],
        version_key: Some("p2_b7_30_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_17_scout_the_city_bring_down",
        oracle_id: "ecb8e283-5cdb-4e6a-bdff-546c1617363c",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_17_version", "player"],
        version_key: Some("p2_b5_17_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_17_scout_the_city_choose_one",
        oracle_id: "ecb8e283-5cdb-4e6a-bdff-546c1617363c",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::ModalChoiceOp,
        exact_keys: &["effect_index", "operation"],
        version_key: None,
        expected_version: None,
        is_modal_op: true,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_17_scout_the_city_look_around",
        oracle_id: "ecb8e283-5cdb-4e6a-bdff-546c1617363c",
        shared_mechanic_family: SharedMechanicFamily::ModalChoiceResolution,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_17_version", "player"],
        version_key: Some("p2_b5_17_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_05_aether_gust",
        oracle_id: "ecf1e378-d6bc-4ee0-800e-eb8a955d781f",
        shared_mechanic_family: SharedMechanicFamily::GenericCustomLegacyEffect,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b7_05_version", "player"],
        version_key: Some("p2_b7_05_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_08_laan_noonien_singh_security",
        oracle_id: "ed3b80eb-8915-4428-89b8-90f4278f2733",
        shared_mechanic_family: SharedMechanicFamily::CombatStepModifier,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_08_version", "player"],
        version_key: Some("p2_b5_08_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b7_31_wakeroot_elemental",
        oracle_id: "edc6db57-3519-4649-9c4a-5cf264cce26f",
        shared_mechanic_family: SharedMechanicFamily::KeywordGrantOrModifier,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b7_31_version", "player"],
        version_key: Some("p2_b7_31_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b3_18_trap_the_trespassers",
        oracle_id: "ef72af33-37fc-48ed-90d8-547c90e1609d",
        shared_mechanic_family: SharedMechanicFamily::SecretVoteOrCouncil,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b3_18_version", "player"],
        version_key: Some("p2_b3_18_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_04_innocuous_researcher_end_step",
        oracle_id: "ef764497-800e-4cbd-805e-7635919a983c",
        shared_mechanic_family: SharedMechanicFamily::LibrarySearchOrRamp,
        wire_shape: WireShapeKind::ModalChoiceOp,
        exact_keys: &["effect_index", "operation"],
        version_key: None,
        expected_version: None,
        is_modal_op: true,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_04_innocuous_researcher_parley",
        oracle_id: "ef764497-800e-4cbd-805e-7635919a983c",
        shared_mechanic_family: SharedMechanicFamily::LibrarySearchOrRamp,
        wire_shape: WireShapeKind::ModalChoiceOp,
        exact_keys: &["effect_index", "operation"],
        version_key: None,
        expected_version: None,
        is_modal_op: true,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_48_earth_rumble",
        oracle_id: "f04a7763-5fba-42e5-a45a-b3dc2daba902",
        shared_mechanic_family: SharedMechanicFamily::ElementalBendAction,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["earthbend_amount", "op", "p2_b5_48_version", "player"],
        version_key: Some("p2_b5_48_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b1_25_perception_bobblehead_look_cast",
        oracle_id: "f0bcdc43-c43d-4ce7-a283-b8dcab4fc497",
        shared_mechanic_family: SharedMechanicFamily::ManaProductionOrResource,
        wire_shape: WireShapeKind::ExtendedCustomObjectV1,
        exact_keys: &["max_mana_value", "op", "p2_b1_25_version"],
        version_key: Some("p2_b1_25_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b5_39_leos_guidance",
        oracle_id: "f386bca6-a08e-462b-b1d9-c3b03929c68d",
        shared_mechanic_family: SharedMechanicFamily::CounterPlacementOrScaling,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b5_39_version", "player"],
        version_key: Some("p2_b5_39_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b6_52_moonlight_hunt",
        oracle_id: "f38a6cb4-79dd-4c12-9896-8c6655e275f8",
        shared_mechanic_family: SharedMechanicFamily::CombatOrDirectDamage,
        wire_shape: WireShapeKind::MarkerPlayerV1,
        exact_keys: &["op", "p2_b6_52_version", "player"],
        version_key: Some("p2_b6_52_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_10_blink_alien_angel_token",
        oracle_id: "f5fba11b-7669-40a0-97c7-6cb7c13acedd",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::NamedQuantityV1,
        exact_keys: &["name", "op", "p2_b2_10_version", "quantity"],
        version_key: Some("p2_b2_10_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
    W8BulkP206OpDescriptor {
        op: "p2_b2_10_blink_shuffle_investigate",
        oracle_id: "f5fba11b-7669-40a0-97c7-6cb7c13acedd",
        shared_mechanic_family: SharedMechanicFamily::TokenCreationOrCopy,
        wire_shape: WireShapeKind::MarkerMinimalV1,
        exact_keys: &["op", "p2_b2_10_version"],
        version_key: Some("p2_b2_10_version"),
        expected_version: Some(1),
        is_modal_op: false,
    },
];

// ---------------------------------------------------------------------------
// Lookup & Strict Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn lookup_w8_bulk_p2_06_op(op: &str) -> Option<&'static W8BulkP206OpDescriptor> {
    W8_BULK_P2_06_OPS.iter().find(|d| d.op == op)
}

pub fn parse_w8_bulk_p2_06_modal_choice(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BulkModalChoiceOpSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_06::modal_choice")?;
    let map = expect_exact_object(node, MODAL_CHOICE_KEYS, "w8_bulk_p2_06::modal_choice")?;
    let operation = exact_nonempty_str(map, "operation", "w8_bulk_p2_06::modal_choice")?;
    let desc = lookup_w8_bulk_p2_06_op(&operation)
        .filter(|d| d.is_modal_op)
        .ok_or_else(|| LoweringError::native(format!("unknown modal op: {operation}")))?;
    let effect_index = map
        .get("effect_index")
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_06::modal_choice.effect_index must be u64"))?;
    Ok(BulkModalChoiceOpSpec {
        operation,
        effect_index,
        family: desc.shared_mechanic_family,
    })
}

pub fn parse_w8_bulk_p2_06_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8BulkP206ParsedSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_06")?;
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_06 node must be a JSON object"))?;
    if obj.contains_key("operation") && obj.contains_key("effect_index") {
        return parse_w8_bulk_p2_06_modal_choice(schema_version, node)
            .map(W8BulkP206ParsedSpec::ModalChoiceOp);
    }
    let op = exact_nonempty_str(obj, "op", "w8_bulk_p2_06")?;
    let desc = lookup_w8_bulk_p2_06_op(&op)
        .ok_or_else(|| LoweringError::native(format!("unknown w8_bulk_p2_06 op: {op}")))?;
    let map = expect_exact_object(node, desc.exact_keys, &op)?;
    match desc.wire_shape {
        WireShapeKind::MarkerPlayerV1 => {
            let vk = desc.version_key.ok_or_else(|| LoweringError::native(format!("{op}: missing version_key")))?;
            let ev = desc.expected_version.ok_or_else(|| LoweringError::native(format!("{op}: missing expected_version")))?;
            let version = exact_expected_u16(map, vk, ev, &op)?;
            let player = exact_nonempty_str(map, "player", &op)?;
            Ok(W8BulkP206ParsedSpec::MarkerPlayerV1(BulkMarkerPlayerV1Spec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                family: desc.shared_mechanic_family,
            }))
        }
        WireShapeKind::MarkerMinimalV1 => {
            let vk = desc.version_key.ok_or_else(|| LoweringError::native(format!("{op}: missing version_key")))?;
            let ev = desc.expected_version.ok_or_else(|| LoweringError::native(format!("{op}: missing expected_version")))?;
            let version = exact_expected_u16(map, vk, ev, &op)?;
            Ok(W8BulkP206ParsedSpec::MarkerMinimalV1(BulkMarkerMinimalV1Spec {
                op,
                version_key: vk.to_owned(),
                version,
                family: desc.shared_mechanic_family,
            }))
        }
        WireShapeKind::ThresholdPlayerV1 => {
            let vk = desc.version_key.ok_or_else(|| LoweringError::native(format!("{op}: missing version_key")))?;
            let ev = desc.expected_version.ok_or_else(|| LoweringError::native(format!("{op}: missing expected_version")))?;
            let version = exact_expected_u16(map, vk, ev, &op)?;
            let player = exact_nonempty_str(map, "player", &op)?;
            let threshold = map
                .get("threshold")
                .and_then(Value::as_u64)
                .ok_or_else(|| LoweringError::native(format!("{op}.threshold must be u64")))?;
            Ok(W8BulkP206ParsedSpec::ThresholdPlayerV1(BulkThresholdPlayerV1Spec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                threshold,
                family: desc.shared_mechanic_family,
            }))
        }
        WireShapeKind::ModalChoiceOp => {
            parse_w8_bulk_p2_06_modal_choice(schema_version, node)
                .map(W8BulkP206ParsedSpec::ModalChoiceOp)
        }
        _ => {
            let (version_key, version) = match (desc.version_key, desc.expected_version) {
                (Some(vk), Some(ev)) => (Some(vk.to_owned()), Some(exact_expected_u16(map, vk, ev, &op)?)),
                _ => (None, None),
            };
            let mut payload = BTreeMap::new();
            for (k, v) in map {
                payload.insert(k.clone(), v.clone());
            }
            Ok(W8BulkP206ParsedSpec::Extended(BulkExtendedCustomSpec {
                op,
                version_key,
                version,
                family: desc.shared_mechanic_family,
                wire_shape: desc.wire_shape,
                payload,
            }))
        }
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::collections::BTreeSet;

    #[test]
    fn t01_rejects_schema_version_below_6() {
        let sample = serde_json::from_str::<Value>("{\"op\": \"p2_b6_49_not_forgotten\", \"p2_b6_49_version\": 1, \"player\": \"$controller\"}").unwrap();
        assert!(parse_w8_bulk_p2_06_spec(5, &sample).is_err());
        assert!(parse_w8_bulk_p2_06_spec(0, &sample).is_err());
        assert!(parse_w8_bulk_p2_06_spec(6, &sample).is_ok());
    }

    #[test]
    fn t02_registry_has_45_distinct_ef_cards() {
        assert_eq!(W8_BULK_P2_06_CARD_ORACLE_IDS.len(), 45);
        assert_eq!(W8_BULK_P2_06_CARD_COUNT, 45);
        let unique: BTreeSet<&str> = W8_BULK_P2_06_CARD_ORACLE_IDS.iter().copied().collect();
        assert_eq!(unique.len(), 45);
        for oid in W8_BULK_P2_06_CARD_ORACLE_IDS {
            assert!(oid.starts_with('e') || oid.starts_with('f'), "unexpected prefix: {oid}");
        }
    }

    #[test]
    fn t03_has_exact_keys_strict_check() {
        let ok = json!({"a": 1, "b": 2});
        assert!(has_exact_keys(ok.as_object().unwrap(), &["a", "b"]));
        assert!(!has_exact_keys(ok.as_object().unwrap(), &["a"]));
        assert!(!has_exact_keys(ok.as_object().unwrap(), &["a", "b", "c"]));
    }

    #[test]
    fn t04_serde_deny_unknown_fields_rejects_extra_key() {
        let raw = json!({
            "op": "p2_b6_00_example",
            "version_key": "p2_b6_00_version",
            "version": 1,
            "player": "controller",
            "family": "GraveyardToLibraryAndToken",
            "unexpected": true
        });
        assert!(serde_json::from_value::<BulkMarkerPlayerV1Spec>(raw).is_err());
    }

    #[test]
    fn t05_parse_marker_player_v1_roundtrip() {
        let sample = serde_json::from_str::<Value>("{\"op\": \"p2_b6_49_not_forgotten\", \"p2_b6_49_version\": 1, \"player\": \"$controller\"}").unwrap();
        let parsed = parse_w8_bulk_p2_06_spec(6, &sample).unwrap();
        match parsed {
            W8BulkP206ParsedSpec::MarkerPlayerV1(spec) => {
                assert_eq!(spec.op, "p2_b6_49_not_forgotten");
                assert_eq!(spec.family, SharedMechanicFamily::GraveyardToLibraryAndToken);
            }
            other => panic!("expected MarkerPlayerV1, got {other:?}"),
        }
    }

    #[test]
    fn t06_parse_marker_minimal_v1() {
        let sample = serde_json::from_str::<Value>("{\"op\": \"p2_b2_53_sierra_combat_damage\", \"p2_b2_53_version\": 1}").unwrap();
        let parsed = parse_w8_bulk_p2_06_spec(6, &sample).unwrap();
        assert!(matches!(parsed, W8BulkP206ParsedSpec::MarkerMinimalV1(_)));
    }

    #[test]
    fn t07_parse_modal_choice_op_and_reject_extra_key() {
        let sample = serde_json::from_str::<Value>("{\"effect_index\": 0, \"operation\": \"p2_b2_03_vault_11_secret_vote\"}").unwrap();
        let parsed = parse_w8_bulk_p2_06_spec(6, &sample).unwrap();
        assert!(matches!(parsed, W8BulkP206ParsedSpec::ModalChoiceOp(_)));
        let mut bad = sample.clone();
        bad.as_object_mut().unwrap().insert("extra".to_owned(), json!(1));
        assert!(parse_w8_bulk_p2_06_modal_choice(6, &bad).is_err());
    }

    #[test]
    fn t08_parse_extended_or_threshold_shape() {
        let sample = serde_json::from_str::<Value>("{\"op\": \"p2_b5_34_too_evil_to_stay_dead\", \"p2_b5_34_version\": 1, \"player\": \"$controller\", \"threshold\": 4}").unwrap();
        let parsed = parse_w8_bulk_p2_06_spec(6, &sample).unwrap();
        assert!(matches!(parsed, W8BulkP206ParsedSpec::ThresholdPlayerV1(_)));
    }

    #[test]
    fn t09_rejects_bad_version_and_unknown_op() {
        let mut bad = serde_json::from_str::<Value>("{\"op\": \"p2_b6_49_not_forgotten\", \"p2_b6_49_version\": 1, \"player\": \"$controller\"}").unwrap();
        bad.as_object_mut().unwrap().insert("p2_b6_49_version".to_owned(), json!(999));
        assert!(parse_w8_bulk_p2_06_spec(6, &bad).is_err());
        assert!(lookup_w8_bulk_p2_06_op("p2_b99_nonexistent").is_none());
    }

    #[test]
    fn t10_all_op_descriptors_unique_and_nonempty() {
        let mut ops = BTreeSet::new();
        for desc in W8_BULK_P2_06_OPS {
            assert!(ops.insert(desc.op), "duplicate op: {}", desc.op);
            assert!(!desc.exact_keys.is_empty());
            assert!(desc.oracle_id.starts_with('e') || desc.oracle_id.starts_with('f'));
        }
        assert_eq!(ops.len(), W8_BULK_P2_06_OP_COUNT);
    }
}
