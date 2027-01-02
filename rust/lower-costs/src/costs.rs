//! Exact price schemas, printed mana syntax and price-dependent operand grammar.
//!
//! Complete spell-price and permission composition remains in `np-lowering`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod additional;
pub mod alternative;
pub mod announced_x;
pub mod energy;
pub mod multikicker;
pub mod reductions;
pub mod sacrifice;
pub mod splice;
pub mod allocated_damage;

use np_card_program::artifacts::ManaCost;
use np_card_program::artifacts::cost::{ExtendedManaCost, parse_special_mana_symbol};
use np_lowering_input::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys, exact_u16};
use serde_json::{Map, Value};

const MANA_KEYS: [&str; 7] = ["GENERIC", "W", "U", "B", "R", "G", "C"];
const TWO_COLOR_HYBRIDS: [&str; 10] = [
    "W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U",
];

pub const MULTIKICKER_COST_HANDLER: &str = "casting.multikicker.fixed-mana.v1";

fn is_canonical_ordinary_token(token: &str) -> bool {
    token == "0"
        || (!token.is_empty()
            && token.as_bytes()[0].is_ascii_digit()
            && token.as_bytes()[0] != b'0'
            && token.bytes().all(|byte| byte.is_ascii_digit()))
}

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

/// Parse one verified printed mana cost string into fixed `ManaCost` plus all
/// valid complex CR 107.4 symbols preserved verbatim in source order.
///
/// Handles ordinary (`{G}`, `{2}`, `{C}`), hybrid (`{G/W}`), twobrid (`{2/R}`,
/// `{C/G}`), Phyrexian (`{U/P}`, `{W/U/P}`), snow (`{S}`), and `{X}` symbols
/// without silently dropping or flattening complex symbols into generic mana.
///
/// Color array order matches `np_card_program::artifacts::ManaColor`: `[W, U, B, R, G, C]`.
pub fn parse_printed_mana_cost(raw: Option<&str>) -> LoweringResult<(ManaCost, Vec<String>)> {
    let mut cost = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let mut complex = Vec::new();
    let Some(raw_text) = raw else {
        return Ok((cost, complex));
    };
    // Preserve the land preflight sentinel for empty printed mana cost.
    if raw_text.is_empty() {
        return Ok((cost, complex));
    }
    if !raw_text.is_ascii() {
        return Err(LoweringError::native(format!(
            "malformed printed mana price {raw_text:?}: non-ASCII symbol"
        )));
    }
    if !raw_text.starts_with('{') || !raw_text.ends_with('}') {
        return Err(LoweringError::native(format!(
            "malformed printed mana price {raw_text:?}: expected consecutive braced mana symbols"
        )));
    }

    let mut rest = raw_text;
    while !rest.is_empty() {
        let after_open = rest.strip_prefix('{').ok_or_else(|| {
            LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: expected '{{'"
            ))
        })?;
        let (symbol_raw, after_close) = after_open.split_once('}').ok_or_else(|| {
            LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: unclosed '{{'"
            ))
        })?;
        if symbol_raw.is_empty() || symbol_raw.contains('{') {
            return Err(LoweringError::native(format!(
                "malformed printed mana price {raw_text:?}: invalid symbol delimiters"
            )));
        }
        let token = symbol_raw.to_ascii_uppercase();
        match token.as_str() {
            "W" => {
                cost.colored[0] = cost.colored[0].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "U" => {
                cost.colored[1] = cost.colored[1].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "B" => {
                cost.colored[2] = cost.colored[2].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "R" => {
                cost.colored[3] = cost.colored[3].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "G" => {
                cost.colored[4] = cost.colored[4].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            "C" => {
                cost.colored[5] = cost.colored[5].checked_add(1).ok_or_else(|| {
                    LoweringError::native(format!("mana count overflow in {raw_text:?}"))
                })?;
            }
            other if is_canonical_ordinary_token(other) => {
                let amount: u16 = other.parse().map_err(|_| {
                    LoweringError::native(format!("generic mana overflow in {raw_text:?}"))
                })?;
                cost.generic = cost.generic.checked_add(amount).ok_or_else(|| {
                    LoweringError::native(format!("generic mana overflow in {raw_text:?}"))
                })?;
            }
            other if is_valid_complex_symbol(other) => {
                complex.push(token);
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "malformed printed mana price {raw_text:?}: invalid printed mana symbol {symbol_raw:?}"
                )));
            }
        }
        rest = after_close;
    }

    Ok((cost, complex))
}

/// Validate and normalize one bounded ordinary mana vector JSON object to `ManaCost`.
pub fn checked_mana_vector(raw: &Value, allow_zero: bool, label: &str) -> LoweringResult<ManaCost> {
    let map = raw.as_object().ok_or_else(|| {
        let qualifier = if allow_zero {
            "nonnegative"
        } else {
            "positive"
        };
        LoweringError::native(format!(
            "{label} requires one {qualifier} bounded ordinary mana vector"
        ))
    })?;
    if !has_exact_keys(map, &MANA_KEYS) {
        let qualifier = if allow_zero {
            "nonnegative"
        } else {
            "positive"
        };
        return Err(LoweringError::native(format!(
            "{label} requires one {qualifier} bounded ordinary mana vector"
        )));
    }
    let generic = exact_u16(&map["GENERIC"], label)?;
    let colored = [
        exact_u16(&map["W"], label)?,
        exact_u16(&map["U"], label)?,
        exact_u16(&map["B"], label)?,
        exact_u16(&map["R"], label)?,
        exact_u16(&map["G"], label)?,
        exact_u16(&map["C"], label)?,
    ];
    if !allow_zero && generic == 0 && colored == [0; 6] {
        return Err(LoweringError::native(format!(
            "{label} requires one positive bounded ordinary mana vector"
        )));
    }
    Ok(ManaCost { generic, colored })
}

pub fn require_matching_ordinary_cost_text(
    cost_text: &str,
    expected: ManaCost,
    label: &str,
) -> LoweringResult<()> {
    let (parsed, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if !complex.is_empty() || parsed != expected {
        return Err(LoweringError::native(format!(
            "{label} mana vector does not match its cost text {cost_text:?}"
        )));
    }
    Ok(())
}

pub fn other_query_fields_are_default(
    map: &Map<String, Value>,
    allowed_non_default: &[&str],
) -> bool {
    map.iter().all(|(key, value)| {
        if allowed_non_default.contains(&key.as_str()) || key == "_serialization_version" {
            return true;
        }
        match key.as_str() {
            "include_phased_out" | "controlled_by_nonowner" => value.as_bool() == Some(false),
            _ => value.is_null() || value.as_array().is_some_and(Vec::is_empty),
        }
    })
}

pub fn parse_extended_mana_cost(
    complex_symbols: &[String],
) -> LoweringResult<Option<ExtendedManaCost>> {
    if complex_symbols.is_empty() || complex_symbols.iter().all(|symbol| symbol == "X") {
        return Ok(None);
    }
    let mut symbols = Vec::with_capacity(complex_symbols.len());
    for raw in complex_symbols.iter().filter(|symbol| symbol.as_str() != "X") {
        let parsed =
            parse_special_mana_symbol(raw).map_err(|err| LoweringError::native(err.to_string()))?;
        symbols.push(parsed);
    }
    let extended = ExtendedManaCost {
        symbols,
        x_count: 0,
    };
    extended
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(extended))
}
