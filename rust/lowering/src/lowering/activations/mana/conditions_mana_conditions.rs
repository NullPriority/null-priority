//! W8_HOOKLIST:
//!   In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!     mod w8_mana_conditions;
//!   In `rust/rules-runtime/src/game/lowering/activations.rs`:
//!     - Inside `lower_catalog_activation` around line ~4832–4856 (currently rejects
//!       with `LoweringError::native("this activation's checked conditions or selected prices require a battlefield stack ability")`):
//!         if flags.mana_ability
//!             && !graveyard
//!             && crate::lowering::w8_mana_conditions::is_w8_mana_condition_candidate(raw)
//!         {
//!             let _spec = crate::lowering::w8_mana_conditions::lower_w8_mana_condition(raw)?;
//!             // Wire `W8ManaConditionSpec` -> `ActivationSpec` / mana-ability runtime
//!             // once `artifacts/activation.rs` adds checked-condition, counter-cost,
//!             // activation-limit, choice-cost, price-option, and post-result fields
//!             // for mana abilities (CR 605.1a / 605.3).
//!         }
//!   Downstream `artifacts/activation.rs` + runtime follow-ups:
//!     - `W8ManaSourceCounterRemovalCost` (29) -> remove N named counters from source as mana-ability cost
//!     - `W8ManaSourceCounterPlacementCost` (1) -> put named counter (`-0/-1`) on source as mana-ability cost
//!     - `W8ManaActivationLimit` (16) -> `OncePerTurn` (15) and `ExhaustOnce` (1) on mana abilities
//!     - `W8ManaCostOption` (10) -> selectable hybrid/pair mana payment options (filter lands)
//!     - `W8ManaChoiceCost` (42) -> `SacrificeOne` (22), `Tap` (17, incl. 1 v3), `DiscardOne` (3)
//!     - `W8FixedManaResult::SacrificeIfNoCounters` (6) -> depletion/mining land self-sacrifice rider
//!     - `W8ManaSpendRestrictionSpec` (4) -> artifact spell/ability, kicked spell, ability-any, spell subtypes
//!     - `life_payment` (1, *Kozilek's Translator*) and `sacrifice_source` (1, *Overeager Apprentice*)
//!
//! Wave 8F additive zero-compile submodule for the mana activations blocked with
//! `"this activation's checked conditions or selected prices require a battlefield stack ability"`.
//!
//! Mined corpus scope (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//! - 104 total findings carry that exact reason string:
//!   * 95 battlefield mana activations across 95 commander-legal cards (all with
//!     `activation.catalog.pinned.v1`, `schema_version: 1`):
//!       - `activated-mana-fixed-output-v1`: 85
//!       - `activated-mana-fixed-result-v2`: 6
//!       - `activated-mana-restricted-fixed-output-v1`: 4
//!   * 9 graveyard `activated-self-zone-move-v1` activations (out of scope for mana conditions).
//! - Field breakdown across the 95 mana activations (fields can co-occur):
//!   * `choices`: 42 (`sacrifice_one`: 22, `tap`: 17 [1 with `tap_schema_version: 3`], `discard_one`: 3)
//!   * `source_counter_removal_cost`: 29 (`charge`: 14, `depletion`: 5, `+1/+1`: 5, `-1/-1`: 2,
//!     `mining`: 1, `ice`: 1, `dream`: 1)
//!   * `activation_limit`: 16 (`once_per_turn`: 15, `exhaust_once`: 1)
//!   * `mana_cost_options`: 10 (Shadowmoor/Eventide filter lands, 2 options each)
//!   * `fixed_mana_result`: 6 (`sacrifice_if_no_counters`, sv=2; `depletion`: 5, `mining`: 1)
//!   * `mana_spend_restriction`: 4
//!   * `source_counter_placement_cost`: 1 (*Wall of Roots*, `-0/-1` on `source`)
//!   * `life_payment`: 1 (*Kozilek's Translator*, `life_payment: 1`)
//!   * `sacrifice_source`: 1 (*Overeager Apprentice*)
//!
//! Note: Earlier wave planning estimated 101 mana activations (27 source_counter,
//! 13 once_per_turn, 28 choices, 10 mana_cost_options); the authoritative counts above
//! are mined directly from `np_project_v6_wave7_final/results.jsonl`.
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::BTreeSet;

use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
};
use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;
use crate::lowering::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_keys as has_exact_keys, exact_nonempty_str, exact_str, exact_str_list, exact_u32,
    require_version_one,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::lower_public_condition;

const REMOVAL_COST_KEYS: &[&str] = &["amount", "counter_name", "schema_version"];
const PLACEMENT_COST_KEYS: &[&str] = &["counter_name", "recipient_scope", "schema_version"];
const COST_OPTION_KEYS: &[&str] = &[
    "id",
    "life_payment",
    "requirements",
    "schema_version",
    "snow_payment",
];
const MANA_PRICE_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const CHOICE_KEYS_BASE: &[&str] = &["another", "card_type", "count", "kind", "predicate", "zone"];
const CHOICE_KEYS_TAP_V3: &[&str] = &[
    "another",
    "card_type",
    "count",
    "kind",
    "predicate",
    "tap_schema_version",
    "zone",
];
const PREDICATE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const FIXED_MANA_RESULT_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];
const BASE_ACTIVATION_CONDITION_KEYS: &[&str] = &["card_type", "kind", "minimum"];
const QUERY_ACTIVATION_CONDITION_KEYS: &[&str] =
    &["card_type", "kind", "maximum", "minimum", "query"];
const FIXED_PUBLIC_STATE_CONDITION_KEYS: &[&str] = &["condition", "kind", "schema_version"];

/// 7-bucket mana requirement matching the catalog `mana` / `requirements` shape.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaPrice {
    pub(crate) w: u32,
    pub(crate) u: u32,
    pub(crate) b: u32,
    pub(crate) r: u32,
    pub(crate) g: u32,
    pub(crate) c: u32,
    pub(crate) generic: u32,
}

impl W8ManaPrice {
    pub(crate) fn total(self) -> u32 {
        self.w
            .saturating_add(self.u)
            .saturating_add(self.b)
            .saturating_add(self.r)
            .saturating_add(self.g)
            .saturating_add(self.c)
            .saturating_add(self.generic)
    }

    pub(crate) fn is_zero(self) -> bool {
        self.total() == 0
    }
}

/// Remove `amount` counters named `counter_name` from the source permanent.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaSourceCounterRemovalCost {
    pub(crate) amount: u32,
    pub(crate) counter_name: String,
}

/// Recipient scope for a counter-placement activation cost.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum W8CounterRecipientScope {
    Source,
}

/// Place one counter named `counter_name` on the source permanent (e.g. `-0/-1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaSourceCounterPlacementCost {
    pub(crate) counter_name: String,
    pub(crate) recipient_scope: W8CounterRecipientScope,
}

/// Per-turn or exhaust-once activation limit on a mana ability.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum W8ManaActivationLimit {
    OncePerTurn,
    ExhaustOnce,
}

/// One selectable mana payment option (e.g. `{U}` or `{R}` on filter lands).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaCostOption {
    pub(crate) id: String,
    pub(crate) life_payment: u32,
    pub(crate) snow_payment: u32,
    pub(crate) requirements: W8ManaPrice,
}

/// Choice-cost action kind observed on Wave 8F mana activations.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum W8ManaChoiceKind {
    SacrificeOne,
    Tap,
    DiscardOne,
}

impl W8ManaChoiceKind {
    pub(crate) fn expected_zone(self) -> &'static str {
        match self {
            Self::SacrificeOne | Self::Tap => "battlefield",
            Self::DiscardOne => "hand",
        }
    }
}

/// Exact 16-field object predicate carried inside `choices[*].predicate`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaChoicePredicate {
    pub(crate) colors_all: Vec<String>,
    pub(crate) colors_any: Vec<String>,
    pub(crate) controller: Option<String>,
    pub(crate) exclude_ref: Option<String>,
    pub(crate) excluded_types: Vec<String>,
    pub(crate) include_phased_out: bool,
    pub(crate) keywords_all: Vec<String>,
    pub(crate) known_to_actor: bool,
    pub(crate) owner: Option<String>,
    pub(crate) subtypes_all: Vec<String>,
    pub(crate) supertypes_all: Vec<String>,
    pub(crate) tapped: Option<bool>,
    pub(crate) token: Option<bool>,
    pub(crate) types_all: Vec<String>,
    pub(crate) types_any: Vec<String>,
    pub(crate) zones: Vec<String>,
}

/// One selectable cost choice (sacrifice, tap, or discard) on a mana activation.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaChoiceCost {
    pub(crate) kind: W8ManaChoiceKind,
    pub(crate) count: u32,
    pub(crate) another: bool,
    pub(crate) card_type: Option<String>,
    pub(crate) zone: String,
    pub(crate) tap_schema_version: Option<u32>,
    pub(crate) predicate: W8ManaChoicePredicate,
}

/// Post-payment fixed mana result rider (depletion / mining lands).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub(crate) enum W8FixedManaResult {
    SacrificeIfNoCounters { amount: u32, counter_name: String },
}

/// Mana spend restriction strings observed on Wave 8F mana activations.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub(crate) enum W8ManaSpendRestrictionSpec {
    ArtifactSpellOrAbility,
    KickedSpellOnly,
    AbilityAny,
    SpellSubtypesAny { subtypes: Vec<String> },
}

/// Complete typed specification of checked conditions and selected prices on a
/// Wave 8F battlefield mana activation.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct W8ManaConditionSpec {
    pub(crate) source_counter_removal_cost: Option<W8ManaSourceCounterRemovalCost>,
    pub(crate) source_counter_placement_cost: Option<W8ManaSourceCounterPlacementCost>,
    pub(crate) activation_limit: Option<W8ManaActivationLimit>,
    pub(crate) mana_cost_options: Vec<W8ManaCostOption>,
    pub(crate) choices: Vec<W8ManaChoiceCost>,
    pub(crate) fixed_mana_result: Option<W8FixedManaResult>,
    pub(crate) mana_spend_restriction: Option<W8ManaSpendRestrictionSpec>,
    pub(crate) life_payment: u32,
    pub(crate) sacrifice_source: bool,
}

impl W8ManaConditionSpec {
    pub(crate) fn has_any_condition_or_price(&self) -> bool {
        self.source_counter_removal_cost.is_some()
            || self.source_counter_placement_cost.is_some()
            || self.activation_limit.is_some()
            || !self.mana_cost_options.is_empty()
            || !self.choices.is_empty()
            || self.fixed_mana_result.is_some()
            || self.mana_spend_restriction.is_some()
            || self.life_payment > 0
            || self.sacrifice_source
    }
}

fn is_present(raw: &Map<String, Value>, key: &str) -> bool {
    match raw.get(key) {
        None | Some(Value::Null) | Some(Value::Bool(false)) => false,
        Some(Value::Array(items)) => !items.is_empty(),
        Some(Value::Object(map)) => !map.is_empty(),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Number(n)) => n.as_u64() != Some(0),
        Some(Value::Bool(true)) => true,
    }
}

/// Returns `true` when the raw catalog ability body contains at least one
/// Wave 8F mana condition or selected-price field.
pub(crate) fn is_w8_mana_condition_candidate(raw: &Map<String, Value>) -> bool {
    is_present(raw, "source_counter_removal_cost")
        || is_present(raw, "source_counter_placement_cost")
        || is_present(raw, "activation_limit")
        || is_present(raw, "mana_cost_options")
        || is_present(raw, "choices")
        || is_present(raw, "fixed_mana_result")
        || is_present(raw, "mana_spend_restriction")
        || is_present(raw, "life_payment")
        || is_present(raw, "sacrifice_source")
}

fn parse_mana_price(value: &Value, label: &str) -> LoweringResult<W8ManaPrice> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
    if !has_exact_keys(map, MANA_PRICE_KEYS) {
        return Err(LoweringError::native(format!(
            "{label} must have exact mana keys"
        )));
    }
    Ok(W8ManaPrice {
        w: exact_u32(&map["W"], &format!("{label}.W"))?,
        u: exact_u32(&map["U"], &format!("{label}.U"))?,
        b: exact_u32(&map["B"], &format!("{label}.B"))?,
        r: exact_u32(&map["R"], &format!("{label}.R"))?,
        g: exact_u32(&map["G"], &format!("{label}.G"))?,
        c: exact_u32(&map["C"], &format!("{label}.C"))?,
        generic: exact_u32(&map["GENERIC"], &format!("{label}.GENERIC"))?,
    })
}

fn parse_removal_cost(value: &Value) -> LoweringResult<W8ManaSourceCounterRemovalCost> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("source_counter_removal_cost must be an object"))?;
    if !has_exact_keys(map, REMOVAL_COST_KEYS) {
        return Err(LoweringError::native(
            "source_counter_removal_cost must have exact keys",
        ));
    }
    require_version_one(
        &map["schema_version"],
        "source_counter_removal_cost.schema_version",
    )?;
    let amount = exact_u32(&map["amount"], "source_counter_removal_cost.amount")?;
    let counter_name = exact_nonempty_str(
        &map["counter_name"],
        "source_counter_removal_cost.counter_name",
    )?
    .to_string();
    Ok(W8ManaSourceCounterRemovalCost {
        amount,
        counter_name,
    })
}

fn parse_placement_cost(value: &Value) -> LoweringResult<W8ManaSourceCounterPlacementCost> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("source_counter_placement_cost must be an object"))?;
    if !has_exact_keys(map, PLACEMENT_COST_KEYS) {
        return Err(LoweringError::native(
            "source_counter_placement_cost must have exact keys",
        ));
    }
    require_version_one(
        &map["schema_version"],
        "source_counter_placement_cost.schema_version",
    )?;
    let counter_name = exact_nonempty_str(
        &map["counter_name"],
        "source_counter_placement_cost.counter_name",
    )?
    .to_string();
    let scope_str = exact_str(
        &map["recipient_scope"],
        "source_counter_placement_cost.recipient_scope",
    )?;
    let recipient_scope = match scope_str {
        "source" => W8CounterRecipientScope::Source,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported source_counter_placement_cost recipient_scope `{other}`"
            )));
        }
    };
    Ok(W8ManaSourceCounterPlacementCost {
        counter_name,
        recipient_scope,
    })
}

fn parse_activation_limit(value: &Value) -> LoweringResult<W8ManaActivationLimit> {
    match exact_str(value, "activation_limit")? {
        "once_per_turn" => Ok(W8ManaActivationLimit::OncePerTurn),
        "exhaust_once" => Ok(W8ManaActivationLimit::ExhaustOnce),
        other => Err(LoweringError::native(format!(
            "unsupported mana activation_limit `{other}`"
        ))),
    }
}

fn parse_mana_cost_options(value: &Value) -> LoweringResult<Vec<W8ManaCostOption>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native("mana_cost_options must be an array"))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let label = format!("mana_cost_options[{idx}]");
        let map = item
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        if !has_exact_keys(map, COST_OPTION_KEYS) {
            return Err(LoweringError::native(format!(
                "{label} must have exact keys"
            )));
        }
        require_version_one(&map["schema_version"], &format!("{label}.schema_version"))?;
        let id = exact_nonempty_str(&map["id"], &format!("{label}.id"))?.to_string();
        let life_payment = exact_u32(&map["life_payment"], &format!("{label}.life_payment"))?;
        let snow_payment = exact_u32(&map["snow_payment"], &format!("{label}.snow_payment"))?;
        let requirements =
            parse_mana_price(&map["requirements"], &format!("{label}.requirements"))?;
        out.push(W8ManaCostOption {
            id,
            life_payment,
            snow_payment,
            requirements,
        });
    }
    Ok(out)
}

fn parse_optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_nonempty_str(value, label)?.to_string()))
    }
}

fn parse_optional_bool(value: &Value, label: &str) -> LoweringResult<Option<bool>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_bool(value, label)?))
    }
}

fn parse_owned_str_list(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    exact_str_list(value, label).map(|list| list.into_iter().map(str::to_string).collect())
}

fn parse_choice_predicate(value: &Value, label: &str) -> LoweringResult<W8ManaChoicePredicate> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
    if !has_exact_keys(map, PREDICATE_KEYS) {
        return Err(LoweringError::native(format!(
            "{label} must have exact 16 predicate keys"
        )));
    }
    Ok(W8ManaChoicePredicate {
        colors_all: parse_owned_str_list(&map["colors_all"], &format!("{label}.colors_all"))?,
        colors_any: parse_owned_str_list(&map["colors_any"], &format!("{label}.colors_any"))?,
        controller: parse_optional_nonempty_str(
            &map["controller"],
            &format!("{label}.controller"),
        )?,
        exclude_ref: parse_optional_nonempty_str(
            &map["exclude_ref"],
            &format!("{label}.exclude_ref"),
        )?,
        excluded_types: parse_owned_str_list(
            &map["excluded_types"],
            &format!("{label}.excluded_types"),
        )?,
        include_phased_out: exact_bool(
            &map["include_phased_out"],
            &format!("{label}.include_phased_out"),
        )?,
        keywords_all: parse_owned_str_list(&map["keywords_all"], &format!("{label}.keywords_all"))?,
        known_to_actor: exact_bool(&map["known_to_actor"], &format!("{label}.known_to_actor"))?,
        owner: parse_optional_nonempty_str(&map["owner"], &format!("{label}.owner"))?,
        subtypes_all: parse_owned_str_list(&map["subtypes_all"], &format!("{label}.subtypes_all"))?,
        supertypes_all: parse_owned_str_list(
            &map["supertypes_all"],
            &format!("{label}.supertypes_all"),
        )?,
        tapped: parse_optional_bool(&map["tapped"], &format!("{label}.tapped"))?,
        token: parse_optional_bool(&map["token"], &format!("{label}.token"))?,
        types_all: parse_owned_str_list(&map["types_all"], &format!("{label}.types_all"))?,
        types_any: parse_owned_str_list(&map["types_any"], &format!("{label}.types_any"))?,
        zones: parse_owned_str_list(&map["zones"], &format!("{label}.zones"))?,
    })
}

fn parse_choices(value: &Value) -> LoweringResult<Vec<W8ManaChoiceCost>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native("choices must be an array"))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let label = format!("choices[{idx}]");
        let map = item
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        let has_tap_v3 = has_exact_keys(map, CHOICE_KEYS_TAP_V3);
        let has_base = has_exact_keys(map, CHOICE_KEYS_BASE);
        if !has_tap_v3 && !has_base {
            return Err(LoweringError::native(format!(
                "{label} must have exact mana choice keys"
            )));
        }
        let kind = match exact_str(&map["kind"], &format!("{label}.kind"))? {
            "sacrifice_one" => W8ManaChoiceKind::SacrificeOne,
            "tap" => W8ManaChoiceKind::Tap,
            "discard_one" => W8ManaChoiceKind::DiscardOne,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported mana choice kind `{other}`"
                )));
            }
        };
        let count = exact_u32(&map["count"], &format!("{label}.count"))?;
        let another = exact_bool(&map["another"], &format!("{label}.another"))?;
        let card_type =
            parse_optional_nonempty_str(&map["card_type"], &format!("{label}.card_type"))?;
        let zone = exact_nonempty_str(&map["zone"], &format!("{label}.zone"))?.to_string();
        let tap_schema_version = if has_tap_v3 {
            Some(exact_u32(
                &map["tap_schema_version"],
                &format!("{label}.tap_schema_version"),
            )?)
        } else {
            None
        };
        let predicate = parse_choice_predicate(&map["predicate"], &format!("{label}.predicate"))?;
        out.push(W8ManaChoiceCost {
            kind,
            count,
            another,
            card_type,
            zone,
            tap_schema_version,
            predicate,
        });
    }
    Ok(out)
}

fn parse_fixed_mana_result(value: &Value) -> LoweringResult<W8FixedManaResult> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("fixed_mana_result must be an object"))?;
    if !has_exact_keys(map, FIXED_MANA_RESULT_KEYS) {
        return Err(LoweringError::native(
            "fixed_mana_result must have exact keys",
        ));
    }
    let sv = exact_u32(&map["schema_version"], "fixed_mana_result.schema_version")?;
    if sv != 2 {
        return Err(LoweringError::native(
            "fixed_mana_result requires schema_version 2",
        ));
    }
    match exact_str(&map["kind"], "fixed_mana_result.kind")? {
        "sacrifice_if_no_counters" => Ok(W8FixedManaResult::SacrificeIfNoCounters {
            amount: exact_u32(&map["amount"], "fixed_mana_result.amount")?,
            counter_name: exact_nonempty_str(
                &map["counter_name"],
                "fixed_mana_result.counter_name",
            )?
            .to_string(),
        }),
        other => Err(LoweringError::native(format!(
            "unsupported fixed_mana_result kind `{other}`"
        ))),
    }
}

fn parse_mana_spend_restriction(value: &Value) -> LoweringResult<W8ManaSpendRestrictionSpec> {
    let text = exact_nonempty_str(value, "mana_spend_restriction")?;
    match text {
        "artifact_spell_or_ability" => Ok(W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility),
        "kicked_spell_only" => Ok(W8ManaSpendRestrictionSpec::KickedSpellOnly),
        "mana-restriction-v1|ability.any=*" => Ok(W8ManaSpendRestrictionSpec::AbilityAny),
        other => {
            if let Some(raw_list) = other.strip_prefix("mana-restriction-v1|spell.subtypes_any=") {
                let subtypes: Vec<String> = raw_list
                    .split(',')
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(str::to_ascii_lowercase)
                    .collect::<BTreeSet<String>>()
                    .into_iter()
                    .collect();
                if subtypes.is_empty() {
                    return Err(LoweringError::native(
                        "mana_spend_restriction spell.subtypes_any must be non-empty",
                    ));
                }
                Ok(W8ManaSpendRestrictionSpec::SpellSubtypesAny { subtypes })
            } else {
                Err(LoweringError::native(format!(
                    "unsupported mana_spend_restriction `{other}`"
                )))
            }
        }
    }
}

/// Strictly validates a lowered [`W8ManaConditionSpec`] against all invariants
/// observed across the Wave 8F mana activation corpus.
pub(crate) fn validate_w8_mana_condition(spec: &W8ManaConditionSpec) -> LoweringResult<()> {
    if !spec.has_any_condition_or_price() {
        return Err(LoweringError::native(
            "mana condition spec contains no checked condition or selected price",
        ));
    }

    if let Some(removal) = &spec.source_counter_removal_cost {
        if removal.amount == 0 {
            return Err(LoweringError::native(
                "source_counter_removal_cost.amount must be >= 1",
            ));
        }
        if removal.counter_name.is_empty() {
            return Err(LoweringError::native(
                "source_counter_removal_cost.counter_name must be non-empty",
            ));
        }
    }

    if let Some(placement) = &spec.source_counter_placement_cost {
        if placement.counter_name.is_empty() {
            return Err(LoweringError::native(
                "source_counter_placement_cost.counter_name must be non-empty",
            ));
        }
        if placement.recipient_scope != W8CounterRecipientScope::Source {
            return Err(LoweringError::native(
                "source_counter_placement_cost recipient_scope must be source",
            ));
        }
    }

    if !spec.mana_cost_options.is_empty() {
        if spec.mana_cost_options.len() < 2 {
            return Err(LoweringError::native(
                "mana_cost_options requires at least 2 selectable options",
            ));
        }
        let mut seen_ids = BTreeSet::new();
        for opt in &spec.mana_cost_options {
            if opt.id.is_empty() || !seen_ids.insert(opt.id.as_str()) {
                return Err(LoweringError::native(
                    "mana_cost_options entries must have unique non-empty ids",
                ));
            }
            if opt.requirements.is_zero() && opt.life_payment == 0 && opt.snow_payment == 0 {
                return Err(LoweringError::native(
                    "mana_cost_options entry must require at least one payment",
                ));
            }
        }
    }

    for choice in &spec.choices {
        if choice.count == 0 {
            return Err(LoweringError::native("choice.count must be >= 1"));
        }
        let expected_zone = choice.kind.expected_zone();
        if choice.zone != expected_zone {
            return Err(LoweringError::native(format!(
                "choice zone `{}` does not match expected zone `{expected_zone}`",
                choice.zone
            )));
        }
        if !choice.predicate.zones.iter().any(|z| z == expected_zone) {
            return Err(LoweringError::native(format!(
                "choice predicate.zones must include `{expected_zone}`"
            )));
        }
        if let Some(tap_sv) = choice.tap_schema_version {
            if choice.kind != W8ManaChoiceKind::Tap || tap_sv != 3 {
                return Err(LoweringError::native(
                    "tap_schema_version is only valid on tap choices with value 3",
                ));
            }
        }
    }

    if let Some(W8FixedManaResult::SacrificeIfNoCounters {
        amount,
        counter_name,
    }) = &spec.fixed_mana_result
    {
        if *amount != 0 || counter_name.is_empty() {
            return Err(LoweringError::native(
                "sacrifice_if_no_counters requires amount == 0 and non-empty counter_name",
            ));
        }
        if let Some(removal) = &spec.source_counter_removal_cost {
            if removal.counter_name != *counter_name {
                return Err(LoweringError::native(
                    "fixed_mana_result counter_name must match source_counter_removal_cost",
                ));
            }
        } else {
            return Err(LoweringError::native(
                "sacrifice_if_no_counters requires a matching source_counter_removal_cost",
            ));
        }
    }

    if let Some(W8ManaSpendRestrictionSpec::SpellSubtypesAny { subtypes }) =
        &spec.mana_spend_restriction
    {
        let mut seen = BTreeSet::new();
        if subtypes.is_empty() {
            return Err(LoweringError::native(
                "spell_subtypes_any restriction must not be empty",
            ));
        }
        for subtype in subtypes {
            if subtype.is_empty() || !seen.insert(subtype.as_str()) {
                return Err(LoweringError::native(
                    "spell_subtypes_any restriction contains empty or duplicate subtype",
                ));
            }
        }
    }

    Ok(())
}

/// Parses and validates all Wave 8F mana condition and selected-price fields
/// from a raw `activation.catalog.pinned.v1` ability body.
pub(crate) fn lower_w8_mana_condition(raw: &Map<String, Value>) -> LoweringResult<W8ManaConditionSpec> {
    let source_counter_removal_cost = match raw.get("source_counter_removal_cost") {
        Some(v) if !v.is_null() => Some(parse_removal_cost(v)?),
        _ => None,
    };
    let source_counter_placement_cost = match raw.get("source_counter_placement_cost") {
        Some(v) if !v.is_null() => Some(parse_placement_cost(v)?),
        _ => None,
    };
    let activation_limit = match raw.get("activation_limit") {
        Some(v) if !v.is_null() => Some(parse_activation_limit(v)?),
        _ => None,
    };
    let mana_cost_options = match raw.get("mana_cost_options") {
        Some(v) if !v.is_null() => parse_mana_cost_options(v)?,
        _ => Vec::new(),
    };
    let choices = match raw.get("choices") {
        Some(v) if !v.is_null() => parse_choices(v)?,
        _ => Vec::new(),
    };
    let fixed_mana_result = match raw.get("fixed_mana_result") {
        Some(v) if !v.is_null() => Some(parse_fixed_mana_result(v)?),
        _ => None,
    };
    let mana_spend_restriction = match raw.get("mana_spend_restriction") {
        Some(v) if !v.is_null() => Some(parse_mana_spend_restriction(v)?),
        _ => None,
    };
    let life_payment = match raw.get("life_payment") {
        Some(v) if !v.is_null() => exact_u32(v, "life_payment")?,
        _ => 0,
    };
    let sacrifice_source = match raw.get("sacrifice_source") {
        Some(v) if !v.is_null() => exact_bool(v, "sacrifice_source")?,
        _ => false,
    };

    let spec = W8ManaConditionSpec {
        source_counter_removal_cost,
        source_counter_placement_cost,
        activation_limit,
        mana_cost_options,
        choices,
        fixed_mana_result,
        mana_spend_restriction,
        life_payment,
        sacrifice_source,
    };
    validate_w8_mana_condition(&spec)?;
    Ok(spec)
}

fn ensure_runtime_supported_public_condition(cond: &PublicCondition) -> LoweringResult<()> {
    match cond {
        PublicCondition::AbilityResolutionOrdinal { .. } => Err(LoweringError::native(
            "mana activation_conditions does not admit ability_resolution_ordinal (unsupported in layers/quantities.rs)",
        )),
        PublicCondition::ManaSpentAtLeast { .. }
        | PublicCondition::CastDuringOwnMainPhase
        | PublicCondition::CastFromOrigin { .. }
        | PublicCondition::PaidSacrificeCharacteristic { .. }
        | PublicCondition::DeclaredCastCost { .. } => Err(LoweringError::native(
            "mana activation_conditions does not admit cast-fact PublicCondition variants (unsupported in layers/quantities.rs)",
        )),
        PublicCondition::All { conditions } | PublicCondition::Any { conditions } => {
            for inner in conditions {
                ensure_runtime_supported_public_condition(inner)?;
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

fn parse_mana_activation_condition_entry_v6(
    entry: &Value,
    schema_version: u16,
) -> LoweringResult<PublicCondition> {
    let cond_obj = entry.as_object().ok_or_else(|| {
        LoweringError::native("mana activation_conditions[] entry must be a JSON object")
    })?;
    let has_base_keys = has_exact_keys(cond_obj, BASE_ACTIVATION_CONDITION_KEYS);
    let has_query_keys = has_exact_keys(cond_obj, QUERY_ACTIVATION_CONDITION_KEYS);
    let has_fixed_keys = has_exact_keys(cond_obj, FIXED_PUBLIC_STATE_CONDITION_KEYS);

    if has_fixed_keys
        && cond_obj.get("kind").and_then(Value::as_str) == Some("fixed_public_state")
    {
        let sv = exact_u32(
            &cond_obj["schema_version"],
            "activation_conditions[].schema_version",
        )?;
        if sv != 2 {
            return Err(LoweringError::native(
                "fixed_public_state mana activation condition requires schema_version 2",
            ));
        }
        let cond = lower_public_condition(&cond_obj["condition"], schema_version)?;
        ensure_runtime_supported_public_condition(&cond)?;
        cond.validate()
            .map_err(|err| LoweringError::native(err.detail))?;
        return Ok(cond);
    }

    if !has_base_keys && !has_query_keys {
        return Err(LoweringError::native(
            "unsupported mana activation_conditions[] key shape",
        ));
    }

    let kind = exact_str(&cond_obj["kind"], "activation_conditions[].kind")?;
    let cond = match kind {
        "controls_three_same_named_lands" => {
            return Err(LoweringError::native(
                "controls_three_same_named_lands mana activation condition is fail-closed",
            ));
        }
        "controllers_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            PublicCondition::ControllerTurn
        }
        "not_controllers_turn"
            if has_base_keys
                && cond_obj["minimum"].is_null()
                && cond_obj["card_type"].is_null() =>
        {
            PublicCondition::OtherTurn
        }
        "controls_type" if has_base_keys => {
            let minimum = exact_i32(&cond_obj["minimum"], "controls_type.minimum")?;
            let type_name = exact_str(&cond_obj["card_type"], "controls_type.card_type")?;
            let card_type = card_type_from_name(type_name).ok_or_else(|| {
                LoweringError::native(format!(
                    "controls_type mana activation condition type {type_name:?} is unsupported"
                ))
            })?;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![card_type],
                ..ObjectPredicate::default()
            };
            let quantity = QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate,
                reduction: QueryReduction::Count,
            };
            PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum,
            }
        }
        "public_query_count" if has_query_keys && cond_obj["card_type"].is_null() => {
            let minimum = exact_i32(&cond_obj["minimum"], "public_query_count.minimum")?;
            let maximum = if cond_obj["maximum"].is_null() {
                None
            } else {
                let max = exact_i32(&cond_obj["maximum"], "public_query_count.maximum")?;
                if minimum < 0 || max < minimum {
                    return Err(LoweringError::native(
                        "public_query_count bounds must satisfy 0 <= minimum <= maximum",
                    ));
                }
                Some(max)
            };
            let query_map = cond_obj["query"].as_object().ok_or_else(|| {
                LoweringError::native("public_query_count query must be a JSON object")
            })?;
            let zones = query_map
                .get("zones")
                .and_then(Value::as_array)
                .ok_or_else(|| LoweringError::native("public_query_count query missing zones"))?;
            if zones.len() != 1 {
                return Err(LoweringError::native(
                    "public_query_count requires exactly one zone",
                ));
            }
            let zone_name = exact_str(&zones[0], "public_query_count.query.zones[0]")?;
            let (domain, zone, controller) = match zone_name {
                "battlefield" => (
                    QueryDomain::Battlefield,
                    Zone::Battlefield,
                    ControllerRelation::ContextController,
                ),
                "graveyard" => (
                    QueryDomain::Graveyard {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Graveyard,
                    ControllerRelation::Any,
                ),
                "hand" => (
                    QueryDomain::Hand {
                        scope: ZoneScope::Controller,
                    },
                    Zone::Hand,
                    ControllerRelation::Any,
                ),
                other => {
                    return Err(LoweringError::native(format!(
                        "public_query_count zone {other:?} is unsupported"
                    )));
                }
            };
            let predicate = lower_object_predicate_ext(
                &cond_obj["query"],
                Some(&[zone]),
                Some(controller),
                Some(false),
                schema_version,
                true,
                false,
                false,
            )?;
            let quantity = QueryQuantity {
                domain,
                predicate,
                reduction: QueryReduction::Count,
            };
            match maximum {
                None => PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                },
                Some(max) if minimum == 0 => PublicCondition::QuantityAtMost {
                    quantity,
                    maximum: max,
                },
                Some(max) => PublicCondition::All {
                    conditions: vec![
                        PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: quantity.clone(),
                            minimum,
                        },
                        PublicCondition::QuantityAtMost {
                            quantity,
                            maximum: max,
                        },
                    ],
                },
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported mana activation_conditions[] kind {other:?}"
            )));
        }
    };

    ensure_runtime_supported_public_condition(&cond)?;
    cond.validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(cond)
}

/// Standalone schema-v6-gated parser for AST-backed mana `activation_conditions`.
///
/// Covers the 5 corpus shapes:
/// - `public_query_count` (`battlefield`, `graveyard`, `hand`; min / max / range)
/// - `fixed_public_state` (schema_version 2)
/// - `controls_type`
/// - `controllers_turn`
/// - `not_controllers_turn`
///
/// Leaves `controls_three_same_named_lands` fail-closed and rejects any
/// `PublicCondition` variant that returns `Err(unsupported)` in
/// `rules-runtime`'s `layers/quantities.rs`.
pub(crate) fn parse_mana_activation_conditions_v6(
    raw_conditions: &[Value],
    schema_version: u16,
) -> LoweringResult<Option<PublicCondition>> {
    if raw_conditions.is_empty() {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "mana activation_conditions requires schema-v6",
        ));
    }
    let mut lowered = Vec::with_capacity(raw_conditions.len());
    for entry in raw_conditions {
        lowered.push(parse_mana_activation_condition_entry_v6(
            entry,
            schema_version,
        )?);
    }
    let combined = if lowered.len() == 1 {
        lowered.remove(0)
    } else {
        PublicCondition::All {
            conditions: lowered,
        }
    };
    ensure_runtime_supported_public_condition(&combined)?;
    combined
        .validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(Some(combined))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().cloned().expect("expected JSON object")
    }

    fn base_predicate(zones: Value) -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": "$actor",
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": zones
        })
    }

    #[test]
    fn lowers_source_counter_removal_and_depletion_result() {
        let raw = as_map(json!({
            "source_counter_removal_cost": {
                "amount": 1,
                "counter_name": "depletion",
                "schema_version": 1
            },
            "fixed_mana_result": {
                "amount": 0,
                "counter_name": "depletion",
                "kind": "sacrifice_if_no_counters",
                "schema_version": 2
            }
        }));
        assert!(is_w8_mana_condition_candidate(&raw));
        let spec = lower_w8_mana_condition(&raw).expect("depletion spec should lower");
        assert_eq!(
            spec.source_counter_removal_cost,
            Some(W8ManaSourceCounterRemovalCost {
                amount: 1,
                counter_name: "depletion".to_string(),
            })
        );
        assert_eq!(
            spec.fixed_mana_result,
            Some(W8FixedManaResult::SacrificeIfNoCounters {
                amount: 0,
                counter_name: "depletion".to_string(),
            })
        );

        let bad = as_map(json!({
            "source_counter_removal_cost": {
                "amount": 0,
                "counter_name": "charge",
                "schema_version": 1
            }
        }));
        assert!(lower_w8_mana_condition(&bad).is_err());
    }

    #[test]
    fn lowers_source_counter_placement_wall_of_roots() {
        let raw = as_map(json!({
            "activation_limit": "once_per_turn",
            "source_counter_placement_cost": {
                "counter_name": "-0/-1",
                "recipient_scope": "source",
                "schema_version": 1
            }
        }));
        let spec = lower_w8_mana_condition(&raw).expect("placement cost should lower");
        assert_eq!(
            spec.activation_limit,
            Some(W8ManaActivationLimit::OncePerTurn)
        );
        assert_eq!(
            spec.source_counter_placement_cost,
            Some(W8ManaSourceCounterPlacementCost {
                counter_name: "-0/-1".to_string(),
                recipient_scope: W8CounterRecipientScope::Source,
            })
        );

        let bad = as_map(json!({
            "source_counter_placement_cost": {
                "counter_name": "-0/-1",
                "recipient_scope": "other",
                "schema_version": 1
            }
        }));
        assert!(lower_w8_mana_condition(&bad).is_err());
    }

    #[test]
    fn lowers_mana_activation_limits_and_life_payment() {
        let exhaust = as_map(json!({ "activation_limit": "exhaust_once" }));
        assert_eq!(
            lower_w8_mana_condition(&exhaust)
                .expect("exhaust_once should lower")
                .activation_limit,
            Some(W8ManaActivationLimit::ExhaustOnce)
        );

        let life = as_map(json!({
            "activation_limit": "once_per_turn",
            "life_payment": 1
        }));
        let spec = lower_w8_mana_condition(&life).expect("life payment should lower");
        assert_eq!(spec.life_payment, 1);

        let unknown = as_map(json!({ "activation_limit": "twice_per_turn" }));
        assert!(lower_w8_mana_condition(&unknown).is_err());
    }

    #[test]
    fn lowers_filter_land_mana_cost_options() {
        let raw = as_map(json!({
            "mana_cost_options": [
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                },
                {
                    "id": "complex-2",
                    "life_payment": 0,
                    "requirements": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                }
            ]
        }));
        let spec = lower_w8_mana_condition(&raw).expect("filter land options should lower");
        assert_eq!(spec.mana_cost_options.len(), 2);
        assert_eq!(spec.mana_cost_options[0].requirements.r, 1);
        assert_eq!(spec.mana_cost_options[1].requirements.u, 1);

        let dup = as_map(json!({
            "mana_cost_options": [
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                },
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                }
            ]
        }));
        assert!(lower_w8_mana_condition(&dup).is_err());
    }

    #[test]
    fn lowers_choice_costs_and_spend_restrictions() {
        let raw = as_map(json!({
            "sacrifice_source": true,
            "choices": [
                {
                    "another": false,
                    "card_type": null,
                    "count": 1,
                    "kind": "discard_one",
                    "predicate": base_predicate(json!(["hand"])),
                    "zone": "hand"
                },
                {
                    "another": true,
                    "card_type": null,
                    "count": 1,
                    "kind": "tap",
                    "predicate": base_predicate(json!(["battlefield"])),
                    "tap_schema_version": 3,
                    "zone": "battlefield"
                }
            ],
            "mana_spend_restriction": "mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire"
        }));
        let spec = lower_w8_mana_condition(&raw).expect("choice + restriction should lower");
        assert!(spec.sacrifice_source);
        assert_eq!(spec.choices.len(), 2);
        assert_eq!(spec.choices[1].tap_schema_version, Some(3));
        assert_eq!(
            spec.mana_spend_restriction,
            Some(W8ManaSpendRestrictionSpec::SpellSubtypesAny {
                subtypes: vec![
                    "cleric".to_string(),
                    "demon".to_string(),
                    "vampire".to_string(),
                ],
            })
        );

        let mismatch_zone = as_map(json!({
            "choices": [{
                "another": false,
                "card_type": null,
                "count": 1,
                "kind": "discard_one",
                "predicate": base_predicate(json!(["battlefield"])),
                "zone": "battlefield"
            }]
        }));
        assert!(lower_w8_mana_condition(&mismatch_zone).is_err());
    }

    #[test]
    fn parse_mana_activation_conditions_v6_empty_and_version_gate() {
        assert_eq!(
            parse_mana_activation_conditions_v6(&[], 5).expect("empty should succeed on v5"),
            None
        );
        let cond = json!({
            "kind": "controllers_turn",
            "minimum": null,
            "card_type": null
        });
        assert!(parse_mana_activation_conditions_v6(&[cond], 5).is_err());
    }

    #[test]
    fn parse_mana_activation_conditions_v6_turns_and_controls_type() {
        let own_turn = json!({
            "kind": "controllers_turn",
            "minimum": null,
            "card_type": null
        });
        assert_eq!(
            parse_mana_activation_conditions_v6(&[own_turn], 6).expect("controllers_turn"),
            Some(PublicCondition::ControllerTurn)
        );

        let other_turn = json!({
            "kind": "not_controllers_turn",
            "minimum": null,
            "card_type": null
        });
        assert_eq!(
            parse_mana_activation_conditions_v6(&[other_turn], 6).expect("not_controllers_turn"),
            Some(PublicCondition::OtherTurn)
        );

        let controls_artifact = json!({
            "kind": "controls_type",
            "minimum": 3,
            "card_type": "artifact"
        });
        match parse_mana_activation_conditions_v6(&[controls_artifact], 6).expect("controls_type") {
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity,
                minimum: 3,
            }) => {
                assert_eq!(quantity.domain, QueryDomain::Battlefield);
                assert_eq!(quantity.reduction, QueryReduction::Count);
                assert_eq!(quantity.predicate.types_all.len(), 1);
            }
            other => panic!("unexpected controls_type condition: {other:?}"),
        }

        let bad_type = json!({
            "kind": "controls_type",
            "minimum": 1,
            "card_type": "contraption_invalid"
        });
        assert!(parse_mana_activation_conditions_v6(&[bad_type], 6).is_err());
    }

    #[test]
    fn parse_mana_activation_conditions_v6_public_query_count_and_bounds() {
        let mut query = base_predicate(json!(["battlefield"]));
        query["controller"] = json!("$controller");
        let at_least = json!({
            "kind": "public_query_count",
            "minimum": 2,
            "maximum": null,
            "card_type": null,
            "query": query.clone()
        });
        assert!(matches!(
            parse_mana_activation_conditions_v6(&[at_least], 6).expect("min bound"),
            Some(PublicCondition::QuantityAtLeast { minimum: 2, .. })
        ));

        let at_most = json!({
            "kind": "public_query_count",
            "minimum": 0,
            "maximum": 1,
            "card_type": null,
            "query": query.clone()
        });
        assert!(matches!(
            parse_mana_activation_conditions_v6(&[at_most], 6).expect("max bound"),
            Some(PublicCondition::QuantityAtMost { maximum: 1, .. })
        ));

        let ranged = json!({
            "kind": "public_query_count",
            "minimum": 1,
            "maximum": 3,
            "card_type": null,
            "query": query.clone()
        });
        assert!(matches!(
            parse_mana_activation_conditions_v6(&[ranged], 6).expect("range bound"),
            Some(PublicCondition::All { conditions }) if conditions.len() == 2
        ));

        let inverted = json!({
            "kind": "public_query_count",
            "minimum": 3,
            "maximum": 1,
            "card_type": null,
            "query": query
        });
        assert!(parse_mana_activation_conditions_v6(&[inverted], 6).is_err());
    }

    #[test]
    fn parse_mana_activation_conditions_v6_fixed_public_state_and_fail_closed() {
        let three_lands = json!({
            "kind": "controls_three_same_named_lands",
            "minimum": null,
            "card_type": null
        });
        assert!(parse_mana_activation_conditions_v6(&[three_lands], 6).is_err());

        let fixed_bad_sv = json!({
            "kind": "fixed_public_state",
            "schema_version": 1,
            "condition": { "kind": "controller_turn" }
        });
        assert!(parse_mana_activation_conditions_v6(&[fixed_bad_sv], 6).is_err());

        assert!(
            ensure_runtime_supported_public_condition(&PublicCondition::AbilityResolutionOrdinal {
                ordinal: 2,
            })
            .is_err()
        );
        assert!(
            ensure_runtime_supported_public_condition(&PublicCondition::CastDuringOwnMainPhase)
                .is_err()
        );
        assert!(
            ensure_runtime_supported_public_condition(&PublicCondition::All {
                conditions: vec![
                    PublicCondition::ControllerTurn,
                    PublicCondition::CastDuringOwnMainPhase,
                ],
            })
            .is_err()
        );
        assert!(ensure_runtime_supported_public_condition(&PublicCondition::ControllerTurn).is_ok());

        let combined = parse_mana_activation_conditions_v6(
            &[
                json!({ "kind": "controllers_turn", "minimum": null, "card_type": null }),
                json!({ "kind": "controls_type", "minimum": 1, "card_type": "land" }),
            ],
            6,
        )
        .expect("combined conditions should lower");
        assert!(matches!(
            combined,
            Some(PublicCondition::All { conditions }) if conditions.len() == 2
        ));
    }
}
