//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile submodule covering 45 distinct uncovered
//! `blocked_native` `p2_b*` legacy custom-op cards (`oracle_id` prefix `3`,
//! `4`, or `5`) mined from `np_project_v6_wave7_final/results.jsonl` and
//! joined 45/45 against `corpus_enriched_jsonl` (see
//! `w8_reports/w8t_10_bulk_p2_02.json`).
//!
//! Each legacy marker is classified strictly into a neutral shared-mechanic
//! target family (`P2Bulk02TargetFamily`) — NEVER by card name.
//!
//! Total distinct op descriptors: 62
//! Wire shapes represented:
//! - `MarkerPlayerV1` (36): `{"op", "<p2_bX_YY_version>", "player"}`
//! - `MarkerBareV1` (14): `{"op", "<p2_bX_YY_version>"}`
//! - `CountV1` (2): `{"count", "op", "<p2_bX_YY_version>"}`
//! - `MarkerControllerV1` (1): `{"controller", "op", "<p2_bX_YY_version>"}`
//! - `CombatDamageCounterDrawV1` (1): `{"counters", "draw", "op", "<p2_bX_YY_version>"}`
//! - `TokenVanishingV1` (1): `{"name", "op", "<p2_bX_YY_version>", "quantity", "vanishing"}`
//! - `TokenSpawnV1` (1): `{"name", "op", "<p2_bX_YY_version>", "quantity"}`
//! - `ThresholdV1` (1): `{"op", "<p2_bX_YY_version>", "player", "threshold"}`
//! - `WaterbendDrawV1` (1): `{"draw_count", "op", "<p2_bX_YY_version>", "player", "waterbend_cost"}`
//! - `EventCounterTriggerV1` (1): `{"counter", "events", "op", "<p2_bX_YY_version>"}`
//! - `ModalChoiceOp` (1): `{"effect_index", "operation"}`
//! - `ModalListV1` (1): `{"modes", "op", "<p2_bX_YY_version>"}`
//! - `FlashbackXCostV1` (1): `{"mana_cost", "op", "<p2_bX_YY_version>", "player", "x_min"}`
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_02;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      If `super::w8_bulk_p2_02::lookup_p2_bulk_02_descriptor(op).is_some()`,
//!      call `super::w8_bulk_p2_02::parse_p2_bulk_02_spec(ctx.schema_version, node)`.
//! 3. In modal effect dispatch when `ctx.schema_version >= 6`:
//!      If `node.get("operation").and_then(Value::as_str).and_then(super::w8_bulk_p2_02::lookup_p2_bulk_02_descriptor).is_some()`,
//!      call `super::w8_bulk_p2_02::parse_p2_bulk_02_modal_choice(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_BULK_P2_02_SCHEMA_VERSION: u16 = 6;
pub const P2_BULK_02_CARD_COUNT: usize = 45;
pub const P2_BULK_02_DESCRIPTOR_COUNT: usize = 62;

const MODAL_CHOICE_KEYS: &[&str] = &["effect_index", "operation"];

// ---------------------------------------------------------------------------
// Local Exact-Key Helper (2-arg convention)
// ---------------------------------------------------------------------------

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_02_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_P2_02_SCHEMA_VERSION}, got {schema_version}"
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
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a u16")))?;
    let val = u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))?;
    if val != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} expected {expected}, got {val}"
        )));
    }
    Ok(val)
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a u32")))?;
    u32::try_from(raw).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))
}

fn exact_str_vec(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key}[{idx}] must be a string"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key}[{idx}] must be non-empty"
            )));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Classification & Wire Shapes
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2Bulk02TargetFamily {
    AlternateCostDrawEffect,
    AttackTriggerEffect,
    CardDrawPayoff,
    CoinFlipRandomResolution,
    CombatDamageCounterAndDraw,
    CombatEvasionAndGoad,
    ConditionalSpellOrPermanentCopy,
    CounterPlacementOrRemoval,
    DirectOrCombatDamage,
    EventDrivenCounterTrigger,
    FlashbackXCostModifier,
    GenericLegacyCustomInstruction,
    GraveyardOrHandStatePayoff,
    LibraryMillOrCountEffect,
    ManaOrCostAdjustment,
    ModalChoiceBranch,
    OptionalPlanarTransition,
    SagaChapterResolution,
    TargetedOrSweepRemoval,
    ThresholdConditionalModifier,
    TimedTokenCreation,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum P2Bulk02WireShape {
    MarkerPlayerV1,
    MarkerBareV1,
    CountV1,
    MarkerControllerV1,
    CombatDamageCounterDrawV1,
    TokenVanishingV1,
    TokenSpawnV1,
    ThresholdV1,
    WaterbendDrawV1,
    EventCounterTriggerV1,
    ModalChoiceOp,
    ModalListV1,
    FlashbackXCostV1,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct P2Bulk02Descriptor {
    pub op: &'static str,
    pub wire_shape: P2Bulk02WireShape,
    pub version_key: &'static str,
    pub expected_version: u16,
    pub target_family: P2Bulk02TargetFamily,
}

pub const P2_BULK_02_DESCRIPTORS: &[P2Bulk02Descriptor] = &[
    P2Bulk02Descriptor {
        op: "p2_b2_09_narfi_chapter_1_exile",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_09_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_09_narfi_chapter_1_mill",
        wire_shape: P2Bulk02WireShape::CountV1,
        version_key: "p2_b2_09_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::LibraryMillOrCountEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_09_narfi_chapter_23_grant_cast",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_09_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_11_cyber_conversion",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_11_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_reverse_the_polarity_choose_one",
        wire_shape: P2Bulk02WireShape::ModalChoiceOp,
        version_key: "",
        expected_version: 0,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_reverse_the_polarity_choose_one",
        wire_shape: P2Bulk02WireShape::ModalListV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_reverse_the_polarity_mode_counter",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_reverse_the_polarity_mode_switch_pt",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_reverse_the_polarity_mode_unblockable",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_16_river_song_spoilers",
        wire_shape: P2Bulk02WireShape::EventCounterTriggerV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::EventDrivenCounterTrigger,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_18_girl_chapter_1",
        wire_shape: P2Bulk02WireShape::TokenVanishingV1,
        version_key: "p2_b2_18_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_18_girl_chapter_2",
        wire_shape: P2Bulk02WireShape::TokenSpawnV1,
        version_key: "p2_b2_18_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_18_girl_chapter_3",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_18_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::SagaChapterResolution,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_19_mesmerist_grant_skulk_and_goad",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_19_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CombatEvasionAndGoad,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_19_mesmerist_skulk_damage_counter_draw",
        wire_shape: P2Bulk02WireShape::CombatDamageCounterDrawV1,
        version_key: "p2_b2_19_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CombatDamageCounterAndDraw,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_21_leela_add_counter",
        wire_shape: P2Bulk02WireShape::CountV1,
        version_key: "p2_b2_21_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::LibraryMillOrCountEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_27_optional_planeswalk",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_27_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_43_bygone_marvels_descend_copy",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b2_43_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ConditionalSpellOrPermanentCopy,
    },
    P2Bulk02Descriptor {
        op: "p2_b2_48_everything_comes_to_dust",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b2_48_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ManaOrCostAdjustment,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_01_the_seventh_doctor_attack",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_01_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::AttackTriggerEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_14_gandalf_reveal_copy",
        wire_shape: P2Bulk02WireShape::MarkerControllerV1,
        version_key: "p2_b3_14_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ConditionalSpellOrPermanentCopy,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_20_dromokas_command_modal",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_20_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_20_dromokas_command_mode_counter",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b3_20_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_20_dromokas_command_mode_fight",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b3_20_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_20_dromokas_command_mode_prevent",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b3_20_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_20_dromokas_command_mode_sacrifice",
        wire_shape: P2Bulk02WireShape::MarkerBareV1,
        version_key: "p2_b3_20_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ModalChoiceBranch,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_31_sanwell_tap_exile",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_31_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TargetedOrSweepRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_32_anrakyr_the_traveller_attack",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_32_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::AttackTriggerEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_44_declaration_in_stone_resolve",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_44_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_45_exotic_pets",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_45_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_47_kamiz_attack",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_47_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CounterPlacementOrRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_50_protection_racket",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_50_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ManaOrCostAdjustment,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_52_crooked_scales_flip",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_52_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CoinFlipRandomResolution,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_59_collision_of_realms",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_59_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b3_60_kaima_end_step_goad",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b3_60_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CombatEvasionAndGoad,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_25_widows_bite_minus_two",
        wire_shape: P2Bulk02WireShape::ThresholdV1,
        version_key: "p2_b5_25_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ThresholdConditionalModifier,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_42_heartless_act",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_42_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_42_heartless_act_destroy",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_42_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TargetedOrSweepRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_42_heartless_act_remove",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_42_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TargetedOrSweepRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_42_turtle_tracks",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_42_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_43_waterbending_lesson",
        wire_shape: P2Bulk02WireShape::WaterbendDrawV1,
        version_key: "p2_b5_43_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::AlternateCostDrawEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_45_joo_dee_one_of_many",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_45_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ConditionalSpellOrPermanentCopy,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_49_lost_days",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_49_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_52_the_blue_spirit_draw",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_52_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CardDrawPayoff,
    },
    P2Bulk02Descriptor {
        op: "p2_b5_53_bison_whistle",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b5_53_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_14_brazen_blademaster_attack",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_14_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::AttackTriggerEffect,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_17_faerie_fencing",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_17_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_18_faerie_slumber_party",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_18_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::TimedTokenCreation,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_25_boros_strike_captain",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_25_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_27_fear_fire_foes",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_27_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_29_fairgrounds_trumpeter",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_29_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CounterPlacementOrRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_31_gollum_scheming_guide",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_31_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GenericLegacyCustomInstruction,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_38_angelic_intervention",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_38_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_40_porcelain_zealot",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_40_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CounterPlacementOrRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_43_enlarge",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_43_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b6_44_coalborn_entity",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b6_44_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_04_light_up_the_night_damage",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b7_04_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::OptionalPlanarTransition,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_04_light_up_the_night_flashback",
        wire_shape: P2Bulk02WireShape::FlashbackXCostV1,
        version_key: "p2_b7_04_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::FlashbackXCostModifier,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_22_wildwood_tracker",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b7_22_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::CounterPlacementOrRemoval,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_29_lucky_clover",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b7_29_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::ConditionalSpellOrPermanentCopy,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_36_jagged_poppet_dealt_damage",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b7_36_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::DirectOrCombatDamage,
    },
    P2Bulk02Descriptor {
        op: "p2_b7_36_jagged_poppet_hellbent",
        wire_shape: P2Bulk02WireShape::MarkerPlayerV1,
        version_key: "p2_b7_36_version",
        expected_version: 1,
        target_family: P2Bulk02TargetFamily::GraveyardOrHandStatePayoff,
    },
];

pub fn lookup_p2_bulk_02_descriptor(op: &str) -> Option<&'static P2Bulk02Descriptor> {
    P2_BULK_02_DESCRIPTORS
        .iter()
        .find(|d| d.op == op && d.wire_shape != P2Bulk02WireShape::ModalChoiceOp)
        .or_else(|| P2_BULK_02_DESCRIPTORS.iter().find(|d| d.op == op))
}

pub fn lookup_p2_bulk_02_modal_descriptor(op: &str) -> Option<&'static P2Bulk02Descriptor> {
    P2_BULK_02_DESCRIPTORS
        .iter()
        .find(|d| d.op == op && d.wire_shape == P2Bulk02WireShape::ModalChoiceOp)
}

// ---------------------------------------------------------------------------
// Strict Typed Payloads (#[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MarkerPlayerSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MarkerBareSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CountSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub count: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MarkerControllerSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub controller: String,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageCounterDrawSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub counters: u32,
    pub draw: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenVanishingSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub name: String,
    pub quantity: u32,
    pub vanishing: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenSpawnSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub name: String,
    pub quantity: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ThresholdSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub threshold: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WaterbendDrawSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub draw_count: u32,
    pub waterbend_cost: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventCounterTriggerSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub counter: String,
    pub events: Vec<String>,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModalChoiceSpec {
    pub effect_index: u32,
    pub operation: String,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModalListSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub modes: Vec<String>,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FlashbackXCostSpec {
    pub op: String,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub mana_cost: String,
    pub x_min: u32,
    pub target_family: P2Bulk02TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum P2Bulk02Spec {
    MarkerPlayer(MarkerPlayerSpec),
    MarkerBare(MarkerBareSpec),
    Count(CountSpec),
    MarkerController(MarkerControllerSpec),
    CombatDamageCounterDraw(CombatDamageCounterDrawSpec),
    TokenVanishing(TokenVanishingSpec),
    TokenSpawn(TokenSpawnSpec),
    Threshold(ThresholdSpec),
    WaterbendDraw(WaterbendDrawSpec),
    EventCounterTrigger(EventCounterTriggerSpec),
    ModalChoice(ModalChoiceSpec),
    ModalList(ModalListSpec),
    FlashbackXCost(FlashbackXCostSpec),
}

impl P2Bulk02Spec {
    pub fn target_family(&self) -> P2Bulk02TargetFamily {
        match self {
            Self::MarkerPlayer(s) => s.target_family,
            Self::MarkerBare(s) => s.target_family,
            Self::Count(s) => s.target_family,
            Self::MarkerController(s) => s.target_family,
            Self::CombatDamageCounterDraw(s) => s.target_family,
            Self::TokenVanishing(s) => s.target_family,
            Self::TokenSpawn(s) => s.target_family,
            Self::Threshold(s) => s.target_family,
            Self::WaterbendDraw(s) => s.target_family,
            Self::EventCounterTrigger(s) => s.target_family,
            Self::ModalChoice(s) => s.target_family,
            Self::ModalList(s) => s.target_family,
            Self::FlashbackXCost(s) => s.target_family,
        }
    }
}

// ---------------------------------------------------------------------------
// Strict Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_p2_bulk_02_modal_choice(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModalChoiceSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_02::modal_choice")?;
    let map = expect_exact_object(value, MODAL_CHOICE_KEYS, "w8_bulk_p2_02::modal_choice")?;
    let operation = exact_nonempty_str(map, "operation", "w8_bulk_p2_02::modal_choice")?;
    let desc = lookup_p2_bulk_02_modal_descriptor(&operation).ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_p2_02::modal_choice unknown operation {operation}"
        ))
    })?;
    if desc.wire_shape != P2Bulk02WireShape::ModalChoiceOp {
        return Err(LoweringError::native(format!(
            "w8_bulk_p2_02::modal_choice unexpected wire shape for {operation}"
        )));
    }
    let effect_index = exact_u32(map, "effect_index", "w8_bulk_p2_02::modal_choice")?;
    Ok(ModalChoiceSpec {
        effect_index,
        operation,
        target_family: desc.target_family,
    })
}

pub fn parse_p2_bulk_02_spec(schema_version: u16, value: &Value) -> LoweringResult<P2Bulk02Spec> {
    require_schema_v6(schema_version, "w8_bulk_p2_02")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_02 node must be a JSON object"))?;
    if obj.contains_key("operation") && !obj.contains_key("op") {
        return parse_p2_bulk_02_modal_choice(schema_version, value)
            .map(P2Bulk02Spec::ModalChoice);
    }
    let op = exact_nonempty_str(obj, "op", "w8_bulk_p2_02")?;
    let desc = lookup_p2_bulk_02_descriptor(&op)
        .ok_or_else(|| LoweringError::native(format!("w8_bulk_p2_02 unknown op: {op}")))?;
    let label = "w8_bulk_p2_02";
    let vk = desc.version_key;
    let ev = desc.expected_version;
    let tf = desc.target_family;

    match desc.wire_shape {
        P2Bulk02WireShape::MarkerPlayerV1 => {
            let map = expect_exact_object(value, &["op", vk, "player"], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            Ok(P2Bulk02Spec::MarkerPlayer(MarkerPlayerSpec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::MarkerBareV1 => {
            let map = expect_exact_object(value, &["op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            Ok(P2Bulk02Spec::MarkerBare(MarkerBareSpec {
                op,
                version_key: vk.to_owned(),
                version,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::CountV1 => {
            let map = expect_exact_object(value, &["count", "op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let count = exact_u32(map, "count", label)?;
            Ok(P2Bulk02Spec::Count(CountSpec {
                op,
                version_key: vk.to_owned(),
                version,
                count,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::MarkerControllerV1 => {
            let map = expect_exact_object(value, &["controller", "op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let controller = exact_nonempty_str(map, "controller", label)?;
            Ok(P2Bulk02Spec::MarkerController(MarkerControllerSpec {
                op,
                version_key: vk.to_owned(),
                version,
                controller,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::CombatDamageCounterDrawV1 => {
            let map = expect_exact_object(value, &["counters", "draw", "op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let counters = exact_u32(map, "counters", label)?;
            let draw = exact_u32(map, "draw", label)?;
            Ok(P2Bulk02Spec::CombatDamageCounterDraw(
                CombatDamageCounterDrawSpec {
                    op,
                    version_key: vk.to_owned(),
                    version,
                    counters,
                    draw,
                    target_family: tf,
                },
            ))
        }
        P2Bulk02WireShape::TokenVanishingV1 => {
            let map = expect_exact_object(
                value,
                &["name", "op", vk, "quantity", "vanishing"],
                label,
            )?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let name = exact_nonempty_str(map, "name", label)?;
            let quantity = exact_u32(map, "quantity", label)?;
            let vanishing = exact_u32(map, "vanishing", label)?;
            Ok(P2Bulk02Spec::TokenVanishing(TokenVanishingSpec {
                op,
                version_key: vk.to_owned(),
                version,
                name,
                quantity,
                vanishing,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::TokenSpawnV1 => {
            let map = expect_exact_object(value, &["name", "op", vk, "quantity"], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let name = exact_nonempty_str(map, "name", label)?;
            let quantity = exact_u32(map, "quantity", label)?;
            Ok(P2Bulk02Spec::TokenSpawn(TokenSpawnSpec {
                op,
                version_key: vk.to_owned(),
                version,
                name,
                quantity,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::ThresholdV1 => {
            let map = expect_exact_object(value, &["op", vk, "player", "threshold"], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let threshold = exact_u32(map, "threshold", label)?;
            Ok(P2Bulk02Spec::Threshold(ThresholdSpec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                threshold,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::WaterbendDrawV1 => {
            let map = expect_exact_object(
                value,
                &["draw_count", "op", vk, "player", "waterbend_cost"],
                label,
            )?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let draw_count = exact_u32(map, "draw_count", label)?;
            let waterbend_cost = exact_u32(map, "waterbend_cost", label)?;
            Ok(P2Bulk02Spec::WaterbendDraw(WaterbendDrawSpec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                draw_count,
                waterbend_cost,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::EventCounterTriggerV1 => {
            let map = expect_exact_object(value, &["counter", "events", "op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let counter = exact_nonempty_str(map, "counter", label)?;
            let events = exact_str_vec(map, "events", label)?;
            Ok(P2Bulk02Spec::EventCounterTrigger(EventCounterTriggerSpec {
                op,
                version_key: vk.to_owned(),
                version,
                counter,
                events,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::ModalChoiceOp => Err(LoweringError::native(format!(
            "w8_bulk_p2_02 modal choice op {op} must use `operation` + `effect_index`"
        ))),
        P2Bulk02WireShape::ModalListV1 => {
            let map = expect_exact_object(value, &["modes", "op", vk], label)?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let modes = exact_str_vec(map, "modes", label)?;
            Ok(P2Bulk02Spec::ModalList(ModalListSpec {
                op,
                version_key: vk.to_owned(),
                version,
                modes,
                target_family: tf,
            }))
        }
        P2Bulk02WireShape::FlashbackXCostV1 => {
            let map = expect_exact_object(
                value,
                &["mana_cost", "op", vk, "player", "x_min"],
                label,
            )?;
            let version = exact_expected_u16(map, vk, ev, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let mana_cost = exact_nonempty_str(map, "mana_cost", label)?;
            let x_min = exact_u32(map, "x_min", label)?;
            Ok(P2Bulk02Spec::FlashbackXCost(FlashbackXCostSpec {
                op,
                version_key: vk.to_owned(),
                version,
                player,
                mana_cost,
                x_min,
                target_family: tf,
            }))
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

    #[test]
    fn test_descriptor_table_integrity() {
        assert_eq!(P2_BULK_02_DESCRIPTORS.len(), P2_BULK_02_DESCRIPTOR_COUNT);
        let mut seen = std::collections::HashSet::new();
        for desc in P2_BULK_02_DESCRIPTORS {
            assert!(
                seen.insert((desc.op, desc.wire_shape)),
                "duplicate descriptor: {} ({:?})",
                desc.op,
                desc.wire_shape
            );
            assert!(!desc.op.is_empty());
        }
    }

    #[test]
    fn test_rejects_schema_version_below_6() {
        let node = json!({"op": "p2_b2_43_bygone_marvels_descend_copy", "p2_b2_43_version": 1, "player": "$controller"});
        assert!(parse_p2_bulk_02_spec(5, &node).is_err());
        assert!(parse_p2_bulk_02_spec(0, &node).is_err());
    }

    #[test]
    fn test_parse_marker_player_v1() {
        let node = json!({"op": "p2_b2_43_bygone_marvels_descend_copy", "p2_b2_43_version": 1, "player": "$controller"});
        let spec = parse_p2_bulk_02_spec(6, &node).expect("valid MarkerPlayerV1");
        assert!(matches!(spec, P2Bulk02Spec::MarkerPlayer(_)));
    }

    #[test]
    fn test_parse_marker_bare_v1() {
        let node = json!({"op": "p2_b2_09_narfi_chapter_1_exile", "p2_b2_09_version": 1});
        let spec = parse_p2_bulk_02_spec(6, &node).expect("valid MarkerBareV1");
        assert!(matches!(spec, P2Bulk02Spec::MarkerBare(_)));
    }

    #[test]
    fn test_parse_count_and_controller_variants() {
        let count_node = json!({"count": 4, "op": "p2_b2_09_narfi_chapter_1_mill", "p2_b2_09_version": 1});
        let ctrl_node = json!({"controller": "$controller", "op": "p2_b3_14_gandalf_reveal_copy", "p2_b3_14_version": 1});
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &count_node).expect("valid CountV1"),
            P2Bulk02Spec::Count(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &ctrl_node).expect("valid MarkerControllerV1"),
            P2Bulk02Spec::MarkerController(_)
        ));
    }

    #[test]
    fn test_parse_combat_damage_and_token_variants() {
        let cd_node = json!({"counters": 1, "draw": 1, "op": "p2_b2_19_mesmerist_skulk_damage_counter_draw", "p2_b2_19_version": 1});
        let tv_node = json!({"name": "Human Noble Token", "op": "p2_b2_18_girl_chapter_1", "p2_b2_18_version": 1, "quantity": 1, "vanishing": 3});
        let ts_node = json!({"name": "Horse Token", "op": "p2_b2_18_girl_chapter_2", "p2_b2_18_version": 1, "quantity": 1});
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &cd_node).expect("valid CombatDamageCounterDrawV1"),
            P2Bulk02Spec::CombatDamageCounterDraw(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &tv_node).expect("valid TokenVanishingV1"),
            P2Bulk02Spec::TokenVanishing(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &ts_node).expect("valid TokenSpawnV1"),
            P2Bulk02Spec::TokenSpawn(_)
        ));
    }

    #[test]
    fn test_parse_threshold_and_waterbend_variants() {
        let thr_node = json!({"op": "p2_b5_25_widows_bite_minus_two", "p2_b5_25_version": 1, "player": "$controller", "threshold": 3});
        let wb_node = json!({"draw_count": 3, "op": "p2_b5_43_waterbending_lesson", "p2_b5_43_version": 1, "player": "$controller", "waterbend_cost": 2});
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &thr_node).expect("valid ThresholdV1"),
            P2Bulk02Spec::Threshold(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &wb_node).expect("valid WaterbendDrawV1"),
            P2Bulk02Spec::WaterbendDraw(_)
        ));
    }

    #[test]
    fn test_parse_event_counter_and_flashback_variants() {
        let ev_node = json!({"counter": "+1/+1", "events": ["player.scried", "player.surveilled", "library.searched"], "op": "p2_b2_16_river_song_spoilers", "p2_b2_16_version": 1});
        let fb_node = json!({"mana_cost": "{3}{R}", "op": "p2_b7_04_light_up_the_night_flashback", "p2_b7_04_version": 1, "player": "$controller", "x_min": 1});
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &ev_node).expect("valid EventCounterTriggerV1"),
            P2Bulk02Spec::EventCounterTrigger(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &fb_node).expect("valid FlashbackXCostV1"),
            P2Bulk02Spec::FlashbackXCost(_)
        ));
    }

    #[test]
    fn test_parse_modal_choice_and_modal_list() {
        let mc_node = json!({"effect_index": 0, "operation": "p2_b2_16_reverse_the_polarity_choose_one"});
        let ml_node = json!({"modes": ["counter_all_other_spells", "switch_power_toughness", "creatures_cant_be_blocked"], "op": "p2_b2_16_reverse_the_polarity_choose_one", "p2_b2_16_version": 1});
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &mc_node).expect("valid ModalChoiceOp"),
            P2Bulk02Spec::ModalChoice(_)
        ));
        assert!(matches!(
            parse_p2_bulk_02_spec(6, &ml_node).expect("valid ModalListV1"),
            P2Bulk02Spec::ModalList(_)
        ));
    }

    #[test]
    fn test_rejects_unknown_extra_key_and_unknown_op() {
        let mut bad = json!({"op": "p2_b2_09_narfi_chapter_1_exile", "p2_b2_09_version": 1});
        bad.as_object_mut().unwrap().insert("extra".to_owned(), json!(true));
        assert!(parse_p2_bulk_02_spec(6, &bad).is_err());

        let unknown = json!({"op": "p2_b99_99_nonexistent", "p2_b99_99_version": 1});
        assert!(parse_p2_bulk_02_spec(6, &unknown).is_err());
    }
}
