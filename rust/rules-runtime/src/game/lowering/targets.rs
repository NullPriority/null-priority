//! Lower closed target domains, grouped target roles, and modal branches.

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u32,
};
use super::predicates::parse_card_type;
use crate::game::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetGroupId, TargetRequirement,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::{CardType, Keyword};
use crate::game::state::Zone;

/// One validated modal branch aligned with `lowering::mod.rs`.
#[derive(Clone, Debug)]
pub struct ModeBranch {
    pub mode_id: u16,
    pub targets: Vec<TargetRequirement>,
    pub effects: Vec<Value>,
}

const BASE_OPTIONAL_FIELDS: &[&str] = &[
    "types_any",
    "types_none",
    "controller",
    "controller_relation",
    "owner_relation",
    "mana_value_max",
];

const V6_CHARACTERISTIC_FIELDS: &[&str] = &["subtypes_any", "supertypes_any", "source_exclusion"];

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
        [TargetRequirement::Creature] => true,
        [TargetRequirement::Object { predicate }] => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        _ => false,
    }
}

fn str_list(map: &Map<String, Value>, key: &str) -> Option<Vec<String>> {
    let items = map.get(key)?.as_array()?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(item.as_str()?.to_string());
    }
    Some(out)
}

fn exact_str_list(map: &Map<String, Value>, key: &str, expected: &[&str]) -> bool {
    str_list(map, key).is_some_and(|values| {
        values.len() == expected.len() && values.iter().zip(expected).all(|(a, b)| a == b)
    })
}

fn has_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn is_count_one(map: &Map<String, Value>) -> bool {
    map.get("count").and_then(Value::as_u64) == Some(1)
}

fn is_up_to_one(map: &Map<String, Value>) -> bool {
    map.get("up_to").and_then(Value::as_u64) == Some(1)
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
    // player / opponent_player
    if has_keys(map, &["zones", "categories", "count"])
        && exact_str_list(map, "zones", &["player"])
        && exact_str_list(map, "categories", &["player"])
    {
        return Some(TargetRequirement::Player);
    }
    if version >= 5
        && has_keys(map, &["zones", "categories", "count", "player_relation"])
        && exact_str_list(map, "zones", &["player"])
        && exact_str_list(map, "categories", &["player"])
    {
        match map.get("player_relation").and_then(Value::as_str) {
            Some("any") => return Some(TargetRequirement::Player),
            Some("opponent") if version >= 6 => return Some(TargetRequirement::OpponentPlayer),
            _ => return None,
        }
    }
    // creature
    if has_keys(map, &["zones", "categories", "types_any", "count"])
        && exact_str_list(map, "zones", &["battlefield"])
        && exact_str_list(map, "categories", &["permanent"])
        && exact_str_list(map, "types_any", &["creature"])
    {
        return Some(TargetRequirement::Creature);
    }
    // defender creature (v5+)
    if version >= 5
        && has_keys(
            map,
            &["categories", "count", "keywords_all", "types_all", "zones"],
        )
        && exact_str_list(map, "categories", &["permanent"])
        && exact_str_list(map, "zones", &["battlefield"])
        && exact_str_list(map, "types_all", &["creature"])
        && exact_str_list(map, "keywords_all", &["defender"])
    {
        return Some(TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Defender],
                ..ObjectPredicate::default()
            },
        });
    }
    // stack spell (unrestricted or noncreature in v5+)
    if has_keys(map, &["zones", "categories", "source_exclusion", "count"])
        && exact_str_list(map, "zones", &["stack"])
        && exact_str_list(map, "categories", &["spell"])
        && map.get("source_exclusion").and_then(Value::as_bool) == Some(true)
    {
        return Some(TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        });
    }
    if version >= 5
        && has_keys(
            map,
            &[
                "zones",
                "categories",
                "source_exclusion",
                "count",
                "types_none",
            ],
        )
        && exact_str_list(map, "zones", &["stack"])
        && exact_str_list(map, "categories", &["spell"])
        && map.get("source_exclusion").and_then(Value::as_bool) == Some(true)
        && exact_str_list(map, "types_none", &["creature"])
    {
        return Some(TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                types_none: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
        });
    }
    // equip creature
    if has_keys(
        map,
        &["categories", "controller", "count", "creature", "zones"],
    ) && exact_str_list(map, "categories", &["permanent"])
        && exact_str_list(map, "zones", &["battlefield"])
        && map.get("controller").and_then(Value::as_str) == Some("you")
        && map.get("creature").and_then(Value::as_bool) == Some(true)
    {
        return Some(TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        });
    }
    None
}

fn validate_cardinality(
    map: &Map<String, Value>,
    version: u16,
    allow_up_to: bool,
) -> LoweringResult<TargetCount> {
    let has_count = map.contains_key("count");
    let has_up_to = map.contains_key("up_to");
    if has_count == has_up_to {
        return Err(LoweringError::native(if has_up_to {
            "target schema cannot declare both count and up_to"
        } else {
            "targeted action requires one exact declared occurrence"
        }));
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
    let up_to = exact_u16(&map["up_to"], "target.up_to")?;
    if up_to == 0 {
        return Err(LoweringError::native(
            "target up_to bound must be a positive 16-bit integer",
        ));
    }
    Ok(TargetCount::up_to(up_to))
}

fn is_allowed_object_key(key: &str, version: u16, allow_distinct_controllers: bool) -> bool {
    matches!(key, "categories" | "zones" | "count" | "up_to")
        || BASE_OPTIONAL_FIELDS.contains(&key)
        || (version >= 6 && V6_CHARACTERISTIC_FIELDS.contains(&key))
        || (version >= 6 && allow_distinct_controllers && key == "distinct_controllers")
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
        if matches!(card_type, CardType::Battle)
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
    if !matches!(owner, "any" | "you") {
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
    let zone = match (
        zones
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>()
            .as_slice(),
        categories
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>()
            .as_slice(),
    ) {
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
        Some(value) => {
            let items = value
                .as_array()
                .ok_or_else(|| LoweringError::native("unsupported battlefield target qualifier"))?;
            if items.is_empty() {
                return Err(LoweringError::native(
                    "unsupported battlefield target qualifier",
                ));
            }
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                let s = exact_str(item, "target.subtypes_any[]")?;
                if s.is_empty()
                    || s.trim() != s
                    || s.to_lowercase() != s
                    || out.iter().any(|existing: &String| existing == s)
                {
                    return Err(LoweringError::native(
                        "unsupported battlefield target qualifier",
                    ));
                }
                out.push(s.to_string());
            }
            out.sort();
            out
        }
    };

    let legendary = match map.get("supertypes_any") {
        None => None,
        Some(value) => {
            let items = value
                .as_array()
                .ok_or_else(|| LoweringError::native("unsupported battlefield target qualifier"))?;
            if items.len() != 1 || exact_str(&items[0], "target.supertypes_any[0]").ok() != Some("legendary") {
                return Err(LoweringError::native(
                    "unsupported battlefield target qualifier",
                ));
            }
            Some(true)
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

    let types_any = parse_unique_types(map, "types_any", version)?;
    let types_none = if map.contains_key("types_none") {
        if version < 4
            || zone != Zone::Battlefield
            || !exact_str_list(map, "types_none", &["land"])
        {
            return Err(LoweringError::native(
                "only exact nonland battlefield exclusion is admitted",
            ));
        }
        vec![CardType::Land]
    } else {
        Vec::new()
    };

    let maximum_mana_value = match map.get("mana_value_max") {
        None => None,
        Some(value) => {
            let bounded_type = types_any.as_slice() == [CardType::Creature]
                || (version >= 5
                    && (types_any.as_slice() == [CardType::Creature, CardType::Artifact]
                        || types_any.as_slice() == [CardType::Artifact, CardType::Creature]));
            if version < 4 || owner != "you" || zone != Zone::Graveyard || !bounded_type {
                return Err(LoweringError::native(
                    "printed mana-value ceiling requires a checked own-graveyard creature",
                ));
            }
            Some(exact_u32(value, "target.mana_value_max")?)
        }
    };

    let predicate = ObjectPredicate {
        zones: vec![zone],
        controller,
        types_all: Vec::new(),
        types_any,
        types_none,
        token: None,
        subtypes_any,
        colors_all: Vec::new(),
        keywords_all: Vec::new(),
        legendary,
        power: None,
        mana_value: None,
        counter_absence: None,
        exclude_source,
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;

    let requirement = if owner == "you" {
        if version < 3 || zone != Zone::Graveyard || controller != ControllerRelation::Any {
            return Err(LoweringError::native(
                "relative-owner targets require one own-graveyard slot",
            ));
        }
        TargetRequirement::OwnGraveyard {
            predicate,
            maximum_mana_value,
        }
    } else {
        TargetRequirement::Object { predicate }
    };
    Ok((requirement, count, distinct_controllers))
}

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
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let recipient_types = if is_bite {
        vec![CardType::Creature, CardType::Planeswalker]
    } else {
        vec![CardType::Creature]
    };
    let recipient = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            types_any: recipient_types,
            ..ObjectPredicate::default()
        },
    };
    Some(vec![fighter, recipient])
}

fn lower_target_group_with_id(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    default_id: u16,
) -> LoweringResult<TargetGroup> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("grouped target role must be a mapping"))?;
    let id = match map.get("id") {
        Some(value) => exact_u16(value, "target_group.id").unwrap_or(default_id),
        None => default_id,
    };
    let mut body = map.clone();
    body.remove("id");
    let version = ctx.schema_version;

    if !body.contains_key("distinct_controllers") && !body.contains_key("up_to") {
        if let Some(simple) = match_simple_target(version, &body) {
            let group = TargetGroup {
                id: TargetGroupId(id),
                requirement: simple,
                count: TargetCount::Fixed(1),
                division: None,
                distinct_controllers: false,
            };
            group.validate().map_err(LoweringError::native)?;
            return Ok(group);
        }
    }

    if body.contains_key("up_to")
        && !body.contains_key("distinct_controllers")
        && version >= 6
        && is_up_to_one(&body)
    {
        let mut normalized = body.clone();
        normalized.remove("up_to");
        normalized.insert("count".to_string(), Value::from(1));
        if let Some(simple) = match_simple_target(version, &normalized) {
            let group = TargetGroup {
                id: TargetGroupId(id),
                requirement: simple,
                count: TargetCount::up_to(1),
                division: None,
                distinct_controllers: false,
            };
            group.validate().map_err(LoweringError::native)?;
            return Ok(group);
        }
    }

    let (requirement, count, distinct_controllers) =
        validate_object_domain(version, &body, true, true)?;
    let group = TargetGroup {
        id: TargetGroupId(id),
        requirement,
        count,
        division: None,
        distinct_controllers,
    };
    group.validate().map_err(LoweringError::native)?;
    Ok(group)
}

/// Validate and lower one grouped target role into `TargetGroup`.
pub fn lower_target_group(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<TargetGroup> {
    lower_target_group_with_id(ctx, raw, 0)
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
        if version < 6 {
            return Err(LoweringError::native(
                "grouped native target schema is outside the admitted bite/fight roles",
            ));
        }
        for key in map.keys() {
            if !matches!(key.as_str(), "groups" | "globally_distinct") {
                return Err(LoweringError::native(
                    "unsupported grouped target schema envelope",
                ));
            }
        }
        if let Some(flag) = map.get("globally_distinct") {
            let _ = exact_bool(flag, "target.globally_distinct")?;
        }
        let groups = map["groups"]
            .as_array()
            .ok_or_else(|| LoweringError::native("unsupported grouped target schema envelope"))?;
        if groups.is_empty() {
            return Err(LoweringError::native(
                "unsupported grouped target schema envelope",
            ));
        }
        let mut requirements = Vec::with_capacity(groups.len());
        for (index, group_raw) in groups.iter().enumerate() {
            let group_id = u16::try_from(index).map_err(|_| {
                LoweringError::native("grouped target role requires a valid 16-bit group id")
            })?;
            let group = lower_target_group_with_id(ctx, group_raw, group_id)?;
            requirements.push(group.requirement);
        }
        return Ok(requirements);
    }

    if is_count_one(map) && !map.contains_key("up_to") {
        if let Some(simple) = match_simple_target(version, map) {
            return Ok(vec![simple]);
        }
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

/// Lower a bounded modal schema supporting `min_modes`/`max_modes`/`mode_count >= 1`.
pub fn lower_mode_branches(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<ModeBranch>> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("native mode entry requires one declared mode from a bounded domain")
    })?;
    if ctx.schema_version < 4 || !map.contains_key("mode_count") || !map.contains_key("modes") {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "mode_count" | "modes" | "min_modes" | "max_modes"
        ) {
            return Err(LoweringError::native(
                "native mode entry requires one declared mode from a bounded domain",
            ));
        }
    }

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
    if !(2..=16).contains(&total)
        || min_modes < 1
        || max_modes > total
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
        let mode_map = modes[&key].as_object().ok_or_else(|| {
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
            let target_value = Value::Object(target_map);
            lower_targets(ctx, &target_value)?
        };

        branches.push(ModeBranch {
            mode_id: (ordinal - 1) as u16,
            targets,
            effects: effects.clone(),
        });
    }

    Ok(branches)
}
