//! W8_HOOKLIST:
//!   In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!     mod w8_mana_restrictions_tail;
//!   In `rust/rules-runtime/src/game/lowering/activations.rs`:
//!     1. Inside `source_chosen_color` (~line 1417, currently rejects with
//!        `LoweringError::native("chosen-color output falls outside the bound single-unit ordinary tap")`):
//!          if super::w8_mana_restrictions_tail::is_chosen_color_tail_candidate(raw) {
//!              let _spec = super::w8_mana_restrictions_tail::lower_chosen_color_tail(
//!                  schema_version,
//!                  descriptor,
//!                  raw,
//!              )?;
//!              // Wire `W8ChosenColorTailSpec` -> `ManaOutput` once `artifacts/activation.rs`
//!              // supports fixed-color alternatives, multi-unit chosen-color outputs,
//!              // spend restrictions on chosen-color mana, and counter-removal noted-color outputs.
//!          }
//!     2. Inside color-set / output-authority dispatch (~line 1362, currently rejects with
//!        `LoweringError::native("the mana source has no admitted native output authority")`):
//!          if super::w8_mana_restrictions_tail::is_color_set_authority_tail_candidate(descriptor) {
//!              let _spec = super::w8_mana_restrictions_tail::lower_color_set_authority_tail(
//!                  schema_version,
//!                  descriptor,
//!                  raw,
//!              )?;
//!              // Wire `W8ColorSetAuthorityTailSpec` -> `ManaOutput` once `artifacts/activation.rs`
//!              // adds `color-set.v1`, `linked-graveyard-colors.v1`, `commander-entry-counters.v1`,
//!              // `commander-type-scry.v1`, and `commander-spend-scry.v1`.
//!          }
//!     3. Inside `parse_mana_spend_restriction` (~lines 1067, 1078, currently rejects with
//!        `LoweringError::native("mana restriction lacks its exact V4 creature-only producer proof")`):
//!          let _parsed = super::w8_mana_restrictions_tail::lower_mana_restriction_tail(
//!              schema_version,
//!              value,
//!              mana_ability,
//!              dynamic_mana_output,
//!              loyalty_delta,
//!          )?;
//!          // Wire `W8ManaRestrictionTailSpec` -> `ManaSpendRestriction` (plus loyalty-ability
//!          // mana restrictions and `activated-mana-public-quantity-v1` outputs).
//!   In `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!     4. Inside `lower_exile_permanent` (~line 2012 fallback after `lower_exile_permanent_base`
//!        and `w7_inst_exile_phase::lower_exile_permanent_v6`, currently rejects with
//!        `exile_permanent requires a resolving spell targeting `$target.0` at index 0`):
//!          let _spec = super::w8_mana_restrictions_tail::lower_exile_permanent_tail(
//!              ctx.schema_version,
//!              map,
//!          )?;
//!          // Wire `W8ExilePermanentTargetRef` -> `Operation::ExilePermanent` once
//!          // `source_attachment` (`enchanted_object`), `$event.damaged_permanent`,
//!          // `$source.zone_object`, and `$target_group.clause_0.0` are representable.
//!     5. Inside `w7_inst_removal_sac::lower_destroy_targets` (~line 208, currently rejects with
//!        `destroy_targets \`maximum_targets\` (2) does not match declared target slot count (1)`):
//!          if let Some(_spec) = super::w8_mana_restrictions_tail::try_lower_destroy_targets_max2_spec(
//!              ctx.schema_version,
//!              map,
//!              target_schema,
//!          )? {
//!              // Wire `W8DestroyTargetsMax2Spec` -> `Operation::DestroyTargets` once the
//!              // target-slot expander resolves `count: 2`, `up_to: 2`, and `min: 1, max: 2`
//!              // from a single homogeneous battlefield target descriptor.
//!          }
//!     6. Inside `lower_draw_each_player` (~line 1631 fallback alongside
//!        `w9_life_discard_draw::lower_draw_each_player_w9`, currently rejects with
//!        `draw_each_player uses an unrepresented player scope or target binding`):
//!          let _spec = super::w8_mana_restrictions_tail::lower_draw_each_player_tail(
//!              ctx.schema_version,
//!              map,
//!          )?;
//!          // Wire `W8DrawEachPlayerTailSpec` -> `Operation::DrawFor` / `DrawEachPlayer`.
//!
//! Wave 8I additive zero-compile submodule for the 6 mana/restriction/removal/draw tails
//! mined from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//!   1. `chosen-color output falls outside the bound single-unit ordinary tap` (13 cards, 13 findings)
//!   2. `the mana source has no admitted native output authority` (11 cards, 11 findings)
//!   3. `mana restriction lacks its exact V4 creature-only producer proof` (12 cards, 12 findings)
//!   4. `exile_permanent requires a resolving spell targeting \`$target.0\` at index 0` (13 cards, 13 findings)
//!   5. `destroy_targets \`maximum_targets\` (2) does not match declared target slot count (1)` (10 cards, 10 findings)
//!   6. `draw_each_player uses an unrepresented player scope or target binding` (11 cards, 11 findings)
//! Total: 70 findings across 70 unique commander-legal cards.
//!
//! Strict `#[serde(deny_unknown_fields)]`, `schema_version >= 6`, exact-key validation,
//! zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_nonempty_str,
    exact_str, exact_str_list, exact_u32, require_version_one,
};

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

pub const MIN_W8I_SCHEMA_VERSION: u16 = 6;

const CHOSEN_COLOR_HANDLER_ID: &str = "ability.activated.mana.source-chosen-color.v1";
const COLOR_SET_HANDLER_ID: &str = "ability.activated.mana.color-set.v1";
const LINKED_GRAVEYARD_COLORS_HANDLER_ID: &str =
    "ability.activated.mana.linked-graveyard-colors.v1";
const COMMANDER_ENTRY_COUNTERS_HANDLER_ID: &str =
    "ability.activated.mana.commander-entry-counters.v1";
const COMMANDER_TYPE_SCRY_HANDLER_ID: &str = "ability.activated.mana.commander-type-scry.v1";
const COMMANDER_SPEND_SCRY_HANDLER_ID: &str = "ability.activated.mana.commander-spend-scry.v1";
const PUBLIC_QUANTITY_HANDLER_ID: &str = "ability.activated.mana.public-quantity.v1";

const HANDLER_ENVELOPE_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CHOSEN_COLOR_ABILITY_KEYS: &[&str] = &["costs", "output"];
const CHOSEN_COLOR_OUTPUT_KEYS: &[&str] = &[
    "amount",
    "fixed_alternative",
    "kind",
    "restriction",
    "schema_version",
];
const CHOSEN_COLOR_COSTS_KEYS: &[&str] = &[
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
const CHOSEN_COLOR_COSTS_WITH_COUNTER_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "modes",
    "oracle_line",
    "sacrifice_source",
    "source_counter_removal_cost",
    "tap_source",
];
const COUNTER_REMOVAL_COST_KEYS: &[&str] = &["amount", "counter_name", "schema_version"];
const MANA_VECTOR_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const FIXED_MANA_KEYS: &[&str] = &["B", "C", "G", "R", "U", "W"];

const COLOR_SET_BASE_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "oracle_line",
    "query",
    "relation",
    "sacrifice_source",
    "selection",
    "tap_source",
];
const COLOR_SET_LINKED_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "linked_exile_pair",
    "mana_cost",
    "oracle_line",
    "query",
    "relation",
    "sacrifice_source",
    "selection",
    "tap_source",
];
const COLOR_SET_COMMANDER_ENTRY_KEYS: &[&str] = &[
    "ability_id",
    "commander_entry_counters",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "oracle_line",
    "query",
    "relation",
    "sacrifice_source",
    "selection",
    "tap_source",
];
const COLOR_SET_COMMANDER_SCRY_KEYS: &[&str] = &[
    "ability_id",
    "commander_type_scry",
    "cost_text",
    "effect_text",
    "life_payment",
    "line_index",
    "mana_cost",
    "oracle_line",
    "query",
    "relation",
    "sacrifice_source",
    "selection",
    "tap_source",
];
const COLOR_SET_QUERY_KEYS: &[&str] = &[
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

const PUBLIC_QUANTITY_OUTPUT_KEYS: &[&str] = &[
    "amount",
    "colors",
    "kind",
    "restriction",
    "schema_version",
    "selection",
];
const SCALAR_EFFECT_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const COUNTER_AMOUNT_V1_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];
const COUNTER_AMOUNT_V2_KEYS: &[&str] = &[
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

const EXILE_PERMANENT_KEYS: &[&str] = &["card", "op"];
const SOURCE_ATTACHMENT_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "schema_version",
];
const DESTROY_TARGETS_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const TARGET_SCHEMA_COUNT_KEYS: &[&str] = &["categories", "count", "types_any", "zones"];
const TARGET_SCHEMA_COUNT_COLORS_NONE_KEYS: &[&str] =
    &["categories", "colors_none", "count", "types_any", "zones"];
const TARGET_SCHEMA_UP_TO_KEYS: &[&str] = &["categories", "types_any", "up_to", "zones"];
const TARGET_SCHEMA_MIN_MAX_KEYS: &[&str] =
    &["categories", "max", "min", "types_any", "zones"];

const DRAW_EACH_SCOPE_KEYS: &[&str] = &["count", "op", "scope"];
const DRAW_EACH_SCOPE_CONTROLLER_COUNT_KEYS: &[&str] =
    &["controller_count", "count", "op", "scope"];
const DRAW_EACH_PLAYERS_KEYS: &[&str] = &["count", "op", "players"];
const DRAW_EACH_PLAYERS_PRIVATE_KEYS: &[&str] = &["count", "op", "players", "private"];
const DRAW_EACH_CONTROLS_NAMED_KEYS: &[&str] = &["controls_permanent_named", "count", "op"];
const DRAW_EACH_CREATURE_QUERY_KEYS: &[&str] = &[
    "count",
    "creature_control_draw_query",
    "op",
    "private",
];
const DEATH_CONTROLLER_OPPONENTS_KEYS: &[&str] = &["kind", "schema_version"];

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8I_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8I_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, allowed) {
        return Err(LoweringError::native(format!(
            "{label} keys do not match exact expected schema"
        )));
    }
    Ok(())
}

fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

/// 6-bucket produced mana vector (no `GENERIC`).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8FixedManaBundle {
    pub w: u32,
    pub u: u32,
    pub b: u32,
    pub r: u32,
    pub g: u32,
    pub c: u32,
}

impl W8FixedManaBundle {
    pub fn total(self) -> u32 {
        self.w
            .saturating_add(self.u)
            .saturating_add(self.b)
            .saturating_add(self.r)
            .saturating_add(self.g)
            .saturating_add(self.c)
    }
}

/// 7-bucket mana cost vector (includes `GENERIC`).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ManaCostVector {
    pub w: u32,
    pub u: u32,
    pub b: u32,
    pub r: u32,
    pub g: u32,
    pub c: u32,
    pub generic: u32,
}

fn parse_fixed_mana_bundle(value: &Value, label: &str) -> LoweringResult<W8FixedManaBundle> {
    let map = require_object(value, label)?;
    require_exact_keys(map, FIXED_MANA_KEYS, label)?;
    Ok(W8FixedManaBundle {
        w: exact_u32(require_field(map, "W", label)?, label)?,
        u: exact_u32(require_field(map, "U", label)?, label)?,
        b: exact_u32(require_field(map, "B", label)?, label)?,
        r: exact_u32(require_field(map, "R", label)?, label)?,
        g: exact_u32(require_field(map, "G", label)?, label)?,
        c: exact_u32(require_field(map, "C", label)?, label)?,
    })
}

fn parse_mana_cost_vector(value: &Value, label: &str) -> LoweringResult<W8ManaCostVector> {
    let map = require_object(value, label)?;
    require_exact_keys(map, MANA_VECTOR_KEYS, label)?;
    Ok(W8ManaCostVector {
        w: exact_u32(require_field(map, "W", label)?, label)?,
        u: exact_u32(require_field(map, "U", label)?, label)?,
        b: exact_u32(require_field(map, "B", label)?, label)?,
        r: exact_u32(require_field(map, "R", label)?, label)?,
        g: exact_u32(require_field(map, "G", label)?, label)?,
        c: exact_u32(require_field(map, "C", label)?, label)?,
        generic: exact_u32(require_field(map, "GENERIC", label)?, label)?,
    })
}

/// Source counter removal cost attached to a mana activation (e.g. Jeweled Amulet).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8CounterRemovalCost {
    pub amount: u32,
    pub counter_name: String,
}

fn parse_counter_removal_cost(value: &Value, label: &str) -> LoweringResult<W8CounterRemovalCost> {
    let map = require_object(value, label)?;
    require_exact_keys(map, COUNTER_REMOVAL_COST_KEYS, label)?;
    require_version_one(require_field(map, "schema_version", label)?, label)?;
    let amount = exact_u32(require_field(map, "amount", label)?, label)?;
    if amount == 0 {
        return Err(LoweringError::native(format!(
            "{label}.amount must be greater than zero"
        )));
    }
    let counter_name = exact_nonempty_str(require_field(map, "counter_name", label)?, label)?;
    Ok(W8CounterRemovalCost {
        amount,
        counter_name: counter_name.to_owned(),
    })
}

// ============================================================================
// 1. Chosen-color output tail (13 cards, 13 findings)
// ============================================================================

/// Provenance mode for `source_chosen_color_mana` outside the single-unit ordinary tap.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum W8ChosenColorOutputMode {
    /// `schema_version: 1`, `amount: 1`, `fixed_alternative: Some(...)` (Gates & Thriving lands).
    FixedOrChosenColor,
    /// `schema_version: 1` or `2`, `amount >= 2`, optional spend restriction.
    MultiUnitChosenColor,
    /// `schema_version: 3`, `amount: 1`, counter-removal noted type (e.g. Jeweled Amulet).
    LastNotedTypeCounterTap,
}

/// Strict typed spec for the 13 `activated-mana-source-chosen-color-v1` tail abilities.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ChosenColorTailSpec {
    pub mode: W8ChosenColorOutputMode,
    pub output_schema_version: u32,
    pub amount: u32,
    pub fixed_alternative: Option<W8FixedManaBundle>,
    pub restriction: Option<W8ManaSpendRestrictionSpec>,
    pub counter_removal_cost: Option<W8CounterRemovalCost>,
    pub mana_cost: W8ManaCostVector,
    pub tap_source: bool,
}

pub fn is_chosen_color_tail_candidate(raw: &Map<String, Value>) -> bool {
    raw.get("dynamic_mana_output")
        .and_then(Value::as_object)
        .and_then(|out| out.get("kind"))
        .and_then(Value::as_str)
        == Some("source_chosen_color_mana")
}

pub fn lower_chosen_color_tail(
    schema_version: u16,
    descriptor: &Value,
    raw: &Map<String, Value>,
) -> LoweringResult<W8ChosenColorTailSpec> {
    require_schema_v6(schema_version, "chosen-color tail")?;
    let env = require_object(descriptor, "chosen-color descriptor")?;
    require_exact_keys(env, HANDLER_ENVELOPE_KEYS, "chosen-color descriptor")?;
    if exact_str(require_field(env, "handler_id", "chosen-color descriptor")?, "handler_id")?
        != CHOSEN_COLOR_HANDLER_ID
    {
        return Err(LoweringError::native(
            "chosen-color tail requires handler_id `ability.activated.mana.source-chosen-color.v1`",
        ));
    }
    if exact_str(require_field(env, "event", "chosen-color descriptor")?, "event")? != "activate" {
        return Err(LoweringError::native(
            "chosen-color tail requires event `activate`",
        ));
    }
    require_version_one(
        require_field(env, "schema_version", "chosen-color descriptor")?,
        "chosen-color descriptor.schema_version",
    )?;

    let body = require_object(
        require_field(env, "ability", "chosen-color descriptor")?,
        "chosen-color ability",
    )?;
    require_exact_keys(body, CHOSEN_COLOR_ABILITY_KEYS, "chosen-color ability")?;

    let output_val = require_field(body, "output", "chosen-color ability")?;
    let output = require_object(output_val, "chosen-color output")?;
    require_exact_keys(output, CHOSEN_COLOR_OUTPUT_KEYS, "chosen-color output")?;
    if raw.get("dynamic_mana_output") != Some(output_val) {
        return Err(LoweringError::native(
            "chosen-color output must match catalog `dynamic_mana_output`",
        ));
    }
    if exact_str(require_field(output, "kind", "chosen-color output")?, "kind")?
        != "source_chosen_color_mana"
    {
        return Err(LoweringError::native(
            "chosen-color output kind must be `source_chosen_color_mana`",
        ));
    }
    let output_sv = exact_u32(
        require_field(output, "schema_version", "chosen-color output")?,
        "chosen-color output.schema_version",
    )?;
    let amount = exact_u32(
        require_field(output, "amount", "chosen-color output")?,
        "chosen-color output.amount",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "chosen-color output amount must be positive",
        ));
    }
    let fixed_alternative = match require_field(output, "fixed_alternative", "chosen-color output")?
    {
        Value::Null => None,
        other => {
            let bundle = parse_fixed_mana_bundle(other, "chosen-color fixed_alternative")?;
            if bundle.total() != 1 {
                return Err(LoweringError::native(
                    "chosen-color fixed_alternative must be a single mana unit",
                ));
            }
            Some(bundle)
        }
    };
    let restriction = match require_field(output, "restriction", "chosen-color output")? {
        Value::Null => None,
        Value::String(s) => Some(parse_mana_spend_restriction_str(s)?),
        _ => {
            return Err(LoweringError::native(
                "chosen-color output restriction must be a string or null",
            ));
        }
    };

    let costs = require_object(
        require_field(body, "costs", "chosen-color ability")?,
        "chosen-color costs",
    )?;
    let counter_removal_cost = if has_exact_keys(costs, CHOSEN_COLOR_COSTS_WITH_COUNTER_KEYS) {
        Some(parse_counter_removal_cost(
            require_field(costs, "source_counter_removal_cost", "chosen-color costs")?,
            "chosen-color costs.source_counter_removal_cost",
        )?)
    } else if has_exact_keys(costs, CHOSEN_COLOR_COSTS_KEYS) {
        None
    } else {
        return Err(LoweringError::native(
            "chosen-color costs keys do not match exact expected schema",
        ));
    };
    let mana_cost = parse_mana_cost_vector(
        require_field(costs, "mana_cost", "chosen-color costs")?,
        "chosen-color costs.mana_cost",
    )?;
    let tap_source = exact_bool(
        require_field(costs, "tap_source", "chosen-color costs")?,
        "chosen-color costs.tap_source",
    )?;
    if !tap_source {
        return Err(LoweringError::native(
            "chosen-color tail currently requires `tap_source: true`",
        ));
    }

    let mode = match (output_sv, amount, fixed_alternative.is_some(), counter_removal_cost.is_some())
    {
        (1, 1, true, false) => W8ChosenColorOutputMode::FixedOrChosenColor,
        (1 | 2, n, false, false) if n >= 2 => W8ChosenColorOutputMode::MultiUnitChosenColor,
        (3, 1, false, true) => W8ChosenColorOutputMode::LastNotedTypeCounterTap,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported chosen-color tail combination (sv={output_sv}, amount={amount})"
            )));
        }
    };

    Ok(W8ChosenColorTailSpec {
        mode,
        output_schema_version: output_sv,
        amount,
        fixed_alternative,
        restriction,
        counter_removal_cost,
        mana_cost,
        tap_source,
    })
}

// ============================================================================
// 2. Color-set / native output authority tail (11 cards, 11 findings)
// ============================================================================

/// Admitted handler variants for `activated-mana-color-set-v1` output authority.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum W8ColorSetAuthorityKind {
    ColorSet,
    LinkedGraveyardColors,
    CommanderEntryCounters,
    CommanderTypeScry,
    CommanderSpendScry,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum W8ColorSetSelection {
    ChooseOne,
    OneEach,
}

/// Validated query summary for color-set mana abilities.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ColorSetQuerySummary {
    pub zones: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub known_to_actor: Option<bool>,
}

/// Strict typed spec for the 11 `the mana source has no admitted native output authority` abilities.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ColorSetAuthorityTailSpec {
    pub kind: W8ColorSetAuthorityKind,
    pub relation: String,
    pub selection: W8ColorSetSelection,
    pub mana_cost: W8ManaCostVector,
    pub tap_source: bool,
    pub query: Option<W8ColorSetQuerySummary>,
    pub linked_exile_pair: Option<String>,
    pub commander_entry_counters: bool,
    pub commander_type_scry: bool,
}

pub fn is_color_set_authority_tail_candidate(descriptor: &Value) -> bool {
    matches!(
        descriptor
            .as_object()
            .and_then(|o| o.get("handler_id"))
            .and_then(Value::as_str),
        Some(
            COLOR_SET_HANDLER_ID
                | LINKED_GRAVEYARD_COLORS_HANDLER_ID
                | COMMANDER_ENTRY_COUNTERS_HANDLER_ID
                | COMMANDER_TYPE_SCRY_HANDLER_ID
                | COMMANDER_SPEND_SCRY_HANDLER_ID
        )
    )
}

fn parse_color_set_query(value: &Value, label: &str) -> LoweringResult<W8ColorSetQuerySummary> {
    let map = require_object(value, label)?;
    require_exact_keys(map, COLOR_SET_QUERY_KEYS, label)?;
    let zones = exact_str_list(require_field(map, "zones", label)?, label)?
        .into_iter()
        .map(str::to_owned)
        .collect::<Vec<_>>();
    if zones.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.zones must be non-empty"
        )));
    }
    let supertypes_all = exact_str_list(require_field(map, "supertypes_all", label)?, label)?
        .into_iter()
        .map(str::to_owned)
        .collect();
    let types_all = exact_str_list(require_field(map, "types_all", label)?, label)?
        .into_iter()
        .map(str::to_owned)
        .collect();
    let types_any = exact_str_list(require_field(map, "types_any", label)?, label)?
        .into_iter()
        .map(str::to_owned)
        .collect();
    let known_to_actor = match require_field(map, "known_to_actor", label)? {
        Value::Null => None,
        other => Some(exact_bool(other, label)?),
    };
    Ok(W8ColorSetQuerySummary {
        zones,
        supertypes_all,
        types_all,
        types_any,
        known_to_actor,
    })
}

pub fn lower_color_set_authority_tail(
    schema_version: u16,
    descriptor: &Value,
    raw: &Map<String, Value>,
) -> LoweringResult<W8ColorSetAuthorityTailSpec> {
    require_schema_v6(schema_version, "color-set authority tail")?;
    let env = require_object(descriptor, "color-set descriptor")?;
    require_exact_keys(env, HANDLER_ENVELOPE_KEYS, "color-set descriptor")?;
    require_version_one(
        require_field(env, "schema_version", "color-set descriptor")?,
        "color-set descriptor.schema_version",
    )?;
    if exact_str(require_field(env, "event", "color-set descriptor")?, "event")? != "activate" {
        return Err(LoweringError::native(
            "color-set authority tail requires event `activate`",
        ));
    }
    let handler_id = exact_str(
        require_field(env, "handler_id", "color-set descriptor")?,
        "handler_id",
    )?;
    let body_val = require_field(env, "ability", "color-set descriptor")?;
    if raw.get("color_set_mana_output") != Some(body_val) {
        return Err(LoweringError::native(
            "color-set authority body must match catalog `color_set_mana_output`",
        ));
    }
    let body = require_object(body_val, "color-set ability")?;

    let kind = match handler_id {
        COLOR_SET_HANDLER_ID => {
            require_exact_keys(body, COLOR_SET_BASE_KEYS, "color-set ability")?;
            W8ColorSetAuthorityKind::ColorSet
        }
        LINKED_GRAVEYARD_COLORS_HANDLER_ID => {
            require_exact_keys(body, COLOR_SET_LINKED_KEYS, "linked-graveyard-colors ability")?;
            W8ColorSetAuthorityKind::LinkedGraveyardColors
        }
        COMMANDER_ENTRY_COUNTERS_HANDLER_ID => {
            require_exact_keys(
                body,
                COLOR_SET_COMMANDER_ENTRY_KEYS,
                "commander-entry-counters ability",
            )?;
            W8ColorSetAuthorityKind::CommanderEntryCounters
        }
        COMMANDER_TYPE_SCRY_HANDLER_ID => {
            require_exact_keys(
                body,
                COLOR_SET_COMMANDER_SCRY_KEYS,
                "commander-type-scry ability",
            )?;
            W8ColorSetAuthorityKind::CommanderTypeScry
        }
        COMMANDER_SPEND_SCRY_HANDLER_ID => {
            require_exact_keys(body, COLOR_SET_BASE_KEYS, "commander-spend-scry ability")?;
            W8ColorSetAuthorityKind::CommanderSpendScry
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported color-set authority handler `{other}`"
            )));
        }
    };

    let relation = exact_nonempty_str(
        require_field(body, "relation", "color-set ability")?,
        "color-set relation",
    )?
    .to_owned();
    let selection = match exact_str(
        require_field(body, "selection", "color-set ability")?,
        "color-set selection",
    )? {
        "choose_one" => W8ColorSetSelection::ChooseOne,
        "one_each" => W8ColorSetSelection::OneEach,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported color-set selection `{other}`"
            )));
        }
    };
    let mana_cost = parse_mana_cost_vector(
        require_field(body, "mana_cost", "color-set ability")?,
        "color-set mana_cost",
    )?;
    let tap_source = exact_bool(
        require_field(body, "tap_source", "color-set ability")?,
        "color-set tap_source",
    )?;
    let query = match require_field(body, "query", "color-set ability")? {
        Value::Null => None,
        other => Some(parse_color_set_query(other, "color-set query")?),
    };
    let linked_exile_pair = match body.get("linked_exile_pair") {
        Some(v) => Some(exact_nonempty_str(v, "linked_exile_pair")?.to_owned()),
        None => None,
    };
    let commander_entry_counters = match body.get("commander_entry_counters") {
        Some(v) => exact_bool(v, "commander_entry_counters")?,
        None => false,
    };
    let commander_type_scry = match body.get("commander_type_scry") {
        Some(v) => exact_bool(v, "commander_type_scry")?,
        None => false,
    };

    Ok(W8ColorSetAuthorityTailSpec {
        kind,
        relation,
        selection,
        mana_cost,
        tap_source,
        query,
        linked_exile_pair,
        commander_entry_counters,
        commander_type_scry,
    })
}

// ============================================================================
// 3. Mana spend restriction & public-quantity tail (12 cards, 12 findings)
// ============================================================================

/// Structured mana spend restriction covering every mined tail string.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8ManaSpendRestrictionSpec {
    CreatureFourOrX,
    CommanderSpellOnly,
    XCostOnly,
    ChosenMonocoloredSpell,
    Clauses {
        ability_any: bool,
        ability_types_any: Vec<String>,
        spell_types_any: Vec<String>,
        spell_types_none: Vec<String>,
        spell_subtypes_any: Vec<String>,
    },
}

pub fn parse_mana_spend_restriction_str(raw: &str) -> LoweringResult<W8ManaSpendRestrictionSpec> {
    match raw {
        "creature_four_or_x" => Ok(W8ManaSpendRestrictionSpec::CreatureFourOrX),
        "commander_spell_only" => Ok(W8ManaSpendRestrictionSpec::CommanderSpellOnly),
        "x_cost_only" => Ok(W8ManaSpendRestrictionSpec::XCostOnly),
        "mana-spend-rule-v2|chosen_monocolored_spell" => {
            Ok(W8ManaSpendRestrictionSpec::ChosenMonocoloredSpell)
        }
        _ => {
            let rest = raw.strip_prefix("mana-restriction-v1|").ok_or_else(|| {
                LoweringError::native(format!("unrecognized mana spend restriction `{raw}`"))
            })?;
            let mut ability_any = false;
            let mut ability_types_any = Vec::new();
            let mut spell_types_any = Vec::new();
            let mut spell_types_none = Vec::new();
            let mut spell_subtypes_any = Vec::new();

            for part in rest.split('|') {
                let (key, val) = part.split_once('=').ok_or_else(|| {
                    LoweringError::native(format!(
                        "malformed mana restriction clause `{part}` in `{raw}`"
                    ))
                })?;
                if val.is_empty() {
                    return Err(LoweringError::native(format!(
                        "empty mana restriction value for `{key}` in `{raw}`"
                    )));
                }
                match key {
                    "ability.any" if val == "*" => ability_any = true,
                    "ability.types_any" => {
                        for t in val.split(',') {
                            if card_type_from_name(t).is_none() {
                                return Err(LoweringError::native(format!(
                                    "unknown card type `{t}` in `{raw}`"
                                )));
                            }
                            ability_types_any.push(t.to_owned());
                        }
                    }
                    "spell.types_any" => {
                        for t in val.split(',') {
                            if card_type_from_name(t).is_none() {
                                return Err(LoweringError::native(format!(
                                    "unknown card type `{t}` in `{raw}`"
                                )));
                            }
                            spell_types_any.push(t.to_owned());
                        }
                    }
                    "spell.types_none" => {
                        for t in val.split(',') {
                            if card_type_from_name(t).is_none() {
                                return Err(LoweringError::native(format!(
                                    "unknown card type `{t}` in `{raw}`"
                                )));
                            }
                            spell_types_none.push(t.to_owned());
                        }
                    }
                    "spell.subtypes_any" => {
                        for st in val.split(',') {
                            if st.is_empty() {
                                return Err(LoweringError::native(format!(
                                    "empty subtype in `{raw}`"
                                )));
                            }
                            spell_subtypes_any.push(st.to_owned());
                        }
                    }
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported mana restriction key `{other}` in `{raw}`"
                        )));
                    }
                }
            }

            Ok(W8ManaSpendRestrictionSpec::Clauses {
                ability_any,
                ability_types_any,
                spell_types_any,
                spell_types_none,
                spell_subtypes_any,
            })
        }
    }
}

/// Quantity source for `activated-mana-public-quantity-v1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8PublicManaQuantitySpec {
    SourceCharacteristic {
        characteristic: String,
        coefficient: i32,
    },
    PublicTurnHistory {
        history_fact: String,
        coefficient: i32,
    },
    SourceCounterNamed {
        counter_name: String,
    },
    SourceCounterTotal,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8PublicQuantityOutputSpec {
    pub amount: W8PublicManaQuantitySpec,
    pub colors: Vec<String>,
    pub selection: String,
    pub restriction: W8ManaSpendRestrictionSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8ManaRestrictionTailSpec {
    pub restriction: W8ManaSpendRestrictionSpec,
    pub loyalty_delta: Option<i32>,
    pub public_quantity: Option<W8PublicQuantityOutputSpec>,
    pub mana_ability: bool,
}

pub fn parse_public_quantity_output(value: &Value) -> LoweringResult<W8PublicQuantityOutputSpec> {
    let map = require_object(value, PUBLIC_QUANTITY_HANDLER_ID)?;
    require_exact_keys(map, PUBLIC_QUANTITY_OUTPUT_KEYS, PUBLIC_QUANTITY_HANDLER_ID)?;
    require_version_one(
        require_field(map, "schema_version", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.schema_version",
    )?;
    if exact_str(
        require_field(map, "kind", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.kind",
    )? != "public_quantity_mana"
    {
        return Err(LoweringError::native(
            "public quantity output kind must be `public_quantity_mana`",
        ));
    }
    let colors = exact_str_list(
        require_field(map, "colors", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.colors",
    )?
    .into_iter()
    .map(str::to_owned)
    .collect::<Vec<_>>();
    if colors.is_empty() {
        return Err(LoweringError::native(
            "public_quantity.colors must be non-empty",
        ));
    }
    let selection = exact_str(
        require_field(map, "selection", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.selection",
    )?
    .to_owned();
    if selection != "choose_one" && selection != "fixed" {
        return Err(LoweringError::native(format!(
            "unsupported public_quantity.selection `{selection}`"
        )));
    }
    let restriction = parse_mana_spend_restriction_str(exact_str(
        require_field(map, "restriction", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.restriction",
    )?)?;
    let amount_map = require_object(
        require_field(map, "amount", PUBLIC_QUANTITY_HANDLER_ID)?,
        "public_quantity.amount",
    )?;
    let amount = if has_exact_keys(amount_map, SCALAR_EFFECT_AMOUNT_KEYS) {
        require_version_one(
            require_field(amount_map, "schema_version", "scalar_effect_amount")?,
            "scalar_effect_amount.schema_version",
        )?;
        let origin = exact_str(
            require_field(amount_map, "origin", "scalar_effect_amount")?,
            "scalar_effect_amount.origin",
        )?;
        let coefficient = exact_i32(
            require_field(amount_map, "coefficient", "scalar_effect_amount")?,
            "scalar_effect_amount.coefficient",
        )?;
        match origin {
            "source_characteristic" => W8PublicManaQuantitySpec::SourceCharacteristic {
                characteristic: exact_nonempty_str(
                    require_field(amount_map, "characteristic", "scalar_effect_amount")?,
                    "characteristic",
                )?
                .to_owned(),
                coefficient,
            },
            "public_turn_history" => W8PublicManaQuantitySpec::PublicTurnHistory {
                history_fact: exact_nonempty_str(
                    require_field(amount_map, "history_fact", "scalar_effect_amount")?,
                    "history_fact",
                )?
                .to_owned(),
                coefficient,
            },
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported public_quantity scalar origin `{other}`"
                )));
            }
        }
    } else if has_exact_keys(amount_map, COUNTER_AMOUNT_V1_KEYS) {
        require_version_one(
            require_field(amount_map, "schema_version", "source_counter_v1")?,
            "source_counter_v1.schema_version",
        )?;
        if exact_str(require_field(amount_map, "scope", "source_counter_v1")?, "scope")?
            != "source_counter"
        {
            return Err(LoweringError::native(
                "public_quantity counter amount v1 requires scope `source_counter`",
            ));
        }
        W8PublicManaQuantitySpec::SourceCounterNamed {
            counter_name: exact_nonempty_str(
                require_field(amount_map, "counter_name", "source_counter_v1")?,
                "counter_name",
            )?
            .to_owned(),
        }
    } else if has_exact_keys(amount_map, COUNTER_AMOUNT_V2_KEYS) {
        if exact_u32(
            require_field(amount_map, "schema_version", "source_counter_v2")?,
            "source_counter_v2.schema_version",
        )? != 2
        {
            return Err(LoweringError::native(
                "public_quantity counter amount v2 requires schema_version 2",
            ));
        }
        if exact_str(require_field(amount_map, "reduction", "source_counter_v2")?, "reduction")?
            != "total_counters"
        {
            return Err(LoweringError::native(
                "public_quantity counter amount v2 requires reduction `total_counters`",
            ));
        }
        W8PublicManaQuantitySpec::SourceCounterTotal
    } else {
        return Err(LoweringError::native(
            "public_quantity.amount keys do not match any admitted schema",
        ));
    };

    Ok(W8PublicQuantityOutputSpec {
        amount,
        colors,
        selection,
        restriction,
    })
}

pub fn lower_mana_restriction_tail(
    schema_version: u16,
    value: &Value,
    mana_ability: bool,
    dynamic_mana_output: Option<&Value>,
    loyalty_delta: Option<i32>,
) -> LoweringResult<W8ManaRestrictionTailSpec> {
    require_schema_v6(schema_version, "mana restriction tail")?;
    let raw = exact_str(value, "mana_spend_restriction")?;
    let restriction = parse_mana_spend_restriction_str(raw)?;
    let public_quantity = match dynamic_mana_output {
        Some(v) => Some(parse_public_quantity_output(v)?),
        None => None,
    };
    if loyalty_delta.is_none() && public_quantity.is_none() {
        return Err(LoweringError::native(
            "mana restriction tail requires either a loyalty ability or public_quantity_mana output",
        ));
    }
    Ok(W8ManaRestrictionTailSpec {
        restriction,
        loyalty_delta,
        public_quantity,
        mana_ability,
    })
}

// ============================================================================
// 4. Non-index-0 / non-spell-target-0 `exile_permanent` tail (13 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8ExilePermanentTargetRef {
    /// `{"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 2}` (9 cards).
    SourceAttachment {
        relation: String,
        required_card_type: String,
    },
    /// `"$event.damaged_permanent"` (1 card, combat/damage trigger).
    EventDamagedPermanent,
    /// `"$source.zone_object"` (1 card, zone trigger).
    SourceZoneObject,
    /// `"$target_group.clause_0.0"` (1 card, composed multi-clause spell).
    TargetGroupClause0Slot0,
    /// `"$target.0"` inside `apply_if_public_condition` (1 card, conditional exile).
    ConditionalTarget0,
}

pub fn lower_exile_permanent_tail(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<W8ExilePermanentTargetRef> {
    require_schema_v6(schema_version, "exile_permanent tail")?;
    require_exact_keys(map, EXILE_PERMANENT_KEYS, "exile_permanent")?;
    if exact_str(require_field(map, "op", "exile_permanent")?, "op")? != "exile_permanent" {
        return Err(LoweringError::native("exile_permanent op mismatch"));
    }
    match require_field(map, "card", "exile_permanent")? {
        Value::String(s) => match s.as_str() {
            "$event.damaged_permanent" => Ok(W8ExilePermanentTargetRef::EventDamagedPermanent),
            "$source.zone_object" => Ok(W8ExilePermanentTargetRef::SourceZoneObject),
            "$target_group.clause_0.0" => Ok(W8ExilePermanentTargetRef::TargetGroupClause0Slot0),
            "$target.0" => Ok(W8ExilePermanentTargetRef::ConditionalTarget0),
            other => Err(LoweringError::native(format!(
                "unsupported exile_permanent card reference `{other}`"
            ))),
        },
        Value::Object(obj) => {
            require_exact_keys(obj, SOURCE_ATTACHMENT_KEYS, "exile_permanent.card")?;
            if exact_str(require_field(obj, "kind", "exile_permanent.card")?, "kind")?
                != "source_attachment"
            {
                return Err(LoweringError::native(
                    "exile_permanent.card object requires kind `source_attachment`",
                ));
            }
            let sv = exact_u32(
                require_field(obj, "schema_version", "exile_permanent.card")?,
                "exile_permanent.card.schema_version",
            )?;
            if sv != 2 {
                return Err(LoweringError::native(format!(
                    "source_attachment exile_permanent requires schema_version 2, got {sv}"
                )));
            }
            let relation = exact_str(
                require_field(obj, "relation", "exile_permanent.card")?,
                "relation",
            )?
            .to_owned();
            let required_card_type = exact_str(
                require_field(obj, "required_card_type", "exile_permanent.card")?,
                "required_card_type",
            )?
            .to_owned();
            if relation != "enchanted_object" || required_card_type != "permanent" {
                return Err(LoweringError::native(
                    "source_attachment exile_permanent requires relation `enchanted_object` and required_card_type `permanent`",
                ));
            }
            Ok(W8ExilePermanentTargetRef::SourceAttachment {
                relation,
                required_card_type,
            })
        }
        _ => Err(LoweringError::native(
            "exile_permanent.card must be a string reference or source_attachment object",
        )),
    }
}

// ============================================================================
// 5. `destroy_targets` `maximum_targets: 2` single-descriptor tail (10 cards)
// ============================================================================

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8TargetCardinality {
    Exact { count: u32 },
    UpTo { max: u32 },
    Range { min: u32, max: u32 },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8DestroyTargetsMax2Spec {
    pub maximum_targets: u32,
    pub cardinality: W8TargetCardinality,
    pub types_any: Vec<String>,
    pub colors_none: Vec<String>,
}

pub fn lower_destroy_targets_max2_spec(
    schema_version: u16,
    map: &Map<String, Value>,
    target_schema: &Map<String, Value>,
) -> LoweringResult<W8DestroyTargetsMax2Spec> {
    require_schema_v6(schema_version, "destroy_targets max2 tail")?;
    require_exact_keys(map, DESTROY_TARGETS_KEYS, "destroy_targets")?;
    if exact_str(require_field(map, "op", "destroy_targets")?, "op")? != "destroy_targets" {
        return Err(LoweringError::native("destroy_targets op mismatch"));
    }
    if exact_str(require_field(map, "cards", "destroy_targets")?, "cards")? != "$targets" {
        return Err(LoweringError::native(
            "destroy_targets max2 tail requires `cards: \"$targets\"`",
        ));
    }
    let maximum_targets = exact_u32(
        require_field(map, "maximum_targets", "destroy_targets")?,
        "maximum_targets",
    )?;
    if maximum_targets != 2 {
        return Err(LoweringError::native(format!(
            "destroy_targets max2 tail requires `maximum_targets: 2`, got {maximum_targets}"
        )));
    }

    let (cardinality, colors_none) = if has_exact_keys(target_schema, TARGET_SCHEMA_COUNT_KEYS) {
        let count = exact_u32(require_field(target_schema, "count", "target_schema")?, "count")?;
        if count != 2 {
            return Err(LoweringError::native(format!(
                "target_schema count must equal 2, got {count}"
            )));
        }
        (W8TargetCardinality::Exact { count }, Vec::new())
    } else if has_exact_keys(target_schema, TARGET_SCHEMA_COUNT_COLORS_NONE_KEYS) {
        let count = exact_u32(require_field(target_schema, "count", "target_schema")?, "count")?;
        if count != 2 {
            return Err(LoweringError::native(format!(
                "target_schema count must equal 2, got {count}"
            )));
        }
        let colors = exact_str_list(
            require_field(target_schema, "colors_none", "target_schema")?,
            "colors_none",
        )?
        .into_iter()
        .map(str::to_owned)
        .collect();
        (W8TargetCardinality::Exact { count }, colors)
    } else if has_exact_keys(target_schema, TARGET_SCHEMA_UP_TO_KEYS) {
        let max = exact_u32(require_field(target_schema, "up_to", "target_schema")?, "up_to")?;
        if max != 2 {
            return Err(LoweringError::native(format!(
                "target_schema up_to must equal 2, got {max}"
            )));
        }
        (W8TargetCardinality::UpTo { max }, Vec::new())
    } else if has_exact_keys(target_schema, TARGET_SCHEMA_MIN_MAX_KEYS) {
        let min = exact_u32(require_field(target_schema, "min", "target_schema")?, "min")?;
        let max = exact_u32(require_field(target_schema, "max", "target_schema")?, "max")?;
        if min == 0 || min > max || max != 2 {
            return Err(LoweringError::native(format!(
                "invalid target_schema range min={min}, max={max}"
            )));
        }
        (W8TargetCardinality::Range { min, max }, Vec::new())
    } else {
        return Err(LoweringError::native(
            "destroy_targets target_schema keys do not match exact max2 schema",
        ));
    };

    let categories = exact_str_list(
        require_field(target_schema, "categories", "target_schema")?,
        "categories",
    )?;
    let zones = exact_str_list(require_field(target_schema, "zones", "target_schema")?, "zones")?;
    if categories != ["permanent"] || zones != ["battlefield"] {
        return Err(LoweringError::native(
            "destroy_targets max2 tail requires permanent targets on the battlefield",
        ));
    }
    let types_any = exact_str_list(
        require_field(target_schema, "types_any", "target_schema")?,
        "types_any",
    )?
    .into_iter()
    .map(str::to_owned)
    .collect::<Vec<_>>();
    if types_any.is_empty() {
        return Err(LoweringError::native(
            "destroy_targets max2 tail requires non-empty `types_any`",
        ));
    }

    Ok(W8DestroyTargetsMax2Spec {
        maximum_targets,
        cardinality,
        types_any,
        colors_none,
    })
}

// ============================================================================
// 6. `draw_each_player` unrepresented scope/binding tail (11 cards)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8DrawEachPlayerRecipientSpec {
    ControllerOpponents,
    ControllerAndOpponents { controller_count: u32 },
    Targets,
    TargetGroupSlot0,
    DeathControllerOpponents,
    ControlsPermanentNamed { name: String },
    CreatureControlDrawQuery,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8DrawEachPlayerTailSpec {
    pub count: u32,
    pub private: bool,
    pub recipient: W8DrawEachPlayerRecipientSpec,
}

pub fn lower_draw_each_player_tail(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<W8DrawEachPlayerTailSpec> {
    require_schema_v6(schema_version, "draw_each_player tail")?;
    if exact_str(require_field(map, "op", "draw_each_player")?, "op")? != "draw_each_player" {
        return Err(LoweringError::native("draw_each_player op mismatch"));
    }
    let count = exact_u32(require_field(map, "count", "draw_each_player")?, "count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "draw_each_player count must be positive",
        ));
    }

    if has_exact_keys(map, DRAW_EACH_SCOPE_KEYS) {
        let scope = exact_str(require_field(map, "scope", "draw_each_player")?, "scope")?;
        if scope != "controller_opponents" {
            return Err(LoweringError::native(format!(
                "unsupported draw_each_player scope `{scope}`"
            )));
        }
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private: false,
            recipient: W8DrawEachPlayerRecipientSpec::ControllerOpponents,
        });
    }

    if has_exact_keys(map, DRAW_EACH_SCOPE_CONTROLLER_COUNT_KEYS) {
        let scope = exact_str(require_field(map, "scope", "draw_each_player")?, "scope")?;
        let controller_count = exact_u32(
            require_field(map, "controller_count", "draw_each_player")?,
            "controller_count",
        )?;
        if scope != "controller_and_opponents" || controller_count == 0 {
            return Err(LoweringError::native(
                "draw_each_player requires scope `controller_and_opponents` and positive controller_count",
            ));
        }
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private: false,
            recipient: W8DrawEachPlayerRecipientSpec::ControllerAndOpponents { controller_count },
        });
    }

    if has_exact_keys(map, DRAW_EACH_PLAYERS_KEYS) {
        let players = exact_str(require_field(map, "players", "draw_each_player")?, "players")?;
        let recipient = match players {
            "$targets" => W8DrawEachPlayerRecipientSpec::Targets,
            "$target_group.target_0" => W8DrawEachPlayerRecipientSpec::TargetGroupSlot0,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported draw_each_player players binding `{other}`"
                )));
            }
        };
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private: false,
            recipient,
        });
    }

    if has_exact_keys(map, DRAW_EACH_PLAYERS_PRIVATE_KEYS) {
        let private = exact_bool(require_field(map, "private", "draw_each_player")?, "private")?;
        let players_obj = require_object(
            require_field(map, "players", "draw_each_player")?,
            "draw_each_player.players",
        )?;
        require_exact_keys(
            players_obj,
            DEATH_CONTROLLER_OPPONENTS_KEYS,
            "draw_each_player.players",
        )?;
        require_version_one(
            require_field(players_obj, "schema_version", "draw_each_player.players")?,
            "draw_each_player.players.schema_version",
        )?;
        if exact_str(
            require_field(players_obj, "kind", "draw_each_player.players")?,
            "kind",
        )? != "death_controller_opponents"
        {
            return Err(LoweringError::native(
                "draw_each_player.players object requires kind `death_controller_opponents`",
            ));
        }
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private,
            recipient: W8DrawEachPlayerRecipientSpec::DeathControllerOpponents,
        });
    }

    if has_exact_keys(map, DRAW_EACH_CONTROLS_NAMED_KEYS) {
        let name = exact_nonempty_str(
            require_field(map, "controls_permanent_named", "draw_each_player")?,
            "controls_permanent_named",
        )?
        .to_owned();
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private: false,
            recipient: W8DrawEachPlayerRecipientSpec::ControlsPermanentNamed { name },
        });
    }

    if has_exact_keys(map, DRAW_EACH_CREATURE_QUERY_KEYS) {
        let private = exact_bool(require_field(map, "private", "draw_each_player")?, "private")?;
        let _query = require_object(
            require_field(map, "creature_control_draw_query", "draw_each_player")?,
            "creature_control_draw_query",
        )?;
        return Ok(W8DrawEachPlayerTailSpec {
            count,
            private,
            recipient: W8DrawEachPlayerRecipientSpec::CreatureControlDrawQuery,
        });
    }

    Err(LoweringError::native(
        "draw_each_player keys do not match any admitted tail schema",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn chosen_color_tail_lowers_fixed_alt_and_rejects_v5() {
        let output = json!({
            "amount": 1,
            "fixed_alternative": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1},
            "kind": "source_chosen_color_mana",
            "restriction": null,
            "schema_version": 1
        });
        let descriptor = json!({
            "handler_id": CHOSEN_COLOR_HANDLER_ID,
            "event": "activate",
            "schema_version": 1,
            "ability": {
                "costs": {
                    "ability_id": "ab3",
                    "cost_text": "{T}",
                    "effect_text": "Add {W} or one mana of the chosen color.",
                    "life_payment": 0,
                    "line_index": 2,
                    "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
                    "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}],
                    "oracle_line": "{T}: Add {W} or one mana of the chosen color.",
                    "sacrifice_source": false,
                    "tap_source": true
                },
                "output": output
            }
        });
        let raw_val = json!({"dynamic_mana_output": descriptor["ability"]["output"]});
        let raw = raw_val.as_object().expect("raw object");
        let spec = lower_chosen_color_tail(6, &descriptor, raw).expect("valid fixed-alt");
        assert_eq!(spec.mode, W8ChosenColorOutputMode::FixedOrChosenColor);
        assert_eq!(spec.amount, 1);
        assert!(spec.fixed_alternative.is_some());
        assert!(lower_chosen_color_tail(5, &descriptor, raw).is_err());
    }

    #[test]
    fn color_set_authority_tail_lowers_linked_graveyard_and_rejects_extra_key() {
        let ability = json!({
            "ability_id": "ab4",
            "cost_text": "{T}",
            "effect_text": "Add one mana of any of the exiled cards' colors.",
            "life_payment": 0,
            "line_index": 3,
            "linked_exile_pair": "ability-exile:96e4e0cf9dbccdf955f128ad",
            "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "oracle_line": "{T}: Add one mana of any of the exiled cards' colors.",
            "query": null,
            "relation": "linked_graveyard_exile",
            "sacrifice_source": false,
            "selection": "choose_one",
            "tap_source": true
        });
        let descriptor = json!({
            "handler_id": LINKED_GRAVEYARD_COLORS_HANDLER_ID,
            "event": "activate",
            "schema_version": 1,
            "ability": ability
        });
        let raw_val = json!({"color_set_mana_output": descriptor["ability"]});
        let raw = raw_val.as_object().expect("raw object");
        let spec = lower_color_set_authority_tail(6, &descriptor, raw).expect("linked colors");
        assert_eq!(spec.kind, W8ColorSetAuthorityKind::LinkedGraveyardColors);
        assert_eq!(spec.selection, W8ColorSetSelection::ChooseOne);

        let mut bad_desc = descriptor.clone();
        bad_desc["ability"]["unexpected"] = json!(true);
        let bad_raw = json!({"color_set_mana_output": bad_desc["ability"]});
        assert!(lower_color_set_authority_tail(6, &bad_desc, bad_raw.as_object().unwrap()).is_err());
    }

    #[test]
    fn mana_restriction_tail_parses_composite_and_public_quantity() {
        let dyn_out = json!({
            "amount": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
            },
            "colors": ["B", "G", "R", "U", "W"],
            "kind": "public_quantity_mana",
            "restriction": "creature_four_or_x",
            "schema_version": 1,
            "selection": "choose_one"
        });
        let spec = lower_mana_restriction_tail(
            6,
            &json!("creature_four_or_x"),
            true,
            Some(&dyn_out),
            None,
        )
        .expect("public quantity");
        assert_eq!(spec.restriction, W8ManaSpendRestrictionSpec::CreatureFourOrX);
        assert!(spec.public_quantity.is_some());

        let comp = parse_mana_spend_restriction_str(
            "mana-restriction-v1|spell.subtypes_any=demon,spirit|spell.types_any=instant,sorcery",
        )
        .expect("composite restriction");
        assert!(matches!(comp, W8ManaSpendRestrictionSpec::Clauses { .. }));
        assert!(parse_mana_spend_restriction_str("mana-restriction-v1|unknown=foo").is_err());
    }

    #[test]
    fn exile_and_destroy_tails_enforce_exact_keys_and_cardinality() {
        let exile_val = json!({
            "op": "exile_permanent",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        });
        let exile_spec =
            lower_exile_permanent_tail(6, exile_val.as_object().unwrap()).expect("source attachment");
        assert!(matches!(exile_spec, W8ExilePermanentTargetRef::SourceAttachment { .. }));

        let destroy_val = json!({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2});
        let target_val = json!({"categories": ["permanent"], "min": 1, "max": 2, "types_any": ["artifact", "enchantment"], "zones": ["battlefield"]});
        let destroy_spec = lower_destroy_targets_max2_spec(
            6,
            destroy_val.as_object().unwrap(),
            target_val.as_object().unwrap(),
        )
        .expect("destroy max2 range");
        assert_eq!(destroy_spec.cardinality, W8TargetCardinality::Range { min: 1, max: 2 });

        let bad_target = json!({"categories": ["permanent"], "count": 3, "types_any": ["land"], "zones": ["battlefield"]});
        assert!(lower_destroy_targets_max2_spec(
            6,
            destroy_val.as_object().unwrap(),
            bad_target.as_object().unwrap()
        )
        .is_err());
    }

    #[test]
    fn draw_each_player_tail_lowers_all_mined_scopes_and_rejects_unknown() {
        let opp = json!({"count": 1, "op": "draw_each_player", "scope": "controller_opponents"});
        let s1 = lower_draw_each_player_tail(6, opp.as_object().unwrap()).expect("opponents");
        assert_eq!(s1.recipient, W8DrawEachPlayerRecipientSpec::ControllerOpponents);

        let death = json!({
            "count": 1,
            "op": "draw_each_player",
            "players": {"kind": "death_controller_opponents", "schema_version": 1},
            "private": true
        });
        let s2 = lower_draw_each_player_tail(6, death.as_object().unwrap()).expect("death opponents");
        assert_eq!(s2.recipient, W8DrawEachPlayerRecipientSpec::DeathControllerOpponents);
        assert!(s2.private);

        let bad = json!({"count": 1, "op": "draw_each_player", "scope": "mystery_scope"});
        assert!(lower_draw_each_player_tail(6, bad.as_object().unwrap()).is_err());
    }
}
