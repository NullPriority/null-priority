//! Lower closed target domains, grouped target roles, and modal branches.

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u32,
};
use super::predicates::{lower_power_bound, parse_card_type, parse_keyword};
use crate::game::artifacts::action_targets::{
    TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
    TargetGroupId, TargetRequirement,
};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, SeatRelation,
};
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::state::Zone;

/// One validated modal branch aligned with `lowering::mod.rs`.
#[derive(Clone, Debug)]
pub struct ModeBranch {
    pub mode_id: u16,
    pub targets: Vec<TargetRequirement>,
    pub effects: Vec<Value>,
}

/// Full validated modal schema metadata including repeat-mode support.
#[derive(Clone, Debug)]
pub struct ModeSchema {
    pub mode_count: u16,
    pub min_modes: u16,
    pub max_modes: u16,
    pub allow_repeat_modes: bool,
    pub branches: Vec<ModeBranch>,
}

const CARDINALITY_FIELDS: &[&str] = &["count", "up_to", "min", "max", "count_parameter"];

const ALLOCATION_FIELDS: &[&str] = &["damage_allocation", "counter_allocation", "division"];

const BASE_OPTIONAL_FIELDS: &[&str] = &[
    "types_all",
    "types_any",
    "types_none",
    "keywords_all",
    "controller",
    "controller_relation",
    "owner_relation",
    "mana_value_max",
];

const V6_CHARACTERISTIC_FIELDS: &[&str] = &[
    "subtypes_any",
    "supertypes_any",
    "source_exclusion",
    "characteristic_forms_any",
];

const MAX_MODES_LIMIT: u32 = 16;

/// Return `true` when `targets` binds exactly one battlefield creature slot.
pub fn is_creature_target_list(targets: &[TargetRequirement]) -> bool {
    match targets {
        [TargetRequirement::Creature] => true,
        [TargetRequirement::Object { predicate }]
            if predicate.zones.as_slice() == [Zone::Battlefield] =>
        {
            predicate.types_all.contains(&CardType::Creature)
                || predicate.types_any.as_slice() == [CardType::Creature]
        }
        _ => false,
    }
}

/// Return `true` when `targets` binds exactly one battlefield permanent slot.
pub fn is_permanent_target_list(targets: &[TargetRequirement]) -> bool {
    match targets {
        [TargetRequirement::Creature]
        | [TargetRequirement::Planeswalker]
        | [TargetRequirement::Battle]
        | [TargetRequirement::CreatureOrPlaneswalker] => true,
        [TargetRequirement::Object { predicate }] => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        _ => false,
    }
}

// ---------------------------------------------------------------------------
// Shared JSON, key, list, and predicate helpers
// ---------------------------------------------------------------------------

fn str_list<'a>(map: &'a Map<String, Value>, key: &str) -> Option<Vec<&'a str>> {
    let items = map.get(key)?.as_array()?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(item.as_str()?);
    }
    Some(out)
}

fn exact_str_list(map: &Map<String, Value>, key: &str, expected: &[&str]) -> bool {
    str_list(map, key).is_some_and(|values| values == expected)
}

fn exact_str_list_any_order(map: &Map<String, Value>, key: &str, expected: &[&str]) -> bool {
    str_list(map, key).is_some_and(|values| {
        values.len() == expected.len()
            && expected.iter().all(|needle| values.contains(needle))
            && values
                .iter()
                .enumerate()
                .all(|(idx, value)| !values[..idx].contains(value))
    })
}

fn has_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn has_only_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.keys().all(|key| allowed.contains(&key.as_str()))
}

fn reject_unknown_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    message: &'static str,
) -> LoweringResult<()> {
    if has_only_keys(map, allowed) {
        Ok(())
    } else {
        Err(LoweringError::native(message))
    }
}

fn is_count_one(map: &Map<String, Value>) -> bool {
    map.get("count").and_then(Value::as_u64) == Some(1)
}

fn has_cardinality_field(map: &Map<String, Value>) -> bool {
    CARDINALITY_FIELDS.iter().any(|key| map.contains_key(*key))
}

fn strip_cardinality_to_one(map: &Map<String, Value>) -> Map<String, Value> {
    let mut normalized = map.clone();
    for key in CARDINALITY_FIELDS {
        normalized.remove(*key);
    }
    normalized.insert("count".to_string(), Value::from(1));
    normalized
}

fn battlefield_predicate(
    controller: ControllerRelation,
    types_all: Vec<CardType>,
    types_any: Vec<CardType>,
    keywords_all: Vec<Keyword>,
) -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller,
        types_all,
        types_any,
        keywords_all,
        ..ObjectPredicate::default()
    }
}

fn parse_unique_normalized_strings(
    value: &Value,
    label: &str,
    sort: bool,
    message: &'static str,
) -> LoweringResult<Vec<String>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(message))?;
    if items.is_empty() {
        return Err(LoweringError::native(message));
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, label)?;
        if s.is_empty()
            || s.trim() != s
            || s.to_lowercase() != s
            || out.iter().any(|existing: &String| existing == s)
        {
            return Err(LoweringError::native(message));
        }
        out.push(s.to_string());
    }
    if sort {
        out.sort();
    }
    Ok(out)
}

fn parse_unique_group_labels(value: &Value) -> LoweringResult<Vec<String>> {
    let message = "different_from_groups must be a non-empty list of unique group ids";
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(message))?;
    if items.is_empty() {
        return Err(LoweringError::native(message));
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, "target_group.different_from_groups[]")?;
        if s.is_empty() || s.trim() != s || out.iter().any(|existing: &String| existing == s) {
            return Err(LoweringError::native(message));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

fn parse_controller_relation(value: &str) -> LoweringResult<ControllerRelation> {
    match value {
        "any" => Ok(ControllerRelation::Any),
        "you" => Ok(ControllerRelation::ContextController),
        "opponent" => Ok(ControllerRelation::Opponent),
        _ => Err(LoweringError::native(format!(
            "unsupported target controller relation `{value}`"
        ))),
    }
}

fn parse_unique_types(
    map: &Map<String, Value>,
    key: &str,
    version: u16,
) -> LoweringResult<Vec<CardType>> {
    let Some(value) = map.get(key) else {
        return Ok(Vec::new());
    };
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("target `{key}` must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let name = exact_str(item, key)?;
        let card_type = parse_card_type(name)?;
        if (card_type == CardType::Battle && version < 6)
            || (card_type == CardType::Planeswalker && version < 4)
            || out.contains(&card_type)
        {
            return Err(LoweringError::native(format!(
                "target type `{name}` is outside the admitted domain"
            )));
        }
        out.push(card_type);
    }
    out.sort();
    Ok(out)
}

fn parse_unique_keywords(
    map: &Map<String, Value>,
    key: &str,
    version: u16,
) -> LoweringResult<Vec<Keyword>> {
    let Some(value) = map.get(key) else {
        return Ok(Vec::new());
    };
    if version < 5 {
        return Err(LoweringError::native(
            "keyword target qualifiers require schema version 5+",
        ));
    }
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("target `{key}` must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let name = exact_str(item, key)?;
        let keyword = parse_keyword(name)?;
        if out.contains(&keyword) {
            return Err(LoweringError::native(format!(
                "duplicate target keyword `{name}`"
            )));
        }
        out.push(keyword);
    }
    Ok(out)
}

fn match_player_relation(version: u16, map: &Map<String, Value>) -> Option<TargetRequirement> {
    if !exact_str_list(map, "zones", &["player"])
        || !exact_str_list(map, "categories", &["player"])
    {
        return None;
    }
    if has_keys(map, &["zones", "categories", "count"]) {
        return Some(TargetRequirement::Player);
    }
    if !has_keys(map, &["zones", "categories", "count", "player_relation"]) {
        return None;
    }
    match map.get("player_relation").and_then(Value::as_str) {
        Some("any") if version >= 4 => Some(TargetRequirement::Player),
        Some("opponent") | Some("opponents") | Some("target_opponent") if version >= 6 => {
            Some(TargetRequirement::OpponentPlayer)
        }
        // `each_opponent` uses the opponent-only requirement; group cardinality
        // carries the multi-player selection when present.
        Some("each_opponent") if version >= 6 => Some(TargetRequirement::OpponentPlayer),
        Some("you") if version >= 6 => Some(TargetRequirement::TargetController),
        _ => None,
    }
}

fn match_stack_target(version: u16, map: &Map<String, Value>) -> Option<TargetRequirement> {
    if !exact_str_list(map, "zones", &["stack"]) {
        return None;
    }
    let is_spell_only = exact_str_list(map, "categories", &["spell"]);
    let is_spell_or_ability = exact_str_list_any_order(map, "categories", &["spell", "ability"]);
    if !is_spell_only && !is_spell_or_ability {
        return None;
    }
    if is_spell_or_ability && version < 6 {
        return None;
    }

    let allowed = [
        "zones",
        "categories",
        "source_exclusion",
        "count",
        "types_none",
        "controller_relation",
    ];
    if !has_only_keys(map, &allowed) {
        return None;
    }

    let exclude_self = match map.get("source_exclusion") {
        Some(value) => value.as_bool()?,
        None if is_spell_or_ability || version >= 6 => false,
        None => return None,
    };

    let controller = match map.get("controller_relation") {
        None => ControllerRelation::Any,
        Some(value) => parse_controller_relation(value.as_str()?).ok()?,
    };

    let types_none = if map.contains_key("types_none") {
        if version < 5 || !exact_str_list(map, "types_none", &["creature"]) {
            return None;
        }
        vec![CardType::Creature]
    } else {
        Vec::new()
    };

    let predicate = if controller != ControllerRelation::Any || !types_none.is_empty() {
        Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            controller,
            types_none,
            ..ObjectPredicate::default()
        })
    } else {
        None
    };

    if is_spell_or_ability {
        Some(TargetRequirement::StackSpellOrAbility {
            exclude_self,
            predicate,
        })
    } else if exclude_self || version >= 6 {
        Some(TargetRequirement::StackSpell {
            exclude_self,
            predicate,
        })
    } else {
        None
    }
}

fn match_simple_target(version: u16, map: &Map<String, Value>) -> Option<TargetRequirement> {
    if !is_count_one(map) {
        return None;
    }
    // any_target
    if has_keys(map, &["zones", "categories", "predicate", "count"])
        && exact_str_list(map, "zones", &["player", "battlefield"])
        && exact_str_list(map, "categories", &["player", "permanent"])
        && map.get("predicate").and_then(Value::as_str) == Some("damageable")
    {
        return Some(TargetRequirement::AnyTarget);
    }
    // permanent_or_player (v6+)
    if version >= 6
        && has_keys(map, &["zones", "categories", "count"])
        && exact_str_list(map, "zones", &["player", "battlefield"])
        && exact_str_list(map, "categories", &["player", "permanent"])
    {
        return Some(TargetRequirement::PermanentOrPlayer);
    }
    // player / player_relation (`any`, `opponent`, `you`, `each_opponent`, `target_opponent`)
    if let Some(player) = match_player_relation(version, map) {
        return Some(player);
    }
    // creature / planeswalker / battle / creature_or_planeswalker
    if exact_str_list(map, "zones", &["battlefield"])
        && exact_str_list(map, "categories", &["permanent"])
    {
        if has_keys(map, &["zones", "categories", "types_any", "count"]) {
            if exact_str_list(map, "types_any", &["creature"]) {
                return Some(TargetRequirement::Creature);
            }
            if version >= 4 && exact_str_list(map, "types_any", &["planeswalker"]) {
                return Some(TargetRequirement::Planeswalker);
            }
            if version >= 6 && exact_str_list(map, "types_any", &["battle"]) {
                return Some(TargetRequirement::Battle);
            }
            if version >= 4
                && exact_str_list_any_order(map, "types_any", &["creature", "planeswalker"])
            {
                return Some(TargetRequirement::CreatureOrPlaneswalker);
            }
        }
        if has_keys(map, &["zones", "categories", "types_all", "count"]) {
            if exact_str_list(map, "types_all", &["creature"]) {
                return Some(TargetRequirement::Creature);
            }
            if version >= 4 && exact_str_list(map, "types_all", &["planeswalker"]) {
                return Some(TargetRequirement::Planeswalker);
            }
            if version >= 6 && exact_str_list(map, "types_all", &["battle"]) {
                return Some(TargetRequirement::Battle);
            }
        }
        // defender creature (v5+)
        if version >= 5
            && has_keys(
                map,
                &["categories", "count", "keywords_all", "types_all", "zones"],
            )
            && exact_str_list(map, "types_all", &["creature"])
            && exact_str_list(map, "keywords_all", &["defender"])
        {
            return Some(TargetRequirement::Object {
                predicate: battlefield_predicate(
                    ControllerRelation::Any,
                    vec![CardType::Creature],
                    Vec::new(),
                    vec![Keyword::Defender],
                ),
            });
        }
        // equip creature
        if has_keys(
            map,
            &["categories", "controller", "count", "creature", "zones"],
        ) && map.get("controller").and_then(Value::as_str) == Some("you")
            && map.get("creature").and_then(Value::as_bool) == Some(true)
        {
            return Some(TargetRequirement::Object {
                predicate: battlefield_predicate(
                    ControllerRelation::ContextController,
                    vec![CardType::Creature],
                    Vec::new(),
                    Vec::new(),
                ),
            });
        }
    }
    // stack spell / stack spell or ability
    match_stack_target(version, map)
}

// ---------------------------------------------------------------------------
// Cardinality and division parsing
// ---------------------------------------------------------------------------

fn parse_count_parameter(value: &Value, version: u16) -> LoweringResult<TargetCount> {
    if version < 6 {
        return Err(LoweringError::native(
            "count_parameter target cardinality requires schema version 6+",
        ));
    }
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("target.count_parameter must be a mapping"))?;
    let schema_version = exact_u32(
        map.get("schema_version")
            .ok_or_else(|| LoweringError::native("count_parameter missing schema_version"))?,
        "count_parameter.schema_version",
    )?;
    let parameter = exact_str(
        map.get("parameter")
            .ok_or_else(|| LoweringError::native("count_parameter missing parameter"))?,
        "count_parameter.parameter",
    )?;
    let selection = exact_str(
        map.get("selection")
            .ok_or_else(|| LoweringError::native("count_parameter missing selection"))?,
        "count_parameter.selection",
    )?;

    let count = match schema_version {
        1 => {
            reject_unknown_keys(
                map,
                &["schema_version", "parameter", "selection"],
                "unexpected field in target.count_parameter",
            )?;
            if parameter != "x" {
                return Err(LoweringError::native(
                    "count_parameter schema v1 requires parameter `x`",
                ));
            }
            match selection {
                "exact" => TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient: 1,
                    up_to: false,
                },
                "up_to" => TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient: 1,
                    up_to: true,
                },
                _ => {
                    return Err(LoweringError::native(
                        "count_parameter schema v1 requires `exact` or `up_to` selection",
                    ));
                }
            }
        }
        2 => {
            reject_unknown_keys(
                map,
                &["schema_version", "parameter", "selection"],
                "unexpected field in target.count_parameter",
            )?;
            if parameter != "any_number" || selection != "up_to" {
                return Err(LoweringError::native(
                    "count_parameter schema v2 requires `any_number` with `up_to` selection",
                ));
            }
            TargetCount::AnyNumber { minimum: 0 }
        }
        3 => {
            reject_unknown_keys(
                map,
                &["schema_version", "parameter", "selection"],
                "unexpected field in target.count_parameter",
            )?;
            if parameter != "any_number" || selection != "one_or_more" {
                return Err(LoweringError::native(
                    "count_parameter schema v3 requires `any_number` with `one_or_more` selection",
                ));
            }
            TargetCount::AnyNumber { minimum: 1 }
        }
        4 => {
            reject_unknown_keys(
                map,
                &["schema_version", "parameter", "selection", "coefficient"],
                "unexpected field in target.count_parameter",
            )?;
            let coefficient = exact_u16(
                map.get("coefficient")
                    .ok_or_else(|| LoweringError::native("count_parameter v4 missing coefficient"))?,
                "count_parameter.coefficient",
            )?;
            if parameter != "x" || coefficient < 2 {
                return Err(LoweringError::native(
                    "count_parameter schema v4 requires parameter `x` and coefficient >= 2",
                ));
            }
            match selection {
                "exact" => TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient,
                    up_to: false,
                },
                "up_to" => TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient,
                    up_to: true,
                },
                _ => {
                    return Err(LoweringError::native(
                        "count_parameter schema v4 requires `exact` or `up_to` selection",
                    ));
                }
            }
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported target.count_parameter schema_version",
            ));
        }
    };
    count.validate().map_err(LoweringError::native)?;
    Ok(count)
}

fn validate_cardinality(
    map: &Map<String, Value>,
    version: u16,
    allow_up_to: bool,
) -> LoweringResult<TargetCount> {
    let has_count = map.contains_key("count");
    let has_up_to = map.contains_key("up_to");
    let has_min = map.contains_key("min");
    let has_max = map.contains_key("max");
    let has_range = has_min || has_max;
    let has_param = map.contains_key("count_parameter");

    let forms = u8::from(has_count) + u8::from(has_up_to) + u8::from(has_range) + u8::from(has_param);
    if forms == 0 {
        return Err(LoweringError::native(
            "targeted action requires one exact declared occurrence",
        ));
    }
    if forms > 1 {
        return Err(LoweringError::native(
            "target schema cannot combine multiple cardinality forms",
        ));
    }
    if has_count {
        let count = exact_u16(&map["count"], "target.count")?;
        if count == 0 {
            return Err(LoweringError::native(
                "target count must be a positive 16-bit integer",
            ));
        }
        return Ok(TargetCount::Fixed(count));
    }
    if !allow_up_to || version < 6 {
        return Err(LoweringError::native(
            "optional up_to target cardinality requires schema version 6+",
        ));
    }
    if has_up_to {
        let up_to = exact_u16(&map["up_to"], "target.up_to")?;
        if up_to == 0 {
            return Err(LoweringError::native(
                "target up_to bound must be a positive 16-bit integer",
            ));
        }
        return Ok(TargetCount::up_to(up_to));
    }
    if has_range {
        if !has_min || !has_max {
            return Err(LoweringError::native(
                "ranged target cardinality requires both `min` and `max`",
            ));
        }
        let minimum = exact_u16(&map["min"], "target.min")?;
        let maximum = exact_u16(&map["max"], "target.max")?;
        if minimum == 0 && maximum == 0 {
            return Ok(TargetCount::AnyNumber { minimum: 0 });
        }
        let count = TargetCount::Range { minimum, maximum };
        count.validate().map_err(LoweringError::native)?;
        return Ok(count);
    }
    parse_count_parameter(&map["count_parameter"], version)
}

fn parse_variable_x_allocation(
    map: &Map<String, Value>,
    kind: TargetDivisionKind,
) -> LoweringResult<TargetDivision> {
    let increment = match map.get("increment") {
        None => 0,
        Some(val) => exact_u32(val, "damage_allocation.increment")?,
    };
    if increment > 1 {
        return Err(LoweringError::native(
            "variable damage allocation increment must be 0 or 1",
        ));
    }
    let double_from = match map.get("double_from") {
        None | Some(Value::Null) => None,
        Some(val) => {
            let threshold = exact_u32(val, "damage_allocation.double_from")?;
            if threshold == 0 {
                return Err(LoweringError::native(
                    "a doubled announced-X division needs a positive threshold",
                ));
            }
            Some(threshold)
        }
    };
    if increment != 0 && double_from.is_some() {
        return Err(LoweringError::native(
            "a doubled announced-X division cannot also apply a flat increment",
        ));
    }
    Ok(TargetDivision {
        kind,
        total: TargetDivisionTotal::AnnouncedX {
            increment,
            double_from,
        },
        min_per_target: 1,
    })
}

fn parse_damage_allocation(value: &Value, kind: TargetDivisionKind) -> LoweringResult<TargetDivision> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("target allocation descriptor must be a mapping"))?;
    if let Some(total_val) = map.get("total") {
        let total = exact_u32(total_val, "allocation.total")?;
        if let Some(schema_version) = map.get("schema_version") {
            let sv = exact_u32(schema_version, "allocation.schema_version")?;
            if !matches!(sv, 1 | 2) {
                return Err(LoweringError::native(
                    "unsupported damage_allocation schema_version",
                ));
            }
        }
        reject_unknown_keys(
            map,
            &["schema_version", "total"],
            "unexpected field in fixed target allocation descriptor",
        )?;
        let division = TargetDivision {
            kind,
            total: TargetDivisionTotal::Fixed(total),
            min_per_target: 1,
        };
        if total == 0 {
            return Err(LoweringError::native(
                "a fixed division needs a positive total",
            ));
        }
        return Ok(division);
    }

    // Canonical announced-allocation v2 wire envelope (`{"schema_version": 2, "amount": {"kind": "x", ...}}`).
    if let Some(amount_val) = map.get("amount") {
        reject_unknown_keys(
            map,
            &["schema_version", "amount"],
            "unexpected field in variable target allocation descriptor",
        )?;
        if let Some(schema_version) = map.get("schema_version") {
            if exact_u32(schema_version, "allocation.schema_version")? != 2 {
                return Err(LoweringError::native(
                    "variable damage_allocation envelope requires schema_version 2",
                ));
            }
        }
        let amount = amount_val.as_object().ok_or_else(|| {
            LoweringError::native("variable damage_allocation.amount must be a mapping")
        })?;
        reject_unknown_keys(
            amount,
            &["kind", "increment", "double_from"],
            "unexpected field in variable target allocation amount",
        )?;
        if amount.get("kind").and_then(Value::as_str) != Some("x") {
            return Err(LoweringError::native(
                "variable target allocation amount must be announced X",
            ));
        }
        return parse_variable_x_allocation(amount, kind);
    }

    // Flat variable announced-X division (`{"quantity": null, "increment": ..., "double_from": ...}`).
    reject_unknown_keys(
        map,
        &["quantity", "increment", "double_from", "schema_version"],
        "unexpected field in variable target allocation descriptor",
    )?;
    if let Some(quantity) = map.get("quantity")
        && !quantity.is_null()
    {
        return Err(LoweringError::native(
            "non-X variable damage allocation quantity is not supported",
        ));
    }
    parse_variable_x_allocation(map, kind)
}

fn parse_division_spec(
    map: &Map<String, Value>,
    version: u16,
) -> LoweringResult<Option<TargetDivision>> {
    let present = ALLOCATION_FIELDS
        .iter()
        .filter(|key| map.contains_key(**key))
        .count();
    if present == 0 {
        return Ok(None);
    }
    if version < 6 {
        return Err(LoweringError::native(
            "target allocation descriptors require schema version 6+",
        ));
    }
    if present > 1 {
        return Err(LoweringError::native(
            "target schema cannot declare multiple allocation descriptors",
        ));
    }
    if let Some(val) = map.get("damage_allocation") {
        return Ok(Some(parse_damage_allocation(val, TargetDivisionKind::Damage)?));
    }
    if let Some(val) = map.get("counter_allocation") {
        return Ok(Some(parse_damage_allocation(val, TargetDivisionKind::Counters)?));
    }
    let total = exact_u32(&map["division"], "target.division")?;
    if total == 0 {
        return Err(LoweringError::native(
            "a fixed division needs a positive total",
        ));
    }
    Ok(Some(TargetDivision::fixed_damage(total)))
}

// ---------------------------------------------------------------------------
// Object domain validation
// ---------------------------------------------------------------------------

fn is_allowed_object_key(key: &str, version: u16, allow_distinct_controllers: bool) -> bool {
    CARDINALITY_FIELDS.contains(&key)
        || matches!(key, "categories" | "zones")
        || BASE_OPTIONAL_FIELDS.contains(&key)
        || (version >= 6 && V6_CHARACTERISTIC_FIELDS.contains(&key))
        || (version >= 6 && allow_distinct_controllers && key == "distinct_controllers")
}

fn parse_object_alternatives(
    raw: &Value,
    base: &ObjectPredicate,
    version: u16,
) -> LoweringResult<Vec<ObjectPredicate>> {
    if version < 6 {
        return Err(LoweringError::native(
            "characteristic_forms_any target disjunction requires schema version 6+",
        ));
    }
    if base.zones.as_slice() != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "characteristic_forms_any target disjunction requires a battlefield domain",
        ));
    }
    let items = raw.as_array().ok_or_else(|| {
        LoweringError::native("characteristic_forms_any must be an array of typed forms")
    })?;
    if items.len() < 2 {
        return Err(LoweringError::native(
            "characteristic_forms_any target disjunction requires at least two alternatives",
        ));
    }
    let allowed = [
        "types_all",
        "subtypes_any",
        "supertypes_any",
        "supertypes_none",
        "keywords_all",
        "subtypes_none",
        "numeric_characteristic",
        "black",
    ];
    let mut predicates = Vec::with_capacity(items.len());
    for item in items {
        let form = item.as_object().ok_or_else(|| {
            LoweringError::native("target characteristic form must be a mapping")
        })?;
        reject_unknown_keys(
            form,
            &allowed,
            "unsupported field in target characteristic_forms_any entry",
        )?;
        let mut alt = base.clone();
        alt.token = None;
        if form.contains_key("types_all") {
            let mut merged = alt.types_all;
            for card_type in parse_unique_types(form, "types_all", version)? {
                if !merged.contains(&card_type) {
                    merged.push(card_type);
                }
            }
            merged.sort();
            alt.types_all = merged;
        }
        if let Some(subtypes_val) = form.get("subtypes_any") {
            if subtypes_val.as_array().is_some_and(Vec::is_empty) {
                // empty default
            } else {
                alt.subtypes_any = parse_unique_normalized_strings(
                    subtypes_val,
                    "characteristic_forms_any.subtypes_any[]",
                    true,
                    "unsupported subtype in characteristic_forms_any",
                )?;
            }
        }
        if let Some(subtypes_none_val) = form.get("subtypes_none") {
            if subtypes_none_val.as_array().is_some_and(Vec::is_empty) {
                // empty default
            } else {
                alt.subtypes_none = parse_unique_normalized_strings(
                    subtypes_none_val,
                    "characteristic_forms_any.subtypes_none[]",
                    true,
                    "unsupported excluded subtype in characteristic_forms_any",
                )?;
            }
        }
        if let Some(supers_val) = form.get("supertypes_any") {
            if !supers_val.as_array().is_some_and(Vec::is_empty) {
                let supers = parse_unique_normalized_strings(
                    supers_val,
                    "characteristic_forms_any.supertypes_any[]",
                    true,
                    "unsupported supertype in characteristic_forms_any",
                )?;
                for sup in supers {
                    if sup == "legendary" {
                        alt.legendary = Some(true);
                    } else if !alt.supertypes_all.contains(&sup) {
                        alt.supertypes_all.push(sup);
                    }
                }
                alt.supertypes_all.sort();
            }
        }
        if let Some(supers_none_val) = form.get("supertypes_none") {
            if !supers_none_val.as_array().is_some_and(Vec::is_empty) {
                let supers = parse_unique_normalized_strings(
                    supers_none_val,
                    "characteristic_forms_any.supertypes_none[]",
                    true,
                    "unsupported excluded supertype in characteristic_forms_any",
                )?;
                for sup in supers {
                    if sup == "legendary" {
                        alt.legendary = Some(false);
                    } else if !alt.supertypes_none.contains(&sup) {
                        alt.supertypes_none.push(sup);
                    }
                }
                alt.supertypes_none.sort();
            }
        }
        if form.contains_key("keywords_all") {
            alt.keywords_all = parse_unique_keywords(form, "keywords_all", version)?;
        }
        if let Some(numeric) = form.get("numeric_characteristic")
            && !numeric.is_null()
        {
            alt.power = Some(lower_power_bound(numeric)?);
        }
        if let Some(black_val) = form.get("black")
            && !black_val.is_null()
        {
            if exact_bool(black_val, "characteristic_forms_any.black")? {
                if !alt.colors_all.contains(&ManaColor::Black) {
                    alt.colors_all.push(ManaColor::Black);
                }
            } else if !alt.colors_none.contains(&ManaColor::Black) {
                alt.colors_none.push(ManaColor::Black);
            }
        }
        alt.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if predicates.contains(&alt) {
            return Err(LoweringError::native(
                "characteristic_forms_any alternatives must be unique",
            ));
        }
        predicates.push(alt);
    }
    Ok(predicates)
}

fn validate_object_domain(
    version: u16,
    map: &Map<String, Value>,
    allow_up_to: bool,
    allow_distinct_controllers: bool,
) -> LoweringResult<(TargetRequirement, TargetCount, bool)> {
    let count = validate_cardinality(map, version, allow_up_to)?;
    if !map.contains_key("categories") || !map.contains_key("zones") {
        return Err(LoweringError::native(
            "target schema requires `categories` and `zones`",
        ));
    }
    if map.contains_key("controller") && map.contains_key("controller_relation") {
        return Err(LoweringError::native(
            "target schema cannot declare both `controller` and `controller_relation`",
        ));
    }
    for key in map.keys() {
        if !is_allowed_object_key(key, version, allow_distinct_controllers) {
            return Err(LoweringError::native(format!(
                "unsupported target schema field `{key}`"
            )));
        }
    }

    let owner = match map.get("owner_relation") {
        None => "any",
        Some(value) => exact_str(value, "target.owner_relation")?,
    };
    if !matches!(owner, "any" | "you") && !(version >= 6 && owner == "opponent") {
        return Err(LoweringError::native(format!(
            "unsupported target owner_relation `{owner}`"
        )));
    }

    let relation_raw = match map
        .get("controller_relation")
        .or_else(|| map.get("controller"))
    {
        None => "any",
        Some(value) => exact_str(value, "target.controller")?,
    };
    let controller = parse_controller_relation(relation_raw)?;

    let zones = str_list(map, "zones")
        .ok_or_else(|| LoweringError::native("target zones must be a string array"))?;
    let categories = str_list(map, "categories")
        .ok_or_else(|| LoweringError::native("target categories must be a string array"))?;
    let zone = match (zones.as_slice(), categories.as_slice()) {
        (["battlefield"], ["permanent"]) => Zone::Battlefield,
        (["graveyard"], ["card"]) => Zone::Graveyard,
        (["exile"], ["card"]) => Zone::Exile,
        _ => {
            return Err(LoweringError::native(
                "target domain is outside the admitted independent object groups",
            ));
        }
    };

    if zone != Zone::Battlefield && controller != ControllerRelation::Any {
        return Err(LoweringError::native(
            "no controller relation in this target zone",
        ));
    }

    let distinct_controllers = match map.get("distinct_controllers") {
        None => false,
        Some(value) => {
            let flag = exact_bool(value, "target.distinct_controllers")?;
            if zone != Zone::Battlefield {
                return Err(LoweringError::native(
                    "distinct_controllers requires a boolean flag on a battlefield permanent domain",
                ));
            }
            flag
        }
    };

    let has_v6_fields = V6_CHARACTERISTIC_FIELDS
        .iter()
        .any(|key| map.contains_key(*key));
    if has_v6_fields && zone != Zone::Battlefield {
        return Err(LoweringError::native(
            "unsupported battlefield target qualifier",
        ));
    }

    let subtypes_any = match map.get("subtypes_any") {
        None => Vec::new(),
        Some(value) => parse_unique_normalized_strings(
            value,
            "target.subtypes_any[]",
            true,
            "unsupported battlefield target qualifier",
        )?,
    };

    let mut supertypes_all = Vec::new();
    let legendary = match map.get("supertypes_any") {
        None => None,
        Some(value) => {
            let items = parse_unique_normalized_strings(
                value,
                "target.supertypes_any[]",
                true,
                "unsupported battlefield target qualifier",
            )?;
            let mut has_legendary = false;
            for sup in items {
                if sup == "legendary" {
                    has_legendary = true;
                } else if version >= 6 {
                    supertypes_all.push(sup);
                } else {
                    return Err(LoweringError::native(
                        "unsupported battlefield target qualifier",
                    ));
                }
            }
            has_legendary.then_some(true)
        }
    };

    let exclude_source = match map.get("source_exclusion") {
        None => false,
        Some(value) => {
            if exact_bool(value, "target.source_exclusion")? {
                true
            } else {
                return Err(LoweringError::native(
                    "unsupported battlefield target qualifier",
                ));
            }
        }
    };

    let types_all = parse_unique_types(map, "types_all", version)?;
    let types_any = parse_unique_types(map, "types_any", version)?;
    let keywords_all = parse_unique_keywords(map, "keywords_all", version)?;
    if !keywords_all.is_empty() && zone != Zone::Battlefield {
        return Err(LoweringError::native(
            "keyword target qualifiers require a battlefield domain",
        ));
    }

    let types_none = if map.contains_key("types_none") {
        if version < 4 || zone != Zone::Battlefield {
            return Err(LoweringError::native(
                "only exact nonland battlefield exclusion is admitted",
            ));
        }
        if version < 6 && !exact_str_list(map, "types_none", &["land"]) {
            return Err(LoweringError::native(
                "only exact nonland battlefield exclusion is admitted",
            ));
        }
        parse_unique_types(map, "types_none", version)?
    } else {
        Vec::new()
    };

    let maximum_mana_value = match map.get("mana_value_max") {
        None => None,
        Some(value) => {
            let bound = exact_u32(value, "target.mana_value_max")?;
            let bounded_type = types_any.as_slice() == [CardType::Creature]
                || (version >= 5
                    && (types_any.as_slice() == [CardType::Creature, CardType::Artifact]
                        || types_any.as_slice() == [CardType::Artifact, CardType::Creature]));
            let v6_allowed = version >= 6
                && matches!(zone, Zone::Battlefield | Zone::Graveyard);
            if !v6_allowed
                && (version < 4 || owner != "you" || zone != Zone::Graveyard || !bounded_type)
            {
                return Err(LoweringError::native(
                    "printed mana-value ceiling requires a checked own-graveyard creature",
                ));
            }
            Some(bound)
        }
    };

    let owner_filter = if version >= 6 && owner == "opponent" {
        Some(SeatRelation::Opponent)
    } else {
        None
    };

    let predicate = ObjectPredicate {
        zones: vec![zone],
        controller,
        owner: owner_filter,
        types_all,
        types_any,
        types_none,
        token: None,
        subtypes_any,
        supertypes_all,
        colors_all: Vec::new(),
        keywords_all,
        legendary,
        power: None,
        mana_value: (zone == Zone::Battlefield)
            .then_some(maximum_mana_value.map(ManaValueFilter::AtMost))
            .flatten(),
        counter_absence: None,
        exclude_source,
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;

    let requirement = if let Some(forms) = map.get("characteristic_forms_any") {
        let predicates = parse_object_alternatives(forms, &predicate, version)?;
        TargetRequirement::ObjectAlternatives { predicates }
    } else if owner == "you" {
        if version < 3 || zone != Zone::Graveyard || controller != ControllerRelation::Any {
            return Err(LoweringError::native(
                "relative-owner targets require one own-graveyard slot",
            ));
        }
        TargetRequirement::OwnGraveyard {
            predicate,
            maximum_mana_value,
        }
    } else if version >= 6
        && zone == Zone::Graveyard
        && (owner == "opponent" || maximum_mana_value.is_some())
    {
        TargetRequirement::AnyGraveyard {
            predicate,
            maximum_mana_value,
        }
    } else if version >= 6 && zone == Zone::Exile && owner == "opponent" {
        TargetRequirement::Exile { predicate }
    } else {
        TargetRequirement::Object { predicate }
    };
    Ok((requirement, count, distinct_controllers))
}

// ---------------------------------------------------------------------------
// Grouped roles and public lowering entrypoints
// ---------------------------------------------------------------------------

fn is_role(value: &Value, expected_id: &str, controller: &str, types_any: &[&str]) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    has_keys(
        map,
        &[
            "id",
            "count",
            "categories",
            "zones",
            "controller_relation",
            "types_any",
        ],
    ) && map.get("id").and_then(Value::as_str) == Some(expected_id)
        && is_count_one(map)
        && exact_str_list(map, "categories", &["permanent"])
        && exact_str_list(map, "zones", &["battlefield"])
        && map.get("controller_relation").and_then(Value::as_str) == Some(controller)
        && exact_str_list(map, "types_any", types_any)
}

fn match_grouped_creature_damage_roles(
    version: u16,
    map: &Map<String, Value>,
) -> Option<Vec<TargetRequirement>> {
    if version < 4 {
        return None;
    }
    let groups = map.get("groups")?.as_array()?;
    if groups.len() != 2 {
        return None;
    }
    let is_bite = has_keys(map, &["groups"])
        && is_role(&groups[0], "fighter", "you", &["creature"])
        && is_role(
            &groups[1],
            "recipient",
            "opponent",
            &["creature", "planeswalker"],
        );
    let is_trample = has_keys(map, &["groups"])
        && is_role(&groups[0], "fighter", "you", &["creature"])
        && is_role(&groups[1], "recipient", "opponent", &["creature"]);
    let is_fight = has_keys(map, &["groups", "globally_distinct"])
        && map.get("globally_distinct").and_then(Value::as_bool) == Some(true)
        && is_role(&groups[0], "fighter", "you", &["creature"])
        && is_role(&groups[1], "opponent", "opponent", &["creature"]);
    if !is_bite && !is_trample && !is_fight {
        return None;
    }
    let fighter = TargetRequirement::Object {
        predicate: battlefield_predicate(
            ControllerRelation::ContextController,
            Vec::new(),
            vec![CardType::Creature],
            Vec::new(),
        ),
    };
    let recipient_types = if is_bite {
        vec![CardType::Creature, CardType::Planeswalker]
    } else {
        vec![CardType::Creature]
    };
    let recipient = TargetRequirement::Object {
        predicate: battlefield_predicate(
            ControllerRelation::Opponent,
            Vec::new(),
            recipient_types,
            Vec::new(),
        ),
    };
    Some(vec![fighter, recipient])
}

fn resolve_group_id(
    map: &Map<String, Value>,
    default_id: u16,
) -> (TargetGroupId, Option<String>) {
    match map.get("id") {
        Some(Value::String(label)) if !label.is_empty() => {
            (TargetGroupId(default_id), Some(label.clone()))
        }
        Some(value) => match exact_u16(value, "target_group.id") {
            Ok(id) => (TargetGroupId(id), Some(id.to_string())),
            Err(_) => (TargetGroupId(default_id), None),
        },
        None => (TargetGroupId(default_id), None),
    }
}

fn lower_target_group_internal(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    default_id: u16,
    prior_ids: &[(String, TargetGroupId)],
    envelope_globally_distinct: bool,
    envelope_division: Option<TargetDivision>,
) -> LoweringResult<(TargetGroup, Option<String>)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("grouped target role must be a mapping"))?;
    let version = ctx.schema_version;
    let (id, raw_label) = resolve_group_id(map, default_id);

    let mut body = map.clone();
    body.remove("id");

    // Resolve `different_from_groups` references against earlier group labels.
    let different_from_groups = match body.remove("different_from_groups") {
        None => Vec::new(),
        Some(value) => {
            if version < 6 {
                return Err(LoweringError::native(
                    "different_from_groups requires schema version 6+",
                ));
            }
            let labels = parse_unique_group_labels(&value)?;
            let mut resolved = Vec::with_capacity(labels.len());
            for label in labels {
                if raw_label.as_deref() == Some(label.as_str()) {
                    return Err(LoweringError::native(
                        "a target group cannot require distinctness from itself",
                    ));
                }
                let target_id = prior_ids
                    .iter()
                    .find(|(known, _)| known == &label)
                    .map(|(_, gid)| *gid)
                    .ok_or_else(|| {
                        LoweringError::native(format!(
                            "unknown group id `{label}` in different_from_groups"
                        ))
                    })?;
                resolved.push(target_id);
            }
            resolved
        }
    };

    let group_globally_distinct = match body.remove("globally_distinct") {
        None => false,
        Some(value) => {
            if version < 6 {
                return Err(LoweringError::native(
                    "globally_distinct requires schema version 6+",
                ));
            }
            exact_bool(&value, "target_group.globally_distinct")?
        }
    };
    let globally_distinct = envelope_globally_distinct || group_globally_distinct;

    // Optional `retain_controller` marker paired with `distinct_controllers`.
    if let Some(value) = body.remove("retain_controller") {
        if version < 6 {
            return Err(LoweringError::native(
                "retain_controller requires schema version 6+",
            ));
        }
        let _ = exact_bool(&value, "target_group.retain_controller")?;
    }

    let group_division = parse_division_spec(&body, version)?;
    for key in ALLOCATION_FIELDS {
        body.remove(*key);
    }
    if group_division.is_some() && envelope_division.is_some() {
        return Err(LoweringError::native(
            "target group cannot declare allocation alongside envelope allocation",
        ));
    }
    let division_spec = group_division.or(envelope_division);

    // Try simple target schemas (including player_relation, any_target,
    // permanent_or_player, planeswalker, battle, stack spell/ability) across
    // any validated cardinality (`count`, `up_to`, `min`/`max`, `count_parameter`).
    let has_distinct = body.contains_key("distinct_controllers");
    if !has_distinct {
        if let Ok(count) = validate_cardinality(&body, version, true) {
            let normalized = strip_cardinality_to_one(&body);
            if let Some(simple) = match_simple_target(version, &normalized) {
                let group = TargetGroup {
                    id,
                    requirement: simple,
                    count,
                    division: None,
                    division_spec,
                    distinct_controllers: false,
                    globally_distinct,
                    different_from_groups,
                };
                group.validate().map_err(LoweringError::native)?;
                return Ok((group, raw_label));
            }
        }
    }

    let (requirement, count, distinct_controllers) =
        validate_object_domain(version, &body, true, true)?;
    let group = TargetGroup {
        id,
        requirement,
        count,
        division: None,
        division_spec,
        distinct_controllers,
        globally_distinct,
        different_from_groups,
    };
    group.validate().map_err(LoweringError::native)?;
    Ok((group, raw_label))
}

/// Validate and lower one grouped target role into `TargetGroup`.
pub fn lower_target_group(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<TargetGroup> {
    let (group, _) = lower_target_group_internal(ctx, raw, 0, &[], false, None)?;
    Ok(group)
}

/// Lower a grouped or single-role target schema into full `Vec<TargetGroup>` descriptors
/// preserving cardinality, division specs, `distinct_controllers`, `globally_distinct`,
/// and `different_from_groups`.
pub fn lower_target_groups(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    let version = ctx.schema_version;

    if !map.contains_key("groups") {
        let group = lower_target_group(ctx, schema)?;
        return Ok(vec![group]);
    }
    if version < 6 {
        return Err(LoweringError::native(
            "grouped native target schema is outside the admitted bite/fight roles",
        ));
    }
    reject_unknown_keys(
        map,
        &[
            "groups",
            "globally_distinct",
            "damage_allocation",
            "counter_allocation",
            "division",
        ],
        "unsupported grouped target schema envelope",
    )?;
    let globally_distinct = match map.get("globally_distinct") {
        None => false,
        Some(flag) => exact_bool(flag, "target.globally_distinct")?,
    };
    let envelope_division = parse_division_spec(map, version)?;
    let groups_raw = map["groups"]
        .as_array()
        .ok_or_else(|| LoweringError::native("unsupported grouped target schema envelope"))?;
    if groups_raw.is_empty() {
        return Err(LoweringError::native(
            "unsupported grouped target schema envelope",
        ));
    }
    if envelope_division.is_some() && groups_raw.len() != 1 {
        return Err(LoweringError::native(
            "envelope damage/counter allocation requires exactly one target group",
        ));
    }

    let mut groups = Vec::with_capacity(groups_raw.len());
    let mut prior_ids: Vec<(String, TargetGroupId)> = Vec::with_capacity(groups_raw.len());
    for (index, group_raw) in groups_raw.iter().enumerate() {
        let default_id = u16::try_from(index).map_err(|_| {
            LoweringError::native("grouped target role requires a valid 16-bit group id")
        })?;
        let (group, raw_label) = lower_target_group_internal(
            ctx,
            group_raw,
            default_id,
            &prior_ids,
            globally_distinct,
            envelope_division.clone(),
        )?;
        if let Some(label) = raw_label {
            if prior_ids.iter().any(|(known, _)| known == &label) {
                return Err(LoweringError::native(format!(
                    "duplicate target group id `{label}`"
                )));
            }
            prior_ids.push((label, group.id));
        }
        groups.push(group);
    }
    Ok(groups)
}

/// Lower a target schema (simple, object domain, or grouped roles) into `Vec<TargetRequirement>`.
pub fn lower_targets(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetRequirement>> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    let version = ctx.schema_version;

    if map.contains_key("groups") && version >= 4 {
        if let Some(roles) = match_grouped_creature_damage_roles(version, map) {
            return Ok(roles);
        }
        let groups = lower_target_groups(ctx, schema)?;
        return Ok(groups.into_iter().map(|group| group.requirement).collect());
    }

    if is_count_one(map)
        && !map.contains_key("up_to")
        && !map.contains_key("min")
        && !map.contains_key("max")
        && !map.contains_key("count_parameter")
    {
        if let Some(simple) = match_simple_target(version, map) {
            return Ok(vec![simple]);
        }
    }

    // V6+ single-schema multi-target / up_to / range / count_parameter / allocation.
    if version >= 6
        && (has_cardinality_field(map) || ALLOCATION_FIELDS.iter().any(|k| map.contains_key(*k)))
    {
        if map.contains_key("distinct_controllers") {
            let (_, _, distinct) = validate_object_domain(version, map, true, true)?;
            if distinct {
                return Err(LoweringError::native(
                    "distinct_controllers requires grouped target lowering",
                ));
            }
        }
        let group = lower_target_group(ctx, schema)?;
        return Ok(vec![group.requirement]);
    }

    let (requirement, count, distinct_controllers) =
        validate_object_domain(version, map, version >= 6, false)?;
    if distinct_controllers {
        return Err(LoweringError::native(
            "distinct_controllers requires grouped target lowering",
        ));
    }
    if count == TargetCount::Fixed(1) || (version >= 6 && count == TargetCount::up_to(1)) {
        return Ok(vec![requirement]);
    }
    Err(LoweringError::native(
        "multi-target schema requires grouped target lowering",
    ))
}

// ---------------------------------------------------------------------------
// Modal schema lowering
// ---------------------------------------------------------------------------

fn lower_mode_entry(
    ctx: &LoweringContext<'_>,
    ordinal: u32,
    mode_value: &Value,
) -> LoweringResult<ModeBranch> {
    let mode_map = mode_value.as_object().ok_or_else(|| {
        LoweringError::native("mode result is outside the exact ordered authoring shape")
    })?;
    let effects = mode_map
        .get("effects")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("mode result is outside the exact ordered authoring shape")
        })?;
    let mechanics = mode_map
        .get("mechanics")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("mode result is outside the exact ordered authoring shape")
        })?;
    if effects.is_empty()
        || mechanics.is_empty()
        || mechanics
            .iter()
            .any(|entry| entry.as_str().is_none_or(str::is_empty))
    {
        return Err(LoweringError::native(
            "mode result is outside the exact ordered authoring shape",
        ));
    }

    let mut target_map = Map::new();
    for (field, value) in mode_map {
        if field != "effects" && field != "mechanics" {
            target_map.insert(field.clone(), value.clone());
        }
    }
    let target_is_empty_groups = ctx.schema_version >= 5
        && target_map.len() == 1
        && target_map
            .get("groups")
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty);
    let targets = if target_map.is_empty() || target_is_empty_groups {
        Vec::new()
    } else {
        lower_targets(ctx, &Value::Object(target_map))?
    };

    Ok(ModeBranch {
        mode_id: (ordinal - 1) as u16,
        targets,
        effects: effects.clone(),
    })
}

/// Lower a bounded modal schema supporting `min_modes`/`max_modes`/`mode_count >= 1`
/// and optional `allow_repeat_modes` (schema v6+).
pub fn lower_mode_schema(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<ModeSchema> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("native mode entry requires one declared mode from a bounded domain")
    })?;
    if ctx.schema_version < 4 || !map.contains_key("mode_count") || !map.contains_key("modes") {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }
    reject_unknown_keys(
        map,
        &[
            "mode_count",
            "modes",
            "min_modes",
            "max_modes",
            "allow_repeat_modes",
        ],
        "native mode entry requires one declared mode from a bounded domain",
    )?;

    let allow_repeat_modes = match map.get("allow_repeat_modes") {
        None => false,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "allow_repeat_modes requires schema version 6+",
                ));
            }
            exact_bool(value, "modes.allow_repeat_modes")?
        }
    };

    let count = exact_u32(&map["mode_count"], "modes.mode_count")?;
    let min_modes = match map.get("min_modes") {
        Some(value) => exact_u32(value, "modes.min_modes")?,
        None => count,
    };
    let max_modes = match map.get("max_modes") {
        Some(value) => exact_u32(value, "modes.max_modes")?,
        None => count,
    };

    let modes = map["modes"]
        .as_object()
        .ok_or_else(|| LoweringError::native("native mode entry requires a modes mapping"))?;
    let total = modes.len() as u32;
    let upper_limit = if allow_repeat_modes {
        MAX_MODES_LIMIT
    } else {
        total
    };
    if !(2..=MAX_MODES_LIMIT).contains(&total)
        || min_modes < 1
        || max_modes > upper_limit
        || min_modes > max_modes
        || count < min_modes
        || count > max_modes
        || (count != 1 && ctx.schema_version < 6)
    {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }

    for ordinal in 1..=total {
        let key = format!("mode_{ordinal}");
        if !modes.contains_key(&key) {
            return Err(LoweringError::native(
                "native mode declaration lost its exact source order",
            ));
        }
    }

    let mut branches = Vec::with_capacity(modes.len());
    for ordinal in 1..=total {
        let key = format!("mode_{ordinal}");
        branches.push(lower_mode_entry(ctx, ordinal, &modes[&key])?);
    }

    Ok(ModeSchema {
        mode_count: count as u16,
        min_modes: min_modes as u16,
        max_modes: max_modes as u16,
        allow_repeat_modes,
        branches,
    })
}

/// Lower a bounded modal schema into ordered `ModeBranch` entries.
pub fn lower_mode_branches(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<ModeBranch>> {
    Ok(lower_mode_schema(ctx, schema)?.branches)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_ctx() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "00000000-0000-4000-8000-000000000001".into(),
            name: "Test Card".into(),
            layout: "normal".into(),
            type_line: "Sorcery".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "00000000-0000-4000-8000-000000000001".into(),
            ..CardProgram::default()
        };
        (record, program)
    }

    fn with_ctx<T>(version: u16, f: impl FnOnce(&LoweringContext<'_>) -> T) -> T {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, version);
        f(&ctx)
    }

    #[test]
    fn lowers_all_player_relations_and_hand_inspection_schema() {
        with_ctx(6, |ctx| {
            let cases = [
                ("any", TargetRequirement::Player),
                ("opponent", TargetRequirement::OpponentPlayer),
                ("opponents", TargetRequirement::OpponentPlayer),
                ("target_opponent", TargetRequirement::OpponentPlayer),
                ("each_opponent", TargetRequirement::OpponentPlayer),
                ("you", TargetRequirement::TargetController),
            ];
            for (relation, expected) in cases {
                let schema = json!({
                    "zones": ["player"],
                    "categories": ["player"],
                    "player_relation": relation,
                    "count": 1,
                });
                let lowered = lower_targets(ctx, &schema).expect("player relation should lower");
                assert_eq!(lowered, vec![expected]);
            }
        });
    }

    #[test]
    fn lowers_announced_damage_allocation_v1_and_v2() {
        with_ctx(6, |ctx| {
            let v1 = json!({
                "groups": [{
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "predicate": "damageable",
                    "min": 1,
                    "max": 2
                }],
                "damage_allocation": {
                    "schema_version": 1,
                    "total": 3
                }
            });
            let groups = lower_target_groups(ctx, &v1).expect("allocation v1");
            assert_eq!(groups.len(), 1);
            assert_eq!(groups[0].requirement, TargetRequirement::AnyTarget);
            assert_eq!(
                groups[0].count,
                TargetCount::Range {
                    minimum: 1,
                    maximum: 2,
                }
            );
            assert_eq!(
                groups[0].division_spec,
                Some(TargetDivision::fixed_damage(3))
            );

            let v2 = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 0,
                    "max": 0
                }],
                "damage_allocation": {
                    "quantity": null,
                    "increment": 0,
                    "double_from": 6
                }
            });
            let groups = lower_target_groups(ctx, &v2).expect("allocation v2");
            assert_eq!(groups[0].count, TargetCount::AnyNumber { minimum: 0 });
            assert_eq!(
                groups[0].division_spec,
                Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::AnnouncedX {
                        increment: 0,
                        double_from: Some(6),
                    },
                    min_per_target: 1,
                })
            );

            let v2_envelope = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 0,
                    "max": 0
                }],
                "damage_allocation": {
                    "schema_version": 2,
                    "amount": {
                        "kind": "x",
                        "increment": 1,
                        "double_from": null
                    }
                }
            });
            let env_groups = lower_target_groups(ctx, &v2_envelope).expect("allocation v2 envelope");
            assert_eq!(
                env_groups[0].division_spec,
                Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::AnnouncedX {
                        increment: 1,
                        double_from: None,
                    },
                    min_per_target: 1,
                })
            );

            let bad_qty = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 2
                }],
                "damage_allocation": {
                    "quantity": { "kind": "unsupported" },
                    "increment": 0,
                    "double_from": null
                }
            });
            assert!(lower_target_groups(ctx, &bad_qty).is_err());
        });
    }

    #[test]
    fn lowers_fixed_target_role_damage_with_distinct_group_ids() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "groups": [
                    {
                        "id": "damage_role_0",
                        "zones": ["player", "battlefield"],
                        "categories": ["player", "permanent"],
                        "predicate": "damageable",
                        "count": 1
                    },
                    {
                        "id": "damage_role_1",
                        "zones": ["player", "battlefield"],
                        "categories": ["player", "permanent"],
                        "predicate": "damageable",
                        "min": 0,
                        "max": 1,
                        "different_from_groups": ["damage_role_0"]
                    }
                ]
            });
            let groups = lower_target_groups(ctx, &schema).expect("fixed role damage");
            assert_eq!(groups.len(), 2);
            assert_eq!(groups[0].id, TargetGroupId(0));
            assert_eq!(groups[1].id, TargetGroupId(1));
            assert_eq!(groups[1].different_from_groups, vec![TargetGroupId(0)]);
            assert_eq!(
                groups[1].count,
                TargetCount::Range {
                    minimum: 0,
                    maximum: 1,
                }
            );
        });
    }

    #[test]
    fn lowers_multi_target_up_to_count_parameter_and_spell_roles() {
        with_ctx(6, |ctx| {
            let up_to_two = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "you",
                "up_to": 2
            });
            assert_eq!(
                lower_targets(ctx, &up_to_two).expect("shared target set"),
                vec![TargetRequirement::Object {
                    predicate: battlefield_predicate(
                        ControllerRelation::ContextController,
                        Vec::new(),
                        vec![CardType::Creature],
                        Vec::new(),
                    ),
                }]
            );
            let group = lower_target_group(ctx, &up_to_two).expect("up_to group");
            assert_eq!(group.count, TargetCount::up_to(2));

            let x_targets = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "count_parameter": {
                    "schema_version": 1,
                    "parameter": "x",
                    "selection": "up_to"
                }
            });
            let x_group = lower_target_group(ctx, &x_targets).expect("count_parameter x");
            assert_eq!(
                x_group.count,
                TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient: 1,
                    up_to: true,
                }
            );

            let stack_any = json!({
                "zones": ["stack"],
                "categories": ["spell", "ability"],
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &stack_any).expect("spell or ability"),
                vec![TargetRequirement::StackSpellOrAbility {
                    exclude_self: true,
                    predicate: None,
                }]
            );

            let planeswalker = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["planeswalker"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &planeswalker).expect("planeswalker"),
                vec![TargetRequirement::Planeswalker]
            );
            assert!(is_permanent_target_list(&[TargetRequirement::Battle]));
        });
    }

    #[test]
    fn lowers_repeat_modes_and_rejects_exceeding_total_without_flag() {
        with_ctx(6, |ctx| {
            let mode_body = json!({
                "effects": [{"op": "draw", "count": 1}],
                "mechanics": ["cr-121-drawing"]
            });
            let repeat_schema = json!({
                "mode_count": 3,
                "min_modes": 3,
                "max_modes": 3,
                "allow_repeat_modes": true,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            let lowered = lower_mode_schema(ctx, &repeat_schema).expect("repeat modes");
            assert!(lowered.allow_repeat_modes);
            assert_eq!(lowered.mode_count, 3);
            assert_eq!(lowered.branches.len(), 2);

            let invalid_no_repeat = json!({
                "mode_count": 3,
                "min_modes": 1,
                "max_modes": 3,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            assert!(lower_mode_schema(ctx, &invalid_no_repeat).is_err());
        });
    }

    #[test]
    fn lowers_object_alternatives_any_graveyard_exile_and_v4_player_any() {
        with_ctx(4, |ctx| {
            let player_any = json!({
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "any",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &player_any).expect("v4 player_relation any"),
                vec![TargetRequirement::Player]
            );
        });

        with_ctx(6, |ctx| {
            let alternatives = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "characteristic_forms_any": [
                    { "types_all": ["artifact"] },
                    { "types_all": ["enchantment"], "subtypes_none": ["aura"] }
                ],
                "count": 1
            });
            let lowered = lower_targets(ctx, &alternatives).expect("object alternatives");
            assert!(matches!(
                lowered.as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }] if predicates.len() == 2
            ));

            let any_gy_opp = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "mana_value_max": 3,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &any_gy_opp).expect("any graveyard opponent").as_slice(),
                [TargetRequirement::AnyGraveyard { maximum_mana_value: Some(3), .. }]
            ));

            let exile_opp = json!({
                "zones": ["exile"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &exile_opp).expect("exile opponent").as_slice(),
                [TargetRequirement::Exile { .. }]
            ));

            let mixed_case_groups = json!({
                "groups": [
                    {
                        "id": "roleA",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1
                    },
                    {
                        "id": "roleB",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1,
                        "different_from_groups": ["roleA"]
                    }
                ]
            });
            let groups = lower_target_groups(ctx, &mixed_case_groups).expect("mixed-case ids");
            assert_eq!(groups[1].different_from_groups, vec![TargetGroupId(0)]);
        });
    }

    #[test]
    fn lowers_stack_spell_controller_relation_and_rejects_invalid_or_combat_state() {
        with_ctx(6, |ctx| {
            let opp_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opponent",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp_spell).expect("opponent stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        ..ObjectPredicate::default()
                    }),
                }]
            );

            let opp_noncreature_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opponent",
                "source_exclusion": true,
                "types_none": ["creature"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp_noncreature_spell)
                    .expect("opponent noncreature stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        types_none: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }),
                }]
            );

            let any_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "any",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &any_spell).expect("any stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: None,
                }]
            );

            let invalid_relation = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "teammate",
                "source_exclusion": true,
                "count": 1
            });
            assert!(lower_targets(ctx, &invalid_relation).is_err());

            let combat_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "attacking",
                "count": 1
            });
            assert!(lower_targets(ctx, &combat_state).is_err());
        });
    }
}
