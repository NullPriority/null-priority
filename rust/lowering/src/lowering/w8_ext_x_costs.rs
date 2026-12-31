//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile submodule for printed `{X}` spell costs and
//! activated-ability `announced_x_symbols` costs.
//!
//! Covers both mined families from `np_project_v6_wave7_final/results.jsonl`
//! joined against `corpus_enriched_jsonl`:
//! - `Printed X lacks a closed native amount and fixed target shape`
//!   (80 commander-legal cards: 67 single-X, 11 double-X, 2 triple-X;
//!   78 `graveyard`, 2 `exile`; 28 `count_parameter` [24 exact / 4 up_to],
//!   8 `announced_mana_value_limit` [*Spell Blast*, *Spell Burst*,
//!   *Stir the Grave*, *Disembowel*, *Dominate*, *Repeal*,
//!   *March of Otherworldly Light*, *Entrancing Melody*],
//!   7 `damage_allocation` [*Rock Slide*, *Conflagrate*, *Hail of Arrows*,
//!   *Rolling Thunder*, *Aurelia's Fury*, *Meteor Shower*,
//!   *Ghired's Belligerence*]).
//! - `announced_x_symbols`
//!   (61 commander-legal cards, 64 `abilities[].costs` entries:
//!   50 `{x=1, min=None}`, 11 `{x=2, min=None}`, 1 `{x=1, min=1}`
//!   [*Lair of the Hydra*], 1 `{x=2, min=1}` [*Gogo, Master of Mimicry*],
//!   1 `{x=3, min=None}`; plus 1 granted fragment
//!   [*Lavaclaw Reaches*, `schema_version=7`]).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `mod w8_ext_x_costs;`
//! 2. In `rust/rules-runtime/src/game/lowering/costs.rs` (`printed_x_units`,
//!    line ~1436):
//!      When `ctx.schema_version >= 6` and the spell uses `count_parameter`,
//!      `announced_mana_value_limit`, `damage_allocation`, or `x_count > 1`
//!      without legacy `declared_amount`, validate via:
//!      `super::w8_ext_x_costs::parse_printed_x_spell_cost_spec(ctx.schema_version, complex_symbols, destination, capability_deps, ability.target_schema.as_ref())`
//! 3. In `rust/rules-runtime/src/game/lowering/activations.rs`
//!    (`announced_x_symbols` rejection, line ~2496):
//!      When `ctx.schema_version >= 6` and `raw.get("announced_x_symbols")` is
//!      non-null, lower via:
//!      `super::w8_ext_x_costs::parse_announced_x_activation_cost(ctx.schema_version, raw)`
//!      and for catalogless granted ability fragments via:
//!      `super::w8_ext_x_costs::parse_granted_announced_x_fragment(ctx.schema_version, raw)`.
//! 4. In `artifacts/cost.rs` & `artifacts/activation.rs`:
//!      Attach optional `announced_x_symbols: u16` / `announced_x_minimum: Option<u16>`
//!      fields on `ActivationCost` and wire `PrintedXTargetShape` onto stack
//!      spell resolution once runtime semantics are enabled.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::cast_permissions::has_exact_keys;
use super::context::{LoweringResult, exact_i32, exact_str, exact_u16, exact_u32, err};
use _np_rules_native::game::artifacts::action_targets::TargetCount;
use _np_rules_native::game::artifacts::{ManaCost, TargetDivisionTotal};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_X_SCHEMA_VERSION: u16 = 6;

const MANA_ALL_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];
const MANA_COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const COUNT_PARAMETER_KEYS: [&str; 3] = ["parameter", "schema_version", "selection"];
const AMVL_KEYS_WITH_SCOPE: [&str; 4] = ["comparison", "parameter", "schema_version", "scope"];
const AMVL_KEYS_NO_SCOPE: [&str; 3] = ["comparison", "parameter", "schema_version"];
const DAMAGE_ALLOC_KEYS: [&str; 2] = ["amount", "schema_version"];
const DAMAGE_ALLOC_AMOUNT_KEYS: [&str; 3] = ["double_from", "increment", "kind"];
const MULTIKICKER_TARGET_COST_KEYS: [&str; 3] = ["instance_id", "requirements", "schema_version"];

const ANNOUNCED_X_COST_BASE_KEYS: &[&str] = &[
    "announced_x_symbols",
    "choices",
    "complex_symbols",
    "discard_source",
    "energy_payment",
    "exile_source",
    "life_payment",
    "loyalty_delta",
    "mana",
    "sacrifice_source",
    "source_counter_removal_cost",
    "tap_source",
    "text",
    "uncompiled_costs",
    "untap_source",
];
const ANNOUNCED_X_COST_OPTIONAL_KEYS: &[&str] = &["announced_x_minimum", "activation_limit"];

const GRANTED_ANNOUNCED_X_FRAGMENT_KEYS: &[&str] = &[
    "ability_id",
    "announced_x_symbols",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "mana",
    "mana_ability",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
];

// ---------------------------------------------------------------------------
// Shared strict helpers
// ---------------------------------------------------------------------------

use super::context::require_v6_version as require_v6;

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_bool(value: &Value, label: &str) -> LoweringResult<bool> {
    value
        .as_bool()
        .ok_or_else(|| err(format!("{label} must be a boolean")))
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut want = expected.to_vec();
        want.sort_unstable();
        return Err(err(format!(
            "{label} has unexpected key set: got {got:?}, expected {want:?}"
        )));
    }
    Ok(())
}

fn expect_allowed_keys(
    map: &Map<String, Value>,
    required: &[&str],
    optional: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} is missing required key `{key}`")));
        }
    }
    for key in map.keys() {
        let k = key.as_str();
        if !required.contains(&k) && !optional.contains(&k) {
            return Err(err(format!("{label} contains unexpected key `{k}`")));
        }
    }
    Ok(())
}

fn parse_exact_mana_map(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &MANA_ALL_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in MANA_COLOR_KEYS.iter().enumerate() {
        colored[idx] = exact_u16(&map[*key], &format!("{label}.{key}"))?;
    }
    Ok(ManaCost { generic, colored })
}

fn parse_partial_or_empty_mana_map(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    let mut generic = 0u16;
    let mut colored = [0u16; 6];
    for (k, v) in map {
        let amt = exact_u16(v, &format!("{label}.{k}"))?;
        if k == "GENERIC" {
            generic = amt;
        } else if let Some(idx) = MANA_COLOR_KEYS.iter().position(|ck| *ck == k.as_str()) {
            colored[idx] = amt;
        } else {
            return Err(err(format!("{label} contains unknown mana key `{k}`")));
        }
    }
    Ok(ManaCost { generic, colored })
}

// ---------------------------------------------------------------------------
// Family A: Printed {X} spell cost & target-shape specs (80 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CountParameterSelection {
    Exact,
    UpTo,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CountParameterSpec {
    pub parameter: String,
    pub schema_version: u16,
    pub selection: CountParameterSelection,
}

impl CountParameterSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.parameter != "x" {
            return Err(err(format!(
                "count_parameter.parameter must be \"x\", got {:?}",
                self.parameter
            )));
        }
        if self.schema_version == 0 {
            return Err(err("count_parameter.schema_version must be >= 1"));
        }
        Ok(())
    }

    /// Lower this count parameter directly to the existing runtime `TargetCount::AnnouncedX`.
    pub fn to_target_count(&self) -> LoweringResult<TargetCount> {
        self.validate()?;
        let count = TargetCount::AnnouncedX {
            minimum: 0,
            coefficient: 1,
            up_to: matches!(self.selection, CountParameterSelection::UpTo),
        };
        count.validate().map_err(err)?;
        Ok(count)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaValueComparison {
    Equal,
    AtMost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedManaValueScope {
    StackSpell,
    OwnGraveyardCreature,
    BattlefieldCreature,
    NonlandPermanent,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedManaValueLimitSpec {
    pub comparison: ManaValueComparison,
    pub parameter: String,
    pub schema_version: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scope: Option<AnnouncedManaValueScope>,
}

impl AnnouncedManaValueLimitSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.parameter != "x" {
            return Err(err(format!(
                "announced_mana_value_limit.parameter must be \"x\", got {:?}",
                self.parameter
            )));
        }
        if self.schema_version == 0 {
            return Err(err(
                "announced_mana_value_limit.schema_version must be >= 1",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageAllocationAmountKind {
    X,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageAllocationAmountSpec {
    pub double_from: Option<String>,
    pub increment: u32,
    pub kind: DamageAllocationAmountKind,
}

impl DamageAllocationAmountSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if let Some(df) = &self.double_from {
            if df.is_empty() {
                return Err(err(
                    "damage_allocation.amount.double_from must be non-empty when set",
                ));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageAllocationSpec {
    pub amount: DamageAllocationAmountSpec,
    pub schema_version: u16,
}

impl DamageAllocationSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version == 0 {
            return Err(err("damage_allocation.schema_version must be >= 1"));
        }
        self.amount.validate()
    }

    /// Lower this announced-X damage allocation to the existing runtime `TargetDivisionTotal::AnnouncedX`.
    pub fn to_target_division_total(&self) -> LoweringResult<TargetDivisionTotal> {
        self.validate()?;
        let double_from = match &self.amount.double_from {
            None => None,
            Some(raw) => {
                let threshold = raw.parse::<u32>().map_err(|_| {
                    err(format!(
                        "damage_allocation.amount.double_from {raw:?} is not a positive u32 threshold"
                    ))
                })?;
                if threshold == 0 {
                    return Err(err(
                        "damage_allocation.amount.double_from must be >= 1 when set",
                    ));
                }
                if self.amount.increment != 0 {
                    return Err(err(
                        "damage_allocation.amount cannot combine double_from with a nonzero increment",
                    ));
                }
                Some(threshold)
            }
        };
        Ok(TargetDivisionTotal::AnnouncedX {
            increment: self.amount.increment,
            double_from,
        })
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultikickerTargetCostSpec {
    pub instance_id: String,
    pub requirements: ManaCost,
    pub schema_version: u16,
}

impl MultikickerTargetCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.instance_id.trim().is_empty() {
            return Err(err("multikicker_target_cost.instance_id must be non-empty"));
        }
        if self.schema_version == 0 {
            return Err(err("multikicker_target_cost.schema_version must be >= 1"));
        }
        Ok(())
    }
}

pub fn parse_multikicker_target_cost(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MultikickerTargetCostSpec> {
    require_v6(schema_version, "multikicker_target_cost")?;
    let map = expect_obj(value, "multikicker_target_cost")?;
    expect_exact_keys(map, &MULTIKICKER_TARGET_COST_KEYS, "multikicker_target_cost")?;
    let spec = MultikickerTargetCostSpec {
        instance_id: exact_str(&map["instance_id"], "multikicker_target_cost.instance_id")?
            .to_string(),
        requirements: parse_exact_mana_map(
            &map["requirements"],
            "multikicker_target_cost.requirements",
        )?,
        schema_version: exact_u16(
            &map["schema_version"],
            "multikicker_target_cost.schema_version",
        )?,
    };
    spec.validate()?;
    Ok(spec)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PrintedXResolutionDestination {
    Graveyard,
    Exile,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum PrintedXTargetShape {
    FixedTargets,
    AnnouncedCountParameter(CountParameterSpec),
    AnnouncedManaValueLimit(AnnouncedManaValueLimitSpec),
    DamageAllocation(DamageAllocationSpec),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedXSpellCostSpec {
    pub schema_version: u16,
    pub x_units: u16,
    pub destination: PrintedXResolutionDestination,
    pub has_declared_amount_capability: bool,
    pub target_shape: PrintedXTargetShape,
}

impl PrintedXSpellCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "PrintedXSpellCostSpec")?;
        if self.x_units == 0 {
            return Err(err("PrintedXSpellCostSpec.x_units must be >= 1"));
        }
        match &self.target_shape {
            PrintedXTargetShape::FixedTargets => Ok(()),
            PrintedXTargetShape::AnnouncedCountParameter(spec) => spec.validate(),
            PrintedXTargetShape::AnnouncedManaValueLimit(spec) => spec.validate(),
            PrintedXTargetShape::DamageAllocation(spec) => spec.validate(),
        }
    }
}

/// Parse printed `{X}` units for schema v6+, supporting `{X}`, `{X}{X}`, and `{X}{X}{X}`
/// while rejecting `{X}` mixed with hybrid/twobrid/Phyrexian/snow symbols.
pub fn parse_printed_x_units_v6(
    schema_version: u16,
    complex_symbols: &[String],
) -> LoweringResult<u16> {
    require_v6(schema_version, "printed_x_units")?;
    let x_count = complex_symbols.iter().filter(|s| s.as_str() == "X").count();
    if x_count == 0 {
        return Err(err("printed_x_units requires at least one \"X\" symbol"));
    }
    if x_count != complex_symbols.len() {
        return Err(err(
            "Printed {X} combined with hybrid/twobrid/Phyrexian/snow symbols is not yet supported in CostSpec",
        ));
    }
    u16::try_from(x_count).map_err(|_| err("Printed X count exceeds supported u16 range"))
}

pub fn parse_count_parameter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CountParameterSpec> {
    require_v6(schema_version, "count_parameter")?;
    let map = expect_obj(value, "count_parameter")?;
    expect_exact_keys(map, &COUNT_PARAMETER_KEYS, "count_parameter")?;
    let parameter = exact_str(&map["parameter"], "count_parameter.parameter")?.to_string();
    let sv = exact_u16(&map["schema_version"], "count_parameter.schema_version")?;
    let selection = match exact_str(&map["selection"], "count_parameter.selection")? {
        "exact" => CountParameterSelection::Exact,
        "up_to" => CountParameterSelection::UpTo,
        other => {
            return Err(err(format!(
                "count_parameter.selection has unsupported value {other:?}"
            )));
        }
    };
    let spec = CountParameterSpec {
        parameter,
        schema_version: sv,
        selection,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_announced_mana_value_limit(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AnnouncedManaValueLimitSpec> {
    require_v6(schema_version, "announced_mana_value_limit")?;
    let map = expect_obj(value, "announced_mana_value_limit")?;
    if map.contains_key("scope") {
        expect_exact_keys(map, &AMVL_KEYS_WITH_SCOPE, "announced_mana_value_limit")?;
    } else {
        expect_exact_keys(map, &AMVL_KEYS_NO_SCOPE, "announced_mana_value_limit")?;
    }
    let comparison = match exact_str(&map["comparison"], "announced_mana_value_limit.comparison")? {
        "equal" => ManaValueComparison::Equal,
        "at_most" => ManaValueComparison::AtMost,
        other => {
            return Err(err(format!(
                "announced_mana_value_limit.comparison has unsupported value {other:?}"
            )));
        }
    };
    let parameter =
        exact_str(&map["parameter"], "announced_mana_value_limit.parameter")?.to_string();
    let sv = exact_u16(
        &map["schema_version"],
        "announced_mana_value_limit.schema_version",
    )?;
    let scope = match map.get("scope") {
        None => None,
        Some(v) => Some(match exact_str(v, "announced_mana_value_limit.scope")? {
            "stack_spell" => AnnouncedManaValueScope::StackSpell,
            "own_graveyard_creature" => AnnouncedManaValueScope::OwnGraveyardCreature,
            "battlefield_creature" => AnnouncedManaValueScope::BattlefieldCreature,
            "nonland_permanent" => AnnouncedManaValueScope::NonlandPermanent,
            other => {
                return Err(err(format!(
                    "announced_mana_value_limit.scope has unsupported value {other:?}"
                )));
            }
        }),
    };
    let spec = AnnouncedManaValueLimitSpec {
        comparison,
        parameter,
        schema_version: sv,
        scope,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_damage_allocation_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageAllocationSpec> {
    require_v6(schema_version, "damage_allocation")?;
    let map = expect_obj(value, "damage_allocation")?;
    expect_exact_keys(map, &DAMAGE_ALLOC_KEYS, "damage_allocation")?;
    let sv = exact_u16(&map["schema_version"], "damage_allocation.schema_version")?;
    let amt_map = expect_obj(&map["amount"], "damage_allocation.amount")?;
    expect_exact_keys(
        amt_map,
        &DAMAGE_ALLOC_AMOUNT_KEYS,
        "damage_allocation.amount",
    )?;
    let double_from = match &amt_map["double_from"] {
        Value::Null => None,
        Value::Number(_) => {
            let threshold = exact_u32(
                &amt_map["double_from"],
                "damage_allocation.amount.double_from",
            )?;
            if threshold == 0 {
                return Err(err(
                    "damage_allocation.amount.double_from must be >= 1 when set",
                ));
            }
            Some(threshold.to_string())
        }
        other => Some(exact_str(other, "damage_allocation.amount.double_from")?.to_string()),
    };
    let increment = exact_u32(&amt_map["increment"], "damage_allocation.amount.increment")?;
    let kind = match exact_str(&amt_map["kind"], "damage_allocation.amount.kind")? {
        "x" => DamageAllocationAmountKind::X,
        other => {
            return Err(err(format!(
                "damage_allocation.amount.kind has unsupported value {other:?}"
            )));
        }
    };
    let spec = DamageAllocationSpec {
        amount: DamageAllocationAmountSpec {
            double_from,
            increment,
            kind,
        },
        schema_version: sv,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_printed_x_spell_cost_spec(
    schema_version: u16,
    complex_symbols: &[String],
    destination: &str,
    capability_dependencies: &[String],
    target_schema: Option<&Value>,
) -> LoweringResult<PrintedXSpellCostSpec> {
    require_v6(schema_version, "printed_x_spell_cost")?;
    let x_units = parse_printed_x_units_v6(schema_version, complex_symbols)?;
    let dest = match destination {
        "graveyard" => PrintedXResolutionDestination::Graveyard,
        "exile" => PrintedXResolutionDestination::Exile,
        other => {
            return Err(err(format!(
                "printed_x_spell_cost destination must be \"graveyard\" or \"exile\", got {other:?}"
            )));
        }
    };
    let has_declared_amount_capability = capability_dependencies.iter().any(|c| {
        c == "quantity_expression.declared_effect_amount"
            || c == "target.cardinality.mana_announced_x"
            || c == "target.mana_value.announced_cast_x_equal"
            || c == "damage.batch.announced_variable_allocation"
    });
    let target_shape = match target_schema.and_then(Value::as_object) {
        Some(obj) if obj.contains_key("count_parameter") => {
            if obj.contains_key("announced_mana_value_limit")
                || obj.contains_key("damage_allocation")
            {
                return Err(err(
                    "printed_x_spell_cost target schema cannot combine multiple X-parameterized shapes",
                ));
            }
            PrintedXTargetShape::AnnouncedCountParameter(parse_count_parameter_spec(
                schema_version,
                &obj["count_parameter"],
            )?)
        }
        Some(obj) if obj.contains_key("announced_mana_value_limit") => {
            if obj.contains_key("damage_allocation") {
                return Err(err(
                    "printed_x_spell_cost target schema cannot combine announced_mana_value_limit with damage_allocation",
                ));
            }
            PrintedXTargetShape::AnnouncedManaValueLimit(parse_announced_mana_value_limit(
                schema_version,
                &obj["announced_mana_value_limit"],
            )?)
        }
        Some(obj) if obj.contains_key("damage_allocation") => {
            PrintedXTargetShape::DamageAllocation(parse_damage_allocation_spec(
                schema_version,
                &obj["damage_allocation"],
            )?)
        }
        _ => PrintedXTargetShape::FixedTargets,
    };
    let spec = PrintedXSpellCostSpec {
        schema_version,
        x_units,
        destination: dest,
        has_declared_amount_capability,
        target_shape,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family B: Activated ability `announced_x_symbols` specs (61 cards / 64 abs)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedXActivationLimit {
    ExhaustOnce,
    OncePerTurn,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXActivationCostSpec {
    pub schema_version: u16,
    pub announced_x_symbols: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x_minimum: Option<u16>,
    pub mana: ManaCost,
    pub tap_source: bool,
    pub untap_source: bool,
    pub sacrifice_source: bool,
    pub discard_source: bool,
    pub exile_source: bool,
    pub life_payment: u32,
    pub energy_payment: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub loyalty_delta: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_counter_removal_cost: Option<Value>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub choices: Vec<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activation_limit: Option<AnnouncedXActivationLimit>,
    pub text: String,
}

impl AnnouncedXActivationCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "AnnouncedXActivationCostSpec")?;
        if self.announced_x_symbols == 0 {
            return Err(err("announced_x_symbols must be >= 1"));
        }
        if let Some(min_x) = self.announced_x_minimum {
            if min_x == 0 {
                return Err(err("announced_x_minimum must be >= 1 when present"));
            }
        }
        if self.tap_source && self.untap_source {
            return Err(err(
                "announced_x activation cost cannot set both tap_source and untap_source",
            ));
        }
        if self.text.trim().is_empty() {
            return Err(err("announced_x activation cost text must be non-empty"));
        }
        for (idx, ch) in self.choices.iter().enumerate() {
            let obj = expect_obj(ch, &format!("announced_x.choices[{idx}]"))?;
            if !obj.contains_key("k") || !obj.contains_key("n") || !obj.contains_key("q") {
                return Err(err(format!(
                    "announced_x.choices[{idx}] must contain keys `k`, `n`, and `q`"
                )));
            }
            let _ = exact_str(&obj["k"], &format!("announced_x.choices[{idx}].k"))?;
            let n = exact_u32(&obj["n"], &format!("announced_x.choices[{idx}].n"))?;
            if n == 0 {
                return Err(err(format!("announced_x.choices[{idx}].n must be >= 1")));
            }
        }
        Ok(())
    }
}

pub fn parse_announced_x_activation_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<AnnouncedXActivationCostSpec> {
    require_v6(schema_version, "announced_x_symbols")?;
    expect_allowed_keys(
        map,
        ANNOUNCED_X_COST_BASE_KEYS,
        ANNOUNCED_X_COST_OPTIONAL_KEYS,
        "announced_x_cost",
    )?;

    let complex_symbols = map["complex_symbols"]
        .as_array()
        .ok_or_else(|| err("announced_x_cost.complex_symbols must be an array"))?;
    if !complex_symbols.is_empty() {
        return Err(err(
            "announced_x_cost.complex_symbols must be empty in closed v6 lowering",
        ));
    }
    let uncompiled_costs = map["uncompiled_costs"]
        .as_array()
        .ok_or_else(|| err("announced_x_cost.uncompiled_costs must be an array"))?;
    if !uncompiled_costs.is_empty() {
        return Err(err(
            "announced_x_cost.uncompiled_costs must be empty in closed v6 lowering",
        ));
    }

    let announced_x_symbols = exact_u16(
        &map["announced_x_symbols"],
        "announced_x_cost.announced_x_symbols",
    )?;
    let announced_x_minimum = match map.get("announced_x_minimum") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u16(v, "announced_x_cost.announced_x_minimum")?),
    };
    let mana = parse_exact_mana_map(&map["mana"], "announced_x_cost.mana")?;
    let tap_source = expect_bool(&map["tap_source"], "announced_x_cost.tap_source")?;
    let untap_source = expect_bool(&map["untap_source"], "announced_x_cost.untap_source")?;
    let sacrifice_source = expect_bool(
        &map["sacrifice_source"],
        "announced_x_cost.sacrifice_source",
    )?;
    let discard_source = expect_bool(&map["discard_source"], "announced_x_cost.discard_source")?;
    let exile_source = expect_bool(&map["exile_source"], "announced_x_cost.exile_source")?;
    let life_payment = exact_u32(&map["life_payment"], "announced_x_cost.life_payment")?;
    let energy_payment = exact_u32(&map["energy_payment"], "announced_x_cost.energy_payment")?;
    let loyalty_delta = match &map["loyalty_delta"] {
        Value::Null => None,
        v => Some(exact_i32(v, "announced_x_cost.loyalty_delta")?),
    };
    let source_counter_removal_cost = match &map["source_counter_removal_cost"] {
        Value::Null => None,
        v => {
            let _ = expect_obj(v, "announced_x_cost.source_counter_removal_cost")?;
            Some(v.clone())
        }
    };
    let choices = map["choices"]
        .as_array()
        .ok_or_else(|| err("announced_x_cost.choices must be an array"))?
        .clone();
    let activation_limit = match map.get("activation_limit") {
        None | Some(Value::Null) => None,
        Some(v) => Some(match exact_str(v, "announced_x_cost.activation_limit")? {
            "exhaust_once" => AnnouncedXActivationLimit::ExhaustOnce,
            "once_per_turn" => AnnouncedXActivationLimit::OncePerTurn,
            other => {
                return Err(err(format!(
                    "announced_x_cost.activation_limit has unsupported value {other:?}"
                )));
            }
        }),
    };
    let text = exact_str(&map["text"], "announced_x_cost.text")?.to_string();

    let spec = AnnouncedXActivationCostSpec {
        schema_version,
        announced_x_symbols,
        announced_x_minimum,
        mana,
        tap_source,
        untap_source,
        sacrifice_source,
        discard_source,
        exile_source,
        life_payment,
        energy_payment,
        loyalty_delta,
        source_counter_removal_cost,
        choices,
        activation_limit,
        text,
    };
    spec.validate()?;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantedAnnouncedXFragmentSpec {
    pub ability_id: String,
    pub announced_x_symbols: u16,
    pub cost_text: String,
    pub effect_text: String,
    pub fixed_mana_outputs: Vec<Value>,
    pub mana: ManaCost,
    pub mana_ability: bool,
    pub schema_version: u16,
    pub semantic_key: String,
    pub sorcery_speed: bool,
    pub tap_source: bool,
}

impl GrantedAnnouncedXFragmentSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "GrantedAnnouncedXFragmentSpec")?;
        if self.ability_id.is_empty() {
            return Err(err("granted_announced_x.ability_id must be non-empty"));
        }
        if self.announced_x_symbols == 0 {
            return Err(err("granted_announced_x.announced_x_symbols must be >= 1"));
        }
        if self.cost_text.is_empty() || self.effect_text.is_empty() {
            return Err(err(
                "granted_announced_x cost_text and effect_text must be non-empty",
            ));
        }
        if self.semantic_key.is_empty() {
            return Err(err("granted_announced_x.semantic_key must be non-empty"));
        }
        Ok(())
    }
}

pub fn parse_granted_announced_x_fragment(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<GrantedAnnouncedXFragmentSpec> {
    require_v6(schema_version, "granted_announced_x_fragment")?;
    expect_exact_keys(
        map,
        GRANTED_ANNOUNCED_X_FRAGMENT_KEYS,
        "granted_announced_x_fragment",
    )?;
    let spec = GrantedAnnouncedXFragmentSpec {
        ability_id: exact_str(&map["ability_id"], "granted_announced_x.ability_id")?.to_string(),
        announced_x_symbols: exact_u16(
            &map["announced_x_symbols"],
            "granted_announced_x.announced_x_symbols",
        )?,
        cost_text: exact_str(&map["cost_text"], "granted_announced_x.cost_text")?.to_string(),
        effect_text: exact_str(&map["effect_text"], "granted_announced_x.effect_text")?.to_string(),
        fixed_mana_outputs: map["fixed_mana_outputs"]
            .as_array()
            .ok_or_else(|| err("granted_announced_x.fixed_mana_outputs must be an array"))?
            .clone(),
        mana: parse_partial_or_empty_mana_map(&map["mana"], "granted_announced_x.mana")?,
        mana_ability: expect_bool(&map["mana_ability"], "granted_announced_x.mana_ability")?,
        schema_version: exact_u16(&map["schema_version"], "granted_announced_x.schema_version")?,
        semantic_key: exact_str(&map["semantic_key"], "granted_announced_x.semantic_key")?
            .to_string(),
        sorcery_speed: expect_bool(&map["sorcery_speed"], "granted_announced_x.sorcery_speed")?,
        tap_source: expect_bool(&map["tap_source"], "granted_announced_x.tap_source")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn printed_x_spell_blast_and_gridlock_v6_and_gate() {
        let syms = vec!["X".to_string()];

        // Pre-v6 must reject
        let err_v5 = parse_printed_x_spell_cost_spec(5, &syms, "graveyard", &[], None);
        assert!(err_v5.is_err());

        // Spell Blast: announced_mana_value_limit {comparison: equal, scope: stack_spell}
        let sb_target = json!({
            "announced_mana_value_limit": {
                "comparison": "equal",
                "parameter": "x",
                "schema_version": 8,
                "scope": "stack_spell"
            },
            "categories": ["spell"],
            "count": 1,
            "source_exclusion": true,
            "zones": ["stack"]
        });
        let sb = parse_printed_x_spell_cost_spec(
            6,
            &syms,
            "graveyard",
            &[
                "stack.counter.effect".to_string(),
                "target.mana_value.announced_cast_x_equal".to_string(),
            ],
            Some(&sb_target),
        )
        .expect("Spell Blast shape should parse");
        assert_eq!(sb.x_units, 1);
        assert!(sb.has_declared_amount_capability);
        assert_eq!(
            sb.target_shape,
            PrintedXTargetShape::AnnouncedManaValueLimit(AnnouncedManaValueLimitSpec {
                comparison: ManaValueComparison::Equal,
                parameter: "x".to_string(),
                schema_version: 8,
                scope: Some(AnnouncedManaValueScope::StackSpell),
            })
        );

        // Gridlock: count_parameter {parameter: x, schema_version: 1, selection: exact}
        let gl_target = json!({
            "categories": ["permanent"],
            "count_parameter": {
                "parameter": "x",
                "schema_version": 1,
                "selection": "exact"
            },
            "types_none": ["land"],
            "zones": ["battlefield"]
        });
        let gl = parse_printed_x_spell_cost_spec(
            6,
            &["X".to_string(), "X".to_string()],
            "exile",
            &["target.cardinality.mana_announced_x".to_string()],
            Some(&gl_target),
        )
        .expect("Double-X exile count_parameter should parse");
        assert_eq!(gl.x_units, 2);
        assert_eq!(gl.destination, PrintedXResolutionDestination::Exile);
        assert_eq!(
            gl.target_shape,
            PrintedXTargetShape::AnnouncedCountParameter(CountParameterSpec {
                parameter: "x".to_string(),
                schema_version: 1,
                selection: CountParameterSelection::Exact,
            })
        );
    }

    #[test]
    fn printed_x_damage_allocation_and_mixed_symbols_rejected() {
        let meteor_target = json!({
            "damage_allocation": {
                "amount": {
                    "double_from": null,
                    "increment": 1,
                    "kind": "x"
                },
                "schema_version": 2
            },
            "groups": []
        });
        let spec = parse_printed_x_spell_cost_spec(
            6,
            &["X".to_string()],
            "graveyard",
            &["damage.batch.announced_variable_allocation".to_string()],
            Some(&meteor_target),
        )
        .expect("Meteor Shower damage_allocation should parse");
        assert_eq!(
            spec.target_shape,
            PrintedXTargetShape::DamageAllocation(DamageAllocationSpec {
                amount: DamageAllocationAmountSpec {
                    double_from: None,
                    increment: 1,
                    kind: DamageAllocationAmountKind::X,
                },
                schema_version: 2,
            })
        );

        // Mixed X + Phyrexian symbol must fail closed
        assert!(parse_printed_x_units_v6(6, &["X".to_string(), "W/P".to_string()]).is_err());

        // Unknown key in damage_allocation.amount must fail closed
        let bad = json!({
            "amount": {"double_from": null, "increment": 0, "kind": "x", "extra": true},
            "schema_version": 2
        });
        assert!(parse_damage_allocation_spec(6, &bad).is_err());
    }

    #[test]
    fn announced_x_cinder_elemental_jiwari_and_minimum_valid() {
        let cinder = json!({
            "announced_x_symbols": 1,
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0},
            "sacrifice_source": true,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{X}{R}, {T}, Sacrifice this creature",
            "uncompiled_costs": [],
            "untap_source": false
        });
        let ce = parse_announced_x_activation_cost(6, cinder.as_object().unwrap())
            .expect("Cinder Elemental cost should parse");
        assert_eq!(ce.announced_x_symbols, 1);
        assert!(ce.tap_source && ce.sacrifice_source);
        assert_eq!(ce.mana.colored[3], 1); // R

        let jiwari = json!({
            "announced_x_symbols": 1,
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0},
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{X}{R}, {T}",
            "uncompiled_costs": [],
            "untap_source": false
        });
        let jw = parse_announced_x_activation_cost(6, jiwari.as_object().unwrap())
            .expect("Jiwari cost should parse");
        assert_eq!(jw.announced_x_symbols, 1);
        assert!(jw.tap_source && !jw.sacrifice_source);

        // Gogo, Master of Mimicry: announced_x_symbols=2, announced_x_minimum=1
        let gogo = json!({
            "announced_x_minimum": 1,
            "announced_x_symbols": 2,
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{X}{X}, {T}",
            "uncompiled_costs": [],
            "untap_source": false
        });
        let gg = parse_announced_x_activation_cost(6, gogo.as_object().unwrap())
            .expect("Gogo cost should parse");
        assert_eq!(gg.announced_x_symbols, 2);
        assert_eq!(gg.announced_x_minimum, Some(1));
    }

    #[test]
    fn announced_x_rejects_invalid_and_unported_fields() {
        let base = json!({
            "announced_x_symbols": 1,
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{X}, {T}",
            "uncompiled_costs": [],
            "untap_source": false
        });

        // v5 gate
        assert!(parse_announced_x_activation_cost(5, base.as_object().unwrap()).is_err());

        // Zero announced_x_symbols
        let mut zero_x = base.clone();
        zero_x["announced_x_symbols"] = json!(0);
        assert!(parse_announced_x_activation_cost(6, zero_x.as_object().unwrap()).is_err());

        // Non-empty uncompiled_costs
        let mut uncomp = base.clone();
        uncomp["uncompiled_costs"] = json!(["foo"]);
        assert!(parse_announced_x_activation_cost(6, uncomp.as_object().unwrap()).is_err());

        // tap_source && untap_source contradiction
        let mut clash = base.clone();
        clash["untap_source"] = json!(true);
        assert!(parse_announced_x_activation_cost(6, clash.as_object().unwrap()).is_err());

        // Unknown field
        let mut extra = base;
        extra["bogus"] = json!(1);
        assert!(parse_announced_x_activation_cost(6, extra.as_object().unwrap()).is_err());
    }

    #[test]
    fn granted_announced_x_fragment_lavaclaw_reaches() {
        let frag = json!({
            "ability_id": "ability:granted:front:n3",
            "announced_x_symbols": 1,
            "cost_text": "{X}",
            "effect_text": "This creature gets +X/+0 until end of turn.",
            "fixed_mana_outputs": [],
            "mana": {},
            "mana_ability": false,
            "schema_version": 7,
            "semantic_key": "340de307-982a-4b26-9dc0-99113dc766cd:ability:granted:front:n3",
            "sorcery_speed": false,
            "tap_source": false
        });
        let parsed = parse_granted_announced_x_fragment(7, frag.as_object().unwrap())
            .expect("Lavaclaw Reaches granted fragment should parse");
        assert_eq!(parsed.announced_x_symbols, 1);
        assert_eq!(parsed.schema_version, 7);
        assert_eq!(parsed.mana.generic, 0);

        let mut bad = frag;
        bad["unexpected"] = json!(true);
        assert!(parse_granted_announced_x_fragment(7, bad.as_object().unwrap()).is_err());
    }

    #[test]
    fn count_parameter_and_damage_allocation_bridge_to_runtime_types() {
        let exact_cp = json!({"parameter": "x", "schema_version": 1, "selection": "exact"});
        let parsed_exact = parse_count_parameter_spec(6, &exact_cp).unwrap();
        assert_eq!(
            parsed_exact.to_target_count().unwrap(),
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: false,
            }
        );

        let up_to_cp = json!({"parameter": "x", "schema_version": 1, "selection": "up_to"});
        let parsed_up_to = parse_count_parameter_spec(6, &up_to_cp).unwrap();
        assert_eq!(
            parsed_up_to.to_target_count().unwrap(),
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: true,
            }
        );

        let meteor = json!({
            "amount": {"double_from": null, "increment": 1, "kind": "x"},
            "schema_version": 2
        });
        assert_eq!(
            parse_damage_allocation_spec(6, &meteor)
                .unwrap()
                .to_target_division_total()
                .unwrap(),
            TargetDivisionTotal::AnnouncedX {
                increment: 1,
                double_from: None,
            }
        );

        // Real corpus numeric double_from threshold (e.g. double_from: 6)
        let doubled = json!({
            "amount": {"double_from": 6, "increment": 0, "kind": "x"},
            "schema_version": 2
        });
        assert_eq!(
            parse_damage_allocation_spec(6, &doubled)
                .unwrap()
                .to_target_division_total()
                .unwrap(),
            TargetDivisionTotal::AnnouncedX {
                increment: 0,
                double_from: Some(6),
            }
        );

        // Non-numeric double_from and zero double_from must fail closed
        let bad_df = json!({
            "amount": {"double_from": "six", "increment": 0, "kind": "x"},
            "schema_version": 2
        });
        assert!(
            parse_damage_allocation_spec(6, &bad_df)
                .unwrap()
                .to_target_division_total()
                .is_err()
        );
        let zero_df = json!({
            "amount": {"double_from": 0, "increment": 0, "kind": "x"},
            "schema_version": 2
        });
        assert!(parse_damage_allocation_spec(6, &zero_df).is_err());
    }

    #[test]
    fn multikicker_target_cost_comet_storm_and_fail_closed() {
        let comet = json!({
            "instance_id": "front:multikicker:line:1",
            "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
            "schema_version": 1
        });
        assert!(parse_multikicker_target_cost(5, &comet).is_err());
        let parsed = parse_multikicker_target_cost(6, &comet).unwrap();
        assert_eq!(parsed.instance_id, "front:multikicker:line:1");
        assert_eq!(parsed.requirements.generic, 1);
        assert_eq!(parsed.schema_version, 1);

        let mut extra = comet;
        extra["extra"] = json!(true);
        assert!(parse_multikicker_target_cost(6, &extra).is_err());
    }

    #[test]
    fn announced_x_activation_limit_variants_and_amvl_no_scope() {
        let amvl_no_scope = json!({
            "comparison": "at_most",
            "parameter": "x",
            "schema_version": 1
        });
        let parsed_amvl = parse_announced_mana_value_limit(6, &amvl_no_scope).unwrap();
        assert_eq!(parsed_amvl.comparison, ManaValueComparison::AtMost);
        assert_eq!(parsed_amvl.scope, None);

        let mut base = json!({
            "activation_limit": "once_per_turn",
            "announced_x_symbols": 1,
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{X}, {T}",
            "uncompiled_costs": [],
            "untap_source": false
        });
        assert_eq!(
            parse_announced_x_activation_cost(6, base.as_object().unwrap())
                .unwrap()
                .activation_limit,
            Some(AnnouncedXActivationLimit::OncePerTurn)
        );
        base["activation_limit"] = json!("exhaust_once");
        assert_eq!(
            parse_announced_x_activation_cost(6, base.as_object().unwrap())
                .unwrap()
                .activation_limit,
            Some(AnnouncedXActivationLimit::ExhaustOnce)
        );
        base["activation_limit"] = json!("twice_per_turn");
        assert!(parse_announced_x_activation_cost(6, base.as_object().unwrap()).is_err());
    }
}
