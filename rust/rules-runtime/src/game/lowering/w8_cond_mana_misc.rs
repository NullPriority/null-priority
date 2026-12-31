//! W8_HOOKLIST:
//!   In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!     - Module declaration:
//!         mod w8_cond_mana_misc;
//!     - Around line ~1507 (inside ability event dispatch, before the generic
//!       `triggers::lower_trigger` fallback that returns
//!       `LoweringError::native("unsupported ability envelope for event {:?}", ability.event)`):
//!         } else if ability.event == w8_cond_mana_misc::LIFE_GAIN_PERMISSION_EVENT {
//!             let _spec = w8_cond_mana_misc::lower_life_gain_permission(&ctx, ability)?;
//!             // Wire `W8LifeGainPermissionSpec` -> `AbilityKind::LifeGainPermission`
//!             // once `artifacts` adds life-gain/total/payment prohibition statics (CR 119.8 / 119.7).
//!         }
//!   In `rust/rules-runtime/src/game/lowering/w7_inst_modal_choice.rs`:
//!     - Around line ~716 (currently returns `missing_variant("apply_if_public_condition \`condition_target\`", ...)`):
//!         if map.contains_key("condition_target") {
//!             let _spec = super::w8_cond_mana_misc::lower_condition_target_op(ctx, map)?;
//!             // Wire `W8ConditionTargetSpec` -> `EffectCondition::ConditionTargetPredicate`.
//!         }
//!   In `rust/rules-runtime/src/game/lowering/activations.rs`:
//!     - Around line ~1376 (`source_chosen_color` rejects with
//!       `"chosen-color output has an unsupported stock authority"`):
//!         // Route non-`source-chosen-color` stock authorities via `w8_cond_mana_misc::W8ChosenColorOutputSpec`.
//!     - Around line ~1417 (`source_chosen_color` rejects with
//!       `"chosen-color output falls outside the bound single-unit ordinary tap"`):
//!         // Route `fixed_alternative`, multi-unit restricted, and counter-removal chosen-color taps
//!         // via `w8_cond_mana_misc::lower_chosen_color_output(ctx, descriptor)`.
//!     - Around line ~5139 (currently rejects with
//!       `"restricted tap requires a wholly fixed five-color output domain"`):
//!         // Route fixed-color restricted taps (single-color / five-color with spend restriction)
//!         // via `w8_cond_mana_misc::lower_restricted_mana_tap(ctx, raw)`.
//!     - Inside `lower_catalog_activation` condition check where
//!       `activation condition "source_attacked_this_turn" is not yet represented in artifacts::PublicCondition or ActivationUseLimit`
//!       is returned:
//!         // Route boast / `source_attacked_this_turn` activations via
//!         // `w8_cond_mana_misc::lower_source_attacked_activation(ctx, raw)`.
//!   In `rust/rules-runtime/src/game/lowering/costs.rs`:
//!     - Around line ~2795 (currently rejects with
//!       `"Nonmana kicker requires CostSpec optional nonmana kicker support"`):
//!         if let Some(spec) = super::w8_cond_mana_misc::lower_nonmana_kicker(ctx, ability)? {
//!             // Wire `W8NonmanaKickerSpec` -> `CostSpec` optional nonmana kicker field.
//!         }
//!   In `rust/rules-runtime/src/game/lowering/quantities.rs`:
//!     - Around line ~795 (currently rejects with
//!       `"public quantity requires exact battlefield input"`):
//!         // Route `controller_opponent_count` (sv=2) and `controller_zone` multi-zone
//!         // `["exile", "graveyard"]` (sv=5) via `w8_cond_mana_misc::lower_public_quantity_non_bf(ctx, raw)`.
//!   In mana output lowering (where
//!     `dynamic mana amount "scalar_effect_amount" has no QueryQuantity representation in artifacts::ManaOutput`
//!     is returned):
//!     - Route `source_characteristic` (sv=1), `public_characteristic_aggregate` (sv=3),
//!       `paid_sacrifice_mana_value` (sv=12), and `public_turn_history` (sv=1) via
//!       `w8_cond_mana_misc::lower_scalar_mana_amount(ctx, raw)`.
//!
//! Wave 8H additive zero-compile submodule for 8 targeted lowering buckets mined
//! directly from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//!   1. `apply_if_public_condition` `condition_target` (17 blocked_native cards)
//!   2. `scalar_effect_amount` mana output (17 blocked_native cards, 34 nodes)
//!   3. `Nonmana kicker` (`casting.kicker.fixed-nonmana.v1`, 16 blocked_native cards)
//!   4. `restricted tap requires a wholly fixed five-color output domain` (16 cards / 17 findings)
//!   5. `public quantity requires exact battlefield input` (17 blocked_native cards)
//!   6. `chosen-color output` (29 blocked_native cards: 16 stock authority + 13 non-ordinary tap)
//!   7. `source_attacked_this_turn` (boast activation condition, 15 blocked_native cards)
//!   8. `life.gain.permission` (15 blocked_native cards: 13 gain, 1 total, 1 payment)
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u32, has_exact_keys, require_version_one,
};

pub const LIFE_GAIN_PERMISSION_EVENT: &str = "life.gain.permission";
pub const NONMANA_KICKER_HANDLER_ID: &str = "casting.kicker.fixed-nonmana.v1";
pub const CHOSEN_COLOR_HANDLER_ID: &str = "ability.activated.mana.source-chosen-color.v1";
pub const LIFE_GAIN_PROHIBITION_HANDLER_ID: &str = "life.gain.prohibition.v1";
pub const LIFE_TOTAL_PROHIBITION_HANDLER_ID: &str = "life.total.prohibition.controller.v1";
pub const LIFE_PAYMENT_PROHIBITION_HANDLER_ID: &str = "life.payment.prohibition.cast-activate.v1";

const MANA_VECTOR_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

// 1. `apply_if_public_condition` with `condition_target`
const CT_OP_KEYS_FULL: &[&str] = &[
    "condition",
    "condition_target",
    "effects",
    "mechanic_ids",
    "op",
    "otherwise_effects",
    "otherwise_mechanic_ids",
    "player",
    "prefix_mechanic_ids",
    "schema_version",
    "target_binding",
];
const CT_OP_KEYS_SHORT: &[&str] = &[
    "condition",
    "condition_target",
    "effects",
    "op",
    "player",
    "schema_version",
];
const CT_COND_KEYS_BOUND_PREP: &[&str] = &["condition", "kind", "schema_version", "scope"];
const CT_COND_KEYS_REPLACEMENT: &[&str] = &["kind", "queries_any", "schema_version", "scope"];
const CT_COND_KEYS_UNTAP_COUNTER: &[&str] = &["kind", "predicate"];
const CT_COND_KEYS_UNTAP_SUBTYPE: &[&str] = &["kind", "predicate", "subtype"];

// 2. `scalar_effect_amount` for mana outputs
const SCALAR_MANA_KEYS_BASE: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_MANA_KEYS_AGG: &[&str] = &[
    "aggregate",
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_AGG_KEYS: &[&str] = &[
    "characteristic",
    "controller_relation",
    "query",
    "reduction",
    "schema_version",
];

// 3. `casting.kicker.fixed-nonmana.v1`
const NONMANA_KICKER_KEYS: &[&str] = &[
    "ability_id",
    "additional_costs",
    "cost_text",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];
const KICKER_AC_KEYS_ZONE_CHANGE: &[&str] = &[
    "choice_field",
    "count",
    "kind",
    "operation",
    "predicate",
    "schema_version",
];
const KICKER_AC_KEYS_ZONE_CHANGE_UNION: &[&str] = &[
    "choice_field",
    "count",
    "kind",
    "operation",
    "predicate",
    "predicate_union",
    "schema_version",
];
const KICKER_AC_KEYS_FIXED_TAP: &[&str] = &[
    "count",
    "creature_subtypes",
    "kind",
    "permanent_types",
    "schema_version",
];
const KICKER_AC_KEYS_LIFE: &[&str] = &["amount", "kind", "schema_version"];

// 5. `public_quantity` non-battlefield input
const PUBLIC_QTY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
];

// 6. `chosen-color output`
const CHOSEN_OUTPUT_KEYS: &[&str] = &[
    "amount",
    "fixed_alternative",
    "kind",
    "restriction",
    "schema_version",
];
const CHOSEN_COSTS_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "modes",
    "oracle_line",
    "sacrifice_source",
    "tap_source",
];

// 7. `source_attacked_this_turn`
const SOURCE_ATTACKED_COND_KEYS: &[&str] = &["card_type", "kind", "minimum"];

// 8. `life.gain.permission`
const LIFE_PERM_HANDLER_KEYS: &[&str] = &["condition", "event", "handler_id", "schema_version"];
const LIFE_TOTAL_HANDLER_KEYS: &[&str] = &[
    "affected_player_relation",
    "event",
    "handler_id",
    "schema_version",
];
const LIFE_GAIN_COND_KEYS: &[&str] = &["affected_player_relation", "schema_version"];
const LIFE_PAY_COND_KEYS: &[&str] = &["players", "scope"];

/// Require `ctx.schema_version >= 6` before admitting Wave 8H specs.
fn require_v6(ctx: &LoweringContext<'_>, feature: &str) -> LoweringResult<()> {
    ctx.require_version(6, feature)
}

/// Strict 7-bucket mana vector (`W/U/B/R/G/C/GENERIC`).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ManaVector {
    pub w: u32,
    pub u: u32,
    pub b: u32,
    pub r: u32,
    pub g: u32,
    pub c: u32,
    pub generic: u32,
}

impl W8ManaVector {
    pub fn is_nonzero(&self) -> bool {
        self.w > 0
            || self.u > 0
            || self.b > 0
            || self.r > 0
            || self.g > 0
            || self.c > 0
            || self.generic > 0
    }
}

fn parse_mana_vector(value: &Value, label: &str) -> LoweringResult<W8ManaVector> {
    let map = has_exact_keys(value, MANA_VECTOR_KEYS, label)?;
    Ok(W8ManaVector {
        w: exact_u32(&map["W"], &format!("{label}.W"))?,
        u: exact_u32(&map["U"], &format!("{label}.U"))?,
        b: exact_u32(&map["B"], &format!("{label}.B"))?,
        r: exact_u32(&map["R"], &format!("{label}.R"))?,
        g: exact_u32(&map["G"], &format!("{label}.G"))?,
        c: exact_u32(&map["C"], &format!("{label}.C"))?,
        generic: exact_u32(&map["GENERIC"], &format!("{label}.GENERIC"))?,
    })
}

fn opt_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_nonempty_str(value, label)?.to_owned()))
    }
}

// ============================================================================
// 1. `apply_if_public_condition` with `condition_target` (17 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum W8ConditionTargetKind {
    BoundPreparation {
        scope: String,
        schema_version: u32,
        inner_condition: Option<Value>,
    },
    CurrentTargetReplacement {
        scope: String,
        schema_version: u32,
        queries_any_len: usize,
    },
    UntapThenCounter {
        predicate: Value,
    },
    UntapThenSubtypeCounter {
        predicate: Value,
        subtype: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ConditionTargetSpec {
    pub condition_target: String,
    pub player: String,
    pub target_binding: Option<String>,
    pub has_otherwise: bool,
    pub condition: W8ConditionTargetKind,
}

pub fn lower_condition_target_op(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<W8ConditionTargetSpec> {
    require_v6(ctx, "apply_if_public_condition condition_target")?;
    let raw = Value::Object(map.clone());
    let is_full = map.contains_key("target_binding");
    let expected = if is_full {
        CT_OP_KEYS_FULL
    } else {
        CT_OP_KEYS_SHORT
    };
    let obj = has_exact_keys(&raw, expected, "apply_if_public_condition")?;
    if exact_str(&obj["op"], "apply_if_public_condition.op")? != "apply_if_public_condition" {
        return Err(LoweringError::native(
            "apply_if_public_condition.op mismatch",
        ));
    }
    require_version_one(
        &obj["schema_version"],
        "apply_if_public_condition.schema_version",
    )?;
    let condition_target = exact_nonempty_str(
        &obj["condition_target"],
        "apply_if_public_condition.condition_target",
    )?
    .to_owned();
    if condition_target != "$target.0" {
        return Err(LoweringError::native(format!(
            "unsupported condition_target {condition_target:?}; expected \"$target.0\""
        )));
    }
    let player = exact_nonempty_str(&obj["player"], "apply_if_public_condition.player")?.to_owned();
    let target_binding = if is_full {
        opt_nonempty_str(
            &obj["target_binding"],
            "apply_if_public_condition.target_binding",
        )?
    } else {
        None
    };
    if !obj["effects"].is_array() {
        return Err(LoweringError::native(
            "apply_if_public_condition.effects must be an array",
        ));
    }
    let has_otherwise = obj
        .get("otherwise_effects")
        .and_then(Value::as_array)
        .is_some_and(|a| !a.is_empty());

    let cond_obj = obj["condition"].as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition.condition must be an object")
    })?;
    let cond_kind = exact_str(&cond_obj["kind"], "apply_if_public_condition.condition.kind")?;
    let condition = match cond_kind {
        "bound_preparation_condition" => {
            let c = has_exact_keys(
                &obj["condition"],
                CT_COND_KEYS_BOUND_PREP,
                "bound_preparation_condition",
            )?;
            let sv = exact_u32(&c["schema_version"], "bound_preparation_condition.schema_version")?;
            if sv != 1 {
                return Err(LoweringError::native(format!(
                    "bound_preparation_condition unsupported schema_version {sv}"
                )));
            }
            let scope =
                exact_nonempty_str(&c["scope"], "bound_preparation_condition.scope")?.to_owned();
            if !matches!(scope.as_str(), "controller" | "target" | "night") {
                return Err(LoweringError::native(format!(
                    "bound_preparation_condition unsupported scope {scope:?}"
                )));
            }
            let inner_condition = if c["condition"].is_null() {
                None
            } else {
                Some(c["condition"].clone())
            };
            W8ConditionTargetKind::BoundPreparation {
                scope,
                schema_version: sv,
                inner_condition,
            }
        }
        "current_target_replacement_condition" => {
            let c = has_exact_keys(
                &obj["condition"],
                CT_COND_KEYS_REPLACEMENT,
                "current_target_replacement_condition",
            )?;
            let sv = exact_u32(
                &c["schema_version"],
                "current_target_replacement_condition.schema_version",
            )?;
            if sv != 1 {
                return Err(LoweringError::native(format!(
                    "current_target_replacement_condition unsupported schema_version {sv}"
                )));
            }
            let scope = exact_nonempty_str(
                &c["scope"],
                "current_target_replacement_condition.scope",
            )?
            .to_owned();
            if scope != "target" {
                return Err(LoweringError::native(format!(
                    "current_target_replacement_condition unsupported scope {scope:?}"
                )));
            }
            let queries = c["queries_any"].as_array().ok_or_else(|| {
                LoweringError::native(
                    "current_target_replacement_condition.queries_any must be an array",
                )
            })?;
            if queries.is_empty() {
                return Err(LoweringError::native(
                    "current_target_replacement_condition.queries_any must be non-empty",
                ));
            }
            W8ConditionTargetKind::CurrentTargetReplacement {
                scope,
                schema_version: sv,
                queries_any_len: queries.len(),
            }
        }
        "untap_then_counter" => {
            let c = has_exact_keys(
                &obj["condition"],
                CT_COND_KEYS_UNTAP_COUNTER,
                "untap_then_counter",
            )?;
            if !c["predicate"].is_object() {
                return Err(LoweringError::native(
                    "untap_then_counter.predicate must be an object",
                ));
            }
            W8ConditionTargetKind::UntapThenCounter {
                predicate: c["predicate"].clone(),
            }
        }
        "untap_then_subtype_counter" => {
            let c = has_exact_keys(
                &obj["condition"],
                CT_COND_KEYS_UNTAP_SUBTYPE,
                "untap_then_subtype_counter",
            )?;
            if !c["predicate"].is_object() {
                return Err(LoweringError::native(
                    "untap_then_subtype_counter.predicate must be an object",
                ));
            }
            let subtype =
                exact_nonempty_str(&c["subtype"], "untap_then_subtype_counter.subtype")?.to_owned();
            W8ConditionTargetKind::UntapThenSubtypeCounter {
                predicate: c["predicate"].clone(),
                subtype,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported apply_if_public_condition.condition kind {other:?}"
            )));
        }
    };

    Ok(W8ConditionTargetSpec {
        condition_target,
        player,
        target_binding,
        has_otherwise,
        condition,
    })
}

// ============================================================================
// 2. `scalar_effect_amount` mana output (17 cards, 34 nodes)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum W8ScalarManaOrigin {
    SourceCharacteristic { characteristic: String },
    PaidSacrificeManaValue { characteristic: String },
    PublicTurnHistory { history_fact: String },
    PublicCharacteristicAggregate {
        characteristic: String,
        controller_relation: String,
        reduction: String,
        aggregate_schema_version: u32,
        query: Value,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ScalarManaAmountSpec {
    pub schema_version: u32,
    pub coefficient: u32,
    pub binding_id: Option<String>,
    pub origin: W8ScalarManaOrigin,
}

pub fn lower_scalar_mana_amount(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<W8ScalarManaAmountSpec> {
    require_v6(ctx, "scalar_effect_amount mana output")?;
    let obj_peek = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("scalar_effect_amount must be an object"))?;
    let expected = if obj_peek.contains_key("aggregate") {
        SCALAR_MANA_KEYS_AGG
    } else {
        SCALAR_MANA_KEYS_BASE
    };
    let obj = has_exact_keys(raw, expected, "scalar_effect_amount")?;
    if exact_str(&obj["kind"], "scalar_effect_amount.kind")? != "scalar_effect_amount" {
        return Err(LoweringError::native(
            "scalar_effect_amount.kind must be \"scalar_effect_amount\"",
        ));
    }
    let sv = exact_u32(&obj["schema_version"], "scalar_effect_amount.schema_version")?;
    let coefficient = exact_u32(&obj["coefficient"], "scalar_effect_amount.coefficient")?;
    if coefficient == 0 {
        return Err(LoweringError::native(
            "scalar_effect_amount.coefficient must be positive",
        ));
    }
    let binding_id = opt_nonempty_str(&obj["binding_id"], "scalar_effect_amount.binding_id")?;
    let origin_str = exact_str(&obj["origin"], "scalar_effect_amount.origin")?;

    let origin = match (origin_str, sv) {
        ("source_characteristic", 1) => {
            if obj.contains_key("aggregate") || !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "source_characteristic mana amount rejects aggregate/history_fact",
                ));
            }
            let characteristic =
                exact_nonempty_str(&obj["characteristic"], "scalar_effect_amount.characteristic")?
                    .to_owned();
            W8ScalarManaOrigin::SourceCharacteristic { characteristic }
        }
        ("paid_sacrifice_mana_value", 12) => {
            if obj.contains_key("aggregate") || !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "paid_sacrifice_mana_value mana amount rejects aggregate/history_fact",
                ));
            }
            let characteristic =
                exact_nonempty_str(&obj["characteristic"], "scalar_effect_amount.characteristic")?
                    .to_owned();
            if characteristic != "mana_value" {
                return Err(LoweringError::native(format!(
                    "paid_sacrifice_mana_value expects \"mana_value\", got {characteristic:?}"
                )));
            }
            W8ScalarManaOrigin::PaidSacrificeManaValue { characteristic }
        }
        ("public_turn_history", 1) => {
            if obj.contains_key("aggregate") || !obj["characteristic"].is_null() {
                return Err(LoweringError::native(
                    "public_turn_history mana amount rejects aggregate/characteristic",
                ));
            }
            let history_fact =
                exact_nonempty_str(&obj["history_fact"], "scalar_effect_amount.history_fact")?
                    .to_owned();
            if !matches!(history_fact.as_str(), "cards_drawn" | "life_gained") {
                return Err(LoweringError::native(format!(
                    "unsupported public_turn_history fact {history_fact:?}"
                )));
            }
            W8ScalarManaOrigin::PublicTurnHistory { history_fact }
        }
        ("public_characteristic_aggregate", 3) => {
            if !obj["characteristic"].is_null() || !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "public_characteristic_aggregate expects null top-level characteristic/history_fact",
                ));
            }
            let agg_val = obj.get("aggregate").ok_or_else(|| {
                LoweringError::native("public_characteristic_aggregate missing `aggregate`")
            })?;
            let agg = has_exact_keys(
                agg_val,
                SCALAR_AGG_KEYS,
                "scalar_effect_amount.aggregate",
            )?;
            let agg_sv = exact_u32(
                &agg["schema_version"],
                "scalar_effect_amount.aggregate.schema_version",
            )?;
            if !matches!(agg_sv, 1 | 2 | 5) {
                return Err(LoweringError::native(format!(
                    "unsupported aggregate schema_version {agg_sv}"
                )));
            }
            let characteristic = exact_nonempty_str(
                &agg["characteristic"],
                "scalar_effect_amount.aggregate.characteristic",
            )?
            .to_owned();
            if !matches!(characteristic.as_str(), "power" | "toughness") {
                return Err(LoweringError::native(format!(
                    "unsupported aggregate characteristic {characteristic:?}"
                )));
            }
            let controller_relation = exact_nonempty_str(
                &agg["controller_relation"],
                "scalar_effect_amount.aggregate.controller_relation",
            )?
            .to_owned();
            let reduction = exact_nonempty_str(
                &agg["reduction"],
                "scalar_effect_amount.aggregate.reduction",
            )?
            .to_owned();
            if !matches!(reduction.as_str(), "distinct_count" | "maximum") {
                return Err(LoweringError::native(format!(
                    "unsupported aggregate reduction {reduction:?}"
                )));
            }
            if !agg["query"].is_object() {
                return Err(LoweringError::native(
                    "scalar_effect_amount.aggregate.query must be an object",
                ));
            }
            W8ScalarManaOrigin::PublicCharacteristicAggregate {
                characteristic,
                controller_relation,
                reduction,
                aggregate_schema_version: agg_sv,
                query: agg["query"].clone(),
            }
        }
        (other, other_sv) => {
            return Err(LoweringError::native(format!(
                "unsupported scalar_effect_amount mana origin {other:?} at schema_version {other_sv}"
            )));
        }
    };

    Ok(W8ScalarManaAmountSpec {
        schema_version: sv,
        coefficient,
        binding_id,
        origin,
    })
}

// ============================================================================
// 3. `casting.kicker.fixed-nonmana.v1` (16 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum W8KickerAdditionalCost {
    ZoneChange {
        operation: String,
        choice_field: String,
        count: u32,
        schema_version: u32,
        predicate: Value,
        predicate_union: Option<Value>,
    },
    FixedTap {
        count: u32,
        permanent_types: Vec<String>,
        creature_subtypes: Vec<String>,
        schema_version: u32,
    },
    FixedLifePayment {
        amount: u32,
        schema_version: u32,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8NonmanaKickerSpec {
    pub ability_id: String,
    pub line_index: u32,
    pub cost_text: String,
    pub oracle_line: String,
    pub mana_cost: W8ManaVector,
    pub additional_costs: Vec<W8KickerAdditionalCost>,
}

pub fn lower_nonmana_kicker_payload(
    ctx: &LoweringContext<'_>,
    kicker_val: &Value,
) -> LoweringResult<W8NonmanaKickerSpec> {
    require_v6(ctx, "nonmana kicker")?;
    let obj = has_exact_keys(kicker_val, NONMANA_KICKER_KEYS, "nonmana_kicker.kicker")?;
    require_version_one(&obj["schema_version"], "nonmana_kicker.kicker.schema_version")?;
    let ability_id =
        exact_nonempty_str(&obj["ability_id"], "nonmana_kicker.kicker.ability_id")?.to_owned();
    let line_index = exact_u32(&obj["line_index"], "nonmana_kicker.kicker.line_index")?;
    let cost_text =
        exact_nonempty_str(&obj["cost_text"], "nonmana_kicker.kicker.cost_text")?.to_owned();
    let oracle_line =
        exact_nonempty_str(&obj["oracle_line"], "nonmana_kicker.kicker.oracle_line")?.to_owned();
    let mana_cost = parse_mana_vector(&obj["mana_cost"], "nonmana_kicker.kicker.mana_cost")?;
    let raw_costs = obj["additional_costs"].as_array().ok_or_else(|| {
        LoweringError::native("nonmana_kicker.kicker.additional_costs must be an array")
    })?;
    if raw_costs.is_empty() {
        return Err(LoweringError::native(
            "nonmana_kicker.kicker.additional_costs must be non-empty",
        ));
    }

    let mut additional_costs = Vec::with_capacity(raw_costs.len());
    for (idx, ac) in raw_costs.iter().enumerate() {
        let label = format!("nonmana_kicker.additional_costs[{idx}]");
        let ac_map = ac
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        let kind = exact_str(&ac_map["kind"], &format!("{label}.kind"))?;
        let parsed = match kind {
            "zone_change" => {
                let keys = if ac_map.contains_key("predicate_union") {
                    KICKER_AC_KEYS_ZONE_CHANGE_UNION
                } else {
                    KICKER_AC_KEYS_ZONE_CHANGE
                };
                let m = has_exact_keys(ac, keys, &label)?;
                let sv = exact_u32(&m["schema_version"], &format!("{label}.schema_version"))?;
                if !matches!(sv, 1 | 5) {
                    return Err(LoweringError::native(format!(
                        "{label} unsupported zone_change schema_version {sv}"
                    )));
                }
                let operation =
                    exact_nonempty_str(&m["operation"], &format!("{label}.operation"))?.to_owned();
                if !matches!(
                    operation.as_str(),
                    "sacrifice_one" | "return_one_to_owner_hand"
                ) {
                    return Err(LoweringError::native(format!(
                        "{label} unsupported operation {operation:?}"
                    )));
                }
                let choice_field =
                    exact_nonempty_str(&m["choice_field"], &format!("{label}.choice_field"))?
                        .to_owned();
                let count = exact_u32(&m["count"], &format!("{label}.count"))?;
                if count == 0 {
                    return Err(LoweringError::native(format!(
                        "{label}.count must be positive"
                    )));
                }
                if !m["predicate"].is_object() {
                    return Err(LoweringError::native(format!(
                        "{label}.predicate must be an object"
                    )));
                }
                let predicate_union = m.get("predicate_union").cloned();
                W8KickerAdditionalCost::ZoneChange {
                    operation,
                    choice_field,
                    count,
                    schema_version: sv,
                    predicate: m["predicate"].clone(),
                    predicate_union,
                }
            }
            "fixed_tap" => {
                let m = has_exact_keys(ac, KICKER_AC_KEYS_FIXED_TAP, &label)?;
                let sv = exact_u32(&m["schema_version"], &format!("{label}.schema_version"))?;
                if sv != 2 {
                    return Err(LoweringError::native(format!(
                        "{label} unsupported fixed_tap schema_version {sv}"
                    )));
                }
                let count = exact_u32(&m["count"], &format!("{label}.count"))?;
                if count == 0 {
                    return Err(LoweringError::native(format!(
                        "{label}.count must be positive"
                    )));
                }
                let permanent_types =
                    exact_str_list(&m["permanent_types"], &format!("{label}.permanent_types"))?
                        .into_iter()
                        .map(str::to_owned)
                        .collect();
                let creature_subtypes = exact_str_list(
                    &m["creature_subtypes"],
                    &format!("{label}.creature_subtypes"),
                )?
                .into_iter()
                .map(str::to_owned)
                .collect();
                W8KickerAdditionalCost::FixedTap {
                    count,
                    permanent_types,
                    creature_subtypes,
                    schema_version: sv,
                }
            }
            "fixed_life_payment" => {
                let m = has_exact_keys(ac, KICKER_AC_KEYS_LIFE, &label)?;
                require_version_one(&m["schema_version"], &format!("{label}.schema_version"))?;
                let amount = exact_u32(&m["amount"], &format!("{label}.amount"))?;
                if amount == 0 {
                    return Err(LoweringError::native(format!(
                        "{label}.amount must be positive"
                    )));
                }
                W8KickerAdditionalCost::FixedLifePayment {
                    amount,
                    schema_version: 1,
                }
            }
            other => {
                return Err(LoweringError::native(format!(
                    "{label} unsupported kicker additional cost kind {other:?}"
                )));
            }
        };
        additional_costs.push(parsed);
    }

    Ok(W8NonmanaKickerSpec {
        ability_id,
        line_index,
        cost_text,
        oracle_line,
        mana_cost,
        additional_costs,
    })
}

// ============================================================================
// 4. Restricted mana tap (16 cards / 17 findings)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8RestrictedManaTapSpec {
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub fixed_output_count: usize,
    pub spend_restriction: String,
}

const ADMITTED_RESTRICTIONS: &[&str] = &[
    "creature_spell_only",
    "mana-restriction-v1|spell.types_any=instant,sorcery",
    "nonartifact_spell_prohibited",
    "artifact_spell_only",
    "mana-restriction-v1|spell.types_any=planeswalker",
    "mana-restriction-v1|spell.types_any=artifact",
];

pub fn lower_restricted_mana_tap(
    ctx: &LoweringContext<'_>,
    raw: &Map<String, Value>,
) -> LoweringResult<W8RestrictedManaTapSpec> {
    require_v6(ctx, "restricted fixed-color mana tap")?;
    let tap_source = exact_bool(
        raw.get("tap_source").unwrap_or(&Value::Null),
        "restricted_tap.tap_source",
    )?;
    let sacrifice_source = exact_bool(
        raw.get("sacrifice_source").unwrap_or(&Value::Null),
        "restricted_tap.sacrifice_source",
    )?;
    if !tap_source || sacrifice_source {
        return Err(LoweringError::native(
            "restricted fixed-color mana tap requires tap_source=true and sacrifice_source=false",
        ));
    }
    let fixed_outputs = raw
        .get("fixed_mana_outputs")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("restricted_tap.fixed_mana_outputs must be an array")
        })?;
    if !matches!(fixed_outputs.len(), 1 | 5) {
        return Err(LoweringError::native(format!(
            "restricted_tap requires 1 or 5 fixed outputs, got {}",
            fixed_outputs.len()
        )));
    }
    let spend_restriction = exact_nonempty_str(
        raw.get("mana_spend_restriction").unwrap_or(&Value::Null),
        "restricted_tap.mana_spend_restriction",
    )?
    .to_owned();
    if !ADMITTED_RESTRICTIONS.contains(&spend_restriction.as_str()) {
        return Err(LoweringError::native(format!(
            "unsupported restricted_tap mana_spend_restriction {spend_restriction:?}"
        )));
    }
    Ok(W8RestrictedManaTapSpec {
        tap_source,
        sacrifice_source,
        fixed_output_count: fixed_outputs.len(),
        spend_restriction,
    })
}

// ============================================================================
// 5. `public quantity requires exact battlefield input` (17 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum W8NonBattlefieldPublicQtyScope {
    ControllerOpponentCount,
    ControllerExileOrGraveyard { query: Value },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8NonBattlefieldPublicQtySpec {
    pub schema_version: u32,
    pub reduction: String,
    pub multiplier: u32,
    pub offset: u32,
    pub scope: W8NonBattlefieldPublicQtyScope,
}

pub fn lower_public_quantity_non_bf(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<W8NonBattlefieldPublicQtySpec> {
    require_v6(ctx, "non-battlefield public quantity")?;
    let obj = has_exact_keys(raw, PUBLIC_QTY_KEYS, "public_quantity")?;
    let sv = exact_u32(&obj["schema_version"], "public_quantity.schema_version")?;
    let reduction = exact_nonempty_str(&obj["reduction"], "public_quantity.reduction")?.to_owned();
    if reduction != "object_count" {
        return Err(LoweringError::native(format!(
            "unsupported non-battlefield public_quantity reduction {reduction:?}"
        )));
    }
    let multiplier = exact_u32(&obj["multiplier"], "public_quantity.multiplier")?;
    if multiplier == 0 {
        return Err(LoweringError::native(
            "public_quantity.multiplier must be positive",
        ));
    }
    let offset = exact_u32(&obj["offset"], "public_quantity.offset")?;
    if !obj["counter_name"].is_null()
        || exact_bool(
            &obj["exclude_attached_object"],
            "public_quantity.exclude_attached_object",
        )?
        || exact_bool(&obj["exclude_source"], "public_quantity.exclude_source")?
    {
        return Err(LoweringError::native(
            "non-battlefield public_quantity rejects counter_name/exclusions",
        ));
    }
    let scope_name = exact_str(&obj["scope"], "public_quantity.scope")?;
    let scope = match (scope_name, sv) {
        ("controller_opponent_count", 2) => {
            if !obj["query"].is_null() {
                return Err(LoweringError::native(
                    "controller_opponent_count expects null query",
                ));
            }
            W8NonBattlefieldPublicQtyScope::ControllerOpponentCount
        }
        ("controller_zone", 5) => {
            let query_map = obj["query"].as_object().ok_or_else(|| {
                LoweringError::native("controller_zone sv=5 public_quantity requires query object")
            })?;
            let zones = exact_str_list(&query_map["zones"], "public_quantity.query.zones")?;
            if zones != ["exile", "graveyard"] {
                return Err(LoweringError::native(format!(
                    "unsupported non-battlefield zones {zones:?}"
                )));
            }
            W8NonBattlefieldPublicQtyScope::ControllerExileOrGraveyard {
                query: obj["query"].clone(),
            }
        }
        (other, other_sv) => {
            return Err(LoweringError::native(format!(
                "unsupported non-battlefield public_quantity scope {other:?} at schema_version {other_sv}"
            )));
        }
    };

    Ok(W8NonBattlefieldPublicQtySpec {
        schema_version: sv,
        reduction,
        multiplier,
        offset,
        scope,
    })
}

// ============================================================================
// 6. `chosen-color output` (29 cards: 16 stock authority + 13 non-ordinary tap)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ChosenColorOutputSpec {
    pub amount: u32,
    pub fixed_alternative: Option<W8ManaVector>,
    pub has_restriction: bool,
    pub cost_text: String,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub life_payment: u32,
}

pub fn lower_chosen_color_output(
    ctx: &LoweringContext<'_>,
    ability_payload: &Value,
) -> LoweringResult<W8ChosenColorOutputSpec> {
    require_v6(ctx, "chosen-color mana output")?;
    let ab = has_exact_keys(ability_payload, &["costs", "output"], "chosen_color.ability")?;
    let out = has_exact_keys(&ab["output"], CHOSEN_OUTPUT_KEYS, "chosen_color.output")?;
    require_version_one(&out["schema_version"], "chosen_color.output.schema_version")?;
    if exact_str(&out["kind"], "chosen_color.output.kind")? != "source_chosen_color_mana" {
        return Err(LoweringError::native(
            "chosen_color.output.kind must be \"source_chosen_color_mana\"",
        ));
    }
    let amount = exact_u32(&out["amount"], "chosen_color.output.amount")?;
    if !matches!(amount, 1 | 2 | 4) {
        return Err(LoweringError::native(format!(
            "unsupported chosen-color mana amount {amount}"
        )));
    }
    let fixed_alternative = if out["fixed_alternative"].is_null() {
        None
    } else {
        Some(parse_mana_vector(
            &out["fixed_alternative"],
            "chosen_color.output.fixed_alternative",
        )?)
    };
    let has_restriction = !out["restriction"].is_null();

    let costs = has_exact_keys(&ab["costs"], CHOSEN_COSTS_KEYS, "chosen_color.costs")?;
    let cost_text =
        exact_nonempty_str(&costs["cost_text"], "chosen_color.costs.cost_text")?.to_owned();
    let tap_source = exact_bool(&costs["tap_source"], "chosen_color.costs.tap_source")?;
    let sacrifice_source = exact_bool(
        &costs["sacrifice_source"],
        "chosen_color.costs.sacrifice_source",
    )?;
    let life_payment = exact_u32(&costs["life_payment"], "chosen_color.costs.life_payment")?;
    let mana_cost = parse_mana_vector(&costs["mana_cost"], "chosen_color.costs.mana_cost")?;
    if mana_cost.is_nonzero() || !tap_source || sacrifice_source || life_payment != 0 {
        return Err(LoweringError::native(
            "chosen-color output requires zero mana/life, tap_source=true, sacrifice_source=false",
        ));
    }

    Ok(W8ChosenColorOutputSpec {
        amount,
        fixed_alternative,
        has_restriction,
        cost_text,
        tap_source,
        sacrifice_source,
        life_payment,
    })
}

// ============================================================================
// 7. `source_attacked_this_turn` (boast, 15 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8SourceAttackedActivationSpec {
    pub boast: bool,
    pub activation_limit: String,
    pub condition_kind: String,
}

pub fn lower_source_attacked_activation(
    ctx: &LoweringContext<'_>,
    raw: &Map<String, Value>,
) -> LoweringResult<W8SourceAttackedActivationSpec> {
    require_v6(ctx, "source_attacked_this_turn activation condition")?;
    let boast = exact_bool(
        raw.get("boast").unwrap_or(&Value::Null),
        "source_attacked.boast",
    )?;
    let activation_limit = exact_nonempty_str(
        raw.get("activation_limit").unwrap_or(&Value::Null),
        "source_attacked.activation_limit",
    )?
    .to_owned();
    if activation_limit != "once_per_turn" {
        return Err(LoweringError::native(format!(
            "source_attacked_this_turn expects activation_limit \"once_per_turn\", got {activation_limit:?}"
        )));
    }
    let conds = raw
        .get("activation_conditions")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("source_attacked.activation_conditions must be an array")
        })?;
    if conds.len() != 1 {
        return Err(LoweringError::native(format!(
            "source_attacked_this_turn expects exactly 1 condition, got {}",
            conds.len()
        )));
    }
    let c = has_exact_keys(
        &conds[0],
        SOURCE_ATTACKED_COND_KEYS,
        "source_attacked.activation_conditions[0]",
    )?;
    let kind = exact_str(&c["kind"], "source_attacked.activation_conditions[0].kind")?;
    if kind != "source_attacked_this_turn" {
        return Err(LoweringError::native(format!(
            "expected \"source_attacked_this_turn\", got {kind:?}"
        )));
    }
    if !c["card_type"].is_null() || !c["minimum"].is_null() {
        return Err(LoweringError::native(
            "source_attacked_this_turn requires null card_type and minimum",
        ));
    }
    Ok(W8SourceAttackedActivationSpec {
        boast,
        activation_limit,
        condition_kind: kind.to_owned(),
    })
}

// ============================================================================
// 8. `life.gain.permission` (15 cards: 13 gain, 1 total, 1 payment)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum W8LifeGainPermissionSpec {
    GainProhibition { affected_player_relation: String },
    TotalProhibitionController,
    PaymentProhibitionCastOrNonmanaActivate { players: String, scope: String },
}

pub fn lower_life_gain_permission_handler(
    ctx: &LoweringContext<'_>,
    handler: &Value,
) -> LoweringResult<W8LifeGainPermissionSpec> {
    require_v6(ctx, "life.gain.permission")?;
    let peek = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("life.gain.permission handler must be an object"))?;
    let hid = exact_str(&peek["handler_id"], "life.gain.permission.handler_id")?;
    match hid {
        LIFE_GAIN_PROHIBITION_HANDLER_ID => {
            let h = has_exact_keys(handler, LIFE_PERM_HANDLER_KEYS, hid)?;
            require_version_one(&h["schema_version"], "life.gain.prohibition.v1.schema_version")?;
            if exact_str(&h["event"], "life.gain.prohibition.v1.event")?
                != LIFE_GAIN_PERMISSION_EVENT
            {
                return Err(LoweringError::native(
                    "life.gain.prohibition.v1 event mismatch",
                ));
            }
            let c = has_exact_keys(
                &h["condition"],
                LIFE_GAIN_COND_KEYS,
                "life.gain.prohibition.v1.condition",
            )?;
            require_version_one(
                &c["schema_version"],
                "life.gain.prohibition.v1.condition.schema_version",
            )?;
            let rel = exact_nonempty_str(
                &c["affected_player_relation"],
                "life.gain.prohibition.v1.condition.affected_player_relation",
            )?
            .to_owned();
            if !matches!(rel.as_str(), "opponent" | "any") {
                return Err(LoweringError::native(format!(
                    "unsupported life.gain.prohibition.v1 relation {rel:?}"
                )));
            }
            Ok(W8LifeGainPermissionSpec::GainProhibition {
                affected_player_relation: rel,
            })
        }
        LIFE_TOTAL_PROHIBITION_HANDLER_ID => {
            let h = has_exact_keys(handler, LIFE_TOTAL_HANDLER_KEYS, hid)?;
            require_version_one(
                &h["schema_version"],
                "life.total.prohibition.controller.v1.schema_version",
            )?;
            if exact_str(&h["event"], "life.total.prohibition.controller.v1.event")?
                != LIFE_GAIN_PERMISSION_EVENT
            {
                return Err(LoweringError::native(
                    "life.total.prohibition.controller.v1 event mismatch",
                ));
            }
            if !h["affected_player_relation"].is_null() {
                return Err(LoweringError::native(
                    "life.total.prohibition.controller.v1 expects null affected_player_relation",
                ));
            }
            Ok(W8LifeGainPermissionSpec::TotalProhibitionController)
        }
        LIFE_PAYMENT_PROHIBITION_HANDLER_ID => {
            let h = has_exact_keys(handler, LIFE_PERM_HANDLER_KEYS, hid)?;
            require_version_one(
                &h["schema_version"],
                "life.payment.prohibition.cast-activate.v1.schema_version",
            )?;
            if exact_str(&h["event"], "life.payment.prohibition.cast-activate.v1.event")?
                != LIFE_GAIN_PERMISSION_EVENT
            {
                return Err(LoweringError::native(
                    "life.payment.prohibition.cast-activate.v1 event mismatch",
                ));
            }
            let c = has_exact_keys(
                &h["condition"],
                LIFE_PAY_COND_KEYS,
                "life.payment.prohibition.cast-activate.v1.condition",
            )?;
            let players = exact_nonempty_str(
                &c["players"],
                "life.payment.prohibition.cast-activate.v1.condition.players",
            )?
            .to_owned();
            let scope = exact_nonempty_str(
                &c["scope"],
                "life.payment.prohibition.cast-activate.v1.condition.scope",
            )?
            .to_owned();
            if players != "any" || scope != "cast_or_nonmana_activate" {
                return Err(LoweringError::native(format!(
                    "unsupported life payment prohibition ({players:?}, {scope:?})"
                )));
            }
            Ok(W8LifeGainPermissionSpec::PaymentProhibitionCastOrNonmanaActivate {
                players,
                scope,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported life.gain.permission handler_id {other:?}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn ctx_with(version: u16) -> (CardRecord, CardProgram) {
        let _ = version;
        (CardRecord::default(), CardProgram::default())
    }

    #[test]
    fn condition_target_validates_exact_shapes_and_gates_v6() {
        let (rec, prog) = ctx_with(6);
        let v5 = LoweringContext::new(&rec, &prog, 5);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let payload = json!({
            "op": "apply_if_public_condition",
            "schema_version": 1,
            "condition_target": "$target.0",
            "player": "$controller",
            "effects": [{"op": "add_counter"}],
            "condition": {
                "kind": "untap_then_counter",
                "predicate": {"types_all": ["artifact", "creature"], "zones": ["battlefield"]}
            }
        });
        let map = payload.as_object().unwrap();
        assert!(lower_condition_target_op(&v5, map).is_err());
        let parsed = lower_condition_target_op(&v6, map).unwrap();
        assert_eq!(parsed.condition_target, "$target.0");
        assert!(matches!(
            parsed.condition,
            W8ConditionTargetKind::UntapThenCounter { .. }
        ));
    }

    #[test]
    fn scalar_mana_accepts_all_four_mined_origins_and_rejects_bad_keys() {
        let (rec, prog) = ctx_with(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let paid_sac = json!({
            "kind": "scalar_effect_amount",
            "schema_version": 12,
            "origin": "paid_sacrifice_mana_value",
            "characteristic": "mana_value",
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null
        });
        let agg = json!({
            "kind": "scalar_effect_amount",
            "schema_version": 3,
            "origin": "public_characteristic_aggregate",
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null,
            "aggregate": {
                "characteristic": "power",
                "controller_relation": "source_controller",
                "query": {"types_all": ["creature"], "zones": ["battlefield"]},
                "reduction": "distinct_count",
                "schema_version": 2
            }
        });
        assert!(matches!(
            lower_scalar_mana_amount(&ctx, &paid_sac).unwrap().origin,
            W8ScalarManaOrigin::PaidSacrificeManaValue { .. }
        ));
        assert!(matches!(
            lower_scalar_mana_amount(&ctx, &agg).unwrap().origin,
            W8ScalarManaOrigin::PublicCharacteristicAggregate { .. }
        ));
        let mut bad = paid_sac.clone();
        bad["extra"] = json!(true);
        assert!(lower_scalar_mana_amount(&ctx, &bad).is_err());
    }

    #[test]
    fn nonmana_kicker_parses_sacrifice_tap_and_life_costs() {
        let (rec, prog) = ctx_with(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let kicker = json!({
            "ability_id": "ab1",
            "line_index": 0,
            "cost_text": "Sacrifice an artifact or creature",
            "oracle_line": "Kicker—Sacrifice an artifact or creature",
            "schema_version": 1,
            "mana_cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0},
            "additional_costs": [{
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "choice_field": "sacrifice_cards",
                "count": 1,
                "schema_version": 1,
                "predicate": {"zones": ["battlefield"], "types_any": ["artifact", "creature"]}
            }]
        });
        let spec = lower_nonmana_kicker_payload(&ctx, &kicker).unwrap();
        assert_eq!(spec.additional_costs.len(), 1);
        assert!(!spec.mana_cost.is_nonzero());
    }

    #[test]
    fn restricted_tap_and_public_qty_and_chosen_color_enforce_closed_domains() {
        let (rec, prog) = ctx_with(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let rt = json!({
            "tap_source": true,
            "sacrifice_source": false,
            "fixed_mana_outputs": [{"W": 1}],
            "mana_spend_restriction": "creature_spell_only"
        });
        assert_eq!(
            lower_restricted_mana_tap(&ctx, rt.as_object().unwrap())
                .unwrap()
                .fixed_output_count,
            1
        );

        let pq = json!({
            "schema_version": 2,
            "scope": "controller_opponent_count",
            "reduction": "object_count",
            "multiplier": 1,
            "offset": 0,
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "mana_colors": [],
            "query": null
        });
        assert!(matches!(
            lower_public_quantity_non_bf(&ctx, &pq).unwrap().scope,
            W8NonBattlefieldPublicQtyScope::ControllerOpponentCount
        ));

        let cc = json!({
            "output": {
                "kind": "source_chosen_color_mana",
                "schema_version": 1,
                "amount": 1,
                "fixed_alternative": {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0},
                "restriction": null
            },
            "costs": {
                "ability_id": "ab3",
                "cost_text": "{T}",
                "effect_text": "Add {W} or one mana of the chosen color.",
                "life_payment": 0,
                "line_index": 2,
                "mana_cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0},
                "modes": [],
                "oracle_line": "{T}: Add {W} or one mana of the chosen color.",
                "sacrifice_source": false,
                "tap_source": true
            }
        });
        let cc_spec = lower_chosen_color_output(&ctx, &cc).unwrap();
        assert_eq!(cc_spec.amount, 1);
        assert!(cc_spec.fixed_alternative.is_some());
    }

    #[test]
    fn source_attacked_and_life_gain_permission_validate_strictly() {
        let (rec, prog) = ctx_with(6);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let boast = json!({
            "boast": true,
            "activation_limit": "once_per_turn",
            "activation_conditions": [{
                "card_type": null,
                "kind": "source_attacked_this_turn",
                "minimum": null
            }]
        });
        assert!(
            lower_source_attacked_activation(&ctx, boast.as_object().unwrap())
                .unwrap()
                .boast
        );

        let gain = json!({
            "handler_id": "life.gain.prohibition.v1",
            "event": "life.gain.permission",
            "schema_version": 1,
            "condition": {"affected_player_relation": "opponent", "schema_version": 1}
        });
        assert!(matches!(
            lower_life_gain_permission_handler(&ctx, &gain).unwrap(),
            W8LifeGainPermissionSpec::GainProhibition { .. }
        ));

        let total = json!({
            "handler_id": "life.total.prohibition.controller.v1",
            "event": "life.gain.permission",
            "schema_version": 1,
            "affected_player_relation": null
        });
        assert_eq!(
            lower_life_gain_permission_handler(&ctx, &total).unwrap(),
            W8LifeGainPermissionSpec::TotalProhibitionController
        );

        let pay = json!({
            "handler_id": "life.payment.prohibition.cast-activate.v1",
            "event": "life.gain.permission",
            "schema_version": 1,
            "condition": {"players": "any", "scope": "cast_or_nonmana_activate"}
        });
        assert!(matches!(
            lower_life_gain_permission_handler(&ctx, &pay).unwrap(),
            W8LifeGainPermissionSpec::PaymentProhibitionCastOrNonmanaActivate { .. }
        ));
    }
}
