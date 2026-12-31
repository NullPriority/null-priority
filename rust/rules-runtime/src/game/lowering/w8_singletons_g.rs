//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 `1`-card (`singleton`)
//! `blocked_native` opcode families starting with letters `U–Z` (by card name)
//! mined from `np_project_v6_wave7_final/results.jsonl` (skipping any opcode or
//! marker already covered in existing `w8_*.rs` modules), joined against
//! `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8q_06_singletons_g.json`).
//!
//! Covered singleton families (15 total blocked_native findings across 15 unique cards):
//! 1. `draw_if_opponent_cast_colors_this_turn` (Veil of Summer) -> `DrawIfOpponentCastColorsThisTurnSpec`
//! 2. `secret_number_extremes` (Wheel of Misfortune) -> `SecretNumberExtremesSpec`
//! 3. `look_random_hand_card` (Urza's Bauble) -> `LookRandomHandCardSpec`
//! 4. `first_cast_random_opponent_damage` (Vial Smasher the Fierce) -> `FirstCastRandomOpponentDamageSpec`
//! 5. `rad_two_or_proliferate` (Vexing Radgull) -> `RadTwoOrProliferateSpec`
//! 6. `loot_committed_spell_discard_life` (Vohar, Vodalian Desecrator) -> `LootCommittedSpellDiscardLifeSpec`
//! 7. `choose_untap_creature` (White Plume Adventurer) -> `ChooseUntapCreatureSpec`
//! 8. `land_search_recipient` (Yavimaya Dryad) -> `LandSearchRecipientSpec`
//! 9. `offer_revealed_top_copy` (Vesuvan Drifter) -> `OfferRevealedTopCopySpec`
//! 10. `offer_dies_distribute_source_counters` (Vastwood Hydra) -> `OfferDiesDistributeSourceCountersSpec`
//! 11. `grant_equipped_and_controlled_subtype_keyword_eot` (Wand of Orcus) -> `GrantEquippedAndControlledSubtypeKeywordEotSpec`
//! 12. `protect_stack_spell_from_counter` (Vexing Shusher) -> `ProtectStackSpellFromCounterSpec`
//! 13. `put_counters_on_convoke_payers` (Venerated Loxodon) -> `PutCountersOnConvokePayersSpec`
//! 14. `schedule_additional_end_step` (Y'shtola Rhul) -> `ScheduleAdditionalEndStepSpec`
//! 15. `grant_damaged_player_graveyard_creature_cast` (Whispersteel Dagger) -> `GrantDamagedPlayerGraveyardCreatureCastSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_g;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - `"draw_if_opponent_cast_colors_this_turn"` => `super::w8_singletons_g::parse_draw_if_opponent_cast_colors_this_turn_spec(ctx.schema_version, node)`
//!      - `"secret_number_extremes"` => `super::w8_singletons_g::parse_secret_number_extremes_spec(ctx.schema_version, node)`
//!      - `"look_random_hand_card"` => `super::w8_singletons_g::parse_look_random_hand_card_spec(ctx.schema_version, node)`
//!      - `"first_cast_random_opponent_damage"` => `super::w8_singletons_g::parse_first_cast_random_opponent_damage_spec(ctx.schema_version, node)`
//!      - `"rad_two_or_proliferate"` => `super::w8_singletons_g::parse_rad_two_or_proliferate_spec(ctx.schema_version, node)`
//!      - `"loot_committed_spell_discard_life"` => `super::w8_singletons_g::parse_loot_committed_spell_discard_life_spec(ctx.schema_version, node)`
//!      - `"choose_untap_creature"` => `super::w8_singletons_g::parse_choose_untap_creature_spec(ctx.schema_version, node)`
//!      - `"land_search_recipient"` => `super::w8_singletons_g::parse_land_search_recipient_spec(ctx.schema_version, node)`
//!      - `"offer_revealed_top_copy"` => `super::w8_singletons_g::parse_offer_revealed_top_copy_spec(ctx.schema_version, node)`
//!      - `"offer_dies_distribute_source_counters"` => `super::w8_singletons_g::parse_offer_dies_distribute_source_counters_spec(ctx.schema_version, node)`
//!      - `"grant_equipped_and_controlled_subtype_keyword_eot"` => `super::w8_singletons_g::parse_grant_equipped_and_controlled_subtype_keyword_eot_spec(ctx.schema_version, node)`
//!      - `"protect_stack_spell_from_counter"` => `super::w8_singletons_g::parse_protect_stack_spell_from_counter_spec(ctx.schema_version, node)`
//!      - `"put_counters_on_convoke_payers"` => `super::w8_singletons_g::parse_put_counters_on_convoke_payers_spec(ctx.schema_version, node)`
//!      - `"schedule_additional_end_step"` => `super::w8_singletons_g::parse_schedule_additional_end_step_spec(ctx.schema_version, node)`
//!      - `"grant_damaged_player_graveyard_creature_cast"` => `super::w8_singletons_g::parse_grant_damaged_player_graveyard_creature_cast_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_G_SCHEMA_VERSION: u16 = 6;

const DRAW_IF_OPP_CAST_COLORS_KEYS: &[&str] = &[
    "colors",
    "op",
    "player",
    "spell_color_history_version",
];

const SECRET_NUMBER_EXTREMES_KEYS: &[&str] = &["count", "op", "player", "schema_version"];

const LOOK_RANDOM_HAND_CARD_KEYS: &[&str] = &["op", "player"];

const FIRST_CAST_RANDOM_OPP_DAMAGE_KEYS: &[&str] = &["amount", "op", "schema_version", "source"];

const RAD_TWO_OR_PROLIFERATE_KEYS: &[&str] = &[
    "amount",
    "op",
    "player",
    "rad_or_proliferate_version",
];

const LOOT_COMMITTED_SPELL_DISCARD_LIFE_KEYS: &[&str] = &["op", "player", "schema_version"];

const CHOOSE_UNTAP_CREATURE_KEYS: &[&str] = &["op", "player", "upkeep_dungeon_untap_version"];

const LAND_SEARCH_RECIPIENT_KEYS: &[&str] = &[
    "land_search_recipient",
    "land_search_recipient_version",
    "op",
];
const LAND_SEARCH_RECIPIENT_INNER_KEYS: &[&str] = &[
    "controller",
    "land_subtype",
    "optional",
    "tapped",
    "target_player",
];

const OFFER_REVEALED_TOP_COPY_KEYS: &[&str] = &[
    "add_keyword",
    "duration",
    "model",
    "op",
    "player",
    "receiver",
    "schema_version",
];

const OFFER_DIES_DISTRIBUTE_SOURCE_COUNTERS_KEYS: &[&str] = &[
    "amount",
    "counter_snapshot",
    "dies_distribute_source_counters",
    "dies_distribute_source_counters_version",
    "op",
    "player",
    "source",
];
const DIES_DISTRIBUTE_INNER_KEYS: &[&str] = &["controller_relation", "counter_name", "optional"];

const GRANT_EQUIPPED_SUBTYPE_KEYWORD_EOT_KEYS: &[&str] = &[
    "card",
    "controller",
    "duration",
    "equipped_combat_subtype_deathtouch_version",
    "keyword",
    "op",
    "subtype",
];

const PROTECT_STACK_SPELL_FROM_COUNTER_KEYS: &[&str] = &["op", "schema_version", "stack"];

const PUT_COUNTERS_ON_CONVOKE_PAYERS_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "etb_counter_on_convoke_payers_version",
    "op",
];

const SCHEDULE_ADDITIONAL_END_STEP_KEYS: &[&str] = &["op", "schema_version"];

const GRANT_DAMAGED_PLAYER_GY_CREATURE_CAST_KEYS: &[&str] = &[
    "card_types_any",
    "duration",
    "equipped_combat_damage_gy_cast_version",
    "op",
    "player",
    "spend_mana_as_any_color",
    "target_player",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_G_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_G_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_u16_positive(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    let v = u16::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {n}")))?;
    if v == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be positive"
        )));
    }
    Ok(v)
}

fn exact_u32_positive(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    let v = u32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {n}")))?;
    if v == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be positive"
        )));
    }
    Ok(v)
}

fn exact_expected_u16(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let v = exact_u16_positive(map, key, label)?;
    if v != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {v}"
        )));
    }
    Ok(v)
}

// ---------------------------------------------------------------------------
// 1. draw_if_opponent_cast_colors_this_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawIfOpponentCastColorsThisTurnSpec {
    pub op: String,
    pub player: String,
    pub colors: Vec<String>,
    pub spell_color_history_version: u16,
}

pub fn parse_draw_if_opponent_cast_colors_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawIfOpponentCastColorsThisTurnSpec> {
    let label = "draw_if_opponent_cast_colors_this_turn";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DRAW_IF_OPP_CAST_COLORS_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let colors = exact_str_list(map, "colors", label)?;
    if colors.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.colors must be non-empty"
        )));
    }
    for color in &colors {
        if !matches!(color.as_str(), "W" | "U" | "B" | "R" | "G") {
            return Err(LoweringError::native(format!(
                "{label}.colors contains unsupported color {color:?}"
            )));
        }
    }
    Ok(DrawIfOpponentCastColorsThisTurnSpec {
        op,
        player: exact_nonempty_str(map, "player", label)?,
        colors,
        spell_color_history_version: exact_expected_u16(
            map,
            "spell_color_history_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 2. secret_number_extremes
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SecretNumberExtremesSpec {
    pub op: String,
    pub player: String,
    pub count: u32,
    pub schema_version: u16,
}

pub fn parse_secret_number_extremes_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SecretNumberExtremesSpec> {
    let label = "secret_number_extremes";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SECRET_NUMBER_EXTREMES_KEYS, label)?;
    Ok(SecretNumberExtremesSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        count: exact_u32_positive(map, "count", label)?,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 3. look_random_hand_card
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookRandomHandCardSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_look_random_hand_card_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LookRandomHandCardSpec> {
    let label = "look_random_hand_card";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, LOOK_RANDOM_HAND_CARD_KEYS, label)?;
    Ok(LookRandomHandCardSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
    })
}

// ---------------------------------------------------------------------------
// 4. first_cast_random_opponent_damage
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FirstCastRandomOpponentDamageSpec {
    pub op: String,
    pub amount: String,
    pub source: String,
    pub schema_version: u16,
}

pub fn parse_first_cast_random_opponent_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FirstCastRandomOpponentDamageSpec> {
    let label = "first_cast_random_opponent_damage";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, FIRST_CAST_RANDOM_OPP_DAMAGE_KEYS, label)?;
    Ok(FirstCastRandomOpponentDamageSpec {
        op: exact_op(map, label, label)?,
        amount: exact_nonempty_str(map, "amount", label)?,
        source: exact_nonempty_str(map, "source", label)?,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. rad_two_or_proliferate
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RadTwoOrProliferateSpec {
    pub op: String,
    pub player: String,
    pub amount: u32,
    pub rad_or_proliferate_version: u16,
}

pub fn parse_rad_two_or_proliferate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RadTwoOrProliferateSpec> {
    let label = "rad_two_or_proliferate";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RAD_TWO_OR_PROLIFERATE_KEYS, label)?;
    Ok(RadTwoOrProliferateSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        amount: exact_u32_positive(map, "amount", label)?,
        rad_or_proliferate_version: exact_expected_u16(
            map,
            "rad_or_proliferate_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 6. loot_committed_spell_discard_life
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LootCommittedSpellDiscardLifeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_loot_committed_spell_discard_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LootCommittedSpellDiscardLifeSpec> {
    let label = "loot_committed_spell_discard_life";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, LOOT_COMMITTED_SPELL_DISCARD_LIFE_KEYS, label)?;
    Ok(LootCommittedSpellDiscardLifeSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 7. choose_untap_creature
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseUntapCreatureSpec {
    pub op: String,
    pub player: String,
    pub upkeep_dungeon_untap_version: u16,
}

pub fn parse_choose_untap_creature_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseUntapCreatureSpec> {
    let label = "choose_untap_creature";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_UNTAP_CREATURE_KEYS, label)?;
    Ok(ChooseUntapCreatureSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        upkeep_dungeon_untap_version: exact_expected_u16(
            map,
            "upkeep_dungeon_untap_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 8. land_search_recipient
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearchRecipientInnerSpec {
    pub controller: String,
    pub land_subtype: String,
    pub optional: bool,
    pub tapped: bool,
    pub target_player: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearchRecipientSpec {
    pub op: String,
    pub land_search_recipient: LandSearchRecipientInnerSpec,
    pub land_search_recipient_version: u16,
}

pub fn parse_land_search_recipient_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LandSearchRecipientSpec> {
    let label = "land_search_recipient";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, LAND_SEARCH_RECIPIENT_KEYS, label)?;
    let inner_val = map.get("land_search_recipient").ok_or_else(|| {
        LoweringError::native(format!("{label}.land_search_recipient is required"))
    })?;
    let inner_map = expect_exact_object(
        inner_val,
        LAND_SEARCH_RECIPIENT_INNER_KEYS,
        "land_search_recipient.land_search_recipient",
    )?;
    let inner = LandSearchRecipientInnerSpec {
        controller: exact_nonempty_str(
            inner_map,
            "controller",
            "land_search_recipient.land_search_recipient",
        )?,
        land_subtype: exact_nonempty_str(
            inner_map,
            "land_subtype",
            "land_search_recipient.land_search_recipient",
        )?,
        optional: exact_bool(
            inner_map,
            "optional",
            "land_search_recipient.land_search_recipient",
        )?,
        tapped: exact_bool(
            inner_map,
            "tapped",
            "land_search_recipient.land_search_recipient",
        )?,
        target_player: exact_nonempty_str(
            inner_map,
            "target_player",
            "land_search_recipient.land_search_recipient",
        )?,
    };
    Ok(LandSearchRecipientSpec {
        op: exact_op(map, label, label)?,
        land_search_recipient: inner,
        land_search_recipient_version: exact_expected_u16(
            map,
            "land_search_recipient_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 9. offer_revealed_top_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferRevealedTopCopySpec {
    pub op: String,
    pub player: String,
    pub receiver: String,
    pub model: String,
    pub add_keyword: String,
    pub duration: String,
    pub schema_version: u16,
}

pub fn parse_offer_revealed_top_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferRevealedTopCopySpec> {
    let label = "offer_revealed_top_copy";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, OFFER_REVEALED_TOP_COPY_KEYS, label)?;
    let model = exact_nonempty_str(map, "model", label)?;
    if model != "revealed_library_top_creature" {
        return Err(LoweringError::native(format!(
            "{label}.model must be \"revealed_library_top_creature\", got {model:?}"
        )));
    }
    let duration = exact_nonempty_str(map, "duration", label)?;
    if duration != "until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "{label}.duration must be \"until_end_of_turn\", got {duration:?}"
        )));
    }
    Ok(OfferRevealedTopCopySpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        receiver: exact_nonempty_str(map, "receiver", label)?,
        model,
        add_keyword: exact_nonempty_str(map, "add_keyword", label)?,
        duration,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 10. offer_dies_distribute_source_counters
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesDistributeSourceCountersInnerSpec {
    pub controller_relation: String,
    pub counter_name: String,
    pub optional: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferDiesDistributeSourceCountersSpec {
    pub op: String,
    pub player: String,
    pub source: String,
    pub amount: String,
    pub counter_snapshot: String,
    pub dies_distribute_source_counters: DiesDistributeSourceCountersInnerSpec,
    pub dies_distribute_source_counters_version: u16,
}

pub fn parse_offer_dies_distribute_source_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferDiesDistributeSourceCountersSpec> {
    let label = "offer_dies_distribute_source_counters";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, OFFER_DIES_DISTRIBUTE_SOURCE_COUNTERS_KEYS, label)?;
    let inner_val = map.get("dies_distribute_source_counters").ok_or_else(|| {
        LoweringError::native(format!(
            "{label}.dies_distribute_source_counters is required"
        ))
    })?;
    let inner_map = expect_exact_object(
        inner_val,
        DIES_DISTRIBUTE_INNER_KEYS,
        "offer_dies_distribute_source_counters.dies_distribute_source_counters",
    )?;
    let inner = DiesDistributeSourceCountersInnerSpec {
        controller_relation: exact_nonempty_str(
            inner_map,
            "controller_relation",
            "offer_dies_distribute_source_counters.dies_distribute_source_counters",
        )?,
        counter_name: exact_nonempty_str(
            inner_map,
            "counter_name",
            "offer_dies_distribute_source_counters.dies_distribute_source_counters",
        )?,
        optional: exact_bool(
            inner_map,
            "optional",
            "offer_dies_distribute_source_counters.dies_distribute_source_counters",
        )?,
    };
    Ok(OfferDiesDistributeSourceCountersSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        source: exact_nonempty_str(map, "source", label)?,
        amount: exact_nonempty_str(map, "amount", label)?,
        counter_snapshot: exact_nonempty_str(map, "counter_snapshot", label)?,
        dies_distribute_source_counters: inner,
        dies_distribute_source_counters_version: exact_expected_u16(
            map,
            "dies_distribute_source_counters_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 11. grant_equipped_and_controlled_subtype_keyword_eot
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantEquippedAndControlledSubtypeKeywordEotSpec {
    pub op: String,
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub keyword: String,
    pub subtype: String,
    pub equipped_combat_subtype_deathtouch_version: u16,
}

pub fn parse_grant_equipped_and_controlled_subtype_keyword_eot_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantEquippedAndControlledSubtypeKeywordEotSpec> {
    let label = "grant_equipped_and_controlled_subtype_keyword_eot";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GRANT_EQUIPPED_SUBTYPE_KEYWORD_EOT_KEYS, label)?;
    let duration = exact_nonempty_str(map, "duration", label)?;
    if duration != "until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "{label}.duration must be \"until_end_of_turn\", got {duration:?}"
        )));
    }
    Ok(GrantEquippedAndControlledSubtypeKeywordEotSpec {
        op: exact_op(map, label, label)?,
        card: exact_nonempty_str(map, "card", label)?,
        controller: exact_nonempty_str(map, "controller", label)?,
        duration,
        keyword: exact_nonempty_str(map, "keyword", label)?,
        subtype: exact_nonempty_str(map, "subtype", label)?,
        equipped_combat_subtype_deathtouch_version: exact_expected_u16(
            map,
            "equipped_combat_subtype_deathtouch_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 12. protect_stack_spell_from_counter
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectStackSpellFromCounterSpec {
    pub op: String,
    pub stack: String,
    pub schema_version: u16,
}

pub fn parse_protect_stack_spell_from_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ProtectStackSpellFromCounterSpec> {
    let label = "protect_stack_spell_from_counter";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PROTECT_STACK_SPELL_FROM_COUNTER_KEYS, label)?;
    Ok(ProtectStackSpellFromCounterSpec {
        op: exact_op(map, label, label)?,
        stack: exact_nonempty_str(map, "stack", label)?,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 13. put_counters_on_convoke_payers
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCountersOnConvokePayersSpec {
    pub op: String,
    pub counter_name: String,
    pub amount: u32,
    pub etb_counter_on_convoke_payers_version: u16,
}

pub fn parse_put_counters_on_convoke_payers_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PutCountersOnConvokePayersSpec> {
    let label = "put_counters_on_convoke_payers";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PUT_COUNTERS_ON_CONVOKE_PAYERS_KEYS, label)?;
    Ok(PutCountersOnConvokePayersSpec {
        op: exact_op(map, label, label)?,
        counter_name: exact_nonempty_str(map, "counter_name", label)?,
        amount: exact_u32_positive(map, "amount", label)?,
        etb_counter_on_convoke_payers_version: exact_expected_u16(
            map,
            "etb_counter_on_convoke_payers_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 14. schedule_additional_end_step
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleAdditionalEndStepSpec {
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_schedule_additional_end_step_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleAdditionalEndStepSpec> {
    let label = "schedule_additional_end_step";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SCHEDULE_ADDITIONAL_END_STEP_KEYS, label)?;
    Ok(ScheduleAdditionalEndStepSpec {
        op: exact_op(map, label, label)?,
        schema_version: exact_expected_u16(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 15. grant_damaged_player_graveyard_creature_cast
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDamagedPlayerGraveyardCreatureCastSpec {
    pub op: String,
    pub player: String,
    pub target_player: String,
    pub card_types_any: Vec<String>,
    pub duration: String,
    pub spend_mana_as_any_color: bool,
    pub equipped_combat_damage_gy_cast_version: u16,
}

pub fn parse_grant_damaged_player_graveyard_creature_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantDamagedPlayerGraveyardCreatureCastSpec> {
    let label = "grant_damaged_player_graveyard_creature_cast";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GRANT_DAMAGED_PLAYER_GY_CREATURE_CAST_KEYS, label)?;
    let card_types_any = exact_str_list(map, "card_types_any", label)?;
    if card_types_any.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.card_types_any must be non-empty"
        )));
    }
    let duration = exact_nonempty_str(map, "duration", label)?;
    if duration != "this_turn" {
        return Err(LoweringError::native(format!(
            "{label}.duration must be \"this_turn\", got {duration:?}"
        )));
    }
    Ok(GrantDamagedPlayerGraveyardCreatureCastSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        target_player: exact_nonempty_str(map, "target_player", label)?,
        card_types_any,
        duration,
        spend_mana_as_any_color: exact_bool(map, "spend_mana_as_any_color", label)?,
        equipped_combat_damage_gy_cast_version: exact_expected_u16(
            map,
            "equipped_combat_damage_gy_cast_version",
            1,
            label,
        )?,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let look = json!({
            "op": "look_random_hand_card",
            "player": "$target.0"
        });
        assert!(parse_look_random_hand_card_spec(5, &look).is_err());

        let look_extra = json!({
            "op": "look_random_hand_card",
            "player": "$target.0",
            "extra": true
        });
        assert!(parse_look_random_hand_card_spec(6, &look_extra).is_err());
        assert!(parse_look_random_hand_card_spec(6, &look).is_ok());
    }

    #[test]
    fn parses_color_history_secret_number_and_random_damage() {
        let draw_colors = json!({
            "colors": ["U", "B"],
            "op": "draw_if_opponent_cast_colors_this_turn",
            "player": "$controller",
            "spell_color_history_version": 1
        });
        let parsed_colors =
            parse_draw_if_opponent_cast_colors_this_turn_spec(6, &draw_colors).expect("colors ok");
        assert_eq!(parsed_colors.colors, vec!["U", "B"]);

        let secret = json!({
            "count": 7,
            "op": "secret_number_extremes",
            "player": "$controller",
            "schema_version": 1
        });
        let parsed_secret = parse_secret_number_extremes_spec(6, &secret).expect("secret ok");
        assert_eq!(parsed_secret.count, 7);

        let rand_dmg = json!({
            "amount": "$context.mana_value",
            "op": "first_cast_random_opponent_damage",
            "schema_version": 1,
            "source": "$source"
        });
        let parsed_dmg =
            parse_first_cast_random_opponent_damage_spec(6, &rand_dmg).expect("rand dmg ok");
        assert_eq!(parsed_dmg.amount, "$context.mana_value");
    }

    #[test]
    fn parses_rad_loot_untap_and_land_search_recipient() {
        let rad = json!({
            "amount": 2,
            "op": "rad_two_or_proliferate",
            "player": "$context.player",
            "rad_or_proliferate_version": 1
        });
        assert_eq!(
            parse_rad_two_or_proliferate_spec(6, &rad)
                .expect("rad ok")
                .amount,
            2
        );

        let loot = json!({
            "op": "loot_committed_spell_discard_life",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_loot_committed_spell_discard_life_spec(6, &loot).is_ok());

        let untap = json!({
            "op": "choose_untap_creature",
            "player": "$controller",
            "upkeep_dungeon_untap_version": 1
        });
        assert!(parse_choose_untap_creature_spec(6, &untap).is_ok());

        let search = json!({
            "land_search_recipient": {
                "controller": "$controller",
                "land_subtype": "forest",
                "optional": true,
                "tapped": true,
                "target_player": "$target.0"
            },
            "land_search_recipient_version": 1,
            "op": "land_search_recipient"
        });
        let parsed_search = parse_land_search_recipient_spec(6, &search).expect("search ok");
        assert_eq!(parsed_search.land_search_recipient.land_subtype, "forest");
        assert!(parsed_search.land_search_recipient.optional);
    }

    #[test]
    fn parses_top_copy_dies_distribute_and_equipped_keyword_eot() {
        let top_copy = json!({
            "add_keyword": "Flying",
            "duration": "until_end_of_turn",
            "model": "revealed_library_top_creature",
            "op": "offer_revealed_top_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 1
        });
        let parsed_copy = parse_offer_revealed_top_copy_spec(6, &top_copy).expect("top copy ok");
        assert_eq!(parsed_copy.add_keyword, "Flying");

        let dies_dist = json!({
            "amount": "$context.dies_distribute_source_counter_count",
            "counter_snapshot": "$context.dies_distribute_source_counter_snapshot",
            "dies_distribute_source_counters": {
                "controller_relation": "you",
                "counter_name": "+1/+1",
                "optional": true
            },
            "dies_distribute_source_counters_version": 1,
            "op": "offer_dies_distribute_source_counters",
            "player": "$controller",
            "source": "$stack"
        });
        let parsed_dist =
            parse_offer_dies_distribute_source_counters_spec(6, &dies_dist).expect("dies dist ok");
        assert_eq!(parsed_dist.dies_distribute_source_counters.counter_name, "+1/+1");

        let eq_kw = json!({
            "card": "$event.permanent_object",
            "controller": "$controller",
            "duration": "until_end_of_turn",
            "equipped_combat_subtype_deathtouch_version": 1,
            "keyword": "Deathtouch",
            "op": "grant_equipped_and_controlled_subtype_keyword_eot",
            "subtype": "zombie"
        });
        let parsed_kw =
            parse_grant_equipped_and_controlled_subtype_keyword_eot_spec(6, &eq_kw)
                .expect("eq kw ok");
        assert_eq!(parsed_kw.subtype, "zombie");
    }

    #[test]
    fn parses_protect_counter_convoke_end_step_and_gy_cast() {
        let protect = json!({
            "op": "protect_stack_spell_from_counter",
            "schema_version": 1,
            "stack": "$target.0"
        });
        assert!(parse_protect_stack_spell_from_counter_spec(6, &protect).is_ok());

        let convoke = json!({
            "amount": 1,
            "counter_name": "+1/+1",
            "etb_counter_on_convoke_payers_version": 1,
            "op": "put_counters_on_convoke_payers"
        });
        assert_eq!(
            parse_put_counters_on_convoke_payers_spec(6, &convoke)
                .expect("convoke ok")
                .amount,
            1
        );

        let extra_end = json!({
            "op": "schedule_additional_end_step",
            "schema_version": 1
        });
        assert!(parse_schedule_additional_end_step_spec(6, &extra_end).is_ok());

        let gy_cast = json!({
            "card_types_any": ["creature"],
            "duration": "this_turn",
            "equipped_combat_damage_gy_cast_version": 1,
            "op": "grant_damaged_player_graveyard_creature_cast",
            "player": "$controller",
            "spend_mana_as_any_color": true,
            "target_player": "$event.target_player"
        });
        let parsed_gy =
            parse_grant_damaged_player_graveyard_creature_cast_spec(6, &gy_cast)
                .expect("gy cast ok");
        assert!(parsed_gy.spend_mana_as_any_color);
        assert_eq!(parsed_gy.card_types_any, vec!["creature"]);
    }
}
