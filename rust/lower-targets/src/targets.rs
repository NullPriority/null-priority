//! Lower closed target domains, grouped target roles, and modal branches.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod multiplicity;

pub mod predicates;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u32,
    exact_keys as has_keys, has_only_keys, reject_unknown_keys,
};
use np_lower_queries::predicates::{
    lower_power_bound, lower_toughness_bound, normalize_counter_name, parse_card_type, parse_color,
    parse_keyword,
};
use np_card_program::artifacts::action_targets::{
    ActivationOpponentComparison, SharedPermanentTypeLink, SharedPermanentTypeScope,
    StackAbilityKind, TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal,
    TargetGroup, TargetGroupId, TargetRequirement,
};
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ControllerSeatBinding, CounterMinimumFilter,
    DamageHistoryFilter, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate,
    ObjectStatePredicate, SeatRelation, StackItemFilter, TargetPredicateFilter,
};
use np_card_program::artifacts::cost::{CastModeLimitSpec};
use np_card_program::artifacts::{CardType, Keyword, ManaColor};
use np_game_types::object::Zone;

/// One validated modal branch aligned with `lowering::mod.rs`.
#[derive(Clone, Debug)]
pub struct ModeBranch {
    pub mode_id: u16,
    pub targets: Vec<TargetRequirement>,
    pub target_groups: Vec<TargetGroup>,
    pub effects: Vec<Value>,
}

/// Full validated modal schema metadata including repeat-mode support.
#[derive(Clone, Debug)]
pub struct ModeSchema {
    pub mode_count: u16,
    pub min_modes: u16,
    pub max_modes: u16,
    pub allow_repeat_modes: bool,
    pub distinct_trigger_modes_this_turn: bool,
    pub cast_mode_limit: Option<CastModeLimitSpec>,
    pub branches: Vec<ModeBranch>,
}

const CARDINALITY_FIELDS: &[&str] = &["count", "up_to", "min", "max", "count_parameter"];

const ALLOCATION_FIELDS: &[&str] = &[
    "damage_allocation",
    "counter_allocation",
    "target_counter_allocation",
    "division",
];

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
    "subtypes_none",
    "supertypes_any",
    "supertypes_none",
    "source_exclusion",
    "another",
    "exclude_source_incarnation",
    "characteristic_forms_any",
    "colors_any",
    "colors_none",
    "colorless",
    "color_count_min",
    "keywords_none",
    "numeric_characteristic",
    "toughness",
    "equal_power_toughness",
    "mana_value",
    "mana_value_min",
    "token",
    "commander",
    "combat_state",
    "damage_history",
    "state_predicate",
    "support_source_context",
    "predicate",
    "same_owner",
    "owner_seat",
    "controller_seat",
    "attacking",
    "face_down",
];

const KNOWN_TARGET_STATE_PREDICATE_FIELDS: &[&str] = &[
    "tapped",
    "entered_this_turn",
    "has_any_counter",
    "minimum_total_counter_count",
    "equipped",
    "enchanted",
    "face_down",
    "suspended",
    "counter_name",
    "minimum_counter_count",
    "counter_minimum",
];

// Optional Python `PermanentStatePredicateSpec` fields that carry no constraint when `null`.
const NULL_ONLY_TARGET_STATE_PREDICATE_FIELDS: &[&str] = &[
    "attacking_or_blocking",
    "blocking",
    "goaded",
    "modified",
    "monstrous",
    "counter_absence",
];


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

pub fn battlefield_predicate(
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
        return Ok(Vec::new());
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

fn parse_same_player_groups(value: &Value) -> LoweringResult<Vec<(String, String)>> {
    let message = "same_player_groups must be a non-empty list of unique [left, right] group id pairs";
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(message))?;
    if items.is_empty() {
        return Err(LoweringError::native(message));
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let pair = item
            .as_array()
            .ok_or_else(|| LoweringError::native(message))?;
        if pair.len() != 2 {
            return Err(LoweringError::native(message));
        }
        let left = exact_str(&pair[0], "target.same_player_groups[][0]")?;
        let right = exact_str(&pair[1], "target.same_player_groups[][1]")?;
        if left.is_empty()
            || left.trim() != left
            || right.is_empty()
            || right.trim() != right
            || left == right
        {
            return Err(LoweringError::native(message));
        }
        let key = (left.to_string(), right.to_string());
        if out.contains(&key) {
            return Err(LoweringError::native(message));
        }
        out.push(key);
    }
    Ok(out)
}

fn parse_controller_relation(value: &str, _version: u16) -> LoweringResult<ControllerRelation> {
    match value {
        "any" => Ok(ControllerRelation::Any),
        "you" => Ok(ControllerRelation::ContextController),
        "opponent" | "opposing_controller" => Ok(ControllerRelation::Opponent),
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

fn parse_unique_colors(
    map: &Map<String, Value>,
    key: &str,
    version: u16,
) -> LoweringResult<Vec<ManaColor>> {
    let Some(value) = map.get(key) else {
        return Ok(Vec::new());
    };
    if version < 6 {
        return Err(LoweringError::native(
            "color target qualifiers require schema version 6+",
        ));
    }
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("target `{key}` must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let code = exact_str(item, key)?;
        let color = parse_color(code)?;
        if out.contains(&color) {
            return Err(LoweringError::native(format!(
                "duplicate target color `{code}`"
            )));
        }
        out.push(color);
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
    if !exact_str_list(map, "categories", &["player"]) {
        return None;
    }
    if !map.contains_key("zones") {
        if version < 6 || !has_keys(map, &["categories", "count", "relation"]) {
            return None;
        }
        return match map.get("relation").and_then(Value::as_str) {
            Some("any") => Some(TargetRequirement::Player),
            Some("opponent") | Some("opponents") | Some("target_opponent")
            | Some("each_opponent") => Some(TargetRequirement::OpponentPlayer),
            // `TargetRequirement::TargetController` accepts any live seat in
            // `actions/targets.rs`, not only `context.actor`, so `"you"` fails closed.
            _ => None,
        };
    }
    if !exact_str_list(map, "zones", &["player"]) {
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
        // `TargetRequirement::TargetController` accepts any live seat in
        // `actions/targets.rs`, not only `context.actor`, so `"you"` fails closed.
        _ => None,
    }
}

fn match_stack_target(version: u16, map: &Map<String, Value>) -> Option<TargetRequirement> {
    if !exact_str_list(map, "zones", &["stack"]) {
        return None;
    }
    if version >= 6 && serde_json::json!({
        "categories":["spell","ability"],"count":1,"zones":["stack"],"source_exclusion":true,
        "predicate":"stack_item_targets_only_one_permanent_or_player"
    }).as_object() == Some(map) {
        return Some(TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::SinglePermanentOrPlayerSubject),
                ..ObjectPredicate::default()
            }),
        });
    }
    if version >= 6 && serde_json::json!({
        "categories":["spell"], "count":1, "zones":["stack"],
        "source_exclusion":true, "predicate":"spell_from_outside_hand",
    }).as_object() == Some(map) {
        return Some(TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::NotCastFromOwnersHand)),
                ..ObjectPredicate::default()
            }),
        });
    }
    if version >= 6 && serde_json::json!({
        "categories":["spell"], "count":1, "zones":["stack"],
        "source_exclusion":true, "controller":"opponent",
    }).as_object() == Some(map) {
        return Some(TargetRequirement::opponent_stack_spell());
    }
    // A source-qualified ability and a spell-or-ability union use distinct
    // predicate carriers. Only the former inspects the source's live or last facts.
    if version >= 6 {
        if serde_json::json!({
            "categories":["ability"], "count":1, "predicate":"noncreature_ability_source",
            "source_exclusion":true, "zones":["stack"]
        }).as_object() == Some(map) {
            return Some(TargetRequirement::StackAbility {
                kind: StackAbilityKind::Any,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_none: vec![CardType::Creature],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                }),
            });
        }
        if serde_json::json!({
            "categories":["spell","ability"], "count":1,
            "predicate":"ability_or_noncreature_spell","source_exclusion":true, "zones":["stack"]
        }).as_object() == Some(map) {
            return Some(TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_none: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            });
        }
    }
    let is_spell_only = exact_str_list(map, "categories", &["spell"]);
    let is_spell_or_ability = exact_str_list_any_order(map, "categories", &["spell", "ability"]);
    let is_ability_only = exact_str_list(map, "categories", &["ability"]);
    if !is_spell_only && !is_spell_or_ability && !is_ability_only {
        return None;
    }
    if (is_spell_or_ability || is_ability_only) && version < 6 {
        return None;
    }

    if is_ability_only {
        let allowed_ability = [
            "zones",
            "categories",
            "source_exclusion",
            "count",
            "controller_relation",
            "predicate",
            "source_predicate",
        ];
        if !has_only_keys(map, &allowed_ability) {
            return None;
        }
        let exclude_source = match map.get("source_exclusion") {
            Some(value) => value.as_bool()?,
            None => false,
        };
        let controller = match map.get("controller_relation") {
            None => ControllerRelation::Any,
            Some(value) => parse_controller_relation(value.as_str()?, version).ok()?,
        };
        let mut kind = StackAbilityKind::Any;
        let mut types_any: Vec<CardType> = Vec::new();
        let mut colorless: Option<bool> = None;

        if let Some(pred_value) = map.get("predicate") {
            match pred_value.as_str()? {
                "activated_ability" => {
                    kind = StackAbilityKind::Activated;
                }
                "triggered_ability" => {
                    kind = StackAbilityKind::Triggered;
                }
                "activated_or_triggered_ability" => {
                    kind = StackAbilityKind::Any;
                }
                "activated_artifact_source" => {
                    kind = StackAbilityKind::Activated;
                    types_any = vec![CardType::Artifact];
                }
                "artifact_ability_source" => {
                    types_any = vec![CardType::Artifact];
                }
                "colorless_ability_source" => {
                    colorless = Some(true);
                }
                "artifact_or_enchantment_ability_source" => {
                    types_any = vec![CardType::Artifact, CardType::Enchantment];
                }
                "enchantment_ability_source" => {
                    types_any = vec![CardType::Enchantment];
                }
                "activated_artifact_creature_enchantment_land_source" => {
                    kind = StackAbilityKind::Activated;
                    types_any = vec![
                        CardType::Land,
                        CardType::Creature,
                        CardType::Artifact,
                        CardType::Enchantment,
                    ];
                }
                _ => return None,
            }
        }
        if let Some(src_pred_value) = map.get("source_predicate") {
            match src_pred_value.as_str()? {
                "colorless_ability_source" => {
                    if colorless == Some(false) {
                        return None;
                    }
                    colorless = Some(true);
                }
                "artifact_or_enchantment_ability_source" => {
                    if !types_any.is_empty()
                        && types_any != vec![CardType::Artifact, CardType::Enchantment]
                    {
                        return None;
                    }
                    types_any = vec![CardType::Artifact, CardType::Enchantment];
                }
                _ => return None,
            }
        }

        let has_source_predicate = controller != ControllerRelation::Any
            || exclude_source
            || !types_any.is_empty()
            || colorless.is_some();

        let source_predicate = if has_source_predicate {
            let pred = ObjectPredicate {
                zones: vec![Zone::Stack],
                controller,
                types_any,
                colorless,
                exclude_source,
                ..ObjectPredicate::default()
            };
            pred.validate().ok()?;
            Some(pred)
        } else {
            None
        };

        return Some(TargetRequirement::StackAbility {
            kind,
            source_predicate,
        });
    }

    let allowed_common = [
        "zones",
        "categories",
        "source_exclusion",
        "count",
        "types_none",
        "controller_relation",
    ];
    let allowed_spell = [
        "zones",
        "categories",
        "source_exclusion",
        "count",
        "types_all",
        "types_any",
        "types_none",
        "controller_relation",
        "mana_value",
        "mana_value_max",
        "mana_value_min",
        "colors_any",
        "colors_none",
        "colorless",
        "color_count_min",
        "subtypes_any",
        "subtypes_none",
        "characteristic_forms_any",
        "predicate",
    ];
    if is_spell_or_ability {
        if !has_only_keys(map, &allowed_common) {
            return None;
        }
    } else if !has_only_keys(map, &allowed_spell) {
        return None;
    }

    let exclude_self = match map.get("source_exclusion") {
        Some(value) => value.as_bool()?,
        None if is_spell_or_ability || version >= 6 => false,
        None => return None,
    };

    let controller = match map.get("controller_relation") {
        None => ControllerRelation::Any,
        Some(value) => parse_controller_relation(value.as_str()?, version).ok()?,
    };

    let has_spell_filters = map.contains_key("types_all")
        || map.contains_key("types_any")
        || map.contains_key("mana_value")
        || map.contains_key("mana_value_max")
        || map.contains_key("mana_value_min")
        || map.contains_key("colors_any")
        || map.contains_key("colors_none")
        || map.contains_key("colorless")
        || map.contains_key("color_count_min")
        || map.contains_key("subtypes_any")
        || map.contains_key("subtypes_none")
        || map.contains_key("characteristic_forms_any")
        || map.contains_key("predicate");
    if has_spell_filters && (!is_spell_only || version < 6) {
        return None;
    }

    let mut types_all = if is_spell_only && version >= 6 {
        parse_unique_types(map, "types_all", version).ok()?
    } else {
        Vec::new()
    };
    let types_any = if is_spell_only && version >= 6 {
        parse_unique_types(map, "types_any", version).ok()?
    } else {
        Vec::new()
    };
    let types_none = if map.contains_key("types_none") {
        if version < 5 {
            return None;
        }
        if version < 6 || is_spell_or_ability {
            if !exact_str_list(map, "types_none", &["creature"]) {
                return None;
            }
            vec![CardType::Creature]
        } else {
            parse_unique_types(map, "types_none", version).ok()?
        }
    } else {
        Vec::new()
    };
    let mv_count = usize::from(map.contains_key("mana_value"))
        + usize::from(map.contains_key("mana_value_max"))
        + usize::from(map.contains_key("mana_value_min"));
    if mv_count > 1 {
        return None;
    }
    let mana_value = if let Some(value) = map.get("mana_value") {
        Some(ManaValueFilter::Equal(
            exact_u32(value, "target.mana_value").ok()?,
        ))
    } else if let Some(value) = map.get("mana_value_max") {
        Some(ManaValueFilter::AtMost(
            exact_u32(value, "target.mana_value_max").ok()?,
        ))
    } else if let Some(value) = map.get("mana_value_min") {
        Some(ManaValueFilter::AtLeast(
            exact_u32(value, "target.mana_value_min").ok()?,
        ))
    } else {
        None
    };
    let mut colors_all = Vec::new();
    let colors_any = if is_spell_only && version >= 6 {
        parse_unique_colors(map, "colors_any", version).ok()?
    } else {
        Vec::new()
    };
    let mut colors_none = if is_spell_only && version >= 6 {
        parse_unique_colors(map, "colors_none", version).ok()?
    } else {
        Vec::new()
    };
    let colorless = match map.get("colorless") {
        None => None,
        Some(value) => Some(exact_bool(value, "target.colorless").ok()?),
    };
    let minimum_color_count = match map.get("color_count_min") {
        None => None,
        Some(value) => {
            let min = exact_u16(value, "target.color_count_min").ok()?;
            if !(1..=5).contains(&min) {
                return None;
            }
            Some(min as u8)
        }
    };
    if let Some(pred_value) = map.get("predicate") {
        match pred_value.as_str()? {
            "nonblue_spell" => {
                if !colors_none.contains(&ManaColor::Blue) {
                    colors_none.push(ManaColor::Blue);
                    colors_none.sort();
                }
            }
            "blue_instant_spell" => {
                if !types_all.contains(&CardType::Instant) {
                    types_all.push(CardType::Instant);
                    types_all.sort();
                }
                if !colors_all.contains(&ManaColor::Blue) {
                    colors_all.push(ManaColor::Blue);
                    colors_all.sort();
                }
            }
            _ => return None,
        }
    }
    let subtypes_any = match map.get("subtypes_any") {
        None => Vec::new(),
        Some(value) => parse_unique_normalized_strings(
            value,
            "target.subtypes_any[]",
            true,
            "unsupported battlefield target qualifier",
        )
        .ok()?,
    };
    let subtypes_none = match map.get("subtypes_none") {
        None => Vec::new(),
        Some(value) => parse_unique_normalized_strings(
            value,
            "target.subtypes_none[]",
            true,
            "unsupported battlefield target qualifier",
        )
        .ok()?,
    };
    let has_characteristic_forms = map.contains_key("characteristic_forms_any");

    let has_predicate = controller != ControllerRelation::Any
        || !types_all.is_empty()
        || !types_any.is_empty()
        || !types_none.is_empty()
        || mana_value.is_some()
        || !colors_all.is_empty()
        || !colors_any.is_empty()
        || !colors_none.is_empty()
        || colorless.is_some()
        || minimum_color_count.is_some()
        || !subtypes_any.is_empty()
        || !subtypes_none.is_empty()
        || has_characteristic_forms;

    let predicate = if has_predicate {
        let mut pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            controller,
            types_all,
            types_any,
            types_none,
            subtypes_any,
            subtypes_none,
            colors_all,
            colors_any,
            colors_none,
            colorless,
            minimum_color_count,
            mana_value,
            ..ObjectPredicate::default()
        };
        if let Some(forms) = map.get("characteristic_forms_any") {
            let alternatives = parse_object_alternatives(forms, &pred, version).ok()?;
            pred.any_of = alternatives;
        }
        pred.validate().ok()?;
        Some(pred)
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
    if map.contains_key("color_count_equal") || map.contains_key("aura_attachment") {
        return None;
    }
    if map.contains_key("graveyard_from_battlefield_this_turn") {
        return None;
    }
    // In this legacy schema the graveyard belongs to the actor. The artifact
    // has no battlefield controller while in that zone.
    if version >= 6 && serde_json::json!({
        "categories":["artifact"],"controller_relation":"you","count":1,
        "owner_relation":"you","source_exclusion":false,"zones":["graveyard"]
    }).as_object() == Some(map) {
        return Some(TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Artifact],
                target_predicate: Some(TargetPredicateFilter::PhysicalGraveyardArtifact),
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        });
    }
    if version >= 6 {
        use serde_json::json;
        if json!({"categories":["card"],"count":1,"face_down":false,"zones":["exile"]})
            .as_object() == Some(map)
        {
            return Some(TargetRequirement::face_up_exiled_card());
        }
        if map.contains_key("player_history") {
            let kind = map.get("player_history")?.get("kind")?.as_str()?;
            if json!({"categories":["player"],"count":1,"player_history":{"kind":kind},
                      "player_relation":"any","zones":["player"]}).as_object() != Some(map) {
                return None;
            }
            return match kind {
                "lost_life_this_turn" => Some(TargetRequirement::PlayerLostLifeThisTurn),
                "damaged_by_source_this_turn" => Some(TargetRequirement::PlayerDamagedBySourceThisTurn),
                _ => None,
            };
        }
        if json!({
            "categories":["spell","permanent"],"count":1,
            "source_exclusion":true,"types_none":["land"],"zones":["stack","battlefield"]
        }).as_object() == Some(map) {
            return Some(TargetRequirement::spell_or_nonland_permanent());
        }
        if json!({
            "categories":["spell","permanent"],"controller":"opponent","count":1,
            "source_exclusion":true,"types_none":["land"],"zones":["stack","battlefield"]
        }).as_object() == Some(map) {
            return Some(TargetRequirement::opponent_spell_or_nonland_permanent());
        }
        if json!({"categories":["player"],"controller_relation":"active_player",
                  "count":1,"player_relation":"opponent","zones":["player"]}).as_object() == Some(map) {
            return Some(TargetRequirement::ActiveOpponent);
        }
        if json!({"attacking":true,"card_types":["creature"],"controller":"self",
                  "exclude_source":true,"kind":"object","max_targets":1,"min_targets":1,
                  "zone":"battlefield"}).as_object() == Some(map) {
            return Some(TargetRequirement::Object { predicate: ObjectPredicate {
                zones:vec![Zone::Battlefield], types_any:vec![CardType::Creature],
                controller:ControllerRelation::ContextController,
                combat_state:Some(CombatStateFilter::Attacking), exclude_source:true,
                ..Default::default()
            }});
        }
    }
    if map.contains_key("announced_mana_value_limit") {
        return None;
    }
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
    // player_or_planeswalker (v6+)
    if version >= 6
        && exact_str_list_any_order(map, "zones", &["player", "battlefield"])
        && exact_str_list_any_order(map, "categories", &["player", "permanent"])
        && map.get("predicate").and_then(Value::as_str) == Some("player_or_planeswalker")
    {
        if has_keys(map, &["zones", "categories", "predicate", "count"]) {
            return Some(TargetRequirement::PlayerOrPlaneswalker);
        }
        if has_keys(
            map,
            &[
                "zones",
                "categories",
                "predicate",
                "count",
                "player_relation",
            ],
        ) {
            return match map.get("player_relation").and_then(Value::as_str) {
                Some("any") => Some(TargetRequirement::PlayerOrPlaneswalker),
                Some("opponent") => Some(TargetRequirement::OpponentPlayerOrPlaneswalker),
                _ => None,
            };
        }
    }
    // permanent_or_player (v6+)
    if version >= 6
        && has_keys(map, &["zones", "categories", "count"])
        && exact_str_list(map, "zones", &["player", "battlefield"])
        && exact_str_list(map, "categories", &["player", "permanent"])
    {
        return Some(TargetRequirement::PermanentOrPlayer);
    }
    // player / player_relation (`any`, `opponent`, `each_opponent`, `target_opponent`)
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
                map.get("coefficient").ok_or_else(|| {
                    LoweringError::native("count_parameter v4 missing coefficient")
                })?,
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

    let forms =
        u8::from(has_count) + u8::from(has_up_to) + u8::from(has_range) + u8::from(has_param);
    if forms == 0 {
        return Err(LoweringError::native(
            "targeted action requires one exact declared occurrence",
        ));
    }
    let redundant_up_to = forms == 2 && has_count && has_up_to && allow_up_to && version >= 6;
    if forms > 1 && !redundant_up_to {
        return Err(LoweringError::native(
            "target schema cannot combine multiple cardinality forms",
        ));
    }
    if redundant_up_to {
        let count = exact_u16(&map["count"], "target.count")?;
        let up_to = exact_u16(&map["up_to"], "target.up_to")?;
        if up_to == 0 || count != up_to {
            return Err(LoweringError::native(
                "target schema cannot combine multiple cardinality forms",
            ));
        }
        return Ok(TargetCount::up_to(up_to));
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

fn parse_damage_allocation(
    value: &Value,
    kind: TargetDivisionKind,
) -> LoweringResult<TargetDivision> {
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
        return Ok(Some(parse_damage_allocation(
            val,
            TargetDivisionKind::Damage,
        )?));
    }
    if let Some(val) = map
        .get("counter_allocation")
        .or_else(|| map.get("target_counter_allocation"))
    {
        return Ok(Some(parse_damage_allocation(
            val,
            TargetDivisionKind::Counters,
        )?));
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
        || (version >= 4 && key == "supertypes_none")
        || (version >= 6 && V6_CHARACTERISTIC_FIELDS.contains(&key))
        || (version >= 6 && matches!(key, "creature" | "artifact" | "owner"))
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
    if !matches!(
        base.zones.as_slice(),
        [Zone::Battlefield] | [Zone::Graveyard] | [Zone::Stack]
    ) {
        return Err(LoweringError::native(
            "characteristic_forms_any target disjunction requires a battlefield, graveyard, or stack domain",
        ));
    }
    let items = raw.as_array().ok_or_else(|| {
        LoweringError::native("characteristic_forms_any must be an array of typed forms")
    })?;
    if items.len() < 2 || items.len() > MAX_ANY_OF_BRANCHES {
        return Err(LoweringError::native(
            "characteristic_forms_any target disjunction requires between two and MAX_ANY_OF_BRANCHES alternatives",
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
        let form = item
            .as_object()
            .ok_or_else(|| LoweringError::native("target characteristic form must be a mapping"))?;
        reject_unknown_keys(
            form,
            &allowed,
            "unsupported field in target characteristic_forms_any entry",
        )?;
        let mut alt = base.clone();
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
                if supers.len() > 1 {
                    return Err(LoweringError::native(
                        "multi-value supertypes_any disjunction is not yet representable",
                    ));
                }
                for sup in supers {
                    if sup == "legendary" {
                        alt.legendary = Some(true);
                    } else if matches!(sup.as_str(), "basic" | "snow" | "world") {
                        if !alt.supertypes_all.contains(&sup) {
                            alt.supertypes_all.push(sup);
                        }
                    } else {
                        return Err(LoweringError::native(
                            "unsupported supertype in characteristic_forms_any",
                        ));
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
                    } else if matches!(sup.as_str(), "basic" | "snow" | "world") {
                        if !alt.supertypes_none.contains(&sup) {
                            alt.supertypes_none.push(sup);
                        }
                    } else {
                        return Err(LoweringError::native(
                            "unsupported excluded supertype in characteristic_forms_any",
                        ));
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
            if numeric.get("characteristic").and_then(Value::as_str) == Some("toughness") {
                alt.toughness = Some(lower_toughness_bound(numeric)?);
            } else {
                alt.power = Some(lower_power_bound(numeric)?);
            }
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

fn parse_combat_state(
    value: &Value,
    version: u16,
    zone: Zone,
) -> LoweringResult<Option<CombatStateFilter>> {
    if value.is_null() {
        return Ok(None);
    }
    if version < 6 {
        return Err(LoweringError::native(
            "combat_state target filter requires schema version 6+",
        ));
    }
    if zone != Zone::Battlefield {
        return Err(LoweringError::native(
            "combat_state target filter requires an exact battlefield zone scope",
        ));
    }
    let name = exact_str(value, "target.combat_state")?;
    let filter = match name {
        "attacking" => CombatStateFilter::Attacking,
        "blocking" => CombatStateFilter::Blocking,
        "attacking_or_blocking" => CombatStateFilter::AttackingOrBlocking,
        "nonattacking" => CombatStateFilter::Nonattacking,
        "attacking_alone" => CombatStateFilter::AttackingAlone,
        "unblocked_attacking" => CombatStateFilter::UnblockedAttacking,
        "blocked_attacking" => CombatStateFilter::BlockedAttacking,
        "blocking_source" => CombatStateFilter::BlockingSource,
        "blocked_by_source" => CombatStateFilter::BlockedBySource,
        "blocking_or_blocked_by_source" => CombatStateFilter::BlockingOrBlockedBySource,
        "attacking_actor" => CombatStateFilter::AttackingActor,
        "attacking_actor_or_planeswalker" => CombatStateFilter::AttackingActorOrPlaneswalker,
        "blocking_or_tapped" => CombatStateFilter::BlockingOrTapped,
        "attacking_or_tapped" => CombatStateFilter::AttackingOrTapped,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported target combat_state `{name}`"
            )));
        }
    };
    Ok(Some(filter))
}

fn parse_damage_history(
    value: &Value,
    version: u16,
    zone: Zone,
) -> LoweringResult<Option<DamageHistoryFilter>> {
    if value.is_null() {
        return Ok(None);
    }
    if version < 6 {
        return Err(LoweringError::native(
            "damage_history target filter requires schema version 6+",
        ));
    }
    if zone != Zone::Battlefield {
        return Err(LoweringError::native(
            "damage_history target filter requires an exact battlefield zone scope",
        ));
    }
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("target.damage_history must be a mapping"))?;
    if map.len() != 1 || !map.contains_key("kind") {
        return Err(LoweringError::native(
            "target.damage_history must contain only the `kind` key",
        ));
    }
    let kind = exact_str(&map["kind"], "target.damage_history.kind")?;
    let filter = match kind {
        "was_dealt_damage" => DamageHistoryFilter::WasDealtDamage,
        "dealt_damage_to_actor" => DamageHistoryFilter::DealtDamageToActor,
        "dealt_damage" => DamageHistoryFilter::DealtDamage,
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported target damage_history.kind `{kind}`"
            )));
        }
    };
    Ok(Some(filter))
}

fn parse_counter_minimum_obj(value: &Value) -> LoweringResult<CounterMinimumFilter> {
    let map = value.as_object().ok_or_else(|| {
        LoweringError::native("state_predicate.counter_minimum must be a mapping")
    })?;
    reject_unknown_keys(
        map,
        &["counter_name", "minimum"],
        "unexpected field in state_predicate.counter_minimum",
    )?;
    let raw_name = map
        .get("counter_name")
        .ok_or_else(|| LoweringError::native("counter_minimum missing counter_name"))?;
    let raw_min = map
        .get("minimum")
        .ok_or_else(|| LoweringError::native("counter_minimum missing minimum"))?;
    let counter_name =
        normalize_counter_name(exact_str(raw_name, "counter_minimum.counter_name")?)?;
    let minimum = exact_u32(raw_min, "counter_minimum.minimum")?;
    let filter = CounterMinimumFilter {
        counter_name,
        minimum,
    };
    filter
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(filter)
}

fn parse_target_state_predicate(
    value: &Value,
    version: u16,
    zone: Zone,
) -> LoweringResult<(
    Option<bool>,
    Option<ObjectStatePredicate>,
    Option<CombatStateFilter>,
)> {
    if value.is_null() {
        return Ok((None, None, None));
    }
    if version < 6 {
        return Err(LoweringError::native(
            "state_predicate target filter requires schema version 6+",
        ));
    }
    let state = value.as_object().ok_or_else(|| {
        LoweringError::native("state_predicate must be a mapping of closed state flags")
    })?;
    let exile_suspended_only = zone == Zone::Exile && state.len() == 1 && state.contains_key("suspended");
    if zone != Zone::Battlefield && !exile_suspended_only {
        return Err(LoweringError::native(
            "state_predicate target filter requires an exact battlefield zone scope",
        ));
    }
    if state.is_empty() {
        return Err(LoweringError::native(
            "state_predicate must specify at least one condition",
        ));
    }
    if state.get("kind").and_then(Value::as_str) == Some("counter_minimum") {
        reject_unknown_keys(
            state,
            &["kind", "counter_name", "minimum"],
            "unexpected field in state_predicate.counter_minimum",
        )?;
        let raw_name = state
            .get("counter_name")
            .ok_or_else(|| LoweringError::native("counter_minimum missing counter_name"))?;
        let raw_min = state
            .get("minimum")
            .ok_or_else(|| LoweringError::native("counter_minimum missing minimum"))?;
        let counter_name =
            normalize_counter_name(exact_str(raw_name, "counter_minimum.counter_name")?)?;
        let minimum = exact_u32(raw_min, "counter_minimum.minimum")?;
        let filter = CounterMinimumFilter {
            counter_name,
            minimum,
        };
        filter
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        let pred = ObjectStatePredicate {
            counter_minimum: Some(filter),
            ..ObjectStatePredicate::default()
        };
        pred.validate(&[zone])
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok((None, Some(pred), None));
    }
    for (key, field_value) in state {
        if key == "attacking" || KNOWN_TARGET_STATE_PREDICATE_FIELDS.contains(&key.as_str()) {
            continue;
        }
        if NULL_ONLY_TARGET_STATE_PREDICATE_FIELDS.contains(&key.as_str()) && field_value.is_null()
        {
            continue;
        }
        return Err(LoweringError::native(format!(
            "unsupported target state_predicate field `{key}`"
        )));
    }

    let parse_opt_bool = |key: &str| -> LoweringResult<Option<bool>> {
        match state.get(key) {
            None | Some(Value::Null) => Ok(None),
            Some(v) => Ok(Some(exact_bool(v, key)?)),
        }
    };

    let state_combat_state = match parse_opt_bool("attacking")? {
        None => None,
        Some(true) => Some(CombatStateFilter::Attacking),
        Some(false) => Some(CombatStateFilter::Nonattacking),
    };

    let tapped = parse_opt_bool("tapped")?;
    let equipped = parse_opt_bool("equipped")?;
    let enchanted = parse_opt_bool("enchanted")?;
    let face_down = parse_opt_bool("face_down")?;
    let suspended = parse_opt_bool("suspended")?;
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
                "unsupported target state_predicate field `minimum_total_counter_count`",
            ));
        }
        if has_any_counter == Some(false) {
            return Err(LoweringError::native(
                "contradictory has_any_counter and minimum_total_counter_count",
            ));
        }
        has_any_counter = Some(true);
    }

    let raw_counter_min = state.get("counter_minimum").filter(|v| !v.is_null());
    let raw_counter_name = state.get("counter_name").filter(|v| !v.is_null());
    let raw_min_counter_count = state.get("minimum_counter_count").filter(|v| !v.is_null());
    let counter_minimum = if let Some(cm) = raw_counter_min {
        if raw_counter_name.is_some() || raw_min_counter_count.is_some() {
            return Err(LoweringError::native(
                "state_predicate cannot combine counter_minimum with counter_name/minimum_counter_count",
            ));
        }
        Some(parse_counter_minimum_obj(cm)?)
    } else if raw_counter_name.is_some() || raw_min_counter_count.is_some() {
        let raw_name = raw_counter_name.ok_or_else(|| {
            LoweringError::native("state_predicate minimum_counter_count requires counter_name")
        })?;
        let raw_min = raw_min_counter_count.ok_or_else(|| {
            LoweringError::native("state_predicate counter_name requires minimum_counter_count")
        })?;
        let counter_name =
            normalize_counter_name(exact_str(raw_name, "state_predicate.counter_name")?)?;
        let minimum = exact_u32(raw_min, "state_predicate.minimum_counter_count")?;
        let filter = CounterMinimumFilter {
            counter_name,
            minimum,
        };
        filter
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        Some(filter)
    } else {
        None
    };

    let has_state_flags = equipped.is_some()
        || enchanted.is_some()
        || face_down.is_some()
        || suspended.is_some()
        || entered_this_turn.is_some()
        || has_any_counter.is_some()
        || counter_minimum.is_some();

    let state_pred = if has_state_flags {
        let pred = ObjectStatePredicate {
            equipped,
            enchanted,
            other_aura: false,
            goaded: None,
            modified: None,
            monstrous: None,
            face_down,
            suspended,
            entered_this_turn,
            has_any_counter,
            counter_absence: None,
            counter_minimum,
        };
        pred.validate(&[zone])
            .map_err(|err| LoweringError::native(err.to_string()))?;
        Some(pred)
    } else {
        None
    };

    if tapped.is_none() && state_pred.is_none() && state_combat_state.is_none() {
        return Err(LoweringError::native(
            "state_predicate must specify at least one condition",
        ));
    }

    Ok((tapped, state_pred, state_combat_state))
}

/// Validated target domain before declaration-group identity is assigned.
pub struct ValidatedObjectDomain {
    pub requirement: TargetRequirement,
    pub count: TargetCount,
    pub distinct_controllers: bool,
    pub same_owner: bool,
}

/// Decode the complete scope and comparator together. The ordinary domain parser
/// still owns all zone, owner, type and color constraints.
fn announced_mana_value_domain(
    version: u16,
    map: &Map<String, Value>,
    allow_up_to: bool,
    allow_distinct_controllers: bool,
) -> LoweringResult<ValidatedObjectDomain> {
    use serde_json::json;
    let mut base = map.clone();
    let limit = base.remove("announced_mana_value_limit").ok_or_else(|| {
        LoweringError::native("missing announced mana value limit")
    })?;
    let mut expected = match (limit.get("schema_version").and_then(Value::as_u64),
                              limit.get("scope").and_then(Value::as_str)) {
        (Some(1), None) if exact_str_list(map, "types_any", &["artifact", "creature", "enchantment"]) =>
            json!({"categories":["permanent"],"zones":["battlefield"],
                "types_any":["artifact","creature","enchantment"],"count":1}),
        (Some(1), None) | (Some(7), Some("battlefield_creature")) =>
            json!({"categories":["permanent"],"zones":["battlefield"],
                                 "types_any":["creature"],"count":1}),
        (Some(1), Some("public_graveyard_creature")) => json!({
            "categories":["card"],"zones":["graveyard"],"owner_relation":"any",
            "types_any":["creature"],"count":1
        }),
        (Some(2), Some("own_graveyard_creature")) => json!({
            "categories":["card"],"zones":["graveyard"],"owner_relation":"you",
            "types_any":["creature"],"count":1
        }),
        (Some(3), Some("noncreature_artifact")) => json!({
            "categories":["permanent"],"zones":["battlefield"],"types_any":["artifact"],
            "types_none":["creature"],"count":1
        }),
        (Some(5), Some("nonland_permanent")) => json!({
            "categories":["permanent"],"zones":["battlefield"],"types_none":["land"],"count":1
        }),
        (Some(5), Some("own_graveyard_saga")) => json!({
            "categories":["card"],"zones":["graveyard"],"owner_relation":"you",
            "types_any":["enchantment"],"subtypes_any":["saga"],"count":1
        }),
        (Some(9), Some("artifact_or_creature")) => json!({
            "categories":["permanent"],"zones":["battlefield"],
            "types_any":["artifact","creature"],"count":1
        }),
        (Some(10), Some("nonblack_creature")) => json!({
            "categories":["permanent"],"zones":["battlefield"],
            "types_any":["creature"],"colors_none":["B"],"count":1
        }),
        _ => return Err(LoweringError::native("unknown announced mana value scope")),
    };
    let at_most = limit.get("scope").is_none()
        || limit.get("scope").and_then(Value::as_str) == Some("own_graveyard_creature");
    let comparison = if at_most { "at_most" } else { "equal" };
    let mut descriptor = json!({
        "schema_version":limit["schema_version"], "parameter":"x", "comparison":comparison
    });
    if let Some(scope) = limit.get("scope").and_then(Value::as_str) {
        descriptor["scope"] = json!(scope);
    }
    expected["announced_mana_value_limit"] = descriptor;
    if version < 6 || expected.as_object() != Some(map) {
        return Err(LoweringError::native("announced mana value scope differs from target domain"));
    }
    let mut domain = validate_object_domain(version, &base, allow_up_to, allow_distinct_controllers)?;
    let predicate = match &mut domain.requirement {
        TargetRequirement::Object { predicate } | TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        _ => return Err(LoweringError::native("announced mana value needs an object target")),
    };
    predicate.target_predicate = Some(if at_most {
        TargetPredicateFilter::ManaValueAtMostAnnouncedX
    } else {
        TargetPredicateFilter::ManaValueEqualsAnnouncedX
    });
    predicate.validate().map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(domain)
}

fn current_characteristic_domain(
    version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ValidatedObjectDomain> {
    use serde_json::json;
    let mut base = map.clone();
    let filter = if let Some(attached) = base.remove("aura_attachment") {
        if json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
                  "types_any":["enchantment"],"subtypes_any":["aura"]}).as_object() != Some(&base)
        {
            return Err(LoweringError::native("attachment target requires one battlefield Aura"));
        }
        let exact = |kind: &str, relation: &str| json!({
            "attached_controller":relation,"attached_type":kind,"schema_version":1
        });
        if attached == exact("creature", "any") {
            TargetPredicateFilter::AuraOnCreature
        } else if attached == exact("land", "any") {
            TargetPredicateFilter::AuraOnLand
        } else if attached == exact("creature", "you") {
            TargetPredicateFilter::AuraOnControlledCreature
        } else {
            return Err(LoweringError::native("unsupported Aura host restriction"));
        }
    } else {
        let supported = [
            json!({"categories":["permanent"],"count":1,"zones":["battlefield"]}),
            json!({"categories":["permanent"],"count":1,"zones":["battlefield"],"types_any":["creature"]}),
            json!({"categories":["card"],"count":1,"zones":["graveyard"],"owner_relation":"you",
                   "types_any":["instant","sorcery"]}),
        ];
        if base.remove("color_count_equal") != Some(json!(1))
            || !supported.iter().any(|schema| schema.as_object() == Some(&base))
        {
            return Err(LoweringError::native("unsupported exact color target scope"));
        }
        TargetPredicateFilter::Monocolored
    };
    let mut domain = validate_object_domain(version, &base, false, false)?;
    let predicate = match &mut domain.requirement {
        TargetRequirement::Object { predicate }
        | TargetRequirement::OwnGraveyard { predicate, .. } => predicate,
        _ => return Err(LoweringError::native("expected object predicate")),
    };
    predicate.target_predicate = Some(filter);
    predicate.validate().map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(domain)
}

pub fn validate_object_domain(
    version: u16,
    map: &Map<String, Value>,
    allow_up_to: bool,
    allow_distinct_controllers: bool,
) -> LoweringResult<ValidatedObjectDomain> {
    if version >= 6 && (map.contains_key("aura_attachment") || map.contains_key("color_count_equal")) {
        return current_characteristic_domain(version, map);
    }
    let count = validate_cardinality(map, version, allow_up_to)?;
    if map.contains_key("graveyard_from_battlefield_this_turn") {
        use serde_json::json;
        let permanents = json!(["artifact","battle","creature","enchantment","land","planeswalker"]);
        let mut base = map.clone();
        // This dedicated arrival predicate also enforces physical-card identity.
        if version < 6
            || base.remove("graveyard_from_battlefield_this_turn") != Some(json!(true))
            || base.remove("token") != Some(json!(false))
            || base.len() != 5
            || !exact_str_list(&base, "categories", &["card"])
            || !exact_str_list(&base, "zones", &["graveyard"])
            || base.get("owner_relation") != Some(&json!("you"))
            || !(base.get("types_any") == Some(&permanents)
                    && matches!(count, TargetCount::Fixed(1) | TargetCount::Range { minimum:0, maximum:1 | 2 })
                || base.get("types_any") == Some(&json!(["creature"])) && count == TargetCount::up_to(4))
        {
            return Err(LoweringError::native("unsupported battlefield-to-graveyard history target"));
        }
        let mut domain = validate_object_domain(version, &base, allow_up_to, allow_distinct_controllers)?;
        let TargetRequirement::OwnGraveyard { predicate, .. } = &mut domain.requirement else {
            return Err(LoweringError::native("recent graveyard target must belong to the actor"));
        };
        predicate.target_predicate = Some(TargetPredicateFilter::CurrentTurnBattlefieldArrival);
        predicate.validate().map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(domain);
    }
    if map.contains_key("announced_mana_value_limit") {
        return announced_mana_value_domain(version, map, allow_up_to, allow_distinct_controllers);
    }
    let singular_zone = if !map.contains_key("zones") && version >= 6 {
        map.get("zone")
            .map(|value| exact_str(value, "target.zone"))
            .transpose()?
    } else {
        None
    };
    if !map.contains_key("zones") && singular_zone.is_none() {
        return Err(LoweringError::native(
            "target schema requires `categories` and `zones`",
        ));
    }
    let has_battlefield_zone =
        exact_str_list(map, "zones", &["battlefield"]) || singular_zone == Some("battlefield");
    let infer_battlefield_permanent = !map.contains_key("categories")
        && has_battlefield_zone
        && [
            "types_any",
            "types_all",
            "types_none",
            "face_down",
            "controller_relation",
            "controller",
        ]
        .iter()
        .any(|key| map.contains_key(*key));
    if !map.contains_key("categories") && !infer_battlefield_permanent {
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
        if key == "zone" && singular_zone.is_some() {
            continue;
        }
        if !is_allowed_object_key(key, version, allow_distinct_controllers) {
            return Err(LoweringError::native(format!(
                "unsupported target schema field `{key}`"
            )));
        }
    }

    if map.contains_key("owner") && map.contains_key("owner_relation") {
        return Err(LoweringError::native(
            "target schema cannot declare both `owner` and `owner_relation`",
        ));
    }
    let owner = match map.get("owner_relation").or_else(|| map.get("owner")) {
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
    let controller = parse_controller_relation(relation_raw, version)?;

    let zones = if let Some(z) = singular_zone {
        vec![z]
    } else {
        str_list(map, "zones")
            .ok_or_else(|| LoweringError::native("target zones must be a string array"))?
    };
    let categories = if infer_battlefield_permanent {
        vec!["permanent"]
    } else {
        str_list(map, "categories")
            .ok_or_else(|| LoweringError::native("target categories must be a string array"))?
    };
    let (object_zones, category_implied_creature) = match (zones.as_slice(), categories.as_slice())
    {
        (["battlefield"], ["permanent"]) => (vec![Zone::Battlefield], false),
        (["battlefield"], ["creature"]) if version >= 6 => (vec![Zone::Battlefield], true),
        (["graveyard"], ["card"]) => (vec![Zone::Graveyard], false),
        (["exile"], ["card"]) => (vec![Zone::Exile], false),
        (["battlefield", "graveyard"], ["permanent", "card"])
        | (["graveyard", "battlefield"], ["card", "permanent"])
            if version >= 6 =>
        {
            (vec![Zone::Battlefield, Zone::Graveyard], false)
        }
        (["stack", "battlefield"], ["spell", "permanent"])
        | (["battlefield", "stack"], ["permanent", "spell"])
            if version >= 6 =>
        {
            (vec![Zone::Stack, Zone::Battlefield], false)
        }
        (["battlefield", "exile"], ["permanent", "card"])
        | (["exile", "battlefield"], ["card", "permanent"])
            if version >= 6 =>
        {
            (vec![Zone::Battlefield, Zone::Exile], false)
        }
        (["stack", "battlefield", "graveyard"], ["spell", "permanent", "card"])
        | (["battlefield", "graveyard", "stack"], ["permanent", "card", "spell"])
            if version >= 6 =>
        {
            (vec![Zone::Stack, Zone::Battlefield, Zone::Graveyard], false)
        }
        _ => {
            if version >= 6 {
                if let Some(spec) =
                    crate::targets::predicates::try_parse_target_predicate_spec(map)?
                {
                    if let Some(req) =
                        crate::targets::predicates::try_lower_target_predicate_native(&spec)?
                    {
                        if map.contains_key("same_owner") {
                            return Err(LoweringError::native(
                                "unsupported target schema field `same_owner`",
                            ));
                        }
                        return Ok(ValidatedObjectDomain {
                            requirement: req,
                            count: TargetCount::Fixed(1),
                            distinct_controllers: false,
                            same_owner: false,
                        });
                    }
                    return Err(LoweringError::native(spec.missing_runtime_diagnostic()));
                }
            }
            return Err(LoweringError::native(
                "target domain is outside the admitted independent object groups",
            ));
        }
    };
    let is_multi_zone = object_zones.len() > 1;
    let zone = object_zones[0];

    if (is_multi_zone || zone != Zone::Battlefield) && controller != ControllerRelation::Any {
        return Err(LoweringError::native(
            "no controller relation in this target zone",
        ));
    }
    if is_multi_zone && owner != "any" {
        return Err(LoweringError::native(
            "relative-owner targets require a single-zone domain",
        ));
    }

    let distinct_controllers = match map.get("distinct_controllers") {
        None => false,
        Some(value) => {
            let flag = exact_bool(value, "target.distinct_controllers")?;
            if is_multi_zone || zone != Zone::Battlefield {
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
    let is_exile_suspended_only = zone == Zone::Exile
        && V6_CHARACTERISTIC_FIELDS.iter().all(|key| {
            !map.contains_key(*key)
                || (*key == "state_predicate"
                    && map.get("state_predicate")
                        .and_then(Value::as_object)
                        .is_some_and(|sp| sp.len() == 1 && sp.contains_key("suspended")))
        });
    if has_v6_fields
        && !is_multi_zone
        && !matches!(zone, Zone::Battlefield | Zone::Graveyard)
        && !is_exile_suspended_only
    {
        return Err(LoweringError::native(
            "unsupported battlefield target qualifier",
        ));
    }

    let controller_seat = match map.get("controller_seat") {
        None => None,
        Some(value) => {
            let seat = exact_str(value, "target.controller_seat")?;
            if version < 6
                || is_multi_zone
                || zone != Zone::Battlefield
                || controller != ControllerRelation::Any
            {
                return Err(LoweringError::native(
                    "unsupported target schema field `controller_seat`",
                ));
            }
            let binding = match seat {
                "$context.defending_player" => ControllerSeatBinding::DefendingPlayer,
                "$context.target" => ControllerSeatBinding::TargetPlayer,
                "$context.player" => ControllerSeatBinding::ContextPlayer,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported target schema field `controller_seat`",
                    ));
                }
            };
            Some(binding)
        }
    };

    let owner_seat_filter = match map.get("owner_seat") {
        None => None,
        Some(value) => {
            let seat = exact_str(value, "target.owner_seat")?;
            if version < 6
                || is_multi_zone
                || zone != Zone::Graveyard
                || owner != "any"
                || seat != "$context.target"
            {
                return Err(LoweringError::native(
                    "unsupported target schema field `owner_seat`",
                ));
            }
            Some(SeatRelation::TargetPlayer)
        }
    };

    let same_owner = match map.get("same_owner") {
        None => false,
        Some(value) => {
            let flag = exact_bool(value, "target.same_owner")?;
            if version < 6
                || is_multi_zone
                || zone != Zone::Graveyard
                || !flag
                || distinct_controllers
            {
                return Err(LoweringError::native(
                    "unsupported target schema field `same_owner`",
                ));
            }
            true
        }
    };

    let subtypes_any = match map.get("subtypes_any") {
        None => Vec::new(),
        Some(value) => parse_unique_normalized_strings(
            value,
            "target.subtypes_any[]",
            true,
            "unsupported battlefield target qualifier",
        )?,
    };

    let subtypes_none = match map.get("subtypes_none") {
        None => Vec::new(),
        Some(value) => parse_unique_normalized_strings(
            value,
            "target.subtypes_none[]",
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
            if items.len() > 1 {
                return Err(LoweringError::native(
                    "multi-value supertypes_any disjunction is not yet representable",
                ));
            }
            let mut has_legendary = false;
            for sup in items {
                if sup == "legendary" {
                    has_legendary = true;
                } else if version >= 4 && matches!(sup.as_str(), "basic" | "snow" | "world") {
                    supertypes_all.push(sup);
                } else {
                    return Err(LoweringError::native(
                        "unsupported battlefield target qualifier",
                    ));
                }
            }
            supertypes_all.sort();
            has_legendary.then_some(true)
        }
    };

    let mut supertypes_none = Vec::new();
    let mut legendary_excluded = false;
    if let Some(value) = map.get("supertypes_none") {
        let items = parse_unique_normalized_strings(
            value,
            "target.supertypes_none[]",
            true,
            "unsupported battlefield target qualifier",
        )?;
        for sup in items {
            if sup == "legendary" && version >= 6 {
                legendary_excluded = true;
            } else if version >= 4 && matches!(sup.as_str(), "basic" | "snow" | "world") {
                supertypes_none.push(sup);
            } else {
                return Err(LoweringError::native(
                    "unsupported battlefield target qualifier",
                ));
            }
        }
        supertypes_none.sort();
    }
    let legendary = match (legendary, legendary_excluded) {
        (Some(true), true) => {
            return Err(LoweringError::native(
                "contradictory legendary supertype qualifier",
            ));
        }
        (Some(true), false) => Some(true),
        (None, true) => Some(false),
        (None, false) => None,
        (other, _) => other,
    };

    if let Some(value) = map.get("support_source_context") {
        let context = exact_str(value, "target.support_source_context")?;
        if version < 6
            || is_multi_zone
            || zone != Zone::Battlefield
            || !matches!(context, "permanent" | "spell")
        {
            return Err(LoweringError::native(
                "unsupported target schema field `support_source_context`",
            ));
        }
    }

    let colors_any = parse_unique_colors(map, "colors_any", version)?;
    let colors_none = parse_unique_colors(map, "colors_none", version)?;

    let colorless = match map.get("colorless") {
        None => None,
        Some(value) => {
            if version < 6 {
                return Err(LoweringError::native(
                    "unsupported target schema field `colorless`",
                ));
            }
            Some(exact_bool(value, "target.colorless")?)
        }
    };

    let minimum_color_count = match map.get("color_count_min") {
        None => None,
        Some(value) => {
            if version < 6 {
                return Err(LoweringError::native(
                    "unsupported target schema field `color_count_min`",
                ));
            }
            let min = exact_u16(value, "target.color_count_min")?;
            if !(1..=5).contains(&min) {
                return Err(LoweringError::native(
                    "target color_count_min must be between 1 and 5",
                ));
            }
            Some(min as u8)
        }
    };

    let token = match map.get("token") {
        None => None,
        Some(value) => {
            if version < 6 || is_multi_zone || zone != Zone::Battlefield {
                return Err(LoweringError::native(
                    "unsupported target schema field `token`",
                ));
            }
            Some(exact_bool(value, "target.token")?)
        }
    };

    let commander = match map.get("commander") {
        None => None,
        Some(value) => {
            if version < 6 || is_multi_zone || zone != Zone::Battlefield {
                return Err(LoweringError::native(
                    "unsupported target schema field `commander`",
                ));
            }
            Some(exact_bool(value, "target.commander")?)
        }
    };

    let mut power = None;
    let mut toughness = None;
    let mut combined_stats_equal = false;
    let mut combined_stats_any = Vec::new();
    let mut target_predicate: Option<TargetPredicateFilter> = None;
    match map.get("numeric_characteristic") {
        None | Some(Value::Null) => {}
        Some(value) => {
            if version < 6 || is_multi_zone || !matches!(zone, Zone::Battlefield | Zone::Graveyard)
            {
                return Err(LoweringError::native(
                    "unsupported target schema field `numeric_characteristic`",
                ));
            }
            let stat = value.get("characteristic").and_then(Value::as_str);
            if matches!(stat, Some("power_and_toughness" | "total_power_and_toughness" | "power_or_toughness")) {
                if !has_keys(map, &["categories", "count", "numeric_characteristic", "types_any", "zones"])
                    || !is_count_one(map)
                    || !exact_str_list(map, "categories", &["permanent"])
                    || !exact_str_list(map, "types_any", &["creature"])
                    || !exact_str_list(map, "zones", &["battlefield"])
                    || !value.as_object().is_some_and(|obj| has_keys(obj, &["characteristic", "comparison", "value"]))
                {
                    return Err(LoweringError::native("unsupported combined stat target"));
                }
                let bound = np_lowering_input::context::exact_i32(&value["value"], "target.numeric_characteristic.value")?;
                match (stat, value["comparison"].as_str()) {
                    (Some("power_and_toughness"), Some("equal")) => {
                        let (p, t) = np_lower_queries::predicates::equal_stat_bounds(value)?;
                        power = Some(p);
                        toughness = Some(t);
                        combined_stats_equal = true;
                    }
                    (Some("power_or_toughness"), Some(comparison @ ("at_least" | "at_most"))) => {
                        use np_card_program::artifacts::object_predicate::{PowerBound, ToughnessBound};
                        let (power, toughness) = if comparison == "at_most" {
                            (PowerBound::AtMost(bound), ToughnessBound::AtMost(bound))
                        } else {
                            (PowerBound::AtLeast(bound), ToughnessBound::AtLeast(bound))
                        };
                        combined_stats_any = vec![
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                power: Some(power),
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                toughness: Some(toughness),
                                ..ObjectPredicate::default()
                            },
                        ];
                    }
                    (Some("total_power_and_toughness"), Some("at_most")) => {
                        target_predicate = Some(TargetPredicateFilter::TotalPowerAndToughnessAtMost(bound));
                    }
                    _ => return Err(LoweringError::native("unsupported combined stat comparison")),
                }
            } else if stat == Some("toughness") {
                toughness = Some(lower_toughness_bound(value)?);
            } else {
                power = Some(lower_power_bound(value)?);
            }
        }
    }
    if let Some(value) = map.get("toughness")
        && !value.is_null()
    {
        if version < 6 || is_multi_zone || !matches!(zone, Zone::Battlefield | Zone::Graveyard) {
            return Err(LoweringError::native(
                "unsupported target schema field `toughness`",
            ));
        }
        if toughness.is_some() {
            return Err(LoweringError::native(
                "target schema cannot combine `toughness` with toughness `numeric_characteristic`",
            ));
        }
        toughness = Some(lower_toughness_bound(value)?);
    }
    let equal_power_toughness = combined_stats_equal || match map.get("equal_power_toughness") {
        None | Some(Value::Null) => false,
        Some(value) => {
            if version < 6 || is_multi_zone || !matches!(zone, Zone::Battlefield | Zone::Graveyard)
            {
                return Err(LoweringError::native(
                    "unsupported target schema field `equal_power_toughness`",
                ));
            }
            exact_bool(value, "target.equal_power_toughness")?
        }
    };

    let mut exclude_source = match map.get("source_exclusion") {
        None => false,
        Some(value) => exact_bool(value, "target.source_exclusion")?,
    };
    if let Some(value) = map.get("another") {
        if version < 6 || !exact_bool(value, "target.another")? {
            return Err(LoweringError::native(
                "unsupported target schema field `another`",
            ));
        }
        exclude_source = true;
    }
    if let Some(value) = map.get("exclude_source_incarnation") {
        if version < 6 || !exact_bool(value, "target.exclude_source_incarnation")? {
            return Err(LoweringError::native(
                "unsupported target schema field `exclude_source_incarnation`",
            ));
        }
        exclude_source = true;
    }

    let mut types_all = parse_unique_types(map, "types_all", version)?;
    if let Some(value) = map.get("creature") {
        if version < 6 || !exact_bool(value, "target.creature")? {
            return Err(LoweringError::native(
                "unsupported target schema field `creature`",
            ));
        }
        if !types_all.contains(&CardType::Creature) {
            types_all.push(CardType::Creature);
            types_all.sort();
        }
    }
    if let Some(value) = map.get("artifact") {
        if version < 6 || !exact_bool(value, "target.artifact")? {
            return Err(LoweringError::native(
                "unsupported target schema field `artifact`",
            ));
        }
        if !types_all.contains(&CardType::Artifact) {
            types_all.push(CardType::Artifact);
            types_all.sort();
        }
    }
    if category_implied_creature && !types_all.contains(&CardType::Creature) {
        types_all.push(CardType::Creature);
        types_all.sort();
    }
    let types_any = parse_unique_types(map, "types_any", version)?;
    let keywords_all = parse_unique_keywords(map, "keywords_all", version)?;
    if !keywords_all.is_empty() && (is_multi_zone || zone != Zone::Battlefield) {
        return Err(LoweringError::native(
            "keyword target qualifiers require a battlefield domain",
        ));
    }
    let keywords_none = parse_unique_keywords(map, "keywords_none", version)?;
    if !keywords_none.is_empty() && (is_multi_zone || zone != Zone::Battlefield) {
        return Err(LoweringError::native(
            "keyword target qualifiers require a battlefield domain",
        ));
    }

    let types_none = if map.contains_key("types_none") {
        if version < 4 || (version < 6 && (is_multi_zone || zone != Zone::Battlefield)) {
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

    let mv_count = usize::from(map.contains_key("mana_value"))
        + usize::from(map.contains_key("mana_value_max"))
        + usize::from(map.contains_key("mana_value_min"));
    if mv_count > 1 {
        return Err(LoweringError::native(
            "target schema cannot combine multiple mana value bounds",
        ));
    }
    let mut mana_value_filter: Option<ManaValueFilter> = None;
    let maximum_mana_value = if let Some(value) = map.get("mana_value") {
        if version < 6 || is_multi_zone || !matches!(zone, Zone::Battlefield | Zone::Graveyard) {
            return Err(LoweringError::native(
                "unsupported target schema field `mana_value`",
            ));
        }
        mana_value_filter = Some(ManaValueFilter::Equal(exact_u32(
            value,
            "target.mana_value",
        )?));
        None
    } else if let Some(value) = map.get("mana_value_min") {
        if version < 6 || is_multi_zone || !matches!(zone, Zone::Battlefield | Zone::Graveyard) {
            return Err(LoweringError::native(
                "unsupported target schema field `mana_value_min`",
            ));
        }
        mana_value_filter = Some(ManaValueFilter::AtLeast(exact_u32(
            value,
            "target.mana_value_min",
        )?));
        None
    } else if let Some(value) = map.get("mana_value_max") {
        let bound = exact_u32(value, "target.mana_value_max")?;
        let bounded_type = types_any.as_slice() == [CardType::Creature]
            || (version >= 5
                && (types_any.as_slice() == [CardType::Creature, CardType::Artifact]
                    || types_any.as_slice() == [CardType::Artifact, CardType::Creature]));
        let v6_allowed =
            version >= 6 && !is_multi_zone && matches!(zone, Zone::Battlefield | Zone::Graveyard);
        if !v6_allowed
            && (version < 4 || owner != "you" || zone != Zone::Graveyard || !bounded_type)
        {
            return Err(LoweringError::native(
                "printed mana-value ceiling requires a checked own-graveyard creature",
            ));
        }
        if zone == Zone::Battlefield {
            mana_value_filter = Some(ManaValueFilter::AtMost(bound));
        }
        Some(bound)
    } else {
        None
    };

    let mut combat_state = match map.get("combat_state") {
        None => None,
        Some(value) => {
            if is_multi_zone {
                return Err(LoweringError::native(
                    "combat_state target filter requires an exact battlefield zone scope",
                ));
            }
            parse_combat_state(value, version, zone)?
        }
    };
    if let Some(value) = map.get("attacking") {
        if version < 6
            || is_multi_zone
            || zone != Zone::Battlefield
            || !exact_bool(value, "target.attacking")?
            || combat_state.is_some()
        {
            return Err(LoweringError::native(
                "unsupported target schema field `attacking`",
            ));
        }
        combat_state = Some(CombatStateFilter::Attacking);
    }

    let damage_history = match map.get("damage_history") {
        None => None,
        Some(value) => {
            if is_multi_zone {
                return Err(LoweringError::native(
                    "damage_history target filter requires an exact battlefield zone scope",
                ));
            }
            parse_damage_history(value, version, zone)?
        }
    };

    let (tapped, mut state_predicate, state_combat_state) = match map.get("state_predicate") {
        None => (None, None, None),
        Some(value) => {
            if is_multi_zone {
                return Err(LoweringError::native(
                    "state_predicate target filter requires an exact battlefield zone scope",
                ));
            }
            parse_target_state_predicate(value, version, zone)?
        }
    };
    if let Some(state_cs) = state_combat_state {
        if let Some(existing) = combat_state
            && existing != state_cs
        {
            return Err(LoweringError::native(
                "contradictory target `attacking` and `combat_state` qualifiers",
            ));
        }
        combat_state = Some(state_cs);
    }
    if let Some(value) = map.get("face_down") {
        if version < 6 || is_multi_zone || zone != Zone::Battlefield {
            return Err(LoweringError::native(
                "unsupported target schema field `face_down`",
            ));
        }
        let flag = exact_bool(value, "target.face_down")?;
        if let Some(sp) = state_predicate.as_mut() {
            if sp.face_down.is_some_and(|existing| existing != flag) {
                return Err(LoweringError::native(
                    "contradictory target `face_down` qualifiers",
                ));
            }
            sp.face_down = Some(flag);
        } else {
            let sp = ObjectStatePredicate {
                face_down: Some(flag),
                ..ObjectStatePredicate::default()
            };
            sp.validate(&[zone])
                .map_err(|err| LoweringError::native(err.to_string()))?;
            state_predicate = Some(sp);
        }
    }

    let mut exclude_attached_object = false;
    let mut preset_alternatives: Option<Vec<ObjectPredicate>> = None;
    if let Some(value) = map.get("predicate") {
        let pred_name = exact_str(value, "target.predicate")?;
        let no_extra_qualifiers = subtypes_any.is_empty()
            && subtypes_none.is_empty()
            && supertypes_all.is_empty()
            && supertypes_none.is_empty()
            && colors_any.is_empty()
            && colors_none.is_empty()
            && colorless.is_none()
            && minimum_color_count.is_none()
            && keywords_all.is_empty()
            && keywords_none.is_empty()
            && legendary.is_none()
            && token.is_none()
            && commander.is_none()
            && tapped.is_none()
            && combat_state.is_none()
            && damage_history.is_none()
            && power.is_none()
            && toughness.is_none()
            && !equal_power_toughness
            && mana_value_filter.is_none()
            && state_predicate.is_none()
            && !exclude_source
            && !map.contains_key("characteristic_forms_any");
        match pred_name {
            "not_source_attachment"
                if version >= 6 && !is_multi_zone && zone == Zone::Battlefield =>
            {
                exclude_attached_object = true;
            }
            "target_player_graveyard_cards_v1"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Graveyard
                    && same_owner
                    && !distinct_controllers
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any.is_empty()
                    && types_none.is_empty() => {}
            "creature_controller_controls_island"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Battlefield
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any == [CardType::Creature]
                    && types_none.is_empty() =>
            {
                target_predicate = Some(TargetPredicateFilter::ControllerControlsIsland);
            }
            "controller_three_pirate_damage_v1"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Battlefield
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any.is_empty()
                    && types_none == [CardType::Land] =>
            {
                target_predicate =
                    Some(TargetPredicateFilter::ControllerThreePirateDamageThisTurn);
            }
            "current_turn_milled_land"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Graveyard
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any == [CardType::Land]
                    && types_none.is_empty() =>
            {
                target_predicate = Some(TargetPredicateFilter::CurrentTurnMilled);
            }
            "current_turn_library_arrival"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Graveyard
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && matches!(owner, "opponent" | "any" | "you")
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && !types_any.is_empty()
                    && types_any.iter().all(|card_type| {
                        matches!(
                            card_type,
                            CardType::Artifact
                                | CardType::Battle
                                | CardType::Creature
                                | CardType::Enchantment
                                | CardType::Land
                                | CardType::Planeswalker
                        )
                    })
                    && types_none.is_empty() =>
            {
                target_predicate = Some(TargetPredicateFilter::CurrentTurnLibraryArrival);
            }
            "creature_with_activated_tap_cost"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Battlefield
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any == [CardType::Creature]
                    && types_none.is_empty() =>
            {
                target_predicate = Some(TargetPredicateFilter::HasActivatedTapCost);
            }
            "creature_power_at_most_controlled_islands"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Battlefield
                    && !same_owner
                    && controller == ControllerRelation::Any
                    && controller_seat.is_none()
                    && owner == "any"
                    && owner_seat_filter.is_none()
                    && no_extra_qualifiers
                    && types_all.is_empty()
                    && types_any == [CardType::Creature]
                    && types_none.is_empty() =>
            {
                target_predicate = Some(TargetPredicateFilter::PowerAtMostActorIslands);
            }
            "opponent_artifact_enchantment_or_tapped_creature"
                if version >= 6
                    && !is_multi_zone
                    && zone == Zone::Battlefield
                    && controller == ControllerRelation::Opponent
                    && owner == "any"
                    && types_all.is_empty()
                    && types_any.is_empty()
                    && types_none.is_empty()
                    && subtypes_any.is_empty()
                    && subtypes_none.is_empty()
                    && supertypes_all.is_empty()
                    && supertypes_none.is_empty()
                    && colors_any.is_empty()
                    && colors_none.is_empty()
                    && colorless.is_none()
                    && minimum_color_count.is_none()
                    && keywords_all.is_empty()
                    && keywords_none.is_empty()
                    && legendary.is_none()
                    && token.is_none()
                    && commander.is_none()
                    && tapped.is_none()
                    && combat_state.is_none()
                    && damage_history.is_none()
                    && power.is_none()
                    && toughness.is_none()
                    && !equal_power_toughness
                    && mana_value_filter.is_none()
                    && state_predicate.is_none()
                    && !exclude_source
                    && !map.contains_key("characteristic_forms_any") =>
            {
                let make_alt = |card_type: CardType, tapped: Option<bool>| ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    types_all: vec![card_type],
                    tapped,
                    ..ObjectPredicate::default()
                };
                preset_alternatives = Some(vec![
                    make_alt(CardType::Artifact, None),
                    make_alt(CardType::Enchantment, None),
                    make_alt(CardType::Creature, Some(true)),
                ]);
            }
            _ => {
                if version >= 6 {
                    if let Some(spec) =
                        crate::targets::predicates::try_parse_target_predicate_spec(map)?
                    {
                        if let Some(req) =
                            crate::targets::predicates::try_lower_target_predicate_native(&spec)?
                        {
                            return Ok(ValidatedObjectDomain {
                                requirement: req,
                                count,
                                distinct_controllers,
                                same_owner,
                            });
                        }
                        return Err(LoweringError::native(spec.missing_runtime_diagnostic()));
                    }
                }
                return Err(LoweringError::native(
                    "unsupported target schema field `predicate`",
                ));
            }
        }
    }

    if let Some(predicates) = preset_alternatives {
        for pred in &predicates {
            pred.validate()
                .map_err(|err| LoweringError::native(err.to_string()))?;
        }
        return Ok(ValidatedObjectDomain {
            requirement: TargetRequirement::ObjectAlternatives { predicates },
            count,
            distinct_controllers,
            same_owner,
        });
    }

    let owner_filter = if let Some(seat) = owner_seat_filter {
        Some(seat)
    } else if version >= 6 && owner == "opponent" {
        Some(SeatRelation::Opponent)
    } else if version >= 6 && !is_multi_zone && owner == "you" && zone == Zone::Battlefield {
        Some(SeatRelation::ContextController)
    } else {
        None
    };

    let mut predicate = ObjectPredicate {
        zones: object_zones,
        controller,
        controller_seat,
        owner: owner_filter,
        types_all,
        types_any,
        types_none,
        token,
        commander,
        tapped,
        combat_state,
        damage_history,
        target_predicate,
        subtypes_any,
        subtypes_none,
        supertypes_all,
        supertypes_none,
        colors_all: Vec::new(),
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
        any_of: combined_stats_any,
        mana_value: mana_value_filter,
        counter_absence: None,
        state_predicate,
        exclude_source,
        exclude_attached_object,
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;

    if let Some(forms) = map.get("characteristic_forms_any") {
        if is_multi_zone {
            return Err(LoweringError::native(
                "characteristic_forms_any target disjunction requires a battlefield, graveyard, or stack domain",
            ));
        }
        let predicates = parse_object_alternatives(forms, &predicate, version)?;
        if zone == Zone::Battlefield {
            return Ok(ValidatedObjectDomain {
                requirement: TargetRequirement::ObjectAlternatives { predicates },
                count,
                distinct_controllers,
                same_owner,
            });
        }
        predicate.any_of = predicates;
        predicate
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
    }

    let requirement = if owner == "you" && !(version >= 6 && zone == Zone::Battlefield) {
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
        && (owner == "opponent" || owner_seat_filter.is_some() || maximum_mana_value.is_some())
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
    Ok(ValidatedObjectDomain {
        requirement,
        count,
        distinct_controllers,
        same_owner,
    })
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

pub fn match_grouped_creature_damage_roles(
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

fn resolve_group_id(map: &Map<String, Value>, default_id: u16) -> (TargetGroupId, Option<String>) {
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
    let distinct = match body.remove("distinct") {
        None => false,
        Some(value) => {
            if version < 6 {
                return Err(LoweringError::native("distinct requires schema version 6+"));
            }
            if !exact_bool(&value, "target_group.distinct")? {
                return Err(LoweringError::native(
                    "unsupported target schema field `distinct`",
                ));
            }
            true
        }
    };
    let globally_distinct = envelope_globally_distinct || group_globally_distinct || distinct;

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
                    division_spec,
                    globally_distinct,
                    different_from_groups,
                    ..TargetGroup::new(id, simple, count)
                };
                group.validate().map_err(LoweringError::native)?;
                return Ok((group, raw_label));
            }
        }
    }

    let domain = validate_object_domain(version, &body, true, true)?;
    let group = TargetGroup {
        division_spec,
        distinct_controllers: domain.distinct_controllers,
        same_owner: domain.same_owner,
        globally_distinct,
        different_from_groups,
        ..TargetGroup::new(id, domain.requirement, domain.count)
    };
    group.validate().map_err(LoweringError::native)?;
    Ok((group, raw_label))
}


/// The fixed exile-and-explore clause selects both cards from one opposing graveyard.
pub fn opponent_graveyard_exile_then_explore(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
) -> bool {
    ctx.schema_version >= 6
        && ability.event == "activate"
        && ability.active_zone == "battlefield"
        && ability.modes.is_empty()
        && ctx.face.is_some_and(|face| face.oracle_text.lines().any(|line| {
            line.split_once(": ").is_some_and(|(_, effect)|
                effect.starts_with("Exile two target cards from an opponent's graveyard. This creature explores."))
        }))
        && ability.target_schema.as_ref() == Some(&serde_json::json!({
            "categories":["card"],"count":2,"owner_relation":"opponent","zones":["graveyard"],
        }))
        && ability.effects == [
            serde_json::json!({"op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":2}),
            serde_json::json!({"op":"explore","card":"$source","player":"$source.controller"}),
        ]
        && [
            "card.exile.public_graveyard", "keyword_action.explore.single",
            "resolution.effect.fixed_homogeneous_target_set", "resolution.effect_sequence.fixed_clauses",
            "target.revalidate_resolution",
        ].iter().all(|cap| ability.has_capability(cap))
}

/// Validate and lower one grouped target role into `TargetGroup`.
pub fn lower_target_group(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<TargetGroup> {
    if raw.get("has_cycling_ability").is_some() {
        if ctx.schema_version < 6 || *raw != serde_json::json!({
            "categories":["card"], "zones":["graveyard"], "owner_relation":"you",
            "max_count":null,"min_count":0,"has_cycling_ability":true,
            "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]
        }) {
            return Err(LoweringError::native("invalid cycling permanent graveyard group"));
        }
        let mut types = vec![CardType::Artifact,CardType::Battle,CardType::Creature,
            CardType::Enchantment,CardType::Land,CardType::Planeswalker];
        types.sort();
        return Ok(TargetGroup::new(TargetGroupId(0),TargetRequirement::OwnGraveyard {
            predicate:ObjectPredicate {
                zones:vec![Zone::Graveyard],types_any:types,
                target_predicate:Some(TargetPredicateFilter::CyclingPermanentCard),
                ..Default::default()
            },maximum_mana_value:None,
        },TargetCount::AnyNumber { minimum:0 }));
    }
    if raw.get("attack_limit").is_some() {
        let mut expected = serde_json::json!({
            "attack_limit":{"kind":"opponents_attacked_this_turn","schema_version":1},
            "categories":["permanent"],"types_any":["creature"],"zones":["battlefield"],
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        });
        let controlled = raw.get("controller_relation").is_some();
        if controlled { expected["controller_relation"] = serde_json::json!("you"); }
        if ctx.schema_version < 6 || *raw != expected {
            return Err(LoweringError::native("invalid opponents-attacked target bound"));
        }
        return Ok(TargetGroup::attack_history_creatures(controlled));
    }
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
            "same_player_groups",
            "shared_permanent_type_pair",
            "activation_opponent_comparison",
            "damage_allocation",
            "counter_allocation",
            "target_counter_allocation",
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
    if let Some(raw_pairs) = map.get("same_player_groups") {
        let pairs = parse_same_player_groups(raw_pairs)?;
        for (left_label, right_label) in pairs {
            let left_idx = prior_ids
                .iter()
                .position(|(known, _)| known == &left_label)
                .ok_or_else(|| {
                    LoweringError::native(format!(
                        "unknown group id `{left_label}` in same_player_groups"
                    ))
                })?;
            let right_idx = prior_ids
                .iter()
                .position(|(known, _)| known == &right_label)
                .ok_or_else(|| {
                    LoweringError::native(format!(
                        "unknown group id `{right_label}` in same_player_groups"
                    ))
                })?;
            if left_idx >= right_idx {
                return Err(LoweringError::native(
                    "same_player_groups must reference an earlier target group",
                ));
            }
            if groups[right_idx].same_player_group.is_some() {
                return Err(LoweringError::native(format!(
                    "duplicate same_player_groups binding for group `{right_label}`"
                )));
            }
            if groups[right_idx].distinct_controllers {
                return Err(LoweringError::native(
                    "same_player_groups cannot be combined with distinct_controllers",
                ));
            }
            let left_id = groups[left_idx].id;
            groups[right_idx].same_player_group = Some(left_id);
            groups[right_idx]
                .validate()
                .map_err(LoweringError::native)?;
        }
    }
    if let Some(raw_pair) = map.get("shared_permanent_type_pair") {
        let (left_label, right_label, scope) = parse_shared_permanent_type_pair(raw_pair)?;
        let left_idx = prior_ids
            .iter()
            .position(|(known, _)| known == &left_label)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "unknown group id `{left_label}` in shared_permanent_type_pair"
                ))
            })?;
        let right_idx = prior_ids
            .iter()
            .position(|(known, _)| known == &right_label)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "unknown group id `{right_label}` in shared_permanent_type_pair"
                ))
            })?;
        if left_idx >= right_idx {
            return Err(LoweringError::native(
                "shared_permanent_type_pair must reference an earlier target group",
            ));
        }
        if !groups[left_idx].requirement.is_battlefield_object()
            || !groups[right_idx].requirement.is_battlefield_object()
        {
            return Err(LoweringError::native(
                "shared_permanent_type_pair requires battlefield object target groups",
            ));
        }
        if groups[right_idx].shared_permanent_type_group.is_some() {
            return Err(LoweringError::native(format!(
                "duplicate shared_permanent_type_pair binding for group `{right_label}`"
            )));
        }
        if groups[right_idx].same_owner {
            return Err(LoweringError::native(
                "shared_permanent_type_pair cannot be combined with same_owner",
            ));
        }
        groups[right_idx].shared_permanent_type_group = Some(SharedPermanentTypeLink {
            group: groups[left_idx].id,
            scope,
        });
        groups[right_idx]
            .validate()
            .map_err(LoweringError::native)?;
    }
    if let Some(raw_comparison) = map.get("activation_opponent_comparison") {
        let comparison = parse_activation_opponent_comparison(raw_comparison)?;
        let mut opponent_indices = groups
            .iter()
            .enumerate()
            .filter(|(_, group)| matches!(group.requirement, TargetRequirement::OpponentPlayer))
            .map(|(index, _)| index);
        let target_idx = opponent_indices.next().ok_or_else(|| {
            LoweringError::native(
                "activation_opponent_comparison requires one opponent player target group",
            )
        })?;
        if opponent_indices.next().is_some() {
            return Err(LoweringError::native(
                "activation_opponent_comparison requires exactly one opponent player target group",
            ));
        }
        groups[target_idx].activation_opponent_comparison = Some(comparison);
        groups[target_idx]
            .validate()
            .map_err(LoweringError::native)?;
    }
    Ok(groups)
}

fn parse_shared_permanent_type_pair(
    raw: &Value,
) -> LoweringResult<(String, String, SharedPermanentTypeScope)> {
    let obj = raw.as_object().ok_or_else(|| {
        LoweringError::native("shared_permanent_type_pair must be an object")
    })?;
    reject_unknown_keys(
        obj,
        &["left", "right", "schema_version", "scope"],
        "unsupported grouped target schema envelope",
    )?;
    if obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(LoweringError::native(
            "shared_permanent_type_pair requires schema_version 1",
        ));
    }
    let left = exact_str(
        obj.get("left").ok_or_else(|| {
            LoweringError::native("shared_permanent_type_pair missing `left`")
        })?,
        "shared_permanent_type_pair.left",
    )?
    .to_string();
    let right = exact_str(
        obj.get("right").ok_or_else(|| {
            LoweringError::native("shared_permanent_type_pair missing `right`")
        })?,
        "shared_permanent_type_pair.right",
    )?
    .to_string();
    let scope = match exact_str(
        obj.get("scope").ok_or_else(|| {
            LoweringError::native("shared_permanent_type_pair missing `scope`")
        })?,
        "shared_permanent_type_pair.scope",
    )? {
        "permanent" => SharedPermanentTypeScope::Permanent,
        "artifact_or_creature" => SharedPermanentTypeScope::ArtifactOrCreature,
        _ => {
            return Err(LoweringError::native(
                "unsupported grouped target schema envelope",
            ));
        }
    };
    Ok((left, right, scope))
}

fn parse_activation_opponent_comparison(raw: &Value) -> LoweringResult<ActivationOpponentComparison> {
    match exact_str(raw, "target.activation_opponent_comparison")? {
        "two_more_cards_in_hand" => Ok(ActivationOpponentComparison::TwoMoreCardsInHand),
        "two_fewer_creature_cards" => Ok(ActivationOpponentComparison::TwoFewerCreatureCards),
        "more_life" => Ok(ActivationOpponentComparison::MoreLife),
        "more_creatures" => Ok(ActivationOpponentComparison::MoreCreatures),
        _ => Err(LoweringError::native(
            "unsupported grouped target schema envelope",
        )),
    }
}

/// Lower a target schema (simple, object domain, or grouped roles) into `Vec<TargetRequirement>`.
pub fn exact_stack_x_target(schema: &Value) -> bool {
    schema == &serde_json::json!({
        "announced_mana_value_limit":{"comparison":"equal","parameter":"x","schema_version":8,
            "scope":"stack_spell"},
        "categories":["spell"],"count":1,"source_exclusion":true,"zones":["stack"]
    })
}

/// Lower an ordinary flat target domain after source-specific cases and
/// grouped-role composition have been handled by the compiler facade.
pub fn lower_flat_targets(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetRequirement>> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    let version = ctx.schema_version;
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
        let group = lower_target_group(ctx, schema)?;
        if group.distinct_controllers {
            return Err(LoweringError::native(
                "distinct_controllers requires grouped target lowering",
            ));
        }
        if group.same_owner && group.count.fixed_maximum() != Some(1) {
            return Err(LoweringError::native(
                "same_owner requires grouped target lowering",
            ));
        }
        if group.division_spec.is_none()
            && let TargetCount::Fixed(count) = group.count
            && count > 1
        {
            return Ok(vec![group.requirement; usize::from(count)]);
        }
        return Ok(vec![group.requirement]);
    }

    let domain = validate_object_domain(version, map, version >= 6, false)?;
    if domain.distinct_controllers {
        return Err(LoweringError::native(
            "distinct_controllers requires grouped target lowering",
        ));
    }
    if domain.same_owner && domain.count.fixed_maximum() != Some(1) {
        return Err(LoweringError::native(
            "same_owner requires grouped target lowering",
        ));
    }
    if domain.count == TargetCount::Fixed(1)
        || (version >= 6 && domain.count == TargetCount::up_to(1))
    {
        return Ok(vec![domain.requirement]);
    }
    Err(LoweringError::native(
        "multi-target schema requires grouped target lowering",
    ))
}

/// Lower the closed attacking-object capture with its established diagnostic.
pub fn lower_attacking_object_target(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Vec<TargetRequirement>> {
    match_simple_target(schema_version, map).map(|target| vec![target])
        .ok_or_else(|| LoweringError::native("unsupported attacking object target"))
}
