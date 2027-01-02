//! Wave 8E (`w8_mana_tap_free`) strict parsers, validators, and typed specs for
//! tap-free activated mana source families blocked by:
//! `"the admitted mana source requires a closed tap price and no result rider"`
//! (72 `blocked_native` commander-legal cards audited in
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`; 5 more
//! cards carry the same finding alongside `blocked_upstream` residuals).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact key validation on
//! every JSON payload, and explicit `schema_version >= 6` gating on every
//! public parser entrypoint.
//!
//! Families covered (72 `blocked_native` cards):
//! - `TapFreeSacrificeManaSpec` (56): tap-free `sacrifice_source` mana sources
//!   (46 sac-only `fixed=1`, 1 sac-only `fixed=5` *Wild Cantor*, 8 sac+mana
//!   `fixed=1` *Coal Golem* / *Attendant* cycle / *Satyr Hedonist* / *Vessel of
//!   Volatility*, 1 sac+mana `fixed=5` triple-color *Verdant Eidolon*).
//! - `TapFreeManaFilterSpec` (12): tap-free mana-paid filters with no sacrifice
//!   or life payment (9 any-color WUBRG *Nomadic Elf* / *Orochi Leafcaller* /
//!   *Prismite* / etc., 2 single-output *Agent of Stromgald* / *Bog Initiate*,
//!   1 two-color *Skyshroud Elf*).
//! - `TapFreeLifeManaSpec` (2): tap-free life-paid mana sources with optional
//!   mana cost (*Treasonous Ogre* `Pay 3 life: Add {R}`, *Blood Celebrant*
//!   `{B}, Pay 1 life: Add one mana of any color`).
//! - `TapFreeManaLimitEotSacrificeSpec` (2): tap-free mana sources with the
//!   `activated-mana-limit-eot-sacrifice-v1` rider (*Farrelite Priest*,
//!   *Initiates of the Ebon Hand*).
//!
//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_mana_tap_free;`
//! 2. In `lowering/activations.rs` (at the `if flags.mana_ability` gate near
//!    line 5082, gated behind `ctx.schema_version >= 6`):
//!      - Call `crate::lowering::w8_mana_tap_free::parse_tap_free_mana_ability(ctx.schema_version, raw, &ability.effects)`
//!        when `!flags.tap_source && !flags.sorcery_speed && ability.target_schema.is_none()`.
//!      - For `TapFreeManaSpec::Filter` and `TapFreeManaSpec::LifePaid`:
//!        admit in `validate_priced_mana_input` (`artifacts/cost.rs`) when
//!        `!cost.tap_source && !cost.sacrifice_source && !cost.exile_source`
//!        and either `mana_is_nonzero(cost.mana)` or `cost.life_payment >= 1`,
//!        with `cost.loyalty_delta.is_none() && cost.crew_power.is_none()`.
//!      - For `TapFreeManaSpec::Sacrifice`:
//!        align with the existing `allow_tap_free_sacrifice_mana` v6 branch and
//!        extend `ManaOutput` if admitting `MultipleOfOneColor` (*Verdant
//!        Eidolon* triple-color output).
//!      - For `TapFreeManaSpec::LimitEotSacrifice`:
//!        wire `ManaActivationLimitEotSacrifice` turn activation counter +
//!        delayed end-of-step sacrifice trigger into `ActivationSpec` /
//!        runtime execution when `threshold` activations occur in one turn.
//! 3. In `artifacts/activation.rs`:
//!      - Optionally add `ManaOutput::MultipleOfOneColor { amount: u32, domain: ManaColorDomain }`
//!        so `TapFreeManaOutput::to_mana_output` converts losslessly for all 72
//!        cards without falling back to `None`.

#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u16, exact_u32,
    mana_color_from_symbol, require_version_one,
    exact_keys as has_exact_keys,
    err,};
use np_card_program::artifacts::{
    ManaBundle, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const LIMIT_EOT_SACRIFICE_OP: &str = "mana_activation_limit_eot_sacrifice";
pub const LIMIT_EOT_SACRIFICE_VERSION: u16 = 1;

const MANA_COST_KEYS: [&str; 7] = ["B", "C", "G", "GENERIC", "R", "U", "W"];
const MANA_BUNDLE_KEYS: [&str; 6] = ["B", "C", "G", "R", "U", "W"];
const FIXED_OUTPUT_ENTRY_KEYS: [&str; 1] = ["bundle"];
const LIMIT_EOT_EFFECT_KEYS: [&str; 5] = [
    "cost_text",
    "mana_activation_limit_eot_sacrifice_version",
    "mana_color",
    "op",
    "threshold",
];

// ---------------------------------------------------------------------------
// Typed specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "value",
    deny_unknown_fields
)]
pub enum TapFreeManaOutput {
    /// Single exact mana bundle (e.g. `{C}`, `{B}`, `{R}{R}{R}`, `{W}{U}{B}{R}{G}`).
    FixedBundle(ManaBundle),
    /// One mana chosen from a strictly sorted, non-empty color domain (e.g. any
    /// color WUBRG or `{R}` or `{W}`).
    OneFrom(ManaColorDomain),
    /// `amount >= 2` mana of a single color chosen from a strictly sorted,
    /// non-empty color domain (e.g. three mana of any one color).
    MultipleOfOneColor {
        amount: u32,
        domain: ManaColorDomain,
    },
}

impl TapFreeManaOutput {
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::FixedBundle(bundle) => {
                let total: u64 = bundle.iter().copied().map(u64::from).sum();
                if total < 1 {
                    return Err(err("FixedBundle mana output must produce at least 1 mana"));
                }
                Ok(())
            }
            Self::OneFrom(domain) => domain.validate().map_err(err),
            Self::MultipleOfOneColor { amount, domain } => {
                if *amount < 2 {
                    return Err(err(
                        "MultipleOfOneColor mana output requires amount >= 2 (use OneFrom for 1)",
                    ));
                }
                domain.validate().map_err(err)
            }
        }
    }

    /// Lossless conversion into the existing crate `ManaOutput` enum.
    /// Single-color `FixedColors` domains are lowered to `ManaOutput::FixedBundle`
    /// because strict `ManaOutput::validate` requires `OneFrom(FixedColors(_))`
    /// to contain at least 2 distinct colors.
    pub fn to_mana_output(&self) -> Option<ManaOutput> {
        match self {
            Self::FixedBundle(bundle) => Some(ManaOutput::FixedBundle(*bundle)),
            Self::OneFrom(ManaColorDomain::FixedColors(colors)) if colors.len() == 1 => {
                let mut bundle: ManaBundle = [0; 6];
                bundle[colors[0].index()] = 1;
                Some(ManaOutput::FixedBundle(bundle))
            }
            Self::OneFrom(domain) => Some(ManaOutput::OneFrom(domain.clone())),
            Self::MultipleOfOneColor { amount, domain } => Some(ManaOutput::MultipleOfOneColor {
                amount: *amount,
                domain: domain.clone(),
            }),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TapFreeSacrificeManaSpec {
    pub mana_cost: ManaCost,
    pub cost_text: String,
    pub output: TapFreeManaOutput,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TapFreeManaFilterSpec {
    pub mana_cost: ManaCost,
    pub cost_text: String,
    pub output: TapFreeManaOutput,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TapFreeLifeManaSpec {
    pub mana_cost: ManaCost,
    pub life_payment: u32,
    pub cost_text: String,
    pub output: TapFreeManaOutput,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TapFreeManaLimitEotSacrificeSpec {
    pub mana_cost: ManaCost,
    pub cost_text: String,
    pub mana_color: ManaColor,
    pub eot_sacrifice_threshold: u32,
}

/// Schema-v6 tap-free mana source gated by `activation_limit == "once_per_turn"`
/// (11 `mana,limit` cards such as *Mardu Devotee* / *Abzan Devotee* / *Shire
/// Scarecrow* and 1 `life,limit` card *Kozilek's Translator*).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TapFreeOncePerTurnManaSpec {
    pub mana_cost: ManaCost,
    pub life_payment: u32,
    pub cost_text: String,
    pub output: TapFreeManaOutput,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "family",
    content = "spec",
    deny_unknown_fields
)]
pub enum TapFreeManaSpec {
    Sacrifice(TapFreeSacrificeManaSpec),
    Filter(TapFreeManaFilterSpec),
    LifePaid(TapFreeLifeManaSpec),
    LimitEotSacrifice(TapFreeManaLimitEotSacrificeSpec),
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

use np_lowering_input::context::require_v6_version as require_v6;

fn mana_cost_is_nonzero(cost: ManaCost) -> bool {
    cost.generic > 0 || cost.colored.iter().any(|&c| c > 0)
}

fn parse_bool_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("{label} missing required boolean field '{key}'")))?;
    exact_bool(val, &format!("{label}.{key}"))
}

fn parse_u32_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("{label} missing required integer field '{key}'")))?;
    exact_u32(val, &format!("{label}.{key}"))
}

fn parse_mana_cost(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(obj, &MANA_COST_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {MANA_COST_KEYS:?}"
        )));
    }
    let generic = exact_u16(&obj["GENERIC"], &format!("{label}.GENERIC"))?;
    let colored = [
        exact_u16(&obj["W"], &format!("{label}.W"))?,
        exact_u16(&obj["U"], &format!("{label}.U"))?,
        exact_u16(&obj["B"], &format!("{label}.B"))?,
        exact_u16(&obj["R"], &format!("{label}.R"))?,
        exact_u16(&obj["G"], &format!("{label}.G"))?,
        exact_u16(&obj["C"], &format!("{label}.C"))?,
    ];
    Ok(ManaCost { generic, colored })
}

fn parse_mana_bundle(value: &Value, label: &str) -> LoweringResult<ManaBundle> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(obj, &MANA_BUNDLE_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {MANA_BUNDLE_KEYS:?}"
        )));
    }
    let bundle: ManaBundle = [
        exact_u32(&obj["W"], &format!("{label}.W"))?,
        exact_u32(&obj["U"], &format!("{label}.U"))?,
        exact_u32(&obj["B"], &format!("{label}.B"))?,
        exact_u32(&obj["R"], &format!("{label}.R"))?,
        exact_u32(&obj["G"], &format!("{label}.G"))?,
        exact_u32(&obj["C"], &format!("{label}.C"))?,
    ];
    let total: u64 = bundle.iter().copied().map(u64::from).sum();
    if total < 1 {
        return Err(err(format!("{label} must produce at least 1 mana")));
    }
    Ok(bundle)
}

fn single_color_and_amount(bundle: &ManaBundle) -> Option<(ManaColor, u32)> {
    let mut found: Option<(ManaColor, u32)> = None;
    for (idx, &amount) in bundle.iter().enumerate() {
        if amount == 0 {
            continue;
        }
        if found.is_some() {
            return None;
        }
        found = Some((ManaColor::ALL[idx], amount));
    }
    found
}

fn parse_fixed_mana_outputs(value: &Value, label: &str) -> LoweringResult<TapFreeManaOutput> {
    let entries = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    if entries.is_empty() {
        return Err(err(format!("{label} must be non-empty")));
    }
    let mut bundles = Vec::with_capacity(entries.len());
    for (idx, entry) in entries.iter().enumerate() {
        let entry_label = format!("{label}[{idx}]");
        let obj = entry
            .as_object()
            .ok_or_else(|| err(format!("{entry_label} must be a JSON object")))?;
        if !has_exact_keys(obj, &FIXED_OUTPUT_ENTRY_KEYS) {
            return Err(err(format!(
                "{entry_label} must contain exact key 'bundle'"
            )));
        }
        bundles.push(parse_mana_bundle(
            &obj["bundle"],
            &format!("{entry_label}.bundle"),
        )?);
    }

    if bundles.len() == 1 {
        let output = TapFreeManaOutput::FixedBundle(bundles[0]);
        output.validate()?;
        return Ok(output);
    }

    let mut uniform_amount: Option<u32> = None;
    let mut colors = BTreeSet::new();
    for (idx, bundle) in bundles.iter().enumerate() {
        let (color, amount) = single_color_and_amount(bundle).ok_or_else(|| {
            err(format!(
                "{label}[{idx}] multi-option output must contain exactly one color per bundle"
            ))
        })?;
        match uniform_amount {
            None => uniform_amount = Some(amount),
            Some(expected) if expected != amount => {
                return Err(err(format!(
                    "{label}[{idx}] multi-option output has mismatched mana amounts ({amount} vs {expected})"
                )));
            }
            Some(_) => {}
        }
        if !colors.insert(color) {
            return Err(err(format!(
                "{label}[{idx}] duplicate color {color:?} in multi-option output"
            )));
        }
    }

    let amount = uniform_amount.unwrap_or(0);
    let fixed_colors: Vec<ManaColor> = colors.into_iter().collect();
    let output = if amount == 1 && fixed_colors.len() == 1 {
        let mut bundle: ManaBundle = [0; 6];
        bundle[fixed_colors[0].index()] = 1;
        TapFreeManaOutput::FixedBundle(bundle)
    } else if amount == 1 {
        TapFreeManaOutput::OneFrom(ManaColorDomain::FixedColors(fixed_colors))
    } else {
        TapFreeManaOutput::MultipleOfOneColor {
            amount,
            domain: ManaColorDomain::FixedColors(fixed_colors),
        }
    };
    output.validate()?;
    Ok(output)
}

fn ensure_closed_common_fields_with_limit(
    pinned: &Map<String, Value>,
    label: &str,
    expected_activation_limit: Option<&str>,
) -> LoweringResult<()> {
    if parse_bool_field(pinned, "mana_ability", label)? != true {
        return Err(err(format!("{label}.mana_ability must be true")));
    }
    if parse_bool_field(pinned, "tap_source", label)? {
        return Err(err(format!(
            "{label}.tap_source must be false for tap-free mana parsers"
        )));
    }
    if parse_bool_field(pinned, "sorcery_speed", label)? {
        return Err(err(format!("{label}.sorcery_speed must be false")));
    }
    if parse_bool_field(pinned, "exile_source", label)? {
        return Err(err(format!("{label}.exile_source must be false")));
    }
    if parse_bool_field(pinned, "discard_source", label)? {
        return Err(err(format!("{label}.discard_source must be false")));
    }
    if parse_bool_field(pinned, "untap_source", label)? {
        return Err(err(format!("{label}.untap_source must be false")));
    }
    if parse_u32_field(pinned, "energy_payment", label)? != 0 {
        return Err(err(format!("{label}.energy_payment must be 0")));
    }
    if !matches!(pinned.get("loyalty_delta"), Some(Value::Null)) {
        return Err(err(format!("{label}.loyalty_delta must be null")));
    }
    if !matches!(pinned.get("crew_threshold"), Some(Value::Null)) {
        return Err(err(format!("{label}.crew_threshold must be null")));
    }
    if !matches!(pinned.get("target_schema"), Some(Value::Null)) {
        return Err(err(format!("{label}.target_schema must be null")));
    }
    match (expected_activation_limit, pinned.get("activation_limit")) {
        (None, Some(Value::Null)) => {}
        (Some(expected), Some(Value::String(actual))) if actual == expected => {}
        (None, _) => {
            return Err(err(format!("{label}.activation_limit must be null")));
        }
        (Some(expected), _) => {
            return Err(err(format!(
                "{label}.activation_limit must be \"{expected}\""
            )));
        }
    }
    if !matches!(pinned.get("mana_spend_restriction"), Some(Value::Null)) {
        return Err(err(format!("{label}.mana_spend_restriction must be null")));
    }
    if !matches!(pinned.get("color_set_mana_output"), Some(Value::Null)) {
        return Err(err(format!("{label}.color_set_mana_output must be null")));
    }
    if !matches!(pinned.get("dynamic_mana_output"), Some(Value::Null)) {
        return Err(err(format!("{label}.dynamic_mana_output must be null")));
    }
    for array_key in [
        "activation_conditions",
        "choices",
        "complex_symbols",
        "uncompiled_costs",
    ] {
        let is_empty = pinned
            .get(array_key)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty);
        if !is_empty {
            return Err(err(format!("{label}.{array_key} must be an empty array")));
        }
    }
    Ok(())
}

fn ensure_closed_common_fields(pinned: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    ensure_closed_common_fields_with_limit(pinned, label, None)
}

// ---------------------------------------------------------------------------
// Public parsers & validators (all gated on schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_sacrifice_mana(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeSacrificeManaSpec> {
    require_v6(schema_version, "TapFreeSacrificeManaSpec")?;
    ensure_closed_common_fields(pinned, "sacrifice_mana")?;
    if !effect_nodes.is_empty() {
        return Err(err("sacrifice_mana must have empty effect_nodes"));
    }
    if !parse_bool_field(pinned, "sacrifice_source", "sacrifice_mana")? {
        return Err(err("sacrifice_mana.sacrifice_source must be true"));
    }
    let life_payment = parse_u32_field(pinned, "life_payment", "sacrifice_mana")?;
    if life_payment != 0 {
        return Err(err("sacrifice_mana.life_payment must be 0"));
    }
    let mana_cost = parse_mana_cost(
        pinned
            .get("mana")
            .ok_or_else(|| err("sacrifice_mana missing 'mana'"))?,
        "sacrifice_mana.mana",
    )?;
    let cost_text = exact_nonempty_str(
        pinned
            .get("cost_text")
            .ok_or_else(|| err("sacrifice_mana missing 'cost_text'"))?,
        "sacrifice_mana.cost_text",
    )?
    .to_owned();
    let output = parse_fixed_mana_outputs(
        pinned
            .get("fixed_mana_outputs")
            .ok_or_else(|| err("sacrifice_mana missing 'fixed_mana_outputs'"))?,
        "sacrifice_mana.fixed_mana_outputs",
    )?;
    let spec = TapFreeSacrificeManaSpec {
        mana_cost,
        cost_text,
        output,
    };
    validate_tap_free_mana_spec(&TapFreeManaSpec::Sacrifice(spec.clone()))?;
    Ok(spec)
}

pub fn parse_mana_filter(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeManaFilterSpec> {
    require_v6(schema_version, "TapFreeManaFilterSpec")?;
    ensure_closed_common_fields(pinned, "mana_filter")?;
    if !effect_nodes.is_empty() {
        return Err(err("mana_filter must have empty effect_nodes"));
    }
    if parse_bool_field(pinned, "sacrifice_source", "mana_filter")? {
        return Err(err("mana_filter.sacrifice_source must be false"));
    }
    if parse_u32_field(pinned, "life_payment", "mana_filter")? != 0 {
        return Err(err("mana_filter.life_payment must be 0"));
    }
    let mana_cost = parse_mana_cost(
        pinned
            .get("mana")
            .ok_or_else(|| err("mana_filter missing 'mana'"))?,
        "mana_filter.mana",
    )?;
    if !mana_cost_is_nonzero(mana_cost) {
        return Err(err("mana_filter requires a nonzero mana cost"));
    }
    let cost_text = exact_nonempty_str(
        pinned
            .get("cost_text")
            .ok_or_else(|| err("mana_filter missing 'cost_text'"))?,
        "mana_filter.cost_text",
    )?
    .to_owned();
    let output = parse_fixed_mana_outputs(
        pinned
            .get("fixed_mana_outputs")
            .ok_or_else(|| err("mana_filter missing 'fixed_mana_outputs'"))?,
        "mana_filter.fixed_mana_outputs",
    )?;
    let spec = TapFreeManaFilterSpec {
        mana_cost,
        cost_text,
        output,
    };
    validate_tap_free_mana_spec(&TapFreeManaSpec::Filter(spec.clone()))?;
    Ok(spec)
}

pub fn parse_life_paid_mana(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeLifeManaSpec> {
    require_v6(schema_version, "TapFreeLifeManaSpec")?;
    ensure_closed_common_fields(pinned, "life_paid_mana")?;
    if !effect_nodes.is_empty() {
        return Err(err("life_paid_mana must have empty effect_nodes"));
    }
    if parse_bool_field(pinned, "sacrifice_source", "life_paid_mana")? {
        return Err(err("life_paid_mana.sacrifice_source must be false"));
    }
    let life_payment = parse_u32_field(pinned, "life_payment", "life_paid_mana")?;
    if life_payment == 0 || life_payment > i32::MAX as u32 {
        return Err(err("life_paid_mana requires life_payment in 1..=i32::MAX"));
    }
    let mana_cost = parse_mana_cost(
        pinned
            .get("mana")
            .ok_or_else(|| err("life_paid_mana missing 'mana'"))?,
        "life_paid_mana.mana",
    )?;
    let cost_text = exact_nonempty_str(
        pinned
            .get("cost_text")
            .ok_or_else(|| err("life_paid_mana missing 'cost_text'"))?,
        "life_paid_mana.cost_text",
    )?
    .to_owned();
    let output = parse_fixed_mana_outputs(
        pinned
            .get("fixed_mana_outputs")
            .ok_or_else(|| err("life_paid_mana missing 'fixed_mana_outputs'"))?,
        "life_paid_mana.fixed_mana_outputs",
    )?;
    let spec = TapFreeLifeManaSpec {
        mana_cost,
        life_payment,
        cost_text,
        output,
    };
    validate_tap_free_mana_spec(&TapFreeManaSpec::LifePaid(spec.clone()))?;
    Ok(spec)
}

pub fn parse_limit_eot_sacrifice_mana(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeManaLimitEotSacrificeSpec> {
    require_v6(schema_version, "TapFreeManaLimitEotSacrificeSpec")?;
    ensure_closed_common_fields(pinned, "limit_eot_sacrifice")?;
    if parse_bool_field(pinned, "sacrifice_source", "limit_eot_sacrifice")? {
        return Err(err("limit_eot_sacrifice.sacrifice_source must be false"));
    }
    if parse_u32_field(pinned, "life_payment", "limit_eot_sacrifice")? != 0 {
        return Err(err("limit_eot_sacrifice.life_payment must be 0"));
    }
    let fixed_empty = pinned
        .get("fixed_mana_outputs")
        .and_then(Value::as_array)
        .is_some_and(Vec::is_empty);
    if !fixed_empty {
        return Err(err(
            "limit_eot_sacrifice.fixed_mana_outputs must be empty (output carried by effect node)",
        ));
    }
    if effect_nodes.len() != 1 {
        return Err(err("limit_eot_sacrifice requires exactly 1 effect node"));
    }
    let eff_obj = effect_nodes[0]
        .as_object()
        .ok_or_else(|| err("limit_eot_sacrifice effect node must be a JSON object"))?;
    if !has_exact_keys(eff_obj, &LIMIT_EOT_EFFECT_KEYS) {
        return Err(err(format!(
            "limit_eot_sacrifice effect node must contain exact keys {LIMIT_EOT_EFFECT_KEYS:?}"
        )));
    }
    let op = exact_str(&eff_obj["op"], "limit_eot_sacrifice.effect.op")?;
    if op != LIMIT_EOT_SACRIFICE_OP {
        return Err(err(format!(
            "limit_eot_sacrifice effect op must be '{LIMIT_EOT_SACRIFICE_OP}', got '{op}'"
        )));
    }
    require_version_one(
        &eff_obj["mana_activation_limit_eot_sacrifice_version"],
        "limit_eot_sacrifice.effect.mana_activation_limit_eot_sacrifice_version",
    )?;
    let mana_color_sym = exact_nonempty_str(
        &eff_obj["mana_color"],
        "limit_eot_sacrifice.effect.mana_color",
    )?;
    let mana_color = mana_color_from_symbol(mana_color_sym).ok_or_else(|| {
        err(format!(
            "limit_eot_sacrifice invalid mana_color symbol '{mana_color_sym}'"
        ))
    })?;
    let eot_sacrifice_threshold = exact_u32(
        &eff_obj["threshold"],
        "limit_eot_sacrifice.effect.threshold",
    )?;
    let eff_cost_text = exact_nonempty_str(
        &eff_obj["cost_text"],
        "limit_eot_sacrifice.effect.cost_text",
    )?;
    let cost_text = exact_nonempty_str(
        pinned
            .get("cost_text")
            .ok_or_else(|| err("limit_eot_sacrifice missing 'cost_text'"))?,
        "limit_eot_sacrifice.cost_text",
    )?
    .to_owned();
    if eff_cost_text != cost_text {
        return Err(err(format!(
            "limit_eot_sacrifice effect cost_text '{eff_cost_text}' != pinned cost_text '{cost_text}'"
        )));
    }
    let mana_cost = parse_mana_cost(
        pinned
            .get("mana")
            .ok_or_else(|| err("limit_eot_sacrifice missing 'mana'"))?,
        "limit_eot_sacrifice.mana",
    )?;
    let spec = TapFreeManaLimitEotSacrificeSpec {
        mana_cost,
        cost_text,
        mana_color,
        eot_sacrifice_threshold,
    };
    validate_tap_free_mana_spec(&TapFreeManaSpec::LimitEotSacrifice(spec.clone()))?;
    Ok(spec)
}

/// Strict schema-v6 parser for tap-free mana sources gated by
/// `activation_limit == "once_per_turn"` with a nonzero mana cost or life
/// payment (e.g. *Mardu Devotee*, *Shire Scarecrow*, *Kozilek's Translator*).
/// Kept additive so `TapFreeManaSpec` exhaustive matches in downstream bridges
/// remain unchanged.
pub fn parse_once_per_turn_mana(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeOncePerTurnManaSpec> {
    require_v6(schema_version, "TapFreeOncePerTurnManaSpec")?;
    ensure_closed_common_fields_with_limit(pinned, "once_per_turn_mana", Some("once_per_turn"))?;
    if !effect_nodes.is_empty() {
        return Err(err("once_per_turn_mana must have empty effect_nodes"));
    }
    if parse_bool_field(pinned, "sacrifice_source", "once_per_turn_mana")? {
        return Err(err("once_per_turn_mana.sacrifice_source must be false"));
    }
    let life_payment = parse_u32_field(pinned, "life_payment", "once_per_turn_mana")?;
    if life_payment > i32::MAX as u32 {
        return Err(err(
            "once_per_turn_mana requires life_payment in 0..=i32::MAX",
        ));
    }
    let mana_cost = parse_mana_cost(
        pinned
            .get("mana")
            .ok_or_else(|| err("once_per_turn_mana missing 'mana'"))?,
        "once_per_turn_mana.mana",
    )?;
    if life_payment == 0 && !mana_cost_is_nonzero(mana_cost) {
        return Err(err(
            "once_per_turn_mana requires a nonzero mana cost or life payment",
        ));
    }
    let cost_text = exact_nonempty_str(
        pinned
            .get("cost_text")
            .ok_or_else(|| err("once_per_turn_mana missing 'cost_text'"))?,
        "once_per_turn_mana.cost_text",
    )?
    .to_owned();
    let output = parse_fixed_mana_outputs(
        pinned
            .get("fixed_mana_outputs")
            .ok_or_else(|| err("once_per_turn_mana missing 'fixed_mana_outputs'"))?,
        "once_per_turn_mana.fixed_mana_outputs",
    )?;
    output.validate()?;
    Ok(TapFreeOncePerTurnManaSpec {
        mana_cost,
        life_payment,
        cost_text,
        output,
    })
}

/// Unified strict dispatcher for all 4 tap-free activated mana source families.
pub fn parse_tap_free_mana_ability(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<TapFreeManaSpec> {
    require_v6(schema_version, "TapFreeManaSpec")?;
    if !effect_nodes.is_empty() {
        return parse_limit_eot_sacrifice_mana(schema_version, pinned, effect_nodes)
            .map(TapFreeManaSpec::LimitEotSacrifice);
    }
    let sacrifice_source = parse_bool_field(pinned, "sacrifice_source", "tap_free_mana")?;
    let life_payment = parse_u32_field(pinned, "life_payment", "tap_free_mana")?;
    if sacrifice_source && life_payment == 0 {
        return parse_sacrifice_mana(schema_version, pinned, effect_nodes)
            .map(TapFreeManaSpec::Sacrifice);
    }
    if !sacrifice_source && life_payment > 0 {
        return parse_life_paid_mana(schema_version, pinned, effect_nodes)
            .map(TapFreeManaSpec::LifePaid);
    }
    if !sacrifice_source && life_payment == 0 {
        return parse_mana_filter(schema_version, pinned, effect_nodes)
            .map(TapFreeManaSpec::Filter);
    }
    Err(err(
        "tap-free mana source does not match any closed Wave 8E family (sacrifice + life unsupported)",
    ))
}

pub fn validate_tap_free_mana_spec(spec: &TapFreeManaSpec) -> LoweringResult<()> {
    match spec {
        TapFreeManaSpec::Sacrifice(s) => {
            if s.cost_text.is_empty() {
                return Err(err("Sacrifice mana cost_text must be non-empty"));
            }
            s.output.validate()
        }
        TapFreeManaSpec::Filter(s) => {
            if s.cost_text.is_empty() {
                return Err(err("Filter mana cost_text must be non-empty"));
            }
            if !mana_cost_is_nonzero(s.mana_cost) {
                return Err(err("Filter mana requires a nonzero mana cost"));
            }
            s.output.validate()
        }
        TapFreeManaSpec::LifePaid(s) => {
            if s.cost_text.is_empty() {
                return Err(err("LifePaid mana cost_text must be non-empty"));
            }
            if s.life_payment == 0 || s.life_payment > i32::MAX as u32 {
                return Err(err("LifePaid mana requires life_payment in 1..=i32::MAX"));
            }
            s.output.validate()
        }
        TapFreeManaSpec::LimitEotSacrifice(s) => {
            if s.cost_text.is_empty() {
                return Err(err("LimitEotSacrifice mana cost_text must be non-empty"));
            }
            if !mana_cost_is_nonzero(s.mana_cost) {
                return Err(err("LimitEotSacrifice mana requires a nonzero mana cost"));
            }
            if s.eot_sacrifice_threshold == 0 {
                return Err(err("LimitEotSacrifice requires threshold >= 1"));
            }
            Ok(())
        }
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn base_pinned(
        mana: Value,
        cost_text: &str,
        sacrifice_source: bool,
        life_payment: u32,
        fixed_mana_outputs: Value,
    ) -> Map<String, Value> {
        json!({
            "ability_id": "ab1",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": "00000000-0000-0000-0000-000000000000:ability:ab1",
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": cost_text,
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "test",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": fixed_mana_outputs,
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": life_payment,
            "line_index": 0,
            "loyalty_delta": null,
            "mana": mana,
            "mana_ability": true,
            "mana_spend_restriction": null,
            "oracle_line": "test",
            "sacrifice_source": sacrifice_source,
            "schema_version": 1,
            "sorcery_speed": false,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": ["battlefield"]
        })
        .as_object()
        .expect("object")
        .clone()
    }

    fn any_color_outputs(amount: u32) -> Value {
        json!([
            { "bundle": { "W": amount, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": amount, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": amount, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": amount, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": amount, "C": 0 } }
        ])
    }

    #[test]
    fn parses_nomadic_elf_orochi_leafcaller_and_skyshroud_filters() {
        let nomadic = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 1 }),
            "{1}{G}",
            false,
            0,
            any_color_outputs(1),
        );
        let parsed = parse_tap_free_mana_ability(6, &nomadic, &[]).expect("nomadic elf");
        assert_eq!(
            parsed,
            TapFreeManaSpec::Filter(TapFreeManaFilterSpec {
                mana_cost: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                },
                cost_text: "{1}{G}".to_owned(),
                output: TapFreeManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                    ManaColor::White,
                    ManaColor::Blue,
                    ManaColor::Black,
                    ManaColor::Red,
                    ManaColor::Green,
                ])),
            })
        );

        let orochi = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 0 }),
            "{G}",
            false,
            0,
            any_color_outputs(1),
        );
        assert!(matches!(
            parse_tap_free_mana_ability(6, &orochi, &[]).expect("orochi"),
            TapFreeManaSpec::Filter(_)
        ));

        // Skyshroud Elf: {1}: Add {R} or {W} (corpus lists Red before White; parser canonicalizes)
        let skyshroud = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            json!([
                { "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } },
                { "bundle": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } }
            ]),
        );
        match parse_tap_free_mana_ability(6, &skyshroud, &[]).expect("skyshroud") {
            TapFreeManaSpec::Filter(spec) => {
                assert_eq!(
                    spec.output,
                    TapFreeManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                        ManaColor::White,
                        ManaColor::Red,
                    ]))
                );
                let mana_output = spec.output.to_mana_output().expect("skyshroud ManaOutput");
                assert!(mana_output.validate().is_ok());
            }
            other => panic!("expected Filter, got {other:?}"),
        }
    }

    #[test]
    fn parses_treasonous_ogre_and_blood_celebrant_life_paid_mana() {
        let ogre = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "Pay 3 life",
            false,
            3,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } }]),
        );
        assert_eq!(
            parse_tap_free_mana_ability(6, &ogre, &[]).expect("treasonous ogre"),
            TapFreeManaSpec::LifePaid(TapFreeLifeManaSpec {
                mana_cost: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                life_payment: 3,
                cost_text: "Pay 3 life".to_owned(),
                output: TapFreeManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]),
            })
        );

        let celebrant = base_pinned(
            json!({ "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "{B}, Pay 1 life",
            false,
            1,
            any_color_outputs(1),
        );
        assert!(matches!(
            parse_tap_free_mana_ability(6, &celebrant, &[]).expect("blood celebrant"),
            TapFreeManaSpec::LifePaid(s) if s.life_payment == 1 && s.mana_cost.colored[2] == 1
        ));
    }

    #[test]
    fn parses_initiates_and_farrelite_limit_eot_sacrifice() {
        let initiates = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            json!([]),
        );
        let eff = json!([{
            "cost_text": "{1}",
            "mana_activation_limit_eot_sacrifice_version": 1,
            "mana_color": "B",
            "op": "mana_activation_limit_eot_sacrifice",
            "threshold": 4
        }]);
        assert_eq!(
            parse_tap_free_mana_ability(6, &initiates, eff.as_array().unwrap()).expect("initiates"),
            TapFreeManaSpec::LimitEotSacrifice(TapFreeManaLimitEotSacrificeSpec {
                mana_cost: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                cost_text: "{1}".to_owned(),
                mana_color: ManaColor::Black,
                eot_sacrifice_threshold: 4,
            })
        );

        let farrelite_eff = json!([{
            "cost_text": "{1}",
            "mana_activation_limit_eot_sacrifice_version": 1,
            "mana_color": "W",
            "op": "mana_activation_limit_eot_sacrifice",
            "threshold": 4
        }]);
        assert!(matches!(
            parse_tap_free_mana_ability(6, &initiates, farrelite_eff.as_array().unwrap())
                .expect("farrelite"),
            TapFreeManaSpec::LimitEotSacrifice(s) if s.mana_color == ManaColor::White
        ));
    }

    #[test]
    fn parses_sacrifice_mana_variants_including_verdant_eidolon_triple_color() {
        let verdant = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 0 }),
            "{G}, Sacrifice this creature",
            true,
            0,
            any_color_outputs(3),
        );
        match parse_tap_free_mana_ability(6, &verdant, &[]).expect("verdant eidolon") {
            TapFreeManaSpec::Sacrifice(spec) => {
                assert_eq!(
                    spec.output,
                    TapFreeManaOutput::MultipleOfOneColor {
                        amount: 3,
                        domain: ManaColorDomain::FixedColors(vec![
                            ManaColor::White,
                            ManaColor::Blue,
                            ManaColor::Black,
                            ManaColor::Red,
                            ManaColor::Green,
                        ]),
                    }
                );
                let converted = spec
                    .output
                    .to_mana_output()
                    .expect("MultipleOfOneColor ManaOutput");
                assert_eq!(
                    converted,
                    ManaOutput::MultipleOfOneColor {
                        amount: 3,
                        domain: ManaColorDomain::FixedColors(vec![
                            ManaColor::White,
                            ManaColor::Blue,
                            ManaColor::Black,
                            ManaColor::Red,
                            ManaColor::Green,
                        ]),
                    }
                );
                assert!(converted.validate().is_ok());
            }
            other => panic!("expected Sacrifice, got {other:?}"),
        }
    }

    #[test]
    fn converts_single_color_one_from_to_valid_fixed_bundle() {
        for (expected_idx, color) in ManaColor::ALL.into_iter().enumerate() {
            let mut expected = [0u32; 6];
            expected[expected_idx] = 1;
            let output = TapFreeManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![color]));
            let converted = output.to_mana_output().expect("single-color FixedBundle");
            assert_eq!(converted, ManaOutput::FixedBundle(expected));
            assert!(converted.validate().is_ok());
        }
    }

    #[test]
    fn rejects_pre_v6_and_invalid_tap_free_mana_shapes() {
        let nomadic = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 1 }),
            "{1}{G}",
            false,
            0,
            any_color_outputs(1),
        );
        assert!(parse_tap_free_mana_ability(5, &nomadic, &[]).is_err());

        // Zero-cost non-sacrifice non-life tap-free mana must be rejected.
        let free_infinite = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "",
            false,
            0,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } }]),
        );
        assert!(parse_tap_free_mana_ability(6, &free_infinite, &[]).is_err());

        // Combined sacrifice + life payment is outside the closed Wave 8E families.
        let sac_and_life = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "Pay 1 life, Sacrifice this creature",
            true,
            1,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } }]),
        );
        assert!(parse_tap_free_mana_ability(6, &sac_and_life, &[]).is_err());

        // Threshold 0 on limit_eot_sacrifice must be rejected.
        let initiates = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            json!([]),
        );
        let bad_eff = json!([{
            "cost_text": "{1}",
            "mana_activation_limit_eot_sacrifice_version": 1,
            "mana_color": "B",
            "op": "mana_activation_limit_eot_sacrifice",
            "threshold": 0
        }]);
        assert!(parse_tap_free_mana_ability(6, &initiates, bad_eff.as_array().unwrap()).is_err());
    }

    #[test]
    fn parses_once_per_turn_mana_sources_and_rejects_invalid_cases() {
        let mut shire = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            any_color_outputs(1),
        );
        shire.insert("activation_limit".into(), json!("once_per_turn"));
        assert!(parse_once_per_turn_mana(5, &shire, &[]).is_err());
        let parsed_shire = parse_once_per_turn_mana(6, &shire, &[]).expect("shire scarecrow");
        assert_eq!(parsed_shire.life_payment, 0);
        assert_eq!(parsed_shire.mana_cost.generic, 1);

        let mut kozilek = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "Pay 1 life",
            false,
            1,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } }]),
        );
        kozilek.insert("activation_limit".into(), json!("once_per_turn"));
        let parsed_kozilek =
            parse_once_per_turn_mana(6, &kozilek, &[]).expect("kozilek's translator");
        assert_eq!(parsed_kozilek.life_payment, 1);
        assert_eq!(
            parsed_kozilek.output,
            TapFreeManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])
        );

        let mut zero_cost = base_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 }),
            "{0}",
            false,
            0,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1 } }]),
        );
        zero_cost.insert("activation_limit".into(), json!("once_per_turn"));
        assert!(parse_once_per_turn_mana(6, &zero_cost, &[]).is_err());
    }
}
