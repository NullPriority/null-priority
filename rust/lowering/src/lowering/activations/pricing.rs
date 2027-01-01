//! Complex mana symbol expansion, price options, gain-life builtins, and compact cost schema checks.

use std::collections::BTreeSet;
use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_str, exact_u16, exact_u32, is_version_one};
use crate::lowering::costs::{checked_mana_vector, parse_printed_mana_cost};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation_requirements::{ActivationPriceOption, PriceOptionId};
use _np_rules_native::game::artifacts::{ManaColor, ManaCost};

use super::catalog::{ActivationFlags, MANA_COST_OPTIONS_CAPABILITY, MAX_COMPLEX_OPTIONS, TWO_COLOR_HYBRIDS, mana_is_nonzero};

fn is_valid_complex_symbol(token: &str) -> bool {
    if matches!(token, "X" | "S") || TWO_COLOR_HYBRIDS.contains(&token) {
        return true;
    }
    if let Some(base) = token.strip_suffix("/P") {
        return matches!(base, "W" | "U" | "B" | "R" | "G") || TWO_COLOR_HYBRIDS.contains(&base);
    }
    if let Some(color) = token
        .strip_prefix("2/")
        .or_else(|| token.strip_prefix("C/"))
    {
        return matches!(color, "W" | "U" | "B" | "R" | "G");
    }
    false
}

fn complex_symbol_choices(token: &str) -> Option<Vec<(Option<ManaColor>, u16, u32, u16)>> {
    // Each arm is `(optional_colored_mana, generic_mana, life_payment, snow_payment)`.
    if token == "S" {
        return Some(vec![(None, 0, 0, 1)]);
    }
    if !is_valid_complex_symbol(token) || token == "X" {
        return None;
    }
    let mut choices = Vec::new();
    for part in token.split('/') {
        let arm = match part {
            "P" => (None, 0, 2, 0),
            "2" => (None, 2, 0, 0),
            "W" => (Some(ManaColor::White), 0, 0, 0),
            "U" => (Some(ManaColor::Blue), 0, 0, 0),
            "B" => (Some(ManaColor::Black), 0, 0, 0),
            "R" => (Some(ManaColor::Red), 0, 0, 0),
            "G" => (Some(ManaColor::Green), 0, 0, 0),
            "C" => (Some(ManaColor::Colorless), 0, 0, 0),
            _ => return None,
        };
        choices.push(arm);
    }
    Some(choices)
}

pub(super) fn expand_complex_price_options(
    base_mana: ManaCost,
    complex_symbols: &[String],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    if complex_symbols.is_empty() {
        return Ok(Vec::new());
    }
    // Canonical sort key matching Python `_option_key`: (life, snow, generic, W, U, B, R, G, C).
    type OptionKey = (u32, u16, u16, [u16; 6]);
    let mut variants: Vec<OptionKey> = vec![(0, 0, base_mana.generic, base_mana.colored)];
    for raw_symbol in complex_symbols {
        let upper = raw_symbol.to_ascii_uppercase();
        if upper == "X" {
            return Err(LoweringError::native(
                "variable X activation mana options are not supported",
            ));
        }
        let choices = complex_symbol_choices(&upper).ok_or_else(|| {
            LoweringError::native(format!(
                "activation complex mana symbol {raw_symbol:?} is unsupported"
            ))
        })?;
        let mut expanded = Vec::with_capacity(variants.len() * choices.len());
        for (life, snow, generic, colored) in &variants {
            for (color_opt, add_generic, add_life, add_snow) in &choices {
                let mut next_colored = *colored;
                if let Some(color) = color_opt {
                    next_colored[color.index()] = next_colored[color.index()]
                        .checked_add(1)
                        .ok_or_else(|| LoweringError::native("activation mana option overflow"))?;
                }
                let next_generic = generic
                    .checked_add(*add_generic)
                    .ok_or_else(|| LoweringError::native("activation generic option overflow"))?;
                let next_life = life
                    .checked_add(*add_life)
                    .ok_or_else(|| LoweringError::native("activation life option overflow"))?;
                let next_snow = snow
                    .checked_add(*add_snow)
                    .ok_or_else(|| LoweringError::native("activation snow option overflow"))?;
                expanded.push((next_life, next_snow, next_generic, next_colored));
            }
        }
        expanded.sort_unstable();
        expanded.dedup();
        if expanded.len() > MAX_COMPLEX_OPTIONS {
            return Err(LoweringError::native(
                "activation price options exceed closed expansion bounds",
            ));
        }
        variants = expanded;
    }
    let mut lowered = Vec::with_capacity(variants.len());
    for (ordinal, (life, snow, generic, colored)) in variants.into_iter().enumerate() {
        let id = u16::try_from(ordinal)
            .map_err(|_| LoweringError::native("activation price option id exceeds u16"))?;
        lowered.push(ActivationPriceOption {
            id: PriceOptionId(id),
            mana: ManaCost { generic, colored },
            life,
            snow,
        });
    }
    Ok(lowered)
}

fn parse_raw_price_option(
    raw: &Value,
) -> LoweringResult<(String, Option<(u32, u16, u16, [u16; 6])>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("activation mana-cost option must be an object"))?;
    if map.len() != 5
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || !map.contains_key("id")
        || !map.contains_key("requirements")
        || !map.contains_key("life_payment")
        || !map.contains_key("snow_payment")
    {
        return Err(LoweringError::native(
            "activation mana-cost options use a closed schema",
        ));
    }
    let id = exact_str(&map["id"], "activation option id")?;
    if id.trim().is_empty() {
        return Err(LoweringError::native(
            "activation mana-cost option identity is invalid",
        ));
    }
    let mana = checked_mana_vector(&map["requirements"], true, "activation option requirements")?;
    let life = exact_u32(&map["life_payment"], "activation option life_payment")?;
    let snow = exact_u16(&map["snow_payment"], "activation option snow_payment")?;
    Ok((
        id.to_string(),
        Some((life, snow, mana.generic, mana.colored)),
    ))
}

fn tail_has_unexpected_mana_symbol(tail: &str) -> bool {
    let mut rest = tail;
    while let Some((_, after_open)) = rest.split_once('{') {
        let Some((symbol, after_close)) = after_open.split_once('}') else {
            return true;
        };
        let upper = symbol.to_ascii_uppercase();
        if matches!(upper.as_str(), "Q" | "W" | "U" | "B" | "R" | "G" | "C")
            || (!upper.is_empty() && upper.bytes().all(|c| c.is_ascii_digit()))
            || is_valid_complex_symbol(&upper)
        {
            return true;
        }
        rest = after_close;
    }
    false
}

fn derive_complex_symbols_from_cost_text(
    cost_text: &str,
    mana: ManaCost,
) -> LoweringResult<Vec<String>> {
    let (head, tail) = match cost_text.split_once(',') {
        Some((head, tail)) => (head.trim(), Some(tail)),
        None => (cost_text.trim(), None),
    };
    if tail.is_some_and(tail_has_unexpected_mana_symbol) {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let (parsed_mana, parsed_complex) = parse_printed_mana_cost(Some(head))?;
    if parsed_mana != mana || parsed_complex.is_empty() {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    Ok(parsed_complex)
}

pub(super) fn is_verified_gain_life_builtin_key(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    flags: ActivationFlags,
) -> bool {
    if ctx.schema_version < 6 || flags.mana_ability {
        return false;
    }
    let Some(suffix) = raw
        .get("builtin_semantic_key")
        .and_then(Value::as_str)
        .and_then(|key| key.strip_prefix("builtin:gain-life:"))
    else {
        return false;
    };
    let Ok(amount) = suffix.parse::<u32>() else {
        return false;
    };
    amount > 0
        && suffix == amount.to_string()
        && ability.template_id() == Some("gain-life-controller-v1")
        && ability.has_capability("life.change.effect")
        && ability.target_schema.is_none()
        && raw.get("target_schema").is_none_or(Value::is_null)
        && ability.effects == [json!({"op": "life", "player": "$controller", "delta": amount})]
}

#[allow(clippy::too_many_arguments)]
pub(super) fn compact_cost_schema_matches(
    cost_schema: Option<&Value>,
    mana: ManaCost,
    flags: ActivationFlags,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    has_price_options: bool,
    has_supplemental: bool,
    has_source_counter_cost: bool,
    has_limit: bool,
) -> bool {
    if exile_source
        || life_payment > 0
        || loyalty_delta.is_some()
        || has_price_options
        || has_supplemental
        || has_source_counter_cost
        || has_limit
    {
        return false;
    }
    let Some(map) = cost_schema.and_then(Value::as_object) else {
        return false;
    };
    if map.is_empty()
        || !map.keys().all(|key| {
            matches!(
                key.as_str(),
                "mana" | "tap" | "tap_source" | "sacrifice_source"
            )
        })
        || (map.contains_key("tap") && map.contains_key("tap_source"))
    {
        return false;
    }
    let Some(mana_str) = map.get("mana").and_then(Value::as_str) else {
        return false;
    };
    let Ok((parsed_mana, complex)) = parse_printed_mana_cost(Some(mana_str)) else {
        return false;
    };
    if !complex.is_empty() || parsed_mana != mana {
        return false;
    }
    let tap_matches = match map.get("tap").or_else(|| map.get("tap_source")) {
        None => !flags.tap_source,
        Some(value) => value.as_bool() == Some(flags.tap_source),
    };
    let sac_matches = match map.get("sacrifice_source") {
        None => !flags.sacrifice_source,
        Some(value) => value.as_bool() == Some(flags.sacrifice_source),
    };
    tap_matches && sac_matches
}

pub(super) fn derive_fixed_alternative_price_options(
    cost_text: &str,
    base_mana: ManaCost,
    tap_source: bool,
    raw_list: &[Value],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let expected_tail = if tap_source { Some("{T}") } else { None };
    let mut parts: Vec<&str> = Vec::new();
    let mut rest = cost_text;
    while let Some((left, right)) = rest.split_once(" or ") {
        parts.push(left.trim());
        rest = right;
    }
    parts.push(rest.trim());
    if parts.len() < 2 || parts.len() != raw_list.len() {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }

    let mut alts = Vec::with_capacity(parts.len());
    for part in parts {
        let (mana_part, tail) = match part.split_once(',') {
            Some((head, tail)) => (head.trim(), Some(tail.trim())),
            None => (part, None),
        };
        if tail != expected_tail {
            return Err(LoweringError::native(
                "activation mana cost options require schema-v6 verified complex price proof",
            ));
        }
        let (parsed_mana, parsed_complex) = parse_printed_mana_cost(Some(mana_part))?;
        if !parsed_complex.is_empty() || !mana_is_nonzero(parsed_mana) {
            return Err(LoweringError::native(
                "activation mana cost options require schema-v6 verified complex price proof",
            ));
        }
        alts.push(parsed_mana);
    }

    if alts[0] != base_mana {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }

    let mut seen_ids = BTreeSet::new();
    let mut seen_prices = BTreeSet::new();
    let mut lowered = Vec::with_capacity(alts.len());
    for (index, (raw_opt, alt_mana)) in raw_list.iter().zip(alts).enumerate() {
        let (id, key) = parse_raw_price_option(raw_opt)?;
        let expected_id = format!("fixed-alternative:{}", index + 1);
        let expected_key = Some((0u32, 0u16, alt_mana.generic, alt_mana.colored));
        let price_tuple = (alt_mana.generic, alt_mana.colored);
        if id != expected_id
            || key != expected_key
            || !seen_ids.insert(id)
            || !seen_prices.insert(price_tuple)
        {
            return Err(LoweringError::native(
                "activation mana cost options do not match their exact fixed-alternative price proof",
            ));
        }
        let ordinal = u16::try_from(index)
            .map_err(|_| LoweringError::native("activation price option id exceeds u16"))?;
        lowered.push(ActivationPriceOption {
            id: PriceOptionId(ordinal),
            mana: alt_mana,
            life: 0,
            snow: 0,
        });
    }
    Ok(lowered)
}

fn is_power_up_ability(ability: &AbilityIR) -> bool {
    ability.cost_schema.as_ref().is_some_and(|schema| {
        schema.get("power_up").is_some_and(|v| !v.is_null())
            || schema.get("activation_limit").and_then(Value::as_str) == Some("power_up_once")
    })
}

fn derive_power_up_base_price_option(
    cost_text: &str,
    mana: ManaCost,
    raw_opt: &Value,
) -> LoweringResult<Vec<ActivationPriceOption>> {
    if cost_text.to_ascii_lowercase().contains(" or ") {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let (head, tail) = match cost_text.split_once(',') {
        Some((head, tail)) => (head.trim(), Some(tail)),
        None => (cost_text.trim(), None),
    };
    if tail.is_some_and(tail_has_unexpected_mana_symbol) {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    let (parsed_mana, parsed_complex) = parse_printed_mana_cost(Some(head))?;
    if !parsed_complex.is_empty() || parsed_mana != mana || !mana_is_nonzero(mana) {
        return Err(LoweringError::native(
            "activation mana cost options do not match their exact power-up base price proof",
        ));
    }
    let (id, key) = parse_raw_price_option(raw_opt)?;
    let expected_key = Some((0u32, 0u16, mana.generic, mana.colored));
    if id != "power-up-base" || key != expected_key {
        return Err(LoweringError::native(
            "activation mana cost options do not match their exact power-up base price proof",
        ));
    }
    Ok(vec![ActivationPriceOption {
        id: PriceOptionId(0),
        mana,
        life: 0,
        snow: 0,
    }])
}

pub(super) fn price_options(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_options: &Value,
    raw_symbols: Option<&Value>,
    mana: ManaCost,
    cost_text: &str,
    tap_source: bool,
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let list = raw_options.as_array().ok_or_else(|| {
        LoweringError::native("activation mana cost options must be a JSON array")
    })?;
    if list.is_empty() {
        return Ok(Vec::new());
    }
    let symbols_value = raw_symbols.ok_or_else(|| {
        LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        )
    })?;
    let symbols_list = symbols_value.as_array().ok_or_else(|| {
        LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        )
    })?;
    if ctx.schema_version < 6
        || list.len() > usize::from(u16::MAX)
        || !ability.has_capability(MANA_COST_OPTIONS_CAPABILITY)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|s| s.get("mana_cost_options"))
            != Some(raw_options)
        || ability
            .cost_schema
            .as_ref()
            .and_then(|s| s.get("complex_symbols"))
            != Some(symbols_value)
    {
        return Err(LoweringError::native(
            "activation mana cost options require schema-v6 verified complex price proof",
        ));
    }
    // `oracle-ir-v1301` omits complex symbols from `complex_symbols` while keeping them
    // in `cost_text` and emitting the expanded `mana_cost_options`. Re-derive and verify
    // the exact expansion against `cost_text` instead of trusting unproved options.
    if symbols_list.is_empty()
        && cost_text.split(" or ").skip(1).any(|alternative| alternative.trim_start().starts_with('{'))
    {
        return derive_fixed_alternative_price_options(cost_text, mana, tap_source, list);
    }
    if symbols_list.is_empty() && list.len() == 1 && is_power_up_ability(ability) {
        return derive_power_up_base_price_option(cost_text, mana, &list[0]);
    }
    let untap = ability.cost_schema.as_ref()
        .and_then(|schema| schema.get("untap_source"))
        .and_then(Value::as_bool) == Some(true);
    let symbols = if untap || cost_text.to_ascii_uppercase().contains("{Q}") {
        // The catalog and cost schema are independently compared by lower_activation.
        // Remove exactly one paid untap tail, never an arbitrary extra cost.
        let invalid = || LoweringError::native("hybrid untap price requires one printed hybrid and a paid {Q}");
        let head = cost_text.strip_suffix(", {Q}").ok_or_else(invalid)?;
        if !untap || tap_source || !symbols_list.is_empty() || head.contains(',')
            || ability.event != "activate" || ability.active_zone != "battlefield"
            || list.len() != 2
        {
            return Err(invalid());
        }
        let parsed = derive_complex_symbols_from_cost_text(head, mana)?;
        if !matches!(parsed.as_slice(), [symbol] if TWO_COLOR_HYBRIDS.contains(&symbol.as_str())) {
            return Err(invalid());
        }
        parsed
    } else if symbols_list.is_empty() {
        derive_complex_symbols_from_cost_text(cost_text, mana)?
    } else {
        if cost_text.split_once(',').is_some_and(|(_, tail)| tail_has_unexpected_mana_symbol(tail)) {
            return Err(LoweringError::native(
                "activation complex price has an unrepresented mana symbol after the mana clause",
            ));
        }
        let mut parsed = Vec::with_capacity(symbols_list.len());
        for entry in symbols_list {
            let token = exact_str(entry, "complex symbol")?;
            if token.is_empty() || !token.is_ascii() {
                return Err(LoweringError::native(format!(
                    "activation complex mana price contains a malformed symbol {token:?}"
                )));
            }
            let upper = token.to_ascii_uppercase();
            if matches!(upper.as_str(), "W" | "U" | "B" | "R" | "G" | "C")
                || upper.bytes().all(|b| b.is_ascii_digit())
            {
                return Err(LoweringError::native(format!(
                    "activation complex mana price mixes ordinary symbol {token:?} into complex_symbols"
                )));
            }
            parsed.push(upper);
        }
        parsed
    };

    let expected = expand_complex_price_options(mana, &symbols)?;
    if expected.is_empty() || list.len() != expected.len() {
        return Err(LoweringError::native(
            "activation mana cost options do not match their exact complex symbol expansion",
        ));
    }
    let multiple = expected.len() > 1;
    let mut seen_ids = BTreeSet::new();
    for (index, (raw_opt, exp)) in list.iter().zip(&expected).enumerate() {
        let (id, key) = parse_raw_price_option(raw_opt)?;
        let expected_id = if multiple {
            format!("complex-{}", index + 1)
        } else {
            "complex".to_string()
        };
        let expected_key = Some((exp.life, exp.snow, exp.mana.generic, exp.mana.colored));
        if id != expected_id || key != expected_key || !seen_ids.insert(id) {
            return Err(LoweringError::native(
                "activation mana cost options do not match their exact complex symbol expansion",
            ));
        }
    }
    Ok(expected)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    fn base_option(id: &str, generic: u16, white: u16, life: u32, snow: u16) -> Value {
        json!({
            "schema_version": 1,
            "id": id,
            "requirements": {
                "GENERIC": generic,
                "W": white,
                "U": 0,
                "B": 0,
                "R": 0,
                "G": 0,
                "C": 0
            },
            "life_payment": life,
            "snow_payment": snow
        })
    }

    fn power_up_ability(options: &Value, extra_key: (&str, Value)) -> AbilityIR {
        let mut cost = Map::new();
        cost.insert("complex_symbols".into(), json!([]));
        cost.insert("mana_cost_options".into(), options.clone());
        cost.insert(extra_key.0.into(), extra_key.1);
        AbilityIR {
            capability_dependencies: vec![MANA_COST_OPTIONS_CAPABILITY.to_string()],
            cost_schema: Some(Value::Object(cost)),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn hybrid_mana_expands_independently_of_sacrifice_union() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let symbols = json!([]);
        let zero = ManaCost { generic:0, colored:[0;6] };
        let price = |red, black| {
            let mut val = base_option(&format!("complex-{}", black + 1), 0, 0, 0, 0);
            val["requirements"]["R"] = json!(red);
            val["requirements"]["B"] = json!(black);
            val
        };
        let options = json!([price(3,0), price(2,1), price(1,2), price(0,3)]);
        let ability = power_up_ability(&options, ("choices", json!([])));
        let cost = "{B/R}{B/R}{B/R}, Sacrifice another creature or an artifact";
        let lowered = price_options(&ctx, &ability, &options, Some(&symbols), zero, cost, false).unwrap();
        assert_eq!(lowered.iter().map(|option| option.mana.colored).collect::<Vec<_>>(),
            [[0,0,0,3,0,0], [0,0,1,2,0,0], [0,0,2,1,0,0], [0,0,3,0,0,0]]);
        for wrong_tail in [
            "{B/R}{B/R}{B/R}, Sacrifice another creature or pay {1}",
            "{B/R}{B/R}{B/R}, Sacrifice another creature or pay {R}",
        ] {
            assert!(price_options(&ctx, &ability, &options, Some(&symbols), zero, wrong_tail, false).is_err());
        }

        let explicit = json!(["B/R", "B/R", "B/R"]);
        let mut with_symbols = ability.clone();
        with_symbols.cost_schema.as_mut().unwrap()["complex_symbols"] = explicit.clone();
        assert_eq!(price_options(&ctx, &with_symbols, &options, Some(&explicit), zero, cost, false).unwrap(), lowered);
        assert!(price_options(&ctx, &with_symbols, &options, Some(&explicit), zero,
            "{B/R}{B/R}{B/R}, Sacrifice another creature or pay {1}", false).is_err());
        assert!(price_options(&ctx, &ability, &options, Some(&symbols), zero,
            "{B/R}{B/R}, Sacrifice another creature or an artifact", false).is_err());
    }

    #[test]
    fn validates_power_up_base_price_option_strictly() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana = ManaCost {
            generic: 2,
            colored: [1, 0, 0, 0, 0, 0],
        };
        let valid_opts = json!([base_option("power-up-base", 2, 1, 0, 0)]);
        let symbols = json!([]);

        let by_limit = power_up_ability(&valid_opts, ("activation_limit", json!("power_up_once")));
        let lowered = price_options(
            &ctx,
            &by_limit,
            &valid_opts,
            Some(&symbols),
            mana,
            "{2}{W}",
            false,
        )
        .unwrap();
        assert_eq!(
            lowered,
            vec![ActivationPriceOption {
                id: PriceOptionId(0),
                mana,
                life: 0,
                snow: 0,
            }]
        );

        let by_flag = power_up_ability(&valid_opts, ("power_up", json!({ "stage": 1 })));
        assert!(
            price_options(
                &ctx,
                &by_flag,
                &valid_opts,
                Some(&symbols),
                mana,
                "{2}{W}, {T}",
                true,
            )
            .is_ok()
        );

        // Wrong id, non-zero life/snow, mismatched mana, complex symbol, and non-power-up fail closed.
        for bad_opts in [
            json!([base_option("complex", 2, 1, 0, 0)]),
            json!([base_option("power-up-base", 2, 1, 2, 0)]),
            json!([base_option("power-up-base", 2, 1, 0, 1)]),
            json!([base_option("power-up-base", 3, 1, 0, 0)]),
        ] {
            let ab = power_up_ability(&bad_opts, ("activation_limit", json!("power_up_once")));
            assert!(
                price_options(&ctx, &ab, &bad_opts, Some(&symbols), mana, "{2}{W}", false)
                    .is_err()
            );
        }
        assert!(
            price_options(
                &ctx,
                &by_limit,
                &valid_opts,
                Some(&symbols),
                mana,
                "{2}{W/U}",
                false,
            )
            .is_err()
        );
        let non_power_up = power_up_ability(&valid_opts, ("activation_limit", json!("once_per_turn")));
        assert!(
            price_options(
                &ctx,
                &non_power_up,
                &valid_opts,
                Some(&symbols),
                mana,
                "{2}{W}",
                false,
            )
            .is_err()
        );
    }
}
