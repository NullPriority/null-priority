//! W8_HOOKLIST:
//! Additive Wave 8K submodule for the top 8 uncovered native error clusters in
//! `np_project_v6_wave7_final/results.jsonl` ranks #301..#340, joined with
//! `corpus_enriched_jsonl` (100/100 unique commander-legal `blocked_native` cards joined;
//! 9 cards each in clusters #302/#304/#305/#306/#307/#308/#309, 37 cards total across
//! `schedule_fixed_object_action` with 9 specifically for `action=destroy, timing=end_of_combat`).
//!
//! Covered clusters (ranks #301..#340, zero prior `w8_*.rs` coverage):
//!   1. Rank #302 (`tap_targets` with `prohibit_next_untap`) — 9 cards (9 cmd-legal)
//!      - Exact keys: `["cards", "maximum_targets", "op", "prohibit_next_untap"]`
//!      - Observed: `cards = "$targets"`, `maximum_targets = 2`, `prohibit_next_untap = true`
//!      - Hook: `rust/rules-runtime/src/game/lowering/w7_inst_combat_tap.rs:110`
//!        (`tap_targets with prohibit_next_untap`)
//!   2. Rank #304 (`unsupported compiled printed keyword "Toxic 1"`) — 9 cards (9 cmd-legal)
//!      - Observed: Phyrexian Mite token keyword `"Toxic 1"` (damage.result.toxic)
//!      - Hook: `rust/rules-runtime/src/game/lowering/context.rs:273` and `mod.rs:1212,1898`
//!   3. Rank #305 (`unsupported ability envelope for event "land.tapped_for_mana"`) — 9 cards (9 cmd-legal)
//!      - Trigger keys: `["condition", "effect_nodes", "event"]`
//!      - Conditions: `null`, `player eq/ne $source.controller`, `land_island`, `land_basic`,
//!        `land_tap_off_turn`, and `all([land_mountain, player_is_source_opponent])`
//!      - Hook: `rust/rules-runtime/src/game/lowering/mod.rs:1547`
//!   4. Rank #306 (`unsupported dynamic self-entry counter rule "702.138c"`) — 9 cards (9 cmd-legal)
//!      - Handler: `replacement.zone.dynamic-self-entry-counter.v1`, `rule_id = "702.138c"` (Escape)
//!      - Exact keys: `["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"]`
//!      - Amount: `calculation = "fixed_if_at_least"`, `value_source = "escaped"`, `coefficient in {1, 2, 3}`,
//!        `minimum = 1`, `offset = 0`, `quantity = null`
//!      - Hook: `rust/rules-runtime/src/game/lowering/entry.rs:1493`
//!   5. Rank #307 (`intrinsic-fixed-power-block-prohibition-v1`) — 9 cards (9 cmd-legal)
//!      - Exact keys: `["applies_when_condition", "condition", "count", "declarations", "includes_planeswalkers", "matching", "mode", "opposing", "option_relation", "scope", "subject", "template_id"]`
//!      - Observed: `mode = "prohibit"`, `scope = "self"`, `declarations = ["block"]`,
//!        `opposing.stat`: `power ge 2` (5), `power le 2` (2), `power ge 3` (2)
//!      - Hook: `rust/rules-runtime/src/game/lowering/combat_restrictions.rs:1533`
//!   6. Rank #308 (`unsupported ability envelope for event "player.scried"`) — 9 cards (9 cmd-legal)
//!      - Trigger keys: `["condition", "effect_nodes", "event"]` (12 trigger entries across 9 cards)
//!      - Conditions: `player eq $source.controller` (8 cards), `player ne $source.controller` (1 card)
//!      - Hook: `rust/rules-runtime/src/game/lowering/mod.rs:1547`
//!   7. Rank #309 (`activation catalog retains unported payment or requirement field: waterbend`) — 9 cards (9 cmd-legal)
//!      - Nested value keys: `["generic", "kind", "schema_version"]`, `kind = "waterbend"`,
//!        `schema_version = 1`, `generic in {2, 3, 4, 5, 6}`
//!      - Hook: `rust/rules-runtime/src/game/lowering/activations.rs:2488`
//!   8. Rank #311 (`schedule_fixed_object_action`) — 37 cards total (9 specifically `destroy` + `end_of_combat`)
//!      - Base keys (31): `["action", "object", "op", "schema_version", "timing"]`
//!      - Counter keys (6): `["action", "amount", "counter", "object", "op", "schema_version", "source", "timing"]`
//!      - Timings: `end_of_combat` (28), `next_end_step` (6), `if_target_dies_this_turn` (3)
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs:262` (`w7_inst_flow_special::lower_schedule_fixed_object_action`)
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_tail_clusters_a;
//!    ```
//!
//! 2. Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`, zero existing file edits.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_SUPPORTED_SCHEMA_VERSION: u32 = 6;
pub const DYNAMIC_SELF_ENTRY_HANDLER_ID: &str = "replacement.zone.dynamic-self-entry-counter.v1";
pub const ESCAPE_SELF_ENTRY_RULE_ID: &str = "702.138c";
pub const FIXED_POWER_BLOCK_PROHIBITION_TEMPLATE: &str =
    "intrinsic-fixed-power-block-prohibition-v1";

const TAP_PROHIBIT_UNTAP_KEYS: &[&str] =
    &["cards", "maximum_targets", "op", "prohibit_next_untap"];
const DYNAMIC_ENTRY_KEYS: &[&str] = &[
    "amount_spec",
    "counter_name",
    "event",
    "handler_id",
    "rule_id",
    "schema_version",
];
const DYNAMIC_AMOUNT_KEYS: &[&str] = &[
    "calculation",
    "coefficient",
    "minimum",
    "offset",
    "quantity",
    "value_source",
];
const TRIGGER_ENTRY_KEYS: &[&str] = &["condition", "effect_nodes", "event"];
const WATERBEND_KEYS: &[&str] = &["generic", "kind", "schema_version"];
const SCHEDULE_FIXED_BASE_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const SCHEDULE_FIXED_COUNTER_KEYS: &[&str] = &[
    "action",
    "amount",
    "counter",
    "object",
    "op",
    "schema_version",
    "source",
    "timing",
];
const FIXED_POWER_BLOCK_KEYS: &[&str] = &[
    "applies_when_condition",
    "condition",
    "count",
    "declarations",
    "includes_planeswalkers",
    "matching",
    "mode",
    "opposing",
    "option_relation",
    "scope",
    "subject",
    "template_id",
];

fn ensure_schema_v6(schema_version: u32, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SUPPORTED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SUPPORTED_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn ensure_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label}: unexpected keys {got:?}, expected {want:?}"
        )));
    }
    Ok(())
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be a string")))
}

fn req_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be an unsigned integer")))?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}: `{key}` overflows u32")))
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be a boolean")))
}

// ---------------------------------------------------------------------------
// 1. Rank #302: tap_targets with prohibit_next_untap
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsProhibitNextUntapSpec {
    pub cards: String,
    pub maximum_targets: u32,
    pub prohibit_next_untap: bool,
}

pub fn validate_tap_targets_prohibit_next_untap(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<TapTargetsProhibitNextUntapSpec> {
    const LABEL: &str = "tap_targets[prohibit_next_untap]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, TAP_PROHIBIT_UNTAP_KEYS, LABEL)?;
    if req_str(map, "op", LABEL)? != "tap_targets" {
        return Err(LoweringError::native(format!("{LABEL}: op must be `tap_targets`")));
    }
    let cards = req_str(map, "cards", LABEL)?;
    if cards != "$targets" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported cards binding `{cards}`"
        )));
    }
    let maximum_targets = req_u32(map, "maximum_targets", LABEL)?;
    if maximum_targets == 0 || maximum_targets > 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}: maximum_targets must be in 1..=2, got {maximum_targets}"
        )));
    }
    let prohibit_next_untap = req_bool(map, "prohibit_next_untap", LABEL)?;
    if !prohibit_next_untap {
        return Err(LoweringError::native(format!(
            "{LABEL}: prohibit_next_untap must be true"
        )));
    }
    Ok(TapTargetsProhibitNextUntapSpec {
        cards: cards.to_owned(),
        maximum_targets,
        prohibit_next_untap,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #304: printed keyword "Toxic N"
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ToxicKeywordSpec {
    pub value: u32,
}

pub fn validate_toxic_keyword(raw: &str, schema_version: u32) -> LoweringResult<ToxicKeywordSpec> {
    const LABEL: &str = "printed_keyword[Toxic]";
    ensure_schema_v6(schema_version, LABEL)?;
    let num = raw
        .strip_prefix("Toxic ")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: unsupported keyword `{raw}`")))?;
    let value: u32 = num
        .parse()
        .map_err(|_| LoweringError::native(format!("{LABEL}: invalid toxic value `{num}`")))?;
    if value == 0 {
        return Err(LoweringError::native(format!("{LABEL}: value must be >= 1")));
    }
    Ok(ToxicKeywordSpec { value })
}

// ---------------------------------------------------------------------------
// 3. Rank #305: land.tapped_for_mana trigger envelope
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LandTapManaCondition {
    Any,
    PlayerEqController,
    PlayerNeController,
    LandIsland,
    LandNonbasic,
    LandMountainByOpponent,
    OffTurn,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandTappedForManaTriggerSpec {
    pub condition: LandTapManaCondition,
    pub effect_nodes: Vec<u32>,
}

fn parse_land_tap_condition(val: &Value) -> LoweringResult<LandTapManaCondition> {
    const LABEL: &str = "trigger[land.tapped_for_mana].condition";
    if val.is_null() {
        return Ok(LandTapManaCondition::Any);
    }
    let obj = val
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: must be null or object")))?;
    if let Some(all) = obj.get("all") {
        if obj.len() != 1 {
            return Err(LoweringError::native(format!("{LABEL}: `all` cannot mix with other keys")));
        }
        let arr = all
            .as_array()
            .ok_or_else(|| LoweringError::native(format!("{LABEL}: `all` must be array")))?;
        let mut saw_mountain = false;
        let mut saw_opponent = false;
        if arr.len() == 2 {
            for item in arr {
                let m = item
                    .as_object()
                    .ok_or_else(|| LoweringError::native(format!("{LABEL}: clause must be object")))?;
                ensure_exact_keys(m, &["field", "op", "value"], LABEL)?;
                let field = req_str(m, "field", LABEL)?;
                let op = req_str(m, "op", LABEL)?;
                let v = req_bool(m, "value", LABEL)?;
                match (field, op, v) {
                    ("land_mountain", "eq", true) => saw_mountain = true,
                    ("player_is_source_opponent", "eq", true) => saw_opponent = true,
                    _ => return Err(LoweringError::native(format!("{LABEL}: unsupported `all` clause `{field}`"))),
                }
            }
        }
        if saw_mountain && saw_opponent {
            return Ok(LandTapManaCondition::LandMountainByOpponent);
        }
        return Err(LoweringError::native(format!("{LABEL}: unsupported compound condition")));
    }
    ensure_exact_keys(obj, &["field", "op", "value"], LABEL)?;
    let field = req_str(obj, "field", LABEL)?;
    let op = req_str(obj, "op", LABEL)?;
    let value = &obj["value"];
    match (field, op, value.as_str(), value.as_bool()) {
        ("player", "eq", Some("$source.controller"), _) => Ok(LandTapManaCondition::PlayerEqController),
        ("player", "ne", Some("$source.controller"), _) => Ok(LandTapManaCondition::PlayerNeController),
        ("land_island", "eq", _, Some(true)) => Ok(LandTapManaCondition::LandIsland),
        ("land_basic", "eq", _, Some(false)) => Ok(LandTapManaCondition::LandNonbasic),
        ("land_tap_off_turn", "eq", _, Some(true)) => Ok(LandTapManaCondition::OffTurn),
        _ => Err(LoweringError::native(format!("{LABEL}: unsupported condition ({field}, {op})"))),
    }
}

pub fn validate_land_tapped_for_mana_trigger(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<LandTappedForManaTriggerSpec> {
    const LABEL: &str = "trigger[land.tapped_for_mana]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, TRIGGER_ENTRY_KEYS, LABEL)?;
    if req_str(map, "event", LABEL)? != "land.tapped_for_mana" {
        return Err(LoweringError::native(format!("{LABEL}: event must be `land.tapped_for_mana`")));
    }
    let condition = parse_land_tap_condition(&map["condition"])?;
    let effect_nodes = parse_effect_node_indices(&map["effect_nodes"], LABEL)?;
    Ok(LandTappedForManaTriggerSpec {
        condition,
        effect_nodes,
    })
}

fn parse_effect_node_indices(val: &Value, label: &str) -> LoweringResult<Vec<u32>> {
    let arr = val
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}: `effect_nodes` must be array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!("{label}: `effect_nodes` cannot be empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let raw = item
            .as_u64()
            .ok_or_else(|| LoweringError::native(format!("{label}: effect_node index must be u32")))?;
        out.push(
            u32::try_from(raw)
                .map_err(|_| LoweringError::native(format!("{label}: effect_node overflows u32")))?,
        );
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 4. Rank #306: dynamic self-entry counter rule "702.138c" (Escape)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EscapeSelfEntryCounterSpec {
    pub counter_name: String,
    pub coefficient: u32,
    pub minimum: u32,
    pub rule_id: String,
}

pub fn validate_escape_self_entry_counter(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<EscapeSelfEntryCounterSpec> {
    const LABEL: &str = "entry[702.138c]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, DYNAMIC_ENTRY_KEYS, LABEL)?;
    if req_u32(map, "schema_version", LABEL)? != 1 {
        return Err(LoweringError::native(format!("{LABEL}: inner schema_version must be 1")));
    }
    if req_str(map, "event", LABEL)? != "zone.change" {
        return Err(LoweringError::native(format!("{LABEL}: event must be `zone.change`")));
    }
    if req_str(map, "handler_id", LABEL)? != DYNAMIC_SELF_ENTRY_HANDLER_ID {
        return Err(LoweringError::native(format!("{LABEL}: invalid handler_id")));
    }
    let rule_id = req_str(map, "rule_id", LABEL)?;
    if rule_id != ESCAPE_SELF_ENTRY_RULE_ID {
        return Err(LoweringError::native(format!("{LABEL}: rule_id must be `{ESCAPE_SELF_ENTRY_RULE_ID}`")));
    }
    let counter_name = req_str(map, "counter_name", LABEL)?;
    if counter_name != "+1/+1" {
        return Err(LoweringError::native(format!("{LABEL}: unsupported counter_name `{counter_name}`")));
    }
    let amount = map["amount_spec"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: amount_spec must be object")))?;
    ensure_exact_keys(amount, DYNAMIC_AMOUNT_KEYS, LABEL)?;
    if req_str(amount, "calculation", LABEL)? != "fixed_if_at_least" {
        return Err(LoweringError::native(format!("{LABEL}: calculation must be `fixed_if_at_least`")));
    }
    if req_str(amount, "value_source", LABEL)? != "escaped" {
        return Err(LoweringError::native(format!("{LABEL}: value_source must be `escaped`")));
    }
    if !amount["quantity"].is_null() {
        return Err(LoweringError::native(format!("{LABEL}: quantity must be null")));
    }
    if req_u32(amount, "offset", LABEL)? != 0 {
        return Err(LoweringError::native(format!("{LABEL}: offset must be 0")));
    }
    let minimum = req_u32(amount, "minimum", LABEL)?;
    if minimum == 0 {
        return Err(LoweringError::native(format!("{LABEL}: minimum must be >= 1")));
    }
    let coefficient = req_u32(amount, "coefficient", LABEL)?;
    if coefficient == 0 {
        return Err(LoweringError::native(format!("{LABEL}: coefficient must be >= 1")));
    }
    Ok(EscapeSelfEntryCounterSpec {
        counter_name: counter_name.to_owned(),
        coefficient,
        minimum,
        rule_id: rule_id.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #307: intrinsic-fixed-power-block-prohibition-v1
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StatComparisonOp {
    Ge,
    Le,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPowerBlockProhibitionSpec {
    pub operator: StatComparisonOp,
    pub value: u32,
}

pub fn validate_fixed_power_block_prohibition(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<FixedPowerBlockProhibitionSpec> {
    const LABEL: &str = "combat_restriction[fixed_power_block_prohibition]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, FIXED_POWER_BLOCK_KEYS, LABEL)?;
    if req_str(map, "template_id", LABEL)? != FIXED_POWER_BLOCK_PROHIBITION_TEMPLATE {
        return Err(LoweringError::native(format!("{LABEL}: invalid template_id")));
    }
    if req_str(map, "mode", LABEL)? != "prohibit" {
        return Err(LoweringError::native(format!("{LABEL}: mode must be `prohibit`")));
    }
    if req_str(map, "scope", LABEL)? != "self" {
        return Err(LoweringError::native(format!("{LABEL}: scope must be `self`")));
    }
    let decls = map["declarations"]
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: declarations must be array")))?;
    if decls.len() != 1 || decls[0].as_str() != Some("block") {
        return Err(LoweringError::native(format!("{LABEL}: declarations must be [\"block\"]")));
    }
    if !map["condition"].is_null() || !map["option_relation"].is_null() {
        return Err(LoweringError::native(format!("{LABEL}: condition and option_relation must be null")));
    }
    if !req_bool(map, "applies_when_condition", LABEL)?
        || req_bool(map, "includes_planeswalkers", LABEL)?
        || req_u32(map, "count", LABEL)? != 0
    {
        return Err(LoweringError::native(format!("{LABEL}: unexpected boolean/count flags")));
    }
    let opposing = map["opposing"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: opposing must be object")))?;
    let stat = opposing
        .get("stat")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: opposing.stat must be object")))?;
    ensure_exact_keys(stat, &["operand", "operator", "stat", "value"], LABEL)?;
    if req_str(stat, "operand", LABEL)? != "fixed" || req_str(stat, "stat", LABEL)? != "power" {
        return Err(LoweringError::native(format!("{LABEL}: opposing.stat must be fixed power")));
    }
    let operator = match req_str(stat, "operator", LABEL)? {
        "ge" => StatComparisonOp::Ge,
        "le" => StatComparisonOp::Le,
        other => return Err(LoweringError::native(format!("{LABEL}: unsupported operator `{other}`"))),
    };
    let value = req_u32(stat, "value", LABEL)?;
    Ok(FixedPowerBlockProhibitionSpec { operator, value })
}

// ---------------------------------------------------------------------------
// 6. Rank #308: player.scried trigger envelope
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ScryPlayerScope {
    Controller,
    Opponent,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerScriedTriggerSpec {
    pub player_scope: ScryPlayerScope,
    pub effect_nodes: Vec<u32>,
}

pub fn validate_player_scried_trigger(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<PlayerScriedTriggerSpec> {
    const LABEL: &str = "trigger[player.scried]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, TRIGGER_ENTRY_KEYS, LABEL)?;
    if req_str(map, "event", LABEL)? != "player.scried" {
        return Err(LoweringError::native(format!("{LABEL}: event must be `player.scried`")));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: condition must be object")))?;
    ensure_exact_keys(cond, &["field", "op", "value"], LABEL)?;
    if req_str(cond, "field", LABEL)? != "player"
        || req_str(cond, "value", LABEL)? != "$source.controller"
    {
        return Err(LoweringError::native(format!("{LABEL}: condition must compare player to $source.controller")));
    }
    let player_scope = match req_str(cond, "op", LABEL)? {
        "eq" => ScryPlayerScope::Controller,
        "ne" => ScryPlayerScope::Opponent,
        other => return Err(LoweringError::native(format!("{LABEL}: unsupported op `{other}`"))),
    };
    let effect_nodes = parse_effect_node_indices(&map["effect_nodes"], LABEL)?;
    Ok(PlayerScriedTriggerSpec {
        player_scope,
        effect_nodes,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #309: activation cost waterbend
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WaterbendCostSpec {
    pub generic: u32,
}

pub fn validate_waterbend_cost(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<WaterbendCostSpec> {
    const LABEL: &str = "activation_cost[waterbend]";
    ensure_schema_v6(schema_version, LABEL)?;
    ensure_exact_keys(map, WATERBEND_KEYS, LABEL)?;
    if req_str(map, "kind", LABEL)? != "waterbend" {
        return Err(LoweringError::native(format!("{LABEL}: kind must be `waterbend`")));
    }
    if req_u32(map, "schema_version", LABEL)? != 1 {
        return Err(LoweringError::native(format!("{LABEL}: inner schema_version must be 1")));
    }
    let generic = req_u32(map, "generic", LABEL)?;
    if generic == 0 {
        return Err(LoweringError::native(format!("{LABEL}: generic must be >= 1")));
    }
    Ok(WaterbendCostSpec { generic })
}

// ---------------------------------------------------------------------------
// 8. Rank #311: schedule_fixed_object_action
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FixedObjectActionKind {
    Destroy,
    Bounce,
    Sacrifice,
    PhaseOut,
    ReturnToOwnerHand,
    ReturnToOwnerBattlefield,
    ReturnPaidSacrificeToOwner,
    ReturnSourceDeathToOwnerHand,
    TargetDeathExperience,
    PlaceCounters,
    RemoveCounters,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FixedObjectActionTiming {
    EndOfCombat,
    NextEndStep,
    IfTargetDiesThisTurn,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: FixedObjectActionKind,
    pub timing: FixedObjectActionTiming,
    pub object: String,
    pub counter: Option<String>,
    pub amount: Option<u32>,
    pub source: Option<String>,
}

pub fn validate_schedule_fixed_object_action(
    map: &Map<String, Value>,
    schema_version: u32,
) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    const LABEL: &str = "instruction[schedule_fixed_object_action]";
    ensure_schema_v6(schema_version, LABEL)?;
    let has_counter_keys = map.contains_key("counter") || map.contains_key("amount") || map.contains_key("source");
    if has_counter_keys {
        ensure_exact_keys(map, SCHEDULE_FIXED_COUNTER_KEYS, LABEL)?;
    } else {
        ensure_exact_keys(map, SCHEDULE_FIXED_BASE_KEYS, LABEL)?;
    }
    if req_str(map, "op", LABEL)? != "schedule_fixed_object_action" {
        return Err(LoweringError::native(format!("{LABEL}: op must be `schedule_fixed_object_action`")));
    }
    if req_u32(map, "schema_version", LABEL)? != 1 {
        return Err(LoweringError::native(format!("{LABEL}: inner schema_version must be 1")));
    }
    let action = match req_str(map, "action", LABEL)? {
        "destroy" => FixedObjectActionKind::Destroy,
        "bounce" => FixedObjectActionKind::Bounce,
        "sacrifice" => FixedObjectActionKind::Sacrifice,
        "phase_out" => FixedObjectActionKind::PhaseOut,
        "return_to_owner_hand" => FixedObjectActionKind::ReturnToOwnerHand,
        "return_to_owner_battlefield" => FixedObjectActionKind::ReturnToOwnerBattlefield,
        "return_paid_sacrifice_to_owner" => FixedObjectActionKind::ReturnPaidSacrificeToOwner,
        "return_source_death_to_owner_hand" => FixedObjectActionKind::ReturnSourceDeathToOwnerHand,
        "target_death_experience" => FixedObjectActionKind::TargetDeathExperience,
        "place_counters" => FixedObjectActionKind::PlaceCounters,
        "remove_counters" => FixedObjectActionKind::RemoveCounters,
        other => return Err(LoweringError::native(format!("{LABEL}: unsupported action `{other}`"))),
    };
    let timing = match req_str(map, "timing", LABEL)? {
        "end_of_combat" => FixedObjectActionTiming::EndOfCombat,
        "next_end_step" => FixedObjectActionTiming::NextEndStep,
        "if_target_dies_this_turn" => FixedObjectActionTiming::IfTargetDiesThisTurn,
        other => return Err(LoweringError::native(format!("{LABEL}: unsupported timing `{other}`"))),
    };
    let object = req_str(map, "object", LABEL)?;
    let valid_object = matches!(
        object,
        "$source.zone_object"
            | "$event.block_counterpart"
            | "$event.damaged_permanent"
            | "$event.permanent_object"
            | "$target.0"
            | "$context.paid_sacrifice_arrivals"
            | "$context.death_battlefield_arrivals"
    );
    if !valid_object {
        return Err(LoweringError::native(format!("{LABEL}: unsupported object binding `{object}`")));
    }
    let (counter, amount, source) = if has_counter_keys {
        if !matches!(
            action,
            FixedObjectActionKind::PlaceCounters | FixedObjectActionKind::RemoveCounters
        ) {
            return Err(LoweringError::native(format!("{LABEL}: counter keys only allowed for counter actions")));
        }
        (
            Some(req_str(map, "counter", LABEL)?.to_owned()),
            Some(req_u32(map, "amount", LABEL)?),
            Some(req_str(map, "source", LABEL)?.to_owned()),
        )
    } else {
        if matches!(
            action,
            FixedObjectActionKind::PlaceCounters | FixedObjectActionKind::RemoveCounters
        ) {
            return Err(LoweringError::native(format!("{LABEL}: counter actions require counter/amount/source keys")));
        }
        (None, None, None)
    };
    Ok(ScheduleFixedObjectActionSpec {
        action,
        timing,
        object: object.to_owned(),
        counter,
        amount,
        source,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test fixture must be JSON object")
    }

    #[test]
    fn test_tap_targets_prohibit_next_untap_and_toxic_keyword() {
        let ok = json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true
        });
        let spec = validate_tap_targets_prohibit_next_untap(as_map(&ok), 6).unwrap();
        assert_eq!(spec.maximum_targets, 2);
        assert!(spec.prohibit_next_untap);
        assert!(validate_tap_targets_prohibit_next_untap(as_map(&ok), 5).is_err());

        let extra = json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true,
            "extra": 1
        });
        assert!(validate_tap_targets_prohibit_next_untap(as_map(&extra), 6).is_err());

        let toxic = validate_toxic_keyword("Toxic 1", 6).unwrap();
        assert_eq!(toxic.value, 1);
        assert!(validate_toxic_keyword("Toxic 0", 6).is_err());
        assert!(validate_toxic_keyword("Toxic 1", 5).is_err());
    }

    #[test]
    fn test_land_tapped_for_mana_and_player_scried_envelopes() {
        let any_land = json!({"event": "land.tapped_for_mana", "condition": null, "effect_nodes": [0]});
        assert_eq!(
            validate_land_tapped_for_mana_trigger(as_map(&any_land), 6).unwrap().condition,
            LandTapManaCondition::Any
        );
        let mtn = json!({
            "event": "land.tapped_for_mana",
            "condition": {"all": [
                {"field": "land_mountain", "op": "eq", "value": true},
                {"field": "player_is_source_opponent", "op": "eq", "value": true}
            ]},
            "effect_nodes": [0]
        });
        assert_eq!(
            validate_land_tapped_for_mana_trigger(as_map(&mtn), 6).unwrap().condition,
            LandTapManaCondition::LandMountainByOpponent
        );

        let scry = json!({
            "event": "player.scried",
            "condition": {"field": "player", "op": "ne", "value": "$source.controller"},
            "effect_nodes": [0]
        });
        let scry_spec = validate_player_scried_trigger(as_map(&scry), 6).unwrap();
        assert_eq!(scry_spec.player_scope, ScryPlayerScope::Opponent);
        assert!(validate_player_scried_trigger(as_map(&scry), 5).is_err());
    }

    #[test]
    fn test_escape_self_entry_counter_702_138c() {
        let ok = json!({
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "702.138c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_at_least",
                "coefficient": 2,
                "minimum": 1,
                "offset": 0,
                "quantity": null,
                "value_source": "escaped"
            }
        });
        let spec = validate_escape_self_entry_counter(as_map(&ok), 6).unwrap();
        assert_eq!(spec.coefficient, 2);
        assert_eq!(spec.rule_id, "702.138c");
        assert!(validate_escape_self_entry_counter(as_map(&ok), 5).is_err());

        let bad_rule = json!({
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_at_least",
                "coefficient": 1,
                "minimum": 1,
                "offset": 0,
                "quantity": null,
                "value_source": "escaped"
            }
        });
        assert!(validate_escape_self_entry_counter(as_map(&bad_rule), 6).is_err());
    }

    #[test]
    fn test_fixed_power_block_prohibition_and_waterbend() {
        let block = json!({
            "template_id": "intrinsic-fixed-power-block-prohibition-v1",
            "mode": "prohibit",
            "scope": "self",
            "declarations": ["block"],
            "condition": null,
            "option_relation": null,
            "applies_when_condition": true,
            "includes_planeswalkers": false,
            "count": 0,
            "subject": {},
            "matching": {},
            "opposing": {
                "stat": {"operand": "fixed", "operator": "ge", "stat": "power", "value": 3}
            }
        });
        let spec = validate_fixed_power_block_prohibition(as_map(&block), 6).unwrap();
        assert_eq!(spec.operator, StatComparisonOp::Ge);
        assert_eq!(spec.value, 3);
        assert!(validate_fixed_power_block_prohibition(as_map(&block), 5).is_err());

        let wb = json!({"kind": "waterbend", "generic": 4, "schema_version": 1});
        assert_eq!(validate_waterbend_cost(as_map(&wb), 6).unwrap().generic, 4);
        let wb_zero = json!({"kind": "waterbend", "generic": 0, "schema_version": 1});
        assert!(validate_waterbend_cost(as_map(&wb_zero), 6).is_err());
    }

    #[test]
    fn test_schedule_fixed_object_action_base_and_counter_shapes() {
        let destroy = json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "timing": "end_of_combat",
            "object": "$event.damaged_permanent"
        });
        let d_spec = validate_schedule_fixed_object_action(as_map(&destroy), 6).unwrap();
        assert_eq!(d_spec.action, FixedObjectActionKind::Destroy);
        assert_eq!(d_spec.timing, FixedObjectActionTiming::EndOfCombat);
        assert!(d_spec.counter.is_none());

        let counters = json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "place_counters",
            "timing": "end_of_combat",
            "object": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        });
        let c_spec = validate_schedule_fixed_object_action(as_map(&counters), 6).unwrap();
        assert_eq!(c_spec.action, FixedObjectActionKind::PlaceCounters);
        assert_eq!(c_spec.amount, Some(1));
        assert!(validate_schedule_fixed_object_action(as_map(&counters), 5).is_err());

        let bad_missing = json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "place_counters",
            "timing": "end_of_combat",
            "object": "$source.zone_object"
        });
        assert!(validate_schedule_fixed_object_action(as_map(&bad_missing), 6).is_err());
    }
}
