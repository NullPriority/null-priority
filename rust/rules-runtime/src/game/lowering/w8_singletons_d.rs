//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 `1`-card (`singleton`)
//! `blocked_native` opcode/handler families mined from
//! `np_project_v6_wave7_final/results.jsonl` (card names starting with `I`–`L`,
//! skipping all families already referenced in `w8_*.rs`), joined 15/15 against
//! `corpus_enriched_jsonl` (see `w8_reports/w8q_03_singletons_d.json`).
//!
//! Covered singleton opcode families (15 total blocked_native findings across 15 unique cards):
//! 1.  `scaled_counters_incremental_growth` (`ScaledCountersIncrementalGrowthSpec`)
//! 2.  `choose_creature_sacrifice_look_top_x` (`ChooseCreatureSacrificeLookTopXSpec`)
//! 3.  `draw_then_grant_captured_keyword` (`DrawThenGrantCapturedKeywordSpec`)
//! 4.  `choose_optional_attachment_reassignment` (`ChooseOptionalAttachmentReassignmentSpec`)
//! 5.  `offer_linked_exile_copy` (`OfferLinkedExileCopySpec`)
//! 6.  `schedule_next_loyalty_ability_copy` (`ScheduleNextLoyaltyAbilityCopySpec`)
//! 7.  `counter_opponent_abilities` (`CounterOpponentAbilitiesSpec`)
//! 8.  `optional_hand_nonland_plot_three` (`OptionalHandNonlandPlotThreeSpec`)
//! 9.  `choose_other_creature_sacrifice_reveal_lesser` (`ChooseOtherCreatureSacrificeRevealLesserSpec`)
//! 10. `last_rites_self_discard_strip_nonland` (`LastRitesSelfDiscardStripNonlandSpec`)
//! 11. `convoked_creatures_connive` (`ConvokedCreaturesConniveSpec`)
//! 12. `dies_create_tokens_optional_aura_attach` (`DiesCreateTokensOptionalAuraAttachSpec`)
//! 13. `mill_cards_conditional_subtype_drain` (`MillCardsConditionalSubtypeDrainSpec`)
//! 14. `lithomancers_focus_pump_colorless_shield` (`LithomancersFocusPumpColorlessShieldSpec`)
//! 15. `create_treasure` with `vehicle_attack_treasure_per_crew` (`VehicleAttackTreasurePerCrewSpec`)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_d;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`, route
//!    each opcode below to its matching parser in `super::w8_singletons_d`:
//!      - `scaled_counters_incremental_growth` -> `parse_scaled_counters_incremental_growth_spec`
//!      - `choose_creature_sacrifice_look_top_x` -> `parse_choose_creature_sacrifice_look_top_x_spec`
//!      - `draw_then_grant_captured_keyword` -> `parse_draw_then_grant_captured_keyword_spec`
//!      - `choose_optional_attachment_reassignment` -> `parse_choose_optional_attachment_reassignment_spec`
//!      - `offer_linked_exile_copy` -> `parse_offer_linked_exile_copy_spec`
//!      - `schedule_next_loyalty_ability_copy` -> `parse_schedule_next_loyalty_ability_copy_spec`
//!      - `counter_opponent_abilities` -> `parse_counter_opponent_abilities_spec`
//!      - `optional_hand_nonland_plot_three` -> `parse_optional_hand_nonland_plot_three_spec`
//!      - `choose_other_creature_sacrifice_reveal_lesser` -> `parse_choose_other_creature_sacrifice_reveal_lesser_spec`
//!      - `last_rites_self_discard_strip_nonland` -> `parse_last_rites_self_discard_strip_nonland_spec`
//!      - `convoked_creatures_connive` -> `parse_convoked_creatures_connive_spec`
//!      - `dies_create_tokens_optional_aura_attach` -> `parse_dies_create_tokens_optional_aura_attach_spec`
//!      - `mill_cards_conditional_subtype_drain` -> `parse_mill_cards_conditional_subtype_drain_spec`
//!      - `lithomancers_focus_pump_colorless_shield` -> `parse_lithomancers_focus_pump_colorless_shield_spec`
//!      - `create_treasure` (when key `vehicle_attack_treasure_per_crew` is present)
//!        -> `parse_vehicle_attack_treasure_per_crew_spec`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_D_SCHEMA_VERSION: u16 = 6;

const SCALED_COUNTERS_GROWTH_EXACT_KEYS: &[&str] = &["op", "player"];
const PLAYER_SCHEMA_V1_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const PLAYER_VERSION_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const CONTROLLER_SCHEMA_V1_EXACT_KEYS: &[&str] = &["controller", "op", "schema_version"];

const DRAW_GRANT_KEYWORD_EXACT_KEYS: &[&str] = &["op", "player", "query", "schema_version"];
const DRAW_GRANT_QUERY_EXACT_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const STATE_PREDICATE_EXACT_KEYS: &[&str] = &[
    "counter_name",
    "entered_this_turn",
    "minimum_counter_count",
    "tapped",
];

const OFFER_LINKED_EXILE_COPY_EXACT_KEYS: &[&str] = &[
    "linked_hand_instant_pair",
    "op",
    "player",
    "schema_version",
];

const SCHEDULE_NEXT_LOYALTY_COPY_EXACT_KEYS: &[&str] = &[
    "copy_count",
    "next_loyalty_ability_copy_version",
    "op",
];

const DIES_CREATE_TOKENS_AURA_EXACT_KEYS: &[&str] = &[
    "controller",
    "dies_create_tokens_aura_attach_v1",
    "op",
    "tokens",
];
const DIES_AURA_INNER_EXACT_KEYS: &[&str] = &[
    "aura_zones",
    "for_each_created_token",
    "optional",
    "schema_version",
    "targeted",
];
const TOKEN_ENTRY_EXACT_KEYS: &[&str] = &["characteristics", "name", "quantity"];
const TOKEN_CHARS_WITH_KEYWORDS_KEYS: &[&str] = &[
    "colors",
    "keywords",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const TOKEN_CHARS_NO_KEYWORDS_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];

const MILL_SUBTYPE_DRAIN_EXACT_KEYS: &[&str] = &[
    "life_gain",
    "life_loss",
    "loyalty_delta",
    "mill_count",
    "op",
    "player",
    "subtype",
];

const VEHICLE_TREASURE_EXACT_KEYS: &[&str] =
    &["controller", "op", "vehicle_attack_treasure_per_crew"];
const VEHICLE_TREASURE_INNER_EXACT_KEYS: &[&str] =
    &["count_source", "schema_version", "token_kind"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_D_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_D_SCHEMA_VERSION}, got {schema_version}"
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

fn expect_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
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

fn expect_opt_str(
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

fn expect_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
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

fn expect_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn expect_opt_bool(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::Bool(b)) => Ok(Some(*b)),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a boolean"
        ))),
    }
}

fn expect_u32_pos(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a positive integer")))?;
    let v = u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))?;
    if v == 0 {
        return Err(LoweringError::native(format!("{label}.{key} must be >= 1")));
    }
    Ok(v)
}

fn expect_u16_eq(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))?;
    let v = u16::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))?;
    if v != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {v}"
        )));
    }
    Ok(v)
}

fn expect_op(map: &Map<String, Value>, expected: &str, label: &str) -> LoweringResult<String> {
    let op = expect_nonempty_str(map, "op", label)?;
    if op != expected {
        return Err(LoweringError::native(format!(
            "{label}.op must be `{expected}`, got `{op}`"
        )));
    }
    Ok(op)
}

// ---------------------------------------------------------------------------
// 1. scaled_counters_incremental_growth
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScaledCountersIncrementalGrowthSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_scaled_counters_incremental_growth_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScaledCountersIncrementalGrowthSpec> {
    let label = "scaled_counters_incremental_growth";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SCALED_COUNTERS_GROWTH_EXACT_KEYS, label)?;
    Ok(ScaledCountersIncrementalGrowthSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
    })
}

// ---------------------------------------------------------------------------
// 2. choose_creature_sacrifice_look_top_x
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureSacrificeLookTopXSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_creature_sacrifice_look_top_x_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCreatureSacrificeLookTopXSpec> {
    let label = "choose_creature_sacrifice_look_top_x";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(ChooseCreatureSacrificeLookTopXSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 3. draw_then_grant_captured_keyword
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StateCounterPredicateSpec {
    pub counter_name: String,
    pub entered_this_turn: bool,
    pub minimum_counter_count: u32,
    pub tapped: Option<bool>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawGrantQuerySpec {
    pub colorless: Option<bool>,
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_subtypes: Vec<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub state_predicate: StateCounterPredicateSpec,
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawThenGrantCapturedKeywordSpec {
    pub op: String,
    pub player: String,
    pub query: DrawGrantQuerySpec,
    pub schema_version: u16,
}

fn parse_state_counter_predicate(
    value: &Value,
    label: &str,
) -> LoweringResult<StateCounterPredicateSpec> {
    let map = expect_exact_object(value, STATE_PREDICATE_EXACT_KEYS, label)?;
    Ok(StateCounterPredicateSpec {
        counter_name: expect_nonempty_str(map, "counter_name", label)?,
        entered_this_turn: expect_bool(map, "entered_this_turn", label)?,
        minimum_counter_count: expect_u32_pos(map, "minimum_counter_count", label)?,
        tapped: expect_opt_bool(map, "tapped", label)?,
    })
}

fn parse_draw_grant_query(value: &Value, label: &str) -> LoweringResult<DrawGrantQuerySpec> {
    let map = expect_exact_object(value, DRAW_GRANT_QUERY_EXACT_KEYS, label)?;
    let pred_val = map
        .get("state_predicate")
        .ok_or_else(|| LoweringError::native(format!("{label}.state_predicate missing")))?;
    let state_predicate =
        parse_state_counter_predicate(pred_val, &format!("{label}.state_predicate"))?;
    Ok(DrawGrantQuerySpec {
        colorless: expect_opt_bool(map, "colorless", label)?,
        colors_all: expect_str_list(map, "colors_all", label)?,
        colors_any: expect_str_list(map, "colors_any", label)?,
        controller: expect_opt_str(map, "controller", label)?,
        exclude_ref: expect_opt_str(map, "exclude_ref", label)?,
        excluded_subtypes: expect_str_list(map, "excluded_subtypes", label)?,
        excluded_types: expect_str_list(map, "excluded_types", label)?,
        include_phased_out: expect_bool(map, "include_phased_out", label)?,
        keywords_all: expect_str_list(map, "keywords_all", label)?,
        known_to_actor: expect_opt_bool(map, "known_to_actor", label)?,
        owner: expect_opt_str(map, "owner", label)?,
        state_predicate,
        subtypes_all: expect_str_list(map, "subtypes_all", label)?,
        subtypes_any: expect_str_list(map, "subtypes_any", label)?,
        supertypes_all: expect_str_list(map, "supertypes_all", label)?,
        tapped: expect_opt_bool(map, "tapped", label)?,
        token: expect_opt_bool(map, "token", label)?,
        types_all: expect_str_list(map, "types_all", label)?,
        types_any: expect_str_list(map, "types_any", label)?,
        zones: expect_str_list(map, "zones", label)?,
    })
}

pub fn parse_draw_then_grant_captured_keyword_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawThenGrantCapturedKeywordSpec> {
    let label = "draw_then_grant_captured_keyword";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DRAW_GRANT_KEYWORD_EXACT_KEYS, label)?;
    let query_val = map
        .get("query")
        .ok_or_else(|| LoweringError::native(format!("{label}.query missing")))?;
    Ok(DrawThenGrantCapturedKeywordSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        query: parse_draw_grant_query(query_val, &format!("{label}.query"))?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 4. choose_optional_attachment_reassignment
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionalAttachmentReassignmentSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_optional_attachment_reassignment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseOptionalAttachmentReassignmentSpec> {
    let label = "choose_optional_attachment_reassignment";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(ChooseOptionalAttachmentReassignmentSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. offer_linked_exile_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferLinkedExileCopySpec {
    pub linked_hand_instant_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_offer_linked_exile_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferLinkedExileCopySpec> {
    let label = "offer_linked_exile_copy";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, OFFER_LINKED_EXILE_COPY_EXACT_KEYS, label)?;
    Ok(OfferLinkedExileCopySpec {
        linked_hand_instant_pair: expect_nonempty_str(map, "linked_hand_instant_pair", label)?,
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 6. schedule_next_loyalty_ability_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleNextLoyaltyAbilityCopySpec {
    pub copy_count: u32,
    pub next_loyalty_ability_copy_version: u16,
    pub op: String,
}

pub fn parse_schedule_next_loyalty_ability_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleNextLoyaltyAbilityCopySpec> {
    let label = "schedule_next_loyalty_ability_copy";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SCHEDULE_NEXT_LOYALTY_COPY_EXACT_KEYS, label)?;
    Ok(ScheduleNextLoyaltyAbilityCopySpec {
        copy_count: expect_u32_pos(map, "copy_count", label)?,
        next_loyalty_ability_copy_version: expect_u16_eq(
            map,
            "next_loyalty_ability_copy_version",
            1,
            label,
        )?,
        op: expect_op(map, label, label)?,
    })
}

// ---------------------------------------------------------------------------
// 7. counter_opponent_abilities
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterOpponentAbilitiesSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_counter_opponent_abilities_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterOpponentAbilitiesSpec> {
    let label = "counter_opponent_abilities";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(CounterOpponentAbilitiesSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 8. optional_hand_nonland_plot_three
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalHandNonlandPlotThreeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_optional_hand_nonland_plot_three_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OptionalHandNonlandPlotThreeSpec> {
    let label = "optional_hand_nonland_plot_three";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(OptionalHandNonlandPlotThreeSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 9. choose_other_creature_sacrifice_reveal_lesser
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOtherCreatureSacrificeRevealLesserSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_other_creature_sacrifice_reveal_lesser_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseOtherCreatureSacrificeRevealLesserSpec> {
    let label = "choose_other_creature_sacrifice_reveal_lesser";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(ChooseOtherCreatureSacrificeRevealLesserSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 10. last_rites_self_discard_strip_nonland
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LastRitesSelfDiscardStripNonlandSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_last_rites_self_discard_strip_nonland_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LastRitesSelfDiscardStripNonlandSpec> {
    let label = "last_rites_self_discard_strip_nonland";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_VERSION_EXACT_KEYS, label)?;
    Ok(LastRitesSelfDiscardStripNonlandSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        version: expect_u16_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 11. convoked_creatures_connive
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConvokedCreaturesConniveSpec {
    pub controller: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_convoked_creatures_connive_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ConvokedCreaturesConniveSpec> {
    let label = "convoked_creatures_connive";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CONTROLLER_SCHEMA_V1_EXACT_KEYS, label)?;
    Ok(ConvokedCreaturesConniveSpec {
        controller: expect_nonempty_str(map, "controller", label)?,
        op: expect_op(map, label, label)?,
        schema_version: expect_u16_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 12. dies_create_tokens_optional_aura_attach
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokensAuraAttachInnerSpec {
    pub aura_zones: Vec<String>,
    pub for_each_created_token: bool,
    pub optional: bool,
    pub schema_version: u16,
    pub targeted: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCharacteristicsSpec {
    pub colors: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keywords: Option<Vec<String>>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCreationEntrySpec {
    pub characteristics: TokenCharacteristicsSpec,
    pub name: String,
    pub quantity: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokensOptionalAuraAttachSpec {
    pub controller: String,
    pub dies_create_tokens_aura_attach_v1: DiesCreateTokensAuraAttachInnerSpec,
    pub op: String,
    pub tokens: Vec<TokenCreationEntrySpec>,
}

fn parse_token_characteristics(
    value: &Value,
    label: &str,
) -> LoweringResult<TokenCharacteristicsSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    let has_kw = has_exact_keys(map, TOKEN_CHARS_WITH_KEYWORDS_KEYS);
    let no_kw = has_exact_keys(map, TOKEN_CHARS_NO_KEYWORDS_KEYS);
    if !has_kw && !no_kw {
        return Err(LoweringError::native(format!(
            "{label} has unexpected characteristics keys"
        )));
    }
    let keywords = if has_kw {
        Some(expect_str_list(map, "keywords", label)?)
    } else {
        None
    };
    Ok(TokenCharacteristicsSpec {
        colors: expect_str_list(map, "colors", label)?,
        keywords,
        literal_token_name_version: expect_u16_eq(map, "literal_token_name_version", 1, label)?,
        power: expect_nonempty_str(map, "power", label)?,
        toughness: expect_nonempty_str(map, "toughness", label)?,
        type_line: expect_nonempty_str(map, "type_line", label)?,
    })
}

pub fn parse_dies_create_tokens_optional_aura_attach_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiesCreateTokensOptionalAuraAttachSpec> {
    let label = "dies_create_tokens_optional_aura_attach";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DIES_CREATE_TOKENS_AURA_EXACT_KEYS, label)?;
    let inner_val = map.get("dies_create_tokens_aura_attach_v1").ok_or_else(|| {
        LoweringError::native(format!("{label}.dies_create_tokens_aura_attach_v1 missing"))
    })?;
    let inner_label = format!("{label}.dies_create_tokens_aura_attach_v1");
    let inner_map = expect_exact_object(inner_val, DIES_AURA_INNER_EXACT_KEYS, &inner_label)?;
    let inner = DiesCreateTokensAuraAttachInnerSpec {
        aura_zones: expect_str_list(inner_map, "aura_zones", &inner_label)?,
        for_each_created_token: expect_bool(inner_map, "for_each_created_token", &inner_label)?,
        optional: expect_bool(inner_map, "optional", &inner_label)?,
        schema_version: expect_u16_eq(inner_map, "schema_version", 1, &inner_label)?,
        targeted: expect_bool(inner_map, "targeted", &inner_label)?,
    };
    let tokens_arr = map
        .get("tokens")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.tokens must be an array")))?;
    if tokens_arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.tokens must be non-empty"
        )));
    }
    let mut tokens = Vec::with_capacity(tokens_arr.len());
    for (idx, item) in tokens_arr.iter().enumerate() {
        let t_label = format!("{label}.tokens[{idx}]");
        let t_map = expect_exact_object(item, TOKEN_ENTRY_EXACT_KEYS, &t_label)?;
        let chars_val = t_map
            .get("characteristics")
            .ok_or_else(|| LoweringError::native(format!("{t_label}.characteristics missing")))?;
        tokens.push(TokenCreationEntrySpec {
            characteristics: parse_token_characteristics(
                chars_val,
                &format!("{t_label}.characteristics"),
            )?,
            name: expect_nonempty_str(t_map, "name", &t_label)?,
            quantity: expect_u32_pos(t_map, "quantity", &t_label)?,
        });
    }
    Ok(DiesCreateTokensOptionalAuraAttachSpec {
        controller: expect_nonempty_str(map, "controller", label)?,
        dies_create_tokens_aura_attach_v1: inner,
        op: expect_op(map, label, label)?,
        tokens,
    })
}

// ---------------------------------------------------------------------------
// 13. mill_cards_conditional_subtype_drain
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillCardsConditionalSubtypeDrainSpec {
    pub life_gain: u32,
    pub life_loss: u32,
    pub loyalty_delta: u32,
    pub mill_count: u32,
    pub op: String,
    pub player: String,
    pub subtype: String,
}

pub fn parse_mill_cards_conditional_subtype_drain_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MillCardsConditionalSubtypeDrainSpec> {
    let label = "mill_cards_conditional_subtype_drain";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MILL_SUBTYPE_DRAIN_EXACT_KEYS, label)?;
    Ok(MillCardsConditionalSubtypeDrainSpec {
        life_gain: expect_u32_pos(map, "life_gain", label)?,
        life_loss: expect_u32_pos(map, "life_loss", label)?,
        loyalty_delta: expect_u32_pos(map, "loyalty_delta", label)?,
        mill_count: expect_u32_pos(map, "mill_count", label)?,
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        subtype: expect_nonempty_str(map, "subtype", label)?,
    })
}

// ---------------------------------------------------------------------------
// 14. lithomancers_focus_pump_colorless_shield
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LithomancersFocusPumpColorlessShieldSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_lithomancers_focus_pump_colorless_shield_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LithomancersFocusPumpColorlessShieldSpec> {
    let label = "lithomancers_focus_pump_colorless_shield";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PLAYER_VERSION_EXACT_KEYS, label)?;
    Ok(LithomancersFocusPumpColorlessShieldSpec {
        op: expect_op(map, label, label)?,
        player: expect_nonempty_str(map, "player", label)?,
        version: expect_u16_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 15. create_treasure (vehicle_attack_treasure_per_crew)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VehicleAttackTreasureInnerSpec {
    pub count_source: String,
    pub schema_version: u16,
    pub token_kind: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VehicleAttackTreasurePerCrewSpec {
    pub controller: String,
    pub op: String,
    pub vehicle_attack_treasure_per_crew: VehicleAttackTreasureInnerSpec,
}

pub fn parse_vehicle_attack_treasure_per_crew_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<VehicleAttackTreasurePerCrewSpec> {
    let label = "create_treasure";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, VEHICLE_TREASURE_EXACT_KEYS, label)?;
    let inner_val = map.get("vehicle_attack_treasure_per_crew").ok_or_else(|| {
        LoweringError::native(format!("{label}.vehicle_attack_treasure_per_crew missing"))
    })?;
    let inner_label = format!("{label}.vehicle_attack_treasure_per_crew");
    let inner_map = expect_exact_object(inner_val, VEHICLE_TREASURE_INNER_EXACT_KEYS, &inner_label)?;
    let token_kind = expect_nonempty_str(inner_map, "token_kind", &inner_label)?;
    if token_kind != "treasure" {
        return Err(LoweringError::native(format!(
            "{inner_label}.token_kind must be `treasure`, got `{token_kind}`"
        )));
    }
    Ok(VehicleAttackTreasurePerCrewSpec {
        controller: expect_nonempty_str(map, "controller", label)?,
        op: expect_op(map, label, label)?,
        vehicle_attack_treasure_per_crew: VehicleAttackTreasureInnerSpec {
            count_source: expect_nonempty_str(inner_map, "count_source", &inner_label)?,
            schema_version: expect_u16_eq(inner_map, "schema_version", 1, &inner_label)?,
            token_kind,
        },
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 15 singleton opcode families)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let growth = json!({
            "op": "scaled_counters_incremental_growth",
            "player": "$controller"
        });
        assert!(parse_scaled_counters_incremental_growth_spec(5, &growth).is_err());

        let growth_extra = json!({
            "op": "scaled_counters_incremental_growth",
            "player": "$controller",
            "unexpected": true
        });
        assert!(parse_scaled_counters_incremental_growth_spec(6, &growth_extra).is_err());

        let treasure_bad_kind = json!({
            "controller": "$controller",
            "op": "create_treasure",
            "vehicle_attack_treasure_per_crew": {
                "count_source": "distinct_crew_payers_this_turn",
                "schema_version": 1,
                "token_kind": "clue"
            }
        });
        assert!(parse_vehicle_attack_treasure_per_crew_spec(6, &treasure_bad_kind).is_err());
    }

    #[test]
    fn parses_growth_sacrifice_reassign_and_linked_exile() {
        let g = parse_scaled_counters_incremental_growth_spec(
            6,
            &json!({ "op": "scaled_counters_incremental_growth", "player": "$controller" }),
        )
        .expect("growth ok");
        assert_eq!(g.player, "$controller");

        let s = parse_choose_creature_sacrifice_look_top_x_spec(
            6,
            &json!({
                "op": "choose_creature_sacrifice_look_top_x",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("sac look top x ok");
        assert_eq!(s.schema_version, 1);

        let r = parse_choose_optional_attachment_reassignment_spec(
            6,
            &json!({
                "op": "choose_optional_attachment_reassignment",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("reassign ok");
        assert_eq!(r.op, "choose_optional_attachment_reassignment");

        let l = parse_offer_linked_exile_copy_spec(
            6,
            &json!({
                "linked_hand_instant_pair": "ability-exile:83b4f73d277211507174bd58",
                "op": "offer_linked_exile_copy",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("linked exile copy ok");
        assert_eq!(
            l.linked_hand_instant_pair,
            "ability-exile:83b4f73d277211507174bd58"
        );
    }

    #[test]
    fn parses_draw_then_grant_captured_keyword_query() {
        let payload = json!({
            "op": "draw_then_grant_captured_keyword",
            "player": "$controller",
            "query": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
                "exclude_ref": null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "state_predicate": {
                    "counter_name": "+1/+1",
                    "entered_this_turn": false,
                    "minimum_counter_count": 1,
                    "tapped": null
                },
                "subtypes_all": [],
                "subtypes_any": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "schema_version": 1
        });
        let parsed = parse_draw_then_grant_captured_keyword_spec(6, &payload).expect("query ok");
        assert_eq!(parsed.query.state_predicate.counter_name, "+1/+1");
        assert_eq!(parsed.query.state_predicate.minimum_counter_count, 1);
    }

    #[test]
    fn parses_loyalty_counter_plot_reveal_discard_connive_and_focus() {
        let loy = parse_schedule_next_loyalty_ability_copy_spec(
            6,
            &json!({
                "copy_count": 1,
                "next_loyalty_ability_copy_version": 1,
                "op": "schedule_next_loyalty_ability_copy"
            }),
        )
        .expect("loyalty copy ok");
        assert_eq!(loy.copy_count, 1);

        let cab = parse_counter_opponent_abilities_spec(
            6,
            &json!({
                "op": "counter_opponent_abilities",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("counter abilities ok");
        assert_eq!(cab.player, "$controller");

        let plot = parse_optional_hand_nonland_plot_three_spec(
            6,
            &json!({
                "op": "optional_hand_nonland_plot_three",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("plot three ok");
        assert_eq!(plot.op, "optional_hand_nonland_plot_three");

        let rev = parse_choose_other_creature_sacrifice_reveal_lesser_spec(
            6,
            &json!({
                "op": "choose_other_creature_sacrifice_reveal_lesser",
                "player": "$controller",
                "schema_version": 1
            }),
        )
        .expect("reveal lesser ok");
        assert_eq!(rev.schema_version, 1);

        let lr = parse_last_rites_self_discard_strip_nonland_spec(
            6,
            &json!({
                "op": "last_rites_self_discard_strip_nonland",
                "player": "$controller",
                "version": 1
            }),
        )
        .expect("last rites ok");
        assert_eq!(lr.version, 1);

        let conv = parse_convoked_creatures_connive_spec(
            6,
            &json!({
                "controller": "$controller",
                "op": "convoked_creatures_connive",
                "schema_version": 1
            }),
        )
        .expect("connive ok");
        assert_eq!(conv.controller, "$controller");

        let focus = parse_lithomancers_focus_pump_colorless_shield_spec(
            6,
            &json!({
                "op": "lithomancers_focus_pump_colorless_shield",
                "player": "$controller",
                "version": 1
            }),
        )
        .expect("focus ok");
        assert_eq!(focus.version, 1);
    }

    #[test]
    fn parses_dies_tokens_aura_mill_drain_and_vehicle_treasure() {
        let dies = parse_dies_create_tokens_optional_aura_attach_spec(
            6,
            &json!({
                "controller": "$controller",
                "dies_create_tokens_aura_attach_v1": {
                    "aura_zones": ["hand", "graveyard"],
                    "for_each_created_token": true,
                    "optional": true,
                    "schema_version": 1,
                    "targeted": false
                },
                "op": "dies_create_tokens_optional_aura_attach",
                "tokens": [
                    {
                        "characteristics": {
                            "colors": ["W"],
                            "keywords": ["Lifelink"],
                            "literal_token_name_version": 1,
                            "power": "1",
                            "toughness": "1",
                            "type_line": "Token Creature — Cat"
                        },
                        "name": "Cat Token",
                        "quantity": 1
                    },
                    {
                        "characteristics": {
                            "colors": ["W"],
                            "literal_token_name_version": 1,
                            "power": "2",
                            "toughness": "4",
                            "type_line": "Token Creature — Ox"
                        },
                        "name": "Ox Token",
                        "quantity": 1
                    }
                ]
            }),
        )
        .expect("dies tokens aura ok");
        assert_eq!(dies.tokens.len(), 2);
        assert!(dies.tokens[0].characteristics.keywords.is_some());
        assert!(dies.tokens[1].characteristics.keywords.is_none());

        let drain = parse_mill_cards_conditional_subtype_drain_spec(
            6,
            &json!({
                "life_gain": 2,
                "life_loss": 2,
                "loyalty_delta": 1,
                "mill_count": 3,
                "op": "mill_cards_conditional_subtype_drain",
                "player": "$controller",
                "subtype": "zombie"
            }),
        )
        .expect("mill drain ok");
        assert_eq!(drain.subtype, "zombie");

        let veh = parse_vehicle_attack_treasure_per_crew_spec(
            6,
            &json!({
                "controller": "$controller",
                "op": "create_treasure",
                "vehicle_attack_treasure_per_crew": {
                    "count_source": "distinct_crew_payers_this_turn",
                    "schema_version": 1,
                    "token_kind": "treasure"
                }
            }),
        )
        .expect("vehicle treasure ok");
        assert_eq!(
            veh.vehicle_attack_treasure_per_crew.count_source,
            "distinct_crew_payers_this_turn"
        );
    }
}
