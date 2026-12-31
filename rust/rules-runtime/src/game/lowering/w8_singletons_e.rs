//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 uncovered 1-card
//! (`singleton`) `blocked_native` instruction opcode families mined from
//! `np_project_v6_wave7_final/results.jsonl` (card names starting with `M-P`,
//! skipping anything already in `w8_*.rs`), joined against
//! `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8q_04_singletons_e.json`).
//!
//! Covered singleton opcodes (15 total blocked_native families, 15 cards):
//! 1. `cast_x_creature_reveal_partition` (`CastXCreatureRevealPartitionSpec`)
//! 2. `choose_creatures_for_next_attack_turn` (`ChooseCreaturesForNextAttackTurnSpec`)
//! 3. `choose_paid_creature_untap` (`ChoosePaidCreatureUntapSpec`)
//! 4. `choose_subtype_taps_for_attack_result` (`ChooseSubtypeTapsForAttackResultSpec`)
//! 5. `equipped_combat_damage_connive_x` (`EquippedCombatDamageConniveXSpec`)
//! 6. `etb_each_opponent_party_drain` (`EtbEachOpponentPartyDrainSpec`)
//! 7. `exile_creatures_then_power_tokens` (`ExileCreaturesThenPowerTokensSpec`)
//! 8. `grant_combat_controller_override_this_turn` (`GrantCombatControllerOverrideThisTurnSpec`)
//! 9. `hidden_hand_guess` (`HiddenHandGuessSpec`)
//! 10. `mana_contribution_draw` (`ManaContributionDrawSpec`)
//! 11. `place_counter_grant_death_reward` (`PlaceCounterGrantDeathRewardSpec`)
//! 12. `player_draw_mana_tax` (`PlayerDrawManaTaxSpec`)
//! 13. `redirect_draws_until_end_of_turn` (`RedirectDrawsUntilEndOfTurnSpec`)
//! 14. `reveal_controller_library_top_creature_statistics` (`RevealControllerLibraryTopCreatureStatisticsSpec`)
//! 15. `reveal_random_hand_exile_cast` (`RevealRandomHandExileCastSpec`)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_e;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`, route each
//!    matching `op` string to its corresponding parser in `super::w8_singletons_e`:
//!    - `"cast_x_creature_reveal_partition"` => `parse_cast_x_creature_reveal_partition_spec(ctx.schema_version, node)`
//!    - `"choose_creatures_for_next_attack_turn"` => `parse_choose_creatures_for_next_attack_turn_spec(ctx.schema_version, node)`
//!    - `"choose_paid_creature_untap"` => `parse_choose_paid_creature_untap_spec(ctx.schema_version, node)`
//!    - `"choose_subtype_taps_for_attack_result"` => `parse_choose_subtype_taps_for_attack_result_spec(ctx.schema_version, node)`
//!    - `"equipped_combat_damage_connive_x"` => `parse_equipped_combat_damage_connive_x_spec(ctx.schema_version, node)`
//!    - `"etb_each_opponent_party_drain"` => `parse_etb_each_opponent_party_drain_spec(ctx.schema_version, node)`
//!    - `"exile_creatures_then_power_tokens"` => `parse_exile_creatures_then_power_tokens_spec(ctx.schema_version, node)`
//!    - `"grant_combat_controller_override_this_turn"` => `parse_grant_combat_controller_override_this_turn_spec(ctx.schema_version, node)`
//!    - `"hidden_hand_guess"` => `parse_hidden_hand_guess_spec(ctx.schema_version, node)`
//!    - `"mana_contribution_draw"` => `parse_mana_contribution_draw_spec(ctx.schema_version, node)`
//!    - `"place_counter_grant_death_reward"` => `parse_place_counter_grant_death_reward_spec(ctx.schema_version, node)`
//!    - `"player_draw_mana_tax"` => `parse_player_draw_mana_tax_spec(ctx.schema_version, node)`
//!    - `"redirect_draws_until_end_of_turn"` => `parse_redirect_draws_until_end_of_turn_spec(ctx.schema_version, node)`
//!    - `"reveal_controller_library_top_creature_statistics"` => `parse_reveal_controller_library_top_creature_statistics_spec(ctx.schema_version, node)`
//!    - `"reveal_random_hand_exile_cast"` => `parse_reveal_random_hand_exile_cast_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_E_SCHEMA_VERSION: u16 = 6;

const CAST_X_CREATURE_REVEAL_PARTITION_KEYS: &[&str] = &["op", "player", "schema_version"];
const CHOOSE_CREATURES_FOR_NEXT_ATTACK_TURN_KEYS: &[&str] = &["op", "player", "schema_version"];
const CHOOSE_PAID_CREATURE_UNTAP_KEYS: &[&str] = &[
    "excluded_keyword",
    "generic_per_creature",
    "op",
    "player",
    "schema_version",
];
const CHOOSE_SUBTYPE_TAPS_FOR_ATTACK_RESULT_KEYS: &[&str] = &[
    "damage_template",
    "declaration",
    "op",
    "player",
    "schema_version",
    "subtype",
];
const DAMAGE_TEMPLATE_KEYS: &[&str] = &["amount", "op", "source", "target"];

const EQUIPPED_COMBAT_DAMAGE_CONNIVE_X_KEYS: &[&str] = &[
    "amount",
    "card",
    "controller",
    "equipped_combat_damage_connive_x_version",
    "op",
];
const SCALAR_EFFECT_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

const ETB_EACH_OPPONENT_PARTY_DRAIN_KEYS: &[&str] = &[
    "etb_each_opponent_effect",
    "etb_each_opponent_effect_version",
    "op",
];
const ETB_EACH_OPPONENT_EFFECT_KEYS: &[&str] = &["controller", "metric"];

const EXILE_CREATURES_THEN_POWER_TOKENS_KEYS: &[&str] = &[
    "controller",
    "op",
    "schema_version",
    "source",
    "token",
    "token_mechanics",
];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const TOKEN_CHARACTERISTICS_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];

const GRANT_COMBAT_CONTROLLER_OVERRIDE_KEYS: &[&str] =
    &["op", "player", "schema_version", "scopes"];

const HIDDEN_HAND_GUESS_KEYS: &[&str] = &["bounded_hand_cast", "op", "player"];
const BOUNDED_HAND_CAST_KEYS: &[&str] = &["guesser", "schema_version", "threshold"];

const MANA_CONTRIBUTION_DRAW_KEYS: &[&str] = &["op", "player", "schema_version"];

const PLACE_COUNTER_GRANT_DEATH_REWARD_KEYS: &[&str] = &[
    "counter_bound_death_reward",
    "counter_bound_death_reward_version",
    "op",
];
const COUNTER_BOUND_DEATH_REWARD_KEYS: &[&str] =
    &["controller", "counter_name", "draw_count", "life_gain"];

const PLAYER_DRAW_MANA_TAX_KEYS: &[&str] = &[
    "cost",
    "life_loss",
    "op",
    "player",
    "player_draw_mana_tax_version",
];
const MANA_COST_MAP_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const REDIRECT_DRAWS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["op", "player", "schema_version"];
const REVEAL_LIBRARY_TOP_CREATURE_STATS_KEYS: &[&str] = &["op", "player", "schema_version"];

const REVEAL_RANDOM_HAND_EXILE_CAST_KEYS: &[&str] = &["delay", "op", "player", "schema_version"];
const RANDOM_HAND_EXILE_DELAY_KEYS: &[&str] = &["destination", "if", "op", "when"];

fn ensure_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_E_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_E_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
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

fn exact_const_str(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<String> {
    let got = exact_nonempty_str(map, key, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected:?}, got {got:?}"
        )));
    }
    Ok(got)
}

fn exact_opt_str(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) if !s.trim().is_empty() => Ok(Some(s.clone())),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a non-empty string"
        ))),
    }
}

fn exact_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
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

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {n}")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {n}")))
}

fn exact_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i32> {
    let n = map
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a signed integer")))?;
    i32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows i32: {n}")))
}

fn ensure_positive_u16(value: u16, field: &str, label: &str) -> LoweringResult<u16> {
    if value == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{field} must be >= 1"
        )));
    }
    Ok(value)
}

fn ensure_positive_u32(value: u32, field: &str, label: &str) -> LoweringResult<u32> {
    if value == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{field} must be >= 1"
        )));
    }
    Ok(value)
}

// ---------------------------------------------------------------------------
// Shared Strict Nested Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SingletonDamageTemplateSpec {
    pub amount: u32,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SingletonScalarAmountSpec {
    pub binding_id: Option<String>,
    pub characteristic: Option<String>,
    pub coefficient: i32,
    pub history_fact: Option<String>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SingletonTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SingletonCreateTokenSpec {
    pub characteristics: W8SingletonTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SingletonManaCostMapSpec {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

fn parse_damage_template(
    value: &Value,
    label: &str,
) -> LoweringResult<W8SingletonDamageTemplateSpec> {
    let map = expect_exact_object(value, DAMAGE_TEMPLATE_KEYS, label)?;
    let amount = ensure_positive_u32(exact_u32(map, "amount", label)?, "amount", label)?;
    Ok(W8SingletonDamageTemplateSpec {
        amount,
        op: exact_const_str(map, "op", "damage", label)?,
        source: exact_nonempty_str(map, "source", label)?,
        target: exact_nonempty_str(map, "target", label)?,
    })
}

fn parse_scalar_amount(value: &Value, label: &str) -> LoweringResult<W8SingletonScalarAmountSpec> {
    let map = expect_exact_object(value, SCALAR_EFFECT_AMOUNT_KEYS, label)?;
    let schema_version =
        ensure_positive_u16(exact_u16(map, "schema_version", label)?, "schema_version", label)?;
    Ok(W8SingletonScalarAmountSpec {
        binding_id: exact_opt_str(map, "binding_id", label)?,
        characteristic: exact_opt_str(map, "characteristic", label)?,
        coefficient: exact_i32(map, "coefficient", label)?,
        history_fact: exact_opt_str(map, "history_fact", label)?,
        kind: exact_const_str(map, "kind", "scalar_effect_amount", label)?,
        origin: exact_nonempty_str(map, "origin", label)?,
        schema_version,
    })
}

fn parse_create_token(value: &Value, label: &str) -> LoweringResult<W8SingletonCreateTokenSpec> {
    let map = expect_exact_object(value, CREATE_TOKEN_KEYS, label)?;
    let chars_label = format!("{label}.characteristics");
    let chars_val = map
        .get("characteristics")
        .ok_or_else(|| LoweringError::native(format!("{chars_label} is required")))?;
    let chars_map = expect_exact_object(chars_val, TOKEN_CHARACTERISTICS_KEYS, &chars_label)?;
    let literal_token_name_version = ensure_positive_u16(
        exact_u16(chars_map, "literal_token_name_version", &chars_label)?,
        "literal_token_name_version",
        &chars_label,
    )?;
    let characteristics = W8SingletonTokenCharacteristicsSpec {
        colors: exact_str_list(chars_map, "colors", &chars_label)?,
        literal_token_name_version,
        power: exact_nonempty_str(chars_map, "power", &chars_label)?,
        toughness: exact_nonempty_str(chars_map, "toughness", &chars_label)?,
        type_line: exact_nonempty_str(chars_map, "type_line", &chars_label)?,
    };
    let quantity = ensure_positive_u32(exact_u32(map, "quantity", label)?, "quantity", label)?;
    Ok(W8SingletonCreateTokenSpec {
        characteristics,
        controller: exact_nonempty_str(map, "controller", label)?,
        name: exact_nonempty_str(map, "name", label)?,
        op: exact_const_str(map, "op", "create_token", label)?,
        quantity,
    })
}

fn parse_mana_cost_map(value: &Value, label: &str) -> LoweringResult<W8SingletonManaCostMapSpec> {
    let map = expect_exact_object(value, MANA_COST_MAP_KEYS, label)?;
    let spec = W8SingletonManaCostMapSpec {
        b: exact_u32(map, "B", label)?,
        c: exact_u32(map, "C", label)?,
        g: exact_u32(map, "G", label)?,
        generic: exact_u32(map, "GENERIC", label)?,
        r: exact_u32(map, "R", label)?,
        u: exact_u32(map, "U", label)?,
        w: exact_u32(map, "W", label)?,
    };
    let total = spec
        .b
        .saturating_add(spec.c)
        .saturating_add(spec.g)
        .saturating_add(spec.generic)
        .saturating_add(spec.r)
        .saturating_add(spec.u)
        .saturating_add(spec.w);
    if total == 0 {
        return Err(LoweringError::native(format!(
            "{label} must specify a non-zero mana cost"
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 1. cast_x_creature_reveal_partition
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXCreatureRevealPartitionSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_cast_x_creature_reveal_partition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastXCreatureRevealPartitionSpec> {
    const LABEL: &str = "cast_x_creature_reveal_partition";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, CAST_X_CREATURE_REVEAL_PARTITION_KEYS, LABEL)?;
    Ok(CastXCreatureRevealPartitionSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 2. choose_creatures_for_next_attack_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreaturesForNextAttackTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_creatures_for_next_attack_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCreaturesForNextAttackTurnSpec> {
    const LABEL: &str = "choose_creatures_for_next_attack_turn";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_CREATURES_FOR_NEXT_ATTACK_TURN_KEYS, LABEL)?;
    Ok(ChooseCreaturesForNextAttackTurnSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 3. choose_paid_creature_untap
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePaidCreatureUntapSpec {
    pub excluded_keyword: String,
    pub generic_per_creature: u32,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_paid_creature_untap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChoosePaidCreatureUntapSpec> {
    const LABEL: &str = "choose_paid_creature_untap";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_PAID_CREATURE_UNTAP_KEYS, LABEL)?;
    Ok(ChoosePaidCreatureUntapSpec {
        excluded_keyword: exact_nonempty_str(map, "excluded_keyword", LABEL)?,
        generic_per_creature: ensure_positive_u32(
            exact_u32(map, "generic_per_creature", LABEL)?,
            "generic_per_creature",
            LABEL,
        )?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 4. choose_subtype_taps_for_attack_result
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseSubtypeTapsForAttackResultSpec {
    pub damage_template: W8SingletonDamageTemplateSpec,
    pub declaration: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub subtype: String,
}

pub fn parse_choose_subtype_taps_for_attack_result_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseSubtypeTapsForAttackResultSpec> {
    const LABEL: &str = "choose_subtype_taps_for_attack_result";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_SUBTYPE_TAPS_FOR_ATTACK_RESULT_KEYS, LABEL)?;
    let damage_template_val = map
        .get("damage_template")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.damage_template is required")))?;
    Ok(ChooseSubtypeTapsForAttackResultSpec {
        damage_template: parse_damage_template(
            damage_template_val,
            "choose_subtype_taps_for_attack_result.damage_template",
        )?,
        declaration: exact_nonempty_str(map, "declaration", LABEL)?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
        subtype: exact_nonempty_str(map, "subtype", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 5. equipped_combat_damage_connive_x
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquippedCombatDamageConniveXSpec {
    pub amount: W8SingletonScalarAmountSpec,
    pub card: String,
    pub controller: String,
    pub equipped_combat_damage_connive_x_version: u16,
    pub op: String,
}

pub fn parse_equipped_combat_damage_connive_x_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EquippedCombatDamageConniveXSpec> {
    const LABEL: &str = "equipped_combat_damage_connive_x";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, EQUIPPED_COMBAT_DAMAGE_CONNIVE_X_KEYS, LABEL)?;
    let amount_val = map
        .get("amount")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.amount is required")))?;
    Ok(EquippedCombatDamageConniveXSpec {
        amount: parse_scalar_amount(amount_val, "equipped_combat_damage_connive_x.amount")?,
        card: exact_nonempty_str(map, "card", LABEL)?,
        controller: exact_nonempty_str(map, "controller", LABEL)?,
        equipped_combat_damage_connive_x_version: ensure_positive_u16(
            exact_u16(map, "equipped_combat_damage_connive_x_version", LABEL)?,
            "equipped_combat_damage_connive_x_version",
            LABEL,
        )?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 6. etb_each_opponent_party_drain
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentEffectSpec {
    pub controller: String,
    pub metric: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentPartyDrainSpec {
    pub etb_each_opponent_effect: EtbEachOpponentEffectSpec,
    pub etb_each_opponent_effect_version: u16,
    pub op: String,
}

pub fn parse_etb_each_opponent_party_drain_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbEachOpponentPartyDrainSpec> {
    const LABEL: &str = "etb_each_opponent_party_drain";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, ETB_EACH_OPPONENT_PARTY_DRAIN_KEYS, LABEL)?;
    let inner_val = map.get("etb_each_opponent_effect").ok_or_else(|| {
        LoweringError::native(format!("{LABEL}.etb_each_opponent_effect is required"))
    })?;
    let inner_label = "etb_each_opponent_party_drain.etb_each_opponent_effect";
    let inner_map = expect_exact_object(inner_val, ETB_EACH_OPPONENT_EFFECT_KEYS, inner_label)?;
    Ok(EtbEachOpponentPartyDrainSpec {
        etb_each_opponent_effect: EtbEachOpponentEffectSpec {
            controller: exact_nonempty_str(inner_map, "controller", inner_label)?,
            metric: exact_nonempty_str(inner_map, "metric", inner_label)?,
        },
        etb_each_opponent_effect_version: ensure_positive_u16(
            exact_u16(map, "etb_each_opponent_effect_version", LABEL)?,
            "etb_each_opponent_effect_version",
            LABEL,
        )?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 7. exile_creatures_then_power_tokens
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileCreaturesThenPowerTokensSpec {
    pub controller: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub token: W8SingletonCreateTokenSpec,
    pub token_mechanics: Vec<String>,
}

pub fn parse_exile_creatures_then_power_tokens_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileCreaturesThenPowerTokensSpec> {
    const LABEL: &str = "exile_creatures_then_power_tokens";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, EXILE_CREATURES_THEN_POWER_TOKENS_KEYS, LABEL)?;
    let token_val = map
        .get("token")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.token is required")))?;
    let token_mechanics = exact_str_list(map, "token_mechanics", LABEL)?;
    if token_mechanics.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}.token_mechanics must be non-empty"
        )));
    }
    Ok(ExileCreaturesThenPowerTokensSpec {
        controller: exact_nonempty_str(map, "controller", LABEL)?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
        source: exact_nonempty_str(map, "source", LABEL)?,
        token: parse_create_token(token_val, "exile_creatures_then_power_tokens.token")?,
        token_mechanics,
    })
}

// ---------------------------------------------------------------------------
// 8. grant_combat_controller_override_this_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantCombatControllerOverrideThisTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub scopes: Vec<String>,
}

pub fn parse_grant_combat_controller_override_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantCombatControllerOverrideThisTurnSpec> {
    const LABEL: &str = "grant_combat_controller_override_this_turn";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_COMBAT_CONTROLLER_OVERRIDE_KEYS, LABEL)?;
    let scopes = exact_str_list(map, "scopes", LABEL)?;
    if scopes.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}.scopes must be non-empty"
        )));
    }
    for scope in &scopes {
        if scope != "attack" && scope != "block" {
            return Err(LoweringError::native(format!(
                "{LABEL}.scopes contains unsupported scope {scope:?}"
            )));
        }
    }
    Ok(GrantCombatControllerOverrideThisTurnSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
        scopes,
    })
}

// ---------------------------------------------------------------------------
// 9. hidden_hand_guess
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundedHandCastSpec {
    pub guesser: String,
    pub schema_version: u16,
    pub threshold: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HiddenHandGuessSpec {
    pub bounded_hand_cast: BoundedHandCastSpec,
    pub op: String,
    pub player: String,
}

pub fn parse_hidden_hand_guess_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<HiddenHandGuessSpec> {
    const LABEL: &str = "hidden_hand_guess";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, HIDDEN_HAND_GUESS_KEYS, LABEL)?;
    let inner_val = map
        .get("bounded_hand_cast")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.bounded_hand_cast is required")))?;
    let inner_label = "hidden_hand_guess.bounded_hand_cast";
    let inner_map = expect_exact_object(inner_val, BOUNDED_HAND_CAST_KEYS, inner_label)?;
    Ok(HiddenHandGuessSpec {
        bounded_hand_cast: BoundedHandCastSpec {
            guesser: exact_nonempty_str(inner_map, "guesser", inner_label)?,
            schema_version: ensure_positive_u16(
                exact_u16(inner_map, "schema_version", inner_label)?,
                "schema_version",
                inner_label,
            )?,
            threshold: exact_u32(inner_map, "threshold", inner_label)?,
        },
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 10. mana_contribution_draw
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaContributionDrawSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_mana_contribution_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ManaContributionDrawSpec> {
    const LABEL: &str = "mana_contribution_draw";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, MANA_CONTRIBUTION_DRAW_KEYS, LABEL)?;
    Ok(ManaContributionDrawSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 11. place_counter_grant_death_reward
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterBoundDeathRewardSpec {
    pub controller: String,
    pub counter_name: String,
    pub draw_count: u32,
    pub life_gain: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounterGrantDeathRewardSpec {
    pub counter_bound_death_reward: CounterBoundDeathRewardSpec,
    pub counter_bound_death_reward_version: u16,
    pub op: String,
}

pub fn parse_place_counter_grant_death_reward_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounterGrantDeathRewardSpec> {
    const LABEL: &str = "place_counter_grant_death_reward";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, PLACE_COUNTER_GRANT_DEATH_REWARD_KEYS, LABEL)?;
    let inner_val = map.get("counter_bound_death_reward").ok_or_else(|| {
        LoweringError::native(format!("{LABEL}.counter_bound_death_reward is required"))
    })?;
    let inner_label = "place_counter_grant_death_reward.counter_bound_death_reward";
    let inner_map = expect_exact_object(inner_val, COUNTER_BOUND_DEATH_REWARD_KEYS, inner_label)?;
    Ok(PlaceCounterGrantDeathRewardSpec {
        counter_bound_death_reward: CounterBoundDeathRewardSpec {
            controller: exact_nonempty_str(inner_map, "controller", inner_label)?,
            counter_name: exact_nonempty_str(inner_map, "counter_name", inner_label)?,
            draw_count: exact_u32(inner_map, "draw_count", inner_label)?,
            life_gain: exact_u32(inner_map, "life_gain", inner_label)?,
        },
        counter_bound_death_reward_version: ensure_positive_u16(
            exact_u16(map, "counter_bound_death_reward_version", LABEL)?,
            "counter_bound_death_reward_version",
            LABEL,
        )?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
    })
}

// ---------------------------------------------------------------------------
// 12. player_draw_mana_tax
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerDrawManaTaxSpec {
    pub cost: W8SingletonManaCostMapSpec,
    pub life_loss: u32,
    pub op: String,
    pub player: String,
    pub player_draw_mana_tax_version: u16,
}

pub fn parse_player_draw_mana_tax_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlayerDrawManaTaxSpec> {
    const LABEL: &str = "player_draw_mana_tax";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, PLAYER_DRAW_MANA_TAX_KEYS, LABEL)?;
    let cost_val = map
        .get("cost")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.cost is required")))?;
    Ok(PlayerDrawManaTaxSpec {
        cost: parse_mana_cost_map(cost_val, "player_draw_mana_tax.cost")?,
        life_loss: ensure_positive_u32(exact_u32(map, "life_loss", LABEL)?, "life_loss", LABEL)?,
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        player_draw_mana_tax_version: ensure_positive_u16(
            exact_u16(map, "player_draw_mana_tax_version", LABEL)?,
            "player_draw_mana_tax_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 13. redirect_draws_until_end_of_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RedirectDrawsUntilEndOfTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_redirect_draws_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RedirectDrawsUntilEndOfTurnSpec> {
    const LABEL: &str = "redirect_draws_until_end_of_turn";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, REDIRECT_DRAWS_UNTIL_END_OF_TURN_KEYS, LABEL)?;
    Ok(RedirectDrawsUntilEndOfTurnSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 14. reveal_controller_library_top_creature_statistics
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealControllerLibraryTopCreatureStatisticsSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_reveal_controller_library_top_creature_statistics_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealControllerLibraryTopCreatureStatisticsSpec> {
    const LABEL: &str = "reveal_controller_library_top_creature_statistics";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, REVEAL_LIBRARY_TOP_CREATURE_STATS_KEYS, LABEL)?;
    Ok(RevealControllerLibraryTopCreatureStatisticsSpec {
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// 15. reveal_random_hand_exile_cast
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RandomHandExileDelaySpec {
    pub destination: String,
    #[serde(rename = "if")]
    pub condition: String,
    pub op: String,
    pub when: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealRandomHandExileCastSpec {
    pub delay: RandomHandExileDelaySpec,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_reveal_random_hand_exile_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealRandomHandExileCastSpec> {
    const LABEL: &str = "reveal_random_hand_exile_cast";
    ensure_schema_version(schema_version, LABEL)?;
    let map = expect_exact_object(value, REVEAL_RANDOM_HAND_EXILE_CAST_KEYS, LABEL)?;
    let delay_val = map
        .get("delay")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.delay is required")))?;
    let delay_label = "reveal_random_hand_exile_cast.delay";
    let delay_map = expect_exact_object(delay_val, RANDOM_HAND_EXILE_DELAY_KEYS, delay_label)?;
    Ok(RevealRandomHandExileCastSpec {
        delay: RandomHandExileDelaySpec {
            destination: exact_nonempty_str(delay_map, "destination", delay_label)?,
            condition: exact_nonempty_str(delay_map, "if", delay_label)?,
            op: exact_const_str(delay_map, "op", "return_uncast_random_hand_exile", delay_label)?,
            when: exact_nonempty_str(delay_map, "when", delay_label)?,
        },
        op: exact_const_str(map, "op", LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: ensure_positive_u16(
            exact_u16(map, "schema_version", LABEL)?,
            "schema_version",
            LABEL,
        )?,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_simple_player_singleton_opcodes() {
        let cast_x = json!({
            "op": "cast_x_creature_reveal_partition",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_cast_x_creature_reveal_partition_spec(6, &cast_x)
                .expect("cast_x ok")
                .player,
            "$controller"
        );

        let next_attack = json!({
            "op": "choose_creatures_for_next_attack_turn",
            "player": "$target.0",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_creatures_for_next_attack_turn_spec(6, &next_attack)
                .expect("next_attack ok")
                .player,
            "$target.0"
        );

        let mana_draw = json!({
            "op": "mana_contribution_draw",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_mana_contribution_draw_spec(6, &mana_draw)
                .expect("mana_draw ok")
                .schema_version,
            1
        );

        let redirect = json!({
            "op": "redirect_draws_until_end_of_turn",
            "player": "$target.0",
            "schema_version": 1
        });
        assert_eq!(
            parse_redirect_draws_until_end_of_turn_spec(6, &redirect)
                .expect("redirect ok")
                .player,
            "$target.0"
        );

        let reveal_stats = json!({
            "op": "reveal_controller_library_top_creature_statistics",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_reveal_controller_library_top_creature_statistics_spec(6, &reveal_stats)
                .expect("reveal_stats ok")
                .player,
            "$controller"
        );
    }

    #[test]
    fn parses_combat_and_attack_singletons() {
        let untap = json!({
            "excluded_keyword": "flying",
            "generic_per_creature": 2,
            "op": "choose_paid_creature_untap",
            "player": "$context.player",
            "schema_version": 1
        });
        let parsed_untap = parse_choose_paid_creature_untap_spec(6, &untap).expect("untap ok");
        assert_eq!(parsed_untap.excluded_keyword, "flying");
        assert_eq!(parsed_untap.generic_per_creature, 2);

        let taps = json!({
            "damage_template": {
                "amount": 1,
                "op": "damage",
                "source": "$source",
                "target": "$context.defender"
            },
            "declaration": "$context.attack_transition",
            "op": "choose_subtype_taps_for_attack_result",
            "player": "$controller",
            "schema_version": 1,
            "subtype": "myr"
        });
        let parsed_taps =
            parse_choose_subtype_taps_for_attack_result_spec(6, &taps).expect("taps ok");
        assert_eq!(parsed_taps.subtype, "myr");
        assert_eq!(parsed_taps.damage_template.amount, 1);

        let override_attack = json!({
            "op": "grant_combat_controller_override_this_turn",
            "player": "$controller",
            "schema_version": 1,
            "scopes": ["attack"]
        });
        let parsed_override =
            parse_grant_combat_controller_override_this_turn_spec(6, &override_attack)
                .expect("override ok");
        assert_eq!(parsed_override.scopes, vec!["attack"]);
    }

    #[test]
    fn parses_connive_party_drain_and_power_tokens() {
        let connive = json!({
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "schema_version": 1
            },
            "card": "$event.source_object",
            "controller": "$controller",
            "equipped_combat_damage_connive_x_version": 1,
            "op": "equipped_combat_damage_connive_x"
        });
        let parsed_connive =
            parse_equipped_combat_damage_connive_x_spec(6, &connive).expect("connive ok");
        assert_eq!(parsed_connive.amount.origin, "committed_event_amount");

        let drain = json!({
            "etb_each_opponent_effect": {
                "controller": "$controller",
                "metric": "party_size"
            },
            "etb_each_opponent_effect_version": 1,
            "op": "etb_each_opponent_party_drain"
        });
        let parsed_drain = parse_etb_each_opponent_party_drain_spec(6, &drain).expect("drain ok");
        assert_eq!(parsed_drain.etb_each_opponent_effect.metric, "party_size");

        let tokens = json!({
            "controller": "$controller",
            "op": "exile_creatures_then_power_tokens",
            "schema_version": 1,
            "source": "$source",
            "token": {
                "characteristics": {
                    "colors": ["U", "G"],
                    "literal_token_name_version": 1,
                    "power": "0",
                    "toughness": "0",
                    "type_line": "Token Creature \u{2014} Fractal"
                },
                "controller": "$controller",
                "name": "Fractal Token",
                "op": "create_token",
                "quantity": 1
            },
            "token_mechanics": ["cr-111-tokens"]
        });
        let parsed_tokens =
            parse_exile_creatures_then_power_tokens_spec(6, &tokens).expect("tokens ok");
        assert_eq!(parsed_tokens.token.name, "Fractal Token");
    }

    #[test]
    fn parses_guess_death_reward_draw_tax_and_random_exile() {
        let guess = json!({
            "bounded_hand_cast": {
                "guesser": "$context.target",
                "schema_version": 12,
                "threshold": 4
            },
            "op": "hidden_hand_guess",
            "player": "$controller"
        });
        let parsed_guess = parse_hidden_hand_guess_spec(6, &guess).expect("guess ok");
        assert_eq!(parsed_guess.bounded_hand_cast.threshold, 4);

        let reward = json!({
            "counter_bound_death_reward": {
                "controller": "$controller",
                "counter_name": "bounty",
                "draw_count": 1,
                "life_gain": 2
            },
            "counter_bound_death_reward_version": 1,
            "op": "place_counter_grant_death_reward"
        });
        let parsed_reward =
            parse_place_counter_grant_death_reward_spec(6, &reward).expect("reward ok");
        assert_eq!(
            parsed_reward.counter_bound_death_reward.counter_name,
            "bounty"
        );

        let tax = json!({
            "cost": {
                "B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0
            },
            "life_loss": 2,
            "op": "player_draw_mana_tax",
            "player": "$context.player",
            "player_draw_mana_tax_version": 1
        });
        let parsed_tax = parse_player_draw_mana_tax_spec(6, &tax).expect("tax ok");
        assert_eq!(parsed_tax.cost.generic, 2);

        let exile_cast = json!({
            "delay": {
                "destination": "owner_hand",
                "if": "uncast_by_controller",
                "op": "return_uncast_random_hand_exile",
                "when": "next_end_step"
            },
            "op": "reveal_random_hand_exile_cast",
            "player": "$target.0",
            "schema_version": 1
        });
        let parsed_exile =
            parse_reveal_random_hand_exile_cast_spec(6, &exile_cast).expect("exile_cast ok");
        assert_eq!(parsed_exile.delay.when, "next_end_step");
    }

    #[test]
    fn rejects_old_schema_unknown_keys_and_invalid_values() {
        let valid_simple = json!({
            "op": "mana_contribution_draw",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_mana_contribution_draw_spec(5, &valid_simple).is_err());

        let extra_key = json!({
            "op": "mana_contribution_draw",
            "player": "$controller",
            "schema_version": 1,
            "unexpected": true
        });
        assert!(parse_mana_contribution_draw_spec(6, &extra_key).is_err());

        let bad_scope = json!({
            "op": "grant_combat_controller_override_this_turn",
            "player": "$controller",
            "schema_version": 1,
            "scopes": ["invalid_scope"]
        });
        assert!(parse_grant_combat_controller_override_this_turn_spec(6, &bad_scope).is_err());

        let zero_tax = json!({
            "cost": {
                "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0
            },
            "life_loss": 2,
            "op": "player_draw_mana_tax",
            "player": "$context.player",
            "player_draw_mana_tax_version": 1
        });
        assert!(parse_player_draw_mana_tax_spec(6, &zero_tax).is_err());
    }
}
