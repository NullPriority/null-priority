//! W8_HOOKLIST:
//! Additive Wave 8G submodule for multi-target, optional `up_to`, and conditional
//! `fixed_if_at_least` self-entry counter specifications.
//!
//! Covers all 3 mined diagnostic clusters from `np_project_v6_wave7_final/results.jsonl`
//! joined with `corpus_enriched_jsonl` (110/110 cards joined; 98 unique `blocked_native`
//! commander-legal cards):
//!   1. `place_counters_on_targets with maximum_targets=2`
//!      - 52 total cards (47 `blocked_native` cmd-legal / 5 `blocked_upstream`), 96 issue-rows, 51 `blocked_native` ops
//!      - Counter kinds: `+1/+1` (44), `stun` (6), `-1/-1` (1)
//!      - Amounts: fixed `u32` (`1` x 40, `2` x 2), `split_two_counter_target_amount` (sv1 x 7, sv2 x 1),
//!        `source_entry_paid_white_pairs` (sv1 x 1)
//!      - Ability kinds: `triggered` (31), `spell` (15), `activated` (5)
//!   2. `place_counters_on_targets with target \`up_to\``
//!      - 32 total cards (27 `blocked_native` cmd-legal / 5 `blocked_upstream`), 59 issue-rows, 28 `blocked_native` ops
//!      - Always `maximum_targets = 1`, `target_schema.up_to = 1`
//!      - Counter kinds: `+1/+1` (16), `stun` (6), `-1/-1` (4), `slime` (1), `indestructible` (1)
//!      - Amounts: fixed `u32` (`1` x 21, `2` x 6, `3` x 1)
//!      - Ability kinds: `triggered` (14), `activated` (12), `spell` (2)
//!   3. `unsupported dynamic self-entry counter calculation "fixed_if_at_least"`
//!      - 26 total cards (24 `blocked_native` cmd-legal / 2 `blocked_upstream`), 48 issue-rows, 24 `blocked_native` specs
//!      - Counter kinds: `+1/+1` (20), `indestructible` (3), `-1/-1` (1)
//!      - Value sources: `controller_attacked` (6), `creatures_died` (5), `controller_permanents_left` (5),
//!        `cast_from_hand` (4), `opponents_life_lost` (3), `controller_spells_cast` (1)
//!      - Params: `coefficient` in `{1, 2, 4}`, `minimum` in `{1, 2}`, `offset == 0`, `quantity == null`
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_counters_multi_ext;
//!    ```
//!
//! 2. Hook sites:
//!    - `rust/rules-runtime/src/game/lowering/w9_counters_sets.rs::lower_place_counters_on_targets`
//!      * Around line 1035 (`if max_targets != 1`):
//!        When `max_targets == 2`, validate via
//!        `w8_counters_multi_ext::validate_multi_target_counters(map, target_schema, ctx.schema_version)?`
//!        and lower once `Operation::AddCountersToTargets { group, kind, count }` lands.
//!      * Around line 1056 (`for opt_field in ["up_to", "count_parameter", "support_source_context"]`):
//!        When `opt_field == "up_to"` and `max_targets == 1`, validate via
//!        `w8_counters_multi_ext::validate_up_to_single_target_counters(map, target_schema, ctx.schema_version)?`
//!        and lower once optional-target `Operation::AddCountersToTargets` lands.
//!    - `rust/rules-runtime/src/game/lowering/entry.rs`
//!      * Around line 1519 (`unsupported dynamic self-entry counter calculation {calculation:?}`):
//!        When `calculation == "fixed_if_at_least"`, validate via
//!        `w8_counters_multi_ext::validate_fixed_if_at_least_self_entry(handler, ctx.schema_version)?`
//!        and lower once `EntryRule::DynamicCounters` gains a threshold/condition variant.
//!
//! 3. Minimal artifact additions required before runtime wiring:
//!    - `Operation::AddCountersToTargets { group: TargetGroupId, kind: CounterKind, count: MultiTargetCounterCount }`
//!      (supporting optional `up_to: 1`, `maximum_targets: 2`, and split-two allocation amounts).
//!    - `EntryRule::ConditionalCounters { kind: CounterKind, count: u32, source: FixedIfAtLeastSource, minimum: u32 }`
//!      (or a threshold variant on existing `EntryRule::DynamicCounters`).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`, zero existing file edits.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult, exact_str, exact_u32, is_version_one};
use super::quantities::lower_counter_kind;
use crate::game::artifacts::instruction::CounterKind;

/// Exact handler ID for self-entry dynamic counters.
pub const DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID: &str =
    "replacement.zone.dynamic-self-entry-counter.v1";

/// Exact key sets for strict JSON validation.
const PLACE_COUNTERS_TARGETS_V1_KEYS: &[&str] = &[
    "amount",
    "cards",
    "counter",
    "maximum_targets",
    "op",
    "source",
];
const PLACE_COUNTERS_TARGETS_V2_KEYS: &[&str] = &[
    "amount",
    "cards",
    "counter",
    "maximum_targets",
    "op",
    "schema_version",
    "source",
];
const DYNAMIC_AMOUNT_OBJECT_KEYS: &[&str] = &["kind", "schema_version"];
const FIXED_IF_AT_LEAST_HANDLER_KEYS: &[&str] = &[
    "amount_spec",
    "counter_name",
    "event",
    "handler_id",
    "rule_id",
    "schema_version",
];
const FIXED_IF_AT_LEAST_AMOUNT_KEYS: &[&str] = &[
    "calculation",
    "coefficient",
    "minimum",
    "offset",
    "quantity",
    "value_source",
];

/// Bounded upper limits matching `entry.rs` dynamic self-entry counter invariants.
const MAX_FIXED_COEFFICIENT: u32 = 16;
const MAX_FIXED_MINIMUM: u32 = 16;
const MAX_TARGET_COUNTER_AMOUNT: u32 = 16;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|key| map.contains_key(*key)) {
        return Err(LoweringError::native(format!(
            "{label} does not match its exact allowed key set {expected:?}"
        )));
    }
    Ok(())
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema version 6+"
        )));
    }
    Ok(())
}

fn require_exact_targets_op_keys(map: &Map<String, Value>, label: &str) -> LoweringResult<Option<u32>> {
    if map.contains_key("schema_version") {
        has_exact_keys(map, PLACE_COUNTERS_TARGETS_V2_KEYS, label)?;
        let sv = exact_u32(&map["schema_version"], &format!("{label}.schema_version"))?;
        if sv != 2 {
            return Err(LoweringError::native(format!(
                "{label} `schema_version` must be 2 when present (got {sv})"
            )));
        }
        Ok(Some(sv))
    } else {
        has_exact_keys(map, PLACE_COUNTERS_TARGETS_V1_KEYS, label)?;
        Ok(None)
    }
}

fn require_targets_envelope(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    if exact_str(&map["op"], &format!("{label}.op"))? != "place_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "{label} requires `op: \"place_counters_on_targets\"`"
        )));
    }
    if exact_str(&map["source"], &format!("{label}.source"))? != "$source" {
        return Err(LoweringError::native(format!(
            "{label} requires `source: \"$source\"`"
        )));
    }
    if exact_str(&map["cards"], &format!("{label}.cards"))? != "$targets" {
        return Err(LoweringError::native(format!(
            "{label} requires `cards: \"$targets\"`"
        )));
    }
    Ok(())
}

/// Amount payload variants admitted for `place_counters_on_targets` with `maximum_targets == 2`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum MultiTargetCounterAmount {
    Fixed(u32),
    SplitTwoCounterTargetAmount { schema_version: u32 },
    SourceEntryPaidWhitePairs { schema_version: u32 },
}

/// Strict typed specification for `place_counters_on_targets` with `maximum_targets == 2`
/// (47 `blocked_native` cmd-legal cards; 51 ops).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultiTargetCountersSpec {
    pub kind: CounterKind,
    pub amount: MultiTargetCounterAmount,
    pub maximum_targets: u32,
    pub up_to: Option<u32>,
    pub support_source_context: bool,
    pub payload_schema_version: Option<u32>,
}

/// Strict typed specification for `place_counters_on_targets` with `maximum_targets == 1`
/// and optional `target_schema.up_to == 1` (27 `blocked_native` cmd-legal cards; 28 ops).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpToSingleTargetCountersSpec {
    pub kind: CounterKind,
    pub count: u32,
    pub up_to: u32,
    pub payload_schema_version: Option<u32>,
}

/// Closed set of turn-history / entry value sources observed across all 24 `blocked_native`
/// commander-legal `fixed_if_at_least` self-entry counter cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum FixedIfAtLeastSource {
    ControllerAttacked,
    CreaturesDied,
    ControllerPermanentsLeft,
    CastFromHand,
    OpponentsLifeLost,
    ControllerSpellsCast,
}

impl FixedIfAtLeastSource {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller_attacked" => Ok(Self::ControllerAttacked),
            "creatures_died" => Ok(Self::CreaturesDied),
            "controller_permanents_left" => Ok(Self::ControllerPermanentsLeft),
            "cast_from_hand" => Ok(Self::CastFromHand),
            "opponents_life_lost" => Ok(Self::OpponentsLifeLost),
            "controller_spells_cast" => Ok(Self::ControllerSpellsCast),
            other => Err(LoweringError::native(format!(
                "unsupported `fixed_if_at_least` value_source `{other}`"
            ))),
        }
    }
}

/// Strict typed specification for `replacement.zone.dynamic-self-entry-counter.v1`
/// using `amount_spec.calculation == "fixed_if_at_least"` (24 `blocked_native` cmd-legal cards).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedIfAtLeastSelfEntrySpec {
    pub kind: CounterKind,
    pub source: FixedIfAtLeastSource,
    pub count: u32,
    pub minimum: u32,
}

fn validate_multi_target_amount(raw: &Value) -> LoweringResult<MultiTargetCounterAmount> {
    if let Some(n) = raw.as_u64() {
        let count = u32::try_from(n).map_err(|_| {
            LoweringError::native("multi-target counter `amount` overflows u32")
        })?;
        if !(1..=MAX_TARGET_COUNTER_AMOUNT).contains(&count) {
            return Err(LoweringError::native(format!(
                "multi-target counter `amount` {count} out of bounds (1..={MAX_TARGET_COUNTER_AMOUNT})"
            )));
        }
        return Ok(MultiTargetCounterAmount::Fixed(count));
    }

    let obj = raw.as_object().ok_or_else(|| {
        LoweringError::native(
            "multi-target counter `amount` must be a positive integer or typed amount object",
        )
    })?;
    has_exact_keys(obj, DYNAMIC_AMOUNT_OBJECT_KEYS, "multi_target_counters.amount")?;
    let kind = exact_str(&obj["kind"], "multi_target_counters.amount.kind")?;
    let sv = exact_u32(
        &obj["schema_version"],
        "multi_target_counters.amount.schema_version",
    )?;
    match kind {
        "split_two_counter_target_amount" if matches!(sv, 1 | 2) => {
            Ok(MultiTargetCounterAmount::SplitTwoCounterTargetAmount { schema_version: sv })
        }
        "source_entry_paid_white_pairs" if sv == 1 => {
            Ok(MultiTargetCounterAmount::SourceEntryPaidWhitePairs { schema_version: sv })
        }
        other => Err(LoweringError::native(format!(
            "unsupported multi-target counter amount kind `{other}` (schema_version={sv})"
        ))),
    }
}

/// Strictly validate a `place_counters_on_targets` payload with `maximum_targets == 2`.
pub fn validate_multi_target_counters(
    map: &Map<String, Value>,
    target_schema: Option<&Map<String, Value>>,
    schema_version: u16,
) -> LoweringResult<MultiTargetCountersSpec> {
    const LABEL: &str = "place_counters_on_targets(max=2)";
    require_v6(schema_version, LABEL)?;
    let payload_schema_version = require_exact_targets_op_keys(map, LABEL)?;
    require_targets_envelope(map, LABEL)?;

    let max_targets = exact_u32(&map["maximum_targets"], &format!("{LABEL}.maximum_targets"))?;
    if max_targets != 2 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `maximum_targets: 2` (got {max_targets})"
        )));
    }

    let counter_name = exact_str(&map["counter"], &format!("{LABEL}.counter"))?;
    let kind = lower_counter_kind(counter_name, schema_version)?;
    let amount = validate_multi_target_amount(&map["amount"])?;

    let mut up_to = None;
    let mut support_source_context = false;
    if let Some(ts) = target_schema {
        if let Some(raw_up_to) = ts.get("up_to") {
            let value = exact_u32(raw_up_to, &format!("{LABEL}.target_schema.up_to"))?;
            if value != 2 {
                return Err(LoweringError::native(format!(
                    "{LABEL} target_schema `up_to` must be 2 when present (got {value})"
                )));
            }
            up_to = Some(value);
        }
        if let Some(raw_support) = ts.get("support_source_context") {
            let value = exact_str(
                raw_support,
                &format!("{LABEL}.target_schema.support_source_context"),
            )?;
            if value != "permanent" {
                return Err(LoweringError::native(format!(
                    "{LABEL} unsupported `support_source_context` `{value}`"
                )));
            }
            support_source_context = true;
        }
    }

    Ok(MultiTargetCountersSpec {
        kind,
        amount,
        maximum_targets: max_targets,
        up_to,
        support_source_context,
        payload_schema_version,
    })
}

/// Strictly validate a `place_counters_on_targets` payload with `maximum_targets == 1`
/// and optional `target_schema.up_to == 1`.
pub fn validate_up_to_single_target_counters(
    map: &Map<String, Value>,
    target_schema: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<UpToSingleTargetCountersSpec> {
    const LABEL: &str = "place_counters_on_targets(up_to=1)";
    require_v6(schema_version, LABEL)?;
    let payload_schema_version = require_exact_targets_op_keys(map, LABEL)?;
    require_targets_envelope(map, LABEL)?;

    let max_targets = exact_u32(&map["maximum_targets"], &format!("{LABEL}.maximum_targets"))?;
    if max_targets != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `maximum_targets: 1` (got {max_targets})"
        )));
    }

    let raw_up_to = target_schema.get("up_to").ok_or_else(|| {
        LoweringError::native(format!("{LABEL} requires `target_schema.up_to: 1`"))
    })?;
    let up_to = exact_u32(raw_up_to, &format!("{LABEL}.target_schema.up_to"))?;
    if up_to != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `target_schema.up_to: 1` (got {up_to})"
        )));
    }

    let count = exact_u32(&map["amount"], &format!("{LABEL}.amount"))?;
    if !(1..=MAX_TARGET_COUNTER_AMOUNT).contains(&count) {
        return Err(LoweringError::native(format!(
            "{LABEL} `amount` {count} out of bounds (1..={MAX_TARGET_COUNTER_AMOUNT})"
        )));
    }

    let counter_name = exact_str(&map["counter"], &format!("{LABEL}.counter"))?;
    let kind = lower_counter_kind(counter_name, schema_version)?;

    Ok(UpToSingleTargetCountersSpec {
        kind,
        count,
        up_to,
        payload_schema_version,
    })
}

/// Strictly validate a `replacement.zone.dynamic-self-entry-counter.v1` handler
/// using `amount_spec.calculation == "fixed_if_at_least"`.
pub fn validate_fixed_if_at_least_self_entry(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<FixedIfAtLeastSelfEntrySpec> {
    const LABEL: &str = "dynamic_self_entry_counter(fixed_if_at_least)";
    require_v6(schema_version, LABEL)?;

    let map = handler
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} handler must be an object")))?;
    has_exact_keys(map, FIXED_IF_AT_LEAST_HANDLER_KEYS, LABEL)?;

    if exact_str(&map["handler_id"], &format!("{LABEL}.handler_id"))?
        != DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID
    {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `handler_id: \"{DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID}\"`"
        )));
    }
    if !is_version_one(&map["schema_version"]) {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `schema_version: 1`"
        )));
    }
    if exact_str(&map["event"], &format!("{LABEL}.event"))? != "zone.change" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `event: \"zone.change\"`"
        )));
    }
    if exact_str(&map["rule_id"], &format!("{LABEL}.rule_id"))? != "614.1c" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `rule_id: \"614.1c\"`"
        )));
    }

    let counter_name = exact_str(&map["counter_name"], &format!("{LABEL}.counter_name"))?;
    let kind = lower_counter_kind(counter_name, schema_version)?;

    let spec = map["amount_spec"].as_object().ok_or_else(|| {
        LoweringError::native(format!("{LABEL}.amount_spec must be an object"))
    })?;
    has_exact_keys(spec, FIXED_IF_AT_LEAST_AMOUNT_KEYS, &format!("{LABEL}.amount_spec"))?;

    if exact_str(&spec["calculation"], &format!("{LABEL}.amount_spec.calculation"))?
        != "fixed_if_at_least"
    {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `calculation: \"fixed_if_at_least\"`"
        )));
    }
    if !spec["quantity"].is_null() {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `quantity: null`"
        )));
    }
    let offset = exact_u32(&spec["offset"], &format!("{LABEL}.amount_spec.offset"))?;
    if offset != 0 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `offset: 0` (got {offset})"
        )));
    }
    let count = exact_u32(
        &spec["coefficient"],
        &format!("{LABEL}.amount_spec.coefficient"),
    )?;
    if !(1..=MAX_FIXED_COEFFICIENT).contains(&count) {
        return Err(LoweringError::native(format!(
            "{LABEL} `coefficient` {count} out of bounds (1..={MAX_FIXED_COEFFICIENT})"
        )));
    }
    let minimum = exact_u32(&spec["minimum"], &format!("{LABEL}.amount_spec.minimum"))?;
    if !(1..=MAX_FIXED_MINIMUM).contains(&minimum) {
        return Err(LoweringError::native(format!(
            "{LABEL} `minimum` {minimum} out of bounds (1..={MAX_FIXED_MINIMUM})"
        )));
    }

    let raw_source = exact_str(
        &spec["value_source"],
        &format!("{LABEL}.amount_spec.value_source"),
    )?;
    let source = FixedIfAtLeastSource::parse(raw_source)?;

    Ok(FixedIfAtLeastSelfEntrySpec {
        kind,
        source,
        count,
        minimum,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn multi_target_counters_accepts_fixed_and_support_context() {
        let payload = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 2
        });
        let target_schema = json!({
            "up_to": 2,
            "support_source_context": "permanent"
        });
        let spec = validate_multi_target_counters(
            payload.as_object().unwrap(),
            target_schema.as_object(),
            6,
        )
        .unwrap();
        assert_eq!(spec.kind, CounterKind::PlusOnePlusOne);
        assert_eq!(spec.amount, MultiTargetCounterAmount::Fixed(1));
        assert_eq!(spec.maximum_targets, 2);
        assert_eq!(spec.up_to, Some(2));
        assert!(spec.support_source_context);
        assert_eq!(spec.payload_schema_version, None);
    }

    #[test]
    fn multi_target_counters_accepts_split_two_and_rejects_extra_keys() {
        let payload = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "stun",
            "amount": { "kind": "split_two_counter_target_amount", "schema_version": 2 },
            "maximum_targets": 2,
            "schema_version": 2
        });
        let spec = validate_multi_target_counters(payload.as_object().unwrap(), None, 6).unwrap();
        assert_eq!(
            spec.amount,
            MultiTargetCounterAmount::SplitTwoCounterTargetAmount { schema_version: 2 }
        );
        assert_eq!(spec.payload_schema_version, Some(2));

        let mut bad = payload.as_object().unwrap().clone();
        bad.insert("unexpected".to_string(), json!(true));
        assert!(validate_multi_target_counters(&bad, None, 6).is_err());
    }

    #[test]
    fn up_to_single_target_counters_validates_and_gates_v6() {
        let payload = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "stun",
            "amount": 1,
            "maximum_targets": 1,
            "schema_version": 2
        });
        let target_schema = json!({ "up_to": 1 });
        assert!(
            validate_up_to_single_target_counters(
                payload.as_object().unwrap(),
                target_schema.as_object().unwrap(),
                5,
            )
            .is_err()
        );
        let spec = validate_up_to_single_target_counters(
            payload.as_object().unwrap(),
            target_schema.as_object().unwrap(),
            6,
        )
        .unwrap();
        assert_eq!(spec.count, 1);
        assert_eq!(spec.up_to, 1);
        assert_eq!(spec.payload_schema_version, Some(2));
    }

    #[test]
    fn fixed_if_at_least_accepts_known_sources() {
        let handler = json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_at_least",
                "coefficient": 4,
                "minimum": 1,
                "offset": 0,
                "quantity": null,
                "value_source": "creatures_died"
            }
        });
        let spec = validate_fixed_if_at_least_self_entry(&handler, 6).unwrap();
        assert_eq!(spec.kind, CounterKind::PlusOnePlusOne);
        assert_eq!(spec.source, FixedIfAtLeastSource::CreaturesDied);
        assert_eq!(spec.count, 4);
        assert_eq!(spec.minimum, 1);
    }

    #[test]
    fn fixed_if_at_least_rejects_unknown_source_and_nonzero_offset() {
        let unknown_source = json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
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
        assert!(validate_fixed_if_at_least_self_entry(&unknown_source, 6).is_err());

        let nonzero_offset = json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_at_least",
                "coefficient": 2,
                "minimum": 1,
                "offset": 1,
                "quantity": null,
                "value_source": "controller_permanents_left"
            }
        });
        assert!(validate_fixed_if_at_least_self_entry(&nonzero_offset, 6).is_err());
    }
}
