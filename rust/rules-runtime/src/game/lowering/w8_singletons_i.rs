//! W8_HOOKLIST:
//! Additive Wave 8R zero-compile submodule covering 15 `1`-card (`singleton`)
//! `blocked_native` opcode families mined from
//! `np_project_v6_wave7_final/results.jsonl` (excluding `p2_` prefixes and any
//! opcode/marker already covered in existing `w8_*.rs` modules or
//! `w8_singletons_a..g.rs`, sorted descending by `oracle_id`), joined against
//! `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8r_10_singletons_i.json`).
//!
//! Covered singleton families (15 total blocked_native findings across 15 unique cards):
//! 1. `choose_countered_death_land` (Dread Tiller) -> `ChooseCounteredDeathLandSpec`
//! 2. `foul_tongue_invocation_dragon_reveal_edict` (Foul-Tongue Invocation) -> `FoulTongueInvocationDragonRevealEdictSpec`
//! 3. `grant_additional_planeswalker_loyalty_use` (The Chain Veil) -> `GrantAdditionalPlaneswalkerLoyaltyUseSpec`
//! 4. `roll_d4_treasures_and_pass_control_right` (Bucknard's Everfull Purse) -> `RollD4TreasuresAndPassControlRightSpec`
//! 5. `proliferate_for_controlled_nontoken_arrivals` (Tromell, Seymour's Butler) -> `ProliferateForControlledNontokenArrivalsSpec`
//! 6. `morgue_burst_regrow_creature_deal_power_damage` (Morgue Burst) -> `MorgueBurstRegrowCreatureDealPowerDamageSpec`
//! 7. `schedule_turn_opponent_graveyard_life_loss` (Duskmantle Guildmage) -> `ScheduleTurnOpponentGraveyardLifeLossSpec`
//! 8. `choose_linked_mana_imprint` (Chrome Mox) -> `ChooseLinkedManaImprintSpec`
//! 9. `chandras_fury_damage_and_sweep` (Chandra's Fury) -> `ChandrasFuryDamageAndSweepSpec`
//! 10. `skirk_drill_sergeant_goblin_death_flip` (Skirk Drill Sergeant) -> `SkirkDrillSergeantGoblinDeathFlipSpec`
//! 11. `etb_damage_and_tap_matching_permanents` (Thundermaw Hellkite) -> `EtbDamageAndTapMatchingPermanentsSpec`
//! 12. `sacrificed_source_counter_equipment_inheritance` (Zack Fair) -> `SacrificedSourceCounterEquipmentInheritanceSpec`
//! 13. `order_target_library_then_offer_shuffle` (Portent) -> `OrderTargetLibraryThenOfferShuffleSpec`
//! 14. `grant_opponent_block_control_this_turn` (Brutal Hordechief) -> `GrantOpponentBlockControlThisTurnSpec`
//! 15. `enshrouding_mist_pump_shield` (Enshrouding Mist) -> `EnshroudingMistPumpShieldSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_i;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - `"choose_countered_death_land"` => `super::w8_singletons_i::parse_choose_countered_death_land_spec(ctx.schema_version, node)`
//!      - `"foul_tongue_invocation_dragon_reveal_edict"` => `super::w8_singletons_i::parse_foul_tongue_invocation_dragon_reveal_edict_spec(ctx.schema_version, node)`
//!      - `"grant_additional_planeswalker_loyalty_use"` => `super::w8_singletons_i::parse_grant_additional_planeswalker_loyalty_use_spec(ctx.schema_version, node)`
//!      - `"roll_d4_treasures_and_pass_control_right"` => `super::w8_singletons_i::parse_roll_d4_treasures_and_pass_control_right_spec(ctx.schema_version, node)`
//!      - `"proliferate_for_controlled_nontoken_arrivals"` => `super::w8_singletons_i::parse_proliferate_for_controlled_nontoken_arrivals_spec(ctx.schema_version, node)`
//!      - `"morgue_burst_regrow_creature_deal_power_damage"` => `super::w8_singletons_i::parse_morgue_burst_regrow_creature_deal_power_damage_spec(ctx.schema_version, node)`
//!      - `"schedule_turn_opponent_graveyard_life_loss"` => `super::w8_singletons_i::parse_schedule_turn_opponent_graveyard_life_loss_spec(ctx.schema_version, node)`
//!      - `"choose_linked_mana_imprint"` => `super::w8_singletons_i::parse_choose_linked_mana_imprint_spec(ctx.schema_version, node)`
//!      - `"chandras_fury_damage_and_sweep"` => `super::w8_singletons_i::parse_chandras_fury_damage_and_sweep_spec(ctx.schema_version, node)`
//!      - `"skirk_drill_sergeant_goblin_death_flip"` => `super::w8_singletons_i::parse_skirk_drill_sergeant_goblin_death_flip_spec(ctx.schema_version, node)`
//!      - `"etb_damage_and_tap_matching_permanents"` => `super::w8_singletons_i::parse_etb_damage_and_tap_matching_permanents_spec(ctx.schema_version, node)`
//!      - `"sacrificed_source_counter_equipment_inheritance"` => `super::w8_singletons_i::parse_sacrificed_source_counter_equipment_inheritance_spec(ctx.schema_version, node)`
//!      - `"order_target_library_then_offer_shuffle"` => `super::w8_singletons_i::parse_order_target_library_then_offer_shuffle_spec(ctx.schema_version, node)`
//!      - `"grant_opponent_block_control_this_turn"` => `super::w8_singletons_i::parse_grant_opponent_block_control_this_turn_spec(ctx.schema_version, node)`
//!      - `"enshrouding_mist_pump_shield"` => `super::w8_singletons_i::parse_enshrouding_mist_pump_shield_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_I_SCHEMA_VERSION: u16 = 6;

const CHOOSE_COUNTERED_DEATH_LAND_KEYS: &[&str] = &["op", "player", "schema_version"];

const FOUL_TONGUE_INVOCATION_DRAGON_REVEAL_EDICT_KEYS: &[&str] = &["op", "player", "version"];

const GRANT_ADDITIONAL_PW_LOYALTY_USE_KEYS: &[&str] = &["op", "player", "schema_version"];

const ROLL_D4_TREASURES_AND_PASS_CONTROL_RIGHT_KEYS: &[&str] = &["op", "source"];

const PROLIFERATE_FOR_CONTROLLED_NONTOKEN_ARRIVALS_KEYS: &[&str] = &["op", "player"];

const MORGUE_BURST_REGROW_CREATURE_DEAL_POWER_DAMAGE_KEYS: &[&str] = &["op", "player", "version"];

const SCHEDULE_TURN_OPP_GRAVEYARD_LIFE_LOSS_KEYS: &[&str] = &["op"];

const CHOOSE_LINKED_MANA_IMPRINT_KEYS: &[&str] =
    &["linked_hand_mana_pair", "op", "player", "schema_version"];

const CHANDRAS_FURY_DAMAGE_AND_SWEEP_KEYS: &[&str] = &["op", "player"];

const SKIRK_DRILL_SERGEANT_GOBLIN_DEATH_FLIP_KEYS: &[&str] = &["op", "player", "version"];

const ETB_DAMAGE_AND_TAP_MATCHING_PERMANENTS_KEYS: &[&str] = &[
    "etb_damage_and_tap_matching",
    "etb_damage_and_tap_matching_version",
    "op",
];
const ETB_DAMAGE_AND_TAP_MATCHING_INNER_KEYS: &[&str] = &[
    "amount",
    "controller",
    "excluded_keywords",
    "permanent_type",
    "required_keywords",
    "scope",
    "tap_matched",
];

const SACRIFICED_SOURCE_COUNTER_EQUIPMENT_INHERITANCE_KEYS: &[&str] =
    &["card", "facts", "op", "schema_version", "source"];

const ORDER_TARGET_LIBRARY_THEN_OFFER_SHUFFLE_KEYS: &[&str] =
    &["op", "player", "schema_version", "target"];

const GRANT_OPPONENT_BLOCK_CONTROL_THIS_TURN_KEYS: &[&str] = &["op", "player", "schema_version"];

const ENSHROUDING_MIST_PUMP_SHIELD_KEYS: &[&str] = &["op", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_I_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_I_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_op(map: &Map<String, Value>, expected_op: &str, label: &str) -> LoweringResult<String> {
    let op = exact_nonempty_str(map, "op", label)?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}.op must be {expected_op:?}, got {op:?}"
        )));
    }
    Ok(op)
}

fn exact_positive_u64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u64> {
    let n = map.get(key).and_then(Value::as_u64).ok_or_else(|| {
        LoweringError::native(format!("{label}.{key} must be an unsigned integer"))
    })?;
    if n == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be >= 1"
        )));
    }
    Ok(n)
}

fn exact_eq_u64(
    map: &Map<String, Value>,
    key: &str,
    expected: u64,
    label: &str,
) -> LoweringResult<u64> {
    let n = exact_positive_u64(map, key, label)?;
    if n != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {n}"
        )));
    }
    Ok(n)
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a JSON array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key} entries must be strings"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key} entries must be non-empty"
            )));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 1. choose_countered_death_land
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCounteredDeathLandSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_choose_countered_death_land_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCounteredDeathLandSpec> {
    const LABEL: &str = "choose_countered_death_land";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_COUNTERED_DEATH_LAND_KEYS, LABEL)?;
    Ok(ChooseCounteredDeathLandSpec {
        op: exact_op(map, "choose_countered_death_land", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 2. foul_tongue_invocation_dragon_reveal_edict
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FoulTongueInvocationDragonRevealEdictSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_foul_tongue_invocation_dragon_reveal_edict_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FoulTongueInvocationDragonRevealEdictSpec> {
    const LABEL: &str = "foul_tongue_invocation_dragon_reveal_edict";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(
        value,
        FOUL_TONGUE_INVOCATION_DRAGON_REVEAL_EDICT_KEYS,
        LABEL,
    )?;
    Ok(FoulTongueInvocationDragonRevealEdictSpec {
        op: exact_op(map, "foul_tongue_invocation_dragon_reveal_edict", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        version: exact_eq_u64(map, "version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 3. grant_additional_planeswalker_loyalty_use
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAdditionalPlaneswalkerLoyaltyUseSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_grant_additional_planeswalker_loyalty_use_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantAdditionalPlaneswalkerLoyaltyUseSpec> {
    const LABEL: &str = "grant_additional_planeswalker_loyalty_use";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_ADDITIONAL_PW_LOYALTY_USE_KEYS, LABEL)?;
    Ok(GrantAdditionalPlaneswalkerLoyaltyUseSpec {
        op: exact_op(map, "grant_additional_planeswalker_loyalty_use", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 4. roll_d4_treasures_and_pass_control_right
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RollD4TreasuresAndPassControlRightSpec {
    pub op: String,
    pub source: String,
}

pub fn parse_roll_d4_treasures_and_pass_control_right_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RollD4TreasuresAndPassControlRightSpec> {
    const LABEL: &str = "roll_d4_treasures_and_pass_control_right";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ROLL_D4_TREASURES_AND_PASS_CONTROL_RIGHT_KEYS, LABEL)?;
    Ok(RollD4TreasuresAndPassControlRightSpec {
        op: exact_op(map, "roll_d4_treasures_and_pass_control_right", LABEL)?,
        source: exact_nonempty_str(map, "source", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 5. proliferate_for_controlled_nontoken_arrivals
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateForControlledNontokenArrivalsSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_proliferate_for_controlled_nontoken_arrivals_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ProliferateForControlledNontokenArrivalsSpec> {
    const LABEL: &str = "proliferate_for_controlled_nontoken_arrivals";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(
        value,
        PROLIFERATE_FOR_CONTROLLED_NONTOKEN_ARRIVALS_KEYS,
        LABEL,
    )?;
    Ok(ProliferateForControlledNontokenArrivalsSpec {
        op: exact_op(map, "proliferate_for_controlled_nontoken_arrivals", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 6. morgue_burst_regrow_creature_deal_power_damage
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorgueBurstRegrowCreatureDealPowerDamageSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_morgue_burst_regrow_creature_deal_power_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MorgueBurstRegrowCreatureDealPowerDamageSpec> {
    const LABEL: &str = "morgue_burst_regrow_creature_deal_power_damage";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(
        value,
        MORGUE_BURST_REGROW_CREATURE_DEAL_POWER_DAMAGE_KEYS,
        LABEL,
    )?;
    Ok(MorgueBurstRegrowCreatureDealPowerDamageSpec {
        op: exact_op(map, "morgue_burst_regrow_creature_deal_power_damage", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        version: exact_eq_u64(map, "version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 7. schedule_turn_opponent_graveyard_life_loss
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnOpponentGraveyardLifeLossSpec {
    pub op: String,
}

pub fn parse_schedule_turn_opponent_graveyard_life_loss_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleTurnOpponentGraveyardLifeLossSpec> {
    const LABEL: &str = "schedule_turn_opponent_graveyard_life_loss";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, SCHEDULE_TURN_OPP_GRAVEYARD_LIFE_LOSS_KEYS, LABEL)?;
    Ok(ScheduleTurnOpponentGraveyardLifeLossSpec {
        op: exact_op(map, "schedule_turn_opponent_graveyard_life_loss", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 8. choose_linked_mana_imprint
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedManaImprintSpec {
    pub linked_hand_mana_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_choose_linked_mana_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedManaImprintSpec> {
    const LABEL: &str = "choose_linked_mana_imprint";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_LINKED_MANA_IMPRINT_KEYS, LABEL)?;
    let linked_hand_mana_pair = exact_nonempty_str(map, "linked_hand_mana_pair", LABEL)?;
    if !linked_hand_mana_pair.starts_with("ability-exile:") {
        return Err(LoweringError::native(format!(
            "{LABEL}.linked_hand_mana_pair must start with 'ability-exile:', got {linked_hand_mana_pair:?}"
        )));
    }
    Ok(ChooseLinkedManaImprintSpec {
        linked_hand_mana_pair,
        op: exact_op(map, "choose_linked_mana_imprint", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 9. chandras_fury_damage_and_sweep
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChandrasFuryDamageAndSweepSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_chandras_fury_damage_and_sweep_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChandrasFuryDamageAndSweepSpec> {
    const LABEL: &str = "chandras_fury_damage_and_sweep";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHANDRAS_FURY_DAMAGE_AND_SWEEP_KEYS, LABEL)?;
    Ok(ChandrasFuryDamageAndSweepSpec {
        op: exact_op(map, "chandras_fury_damage_and_sweep", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 10. skirk_drill_sergeant_goblin_death_flip
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SkirkDrillSergeantGoblinDeathFlipSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_skirk_drill_sergeant_goblin_death_flip_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SkirkDrillSergeantGoblinDeathFlipSpec> {
    const LABEL: &str = "skirk_drill_sergeant_goblin_death_flip";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, SKIRK_DRILL_SERGEANT_GOBLIN_DEATH_FLIP_KEYS, LABEL)?;
    Ok(SkirkDrillSergeantGoblinDeathFlipSpec {
        op: exact_op(map, "skirk_drill_sergeant_goblin_death_flip", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        version: exact_eq_u64(map, "version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 11. etb_damage_and_tap_matching_permanents
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbDamageAndTapMatchingInnerSpec {
    pub amount: u64,
    pub controller: String,
    pub excluded_keywords: Vec<String>,
    pub permanent_type: String,
    pub required_keywords: Vec<String>,
    pub scope: String,
    pub tap_matched: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbDamageAndTapMatchingPermanentsSpec {
    pub etb_damage_and_tap_matching: EtbDamageAndTapMatchingInnerSpec,
    pub etb_damage_and_tap_matching_version: u64,
    pub op: String,
}

pub fn parse_etb_damage_and_tap_matching_permanents_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbDamageAndTapMatchingPermanentsSpec> {
    const LABEL: &str = "etb_damage_and_tap_matching_permanents";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ETB_DAMAGE_AND_TAP_MATCHING_PERMANENTS_KEYS, LABEL)?;
    let inner_val = map.get("etb_damage_and_tap_matching").ok_or_else(|| {
        LoweringError::native(format!(
            "{LABEL}.etb_damage_and_tap_matching is required"
        ))
    })?;
    let inner_map = expect_exact_object(
        inner_val,
        ETB_DAMAGE_AND_TAP_MATCHING_INNER_KEYS,
        "etb_damage_and_tap_matching_permanents.etb_damage_and_tap_matching",
    )?;
    let inner = EtbDamageAndTapMatchingInnerSpec {
        amount: exact_positive_u64(inner_map, "amount", LABEL)?,
        controller: exact_nonempty_str(inner_map, "controller", LABEL)?,
        excluded_keywords: exact_str_list(inner_map, "excluded_keywords", LABEL)?,
        permanent_type: exact_nonempty_str(inner_map, "permanent_type", LABEL)?,
        required_keywords: exact_str_list(inner_map, "required_keywords", LABEL)?,
        scope: exact_nonempty_str(inner_map, "scope", LABEL)?,
        tap_matched: exact_bool(inner_map, "tap_matched", LABEL)?,
    };
    Ok(EtbDamageAndTapMatchingPermanentsSpec {
        etb_damage_and_tap_matching: inner,
        etb_damage_and_tap_matching_version: exact_eq_u64(
            map,
            "etb_damage_and_tap_matching_version",
            1,
            LABEL,
        )?,
        op: exact_op(map, "etb_damage_and_tap_matching_permanents", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 12. sacrificed_source_counter_equipment_inheritance
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificedSourceCounterEquipmentInheritanceSpec {
    pub card: String,
    pub facts: String,
    pub op: String,
    pub schema_version: u64,
    pub source: String,
}

pub fn parse_sacrificed_source_counter_equipment_inheritance_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SacrificedSourceCounterEquipmentInheritanceSpec> {
    const LABEL: &str = "sacrificed_source_counter_equipment_inheritance";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(
        value,
        SACRIFICED_SOURCE_COUNTER_EQUIPMENT_INHERITANCE_KEYS,
        LABEL,
    )?;
    Ok(SacrificedSourceCounterEquipmentInheritanceSpec {
        card: exact_nonempty_str(map, "card", LABEL)?,
        facts: exact_nonempty_str(map, "facts", LABEL)?,
        op: exact_op(map, "sacrificed_source_counter_equipment_inheritance", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 1, LABEL)?,
        source: exact_nonempty_str(map, "source", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 13. order_target_library_then_offer_shuffle
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrderTargetLibraryThenOfferShuffleSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub target: String,
}

pub fn parse_order_target_library_then_offer_shuffle_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OrderTargetLibraryThenOfferShuffleSpec> {
    const LABEL: &str = "order_target_library_then_offer_shuffle";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ORDER_TARGET_LIBRARY_THEN_OFFER_SHUFFLE_KEYS, LABEL)?;
    Ok(OrderTargetLibraryThenOfferShuffleSpec {
        op: exact_op(map, "order_target_library_then_offer_shuffle", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 2, LABEL)?,
        target: exact_nonempty_str(map, "target", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 14. grant_opponent_block_control_this_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantOpponentBlockControlThisTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_grant_opponent_block_control_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantOpponentBlockControlThisTurnSpec> {
    const LABEL: &str = "grant_opponent_block_control_this_turn";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_OPPONENT_BLOCK_CONTROL_THIS_TURN_KEYS, LABEL)?;
    Ok(GrantOpponentBlockControlThisTurnSpec {
        op: exact_op(map, "grant_opponent_block_control_this_turn", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_eq_u64(map, "schema_version", 1, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 15. enshrouding_mist_pump_shield
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnshroudingMistPumpShieldSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_enshrouding_mist_pump_shield_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EnshroudingMistPumpShieldSpec> {
    const LABEL: &str = "enshrouding_mist_pump_shield";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ENSHROUDING_MIST_PUMP_SHIELD_KEYS, LABEL)?;
    Ok(EnshroudingMistPumpShieldSpec {
        op: exact_op(map, "enshrouding_mist_pump_shield", LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_fields() {
        let valid_dread = json!({
            "op": "choose_countered_death_land",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_countered_death_land_spec(5, &valid_dread).is_err());

        let extra_key = json!({
            "op": "choose_countered_death_land",
            "player": "$controller",
            "schema_version": 1,
            "extra": true
        });
        assert!(parse_choose_countered_death_land_spec(6, &extra_key).is_err());
        assert!(serde_json::from_value::<ChooseCounteredDeathLandSpec>(extra_key).is_err());

        let bad_imprint = json!({
            "linked_hand_mana_pair": "wrong-prefix:123",
            "op": "choose_linked_mana_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_linked_mana_imprint_spec(6, &bad_imprint).is_err());
    }

    #[test]
    fn parses_death_land_edict_loyalty_and_d4_purse() {
        let dread = json!({
            "op": "choose_countered_death_land",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_countered_death_land_spec(6, &dread)
                .expect("dread ok")
                .player,
            "$controller"
        );

        let edict = json!({
            "op": "foul_tongue_invocation_dragon_reveal_edict",
            "player": "$controller",
            "version": 1
        });
        assert_eq!(
            parse_foul_tongue_invocation_dragon_reveal_edict_spec(6, &edict)
                .expect("edict ok")
                .version,
            1
        );

        let veil = json!({
            "op": "grant_additional_planeswalker_loyalty_use",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_grant_additional_planeswalker_loyalty_use_spec(6, &veil).is_ok());

        let purse = json!({
            "op": "roll_d4_treasures_and_pass_control_right",
            "source": "$source"
        });
        assert_eq!(
            parse_roll_d4_treasures_and_pass_control_right_spec(6, &purse)
                .expect("purse ok")
                .source,
            "$source"
        );
    }

    #[test]
    fn parses_proliferate_morgue_burst_guildmage_and_imprint() {
        let prolif = json!({
            "op": "proliferate_for_controlled_nontoken_arrivals",
            "player": "$controller"
        });
        assert!(parse_proliferate_for_controlled_nontoken_arrivals_spec(6, &prolif).is_ok());

        let morgue = json!({
            "op": "morgue_burst_regrow_creature_deal_power_damage",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_morgue_burst_regrow_creature_deal_power_damage_spec(6, &morgue).is_ok());

        let guildmage = json!({
            "op": "schedule_turn_opponent_graveyard_life_loss"
        });
        assert!(parse_schedule_turn_opponent_graveyard_life_loss_spec(6, &guildmage).is_ok());

        let imprint = json!({
            "linked_hand_mana_pair": "ability-exile:b6509dd18514be3572322390",
            "op": "choose_linked_mana_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_linked_mana_imprint_spec(6, &imprint)
                .expect("imprint ok")
                .linked_hand_mana_pair,
            "ability-exile:b6509dd18514be3572322390"
        );
    }

    #[test]
    fn parses_chandras_fury_drill_sergeant_and_etb_tap_damage() {
        let fury = json!({
            "op": "chandras_fury_damage_and_sweep",
            "player": "$controller"
        });
        assert!(parse_chandras_fury_damage_and_sweep_spec(6, &fury).is_ok());

        let drill = json!({
            "op": "skirk_drill_sergeant_goblin_death_flip",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &drill).is_ok());

        let hellkite = json!({
            "etb_damage_and_tap_matching": {
                "amount": 1,
                "controller": "$controller",
                "excluded_keywords": [],
                "permanent_type": "creature",
                "required_keywords": ["flying"],
                "scope": "opponents_control",
                "tap_matched": true
            },
            "etb_damage_and_tap_matching_version": 1,
            "op": "etb_damage_and_tap_matching_permanents"
        });
        let parsed = parse_etb_damage_and_tap_matching_permanents_spec(6, &hellkite)
            .expect("hellkite ok");
        assert_eq!(parsed.etb_damage_and_tap_matching.amount, 1);
        assert_eq!(
            parsed.etb_damage_and_tap_matching.required_keywords,
            vec!["flying"]
        );
        assert!(parsed.etb_damage_and_tap_matching.tap_matched);
    }

    #[test]
    fn parses_inheritance_portent_block_control_and_mist() {
        let inherit = json!({
            "card": "$target.0",
            "facts": "$context.sacrificed_source_counter_equipment_v1",
            "op": "sacrificed_source_counter_equipment_inheritance",
            "schema_version": 1,
            "source": "$source"
        });
        assert_eq!(
            parse_sacrificed_source_counter_equipment_inheritance_spec(6, &inherit)
                .expect("inherit ok")
                .facts,
            "$context.sacrificed_source_counter_equipment_v1"
        );

        let portent = json!({
            "op": "order_target_library_then_offer_shuffle",
            "player": "$controller",
            "schema_version": 2,
            "target": "$target.0"
        });
        assert_eq!(
            parse_order_target_library_then_offer_shuffle_spec(6, &portent)
                .expect("portent ok")
                .schema_version,
            2
        );

        let horde = json!({
            "op": "grant_opponent_block_control_this_turn",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_grant_opponent_block_control_this_turn_spec(6, &horde).is_ok());

        let mist = json!({
            "op": "enshrouding_mist_pump_shield",
            "player": "$controller"
        });
        assert!(parse_enshrouding_mist_pump_shield_spec(6, &mist).is_ok());
    }
}
