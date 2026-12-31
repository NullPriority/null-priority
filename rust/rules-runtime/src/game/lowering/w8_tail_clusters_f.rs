//! W8_HOOKLIST:
//! Additive Wave 8N zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #541..#600 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (32/32 cards matched; see `w8_reports/w8n_15_tail_f.json`).
//!
//! Covered clusters (32 total blocked_native findings across 32 unique cards):
//! 1. Rank #541 (4 cards): `grant_declaration_restriction_until_end_of_turn` with
//!    `restriction = "cant_attack_or_block"` (`CantAttackOrBlockRestrictionSpec`).
//! 2. Rank #544 (4 cards): `search` with `conditional_placement`
//!    (`SearchConditionalPlacementSpec` covering `card_type`, `public_state`,
//!    `hand_or_graveyard`, and `mana_value_at_most`).
//! 3. Rank #546 (4 cards): `schedule_controller_next_draw_replacement`
//!    (`ScheduleControllerNextDrawReplacementSpec` covering
//!    `discard_each_opponent`, `return_each_players_permanent`, `create_token`,
//!    and `gain_life`).
//! 4. Rank #548 (4 cards): `etb_hand_exile_until_ltb`
//!    (`EtbHandExileUntilLtbSpec` covering `single_duration` and
//!    `linked_two_trigger` with `nonland`/`noncreature_nonland`).
//! 5. Rank #549 (4 cards): `choose_target_player_graveyard_exile`
//!    (`ChooseTargetPlayerGraveyardExileSpec`).
//! 6. Rank #550 (4 cards): `creature_power_damage` with `power_multiplier` +
//!    `schema_version` (`PowerMultiplierDamageSpec`).
//! 7. Rank #551 (4 cards): `grant_cast_permission` with `additional_land_plays`
//!    (`AdditionalLandPlaysSpec`).
//! 8. Rank #552 (4 cards): `create_token` with `token_creation_reflexive`
//!    (`TokenCreationReflexiveSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_f;` alongside sibling `w8_*` modules.
//! 2. Rank #541 (`cant_attack_or_block`): in declaration restriction lowering
//!    when `ctx.schema_version >= 6` and `restriction == "cant_attack_or_block"`,
//!    validate via `super::w8_tail_clusters_f::parse_cant_attack_or_block_spec(ctx.schema_version, node)`.
//! 3. Rank #544 (`conditional_placement`): in `w9_land_search.rs` when
//!    `ctx.schema_version >= 6` and key `conditional_placement` is present,
//!    validate via `super::w8_tail_clusters_f::parse_search_conditional_placement_spec(ctx.schema_version, node)`.
//! 4. Rank #546 (`schedule_controller_next_draw_replacement`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_f::parse_schedule_controller_next_draw_replacement_spec(ctx.schema_version, node)`.
//! 5. Rank #548 (`etb_hand_exile_until_ltb`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_f::parse_etb_hand_exile_until_ltb_spec(ctx.schema_version, node)`.
//! 6. Rank #549 (`choose_target_player_graveyard_exile`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_f::parse_choose_target_player_graveyard_exile_spec(ctx.schema_version, node)`.
//! 7. Rank #550 (`power_multiplier`): in `w9_combat_extra.rs` when
//!    `ctx.schema_version >= 6` and key `power_multiplier` is present, validate via
//!    `super::w8_tail_clusters_f::parse_power_multiplier_damage_spec(ctx.schema_version, node)`.
//! 8. Rank #551 (`additional_land_plays`): in `grant_cast_permission` lowering
//!    when `ctx.schema_version >= 6` and key `additional_land_plays` is present,
//!    validate via `super::w8_tail_clusters_f::parse_additional_land_plays_spec(ctx.schema_version, node)`.
//! 9. Rank #552 (`token_creation_reflexive`): in `tokens.rs` when
//!    `ctx.schema_version >= 6` and key `token_creation_reflexive` is present,
//!    validate via `super::w8_tail_clusters_f::parse_token_creation_reflexive_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_F_SCHEMA_VERSION: u16 = 6;

const CANT_ATTACK_OR_BLOCK_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];

const SEARCH_CONDITIONAL_PLACEMENT_EXACT_KEYS: &[&str] = &[
    "conditional_placement",
    "count",
    "destination",
    "op",
    "reveal",
    "schema_version",
    "selector",
    "shuffle_after",
    "shuffle_before_placement",
    "zone",
];
const SEARCH_COUNT_EXACT_KEYS: &[&str] = &["maximum", "minimum"];
const COND_PLACEMENT_CARD_TYPE_KEYS: &[&str] = &["card_type", "enters_tapped", "kind"];
const COND_PLACEMENT_PUBLIC_STATE_KEYS: &[&str] = &["condition", "enters_tapped", "kind"];
const COND_PLACEMENT_HAND_OR_GY_KEYS: &[&str] = &["enters_tapped", "kind"];
const COND_PLACEMENT_MV_AT_MOST_KEYS: &[&str] = &["enters_tapped", "kind", "maximum"];
const PUBLIC_STATE_CONDITION_EXACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const SCHEDULE_NEXT_DRAW_EXACT_KEYS: &[&str] = &["op", "player", "result", "schema_version"];
const NEXT_DRAW_RESULT_EXACT_KEYS: &[&str] = &["kind", "payload"];
const NEXT_DRAW_DISCARD_PAYLOAD_KEYS: &[&str] = &["count"];
const NEXT_DRAW_GAIN_LIFE_PAYLOAD_KEYS: &[&str] = &["amount"];
const NEXT_DRAW_CREATE_TOKEN_PAYLOAD_KEYS: &[&str] = &["token", "token_mechanics"];

const ETB_HAND_EXILE_EXACT_KEYS: &[&str] = &[
    "etb_hand_exile_until_ltb",
    "etb_hand_exile_until_ltb_version",
    "op",
    "target",
];
const ETB_HAND_EXILE_INNER_EXACT_KEYS: &[&str] = &[
    "ability_pair",
    "controller",
    "mode",
    "quality",
    "target",
];

const GY_EXILE_CHOICE_EXACT_KEYS: &[&str] = &["op", "player", "selection"];
const GY_EXILE_SELECTION_EXACT_KEYS: &[&str] = &["kind", "schema_version"];

const POWER_MULTIPLIER_EXACT_KEYS: &[&str] = &[
    "kind",
    "op",
    "power_multiplier",
    "schema_version",
    "source",
    "source_lki",
    "target",
    "target_must_be_creature",
];

const ADDITIONAL_LAND_PLAYS_EXACT_KEYS: &[&str] = &[
    "additional_land_plays",
    "op",
    "player",
    "schema_version",
];

const TOKEN_WITH_REFLEXIVE_EXACT_KEYS: &[&str] = &[
    "characteristics",
    "controller",
    "name",
    "op",
    "quantity",
    "token_creation_reflexive",
];
const TOKEN_REFLEXIVE_INNER_EXACT_KEYS: &[&str] = &[
    "effects",
    "kind",
    "mechanic_ids",
    "schema_version",
    "target_schema",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_F_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_F_SCHEMA_VERSION}, got {schema_version}"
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
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {want:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let raw = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if raw.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(raw.to_string())
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))
}

fn exact_nonempty_str_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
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
        out.push(s.to_string());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 1. Rank #541 — `cant_attack_or_block`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CantAttackOrBlockRestrictionSpec {
    pub op: String,
    pub card: String,
    pub restriction: String,
}

pub fn parse_cant_attack_or_block_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CantAttackOrBlockRestrictionSpec> {
    require_schema_v6(schema_version, "cant_attack_or_block")?;
    let map = expect_exact_object(
        value,
        CANT_ATTACK_OR_BLOCK_EXACT_KEYS,
        "cant_attack_or_block",
    )?;
    let op = exact_nonempty_str(map, "op", "cant_attack_or_block")?;
    if op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "cant_attack_or_block.op expected grant_declaration_restriction_until_end_of_turn, got {op}"
        )));
    }
    let card = exact_nonempty_str(map, "card", "cant_attack_or_block")?;
    let restriction = exact_nonempty_str(map, "restriction", "cant_attack_or_block")?;
    if restriction != "cant_attack_or_block" {
        return Err(LoweringError::native(format!(
            "cant_attack_or_block.restriction expected cant_attack_or_block, got {restriction}"
        )));
    }
    Ok(CantAttackOrBlockRestrictionSpec {
        op,
        card,
        restriction,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #544 — `search` with `conditional_placement`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCountBounds {
    pub minimum: u16,
    pub maximum: u16,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateFactConditionSpec {
    pub amount: u32,
    pub counter_name: Option<String>,
    pub fact: String,
    pub fact_parameter: Option<String>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: u16,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ConditionalPlacementRuleSpec {
    CardType {
        card_type: String,
        enters_tapped: bool,
    },
    PublicState {
        condition: PublicStateFactConditionSpec,
        enters_tapped: bool,
    },
    HandOrGraveyard {
        enters_tapped: bool,
    },
    ManaValueAtMost {
        enters_tapped: bool,
        maximum: u16,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchConditionalPlacementSpec {
    pub op: String,
    pub zone: String,
    pub destination: String,
    pub count: SearchCountBounds,
    pub reveal: bool,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub schema_version: u16,
    pub selector: Map<String, Value>,
    pub conditional_placement: ConditionalPlacementRuleSpec,
}

pub fn parse_search_conditional_placement_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchConditionalPlacementSpec> {
    require_schema_v6(schema_version, "search.conditional_placement")?;
    let map = expect_exact_object(
        value,
        SEARCH_CONDITIONAL_PLACEMENT_EXACT_KEYS,
        "search.conditional_placement",
    )?;
    let op = exact_nonempty_str(map, "op", "search.conditional_placement")?;
    if op != "search" {
        return Err(LoweringError::native(format!(
            "search.conditional_placement.op expected search, got {op}"
        )));
    }
    let zone = exact_nonempty_str(map, "zone", "search.conditional_placement")?;
    let destination = exact_nonempty_str(map, "destination", "search.conditional_placement")?;
    let count_map = expect_exact_object(
        map.get("count").unwrap_or(&Value::Null),
        SEARCH_COUNT_EXACT_KEYS,
        "search.conditional_placement.count",
    )?;
    let minimum = exact_u16(count_map, "minimum", "search.conditional_placement.count")?;
    let maximum = exact_u16(count_map, "maximum", "search.conditional_placement.count")?;
    if minimum > maximum {
        return Err(LoweringError::native(format!(
            "search.conditional_placement.count minimum ({minimum}) exceeds maximum ({maximum})"
        )));
    }
    let reveal = exact_bool(map, "reveal", "search.conditional_placement")?;
    let shuffle_after = exact_bool(map, "shuffle_after", "search.conditional_placement")?;
    let shuffle_before_placement = exact_bool(
        map,
        "shuffle_before_placement",
        "search.conditional_placement",
    )?;
    let node_schema_version = exact_u16(map, "schema_version", "search.conditional_placement")?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(
            "search.conditional_placement.schema_version must be >= 1",
        ));
    }
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .cloned()
        .ok_or_else(|| {
            LoweringError::native("search.conditional_placement.selector must be a JSON object")
        })?;
    if selector.is_empty() {
        return Err(LoweringError::native(
            "search.conditional_placement.selector must be non-empty",
        ));
    }

    let cp_val = map.get("conditional_placement").unwrap_or(&Value::Null);
    let cp_obj = cp_val.as_object().ok_or_else(|| {
        LoweringError::native("search.conditional_placement.conditional_placement must be an object")
    })?;
    let kind = exact_nonempty_str(cp_obj, "kind", "conditional_placement")?;
    let conditional_placement = match kind.as_str() {
        "card_type" => {
            let m = expect_exact_object(
                cp_val,
                COND_PLACEMENT_CARD_TYPE_KEYS,
                "conditional_placement.card_type",
            )?;
            ConditionalPlacementRuleSpec::CardType {
                card_type: exact_nonempty_str(m, "card_type", "conditional_placement.card_type")?,
                enters_tapped: exact_bool(m, "enters_tapped", "conditional_placement.card_type")?,
            }
        }
        "public_state" => {
            let m = expect_exact_object(
                cp_val,
                COND_PLACEMENT_PUBLIC_STATE_KEYS,
                "conditional_placement.public_state",
            )?;
            let cond_map = expect_exact_object(
                m.get("condition").unwrap_or(&Value::Null),
                PUBLIC_STATE_CONDITION_EXACT_KEYS,
                "conditional_placement.public_state.condition",
            )?;
            let counter_name = match cond_map.get("counter_name") {
                Some(Value::Null) => None,
                Some(Value::String(s)) => Some(s.clone()),
                _ => {
                    return Err(LoweringError::native(
                        "conditional_placement.public_state.condition.counter_name must be string or null",
                    ));
                }
            };
            let fact_parameter = match cond_map.get("fact_parameter") {
                Some(Value::Null) => None,
                Some(Value::String(s)) => Some(s.clone()),
                _ => {
                    return Err(LoweringError::native(
                        "conditional_placement.public_state.condition.fact_parameter must be string or null",
                    ));
                }
            };
            let predicate = match cond_map.get("predicate") {
                Some(Value::Null) => None,
                Some(v) => Some(v.clone()),
                None => None,
            };
            let quantity = match cond_map.get("quantity") {
                Some(Value::Null) => None,
                Some(v) => Some(v.clone()),
                None => None,
            };
            ConditionalPlacementRuleSpec::PublicState {
                condition: PublicStateFactConditionSpec {
                    amount: exact_u32(
                        cond_map,
                        "amount",
                        "conditional_placement.public_state.condition",
                    )?,
                    counter_name,
                    fact: exact_nonempty_str(
                        cond_map,
                        "fact",
                        "conditional_placement.public_state.condition",
                    )?,
                    fact_parameter,
                    kind: exact_nonempty_str(
                        cond_map,
                        "kind",
                        "conditional_placement.public_state.condition",
                    )?,
                    predicate,
                    quantity,
                    schema_version: exact_u16(
                        cond_map,
                        "schema_version",
                        "conditional_placement.public_state.condition",
                    )?,
                },
                enters_tapped: exact_bool(
                    m,
                    "enters_tapped",
                    "conditional_placement.public_state",
                )?,
            }
        }
        "hand_or_graveyard" => {
            let m = expect_exact_object(
                cp_val,
                COND_PLACEMENT_HAND_OR_GY_KEYS,
                "conditional_placement.hand_or_graveyard",
            )?;
            ConditionalPlacementRuleSpec::HandOrGraveyard {
                enters_tapped: exact_bool(
                    m,
                    "enters_tapped",
                    "conditional_placement.hand_or_graveyard",
                )?,
            }
        }
        "mana_value_at_most" => {
            let m = expect_exact_object(
                cp_val,
                COND_PLACEMENT_MV_AT_MOST_KEYS,
                "conditional_placement.mana_value_at_most",
            )?;
            ConditionalPlacementRuleSpec::ManaValueAtMost {
                enters_tapped: exact_bool(
                    m,
                    "enters_tapped",
                    "conditional_placement.mana_value_at_most",
                )?,
                maximum: exact_u16(m, "maximum", "conditional_placement.mana_value_at_most")?,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported conditional_placement.kind: {other}"
            )));
        }
    };

    Ok(SearchConditionalPlacementSpec {
        op,
        zone,
        destination,
        count: SearchCountBounds { minimum, maximum },
        reveal,
        shuffle_after,
        shuffle_before_placement,
        schema_version: node_schema_version,
        selector,
        conditional_placement,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #546 — `schedule_controller_next_draw_replacement`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum NextDrawReplacementResultSpec {
    DiscardEachOpponent {
        count: u16,
    },
    ReturnEachPlayersPermanent,
    CreateToken {
        token: Value,
        token_mechanics: Vec<String>,
    },
    GainLife {
        amount: u32,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleControllerNextDrawReplacementSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub result: NextDrawReplacementResultSpec,
}

pub fn parse_schedule_controller_next_draw_replacement_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleControllerNextDrawReplacementSpec> {
    require_schema_v6(schema_version, "schedule_controller_next_draw_replacement")?;
    let map = expect_exact_object(
        value,
        SCHEDULE_NEXT_DRAW_EXACT_KEYS,
        "schedule_controller_next_draw_replacement",
    )?;
    let op = exact_nonempty_str(map, "op", "schedule_controller_next_draw_replacement")?;
    if op != "schedule_controller_next_draw_replacement" {
        return Err(LoweringError::native(format!(
            "schedule_controller_next_draw_replacement.op mismatch: {op}"
        )));
    }
    let player = exact_nonempty_str(map, "player", "schedule_controller_next_draw_replacement")?;
    let node_schema_version = exact_u16(
        map,
        "schema_version",
        "schedule_controller_next_draw_replacement",
    )?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(
            "schedule_controller_next_draw_replacement.schema_version must be >= 1",
        ));
    }

    let result_map = expect_exact_object(
        map.get("result").unwrap_or(&Value::Null),
        NEXT_DRAW_RESULT_EXACT_KEYS,
        "schedule_controller_next_draw_replacement.result",
    )?;
    let kind = exact_nonempty_str(
        result_map,
        "kind",
        "schedule_controller_next_draw_replacement.result",
    )?;
    let payload = result_map.get("payload").unwrap_or(&Value::Null);
    let result = match kind.as_str() {
        "discard_each_opponent" => {
            let pm = expect_exact_object(
                payload,
                NEXT_DRAW_DISCARD_PAYLOAD_KEYS,
                "next_draw_replacement.discard_each_opponent",
            )?;
            let count = exact_u16(pm, "count", "next_draw_replacement.discard_each_opponent")?;
            if count == 0 {
                return Err(LoweringError::native(
                    "next_draw_replacement.discard_each_opponent.count must be >= 1",
                ));
            }
            NextDrawReplacementResultSpec::DiscardEachOpponent { count }
        }
        "return_each_players_permanent" => {
            let _pm = expect_exact_object(
                payload,
                &[],
                "next_draw_replacement.return_each_players_permanent",
            )?;
            NextDrawReplacementResultSpec::ReturnEachPlayersPermanent
        }
        "create_token" => {
            let pm = expect_exact_object(
                payload,
                NEXT_DRAW_CREATE_TOKEN_PAYLOAD_KEYS,
                "next_draw_replacement.create_token",
            )?;
            let token = pm
                .get("token")
                .filter(|v| v.is_object())
                .cloned()
                .ok_or_else(|| {
                    LoweringError::native(
                        "next_draw_replacement.create_token.token must be an object",
                    )
                })?;
            let token_mechanics = exact_nonempty_str_list(
                pm,
                "token_mechanics",
                "next_draw_replacement.create_token",
            )?;
            NextDrawReplacementResultSpec::CreateToken {
                token,
                token_mechanics,
            }
        }
        "gain_life" => {
            let pm = expect_exact_object(
                payload,
                NEXT_DRAW_GAIN_LIFE_PAYLOAD_KEYS,
                "next_draw_replacement.gain_life",
            )?;
            let amount = exact_u32(pm, "amount", "next_draw_replacement.gain_life")?;
            if amount == 0 {
                return Err(LoweringError::native(
                    "next_draw_replacement.gain_life.amount must be >= 1",
                ));
            }
            NextDrawReplacementResultSpec::GainLife { amount }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported next_draw_replacement result kind: {other}"
            )));
        }
    };

    Ok(ScheduleControllerNextDrawReplacementSpec {
        op,
        player,
        schema_version: node_schema_version,
        result,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #548 — `etb_hand_exile_until_ltb`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbHandExileInnerSpec {
    pub ability_pair: String,
    pub controller: String,
    pub mode: String,
    pub quality: String,
    pub target: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbHandExileUntilLtbSpec {
    pub op: String,
    pub target: String,
    pub etb_hand_exile_until_ltb_version: u16,
    pub etb_hand_exile_until_ltb: EtbHandExileInnerSpec,
}

pub fn parse_etb_hand_exile_until_ltb_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbHandExileUntilLtbSpec> {
    require_schema_v6(schema_version, "etb_hand_exile_until_ltb")?;
    let map = expect_exact_object(
        value,
        ETB_HAND_EXILE_EXACT_KEYS,
        "etb_hand_exile_until_ltb",
    )?;
    let op = exact_nonempty_str(map, "op", "etb_hand_exile_until_ltb")?;
    if op != "etb_hand_exile_until_ltb" {
        return Err(LoweringError::native(format!(
            "etb_hand_exile_until_ltb.op mismatch: {op}"
        )));
    }
    let target = exact_nonempty_str(map, "target", "etb_hand_exile_until_ltb")?;
    let version = exact_u16(
        map,
        "etb_hand_exile_until_ltb_version",
        "etb_hand_exile_until_ltb",
    )?;
    if version == 0 {
        return Err(LoweringError::native(
            "etb_hand_exile_until_ltb_version must be >= 1",
        ));
    }
    let inner_map = expect_exact_object(
        map.get("etb_hand_exile_until_ltb").unwrap_or(&Value::Null),
        ETB_HAND_EXILE_INNER_EXACT_KEYS,
        "etb_hand_exile_until_ltb.inner",
    )?;
    let mode = exact_nonempty_str(inner_map, "mode", "etb_hand_exile_until_ltb.inner")?;
    if mode != "single_duration" && mode != "linked_two_trigger" {
        return Err(LoweringError::native(format!(
            "etb_hand_exile_until_ltb.inner.mode unsupported: {mode}"
        )));
    }
    let quality = exact_nonempty_str(inner_map, "quality", "etb_hand_exile_until_ltb.inner")?;
    if quality != "nonland" && quality != "noncreature_nonland" {
        return Err(LoweringError::native(format!(
            "etb_hand_exile_until_ltb.inner.quality unsupported: {quality}"
        )));
    }
    let inner_target = exact_nonempty_str(inner_map, "target", "etb_hand_exile_until_ltb.inner")?;
    if inner_target != target {
        return Err(LoweringError::native(format!(
            "etb_hand_exile_until_ltb target mismatch: outer={target}, inner={inner_target}"
        )));
    }
    Ok(EtbHandExileUntilLtbSpec {
        op,
        target,
        etb_hand_exile_until_ltb_version: version,
        etb_hand_exile_until_ltb: EtbHandExileInnerSpec {
            ability_pair: exact_nonempty_str(
                inner_map,
                "ability_pair",
                "etb_hand_exile_until_ltb.inner",
            )?,
            controller: exact_nonempty_str(
                inner_map,
                "controller",
                "etb_hand_exile_until_ltb.inner",
            )?,
            mode,
            quality,
            target: inner_target,
        },
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #549 — `choose_target_player_graveyard_exile`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardExileSelectionSpec {
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseTargetPlayerGraveyardExileSpec {
    pub op: String,
    pub player: String,
    pub selection: GraveyardExileSelectionSpec,
}

pub fn parse_choose_target_player_graveyard_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseTargetPlayerGraveyardExileSpec> {
    require_schema_v6(schema_version, "choose_target_player_graveyard_exile")?;
    let map = expect_exact_object(
        value,
        GY_EXILE_CHOICE_EXACT_KEYS,
        "choose_target_player_graveyard_exile",
    )?;
    let op = exact_nonempty_str(map, "op", "choose_target_player_graveyard_exile")?;
    if op != "choose_target_player_graveyard_exile" {
        return Err(LoweringError::native(format!(
            "choose_target_player_graveyard_exile.op mismatch: {op}"
        )));
    }
    let player = exact_nonempty_str(map, "player", "choose_target_player_graveyard_exile")?;
    let sel_map = expect_exact_object(
        map.get("selection").unwrap_or(&Value::Null),
        GY_EXILE_SELECTION_EXACT_KEYS,
        "choose_target_player_graveyard_exile.selection",
    )?;
    let kind = exact_nonempty_str(
        sel_map,
        "kind",
        "choose_target_player_graveyard_exile.selection",
    )?;
    if kind != "one_owned_graveyard_card" {
        return Err(LoweringError::native(format!(
            "choose_target_player_graveyard_exile.selection.kind unsupported: {kind}"
        )));
    }
    let sel_schema = exact_u16(
        sel_map,
        "schema_version",
        "choose_target_player_graveyard_exile.selection",
    )?;
    if sel_schema == 0 {
        return Err(LoweringError::native(
            "choose_target_player_graveyard_exile.selection.schema_version must be >= 1",
        ));
    }
    Ok(ChooseTargetPlayerGraveyardExileSpec {
        op,
        player,
        selection: GraveyardExileSelectionSpec {
            kind,
            schema_version: sel_schema,
        },
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #550 — `creature_power_damage` with `power_multiplier`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PowerMultiplierDamageSpec {
    pub op: String,
    pub kind: String,
    pub source: String,
    pub source_lki: Option<Value>,
    pub target: String,
    pub target_must_be_creature: bool,
    pub power_multiplier: u16,
    pub schema_version: u16,
}

pub fn parse_power_multiplier_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PowerMultiplierDamageSpec> {
    require_schema_v6(schema_version, "creature_power_damage.power_multiplier")?;
    let map = expect_exact_object(
        value,
        POWER_MULTIPLIER_EXACT_KEYS,
        "creature_power_damage.power_multiplier",
    )?;
    let op = exact_nonempty_str(map, "op", "creature_power_damage.power_multiplier")?;
    if op != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "creature_power_damage.power_multiplier.op mismatch: {op}"
        )));
    }
    let kind = exact_nonempty_str(map, "kind", "creature_power_damage.power_multiplier")?;
    if kind != "bite" {
        return Err(LoweringError::native(format!(
            "creature_power_damage.power_multiplier.kind expected bite, got {kind}"
        )));
    }
    let power_multiplier = exact_u16(
        map,
        "power_multiplier",
        "creature_power_damage.power_multiplier",
    )?;
    if power_multiplier < 2 {
        return Err(LoweringError::native(format!(
            "creature_power_damage.power_multiplier must be >= 2, got {power_multiplier}"
        )));
    }
    let node_schema_version = exact_u16(
        map,
        "schema_version",
        "creature_power_damage.power_multiplier",
    )?;
    if node_schema_version < 2 {
        return Err(LoweringError::native(format!(
            "creature_power_damage.power_multiplier.schema_version must be >= 2, got {node_schema_version}"
        )));
    }
    let source_lki = match map.get("source_lki") {
        Some(Value::Null) => None,
        Some(v) => Some(v.clone()),
        None => None,
    };
    Ok(PowerMultiplierDamageSpec {
        op,
        kind,
        source: exact_nonempty_str(map, "source", "creature_power_damage.power_multiplier")?,
        source_lki,
        target: exact_nonempty_str(map, "target", "creature_power_damage.power_multiplier")?,
        target_must_be_creature: exact_bool(
            map,
            "target_must_be_creature",
            "creature_power_damage.power_multiplier",
        )?,
        power_multiplier,
        schema_version: node_schema_version,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #551 — `grant_cast_permission` with `additional_land_plays`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdditionalLandPlaysSpec {
    pub op: String,
    pub player: String,
    pub additional_land_plays: u16,
    pub schema_version: u16,
}

pub fn parse_additional_land_plays_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AdditionalLandPlaysSpec> {
    require_schema_v6(schema_version, "additional_land_plays")?;
    let map = expect_exact_object(
        value,
        ADDITIONAL_LAND_PLAYS_EXACT_KEYS,
        "additional_land_plays",
    )?;
    let op = exact_nonempty_str(map, "op", "additional_land_plays")?;
    if op != "grant_cast_permission" {
        return Err(LoweringError::native(format!(
            "additional_land_plays.op expected grant_cast_permission, got {op}"
        )));
    }
    let player = exact_nonempty_str(map, "player", "additional_land_plays")?;
    let additional_land_plays =
        exact_u16(map, "additional_land_plays", "additional_land_plays")?;
    if additional_land_plays == 0 {
        return Err(LoweringError::native(
            "additional_land_plays.additional_land_plays must be >= 1",
        ));
    }
    let node_schema_version = exact_u16(map, "schema_version", "additional_land_plays")?;
    if node_schema_version == 0 {
        return Err(LoweringError::native(
            "additional_land_plays.schema_version must be >= 1",
        ));
    }
    Ok(AdditionalLandPlaysSpec {
        op,
        player,
        additional_land_plays,
        schema_version: node_schema_version,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #552 — `create_token` with `token_creation_reflexive`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenReflexiveProgramSpec {
    pub kind: String,
    pub schema_version: u16,
    pub mechanic_ids: Vec<String>,
    pub target_schema: Map<String, Value>,
    pub effects: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCreationReflexiveSpec {
    pub op: String,
    pub name: String,
    pub controller: String,
    pub quantity: u16,
    pub characteristics: Map<String, Value>,
    pub token_creation_reflexive: TokenReflexiveProgramSpec,
}

pub fn parse_token_creation_reflexive_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TokenCreationReflexiveSpec> {
    require_schema_v6(schema_version, "token_creation_reflexive")?;
    let map = expect_exact_object(
        value,
        TOKEN_WITH_REFLEXIVE_EXACT_KEYS,
        "token_creation_reflexive",
    )?;
    let op = exact_nonempty_str(map, "op", "token_creation_reflexive")?;
    if op != "create_token" {
        return Err(LoweringError::native(format!(
            "token_creation_reflexive.op expected create_token, got {op}"
        )));
    }
    let name = exact_nonempty_str(map, "name", "token_creation_reflexive")?;
    let controller = exact_nonempty_str(map, "controller", "token_creation_reflexive")?;
    let quantity = exact_u16(map, "quantity", "token_creation_reflexive")?;
    if quantity == 0 {
        return Err(LoweringError::native(
            "token_creation_reflexive.quantity must be >= 1",
        ));
    }
    let characteristics = map
        .get("characteristics")
        .and_then(Value::as_object)
        .cloned()
        .ok_or_else(|| {
            LoweringError::native("token_creation_reflexive.characteristics must be an object")
        })?;
    let inner_map = expect_exact_object(
        map.get("token_creation_reflexive").unwrap_or(&Value::Null),
        TOKEN_REFLEXIVE_INNER_EXACT_KEYS,
        "token_creation_reflexive.program",
    )?;
    let kind = exact_nonempty_str(inner_map, "kind", "token_creation_reflexive.program")?;
    if kind != "reflexive_trigger_program" {
        return Err(LoweringError::native(format!(
            "token_creation_reflexive.program.kind expected reflexive_trigger_program, got {kind}"
        )));
    }
    let prog_schema = exact_u16(
        inner_map,
        "schema_version",
        "token_creation_reflexive.program",
    )?;
    if prog_schema < 2 {
        return Err(LoweringError::native(format!(
            "token_creation_reflexive.program.schema_version must be >= 2, got {prog_schema}"
        )));
    }
    let mechanic_ids = exact_nonempty_str_list(
        inner_map,
        "mechanic_ids",
        "token_creation_reflexive.program",
    )?;
    let target_schema = inner_map
        .get("target_schema")
        .and_then(Value::as_object)
        .cloned()
        .ok_or_else(|| {
            LoweringError::native("token_creation_reflexive.program.target_schema must be an object")
        })?;
    let effects = inner_map
        .get("effects")
        .and_then(Value::as_array)
        .cloned()
        .ok_or_else(|| {
            LoweringError::native("token_creation_reflexive.program.effects must be an array")
        })?;
    if effects.is_empty() {
        return Err(LoweringError::native(
            "token_creation_reflexive.program.effects must be non-empty",
        ));
    }
    Ok(TokenCreationReflexiveSpec {
        op,
        name,
        controller,
        quantity,
        characteristics,
        token_creation_reflexive: TokenReflexiveProgramSpec {
            kind,
            schema_version: prog_schema,
            mechanic_ids,
            target_schema,
            effects,
        },
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 parsers + schema_v6/key gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let cant = json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": "cant_attack_or_block"
        });
        assert!(parse_cant_attack_or_block_spec(5, &cant).is_err());

        let extra = json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": "cant_attack_or_block",
            "unexpected": true
        });
        assert!(parse_cant_attack_or_block_spec(6, &extra).is_err());

        let ok = parse_cant_attack_or_block_spec(6, &cant).expect("valid cant_attack_or_block");
        assert_eq!(ok.restriction, "cant_attack_or_block");
    }

    #[test]
    fn parses_conditional_placement_variants() {
        let card_type = json!({
            "op": "search",
            "zone": "library",
            "destination": "hand",
            "count": { "minimum": 1, "maximum": 1 },
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 4,
            "selector": { "types_any": ["creature", "land"] },
            "conditional_placement": { "kind": "card_type", "card_type": "land", "enters_tapped": true }
        });
        let parsed = parse_search_conditional_placement_spec(6, &card_type).expect("card_type ok");
        assert!(matches!(
            parsed.conditional_placement,
            ConditionalPlacementRuleSpec::CardType {
                enters_tapped: true,
                ..
            }
        ));

        let mv = json!({
            "op": "search",
            "zone": "library",
            "destination": "hand",
            "count": { "minimum": 1, "maximum": 1 },
            "reveal": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "schema_version": 4,
            "selector": { "types": ["artifact"] },
            "conditional_placement": { "kind": "mana_value_at_most", "enters_tapped": false, "maximum": 2 }
        });
        let parsed_mv = parse_search_conditional_placement_spec(6, &mv).expect("mv ok");
        assert!(matches!(
            parsed_mv.conditional_placement,
            ConditionalPlacementRuleSpec::ManaValueAtMost { maximum: 2, .. }
        ));
    }

    #[test]
    fn parses_next_draw_replacement_and_etb_hand_exile() {
        let draw_rep = json!({
            "op": "schedule_controller_next_draw_replacement",
            "player": "$controller",
            "schema_version": 1,
            "result": { "kind": "gain_life", "payload": { "amount": 5 } }
        });
        let parsed_draw =
            parse_schedule_controller_next_draw_replacement_spec(6, &draw_rep).expect("draw ok");
        assert_eq!(
            parsed_draw.result,
            NextDrawReplacementResultSpec::GainLife { amount: 5 }
        );

        let etb = json!({
            "op": "etb_hand_exile_until_ltb",
            "target": "$target.0",
            "etb_hand_exile_until_ltb_version": 1,
            "etb_hand_exile_until_ltb": {
                "ability_pair": "etb-hand-exile-until-ltb:single-duration",
                "controller": "$controller",
                "mode": "single_duration",
                "quality": "nonland",
                "target": "$target.0"
            }
        });
        let parsed_etb = parse_etb_hand_exile_until_ltb_spec(6, &etb).expect("etb ok");
        assert_eq!(parsed_etb.etb_hand_exile_until_ltb.mode, "single_duration");
    }

    #[test]
    fn parses_gy_exile_power_multiplier_and_additional_lands() {
        let gy = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 1 }
        });
        let parsed_gy = parse_choose_target_player_graveyard_exile_spec(6, &gy).expect("gy ok");
        assert_eq!(parsed_gy.selection.kind, "one_owned_graveyard_card");

        let bite = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.1",
            "target_must_be_creature": true,
            "power_multiplier": 2,
            "schema_version": 2
        });
        let parsed_bite = parse_power_multiplier_damage_spec(6, &bite).expect("bite ok");
        assert_eq!(parsed_bite.power_multiplier, 2);

        let lands = json!({
            "op": "grant_cast_permission",
            "player": "$controller",
            "additional_land_plays": 3,
            "schema_version": 1
        });
        let parsed_lands = parse_additional_land_plays_spec(6, &lands).expect("lands ok");
        assert_eq!(parsed_lands.additional_land_plays, 3);
    }

    #[test]
    fn parses_token_creation_reflexive_and_rejects_empty_effects() {
        let tok = json!({
            "op": "create_token",
            "name": "Faerie Token",
            "controller": "$controller",
            "quantity": 2,
            "characteristics": { "type_line": "Token Creature — Faerie", "power": "1", "toughness": "1" },
            "token_creation_reflexive": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2,
                "mechanic_ids": ["tap-and-untap", "cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1 },
                "effects": [{ "op": "tap", "card": "$target.0" }]
            }
        });
        let parsed = parse_token_creation_reflexive_spec(6, &tok).expect("reflexive token ok");
        assert_eq!(parsed.quantity, 2);
        assert_eq!(parsed.token_creation_reflexive.effects.len(), 1);

        let bad = json!({
            "op": "create_token",
            "name": "Faerie Token",
            "controller": "$controller",
            "quantity": 2,
            "characteristics": {},
            "token_creation_reflexive": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2,
                "mechanic_ids": [],
                "target_schema": {},
                "effects": []
            }
        });
        assert!(parse_token_creation_reflexive_spec(6, &bad).is_err());
    }
}
