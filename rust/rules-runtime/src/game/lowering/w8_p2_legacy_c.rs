//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile submodule covering 40 distinct uncovered
//! `p2_b[0-9]_` legacy custom-op `blocked_native` opcode families sorted by
//! `oracle_id` descending, mined from `np_project_v6_wave7_final/results.jsonl`
//! (skipping any opcode already covered in sibling `w8_*.rs` modules) and
//! joined against `corpus_enriched_jsonl` (40/40 opcode nodes matched;
//! see `w8_reports/w8s_11_p2_legacy_c.json`).
//!
//! Covered opcode families (40 distinct `p2_b[0-9]_` legacy custom ops):
//!  1. `p2_b2_40_strax_grenades` [player_scoped_legacy_effect] -> `P2B240StraxGrenadesSpec`
//!  2. `p2_b3_27_explosion_of_riches` [player_scoped_legacy_effect] -> `P2B327ExplosionOfRichesSpec`
//!  3. `p2_b2_45_prisoners_dilemma_secret_choice` [secret_choice_multi_damage] -> `P2B245PrisonersDilemmaSecretChoiceSpec`
//!  4. `p2_b3_30_muzzio_look_x` [player_scoped_legacy_effect] -> `P2B330MuzzioLookXSpec`
//!  5. `p2_b2_47_ashcloud_phoenix_return_face_down` [legacy_source_effect] -> `P2B247AshcloudPhoenixReturnFaceDownSpec`
//!  6. `p2_b6_07_pyrophobia` [player_scoped_legacy_effect] -> `P2B607PyrophobiaSpec`
//!  7. `p2_b2_02_med_kit_activate` [legacy_source_effect] -> `P2B202MedKitActivateSpec`
//!  8. `p2_b1_13_dusk_legion_sergeant_grant_persist` [keyword_grant_action] -> `P2B113DuskLegionSergeantGrantPersistSpec`
//!  9. `p2_b3_50_sizzling_soloist` [player_scoped_legacy_effect] -> `P2B350SizzlingSoloistSpec`
//! 10. `p2_b5_13_vow_to_erebor` [player_scoped_legacy_effect] -> `P2B513VowToEreborSpec`
//! 11. `p2_b5_24_thwip` [player_scoped_legacy_effect] -> `P2B524ThwipSpec`
//! 12. `p2_b1_14_prydwen_knight_token` [token_creation_with_characteristics] -> `P2B114PrydwenKnightTokenSpec`
//! 13. `p2_b7_31_pack_mastiff` [player_scoped_legacy_effect] -> `P2B731PackMastiffSpec`
//! 14. `p2_b2_10_blink_shuffle_investigate` [legacy_source_effect] -> `P2B210BlinkShuffleInvestigateSpec`
//! 15. `p2_b2_10_blink_alien_angel_token` [named_token_creation] -> `P2B210BlinkAlienAngelTokenSpec`
//! 16. `p2_b6_52_moonlight_hunt` [player_scoped_legacy_effect] -> `P2B652MoonlightHuntSpec`
//! 17. `p2_b5_39_leos_guidance` [player_scoped_legacy_effect] -> `P2B539LeosGuidanceSpec`
//! 18. `p2_b2_12_death_in_heaven_reanimate_cybermen` [legacy_source_effect] -> `P2B212DeathInHeavenReanimateCybermenSpec`
//! 19. `p2_b1_25_perception_bobblehead_look_cast` [mana_value_bounded_look_cast] -> `P2B125PerceptionBobbleheadLookCastSpec`
//! 20. `p2_b5_48_earth_rumble` [earthbend_action] -> `P2B548EarthRumbleSpec`
//! 21. `p2_b2_17_curse_of_fenric_ch2` [legacy_source_effect] -> `P2B217CurseOfFenricCh2Spec`
//! 22. `p2_b2_17_curse_of_fenric_ch1` [legacy_source_effect] -> `P2B217CurseOfFenricCh1Spec`
//! 23. `p2_b2_04_innocuous_researcher_parley` [legacy_source_effect] -> `P2B204InnocuousResearcherParleySpec`
//! 24. `p2_b2_04_innocuous_researcher_end_step` [optional_step_action] -> `P2B204InnocuousResearcherEndStepSpec`
//! 25. `p2_b3_18_trap_the_trespassers` [player_scoped_legacy_effect] -> `P2B318TrapTheTrespassersSpec`
//! 26. `p2_b7_31_wakeroot_elemental` [player_scoped_legacy_effect] -> `P2B731WakerootElementalSpec`
//! 27. `p2_b7_05_aether_gust` [player_scoped_legacy_effect] -> `P2B705AetherGustSpec`
//! 28. `p2_b5_17_scout_the_city_choose_one` [modal_choice] -> `P2B517ScoutTheCityChooseOneSpec`
//! 29. `p2_b7_30_growth_cycle` [player_scoped_legacy_effect] -> `P2B730GrowthCycleSpec`
//! 30. `p2_b5_02_all_hallows_eve_exile` [player_scoped_legacy_effect] -> `P2B502AllHallowsEveExileSpec`
//! 31. `p2_b2_15_rassilon_upkeep` [counted_life_loss_action] -> `P2B215RassilonUpkeepSpec`
//! 32. `p2_b6_33_ugluk_dies` [player_scoped_legacy_effect] -> `P2B633UglukDiesSpec`
//! 33. `p2_b5_44_razor_rings` [player_scoped_damage] -> `P2B544RazorRingsSpec`
//! 34. `p2_b5_22_panther_pounce` [player_scoped_legacy_effect] -> `P2B522PantherPounceSpec`
//! 35. `p2_b7_23_riddle_of_lightning` [scry_and_reveal_action] -> `P2B723RiddleOfLightningSpec`
//! 36. `p2_b5_35_wisecrack` [player_scoped_legacy_effect] -> `P2B535WisecrackSpec`
//! 37. `p2_b6_23_misthioss_fury` [player_scoped_legacy_effect] -> `P2B623MisthiossFurySpec`
//! 38. `p2_b6_40_tandem_takedown` [player_scoped_legacy_effect] -> `P2B640TandemTakedownSpec`
//! 39. `p2_b3_07_gylwain_etb_role` [legacy_source_effect] -> `P2B307GylwainEtbRoleSpec`
//! 40. `p2_b2_18_master_formed_anew_body_thief` [optional_counter_state_action] -> `P2B218MasterFormedAnewBodyThiefSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_p2_legacy_c;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - Match any of the 40 `p2_b[0-9]_*` opcodes via:
//!        `super::w8_p2_legacy_c::parse_p2_legacy_c_spec(ctx.schema_version, node)`
//!      - Or call the per-opcode `parse_<op>_spec(ctx.schema_version, node)` helper directly.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_P2_LEGACY_C_SCHEMA_VERSION: u16 = 6;

const TOKEN_CHARACTERISTICS_KEYS: &[&str] = &[
    "colors",
    "keywords",
    "power",
    "toughness",
    "type_line",
];

const P2_B2_40_STRAX_GRENADES_KEYS: &[&str] = &["op", "p2_b2_39_version", "player"];
const P2_B3_27_EXPLOSION_OF_RICHES_KEYS: &[&str] = &["op", "p2_b3_27_version", "player"];
const P2_B2_45_PRISONERS_DILEMMA_SECRET_CHOICE_KEYS: &[&str] = &["all_silence_damage", "all_snitch_damage", "mixed_silence_damage", "op", "p2_b2_45_version", "player"];
const P2_B3_30_MUZZIO_LOOK_X_KEYS: &[&str] = &["op", "p2_b3_30_version", "player"];
const P2_B2_47_ASHCLOUD_PHOENIX_RETURN_FACE_DOWN_KEYS: &[&str] = &["op", "p2_b2_47_version"];
const P2_B6_07_PYROPHOBIA_KEYS: &[&str] = &["op", "p2_b6_07_version", "player"];
const P2_B2_02_MED_KIT_ACTIVATE_KEYS: &[&str] = &["op", "p2_b2_02_version"];
const P2_B1_13_DUSK_LEGION_SERGEANT_GRANT_PERSIST_KEYS: &[&str] = &["keyword", "op", "p2_b1_13_version"];
const P2_B3_50_SIZZLING_SOLOIST_KEYS: &[&str] = &["op", "p2_b3_50_version", "player"];
const P2_B5_13_VOW_TO_EREBOR_KEYS: &[&str] = &["op", "p2_b5_13_version", "player"];
const P2_B5_24_THWIP_KEYS: &[&str] = &["op", "p2_b5_24_version", "player"];
const P2_B1_14_PRYDWEN_KNIGHT_TOKEN_KEYS: &[&str] = &["characteristics", "name", "op", "p2_b1_14_version", "quantity"];
const P2_B7_31_PACK_MASTIFF_KEYS: &[&str] = &["op", "p2_b7_31_version", "player"];
const P2_B2_10_BLINK_SHUFFLE_INVESTIGATE_KEYS: &[&str] = &["op", "p2_b2_10_version"];
const P2_B2_10_BLINK_ALIEN_ANGEL_TOKEN_KEYS: &[&str] = &["name", "op", "p2_b2_10_version", "quantity"];
const P2_B6_52_MOONLIGHT_HUNT_KEYS: &[&str] = &["op", "p2_b6_52_version", "player"];
const P2_B5_39_LEOS_GUIDANCE_KEYS: &[&str] = &["op", "p2_b5_39_version", "player"];
const P2_B2_12_DEATH_IN_HEAVEN_REANIMATE_CYBERMEN_KEYS: &[&str] = &["op", "p2_b2_12_version"];
const P2_B1_25_PERCEPTION_BOBBLEHEAD_LOOK_CAST_KEYS: &[&str] = &["max_mana_value", "op", "p2_b1_25_version"];
const P2_B5_48_EARTH_RUMBLE_KEYS: &[&str] = &["earthbend_amount", "op", "p2_b5_48_version", "player"];
const P2_B2_17_CURSE_OF_FENRIC_CH2_KEYS: &[&str] = &["op", "p2_b2_17_version"];
const P2_B2_17_CURSE_OF_FENRIC_CH1_KEYS: &[&str] = &["op", "p2_b2_17_version"];
const P2_B2_04_INNOCUOUS_RESEARCHER_PARLEY_KEYS: &[&str] = &["op", "p2_b2_04_version"];
const P2_B2_04_INNOCUOUS_RESEARCHER_END_STEP_KEYS: &[&str] = &["op", "optional", "p2_b2_04_version"];
const P2_B3_18_TRAP_THE_TRESPASSERS_KEYS: &[&str] = &["op", "p2_b3_18_version", "player"];
const P2_B7_31_WAKEROOT_ELEMENTAL_KEYS: &[&str] = &["op", "p2_b7_31_version", "player"];
const P2_B7_05_AETHER_GUST_KEYS: &[&str] = &["op", "p2_b7_05_version", "player"];
const P2_B5_17_SCOUT_THE_CITY_CHOOSE_ONE_KEYS: &[&str] = &["modes", "op", "p2_b5_17_version", "player"];
const P2_B7_30_GROWTH_CYCLE_KEYS: &[&str] = &["op", "p2_b7_30_version", "player"];
const P2_B5_02_ALL_HALLOWS_EVE_EXILE_KEYS: &[&str] = &["op", "p2_b5_02_version", "player"];
const P2_B2_15_RASSILON_UPKEEP_KEYS: &[&str] = &["count", "life_loss", "op", "p2_b2_15_version"];
const P2_B6_33_UGLUK_DIES_KEYS: &[&str] = &["op", "p2_b6_33_version", "player"];
const P2_B5_44_RAZOR_RINGS_KEYS: &[&str] = &["damage", "op", "p2_b5_44_version", "player"];
const P2_B5_22_PANTHER_POUNCE_KEYS: &[&str] = &["op", "p2_b5_22_version", "player"];
const P2_B7_23_RIDDLE_OF_LIGHTNING_KEYS: &[&str] = &["op", "p2_b7_23_version", "player", "scry_amount"];
const P2_B5_35_WISECRACK_KEYS: &[&str] = &["op", "p2_b5_35_version", "player"];
const P2_B6_23_MISTHIOSS_FURY_KEYS: &[&str] = &["op", "p2_b6_23_version", "player"];
const P2_B6_40_TANDEM_TAKEDOWN_KEYS: &[&str] = &["op", "p2_b6_40_version", "player"];
const P2_B3_07_GYLWAIN_ETB_ROLE_KEYS: &[&str] = &["op", "p2_b3_07_version"];
const P2_B2_18_MASTER_FORMED_ANEW_BODY_THIEF_KEYS: &[&str] = &["counter", "op", "optional", "p2_b2_18_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_P2_LEGACY_C_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_P2_LEGACY_C_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_u64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u64> {
    map.get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))
}

fn exact_positive_u64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u64> {
    let v = exact_u64(map, key, label)?;
    if v == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be > 0"
        )));
    }
    Ok(v)
}

fn exact_version_eq(
    map: &Map<String, Value>,
    key: &str,
    expected: u64,
    label: &str,
) -> LoweringResult<u64> {
    let v = exact_u64(map, key, label)?;
    if v != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {v}"
        )));
    }
    Ok(v)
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
// Shared Nested Spec
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

fn parse_token_characteristics(value: &Value, label: &str) -> LoweringResult<TokenCharacteristicsSpec> {
    let map = expect_exact_object(value, TOKEN_CHARACTERISTICS_KEYS, label)?;
    Ok(TokenCharacteristicsSpec {
        colors: exact_str_list(map, "colors", label)?,
        keywords: exact_str_list(map, "keywords", label)?,
        power: exact_nonempty_str(map, "power", label)?,
        toughness: exact_nonempty_str(map, "toughness", label)?,
        type_line: exact_nonempty_str(map, "type_line", label)?,
    })
}

// ---------------------------------------------------------------------------
// Typed Legacy Custom-Op Specs (40 distinct families)
// ---------------------------------------------------------------------------

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b2_40_strax_grenades`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B240StraxGrenadesSpec {
    pub op: String,
    pub p2_b2_39_version: u64,
    pub player: String,
}

pub fn parse_p2_b2_40_strax_grenades_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B240StraxGrenadesSpec> {
    require_schema_v6(schema_version, "p2_b2_40_strax_grenades")?;
    let map = expect_exact_object(value, P2_B2_40_STRAX_GRENADES_KEYS, "p2_b2_40_strax_grenades")?;
    Ok(P2B240StraxGrenadesSpec {
        op: exact_op(map, "p2_b2_40_strax_grenades", "p2_b2_40_strax_grenades")?,
        p2_b2_39_version: exact_version_eq(map, "p2_b2_39_version", 1, "p2_b2_40_strax_grenades")?,
        player: exact_nonempty_str(map, "player", "p2_b2_40_strax_grenades")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b3_27_explosion_of_riches`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B327ExplosionOfRichesSpec {
    pub op: String,
    pub p2_b3_27_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_27_explosion_of_riches_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B327ExplosionOfRichesSpec> {
    require_schema_v6(schema_version, "p2_b3_27_explosion_of_riches")?;
    let map = expect_exact_object(value, P2_B3_27_EXPLOSION_OF_RICHES_KEYS, "p2_b3_27_explosion_of_riches")?;
    Ok(P2B327ExplosionOfRichesSpec {
        op: exact_op(map, "p2_b3_27_explosion_of_riches", "p2_b3_27_explosion_of_riches")?,
        p2_b3_27_version: exact_version_eq(map, "p2_b3_27_version", 1, "p2_b3_27_explosion_of_riches")?,
        player: exact_nonempty_str(map, "player", "p2_b3_27_explosion_of_riches")?,
    })
}

/// Shared mechanic family: `secret_choice_multi_damage` (`p2_b2_45_prisoners_dilemma_secret_choice`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B245PrisonersDilemmaSecretChoiceSpec {
    pub all_silence_damage: u64,
    pub all_snitch_damage: u64,
    pub mixed_silence_damage: u64,
    pub op: String,
    pub p2_b2_45_version: u64,
    pub player: String,
}

pub fn parse_p2_b2_45_prisoners_dilemma_secret_choice_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B245PrisonersDilemmaSecretChoiceSpec> {
    require_schema_v6(schema_version, "p2_b2_45_prisoners_dilemma_secret_choice")?;
    let map = expect_exact_object(value, P2_B2_45_PRISONERS_DILEMMA_SECRET_CHOICE_KEYS, "p2_b2_45_prisoners_dilemma_secret_choice")?;
    Ok(P2B245PrisonersDilemmaSecretChoiceSpec {
        all_silence_damage: exact_positive_u64(map, "all_silence_damage", "p2_b2_45_prisoners_dilemma_secret_choice")?,
        all_snitch_damage: exact_positive_u64(map, "all_snitch_damage", "p2_b2_45_prisoners_dilemma_secret_choice")?,
        mixed_silence_damage: exact_positive_u64(map, "mixed_silence_damage", "p2_b2_45_prisoners_dilemma_secret_choice")?,
        op: exact_op(map, "p2_b2_45_prisoners_dilemma_secret_choice", "p2_b2_45_prisoners_dilemma_secret_choice")?,
        p2_b2_45_version: exact_version_eq(map, "p2_b2_45_version", 1, "p2_b2_45_prisoners_dilemma_secret_choice")?,
        player: exact_nonempty_str(map, "player", "p2_b2_45_prisoners_dilemma_secret_choice")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b3_30_muzzio_look_x`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B330MuzzioLookXSpec {
    pub op: String,
    pub p2_b3_30_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_30_muzzio_look_x_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B330MuzzioLookXSpec> {
    require_schema_v6(schema_version, "p2_b3_30_muzzio_look_x")?;
    let map = expect_exact_object(value, P2_B3_30_MUZZIO_LOOK_X_KEYS, "p2_b3_30_muzzio_look_x")?;
    Ok(P2B330MuzzioLookXSpec {
        op: exact_op(map, "p2_b3_30_muzzio_look_x", "p2_b3_30_muzzio_look_x")?,
        p2_b3_30_version: exact_version_eq(map, "p2_b3_30_version", 1, "p2_b3_30_muzzio_look_x")?,
        player: exact_nonempty_str(map, "player", "p2_b3_30_muzzio_look_x")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_47_ashcloud_phoenix_return_face_down`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B247AshcloudPhoenixReturnFaceDownSpec {
    pub op: String,
    pub p2_b2_47_version: u64,
}

pub fn parse_p2_b2_47_ashcloud_phoenix_return_face_down_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B247AshcloudPhoenixReturnFaceDownSpec> {
    require_schema_v6(schema_version, "p2_b2_47_ashcloud_phoenix_return_face_down")?;
    let map = expect_exact_object(value, P2_B2_47_ASHCLOUD_PHOENIX_RETURN_FACE_DOWN_KEYS, "p2_b2_47_ashcloud_phoenix_return_face_down")?;
    Ok(P2B247AshcloudPhoenixReturnFaceDownSpec {
        op: exact_op(map, "p2_b2_47_ashcloud_phoenix_return_face_down", "p2_b2_47_ashcloud_phoenix_return_face_down")?,
        p2_b2_47_version: exact_version_eq(map, "p2_b2_47_version", 1, "p2_b2_47_ashcloud_phoenix_return_face_down")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b6_07_pyrophobia`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B607PyrophobiaSpec {
    pub op: String,
    pub p2_b6_07_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_07_pyrophobia_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B607PyrophobiaSpec> {
    require_schema_v6(schema_version, "p2_b6_07_pyrophobia")?;
    let map = expect_exact_object(value, P2_B6_07_PYROPHOBIA_KEYS, "p2_b6_07_pyrophobia")?;
    Ok(P2B607PyrophobiaSpec {
        op: exact_op(map, "p2_b6_07_pyrophobia", "p2_b6_07_pyrophobia")?,
        p2_b6_07_version: exact_version_eq(map, "p2_b6_07_version", 1, "p2_b6_07_pyrophobia")?,
        player: exact_nonempty_str(map, "player", "p2_b6_07_pyrophobia")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_02_med_kit_activate`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B202MedKitActivateSpec {
    pub op: String,
    pub p2_b2_02_version: u64,
}

pub fn parse_p2_b2_02_med_kit_activate_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B202MedKitActivateSpec> {
    require_schema_v6(schema_version, "p2_b2_02_med_kit_activate")?;
    let map = expect_exact_object(value, P2_B2_02_MED_KIT_ACTIVATE_KEYS, "p2_b2_02_med_kit_activate")?;
    Ok(P2B202MedKitActivateSpec {
        op: exact_op(map, "p2_b2_02_med_kit_activate", "p2_b2_02_med_kit_activate")?,
        p2_b2_02_version: exact_version_eq(map, "p2_b2_02_version", 1, "p2_b2_02_med_kit_activate")?,
    })
}

/// Shared mechanic family: `keyword_grant_action` (`p2_b1_13_dusk_legion_sergeant_grant_persist`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113DuskLegionSergeantGrantPersistSpec {
    pub keyword: String,
    pub op: String,
    pub p2_b1_13_version: u64,
}

pub fn parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B113DuskLegionSergeantGrantPersistSpec> {
    require_schema_v6(schema_version, "p2_b1_13_dusk_legion_sergeant_grant_persist")?;
    let map = expect_exact_object(value, P2_B1_13_DUSK_LEGION_SERGEANT_GRANT_PERSIST_KEYS, "p2_b1_13_dusk_legion_sergeant_grant_persist")?;
    Ok(P2B113DuskLegionSergeantGrantPersistSpec {
        keyword: exact_nonempty_str(map, "keyword", "p2_b1_13_dusk_legion_sergeant_grant_persist")?,
        op: exact_op(map, "p2_b1_13_dusk_legion_sergeant_grant_persist", "p2_b1_13_dusk_legion_sergeant_grant_persist")?,
        p2_b1_13_version: exact_version_eq(map, "p2_b1_13_version", 1, "p2_b1_13_dusk_legion_sergeant_grant_persist")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b3_50_sizzling_soloist`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B350SizzlingSoloistSpec {
    pub op: String,
    pub p2_b3_50_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_50_sizzling_soloist_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B350SizzlingSoloistSpec> {
    require_schema_v6(schema_version, "p2_b3_50_sizzling_soloist")?;
    let map = expect_exact_object(value, P2_B3_50_SIZZLING_SOLOIST_KEYS, "p2_b3_50_sizzling_soloist")?;
    Ok(P2B350SizzlingSoloistSpec {
        op: exact_op(map, "p2_b3_50_sizzling_soloist", "p2_b3_50_sizzling_soloist")?,
        p2_b3_50_version: exact_version_eq(map, "p2_b3_50_version", 1, "p2_b3_50_sizzling_soloist")?,
        player: exact_nonempty_str(map, "player", "p2_b3_50_sizzling_soloist")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_13_vow_to_erebor`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B513VowToEreborSpec {
    pub op: String,
    pub p2_b5_13_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_13_vow_to_erebor_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B513VowToEreborSpec> {
    require_schema_v6(schema_version, "p2_b5_13_vow_to_erebor")?;
    let map = expect_exact_object(value, P2_B5_13_VOW_TO_EREBOR_KEYS, "p2_b5_13_vow_to_erebor")?;
    Ok(P2B513VowToEreborSpec {
        op: exact_op(map, "p2_b5_13_vow_to_erebor", "p2_b5_13_vow_to_erebor")?,
        p2_b5_13_version: exact_version_eq(map, "p2_b5_13_version", 1, "p2_b5_13_vow_to_erebor")?,
        player: exact_nonempty_str(map, "player", "p2_b5_13_vow_to_erebor")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_24_thwip`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B524ThwipSpec {
    pub op: String,
    pub p2_b5_24_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_24_thwip_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B524ThwipSpec> {
    require_schema_v6(schema_version, "p2_b5_24_thwip")?;
    let map = expect_exact_object(value, P2_B5_24_THWIP_KEYS, "p2_b5_24_thwip")?;
    Ok(P2B524ThwipSpec {
        op: exact_op(map, "p2_b5_24_thwip", "p2_b5_24_thwip")?,
        p2_b5_24_version: exact_version_eq(map, "p2_b5_24_version", 1, "p2_b5_24_thwip")?,
        player: exact_nonempty_str(map, "player", "p2_b5_24_thwip")?,
    })
}

/// Shared mechanic family: `token_creation_with_characteristics` (`p2_b1_14_prydwen_knight_token`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114PrydwenKnightTokenSpec {
    pub characteristics: TokenCharacteristicsSpec,
    pub name: String,
    pub op: String,
    pub p2_b1_14_version: u64,
    pub quantity: u64,
}

pub fn parse_p2_b1_14_prydwen_knight_token_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B114PrydwenKnightTokenSpec> {
    require_schema_v6(schema_version, "p2_b1_14_prydwen_knight_token")?;
    let map = expect_exact_object(value, P2_B1_14_PRYDWEN_KNIGHT_TOKEN_KEYS, "p2_b1_14_prydwen_knight_token")?;
    Ok(P2B114PrydwenKnightTokenSpec {
        characteristics: parse_token_characteristics(map.get("characteristics").ok_or_else(|| LoweringError::native("p2_b1_14_prydwen_knight_token.characteristics missing".to_owned()))?, "p2_b1_14_prydwen_knight_token.characteristics")?,
        name: exact_nonempty_str(map, "name", "p2_b1_14_prydwen_knight_token")?,
        op: exact_op(map, "p2_b1_14_prydwen_knight_token", "p2_b1_14_prydwen_knight_token")?,
        p2_b1_14_version: exact_version_eq(map, "p2_b1_14_version", 1, "p2_b1_14_prydwen_knight_token")?,
        quantity: exact_positive_u64(map, "quantity", "p2_b1_14_prydwen_knight_token")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b7_31_pack_mastiff`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B731PackMastiffSpec {
    pub op: String,
    pub p2_b7_31_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_31_pack_mastiff_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B731PackMastiffSpec> {
    require_schema_v6(schema_version, "p2_b7_31_pack_mastiff")?;
    let map = expect_exact_object(value, P2_B7_31_PACK_MASTIFF_KEYS, "p2_b7_31_pack_mastiff")?;
    Ok(P2B731PackMastiffSpec {
        op: exact_op(map, "p2_b7_31_pack_mastiff", "p2_b7_31_pack_mastiff")?,
        p2_b7_31_version: exact_version_eq(map, "p2_b7_31_version", 1, "p2_b7_31_pack_mastiff")?,
        player: exact_nonempty_str(map, "player", "p2_b7_31_pack_mastiff")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_10_blink_shuffle_investigate`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B210BlinkShuffleInvestigateSpec {
    pub op: String,
    pub p2_b2_10_version: u64,
}

pub fn parse_p2_b2_10_blink_shuffle_investigate_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B210BlinkShuffleInvestigateSpec> {
    require_schema_v6(schema_version, "p2_b2_10_blink_shuffle_investigate")?;
    let map = expect_exact_object(value, P2_B2_10_BLINK_SHUFFLE_INVESTIGATE_KEYS, "p2_b2_10_blink_shuffle_investigate")?;
    Ok(P2B210BlinkShuffleInvestigateSpec {
        op: exact_op(map, "p2_b2_10_blink_shuffle_investigate", "p2_b2_10_blink_shuffle_investigate")?,
        p2_b2_10_version: exact_version_eq(map, "p2_b2_10_version", 1, "p2_b2_10_blink_shuffle_investigate")?,
    })
}

/// Shared mechanic family: `named_token_creation` (`p2_b2_10_blink_alien_angel_token`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B210BlinkAlienAngelTokenSpec {
    pub name: String,
    pub op: String,
    pub p2_b2_10_version: u64,
    pub quantity: u64,
}

pub fn parse_p2_b2_10_blink_alien_angel_token_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B210BlinkAlienAngelTokenSpec> {
    require_schema_v6(schema_version, "p2_b2_10_blink_alien_angel_token")?;
    let map = expect_exact_object(value, P2_B2_10_BLINK_ALIEN_ANGEL_TOKEN_KEYS, "p2_b2_10_blink_alien_angel_token")?;
    Ok(P2B210BlinkAlienAngelTokenSpec {
        name: exact_nonempty_str(map, "name", "p2_b2_10_blink_alien_angel_token")?,
        op: exact_op(map, "p2_b2_10_blink_alien_angel_token", "p2_b2_10_blink_alien_angel_token")?,
        p2_b2_10_version: exact_version_eq(map, "p2_b2_10_version", 1, "p2_b2_10_blink_alien_angel_token")?,
        quantity: exact_positive_u64(map, "quantity", "p2_b2_10_blink_alien_angel_token")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b6_52_moonlight_hunt`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B652MoonlightHuntSpec {
    pub op: String,
    pub p2_b6_52_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_52_moonlight_hunt_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B652MoonlightHuntSpec> {
    require_schema_v6(schema_version, "p2_b6_52_moonlight_hunt")?;
    let map = expect_exact_object(value, P2_B6_52_MOONLIGHT_HUNT_KEYS, "p2_b6_52_moonlight_hunt")?;
    Ok(P2B652MoonlightHuntSpec {
        op: exact_op(map, "p2_b6_52_moonlight_hunt", "p2_b6_52_moonlight_hunt")?,
        p2_b6_52_version: exact_version_eq(map, "p2_b6_52_version", 1, "p2_b6_52_moonlight_hunt")?,
        player: exact_nonempty_str(map, "player", "p2_b6_52_moonlight_hunt")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_39_leos_guidance`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B539LeosGuidanceSpec {
    pub op: String,
    pub p2_b5_39_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_39_leos_guidance_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B539LeosGuidanceSpec> {
    require_schema_v6(schema_version, "p2_b5_39_leos_guidance")?;
    let map = expect_exact_object(value, P2_B5_39_LEOS_GUIDANCE_KEYS, "p2_b5_39_leos_guidance")?;
    Ok(P2B539LeosGuidanceSpec {
        op: exact_op(map, "p2_b5_39_leos_guidance", "p2_b5_39_leos_guidance")?,
        p2_b5_39_version: exact_version_eq(map, "p2_b5_39_version", 1, "p2_b5_39_leos_guidance")?,
        player: exact_nonempty_str(map, "player", "p2_b5_39_leos_guidance")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_12_death_in_heaven_reanimate_cybermen`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B212DeathInHeavenReanimateCybermenSpec {
    pub op: String,
    pub p2_b2_12_version: u64,
}

pub fn parse_p2_b2_12_death_in_heaven_reanimate_cybermen_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B212DeathInHeavenReanimateCybermenSpec> {
    require_schema_v6(schema_version, "p2_b2_12_death_in_heaven_reanimate_cybermen")?;
    let map = expect_exact_object(value, P2_B2_12_DEATH_IN_HEAVEN_REANIMATE_CYBERMEN_KEYS, "p2_b2_12_death_in_heaven_reanimate_cybermen")?;
    Ok(P2B212DeathInHeavenReanimateCybermenSpec {
        op: exact_op(map, "p2_b2_12_death_in_heaven_reanimate_cybermen", "p2_b2_12_death_in_heaven_reanimate_cybermen")?,
        p2_b2_12_version: exact_version_eq(map, "p2_b2_12_version", 1, "p2_b2_12_death_in_heaven_reanimate_cybermen")?,
    })
}

/// Shared mechanic family: `mana_value_bounded_look_cast` (`p2_b1_25_perception_bobblehead_look_cast`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B125PerceptionBobbleheadLookCastSpec {
    pub max_mana_value: u64,
    pub op: String,
    pub p2_b1_25_version: u64,
}

pub fn parse_p2_b1_25_perception_bobblehead_look_cast_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B125PerceptionBobbleheadLookCastSpec> {
    require_schema_v6(schema_version, "p2_b1_25_perception_bobblehead_look_cast")?;
    let map = expect_exact_object(value, P2_B1_25_PERCEPTION_BOBBLEHEAD_LOOK_CAST_KEYS, "p2_b1_25_perception_bobblehead_look_cast")?;
    Ok(P2B125PerceptionBobbleheadLookCastSpec {
        max_mana_value: exact_positive_u64(map, "max_mana_value", "p2_b1_25_perception_bobblehead_look_cast")?,
        op: exact_op(map, "p2_b1_25_perception_bobblehead_look_cast", "p2_b1_25_perception_bobblehead_look_cast")?,
        p2_b1_25_version: exact_version_eq(map, "p2_b1_25_version", 1, "p2_b1_25_perception_bobblehead_look_cast")?,
    })
}

/// Shared mechanic family: `earthbend_action` (`p2_b5_48_earth_rumble`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B548EarthRumbleSpec {
    pub earthbend_amount: u64,
    pub op: String,
    pub p2_b5_48_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_48_earth_rumble_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B548EarthRumbleSpec> {
    require_schema_v6(schema_version, "p2_b5_48_earth_rumble")?;
    let map = expect_exact_object(value, P2_B5_48_EARTH_RUMBLE_KEYS, "p2_b5_48_earth_rumble")?;
    Ok(P2B548EarthRumbleSpec {
        earthbend_amount: exact_positive_u64(map, "earthbend_amount", "p2_b5_48_earth_rumble")?,
        op: exact_op(map, "p2_b5_48_earth_rumble", "p2_b5_48_earth_rumble")?,
        p2_b5_48_version: exact_version_eq(map, "p2_b5_48_version", 1, "p2_b5_48_earth_rumble")?,
        player: exact_nonempty_str(map, "player", "p2_b5_48_earth_rumble")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_17_curse_of_fenric_ch2`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B217CurseOfFenricCh2Spec {
    pub op: String,
    pub p2_b2_17_version: u64,
}

pub fn parse_p2_b2_17_curse_of_fenric_ch2_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B217CurseOfFenricCh2Spec> {
    require_schema_v6(schema_version, "p2_b2_17_curse_of_fenric_ch2")?;
    let map = expect_exact_object(value, P2_B2_17_CURSE_OF_FENRIC_CH2_KEYS, "p2_b2_17_curse_of_fenric_ch2")?;
    Ok(P2B217CurseOfFenricCh2Spec {
        op: exact_op(map, "p2_b2_17_curse_of_fenric_ch2", "p2_b2_17_curse_of_fenric_ch2")?,
        p2_b2_17_version: exact_version_eq(map, "p2_b2_17_version", 1, "p2_b2_17_curse_of_fenric_ch2")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_17_curse_of_fenric_ch1`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B217CurseOfFenricCh1Spec {
    pub op: String,
    pub p2_b2_17_version: u64,
}

pub fn parse_p2_b2_17_curse_of_fenric_ch1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B217CurseOfFenricCh1Spec> {
    require_schema_v6(schema_version, "p2_b2_17_curse_of_fenric_ch1")?;
    let map = expect_exact_object(value, P2_B2_17_CURSE_OF_FENRIC_CH1_KEYS, "p2_b2_17_curse_of_fenric_ch1")?;
    Ok(P2B217CurseOfFenricCh1Spec {
        op: exact_op(map, "p2_b2_17_curse_of_fenric_ch1", "p2_b2_17_curse_of_fenric_ch1")?,
        p2_b2_17_version: exact_version_eq(map, "p2_b2_17_version", 1, "p2_b2_17_curse_of_fenric_ch1")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b2_04_innocuous_researcher_parley`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B204InnocuousResearcherParleySpec {
    pub op: String,
    pub p2_b2_04_version: u64,
}

pub fn parse_p2_b2_04_innocuous_researcher_parley_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B204InnocuousResearcherParleySpec> {
    require_schema_v6(schema_version, "p2_b2_04_innocuous_researcher_parley")?;
    let map = expect_exact_object(value, P2_B2_04_INNOCUOUS_RESEARCHER_PARLEY_KEYS, "p2_b2_04_innocuous_researcher_parley")?;
    Ok(P2B204InnocuousResearcherParleySpec {
        op: exact_op(map, "p2_b2_04_innocuous_researcher_parley", "p2_b2_04_innocuous_researcher_parley")?,
        p2_b2_04_version: exact_version_eq(map, "p2_b2_04_version", 1, "p2_b2_04_innocuous_researcher_parley")?,
    })
}

/// Shared mechanic family: `optional_step_action` (`p2_b2_04_innocuous_researcher_end_step`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B204InnocuousResearcherEndStepSpec {
    pub op: String,
    pub optional: bool,
    pub p2_b2_04_version: u64,
}

pub fn parse_p2_b2_04_innocuous_researcher_end_step_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B204InnocuousResearcherEndStepSpec> {
    require_schema_v6(schema_version, "p2_b2_04_innocuous_researcher_end_step")?;
    let map = expect_exact_object(value, P2_B2_04_INNOCUOUS_RESEARCHER_END_STEP_KEYS, "p2_b2_04_innocuous_researcher_end_step")?;
    Ok(P2B204InnocuousResearcherEndStepSpec {
        op: exact_op(map, "p2_b2_04_innocuous_researcher_end_step", "p2_b2_04_innocuous_researcher_end_step")?,
        optional: exact_bool(map, "optional", "p2_b2_04_innocuous_researcher_end_step")?,
        p2_b2_04_version: exact_version_eq(map, "p2_b2_04_version", 1, "p2_b2_04_innocuous_researcher_end_step")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b3_18_trap_the_trespassers`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B318TrapTheTrespassersSpec {
    pub op: String,
    pub p2_b3_18_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_18_trap_the_trespassers_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B318TrapTheTrespassersSpec> {
    require_schema_v6(schema_version, "p2_b3_18_trap_the_trespassers")?;
    let map = expect_exact_object(value, P2_B3_18_TRAP_THE_TRESPASSERS_KEYS, "p2_b3_18_trap_the_trespassers")?;
    Ok(P2B318TrapTheTrespassersSpec {
        op: exact_op(map, "p2_b3_18_trap_the_trespassers", "p2_b3_18_trap_the_trespassers")?,
        p2_b3_18_version: exact_version_eq(map, "p2_b3_18_version", 1, "p2_b3_18_trap_the_trespassers")?,
        player: exact_nonempty_str(map, "player", "p2_b3_18_trap_the_trespassers")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b7_31_wakeroot_elemental`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B731WakerootElementalSpec {
    pub op: String,
    pub p2_b7_31_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_31_wakeroot_elemental_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B731WakerootElementalSpec> {
    require_schema_v6(schema_version, "p2_b7_31_wakeroot_elemental")?;
    let map = expect_exact_object(value, P2_B7_31_WAKEROOT_ELEMENTAL_KEYS, "p2_b7_31_wakeroot_elemental")?;
    Ok(P2B731WakerootElementalSpec {
        op: exact_op(map, "p2_b7_31_wakeroot_elemental", "p2_b7_31_wakeroot_elemental")?,
        p2_b7_31_version: exact_version_eq(map, "p2_b7_31_version", 1, "p2_b7_31_wakeroot_elemental")?,
        player: exact_nonempty_str(map, "player", "p2_b7_31_wakeroot_elemental")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b7_05_aether_gust`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B705AetherGustSpec {
    pub op: String,
    pub p2_b7_05_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_05_aether_gust_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B705AetherGustSpec> {
    require_schema_v6(schema_version, "p2_b7_05_aether_gust")?;
    let map = expect_exact_object(value, P2_B7_05_AETHER_GUST_KEYS, "p2_b7_05_aether_gust")?;
    Ok(P2B705AetherGustSpec {
        op: exact_op(map, "p2_b7_05_aether_gust", "p2_b7_05_aether_gust")?,
        p2_b7_05_version: exact_version_eq(map, "p2_b7_05_version", 1, "p2_b7_05_aether_gust")?,
        player: exact_nonempty_str(map, "player", "p2_b7_05_aether_gust")?,
    })
}

/// Shared mechanic family: `modal_choice` (`p2_b5_17_scout_the_city_choose_one`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B517ScoutTheCityChooseOneSpec {
    pub modes: Vec<String>,
    pub op: String,
    pub p2_b5_17_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_17_scout_the_city_choose_one_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B517ScoutTheCityChooseOneSpec> {
    require_schema_v6(schema_version, "p2_b5_17_scout_the_city_choose_one")?;
    let map = expect_exact_object(value, P2_B5_17_SCOUT_THE_CITY_CHOOSE_ONE_KEYS, "p2_b5_17_scout_the_city_choose_one")?;
    Ok(P2B517ScoutTheCityChooseOneSpec {
        modes: exact_str_list(map, "modes", "p2_b5_17_scout_the_city_choose_one")?,
        op: exact_op(map, "p2_b5_17_scout_the_city_choose_one", "p2_b5_17_scout_the_city_choose_one")?,
        p2_b5_17_version: exact_version_eq(map, "p2_b5_17_version", 1, "p2_b5_17_scout_the_city_choose_one")?,
        player: exact_nonempty_str(map, "player", "p2_b5_17_scout_the_city_choose_one")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b7_30_growth_cycle`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B730GrowthCycleSpec {
    pub op: String,
    pub p2_b7_30_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_30_growth_cycle_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B730GrowthCycleSpec> {
    require_schema_v6(schema_version, "p2_b7_30_growth_cycle")?;
    let map = expect_exact_object(value, P2_B7_30_GROWTH_CYCLE_KEYS, "p2_b7_30_growth_cycle")?;
    Ok(P2B730GrowthCycleSpec {
        op: exact_op(map, "p2_b7_30_growth_cycle", "p2_b7_30_growth_cycle")?,
        p2_b7_30_version: exact_version_eq(map, "p2_b7_30_version", 1, "p2_b7_30_growth_cycle")?,
        player: exact_nonempty_str(map, "player", "p2_b7_30_growth_cycle")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_02_all_hallows_eve_exile`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B502AllHallowsEveExileSpec {
    pub op: String,
    pub p2_b5_02_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_02_all_hallows_eve_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B502AllHallowsEveExileSpec> {
    require_schema_v6(schema_version, "p2_b5_02_all_hallows_eve_exile")?;
    let map = expect_exact_object(value, P2_B5_02_ALL_HALLOWS_EVE_EXILE_KEYS, "p2_b5_02_all_hallows_eve_exile")?;
    Ok(P2B502AllHallowsEveExileSpec {
        op: exact_op(map, "p2_b5_02_all_hallows_eve_exile", "p2_b5_02_all_hallows_eve_exile")?,
        p2_b5_02_version: exact_version_eq(map, "p2_b5_02_version", 1, "p2_b5_02_all_hallows_eve_exile")?,
        player: exact_nonempty_str(map, "player", "p2_b5_02_all_hallows_eve_exile")?,
    })
}

/// Shared mechanic family: `counted_life_loss_action` (`p2_b2_15_rassilon_upkeep`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B215RassilonUpkeepSpec {
    pub count: u64,
    pub life_loss: u64,
    pub op: String,
    pub p2_b2_15_version: u64,
}

pub fn parse_p2_b2_15_rassilon_upkeep_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B215RassilonUpkeepSpec> {
    require_schema_v6(schema_version, "p2_b2_15_rassilon_upkeep")?;
    let map = expect_exact_object(value, P2_B2_15_RASSILON_UPKEEP_KEYS, "p2_b2_15_rassilon_upkeep")?;
    Ok(P2B215RassilonUpkeepSpec {
        count: exact_positive_u64(map, "count", "p2_b2_15_rassilon_upkeep")?,
        life_loss: exact_positive_u64(map, "life_loss", "p2_b2_15_rassilon_upkeep")?,
        op: exact_op(map, "p2_b2_15_rassilon_upkeep", "p2_b2_15_rassilon_upkeep")?,
        p2_b2_15_version: exact_version_eq(map, "p2_b2_15_version", 1, "p2_b2_15_rassilon_upkeep")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b6_33_ugluk_dies`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B633UglukDiesSpec {
    pub op: String,
    pub p2_b6_33_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_33_ugluk_dies_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B633UglukDiesSpec> {
    require_schema_v6(schema_version, "p2_b6_33_ugluk_dies")?;
    let map = expect_exact_object(value, P2_B6_33_UGLUK_DIES_KEYS, "p2_b6_33_ugluk_dies")?;
    Ok(P2B633UglukDiesSpec {
        op: exact_op(map, "p2_b6_33_ugluk_dies", "p2_b6_33_ugluk_dies")?,
        p2_b6_33_version: exact_version_eq(map, "p2_b6_33_version", 1, "p2_b6_33_ugluk_dies")?,
        player: exact_nonempty_str(map, "player", "p2_b6_33_ugluk_dies")?,
    })
}

/// Shared mechanic family: `player_scoped_damage` (`p2_b5_44_razor_rings`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B544RazorRingsSpec {
    pub damage: u64,
    pub op: String,
    pub p2_b5_44_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_44_razor_rings_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B544RazorRingsSpec> {
    require_schema_v6(schema_version, "p2_b5_44_razor_rings")?;
    let map = expect_exact_object(value, P2_B5_44_RAZOR_RINGS_KEYS, "p2_b5_44_razor_rings")?;
    Ok(P2B544RazorRingsSpec {
        damage: exact_positive_u64(map, "damage", "p2_b5_44_razor_rings")?,
        op: exact_op(map, "p2_b5_44_razor_rings", "p2_b5_44_razor_rings")?,
        p2_b5_44_version: exact_version_eq(map, "p2_b5_44_version", 1, "p2_b5_44_razor_rings")?,
        player: exact_nonempty_str(map, "player", "p2_b5_44_razor_rings")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_22_panther_pounce`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B522PantherPounceSpec {
    pub op: String,
    pub p2_b5_22_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_22_panther_pounce_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B522PantherPounceSpec> {
    require_schema_v6(schema_version, "p2_b5_22_panther_pounce")?;
    let map = expect_exact_object(value, P2_B5_22_PANTHER_POUNCE_KEYS, "p2_b5_22_panther_pounce")?;
    Ok(P2B522PantherPounceSpec {
        op: exact_op(map, "p2_b5_22_panther_pounce", "p2_b5_22_panther_pounce")?,
        p2_b5_22_version: exact_version_eq(map, "p2_b5_22_version", 1, "p2_b5_22_panther_pounce")?,
        player: exact_nonempty_str(map, "player", "p2_b5_22_panther_pounce")?,
    })
}

/// Shared mechanic family: `scry_and_reveal_action` (`p2_b7_23_riddle_of_lightning`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B723RiddleOfLightningSpec {
    pub op: String,
    pub p2_b7_23_version: u64,
    pub player: String,
    pub scry_amount: u64,
}

pub fn parse_p2_b7_23_riddle_of_lightning_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B723RiddleOfLightningSpec> {
    require_schema_v6(schema_version, "p2_b7_23_riddle_of_lightning")?;
    let map = expect_exact_object(value, P2_B7_23_RIDDLE_OF_LIGHTNING_KEYS, "p2_b7_23_riddle_of_lightning")?;
    Ok(P2B723RiddleOfLightningSpec {
        op: exact_op(map, "p2_b7_23_riddle_of_lightning", "p2_b7_23_riddle_of_lightning")?,
        p2_b7_23_version: exact_version_eq(map, "p2_b7_23_version", 1, "p2_b7_23_riddle_of_lightning")?,
        player: exact_nonempty_str(map, "player", "p2_b7_23_riddle_of_lightning")?,
        scry_amount: exact_positive_u64(map, "scry_amount", "p2_b7_23_riddle_of_lightning")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b5_35_wisecrack`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B535WisecrackSpec {
    pub op: String,
    pub p2_b5_35_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_35_wisecrack_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B535WisecrackSpec> {
    require_schema_v6(schema_version, "p2_b5_35_wisecrack")?;
    let map = expect_exact_object(value, P2_B5_35_WISECRACK_KEYS, "p2_b5_35_wisecrack")?;
    Ok(P2B535WisecrackSpec {
        op: exact_op(map, "p2_b5_35_wisecrack", "p2_b5_35_wisecrack")?,
        p2_b5_35_version: exact_version_eq(map, "p2_b5_35_version", 1, "p2_b5_35_wisecrack")?,
        player: exact_nonempty_str(map, "player", "p2_b5_35_wisecrack")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b6_23_misthioss_fury`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B623MisthiossFurySpec {
    pub op: String,
    pub p2_b6_23_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_23_misthioss_fury_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B623MisthiossFurySpec> {
    require_schema_v6(schema_version, "p2_b6_23_misthioss_fury")?;
    let map = expect_exact_object(value, P2_B6_23_MISTHIOSS_FURY_KEYS, "p2_b6_23_misthioss_fury")?;
    Ok(P2B623MisthiossFurySpec {
        op: exact_op(map, "p2_b6_23_misthioss_fury", "p2_b6_23_misthioss_fury")?,
        p2_b6_23_version: exact_version_eq(map, "p2_b6_23_version", 1, "p2_b6_23_misthioss_fury")?,
        player: exact_nonempty_str(map, "player", "p2_b6_23_misthioss_fury")?,
    })
}

/// Shared mechanic family: `player_scoped_legacy_effect` (`p2_b6_40_tandem_takedown`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B640TandemTakedownSpec {
    pub op: String,
    pub p2_b6_40_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_40_tandem_takedown_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B640TandemTakedownSpec> {
    require_schema_v6(schema_version, "p2_b6_40_tandem_takedown")?;
    let map = expect_exact_object(value, P2_B6_40_TANDEM_TAKEDOWN_KEYS, "p2_b6_40_tandem_takedown")?;
    Ok(P2B640TandemTakedownSpec {
        op: exact_op(map, "p2_b6_40_tandem_takedown", "p2_b6_40_tandem_takedown")?,
        p2_b6_40_version: exact_version_eq(map, "p2_b6_40_version", 1, "p2_b6_40_tandem_takedown")?,
        player: exact_nonempty_str(map, "player", "p2_b6_40_tandem_takedown")?,
    })
}

/// Shared mechanic family: `legacy_source_effect` (`p2_b3_07_gylwain_etb_role`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B307GylwainEtbRoleSpec {
    pub op: String,
    pub p2_b3_07_version: u64,
}

pub fn parse_p2_b3_07_gylwain_etb_role_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B307GylwainEtbRoleSpec> {
    require_schema_v6(schema_version, "p2_b3_07_gylwain_etb_role")?;
    let map = expect_exact_object(value, P2_B3_07_GYLWAIN_ETB_ROLE_KEYS, "p2_b3_07_gylwain_etb_role")?;
    Ok(P2B307GylwainEtbRoleSpec {
        op: exact_op(map, "p2_b3_07_gylwain_etb_role", "p2_b3_07_gylwain_etb_role")?,
        p2_b3_07_version: exact_version_eq(map, "p2_b3_07_version", 1, "p2_b3_07_gylwain_etb_role")?,
    })
}

/// Shared mechanic family: `optional_counter_state_action` (`p2_b2_18_master_formed_anew_body_thief`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218MasterFormedAnewBodyThiefSpec {
    pub counter: String,
    pub op: String,
    pub optional: bool,
    pub p2_b2_18_version: u64,
}

pub fn parse_p2_b2_18_master_formed_anew_body_thief_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B218MasterFormedAnewBodyThiefSpec> {
    require_schema_v6(schema_version, "p2_b2_18_master_formed_anew_body_thief")?;
    let map = expect_exact_object(value, P2_B2_18_MASTER_FORMED_ANEW_BODY_THIEF_KEYS, "p2_b2_18_master_formed_anew_body_thief")?;
    Ok(P2B218MasterFormedAnewBodyThiefSpec {
        counter: exact_nonempty_str(map, "counter", "p2_b2_18_master_formed_anew_body_thief")?,
        op: exact_op(map, "p2_b2_18_master_formed_anew_body_thief", "p2_b2_18_master_formed_anew_body_thief")?,
        optional: exact_bool(map, "optional", "p2_b2_18_master_formed_anew_body_thief")?,
        p2_b2_18_version: exact_version_eq(map, "p2_b2_18_version", 1, "p2_b2_18_master_formed_anew_body_thief")?,
    })
}

// ---------------------------------------------------------------------------
// Unified Neutral Opcode Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "spec")]
pub enum LegacyP2CustomOpCSpec {
    P2B240StraxGrenades(P2B240StraxGrenadesSpec),
    P2B327ExplosionOfRiches(P2B327ExplosionOfRichesSpec),
    P2B245PrisonersDilemmaSecretChoice(P2B245PrisonersDilemmaSecretChoiceSpec),
    P2B330MuzzioLookX(P2B330MuzzioLookXSpec),
    P2B247AshcloudPhoenixReturnFaceDown(P2B247AshcloudPhoenixReturnFaceDownSpec),
    P2B607Pyrophobia(P2B607PyrophobiaSpec),
    P2B202MedKitActivate(P2B202MedKitActivateSpec),
    P2B113DuskLegionSergeantGrantPersist(P2B113DuskLegionSergeantGrantPersistSpec),
    P2B350SizzlingSoloist(P2B350SizzlingSoloistSpec),
    P2B513VowToErebor(P2B513VowToEreborSpec),
    P2B524Thwip(P2B524ThwipSpec),
    P2B114PrydwenKnightToken(P2B114PrydwenKnightTokenSpec),
    P2B731PackMastiff(P2B731PackMastiffSpec),
    P2B210BlinkShuffleInvestigate(P2B210BlinkShuffleInvestigateSpec),
    P2B210BlinkAlienAngelToken(P2B210BlinkAlienAngelTokenSpec),
    P2B652MoonlightHunt(P2B652MoonlightHuntSpec),
    P2B539LeosGuidance(P2B539LeosGuidanceSpec),
    P2B212DeathInHeavenReanimateCybermen(P2B212DeathInHeavenReanimateCybermenSpec),
    P2B125PerceptionBobbleheadLookCast(P2B125PerceptionBobbleheadLookCastSpec),
    P2B548EarthRumble(P2B548EarthRumbleSpec),
    P2B217CurseOfFenricCh2(P2B217CurseOfFenricCh2Spec),
    P2B217CurseOfFenricCh1(P2B217CurseOfFenricCh1Spec),
    P2B204InnocuousResearcherParley(P2B204InnocuousResearcherParleySpec),
    P2B204InnocuousResearcherEndStep(P2B204InnocuousResearcherEndStepSpec),
    P2B318TrapTheTrespassers(P2B318TrapTheTrespassersSpec),
    P2B731WakerootElemental(P2B731WakerootElementalSpec),
    P2B705AetherGust(P2B705AetherGustSpec),
    P2B517ScoutTheCityChooseOne(P2B517ScoutTheCityChooseOneSpec),
    P2B730GrowthCycle(P2B730GrowthCycleSpec),
    P2B502AllHallowsEveExile(P2B502AllHallowsEveExileSpec),
    P2B215RassilonUpkeep(P2B215RassilonUpkeepSpec),
    P2B633UglukDies(P2B633UglukDiesSpec),
    P2B544RazorRings(P2B544RazorRingsSpec),
    P2B522PantherPounce(P2B522PantherPounceSpec),
    P2B723RiddleOfLightning(P2B723RiddleOfLightningSpec),
    P2B535Wisecrack(P2B535WisecrackSpec),
    P2B623MisthiossFury(P2B623MisthiossFurySpec),
    P2B640TandemTakedown(P2B640TandemTakedownSpec),
    P2B307GylwainEtbRole(P2B307GylwainEtbRoleSpec),
    P2B218MasterFormedAnewBodyThief(P2B218MasterFormedAnewBodyThiefSpec),
}

pub fn parse_p2_legacy_c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LegacyP2CustomOpCSpec> {
    require_schema_v6(schema_version, "w8_p2_legacy_c")?;
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_p2_legacy_c node must be a JSON object"))?;
    let op = exact_nonempty_str(map, "op", "w8_p2_legacy_c")?;
    match op.as_str() {
        "p2_b2_40_strax_grenades" => Ok(LegacyP2CustomOpCSpec::P2B240StraxGrenades(parse_p2_b2_40_strax_grenades_spec(schema_version, value)?)),
        "p2_b3_27_explosion_of_riches" => Ok(LegacyP2CustomOpCSpec::P2B327ExplosionOfRiches(parse_p2_b3_27_explosion_of_riches_spec(schema_version, value)?)),
        "p2_b2_45_prisoners_dilemma_secret_choice" => Ok(LegacyP2CustomOpCSpec::P2B245PrisonersDilemmaSecretChoice(parse_p2_b2_45_prisoners_dilemma_secret_choice_spec(schema_version, value)?)),
        "p2_b3_30_muzzio_look_x" => Ok(LegacyP2CustomOpCSpec::P2B330MuzzioLookX(parse_p2_b3_30_muzzio_look_x_spec(schema_version, value)?)),
        "p2_b2_47_ashcloud_phoenix_return_face_down" => Ok(LegacyP2CustomOpCSpec::P2B247AshcloudPhoenixReturnFaceDown(parse_p2_b2_47_ashcloud_phoenix_return_face_down_spec(schema_version, value)?)),
        "p2_b6_07_pyrophobia" => Ok(LegacyP2CustomOpCSpec::P2B607Pyrophobia(parse_p2_b6_07_pyrophobia_spec(schema_version, value)?)),
        "p2_b2_02_med_kit_activate" => Ok(LegacyP2CustomOpCSpec::P2B202MedKitActivate(parse_p2_b2_02_med_kit_activate_spec(schema_version, value)?)),
        "p2_b1_13_dusk_legion_sergeant_grant_persist" => Ok(LegacyP2CustomOpCSpec::P2B113DuskLegionSergeantGrantPersist(parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(schema_version, value)?)),
        "p2_b3_50_sizzling_soloist" => Ok(LegacyP2CustomOpCSpec::P2B350SizzlingSoloist(parse_p2_b3_50_sizzling_soloist_spec(schema_version, value)?)),
        "p2_b5_13_vow_to_erebor" => Ok(LegacyP2CustomOpCSpec::P2B513VowToErebor(parse_p2_b5_13_vow_to_erebor_spec(schema_version, value)?)),
        "p2_b5_24_thwip" => Ok(LegacyP2CustomOpCSpec::P2B524Thwip(parse_p2_b5_24_thwip_spec(schema_version, value)?)),
        "p2_b1_14_prydwen_knight_token" => Ok(LegacyP2CustomOpCSpec::P2B114PrydwenKnightToken(parse_p2_b1_14_prydwen_knight_token_spec(schema_version, value)?)),
        "p2_b7_31_pack_mastiff" => Ok(LegacyP2CustomOpCSpec::P2B731PackMastiff(parse_p2_b7_31_pack_mastiff_spec(schema_version, value)?)),
        "p2_b2_10_blink_shuffle_investigate" => Ok(LegacyP2CustomOpCSpec::P2B210BlinkShuffleInvestigate(parse_p2_b2_10_blink_shuffle_investigate_spec(schema_version, value)?)),
        "p2_b2_10_blink_alien_angel_token" => Ok(LegacyP2CustomOpCSpec::P2B210BlinkAlienAngelToken(parse_p2_b2_10_blink_alien_angel_token_spec(schema_version, value)?)),
        "p2_b6_52_moonlight_hunt" => Ok(LegacyP2CustomOpCSpec::P2B652MoonlightHunt(parse_p2_b6_52_moonlight_hunt_spec(schema_version, value)?)),
        "p2_b5_39_leos_guidance" => Ok(LegacyP2CustomOpCSpec::P2B539LeosGuidance(parse_p2_b5_39_leos_guidance_spec(schema_version, value)?)),
        "p2_b2_12_death_in_heaven_reanimate_cybermen" => Ok(LegacyP2CustomOpCSpec::P2B212DeathInHeavenReanimateCybermen(parse_p2_b2_12_death_in_heaven_reanimate_cybermen_spec(schema_version, value)?)),
        "p2_b1_25_perception_bobblehead_look_cast" => Ok(LegacyP2CustomOpCSpec::P2B125PerceptionBobbleheadLookCast(parse_p2_b1_25_perception_bobblehead_look_cast_spec(schema_version, value)?)),
        "p2_b5_48_earth_rumble" => Ok(LegacyP2CustomOpCSpec::P2B548EarthRumble(parse_p2_b5_48_earth_rumble_spec(schema_version, value)?)),
        "p2_b2_17_curse_of_fenric_ch2" => Ok(LegacyP2CustomOpCSpec::P2B217CurseOfFenricCh2(parse_p2_b2_17_curse_of_fenric_ch2_spec(schema_version, value)?)),
        "p2_b2_17_curse_of_fenric_ch1" => Ok(LegacyP2CustomOpCSpec::P2B217CurseOfFenricCh1(parse_p2_b2_17_curse_of_fenric_ch1_spec(schema_version, value)?)),
        "p2_b2_04_innocuous_researcher_parley" => Ok(LegacyP2CustomOpCSpec::P2B204InnocuousResearcherParley(parse_p2_b2_04_innocuous_researcher_parley_spec(schema_version, value)?)),
        "p2_b2_04_innocuous_researcher_end_step" => Ok(LegacyP2CustomOpCSpec::P2B204InnocuousResearcherEndStep(parse_p2_b2_04_innocuous_researcher_end_step_spec(schema_version, value)?)),
        "p2_b3_18_trap_the_trespassers" => Ok(LegacyP2CustomOpCSpec::P2B318TrapTheTrespassers(parse_p2_b3_18_trap_the_trespassers_spec(schema_version, value)?)),
        "p2_b7_31_wakeroot_elemental" => Ok(LegacyP2CustomOpCSpec::P2B731WakerootElemental(parse_p2_b7_31_wakeroot_elemental_spec(schema_version, value)?)),
        "p2_b7_05_aether_gust" => Ok(LegacyP2CustomOpCSpec::P2B705AetherGust(parse_p2_b7_05_aether_gust_spec(schema_version, value)?)),
        "p2_b5_17_scout_the_city_choose_one" => Ok(LegacyP2CustomOpCSpec::P2B517ScoutTheCityChooseOne(parse_p2_b5_17_scout_the_city_choose_one_spec(schema_version, value)?)),
        "p2_b7_30_growth_cycle" => Ok(LegacyP2CustomOpCSpec::P2B730GrowthCycle(parse_p2_b7_30_growth_cycle_spec(schema_version, value)?)),
        "p2_b5_02_all_hallows_eve_exile" => Ok(LegacyP2CustomOpCSpec::P2B502AllHallowsEveExile(parse_p2_b5_02_all_hallows_eve_exile_spec(schema_version, value)?)),
        "p2_b2_15_rassilon_upkeep" => Ok(LegacyP2CustomOpCSpec::P2B215RassilonUpkeep(parse_p2_b2_15_rassilon_upkeep_spec(schema_version, value)?)),
        "p2_b6_33_ugluk_dies" => Ok(LegacyP2CustomOpCSpec::P2B633UglukDies(parse_p2_b6_33_ugluk_dies_spec(schema_version, value)?)),
        "p2_b5_44_razor_rings" => Ok(LegacyP2CustomOpCSpec::P2B544RazorRings(parse_p2_b5_44_razor_rings_spec(schema_version, value)?)),
        "p2_b5_22_panther_pounce" => Ok(LegacyP2CustomOpCSpec::P2B522PantherPounce(parse_p2_b5_22_panther_pounce_spec(schema_version, value)?)),
        "p2_b7_23_riddle_of_lightning" => Ok(LegacyP2CustomOpCSpec::P2B723RiddleOfLightning(parse_p2_b7_23_riddle_of_lightning_spec(schema_version, value)?)),
        "p2_b5_35_wisecrack" => Ok(LegacyP2CustomOpCSpec::P2B535Wisecrack(parse_p2_b5_35_wisecrack_spec(schema_version, value)?)),
        "p2_b6_23_misthioss_fury" => Ok(LegacyP2CustomOpCSpec::P2B623MisthiossFury(parse_p2_b6_23_misthioss_fury_spec(schema_version, value)?)),
        "p2_b6_40_tandem_takedown" => Ok(LegacyP2CustomOpCSpec::P2B640TandemTakedown(parse_p2_b6_40_tandem_takedown_spec(schema_version, value)?)),
        "p2_b3_07_gylwain_etb_role" => Ok(LegacyP2CustomOpCSpec::P2B307GylwainEtbRole(parse_p2_b3_07_gylwain_etb_role_spec(schema_version, value)?)),
        "p2_b2_18_master_formed_anew_body_thief" => Ok(LegacyP2CustomOpCSpec::P2B218MasterFormedAnewBodyThief(parse_p2_b2_18_master_formed_anew_body_thief_spec(schema_version, value)?)),
        other => Err(LoweringError::native(format!(
            "w8_p2_legacy_c does not handle opcode {other:?}"
        ))),
    }
}

pub fn is_p2_legacy_c_opcode(op: &str) -> bool {
    matches!(
        op,
        "p2_b2_40_strax_grenades" |
        "p2_b3_27_explosion_of_riches" |
        "p2_b2_45_prisoners_dilemma_secret_choice" |
        "p2_b3_30_muzzio_look_x" |
        "p2_b2_47_ashcloud_phoenix_return_face_down" |
        "p2_b6_07_pyrophobia" |
        "p2_b2_02_med_kit_activate" |
        "p2_b1_13_dusk_legion_sergeant_grant_persist" |
        "p2_b3_50_sizzling_soloist" |
        "p2_b5_13_vow_to_erebor" |
        "p2_b5_24_thwip" |
        "p2_b1_14_prydwen_knight_token" |
        "p2_b7_31_pack_mastiff" |
        "p2_b2_10_blink_shuffle_investigate" |
        "p2_b2_10_blink_alien_angel_token" |
        "p2_b6_52_moonlight_hunt" |
        "p2_b5_39_leos_guidance" |
        "p2_b2_12_death_in_heaven_reanimate_cybermen" |
        "p2_b1_25_perception_bobblehead_look_cast" |
        "p2_b5_48_earth_rumble" |
        "p2_b2_17_curse_of_fenric_ch2" |
        "p2_b2_17_curse_of_fenric_ch1" |
        "p2_b2_04_innocuous_researcher_parley" |
        "p2_b2_04_innocuous_researcher_end_step" |
        "p2_b3_18_trap_the_trespassers" |
        "p2_b7_31_wakeroot_elemental" |
        "p2_b7_05_aether_gust" |
        "p2_b5_17_scout_the_city_choose_one" |
        "p2_b7_30_growth_cycle" |
        "p2_b5_02_all_hallows_eve_exile" |
        "p2_b2_15_rassilon_upkeep" |
        "p2_b6_33_ugluk_dies" |
        "p2_b5_44_razor_rings" |
        "p2_b5_22_panther_pounce" |
        "p2_b7_23_riddle_of_lightning" |
        "p2_b5_35_wisecrack" |
        "p2_b6_23_misthioss_fury" |
        "p2_b6_40_tandem_takedown" |
        "p2_b3_07_gylwain_etb_role" |
        "p2_b2_18_master_formed_anew_body_thief"
    )
}

// ---------------------------------------------------------------------------
// Unit Tests (10 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_rejects_schema_version_below_6() {
        let node = json!({"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 1, "player": "$controller"});
        assert!(parse_p2_legacy_c_spec(5, &node).is_err());
        assert!(parse_p2_b2_40_strax_grenades_spec(0, &node).is_err());
    }

    #[test]
    fn test_parses_player_scoped_legacy_op_and_roundtrips() {
        let node = json!({"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 1, "player": "$controller"});
        let parsed = parse_p2_b2_40_strax_grenades_spec(6, &node).expect("valid spec");
        assert_eq!(parsed.player, "$controller");
        assert_eq!(parsed.p2_b2_39_version, 1);
        let back = serde_json::to_value(&parsed).expect("serialize");
        assert_eq!(back, node);
    }

    #[test]
    fn test_parses_secret_choice_multi_damage_spec() {
        let node = json!({
            "all_silence_damage": 4,
            "all_snitch_damage": 8,
            "mixed_silence_damage": 12,
            "op": "p2_b2_45_prisoners_dilemma_secret_choice",
            "p2_b2_45_version": 1,
            "player": "$controller"
        });
        let parsed = parse_p2_b2_45_prisoners_dilemma_secret_choice_spec(6, &node).expect("valid");
        assert_eq!(parsed.all_silence_damage, 4);
        assert_eq!(parsed.all_snitch_damage, 8);
        assert_eq!(parsed.mixed_silence_damage, 12);
    }

    #[test]
    fn test_parses_token_creation_with_characteristics() {
        let node = json!({
            "characteristics": {
                "colors": ["W"],
                "keywords": [],
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature — Human Knight"
            },
            "name": "Human Knight Token",
            "op": "p2_b1_14_prydwen_knight_token",
            "p2_b1_14_version": 1,
            "quantity": 1
        });
        let parsed = parse_p2_b1_14_prydwen_knight_token_spec(6, &node).expect("valid");
        assert_eq!(parsed.quantity, 1);
        assert_eq!(parsed.characteristics.colors, vec!["W".to_owned()]);
        assert_eq!(parsed.characteristics.power, "2");
        assert_eq!(parsed.characteristics.toughness, "2");
    }

    #[test]
    fn test_parses_modal_choice_list_spec() {
        let node = json!({
            "modes": ["look_around", "bring_down"],
            "op": "p2_b5_17_scout_the_city_choose_one",
            "p2_b5_17_version": 1,
            "player": "$controller"
        });
        let parsed = parse_p2_b5_17_scout_the_city_choose_one_spec(6, &node).expect("valid");
        assert_eq!(parsed.modes.len(), 2);
        assert_eq!(parsed.modes[0], "look_around");
    }

    #[test]
    fn test_parses_optional_counter_life_scry_and_damage_specs() {
        let n1 = json!({
            "counter": "takeover",
            "op": "p2_b2_18_master_formed_anew_body_thief",
            "optional": true,
            "p2_b2_18_version": 1
        });
        let s1 = parse_p2_b2_18_master_formed_anew_body_thief_spec(6, &n1).expect("valid");
        assert!(s1.optional);
        assert_eq!(s1.counter, "takeover");
        let n2 = json!({
            "count": 1,
            "life_loss": 2,
            "op": "p2_b2_15_rassilon_upkeep",
            "p2_b2_15_version": 1
        });
        let s2 = parse_p2_b2_15_rassilon_upkeep_spec(6, &n2).expect("valid");
        assert_eq!(s2.count, 1);
        assert_eq!(s2.life_loss, 2);
        let n3 = json!({
            "op": "p2_b7_23_riddle_of_lightning",
            "p2_b7_23_version": 1,
            "player": "$controller",
            "scry_amount": 3
        });
        let s3 = parse_p2_b7_23_riddle_of_lightning_spec(6, &n3).expect("valid");
        assert_eq!(s3.scry_amount, 3);
        let n4 = json!({
            "damage": 4,
            "op": "p2_b5_44_razor_rings",
            "p2_b5_44_version": 1,
            "player": "$controller"
        });
        let s4 = parse_p2_b5_44_razor_rings_spec(6, &n4).expect("valid");
        assert_eq!(s4.damage, 4);
    }

    #[test]
    fn test_rejects_extra_unknown_key() {
        let node = json!({
            "op": "p2_b2_40_strax_grenades",
            "p2_b2_39_version": 1,
            "player": "$controller",
            "extra": true
        });
        assert!(parse_p2_legacy_c_spec(6, &node).is_err());
        assert!(serde_json::from_value::<P2B240StraxGrenadesSpec>(node).is_err());
    }

    #[test]
    fn test_rejects_missing_required_key() {
        let node = json!({"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 1});
        assert!(parse_p2_b2_40_strax_grenades_spec(6, &node).is_err());
    }

    #[test]
    fn test_rejects_wrong_version_empty_string_and_zero_quantity() {
        let bad_ver = json!({"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 2, "player": "$controller"});
        assert!(parse_p2_b2_40_strax_grenades_spec(6, &bad_ver).is_err());
        let empty_player = json!({"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 1, "player": "  "});
        assert!(parse_p2_b2_40_strax_grenades_spec(6, &empty_player).is_err());
        let zero_qty = json!({"name": "Alien Angel Token", "op": "p2_b2_10_blink_alien_angel_token", "p2_b2_10_version": 1, "quantity": 0});
        assert!(parse_p2_b2_10_blink_alien_angel_token_spec(6, &zero_qty).is_err());
    }

    #[test]
    fn test_all_40_corpus_nodes_dispatch_cleanly() {
        let samples = vec![
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_40_strax_grenades", "p2_b2_39_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b3_27_explosion_of_riches", "p2_b3_27_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"all_silence_damage": 4, "all_snitch_damage": 8, "mixed_silence_damage": 12, "op": "p2_b2_45_prisoners_dilemma_secret_choice", "p2_b2_45_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b3_30_muzzio_look_x", "p2_b3_30_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_47_ashcloud_phoenix_return_face_down", "p2_b2_47_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b6_07_pyrophobia", "p2_b6_07_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_02_med_kit_activate", "p2_b2_02_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"keyword": "Persist", "op": "p2_b1_13_dusk_legion_sergeant_grant_persist", "p2_b1_13_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b3_50_sizzling_soloist", "p2_b3_50_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_13_vow_to_erebor", "p2_b5_13_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_24_thwip", "p2_b5_24_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"characteristics": {"colors": ["W"], "keywords": [], "power": "2", "toughness": "2", "type_line": "Token Creature — Human Knight"}, "name": "Human Knight Token", "op": "p2_b1_14_prydwen_knight_token", "p2_b1_14_version": 1, "quantity": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b7_31_pack_mastiff", "p2_b7_31_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_10_blink_shuffle_investigate", "p2_b2_10_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"name": "Alien Angel Token", "op": "p2_b2_10_blink_alien_angel_token", "p2_b2_10_version": 1, "quantity": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b6_52_moonlight_hunt", "p2_b6_52_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_39_leos_guidance", "p2_b5_39_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_12_death_in_heaven_reanimate_cybermen", "p2_b2_12_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"max_mana_value": 3, "op": "p2_b1_25_perception_bobblehead_look_cast", "p2_b1_25_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"earthbend_amount": 2, "op": "p2_b5_48_earth_rumble", "p2_b5_48_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_17_curse_of_fenric_ch2", "p2_b2_17_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_17_curse_of_fenric_ch1", "p2_b2_17_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_04_innocuous_researcher_parley", "p2_b2_04_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b2_04_innocuous_researcher_end_step", "optional": true, "p2_b2_04_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b3_18_trap_the_trespassers", "p2_b3_18_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b7_31_wakeroot_elemental", "p2_b7_31_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b7_05_aether_gust", "p2_b7_05_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"modes": ["look_around", "bring_down"], "op": "p2_b5_17_scout_the_city_choose_one", "p2_b5_17_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b7_30_growth_cycle", "p2_b7_30_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_02_all_hallows_eve_exile", "p2_b5_02_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"count": 1, "life_loss": 2, "op": "p2_b2_15_rassilon_upkeep", "p2_b2_15_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b6_33_ugluk_dies", "p2_b6_33_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"damage": 4, "op": "p2_b5_44_razor_rings", "p2_b5_44_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_22_panther_pounce", "p2_b5_22_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b7_23_riddle_of_lightning", "p2_b7_23_version": 1, "player": "$controller", "scry_amount": 3}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b5_35_wisecrack", "p2_b5_35_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b6_23_misthioss_fury", "p2_b6_23_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b6_40_tandem_takedown", "p2_b6_40_version": 1, "player": "$controller"}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"op": "p2_b3_07_gylwain_etb_role", "p2_b3_07_version": 1}"#).expect("sample json"),
            serde_json::from_str::<Value>(r#"{"counter": "takeover", "op": "p2_b2_18_master_formed_anew_body_thief", "optional": true, "p2_b2_18_version": 1}"#).expect("sample json"),
        ];
        assert_eq!(samples.len(), 40);
        for sample in &samples {
            let op = sample.get("op").and_then(Value::as_str).expect("op");
            assert!(is_p2_legacy_c_opcode(op), "missing predicate for {op}");
            let parsed = parse_p2_legacy_c_spec(6, sample).expect("dispatch parse");
            let _ = serde_json::to_value(&parsed).expect("serialize enum");
        }
        assert!(!is_p2_legacy_c_opcode("unknown_legacy_op"));
    }
}
