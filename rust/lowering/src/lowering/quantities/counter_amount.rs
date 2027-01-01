//! W8_HOOKLIST:
//! Phase 6 Tier A dynamic counter `amount` lowering module.
//! Covers all 92 cards / 90 Commander-legal / 63 solo cmd / 94 findings
//! (`field \`amount\` must be a positive i32 integer\``) from `np_project_v6_wave8/results.jsonl`
//! + `corpus_enriched_jsonl` (1 finding in `Voracious Hydra` nested under `modes[0].definition.effects[0]`).
//!
//! Already represented elsewhere:
//! - `Operation::ModifySelectionDynamic { predicate, amount, keywords }` already exists
//!   (`rust/rules-runtime/src/game/artifacts/instruction.rs:992`, `effects.rs:2269`,
//!   `admission.rs:1292`), but models dynamic P/T continuous modifiers until end of turn,
//!   NOT persistent counters or counter-placement triggers.
//!
//! Engine patch spec (exact workspace match sites):
//! - `F:\NullPriority-development\artifacts\native-1230\gemini-runtime\work\phase6_prep\patches\dynamic_counters.md`
//!
//! 1. Module registration in `rust/lowering/src/lowering/mod.rs`:
//!    (already registered: `mod w8_dynamic_counters;`)
//!
//! 2. Hook sites in `rust/lowering/src/lowering/instructions.rs` once the 4 `*Amount` ops land:
//!    - `lower_place_counters` (line ~2856): when `amount` is not a positive `i32`, call
//!      `w8_dynamic_counters::plan_add_counters_amount(...)` and map:
//!      * `DynamicCounterOpPlan::AddSourceCountersAmount { kind, amount }`
//!        -> `Operation::AddSourceCountersAmount { kind, amount }`
//!      * `DynamicCounterOpPlan::AddCountersAmount { target, kind, amount }`
//!        -> `Operation::AddCountersAmount { target, kind, amount }`
//!    - `lower_place_counters_on_set` (line ~2956): when `amount` is not a positive `i32`, call
//!      `w8_dynamic_counters::plan_place_counters_on_set_amount(...)` and map
//!      `DynamicCounterOpPlan::PlaceCountersOnSetAmount` -> `Operation::PlaceCountersOnSetAmount`.
//!    - `lower_place_player_counters` (line ~3033): when `amount` is not a positive `i32`, call
//!      `w8_dynamic_counters::plan_place_player_counters_amount(...)` and map
//!      `DynamicCounterOpPlan::PlacePlayerCountersAmount` -> `Operation::PlacePlayerCountersAmount`.
//!    - `create_token_then_counters` (`Paradox Zone`, 1 finding): route token counter `amount`
//!      through `classify_and_lower_dynamic_counter_amount` once `CreateTokenThenCounters` lands.
//!
//! 3. Verified `effects/amounts.rs` gaps to watch when enabling `*Amount` ops:
//!    - `BoundAmountRef::CommittedCastManaValue` lowers in `quantities.rs` but returns
//!      `Error::unsupported("resolution.effect_amount.captured", ...)` in `effects/amounts.rs:658`.
//!    - `BoundAmountRef::PriorZoneTargetStat` reads departure receipts via
//!      `bindings::prior_zone_target`, not live battlefield targets.
//!    - `BoundAmountRef::PaidObject` hardcodes `PaidDepartureKind::Sacrifice` at `effects/amounts.rs:587`.
//!
//! 4. Observed corpus breakdown (`w8_dynamic_counters.md`, 92 cards / 94 findings):
//!    - Op distribution: `AddSourceCounters` (41), `AddCounters` (29), `PlacePlayerCounters` (9),
//!      `PlaceCountersOnSet` (7), `create_token_then_counters` (1), `$event.counter_object`/attachment (6).
//!    - Lowerable today on existing `AmountExpr`:
//!      * `public_query_effect_amount` v1/v2 (15 findings)
//!      * `existing_named_counter_count` v1 on `$source` -> `QueryDomain::SourceCounter`
//!      * `scalar_effect_amount` / `source_characteristic` v1 (6) -> `AmountExpr::SourceStat`
//!      * `scalar_effect_amount` / `source_characteristic` v2 (3) -> `QueryDomain::SourceCounter`
//!      * `scalar_effect_amount` / `target_characteristic` v1 `power`/`toughness` (2) -> `BoundAmountRef::PriorZoneTargetStat`
//!      * `scalar_effect_amount` / `paid_activation_creature_stat` v13 (2) -> `BoundAmountRef::PaidObject`
//!      * `cast_x_effect_amount` v1/v2 (2) -> `BoundAmountRef::AnnouncedX`
//!      * `scalar_effect_amount` / `committed_cast_spell_mana_value` v8 (1) -> `BoundAmountRef::CommittedCastManaValue`
//!      * `scalar_effect_amount` / `paid_sacrifice_mana_value` v12 (1) -> `BoundAmountRef::PaidObject { ManaValue }`
//!      * `controller_hand_count_after_draw` v1 (1) -> `QueryDomain::ControllerHandCount`
//!    - Genuinely missing `quantity.rs` variants: `CommittedEventAmount` (24), non-source
//!      `TargetCounter`/`DoubleCounters` (subset of 25), `SourceEntryX` (3), `TurnMetric::CreaturesDied` (3),
//!      `ControllerLifeTotal` (2), `TargetManaValue` (1), `MatchedArrivalCount` (1),
//!      `TurnMetric::PlayersDiscarded` (1), `EquippedDeathVampireCounterAmount` (1),
//!      `CastManaColorCount` (1), `EventObjectStat` (1).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to other files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_i32, exact_str, exact_u32, is_version_one,
    exact_keys as has_exact_keys,
};
use crate::lowering::predicates::parse_card_type;
use crate::lowering::quantities::{amount_binding_id, lower_amount_with_bindings, lower_counter_kind};
use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::instruction::{CounterKind, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
    QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
use _np_rules_native::game::state::{PlayerCounterName, Zone};

/// Exact sentinel string emitted for Woodland Champion's matched arrival count.
pub(crate) const MATCHED_ARRIVAL_COUNT_SENTINEL: &str = "$event.matched_arrival_count";

/// Exact key sets for strict JSON validation.
const EXISTING_COUNTER_KEYS: &[&str] = &["kind", "schema_version"];
const SOURCE_ENTRY_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const CONTROLLER_LIFE_KEYS: &[&str] = &["binding_id", "coefficient", "kind", "schema_version"];
const TURN_DISCARDING_PLAYER_KEYS: &[&str] = &["kind", "schema_version"];
const HAND_COUNT_AFTER_DRAW_KEYS: &[&str] = &["kind", "schema_version"];
const EQUIPPED_DEATH_VAMPIRE_KEYS: &[&str] = &["attachment", "kind"];
const ATTACHMENT_SPEC_KEYS: &[&str] = &["kind", "relation", "required_card_type", "schema_version"];
const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_COUNTER_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_HISTORY_COUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_count",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const HISTORY_COUNT_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

use crate::lowering::context::require_v6_version_plus as require_v6;

fn require_positive_coeff(value: &Value, label: &str) -> LoweringResult<i32> {
    let coeff = exact_i32(value, label)?;
    if coeff <= 0 {
        return Err(LoweringError::native(format!(
            "{label} must be a positive i32 integer"
        )));
    }
    Ok(coeff)
}

fn opt_nonempty_str<'a>(value: &'a Value, label: &str) -> LoweringResult<Option<&'a str>> {
    if value.is_null() {
        return Ok(None);
    }
    let s = exact_str(value, label)?;
    if s.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    Ok(Some(s))
}

/// Strict serde descriptor for `scalar_effect_amount` origins seen in dynamic counter cards.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DynamicScalarOrigin {
    CommittedEventAmount,
    SourceCharacteristic,
    TargetCharacteristic,
    PublicTurnHistory,
    PaidActivationCreatureStat,
    PublicTurnHistoryCount,
    CommittedCastSpellManaValue,
    CommittedCastSpellXValue,
    PaidSacrificeManaValue,
    CastManaColorCount,
    EventObjectCharacteristic,
    ControllerSpeed,
}

/// Strict serde descriptor for `history_count` inside `public_turn_history_count`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DynamicHistoryCount {
    pub(crate) event: String,
    pub(crate) excluded_types: Vec<String>,
    pub(crate) reduction: String,
    pub(crate) relation: String,
    pub(crate) schema_version: u32,
    pub(crate) types_all: Vec<String>,
    pub(crate) types_any: Vec<String>,
}

/// Strict serde descriptor for `source_attachment` inside `equipped_death_vampire_counter_amount`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SourceAttachmentSpec {
    pub(crate) kind: String,
    pub(crate) relation: String,
    pub(crate) required_card_type: String,
    pub(crate) schema_version: u32,
}

/// Parsed, validated descriptor for any dynamic counter `amount` shape mined from the 88 cards.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum DynamicCounterAmount {
    Fixed(i32),
    ExistingNamedCounterCount {
        schema_version: u32,
    },
    SourceEntryXAmount {
        coefficient: i32,
        schema_version: u32,
    },
    CurrentControllerLifeEffectAmount {
        binding_id: String,
        coefficient: i32,
        schema_version: u32,
    },
    MatchedArrivalCount,
    TurnDiscardingPlayerCount {
        schema_version: u32,
    },
    ControllerHandCountAfterDraw {
        schema_version: u32,
    },
    ControllerExperienceCounterCount {
        schema_version: u32,
    },
    AdjustedEffectAmount {
        schema_version: u32,
    },
    EquippedDeathVampireCounterAmount {
        attachment: SourceAttachmentSpec,
    },
    CastXEffectAmount {
        coefficient: i32,
        schema_version: u32,
    },
    PublicQueryEffectAmount {
        schema_version: u32,
    },
    ScalarEffectAmount {
        origin: DynamicScalarOrigin,
        schema_version: u32,
        coefficient: i32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        binding_id: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        characteristic: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter_name: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        history_fact: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        history_count: Option<DynamicHistoryCount>,
    },
}

/// Outcome of classifying a dynamic counter `amount` operand.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum DynamicCounterLowering {
    /// Lowered directly to a validated `AmountExpr`.
    Lowered(AmountExpr),
    /// Strictly parsed and validated, but requires a new runtime `AmountExpr` / `Operation` binding.
    NeedsRuntimeVariant(DynamicCounterAmount),
}

fn parse_scalar_effect_amount(
    map: &Map<String, Value>,
    raw: &Value,
) -> LoweringResult<DynamicCounterAmount> {
    let origin_str = exact_str(
        map.get("origin")
            .ok_or_else(|| LoweringError::native("scalar_effect_amount missing `origin`"))?,
        "scalar_effect_amount.origin",
    )?;
    let origin = match origin_str {
        "committed_event_amount" => DynamicScalarOrigin::CommittedEventAmount,
        "source_characteristic" => DynamicScalarOrigin::SourceCharacteristic,
        "target_characteristic" => DynamicScalarOrigin::TargetCharacteristic,
        "public_turn_history" => DynamicScalarOrigin::PublicTurnHistory,
        "paid_activation_creature_stat" => DynamicScalarOrigin::PaidActivationCreatureStat,
        "public_turn_history_count" => DynamicScalarOrigin::PublicTurnHistoryCount,
        "committed_cast_spell_mana_value" => DynamicScalarOrigin::CommittedCastSpellManaValue,
        "committed_cast_spell_x_value" => DynamicScalarOrigin::CommittedCastSpellXValue,
        "paid_sacrifice_mana_value" => DynamicScalarOrigin::PaidSacrificeManaValue,
        "cast_mana_color_count" => DynamicScalarOrigin::CastManaColorCount,
        "event_object_characteristic" => DynamicScalarOrigin::EventObjectCharacteristic,
        "controller_speed" => DynamicScalarOrigin::ControllerSpeed,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported scalar_effect_amount origin `{other}`"
            )));
        }
    };

    let sv = exact_u32(
        map.get("schema_version").ok_or_else(|| {
            LoweringError::native("scalar_effect_amount missing `schema_version`")
        })?,
        "scalar_effect_amount.schema_version",
    )?;

    let valid_keys = match (&origin, sv) {
        (DynamicScalarOrigin::SourceCharacteristic, 2) => has_exact_keys(map, SCALAR_COUNTER_KEYS),
        (DynamicScalarOrigin::PublicTurnHistoryCount, 10) => {
            has_exact_keys(map, SCALAR_HISTORY_COUNT_KEYS)
        }
        (DynamicScalarOrigin::CommittedEventAmount, 1)
        | (DynamicScalarOrigin::SourceCharacteristic, 1)
        | (DynamicScalarOrigin::TargetCharacteristic, 1)
        | (DynamicScalarOrigin::PublicTurnHistory, 1)
        | (DynamicScalarOrigin::EventObjectCharacteristic, 1)
        | (DynamicScalarOrigin::ControllerSpeed, 1)
        | (DynamicScalarOrigin::CastManaColorCount, 6)
        | (DynamicScalarOrigin::CommittedCastSpellManaValue, 8)
        | (DynamicScalarOrigin::CommittedCastSpellXValue, 1)
        | (DynamicScalarOrigin::PaidSacrificeManaValue, 12)
        | (DynamicScalarOrigin::PaidActivationCreatureStat, 13) => has_exact_keys(map, SCALAR_KEYS),
        _ => {
            return Err(LoweringError::native(format!(
                "scalar_effect_amount origin `{origin_str}` has unsupported schema_version {sv}"
            )));
        }
    };
    if !valid_keys {
        return Err(LoweringError::native(format!(
            "scalar_effect_amount origin `{origin_str}` (v{sv}) has unexpected key set"
        )));
    }

    let binding_id = amount_binding_id(raw)?.map(str::to_owned);
    let coefficient =
        require_positive_coeff(&map["coefficient"], "scalar_effect_amount.coefficient")?;
    let characteristic = opt_nonempty_str(
        &map["characteristic"],
        "scalar_effect_amount.characteristic",
    )?
    .map(str::to_owned);
    let history_fact = opt_nonempty_str(&map["history_fact"], "scalar_effect_amount.history_fact")?
        .map(str::to_owned);
    let counter_name = match map.get("counter_name") {
        Some(v) => opt_nonempty_str(v, "scalar_effect_amount.counter_name")?.map(str::to_owned),
        None => None,
    };
    let history_count = match map.get("history_count") {
        Some(v) => {
            let hc_map = v.as_object().ok_or_else(|| {
                LoweringError::native("scalar_effect_amount.history_count must be an object")
            })?;
            if !has_exact_keys(hc_map, HISTORY_COUNT_KEYS) {
                return Err(LoweringError::native(
                    "scalar_effect_amount.history_count has unexpected key set",
                ));
            }
            let hc: DynamicHistoryCount = serde_json::from_value(v.clone()).map_err(|err| {
                LoweringError::native(format!("invalid scalar_effect_amount.history_count: {err}"))
            })?;
            if hc.schema_version != 1
                || hc.event.is_empty()
                || hc.reduction.is_empty()
                || hc.relation.is_empty()
            {
                return Err(LoweringError::native(
                    "scalar_effect_amount.history_count requires schema_version 1 and non-empty fields",
                ));
            }
            Some(hc)
        }
        None => None,
    };

    // Origin-specific field invariants.
    match &origin {
        DynamicScalarOrigin::SourceCharacteristic if sv == 1 => {
            if !matches!(characteristic.as_deref(), Some("power" | "toughness")) {
                return Err(LoweringError::native(
                    "source_characteristic v1 requires characteristic power or toughness",
                ));
            }
        }
        DynamicScalarOrigin::SourceCharacteristic if sv == 2 => {
            if characteristic.is_some() || counter_name.is_none() {
                return Err(LoweringError::native(
                    "source_characteristic v2 requires counter_name and null characteristic",
                ));
            }
        }
        DynamicScalarOrigin::TargetCharacteristic => {
            if !matches!(
                characteristic.as_deref(),
                Some("power" | "toughness" | "mana_value")
            ) {
                return Err(LoweringError::native(
                    "target_characteristic requires power, toughness, or mana_value",
                ));
            }
        }
        DynamicScalarOrigin::PaidActivationCreatureStat
        | DynamicScalarOrigin::EventObjectCharacteristic => {
            if !matches!(characteristic.as_deref(), Some("power" | "toughness")) {
                return Err(LoweringError::native(format!(
                    "{origin_str} requires characteristic power or toughness"
                )));
            }
        }
        DynamicScalarOrigin::CommittedCastSpellXValue => {
            if characteristic.is_some() || history_fact.is_some() {
                return Err(LoweringError::native(
                    "committed_cast_spell_x_value requires null characteristic and history_fact",
                ));
            }
        }
        DynamicScalarOrigin::CommittedCastSpellManaValue
        | DynamicScalarOrigin::PaidSacrificeManaValue => {
            if characteristic.as_deref() != Some("mana_value") {
                return Err(LoweringError::native(format!(
                    "{origin_str} requires characteristic mana_value"
                )));
            }
        }
        DynamicScalarOrigin::PublicTurnHistory => {
            if history_fact.is_none() {
                return Err(LoweringError::native(
                    "public_turn_history requires non-empty history_fact",
                ));
            }
        }
        DynamicScalarOrigin::PublicTurnHistoryCount => {
            if history_count.is_none() {
                return Err(LoweringError::native(
                    "public_turn_history_count requires history_count",
                ));
            }
        }
        DynamicScalarOrigin::ControllerSpeed => {
            if characteristic.is_some() || history_fact.is_some() {
                return Err(LoweringError::native(
                    "controller_speed requires null characteristic and history_fact",
                ));
            }
        }
        DynamicScalarOrigin::CommittedEventAmount
        | DynamicScalarOrigin::CastManaColorCount
        | DynamicScalarOrigin::SourceCharacteristic => {}
    }

    Ok(DynamicCounterAmount::ScalarEffectAmount {
        origin,
        schema_version: sv,
        coefficient,
        binding_id,
        characteristic,
        counter_name,
        history_fact,
        history_count,
    })
}

/// Strictly parse any counter `amount` JSON operand without performing schema-version gating.
pub(crate) fn parse_dynamic_counter_amount(raw: &Value) -> LoweringResult<DynamicCounterAmount> {
    if raw.is_number() {
        let fixed = exact_i32(raw, "amount")?;
        if fixed <= 0 {
            return Err(LoweringError::native(
                "field `amount` must be a positive i32 integer",
            ));
        }
        return Ok(DynamicCounterAmount::Fixed(fixed));
    }

    if let Some(s) = raw.as_str() {
        if s == MATCHED_ARRIVAL_COUNT_SENTINEL {
            return Ok(DynamicCounterAmount::MatchedArrivalCount);
        }
        return Err(LoweringError::native(format!(
            "unsupported dynamic counter amount sentinel `{s}`"
        )));
    }

    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("amount requires a positive i32 integer or typed dynamic operand")
    })?;

    match map.get("kind").and_then(Value::as_str) {
        Some("existing_named_counter_count") => {
            if !has_exact_keys(map, EXISTING_COUNTER_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "existing_named_counter_count requires exact keys [kind, schema_version=1]",
                ));
            }
            Ok(DynamicCounterAmount::ExistingNamedCounterCount { schema_version: 1 })
        }
        Some("source_entry_x_amount") => {
            if !has_exact_keys(map, SOURCE_ENTRY_X_KEYS) || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "source_entry_x_amount requires exact keys [coefficient, kind, schema_version=1]",
                ));
            }
            let coefficient =
                require_positive_coeff(&map["coefficient"], "source_entry_x_amount.coefficient")?;
            Ok(DynamicCounterAmount::SourceEntryXAmount {
                coefficient,
                schema_version: 1,
            })
        }
        Some("current_controller_life_effect_amount") => {
            if !has_exact_keys(map, CONTROLLER_LIFE_KEYS) || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "current_controller_life_effect_amount requires exact keys [binding_id, coefficient, kind, schema_version=1]",
                ));
            }
            let binding_id = amount_binding_id(raw)?
                .ok_or_else(|| {
                    LoweringError::native(
                        "current_controller_life_effect_amount requires non-empty binding_id",
                    )
                })?
                .to_owned();
            let coefficient = require_positive_coeff(
                &map["coefficient"],
                "current_controller_life_effect_amount.coefficient",
            )?;
            Ok(DynamicCounterAmount::CurrentControllerLifeEffectAmount {
                binding_id,
                coefficient,
                schema_version: 1,
            })
        }
        Some("turn_discarding_player_count") => {
            if !has_exact_keys(map, TURN_DISCARDING_PLAYER_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "turn_discarding_player_count requires exact keys [kind, schema_version=1]",
                ));
            }
            Ok(DynamicCounterAmount::TurnDiscardingPlayerCount { schema_version: 1 })
        }
        Some("controller_hand_count_after_draw") => {
            if !has_exact_keys(map, HAND_COUNT_AFTER_DRAW_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "controller_hand_count_after_draw requires exact keys [kind, schema_version=1]",
                ));
            }
            Ok(DynamicCounterAmount::ControllerHandCountAfterDraw { schema_version: 1 })
        }
        Some("controller_experience_counter_count") => {
            if !has_exact_keys(map, HAND_COUNT_AFTER_DRAW_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "controller_experience_counter_count requires exact keys [kind, schema_version=1]",
                ));
            }
            Ok(DynamicCounterAmount::ControllerExperienceCounterCount { schema_version: 1 })
        }
        Some("adjusted_effect_amount") => {
            let sv = exact_u32(
                map.get("schema_version").ok_or_else(|| {
                    LoweringError::native("adjusted_effect_amount missing `schema_version`")
                })?,
                "adjusted_effect_amount.schema_version",
            )?;
            if sv != 1 {
                return Err(LoweringError::native(
                    "adjusted_effect_amount requires schema_version 1",
                ));
            }
            if !map.contains_key("expr") {
                return Err(LoweringError::native(
                    "adjusted_effect_amount requires `expr`",
                ));
            }
            for key in map.keys() {
                if !matches!(
                    key.as_str(),
                    "schema_version"
                        | "kind"
                        | "expr"
                        | "multiplier"
                        | "offset"
                        | "divide_round_down"
                        | "divide_round_up"
                ) {
                    return Err(LoweringError::native(format!(
                        "unsupported adjusted_effect_amount field `{key}`"
                    )));
                }
            }
            Ok(DynamicCounterAmount::AdjustedEffectAmount { schema_version: sv })
        }
        Some("equipped_death_vampire_counter_amount") => {
            if !has_exact_keys(map, EQUIPPED_DEATH_VAMPIRE_KEYS) {
                return Err(LoweringError::native(
                    "equipped_death_vampire_counter_amount requires exact keys [attachment, kind]",
                ));
            }
            let att_map = map["attachment"].as_object().ok_or_else(|| {
                LoweringError::native(
                    "equipped_death_vampire_counter_amount.attachment must be an object",
                )
            })?;
            if !has_exact_keys(att_map, ATTACHMENT_SPEC_KEYS) {
                return Err(LoweringError::native(
                    "equipped_death_vampire_counter_amount.attachment has unexpected key set",
                ));
            }
            let attachment: SourceAttachmentSpec =
                serde_json::from_value(map["attachment"].clone()).map_err(|err| {
                    LoweringError::native(format!("invalid source_attachment descriptor: {err}"))
                })?;
            if attachment.kind != "source_attachment"
                || attachment.relation != "equipped_object"
                || attachment.required_card_type != "creature"
                || attachment.schema_version != 2
            {
                return Err(LoweringError::native(
                    "equipped_death_vampire_counter_amount requires equipped creature source_attachment v2",
                ));
            }
            Ok(DynamicCounterAmount::EquippedDeathVampireCounterAmount { attachment })
        }
        Some("cast_x_effect_amount") => {
            if !has_exact_keys(map, SOURCE_ENTRY_X_KEYS) {
                return Err(LoweringError::native(
                    "cast_x_effect_amount requires exact keys [coefficient, kind, schema_version]",
                ));
            }
            let sv = exact_u32(
                &map["schema_version"],
                "cast_x_effect_amount.schema_version",
            )?;
            if !matches!(sv, 1 | 2) {
                return Err(LoweringError::native(
                    "cast_x_effect_amount requires schema_version 1 or 2",
                ));
            }
            let coefficient =
                require_positive_coeff(&map["coefficient"], "cast_x_effect_amount.coefficient")?;
            if sv == 1 && coefficient != 1 {
                return Err(LoweringError::native(
                    "cast_x_effect_amount v1 requires coefficient 1",
                ));
            }
            Ok(DynamicCounterAmount::CastXEffectAmount {
                coefficient,
                schema_version: sv,
            })
        }
        Some("public_query_effect_amount") => {
            let sv = exact_u32(
                map.get("schema_version").ok_or_else(|| {
                    LoweringError::native("public_query_effect_amount missing `schema_version`")
                })?,
                "public_query_effect_amount.schema_version",
            )?;
            if !matches!(sv, 1 | 2) {
                return Err(LoweringError::native(
                    "public_query_effect_amount requires schema_version 1 or 2",
                ));
            }
            if !map.contains_key("quantity") || !map.contains_key("coefficient") {
                return Err(LoweringError::native(
                    "public_query_effect_amount requires `quantity` and `coefficient`",
                ));
            }
            let _ = require_positive_coeff(
                &map["coefficient"],
                "public_query_effect_amount.coefficient",
            )?;
            Ok(DynamicCounterAmount::PublicQueryEffectAmount { schema_version: sv })
        }
        Some("scalar_effect_amount") => parse_scalar_effect_amount(map, raw),
        Some(other) => Err(LoweringError::native(format!(
            "unrepresented dynamic counter amount kind `{other}`"
        ))),
        None => Err(LoweringError::native(
            "dynamic counter amount object requires string `kind`",
        )),
    }
}

/// Classify and, when representable on existing `AmountExpr`, lower a dynamic counter `amount`.
///
/// Reuses `crate::lowering::quantities::lower_amount_with_bindings` read-only for `public_query_effect_amount`,
/// `cast_x_effect_amount`, and supported `scalar_effect_amount` forms.
pub(crate) fn classify_and_lower_dynamic_counter_amount(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    counter_name: Option<&str>,
    is_source_object: bool,
    schema_version: u16,
) -> LoweringResult<DynamicCounterLowering> {
    classify_and_lower_dynamic_counter_amount_with_target(
        raw,
        paid_slot,
        paid_addon,
        counter_name,
        is_source_object,
        None,
        schema_version,
    )
}

/// Return `true` if `expr` references `BoundAmountRef::AnnouncedX` directly or inside `Adjusted`.
pub(crate) fn contains_announced_x(expr: &AmountExpr) -> bool {
    match expr {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => true,
        AmountExpr::Adjusted { expr, .. } => contains_announced_x(expr),
        AmountExpr::Fixed(_)
        | AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. }
        | AmountExpr::FractionOfSubject { .. }
        | AmountExpr::ContextPlayerQuery { .. }
        | AmountExpr::TargetPlayerBattlefieldCount { .. }
        | AmountExpr::OpponentLifeLoss(_)
        | AmountExpr::Captured(BoundAmountRef::SourceEntryX)
        | AmountExpr::Captured(_) => false,
    }
}

fn wrap_coefficient(base: AmountExpr, coefficient: i32) -> LoweringResult<AmountExpr> {
    if coefficient == 1 {
        base.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(base);
    }
    let wrapped = AmountExpr::Adjusted {
        expr: Box::new(base),
        arithmetic: AmountArithmetic {
            multiplier: coefficient,
            ..AmountArithmetic::default()
        },
    };
    wrapped
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(wrapped)
}

fn parse_history_count_turn_metric(hc: &DynamicHistoryCount) -> Option<TurnMetric> {
    let scope = match hc.relation.as_str() {
        "controller" | "you" | "controller_zone" => ZoneScope::Controller,
        "opponent" | "opponents" | "opponent_zone" | "opponent_zones" => ZoneScope::Opponent,
        "all" | "all_players" | "any" | "all_zones" => ZoneScope::AllPlayers,
        _ => return None,
    };
    let types_all: Vec<&str> = hc.types_all.iter().map(String::as_str).collect();
    let types_any: Vec<&str> = hc.types_any.iter().map(String::as_str).collect();
    let excluded_types: Vec<&str> = hc.excluded_types.iter().map(String::as_str).collect();
    match (
        hc.event.as_str(),
        hc.reduction.as_str(),
        types_all.as_slice(),
        types_any.as_slice(),
        excluded_types.as_slice(),
    ) {
        ("creature_died" | "creatures_died", "count", [], [], []) => {
            Some(TurnMetric::CreaturesDied { scope })
        }
        ("spell_cast" | "spells_cast", "count", [], [], []) => {
            Some(TurnMetric::SpellsCast { scope })
        }
        ("noncreature_spell_cast" | "noncreature_spells_cast", "count", [], [], [])
        | ("spell_cast", "count", [], [], ["creature"]) => {
            Some(TurnMetric::NoncreatureSpellsCast { scope })
        }
        (
            "instant_or_sorcery_spell_cast" | "instant_or_sorcery_spells_cast",
            "count",
            [],
            [],
            [],
        )
        | ("spell_cast", "count", [], ["instant", "sorcery"] | ["sorcery", "instant"], []) => {
            Some(TurnMetric::InstantOrSorcerySpellsCast { scope })
        }
        ("card_drawn" | "cards_drawn", "count", [], [], []) => {
            Some(TurnMetric::CardsDrawn { scope })
        }
        ("life_gained", "count", [], [], [])
        | ("player_gained_life", "sum_amount", [], [], []) => {
            Some(TurnMetric::LifeGained { scope })
        }
        ("life_lost", "count", [], [], []) | ("player_lost_life", "sum_amount", [], [], []) => {
            Some(TurnMetric::LifeLost { scope })
        }
        ("permanent_left", "count", [], [], []) => Some(TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: false,
        }),
        ("permanent_left", "count", [], [], ["land"]) => Some(TurnMetric::PermanentsLeft {
            scope,
            exclude_lands: true,
        }),
        ("permanent_entered", "count", [], [], []) => Some(TurnMetric::PermanentsEntered {
            scope,
            card_type: None,
            exclude_lands: false,
        }),
        ("permanent_entered", "count", [], [], ["land"]) => Some(TurnMetric::PermanentsEntered {
            scope,
            card_type: None,
            exclude_lands: true,
        }),
        ("permanent_entered", "count", [ty], [], []) => Some(TurnMetric::PermanentsEntered {
            scope,
            card_type: Some(parse_card_type(ty).ok()?),
            exclude_lands: false,
        }),
        ("permanent_entered", "count", [ty], [], ["land"]) => Some(TurnMetric::PermanentsEntered {
            scope,
            card_type: Some(parse_card_type(ty).ok()?),
            exclude_lands: true,
        }),
        ("permanent_arrived_graveyard", "count", [], [], []) => {
            Some(TurnMetric::CardsArrivedGraveyard {
                scope,
                from_battlefield_only: true,
                exclude_battlefield_origin: false,
                types_all: Vec::new(),
                types_any: Vec::new(),
            })
        }
        ("card_arrived_graveyard", "count", ta, tn, []) => {
            let types_all = ta
                .iter()
                .map(|ty| parse_card_type(ty).ok())
                .collect::<Option<Vec<_>>>()?;
            let types_any = tn
                .iter()
                .map(|ty| parse_card_type(ty).ok())
                .collect::<Option<Vec<_>>>()?;
            Some(TurnMetric::CardsArrivedGraveyard {
                scope,
                from_battlefield_only: false,
                exclude_battlefield_origin: false,
                types_all,
                types_any,
            })
        }
        ("creature_attacked", "count", [], [], []) => Some(TurnMetric::CreaturesAttacked { scope }),
        ("spell_warped", "count", [], [], []) => Some(TurnMetric::SpellsWarped { scope }),
        ("card_discarded", "count", [], [], []) => Some(TurnMetric::CardsDiscarded { scope }),
        ("card_left_graveyard", "count", [], [], []) => {
            Some(TurnMetric::CardsLeftGraveyard { scope })
        }
        ("permanent_sacrificed", "count", [], [], []) => Some(TurnMetric::PermanentsSacrificed {
            scope,
            card_type: None,
        }),
        ("permanent_sacrificed", "count", [ty], [], []) => Some(TurnMetric::PermanentsSacrificed {
            scope,
            card_type: Some(parse_card_type(ty).ok()?),
        }),
        _ => None,
    }
}

/// Same as [`classify_and_lower_dynamic_counter_amount`], additionally accepting an optional
/// verified `target_slot` so `target_characteristic` (`power`/`toughness`/`mana_value`) lowers to
/// `BoundAmountRef::TargetCharacteristic`.
pub(crate) fn classify_and_lower_dynamic_counter_amount_with_target(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    counter_name: Option<&str>,
    is_source_object: bool,
    target_slot: Option<u8>,
    schema_version: u16,
) -> LoweringResult<DynamicCounterLowering> {
    let parsed = parse_dynamic_counter_amount(raw)?;
    if let DynamicCounterAmount::Fixed(fixed) = parsed {
        return Ok(DynamicCounterLowering::Lowered(AmountExpr::Fixed(fixed)));
    }

    require_v6(schema_version, "dynamic counter amount")?;

    match &parsed {
        DynamicCounterAmount::ExistingNamedCounterCount { .. } => {
            if is_source_object {
                let name = counter_name.ok_or_else(|| {
                    LoweringError::native(
                        "existing_named_counter_count requires parent instruction counter name",
                    )
                })?;
                let counter = lower_counter_kind(name, schema_version)?;
                let quantity = QueryQuantity {
                    domain: QueryDomain::SourceCounter { counter },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                };
                quantity
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                Ok(DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                }))
            } else {
                Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
            }
        }
        DynamicCounterAmount::ControllerHandCountAfterDraw { .. } => {
            let quantity = QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            };
            quantity
                .validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
            Ok(DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }))
        }
        DynamicCounterAmount::ControllerExperienceCounterCount { .. }
        | DynamicCounterAmount::AdjustedEffectAmount { .. }
        | DynamicCounterAmount::PublicQueryEffectAmount { .. }
        | DynamicCounterAmount::CastXEffectAmount { .. } => {
            let expr = lower_amount_with_bindings(raw, paid_slot, paid_addon, schema_version)?;
            Ok(DynamicCounterLowering::Lowered(expr))
        }
        DynamicCounterAmount::ScalarEffectAmount {
            origin: DynamicScalarOrigin::TargetCharacteristic,
            characteristic,
            coefficient,
            ..
        } => {
            if let Some(slot) = target_slot {
                let stat = match characteristic.as_deref() {
                    Some("power") => PaidObjectCharacteristic::Power,
                    Some("toughness") => PaidObjectCharacteristic::Toughness,
                    Some("mana_value") => PaidObjectCharacteristic::ManaValue,
                    _ => return Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed)),
                };
                let expr = wrap_coefficient(
                    AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                        slot,
                        characteristic: stat,
                    }),
                    *coefficient,
                )?;
                Ok(DynamicCounterLowering::Lowered(expr))
            } else {
                Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
            }
        }
        DynamicCounterAmount::ScalarEffectAmount {
            origin,
            history_fact,
            history_count,
            coefficient,
            ..
        } => match origin {
            DynamicScalarOrigin::SourceCharacteristic
            | DynamicScalarOrigin::CommittedEventAmount
            | DynamicScalarOrigin::CommittedCastSpellManaValue
            | DynamicScalarOrigin::CommittedCastSpellXValue
            | DynamicScalarOrigin::PaidSacrificeManaValue
            | DynamicScalarOrigin::PaidActivationCreatureStat => {
                let expr = lower_amount_with_bindings(raw, paid_slot, paid_addon, schema_version)?;
                Ok(DynamicCounterLowering::Lowered(expr))
            }
            DynamicScalarOrigin::PublicTurnHistory => {
                if history_fact.as_deref() == Some("cards_drawn_after_first") {
                    let offset = coefficient.checked_neg().ok_or_else(|| {
                        LoweringError::native("cards_drawn_after_first coefficient overflow")
                    })?;
                    let quantity = QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity
                        .validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    let expr = AmountExpr::Adjusted {
                        expr: Box::new(AmountExpr::PublicQuery {
                            quantity,
                            read: ObjectRead::Current,
                        }),
                        arithmetic: AmountArithmetic {
                            multiplier: *coefficient,
                            offset,
                            ..AmountArithmetic::default()
                        },
                    };
                    expr.validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    Ok(DynamicCounterLowering::Lowered(expr))
                } else if matches!(
                    history_fact.as_deref(),
                    Some("creatures_died" | "creatures_died_this_turn")
                ) {
                    let quantity = QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity
                        .validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    let expr = wrap_coefficient(
                        AmountExpr::PublicQuery {
                            quantity,
                            read: ObjectRead::Current,
                        },
                        *coefficient,
                    )?;
                    Ok(DynamicCounterLowering::Lowered(expr))
                } else if matches!(
                    history_fact.as_deref(),
                    Some(
                        "opponents_attacked"
                            | "opponents_attacked_this_turn"
                            | "spells_cast"
                            | "spells_cast_this_turn"
                            | "noncreature_spells_cast"
                            | "noncreature_spells_cast_this_turn"
                            | "instant_or_sorcery_spells_cast"
                            | "instant_or_sorcery_spells_cast_this_turn"
                            | "cards_drawn"
                            | "cards_drawn_this_turn"
                            | "life_gained"
                            | "life_gained_this_turn"
                            | "life_lost"
                            | "life_lost_this_turn"
                    )
                ) {
                    let expr =
                        lower_amount_with_bindings(raw, paid_slot, paid_addon, schema_version)?;
                    Ok(DynamicCounterLowering::Lowered(expr))
                } else {
                    Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
                }
            }
            DynamicScalarOrigin::PublicTurnHistoryCount => {
                if let Some(metric) = history_count
                    .as_ref()
                    .and_then(parse_history_count_turn_metric)
                {
                    let quantity = QueryQuantity {
                        domain: QueryDomain::TurnHistory(metric),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    };
                    quantity
                        .validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    let expr = wrap_coefficient(
                        AmountExpr::PublicQuery {
                            quantity,
                            read: ObjectRead::Current,
                        },
                        *coefficient,
                    )?;
                    Ok(DynamicCounterLowering::Lowered(expr))
                } else {
                    Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
                }
            }
            DynamicScalarOrigin::ControllerSpeed => {
                let quantity = QueryQuantity {
                    domain: QueryDomain::ControllerSpeed,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                };
                quantity
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                let expr = wrap_coefficient(
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::Current,
                    },
                    *coefficient,
                )?;
                Ok(DynamicCounterLowering::Lowered(expr))
            }
            DynamicScalarOrigin::TargetCharacteristic
            | DynamicScalarOrigin::CastManaColorCount
            | DynamicScalarOrigin::EventObjectCharacteristic => {
                Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
            }
        },
        DynamicCounterAmount::SourceEntryXAmount { .. }
        | DynamicCounterAmount::CurrentControllerLifeEffectAmount { .. }
        | DynamicCounterAmount::MatchedArrivalCount
        | DynamicCounterAmount::TurnDiscardingPlayerCount { .. }
        | DynamicCounterAmount::EquippedDeathVampireCounterAmount { .. } => {
            Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed))
        }
        DynamicCounterAmount::Fixed(_) => unreachable!("handled above"),
    }
}

/// Fail-closed helper returning an `AmountExpr` or a descriptive `LoweringError`.
#[allow(dead_code)]
pub(crate) fn lower_dynamic_counter_amount_with_bindings(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    counter_name: Option<&str>,
    is_source_object: bool,
    schema_version: u16,
) -> LoweringResult<AmountExpr> {
    match classify_and_lower_dynamic_counter_amount(
        raw,
        paid_slot,
        paid_addon,
        counter_name,
        is_source_object,
        schema_version,
    )? {
        DynamicCounterLowering::Lowered(expr) => Ok(expr),
        DynamicCounterLowering::NeedsRuntimeVariant(desc) => Err(LoweringError::native(format!(
            "dynamic counter amount requires runtime variant: {desc:?}"
        ))),
    }
}

/// Ready-to-wire mirror of the four proposed `Operation::*Amount` variants.
///
/// Once the engine patch in `patches/dynamic_counters.md` lands, callers in
/// `instructions.rs` map each variant 1-to-1 onto the corresponding `Operation`.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum DynamicCounterOpPlan {
    AddCountersAmount {
        target: u8,
        kind: CounterKind,
        amount: AmountExpr,
    },
    AddSourceCountersAmount {
        kind: CounterKind,
        amount: AmountExpr,
    },
    PlacePlayerCountersAmount {
        recipient: RecipientRef,
        counter: PlayerCounterName,
        amount: AmountExpr,
    },
    PlaceCountersOnSetAmount {
        predicate: ObjectPredicate,
        kind: CounterKind,
        amount: AmountExpr,
    },
}

/// Mirrors `rules_runtime::game::artifacts::instruction::is_player_recipient`.
#[allow(dead_code)]
pub(crate) fn is_player_counter_recipient(recipient: &RecipientRef) -> bool {
    matches!(
        recipient,
        RecipientRef::Controller
            | RecipientRef::AnnouncedTarget { .. }
            | RecipientRef::TargetController { .. }
            | RecipientRef::TargetOwner { .. }
            | RecipientRef::Opponents
            | RecipientRef::AllPlayers
            | RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::OpponentGroup { .. }
            | RecipientRef::TargetControllers { .. }
    )
}

/// Mirrors `rules_runtime::game::artifacts::instruction::validate_positive_amount_expr`.
#[allow(dead_code)]
pub(crate) fn validate_positive_counter_amount_expr(amount: &AmountExpr) -> LoweringResult<()> {
    amount
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if matches!(amount, AmountExpr::Fixed(value) if *value <= 0) {
        return Err(LoweringError::native(
            "dynamic counter amount must be positive",
        ));
    }
    Ok(())
}

/// Returns `Some(count)` when `amount` is a positive `AmountExpr::Fixed`, allowing
/// callers to stay on fixed counter ops (`AddCounters`, `AddSourceCounters`, etc.)
/// for static amounts while routing dynamic expressions to `*Amount`.
#[allow(dead_code)]
pub(crate) fn fixed_positive_counter_count(amount: &AmountExpr) -> Option<u32> {
    match amount {
        AmountExpr::Fixed(value) if *value > 0 => Some(*value as u32),
        _ => None,
    }
}

/// Lower a dynamic counter placement targeting either `$source`/`$source.zone_object`
/// (`AddSourceCountersAmount`) or a verified target slot (`AddCountersAmount`).
#[allow(dead_code)]
pub(crate) fn plan_add_counters_amount(
    raw_amount: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    counter_name: &str,
    is_source_object: bool,
    target_slot: Option<u8>,
    schema_version: u16,
) -> LoweringResult<DynamicCounterOpPlan> {
    require_v6(schema_version, "AddCountersAmount/AddSourceCountersAmount")?;
    let kind = lower_counter_kind(counter_name, schema_version)?;
    let amount = match classify_and_lower_dynamic_counter_amount_with_target(
        raw_amount,
        paid_slot,
        paid_addon,
        Some(counter_name),
        is_source_object,
        target_slot,
        schema_version,
    )? {
        DynamicCounterLowering::Lowered(expr) => expr,
        DynamicCounterLowering::NeedsRuntimeVariant(desc) => {
            return Err(LoweringError::native(format!(
                "dynamic counter amount requires runtime variant: {desc:?}"
            )));
        }
    };
    validate_positive_counter_amount_expr(&amount)?;
    if is_source_object {
        if target_slot.is_some() {
            return Err(LoweringError::native(
                "AddSourceCountersAmount cannot bind a target slot",
            ));
        }
        Ok(DynamicCounterOpPlan::AddSourceCountersAmount { kind, amount })
    } else {
        let target = target_slot.ok_or_else(|| {
            LoweringError::native("AddCountersAmount requires a verified target slot")
        })?;
        Ok(DynamicCounterOpPlan::AddCountersAmount {
            target,
            kind,
            amount,
        })
    }
}

/// Lower a dynamic player counter placement (`PlacePlayerCountersAmount`).
#[allow(dead_code)]
pub(crate) fn plan_place_player_counters_amount(
    raw_amount: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    recipient: RecipientRef,
    counter: PlayerCounterName,
    schema_version: u16,
) -> LoweringResult<DynamicCounterOpPlan> {
    require_v6(schema_version, "PlacePlayerCountersAmount")?;
    recipient
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if !is_player_counter_recipient(&recipient) {
        return Err(LoweringError::native(
            "player counter recipient must be a player recipient",
        ));
    }
    if !PlayerCounterName::is_valid_canonical_name(counter.as_str()) {
        return Err(LoweringError::native(
            "player counter name is not canonical",
        ));
    }
    let amount = lower_dynamic_counter_amount_with_bindings(
        raw_amount,
        paid_slot,
        paid_addon,
        None,
        false,
        schema_version,
    )?;
    validate_positive_counter_amount_expr(&amount)?;
    Ok(DynamicCounterOpPlan::PlacePlayerCountersAmount {
        recipient,
        counter,
        amount,
    })
}

/// Lower a dynamic battlefield-set counter placement (`PlaceCountersOnSetAmount`).
#[allow(dead_code)]
pub(crate) fn plan_place_counters_on_set_amount(
    raw_amount: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    predicate: ObjectPredicate,
    counter_name: &str,
    schema_version: u16,
) -> LoweringResult<DynamicCounterOpPlan> {
    require_v6(schema_version, "PlaceCountersOnSetAmount")?;
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if predicate.zones.as_slice() != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "PlaceCountersOnSetAmount predicate must restrict to Zone::Battlefield",
        ));
    }
    let kind = lower_counter_kind(counter_name, schema_version)?;
    let amount = lower_dynamic_counter_amount_with_bindings(
        raw_amount,
        paid_slot,
        paid_addon,
        Some(counter_name),
        false,
        schema_version,
    )?;
    validate_positive_counter_amount_expr(&amount)?;
    Ok(DynamicCounterOpPlan::PlaceCountersOnSetAmount {
        predicate,
        kind,
        amount,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::quantity::{BoundAmountRef, EffectiveStat};
    use serde_json::json;

    #[test]
    fn fixed_positive_passes_pre_v6() {
        let out = classify_and_lower_dynamic_counter_amount(
            &json!(3),
            None,
            None,
            Some("+1/+1"),
            true,
            5,
        )
        .expect("fixed positive integer should pass pre-v6");
        assert_eq!(out, DynamicCounterLowering::Lowered(AmountExpr::Fixed(3)));
    }

    #[test]
    fn fixed_zero_and_negative_rejected() {
        assert!(parse_dynamic_counter_amount(&json!(0)).is_err());
        assert!(parse_dynamic_counter_amount(&json!(-2)).is_err());
    }

    #[test]
    fn dynamic_shapes_require_v6() {
        let existing = json!({"kind": "existing_named_counter_count", "schema_version": 1});
        let err = classify_and_lower_dynamic_counter_amount(
            &existing,
            None,
            None,
            Some("+1/+1"),
            true,
            5,
        )
        .unwrap_err();
        assert!(err.message.contains("schema version 6+"));
    }

    #[test]
    fn existing_named_counter_count_lowers_on_source() {
        let raw = json!({"kind": "existing_named_counter_count", "schema_version": 1});
        let out =
            classify_and_lower_dynamic_counter_amount(&raw, None, None, Some("+1/+1"), true, 6)
                .expect("source existing counter count should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceCounter {
                        counter: CounterKind::PlusOnePlusOne,
                    },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );
    }

    #[test]
    fn existing_named_counter_count_non_source_needs_variant() {
        let raw = json!({"kind": "existing_named_counter_count", "schema_version": 1});
        let out =
            classify_and_lower_dynamic_counter_amount(&raw, None, None, Some("+1/+1"), false, 6)
                .expect("non-source existing counter count should parse cleanly");
        assert!(matches!(
            out,
            DynamicCounterLowering::NeedsRuntimeVariant(
                DynamicCounterAmount::ExistingNamedCounterCount { schema_version: 1 }
            )
        ));
    }

    #[test]
    fn existing_named_counter_count_rejects_extra_key() {
        let raw = json!({"kind": "existing_named_counter_count", "schema_version": 1, "extra": 1});
        assert!(parse_dynamic_counter_amount(&raw).is_err());
    }

    #[test]
    fn cast_x_delegates_to_quantities_lowering() {
        let v1 = json!({"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1});
        let out = classify_and_lower_dynamic_counter_amount(&v1, None, None, None, false, 6)
            .expect("cast_x v1 should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::Captured(BoundAmountRef::AnnouncedX))
        );

        let bad_v1 = json!({"kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 1});
        assert!(parse_dynamic_counter_amount(&bad_v1).is_err());

        let v2 = json!({"kind": "cast_x_effect_amount", "coefficient": 2, "schema_version": 2});
        assert!(parse_dynamic_counter_amount(&v2).is_ok());
    }

    #[test]
    fn controller_hand_count_after_draw_lowers_to_public_query() {
        let raw = json!({"kind": "controller_hand_count_after_draw", "schema_version": 1});
        let out = classify_and_lower_dynamic_counter_amount(&raw, None, None, None, false, 6)
            .expect("controller_hand_count_after_draw should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );
    }

    #[test]
    fn source_entry_x_and_controller_life_and_sentinels_parse() {
        let entry_x =
            json!({"kind": "source_entry_x_amount", "coefficient": 1, "schema_version": 1});
        assert!(matches!(
            parse_dynamic_counter_amount(&entry_x).unwrap(),
            DynamicCounterAmount::SourceEntryXAmount {
                coefficient: 1,
                schema_version: 1
            }
        ));

        let life = json!({
            "kind": "current_controller_life_effect_amount",
            "binding_id": "life:f9754c3f5d17e81c044aacd7",
            "coefficient": 1,
            "schema_version": 1
        });
        assert!(matches!(
            parse_dynamic_counter_amount(&life).unwrap(),
            DynamicCounterAmount::CurrentControllerLifeEffectAmount { .. }
        ));

        let bad_life = json!({
            "kind": "current_controller_life_effect_amount",
            "binding_id": "",
            "coefficient": 1,
            "schema_version": 1
        });
        assert!(parse_dynamic_counter_amount(&bad_life).is_err());

        assert_eq!(
            parse_dynamic_counter_amount(&json!("$event.matched_arrival_count")).unwrap(),
            DynamicCounterAmount::MatchedArrivalCount
        );
        assert!(parse_dynamic_counter_amount(&json!("$event.other")).is_err());

        let discard = json!({"kind": "turn_discarding_player_count", "schema_version": 1});
        assert!(matches!(
            parse_dynamic_counter_amount(&discard).unwrap(),
            DynamicCounterAmount::TurnDiscardingPlayerCount { schema_version: 1 }
        ));
    }

    #[test]
    fn equipped_death_vampire_strict_validation() {
        let ok = json!({
            "kind": "equipped_death_vampire_counter_amount",
            "attachment": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        });
        assert!(parse_dynamic_counter_amount(&ok).is_ok());

        let bad = json!({
            "kind": "equipped_death_vampire_counter_amount",
            "attachment": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        });
        assert!(parse_dynamic_counter_amount(&bad).is_err());
    }

    #[test]
    fn scalar_effect_amount_origins_parse_and_reject_adjacent() {
        let committed = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_event_amount",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": null,
            "history_fact": null
        });
        assert!(matches!(
            parse_dynamic_counter_amount(&committed).unwrap(),
            DynamicCounterAmount::ScalarEffectAmount {
                origin: DynamicScalarOrigin::CommittedEventAmount,
                ..
            }
        ));

        let src_v2 = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 2,
            "coefficient": 1,
            "counter_name": "+1/+1",
            "binding_id": "front:front:n2:scalar:x:960c73edefb8a22ea9abc449",
            "characteristic": null,
            "history_fact": null
        });
        assert!(parse_dynamic_counter_amount(&src_v2).is_ok());

        let bad_src_v2 = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 2,
            "coefficient": 1,
            "counter_name": "+1/+1",
            "binding_id": null,
            "characteristic": "power",
            "history_fact": null
        });
        assert!(parse_dynamic_counter_amount(&bad_src_v2).is_err());

        let hist = json!({
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history_count",
            "schema_version": 10,
            "coefficient": 1,
            "binding_id": "front:front:n2:scalar:x:878af12faf84b37ddfe87ff5",
            "characteristic": null,
            "history_fact": null,
            "history_count": {
                "event": "creature_died",
                "excluded_types": [],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            }
        });
        assert!(parse_dynamic_counter_amount(&hist).is_ok());

        let bad_origin = json!({
            "kind": "scalar_effect_amount",
            "origin": "unknown_origin",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": null,
            "history_fact": null
        });
        assert!(parse_dynamic_counter_amount(&bad_origin).is_err());
    }

    #[test]
    fn target_characteristic_lowers_with_target_slot_including_mana_value() {
        let power = json!({
            "kind": "scalar_effect_amount",
            "origin": "target_characteristic",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": "front:front:n1:scalar:x:af2ea7adf458ca85a9f68d13",
            "characteristic": "power",
            "history_fact": null
        });
        let lowered = classify_and_lower_dynamic_counter_amount_with_target(
            &power,
            None,
            None,
            Some("+1/+1"),
            false,
            Some(0),
            6,
        )
        .expect("target_characteristic power with slot 0 should lower");
        assert_eq!(
            lowered,
            DynamicCounterLowering::Lowered(AmountExpr::Captured(
                BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::Power,
                }
            ))
        );

        let no_slot = classify_and_lower_dynamic_counter_amount_with_target(
            &power,
            None,
            None,
            Some("+1/+1"),
            false,
            None,
            6,
        )
        .expect("target_characteristic without slot should need runtime variant");
        assert!(matches!(
            no_slot,
            DynamicCounterLowering::NeedsRuntimeVariant(_)
        ));

        let mana_value = json!({
            "kind": "scalar_effect_amount",
            "origin": "target_characteristic",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": "mana_value",
            "history_fact": null
        });
        let mv_out = classify_and_lower_dynamic_counter_amount_with_target(
            &mana_value,
            None,
            None,
            Some("+1/+1"),
            false,
            Some(0),
            6,
        )
        .expect("target_characteristic mana_value with slot 0 should lower");
        assert_eq!(
            mv_out,
            DynamicCounterLowering::Lowered(AmountExpr::Captured(
                BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::ManaValue,
                }
            ))
        );
    }

    #[test]
    fn public_query_and_scalar_representable_shapes_delegate() {
        let src_power = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": "front:front:n3:scalar:x:source-power-combat-counter-set",
            "characteristic": "power",
            "history_fact": null
        });
        let out = classify_and_lower_dynamic_counter_amount(
            &src_power,
            None,
            None,
            Some("+1/+1"),
            false,
            6,
        )
        .expect("source_characteristic v1 should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::SourceStat {
                characteristic: EffectiveStat::Power,
                read: ObjectRead::CurrentOrDeparture,
            })
        );

        let cast_mv = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_cast_spell_mana_value",
            "schema_version": 8,
            "coefficient": 1,
            "binding_id": "front:front:n1:scalar:x:b435ce15be6d7eaf51143f61",
            "characteristic": "mana_value",
            "history_fact": null
        });
        let out =
            classify_and_lower_dynamic_counter_amount(&cast_mv, None, None, Some("+1/+1"), true, 6)
                .expect("committed_cast_spell_mana_value v8 should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::Captured(
                BoundAmountRef::CommittedCastManaValue
            ))
        );

        let creatures_died = json!({
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": null,
            "history_fact": "creatures_died"
        });
        let out = classify_and_lower_dynamic_counter_amount(
            &creatures_died,
            None,
            None,
            Some("+1/+1"),
            true,
            6,
        )
        .expect("creatures_died should lower to TurnMetric::CreaturesDied");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );

        let hist_count = json!({
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history_count",
            "schema_version": 10,
            "coefficient": 1,
            "binding_id": "front:front:n2:scalar:x:878af12faf84b37ddfe87ff5",
            "characteristic": null,
            "history_fact": null,
            "history_count": {
                "event": "creature_died",
                "excluded_types": [],
                "reduction": "count",
                "relation": "controller",
                "schema_version": 1,
                "types_all": [],
                "types_any": []
            }
        });
        let hist_out = classify_and_lower_dynamic_counter_amount(
            &hist_count,
            None,
            None,
            Some("+1/+1"),
            true,
            6,
        )
        .expect("unfiltered creature_died history_count should lower");
        assert_eq!(
            hist_out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );

        let exp = json!({"kind": "controller_experience_counter_count", "schema_version": 1});
        let exp_out = classify_and_lower_dynamic_counter_amount(
            &exp,
            None,
            None,
            Some("+1/+1"),
            true,
            6,
        )
        .expect("controller_experience_counter_count should lower");
        assert_eq!(
            exp_out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerExperienceCounters,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );
    }

    #[test]
    fn supported_scalar_origin_propagates_missing_binding_error() {
        let paid_stat = json!({
            "kind": "scalar_effect_amount",
            "origin": "paid_activation_creature_stat",
            "schema_version": 13,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": "power",
            "history_fact": null
        });
        let err = classify_and_lower_dynamic_counter_amount(
            &paid_stat,
            None,
            None,
            Some("+1/+1"),
            true,
            6,
        )
        .unwrap_err();
        assert!(
            err.message.contains("activation-cost slot"),
            "unexpected error: {}",
            err.message
        );
    }

    #[test]
    fn plan_add_counters_and_source_counters_amount() {
        let existing = json!({"kind": "existing_named_counter_count", "schema_version": 1});
        let source_plan = plan_add_counters_amount(&existing, None, None, "+1/+1", true, None, 6)
            .expect("source existing_named_counter_count should plan AddSourceCountersAmount");
        assert_eq!(
            source_plan,
            DynamicCounterOpPlan::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter {
                            counter: CounterKind::PlusOnePlusOne,
                        },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
            }
        );

        assert!(plan_add_counters_amount(&existing, None, None, "+1/+1", true, Some(0), 6).is_err());
        assert!(
            plan_add_counters_amount(&existing, None, None, "+1/+1", true, None, 5).is_err()
        );

        let src_power = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": "front:front:n3:scalar:x:source-power",
            "characteristic": "power",
            "history_fact": null
        });
        let target_plan =
            plan_add_counters_amount(&src_power, None, None, "+1/+1", false, Some(0), 6)
                .expect("target source_characteristic should plan AddCountersAmount");
        assert_eq!(
            target_plan,
            DynamicCounterOpPlan::AddCountersAmount {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Power,
                    read: ObjectRead::CurrentOrDeparture,
                },
            }
        );
        assert!(plan_add_counters_amount(&src_power, None, None, "+1/+1", false, None, 6).is_err());
    }

    #[test]
    fn plan_place_player_counters_amount_validates_recipient_and_amount() {
        let cast_x = json!({"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1});
        let plan = plan_place_player_counters_amount(
            &cast_x,
            None,
            None,
            RecipientRef::AllPlayers,
            PlayerCounterName::rad(),
            6,
        )
        .expect("cast_x should plan PlacePlayerCountersAmount");
        assert_eq!(
            plan,
            DynamicCounterOpPlan::PlacePlayerCountersAmount {
                recipient: RecipientRef::AllPlayers,
                counter: PlayerCounterName::rad(),
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }
        );

        assert!(
            plan_place_player_counters_amount(
                &cast_x,
                None,
                None,
                RecipientRef::DeclaredAttack,
                PlayerCounterName::poison(),
                6,
            )
            .is_err()
        );
        assert!(
            plan_place_player_counters_amount(
                &cast_x,
                None,
                None,
                RecipientRef::AllPlayers,
                PlayerCounterName::rad(),
                5,
            )
            .is_err()
        );
    }

    #[test]
    fn plan_place_counters_on_set_amount_validates_zone_and_delegates() {
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let hand_pred = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        let src_power = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 1,
            "coefficient": 1,
            "binding_id": null,
            "characteristic": "power",
            "history_fact": null
        });
        let plan =
            plan_place_counters_on_set_amount(&src_power, None, None, bf_pred, "+1/+1", 6)
                .expect("battlefield predicate should plan PlaceCountersOnSetAmount");
        assert_eq!(
            plan,
            DynamicCounterOpPlan::PlaceCountersOnSetAmount {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Power,
                    read: ObjectRead::CurrentOrDeparture,
                },
            }
        );
        assert!(
            plan_place_counters_on_set_amount(&src_power, None, None, hand_pred, "+1/+1", 6)
                .is_err()
        );
        assert_eq!(fixed_positive_counter_count(&AmountExpr::Fixed(3)), Some(3));
        assert_eq!(fixed_positive_counter_count(&AmountExpr::Fixed(0)), None);
        assert_eq!(
            fixed_positive_counter_count(&AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            None
        );
    }

    #[test]
    fn batch5a_public_query_graveyard_cards_plan_source_counters_amount() {
        use _np_rules_native::game::artifacts::CardType;
        use _np_rules_native::game::artifacts::quantity::{AmountArithmetic, ZoneScope};

        // Moldgraf Millipede (48edac92-0dd8-4274-bf1b-122243770540)
        let moldgraf = json!({
            "coefficient": 1,
            "kind": "public_query_effect_amount",
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["graveyard"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 1
        });
        assert_eq!(
            parse_dynamic_counter_amount(&moldgraf).unwrap(),
            DynamicCounterAmount::PublicQueryEffectAmount { schema_version: 1 }
        );
        let moldgraf_plan =
            plan_add_counters_amount(&moldgraf, None, None, "+1/+1", true, None, 6)
                .expect("Moldgraf Millipede should plan AddSourceCountersAmount");
        assert_eq!(
            moldgraf_plan,
            DynamicCounterOpPlan::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard {
                            scope: ZoneScope::Controller,
                        },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
            }
        );

        // Ooze Patrol (a9e3e8b0-4276-419d-9326-be56af3c41be)
        let ooze = json!({
            "coefficient": 1,
            "kind": "public_query_effect_amount",
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": ["artifact", "creature"],
                    "zones": ["graveyard"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 1
        });
        assert_eq!(
            parse_dynamic_counter_amount(&ooze).unwrap(),
            DynamicCounterAmount::PublicQueryEffectAmount { schema_version: 1 }
        );
        let ooze_plan = plan_add_counters_amount(&ooze, None, None, "+1/+1", true, None, 6)
            .expect("Ooze Patrol should plan AddSourceCountersAmount");
        assert_eq!(
            ooze_plan,
            DynamicCounterOpPlan::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Graveyard {
                            scope: ZoneScope::Controller,
                        },
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Artifact, CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
            }
        );

        // Siegfried, Famed Swordsman (a7cac6c3-cbb1-41f4-905d-2eb581e8e2e0)
        let siegfried = json!({
            "binding_id": "front:front:n2:x:ccbf4b3f54c9aa30f09372c7",
            "coefficient": 1,
            "kind": "public_query_effect_amount",
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "mana_colors": [],
                "multiplier": 2,
                "offset": 0,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": false,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["graveyard"]
                },
                "reduction": "object_count",
                "schema_version": 2,
                "scope": "controller_zone"
            },
            "schema_version": 2
        });
        assert_eq!(
            parse_dynamic_counter_amount(&siegfried).unwrap(),
            DynamicCounterAmount::PublicQueryEffectAmount { schema_version: 2 }
        );
        let siegfried_plan =
            plan_add_counters_amount(&siegfried, None, None, "+1/+1", true, None, 6)
                .expect("Siegfried, Famed Swordsman should plan AddSourceCountersAmount");
        assert_eq!(
            siegfried_plan,
            DynamicCounterOpPlan::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Adjusted {
                    expr: Box::new(AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::Graveyard {
                                scope: ZoneScope::Controller,
                            },
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Graveyard],
                                types_all: vec![CardType::Creature],
                                token: Some(false),
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::Count,
                        },
                        read: ObjectRead::Current,
                    }),
                    arithmetic: AmountArithmetic {
                        multiplier: 2,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                },
            }
        );
    }

    #[test]
    fn batch5a_target_doubling_cards_classify_as_needs_runtime_variant() {
        // Visions of Dominance (14290772-ca17-4a55-86b2-7a638929b12d),
        // Growth Curve (1efd6082-15a8-4322-892d-02d01e381e2a),
        // Invigorating Surge (5daac63a-1534-4194-8cb7-506508e364f4)
        let double_target = json!({
            "kind": "existing_named_counter_count",
            "schema_version": 1
        });
        assert_eq!(
            parse_dynamic_counter_amount(&double_target).unwrap(),
            DynamicCounterAmount::ExistingNamedCounterCount { schema_version: 1 }
        );
        let out = classify_and_lower_dynamic_counter_amount_with_target(
            &double_target,
            None,
            None,
            Some("+1/+1"),
            false,
            Some(0),
            6,
        )
        .expect("target existing_named_counter_count should parse cleanly");
        assert_eq!(
            out,
            DynamicCounterLowering::NeedsRuntimeVariant(
                DynamicCounterAmount::ExistingNamedCounterCount { schema_version: 1 }
            )
        );
        let err = plan_add_counters_amount(&double_target, None, None, "+1/+1", false, Some(0), 6)
            .unwrap_err();
        assert!(
            err.message.contains("requires runtime variant"),
            "unexpected error: {}",
            err.message
        );
    }

    #[test]
    fn cards_drawn_after_first_lowers_with_offset_minus_coefficient() {
        // Proft's Eidetic Memory (b749e9e4-0f2a-4157-8cca-facd6b48157f)
        // CR 107.1b: negative results clamp to 0 in `effects::amounts::magnitude`.
        let raw = json!({
            "binding_id": "front:front:n3:scalar:x:4b12ce72eeed3d35a9881a1b",
            "characteristic": null,
            "coefficient": 1,
            "history_fact": "cards_drawn_after_first",
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history",
            "schema_version": 1
        });
        let out = classify_and_lower_dynamic_counter_amount(&raw, None, None, Some("+1/+1"), false, 6)
            .expect("cards_drawn_after_first should lower");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic {
                    multiplier: 1,
                    offset: -1,
                    divisor: None,
                    rounding: None,
                },
            })
        );

        let scaled = json!({
            "binding_id": null,
            "characteristic": null,
            "coefficient": 2,
            "history_fact": "cards_drawn_after_first",
            "kind": "scalar_effect_amount",
            "origin": "public_turn_history",
            "schema_version": 1
        });
        let scaled_out =
            classify_and_lower_dynamic_counter_amount(&scaled, None, None, Some("+1/+1"), false, 6)
                .expect("scaled cards_drawn_after_first should lower");
        assert_eq!(
            scaled_out,
            DynamicCounterLowering::Lowered(AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic {
                    multiplier: 2,
                    offset: -2,
                    divisor: None,
                    rounding: None,
                },
            })
        );
    }

    #[test]
    fn history_count_new_turn_metric_variants_lower() {
        use _np_rules_native::game::artifacts::CardType;

        let cases: [(&str, &str, &str, Vec<&str>, Vec<&str>, Vec<&str>, TurnMetric); 10] = [
            (
                "permanent_left",
                "count",
                "controller",
                vec![],
                vec![],
                vec!["land"],
                TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller,
                    exclude_lands: true,
                },
            ),
            (
                "permanent_entered",
                "count",
                "controller",
                vec!["creature"],
                vec![],
                vec![],
                TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Creature),
                    exclude_lands: false,
                },
            ),
            (
                "permanent_arrived_graveyard",
                "count",
                "controller",
                vec![],
                vec![],
                vec![],
                TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::Controller,
                    from_battlefield_only: true,
                    exclude_battlefield_origin: false,
                    types_all: vec![],
                    types_any: vec![],
                },
            ),
            (
                "card_arrived_graveyard",
                "count",
                "all",
                vec![],
                vec![],
                vec![],
                TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::AllPlayers,
                    from_battlefield_only: false,
                    exclude_battlefield_origin: false,
                    types_all: vec![],
                    types_any: vec![],
                },
            ),
            (
                "card_arrived_graveyard",
                "count",
                "controller",
                vec!["creature"],
                vec!["artifact", "enchantment"],
                vec![],
                TurnMetric::CardsArrivedGraveyard {
                    scope: ZoneScope::Controller,
                    from_battlefield_only: false,
                    exclude_battlefield_origin: false,
                    types_all: vec![CardType::Creature],
                    types_any: vec![CardType::Artifact, CardType::Enchantment],
                },
            ),
            (
                "creature_attacked",
                "count",
                "controller",
                vec![],
                vec![],
                vec![],
                TurnMetric::CreaturesAttacked {
                    scope: ZoneScope::Controller,
                },
            ),
            (
                "spell_warped",
                "count",
                "all",
                vec![],
                vec![],
                vec![],
                TurnMetric::SpellsWarped {
                    scope: ZoneScope::AllPlayers,
                },
            ),
            (
                "card_discarded",
                "count",
                "opponent",
                vec![],
                vec![],
                vec![],
                TurnMetric::CardsDiscarded {
                    scope: ZoneScope::Opponent,
                },
            ),
            (
                "card_left_graveyard",
                "count",
                "controller",
                vec![],
                vec![],
                vec![],
                TurnMetric::CardsLeftGraveyard {
                    scope: ZoneScope::Controller,
                },
            ),
            (
                "permanent_sacrificed",
                "count",
                "controller",
                vec!["artifact"],
                vec![],
                vec![],
                TurnMetric::PermanentsSacrificed {
                    scope: ZoneScope::Controller,
                    card_type: Some(CardType::Artifact),
                },
            ),
        ];

        for (event, reduction, relation, types_all, types_any, excluded_types, expected) in cases {
            let hc = DynamicHistoryCount {
                event: event.to_string(),
                excluded_types: excluded_types.into_iter().map(String::from).collect(),
                reduction: reduction.to_string(),
                relation: relation.to_string(),
                schema_version: 1,
                types_all: types_all.into_iter().map(String::from).collect(),
                types_any: types_any.into_iter().map(String::from).collect(),
            };
            assert_eq!(
                parse_history_count_turn_metric(&hc),
                Some(expected),
                "case {event} failed"
            );
        }
    }

    #[test]
    fn controller_speed_lowers_to_public_query_v6_gated() {
        // Ghirapur Grand Prix
        let raw = json!({
            "binding_id": "front:front:n2:scalar:x:b35a486b953d879b191677a6",
            "characteristic": null,
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "controller_speed",
            "schema_version": 1
        });
        assert!(matches!(
            parse_dynamic_counter_amount(&raw).unwrap(),
            DynamicCounterAmount::ScalarEffectAmount {
                origin: DynamicScalarOrigin::ControllerSpeed,
                coefficient: 1,
                ..
            }
        ));
        assert!(
            classify_and_lower_dynamic_counter_amount(&raw, None, None, Some("+1/+1"), true, 5)
                .unwrap_err()
                .message
                .contains("schema version 6+")
        );
        let out =
            classify_and_lower_dynamic_counter_amount(&raw, None, None, Some("+1/+1"), true, 6)
                .expect("controller_speed should lower under schema v6");
        assert_eq!(
            out,
            DynamicCounterLowering::Lowered(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerSpeed,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            })
        );

        let scaled = json!({
            "binding_id": null,
            "characteristic": null,
            "coefficient": 2,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "controller_speed",
            "schema_version": 1
        });
        let scaled_out =
            classify_and_lower_dynamic_counter_amount(&scaled, None, None, Some("+1/+1"), true, 6)
                .expect("scaled controller_speed should lower under schema v6");
        assert_eq!(
            scaled_out,
            DynamicCounterLowering::Lowered(AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerSpeed,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic {
                    multiplier: 2,
                    offset: 0,
                    divisor: None,
                    rounding: None,
                },
            })
        );

        let bad_char = json!({
            "binding_id": null,
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "controller_speed",
            "schema_version": 1
        });
        assert!(parse_dynamic_counter_amount(&bad_char).is_err());

        let bad_fact = json!({
            "binding_id": null,
            "characteristic": null,
            "coefficient": 1,
            "history_fact": "cards_drawn",
            "kind": "scalar_effect_amount",
            "origin": "controller_speed",
            "schema_version": 1
        });
        assert!(parse_dynamic_counter_amount(&bad_fact).is_err());
    }
}
