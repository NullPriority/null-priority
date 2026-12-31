//! W8_HOOKLIST:
//! Additive Wave 8N submodule for the top 8 uncovered native error clusters in
//! `np_project_v6_wave7_final/results.jsonl` ranks #481..#540 (excluding `lowered`
//! and `blocked_upstream`, skipping clusters already covered in `w8_*.rs` or
//! `w8_reports/*.json`), joined with `corpus_enriched_jsonl` (41/41 unique
//! commander-legal `blocked_native` cards joined).
//!
//! Covered clusters (ranks #481..#540, zero prior `w8_*.rs` / `w8_reports/*.json` coverage):
//!   1. Rank #486 (`counter_unless_pay` with `counter_payment_followup`) — 5 cards (5 cmd-legal)
//!      - Exact keys: `["cost", "counter_payment_followup", "op", "player", "schema_version", "stack"]`
//!      - Follow-up exact keys: `["effect", "mechanic_ids", "when"]`, `when in {"always", "paid"}`
//!      - Cost map exact keys: `["B", "C", "G", "GENERIC", "R", "U", "W"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs:5745` (`lower_counter_unless_pay`)
//!   2. Rank #488 (`modify_all_matching_permanents_until_end_of_turn` with `target_player_stat_untap_version`)
//!      - 5 cards in rank bucket (6 joined in corpus, all 6 cmd-legal)
//!      - Exact keys (v3): `["op", "player", "power", "target_player_stat_untap_version", "toughness"]`
//!      - Exact keys (v2): `["op", "player", "power", "subtypes", "target_player_stat_untap_version", "toughness"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs:120` (`lower_selection_modifier`)
//!   3. Rank #489 (`life` with `temporary_life_gain_prohibition`) — 5 cards (5 cmd-legal, 6 nodes)
//!      - Exact keys: `["op", "source", "temporary_life_gain_prohibition"]`
//!      - Nested exact keys: `["affected_player_relation", "schema_version"]`
//!      - Relations: `"opponent"`, `"controller"`, `"any"`; nested `schema_version in {1, 2}`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_life`)
//!   4. Rank #495 (trigger event `"creature.explores"`) — 5 cards (5 cmd-legal)
//!      - Exact keys: `["event"]` or `["condition", "effect_nodes", "event"]`
//!      - Condition exact keys: `["field", "op", "value"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/mod.rs` (trigger event envelope dispatch)
//!   5. Rank #505 (`cumulative_upkeep_life`) — 5 cards (5 cmd-legal)
//!      - Exact keys: `["life_per_counter", "op", "player", "source"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs` (new `Operation::CumulativeUpkeepLife`)
//!   6. Rank #506 (`double_counters_on_targets`) — 5 cards (5 cmd-legal)
//!      - Base exact keys: `["cards", "maximum_targets", "op", "schema_version", "source"]`
//!      - Announced exact keys: `["announced_target_count", "cards", "maximum_targets", "op", "schema_version", "source"]`
//!      - `maximum_targets`: positive `u32` or `{"kind": "selected_target_count", "schema_version": 1}`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs` (new `Operation::DoubleCountersOnTargets`)
//!   7. Rank #507 (`exchange_two_life_totals`) — 5 cards (5 cmd-legal)
//!      - Exact keys: `["exchange", "op", "players"]`
//!      - Nested exact keys: `["schema_version", "scope"]`
//!      - Scopes: `"two_targets"` (`["$target.0", "$target.1"]`), `"controller_and_opponent"` (`["$controller", "$target.0"]`)
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs` (new `Operation::ExchangeLifeTotals`)
//!   8. Rank #512 (`time_travel`, CR 701.55) — 5 cards (5 cmd-legal, 7 nodes)
//!      - Exact keys: `["op"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs` (new `Operation::TimeTravel`)
//!
//! Integration registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//! ```ignore
//! mod w8_tail_clusters_e;
//! ```
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`,
//! zero edits to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_SUPPORTED_SCHEMA_VERSION: u32 = 6;

const COUNTER_PAYMENT_KEYS: &[&str] = &[
    "cost",
    "counter_payment_followup",
    "op",
    "player",
    "schema_version",
    "stack",
];
const COUNTER_PAYMENT_COST_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const COUNTER_PAYMENT_FOLLOWUP_KEYS: &[&str] = &["effect", "mechanic_ids", "when"];
const CAST_X_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const STAT_UNTAP_BASE_KEYS: &[&str] = &[
    "op",
    "player",
    "power",
    "target_player_stat_untap_version",
    "toughness",
];
const STAT_UNTAP_SUBTYPES_KEYS: &[&str] = &[
    "op",
    "player",
    "power",
    "subtypes",
    "target_player_stat_untap_version",
    "toughness",
];

const TEMP_LIFE_GAIN_PROHIBITION_KEYS: &[&str] = &["op", "source", "temporary_life_gain_prohibition"];
const TEMP_LIFE_GAIN_NESTED_KEYS: &[&str] = &["affected_player_relation", "schema_version"];

const EXPLORES_EVENT_ONLY_KEYS: &[&str] = &["event"];
const EXPLORES_FULL_KEYS: &[&str] = &["condition", "effect_nodes", "event"];
const EXPLORES_CONDITION_KEYS: &[&str] = &["field", "op", "value"];

const CUMULATIVE_UPKEEP_LIFE_KEYS: &[&str] = &["life_per_counter", "op", "player", "source"];

const DOUBLE_COUNTERS_BASE_KEYS: &[&str] = &["cards", "maximum_targets", "op", "schema_version", "source"];
const DOUBLE_COUNTERS_ANNOUNCED_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "maximum_targets",
    "op",
    "schema_version",
    "source",
];
const SELECTED_TARGET_COUNT_KEYS: &[&str] = &["kind", "schema_version"];

const EXCHANGE_LIFE_TOTALS_KEYS: &[&str] = &["exchange", "op", "players"];
const EXCHANGE_LIFE_META_KEYS: &[&str] = &["schema_version", "scope"];

const TIME_TRAVEL_KEYS: &[&str] = &["op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u32, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SUPPORTED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SUPPORTED_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn ensure_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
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

fn req_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label}: expected JSON object")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be a string")))
}

fn req_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map.get(key).and_then(Value::as_u64).ok_or_else(|| {
        LoweringError::native(format!("{label}: `{key}` must be an unsigned integer"))
    })?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}: `{key}` overflows u32")))
}

fn req_i32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i32> {
    let raw = map
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be a signed integer")))?;
    i32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{label}: `{key}` overflows i32")))
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}: `{key}` must be a boolean")))
}

// =============================================================================
// 1. Rank #486: counter_unless_pay with counter_payment_followup
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXEffectAmountSpec {
    pub coefficient: u32,
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum GenericManaAmountSpec {
    Fixed(u32),
    CastX(CastXEffectAmountSpec),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPaymentCostSpec {
    pub white: u32,
    pub blue: u32,
    pub black: u32,
    pub red: u32,
    pub green: u32,
    pub colorless: u32,
    pub generic: GenericManaAmountSpec,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterPaymentFollowupWhen {
    Always,
    Paid,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPaymentFollowupSpec {
    pub effect_op: String,
    pub effect: Value,
    pub mechanic_ids: Vec<String>,
    pub when: CounterPaymentFollowupWhen,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPayFollowupSpec {
    pub op: String,
    pub player: String,
    pub stack: String,
    pub schema_version: u32,
    pub cost: CounterPaymentCostSpec,
    pub counter_payment_followup: CounterPaymentFollowupSpec,
}

pub fn parse_counter_unless_pay_followup_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<CounterUnlessPayFollowupSpec> {
    const LABEL: &str = "counter_unless_pay.counter_payment_followup";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    ensure_exact_keys(map, COUNTER_PAYMENT_KEYS, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    if op != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `counter_unless_pay`, got `{op}`"
        )));
    }
    let player = req_str(map, "player", LABEL)?;
    if player != "$target.current_controller.0" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported player ref `{player}`"
        )));
    }
    let stack = req_str(map, "stack", LABEL)?;
    if stack != "$target.0" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported stack ref `{stack}`"
        )));
    }
    let node_schema_version = req_u32(map, "schema_version", LABEL)?;
    if node_schema_version != 5 {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected node schema_version 5, got {node_schema_version}"
        )));
    }

    let cost_map = req_obj(map.get("cost").unwrap_or(&Value::Null), "counter_payment.cost")?;
    ensure_exact_keys(cost_map, COUNTER_PAYMENT_COST_KEYS, "counter_payment.cost")?;
    let generic = match cost_map.get("GENERIC").unwrap_or(&Value::Null) {
        Value::Number(num) => {
            let raw = num.as_u64().ok_or_else(|| {
                LoweringError::native("counter_payment.cost: `GENERIC` must be non-negative integer")
            })?;
            let fixed = u32::try_from(raw).map_err(|_| {
                LoweringError::native("counter_payment.cost: `GENERIC` overflows u32")
            })?;
            GenericManaAmountSpec::Fixed(fixed)
        }
        Value::Object(gmap) => {
            ensure_exact_keys(gmap, CAST_X_AMOUNT_KEYS, "counter_payment.cost.GENERIC")?;
            let kind = req_str(gmap, "kind", "counter_payment.cost.GENERIC")?;
            if kind != "cast_x_effect_amount" {
                return Err(LoweringError::native(format!(
                    "counter_payment.cost.GENERIC: unsupported kind `{kind}`"
                )));
            }
            let coefficient = req_u32(gmap, "coefficient", "counter_payment.cost.GENERIC")?;
            if coefficient == 0 {
                return Err(LoweringError::native(
                    "counter_payment.cost.GENERIC: `coefficient` must be >= 1",
                ));
            }
            let g_schema = req_u32(gmap, "schema_version", "counter_payment.cost.GENERIC")?;
            if g_schema != 1 {
                return Err(LoweringError::native(format!(
                    "counter_payment.cost.GENERIC: expected schema_version 1, got {g_schema}"
                )));
            }
            GenericManaAmountSpec::CastX(CastXEffectAmountSpec {
                coefficient,
                kind: kind.to_string(),
                schema_version: g_schema,
            })
        }
        _ => {
            return Err(LoweringError::native(
                "counter_payment.cost: `GENERIC` must be u32 or cast_x_effect_amount object",
            ));
        }
    };

    let cost = CounterPaymentCostSpec {
        white: req_u32(cost_map, "W", "counter_payment.cost")?,
        blue: req_u32(cost_map, "U", "counter_payment.cost")?,
        black: req_u32(cost_map, "B", "counter_payment.cost")?,
        red: req_u32(cost_map, "R", "counter_payment.cost")?,
        green: req_u32(cost_map, "G", "counter_payment.cost")?,
        colorless: req_u32(cost_map, "C", "counter_payment.cost")?,
        generic,
    };

    let fmap = req_obj(
        map.get("counter_payment_followup").unwrap_or(&Value::Null),
        LABEL,
    )?;
    ensure_exact_keys(fmap, COUNTER_PAYMENT_FOLLOWUP_KEYS, LABEL)?;
    let when = match req_str(fmap, "when", LABEL)? {
        "always" => CounterPaymentFollowupWhen::Always,
        "paid" => CounterPaymentFollowupWhen::Paid,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}: unsupported `when` value `{other}`"
            )));
        }
    };
    let mechanic_ids_val = fmap
        .get("mechanic_ids")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: `mechanic_ids` must be an array")))?;
    let mut mechanic_ids = Vec::with_capacity(mechanic_ids_val.len());
    for entry in mechanic_ids_val {
        let s = entry.as_str().ok_or_else(|| {
            LoweringError::native(format!("{LABEL}: `mechanic_ids` entries must be strings"))
        })?;
        if s.is_empty() {
            return Err(LoweringError::native(format!(
                "{LABEL}: `mechanic_ids` entries must be non-empty"
            )));
        }
        mechanic_ids.push(s.to_string());
    }
    let effect = fmap.get("effect").cloned().unwrap_or(Value::Null);
    let effect_map = req_obj(&effect, "counter_payment_followup.effect")?;
    let effect_op = req_str(effect_map, "op", "counter_payment_followup.effect")?;
    if effect_op.is_empty() {
        return Err(LoweringError::native(
            "counter_payment_followup.effect: `op` must be non-empty",
        ));
    }

    Ok(CounterUnlessPayFollowupSpec {
        op: op.to_string(),
        player: player.to_string(),
        stack: stack.to_string(),
        schema_version: node_schema_version,
        cost,
        counter_payment_followup: CounterPaymentFollowupSpec {
            effect_op: effect_op.to_string(),
            effect,
            mechanic_ids,
            when,
        },
    })
}

// =============================================================================
// 2. Rank #488: target_player_stat_untap_version
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetPlayerStatUntapSpec {
    pub op: String,
    pub player: String,
    pub power: i32,
    pub toughness: i32,
    pub target_player_stat_untap_version: u32,
    pub subtypes: Option<Vec<String>>,
}

pub fn parse_target_player_stat_untap_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<TargetPlayerStatUntapSpec> {
    const LABEL: &str = "modify_all_matching_permanents_until_end_of_turn.target_player_stat_untap";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    let has_subtypes = map.contains_key("subtypes");
    if has_subtypes {
        ensure_exact_keys(map, STAT_UNTAP_SUBTYPES_KEYS, LABEL)?;
    } else {
        ensure_exact_keys(map, STAT_UNTAP_BASE_KEYS, LABEL)?;
    }

    let op = req_str(map, "op", LABEL)?;
    if op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unexpected op `{op}`"
        )));
    }
    let player = req_str(map, "player", LABEL)?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported player ref `{player}`"
        )));
    }
    let version = req_u32(map, "target_player_stat_untap_version", LABEL)?;
    if version != 2 && version != 3 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported target_player_stat_untap_version {version}"
        )));
    }
    let subtypes = if has_subtypes {
        let arr = map
            .get("subtypes")
            .and_then(Value::as_array)
            .ok_or_else(|| LoweringError::native(format!("{LABEL}: `subtypes` must be an array")))?;
        if arr.is_empty() {
            return Err(LoweringError::native(format!(
                "{LABEL}: `subtypes` must be non-empty when present"
            )));
        }
        let mut out = Vec::with_capacity(arr.len());
        for item in arr {
            let s = item.as_str().ok_or_else(|| {
                LoweringError::native(format!("{LABEL}: `subtypes` entries must be strings"))
            })?;
            if s.is_empty() || s.chars().any(|c| c.is_ascii_uppercase()) {
                return Err(LoweringError::native(format!(
                    "{LABEL}: subtype `{s}` must be non-empty lowercase"
                )));
            }
            out.push(s.to_string());
        }
        Some(out)
    } else {
        None
    };

    Ok(TargetPlayerStatUntapSpec {
        op: op.to_string(),
        player: player.to_string(),
        power: req_i32(map, "power", LABEL)?,
        toughness: req_i32(map, "toughness", LABEL)?,
        target_player_stat_untap_version: version,
        subtypes,
    })
}

// =============================================================================
// 3. Rank #489: life with temporary_life_gain_prohibition
// =============================================================================

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeGainProhibitionRelation {
    Opponent,
    Controller,
    Any,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryLifeGainProhibitionInnerSpec {
    pub affected_player_relation: LifeGainProhibitionRelation,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryLifeGainProhibitionSpec {
    pub op: String,
    pub source: String,
    pub temporary_life_gain_prohibition: TemporaryLifeGainProhibitionInnerSpec,
}

pub fn parse_temporary_life_gain_prohibition_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<TemporaryLifeGainProhibitionSpec> {
    const LABEL: &str = "life.temporary_life_gain_prohibition";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    ensure_exact_keys(map, TEMP_LIFE_GAIN_PROHIBITION_KEYS, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    if op != "life" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `life`, got `{op}`"
        )));
    }
    let source = req_str(map, "source", LABEL)?;
    if source != "$stack" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected source `$stack`, got `{source}`"
        )));
    }

    let inner = req_obj(
        map.get("temporary_life_gain_prohibition").unwrap_or(&Value::Null),
        LABEL,
    )?;
    ensure_exact_keys(inner, TEMP_LIFE_GAIN_NESTED_KEYS, LABEL)?;
    let affected_player_relation = match req_str(inner, "affected_player_relation", LABEL)? {
        "opponent" => LifeGainProhibitionRelation::Opponent,
        "controller" => LifeGainProhibitionRelation::Controller,
        "any" => LifeGainProhibitionRelation::Any,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}: unsupported affected_player_relation `{other}`"
            )));
        }
    };
    let inner_schema_version = req_u32(inner, "schema_version", LABEL)?;
    if inner_schema_version != 1 && inner_schema_version != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported nested schema_version {inner_schema_version}"
        )));
    }

    Ok(TemporaryLifeGainProhibitionSpec {
        op: op.to_string(),
        source: source.to_string(),
        temporary_life_gain_prohibition: TemporaryLifeGainProhibitionInnerSpec {
            affected_player_relation,
            schema_version: inner_schema_version,
        },
    })
}

// =============================================================================
// 4. Rank #495: trigger event "creature.explores"
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerConditionSpec {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureExploresTriggerSpec {
    pub event: String,
    pub condition: Option<TriggerConditionSpec>,
    pub effect_nodes: Option<Vec<u32>>,
}

pub fn parse_creature_explores_trigger_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<CreatureExploresTriggerSpec> {
    const LABEL: &str = "trigger.creature.explores";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    let event = req_str(map, "event", LABEL)?;
    if event != "creature.explores" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected event `creature.explores`, got `{event}`"
        )));
    }

    if has_exact_keys(map, EXPLORES_EVENT_ONLY_KEYS) {
        return Ok(CreatureExploresTriggerSpec {
            event: event.to_string(),
            condition: None,
            effect_nodes: None,
        });
    }

    ensure_exact_keys(map, EXPLORES_FULL_KEYS, LABEL)?;
    let cmap = req_obj(map.get("condition").unwrap_or(&Value::Null), LABEL)?;
    ensure_exact_keys(cmap, EXPLORES_CONDITION_KEYS, "trigger.creature.explores.condition")?;
    let field = req_str(cmap, "field", LABEL)?;
    let op = req_str(cmap, "op", LABEL)?;
    let cval = req_str(cmap, "value", LABEL)?;
    if field.is_empty() || op.is_empty() || cval.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}: condition strings must be non-empty"
        )));
    }

    let nodes_arr = map
        .get("effect_nodes")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: `effect_nodes` must be an array")))?;
    if nodes_arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}: `effect_nodes` must be non-empty"
        )));
    }
    let mut effect_nodes = Vec::with_capacity(nodes_arr.len());
    for item in nodes_arr {
        let raw = item.as_u64().ok_or_else(|| {
            LoweringError::native(format!("{LABEL}: `effect_nodes` entries must be u32"))
        })?;
        let idx = u32::try_from(raw)
            .map_err(|_| LoweringError::native(format!("{LABEL}: `effect_nodes` overflows u32")))?;
        effect_nodes.push(idx);
    }

    Ok(CreatureExploresTriggerSpec {
        event: event.to_string(),
        condition: Some(TriggerConditionSpec {
            field: field.to_string(),
            op: op.to_string(),
            value: cval.to_string(),
        }),
        effect_nodes: Some(effect_nodes),
    })
}

// =============================================================================
// 5. Rank #505: cumulative_upkeep_life
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CumulativeUpkeepLifeSpec {
    pub op: String,
    pub player: String,
    pub source: String,
    pub life_per_counter: u32,
}

pub fn parse_cumulative_upkeep_life_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<CumulativeUpkeepLifeSpec> {
    const LABEL: &str = "cumulative_upkeep_life";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    ensure_exact_keys(map, CUMULATIVE_UPKEEP_LIFE_KEYS, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    if op != "cumulative_upkeep_life" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `cumulative_upkeep_life`, got `{op}`"
        )));
    }
    let player = req_str(map, "player", LABEL)?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected player `$controller`, got `{player}`"
        )));
    }
    let source = req_str(map, "source", LABEL)?;
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected source `$source`, got `{source}`"
        )));
    }
    let life_per_counter = req_u32(map, "life_per_counter", LABEL)?;
    if life_per_counter == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}: `life_per_counter` must be >= 1"
        )));
    }

    Ok(CumulativeUpkeepLifeSpec {
        op: op.to_string(),
        player: player.to_string(),
        source: source.to_string(),
        life_per_counter,
    })
}

// =============================================================================
// 6. Rank #506: double_counters_on_targets
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelectedTargetCountSpec {
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum DoubleCountersMaximumTargetsSpec {
    Fixed(u32),
    Selected(SelectedTargetCountSpec),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DoubleCountersOnTargetsSpec {
    pub op: String,
    pub cards: String,
    pub source: String,
    pub schema_version: u32,
    pub maximum_targets: DoubleCountersMaximumTargetsSpec,
    pub announced_target_count: Option<bool>,
}

pub fn parse_double_counters_on_targets_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<DoubleCountersOnTargetsSpec> {
    const LABEL: &str = "double_counters_on_targets";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    let has_announced = map.contains_key("announced_target_count");
    if has_announced {
        ensure_exact_keys(map, DOUBLE_COUNTERS_ANNOUNCED_KEYS, LABEL)?;
    } else {
        ensure_exact_keys(map, DOUBLE_COUNTERS_BASE_KEYS, LABEL)?;
    }

    let op = req_str(map, "op", LABEL)?;
    if op != "double_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `double_counters_on_targets`, got `{op}`"
        )));
    }
    let cards = req_str(map, "cards", LABEL)?;
    if cards != "$targets" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected cards `$targets`, got `{cards}`"
        )));
    }
    let source = req_str(map, "source", LABEL)?;
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected source `$source`, got `{source}`"
        )));
    }
    let node_schema_version = req_u32(map, "schema_version", LABEL)?;
    if node_schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected node schema_version 1, got {node_schema_version}"
        )));
    }

    let maximum_targets = match map.get("maximum_targets").unwrap_or(&Value::Null) {
        Value::Number(num) => {
            let raw = num.as_u64().ok_or_else(|| {
                LoweringError::native(format!("{LABEL}: `maximum_targets` must be >= 1"))
            })?;
            let count = u32::try_from(raw).map_err(|_| {
                LoweringError::native(format!("{LABEL}: `maximum_targets` overflows u32"))
            })?;
            if count == 0 {
                return Err(LoweringError::native(format!(
                    "{LABEL}: `maximum_targets` must be >= 1"
                )));
            }
            DoubleCountersMaximumTargetsSpec::Fixed(count)
        }
        Value::Object(mmap) => {
            ensure_exact_keys(mmap, SELECTED_TARGET_COUNT_KEYS, "double_counters.maximum_targets")?;
            let kind = req_str(mmap, "kind", "double_counters.maximum_targets")?;
            if kind != "selected_target_count" {
                return Err(LoweringError::native(format!(
                    "double_counters.maximum_targets: unsupported kind `{kind}`"
                )));
            }
            let m_schema = req_u32(mmap, "schema_version", "double_counters.maximum_targets")?;
            if m_schema != 1 {
                return Err(LoweringError::native(format!(
                    "double_counters.maximum_targets: expected schema_version 1, got {m_schema}"
                )));
            }
            DoubleCountersMaximumTargetsSpec::Selected(SelectedTargetCountSpec {
                kind: kind.to_string(),
                schema_version: m_schema,
            })
        }
        _ => {
            return Err(LoweringError::native(format!(
                "{LABEL}: `maximum_targets` must be u32 or selected_target_count object"
            )));
        }
    };

    let announced_target_count = if has_announced {
        Some(req_bool(map, "announced_target_count", LABEL)?)
    } else {
        None
    };

    Ok(DoubleCountersOnTargetsSpec {
        op: op.to_string(),
        cards: cards.to_string(),
        source: source.to_string(),
        schema_version: node_schema_version,
        maximum_targets,
        announced_target_count,
    })
}

// =============================================================================
// 7. Rank #507: exchange_two_life_totals
// =============================================================================

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ExchangeLifeScope {
    TwoTargets,
    ControllerAndOpponent,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeLifeMetaSpec {
    pub schema_version: u32,
    pub scope: ExchangeLifeScope,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeTwoLifeTotalsSpec {
    pub op: String,
    pub players: [String; 2],
    pub exchange: ExchangeLifeMetaSpec,
}

pub fn parse_exchange_two_life_totals_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<ExchangeTwoLifeTotalsSpec> {
    const LABEL: &str = "exchange_two_life_totals";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    ensure_exact_keys(map, EXCHANGE_LIFE_TOTALS_KEYS, LABEL)?;

    let op = req_str(map, "op", LABEL)?;
    if op != "exchange_two_life_totals" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `exchange_two_life_totals`, got `{op}`"
        )));
    }
    let meta = req_obj(map.get("exchange").unwrap_or(&Value::Null), LABEL)?;
    ensure_exact_keys(meta, EXCHANGE_LIFE_META_KEYS, "exchange_two_life_totals.exchange")?;
    let meta_schema = req_u32(meta, "schema_version", "exchange_two_life_totals.exchange")?;
    if meta_schema != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected exchange schema_version 1, got {meta_schema}"
        )));
    }
    let scope = match req_str(meta, "scope", "exchange_two_life_totals.exchange")? {
        "two_targets" => ExchangeLifeScope::TwoTargets,
        "controller_and_opponent" => ExchangeLifeScope::ControllerAndOpponent,
        other => {
            return Err(LoweringError::native(format!(
                "{LABEL}: unsupported scope `{other}`"
            )));
        }
    };

    let players_arr = map
        .get("players")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: `players` must be an array")))?;
    if players_arr.len() != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL}: `players` must contain exactly 2 entries"
        )));
    }
    let p0 = players_arr[0]
        .as_str()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: `players[0]` must be a string")))?;
    let p1 = players_arr[1]
        .as_str()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}: `players[1]` must be a string")))?;

    let valid_pair = match scope {
        ExchangeLifeScope::TwoTargets => p0 == "$target.0" && p1 == "$target.1",
        ExchangeLifeScope::ControllerAndOpponent => p0 == "$controller" && p1 == "$target.0",
    };
    if !valid_pair {
        return Err(LoweringError::native(format!(
            "{LABEL}: players [{p0:?}, {p1:?}] do not match scope {scope:?}"
        )));
    }

    Ok(ExchangeTwoLifeTotalsSpec {
        op: op.to_string(),
        players: [p0.to_string(), p1.to_string()],
        exchange: ExchangeLifeMetaSpec {
            schema_version: meta_schema,
            scope,
        },
    })
}

// =============================================================================
// 8. Rank #512: time_travel (CR 701.55)
// =============================================================================

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TimeTravelSpec {
    pub op: String,
}

pub fn parse_time_travel_spec(
    schema_version: u32,
    value: &Value,
) -> LoweringResult<TimeTravelSpec> {
    const LABEL: &str = "time_travel";
    ensure_schema_v6(schema_version, LABEL)?;
    let map = req_obj(value, LABEL)?;
    ensure_exact_keys(map, TIME_TRAVEL_KEYS, LABEL)?;
    let op = req_str(map, "op", LABEL)?;
    if op != "time_travel" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op `time_travel`, got `{op}`"
        )));
    }
    Ok(TimeTravelSpec { op: op.to_string() })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn counter_payment_followup_validates_fixed_and_cast_x_costs() {
        let fixed = json!({
            "op": "counter_unless_pay",
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "schema_version": 5,
            "cost": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 2 },
            "counter_payment_followup": {
                "when": "paid",
                "mechanic_ids": ["surveil"],
                "effect": { "op": "surveil", "count": 2, "player": "$controller" }
            }
        });
        let spec = parse_counter_unless_pay_followup_spec(6, &fixed).unwrap();
        assert_eq!(
            spec.counter_payment_followup.when,
            CounterPaymentFollowupWhen::Paid
        );
        assert_eq!(spec.counter_payment_followup.effect_op, "surveil");

        let cast_x = json!({
            "op": "counter_unless_pay",
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "schema_version": 5,
            "cost": {
                "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                "GENERIC": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
            },
            "counter_payment_followup": {
                "when": "always",
                "mechanic_ids": ["cr-119-life"],
                "effect": {
                    "op": "life",
                    "player": "$controller",
                    "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
                }
            }
        });
        let x_spec = parse_counter_unless_pay_followup_spec(6, &cast_x).unwrap();
        assert!(matches!(x_spec.cost.generic, GenericManaAmountSpec::CastX(_)));
        assert!(parse_counter_unless_pay_followup_spec(5, &fixed).is_err());
    }

    #[test]
    fn stat_untap_and_temp_life_gain_prohibition_validate_variants() {
        let v3 = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "player": "$controller",
            "power": 1,
            "toughness": 1,
            "target_player_stat_untap_version": 3
        });
        let parsed_v3 = parse_target_player_stat_untap_spec(6, &v3).unwrap();
        assert_eq!(parsed_v3.target_player_stat_untap_version, 3);
        assert!(parsed_v3.subtypes.is_none());

        let v2 = json!({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "player": "$controller",
            "power": 1,
            "toughness": 1,
            "subtypes": ["bird", "frog", "otter", "rat"],
            "target_player_stat_untap_version": 2
        });
        let parsed_v2 = parse_target_player_stat_untap_spec(6, &v2).unwrap();
        assert_eq!(parsed_v2.subtypes.as_deref().map(<[_]>::len), Some(4));

        let prohib = json!({
            "op": "life",
            "source": "$stack",
            "temporary_life_gain_prohibition": {
                "affected_player_relation": "opponent",
                "schema_version": 1
            }
        });
        let parsed_p = parse_temporary_life_gain_prohibition_spec(6, &prohib).unwrap();
        assert_eq!(
            parsed_p
                .temporary_life_gain_prohibition
                .affected_player_relation,
            LifeGainProhibitionRelation::Opponent
        );
    }

    #[test]
    fn creature_explores_and_cumulative_upkeep_life_validate_strictly() {
        let bare = json!({ "event": "creature.explores" });
        let parsed_bare = parse_creature_explores_trigger_spec(6, &bare).unwrap();
        assert!(parsed_bare.condition.is_none());

        let full = json!({
            "event": "creature.explores",
            "condition": { "field": "controller", "op": "eq", "value": "$source.controller" },
            "effect_nodes": [0, 1]
        });
        let parsed_full = parse_creature_explores_trigger_spec(6, &full).unwrap();
        assert_eq!(parsed_full.effect_nodes, Some(vec![0, 1]));

        let upkeep = json!({
            "op": "cumulative_upkeep_life",
            "player": "$controller",
            "source": "$source",
            "life_per_counter": 2
        });
        let parsed_upkeep = parse_cumulative_upkeep_life_spec(6, &upkeep).unwrap();
        assert_eq!(parsed_upkeep.life_per_counter, 2);

        let bad_upkeep = json!({
            "op": "cumulative_upkeep_life",
            "player": "$controller",
            "source": "$source",
            "life_per_counter": 0
        });
        assert!(parse_cumulative_upkeep_life_spec(6, &bad_upkeep).is_err());
    }

    #[test]
    fn double_counters_on_targets_supports_fixed_and_announced_target_count() {
        let fixed = json!({
            "op": "double_counters_on_targets",
            "cards": "$targets",
            "source": "$source",
            "maximum_targets": 2,
            "schema_version": 1
        });
        let parsed_fixed = parse_double_counters_on_targets_spec(6, &fixed).unwrap();
        assert_eq!(
            parsed_fixed.maximum_targets,
            DoubleCountersMaximumTargetsSpec::Fixed(2)
        );
        assert!(parsed_fixed.announced_target_count.is_none());

        let announced = json!({
            "op": "double_counters_on_targets",
            "cards": "$targets",
            "source": "$source",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "schema_version": 1
        });
        let parsed_ann = parse_double_counters_on_targets_spec(6, &announced).unwrap();
        assert_eq!(parsed_ann.announced_target_count, Some(true));
        assert!(matches!(
            parsed_ann.maximum_targets,
            DoubleCountersMaximumTargetsSpec::Selected(_)
        ));
    }

    #[test]
    fn exchange_life_totals_and_time_travel_validate_and_reject_unknown_keys() {
        let two_targets = json!({
            "op": "exchange_two_life_totals",
            "players": ["$target.0", "$target.1"],
            "exchange": { "schema_version": 1, "scope": "two_targets" }
        });
        let p1 = parse_exchange_two_life_totals_spec(6, &two_targets).unwrap();
        assert_eq!(p1.exchange.scope, ExchangeLifeScope::TwoTargets);

        let mismatched = json!({
            "op": "exchange_two_life_totals",
            "players": ["$controller", "$target.0"],
            "exchange": { "schema_version": 1, "scope": "two_targets" }
        });
        assert!(parse_exchange_two_life_totals_spec(6, &mismatched).is_err());

        let tt = json!({ "op": "time_travel" });
        assert_eq!(parse_time_travel_spec(6, &tt).unwrap().op, "time_travel");

        let tt_extra = json!({ "op": "time_travel", "extra": true });
        assert!(parse_time_travel_spec(6, &tt_extra).is_err());
    }
}
