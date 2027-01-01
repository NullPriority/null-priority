//! Normalize checked `ObjectQuerySpec` payloads into `_np_rules_native::game::artifacts::ObjectPredicate`.

pub(crate) mod public_state;

pub(crate) mod apply_if_target;

pub(crate) mod public_state_choice;

use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_str,
    exact_u32, is_version_one, keyword_from_name, mana_color_from_symbol,
};
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, CounterMinimumFilter, KindredTypeFilter,
    MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate, ObjectStatePredicate, PowerBound,
    SeatRelation, ToughnessBound,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::state::Zone;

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
    "exclude_attached_object",
    "state_predicate",
    "numeric_characteristic",
    "toughness",
    "equal_power_toughness",
    "any_of",
    "alternatives",
    "mana_value_max",
    "permanent_mana_value_max",
    "controlled_by_nonowner",
    "literal_name",
    "_serialization_version",
];

const KNOWN_STATE_PREDICATE_FIELDS: &[&str] = &[
    "equipped",
    "enchanted",
    "goaded",
    "entered_this_turn",
    "modified",
    "monstrous",
    "face_down",
    "suspended",
    "has_any_counter",
    "counter_absence",
    "minimum_total_counter_count",
    "counter_name",
    "minimum_counter_count",
    "tapped",
    "attacking",
    "blocking",
    "attacking_or_blocking",
];

pub(super) fn parse_zone(name: &str) -> LoweringResult<Zone> {
    match name.trim().to_ascii_lowercase().as_str() {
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
    card_type_from_name(name).ok_or_else(|| {
        LoweringError::native(format!("unsupported object predicate card type `{name}`"))
    })
}

pub(super) fn parse_color(code: &str) -> LoweringResult<ManaColor> {
    match mana_color_from_symbol(code) {
        Some(color) if color != ManaColor::Colorless => Ok(color),
        _ => Err(LoweringError::native(format!(
            "unsupported object predicate color `{code}`"
        ))),
    }
}

pub(super) fn parse_keyword(name: &str) -> LoweringResult<Keyword> {
    keyword_from_name(name).ok_or_else(|| {
        LoweringError::native(format!("unsupported native keyword qualifier `{name}`"))
    })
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

pub(super) fn parse_seat_relation(raw: &str, field_name: &str) -> LoweringResult<SeatRelation> {
    match raw.trim().to_ascii_lowercase().as_str() {
        "$controller" | "$source.controller" | "you" => Ok(SeatRelation::ContextController),
        "$opponent" | "$opponents" | "opponent" | "opponents" => Ok(SeatRelation::Opponent),
        "$owner" | "$source.owner" => Ok(SeatRelation::SourceOwner),
        "$target_player" | "target_player" => Ok(SeatRelation::TargetPlayer),
        _ => Err(LoweringError::native(format!(
            "unsupported {field_name} relation `{raw}`"
        ))),
    }
}

fn is_default_field_value(key: &str, value: &Value) -> bool {
    match key {
        "include_phased_out" | "controlled_by_nonowner" | "exclude_attached_object" => {
            value.as_bool() == Some(false)
        }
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
        | "permanent_mana_value_max"
        | "literal_name" => value.is_null(),
        _ => value.as_array().is_some_and(Vec::is_empty),
    }
}

fn is_supported_field(
    key: &str,
    schema_version: u16,
    _allow_token: bool,
    _allow_keywords: bool,
    // `state_predicate` carries non-absence v6 flags as well; absence gating runs in `parse_state_predicate`.
    _allow_counter_absence: bool,
) -> bool {
    BASE_SUPPORTED_FIELDS.contains(&key)
        || (schema_version >= 4
            && matches!(
                key,
                "excluded_types" | "permanent_mana_value_max" | "mana_value_max"
            ))
        || (schema_version >= 5 && matches!(key, "token" | "keywords_all"))
        || (schema_version >= 6
            && matches!(
                key,
                "keywords_none"
                    | "owner"
                    | "excluded_controllers"
                    | "subtypes_all"
                    | "excluded_subtypes"
                    | "excluded_supertypes"
                    | "colors_any"
                    | "colors_none"
                    | "colorless"
                    | "minimum_color_count"
                    | "commander"
                    | "tapped"
                    | "include_phased_out"
                    | "known_to_actor"
                    | "controlled_by_nonowner"
                    | "exclude_attached_object"
                    | "any_of"
                    | "alternatives"
                    | "state_predicate"
                    | "toughness"
                    | "equal_power_toughness"
                    | "literal_name"
            ))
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
        let s = exact_str(item, field_name)?.trim();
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

fn parse_optional_strings(map: &Map<String, Value>, key: &str) -> LoweringResult<Vec<String>> {
    match map.get(key) {
        None => Ok(Vec::new()),
        Some(value) => parse_normalized_strings(value, key, false),
    }
}

fn parse_color_list(map: &Map<String, Value>, key: &str) -> LoweringResult<Vec<ManaColor>> {
    match map.get(key) {
        None => Ok(Vec::new()),
        Some(value) => parse_normalized_strings(value, key, true)?
            .into_iter()
            .map(|code| parse_color(&code))
            .collect(),
    }
}

fn parse_keyword_list(
    map: &Map<String, Value>,
    key: &str,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    let Some(value) = map.get(key) else {
        return Ok(Vec::new());
    };
    let names = parse_normalized_strings(value, key, false)?;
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
    Ok(out)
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
    schema_version: u16,
) -> LoweringResult<ControllerRelation> {
    let explicit = match map.get("controller") {
        None | Some(Value::Null) => None,
        Some(value) => match exact_str(value, "controller")? {
            "$controller" | "$source.controller" => Some(ControllerRelation::ContextController),
            "you" if schema_version >= 6 => Some(ControllerRelation::ContextController),
            "$opponent" | "$opponents" | "opponent" | "opponents" if schema_version >= 6 => {
                Some(ControllerRelation::Opponent)
            }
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
            "$source" | "$source.ref" | "$source.zone_object" => true,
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

fn parse_card_types_and_kindred(
    map: &Map<String, Value>,
    key: &str,
    schema_version: u16,
) -> LoweringResult<(Vec<CardType>, bool)> {
    let Some(value) = map.get(key) else {
        return Ok((Vec::new(), false));
    };
    let items = value.as_array().ok_or_else(|| {
        LoweringError::native(format!("object predicate `{key}` must be an array"))
    })?;
    let mut normalized = Vec::with_capacity(items.len());
    for item in items {
        let raw = exact_str(item, key)?.trim().to_lowercase();
        if raw.is_empty() {
            return Err(LoweringError::native(format!(
                "object predicate `{key}` requires nonempty strings"
            )));
        }
        let canonical = if raw == "tribal" {
            "kindred".to_string()
        } else {
            raw
        };
        if normalized.contains(&canonical) {
            return Err(LoweringError::native(format!(
                "object predicate `{key}` requires unique normalized strings"
            )));
        }
        normalized.push(canonical);
    }
    normalized.sort();

    let mut types = Vec::with_capacity(normalized.len());
    let mut saw_kindred = false;
    for name in normalized {
        if name == "kindred" {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "kindred card type filter requires schema version 6+",
                ));
            }
            saw_kindred = true;
        } else {
            types.push(parse_card_type(&name)?);
        }
    }
    Ok((types, saw_kindred))
}

fn parse_supertypes(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(Option<bool>, Vec<String>, Vec<String>)> {
    let mut legendary = None;
    let mut supertypes_all = Vec::new();
    let mut supertypes_none = Vec::new();

    if let Some(value) = map.get("supertypes_all") {
        let items = parse_normalized_strings(value, "supertypes_all", false)?;
        for name in items {
            if name == "legendary" {
                legendary = Some(true);
            } else if schema_version < 6 {
                return Err(LoweringError::native(
                    "unsupported object predicate supertype qualifier",
                ));
            } else {
                supertypes_all.push(name);
            }
        }
    }

    if let Some(value) = map.get("excluded_supertypes") {
        let items = parse_normalized_strings(value, "excluded_supertypes", false)?;
        if !items.is_empty() && schema_version < 6 {
            return Err(LoweringError::native(
                "excluded_supertypes filter requires schema version 6+",
            ));
        }
        for name in items {
            if name == "legendary" {
                if legendary == Some(true) {
                    return Err(LoweringError::native(
                        "contradictory legendary supertype qualifiers",
                    ));
                }
                legendary = Some(false);
            } else {
                supertypes_none.push(name);
            }
        }
    }

    Ok((legendary, supertypes_all, supertypes_none))
}

fn parse_state_predicate(
    map: &Map<String, Value>,
    resolved_zones: &[Zone],
    schema_version: u16,
    allow_counter_absence: bool,
) -> LoweringResult<(
    Option<bool>,
    Option<CombatStateFilter>,
    Option<String>,
    Option<ObjectStatePredicate>,
)> {
    let Some(value) = map.get("state_predicate") else {
        return Ok((None, None, None, None));
    };
    if value.is_null() {
        return Ok((None, None, None, None));
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "state_predicate requires schema version 6+",
        ));
    }
    let state = value.as_object().ok_or_else(|| {
        LoweringError::native("state_predicate must be a mapping of closed state flags")
    })?;
    for key in state.keys() {
        if KNOWN_STATE_PREDICATE_FIELDS.contains(&key.as_str()) {
            continue;
        }
        return Err(LoweringError::native(format!(
            "unsupported state_predicate field `{key}`"
        )));
    }

    let parse_opt_bool = |key: &str| -> LoweringResult<Option<bool>> {
        match state.get(key) {
            None | Some(Value::Null) => Ok(None),
            Some(v) => Ok(Some(exact_bool(v, key)?)),
        }
    };

    let equipped = parse_opt_bool("equipped")?;
    let enchanted = parse_opt_bool("enchanted")?;
    let goaded = parse_opt_bool("goaded")?;
    let modified = parse_opt_bool("modified")?;
    let monstrous = parse_opt_bool("monstrous")?;
    let face_down = parse_opt_bool("face_down")?;
    let suspended = parse_opt_bool("suspended")?;
    let tapped = parse_opt_bool("tapped")?;
    if tapped.is_some() && resolved_zones != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "tapped filter requires an exact battlefield zone scope",
        ));
    }
    let attacking = parse_opt_bool("attacking")?;
    let blocking = parse_opt_bool("blocking")?;
    let attacking_or_blocking = parse_opt_bool("attacking_or_blocking")?;
    let combat_state = match (attacking, blocking, attacking_or_blocking) {
        (None, None, None) => None,
        (Some(true), None, None) => Some(CombatStateFilter::Attacking),
        (None, Some(true), None) => Some(CombatStateFilter::Blocking),
        (None, None, Some(true)) => Some(CombatStateFilter::AttackingOrBlocking),
        (Some(false), None, None) => Some(CombatStateFilter::Nonattacking),
        (Some(false), Some(false), None) | (None, None, Some(false)) =>
            Some(CombatStateFilter::NeitherAttackingNorBlocking),
        _ => {
            return Err(LoweringError::native(
                "unsupported combat state filter combination in state_predicate",
            ));
        }
    };
    if combat_state.is_some() && resolved_zones != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "combat_state filter requires an exact battlefield zone scope",
        ));
    }
    // `ObjectStatePredicate.entered_this_turn` defaults to `false` in Python IR.
    let entered_this_turn = match state.get("entered_this_turn") {
        None | Some(Value::Null) => None,
        Some(v) => {
            if exact_bool(v, "entered_this_turn")? {
                Some(true)
            } else {
                None
            }
        }
    };
    let mut has_any_counter = parse_opt_bool("has_any_counter")?;
    if let Some(min_total) = state.get("minimum_total_counter_count")
        && !min_total.is_null()
    {
        if exact_u32(min_total, "minimum_total_counter_count")? != 1 {
            return Err(LoweringError::native(
                "unsupported state_predicate field `minimum_total_counter_count`",
            ));
        }
        if has_any_counter == Some(false) {
            return Err(LoweringError::native(
                "contradictory has_any_counter and minimum_total_counter_count",
            ));
        }
        has_any_counter = Some(true);
    }

    let counter_absence = match state.get("counter_absence") {
        None | Some(Value::Null) => None,
        Some(raw_absence) => {
            if !allow_counter_absence {
                return Err(LoweringError::native(
                    "counter_absence state predicate is not authorized in this context",
                ));
            }
            let absence = raw_absence.as_object().ok_or_else(|| {
                LoweringError::native("counter_absence requires a mapping with counter_name")
            })?;
            if absence.len() != 1 || !absence.contains_key("counter_name") {
                return Err(LoweringError::native(
                    "counter_absence requires its exact counter_name field",
                ));
            }
            if resolved_zones != [Zone::Battlefield] {
                return Err(LoweringError::native(
                    "only battlefield counter_absence state predicates are supported",
                ));
            }
            if absence["counter_name"].is_null() {
                // `counter_absence: { counter_name: null }` means no counters of any kind.
                if has_any_counter == Some(true) {
                    return Err(LoweringError::native(
                        "contradictory has_any_counter and counter_absence with null counter_name",
                    ));
                }
                has_any_counter = Some(false);
                None
            } else {
                let raw_name = exact_str(&absence["counter_name"], "counter_absence.counter_name")?;
                Some(normalize_counter_name(raw_name)?)
            }
        }
    };

    let counter_name = match state.get("counter_name") {
        None | Some(Value::Null) => None,
        Some(v) => Some(normalize_counter_name(exact_str(v, "counter_name")?)?),
    };
    let minimum_counter_count = match state.get("minimum_counter_count") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "minimum_counter_count")?),
    };
    let counter_minimum = match (counter_name, minimum_counter_count) {
        (None, None) => None,
        (None, Some(_)) => {
            return Err(LoweringError::native(
                "minimum_counter_count requires counter_name",
            ));
        }
        (Some(name), opt_min) => {
            let minimum = opt_min.unwrap_or(1);
            if minimum == 0 {
                return Err(LoweringError::native(
                    "minimum_counter_count must be at least 1",
                ));
            }
            if has_any_counter == Some(false) {
                return Err(LoweringError::native(
                    "contradictory has_any_counter and counter_minimum",
                ));
            }
            if counter_absence.as_deref() == Some(name.as_str()) {
                return Err(LoweringError::native(
                    "contradictory counter_absence and counter_minimum for the same counter",
                ));
            }
            Some(CounterMinimumFilter {
                counter_name: name,
                minimum,
            })
        }
    };

    let has_other_flags = equipped.is_some()
        || enchanted.is_some()
        || goaded.is_some()
        || entered_this_turn.is_some()
        || modified.is_some()
        || monstrous.is_some()
        || face_down.is_some()
        || suspended.is_some()
        || has_any_counter.is_some()
        || counter_minimum.is_some();

    if !has_other_flags {
        return Ok((tapped, combat_state, counter_absence, None));
    }

    let has_battlefield_only_flags = equipped.is_some()
        || enchanted.is_some()
        || goaded.is_some()
        || entered_this_turn.is_some()
        || modified.is_some()
        || monstrous.is_some()
        || face_down.is_some()
        || has_any_counter.is_some()
        || counter_minimum.is_some();

    let zone_ok = resolved_zones == [Zone::Battlefield]
        || (!has_battlefield_only_flags
            && suspended.is_some()
            && counter_absence.is_none()
            && tapped.is_none()
            && combat_state.is_none()
            && resolved_zones == [Zone::Exile]);
    if !zone_ok {
        return Err(LoweringError::native(
            "state_predicate requires an exact battlefield zone scope",
        ));
    }
    let state_pred = ObjectStatePredicate {
        other_aura: false,
        equipped,
        enchanted,
        goaded,
        modified,
        monstrous,
        face_down,
        suspended,
        entered_this_turn,
        has_any_counter,
        counter_absence,
        counter_minimum,
    };
    Ok((tapped, combat_state, None, Some(state_pred)))
}

fn parse_mana_value(
    map: &Map<String, Value>,
    resolved_zones: &[Zone],
    schema_version: u16,
) -> LoweringResult<Option<ManaValueFilter>> {
    let general = match map.get("mana_value_max") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 4 {
                return Err(LoweringError::native(
                    "mana_value_max filter requires schema version 4+",
                ));
            }
            Some(exact_u32(value, "object_predicate.mana_value_max")?)
        }
    };
    let permanent = match map.get("permanent_mana_value_max") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 4 {
                return Err(LoweringError::native(
                    "permanent mana-value filter requires schema version 4+",
                ));
            }
            if resolved_zones != [Zone::Battlefield] {
                return Err(LoweringError::native(
                    "permanent_mana_value_max requires an exact battlefield zone scope",
                ));
            }
            Some(exact_u32(
                value,
                "object_predicate.permanent_mana_value_max",
            )?)
        }
    };
    match (general, permanent) {
        (Some(a), Some(b)) if a != b => Err(LoweringError::native(
            "conflicting mana_value_max and permanent_mana_value_max bounds",
        )),
        (Some(bound), _) | (_, Some(bound)) => Ok(Some(ManaValueFilter::AtMost(bound))),
        (None, None) => Ok(None),
    }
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

/// A pair of equal stats is exactly p >= n, t <= n, and p == t.
/// This uses the existing completed-characteristic checks, including absent stats.
pub(super) fn equal_stat_bounds(raw: &Value) -> LoweringResult<(PowerBound, ToughnessBound)> {
    let obj = raw.as_object().ok_or_else(|| LoweringError::native("expected a stat comparison"))?;
    if obj.len() != 3
        || obj.get("characteristic").and_then(Value::as_str) != Some("power_and_toughness")
        || obj.get("comparison").and_then(Value::as_str) != Some("equal")
        || !obj.contains_key("value")
    {
        return Err(LoweringError::native("expected exact power and toughness equality"));
    }
    let value = exact_i32(&obj["value"], "numeric_characteristic.value")?;
    Ok((PowerBound::AtLeast(value), ToughnessBound::AtMost(value)))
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

/// Lower a bounded signed toughness comparison from either a single-key bound
/// (`{"at_least": n}` / `{"at_most": n}`) or a typed `numeric_characteristic` dict
/// (`{"characteristic": "toughness", "comparison": ..., "value": n}`).
pub fn lower_toughness_bound(raw: &Value) -> LoweringResult<ToughnessBound> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("toughness bound must be a mapping"))?;
    if map.len() == 3
        && map.contains_key("characteristic")
        && map.contains_key("comparison")
        && map.contains_key("value")
    {
        if exact_str(&map["characteristic"], "toughness.characteristic")? != "toughness" {
            return Err(LoweringError::native(
                "only bounded typed toughness comparisons are supported",
            ));
        }
        let comparison = exact_str(&map["comparison"], "toughness.comparison")?;
        let bound = exact_i32(&map["value"], "toughness.value")?;
        return match comparison {
            "at_least" => Ok(ToughnessBound::AtLeast(bound)),
            "at_most" => Ok(ToughnessBound::AtMost(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported toughness comparison `{comparison}`"
            ))),
        };
    }
    if map.len() == 1 {
        let (key, value) = map.iter().next().expect("checked len == 1");
        let bound = exact_i32(value, "toughness.value")?;
        return match key.as_str() {
            "at_least" => Ok(ToughnessBound::AtLeast(bound)),
            "at_most" => Ok(ToughnessBound::AtMost(bound)),
            _ => Err(LoweringError::native(format!(
                "unsupported toughness comparison `{key}`"
            ))),
        };
    }
    Err(LoweringError::native(
        "unsupported or out-of-range native toughness bound",
    ))
}

#[allow(clippy::too_many_arguments)]
fn lower_object_predicate_inner(
    raw: &Value,
    zones: Option<&[Zone]>,
    controller: Option<ControllerRelation>,
    exclude_source: Option<bool>,
    schema_version: u16,
    allow_token: bool,
    allow_keywords: bool,
    allow_counter_absence: bool,
    allow_any_of: bool,
) -> LoweringResult<ObjectPredicate> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("object predicate must contain a typed V2 mapping"))?;

    if map.get("kind").and_then(Value::as_str) == Some("permanent_subtype_hand_query") {
        if map.len() != 3
            || !map.contains_key("kind")
            || !map.contains_key("schema_version")
            || !map.contains_key("subtype")
        {
            return Err(LoweringError::native(
                "permanent_subtype_hand_query requires exact fields kind, schema_version, and subtype",
            ));
        }
        if !is_version_one(&map["schema_version"]) {
            return Err(LoweringError::native(
                "permanent_subtype_hand_query requires schema_version 1",
            ));
        }
        if schema_version < 6 {
            return Err(LoweringError::native(
                "permanent_subtype_hand_query requires schema version 6+",
            ));
        }
        if let Some(supplied_zones) = zones
            && supplied_zones != [Zone::Hand]
        {
            return Err(LoweringError::native(
                "unsupported or changed object predicate zone scope",
            ));
        }
        let subtype = exact_str(&map["subtype"], "object_predicate.subtype")?
            .trim()
            .to_lowercase();
        if subtype.is_empty() {
            return Err(LoweringError::native(
                "object predicate `subtype` requires a nonempty string",
            ));
        }
        let predicate = ObjectPredicate {
            zones: vec![Zone::Hand],
            controller: controller.unwrap_or(ControllerRelation::Any),
            types_any: vec![
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Planeswalker,
                CardType::Battle,
            ],
            subtypes_any: vec![subtype],
            exclude_source: exclude_source.unwrap_or(false),
            ..ObjectPredicate::default()
        };
        predicate
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(predicate);
    }

    if let Some(version_val) = map.get("_serialization_version") {
        let version = exact_u32(version_val, "object_predicate._serialization_version")?;
        if !(1..=12).contains(&version) {
            return Err(LoweringError::native(
                "unsupported object predicate _serialization_version",
            ));
        }
    }

    if map.contains_key("controller_relation")
        && map.get("query").is_some_and(Value::is_object)
        && map.keys().all(|k| {
            matches!(
                k.as_str(),
                "controller_relation" | "exclude_source" | "query" | "target_controller"
            )
        })
    {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "controller_relation query wrapper requires schema version 6+",
            ));
        }
        if map
            .get("target_controller")
            .is_some_and(|v| !v.is_null())
        {
            return Err(LoweringError::native(
                "controller_relation query wrapper requires null or absent target_controller",
            ));
        }
        let relation_str = exact_str(
            &map["controller_relation"],
            "object_predicate.controller_relation",
        )?;
        let resolved_controller = match relation_str {
            "any" => ControllerRelation::Any,
            "actor" | "you" | "source_controller" => ControllerRelation::ContextController,
            "opponents" | "opponent" => ControllerRelation::Opponent,
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported object predicate controller_relation `{relation_str}`"
                )));
            }
        };
        if let Some(outer_controller) = controller
            && outer_controller != resolved_controller
        {
            return Err(LoweringError::native(
                "conflicting object predicate controller_relation and controller",
            ));
        }
        let wrapper_exclude_source = match map.get("exclude_source") {
            Some(v) => exact_bool(v, "object_predicate.exclude_source")?,
            None => false,
        };
        let query_value = &map["query"];
        let mut predicate = lower_object_predicate_inner(
            query_value,
            zones,
            Some(resolved_controller),
            exclude_source,
            schema_version,
            allow_token,
            allow_keywords,
            allow_counter_absence,
            allow_any_of,
        )?;
        predicate.exclude_source |= wrapper_exclude_source;
        return Ok(predicate);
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

    let has_nonempty_alternatives = map
        .get("alternatives")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty());
    let has_nonempty_any_of = map
        .get("any_of")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty());
    if has_nonempty_alternatives && has_nonempty_any_of {
        return Err(LoweringError::native(
            "object predicate cannot combine non-empty `any_of` and `alternatives`",
        ));
    }

    let resolved_zones =
        if has_nonempty_alternatives && zones.is_none() && !map.contains_key("zones") {
            let branches = map["alternatives"]
                .as_array()
                .expect("checked non-empty array");
            let mut union_zones = Vec::new();
            for branch in branches {
                let branch_obj = branch.as_object().ok_or_else(|| {
                    LoweringError::native("object predicate `alternatives` entry must be an object")
                })?;
                let Some(zones_val) = branch_obj.get("zones") else {
                    return Err(LoweringError::native(
                        "unsupported or changed object predicate zone scope",
                    ));
                };
                let branch_zones = parse_zone_list(zones_val)?;
                if branch_zones.is_empty() {
                    return Err(LoweringError::native(
                        "unsupported or changed object predicate zone scope",
                    ));
                }
                for zone in branch_zones {
                    if zone == Zone::Outside {
                        return Err(LoweringError::native(
                            "unsupported or repeated object predicate zone",
                        ));
                    }
                    if !union_zones.contains(&zone) {
                        union_zones.push(zone);
                    }
                }
            }
            union_zones
        } else {
            resolve_zones(map, zones)?
        };
    let resolved_controller = resolve_controller(map, controller, schema_version)?;
    let resolved_exclude_source = resolve_exclude_source(map, exclude_source)?;

    let owner = match map.get("owner") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "owner predicate qualifier requires schema version 6+",
                ));
            }
            Some(parse_seat_relation(
                exact_str(value, "object_predicate.owner")?,
                "owner",
            )?)
        }
    };

    let excluded_controllers = match map.get("excluded_controllers") {
        None => Vec::new(),
        Some(value) => {
            let names = parse_normalized_strings(value, "excluded_controllers", false)?;
            if !names.is_empty() && schema_version < 6 {
                return Err(LoweringError::native(
                    "excluded_controllers filter requires schema version 6+",
                ));
            }
            let mut out = Vec::with_capacity(names.len());
            for name in names {
                let relation = parse_seat_relation(&name, "excluded_controllers")?;
                if out.contains(&relation) {
                    return Err(LoweringError::native(
                        "object predicate `excluded_controllers` requires unique relations",
                    ));
                }
                out.push(relation);
            }
            out
        }
    };

    let (types_all, kindred_all) = parse_card_types_and_kindred(map, "types_all", schema_version)?;
    let (types_any, kindred_any) = parse_card_types_and_kindred(map, "types_any", schema_version)?;
    let (types_none, kindred_none) =
        parse_card_types_and_kindred(map, "excluded_types", schema_version)?;
    if (!types_none.is_empty() || kindred_none) && schema_version < 4 {
        return Err(LoweringError::native(
            "excluded_types filter requires schema version 4+",
        ));
    }
    let kindred = KindredTypeFilter {
        required: kindred_all,
        allowed_in_any: kindred_any,
        excluded: kindred_none,
    };

    let subtypes_all = parse_optional_strings(map, "subtypes_all")?;
    let subtypes_any = parse_optional_strings(map, "subtypes_any")?;
    let subtypes_none = parse_optional_strings(map, "excluded_subtypes")?;
    if (!subtypes_all.is_empty() || !subtypes_none.is_empty()) && schema_version < 6 {
        return Err(LoweringError::native(
            "subtypes_all and excluded_subtypes require schema version 6+",
        ));
    }

    let (legendary, supertypes_all, supertypes_none) = parse_supertypes(map, schema_version)?;

    let colors_all = parse_color_list(map, "colors_all")?;
    let colors_any = parse_color_list(map, "colors_any")?;
    let colors_none = parse_color_list(map, "colors_none")?;
    if (!colors_any.is_empty() || !colors_none.is_empty()) && schema_version < 6 {
        return Err(LoweringError::native(
            "colors_any and colors_none require schema version 6+",
        ));
    }

    let colorless = match map.get("colorless") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "colorless qualifier requires schema version 6+",
                ));
            }
            Some(exact_bool(value, "object_predicate.colorless")?)
        }
    };

    let minimum_color_count = match map.get("minimum_color_count") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "minimum_color_count requires schema version 6+",
                ));
            }
            let raw_min = exact_u32(value, "object_predicate.minimum_color_count")?;
            let min = u8::try_from(raw_min).map_err(|_| {
                LoweringError::native("minimum_color_count exceeds valid range 1..=5")
            })?;
            Some(min)
        }
    };

    let keywords_all = parse_keyword_list(map, "keywords_all", schema_version)?;
    let keywords_none = parse_keyword_list(map, "keywords_none", schema_version)?;

    let token = match map.get("token") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 5 {
                return Err(LoweringError::native(
                    "token predicate qualifier requires schema version 5+",
                ));
            }
            Some(exact_bool(value, "object_predicate.token")?)
        }
    };

    let commander = match map.get("commander") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "commander qualifier requires schema version 6+",
                ));
            }
            Some(exact_bool(value, "object_predicate.commander")?)
        }
    };

    let tapped = match map.get("tapped") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "tapped qualifier requires schema version 6+",
                ));
            }
            Some(exact_bool(value, "object_predicate.tapped")?)
        }
    };

    let include_phased_out = match map.get("include_phased_out") {
        None | Some(Value::Null) => false,
        Some(value) => {
            let flag = exact_bool(value, "object_predicate.include_phased_out")?;
            if flag && schema_version < 6 {
                return Err(LoweringError::native(
                    "include_phased_out requires schema version 6+",
                ));
            }
            flag
        }
    };

    let known_to_actor = match map.get("known_to_actor") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "known_to_actor qualifier requires schema version 6+",
                ));
            }
            Some(exact_bool(value, "object_predicate.known_to_actor")?)
        }
    };

    let controlled_by_nonowner = match map.get("controlled_by_nonowner") {
        None | Some(Value::Null) => false,
        Some(value) => {
            let flag = exact_bool(value, "object_predicate.controlled_by_nonowner")?;
            if flag && schema_version < 6 {
                return Err(LoweringError::native(
                    "controlled_by_nonowner requires schema version 6+",
                ));
            }
            flag
        }
    };

    let exclude_attached_object = match map.get("exclude_attached_object") {
        None | Some(Value::Null) => false,
        Some(value) => {
            let flag = exact_bool(value, "object_predicate.exclude_attached_object")?;
            if flag && schema_version < 6 {
                return Err(LoweringError::native(
                    "exclude_attached_object requires schema version 6+",
                ));
            }
            flag
        }
    };

    let literal_name = match map.get("literal_name") {
        None | Some(Value::Null) => None,
        Some(value) => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "literal_name qualifier requires schema version 6+",
                ));
            }
            let name = exact_str(value, "object_predicate.literal_name")?;
            if name.is_empty() || name.trim() != name || name.contains('\n') || name.contains('\r')
            {
                return Err(LoweringError::native(
                    "object predicate `literal_name` requires a nonempty trimmed single-line string",
                ));
            }
            Some(name.to_string())
        }
    };

    let mut require_equal_stats = false;
    let (power, numeric_toughness) = match map.get("numeric_characteristic") {
        Some(value) if value.get("characteristic").and_then(Value::as_str) == Some("power_and_toughness") => {
            if schema_version < 6 || resolved_zones.as_slice() != [Zone::Battlefield]
                || types_all.as_slice() != [CardType::Creature]
                || map.get("equal_power_toughness").is_some_and(|v| !v.is_null())
                || map.get("toughness").is_some_and(|v| !v.is_null())
            {
                return Err(LoweringError::native("unsupported combined stat query"));
            }
            let (power, toughness) = equal_stat_bounds(value)?;
            require_equal_stats = true;
            (Some(power), Some(toughness))
        }
        None | Some(Value::Null) => (None, None),
        Some(value) => {
            let is_toughness = value
                .as_object()
                .and_then(|obj| obj.get("characteristic"))
                .and_then(Value::as_str)
                == Some("toughness");
            if is_toughness {
                (None, Some(lower_toughness_bound(value)?))
            } else {
                (Some(lower_power_bound(value)?), None)
            }
        }
    };

    let toughness = match (numeric_toughness, map.get("toughness")) {
        (bound, None | Some(Value::Null)) => bound,
        (None, Some(value)) => Some(lower_toughness_bound(value)?),
        (Some(a), Some(value)) => {
            let b = lower_toughness_bound(value)?;
            if a != b {
                return Err(LoweringError::native(
                    "conflicting toughness and numeric_characteristic toughness bounds",
                ));
            }
            Some(a)
        }
    };

    let equal_power_toughness = require_equal_stats || match map.get("equal_power_toughness") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "object_predicate.equal_power_toughness")?,
    };

    let mana_value = parse_mana_value(map, &resolved_zones, schema_version)?;

    let (state_tapped, combat_state, counter_absence, state_predicate) =
        parse_state_predicate(map, &resolved_zones, schema_version, allow_counter_absence)?;
    let tapped = match (tapped, state_tapped) {
        (Some(a), Some(b)) if a != b => {
            return Err(LoweringError::native(
                "contradictory tapped and state_predicate.tapped qualifiers",
            ));
        }
        (Some(flag), _) | (_, Some(flag)) => Some(flag),
        (None, None) => None,
    };

    let union_key = if has_nonempty_alternatives {
        "alternatives"
    } else {
        "any_of"
    };
    let any_of = match map.get(union_key) {
        None => Vec::new(),
        Some(value) => {
            let branches = value.as_array().ok_or_else(|| {
                LoweringError::native(format!("object predicate `{union_key}` must be an array"))
            })?;
            if branches.is_empty() {
                Vec::new()
            } else {
                if !allow_any_of {
                    return Err(LoweringError::native(format!(
                        "nested {union_key} is not supported"
                    )));
                }
                if schema_version < 6 {
                    return Err(LoweringError::native(format!(
                        "{union_key} predicate union requires schema version 6+"
                    )));
                }
                if branches.len() > MAX_ANY_OF_BRANCHES {
                    return Err(LoweringError::native(format!(
                        "{union_key} exceeds maximum branch count ({MAX_ANY_OF_BRANCHES})"
                    )));
                }
                let mut lowered = Vec::with_capacity(branches.len());
                for branch in branches {
                    let branch_zones = branch
                        .as_object()
                        .and_then(|obj| obj.get("zones"))
                        .map(parse_zone_list)
                        .transpose()?
                        .filter(|z| !z.is_empty());
                    let effective_zones =
                        branch_zones.as_deref().unwrap_or(resolved_zones.as_slice());
                    lowered.push(lower_object_predicate_inner(
                        branch,
                        Some(effective_zones),
                        None,
                        resolved_exclude_source.then_some(true),
                        schema_version,
                        allow_token,
                        allow_keywords,
                        allow_counter_absence,
                        false,
                    )?);
                }
                lowered
            }
        }
    };

    let predicate = ObjectPredicate {
        zones: resolved_zones,
        controller: resolved_controller,
        owner,
        excluded_controllers,
        types_all,
        types_any,
        types_none,
        kindred,
        token,
        commander,
        tapped,
        include_phased_out,
        known_to_actor,
        controlled_by_nonowner,
        subtypes_all,
        subtypes_any,
        subtypes_none,
        supertypes_all,
        supertypes_none,
        colors_all,
        colors_any,
        colors_none,
        colorless,
        minimum_color_count,
        keywords_all,
        keywords_none,
        legendary,
        power,
        toughness,
        equal_power_toughness,
        mana_value,
        counter_absence,
        state_predicate,
        combat_state,
        any_of,
        exclude_source: resolved_exclude_source,
        is_source: false,
        exclude_attached_object,
        controller_seat: None,
        is_source_attached_object: None,
        damage_history: None,
        target_predicate: None,
        literal_name,
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(predicate)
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
    lower_object_predicate_inner(
        raw,
        zones,
        controller,
        exclude_source,
        schema_version,
        allow_token,
        allow_keywords,
        allow_counter_absence,
        true,
    )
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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn exact_creature_stats_keep_both_bounds_and_equality() {
        let mut raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "numeric_characteristic": {
                "characteristic": "power_and_toughness", "comparison": "equal", "value": 1
            }
        });
        let lower = |raw: &Value, version| {
            lower_object_predicate_ext(raw, None, None, None, version, false, false, false)
        };
        let predicate = lower(&raw, 6).unwrap();
        assert_eq!(predicate.power, Some(PowerBound::AtLeast(1)));
        assert_eq!(predicate.toughness, Some(ToughnessBound::AtMost(1)));
        assert!(predicate.equal_power_toughness);
        assert!(lower(&raw, 5).is_err());
        for bad in [json!(true), json!(1.0), json!("1"), json!(2147483648_i64)] {
            raw["numeric_characteristic"]["value"] = bad;
            assert!(lower(&raw, 6).is_err());
        }
        raw["numeric_characteristic"]["value"] = json!(1);
        raw["numeric_characteristic"]["extra"] = json!(true);
        assert!(lower(&raw, 6).is_err());
        raw["numeric_characteristic"].as_object_mut().unwrap().remove("extra");
        raw["equal_power_toughness"] = json!(false);
        assert!(lower(&raw, 6).is_err());
    }

    #[test]
    fn lowers_full_v6_object_query_fields() {
        let raw = json!({
            "zones": ["battlefield"],
            "owner": "$controller",
            "controller": "$opponent",
            "excluded_controllers": ["$target_player"],
            "types_all": ["creature", "tribal"],
            "excluded_types": ["artifact"],
            "subtypes_all": ["Goblin"],
            "excluded_subtypes": ["Token"],
            "supertypes_all": ["legendary", "snow"],
            "excluded_supertypes": ["world"],
            "colors_any": ["r", "b"],
            "colors_none": ["w"],
            "minimum_color_count": 2,
            "keywords_all": ["haste"],
            "keywords_none": ["defender"],
            "commander": false,
            "token": false,
            "tapped": true,
            "include_phased_out": true,
            "known_to_actor": true,
            "controlled_by_nonowner": true,
            "mana_value_max": 4,
            "state_predicate": {
                "equipped": true,
                "entered_this_turn": false,
                "has_any_counter": true,
                "counter_absence": { "counter_name": "Stun" }
            }
        });
        let pred = lower_object_predicate_ext(&raw, None, None, None, 6, true, true, true).unwrap();
        assert_eq!(pred.controller, ControllerRelation::Opponent);
        assert_eq!(pred.owner, Some(SeatRelation::ContextController));
        assert_eq!(pred.excluded_controllers, vec![SeatRelation::TargetPlayer]);
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert!(pred.kindred.required);
        assert_eq!(pred.types_none, vec![CardType::Artifact]);
        assert_eq!(pred.subtypes_all, vec!["goblin"]);
        assert_eq!(pred.subtypes_none, vec!["token"]);
        assert_eq!(pred.legendary, Some(true));
        assert_eq!(pred.supertypes_all, vec!["snow"]);
        assert_eq!(pred.supertypes_none, vec!["world"]);
        assert_eq!(pred.colors_any, vec![ManaColor::Black, ManaColor::Red]);
        assert_eq!(pred.colors_none, vec![ManaColor::White]);
        assert_eq!(pred.minimum_color_count, Some(2));
        assert_eq!(pred.keywords_all, vec![Keyword::Haste]);
        assert_eq!(pred.keywords_none, vec![Keyword::Defender]);
        assert_eq!(pred.commander, Some(false));
        assert_eq!(pred.token, Some(false));
        assert_eq!(pred.tapped, Some(true));
        assert!(pred.include_phased_out);
        assert_eq!(pred.known_to_actor, Some(true));
        assert!(pred.controlled_by_nonowner);
        assert_eq!(pred.mana_value, Some(ManaValueFilter::AtMost(4)));
        let state = pred.state_predicate.unwrap();
        assert_eq!(state.equipped, Some(true));
        assert_eq!(state.entered_this_turn, None);
        assert_eq!(state.has_any_counter, Some(true));
        assert_eq!(state.counter_absence.as_deref(), Some("stun"));
    }

    #[test]
    fn lowers_bounded_any_of_and_rejects_v5_for_v6_fields() {
        let union = json!({
            "zones": ["battlefield"],
            "any_of": [
                { "types_all": ["artifact"] },
                { "types_all": ["enchantment"] }
            ]
        });
        assert!(
            lower_object_predicate_ext(&union, None, None, None, 5, false, false, false).is_err()
        );
        let lowered =
            lower_object_predicate_ext(&union, None, None, None, 6, false, false, false).unwrap();
        assert_eq!(lowered.any_of.len(), 2);
        assert_eq!(lowered.any_of[0].types_all, vec![CardType::Artifact]);
        assert_eq!(lowered.any_of[1].types_all, vec![CardType::Enchantment]);

        let nested = json!({
            "zones": ["battlefield"],
            "any_of": [{ "any_of": [{ "types_all": ["creature"] }] }]
        });
        assert!(
            lower_object_predicate_ext(&nested, None, None, None, 6, false, false, false).is_err()
        );
    }

    #[test]
    fn keeps_solo_counter_absence_in_legacy_field_and_rejects_conflicts() {
        let solo = json!({
            "zones": ["battlefield"],
            "state_predicate": { "counter_absence": { "counter_name": "Fate" } }
        });
        let pred =
            lower_object_predicate_ext(&solo, None, None, None, 6, false, false, true).unwrap();
        assert_eq!(pred.counter_absence.as_deref(), Some("fate"));
        assert!(pred.state_predicate.is_none());

        let conflict = json!({
            "zones": ["battlefield"],
            "mana_value_max": 2,
            "permanent_mana_value_max": 3
        });
        assert!(
            lower_object_predicate_ext(&conflict, None, None, None, 4, false, false, false)
                .is_err()
        );

        let perm_mv_wrong_zone = json!({
            "zones": ["graveyard"],
            "permanent_mana_value_max": 3
        });
        assert!(
            lower_object_predicate_ext(
                &perm_mv_wrong_zone,
                None,
                None,
                None,
                4,
                false,
                false,
                false
            )
            .is_err()
        );
    }

    #[test]
    fn reuses_context_parsers_and_rejects_colorless_color_filter() {
        assert_eq!(parse_card_type("Creature").unwrap(), CardType::Creature);
        assert_eq!(parse_color("g").unwrap(), ManaColor::Green);
        assert!(parse_color("C").is_err());
        assert_eq!(parse_keyword("first-strike").unwrap(), Keyword::FirstStrike);
        assert_eq!(parse_zone("Graveyard").unwrap(), Zone::Graveyard);
    }

    #[test]
    fn accepts_source_zone_object_exclude_ref_and_rejects_other_refs() {
        let raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "exclude_ref": "$source.zone_object"
        });
        let pred =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
        assert!(pred.exclude_source);

        let rejected = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "exclude_ref": "$target.0"
        });
        assert!(
            lower_object_predicate_ext(&rejected, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn accepts_null_optional_state_predicate_fields_and_rejects_active_ones() {
        let raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": {
                "attacking": null,
                "blocking": null,
                "counter_name": null,
                "enchanted": true,
                "entered_this_turn": false,
                "equipped": null,
                "minimum_counter_count": null,
                "modified": null,
                "monstrous": null,
                "tapped": null
            }
        });
        let pred =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
        let state = pred.state_predicate.unwrap();
        assert_eq!(state.enchanted, Some(true));
        assert_eq!(state.equipped, None);
        assert_eq!(state.entered_this_turn, None);

        let face_down_active = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "face_down": true }
        });
        let face_down_pred =
            lower_object_predicate_ext(&face_down_active, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(
            face_down_pred.state_predicate.unwrap().face_down,
            Some(true)
        );

        let face_down_false = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "face_down": false }
        });
        let face_down_false_pred =
            lower_object_predicate_ext(&face_down_false, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(
            face_down_false_pred.state_predicate.unwrap().face_down,
            Some(false)
        );

        let face_down_wrong_zone = json!({
            "zones": ["graveyard"],
            "state_predicate": { "face_down": true }
        });
        assert!(
            lower_object_predicate_ext(
                &face_down_wrong_zone,
                None,
                None,
                None,
                6,
                false,
                false,
                false
            )
            .is_err()
        );

        let modified_active = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "modified": true }
        });
        let modified_pred =
            lower_object_predicate_ext(&modified_active, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(modified_pred.state_predicate.unwrap().modified, Some(true));

        let modified_wrong_zone = json!({
            "zones": ["graveyard"],
            "state_predicate": { "modified": true }
        });
        assert!(
            lower_object_predicate_ext(
                &modified_wrong_zone,
                None,
                None,
                None,
                6,
                false,
                false,
                false
            )
            .is_err()
        );

        let monstrous_active = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "monstrous": true }
        });
        let monstrous_pred =
            lower_object_predicate_ext(&monstrous_active, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(
            monstrous_pred.state_predicate.unwrap().monstrous,
            Some(true)
        );

        let monstrous_wrong_zone = json!({
            "zones": ["graveyard"],
            "state_predicate": { "monstrous": true }
        });
        assert!(
            lower_object_predicate_ext(
                &monstrous_wrong_zone,
                None,
                None,
                None,
                6,
                false,
                false,
                false
            )
            .is_err()
        );

        let unknown_null = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": { "unknown_future_flag": null }
        });
        assert!(
            lower_object_predicate_ext(&unknown_null, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_combat_state_filters_and_rejects_unsupported_combinations() {
        for (state_predicate, expected) in [
            (json!({ "attacking": true }), CombatStateFilter::Attacking),
            (json!({ "blocking": true }), CombatStateFilter::Blocking),
            (
                json!({ "attacking_or_blocking": true }),
                CombatStateFilter::AttackingOrBlocking,
            ),
            (
                json!({ "attacking": false }),
                CombatStateFilter::Nonattacking,
            ),
            (
                json!({ "attacking": false, "blocking": false }),
                CombatStateFilter::NeitherAttackingNorBlocking,
            ),
            (
                json!({ "attacking_or_blocking": false }),
                CombatStateFilter::NeitherAttackingNorBlocking,
            ),
        ] {
            let raw = json!({
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "state_predicate": state_predicate
            });
            let pred =
                lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
            assert_eq!(pred.combat_state, Some(expected));
            assert!(pred.state_predicate.is_none());
        }

        for unsupported in [
            json!({ "attacking": false, "blocking": true }),
            json!({ "attacking": true, "blocking": true }),
            json!({ "blocking": false }),
            json!({ "attacking": true, "attacking_or_blocking": false }),
            json!({ "attacking": true, "attacking_or_blocking": true }),
        ] {
            let raw = json!({
                "zones": ["battlefield"],
                "state_predicate": unsupported
            });
            assert!(
                lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).is_err()
            );
        }

        let wrong_zone = json!({
            "zones": ["graveyard"],
            "state_predicate": { "attacking": true }
        });
        assert!(
            lower_object_predicate_ext(&wrong_zone, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_counter_minimum_and_rejects_invalid_or_conflicting_forms() {
        let with_min = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": {
                "counter_name": "Level",
                "minimum_counter_count": 3
            }
        });
        let pred = lower_object_predicate_ext(&with_min, None, None, None, 6, false, false, false)
            .unwrap();
        assert_eq!(
            pred.state_predicate.unwrap().counter_minimum,
            Some(CounterMinimumFilter {
                counter_name: "level".to_string(),
                minimum: 3,
            })
        );

        let default_one = json!({
            "zones": ["battlefield"],
            "state_predicate": {
                "counter_name": "+1/+1",
                "minimum_counter_count": null
            }
        });
        let pred =
            lower_object_predicate_ext(&default_one, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(
            pred.state_predicate.unwrap().counter_minimum,
            Some(CounterMinimumFilter {
                counter_name: "+1/+1".to_string(),
                minimum: 1,
            })
        );

        for invalid in [
            json!({ "minimum_counter_count": 1 }),
            json!({ "counter_name": "oil", "minimum_counter_count": 0 }),
            json!({ "counter_name": "oil", "has_any_counter": false }),
            json!({
                "counter_name": "oil",
                "minimum_counter_count": 2,
                "counter_absence": { "counter_name": "Oil" }
            }),
        ] {
            let raw = json!({
                "zones": ["battlefield"],
                "state_predicate": invalid
            });
            assert!(
                lower_object_predicate_ext(&raw, None, None, None, 6, false, false, true).is_err()
            );
        }
    }

    #[test]
    fn lowers_exclude_attached_object_and_requires_v6() {
        let raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "exclude_attached_object": true
        });
        assert!(
            lower_object_predicate_ext(&raw, None, None, None, 5, false, false, false).is_err()
        );
        let pred =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
        assert!(pred.exclude_attached_object);

        let default_v5 = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "exclude_attached_object": false
        });
        let pred =
            lower_object_predicate_ext(&default_v5, None, None, None, 5, false, false, false)
                .unwrap();
        assert!(!pred.exclude_attached_object);
    }

    #[test]
    fn lowers_minimum_total_counter_count_one_to_has_any_counter_and_rejects_others() {
        let raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": {
                "attacking": null,
                "minimum_total_counter_count": 1
            }
        });
        let pred =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
        assert_eq!(pred.state_predicate.unwrap().has_any_counter, Some(true));

        let two = json!({
            "zones": ["battlefield"],
            "state_predicate": { "minimum_total_counter_count": 2 }
        });
        assert!(
            lower_object_predicate_ext(&two, None, None, None, 6, false, false, false).is_err()
        );

        let conflict = json!({
            "zones": ["battlefield"],
            "state_predicate": {
                "has_any_counter": false,
                "minimum_total_counter_count": 1
            }
        });
        assert!(
            lower_object_predicate_ext(&conflict, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn idle_combat_predicate_requires_both_combat_roles_to_be_absent() {
        let read = |raw: &Value| lower_object_predicate_ext(raw, None, None, None, 6, false, false, false);
        let both = json!({"zones":["battlefield"],"state_predicate":{"attacking":false,"blocking":false}});
        let either = json!({"zones":["battlefield"],"state_predicate":{"attacking_or_blocking":false}});
        for raw in [both, either] {
            assert_eq!(read(&raw).unwrap().combat_state, Some(CombatStateFilter::NeitherAttackingNorBlocking));
        }
        let conflicting = json!({"zones":["battlefield"],"state_predicate":{
            "attacking": false, "blocking": false, "attacking_or_blocking": true
        }});
        assert!(read(&conflicting).is_err());
    }

    #[test]
    fn lowers_state_predicate_tapped_onto_top_level_and_rejects_conflicts() {
        let solo = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": {
                "counter_name": null,
                "entered_this_turn": false,
                "minimum_counter_count": null,
                "tapped": true
            }
        });
        let pred =
            lower_object_predicate_ext(&solo, None, None, None, 6, false, false, false).unwrap();
        assert_eq!(pred.tapped, Some(true));
        assert!(pred.state_predicate.is_none());

        let combined = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "tapped": false,
            "state_predicate": {
                "equipped": true,
                "tapped": false
            }
        });
        let pred = lower_object_predicate_ext(&combined, None, None, None, 6, false, false, false)
            .unwrap();
        assert_eq!(pred.tapped, Some(false));
        assert_eq!(pred.state_predicate.unwrap().equipped, Some(true));

        let conflict = json!({
            "zones": ["battlefield"],
            "tapped": true,
            "state_predicate": { "tapped": false }
        });
        assert!(
            lower_object_predicate_ext(&conflict, None, None, None, 6, false, false, false)
                .is_err()
        );

        let wrong_zone = json!({
            "zones": ["graveyard"],
            "state_predicate": { "tapped": true }
        });
        assert!(
            lower_object_predicate_ext(&wrong_zone, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_null_counter_absence_name_to_has_any_counter_false() {
        let raw = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "state_predicate": {
                "counter_absence": { "counter_name": null }
            }
        });
        let pred =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, true).unwrap();
        assert_eq!(pred.counter_absence, None);
        assert_eq!(pred.state_predicate.unwrap().has_any_counter, Some(false));

        let unauthorized =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false);
        assert!(unauthorized.is_err());

        let conflict = json!({
            "zones": ["battlefield"],
            "state_predicate": {
                "has_any_counter": true,
                "counter_absence": { "counter_name": null }
            }
        });
        assert!(
            lower_object_predicate_ext(&conflict, None, None, None, 6, false, false, true).is_err()
        );

        let min_conflict = json!({
            "zones": ["battlefield"],
            "state_predicate": {
                "minimum_total_counter_count": 1,
                "counter_absence": { "counter_name": null }
            }
        });
        assert!(
            lower_object_predicate_ext(&min_conflict, None, None, None, 6, false, false, true)
                .is_err()
        );

        let wrong_zone = json!({
            "zones": ["hand"],
            "state_predicate": {
                "counter_absence": { "counter_name": null }
            }
        });
        assert!(
            lower_object_predicate_ext(&wrong_zone, None, None, None, 6, false, false, true)
                .is_err()
        );
    }

    #[test]
    fn admits_keywords_all_keywords_none_and_token_even_when_caller_flags_false() {
        let flying = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "keywords_all": ["flying"],
            "token": false
        });
        assert!(
            lower_object_predicate_ext(&flying, None, None, None, 4, false, false, false).is_err()
        );
        let pred_v5 =
            lower_object_predicate_ext(&flying, None, None, None, 5, false, false, false).unwrap();
        assert_eq!(pred_v5.keywords_all, vec![Keyword::Flying]);
        assert_eq!(pred_v5.token, Some(false));
        assert!(pred_v5.needs_completed_facts());

        let non_flying = json!({
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "keywords_none": ["Flying"],
            "token": true
        });
        assert!(
            lower_object_predicate_ext(&non_flying, None, None, None, 5, false, false, false)
                .is_err()
        );
        let pred_v6 = lower_object_predicate(
            &non_flying,
            &[Zone::Battlefield],
            ControllerRelation::Any,
            false,
            6,
            false,
            false,
        )
        .unwrap();
        assert_eq!(pred_v6.keywords_none, vec![Keyword::Flying]);
        assert_eq!(pred_v6.token, Some(true));
        assert!(pred_v6.needs_completed_facts());
    }

    #[test]
    fn lowers_wave6_keyword_all_and_none_variants() {
        for (raw_kw, expected) in [
            ("flying", Keyword::Flying),
            ("toxic", Keyword::Toxic),
            ("first strike", Keyword::FirstStrike),
            ("defender", Keyword::Defender),
            ("shadow", Keyword::Shadow),
            ("flanking", Keyword::Flanking),
            ("horsemanship", Keyword::Horsemanship),
            ("vigilance", Keyword::Vigilance),
            ("infect", Keyword::Infect),
        ] {
            let raw = json!({
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "keywords_all": [raw_kw]
            });
            let pred =
                lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
            assert_eq!(pred.keywords_all, vec![expected]);
        }
    }

    #[test]
    fn lowers_alternatives_union_and_rejects_invalid_forms() {
        let montgomery = json!({
            "alternatives": [
                {
                    "zones": ["hand"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "excluded_types": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "include_phased_out": false,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null
                },
                {
                    "zones": ["hand"],
                    "types_all": [],
                    "types_any": [],
                    "subtypes_all": ["spacecraft"],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "excluded_types": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "include_phased_out": false,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null
                }
            ]
        });
        assert!(
            lower_object_predicate_ext(&montgomery, None, None, None, 5, false, false, false)
                .is_err()
        );
        let pred =
            lower_object_predicate_ext(&montgomery, None, None, None, 6, false, false, false)
                .unwrap();
        assert_eq!(pred.zones, vec![Zone::Hand]);
        assert_eq!(pred.any_of.len(), 2);
        assert_eq!(pred.any_of[0].types_all, vec![CardType::Creature]);
        assert_eq!(pred.any_of[1].subtypes_all, vec!["spacecraft"]);

        let both = json!({
            "zones": ["hand"],
            "any_of": [{ "types_all": ["creature"] }],
            "alternatives": [{ "zones": ["hand"], "types_all": ["artifact"] }]
        });
        assert!(
            lower_object_predicate_ext(&both, None, None, None, 6, false, false, false).is_err()
        );

        let nested = json!({
            "alternatives": [
                { "alternatives": [{ "zones": ["hand"], "types_all": ["creature"] }] }
            ]
        });
        assert!(
            lower_object_predicate_ext(&nested, None, None, None, 6, false, false, false).is_err()
        );

        let missing_zone = json!({
            "alternatives": [{ "types_all": ["creature"] }]
        });
        assert!(
            lower_object_predicate_ext(&missing_zone, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_permanent_subtype_hand_query_and_rejects_other_kinds() {
        let faerie = json!({
            "kind": "permanent_subtype_hand_query",
            "schema_version": 1,
            "subtype": "Faerie"
        });
        assert!(
            lower_object_predicate_ext(&faerie, None, None, None, 5, false, false, false).is_err()
        );
        let pred =
            lower_object_predicate_ext(&faerie, None, None, None, 6, false, false, false).unwrap();
        assert_eq!(pred.zones, vec![Zone::Hand]);
        assert_eq!(pred.subtypes_any, vec!["faerie"]);
        assert_eq!(
            pred.types_any,
            vec![
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Planeswalker,
                CardType::Battle,
            ]
        );

        let wrong_zone = lower_object_predicate_ext(
            &faerie,
            Some(&[Zone::Battlefield]),
            None,
            None,
            6,
            false,
            false,
            false,
        );
        assert!(wrong_zone.is_err());

        let dynamic_kind = json!({
            "kind": "cast_x_bounded_hand_permanent",
            "limit": "$context.announced_x",
            "schema_version": 1
        });
        assert!(
            lower_object_predicate_ext(&dynamic_kind, None, None, None, 6, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_literal_name_and_rejects_invalid_or_legacy() {
        let raw = json!({
            "zones": ["battlefield"],
            "literal_name": "Sol Ring"
        });
        assert!(lower_object_predicate_ext(&raw, None, None, None, 5, false, false, false).is_err());

        let pred_v6 =
            lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
        assert_eq!(pred_v6.literal_name.as_deref(), Some("Sol Ring"));

        let pred_v7 =
            lower_object_predicate_ext(&raw, None, None, None, 7, false, false, false).unwrap();
        assert_eq!(pred_v7.literal_name.as_deref(), Some("Sol Ring"));

        let null_name = json!({
            "zones": ["battlefield"],
            "literal_name": null
        });
        let pred_null =
            lower_object_predicate_ext(&null_name, None, None, None, 5, false, false, false)
                .unwrap();
        assert_eq!(pred_null.literal_name, None);

        for bad in [
            json!(""),
            json!("   "),
            json!(" Sol Ring"),
            json!("Sol Ring "),
            json!("Sol\nRing"),
            json!(true),
            json!(["Sol Ring"]),
        ] {
            let invalid = json!({
                "zones": ["battlefield"],
                "literal_name": bad
            });
            assert!(
                lower_object_predicate_ext(&invalid, None, None, None, 7, false, false, false)
                    .is_err(),
                "expected invalid literal_name {bad:?} to fail closed"
            );
        }

        let unsupported = json!({
            "zones": ["battlefield"],
            "name_filter": "Sol Ring"
        });
        assert!(
            lower_object_predicate_ext(&unsupported, None, None, None, 7, false, false, false)
                .is_err()
        );
    }

    #[test]
    fn lowers_toughness_equal_pt_and_suspended() {
        let raw_toughness = json!({
            "zones": ["battlefield"],
            "toughness": {"at_least": 4},
            "equal_power_toughness": true
        });
        let pred =
            lower_object_predicate_ext(&raw_toughness, None, None, None, 7, false, false, false)
                .unwrap();
        assert_eq!(pred.toughness, Some(ToughnessBound::AtLeast(4)));
        assert!(pred.equal_power_toughness);
        assert_eq!(pred.power, None);

        let raw_suspended = json!({
            "zones": ["exile"],
            "state_predicate": {"suspended": true}
        });
        let pred_suspended =
            lower_object_predicate_ext(&raw_suspended, None, None, None, 7, false, false, false)
                .unwrap();
        assert_eq!(
            pred_suspended.state_predicate.as_ref().and_then(|s| s.suspended),
            Some(true)
        );

        let raw_numeric = json!({
            "zones": ["battlefield"],
            "numeric_characteristic": {
                "characteristic": "toughness",
                "comparison": "at_most",
                "value": 2
            }
        });
        let pred_numeric =
            lower_object_predicate_ext(&raw_numeric, None, None, None, 7, false, false, false)
                .unwrap();
        assert_eq!(pred_numeric.toughness, Some(ToughnessBound::AtMost(2)));
        assert_eq!(pred_numeric.power, None);
    }

    #[test]
    fn unwraps_controller_relation_query_wrapper() {
        for (rel, expected) in [
            ("any", ControllerRelation::Any),
            ("actor", ControllerRelation::ContextController),
            ("opponents", ControllerRelation::Opponent),
        ] {
            let raw = json!({
                "controller_relation": rel,
                "exclude_source": true,
                "query": {
                    "zones": ["battlefield"],
                    "types_any": ["creature"]
                },
                "target_controller": null
            });
            let pred =
                lower_object_predicate_ext(&raw, None, None, None, 6, false, false, false).unwrap();
            assert_eq!(pred.controller, expected);
            assert!(pred.exclude_source);
            assert_eq!(pred.zones, vec![Zone::Battlefield]);
        }

        let bad_target = json!({
            "controller_relation": "any",
            "exclude_source": false,
            "query": { "zones": ["battlefield"] },
            "target_controller": "opponent"
        });
        assert!(
            lower_object_predicate_ext(&bad_target, None, None, None, 6, false, false, false)
                .is_err()
        );

        let conflicting = json!({
            "controller_relation": "actor",
            "exclude_source": false,
            "query": {
                "zones": ["battlefield"],
                "controller": "opponent"
            },
            "target_controller": null
        });
        assert!(
            lower_object_predicate_ext(&conflicting, None, None, None, 6, false, false, false)
                .is_err()
        );
    }
}
