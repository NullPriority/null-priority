//! Wave 8K: `w8_mana_conditions` schema-v6 lossless field converters & bridge
//! (split from `w7_inst_mana.rs`).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::activation_requirements::{
    ActivationPriceOption, ActivationUseLimit, PriceOptionId, SourceCounterCost,
};
use _np_rules_native::game::artifacts::mana_combination::infer_combination_output;
use _np_rules_native::game::artifacts::{
    ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
    ActivationTiming, CardType, ManaBundle, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
    ManaSpendRestriction,
};

use crate::lowering::activations::mana::conditions_mana_conditions::{
    W8ManaActivationLimit, W8ManaConditionSpec, W8ManaCostOption, W8ManaPrice,
    W8ManaSourceCounterRemovalCost, W8ManaSpendRestrictionSpec, is_w8_mana_condition_candidate,
    lower_w8_mana_condition,
};
use crate::lowering::activations::mana::non_tap_mana_tap_free::MIN_W8_SCHEMA_VERSION;
use crate::lowering::context::{
    LoweringError, LoweringResult, err, exact_bool, exact_keys, exact_u16, exact_u32,
};
use crate::lowering::quantities::lower_counter_kind;

/// Checked conversion from `W8ManaPrice` (`u32` buckets) to `artifacts::ManaCost` (`u16` buckets).
#[allow(dead_code)]
pub(crate) fn lower_w8_mana_price(price: W8ManaPrice) -> LoweringResult<ManaCost> {
    let to_u16 = |val: u32, field: &str| {
        u16::try_from(val).map_err(|_| {
            err(format!(
                "mana condition price field `{field}` overflows u16: {val}"
            ))
        })
    };
    Ok(ManaCost {
        generic: to_u16(price.generic, "GENERIC")?,
        colored: [
            to_u16(price.w, "W")?,
            to_u16(price.u, "U")?,
            to_u16(price.b, "B")?,
            to_u16(price.r, "R")?,
            to_u16(price.g, "G")?,
            to_u16(price.c, "C")?,
        ],
    })
}

/// Losslessly convert `W8ManaSourceCounterRemovalCost` into `SourceCounterCost`.
pub(crate) fn lower_w8_source_counter_cost(
    schema_version: u16,
    cost: &W8ManaSourceCounterRemovalCost,
) -> LoweringResult<SourceCounterCost> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "source counter cost lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    if cost.amount == 0 {
        return Err(err("source_counter_removal_cost.amount must be >= 1"));
    }
    let counter = lower_counter_kind(&cost.counter_name, schema_version)?;
    Ok(SourceCounterCost {
        counter,
        amount: cost.amount,
        any_kind: false,
    })
}

/// Losslessly convert `W8ManaActivationLimit` into `ActivationUseLimit`.
pub(crate) const fn lower_w8_mana_activation_limit(
    limit: W8ManaActivationLimit,
) -> ActivationUseLimit {
    match limit {
        W8ManaActivationLimit::OncePerTurn => ActivationUseLimit::OncePerTurn,
        W8ManaActivationLimit::ExhaustOnce => ActivationUseLimit::ExhaustOnce,
    }
}

/// Losslessly convert `W8ManaCostOption` entries into ordinal-indexed `ActivationPriceOption`s.
pub(crate) fn lower_w8_mana_price_options(
    options: &[W8ManaCostOption],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let mut out = Vec::with_capacity(options.len());
    for (idx, opt) in options.iter().enumerate() {
        let ordinal = u16::try_from(idx).map_err(|_| {
            err(format!(
                "mana_cost_options ordinal {idx} overflows PriceOptionId(u16)"
            ))
        })?;
        let snow = u16::try_from(opt.snow_payment).map_err(|_| {
            err(format!(
                "mana_cost_options[{idx}].snow_payment overflows u16: {}",
                opt.snow_payment
            ))
        })?;
        let mana = lower_w8_mana_price(opt.requirements)?;
        out.push(ActivationPriceOption {
            id: PriceOptionId(ordinal),
            mana,
            life: opt.life_payment,
            snow,
        });
    }
    let reqs = ActivationRequirements {
        price_options: out.clone(),
        class_level_equals: None,
        ..ActivationRequirements::default()
    };
    reqs.validate_price_options()
        .map_err(|e| err(format!("invalid mana_cost_options: {e}")))?;
    Ok(out)
}

/// Losslessly convert supported `W8ManaSpendRestrictionSpec` variants into
/// `artifacts::ManaSpendRestriction` and validate strictly.
///
/// Fails closed for `ArtifactSpellOrAbility` (no single direct variant on
/// `artifacts/activation.rs::ManaSpendRestriction`).
pub(crate) fn lower_w8_spend_restriction(
    restriction: &W8ManaSpendRestrictionSpec,
) -> LoweringResult<ManaSpendRestriction> {
    let converted = match restriction {
        W8ManaSpendRestrictionSpec::AbilityAny => ManaSpendRestriction::AbilityAny,
        W8ManaSpendRestrictionSpec::KickedSpellOnly => ManaSpendRestriction::KickedSpellOnly,
        W8ManaSpendRestrictionSpec::SpellSubtypesAny { subtypes } => {
            ManaSpendRestriction::SpellSubtypesAny(subtypes.clone())
        }
        W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility => ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ]),
    };
    converted.validate().map_err(err)?;
    Ok(converted)
}

const W8_MANA_COST_KEYS: [&str; 7] = ["B", "C", "G", "GENERIC", "R", "U", "W"];
const W8_MANA_BUNDLE_KEYS: [&str; 6] = ["B", "C", "G", "R", "U", "W"];
const W8_FIXED_OUTPUT_ENTRY_KEYS: [&str; 1] = ["bundle"];
const W8_ALLOWED_RAW_KEYS: &[&str] = &[
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "fixed_mana_result",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_cost_options",
    "mana_spend_restriction",
    "oracle_line",
    "sacrifice_source",
    "schema_version",
    "sorcery_speed",
    "source_counter_placement_cost",
    "source_counter_removal_cost",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
];

fn parse_w8_mana_cost(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !exact_keys(obj, &W8_MANA_COST_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {W8_MANA_COST_KEYS:?}"
        )));
    }
    Ok(ManaCost {
        generic: exact_u16(&obj["GENERIC"], &format!("{label}.GENERIC"))?,
        colored: [
            exact_u16(&obj["W"], &format!("{label}.W"))?,
            exact_u16(&obj["U"], &format!("{label}.U"))?,
            exact_u16(&obj["B"], &format!("{label}.B"))?,
            exact_u16(&obj["R"], &format!("{label}.R"))?,
            exact_u16(&obj["G"], &format!("{label}.G"))?,
            exact_u16(&obj["C"], &format!("{label}.C"))?,
        ],
    })
}

fn parse_w8_mana_bundle(value: &Value, label: &str) -> LoweringResult<ManaBundle> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !exact_keys(obj, &W8_MANA_BUNDLE_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {W8_MANA_BUNDLE_KEYS:?}"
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

fn w8_single_color_and_amount(bundle: &ManaBundle) -> Option<(ManaColor, u32)> {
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

fn parse_w8_fixed_mana_outputs(value: &Value, label: &str) -> LoweringResult<ManaOutput> {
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
        if !exact_keys(obj, &W8_FIXED_OUTPUT_ENTRY_KEYS) {
            return Err(err(format!(
                "{entry_label} must contain exact key 'bundle'"
            )));
        }
        bundles.push(parse_w8_mana_bundle(
            &obj["bundle"],
            &format!("{entry_label}.bundle"),
        )?);
    }

    let output = if bundles.len() == 1 {
        ManaOutput::FixedBundle(bundles[0])
    } else if let Some((amount, domain, distinct_colors)) = infer_combination_output(&bundles) {
        ManaOutput::Combination {
            amount,
            domain,
            distinct_colors,
        }
    } else {
        let mut uniform_amount: Option<u32> = None;
        let mut colors = BTreeSet::new();
        for (idx, bundle) in bundles.iter().enumerate() {
            let (color, amount) = w8_single_color_and_amount(bundle).ok_or_else(|| {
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
        if amount == 1 && fixed_colors.len() == 1 {
            let mut bundle: ManaBundle = [0; 6];
            bundle[fixed_colors[0].index()] = 1;
            ManaOutput::FixedBundle(bundle)
        } else if amount == 1 {
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(fixed_colors))
        } else {
            ManaOutput::MultipleOfOneColor {
                amount,
                domain: ManaColorDomain::FixedColors(fixed_colors),
            }
        }
    };
    output.validate().map_err(err)?;
    Ok(output)
}

fn validate_w8_raw_siblings(
    raw: &Map<String, Value>,
    allow_complex_symbols: bool,
) -> LoweringResult<()> {
    for key in raw.keys() {
        if !W8_ALLOWED_RAW_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "mana condition raw activation contains unsupported field `{key}`"
            )));
        }
    }
    if let Some(val) = raw.get("mana_ability") {
        if !exact_bool(val, "mana_ability")? {
            return Err(err("mana condition requires `mana_ability: true`"));
        }
    }
    for bool_key in [
        "sorcery_speed",
        "exile_source",
        "discard_source",
        "untap_source",
    ] {
        if let Some(val) = raw.get(bool_key).filter(|v| !v.is_null()) {
            if exact_bool(val, bool_key)? {
                return Err(err(format!(
                    "mana condition does not admit `{bool_key}: true`"
                )));
            }
        }
    }
    for zero_key in ["energy_payment", "generic_reduction_per_legendary_creature"] {
        if let Some(val) = raw.get(zero_key).filter(|v| !v.is_null()) {
            if exact_u32(val, zero_key)? != 0 {
                return Err(err(format!("mana condition requires `{zero_key} == 0`")));
            }
        }
    }
    for null_key in [
        "loyalty_delta",
        "crew_threshold",
        "target_schema",
        "color_set_mana_output",
        "dynamic_mana_output",
    ] {
        if let Some(val) = raw.get(null_key) {
            if !val.is_null() {
                return Err(err(format!("mana condition requires `{null_key}: null`")));
            }
        }
    }
    for empty_key in [
        "activation_conditions",
        "uncompiled_costs",
        "library_search_types",
    ] {
        if let Some(val) = raw.get(empty_key).filter(|v| !v.is_null()) {
            let is_empty = val.as_array().is_some_and(Vec::is_empty);
            if !is_empty {
                return Err(err(format!(
                    "mana condition requires empty `{empty_key}` array"
                )));
            }
        }
    }
    if !allow_complex_symbols {
        if let Some(val) = raw.get("complex_symbols").filter(|v| !v.is_null()) {
            let is_empty = val.as_array().is_some_and(Vec::is_empty);
            if !is_empty {
                return Err(err(
                    "mana condition requires empty `complex_symbols` unless `mana_cost_options` is present",
                ));
            }
        }
    }
    if let Some(zones) = raw.get("zones").filter(|v| !v.is_null()) {
        let arr = zones
            .as_array()
            .ok_or_else(|| err("mana condition `zones` must be an array"))?;
        if arr.len() != 1 || arr[0].as_str() != Some("battlefield") {
            return Err(err("mana condition requires `zones: [\"battlefield\"]`"));
        }
    }
    Ok(())
}

/// Produce precise fail-closed diagnostics for unsupported fields on a validated
/// `W8ManaConditionSpec`.
pub(crate) fn diagnose_blocked_w8_mana_condition(spec: &W8ManaConditionSpec) -> LoweringError {
    if let Some(placement) = &spec.source_counter_placement_cost {
        return err(format!(
            "mana condition `source_counter_placement_cost` (`{}`) requires a matching \
             CounterKind variant (e.g. `-0/-1`) and counter-placement cost field on ActivationRequirements",
            placement.counter_name
        ));
    }
    if spec.fixed_mana_result.is_some() {
        return err(
            "mana condition `fixed_mana_result` (`sacrifice_if_no_counters`) requires a \
             post-payment self-sacrifice rider on ActivationSpec / ActivationRequirements",
        );
    }
    if matches!(
        spec.mana_spend_restriction,
        Some(W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility)
    ) {
        return err(
            "mana condition `mana_spend_restriction` (`artifact_spell_or_ability`) has no \
             matching variant on artifacts/activation.rs::ManaSpendRestriction",
        );
    }
    if !spec.choices.is_empty() {
        return err(
            "mana condition supplemental `choices` cost is rejected on ActivationResult::Mana by \
             ActivationSpec::validate() (artifacts/activation.rs:581-614)",
        );
    }
    if spec.sacrifice_source {
        return err(
            "mana condition `sacrifice_source` requires the closed v6 non-token sacrifice mana \
             path without supplemental costs or non-empty requirements",
        );
    }
    err("mana condition spec is not expressible on ActivationResult::Mana")
}

/// Schema-v6-gated entry point for `w8_mana_conditions` candidates.
///
/// Returns:
/// - `None` when `raw` carries no Wave 8F mana condition/price fields.
/// - `Some(Ok(spec))` when the candidate carries only admitted fields
///   (`source_counter_removal_cost`, `activation_limit`, `mana_cost_options`,
///   `life_payment`, and `mana_spend_restriction` in
///   `{ability_any, kicked_spell_only, spell_subtypes_any}`), all sibling keys
///   pass strict validation, and `ActivationSpec::validate(None)` succeeds.
/// - `Some(Err(...))` when pre-v6, malformed, missing required `mana` /
///   `tap_source` / `fixed_mana_outputs`, or carrying a still-blocked field.
pub(crate) fn try_lower_w8_mana_condition(
    schema_version: u16,
    raw: &Map<String, Value>,
) -> Option<LoweringResult<ActivationSpec>> {
    if !is_w8_mana_condition_candidate(raw) {
        return None;
    }
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Some(Err(err(format!(
            "mana condition lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        ))));
    }
    let spec = match lower_w8_mana_condition(raw) {
        Ok(spec) => spec,
        Err(error) => return Some(Err(error)),
    };
    if spec.source_counter_placement_cost.is_some()
        || spec.fixed_mana_result.is_some()
        || !spec.choices.is_empty()
        || spec.sacrifice_source
        || matches!(
            spec.mana_spend_restriction,
            Some(W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility)
        )
    {
        return Some(Err(diagnose_blocked_w8_mana_condition(&spec)));
    }
    let result = (|| -> LoweringResult<ActivationSpec> {
        let allow_complex_symbols = !spec.mana_cost_options.is_empty();
        validate_w8_raw_siblings(raw, allow_complex_symbols)?;

        let mana = parse_w8_mana_cost(
            raw.get("mana")
                .ok_or_else(|| err("mana condition activation missing required `mana` field"))?,
            "mana_condition.mana",
        )?;
        let tap_source = exact_bool(
            raw.get("tap_source").ok_or_else(|| {
                err("mana condition activation missing required `tap_source` field")
            })?,
            "mana_condition.tap_source",
        )?;
        let output = parse_w8_fixed_mana_outputs(
            raw.get("fixed_mana_outputs").ok_or_else(|| {
                err("mana condition activation missing required `fixed_mana_outputs` field")
            })?,
            "mana_condition.fixed_mana_outputs",
        )?;

        let source_counter = match &spec.source_counter_removal_cost {
            Some(removal) => Some(lower_w8_source_counter_cost(schema_version, removal)?),
            None => None,
        };
        let limit = spec.activation_limit.map(lower_w8_mana_activation_limit);
        let price_options = if spec.mana_cost_options.is_empty() {
            Vec::new()
        } else {
            lower_w8_mana_price_options(&spec.mana_cost_options)?
        };
        let spend_restriction = match &spec.mana_spend_restriction {
            Some(restriction) => Some(lower_w8_spend_restriction(restriction)?),
            None => None,
        };

        let requirements = ActivationRequirements {
            condition: None,
            minimum_source_power: None,
            source_counter,
            limit,
            extra_limits: Vec::new(),
            price_options,
            attachment: None,
            mana_self_damage: None,
            mana_life_gain: None,
            mana_aftermath: None,
            skip_actor_untap: false,
            class_level_equals: None,
            local_mana_adjustment: None,
            forecast: false,
            boast: false,
            saddle_threshold: None,
            source_payment: None,
            waterbend: None,
            pay_mana_of_source_chosen_color: false,
        };
        requirements
            .validate()
            .map_err(|e| err(format!("invalid mana condition requirements: {e}")))?;

        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana,
                tap_source,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: spec.life_payment,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Mana(output),
            spend_restriction,
            requirements,
        };
        activation
            .validate_for_version(None, schema_version)
            .map_err(|reason| {
                err(format!(
                    "mana condition activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
        Ok(activation)
    })();
    Some(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn base_tap_free_pinned(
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

    fn zero_mana_json() -> Value {
        json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 })
    }

    fn any_color_outputs_json(amount: u32) -> Value {
        json!([
            { "bundle": { "W": amount, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": amount, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": amount, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": amount, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": amount, "C": 0 } }
        ])
    }

    #[test]
    fn w8_mana_condition_admitted_lowering_and_fail_closed_diagnostics() {
        use _np_rules_native::game::artifacts::{CounterKind, ManaColor, ManaColorDomain};

        // Non-candidate returns None.
        let empty = json!({}).as_object().unwrap().clone();
        assert!(try_lower_w8_mana_condition(6, &empty).is_none());

        // Strict v6 converter checks.
        let counter = lower_w8_source_counter_cost(
            6,
            &W8ManaSourceCounterRemovalCost {
                amount: 1,
                counter_name: "charge".to_string(),
            },
        )
        .expect("charge counter should convert");
        assert_eq!(counter.counter, CounterKind::Charge);
        assert_eq!(counter.amount, 1);
        assert!(
            lower_w8_source_counter_cost(
                5,
                &W8ManaSourceCounterRemovalCost {
                    amount: 1,
                    counter_name: "charge".to_string(),
                },
            )
            .is_err()
        );

        assert_eq!(
            lower_w8_mana_activation_limit(W8ManaActivationLimit::OncePerTurn),
            ActivationUseLimit::OncePerTurn
        );
        assert_eq!(
            lower_w8_mana_activation_limit(W8ManaActivationLimit::ExhaustOnce),
            ActivationUseLimit::ExhaustOnce
        );

        let opts = lower_w8_mana_price_options(&[
            W8ManaCostOption {
                id: "u".to_string(),
                life_payment: 0,
                snow_payment: 0,
                requirements: W8ManaPrice {
                    u: 1,
                    ..W8ManaPrice::default()
                },
            },
            W8ManaCostOption {
                id: "r".to_string(),
                life_payment: 0,
                snow_payment: 0,
                requirements: W8ManaPrice {
                    r: 1,
                    ..W8ManaPrice::default()
                },
            },
        ])
        .expect("price options should convert");
        assert_eq!(opts.len(), 2);
        assert_eq!(opts[0].id, PriceOptionId(0));
        assert_eq!(opts[1].id, PriceOptionId(1));

        // 1. source_counter_removal_cost (Vivid land shape) lowers and validates.
        let mut counter_raw = base_tap_free_pinned(
            zero_mana_json(),
            "{T}, Remove a charge counter",
            false,
            0,
            any_color_outputs_json(1),
        );
        counter_raw.insert("tap_source".to_string(), json!(true));
        counter_raw.insert(
            "source_counter_removal_cost".to_string(),
            json!({
                "amount": 1,
                "counter_name": "charge",
                "schema_version": 1
            }),
        );
        assert!(
            try_lower_w8_mana_condition(5, &counter_raw)
                .unwrap()
                .is_err()
        );
        let counter_spec = try_lower_w8_mana_condition(6, &counter_raw)
            .unwrap()
            .expect("source_counter_removal_cost should lower and validate");
        assert_eq!(
            counter_spec.requirements.source_counter,
            Some(SourceCounterCost {
                counter: CounterKind::Charge,
                amount: 1,
                any_kind: false,
            })
        );
        assert_eq!(
            counter_spec.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            )))
        );
        assert!(counter_spec.validate(None).is_ok());

        // 2. activation_limit (Mardu Devotee / Shire Scarecrow shape) lowers and validates.
        let mut limit_raw = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            any_color_outputs_json(1),
        );
        limit_raw.insert("activation_limit".to_string(), json!("once_per_turn"));
        let limit_spec = try_lower_w8_mana_condition(6, &limit_raw)
            .unwrap()
            .expect("activation_limit should lower and validate");
        assert_eq!(
            limit_spec.requirements.limit,
            Some(ActivationUseLimit::OncePerTurn)
        );
        assert!(limit_spec.validate(None).is_ok());

        // 4. mana_cost_options (Fetid Heath / Graven Cairns shape) lowers and validates.
        let mut options_raw = base_tap_free_pinned(
            zero_mana_json(),
            "{B/W}, {T}",
            false,
            0,
            json!([{ "bundle": { "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } }]),
        );
        options_raw.insert("tap_source".to_string(), json!(true));
        options_raw.insert("complex_symbols".to_string(), json!(["W/B"]));
        options_raw.insert(
            "mana_cost_options".to_string(),
            json!([
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                },
                {
                    "id": "complex-2",
                    "life_payment": 0,
                    "requirements": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                }
            ]),
        );
        let options_spec = try_lower_w8_mana_condition(6, &options_raw)
            .unwrap()
            .expect("mana_cost_options should lower and validate");
        assert_eq!(options_spec.requirements.price_options.len(), 2);
        assert!(options_spec.validate(None).is_ok());

        // 4b. Full filter-land combination output ({W}{W}, {W}{B}, or {B}{B}) lowers to
        // schema-v6 ManaOutput::Combination; incomplete multi-color sets still fail closed.
        let mut filter_raw = options_raw.clone();
        filter_raw.insert(
            "fixed_mana_outputs".to_string(),
            json!([
                { "bundle": { "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
                { "bundle": { "W": 1, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } },
                { "bundle": { "W": 0, "U": 0, "B": 2, "R": 0, "G": 0, "C": 0 } }
            ]),
        );
        let filter_spec = try_lower_w8_mana_condition(6, &filter_raw)
            .unwrap()
            .expect("filter-land combination output should lower and validate at schema-v6");
        assert_eq!(
            filter_spec.result,
            ActivationResult::Mana(ManaOutput::Combination {
                amount: 2,
                domain: ManaColorDomain::FixedColors(vec![ManaColor::White, ManaColor::Black]),
                distinct_colors: false,
            })
        );
        assert!(filter_spec.validate_for_version(None, 6).is_ok());
        assert!(filter_spec.validate_for_version(None, 5).is_err());

        let mut incomplete_filter_raw = options_raw.clone();
        incomplete_filter_raw.insert(
            "fixed_mana_outputs".to_string(),
            json!([
                { "bundle": { "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
                { "bundle": { "W": 1, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } }
            ]),
        );
        let incomplete_err = try_lower_w8_mana_condition(6, &incomplete_filter_raw)
            .unwrap()
            .expect_err("incomplete multi-color combination must fail closed");
        assert!(
            incomplete_err
                .message
                .contains("multi-option output must contain exactly one color per bundle")
        );

        // 6. Supported ManaSpendRestriction variants lower and validate.
        for (wire, expected) in [
            ("kicked_spell_only", ManaSpendRestriction::KickedSpellOnly),
            (
                "mana-restriction-v1|ability.any=*",
                ManaSpendRestriction::AbilityAny,
            ),
            (
                "mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire",
                ManaSpendRestriction::SpellSubtypesAny(vec![
                    "cleric".to_string(),
                    "demon".to_string(),
                    "vampire".to_string(),
                ]),
            ),
        ] {
            let mut restriction_raw = counter_raw.clone();
            restriction_raw.insert("mana_spend_restriction".to_string(), json!(wire));
            let spec = try_lower_w8_mana_condition(6, &restriction_raw)
                .unwrap()
                .expect("supported mana_spend_restriction should lower");
            assert_eq!(spec.spend_restriction, Some(expected));
            assert!(spec.validate(None).is_ok());
        }

        // Still-blocked cases fail closed with exact diagnostics.
        let partial_counter_raw = json!({
            "source_counter_removal_cost": {
                "amount": 1,
                "counter_name": "charge",
                "schema_version": 1
            }
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &partial_counter_raw)
            .unwrap()
            .expect_err("missing required mana/tap_source/fixed_mana_outputs must fail closed");
        assert!(err.message.contains("missing required `mana` field"));

        let placement_raw = json!({
            "source_counter_placement_cost": {
                "counter_name": "-0/-1",
                "recipient_scope": "source",
                "schema_version": 1
            }
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &placement_raw)
            .unwrap()
            .expect_err("Wall of Roots -0/-1 placement must fail closed");
        assert!(err.message.contains("-0/-1"));

        let artifact_restriction_raw = json!({
            "mana_spend_restriction": "artifact_spell_or_ability"
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &artifact_restriction_raw)
            .unwrap()
            .expect_err("artifact_spell_or_ability must fail closed");
        assert!(err.message.contains("artifact_spell_or_ability"));
    }
}
