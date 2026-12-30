//! Standalone V6 lowerer emitting `LibrarySelection::SearchLibrary` (W8/W9 Option A).
//!
//! Covers all 10 fetchlands, the 5 Mirage slow fetches, `Farseek`, `Sand Scout`,
//! `Prismatic Vista`, `Fabled Passage`, `Into the North`, and the Mishra/Zimone
//! tutors without introducing any new artifact or runtime serde variants.
//!
//! Reuses the already-implemented `LibrarySelection::SearchLibrary`,
//! `LibraryCardFilter`, and `LibrarySearchDestination::{Hand, Battlefield,
//! BattlefieldTapped, Graveyard}` contract directly.
//!
//! Returns `Ok(None)` when a search payload is outside this module's closed V6
//! contract (for example `schema_version < 6`, targeted searches, split-destination
//! `allocation`, `destination: "exile"`, deferred op/selector keys, or dynamic
//! non-announced-X mana-value references) so the caller can preserve existing
//! V4/V5 behavior and fail closed on unsupported shapes.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::object_predicate::{MAX_ANY_OF_BRANCHES, ManaValueFilter};
use crate::game::artifacts::private_selection::{
    LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
};
use crate::game::artifacts::{CardType, ManaColor};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_u16,
    exact_u32, is_version_one, mana_color_from_symbol,
};

const MAX_LIBRARY_FILTER_DEPTH: usize = 4;

const ALLOWED_OP_KEYS: &[&str] = &[
    "op",
    "zone",
    "count",
    "selector",
    "destination",
    "shuffle_after",
    "reveal",
    "enters_tapped_override",
    "shuffle_before_placement",
    "schema_version",
];

const ALLOWED_SELECTOR_KEYS: &[&str] = &[
    "types",
    "types_any",
    "subtypes",
    "subtypes_all",
    "subtypes_any",
    "supertypes",
    "colors_any",
    "colorless",
    "names",
    "mana_value",
    "alternatives",
];

const ADMITTED_SUPERTYPES: &[&str] = &["legendary", "basic", "snow", "world"];

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

/// Lower a V6 untargeted `op: "search"` payload into `Operation::Library`
/// carrying `LibrarySelection::SearchLibrary`.
///
/// Returns `Ok(None)` when the payload is outside this module's closed scope
/// (V4/V5, targeted, non-library, deferred op/selector keys, `exile`, or
/// `allocation`), and `Err` on malformed values within admitted keys.
pub(super) fn lower_search_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Ok(None);
    }
    if map.get("op").and_then(Value::as_str) != Some("search") {
        return Ok(None);
    }
    if !map.keys().all(|key| ALLOWED_OP_KEYS.contains(&key.as_str())) {
        return Ok(None);
    }
    if let Some(version) = map.get("schema_version") {
        let _ = exact_u32(version, "search.schema_version")?;
    }
    if map.get("zone").and_then(Value::as_str) != Some("library") {
        return Ok(None);
    }
    if map.get("shuffle_after").and_then(Value::as_bool) != Some(true) {
        return Ok(None);
    }
    if let Some(before) = map.get("shuffle_before_placement") {
        if exact_bool(before, "search.shuffle_before_placement")? {
            return Ok(None);
        }
    }

    let (min, max) = parse_count_bounds(map.get("count"))?;

    let enters_tapped = match map.get("enters_tapped_override") {
        None => false,
        Some(value) => exact_bool(value, "search.enters_tapped_override")?,
    };
    let dest_str = map
        .get("destination")
        .and_then(Value::as_str)
        .ok_or_else(|| err("search destination must be a string"))?;
    let destination = match (dest_str, enters_tapped) {
        ("hand", false) => LibrarySearchDestination::Hand,
        ("battlefield", false) => LibrarySearchDestination::Battlefield,
        ("battlefield", true) => LibrarySearchDestination::BattlefieldTapped,
        ("graveyard", false) => LibrarySearchDestination::Graveyard,
        ("hand", true) | ("graveyard", true) => {
            return Err(err(
                "search enters_tapped_override is only valid for battlefield destination",
            ));
        }
        _ => return Ok(None),
    };

    let reveal = match map.get("reveal") {
        None => false,
        Some(value) => exact_bool(value, "search.reveal")?,
    };

    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let filter = match lower_library_card_filter(selector)? {
        Some(filter) => filter,
        None => return Ok(None),
    };

    // CR 701.19b: an unrestricted library search cannot fail to find, so the
    // runtime enforces minimum == maximum when `filter.is_empty()`. Refuse a
    // zero minimum on an unrestricted search rather than strengthening it.
    if filter.is_empty() && min == 0 {
        return Ok(None);
    }

    let selection = LibrarySelection::SearchLibrary {
        filter,
        max_count: max,
        destination,
        reveal,
    };
    selection.validate().map_err(|error| err(error.detail))?;

    Ok(Some(Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    }))
}

/// Lower a closed `op: "search"` selector map into `LibraryCardFilter`.
///
/// Returns `Ok(None)` if the selector (or any nested `alternatives` branch)
/// uses a deferred/unsupported key or a non-announced-X dynamic `mana_value`
/// reference. Returns `Err` on malformed values in admitted keys.
pub(super) fn lower_library_card_filter(
    selector: &Map<String, Value>,
) -> LoweringResult<Option<LibraryCardFilter>> {
    lower_filter_at_depth(selector, 0)
}

fn lower_filter_at_depth(
    selector: &Map<String, Value>,
    depth: usize,
) -> LoweringResult<Option<LibraryCardFilter>> {
    if depth > MAX_LIBRARY_FILTER_DEPTH {
        return Err(err("library card filter nesting exceeds maximum depth"));
    }
    if !selector
        .keys()
        .all(|key| ALLOWED_SELECTOR_KEYS.contains(&key.as_str()))
    {
        return Ok(None);
    }
    if selector.contains_key("subtypes") && selector.contains_key("subtypes_all") {
        return Err(err(
            "library search selector cannot specify both `subtypes` and `subtypes_all`",
        ));
    }

    let mut filter = LibraryCardFilter::default();

    if let Some(value) = selector.get("types") {
        filter.types_all = parse_card_type_list(value, "selector.types")?;
    }
    if let Some(value) = selector.get("types_any") {
        filter.types_any = parse_card_type_list(value, "selector.types_any")?;
    }
    if let Some(value) = selector
        .get("subtypes")
        .or_else(|| selector.get("subtypes_all"))
    {
        filter.subtypes_all = parse_normalized_string_list(value, "selector.subtypes", true)?;
    }
    if let Some(value) = selector.get("subtypes_any") {
        filter.subtypes_any = parse_normalized_string_list(value, "selector.subtypes_any", true)?;
    }
    if let Some(value) = selector.get("supertypes") {
        let supertypes = parse_normalized_string_list(value, "selector.supertypes", true)?;
        for supertype in &supertypes {
            if !ADMITTED_SUPERTYPES.contains(&supertype.as_str()) {
                return Err(err(format!(
                    "unsupported library search supertype `{supertype}`"
                )));
            }
        }
        filter.supertypes_all = supertypes;
    }
    if let Some(value) = selector.get("colors_any") {
        filter.colors_any = parse_color_list(value, "selector.colors_any")?;
    }
    if let Some(value) = selector.get("colorless") {
        filter.colorless = Some(exact_bool(value, "selector.colorless")?);
    }
    if let Some(value) = selector.get("names") {
        filter.names = parse_normalized_string_list(value, "selector.names", false)?;
    }
    if let Some(value) = selector.get("mana_value") {
        match parse_mana_value(value)? {
            ParsedManaValue::Static(mv_filter) => filter.mana_value = Some(mv_filter),
            ParsedManaValue::AtMostAnnouncedX => filter.mana_value_at_most_announced_x = true,
            ParsedManaValue::Unsupported => return Ok(None),
        }
    }
    if let Some(value) = selector.get("alternatives") {
        let items = value
            .as_array()
            .ok_or_else(|| err("selector.alternatives must be a JSON array"))?;
        if items.is_empty() {
            return Err(err("selector.alternatives must not be empty"));
        }
        if items.len() > MAX_ANY_OF_BRANCHES {
            return Err(err(
                "library card filter any_of exceeds maximum branch count",
            ));
        }
        let mut branches = Vec::with_capacity(items.len());
        for (index, item) in items.iter().enumerate() {
            let branch_map = item.as_object().ok_or_else(|| {
                err(format!(
                    "selector.alternatives[{index}] must be a JSON object"
                ))
            })?;
            match lower_filter_at_depth(branch_map, depth + 1)? {
                Some(branch) => branches.push(branch),
                None => return Ok(None),
            }
        }
        filter.any_of = branches;
    }

    filter.validate().map_err(|error| err(error.detail))?;
    Ok(Some(filter))
}

fn parse_count_bounds(raw: Option<&Value>) -> LoweringResult<(u16, u16)> {
    let count = raw
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    if count.len() != 2 || !count.contains_key("minimum") || !count.contains_key("maximum") {
        return Err(err(
            "search count bounds must contain exact keys `minimum` and `maximum`",
        ));
    }
    let min = exact_u16(&count["minimum"], "search.count.minimum")?;
    let max = exact_u16(&count["maximum"], "search.count.maximum")?;
    if max == 0 {
        return Err(err("search maximum count must be positive"));
    }
    if min > max {
        return Err(err("search minimum count exceeds maximum count"));
    }
    Ok((min, max))
}

fn parse_card_type_list(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let items = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    if items.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("{label}[{index}] must be a string")))?;
        let card_type = card_type_from_name(raw)
            .ok_or_else(|| err(format!("unsupported card type `{raw}` in {label}")))?;
        out.push(card_type);
    }
    Ok(out)
}

fn parse_color_list(value: &Value, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let items = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    if items.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("{label}[{index}] must be a string")))?;
        match mana_color_from_symbol(raw) {
            Some(color) if color != ManaColor::Colorless => out.push(color),
            _ => return Err(err(format!("unsupported color `{raw}` in {label}"))),
        }
    }
    Ok(out)
}

fn parse_normalized_string_list(
    value: &Value,
    label: &str,
    lowercase: bool,
) -> LoweringResult<Vec<String>> {
    let items = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    if items.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        let raw = item
            .as_str()
            .ok_or_else(|| err(format!("{label}[{index}] must be a string")))?;
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            return Err(err(format!("{label}[{index}] must not be empty")));
        }
        out.push(if lowercase {
            trimmed.to_ascii_lowercase()
        } else {
            trimmed.to_string()
        });
    }
    Ok(out)
}

enum ParsedManaValue {
    Static(ManaValueFilter),
    AtMostAnnouncedX,
    Unsupported,
}

fn parse_mana_value(value: &Value) -> LoweringResult<ParsedManaValue> {
    let map = value
        .as_object()
        .ok_or_else(|| err("selector.mana_value must be a JSON object"))?;
    if map.len() != 1 {
        return Ok(ParsedManaValue::Unsupported);
    }
    let (key, bound) = map.iter().next().expect("checked len == 1");
    match key.as_str() {
        "maximum" => {
            if is_cast_x_effect_amount(bound) {
                return Ok(ParsedManaValue::AtMostAnnouncedX);
            }
            if bound.is_object() || bound.is_string() {
                return Ok(ParsedManaValue::Unsupported);
            }
            Ok(ParsedManaValue::Static(ManaValueFilter::AtMost(exact_u32(
                bound,
                "selector.mana_value.maximum",
            )?)))
        }
        "minimum" => {
            if bound.is_object() || bound.is_string() {
                return Ok(ParsedManaValue::Unsupported);
            }
            Ok(ParsedManaValue::Static(ManaValueFilter::AtLeast(exact_u32(
                bound,
                "selector.mana_value.minimum",
            )?)))
        }
        "equal" => {
            if bound.is_object() || bound.is_string() {
                return Ok(ParsedManaValue::Unsupported);
            }
            Ok(ParsedManaValue::Static(ManaValueFilter::Equal(exact_u32(
                bound,
                "selector.mana_value.equal",
            )?)))
        }
        _ => Ok(ParsedManaValue::Unsupported),
    }
}

fn is_cast_x_effect_amount(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.len() == 3
        && map.get("kind").and_then(Value::as_str) == Some("cast_x_effect_amount")
        && map.get("coefficient").is_some_and(is_version_one)
        && map.get("schema_version").is_some_and(is_version_one)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn lower_v6(value: Value) -> LoweringResult<Option<Operation>> {
        lower_with_version(6, value, &[])
    }

    fn lower_with_version(
        schema_version: u16,
        value: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Option<Operation>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        let map = value.as_object().expect("test payload must be an object");
        lower_search_library(&ctx, map, targets)
    }

    fn expect_search(
        value: Value,
    ) -> (
        LibraryCardFilter,
        u16,
        LibrarySearchDestination,
        bool,
    ) {
        match lower_v6(value)
            .expect("lowering should succeed")
            .expect("payload should lower to SearchLibrary")
        {
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection:
                            LibrarySelection::SearchLibrary {
                                filter,
                                max_count,
                                destination,
                                reveal,
                            },
                    },
            } => (filter, max_count, destination, reveal),
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_all_10_fetchlands_and_5_mirage_fetches() {
        let cases = [
            // 10 Zen/Onslaught fetchlands
            ("Arid Mesa", vec!["mountain", "plains"]),
            ("Bloodstained Mire", vec!["mountain", "swamp"]),
            ("Flooded Strand", vec!["island", "plains"]),
            ("Marsh Flats", vec!["plains", "swamp"]),
            ("Misty Rainforest", vec!["forest", "island"]),
            ("Polluted Delta", vec!["island", "swamp"]),
            ("Scalding Tarn", vec!["island", "mountain"]),
            ("Verdant Catacombs", vec!["forest", "swamp"]),
            ("Windswept Heath", vec!["forest", "plains"]),
            ("Wooded Foothills", vec!["forest", "mountain"]),
            // 5 Mirage slow fetches
            ("Bad River", vec!["island", "swamp"]),
            ("Flood Plain", vec!["island", "plains"]),
            ("Grasslands", vec!["forest", "plains"]),
            ("Mountain Valley", vec!["forest", "mountain"]),
            ("Rocky Tar Pit", vec!["mountain", "swamp"]),
        ];

        for (name, subtypes) in cases {
            let payload = json!({
                "op": "search",
                "zone": "library",
                "count": { "minimum": 1, "maximum": 1 },
                "selector": { "types": ["land"], "subtypes_any": subtypes },
                "destination": "battlefield",
                "shuffle_after": true
            });
            let (filter, max_count, destination, reveal) = expect_search(payload);
            assert_eq!(filter.types_all, vec![CardType::Land], "{name}");
            assert_eq!(
                filter.subtypes_any,
                subtypes
                    .iter()
                    .map(|s| (*s).to_string())
                    .collect::<Vec<_>>(),
                "{name}"
            );
            assert_eq!(max_count, 1, "{name}");
            assert_eq!(destination, LibrarySearchDestination::Battlefield, "{name}");
            assert!(!reveal, "{name}");
        }
    }

    #[test]
    fn lowers_farseek_sand_scout_prismatic_vista_fabled_passage_into_the_north() {
        let (farseek, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["land"],
                "subtypes_any": ["island", "mountain", "plains", "swamp"]
            },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true
        }));
        assert_eq!(farseek.types_all, vec![CardType::Land]);
        assert_eq!(
            farseek.subtypes_any,
            vec!["island", "mountain", "plains", "swamp"]
        );
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::BattlefieldTapped);
        assert!(!reveal);

        let (sand_scout, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "subtypes_any": ["desert"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true
        }));
        assert_eq!(sand_scout.types_all, vec![CardType::Land]);
        assert_eq!(sand_scout.subtypes_any, vec!["desert"]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::BattlefieldTapped);
        assert!(!reveal);

        let (vista, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "shuffle_after": true
        }));
        assert_eq!(vista.types_all, vec![CardType::Land]);
        assert_eq!(vista.supertypes_all, vec!["basic"]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Battlefield);
        assert!(!reveal);

        let (passage, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["basic"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "reveal": false,
            "schema_version": 38,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert_eq!(passage.types_all, vec![CardType::Land]);
        assert_eq!(passage.supertypes_all, vec!["basic"]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::BattlefieldTapped);
        assert!(!reveal);

        let (into_north, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["land"], "supertypes": ["snow"] },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "shuffle_after": true
        }));
        assert_eq!(into_north.types_all, vec![CardType::Land]);
        assert_eq!(into_north.supertypes_all, vec!["snow"]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::BattlefieldTapped);
        assert!(!reveal);
    }

    #[test]
    fn lowers_all_mishra_and_zimone_tutors() {
        // Chord of Calling
        let (chord, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types": ["creature"],
                "mana_value": {
                    "maximum": {
                        "kind": "cast_x_effect_amount",
                        "coefficient": 1,
                        "schema_version": 1
                    }
                }
            },
            "destination": "battlefield",
            "reveal": false,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert_eq!(chord.types_all, vec![CardType::Creature]);
        assert!(chord.mana_value_at_most_announced_x);
        assert_eq!(chord.mana_value, None);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Battlefield);
        assert!(!reveal);

        // Diabolic Intent
        let (diabolic, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "hand",
            "reveal": false,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert!(diabolic.is_empty());
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Hand);
        assert!(!reveal);

        // Entomb
        let (entomb, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {},
            "destination": "graveyard",
            "reveal": false,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert!(entomb.is_empty());
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Graveyard);
        assert!(!reveal);

        // Fabricate & Inventors' Fair
        for _name in ["Fabricate", "Inventors' Fair"] {
            let (filter, max, dest, reveal) = expect_search(json!({
                "op": "search",
                "zone": "library",
                "count": { "minimum": 1, "maximum": 1 },
                "selector": { "types": ["artifact"] },
                "destination": "hand",
                "reveal": true,
                "shuffle_after": true
            }));
            assert_eq!(filter.types_all, vec![CardType::Artifact]);
            assert_eq!(max, 1);
            assert_eq!(dest, LibrarySearchDestination::Hand);
            assert!(reveal);
        }

        // Goblin Engineer
        let (engineer, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["artifact"] },
            "destination": "graveyard",
            "reveal": false,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert_eq!(engineer.types_all, vec![CardType::Artifact]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Graveyard);
        assert!(!reveal);

        // Repurposing Bay
        let (bay, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["artifact"] },
            "destination": "battlefield",
            "reveal": false,
            "schema_version": 25,
            "shuffle_after": true
        }));
        assert_eq!(bay.types_all, vec![CardType::Artifact]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Battlefield);
        assert!(!reveal);

        // Reshape & Whir of Invention
        for _name in ["Reshape", "Whir of Invention"] {
            let (filter, max, dest, reveal) = expect_search(json!({
                "op": "search",
                "zone": "library",
                "count": { "minimum": 1, "maximum": 1 },
                "selector": {
                    "types": ["artifact"],
                    "mana_value": {
                        "maximum": {
                            "kind": "cast_x_effect_amount",
                            "coefficient": 1,
                            "schema_version": 1
                        }
                    }
                },
                "destination": "battlefield",
                "reveal": false,
                "schema_version": 2,
                "shuffle_after": true,
                "shuffle_before_placement": false
            }));
            assert_eq!(filter.types_all, vec![CardType::Artifact]);
            assert!(filter.mana_value_at_most_announced_x);
            assert_eq!(max, 1);
            assert_eq!(dest, LibrarySearchDestination::Battlefield);
            assert!(!reveal);
        }

        // Spellseeker
        let (spellseeker, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "types_any": ["instant", "sorcery"],
                "mana_value": { "maximum": 2 }
            },
            "destination": "hand",
            "reveal": true,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert_eq!(
            spellseeker.types_any,
            vec![CardType::Instant, CardType::Sorcery]
        );
        assert_eq!(spellseeker.mana_value, Some(ManaValueFilter::AtMost(2)));
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Hand);
        assert!(reveal);

        // Survival of the Fittest
        let (survival, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["creature"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(survival.types_all, vec![CardType::Creature]);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Hand);
        assert!(reveal);
    }

    #[test]
    fn lowers_colors_colorless_names_subtypes_alternatives_and_mv_bounds() {
        // Green Sun's Zenith
        let (gsz, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "colors_any": ["G"],
                "types": ["creature"],
                "mana_value": {
                    "maximum": {
                        "kind": "cast_x_effect_amount",
                        "coefficient": 1,
                        "schema_version": 1
                    }
                }
            },
            "destination": "battlefield",
            "reveal": false,
            "schema_version": 2,
            "shuffle_after": true,
            "shuffle_before_placement": false
        }));
        assert_eq!(gsz.colors_any, vec![ManaColor::Green]);
        assert_eq!(gsz.types_all, vec![CardType::Creature]);
        assert!(gsz.mana_value_at_most_announced_x);
        assert_eq!(max, 1);
        assert_eq!(dest, LibrarySearchDestination::Battlefield);
        assert!(!reveal);

        // Eye of Ugin
        let (eye, ..) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "colorless": true, "types": ["creature"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(eye.colorless, Some(true));
        assert_eq!(eye.types_all, vec![CardType::Creature]);

        // Squadron Hawk (0..=3 by name)
        let (hawk, max, dest, reveal) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 0, "maximum": 3 },
            "selector": { "names": ["Squadron Hawk"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(hawk.names, vec!["Squadron Hawk"]);
        assert_eq!(max, 3);
        assert_eq!(dest, LibrarySearchDestination::Hand);
        assert!(reveal);

        // Treasure Mage (mv minimum) & Radioactive Spider (subtypes all)
        let (mage, ..) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "types": ["artifact"], "mana_value": { "minimum": 6 } },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(mage.mana_value, Some(ManaValueFilter::AtLeast(6)));

        let (spider, ..) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": { "subtypes": ["hero", "spider"] },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(spider.subtypes_all, vec!["hero", "spider"]);

        // Sazh Katzroy (alternatives)
        let (sazh, ..) = expect_search(json!({
            "op": "search",
            "zone": "library",
            "count": { "minimum": 1, "maximum": 1 },
            "selector": {
                "alternatives": [
                    { "subtypes_any": ["bird"] },
                    { "supertypes": ["basic"], "types": ["land"] }
                ]
            },
            "destination": "hand",
            "reveal": true,
            "shuffle_after": true
        }));
        assert_eq!(sazh.any_of.len(), 2);
        assert_eq!(sazh.any_of[0].subtypes_any, vec!["bird"]);
        assert_eq!(sazh.any_of[1].supertypes_all, vec!["basic"]);
        assert_eq!(sazh.any_of[1].types_all, vec![CardType::Land]);

        // Static equal bound
        let eq_filter = lower_library_card_filter(
            json!({ "mana_value": { "equal": 1 } }).as_object().unwrap(),
        )
        .unwrap()
        .unwrap();
        assert_eq!(eq_filter.mana_value, Some(ManaValueFilter::Equal(1)));
    }

    #[test]
    fn fails_closed_on_out_of_scope_and_malformed_shapes() {
        let base_search = |extra: Value| {
            let mut obj = json!({
                "op": "search",
                "zone": "library",
                "count": { "minimum": 1, "maximum": 1 },
                "selector": { "types": ["land"] },
                "destination": "battlefield",
                "shuffle_after": true
            });
            for (k, v) in extra.as_object().unwrap() {
                obj.as_object_mut().unwrap().insert(k.clone(), v.clone());
            }
            obj
        };

        // V5 and targeted searches return Ok(None).
        assert_eq!(lower_with_version(5, base_search(json!({})), &[]).unwrap(), None);
        assert_eq!(
            lower_with_version(6, base_search(json!({})), &[TargetRequirement::Player]).unwrap(),
            None
        );

        // Deferred destinations and op keys return Ok(None).
        assert_eq!(lower_v6(base_search(json!({ "destination": "exile" }))).unwrap(), None);
        assert_eq!(lower_v6(base_search(json!({ "allocation": {} }))).unwrap(), None);
        assert_eq!(lower_v6(base_search(json!({ "qualification": "x" }))).unwrap(), None);
        assert_eq!(lower_v6(base_search(json!({ "different_names": true }))).unwrap(), None);
        assert_eq!(lower_v6(base_search(json!({ "shuffle_after": false }))).unwrap(), None);
        assert_eq!(
            lower_v6(base_search(json!({ "shuffle_before_placement": true }))).unwrap(),
            None
        );

        // Unrestricted search with minimum == 0 returns Ok(None) (CR 701.19b).
        assert_eq!(
            lower_v6(base_search(json!({
                "selector": {},
                "count": { "minimum": 0, "maximum": 1 }
            })))
            .unwrap(),
            None
        );

        // Deferred selector keys and dynamic non-X mana_value return Ok(None).
        assert_eq!(
            lower_v6(base_search(json!({ "selector": { "predicate": {} } }))).unwrap(),
            None
        );
        assert_eq!(
            lower_v6(base_search(json!({ "selector": { "no_matching_colors": true } }))).unwrap(),
            None
        );
        assert_eq!(
            lower_v6(base_search(json!({
                "selector": { "share_paid_creature_type": true }
            })))
            .unwrap(),
            None
        );
        assert_eq!(
            lower_v6(base_search(json!({
                "selector": { "mana_value": { "equal": "$source.discarded_mana_value" } }
            })))
            .unwrap(),
            None
        );
        // Nested unsupported branch must not be dropped.
        assert_eq!(
            lower_v6(base_search(json!({
                "selector": {
                    "alternatives": [
                        { "types": ["land"] },
                        { "predicate": {} }
                    ]
                }
            })))
            .unwrap(),
            None
        );

        // Malformed values fail closed with Err.
        assert!(lower_v6(base_search(json!({
            "destination": "hand",
            "enters_tapped_override": true
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "count": { "minimum": 2, "maximum": 1 }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "count": { "minimum": 0, "maximum": 0 }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "types": ["not_a_type"] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "subtypes_any": [] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "subtypes_any": ["   "] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "supertypes": ["ongoing"] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "colors_any": ["C"] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "subtypes": ["a"], "subtypes_all": ["b"] }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "mana_value": { "maximum": -1 } }
        })))
        .is_err());
        assert!(lower_v6(base_search(json!({
            "selector": { "alternatives": [] }
        })))
        .is_err());
        let too_many_branches: Vec<Value> = (0..=MAX_ANY_OF_BRANCHES)
            .map(|_| json!({ "types": ["land"] }))
            .collect();
        assert!(lower_v6(base_search(json!({
            "selector": { "alternatives": too_many_branches }
        })))
        .is_err());
        let mut deeply_nested = json!({ "types": ["land"] });
        for _ in 0..=MAX_LIBRARY_FILTER_DEPTH {
            deeply_nested = json!({ "alternatives": [deeply_nested] });
        }
        assert!(lower_v6(base_search(json!({ "selector": deeply_nested }))).is_err());
    }
}
