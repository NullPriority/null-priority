//! W8_HOOKLIST:
//! Additive Wave 8 Batch 2C submodule for dynamic counter `amount` operands.
//! Covers all 88 commander-legal (90 total; 92 nodes) `field \`amount\` must be a positive i32 integer`
//! failures from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_dynamic_counters;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `lower_place_counters` (line ~2400, currently `let count = req_positive_u32(map, "amount")?;`):
//!      When `req_field(map, "amount")?` is not a positive `i32`, call:
//!      `w8_dynamic_counters::lower_dynamic_counter_amount_with_bindings(raw_amount, paid_slot, paid_addon, Some(counter_name), card == "$source.zone_object", ctx.schema_version)`
//!      (requires `Operation::AddCountersDynamic` / `Operation::AddSourceCountersDynamic` or `AmountExpr`-backed counter ops).
//!    - `lower_place_counters_on_set` (line ~2503, currently `let count = req_positive_u32(map, "amount")?;`):
//!      Same fallback with `is_source_object = false` and `Some(counter_name)`.
//!    - `lower_place_player_counters` (line ~2593, currently `let amount = req_positive_u32(map, "amount")?;`):
//!      Same fallback with `counter_name = None` and `is_source_object = false`.
//!    - `create_token_then_counters` (Paradox Zone, 1 node):
//!      Same fallback on the token counter `amount` field using `Some(counter_name)`.
//!
//! 3. Observed corpus breakdown (88 commander-legal cards, 90 cmd nodes / 92 total nodes):
//!    - `scalar_effect_amount` (44 nodes, 10 origins):
//!      * `committed_event_amount` (24, sv=1)
//!      * `source_characteristic` (8: sv=1 with `characteristic`, sv=2 with `counter_name`)
//!      * `target_characteristic` (3, sv=1: `power` | `mana_value`)
//!      * `public_turn_history` (2, sv=1: `history_fact = "creatures_died"`)
//!      * `paid_activation_creature_stat` (2, sv=13: `power` | `toughness`)
//!      * `public_turn_history_count` (1, sv=10: nested `history_count`)
//!      * `committed_cast_spell_mana_value` (1, sv=8: `mana_value`)
//!      * `paid_sacrifice_mana_value` (1, sv=12: `mana_value`)
//!      * `cast_mana_color_count` (1, sv=6)
//!      * `event_object_characteristic` (1, sv=1: `power`)
//!    - `existing_named_counter_count` (23 nodes, sv=1 — Sazh Katzroy, Visions of Dominance, Fractal Harness, ...)
//!      -> lowers directly to `AmountExpr::PublicQuery { domain: QueryDomain::SourceCounter { counter }, .. }` when on `$source.zone_object`!
//!    - `public_query_effect_amount` (14 nodes: 10 sv=1, 4 sv=2)
//!      -> delegated read-only to `super::quantities::lower_amount_with_bindings`.
//!    - `source_entry_x_amount` (3 nodes, sv=1 — Wan Shi Tong, Librarian; The Master of Keys; Awakened Awareness)
//!    - `current_controller_life_effect_amount` (2 nodes, sv=1 — Ajani, Wise Counselor; Ajani, Valiant Protector)
//!    - `cast_x_effect_amount` (2 nodes: sv=1, sv=2 — Nuclear Fallout, Procrastinate)
//!      -> delegated read-only to `super::quantities::lower_amount_with_bindings` (`BoundAmountRef::AnnouncedX`).
//!    - `"$event.matched_arrival_count"` (1 node — Woodland Champion)
//!    - `turn_discarding_player_count` (1 node, sv=1 — Azula, Ruthless Firebender)
//!    - `controller_hand_count_after_draw` (1 node, sv=1 — The Theorist, Jace Beleren)
//!      -> lowers directly to `AmountExpr::PublicQuery { domain: QueryDomain::ControllerHandCount, .. }`!
//!    - `equipped_death_vampire_counter_amount` (1 node — Blade of the Bloodchief)
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_i32, exact_str, exact_u32, is_version_one,
};
use super::quantities::{amount_binding_id, lower_amount_with_bindings, lower_counter_kind};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use crate::game::state::Zone;

/// Exact sentinel string emitted for Woodland Champion's matched arrival count.
pub const MATCHED_ARRIVAL_COUNT_SENTINEL: &str = "$event.matched_arrival_count";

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

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema version 6+"
        )));
    }
    Ok(())
}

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
pub enum DynamicScalarOrigin {
    CommittedEventAmount,
    SourceCharacteristic,
    TargetCharacteristic,
    PublicTurnHistory,
    PaidActivationCreatureStat,
    PublicTurnHistoryCount,
    CommittedCastSpellManaValue,
    PaidSacrificeManaValue,
    CastManaColorCount,
    EventObjectCharacteristic,
}

/// Strict serde descriptor for `history_count` inside `public_turn_history_count`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicHistoryCount {
    pub event: String,
    pub excluded_types: Vec<String>,
    pub reduction: String,
    pub relation: String,
    pub schema_version: u32,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
}

/// Strict serde descriptor for `source_attachment` inside `equipped_death_vampire_counter_amount`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAttachmentSpec {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: u32,
}

/// Parsed, validated descriptor for any dynamic counter `amount` shape mined from the 88 cards.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum DynamicCounterAmount {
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
pub enum DynamicCounterLowering {
    /// Lowered directly to a validated `AmountExpr`.
    Lowered(AmountExpr),
    /// Strictly parsed and validated, but requires a new runtime `AmountExpr` / `Operation` binding.
    NeedsRuntimeVariant(DynamicCounterAmount),
}

fn parse_scalar_effect_amount(map: &Map<String, Value>, raw: &Value) -> LoweringResult<DynamicCounterAmount> {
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
        "paid_sacrifice_mana_value" => DynamicScalarOrigin::PaidSacrificeManaValue,
        "cast_mana_color_count" => DynamicScalarOrigin::CastManaColorCount,
        "event_object_characteristic" => DynamicScalarOrigin::EventObjectCharacteristic,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported scalar_effect_amount origin `{other}`"
            )));
        }
    };

    let sv = exact_u32(
        map.get("schema_version")
            .ok_or_else(|| LoweringError::native("scalar_effect_amount missing `schema_version`"))?,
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
        | (DynamicScalarOrigin::CastManaColorCount, 6)
        | (DynamicScalarOrigin::CommittedCastSpellManaValue, 8)
        | (DynamicScalarOrigin::PaidSacrificeManaValue, 12)
        | (DynamicScalarOrigin::PaidActivationCreatureStat, 13) => {
            has_exact_keys(map, SCALAR_KEYS)
        }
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
    let coefficient = require_positive_coeff(&map["coefficient"], "scalar_effect_amount.coefficient")?;
    let characteristic = opt_nonempty_str(&map["characteristic"], "scalar_effect_amount.characteristic")?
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
            if hc.schema_version != 1 || hc.event.is_empty() || hc.reduction.is_empty() || hc.relation.is_empty() {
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
pub fn parse_dynamic_counter_amount(raw: &Value) -> LoweringResult<DynamicCounterAmount> {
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
            if !has_exact_keys(map, EXISTING_COUNTER_KEYS) || !is_version_one(&map["schema_version"])
            {
                return Err(LoweringError::native(
                    "existing_named_counter_count requires exact keys [kind, schema_version=1]",
                ));
            }
            Ok(DynamicCounterAmount::ExistingNamedCounterCount { schema_version: 1 })
        }
        Some("source_entry_x_amount") => {
            if !has_exact_keys(map, SOURCE_ENTRY_X_KEYS) || !is_version_one(&map["schema_version"]) {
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
            let sv = exact_u32(&map["schema_version"], "cast_x_effect_amount.schema_version")?;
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
/// Reuses `super::quantities::lower_amount_with_bindings` read-only for `public_query_effect_amount`,
/// `cast_x_effect_amount`, and supported `scalar_effect_amount` forms.
pub(super) fn classify_and_lower_dynamic_counter_amount(
    raw: &Value,
    paid_slot: Option<CostSlotId>,
    paid_addon: Option<(CostSlotId, &Value)>,
    counter_name: Option<&str>,
    is_source_object: bool,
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
        DynamicCounterAmount::PublicQueryEffectAmount { .. }
        | DynamicCounterAmount::CastXEffectAmount { .. } => {
            let expr = lower_amount_with_bindings(raw, paid_slot, paid_addon, schema_version)?;
            Ok(DynamicCounterLowering::Lowered(expr))
        }
        DynamicCounterAmount::ScalarEffectAmount { .. } => {
            match lower_amount_with_bindings(raw, paid_slot, paid_addon, schema_version) {
                Ok(expr) => Ok(DynamicCounterLowering::Lowered(expr)),
                Err(_) => Ok(DynamicCounterLowering::NeedsRuntimeVariant(parsed)),
            }
        }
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
pub(super) fn lower_dynamic_counter_amount_with_bindings(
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction::CounterKind;
    use crate::game::artifacts::quantity::BoundAmountRef;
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
        let out = classify_and_lower_dynamic_counter_amount(
            &raw,
            None,
            None,
            Some("+1/+1"),
            true,
            6,
        )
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
        let out = classify_and_lower_dynamic_counter_amount(
            &raw,
            None,
            None,
            Some("+1/+1"),
            false,
            6,
        )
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
        let entry_x = json!({"kind": "source_entry_x_amount", "coefficient": 1, "schema_version": 1});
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
}
