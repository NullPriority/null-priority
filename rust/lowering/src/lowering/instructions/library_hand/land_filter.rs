//! Selector and LibraryCardFilter lowering helpers for library search operations.
//! Split from lowering::w9_land_search.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::object_predicate::{MAX_ANY_OF_BRANCHES, ManaValueFilter};
use _np_rules_native::game::artifacts::{CardType, LibraryCardFilter, ManaColor};

use crate::lowering::context::{
    LoweringResult, as_u16, card_type_from_name, err, exact_keys, mana_color_from_symbol, str_field,
};

const ALLOWED_SELECTOR_KEYS: &[&str] = &[
    "types",
    "types_any",
    "subtypes",
    "subtypes_all",
    "subtypes_any",
    "supertypes",
    "excluded_types",
    "excluded_supertypes",
    "colors_any",
    "colorless",
    "names",
    "mana_value",
    "alternatives",
];

pub(crate) const ALLOWED_SUPERTYPES: &[&str] = &["basic", "legendary", "snow", "world"];

/// Mirrors `MAX_LIBRARY_FILTER_DEPTH` in `artifacts/private_selection.rs`.
const MAX_LIBRARY_FILTER_DEPTH: usize = 4;

pub(crate) fn as_u32(value: &Value) -> Option<u32> {
    value.as_u64().and_then(|raw| u32::try_from(raw).ok())
}

pub(crate) fn has_only_allowed_keys(map: &Map<String, Value>, allowed: &[&str]) -> Option<String> {
    map.keys()
        .find(|key| !allowed.contains(&key.as_str()))
        .cloned()
}

pub(crate) fn single_str_array(value: &Value) -> Option<&str> {
    let items = value.as_array()?;
    (items.len() == 1).then_some(())?;
    items[0].as_str()
}

pub(crate) fn is_single_str_array(value: &Value, expected: &str) -> bool {
    single_str_array(value) == Some(expected)
}

pub(crate) fn is_basic_land_selector(selector: &Map<String, Value>) -> bool {
    exact_keys(selector, &["supertypes", "types"])
        && is_single_str_array(&selector["supertypes"], "basic")
        && is_single_str_array(&selector["types"], "land")
}

/// Strictly lower a search selector JSON object into a validated `LibraryCardFilter`.
///
/// Returns `(filter, uses_announced_x)`. Fails closed on empty/unrestricted selectors
/// because `LibrarySelection::SearchLibrary` always permits failing to find (CR 701.19b).
pub(crate) fn lower_library_card_filter(
    selector: &Map<String, Value>,
) -> LoweringResult<(LibraryCardFilter, bool)> {
    let filter = lower_library_card_filter_depth(selector, 0)?;
    if filter.is_empty() {
        return Err(err(
            "unrestricted library search requires mandatory-selection support (fail-to-find not allowed)",
        ));
    }
    filter.validate().map_err(|e| err(e.detail))?;
    let uses_x = filter_uses_announced_x(&filter);
    Ok((filter, uses_x))
}

fn lower_library_card_filter_depth(
    selector: &Map<String, Value>,
    depth: usize,
) -> LoweringResult<LibraryCardFilter> {
    if depth > MAX_LIBRARY_FILTER_DEPTH {
        return Err(err("library card filter nesting exceeds maximum depth"));
    }
    if let Some(bad_key) = has_only_allowed_keys(selector, ALLOWED_SELECTOR_KEYS) {
        return Err(err(format!(
            "land search selector carries unsupported field `{bad_key}`"
        )));
    }

    let mut filter = LibraryCardFilter::default();

    if let Some(val) = selector.get("types") {
        filter.types_all = parse_card_type_list(val, "selector.types")?;
    }
    if let Some(val) = selector.get("types_any") {
        filter.types_any = parse_card_type_list(val, "selector.types_any")?;
    }
    if selector.contains_key("subtypes") && selector.contains_key("subtypes_all") {
        return Err(err(
            "selector cannot specify both `subtypes` and `subtypes_all`",
        ));
    }
    if let Some(val) = selector
        .get("subtypes")
        .or_else(|| selector.get("subtypes_all"))
    {
        filter.subtypes_all = parse_nonempty_lower_list(val, "selector.subtypes")?;
    }
    if let Some(val) = selector.get("subtypes_any") {
        filter.subtypes_any = parse_nonempty_lower_list(val, "selector.subtypes_any")?;
    }
    if let Some(val) = selector.get("supertypes") {
        let supertypes = parse_nonempty_lower_list(val, "selector.supertypes")?;
        for st in &supertypes {
            if !ALLOWED_SUPERTYPES.contains(&st.as_str()) {
                return Err(err(format!("unsupported library search supertype `{st}`")));
            }
        }
        filter.supertypes_all = supertypes;
    }
    if let Some(val) = selector.get("excluded_types") {
        filter.excluded_types = parse_card_type_list(val, "selector.excluded_types")?;
    }
    if let Some(val) = selector.get("excluded_supertypes") {
        let supertypes = parse_nonempty_lower_list(val, "selector.excluded_supertypes")?;
        for st in &supertypes {
            if !ALLOWED_SUPERTYPES.contains(&st.as_str()) {
                return Err(err(format!(
                    "unsupported library search excluded supertype `{st}`"
                )));
            }
        }
        filter.excluded_supertypes = supertypes;
    }
    if let Some(val) = selector.get("colors_any") {
        let arr = val
            .as_array()
            .ok_or_else(|| err("selector.colors_any must be an array"))?;
        if arr.is_empty() {
            return Err(err("selector.colors_any must not be empty"));
        }
        let mut colors = Vec::with_capacity(arr.len());
        for entry in arr {
            let symbol = entry
                .as_str()
                .ok_or_else(|| err("selector.colors_any entries must be strings"))?;
            match mana_color_from_symbol(symbol) {
                Some(color) if color != ManaColor::Colorless => colors.push(color),
                _ => {
                    return Err(err(format!("unsupported library search color `{symbol}`")));
                }
            }
        }
        filter.colors_any = colors;
    }
    if let Some(val) = selector.get("colorless") {
        filter.colorless = Some(
            val.as_bool()
                .ok_or_else(|| err("selector.colorless must be a boolean"))?,
        );
    }
    if let Some(val) = selector.get("names") {
        let arr = val
            .as_array()
            .ok_or_else(|| err("selector.names must be an array"))?;
        if arr.is_empty() {
            return Err(err("selector.names must not be empty"));
        }
        let mut names = Vec::with_capacity(arr.len());
        for entry in arr {
            let name = entry
                .as_str()
                .ok_or_else(|| err("selector.names entries must be strings"))?;
            let trimmed = name.trim();
            if trimmed.is_empty() {
                return Err(err("selector.names entries must not be empty"));
            }
            names.push(trimmed.to_string());
        }
        filter.names = names;
    }
    if let Some(val) = selector.get("mana_value") {
        let (mv_filter, uses_x) = parse_search_mana_value(val)?;
        filter.mana_value = mv_filter;
        filter.mana_value_at_most_announced_x = uses_x;
    }
    if let Some(val) = selector.get("alternatives") {
        let arr = val
            .as_array()
            .ok_or_else(|| err("selector.alternatives must be an array"))?;
        if arr.is_empty() || arr.len() > MAX_ANY_OF_BRANCHES {
            return Err(err(format!(
                "selector.alternatives length must be in 1..={MAX_ANY_OF_BRANCHES}"
            )));
        }
        let mut branches = Vec::with_capacity(arr.len());
        for entry in arr {
            let branch_map = entry
                .as_object()
                .ok_or_else(|| err("selector.alternatives entries must be objects"))?;
            let branch = lower_library_card_filter_depth(branch_map, depth + 1)?;
            if branch.is_empty() {
                return Err(err("selector.alternatives branch must not be empty"));
            }
            branches.push(branch);
        }
        filter.any_of = branches;
    }

    Ok(filter)
}

pub(crate) fn parse_card_type_list(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let arr = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be an array")))?;
    if arr.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for entry in arr {
        let name = entry
            .as_str()
            .ok_or_else(|| err(format!("{label} entries must be strings")))?;
        let card_type = card_type_from_name(name)
            .ok_or_else(|| err(format!("unsupported library search card type `{name}`")))?;
        out.push(card_type);
    }
    Ok(out)
}

pub(crate) fn parse_nonempty_lower_list(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be an array")))?;
    if arr.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for entry in arr {
        let text = entry
            .as_str()
            .ok_or_else(|| err(format!("{label} entries must be strings")))?;
        let trimmed = text.trim();
        if trimmed.is_empty() {
            return Err(err(format!("{label} entries must not be empty")));
        }
        out.push(trimmed.to_ascii_lowercase());
    }
    Ok(out)
}

/// Parse corpus search `mana_value` bounds:
/// - `{"equal": n}`
/// - `{"minimum": n}` or `{"at_least": n}`
/// - `{"maximum": n}` or `{"at_most": n}`
/// - `{"maximum": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}}`
fn parse_search_mana_value(value: &Value) -> LoweringResult<(Option<ManaValueFilter>, bool)> {
    let map = value
        .as_object()
        .ok_or_else(|| err("selector.mana_value must be an object"))?;
    if map.len() != 1 {
        return Err(err(
            "selector.mana_value must contain exactly one bound key",
        ));
    }
    let (key, bound_val) = map.iter().next().expect("checked len == 1");
    if let Some(bound_obj) = bound_val.as_object() {
        if matches!(key.as_str(), "maximum" | "at_most")
            && exact_keys(bound_obj, &["kind", "coefficient", "schema_version"])
            && str_field(bound_obj, "kind") == Some("cast_x_effect_amount")
            && as_u16(&bound_obj["coefficient"]) == Some(1)
            && as_u16(&bound_obj["schema_version"]) == Some(1)
        {
            return Ok((None, true));
        }
        return Err(err(format!(
            "unsupported dynamic selector.mana_value bound under `{key}`"
        )));
    }
    let bound = as_u32(bound_val).ok_or_else(|| err("selector.mana_value bound must be u32"))?;
    let filter = match key.as_str() {
        "equal" => ManaValueFilter::Equal(bound),
        "minimum" | "at_least" => ManaValueFilter::AtLeast(bound),
        "maximum" | "at_most" => ManaValueFilter::AtMost(bound),
        other => {
            return Err(err(format!(
                "unsupported selector.mana_value key `{other}`"
            )));
        }
    };
    Ok((Some(filter), false))
}

/// Returns `true` if `filter` or any nested `any_of` branch references announced `{X}`.
pub(crate) fn filter_uses_announced_x(filter: &LibraryCardFilter) -> bool {
    filter.mana_value_at_most_announced_x || filter.any_of.iter().any(filter_uses_announced_x)
}
