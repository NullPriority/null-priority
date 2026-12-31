//! W8_HOOKLIST:
//! Additive Wave 8T MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `p2_b*` legacy custom-op cards (53 distinct ops)
//! whose `oracle_id` starts with hex `6`, `7`, or `8`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined 45/45 against
//! `corpus_enriched_jsonl` (see `w8_reports/w8t_11_bulk_p2_03.json`).
//!
//! Each legacy op is classified strictly into a neutral shared-mechanic
//! target family (`P2Bulk03TargetFamily`) — NEVER by card name.
//!
//! Wire shapes represented across the 53 ops:
//! - `BareMarkerV1`: 11 op(s)
//! - `BaseDamageV1`: 1 op(s)
//! - `ChooseCountV1`: 1 op(s)
//! - `CounterCountV1`: 1 op(s)
//! - `CounterMarkerV1`: 1 op(s)
//! - `DrawCountV1`: 1 op(s)
//! - `ImprintUpkeepV1`: 1 op(s)
//! - `ImpulseSuspendV1`: 1 op(s)
//! - `IndexedOperation`: 1 op(s)
//! - `PlayerMarkerV1`: 31 op(s)
//! - `ReplicateCostV1`: 1 op(s)
//! - `TimedCopyV1`: 1 op(s)
//! - `ZoneSubtypeSearchV1`: 1 op(s)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_03;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      If `super::w8_bulk_p2_03::lookup_p2_bulk_03_descriptor(op).is_some()`,
//!      call `super::w8_bulk_p2_03::parse_p2_bulk_03_spec(ctx.schema_version, node)`.
//! 3. In indexed operation dispatch when `ctx.schema_version >= 6`:
//!      If `node.get("operation").and_then(Value::as_str) == Some("p2_b3_15_hithlain_rope_search_basic_land")`,
//!      call `super::w8_bulk_p2_03::parse_p2_bulk_03_operation(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_W8_BULK_P2_03_SCHEMA_VERSION: u16 = 6;
pub const P2_BULK_03_CARD_COUNT: usize = 45;
pub const P2_BULK_03_OP_COUNT: usize = 53;

const INDEXED_OPERATION_KEYS: &[&str] = &["effect_index", "operation"];

// ---------------------------------------------------------------------------
// Local Exact-Key Helper (2-arg convention)
// ---------------------------------------------------------------------------

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_03_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_P2_03_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} out of range for u32: {raw}")))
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

fn exact_nonempty_str_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!("{label}.{key} must be non-empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = item
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{label}.{key}[{idx}] must be a string")))?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!("{label}.{key}[{idx}] must be non-empty")));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Target Families & Wire Shapes
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2Bulk03TargetFamily {
    ActivatedBasicLandSearchPassControl,
    ActivatedDrawPassControl,
    ActivatedManaWithCounterGrant,
    ActivatedTapStunCloneCopy,
    ActivatedTurnPermanentFaceDown,
    AmassWithReflexiveDamage,
    AttackCountersPerAttacker,
    AttackCreateTappedAttackingCopies,
    AttackOptionalLandDropOrDraw,
    AttackPaidPowerDoubleTrample,
    AttackPlaceTypeOverrideCounter,
    AttackPowerRestrictedCantBlock,
    BattalionCombatBonusTrigger,
    BecomesTappedDrawTrigger,
    BecomesUntappedCounterTrigger,
    BeginCombatSubtypeGroupExplore,
    BeginCombatSubtypePump,
    BoardDamageDelayedDiesMana,
    CastColorTriggerRevealDraw,
    CastColorTriggerTopLibraryTutor,
    ConditionalCounterPumpFight,
    CreateTokenWithScaledCounters,
    DamageLifegainMillAmassBundle,
    DamageTargetAndSameNameCreatures,
    DrawTwoOptionalDiscardScaledWipe,
    DrawTwoThresholdSkipDiscard,
    EndStepCostReductionDestroyCounter,
    EndStepGoadCounterPhaseOut,
    ExileCreatureConditionalClue,
    ForEachPlayerExileNonlandCloak,
    GrantReplicatePermanentSpell,
    HistoryScaledBoardDamage,
    ImpulseExileAndSelfSuspend,
    LinkedExileUpkeepFreeCast,
    LookTopNRevealCreatureOrDraw,
    MultiZoneTypedSubtypeTutor,
    NameCardMillConditionalDraw,
    OptionalRevealOrChoosePowerDamage,
    PaidEntryCopyWithDiscard,
    RadianceXDamageAndLifegain,
    ReanimateCreatureColorBonusCounter,
    RebuildLibraryPileExileRestHalveLife,
    SacrificeColorOptionalLifeGain,
    SacrificeColorPayLifeEdict,
    SagaChapterDeferredEffect,
    SagaChapterVillainousChoice,
    ScaledTokenRegrowAndSelfExile,
    SpellImprintExileOnResolve,
    StatReductionWithDieExileReplacement,
    TuckPermanentOptionalHandDrop,
    TuckTappedCreatureOptionalTutor,
    VariableXMultiGainControl,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum P2Bulk03WireShape {
    BareMarkerV1,
    BaseDamageV1,
    ChooseCountV1,
    CounterCountV1,
    CounterMarkerV1,
    DrawCountV1,
    ImprintUpkeepV1,
    ImpulseSuspendV1,
    IndexedOperation,
    PlayerMarkerV1,
    ReplicateCostV1,
    TimedCopyV1,
    ZoneSubtypeSearchV1,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct P2Bulk03Descriptor {
    pub op: &'static str,
    pub target_family: P2Bulk03TargetFamily,
    pub wire_shape: P2Bulk03WireShape,
    pub version_key: &'static str,
    pub expected_version: u16,
}

pub const P2_BULK_03_DESCRIPTORS: &[P2Bulk03Descriptor] = &[
    P2Bulk03Descriptor {
        op: "p2_b2_16_river_songs_diary_imprint",
        target_family: P2Bulk03TargetFamily::SpellImprintExileOnResolve,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_16_river_songs_diary_upkeep_cast",
        target_family: P2Bulk03TargetFamily::LinkedExileUpkeepFreeCast,
        wire_shape: P2Bulk03WireShape::ImprintUpkeepV1,
        version_key: "p2_b2_16_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_30_foray_of_orcs",
        target_family: P2Bulk03TargetFamily::AmassWithReflexiveDamage,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_30_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_37_momir_vig_green",
        target_family: P2Bulk03TargetFamily::CastColorTriggerTopLibraryTutor,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_37_momir_vig_blue",
        target_family: P2Bulk03TargetFamily::CastColorTriggerRevealDraw,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b3_10_hatchery_sliver_replicate",
        target_family: P2Bulk03TargetFamily::GrantReplicatePermanentSpell,
        wire_shape: P2Bulk03WireShape::ReplicateCostV1,
        version_key: "p2_b3_10_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_40_savra_black_sacrifice",
        target_family: P2Bulk03TargetFamily::SacrificeColorPayLifeEdict,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_40_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_40_savra_green_sacrifice",
        target_family: P2Bulk03TargetFamily::SacrificeColorOptionalLifeGain,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_40_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_41_brightflame",
        target_family: P2Bulk03TargetFamily::RadianceXDamageAndLifegain,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_41_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b4_37_arahbo_eminence",
        target_family: P2Bulk03TargetFamily::BeginCombatSubtypePump,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b4_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b4_37_arahbo_attack",
        target_family: P2Bulk03TargetFamily::AttackPaidPowerDoubleTrample,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b4_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_30_flood_of_mars_attack",
        target_family: P2Bulk03TargetFamily::AttackPlaceTypeOverrideCounter,
        wire_shape: P2Bulk03WireShape::CounterMarkerV1,
        version_key: "p2_b2_30_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b3_27_enter_the_god_eternals",
        target_family: P2Bulk03TargetFamily::DamageLifegainMillAmassBundle,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b3_27_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_09_hakbal_combat_merfolk_explore",
        target_family: P2Bulk03TargetFamily::BeginCombatSubtypeGroupExplore,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_09_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_09_hakbal_attack_land_or_draw",
        target_family: P2Bulk03TargetFamily::AttackOptionalLandDropOrDraw,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_09_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_28_mass_manipulation",
        target_family: P2Bulk03TargetFamily::VariableXMultiGainControl,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_28_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_07_nacatl_attack_copies",
        target_family: P2Bulk03TargetFamily::AttackCreateTappedAttackingCopies,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_07_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b3_06_zygon_infiltrator_body_print",
        target_family: P2Bulk03TargetFamily::ActivatedTapStunCloneCopy,
        wire_shape: P2Bulk03WireShape::TimedCopyV1,
        version_key: "p2_b3_06_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_01_tainted_indulgence",
        target_family: P2Bulk03TargetFamily::DrawTwoThresholdSkipDiscard,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_01_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_43_sold_out",
        target_family: P2Bulk03TargetFamily::ExileCreatureConditionalClue,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b5_43_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_28_eleventh_hour_ch2",
        target_family: P2Bulk03TargetFamily::SagaChapterDeferredEffect,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_28_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_28_eleventh_hour_ch3",
        target_family: P2Bulk03TargetFamily::SagaChapterDeferredEffect,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_28_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_15_renegade_silent_end_step",
        target_family: P2Bulk03TargetFamily::EndStepGoadCounterPhaseOut,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_15_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_31_ents_fury",
        target_family: P2Bulk03TargetFamily::ConditionalCounterPumpFight,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_31_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_02_bleed_dry",
        target_family: P2Bulk03TargetFamily::StatReductionWithDieExileReplacement,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_02_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_38_dovins_dismissal",
        target_family: P2Bulk03TargetFamily::TuckTappedCreatureOptionalTutor,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_38_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_39_vigor_mortis",
        target_family: P2Bulk03TargetFamily::ReanimateCreatureColorBonusCounter,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_39_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_18_ill_timed_explosion",
        target_family: P2Bulk03TargetFamily::DrawTwoOptionalDiscardScaledWipe,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_18_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_25_homing_lightning",
        target_family: P2Bulk03TargetFamily::DamageTargetAndSameNameCreatures,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_25_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_08_adventure_awaits",
        target_family: P2Bulk03TargetFamily::LookTopNRevealCreatureOrDraw,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_08_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_24_impending_flux",
        target_family: P2Bulk03TargetFamily::HistoryScaledBoardDamage,
        wire_shape: P2Bulk03WireShape::BaseDamageV1,
        version_key: "p2_b2_24_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_06_turn_source_face_down",
        target_family: P2Bulk03TargetFamily::ActivatedTurnPermanentFaceDown,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_06_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_07_unexplained_absence_exile_cloak",
        target_family: P2Bulk03TargetFamily::ForEachPlayerExileNonlandCloak,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_07_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_30_genesis_ch4_villainous_choice",
        target_family: P2Bulk03TargetFamily::SagaChapterVillainousChoice,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_30_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_27_doomsday",
        target_family: P2Bulk03TargetFamily::RebuildLibraryPileExileRestHalveLife,
        wire_shape: P2Bulk03WireShape::ChooseCountV1,
        version_key: "p2_b5_27_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_04_dragons_fire",
        target_family: P2Bulk03TargetFamily::OptionalRevealOrChoosePowerDamage,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_04_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_24_ecstatic_beauty",
        target_family: P2Bulk03TargetFamily::ImpulseExileAndSelfSuspend,
        wire_shape: P2Bulk03WireShape::ImpulseSuspendV1,
        version_key: "p2_b2_24_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_35_thrill_kill_squad_etb",
        target_family: P2Bulk03TargetFamily::PaidEntryCopyWithDiscard,
        wire_shape: P2Bulk03WireShape::BareMarkerV1,
        version_key: "p2_b2_35_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_51_tale_of_momo",
        target_family: P2Bulk03TargetFamily::MultiZoneTypedSubtypeTutor,
        wire_shape: P2Bulk03WireShape::ZoneSubtypeSearchV1,
        version_key: "p2_b5_51_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b4_37_predict",
        target_family: P2Bulk03TargetFamily::NameCardMillConditionalDraw,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b4_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b6_06_goma_fada_vanguard",
        target_family: P2Bulk03TargetFamily::AttackPowerRestrictedCantBlock,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b6_06_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_50_reckless_blaze",
        target_family: P2Bulk03TargetFamily::BoardDamageDelayedDiesMana,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b5_50_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b2_25_sontaran_general_battalion",
        target_family: P2Bulk03TargetFamily::BattalionCombatBonusTrigger,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b2_25_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b3_15_hithlain_rope_search_basic_land",
        target_family: P2Bulk03TargetFamily::ActivatedBasicLandSearchPassControl,
        wire_shape: P2Bulk03WireShape::IndexedOperation,
        version_key: "",
        expected_version: 0,
    },
    P2Bulk03Descriptor {
        op: "p2_b3_15_hithlain_rope_draw",
        target_family: P2Bulk03TargetFamily::ActivatedDrawPassControl,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b3_15_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_37_metamorphose",
        target_family: P2Bulk03TargetFamily::TuckPermanentOptionalHandDrop,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b5_37_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_56_tui_and_la_tapped",
        target_family: P2Bulk03TargetFamily::BecomesTappedDrawTrigger,
        wire_shape: P2Bulk03WireShape::DrawCountV1,
        version_key: "p2_b5_56_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_56_tui_and_la_untapped",
        target_family: P2Bulk03TargetFamily::BecomesUntappedCounterTrigger,
        wire_shape: P2Bulk03WireShape::CounterCountV1,
        version_key: "p2_b5_56_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_19_experimental_overload",
        target_family: P2Bulk03TargetFamily::ScaledTokenRegrowAndSelfExile,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_19_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_52_animal_attendant",
        target_family: P2Bulk03TargetFamily::ActivatedManaWithCounterGrant,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b5_52_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_35_rubblebelt_raiders",
        target_family: P2Bulk03TargetFamily::AttackCountersPerAttacker,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_35_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b5_49_match_the_odds",
        target_family: P2Bulk03TargetFamily::CreateTokenWithScaledCounters,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b5_49_version",
        expected_version: 1,
    },
    P2Bulk03Descriptor {
        op: "p2_b7_08_closing_statement",
        target_family: P2Bulk03TargetFamily::EndStepCostReductionDestroyCounter,
        wire_shape: P2Bulk03WireShape::PlayerMarkerV1,
        version_key: "p2_b7_08_version",
        expected_version: 1,
    },
];

pub fn lookup_p2_bulk_03_descriptor(op: &str) -> Option<&'static P2Bulk03Descriptor> {
    P2_BULK_03_DESCRIPTORS.iter().find(|desc| desc.op == op)
}

// ---------------------------------------------------------------------------
// Typed Strict Specs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03PlayerMarkerSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03BareMarkerSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03ImprintUpkeepSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub minimum_exiled: u32,
    pub optional: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03ReplicateCostSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub mana_cost: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03CounterMarkerSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub counter: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03TimedCopySpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03BaseDamageSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub base_damage: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03ChooseCountSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub choose_count: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03ImpulseSuspendSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub exile_count: u32,
    pub time_counters: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03ZoneSubtypeSearchSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub card_type: String,
    pub subtype: String,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03DrawCountSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub draw_count: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03CounterCountSpec {
    pub op: String,
    pub target_family: P2Bulk03TargetFamily,
    pub version_key: String,
    pub version: u16,
    pub player: String,
    pub counter_count: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2Bulk03IndexedOperationSpec {
    pub effect_index: u32,
    pub operation: String,
    pub target_family: P2Bulk03TargetFamily,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum P2Bulk03Spec {
    PlayerMarker(P2Bulk03PlayerMarkerSpec),
    BareMarker(P2Bulk03BareMarkerSpec),
    ImprintUpkeep(P2Bulk03ImprintUpkeepSpec),
    ReplicateCost(P2Bulk03ReplicateCostSpec),
    CounterMarker(P2Bulk03CounterMarkerSpec),
    TimedCopy(P2Bulk03TimedCopySpec),
    BaseDamage(P2Bulk03BaseDamageSpec),
    ChooseCount(P2Bulk03ChooseCountSpec),
    ImpulseSuspend(P2Bulk03ImpulseSuspendSpec),
    ZoneSubtypeSearch(P2Bulk03ZoneSubtypeSearchSpec),
    DrawCount(P2Bulk03DrawCountSpec),
    CounterCount(P2Bulk03CounterCountSpec),
    IndexedOperation(P2Bulk03IndexedOperationSpec),
}

// ---------------------------------------------------------------------------
// Public Schema-v6 Parsers (no card-name dispatch)
// ---------------------------------------------------------------------------

pub fn parse_p2_bulk_03_spec(schema_version: u16, value: &Value) -> LoweringResult<P2Bulk03Spec> {
    require_schema_v6(schema_version, "w8_bulk_p2_03")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_p2_03 spec must be a JSON object"))?;
    let op = exact_nonempty_str(obj, "op", "w8_bulk_p2_03")?;
    let desc = lookup_p2_bulk_03_descriptor(&op).ok_or_else(|| {
        LoweringError::native(format!("w8_bulk_p2_03 unknown op: {op}"))
    })?;
    let label = desc.op;

    match desc.wire_shape {
        P2Bulk03WireShape::PlayerMarkerV1 => {
            let expected = ["op", desc.version_key, "player"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            Ok(P2Bulk03Spec::PlayerMarker(P2Bulk03PlayerMarkerSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
            }))
        }
        P2Bulk03WireShape::BareMarkerV1 => {
            let expected = ["op", desc.version_key];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            Ok(P2Bulk03Spec::BareMarker(P2Bulk03BareMarkerSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
            }))
        }
        P2Bulk03WireShape::ImprintUpkeepV1 => {
            let expected = ["op", desc.version_key, "minimum_exiled", "optional"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let minimum_exiled = exact_u32(map, "minimum_exiled", label)?;
            let optional = exact_bool(map, "optional", label)?;
            Ok(P2Bulk03Spec::ImprintUpkeep(P2Bulk03ImprintUpkeepSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                minimum_exiled,
                optional,
            }))
        }
        P2Bulk03WireShape::ReplicateCostV1 => {
            let expected = ["op", desc.version_key, "mana_cost"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let mana_cost = exact_nonempty_str(map, "mana_cost", label)?;
            Ok(P2Bulk03Spec::ReplicateCost(P2Bulk03ReplicateCostSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                mana_cost,
            }))
        }
        P2Bulk03WireShape::CounterMarkerV1 => {
            let expected = ["op", desc.version_key, "counter"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let counter = exact_nonempty_str(map, "counter", label)?;
            Ok(P2Bulk03Spec::CounterMarker(P2Bulk03CounterMarkerSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                counter,
            }))
        }
        P2Bulk03WireShape::TimedCopyV1 => {
            let expected = ["op", desc.version_key, "player", "timing"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let timing = exact_nonempty_str(map, "timing", label)?;
            Ok(P2Bulk03Spec::TimedCopy(P2Bulk03TimedCopySpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
                timing,
            }))
        }
        P2Bulk03WireShape::BaseDamageV1 => {
            let expected = ["op", desc.version_key, "base_damage"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let base_damage = exact_u32(map, "base_damage", label)?;
            Ok(P2Bulk03Spec::BaseDamage(P2Bulk03BaseDamageSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                base_damage,
            }))
        }
        P2Bulk03WireShape::ChooseCountV1 => {
            let expected = ["op", desc.version_key, "player", "choose_count"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let choose_count = exact_u32(map, "choose_count", label)?;
            Ok(P2Bulk03Spec::ChooseCount(P2Bulk03ChooseCountSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
                choose_count,
            }))
        }
        P2Bulk03WireShape::ImpulseSuspendV1 => {
            let expected = ["op", desc.version_key, "exile_count", "time_counters"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let exile_count = exact_u32(map, "exile_count", label)?;
            let time_counters = exact_u32(map, "time_counters", label)?;
            Ok(P2Bulk03Spec::ImpulseSuspend(P2Bulk03ImpulseSuspendSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                exile_count,
                time_counters,
            }))
        }
        P2Bulk03WireShape::ZoneSubtypeSearchV1 => {
            let expected = ["op", desc.version_key, "player", "card_type", "subtype", "zones"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let card_type = exact_nonempty_str(map, "card_type", label)?;
            let subtype = exact_nonempty_str(map, "subtype", label)?;
            let zones = exact_nonempty_str_vec(map, "zones", label)?;
            Ok(P2Bulk03Spec::ZoneSubtypeSearch(P2Bulk03ZoneSubtypeSearchSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
                card_type,
                subtype,
                zones,
            }))
        }
        P2Bulk03WireShape::DrawCountV1 => {
            let expected = ["op", desc.version_key, "player", "draw_count"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let draw_count = exact_u32(map, "draw_count", label)?;
            Ok(P2Bulk03Spec::DrawCount(P2Bulk03DrawCountSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
                draw_count,
            }))
        }
        P2Bulk03WireShape::CounterCountV1 => {
            let expected = ["op", desc.version_key, "player", "counter_count"];
            let map = expect_exact_object(value, &expected, label)?;
            let version = exact_expected_u16(map, desc.version_key, desc.expected_version, label)?;
            let player = exact_nonempty_str(map, "player", label)?;
            let counter_count = exact_u32(map, "counter_count", label)?;
            Ok(P2Bulk03Spec::CounterCount(P2Bulk03CounterCountSpec {
                op,
                target_family: desc.target_family,
                version_key: desc.version_key.to_owned(),
                version,
                player,
                counter_count,
            }))
        }
        P2Bulk03WireShape::IndexedOperation => Err(LoweringError::native(format!(
            "{label} uses indexed operation wire shape; call parse_p2_bulk_03_operation"
        ))),
    }
}

pub fn parse_p2_bulk_03_operation(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2Bulk03IndexedOperationSpec> {
    require_schema_v6(schema_version, "w8_bulk_p2_03_operation")?;
    let map = expect_exact_object(value, INDEXED_OPERATION_KEYS, "w8_bulk_p2_03_operation")?;
    let effect_index = exact_u32(map, "effect_index", "w8_bulk_p2_03_operation")?;
    let operation = exact_nonempty_str(map, "operation", "w8_bulk_p2_03_operation")?;
    let desc = lookup_p2_bulk_03_descriptor(&operation).ok_or_else(|| {
        LoweringError::native(format!("w8_bulk_p2_03 unknown operation: {operation}"))
    })?;
    if desc.wire_shape != P2Bulk03WireShape::IndexedOperation {
        return Err(LoweringError::native(format!(
            "{operation} does not use indexed operation wire shape"
        )));
    }
    Ok(P2Bulk03IndexedOperationSpec {
        effect_index,
        operation,
        target_family: desc.target_family,
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (10)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6() {
        let node = json!({
            "op": "p2_b6_30_foray_of_orcs",
            "p2_b6_30_version": 1,
            "player": "$controller"
        });
        assert!(parse_p2_bulk_03_spec(5, &node).is_err());
        let op_node = json!({
            "effect_index": 0,
            "operation": "p2_b3_15_hithlain_rope_search_basic_land"
        });
        assert!(parse_p2_bulk_03_operation(5, &op_node).is_err());
    }

    #[test]
    fn descriptor_table_has_expected_counts_and_unique_ops() {
        assert_eq!(P2_BULK_03_CARD_COUNT, 45);
        assert_eq!(P2_BULK_03_DESCRIPTORS.len(), P2_BULK_03_OP_COUNT);
        let mut seen = std::collections::HashSet::new();
        for desc in P2_BULK_03_DESCRIPTORS {
            assert!(seen.insert(desc.op), "duplicate op {}", desc.op);
            assert_eq!(lookup_p2_bulk_03_descriptor(desc.op), Some(desc));
        }
    }

    #[test]
    fn parses_player_marker_v1() {
        let node = json!({
            "op": "p2_b6_30_foray_of_orcs",
            "p2_b6_30_version": 1,
            "player": "$controller"
        });
        let parsed = parse_p2_bulk_03_spec(6, &node).expect("valid PlayerMarkerV1");
        assert!(matches!(
            parsed,
            P2Bulk03Spec::PlayerMarker(P2Bulk03PlayerMarkerSpec {
                version: 1,
                target_family: P2Bulk03TargetFamily::AmassWithReflexiveDamage,
                ..
            })
        ));
    }

    #[test]
    fn parses_bare_marker_v1() {
        let node = json!({
            "op": "p2_b2_06_turn_source_face_down",
            "p2_b2_06_version": 1
        });
        let parsed = parse_p2_bulk_03_spec(6, &node).expect("valid BareMarkerV1");
        assert!(matches!(
            parsed,
            P2Bulk03Spec::BareMarker(P2Bulk03BareMarkerSpec {
                version: 1,
                target_family: P2Bulk03TargetFamily::ActivatedTurnPermanentFaceDown,
                ..
            })
        ));
    }

    #[test]
    fn parses_imprint_upkeep_and_replicate_cost() {
        let imprint = json!({
            "op": "p2_b2_16_river_songs_diary_upkeep_cast",
            "p2_b2_16_version": 1,
            "minimum_exiled": 4,
            "optional": true
        });
        let parsed_i = parse_p2_bulk_03_spec(6, &imprint).expect("valid ImprintUpkeepV1");
        assert!(matches!(
            parsed_i,
            P2Bulk03Spec::ImprintUpkeep(P2Bulk03ImprintUpkeepSpec {
                minimum_exiled: 4,
                optional: true,
                ..
            })
        ));

        let replicate = json!({
            "op": "p2_b3_10_hatchery_sliver_replicate",
            "p2_b3_10_version": 1,
            "mana_cost": "{1}{G}"
        });
        let parsed_r = parse_p2_bulk_03_spec(6, &replicate).expect("valid ReplicateCostV1");
        assert!(matches!(parsed_r, P2Bulk03Spec::ReplicateCost(_)));
    }

    #[test]
    fn parses_counter_marker_and_timed_copy() {
        let counter = json!({
            "op": "p2_b2_30_flood_of_mars_attack",
            "p2_b2_30_version": 1,
            "counter": "flood"
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &counter).expect("valid CounterMarkerV1"),
            P2Bulk03Spec::CounterMarker(_)
        ));

        let timed = json!({
            "op": "p2_b3_06_zygon_infiltrator_body_print",
            "p2_b3_06_version": 1,
            "player": "$controller",
            "timing": "sorcery"
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &timed).expect("valid TimedCopyV1"),
            P2Bulk03Spec::TimedCopy(_)
        ));
    }

    #[test]
    fn parses_base_damage_and_choose_count() {
        let dmg = json!({
            "op": "p2_b2_24_impending_flux",
            "p2_b2_24_version": 1,
            "base_damage": 1
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &dmg).expect("valid BaseDamageV1"),
            P2Bulk03Spec::BaseDamage(P2Bulk03BaseDamageSpec { base_damage: 1, .. })
        ));

        let choose = json!({
            "op": "p2_b5_27_doomsday",
            "p2_b5_27_version": 1,
            "player": "$controller",
            "choose_count": 5
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &choose).expect("valid ChooseCountV1"),
            P2Bulk03Spec::ChooseCount(P2Bulk03ChooseCountSpec { choose_count: 5, .. })
        ));
    }

    #[test]
    fn parses_impulse_suspend_and_zone_subtype_search() {
        let impulse = json!({
            "op": "p2_b2_24_ecstatic_beauty",
            "p2_b2_24_version": 1,
            "exile_count": 3,
            "time_counters": 4
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &impulse).expect("valid ImpulseSuspendV1"),
            P2Bulk03Spec::ImpulseSuspend(P2Bulk03ImpulseSuspendSpec {
                exile_count: 3,
                time_counters: 4,
                ..
            })
        ));

        let search = json!({
            "op": "p2_b5_51_tale_of_momo",
            "p2_b5_51_version": 1,
            "player": "$controller",
            "card_type": "creature",
            "subtype": "ally",
            "zones": ["library", "graveyard"]
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &search).expect("valid ZoneSubtypeSearchV1"),
            P2Bulk03Spec::ZoneSubtypeSearch(_)
        ));
    }

    #[test]
    fn parses_draw_counter_counts_and_indexed_operation() {
        let draw = json!({
            "op": "p2_b5_56_tui_and_la_tapped",
            "p2_b5_56_version": 1,
            "player": "$controller",
            "draw_count": 1
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &draw).expect("valid DrawCountV1"),
            P2Bulk03Spec::DrawCount(P2Bulk03DrawCountSpec { draw_count: 1, .. })
        ));

        let cnt = json!({
            "op": "p2_b5_56_tui_and_la_untapped",
            "p2_b5_56_version": 1,
            "player": "$controller",
            "counter_count": 1
        });
        assert!(matches!(
            parse_p2_bulk_03_spec(6, &cnt).expect("valid CounterCountV1"),
            P2Bulk03Spec::CounterCount(P2Bulk03CounterCountSpec { counter_count: 1, .. })
        ));

        let op_node = json!({
            "effect_index": 0,
            "operation": "p2_b3_15_hithlain_rope_search_basic_land"
        });
        let op_spec = parse_p2_bulk_03_operation(6, &op_node).expect("valid IndexedOperation");
        assert_eq!(op_spec.effect_index, 0);
        assert_eq!(
            op_spec.target_family,
            P2Bulk03TargetFamily::ActivatedBasicLandSearchPassControl
        );
    }

    #[test]
    fn rejects_unknown_keys_and_wrong_version_and_strict_serde() {
        let extra = json!({
            "op": "p2_b6_30_foray_of_orcs",
            "p2_b6_30_version": 1,
            "player": "$controller",
            "extra": true
        });
        assert!(parse_p2_bulk_03_spec(6, &extra).is_err());

        let bad_ver = json!({
            "op": "p2_b6_30_foray_of_orcs",
            "p2_b6_30_version": 2,
            "player": "$controller"
        });
        assert!(parse_p2_bulk_03_spec(6, &bad_ver).is_err());

        let bad_serde = json!({
            "op": "p2_b6_30_foray_of_orcs",
            "target_family": "amass_with_reflexive_damage",
            "version_key": "p2_b6_30_version",
            "version": 1,
            "player": "$controller",
            "unexpected": 42
        });
        assert!(serde_json::from_value::<P2Bulk03PlayerMarkerSpec>(bad_serde).is_err());
    }
}
