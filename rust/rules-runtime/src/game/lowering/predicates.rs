//! Normalize checked `ObjectQuerySpec` payloads into `crate::game::artifacts::ObjectPredicate`.

use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32, is_version_one,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, PowerBound,
};
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::state::Zone;

const BASE_SUPPORTED_FIELDS: &[&str] = &[
    "zones",
    "controller",
    "types_all",
    "types_any",
    "subtypes_any",
    "supertypes_all",
    "colors_all",
    "numeric_characteristic",
    "exclude_ref",
    "_serialization_version",
];

const KNOWN_QUERY_FIELDS: &[&str] = &[
    "zones",
    "owner",
    "controller",
    "excluded_controllers",
    "types_all",
    "types_any",
    "excluded_types",
    "subtypes_all",
    "subtypes_any",
    "excluded_subtypes",
    "supertypes_all",
    "excluded_supertypes",
    "colors_all",
    "colors_any",
    "colors_none",
    "colorless",
    "minimum_color_count",
    "keywords_all",
    "keywords_none",
    "commander",
    "token",
    "tapped",
    "include_phased_out",
    "known_to_actor",
    "exclude_ref",
    "state_predicate",
    "numeric_characteristic",
    "any_of",
    "mana_value_max",
    "permanent_mana_value_max",
    "controlled_by_nonowner",
    "_serialization_version",
];

pub(super) fn parse_zone(name: &str) -> LoweringResult<Zone> {
    match name {
        "library" => Ok(Zone::Library),
        "hand" => Ok(Zone::Hand),
        "battlefield" => Ok(Zone::Battlefield),
        "graveyard" => Ok(Zone::Graveyard),
        "exile" => Ok(Zone::Exile),
        "stack" => Ok(Zone::Stack),
        "command" => Ok(Zone::Command),
        _ => Err(LoweringError::native(format!(
            "unsupported object predicate zone `{name}`"
        ))),
    }
}

pub(super) fn parse_card_type(name: &str) -> LoweringResult<CardType> {
    match name {
        "land" => Ok(CardType::Land),
        "creature" => Ok(CardType::Creature),
        "artifact" => Ok(CardType::Artifact),
        "enchantment" => Ok(CardType::Enchantment),
        "instant" => Ok(CardType::Instant),
        "sorcery" => Ok(CardType::Sorcery),
        "planeswalker" => Ok(CardType::Planeswalker),
        "battle" => Ok(CardType::Battle),
        _ => Err(LoweringError::native(format!(
            "unsupported object predicate card type `{name}`"
        ))),
    }
}

pub(super) fn parse_color(code: &str) -> LoweringResult<ManaColor> {
    match code {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        _ => Err(LoweringError::native(format!(
            "unsupported object predicate color `{code}`"
        ))),
    }
}

pub(super) fn parse_keyword(name: &str) -> LoweringResult<Keyword> {
    match name {
        "flying" => Ok(Keyword::Flying),
        "reach" => Ok(Keyword::Reach),
        "vigilance" => Ok(Keyword::Vigilance),
        "haste" => Ok(Keyword::Haste),
        "defender" => Ok(Keyword::Defender),
        "first strike" => Ok(Keyword::FirstStrike),
        "double strike" => Ok(Keyword::DoubleStrike),
        "trample" => Ok(Keyword::Trample),
        "deathtouch" => Ok(Keyword::Deathtouch),
        "lifelink" => Ok(Keyword::Lifelink),
        "menace" => Ok(Keyword::Menace),
        "hexproof" => Ok(Keyword::Hexproof),
        "shroud" => Ok(Keyword::Shroud),
        "indestructible" => Ok(Keyword::Indestructible),
        "phasing" => Ok(Keyword::Phasing),
        "banding" => Ok(Keyword::Banding),
        _ => Err(LoweringError::native(format!(
            "unsupported native keyword qualifier `{name}`"
        ))),
    }
}

pub(super) fn normalize_counter_name(raw: &str) -> LoweringResult<String> {
    let normalized = raw
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    if normalized.is_empty() {
        return Err(LoweringError::native("counter name must be non-empty"));
    }
    Ok(normalized)
}

fn is_default_field_value(key: &str, value: &Value) -> bool {
    match key {
        "include_phased_out" | "controlled_by_nonowner" => value.as_bool() == Some(false),
        "owner"
        | "controller"
        | "colorless"
        | "minimum_color_count"
        | "commander"
        | "token"
        | "tapped"
        | "known_to_actor"
        | "exclude_ref"
        | "state_predicate"
        | "numeric_characteristic"
        | "mana_value_max"
        | "permanent_mana_value_max" => value.is_null(),
        _ => value.as_array().is_some_and(Vec::is_empty),
    }
}

fn is_supported_field(
    key: &str,
    schema_version: u16,
    allow_token: bool,
    allow_keywords: bool,
    allow_counter_absence: bool,
) -> bool {
    BASE_SUPPORTED_FIELDS.contains(&key)
        || (schema_version >= 4 && matches!(key, "excluded_types" | "permanent_mana_value_max"))
        || (schema_version >= 5 && allow_token && key == "token")
        || (schema_version >= 5 && allow_keywords && key == "keywords_all")
        || (schema_version >= 6 && allow_counter_absence && key == "state_predicate")
}

fn parse_normalized_strings(
    value: &Value,
    field_name: &str,
    uppercase: bool,
) -> LoweringResult<Vec<String>> {
    let items = value.as_array().ok_or_else(|| {
        LoweringError::native(format!("object predicate `{field_name}` must be an array"))
    })?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, field_name)?;
        if s.is_empty() {
            return Err(LoweringError::native(format!(
                "object predicate `{field_name}` requires nonempty strings"
            )));
        }
        let normalized = if uppercase {
            s.to_uppercase()
        } else {
            s.to_lowercase()
        };
        if out.contains(&normalized) {
            return Err(LoweringError::native(format!(
                "object predicate `{field_name}` requires unique normalized strings"
            )));
        }
        out.push(normalized);
    }
    out.sort();
    Ok(out)
}

fn parse_zone_list(value: &Value) -> LoweringResult<Vec<Zone>> {
    let names = parse_normalized_strings(value, "zones", false)?;
    names.iter().map(|name| parse_zone(name)).collect()
}

fn resolve_zones(map: &Map<String, Value>, supplied: Option<&[Zone]>) -> LoweringResult<Vec<Zone>> {
    let inferred = match map.get("zones") {
        Some(value) => parse_zone_list(value)?,
        None => Vec::new(),
    };
    let requested = match supplied {
        Some(zones) => zones.to_vec(),
        None => inferred.clone(),
    };
    if (!inferred.is_empty() && inferred != requested) || requested.is_empty() {
        return Err(LoweringError::native(
            "unsupported or changed object predicate zone scope",
        ));
    }
    for (index, zone) in requested.iter().enumerate() {
        if *zone == Zone::Outside || requested[..index].contains(zone) {
            return Err(LoweringError::native(
                "unsupported or repeated object predicate zone",
            ));
        }
    }
    Ok(requested)
}

fn resolve_controller(
    map: &Map<String, Value>,
    supplied: Option<ControllerRelation>,
) -> LoweringResult<ControllerRelation> {
    let explicit = match map.get("controller") {
        None | Some(Value::Null) => None,
        Some(value) => match exact_str(value, "controller")? {
            "$controller" | "$source.controller" => Some(ControllerRelation::ContextController),
            _ => {
                return Err(LoweringError::native(
                    "unsupported stock controller relation",
                ));
            }
        },
    };
    let inferred = explicit.unwrap_or(ControllerRelation::Any);
    let relation = supplied.unwrap_or(inferred);
    if explicit.is_some() && relation != inferred {
        return Err(LoweringError::native(
            "unsupported or changed predicate controller relation",
        ));
    }
    Ok(relation)
}

fn resolve_exclude_source(
    map: &Map<String, Value>,
    supplied: Option<bool>,
) -> LoweringResult<bool> {
    let inferred = match map.get("exclude_ref") {
        None | Some(Value::Null) => false,
        Some(value) => match exact_str(value, "exclude_ref")? {
            "$source" | "$source.ref" => true,
            _ => {
                return Err(LoweringError::native("unsupported exact source exclusion"));
            }
        },
    };
    match supplied {
        Some(explicit) => {
            if inferred && !explicit {
                return Err(LoweringError::native("unsupported exact source exclusion"));
            }
            Ok(explicit)
        }
        None => Ok(inferred),
    }
}

fn parse_card_types(map: &Map<String, Value>, key: &str) -> LoweringResult<Vec<CardType>> {
    match map.get(key) {
        None => Ok(Vec::new()),
        Some(value) => parse_normalized_strings(value, key, false)?
            .into_iter()
            .map(|name| parse_card_type(&name))
            .collect(),
    }
}

fn parse_legendary(map: &Map<String, Value>) -> LoweringResult<Option<bool>> {
    let Some(value) = map.get("supertypes_all") else {
        return Ok(None);
    };
    let supertypes = parse_normalized_strings(value, "supertypes_all", false)?;
    match supertypes.as_slice() {
        [] => Ok(None),
        [single] if single == "legendary" => Ok(Some(true)),
        _ => Err(LoweringError::native(
            "unsupported object predicate supertype qualifier",
        )),
    }
}

fn parse_counter_absence(
    map: &Map<String, Value>,
    resolved_zones: &[Zone],
    schema_version: u16,
    allow_counter_absence: bool,
) -> LoweringResult<Option<String>> {
    let Some(value) = map.get("state_predicate") else {
        return Ok(None);
    };
    if value.is_null() {
        return Ok(None);
    }
    if schema_version < 6 || !allow_counter_absence {
        return Err(LoweringError::native(
            "counter_absence state predicate requires schema version 6+",
        ));
    }
    let state = value.as_object().ok_or_else(|| {
        LoweringError::native("state_predicate must be a mapping containing counter_absence")
    })?;
    if state.len() != 1 || !state.contains_key("counter_absence") {
        return Err(LoweringError::native(
            "only battlefield counter_absence state predicates are supported",
        ));
    }
    let absence = state["counter_absence"].as_object().ok_or_else(|| {
        LoweringError::native("counter_absence requires a mapping with counter_name")
    })?;
    if absence.len() != 1 || !absence.contains_key("counter_name") {
        return Err(LoweringError::native(
            "counter_absence requires its exact counter_name field",
        ));
    }
    let raw_name = exact_str(&absence["counter_name"], "counter_absence.counter_name")?;
    if resolved_zones != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "only battlefield counter_absence state predicates are supported",
        ));
    }
    Ok(Some(normalize_counter_name(raw_name)?))
}

/// Lower a bounded native mana-value filter from either the version-1 envelope
/// (`{"schema_version": 1, "comparison": ..., "value": ...}`) or a single-key bound
/// (`{"equal": n}`, `{"at_most": n}`, `{"at_least": n}`).
pub fn lower_mana_value_filter(raw: &Value) -> LoweringResult<ManaValueFilter> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("mana-value filter must be a mapping"))?;
    if map.len() == 3
        && map.contains_key("schema_version")
        && map.contains_key("comparison")
        && map.contains_key("value")
    {
        if !is_version_one(&map["schema_version"]) {
            return Err(LoweringError::native(
                "mana-value filter requires schema_version 1",
            ));
        }
        let comparison = exact_str(&map["comparison"], "mana_value.comparison")?;
        let bound = exact_u32(&map["value"], "mana_value.value")?;
        return match comparison {
            "equal" => Ok(ManaValueFilter::Equal(bound)),
            "at_most" => Ok(ManaValueFilter::AtMost(bound)),
            "at_least" => Ok(ManaValueFilter::AtLeast(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported mana-value filter comparison `{comparison}`"
            ))),
        };
    }
    if map.len() == 1 {
        let (key, value) = map.iter().next().expect("checked len == 1");
        let bound = exact_u32(value, "mana_value.value")?;
        return match key.as_str() {
            "equal" => Ok(ManaValueFilter::Equal(bound)),
            "at_most" => Ok(ManaValueFilter::AtMost(bound)),
            "at_least" => Ok(ManaValueFilter::AtLeast(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported mana-value filter comparison `{key}`"
            ))),
        };
    }
    Err(LoweringError::native(
        "unsupported or out-of-range native mana-value filter",
    ))
}

/// Lower a bounded signed power comparison from either a single-key bound
/// (`{"at_least": n}` / `{"at_most": n}`) or a typed `numeric_characteristic` dict
/// (`{"characteristic": "power", "comparison": ..., "value": n}`).
pub fn lower_power_bound(raw: &Value) -> LoweringResult<PowerBound> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("power bound must be a mapping"))?;
    if map.len() == 3
        && map.contains_key("characteristic")
        && map.contains_key("comparison")
        && map.contains_key("value")
    {
        if exact_str(&map["characteristic"], "power.characteristic")? != "power" {
            return Err(LoweringError::native(
                "only bounded typed power comparisons are supported",
            ));
        }
        let comparison = exact_str(&map["comparison"], "power.comparison")?;
        let bound = exact_i32(&map["value"], "power.value")?;
        return match comparison {
            "at_least" => Ok(PowerBound::AtLeast(bound)),
            "at_most" => Ok(PowerBound::AtMost(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported power comparison `{comparison}`"
            ))),
        };
    }
    if map.len() == 1 {
        let (key, value) = map.iter().next().expect("checked len == 1");
        let bound = exact_i32(value, "power.value")?;
        return match key.as_str() {
            "at_least" => Ok(PowerBound::AtLeast(bound)),
            "at_most" => Ok(PowerBound::AtMost(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported power comparison `{key}`"
            ))),
        };
    }
    Err(LoweringError::native(
        "unsupported or out-of-range native power bound",
    ))
}

#[allow(clippy::too_many_arguments)]
pub(super) fn lower_object_predicate_ext(
    raw: &Value,
    zones: Option<&[Zone]>,
    controller: Option<ControllerRelation>,
    exclude_source: Option<bool>,
    schema_version: u16,
    allow_token: bool,
    allow_keywords: bool,
    allow_counter_absence: bool,
) -> LoweringResult<ObjectPredicate> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("object predicate must contain a typed V2 mapping"))?;

    if let Some(version_val) = map.get("_serialization_version") {
        let version = exact_u32(version_val, "object_predicate._serialization_version")?;
        if !(1..=12).contains(&version) {
            return Err(LoweringError::native(
                "unsupported object predicate _serialization_version",
            ));
        }
    }

    for (key, value) in map {
        if !KNOWN_QUERY_FIELDS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "unknown object predicate field `{key}`"
            )));
        }
        if !is_supported_field(
            key,
            schema_version,
            allow_token,
            allow_keywords,
            allow_counter_absence,
        ) && !is_default_field_value(key, value)
        {
            return Err(LoweringError::native(format!(
                "unsupported object predicate field `{key}`"
            )));
        }
    }

    let resolved_zones = resolve_zones(map, zones)?;
    let resolved_controller = resolve_controller(map, controller)?;
    let resolved_exclude_source = resolve_exclude_source(map, exclude_source)?;

    let types_all = parse_card_types(map, "types_all")?;
    let types_any = parse_card_types(map, "types_any")?;
    let types_none = parse_card_types(map, "excluded_types")?;
    if !types_none.is_empty() && schema_version < 4 {
        return Err(LoweringError::native(
            "excluded_types filter requires schema version 4+",
        ));
    }

    let subtypes_any = match map.get("subtypes_any") {
        None => Vec::new(),
        Some(value) => parse_normalized_strings(value, "subtypes_any", false)?,
    };

    let colors_all = match map.get("colors_all") {
        None => Vec::new(),
        Some(value) => parse_normalized_strings(value, "colors_all", true)?
            .into_iter()
            .map(|code| parse_color(&code))
            .collect::<LoweringResult<Vec<_>>>()?,
    };

    let keywords_all = match map.get("keywords_all") {
        None => Vec::new(),
        Some(value) => {
            let names = parse_normalized_strings(value, "keywords_all", false)?;
            let mut out = Vec::with_capacity(names.len());
            for name in names {
                let keyword = parse_keyword(&name)?;
                if keyword.requires_v6() && schema_version < 6 {
                    return Err(LoweringError::native(format!(
                        "keyword `{name}` requires schema version 6+"
                    )));
                }
                out.push(keyword);
            }
            out
        }
    };

    let legendary = parse_legendary(map)?;

    let token = match map.get("token") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 5 || !allow_token {
                return Err(LoweringError::native(
                    "token predicate qualifier requires schema version 5+",
                ));
            }
            Some(exact_bool(value, "object_predicate.token")?)
        }
    };

    let power = match map.get("numeric_characteristic") {
        None | Some(Value::Null) => None,
        Some(value) => Some(lower_power_bound(value)?),
    };

    let mana_value = match map.get("permanent_mana_value_max") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 4 {
                return Err(LoweringError::native(
                    "permanent mana-value filter requires schema version 4+",
                ));
            }
            let max_mv = exact_u32(value, "object_predicate.permanent_mana_value_max")?;
            Some(ManaValueFilter::AtMost(max_mv))
        }
    };

    let counter_absence =
        parse_counter_absence(map, &resolved_zones, schema_version, allow_counter_absence)?;

    let predicate = ObjectPredicate {
        zones: resolved_zones,
        controller: resolved_controller,
        types_all,
        types_any,
        types_none,
        token,
        subtypes_any,
        colors_all,
        keywords_all,
        legendary,
        power,
        mana_value,
        counter_absence,
        exclude_source: resolved_exclude_source,
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(predicate)
}

/// Lower a typed `ObjectQuerySpec` mapping into a validated `ObjectPredicate`.
pub fn lower_object_predicate(
    raw: &Value,
    zones: &[Zone],
    controller: ControllerRelation,
    exclude_source: bool,
    schema_version: u16,
    allow_keywords: bool,
    allow_counter_absence: bool,
) -> LoweringResult<ObjectPredicate> {
    let zone_override = if zones.is_empty() { None } else { Some(zones) };
    lower_object_predicate_ext(
        raw,
        zone_override,
        Some(controller),
        Some(exclude_source),
        schema_version,
        false,
        allow_keywords,
        allow_counter_absence,
    )
}
