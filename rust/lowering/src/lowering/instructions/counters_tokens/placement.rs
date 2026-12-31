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

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringError, LoweringResult, exact_str, exact_u32, is_version_one};
use crate::lowering::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::instruction::CounterKind;

/// Exact handler ID for self-entry dynamic counters.
pub(crate) const DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID: &str =
    "replacement.zone.dynamic-self-entry-counter.v1";

/// Exact opcode and rule ID for CR 702.43a modular LKI counter transfer
/// (`modular-lki-counter-transfer-v1`: 23/23 identical corpus cards, 17 solo last-blocker).
pub(crate) const OFFER_MODULAR_COUNTER_TRANSFER_OP: &str = "offer_modular_counter_transfer";
pub(crate) const MODULAR_RULE_ID: &str = "702.43a";

/// Exact opcode for fixed self-counter keyword actions (`monstrosity`, `vanishing_upkeep`,
/// `vanishing_sacrifice`, `fading`).
pub(crate) const FIXED_SELF_COUNTER_KEYWORD_ACTION_OP: &str = "fixed_self_counter_keyword_action";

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
const MODULAR_COUNTER_TRANSFER_KEYS: &[&str] = &[
    "amount",
    "card",
    "counter_snapshot",
    "op",
    "player",
    "rule_id",
    "source",
];
const FIXED_SELF_COUNTER_KEYWORD_ACTION_KEYS: &[&str] = &[
    "action",
    "amount",
    "op",
    "source",
];

/// Bounded upper limits matching `entry.rs` dynamic self-entry counter invariants.
const MAX_FIXED_COEFFICIENT: u32 = 16;
const MAX_FIXED_MINIMUM: u32 = 16;
const MAX_TARGET_COUNTER_AMOUNT: u32 = 16;
const MAX_MONSTROSITY_AMOUNT: u32 = 64;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|key| map.contains_key(*key)) {
        return Err(LoweringError::native(format!(
            "{label} does not match its exact allowed key set {expected:?}"
        )));
    }
    Ok(())
}

use crate::lowering::context::require_v6_version_plus as require_v6;

fn require_exact_targets_op_keys(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<Option<u32>> {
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
pub(crate) enum MultiTargetCounterAmount {
    Fixed(u32),
    SplitTwoCounterTargetAmount { schema_version: u32 },
    SourceEntryPaidWhitePairs { schema_version: u32 },
}

/// Source context for support (`support_source_context` on `target_schema`).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum MultiTargetSupportSourceContext {
    Permanent,
    Spell,
}

impl MultiTargetSupportSourceContext {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "permanent" => Ok(Self::Permanent),
            "spell" => Ok(Self::Spell),
            other => Err(LoweringError::native(format!(
                "unsupported `support_source_context` `{other}`"
            ))),
        }
    }
}

/// Strict typed specification for `place_counters_on_targets` with `maximum_targets == 2`
/// (47 `blocked_native` cmd-legal cards; 51 ops).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct MultiTargetCountersSpec {
    pub(crate) kind: CounterKind,
    pub(crate) amount: MultiTargetCounterAmount,
    pub(crate) maximum_targets: u32,
    pub(crate) up_to: Option<u32>,
    pub(crate) support_source_context: bool,
    pub(crate) payload_schema_version: Option<u32>,
}

/// Strict typed specification for `place_counters_on_targets` with `maximum_targets == 1`
/// and optional `target_schema.up_to == 1` (27 `blocked_native` cmd-legal cards; 28 ops).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct UpToSingleTargetCountersSpec {
    pub(crate) kind: CounterKind,
    pub(crate) count: u32,
    pub(crate) up_to: u32,
    pub(crate) payload_schema_version: Option<u32>,
}

/// Closed set of turn-history / entry value sources observed across all 24 `blocked_native`
/// commander-legal `fixed_if_at_least` self-entry counter cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum FixedIfAtLeastSource {
    ControllerAttacked,
    CreaturesDied,
    ControllerPermanentsLeft,
    CastFromHand,
    OpponentsLifeLost,
    ControllerSpellsCast,
    Escaped,
}

impl FixedIfAtLeastSource {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller_attacked" => Ok(Self::ControllerAttacked),
            "creatures_died" => Ok(Self::CreaturesDied),
            "controller_permanents_left" => Ok(Self::ControllerPermanentsLeft),
            "cast_from_hand" => Ok(Self::CastFromHand),
            "opponents_life_lost" => Ok(Self::OpponentsLifeLost),
            "controller_spells_cast" => Ok(Self::ControllerSpellsCast),
            "escaped" => Ok(Self::Escaped),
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
pub(crate) struct FixedIfAtLeastSelfEntrySpec {
    pub(crate) kind: CounterKind,
    pub(crate) source: FixedIfAtLeastSource,
    pub(crate) count: u32,
    pub(crate) minimum: u32,
}

/// Closed set of value sources observed across the 2 `fixed_if_below` self-entry counter cards
/// (*Freestrider Commando*: `mana_was_spent`, *Steel Exemplar*: `mana_colors_spent`).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum FixedIfBelowSource {
    ManaWasSpent,
    ManaColorsSpent,
}

impl FixedIfBelowSource {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "mana_was_spent" => Ok(Self::ManaWasSpent),
            "mana_colors_spent" => Ok(Self::ManaColorsSpent),
            other => Err(LoweringError::native(format!(
                "unsupported `fixed_if_below` value_source `{other}`"
            ))),
        }
    }
}

/// Strict typed specification for `replacement.zone.dynamic-self-entry-counter.v1`
/// using `amount_spec.calculation == "fixed_if_below"`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedIfBelowSelfEntrySpec {
    pub(crate) kind: CounterKind,
    pub(crate) source: FixedIfBelowSource,
    pub(crate) count: u32,
    pub(crate) minimum: u32,
}

/// Strict typed specification for `offer_modular_counter_transfer`
/// (`modular-lki-counter-transfer-v1`, CR 702.43a, 23 corpus cards / 17 solo last-blocker).
///
/// All 23 corpus occurrences share the exact envelope:
/// - `event == "permanent.graveyard.self"`, `active_zone == "battlefield"`
/// - `target_schema == { categories: ["permanent"], count: 1, types_all: ["artifact", "creature"], zones: ["battlefield"] }`
/// - op fields: `amount: "$context.modular_counter_count"`, `card: "$target.0"`,
///   `counter_snapshot: "$context.modular_counter_snapshot"`, `player: "$controller"`,
///   `rule_id: "702.43a"`, `source: "$stack"`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ModularCounterTransferSpec {
    pub(crate) target_slot: u8,
    pub(crate) requires_artifact_creature_target: bool,
}

/// Amount payload for `fixed_self_counter_keyword_action` with `action: "monstrosity"`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum MonstrosityAmount {
    Fixed(u32),
    X,
}

/// Strict typed specification for `fixed_self_counter_keyword_action` (`action: "monstrosity"`).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct MonstrositySpec {
    pub(crate) amount: MonstrosityAmount,
}

/// Strict typed specification for `fixed_self_counter_keyword_action` (`action: "vanishing_upkeep"`).
///
/// Shares the exact envelope `event == "step.begin"`, `active_zone == "battlefield"`, `amount == 1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VanishingUpkeepSpec {
    pub(crate) remove_time_counters: u32,
}

/// Strict typed specification for `fixed_self_counter_keyword_action` (`action: "vanishing_sacrifice"`).
///
/// Shares the exact envelope `event == "counter.removed"`, `active_zone == "battlefield"`, `amount == 1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VanishingSacrificeSpec {
    pub(crate) sacrifice_on_last_time_counter: bool,
}

/// Strict typed specification for `fixed_self_counter_keyword_action` (`action: "fading"`).
///
/// Shares the exact envelope `event == "step.begin"`, `active_zone == "battlefield"`, `amount == 1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FadingSpec {
    pub(crate) remove_fade_counters: u32,
}

fn validate_multi_target_amount(raw: &Value) -> LoweringResult<MultiTargetCounterAmount> {
    if let Some(n) = raw.as_u64() {
        let count = u32::try_from(n)
            .map_err(|_| LoweringError::native("multi-target counter `amount` overflows u32"))?;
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
    has_exact_keys(
        obj,
        DYNAMIC_AMOUNT_OBJECT_KEYS,
        "multi_target_counters.amount",
    )?;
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
pub(crate) fn validate_multi_target_counters(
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
            let _ = MultiTargetSupportSourceContext::parse(value).map_err(|_| {
                LoweringError::native(format!(
                    "{LABEL} unsupported `support_source_context` `{value}`"
                ))
            })?;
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
pub(crate) fn validate_up_to_single_target_counters(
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
pub(crate) fn validate_fixed_if_at_least_self_entry(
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
    let rule_id = exact_str(&map["rule_id"], &format!("{LABEL}.rule_id"))?;
    if rule_id != "614.1c" && rule_id != "702.138c" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `rule_id: \"614.1c\"` or `\"702.138c\"`"
        )));
    }

    let counter_name = exact_str(&map["counter_name"], &format!("{LABEL}.counter_name"))?;
    let kind = lower_counter_kind(counter_name, schema_version)?;

    let spec = map["amount_spec"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.amount_spec must be an object")))?;
    has_exact_keys(
        spec,
        FIXED_IF_AT_LEAST_AMOUNT_KEYS,
        &format!("{LABEL}.amount_spec"),
    )?;

    if exact_str(
        &spec["calculation"],
        &format!("{LABEL}.amount_spec.calculation"),
    )? != "fixed_if_at_least"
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
    if rule_id == "702.138c" {
        if source != FixedIfAtLeastSource::Escaped || minimum != 1 {
            return Err(LoweringError::native(format!(
                "{LABEL} `rule_id: \"702.138c\"` requires `value_source: \"escaped\"` and `minimum: 1`"
            )));
        }
    } else if source == FixedIfAtLeastSource::Escaped {
        return Err(LoweringError::native(format!(
            "{LABEL} `value_source: \"escaped\"` requires `rule_id: \"702.138c\"`"
        )));
    }

    Ok(FixedIfAtLeastSelfEntrySpec {
        kind,
        source,
        count,
        minimum,
    })
}

/// Strictly validate a `replacement.zone.dynamic-self-entry-counter.v1` handler
/// using `amount_spec.calculation == "fixed_if_below"`.
pub(crate) fn validate_fixed_if_below_self_entry(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<FixedIfBelowSelfEntrySpec> {
    const LABEL: &str = "dynamic_self_entry_counter(fixed_if_below)";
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

    let spec = map["amount_spec"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.amount_spec must be an object")))?;
    has_exact_keys(
        spec,
        FIXED_IF_AT_LEAST_AMOUNT_KEYS,
        &format!("{LABEL}.amount_spec"),
    )?;

    if exact_str(
        &spec["calculation"],
        &format!("{LABEL}.amount_spec.calculation"),
    )? != "fixed_if_below"
    {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `calculation: \"fixed_if_below\"`"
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
    let source = FixedIfBelowSource::parse(raw_source)?;

    Ok(FixedIfBelowSelfEntrySpec {
        kind,
        source,
        count,
        minimum,
    })
}

fn require_exact_str_array(value: &Value, expected: &[&str], label: &str) -> LoweringResult<()> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if arr.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} must have exact entries {expected:?}"
        )));
    }
    for (item, exp) in arr.iter().zip(expected.iter()) {
        if exact_str(item, label)? != *exp {
            return Err(LoweringError::native(format!(
                "{label} must have exact entries {expected:?}"
            )));
        }
    }
    Ok(())
}

/// Strictly validate an `offer_modular_counter_transfer` instruction and its CR 702.43a
/// trigger/target envelope (`modular-lki-counter-transfer-v1`).
pub(crate) fn validate_modular_counter_transfer(
    map: &Map<String, Value>,
    event: &str,
    active_zone: &str,
    target_schema: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ModularCounterTransferSpec> {
    const LABEL: &str = "offer_modular_counter_transfer";
    require_v6(schema_version, LABEL)?;
    has_exact_keys(map, MODULAR_COUNTER_TRANSFER_KEYS, LABEL)?;

    if event != "permanent.graveyard.self" || active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires event frame `permanent.graveyard.self:battlefield` (got `{event}:{active_zone}`)"
        )));
    }

    for (key, expected) in [
        ("op", OFFER_MODULAR_COUNTER_TRANSFER_OP),
        ("amount", "$context.modular_counter_count"),
        ("card", "$target.0"),
        ("counter_snapshot", "$context.modular_counter_snapshot"),
        ("player", "$controller"),
        ("rule_id", MODULAR_RULE_ID),
        ("source", "$stack"),
    ] {
        let actual = exact_str(&map[key], &format!("{LABEL}.{key}"))?;
        if actual != expected {
            return Err(LoweringError::native(format!(
                "{LABEL} requires `{key}: \"{expected}\"` (got `{actual}`)"
            )));
        }
    }

    has_exact_keys(
        target_schema,
        &["categories", "count", "types_all", "zones"],
        &format!("{LABEL}.target_schema"),
    )?;
    require_exact_str_array(
        &target_schema["categories"],
        &["permanent"],
        &format!("{LABEL}.target_schema.categories"),
    )?;
    let count = exact_u32(
        &target_schema["count"],
        &format!("{LABEL}.target_schema.count"),
    )?;
    if count != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `target_schema.count: 1` (got {count})"
        )));
    }
    require_exact_str_array(
        &target_schema["types_all"],
        &["artifact", "creature"],
        &format!("{LABEL}.target_schema.types_all"),
    )?;
    require_exact_str_array(
        &target_schema["zones"],
        &["battlefield"],
        &format!("{LABEL}.target_schema.zones"),
    )?;

    Ok(ModularCounterTransferSpec {
        target_slot: 0,
        requires_artifact_creature_target: true,
    })
}

fn require_self_counter_keyword_envelope(
    map: &Map<String, Value>,
    expected_action: &str,
    label: &str,
) -> LoweringResult<()> {
    has_exact_keys(map, FIXED_SELF_COUNTER_KEYWORD_ACTION_KEYS, label)?;
    let op = exact_str(&map["op"], &format!("{label}.op"))?;
    if op != FIXED_SELF_COUNTER_KEYWORD_ACTION_OP {
        return Err(LoweringError::native(format!(
            "{label} requires `op: \"{FIXED_SELF_COUNTER_KEYWORD_ACTION_OP}\"` (got `{op}`)"
        )));
    }
    let action = exact_str(&map["action"], &format!("{label}.action"))?;
    if action != expected_action {
        return Err(LoweringError::native(format!(
            "{label} requires `action: \"{expected_action}\"` (got `{action}`)"
        )));
    }
    let source = exact_str(&map["source"], &format!("{label}.source"))?;
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "{label} requires `source: \"$source\"` (got `{source}`)"
        )));
    }
    Ok(())
}

/// Strictly validate a `fixed_self_counter_keyword_action` payload with `action: "monstrosity"`.
pub(crate) fn validate_monstrosity_action(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<MonstrositySpec> {
    const LABEL: &str = "fixed_self_counter_keyword_action(monstrosity)";
    require_v6(schema_version, LABEL)?;
    require_self_counter_keyword_envelope(map, "monstrosity", LABEL)?;

    let amount = if let Some(s) = map["amount"].as_str() {
        if s == "$x" {
            MonstrosityAmount::X
        } else {
            return Err(LoweringError::native(format!(
                "{LABEL} unsupported string `amount` `{s}` (expected `\"$x\"`)"
            )));
        }
    } else {
        let count = exact_u32(&map["amount"], &format!("{LABEL}.amount"))?;
        if count > MAX_MONSTROSITY_AMOUNT {
            return Err(LoweringError::native(format!(
                "{LABEL} `amount` {count} out of bounds (0..={MAX_MONSTROSITY_AMOUNT})"
            )));
        }
        MonstrosityAmount::Fixed(count)
    };

    Ok(MonstrositySpec { amount })
}

/// Strictly validate a `fixed_self_counter_keyword_action` payload with `action: "vanishing_upkeep"`.
pub(crate) fn validate_vanishing_upkeep_action(
    map: &Map<String, Value>,
    event: &str,
    active_zone: &str,
    schema_version: u16,
) -> LoweringResult<VanishingUpkeepSpec> {
    const LABEL: &str = "fixed_self_counter_keyword_action(vanishing_upkeep)";
    require_v6(schema_version, LABEL)?;
    require_self_counter_keyword_envelope(map, "vanishing_upkeep", LABEL)?;
    if event != "step.begin" || active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires event frame `step.begin:battlefield` (got `{event}:{active_zone}`)"
        )));
    }
    let amount = exact_u32(&map["amount"], &format!("{LABEL}.amount"))?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `amount: 1` (got {amount})"
        )));
    }
    Ok(VanishingUpkeepSpec {
        remove_time_counters: amount,
    })
}

/// Strictly validate a `fixed_self_counter_keyword_action` payload with `action: "vanishing_sacrifice"`.
pub(crate) fn validate_vanishing_sacrifice_action(
    map: &Map<String, Value>,
    event: &str,
    active_zone: &str,
    schema_version: u16,
) -> LoweringResult<VanishingSacrificeSpec> {
    const LABEL: &str = "fixed_self_counter_keyword_action(vanishing_sacrifice)";
    require_v6(schema_version, LABEL)?;
    require_self_counter_keyword_envelope(map, "vanishing_sacrifice", LABEL)?;
    if event != "counter.removed" || active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires event frame `counter.removed:battlefield` (got `{event}:{active_zone}`)"
        )));
    }
    let amount = exact_u32(&map["amount"], &format!("{LABEL}.amount"))?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `amount: 1` (got {amount})"
        )));
    }
    Ok(VanishingSacrificeSpec {
        sacrifice_on_last_time_counter: true,
    })
}

/// Strictly validate a `fixed_self_counter_keyword_action` payload with `action: "fading"`.
pub(crate) fn validate_fading_action(
    map: &Map<String, Value>,
    event: &str,
    active_zone: &str,
    schema_version: u16,
) -> LoweringResult<FadingSpec> {
    const LABEL: &str = "fixed_self_counter_keyword_action(fading)";
    require_v6(schema_version, LABEL)?;
    require_self_counter_keyword_envelope(map, "fading", LABEL)?;
    if event != "step.begin" || active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL} requires event frame `step.begin:battlefield` (got `{event}:{active_zone}`)"
        )));
    }
    let amount = exact_u32(&map["amount"], &format!("{LABEL}.amount"))?;
    if amount != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL} requires `amount: 1` (got {amount})"
        )));
    }
    Ok(FadingSpec {
        remove_fade_counters: amount,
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

        // Also accept support_source_context: "spell".
        let spell_ts = json!({
            "up_to": 2,
            "support_source_context": "spell"
        });
        let spell_spec = validate_multi_target_counters(
            payload.as_object().unwrap(),
            spell_ts.as_object(),
            6,
        )
        .unwrap();
        assert!(spell_spec.support_source_context);
        assert_eq!(
            MultiTargetSupportSourceContext::parse("spell").unwrap(),
            MultiTargetSupportSourceContext::Spell
        );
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

    #[test]
    fn cryogen_relic_up_to_single_target_and_paid_white_pairs_validate() {
        // Real corpus payload & target schema for Cryogen Relic (106e9c0d-67a2-4db7-97d9-03e1ea1b40b5).
        let cryogen_payload = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "stun",
            "amount": 1,
            "maximum_targets": 1
        });
        let cryogen_targets = json!({
            "categories": ["permanent"],
            "state_predicate": {
                "counter_name": null,
                "entered_this_turn": false,
                "minimum_counter_count": null,
                "tapped": true
            },
            "types_any": ["creature"],
            "up_to": 1,
            "zones": ["battlefield"]
        });
        let spec = validate_up_to_single_target_counters(
            cryogen_payload.as_object().unwrap(),
            cryogen_targets.as_object().unwrap(),
            6,
        )
        .unwrap();
        assert_eq!(spec.kind, CounterKind::Stun);
        assert_eq!(spec.count, 1);
        assert_eq!(spec.up_to, 1);
        assert_eq!(spec.payload_schema_version, None);

        // Real enter_self variant: source_entry_paid_white_pairs (maximum_targets=2).
        let paid_white = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "source_entry_paid_white_pairs", "schema_version": 1 },
            "maximum_targets": 2,
            "schema_version": 2
        });
        let ts = json!({ "up_to": 2 });
        let spec = validate_multi_target_counters(
            paid_white.as_object().unwrap(),
            ts.as_object(),
            6,
        )
        .unwrap();
        assert_eq!(
            spec.amount,
            MultiTargetCounterAmount::SourceEntryPaidWhitePairs { schema_version: 1 }
        );
        assert_eq!(spec.up_to, Some(2));
    }

    #[test]
    fn modular_counter_transfer_validates_and_fails_closed() {
        let payload = json!({
            "op": "offer_modular_counter_transfer",
            "amount": "$context.modular_counter_count",
            "card": "$target.0",
            "counter_snapshot": "$context.modular_counter_snapshot",
            "player": "$controller",
            "rule_id": "702.43a",
            "source": "$stack"
        });
        let target_schema = json!({
            "categories": ["permanent"],
            "count": 1,
            "types_all": ["artifact", "creature"],
            "zones": ["battlefield"]
        });

        let spec = validate_modular_counter_transfer(
            payload.as_object().unwrap(),
            "permanent.graveyard.self",
            "battlefield",
            target_schema.as_object().unwrap(),
            6,
        )
        .unwrap();
        assert_eq!(spec.target_slot, 0);
        assert!(spec.requires_artifact_creature_target);

        // Reject schema < 6 and wrong event frame.
        assert!(
            validate_modular_counter_transfer(
                payload.as_object().unwrap(),
                "permanent.graveyard.self",
                "battlefield",
                target_schema.as_object().unwrap(),
                5,
            )
            .is_err()
        );
        assert!(
            validate_modular_counter_transfer(
                payload.as_object().unwrap(),
                "creature.dies.self",
                "battlefield",
                target_schema.as_object().unwrap(),
                6,
            )
            .is_err()
        );

        // Reject extra op key.
        let mut extra = payload.as_object().unwrap().clone();
        extra.insert("extra".to_string(), json!(1));
        assert!(
            validate_modular_counter_transfer(
                &extra,
                "permanent.graveyard.self",
                "battlefield",
                target_schema.as_object().unwrap(),
                6,
            )
            .is_err()
        );

        // Reject wrong target types_all.
        let bad_targets = json!({
            "categories": ["permanent"],
            "count": 1,
            "types_all": ["creature"],
            "zones": ["battlefield"]
        });
        assert!(
            validate_modular_counter_transfer(
                payload.as_object().unwrap(),
                "permanent.graveyard.self",
                "battlefield",
                bad_targets.as_object().unwrap(),
                6,
            )
            .is_err()
        );
    }

    #[test]
    fn fixed_if_below_accepts_known_sources_and_fails_closed() {
        let freestrider = json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_below",
                "coefficient": 2,
                "minimum": 1,
                "offset": 0,
                "quantity": null,
                "value_source": "mana_was_spent"
            }
        });
        let spec = validate_fixed_if_below_self_entry(&freestrider, 6).unwrap();
        assert_eq!(spec.kind, CounterKind::PlusOnePlusOne);
        assert_eq!(spec.source, FixedIfBelowSource::ManaWasSpent);
        assert_eq!(spec.count, 2);
        assert_eq!(spec.minimum, 1);

        let steel_exemplar = json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "+1/+1",
            "amount_spec": {
                "calculation": "fixed_if_below",
                "coefficient": 2,
                "minimum": 2,
                "offset": 0,
                "quantity": null,
                "value_source": "mana_colors_spent"
            }
        });
        let spec = validate_fixed_if_below_self_entry(&steel_exemplar, 6).unwrap();
        assert_eq!(spec.source, FixedIfBelowSource::ManaColorsSpent);
        assert_eq!(spec.minimum, 2);

        // Reject schema < 6.
        assert!(validate_fixed_if_below_self_entry(&freestrider, 5).is_err());

        // Reject unknown value_source.
        let mut unknown = freestrider.clone();
        unknown["amount_spec"]["value_source"] = json!("controller_attacked");
        assert!(validate_fixed_if_below_self_entry(&unknown, 6).is_err());

        // Reject nonzero offset.
        let mut nonzero_offset = freestrider.clone();
        nonzero_offset["amount_spec"]["offset"] = json!(1);
        assert!(validate_fixed_if_below_self_entry(&nonzero_offset, 6).is_err());

        // Reject wrong calculation.
        let mut wrong_calc = freestrider.clone();
        wrong_calc["amount_spec"]["calculation"] = json!("fixed_if_at_least");
        assert!(validate_fixed_if_below_self_entry(&wrong_calc, 6).is_err());
    }

    #[test]
    fn monstrosity_action_validates_fixed_zero_x_and_fails_closed() {
        let fixed = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "monstrosity",
            "amount": 3,
            "source": "$source"
        });
        assert_eq!(
            validate_monstrosity_action(fixed.as_object().unwrap(), 6).unwrap(),
            MonstrositySpec {
                amount: MonstrosityAmount::Fixed(3),
            }
        );

        let zero = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "monstrosity",
            "amount": 0,
            "source": "$source"
        });
        assert_eq!(
            validate_monstrosity_action(zero.as_object().unwrap(), 6).unwrap(),
            MonstrositySpec {
                amount: MonstrosityAmount::Fixed(0),
            }
        );

        let x_val = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "monstrosity",
            "amount": "$x",
            "source": "$source"
        });
        assert_eq!(
            validate_monstrosity_action(x_val.as_object().unwrap(), 6).unwrap(),
            MonstrositySpec {
                amount: MonstrosityAmount::X,
            }
        );

        // Reject schema < 6.
        assert!(validate_monstrosity_action(fixed.as_object().unwrap(), 5).is_err());

        // Reject extra key.
        let mut extra = fixed.as_object().unwrap().clone();
        extra.insert("extra".to_string(), json!(true));
        assert!(validate_monstrosity_action(&extra, 6).is_err());

        // Reject unknown string amount and out-of-bounds integer.
        let mut bad_str = fixed.as_object().unwrap().clone();
        bad_str.insert("amount".to_string(), json!("$y"));
        assert!(validate_monstrosity_action(&bad_str, 6).is_err());

        let mut too_big = fixed.as_object().unwrap().clone();
        too_big.insert("amount".to_string(), json!(MAX_MONSTROSITY_AMOUNT + 1));
        assert!(validate_monstrosity_action(&too_big, 6).is_err());
    }

    #[test]
    fn vanishing_upkeep_and_sacrifice_actions_validate_and_fail_closed() {
        let upkeep = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_upkeep",
            "amount": 1,
            "source": "$source"
        });
        assert_eq!(
            validate_vanishing_upkeep_action(
                upkeep.as_object().unwrap(),
                "step.begin",
                "battlefield",
                6,
            )
            .unwrap(),
            VanishingUpkeepSpec {
                remove_time_counters: 1,
            }
        );
        assert!(
            validate_vanishing_upkeep_action(
                upkeep.as_object().unwrap(),
                "counter.removed",
                "battlefield",
                6,
            )
            .is_err()
        );
        assert!(
            validate_vanishing_upkeep_action(
                upkeep.as_object().unwrap(),
                "step.begin",
                "battlefield",
                5,
            )
            .is_err()
        );

        let mut bad_amount = upkeep.as_object().unwrap().clone();
        bad_amount.insert("amount".to_string(), json!(2));
        assert!(
            validate_vanishing_upkeep_action(&bad_amount, "step.begin", "battlefield", 6).is_err()
        );

        let sacrifice = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "vanishing_sacrifice",
            "amount": 1,
            "source": "$source"
        });
        assert_eq!(
            validate_vanishing_sacrifice_action(
                sacrifice.as_object().unwrap(),
                "counter.removed",
                "battlefield",
                6,
            )
            .unwrap(),
            VanishingSacrificeSpec {
                sacrifice_on_last_time_counter: true,
            }
        );
        assert!(
            validate_vanishing_sacrifice_action(
                sacrifice.as_object().unwrap(),
                "step.begin",
                "battlefield",
                6,
            )
            .is_err()
        );
    }

    #[test]
    fn fading_action_validates_and_fails_closed() {
        let fading = json!({
            "op": "fixed_self_counter_keyword_action",
            "action": "fading",
            "amount": 1,
            "source": "$source"
        });
        assert_eq!(
            validate_fading_action(fading.as_object().unwrap(), "step.begin", "battlefield", 6)
                .unwrap(),
            FadingSpec {
                remove_fade_counters: 1,
            }
        );
        assert!(
            validate_fading_action(fading.as_object().unwrap(), "counter.removed", "battlefield", 6)
                .is_err()
        );
        assert!(
            validate_fading_action(fading.as_object().unwrap(), "step.begin", "battlefield", 5)
                .is_err()
        );
        let mut wrong_source = fading.as_object().unwrap().clone();
        wrong_source.insert("source".to_string(), json!("$target.0"));
        assert!(
            validate_fading_action(&wrong_source, "step.begin", "battlefield", 6).is_err()
        );
    }
}
