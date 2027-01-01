//! Lower closed target domains, grouped target roles, and modal branches.

pub(crate) mod multiplicity;

pub(crate) mod predicates;
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u32,
};
use super::predicates::{
    lower_power_bound, lower_toughness_bound, normalize_counter_name, parse_card_type, parse_color,
    parse_keyword,
};
use _np_rules_native::game::artifacts::action_targets::{
    ActivationOpponentComparison, SharedPermanentTypeLink, SharedPermanentTypeScope,
    StackAbilityKind, TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal,
    TargetGroup, TargetGroupId, TargetRequirement,
};
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ControllerSeatBinding, CounterMinimumFilter,
    DamageHistoryFilter, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate,
    ObjectStatePredicate, SeatRelation, StackItemFilter, TargetPredicateFilter,
};
use _np_rules_native::game::artifacts::cost::{CastModeLimitCondition, CastModeLimitSpec};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::state::Zone;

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

struct ValidatedObjectDomain {
    requirement: TargetRequirement,
    count: TargetCount,
    distinct_controllers: bool,
    same_owner: bool,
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

fn validate_object_domain(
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
                    crate::lowering::targets::predicates::try_parse_target_predicate_spec(map)?
                {
                    if let Some(req) =
                        crate::lowering::targets::predicates::try_lower_target_predicate_native(&spec)?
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
                let bound = super::context::exact_i32(&value["value"], "target.numeric_characteristic.value")?;
                match (stat, value["comparison"].as_str()) {
                    (Some("power_and_toughness"), Some("equal")) => {
                        let (p, t) = super::predicates::equal_stat_bounds(value)?;
                        power = Some(p);
                        toughness = Some(t);
                        combined_stats_equal = true;
                    }
                    (Some("power_or_toughness"), Some(comparison @ ("at_least" | "at_most"))) => {
                        use _np_rules_native::game::artifacts::object_predicate::{PowerBound, ToughnessBound};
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
                        crate::lowering::targets::predicates::try_parse_target_predicate_spec(map)?
                    {
                        if let Some(req) =
                            crate::lowering::targets::predicates::try_lower_target_predicate_native(&spec)?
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
pub(super) fn opponent_graveyard_exile_then_explore(
    ctx: &LoweringContext<'_>,
    ability: &crate::lowering::input::AbilityIR,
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

/// Keep the same-owner contract on the group. Slots index the announced prefix.
#[cfg(test)]
#[test]
fn single_graveyard_paid_x_group_keeps_its_owner_choice() {
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut schema = json!({"categories":["card"],"zones":["graveyard"],
        "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"},
        "owner_relation":"any","same_owner":true,
    });
    let group = lower_target_group(&ctx, &schema).unwrap();
    assert!(group.is_exact_x_single_graveyard());
    schema["same_owner"] = json!(false);
    assert!(lower_target_group(&ctx, &schema).is_err());
    schema.as_object_mut().unwrap().remove("same_owner");
    let unrestricted = lower_target_group(&ctx, &schema).unwrap();
    assert!(matches!(unrestricted.count, TargetCount::AnnouncedX { up_to: false, .. }));
    assert!(!unrestricted.same_owner);
    assert!(!unrestricted.is_exact_x_single_graveyard());
}

pub(super) fn same_owner_graveyard_exile_slots(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Vec<u8>> {
    if targets.is_empty()
        && groups == [TargetGroup::opposing_graveyard_pair()]
        && ctx.current_instruction_index == Some(0)
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            opponent_graveyard_exile_then_explore(ctx, ability) && &ability.effects[0] == effect
        })
    {
        return Ok(vec![0, 1]);
    }
    if ctx.schema_version >= 6 && targets.is_empty()
        && groups == [TargetGroup::discard_source_graveyard_exile()]
        && ctx.current_instruction_index == Some(0) && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            super::activations::channel::has_discard_source_graveyard_exile(ability)
                && ability.effects.as_slice() == std::slice::from_ref(effect)
        })
    {
        return Ok(vec![0,1]);
    }
    let maximum = match effect.get("maximum_targets").and_then(Value::as_u64) {
        Some(2) => 2u8,
        Some(3) => 3u8,
        Some(4) => 4u8,
        _ => return Err(LoweringError::native("unsupported grouped graveyard exile maximum")),
    };
    let source_ok = ctx.current_ability.is_some_and(|ab| {
        matches!(
            (ab.event.as_str(), ab.active_zone.as_str(), maximum),
            ("resolve", "stack", 3 | 4) | ("activate", "battlefield", 2 | 3)
                | ("permanent.enter.self", "battlefield", 2)
        )
    });
    if ctx.schema_version < 6
        || !source_ok
        || !targets.is_empty()
        || groups != [TargetGroup::same_owner_graveyard_cards(u16::from(maximum))]
        || effect != &serde_json::json!({
            "op": "exile_public_graveyard_targets", "cards": "$targets", "maximum_targets": maximum
        })
    {
        return Err(LoweringError::native(
            "grouped graveyard exile requires one same-owner group with matching bounds",
        ));
    }
    Ok((0..maximum).collect())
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
    if map.contains_key("opponent_graveyard_target_groups") {
        return super::linked_exile::cohorts::opponent_graveyard_group(ctx, schema).map(|group| vec![group]);
    }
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

/// Lower a single `multikicker_target_cost` target schema into a distinct
/// `TargetGroup` backed by `TargetCount::PaidAddon { slot, base: 1 }`.
pub(crate) fn lower_multikicker_target_group(
    ctx: &LoweringContext<'_>,
    ability: &super::input::AbilityIR,
    schema: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "multikicker_target_cost requires schema version 6+",
        ));
    }
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("multikicker target schema must be a mapping")
    })?;
    let raw_cost = map.get("multikicker_target_cost").ok_or_else(|| {
        LoweringError::native("multikicker target schema missing `multikicker_target_cost`")
    })?;
    let cost_spec =
        super::costs::multikicker::parse_multikicker_target_cost(ctx.schema_version, raw_cost)?;
    if cost_spec.requirements.generic != 1 || cost_spec.requirements.colored != [0; 6] {
        return Err(LoweringError::native(
            "multikicker_target_cost must be {GENERIC: 1}",
        ));
    }
    let slot = super::costs::multikicker::resolve_multikicker_addon_slot(
        ctx,
        ability,
        &cost_spec.instance_id,
    )?;
    let mut base_schema = map.clone();
    base_schema.remove("multikicker_target_cost");
    base_schema.insert("count".to_string(), Value::from(1u64));
    let requirements = lower_targets(ctx, &Value::Object(base_schema))?;
    let [requirement] = requirements.as_slice() else {
        return Err(LoweringError::native(
            "multikicker target schema must lower to exactly one target requirement",
        ));
    };
    let group = TargetGroup {
        globally_distinct: true,
        ..TargetGroup::new(
            TargetGroupId(0),
            requirement.clone(),
            TargetCount::PaidAddon {
                slot: _np_rules_native::game::artifacts::cost::CostSlotId(slot),
                base: 1,
            },
        )
    };
    group.validate().map_err(LoweringError::native)?;
    Ok(vec![group])
}

/// Lower a target schema (simple, object domain, or grouped roles) into `Vec<TargetRequirement>`.
pub(super) fn exact_stack_x_target(schema: &Value) -> bool {
    schema == &serde_json::json!({
        "announced_mana_value_limit":{"comparison":"equal","parameter":"x","schema_version":8,
            "scope":"stack_spell"},
        "categories":["spell"],"count":1,"source_exclusion":true,"zones":["stack"]
    })
}

/// Earlier finite-redirection captures used the mixed player/creature/planeswalker
/// envelope for the printed words "any target". Recover the full target domain
/// only when the activation catalog and pinned Oracle line prove this exact clause.
fn source_attested_paid_damage_redirection_any_target(ctx: &LoweringContext<'_>, schema: &Value) -> bool {
    let Some(ability) = ctx.current_ability else { return false; };
    if ctx.schema_version < 6 || ability.event != "activate" || ability.active_zone != "battlefield"
        || ability.target_schema.as_ref() != Some(schema)
        || !ability.has_capability("damage.redirection.next_point_paid")
        || *schema != serde_json::json!({
            "zones":["player","battlefield"],"categories":["player","permanent"],
            "predicate":"player_or_creature_or_planeswalker","count":1
        })
    {
        return false;
    }
    let [effect] = ability.effects.as_slice() else { return false; };
    let Some(subject) = effect.get("subject").and_then(Value::as_str) else { return false; };
    let phrase = match subject {
        "$source" => "this creature",
        "$attached" => "enchanted creature",
        _ => return false,
    };
    if *effect != serde_json::json!({
        "op":"create_damage_redirection","source":"$source","subject":subject,
        "destination":"$target.0","maximum_damage":1
    }) {
        return false;
    }
    let expected = format!("The next 1 damage that would be dealt to {phrase} this turn is dealt to any target instead.");
    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let mut catalogs = ability.handlers.iter().filter(|handler|
        handler.get("handler_id").and_then(Value::as_str) == Some("activation.catalog.pinned.v1"));
    let Some(handler) = catalogs.next() else { return false; };
    if catalogs.next().is_some()
        || handler.get("event").and_then(Value::as_str) != Some("activate")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
        || handler.pointer("/ability/target_schema") != Some(schema)
        || handler.pointer("/ability/effect_text").and_then(Value::as_str) != Some(expected.as_str())
    {
        return false;
    }
    let line = handler.pointer("/ability/line_index").and_then(Value::as_u64)
        .and_then(|index| usize::try_from(index).ok()).and_then(|index| oracle.lines().nth(index))
        .map(str::trim);
    let Some(line) = line else { return false; };
    let Some((cost, clause)) = line.split_once(": ") else { return false; };
    clause == expected
        && handler.pointer("/ability/oracle_line").and_then(Value::as_str) == Some(line)
        && handler.pointer("/ability/cost_text").and_then(Value::as_str) == Some(cost)
}

pub fn lower_targets(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetRequirement>> {
    if ctx.schema_version >= 6 && ctx.has_capability("stack.target.change.source_directed")
        && *schema == serde_json::json!({
            "categories":["spell"],"count":1,"predicate":"single_announced_stack_target",
            "types_any":["instant","sorcery"],"zones":["stack"]
        })
    {
        return Ok(vec![TargetRequirement::single_target_instant_or_sorcery()]);
    }
    if schema.get("graveyard_from_battlefield_this_turn").is_some() && schema.get("up_to").is_some() {
        return Err(LoweringError::native("optional graveyard arrivals require a declared group"));
    }
    if schema.get("attack_limit").is_some() {
        return Err(LoweringError::native("attack history needs one retained target group"));
    }
    if schema.get("excluded_player_seat").is_some() {
        let attested_cast_trigger = ctx.current_ability.is_some_and(|ability| {
            ability.event == "spell.cast" && ability.active_zone == "battlefield"
                && ability.has_capability("target.player.other_than_original_spell_caster")
                && ability.has_capability("target.revalidate_resolution")
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field": "caster_spell_number", "op": "eq", "value": 1
                }))
        });
        if ctx.schema_version >= 6 && attested_cast_trigger && schema == &serde_json::json!({
            "categories":["player"], "count":1,
            "excluded_player_seat":"$context.original_spell_caster", "zones":["player"]
        }) {
            return Ok(vec![TargetRequirement::PlayerOtherThanCastActor]);
        }
        return Err(LoweringError::native("excluded cast actor requires its exact first-spell trigger"));
    }
    if schema.get("shared_creature_type").is_some() {
        if ctx.schema_version < 6 || schema != &serde_json::json!({
            "categories":["card"],"count":2,"owner_relation":"you","shared_creature_type":true,
            "types_any":["creature"],"zones":["graveyard"]
        }) {
            return Err(LoweringError::native("shared creature type requires two own graveyard creature cards"));
        }
        return Ok(vec![TargetRequirement::shared_creature_return(); 2]);
    }
    if let Some(map) = schema.as_object()
        && map.get("kind").and_then(Value::as_str) == Some("object")
        && map.contains_key("max_targets")
    {
        return match_simple_target(ctx.schema_version, map).map(|target| vec![target])
            .ok_or_else(|| LoweringError::native("unsupported attacking object target"));
    }
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    let version = ctx.schema_version;
    if version >= 6 && super::context::is_spell_source(ctx)
        && ctx.has_capability("zone.single_owner_move.exiled_flashback_to_hand")
        && schema == &serde_json::json!({
            "categories": ["card"], "count": 1, "face_down": false,
            "keywords_all": ["flashback"], "owner_relation": "you", "zones": ["exile"]
        })
    {
        return Ok(vec![TargetRequirement::owned_exiled_flashback_card()]);
    }
    if version >= 6 && ctx.current_ability.is_some_and(
        super::triggers::entry_and_zone::death::is_flying_death_mana_return,
    ) && ctx.current_ability.and_then(|ability| ability.target_schema.as_ref()) == Some(schema)
    {
        return Ok(vec![TargetRequirement::below_death_mana_graveyard_creature()]);
    }
    if version >= 6 && super::instructions::zone_moves::reanimation_riders::is_chosen_type_finality(ctx)
        && schema == &serde_json::json!({
            "categories":["card"],"count":1,"owner_relation":"you",
            "predicate":"source_chosen_creature_type","types_any":["creature"],"zones":["graveyard"]
        })
    {
        return Ok(vec![TargetRequirement::source_chosen_type_graveyard_creature()]);
    }
    if version >= 6 && super::instructions::zone_moves::is_self_entry_spent_graveyard_return(ctx)
        && schema == &serde_json::json!({
            "categories": ["card"], "controller_relation": "you", "count": 1,
            "mana_value_max_source": "self_entry_mana_spent_total", "permanent_only": true,
            "types_none": ["creature", "land"], "zones": ["graveyard"]
        })
    {
        return Ok(vec![TargetRequirement::self_entry_spent_graveyard_card()]);
    }
    if source_attested_paid_damage_redirection_any_target(ctx, schema) {
        return Ok(vec![TargetRequirement::AnyTarget]);
    }
    if version >= 6 && exact_stack_x_target(schema) {
        return Ok(vec![TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX),
                ..ObjectPredicate::default()
            }),
        }]);
    }

    if map.contains_key("groups") && version >= 4 {
        if let Some(roles) = match_grouped_creature_damage_roles(version, map) {
            return Ok(roles);
        }
        let groups = lower_target_groups(ctx, schema)?;
        let mut expanded = Vec::new();
        for group in groups {
            if group.division_spec.is_none()
                && let TargetCount::Fixed(count) = group.count
                && count > 1
            {
                expanded.extend(std::iter::repeat_n(group.requirement, usize::from(count)));
            } else {
                expanded.push(group.requirement);
            }
        }
        return Ok(expanded);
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

// ---------------------------------------------------------------------------
// Modal schema lowering
// ---------------------------------------------------------------------------

fn commander_relic_sweep(node: &Value) -> bool {
    *node == serde_json::json!({
        "op":"damage_fixed_set", "source":"$source",
        "amount":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1},
        "groups":[{"kind":"permanents","controller_relation":"any","target_controller":null,
            "query":{"colorless":null,"colors_all":[],"colors_any":[],"controller":null,
                "exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"keywords_none":["flying"],"known_to_actor":null,
                "minimum_color_count":null,"owner":null,"state_predicate":null,"subtypes_all":[],"subtypes_any":[],
                "supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                "zones":["battlefield"]}}]
    })
}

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
    if ctx.schema_version >= 6
        && target_map.get("group_scope").and_then(Value::as_str) == Some("mode")
    {
        target_map.remove("group_scope");
    }
    let target_is_empty_groups = ctx.schema_version >= 5
        && target_map.len() == 1
        && target_map
            .get("groups")
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty);
    // A ranged clause must remain a declaration domain, not one mandatory slot.
    let raw = Value::Object(target_map);
    let (targets, target_groups) = if raw.as_object().is_some_and(Map::is_empty) || target_is_empty_groups {
        (vec![], vec![])
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [effect]
        if effect.get("fixed_target_role_damage").is_some())
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::instructions::modifiers_keywords::stat_changes_modify_multi::requires_modal_creature_modifier_group(&raw, effects)
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::instructions::zone_moves::bounce_bounce_multi::requires_ranged_bounce_group(&raw, effects)
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if super::instructions::zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(node))
    {
        (vec![], lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::exact_x_destruction_clause(&raw, effects)
    {
        let groups = lower_target_groups(ctx, &raw)?;
        if !matches!(groups.as_slice(), [g] if g.requirement.is_battlefield_object()
            && matches!(g.count, TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false })
            && g.division.is_none() && g.division_spec.is_none())
        {
            return Err(LoweringError::native("modal destruction requires exactly X permanents"));
        }
        (Vec::new(), groups)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if super::instructions::zone_moves::announced_move::is_modal_twice_x_graveyard_exile(node))
    {
        if raw != serde_json::json!({"categories":["card"], "zones":["graveyard"],"owner_relation":"any",
            "count_parameter":{"coefficient":2,"parameter":"x","schema_version":4,"selection":"up_to"}})
        {
            return Err(LoweringError::native("twice-X exile needs an unrestricted graveyard declaration"));
        }
        let groups = lower_target_groups(ctx, &raw)?;
        let [group] = groups.as_slice() else {
            return Err(LoweringError::native("twice-X exile needs one graveyard declaration"));
        };
        let TargetRequirement::Object { predicate } = &group.requirement else {
            return Err(LoweringError::native("twice-X exile needs the public graveyard object domain"));
        };
        let mut group = group.clone();
        group.requirement = TargetRequirement::AnyGraveyard {
            predicate: predicate.clone(), maximum_mana_value: None,
        };
        (vec![], vec![group])
    } else if ctx.schema_version >= 6
        && raw.get("same_owner").and_then(Value::as_bool) == Some(true)
        && matches!(effects.as_slice(), [node]
            if node.get("op").and_then(Value::as_str) == Some("exile_public_graveyard_targets"))
    {
        let groups = lower_target_groups(ctx, &raw)?;
        same_owner_graveyard_exile_slots(ctx, &effects[0], &[], &groups)?;
        (vec![], groups)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if node.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
            && node.get("cards").and_then(Value::as_str) == Some("$targets")
            && node.get("maximum_targets").and_then(Value::as_u64) == Some(2)
            && node.get("counter").and_then(Value::as_str) == Some("+1/+1"))
    {
        let groups = lower_target_groups(ctx, &raw)?;
        match groups.as_slice() {
            [group] if matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range {
                    minimum: 0, maximum: 2,
                })
                && effects[0].get("amount").and_then(Value::as_u64) == Some(1) => (vec![], groups),
            [group] if group.count == (TargetCount::Range { minimum: 1, maximum: 2 })
                && effects[0].get("amount") == Some(&serde_json::json!({
                    "kind": "split_two_counter_target_amount", "schema_version": 1
                })) => (vec![], groups),
            [group] if matches!(group.count, TargetCount::Fixed(_)) => {
                (lower_targets(ctx, &raw)?, vec![])
            }
            _ => return Err(LoweringError::native("unsupported modal counter distribution")),
        }
    } else {
        (lower_targets(ctx, &raw)?, vec![])
    };

    Ok(ModeBranch {
        mode_id: (ordinal - 1) as u16,
        targets,
        target_groups,
        effects: effects.clone(),
    })
}

/// Lower a bounded modal schema supporting `min_modes`/`max_modes`/`mode_count >= 1`
/// and optional `allow_repeat_modes` (schema v6+).
pub fn lower_mode_schema(ctx: &LoweringContext<'_>, schema: &Value) -> LoweringResult<ModeSchema> {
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
            "cast_mode_limit",
            "distinct_trigger_modes_this_turn_version",
            "optional_saga_death_modes_version",
        ],
        "native mode entry requires one declared mode from a bounded domain",
    )?;

    let distinct_trigger_modes_this_turn =
        match map.get("distinct_trigger_modes_this_turn_version") {
            None => false,
            Some(value) => {
                if ctx.schema_version < 6 {
                    return Err(LoweringError::native(
                        "distinct_trigger_modes_this_turn_version requires schema version 6+",
                    ));
                }
                let version = exact_u32(
                    value,
                    "modes.distinct_trigger_modes_this_turn_version",
                )?;
                if !(1..=4).contains(&version) {
                    return Err(LoweringError::native(
                        "unsupported distinct_trigger_modes_this_turn_version",
                    ));
                }
                true
            }
        };

    let optional_saga_death_modes = match map.get("optional_saga_death_modes_version") {
        None => false,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "optional_saga_death_modes_version requires schema version 6+",
                ));
            }
            let version = exact_u32(value, "modes.optional_saga_death_modes_version")?;
            if version != 1 {
                return Err(LoweringError::native(
                    "unsupported optional_saga_death_modes_version",
                ));
            }
            true
        }
    };

    let cast_mode_limit = match map.get("cast_mode_limit") {
        None => None,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "cast_mode_limit requires schema version 6+",
                ));
            }
            let limit_map = value
                .as_object()
                .ok_or_else(|| LoweringError::native("cast_mode_limit must be an object"))?;
            reject_unknown_keys(
                limit_map,
                &["condition", "schema_version"],
                "cast_mode_limit contains unknown fields",
            )?;
            let condition_raw = limit_map
                .get("condition")
                .ok_or_else(|| LoweringError::native("cast_mode_limit requires condition"))?;
            let condition_str = exact_str(condition_raw, "modes.cast_mode_limit.condition")?;
            let version_raw = limit_map.get("schema_version").ok_or_else(|| {
                LoweringError::native("cast_mode_limit requires schema_version")
            })?;
            let version = exact_u32(version_raw, "modes.cast_mode_limit.schema_version")?;
            let condition = match (condition_str, version) {
                ("controls_commander", 1) => CastModeLimitCondition::ControlsCommander,
                ("controls_wizard", 2) => CastModeLimitCondition::ControlsWizard,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported cast_mode_limit condition or schema_version",
                    ));
                }
            };
            Some(CastModeLimitSpec { condition })
        }
    };

    let legacy_repeatable_three = ctx.schema_version >= 6
        && map.get("allow_repeat_modes").is_none()
        && map.get("mode_count").and_then(Value::as_u64) == Some(1)
        && map.get("min_modes").and_then(Value::as_u64) == Some(1)
        && map.get("max_modes").and_then(Value::as_u64) == Some(3)
        && ctx.current_ability.is_some_and(|ability|
            ability.has_capability("casting.modal.fixed_repeatable_choices"));
    if legacy_repeatable_three && !ctx.current_ability.is_some_and(|ability| {
        ability.event == "resolve" && ability.active_zone == "stack"
            && !ctx.record.is_multiface()
            && ability.source_line().and_then(|line| line.checked_sub(1))
                .and_then(|line| ctx.record.oracle_text.lines().nth(line as usize))
                == Some("Choose three. You may choose the same mode more than once.")
    }) {
        return Err(LoweringError::native("repeatable-three modes lack the exact printed choice clause"));
    }
    let printed_repeatable_three = legacy_repeatable_three;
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

    let allow_repeat_modes = allow_repeat_modes || printed_repeatable_three;
    let count = if printed_repeatable_three {
        3
    } else {
        exact_u32(&map["mode_count"], "modes.mode_count")?
    };
    let min_modes = if printed_repeatable_three { 3 } else {
        match map.get("min_modes") {
            Some(value) => exact_u32(value, "modes.min_modes")?,
            None => count,
        }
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
    let optional_zero_min_allowed = ctx.schema_version >= 6 && !allow_repeat_modes;
    if !(2..=MAX_MODES_LIMIT).contains(&total)
        || (min_modes == 0 && !optional_zero_min_allowed)
        || max_modes < 1
        || max_modes > upper_limit
        || min_modes > max_modes
        || count < min_modes
        || count > max_modes
        || ((count != 1 || min_modes != max_modes) && ctx.schema_version < 6)
    {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }
    if distinct_trigger_modes_this_turn
        && (allow_repeat_modes
            || optional_saga_death_modes
            || cast_mode_limit.is_some()
            || count != 1
            || min_modes != 1
            || max_modes != 1)
    {
        return Err(LoweringError::native(
            "distinct_trigger_modes_this_turn_version requires non-repeating bounds mode_count=1, min_modes=1, max_modes=1",
        ));
    }
    if optional_saga_death_modes
        && (allow_repeat_modes
            || cast_mode_limit.is_some()
            || count != 0
            || min_modes != 0
            || max_modes != 1)
    {
        return Err(LoweringError::native(
            "optional_saga_death_modes_version requires non-repeating bounds mode_count=0, min_modes=0, max_modes=1",
        ));
    }
    if cast_mode_limit.is_some()
        && (allow_repeat_modes || count != 1 || min_modes != 1 || max_modes != 2)
    {
        return Err(LoweringError::native(
            "cast_mode_limit requires non-repeating bounds mode_count=1, min_modes=1, max_modes=2",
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

    let entwine_with_one_targeted_mode = ctx.schema_version >= 6
        && count == 1 && min_modes == 1 && max_modes == 2 && !allow_repeat_modes
        && branches.len() == 2
        && branches.iter().all(|branch| branch.targets.is_empty())
        && branches.iter().filter(|branch| !branch.target_groups.is_empty()).count() == 1
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.has_capability("casting.additional_cost.entwine_fixed_modes")
                && ability.cost_schema.as_ref().and_then(|cost| cost.pointer("/entwine/mode_ids"))
                    == Some(&serde_json::json!(["mode_1","mode_2"]))
        });
    let commander_relic_mode = ctx.schema_version >= 6
        && cast_mode_limit.as_ref().is_some_and(|limit| limit.condition == CastModeLimitCondition::ControlsCommander)
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.has_capability("choice.modal.commander_cast_both")
                && ability.has_capability("target.cardinality.mana_announced_x")
        })
        && matches!(branches.as_slice(), [sweep, relics]
            if sweep.targets.is_empty() && sweep.target_groups.is_empty()
                && matches!(sweep.effects.as_slice(), [node] if commander_relic_sweep(node))
                && relics.targets.is_empty() && matches!(relics.target_groups.as_slice(), [group]
                    if *group == TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Artifact, CardType::Enchantment], ..Default::default() },
                    }, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:true }))
                && matches!(relics.effects.as_slice(), [node] if
                    super::instructions::zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(node)));
    if branches.iter().any(|branch| !branch.target_groups.is_empty())
        && !entwine_with_one_targeted_mode && !commander_relic_mode
        && (min_modes != 1 || max_modes != 1 || allow_repeat_modes)
    {
        return Err(LoweringError::native("ranged counter modes require exactly one selected mode"));
    }
    Ok(ModeSchema {
        mode_count: count as u16,
        min_modes: min_modes as u16,
        // The producer's upper bound includes the paid Entwine alternative.
        // The runtime derives that bound from the paid cost receipt.
        max_modes: if entwine_with_one_targeted_mode { 1 } else { max_modes as u16 },
        allow_repeat_modes,
        distinct_trigger_modes_this_turn,
        cast_mode_limit,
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
    use crate::lowering::input::{CardProgram, CardRecord};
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
    fn legacy_modal_schema_requires_printed_three_and_repeated_modes() {
        use crate::lowering::input::AbilityIR;
        let (mut record, program) = test_ctx();
        record.oracle_text = "Choose three. You may choose the same mode more than once.
• Draw a card.
• Gain 1 life.
• Scry 1.".into();
        let mode = |effect| json!({"effects":[effect],"groups":[],"mechanics":["fixed"]});
        let schema = json!({"mode_count":1,"min_modes":1,"max_modes":3,"modes":{
            "mode_1":mode(json!({"op":"draw","count":1,"player":"$controller","private":true})),
            "mode_2":mode(json!({"op":"life","delta":1,"player":"$controller"})),
            "mode_3":mode(json!({"op":"scry","count":1,"player":"$controller"}))
        }});
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            provenance: json!({"source_span":{"line":1}}),
            capability_dependencies: vec!["casting.modal.fixed_repeatable_choices".into()],
            ..Default::default()
        };
        let check = |ability| {
            let mut context = LoweringContext::new(&record, &program, 6);
            context.current_ability = Some(ability);
            lower_mode_schema(&context, &schema)
        };
        let result = check(&ability).unwrap();
        assert!(result.allow_repeat_modes);
        assert_eq!((result.mode_count, result.min_modes, result.max_modes), (3,3,3));
        let mut wrong_line = ability.clone();
        wrong_line.provenance["source_span"]["line"] = json!(2);
        assert!(check(&wrong_line).is_err());
    }

    #[test]
    fn legacy_paid_redirection_uses_any_target_only_when_proven_by_the_printed_clause() {
        use crate::lowering::input::AbilityIR;
        let schema = json!({
            "zones":["player","battlefield"],"categories":["player","permanent"],
            "predicate":"player_or_creature_or_planeswalker","count":1
        });
        let clause = "The next 1 damage that would be dealt to this creature this turn is dealt to any target instead.";
        let oracle = format!("{{1}}{{W}}: {clause}");
        let (mut record, program) = test_ctx();
        record.oracle_text = oracle.clone();
        let mut ability = AbilityIR {
            event: "activate".into(), active_zone: "battlefield".into(),
            target_schema: Some(schema.clone()),
            capability_dependencies: vec!["damage.redirection.next_point_paid".into()],
            effects: vec![json!({"op":"create_damage_redirection","source":"$source","subject":"$source",
                "destination":"$target.0","maximum_damage":1})],
            handlers: vec![json!({"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,
                "ability":{"line_index":0,"oracle_line":oracle,"effect_text":clause,
                "cost_text":"{1}{W}","target_schema":schema}})],
            ..Default::default()
        };
        let check = |record: &CardRecord, ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_targets(&ctx, &schema).unwrap()
        };
        assert_eq!(check(&record, &ability), [TargetRequirement::AnyTarget]);
        record.oracle_text = record.oracle_text.replace("any target", "target creature or player");
        assert!(matches!(check(&record, &ability).as_slice(), [TargetRequirement::DamageableOrPlayer { predicate }]
            if !predicate.types_any.contains(&CardType::Battle)));
        record.oracle_text = oracle;
        ability.handlers[0]["ability"]["line_index"] = json!(1);
        assert_ne!(check(&record, &ability), [TargetRequirement::AnyTarget]);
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
            // `you` must fail closed until a runtime variant restricts targets to `actor`.
            let you_schema = json!({
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "you",
                "count": 1,
            });
            assert!(lower_targets(ctx, &you_schema).is_err());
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
            let env_groups =
                lower_target_groups(ctx, &v2_envelope).expect("allocation v2 envelope");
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
    fn modal_counters_preserve_the_announced_creature_range() {
        with_ctx(6, |ctx| {
            // Counter branches captured from Unbounded Potential and Abzan Charm.
            let mut schema = json!({
                "mode_count": 1,
                "modes": {
                    "mode_1": {
                        "effects": [
                            {
                                "amount": 1,
                                "cards": "$targets",
                                "counter": "+1/+1",
                                "maximum_targets": 2,
                                "op": "place_counters_on_targets",
                                "source": "$source"
                            }
                        ],
                        "groups": [
                            {
                                "categories": [
                                    "permanent"
                                ],
                                "id": "mode_1_target_1",
                                "types_any": [
                                    "creature"
                                ],
                                "up_to": 2,
                                "zones": [
                                    "battlefield"
                                ]
                            }
                        ],
                        "mechanics": [
                            "cr-122-counters",
                            "cr-115-targets"
                        ]
                    },
                    "mode_2": {
                        "categories": [
                            "permanent"
                        ],
                        "effects": [
                            {
                                "amount": {
                                    "kind": "split_two_counter_target_amount",
                                    "schema_version": 1
                                },
                                "cards": "$targets",
                                "counter": "+1/+1",
                                "maximum_targets": 2,
                                "op": "place_counters_on_targets",
                                "schema_version": 2,
                                "source": "$source"
                            }
                        ],
                        "max": 2,
                        "mechanics": [
                            "cr-122-counters",
                            "cr-115-targets",
                            "quantified-counter-target-set"
                        ],
                        "min": 1,
                        "types_any": [
                            "creature"
                        ],
                        "zones": [
                            "battlefield"
                        ]
                    }
                }
            });
            let modes = lower_mode_schema(ctx, &schema).unwrap();
            assert!(modes.branches.iter().all(|branch| branch.targets.is_empty()));
            assert_eq!(
                modes.branches[0].target_groups,
                vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2))]
            );
            assert_eq!(
                modes.branches[1].target_groups,
                vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
                    TargetCount::Range { minimum: 1, maximum: 2 })]
            );
            let mut wrong_fixed_amount = schema.clone();
            wrong_fixed_amount["modes"]["mode_1"]["effects"][0]["amount"] = json!(2);
            assert!(lower_mode_schema(ctx, &wrong_fixed_amount).is_err());
            schema["modes"]["mode_2"]["min"] = json!(0);
            assert!(lower_mode_schema(ctx, &schema).is_err());
        });
    }

    #[test]
    fn modal_creature_modifier_keeps_zero_and_one_target_minima() {
        with_ctx(6, |ctx| {
            for (fields, minimum) in [
                (json!({"up_to":2}),0),
                (json!({"min":1,"max":2}),1),
            ] {
                let mut second=json!({
                    "categories":["permanent"],"types_any":["creature"],"zones":["battlefield"],
                    "mechanics":["cr-115-targets","cr-611-continuous-effects"],
                    "effects":[{"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
                        "maximum_targets":2,"power":2,"toughness":0,"keywords":[],"schema_version":6}],
                });
                second.as_object_mut().unwrap().extend(fields.as_object().unwrap().clone());
                let schema=json!({"mode_count":1,"modes":{
                    "mode_1":{"groups":[],"effects":[{"op":"draw","count":1,"player":"$controller","private":true}],
                        "mechanics":["draw"]},
                    "mode_2":second,
                }});
                let modes=lower_mode_schema(ctx,&schema).unwrap();
                let branch=&modes.branches[1];
                assert!(branch.targets.is_empty());
                assert!(matches!(branch.target_groups.as_slice(),[group]
                    if group.count==(TargetCount::Range { minimum,maximum:2 })));
            }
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

            // Black Market Connections (1..=3 of 3) and Flash Thompson (1..=2 of 2).
            let bmc_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 3,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body,
                    "mode_3": mode_body
                }
            });
            let bmc = lower_mode_schema(ctx, &bmc_schema).expect("bmc schema");
            assert_eq!((bmc.min_modes, bmc.max_modes, bmc.allow_repeat_modes), (1, 3, false));

            let flash_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            let flash = lower_mode_schema(ctx, &flash_schema).expect("flash schema");
            assert_eq!((flash.min_modes, flash.max_modes, flash.allow_repeat_modes), (1, 2, false));
        });
        with_ctx(5, |ctx| {
            let mode_body = json!({
                "effects": [{"op": "draw", "count": 1}],
                "mechanics": ["cr-121-drawing"]
            });
            let var_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            assert!(lower_mode_schema(ctx, &var_schema).is_err());
        });
    }

    #[test]
    fn historical_player_targets_and_active_opponents_keep_their_qualifiers() {
        let mut raw = json!({"categories":["player"],"count":1,"player_relation":"any",
            "zones":["player"],"player_history":{"kind":"lost_life_this_turn"}});
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_targets(ctx,&raw).unwrap(), vec![TargetRequirement::PlayerLostLifeThisTurn]);
            raw["player_history"]["kind"] = json!("damaged_by_source_this_turn");
            assert_eq!(lower_targets(ctx,&raw).unwrap(), vec![TargetRequirement::PlayerDamagedBySourceThisTurn]);
            raw["player_history"]["extra"] = json!(false);
            assert!(lower_targets(ctx, &raw).is_err());
            let opponent = json!({"categories":["player"],"count":1,"player_relation":"opponent",
                "controller_relation":"active_player","zones":["player"]});
            assert_eq!(lower_targets(ctx, &opponent).unwrap(), vec![TargetRequirement::ActiveOpponent]);
            let mut attacking = json!({"attacking":true,"card_types":["creature"],"controller":"self",
                "exclude_source":true,"kind":"object","max_targets":1,"min_targets":1,"zone":"battlefield"});
            assert!(matches!(lower_targets(ctx,&attacking).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}] if predicate.exclude_source
                    && predicate.combat_state == Some(CombatStateFilter::Attacking)));
            attacking["max_targets"] = json!(2);
            assert!(lower_targets(ctx,&attacking).is_err());
        });
    }

    #[test]
    fn noncreature_stack_predicates_preserve_the_subject_of_the_filter() {
        let mut domain = json!({
            "categories":["ability"], "count":1, "predicate":"noncreature_ability_source",
            "source_exclusion":true, "zones":["stack"]
        });
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &domain).is_err()));
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackAbility { source_predicate:Some(p), .. }]
                    if p.exclude_source && p.types_none == [CardType::Creature]));
            domain["categories"] = json!(["spell","ability"]);
            assert!(lower_targets(ctx, &domain).is_err());
            domain["predicate"] = json!("ability_or_noncreature_spell");
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { exclude_self:true, predicate:Some(p) }]
                    if p.types_none == [CardType::Creature] && !p.exclude_source));
            domain["predicate"] = json!("stack_item_targets_only_one_permanent_or_player");
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { predicate:Some(p), .. }]
                    if p.target_predicate == Some(TargetPredicateFilter::SinglePermanentOrPlayerSubject)));
            domain["other"] = json!(true);
            assert!(lower_targets(ctx, &domain).is_err());
            let mut artifact = json!({"categories":["artifact"],"controller_relation":"you","count":1,
                "owner_relation":"you","source_exclusion":false,"zones":["graveyard"]});
            assert!(matches!(lower_targets(ctx, &artifact).unwrap().as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.target_predicate == Some(TargetPredicateFilter::PhysicalGraveyardArtifact)));
            artifact["owner_relation"] = json!("opponent");
            assert!(lower_targets(ctx, &artifact).is_err());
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
                lower_targets(ctx, &any_gy_opp)
                    .expect("any graveyard opponent")
                    .as_slice(),
                [TargetRequirement::AnyGraveyard {
                    maximum_mana_value: Some(3),
                    ..
                }]
            ));

            let exile_opp = json!({
                "zones": ["exile"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &exile_opp)
                    .expect("exile opponent")
                    .as_slice(),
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
    fn exact_stack_x_requires_excluded_source_and_stack_spell() {
        let mut schema = json!({
            "announced_mana_value_limit":{"comparison":"equal","parameter":"x","schema_version":8,
                "scope":"stack_spell"},
            "categories":["spell"],"count":1,"source_exclusion":true,"zones":["stack"]
        });
        with_ctx(6, |ctx| {
            let domain = lower_targets(ctx, &schema).unwrap();
            assert!(matches!(domain.as_slice(), [TargetRequirement::StackSpell {
                exclude_self: true, predicate: Some(p)
            }] if p.target_predicate == Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX)));
            schema["source_exclusion"] = json!(false);
            assert!(lower_targets(ctx, &schema).is_err());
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
            assert!(matches!(
                lower_targets(ctx, &combat_state).expect("attacking combat_state").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.combat_state == Some(CombatStateFilter::Attacking)
            ));

            let invalid_combat_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "defending",
                "count": 1
            });
            assert!(lower_targets(ctx, &invalid_combat_state).is_err());
        });
    }

    #[test]
    fn lowers_colors_any_power_bound_stack_filters_and_graveyard_qualifiers() {
        with_ctx(6, |ctx| {
            // colors_any on battlefield, graveyard, and stack
            let bf_colors = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colors_any": ["R", "B"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bf_colors).expect("bf colors_any"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        colors_any: vec![ManaColor::Black, ManaColor::Red],
                        ..ObjectPredicate::default()
                    }
                }]
            );

            let gy_colors = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "colors_any": ["B"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_colors).expect("gy colors_any").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.colors_any == vec![ManaColor::Black]
            ));

            // numeric_characteristic power bound on battlefield and graveyard
            let bf_power = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_most",
                    "value": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_power).expect("bf power bound").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.power == Some(_np_rules_native::game::artifacts::object_predicate::PowerBound::AtMost(2))
            ));

            let gy_power = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_most",
                    "value": 2
                },
                "up_to": 2
            });
            let gy_power_group = lower_target_group(ctx, &gy_power).expect("gy power bound");
            assert_eq!(gy_power_group.count, TargetCount::up_to(2));
            assert!(matches!(
                gy_power_group.requirement,
                TargetRequirement::OwnGraveyard { predicate, .. }
                    if predicate.power == Some(_np_rules_native::game::artifacts::object_predicate::PowerBound::AtMost(2))
            ));

            // stack spell filters: types_any, types_none, mana_value_max, colors_any, subtypes_any, characteristic_forms_any, up_to
            let stack_types = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_any": ["instant", "sorcery"],
                "controller_relation": "you",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_types).expect("stack types_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.controller == ControllerRelation::ContextController
                        && pred.types_any == vec![CardType::Instant, CardType::Sorcery]
            ));

            let stack_nonartifact = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_none": ["artifact"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_nonartifact).expect("stack types_none artifact").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_none == vec![CardType::Artifact]
            ));

            let stack_color_mv = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colors_any": ["R", "G"],
                "mana_value_max": 6,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_color_mv).expect("stack colors_any + mv").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colors_any == vec![ManaColor::Red, ManaColor::Green]
                        && pred.mana_value == Some(ManaValueFilter::AtMost(6))
            ));

            let stack_subtype = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "subtypes_any": ["spirit", "arcane"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_subtype).expect("stack subtypes_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.subtypes_any == vec!["arcane".to_string(), "spirit".to_string()]
            ));

            let stack_cf = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": [], "subtypes_any": ["aura"], "supertypes_any": [] }
                ],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_cf).expect("stack characteristic_forms_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.any_of.len() == 2
            ));

            let stack_up_to = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_any": ["creature", "planeswalker"],
                "source_exclusion": true,
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_up_to).expect("stack up_to").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_any == vec![CardType::Creature, CardType::Planeswalker]
            ));

            // graveyard qualifiers: subtypes_any, supertypes_any legendary, source_exclusion, characteristic_forms_any
            let gy_subtype = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "subtypes_any": ["zombie"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_subtype).expect("gy subtype + source_excl").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.subtypes_any == vec!["zombie".to_string()]
                        && predicate.exclude_source
            ));

            let gy_legendary = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "supertypes_any": ["legendary"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_legendary).expect("gy legendary").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.legendary == Some(true)
            ));

            let gy_cf = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["artifact", "creature"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": [], "subtypes_any": ["spacecraft"], "supertypes_any": [] }
                ],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_cf).expect("gy characteristic_forms_any").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.any_of.len() == 2
                        && predicate.types_any == vec![CardType::Creature, CardType::Artifact]
            ));

            let stack_or_bf = json!({
                "zones": ["stack", "battlefield"],
                "categories": ["spell", "permanent"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_or_bf).expect("stack or battlefield").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Stack, Zone::Battlefield]
            ));

            // Rejected adjacent cases (must fail closed)
            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "supertypes_any": ["legendary", "snow"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colors_any": ["C"],
                    "count": 1
                }),
                json!({
                    "zones": ["stack"],
                    "categories": ["spell", "ability"],
                    "types_any": ["instant"],
                    "source_exclusion": true,
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack ability targeting with source_exclusion is admitted on schema v6.
            let stack_ability_excl = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_ability_excl).expect("stack ability source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::Any
                    && predicate.exclude_source
            ));
        });
    }

    #[test]
    fn lowers_v6_colors_none_subtypes_none_supertypes_none_and_token() {
        with_ctx(6, |ctx| {
            let bf_colors_none = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colors_none": ["B", "W"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_colors_none).expect("bf colors_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.colors_none == vec![ManaColor::White, ManaColor::Black]
            ));

            let stack_colors_none = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colors_none": ["U"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_colors_none).expect("stack colors_none").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: false, predicate: Some(pred) }]
                    if pred.colors_none == vec![ManaColor::Blue]
            ));

            let bf_subtypes_none = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "subtypes_none": ["human"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_subtypes_none).expect("bf subtypes_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.subtypes_none == vec!["human".to_string()]
            ));

            let stack_subtypes_none = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "subtypes_none": ["arcane"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_subtypes_none).expect("stack subtypes_none").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: false, predicate: Some(pred) }]
                    if pred.subtypes_none == vec!["arcane".to_string()]
            ));

            let bf_nonlegendary = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "supertypes_none": ["legendary", "snow"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_nonlegendary).expect("bf supertypes_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.legendary == Some(false)
                        && predicate.supertypes_none == vec!["snow".to_string()]
            ));

            let bf_nontoken = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "token": false,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_nontoken).expect("bf nontoken").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.token == Some(false)
            ));

            let bf_token = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "token": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_token).expect("bf token").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.token == Some(true)
            ));

            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["land"],
                    "supertypes_any": ["basic"],
                    "supertypes_none": ["basic"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "supertypes_any": ["legendary"],
                    "supertypes_none": ["legendary"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "token": false,
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_all_14_combat_state_filters_and_rejects_invalid() {
        let all_cases = [
            ("attacking", CombatStateFilter::Attacking),
            ("blocking", CombatStateFilter::Blocking),
            (
                "attacking_or_blocking",
                CombatStateFilter::AttackingOrBlocking,
            ),
            ("nonattacking", CombatStateFilter::Nonattacking),
            ("attacking_alone", CombatStateFilter::AttackingAlone),
            ("unblocked_attacking", CombatStateFilter::UnblockedAttacking),
            ("blocked_attacking", CombatStateFilter::BlockedAttacking),
            ("blocking_source", CombatStateFilter::BlockingSource),
            ("blocked_by_source", CombatStateFilter::BlockedBySource),
            (
                "blocking_or_blocked_by_source",
                CombatStateFilter::BlockingOrBlockedBySource,
            ),
            ("attacking_actor", CombatStateFilter::AttackingActor),
            (
                "attacking_actor_or_planeswalker",
                CombatStateFilter::AttackingActorOrPlaneswalker,
            ),
            ("blocking_or_tapped", CombatStateFilter::BlockingOrTapped),
            ("attacking_or_tapped", CombatStateFilter::AttackingOrTapped),
        ];
        with_ctx(6, |ctx| {
            for (wire, expected) in all_cases {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "combat_state": wire,
                    "count": 1
                });
                assert!(
                    matches!(
                        lower_targets(ctx, &schema).expect(wire).as_slice(),
                        [TargetRequirement::Object { predicate }]
                            if predicate.combat_state == Some(expected)
                    ),
                    "mismatch for combat_state `{wire}`"
                );
            }

            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "combat_state": "defending",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "combat_state": "attacking",
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "attacking",
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn lowers_player_or_planeswalker_and_opponent_variant_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            let bare = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bare).expect("player_or_planeswalker"),
                vec![TargetRequirement::PlayerOrPlaneswalker]
            );

            let any_rel = json!({
                "zones": ["battlefield", "player"],
                "categories": ["permanent", "player"],
                "predicate": "player_or_planeswalker",
                "player_relation": "any",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &any_rel).expect("player_or_planeswalker any"),
                vec![TargetRequirement::PlayerOrPlaneswalker]
            );

            let opp = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "player_relation": "opponent",
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp).expect("opponent player_or_planeswalker"),
                vec![TargetRequirement::OpponentPlayerOrPlaneswalker]
            );

            let up_to = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "up_to": 2
            });
            let group = lower_target_group(ctx, &up_to).expect("up_to player_or_planeswalker");
            assert_eq!(group.count, TargetCount::up_to(2));
            assert_eq!(group.requirement, TargetRequirement::PlayerOrPlaneswalker);

            let rejected = [
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "player_relation": "you",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "player_relation": "each_opponent",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "controller_relation": "opponent",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn lowers_battlefield_state_predicate_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            let tapped_only = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "tapped": true },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &tapped_only).expect("tapped only").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(true) && predicate.state_predicate.is_none()
            ));

            let combined = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "tapped": false,
                    "entered_this_turn": true,
                    "has_any_counter": true,
                    "equipped": true,
                    "enchanted": false,
                    "attacking": null,
                    "blocking": null,
                    "attacking_or_blocking": null,
                    "modified": null,
                    "monstrous": null,
                    "face_down": null,
                    "goaded": null,
                    "counter_absence": null
                },
                "count": 1
            });
            let expected_combined = ObjectStatePredicate {
                equipped: Some(true),
                enchanted: Some(false),
                other_aura: false,
                goaded: None,
                modified: None,
                monstrous: None,
                face_down: None,
                suspended: None,
                entered_this_turn: Some(true),
                has_any_counter: Some(true),
                counter_absence: None,
                counter_minimum: None,
            };
            assert!(matches!(
                lower_targets(ctx, &combined).expect("combined state_predicate").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(false)
                        && predicate.state_predicate.as_ref() == Some(&expected_combined)
            ));

            let min_total = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "entered_this_turn": false,
                    "minimum_total_counter_count": 1
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &min_total).expect("min total counter count 1").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.has_any_counter) == Some(true)
            ));

            let named_counter = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "counter_name": "  +1/+1 ",
                    "minimum_counter_count": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &named_counter).expect("named counter minimum").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.counter_minimum.as_ref())
                        == Some(&CounterMinimumFilter {
                            counter_name: "+1/+1".to_string(),
                            minimum: 2,
                        })
            ));

            let wire_counter_min = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["planeswalker"],
                "state_predicate": {
                    "counter_minimum": {
                        "counter_name": "Loyalty",
                        "minimum": 3
                    }
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &wire_counter_min).expect("wire counter_minimum").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.counter_minimum.as_ref())
                        == Some(&CounterMinimumFilter {
                            counter_name: "loyalty".to_string(),
                            minimum: 3,
                        })
            ));

            let rejected = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "state_predicate": { "tapped": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {},
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "entered_this_turn": false },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "goaded": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "minimum_total_counter_count": 2 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "counter_name": "charge" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "minimum_counter_count": 1 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "counter_name": "charge", "minimum_counter_count": 0 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {
                        "has_any_counter": false,
                        "counter_name": "charge",
                        "minimum_counter_count": 1
                    },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {
                        "counter_minimum": { "counter_name": "charge", "minimum": 1 },
                        "counter_name": "charge",
                        "minimum_counter_count": 1
                    },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "future_flag": null },
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
            // state_predicate.attacking: true now lowers to CombatStateFilter::Attacking
            let attacking_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "attacking": true },
                "count": 1
            });
            let lowered_attacking = lower_targets(ctx, &attacking_state).unwrap();
            assert!(matches!(
                lowered_attacking.as_slice(),
                [TargetRequirement::Object { predicate: pred }] if pred.combat_state == Some(CombatStateFilter::Attacking)
            ));
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "tapped": true },
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn exact_color_and_aura_targets_reject_changed_scope_and_extra_keys() {
        let mut aura = json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
            "types_any":["enchantment"],"subtypes_any":["aura"],
            "aura_attachment":{"attached_type":"creature","attached_controller":"you","schema_version":1}});
        let mut mono = json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
                              "types_any":["creature"],"color_count_equal":1});
        with_ctx(5, |ctx| {
            assert!(lower_targets(ctx, &mono).is_err());
            assert!(lower_targets(ctx, &aura).is_err());
        });
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &aura).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}]
                if predicate.target_predicate == Some(TargetPredicateFilter::AuraOnControlledCreature)));
            aura["aura_attachment"]["other"] = json!(false);
            assert!(lower_targets(ctx, &aura).is_err());
            assert!(matches!(lower_targets(ctx, &mono).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}]
                if predicate.target_predicate == Some(TargetPredicateFilter::Monocolored)));
            mono["color_count_equal"] = json!(2);
            assert!(lower_targets(ctx, &mono).is_err());
            let gy = json!({"categories":["card"],"count":1,"zones":["graveyard"],"owner_relation":"you",
                "types_any":["instant","sorcery"],"color_count_equal":1});
            assert!(matches!(lower_targets(ctx, &gy).unwrap().as_slice(),
                [TargetRequirement::OwnGraveyard {predicate, ..}]
                if predicate.target_predicate == Some(TargetPredicateFilter::Monocolored)));
        });
    }

    #[test]
    fn lowers_w5_v6_target_predicate_fields_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            // keywords_none (flying, horsemanship)
            let no_flying = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "you",
                "types_all": ["creature"],
                "keywords_none": ["flying"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &no_flying).expect("keywords_none flying").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.keywords_none == vec![Keyword::Flying]
            ));

            let no_horsemanship = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "keywords_none": ["horsemanship"],
                "min": 1,
                "max": 2
            });
            assert!(matches!(
                lower_target_group(ctx, &no_horsemanship)
                    .expect("keywords_none horsemanship")
                    .requirement,
                TargetRequirement::Object { predicate }
                    if predicate.keywords_none == vec![Keyword::Horsemanship]
            ));

            // mana_value_min and mana_value on battlefield, graveyard, and stack
            let bf_mv_min = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "mana_value_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_mv_min).expect("bf mana_value_min").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.mana_value == Some(ManaValueFilter::AtLeast(2))
            ));

            let stack_mv_min = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "mana_value_min": 4,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_mv_min).expect("stack mana_value_min").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.mana_value == Some(ManaValueFilter::AtLeast(4))
            ));

            let stack_mv_eq = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "mana_value": 1,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_mv_eq).expect("stack mana_value eq").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.mana_value == Some(ManaValueFilter::Equal(1))
            ));

            let bf_mv_eq = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "mana_value": 1,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_mv_eq).expect("bf mana_value eq").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.mana_value == Some(ManaValueFilter::Equal(1))
            ));

            let gy_mv_min = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "mana_value_min": 3,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_mv_min).expect("gy mana_value_min").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
                    if predicate.mana_value == Some(ManaValueFilter::AtLeast(3))
            ));

            // color_count_min and colorless on battlefield, graveyard, and stack
            let bf_multicolored = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "color_count_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_multicolored).expect("bf color_count_min").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.minimum_color_count == Some(2)
            ));

            let gy_multicolored = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "color_count_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_multicolored).expect("gy color_count_min").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.minimum_color_count == Some(2)
            ));

            let bf_colorless = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colorless": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_colorless).expect("bf colorless").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.colorless == Some(true)
            ));

            let stack_colorless = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colorless": true,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_colorless).expect("stack colorless").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colorless == Some(true)
            ));

            // commander and owner="you" on battlefield
            let commander = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "commander": true,
                "owner_relation": "you",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &commander).expect("bf commander owner you").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.commander == Some(true)
                        && predicate.owner == Some(SeatRelation::ContextController)
            ));

            // creature/artifact boolean shorthands and owner alias
            let gy_artifact = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "artifact": true,
                "owner": "you",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_artifact).expect("gy artifact owner you").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_all == vec![CardType::Artifact]
            ));

            let bf_creature_owner = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "creature": true,
                "owner": "you",
                "min": 0,
                "max": 1
            });
            assert!(matches!(
                lower_target_group(ctx, &bf_creature_owner)
                    .expect("bf creature owner you")
                    .requirement,
                TargetRequirement::Object { predicate }
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.owner == Some(SeatRelation::ContextController)
            ));

            // another and exclude_source_incarnation
            let another = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "another": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &another).expect("another").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.exclude_source
            ));

            let excl_inc = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "exclude_source_incarnation": true,
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &excl_inc).expect("exclude_source_incarnation").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.exclude_source
            ));

            // support_source_context ("permanent" / "spell")
            let support = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "source_exclusion": true,
                "support_source_context": "permanent",
                "up_to": 2
            });
            let support_group = lower_target_group(ctx, &support).expect("support permanent");
            assert_eq!(support_group.count, TargetCount::up_to(2));
            assert!(matches!(
                support_group.requirement,
                TargetRequirement::Object { predicate } if predicate.exclude_source
            ));

            // exact V6 predicate presets
            let nonblue = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "nonblue_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &nonblue).expect("nonblue_spell").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colors_none == vec![ManaColor::Blue]
            ));

            let blue_instant = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "blue_instant_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &blue_instant).expect("blue_instant_spell").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_all == vec![CardType::Instant]
                        && pred.colors_all == vec![ManaColor::Blue]
            ));

            let not_attached = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "creature": true,
                "predicate": "not_source_attachment",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &not_attached).expect("not_source_attachment").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.exclude_attached_object
            ));

            let yojimbo = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "opponent",
                "predicate": "opponent_artifact_enchantment_or_tapped_creature",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &yojimbo).expect("yojimbo").as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if predicates.len() == 3
                        && predicates[0].types_all == vec![CardType::Artifact]
                        && predicates[1].types_all == vec![CardType::Enchantment]
                        && predicates[2].types_all == vec![CardType::Creature]
                        && predicates[2].tapped == Some(true)
            ));

            // redundant count == up_to
            let redundant = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "count": 2,
                "up_to": 2
            });
            assert_eq!(
                lower_target_group(ctx, &redundant)
                    .expect("count == up_to")
                    .count,
                TargetCount::up_to(2)
            );

            // distinct: true on target group
            let distinct_players = json!({
                "groups": [{
                    "id": "target_0",
                    "zones": ["player"],
                    "categories": ["player"],
                    "count": 2,
                    "distinct": true
                }]
            });
            let dp_groups = lower_target_groups(ctx, &distinct_players).expect("distinct players");
            assert_eq!(dp_groups[0].count, TargetCount::Fixed(2));
            assert!(dp_groups[0].globally_distinct);

            // target_counter_allocation envelope
            let counter_alloc = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 3
                }],
                "target_counter_allocation": {
                    "schema_version": 1,
                    "total": 3
                }
            });
            let ca_groups =
                lower_target_groups(ctx, &counter_alloc).expect("target_counter_allocation");
            assert_eq!(
                ca_groups[0].division_spec,
                Some(TargetDivision::fixed_counters(3))
            );

            // group_scope: "mode" inside modal branches
            let modal_group_scope = json!({
                "mode_count": 2,
                "min_modes": 2,
                "max_modes": 2,
                "modes": {
                    "mode_1": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "mode",
                        "groups": [{
                            "id": "target_0",
                            "zones": ["player"],
                            "categories": ["player"],
                            "count": 1
                        }]
                    },
                    "mode_2": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "mode",
                        "groups": []
                    }
                }
            });
            let ms = lower_mode_schema(ctx, &modal_group_scope).expect("group_scope mode");
            assert_eq!(ms.branches.len(), 2);
            assert_eq!(ms.branches[0].targets, vec![TargetRequirement::Player]);
            assert!(ms.branches[1].targets.is_empty());

            // The selection is a spell with an announced creature target, excluding itself.
            let mut targets_creature = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "spell_targets_creature_v1",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &targets_creature).unwrap(),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        target_predicate: Some(TargetPredicateFilter::StackItem(
                            _np_rules_native::game::artifacts::object_predicate::StackItemFilter::TargetsCreature,
                        )),
                        ..ObjectPredicate::default()
                    }),
                }]
            );
            targets_creature["categories"] = json!(["spell", "ability"]);

            // Rejections (fail closed)
            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_all": ["creature"],
                    "keywords_all": ["flying"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_all": ["creature"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value_min": 2,
                    "mana_value_max": 4,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value": 1,
                    "mana_value_min": 1,
                    "count": 1
                }),
                json!({
                    "zones": ["stack"],
                    "categories": ["spell"],
                    "mana_value": 1,
                    "mana_value_max": 2,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "color_count_min": 0,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "color_count_min": 6,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colorless": true,
                    "color_count_min": 1,
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "commander": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "owner": "you",
                    "owner_relation": "you",
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "creature": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "artifact": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "another": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "exclude_source_incarnation": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "support_source_context": "emblem",
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 1,
                    "up_to": 2
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 0,
                    "up_to": 0
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "predicate": "opponent_artifact_enchantment_or_tapped_creature",
                    "count": 1
                }),
                targets_creature,
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 2,
                    "distinct": false
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            let bad_group_scope = json!({
                "mode_count": 2,
                "min_modes": 2,
                "max_modes": 2,
                "modes": {
                    "mode_1": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "global",
                        "groups": []
                    },
                    "mode_2": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "groups": []
                    }
                }
            });
            assert!(lower_mode_schema(ctx, &bad_group_scope).is_err());

            // retain_controller + distinct_controllers in lower_targets reports distinct_controllers error
            let retain_ctrl = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "distinct_controllers": true,
                "retain_controller": true,
                "count_parameter": {
                    "schema_version": 2,
                    "parameter": "any_number",
                    "selection": "up_to"
                }
            });
            let err = lower_targets(ctx, &retain_ctrl)
                .expect_err("distinct_controllers in lower_targets");
            assert!(
                err.to_string().contains("distinct_controllers"),
                "unexpected error: {err}"
            );
        });

        // Schema v5 rejects all new v6 fields
        with_ctx(5, |ctx| {
            let v5_rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_all": ["creature"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value_min": 2,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colorless": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "commander": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 2,
                    "up_to": 2
                }),
            ];
            for bad in v5_rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7_basic_graveyard_types_none_opposing_same_owner_creature_cat_and_bf_gy() {
        with_ctx(6, |ctx| {
            // `basic` supertype in battlefield, graveyard, and characteristic_forms_any
            let nonbasic_land = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["land"],
                "supertypes_none": ["basic"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &nonbasic_land).expect("nonbasic land").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_any == vec![CardType::Land]
                        && predicate.supertypes_none == vec!["basic".to_string()]
            ));

            let basic_gy_land = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["land"],
                "supertypes_any": ["basic"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &basic_gy_land).expect("basic graveyard land").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_any == vec![CardType::Land]
                        && predicate.supertypes_all == vec!["basic".to_string()]
            ));

            let ray_of_ruin = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": ["land"], "subtypes_any": [], "supertypes_any": [], "supertypes_none": ["basic"] },
                    { "types_all": [], "subtypes_any": ["vehicle"], "supertypes_any": [] }
                ],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &ray_of_ruin).expect("ray of ruin").as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if predicates.len() == 3
                        && predicates[1].supertypes_none == vec!["basic".to_string()]
            ));

            // `types_none` in graveyard (v6+)
            let gy_noncreature_nonland = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_none": ["creature", "land"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_noncreature_nonland)
                    .expect("gy noncreature nonland")
                    .as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_none == vec![CardType::Land, CardType::Creature]
            ));

            let gy_nonland_perm_mv2 = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
                "types_none": ["land"],
                "mana_value_max": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_nonland_perm_mv2)
                    .expect("gy nonland permanent mv<=2")
                    .as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(2) }]
                    if predicate.types_none == vec![CardType::Land]
            ));

            // `opposing_controller` maps to Opponent on battlefield and stack (v6+)
            let opp_ctrl_bf = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "opposing_controller",
                "types_any": ["creature"],
                "types_none": ["artifact"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl_bf).expect("opposing_controller bf").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
                        && predicate.types_none == vec![CardType::Artifact]
            ));

            let opp_ctrl_stack = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opposing_controller",
                "types_any": ["instant", "sorcery"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl_stack).expect("opposing_controller stack").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.controller == ControllerRelation::Opponent
            ));

            // `same_owner: true` when at most 1 graveyard card is targeted (vacuous)
            let advocate = json!({
                "groups": [
                    {
                        "id": "clause_0",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "owner_relation": "opponent",
                        "same_owner": true,
                        "count": 1
                    },
                    {
                        "id": "clause_1",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1
                    }
                ]
            });
            let adv_groups = lower_target_groups(ctx, &advocate).expect("single-card same_owner");
            assert_eq!(adv_groups.len(), 2);
            assert!(matches!(
                &adv_groups[0].requirement,
                TargetRequirement::AnyGraveyard { predicate, .. }
                    if predicate.owner == Some(SeatRelation::Opponent)
            ));

            let single_up_to_same_owner = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "same_owner": true,
                "up_to": 1
            });
            assert!(lower_target_group(ctx, &single_up_to_same_owner).is_ok());

            // `categories: ["creature"]` alias on battlefield (v6+)
            let bf_cat_creature = json!({
                "zones": ["battlefield"],
                "categories": ["creature"],
                "controller_relation": "you",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_cat_creature).expect("battlefield creature category").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.types_all == vec![CardType::Creature]
                        && predicate.exclude_source
            ));

            // Multi-zone `[Battlefield, Graveyard]` object target (v6+)
            let daretti = json!({
                "zones": ["graveyard", "battlefield"],
                "categories": ["card", "permanent"],
                "types_any": ["artifact"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &daretti).expect("graveyard or battlefield artifact").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield, Zone::Graveyard]
                        && predicate.types_any == vec![CardType::Artifact]
            ));

            let taskmaster = json!({
                "zones": ["battlefield", "graveyard"],
                "categories": ["permanent", "card"],
                "types_any": ["creature"],
                "up_to": 1
            });
            let tm_group = lower_target_group(ctx, &taskmaster).expect("bf or gy creature up_to 1");
            assert_eq!(tm_group.count, TargetCount::up_to(1));
            assert!(matches!(
                tm_group.requirement,
                TargetRequirement::Object { predicate }
                    if predicate.zones == vec![Zone::Battlefield, Zone::Graveyard]
                        && predicate.types_any == vec![CardType::Creature]
            ));

            // Fail-closed rejections
            let rejected = [
                // multi-card same_owner must stay rejected
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "up_to": 2
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": true,
                    "count": 1
                }),
                // multi-zone rejects controller/owner/battlefield-only filters and mismatched pairs
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "controller_relation": "you",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "owner_relation": "you",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "combat_state": "attacking",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["card", "permanent"],
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "state_predicate": { "tapped": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "token": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "keywords_all": ["flying"],
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack + battlefield spell/permanent is admitted on v6+.
            let stack_or_bf = json!({
                "zones": ["stack", "battlefield"],
                "categories": ["spell", "permanent"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_or_bf).expect("stack or battlefield").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Stack, Zone::Battlefield]
            ));
        });

        // Schema v3 rejects v4+ `supertypes_none: ["basic"]`.
        with_ctx(3, |ctx| {
            let v3_bad = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["land"],
                "supertypes_none": ["basic"],
                "count": 1
            });
            assert!(
                lower_targets(ctx, &v3_bad).is_err(),
                "expected v3 rejection for {v3_bad}"
            );
        });
        // Schema v5 rejects all Wave 7 v6 additions
        with_ctx(5, |ctx| {
            let v5_rejected = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "you",
                    "types_none": ["land"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "types_any": ["artifact"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "count": 1
                }),
            ];
            for bad in v5_rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7o_face_down_attacking_player_targets_and_rejects_unrepresented() {
        with_ctx(6, |ctx| {
            // Kaust, Eyes of the Glade (ability:ab2): battlefield attacking face-down creature you control.
            let kaust = json!({
                "attacking": true,
                "categories": ["permanent"],
                "controller_relation": "you",
                "count": 1,
                "face_down": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &kaust).expect("kaust").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.types_any == vec![CardType::Creature]
                        && predicate.combat_state == Some(CombatStateFilter::Attacking)
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // state_predicate.face_down (true / false) on battlefield.
            for flag in [true, false] {
                let sp_fd = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "face_down": flag },
                    "count": 1
                });
                assert!(matches!(
                    lower_targets(ctx, &sp_fd).expect("state_predicate.face_down").as_slice(),
                    [TargetRequirement::Object { predicate }]
                        if predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(flag)
                ));
            }

            // Matching top-level face_down + state_predicate.face_down merges cleanly.
            let merged_fd = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "face_down": true,
                "state_predicate": { "face_down": true, "tapped": true },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &merged_fd).expect("merged face_down").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(true)
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // Item 3 player target verifications (draw_each_player / place_player_counters callers).
            let gleaming_splendor = json!({
                "groups": [{
                    "categories": ["player"],
                    "count": 2,
                    "distinct": true,
                    "id": "target_0",
                    "zones": ["player"]
                }]
            });
            let gs_groups =
                lower_target_groups(ctx, &gleaming_splendor).expect("gleaming splendor");
            assert_eq!(gs_groups.len(), 1);
            assert_eq!(gs_groups[0].requirement, TargetRequirement::Player);
            assert_eq!(gs_groups[0].count, TargetCount::Fixed(2));
            assert!(gs_groups[0].globally_distinct);

            let jace_any_players = json!({
                "categories": ["player"],
                "count_parameter": {
                    "parameter": "any_number",
                    "schema_version": 2,
                    "selection": "up_to"
                },
                "player_relation": "any",
                "zones": ["player"]
            });
            let jace_group = lower_target_group(ctx, &jace_any_players).expect("jace players");
            assert_eq!(jace_group.requirement, TargetRequirement::Player);
            assert_eq!(jace_group.count, TargetCount::AnyNumber { minimum: 0 });

            let bloodroot_ab2 = json!({
                "categories": ["player"],
                "count": 1,
                "player_relation": "opponent",
                "zones": ["player"]
            });
            assert_eq!(
                lower_targets(ctx, &bloodroot_ab2).expect("bloodroot ab2"),
                vec![TargetRequirement::OpponentPlayer]
            );

            let pistus_strike = json!({
                "categories": ["permanent"],
                "count": 1,
                "keywords_all": ["flying"],
                "types_all": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &pistus_strike).expect("pistus strike").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.keywords_all == vec![Keyword::Flying]
            ));

            // Item 2: distinct_controllers lowers cleanly via lower_target_groups, stays rejected in lower_targets.
            let grasp_of_fate = json!({
                "categories": ["permanent"],
                "controller_relation": "opponent",
                "count_parameter": {
                    "parameter": "any_number",
                    "schema_version": 2,
                    "selection": "up_to"
                },
                "distinct_controllers": true,
                "retain_controller": true,
                "types_none": ["land"],
                "zones": ["battlefield"]
            });
            let gof_group = lower_target_group(ctx, &grasp_of_fate).expect("grasp of fate group");
            assert!(gof_group.distinct_controllers);
            assert_eq!(gof_group.count, TargetCount::AnyNumber { minimum: 0 });
            assert!(lower_targets(ctx, &grasp_of_fate).is_err());

            let run_away_together = json!({
                "categories": ["permanent"],
                "count": 2,
                "distinct_controllers": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            let rat_group = lower_target_group(ctx, &run_away_together).expect("run away together");
            assert!(rat_group.distinct_controllers);
            assert_eq!(rat_group.count, TargetCount::Fixed(2));
            assert!(lower_targets(ctx, &run_away_together).is_err());

            // Ultimate Price's monocolored creature target has an exact native domain.
            let mut monocolored_creature = json!({
                "categories": ["permanent"], "color_count_equal": 1, "count": 1,
                "types_any": ["creature"], "zones": ["battlefield"]
            });
            assert_eq!(
                lower_targets(ctx, &monocolored_creature).unwrap(),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        target_predicate: Some(TargetPredicateFilter::Monocolored),
                        ..ObjectPredicate::default()
                    },
                }]
            );
            monocolored_creature["color_count_equal"] = json!(2);

            let exiled_card = json!({
                "categories": ["card"],
                "count": 1,
                "face_down": false,
                "zones": ["exile"]
            });
            assert_eq!(
                lower_targets(ctx, &exiled_card).unwrap(),
                vec![TargetRequirement::face_up_exiled_card()],
            );
            let mut face_down_exile = exiled_card;
            face_down_exile["face_down"] = json!(true);

            let rejected = [
                face_down_exile,
                // contradictory face_down
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "face_down": true,
                    "state_predicate": { "face_down": false },
                    "count": 1
                }),
                // invalid attacking forms
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "attacking": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "attacking": true,
                    "combat_state": "blocking",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "attacking": true,
                    "count": 1
                }),
                // Malformed target_player_graveyard_cards_v1 without same_owner still fails closed.
                json!({
                    "groups": [
                        { "categories": ["player"], "count": 1, "id": "player", "zones": ["player"] },
                        { "categories": ["card"], "id": "cards", "max": 4, "min": 0, "predicate": "target_player_graveyard_cards_v1", "zones": ["graveyard"] }
                    ],
                    "same_player_groups": [["player", "cards"]]
                }),
                // Item 1 grouped envelopes (no existing TargetGroup field)
                json!({
                    "globally_distinct": true,
                    "groups": [
                        { "categories": ["permanent"], "count": 1, "id": "first", "types_any": ["artifact", "creature"], "zones": ["battlefield"] },
                        { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                    ],
                    "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "unsupported_scope" }
                }),
                json!({
                    "activation_opponent_comparison": "unsupported_comparison",
                    "groups": [{ "categories": ["player"], "count": 1, "id": "opponent", "player_relation": "opponent", "zones": ["player"] }]
                }),
                json!({
                    "globally_distinct": true,
                    "groups": [{ "categories": ["card"], "id": "opponent_graveyard", "max": 1, "min": 0, "owner_relation": "opponent", "token": false, "types_any": ["creature"], "zones": ["graveyard"] }],
                    "opponent_graveyard_target_groups": true
                }),
                json!({
                    "groups": [{ "categories": ["player"], "count": 1, "id": "recipient", "player_relation": "opponent", "zones": ["player"] }],
                    "random_target": true
                }),
                // Item 2 unrepresented fields
                json!({ "categories": ["card"], "owner_relation": "any", "same_owner": true, "up_to": 2, "zones": ["graveyard"] }),
                json!({ "categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["enchantment"], "unique_controlled_rules_name": true, "zones": ["battlefield"] }),
                json!({ "categories": ["permanent"], "count": 1, "types_any": ["artifact", "enchantment"], "up_to": 1, "x_mana_value_max": true, "zones": ["battlefield"] }),
                monocolored_creature,
                // A mixed player/creature/planeswalker target requires exactly one slot.
                json!({ "categories": ["player", "permanent"], "count": 2, "predicate": "player_or_creature_or_planeswalker", "zones": ["player", "battlefield"] }),
            ];
            let player_creature_or_planeswalker = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_creature_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &player_creature_or_planeswalker).unwrap(),
                vec![TargetRequirement::DamageableOrPlayer {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature, CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                }]
            );
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack ability forms widened on schema v6 now lower directly to StackAbility.
            let triggered_you_excl = json!({
                "categories": ["ability"],
                "controller_relation": "you",
                "count": 1,
                "predicate": "triggered_ability",
                "source_exclusion": true,
                "zones": ["stack"]
            });
            assert!(matches!(
                lower_targets(ctx, &triggered_you_excl).expect("triggered ability you + source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Triggered,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::ContextController
                    && predicate.exclude_source
            ));
            let ability_excl = json!({
                "categories": ["ability"],
                "count": 1,
                "source_exclusion": true,
                "zones": ["stack"]
            });
            assert!(matches!(
                lower_targets(ctx, &ability_excl).expect("stack ability source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::Any
                    && predicate.exclude_source
            ));
        });

        // Schema v5 rejects new v6 attacking / face_down filters.
        with_ctx(5, |ctx| {
            for bad in [
                json!({
                    "attacking": true,
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "count": 1,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
                json!({
                    "categories": ["permanent"],
                    "count": 1,
                    "face_down": true,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
                json!({
                    "categories": ["permanent"],
                    "count": 1,
                    "state_predicate": { "face_down": true },
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
            ] {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7m_multi_zone_owner_seat_opposing_controller_and_inferred_categories() {
        with_ctx(6, |ctx| {
            // Eight-and-a-Half-Tails: spell or permanent
            let spell_or_perm = json!({
                "categories": ["spell", "permanent"],
                "count": 1,
                "zones": ["stack", "battlefield"]
            });
            assert_eq!(
                lower_targets(ctx, &spell_or_perm).expect("spell or permanent"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack, Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // battlefield or exile
            let bf_or_exile = json!({
                "categories": ["permanent", "card"],
                "count": 1,
                "zones": ["battlefield", "exile"]
            });
            assert_eq!(
                lower_targets(ctx, &bf_or_exile).expect("battlefield or exile"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield, Zone::Exile],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // stack, battlefield, or graveyard
            let three_zone = json!({
                "categories": ["spell", "permanent", "card"],
                "count": 1,
                "zones": ["stack", "battlefield", "graveyard"]
            });
            assert_eq!(
                lower_targets(ctx, &three_zone).expect("three-zone domain"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack, Zone::Battlefield, Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // Break Open: battlefield schema omitting redundant categories
            let break_open = json!({
                "controller_relation": "opponent",
                "count": 1,
                "face_down": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &break_open).expect("inferred battlefield permanent").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::Opponent
                        && predicate.types_any == vec![CardType::Creature]
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // Skullsnatcher: owner_seat "$context.target" in graveyard
            let skullsnatcher = json!({
                "categories": ["card"],
                "owner_relation": "any",
                "owner_seat": "$context.target",
                "up_to": 2,
                "zones": ["graveyard"]
            });
            let grp = lower_target_group(ctx, &skullsnatcher).expect("owner_seat target player");
            assert_eq!(grp.count, TargetCount::up_to(2));
            assert!(matches!(
                grp.requirement,
                TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }
                    if predicate.zones == vec![Zone::Graveyard]
                        && predicate.owner == Some(SeatRelation::TargetPlayer)
            ));

            // Reject invalid owner_seat
            let bad_owner_seat = json!({
                "categories": ["card"],
                "owner_relation": "any",
                "owner_seat": "$context.defending_player",
                "count": 1,
                "zones": ["graveyard"]
            });
            assert!(lower_targets(ctx, &bad_owner_seat).is_err());

            // source_exclusion: false is semantically equivalent to omitting source_exclusion
            let src_excl_false = json!({
                "categories": ["permanent"],
                "controller_relation": "you",
                "count": 1,
                "source_exclusion": false,
                "types_any": ["artifact"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &src_excl_false).expect("source_exclusion false").as_slice(),
                [TargetRequirement::Object { predicate }] if !predicate.exclude_source
            ));
        });

        // Schema v4 supports opposing_controller and basic/snow/world supertypes_none
        with_ctx(4, |ctx| {
            let dwarven_miner = json!({
                "categories": ["permanent"],
                "count": 1,
                "supertypes_none": ["basic"],
                "types_any": ["land"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &dwarven_miner).expect("dwarven miner nonbasic land").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.supertypes_none == vec!["basic".to_string()]
                        && predicate.types_any == vec![CardType::Land]
            ));

            let opp_ctrl = json!({
                "categories": ["permanent"],
                "controller_relation": "opposing_controller",
                "count": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl).expect("opposing_controller on v4").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
            ));
        });
    }

    #[test]
    fn lowers_w8b_fixed_count_expansion_stack_ability_and_controller_seat() {
        with_ctx(6, |ctx| {
            // 1. Petradon: fixed count: 2 land targets expand to 2 Object requirements
            //    matching linked_exile.rs `batch_departure_scope: "two_target_lands"`.
            let petradon = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["land"],
                "count": 2
            });
            let petradon_targets = lower_targets(ctx, &petradon).expect("petradon two lands");
            assert_eq!(petradon_targets.len(), 2);
            assert!(petradon_targets.iter().all(|t| {
                matches!(
                    t,
                    TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Battlefield]
                            && predicate.types_all == vec![CardType::Land]
                )
            }));

            // 2. StackAbility bare (Trickbind, Tishana's Tidebinder, Defabricate mode 2, Sublime Epiphany mode 2).
            let bare_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bare_ability).expect("bare stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: None,
                }]
            );

            // StackAbility: activated_ability & triggered_ability.
            let activated = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &activated).expect("activated stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: None,
                }]
            );
            let triggered = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "triggered_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &triggered).expect("triggered stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Triggered,
                    source_predicate: None,
                }]
            );

            // StackAbility: Abstruse Archaic (colorless_ability_source, you, exclude_source).
            let archaic = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "controller_relation": "you",
                "source_exclusion": true,
                "predicate": "colorless_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &archaic).expect("abstruse archaic").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::ContextController
                    && predicate.colorless == Some(true)
                    && predicate.exclude_source
            ));

            // StackAbility: Green Slime (artifact_or_enchantment_ability_source).
            let slime = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "artifact_or_enchantment_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &slime).expect("green slime").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact, CardType::Enchantment]
            ));

            // StackAbility: unknown predicate fails closed.
            let bad_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "unsupported_ability_predicate",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_ability).is_err());

            // 3. ObjectPredicate::controller_seat bindings on v6 battlefield.
            for (wire, expected) in [
                (
                    "$context.defending_player",
                    ControllerSeatBinding::DefendingPlayer,
                ),
                ("$context.target", ControllerSeatBinding::TargetPlayer),
                ("$context.player", ControllerSeatBinding::ContextPlayer),
            ] {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "controller_relation": "any",
                    "controller_seat": wire,
                    "count": 1
                });
                assert!(matches!(
                    lower_targets(ctx, &schema).expect("controller_seat").as_slice(),
                    [TargetRequirement::Object { predicate }]
                        if predicate.controller == ControllerRelation::Any
                            && predicate.controller_seat == Some(expected)
                ));
            }

            // controller_seat conflicts with non-any controller_relation, non-battlefield zone, or unknown binding.
            let conflict_ctrl = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "opponent",
                "controller_seat": "$context.target",
                "count": 1
            });
            assert!(lower_targets(ctx, &conflict_ctrl).is_err());
            let bad_zone = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "controller_seat": "$context.target",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_zone).is_err());
            let bad_binding = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_seat": "$context.other",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_binding).is_err());
        });

        // Schema v5 rejects StackAbility and controller_seat.
        with_ctx(5, |ctx| {
            let bare_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "count": 1
            });
            assert!(lower_targets(ctx, &bare_ability).is_err());
            let seat_schema = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_seat": "$context.defending_player",
                "count": 1
            });
            assert!(lower_targets(ctx, &seat_schema).is_err());
        });
    }

    #[test]
    fn lowers_w8j_stack_ability_predicates_and_fails_closed_on_missing_variants() {
        with_ctx(6, |ctx| {
            let activated_or_triggered = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_or_triggered_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &activated_or_triggered).expect("activated_or_triggered"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: None,
                }]
            );

            let activated_artifact = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &activated_artifact)
                    .expect("activated_artifact_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact]
            ));

            let artifact_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "artifact_ability_source",
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &artifact_ability)
                    .expect("artifact_ability_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact]
            ));

            let enchantment_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "enchantment_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &enchantment_ability)
                    .expect("enchantment_ability_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Enchantment]
            ));

            let broad_activated = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_creature_enchantment_land_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &broad_activated)
                    .expect("broad activated source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any
                        == vec![
                            CardType::Land,
                            CardType::Creature,
                            CardType::Artifact,
                            CardType::Enchantment,
                        ]
            ));

            // Divert targets a spell with one announced target.
            let mut single_announced_spell = json!({
                "zones": ["stack"], "categories": ["spell"],
                "predicate": "single_announced_stack_target", "count": 1,
            });
            assert_eq!(
                lower_targets(ctx, &single_announced_spell).unwrap(),
                vec![TargetRequirement::SingleTargetSpell]
            );
            single_announced_spell["categories"] = json!(["spell", "ability"]);

            use _np_rules_native::game::artifacts::object_predicate::StackItemFilter;
            assert!(matches!(lower_targets(ctx, &single_announced_spell).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { predicate: Some(p), .. }]
                    if p.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::SingleTarget))));
            let mut consign = json!({
                "zones": ["stack"],
                "categories": ["spell", "ability"],
                "predicate": "triggered_ability_or_colorless_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(lower_targets(ctx, &consign).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: Some(p) }]
                    if p.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::ColorlessOrTriggered))));
            consign["categories"] = json!(["spell"]);
            assert!(lower_targets(ctx, &consign).is_err());
            let drown_destroy = json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "types_any": ["creature"], "count": 1,
                "predicate": "mana_value_at_most_target_controller_graveyard",
            });
            assert!(matches!(lower_targets(ctx, &drown_destroy).unwrap().as_slice(),
                [TargetRequirement::Object { predicate: p }]
                    if p.types_any == [CardType::Creature]
                        && p.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostControllerGraveyard)));

            let mut mixed = json!({
                "zones": ["player", "battlefield"], "categories": ["player", "permanent"],
                "predicate": "damageable", "subtypes_none": ["dragon"], "count": 1
            });
            assert!(matches!(lower_targets(ctx, &mixed).unwrap().as_slice(),
                [TargetRequirement::DamageableOrPlayer { predicate }]
                    if predicate.types_any == [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                        && predicate.subtypes_none == ["dragon"]));
            mixed["predicate"] = json!("player_or_creature_or_planeswalker");
            assert!(lower_targets(ctx, &mixed).is_err());
            mixed.as_object_mut().unwrap().remove("subtypes_none");
            mixed["controller_relation"] = json!("opponent");
            assert!(matches!(lower_targets(ctx, &mixed).unwrap().as_slice(),
                [TargetRequirement::DamageableOrPlayer { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
                        && predicate.types_any == [CardType::Creature, CardType::Planeswalker]));
            // different_legendary_noncommander_ability_source now lowers to StackAbility
            let leg_noncmdr = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "different_legendary_noncommander_ability_source",
                "count": 1
            });
            let lowered_leg = lower_targets(ctx, &leg_noncmdr).unwrap();
            assert!(matches!(
                lowered_leg.as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(pred),
                }] if pred.legendary == Some(true) && pred.commander == Some(false)
            ));
        });

        // Schema v5 rejects newly wired stack ability predicates and damage_history.
        with_ctx(5, |ctx| {
            let activated_artifact = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_source",
                "count": 1
            });
            assert!(lower_targets(ctx, &activated_artifact).is_err());
            let damage_history = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "damage_history": { "kind": "was_dealt_damage" },
                "count": 1
            });
            assert!(lower_targets(ctx, &damage_history).is_err());
        });
    }

    #[test]
    fn lowers_all_damage_history_filters_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            for (wire, expected) in [
                ("was_dealt_damage", DamageHistoryFilter::WasDealtDamage),
                (
                    "dealt_damage_to_actor",
                    DamageHistoryFilter::DealtDamageToActor,
                ),
                ("dealt_damage", DamageHistoryFilter::DealtDamage),
            ] {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": wire },
                    "count": 1
                });
                assert!(
                    matches!(
                        lower_targets(ctx, &schema).expect("damage_history").as_slice(),
                        [TargetRequirement::Object { predicate }]
                            if predicate.damage_history == Some(expected)
                    ),
                    "mismatch for damage_history `{wire}`"
                );
            }
            for invalid in [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "unknown_kind" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage", "extra": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": "was_dealt_damage",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage" },
                    "count": 1
                }),
            ] {
                assert!(lower_targets(ctx, &invalid).is_err(), "expected err for {invalid}");
            }
        });
    }

    #[test]
    fn announced_x_ceiling_preserves_artifact_creature_enchantment_union() {
        let mut raw=json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
            "types_any":["artifact","creature","enchantment"],"announced_mana_value_limit":{
                "schema_version":1,"comparison":"at_most","parameter":"x"
            }});
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx,&raw).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if
                    predicate.types_any.contains(&CardType::Artifact)
                    && predicate.types_any.contains(&CardType::Creature)
                    && predicate.types_any.contains(&CardType::Enchantment)
                    && predicate.types_any.len() == 3
                    && predicate.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostAnnouncedX)));
            raw["types_any"] = json!(["artifact","creature","land"]);
            assert!(lower_targets(ctx,&raw).is_err());
        });
    }

    #[test]
    fn entwine_retains_one_ranged_target_branch_alongside_the_untargeted_branch() {
        use crate::lowering::input::AbilityIR;
        let exact = json!({"mode_count":1,"min_modes":1,"max_modes":2,"modes":{
            "mode_1":{"effects":[{"op":"place_counters_on_targets","cards":"$targets",
                "counter":"+1/+1","maximum_targets":2,"amount":1,"source":"$source"}],
                "groups":[{"id":"mode_1_target_1","categories":["permanent"],
                    "zones":["battlefield"],"types_any":["creature"],"up_to":2}],
                "mechanics":["cr-122-counters","cr-115-targets"]},
            "mode_2":{"effects":[{"op":"proliferate","proliferate_order_version":1}],
                "groups":[],"mechanics":["proliferate"]}
        }});
        let (record,program)=test_ctx();
        let mut ability=AbilityIR {
            event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
            capability_dependencies:vec!["casting.additional_cost.entwine_fixed_modes".into()],
            cost_schema:Some(json!({"entwine":{"schema_version":1,"mode_ids":["mode_1","mode_2"],
                "mana":{"B":0,"C":0,"G":0,"GENERIC":3,"R":0,"U":0,"W":1}}})),
            ..Default::default()
        };
        let lower=|ability:&AbilityIR,payload:&Value| {
            let mut ctx=LoweringContext::new(&record,&program,6);
            ctx.current_ability=Some(ability);
            lower_mode_schema(&ctx,payload)
        };
        let modes=lower(&ability,&exact).unwrap();
        assert_eq!((modes.mode_count,modes.min_modes,modes.max_modes),(1,1,1));
        assert_eq!(modes.branches[0].target_groups[0].count,
            TargetCount::Range { minimum: 0, maximum: 2 });
        let mut oversized = exact.clone();
        oversized["modes"]["mode_1"]["groups"][0]["up_to"] = json!(3);
        assert!(lower(&ability, &oversized).is_err());
        assert!(modes.branches[1].targets.is_empty() && modes.branches[1].target_groups.is_empty());
        let mut missing_mechanics = exact.clone();
        missing_mechanics["modes"]["mode_1"].as_object_mut().unwrap().remove("mechanics");
        assert!(lower(&ability,&missing_mechanics).is_err());
        ability.cost_schema.as_mut().unwrap()["entwine"]["mode_ids"]=json!(["mode_2","mode_1"]);
        assert!(lower(&ability,&exact).is_err());
    }

    #[test]
    fn outside_owners_hand_target_requires_exact_stack_spell_envelope() {
        let mut source = json!({
            "categories":["spell"],"count":1,"zones":["stack"],"source_exclusion":true,
            "predicate":"spell_from_outside_hand",
        });
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx,&source).unwrap().as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(predicate) }]
                    if predicate.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::NotCastFromOwnersHand))));
            source["categories"] = json!(["spell","ability"]);
            assert!(lower_targets(ctx,&source).is_err());
        });
    }

    #[test]
    fn combined_stat_creature_targets_keep_and_or_and_sum_distinct() {
        use _np_rules_native::game::artifacts::object_predicate::{PowerBound, ToughnessBound};
        let make = |stat: &str, comparison: &str, value: i32| serde_json::json!({
            "zones":["battlefield"], "categories":["permanent"], "count":1, "types_any":["creature"],
            "numeric_characteristic":{"characteristic":stat,"comparison":comparison,"value":value}
        });
        let mut both = make("power_and_toughness", "equal", 1);
        let mut either = make("power_or_toughness", "at_least", 4);
        let mut sum = make("total_power_and_toughness", "at_most", 5);
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &both).is_err()));
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &both).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.equal_power_toughness
                    && predicate.power == Some(PowerBound::AtLeast(1))
                    && predicate.toughness == Some(ToughnessBound::AtMost(1))));
            assert!(matches!(lower_targets(ctx, &either).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.any_of.len() == 2
                    && predicate.any_of[0].power == Some(PowerBound::AtLeast(4))
                    && predicate.any_of[1].toughness == Some(ToughnessBound::AtLeast(4))));
            assert!(matches!(lower_targets(ctx, &sum).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.target_predicate ==
                    Some(TargetPredicateFilter::TotalPowerAndToughnessAtMost(5))));
            let at_most = make("power_or_toughness", "at_most", 1);
            assert!(matches!(lower_targets(ctx, &at_most).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.any_of.len() == 2
                    && predicate.any_of[0].power == Some(PowerBound::AtMost(1))
                    && predicate.any_of[1].toughness == Some(ToughnessBound::AtMost(1))));
            both["numeric_characteristic"]["value"] = json!(true);
            either["numeric_characteristic"]["comparison"] = json!("equal");
            sum["numeric_characteristic"]["extra"] = json!(0);
            for invalid in [both, either, sum] {
                assert!(lower_targets(ctx, &invalid).is_err());
            }
        });
    }

    #[test]
    fn lowers_suspended_toughness_and_equal_power_toughness_targets() {
        use _np_rules_native::game::artifacts::object_predicate::ToughnessBound;

        with_ctx(6, |ctx| {
            let direct_toughness = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "toughness": { "at_least": 4 },
                "equal_power_toughness": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &direct_toughness)
                    .expect("direct toughness and equal_power_toughness")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.toughness == Some(ToughnessBound::AtLeast(4))
                        && predicate.equal_power_toughness
            ));

            let numeric_toughness = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "toughness",
                    "comparison": "at_most",
                    "value": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &numeric_toughness)
                    .expect("numeric_characteristic toughness")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.toughness == Some(ToughnessBound::AtMost(2))
                        && predicate.power.is_none()
            ));

            let suspended_target = json!({
                "zones": ["exile"],
                "categories": ["card"],
                "types_any": ["creature"],
                "state_predicate": {
                    "suspended": true
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &suspended_target)
                    .expect("suspended state_predicate")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.suspended) == Some(true)
            ));
        });
    }

    #[test]
    fn attack_and_cycling_groups_preserve_nonconstant_counts() {
        let mut attack = json!({"categories":["permanent"],"zones":["battlefield"],
            "types_any":["creature"],"attack_limit":{"kind":"opponents_attacked_this_turn","schema_version":1},
            "count_parameter":{"schema_version":2,"parameter":"any_number","selection":"up_to"}});
        let mut cycling = json!({"categories":["card"], "zones":["graveyard"], "owner_relation":"you",
            "max_count":null,"min_count":0,"has_cycling_ability":true,
            "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]});
        with_ctx(5, |ctx| assert!(lower_target_group(ctx,&attack).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_target_group(ctx,&attack).unwrap(), TargetGroup::attack_history_creatures(false));
            assert!(lower_targets(ctx,&attack).is_err());
            attack["controller_relation"] = json!("you");
            assert_eq!(lower_target_group(ctx,&attack).unwrap(), TargetGroup::attack_history_creatures(true));
            attack["attack_limit"]["schema_version"] = json!(2);
            assert!(lower_target_group(ctx,&attack).is_err());
            assert_eq!(lower_target_group(ctx,&cycling).unwrap().count, TargetCount::AnyNumber {minimum:0});
            cycling["owner_relation"] = json!("any");
            assert!(lower_target_group(ctx,&cycling).is_err());
        });
    }

    #[test]
    fn shared_creature_type_is_an_exact_own_graveyard_pair() {
        let mut raw = json!({"categories":["card"],"count":2,"owner_relation":"you",
            "shared_creature_type":true,"types_any":["creature"],"zones":["graveyard"]});
        with_ctx(5, |ctx| assert!(lower_targets(ctx,&raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_targets(ctx,&raw).unwrap(),vec![TargetRequirement::shared_creature_return();2]);
            raw["owner_relation"] = json!("opponent");
            assert!(lower_targets(ctx,&raw).is_err());
        });
    }

    #[test]
    fn graveyard_exile_group_preserves_owner_and_count() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "zones":["graveyard"], "categories":["card"], "owner_relation":"any",
                "same_owner":true, "up_to":3
            });
            let group = lower_target_group(ctx, &schema).unwrap();
            assert_eq!(group, TargetGroup::same_owner_graveyard_cards(3));
            assert!(lower_targets(ctx, &schema).is_err());
        });
    }

    #[test]
    fn modal_graveyard_exile_keeps_the_optional_same_owner_group() {
        with_ctx(6, |base| {
            let ability = crate::lowering::input::AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                ..Default::default()
            };
            let ctx = LoweringContext { current_ability: Some(&ability), ..*base };
            let mut branch = json!({
                "categories":["card"],"owner_relation":"any","same_owner":true,"up_to":3,
                "zones":["graveyard"],"mechanics":["exile"],
                "effects":[{"op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":3}]
            });
            let lowered = lower_mode_entry(&ctx, 2, &branch).unwrap();
            assert!(lowered.targets.is_empty());
            assert_eq!(lowered.target_groups, [TargetGroup::same_owner_graveyard_cards(3)]);
            branch["effects"][0]["maximum_targets"] = json!(2);
            assert!(lower_mode_entry(&ctx, 2, &branch).is_err());
        });
    }

    #[test]
    fn mana_value_limits_never_drop_the_announced_x_binding() {
        with_ctx(6, |ctx| {
            for (mut schema, limit) in [
                (
                    json!({"categories":["permanent"],"zones":["battlefield"],
                           "count":1,"types_any":["artifact"],"types_none":["creature"]}),
                    json!({"parameter":"x","comparison":"equal","schema_version":3,
                           "scope":"noncreature_artifact"}),
                ),
                (
                    json!({"categories":["card"],"zones":["graveyard"],
                           "count":1,"owner_relation":"any","types_any":["creature"]}),
                    json!({"parameter":"x","comparison":"equal","schema_version":1,
                           "scope":"public_graveyard_creature"}),
                ),
                (
                    json!({"categories":["permanent"],"zones":["battlefield"],
                           "count":1,"types_any":["creature"]}),
                    json!({"parameter":"x","comparison":"at_most","schema_version":1}),
                ),
            ] {
                schema["announced_mana_value_limit"] = limit;
                schema["announced_mana_value_limit"]["unrecognized"] = json!(true);
                assert!(lower_target_group(ctx, &schema).is_err());
                assert!(lower_targets(ctx, &schema).is_err());
            }
        });
    }

    #[test]
    fn recent_graveyard_creatures_preserve_range_and_reject_false_history() {
        let mut raw = json!({"categories":["card"], "zones":["graveyard"], "owner_relation":"you",
            "token":false, "types_any":["creature"], "up_to":4, "graveyard_from_battlefield_this_turn":true});
        with_ctx(5, |ctx| assert!(lower_target_group(ctx, &raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_target_group(ctx, &raw).unwrap(), TargetGroup::own_recent_graveyard_creatures());
            assert!(lower_targets(ctx, &raw).is_err());
            raw["token"] = json!(true);
            assert!(lower_target_group(ctx, &raw).is_err());
            raw["token"] = json!(false);
            raw["graveyard_from_battlefield_this_turn"] = json!(false);
            assert!(lower_target_group(ctx, &raw).is_err());
        });
    }

    #[test]
    fn validates_same_owner_graveyard_domain_and_fails_closed_without_runtime_carrier() {
        // Same-owner positive: typed validation captures `same_owner: true` on v6
        // single-zone graveyard domains without conflating owner with controller.
        let any_up_to_2 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "any",
            "same_owner": true,
            "up_to": 2
        });
        let domain = validate_object_domain(6, any_up_to_2.as_object().unwrap(), true, true)
            .expect("v6 graveyard same_owner up_to 2 validates");
        assert!(domain.same_owner);
        assert!(!domain.distinct_controllers);
        assert_eq!(domain.count, TargetCount::up_to(2));
        assert!(matches!(
            &domain.requirement,
            TargetRequirement::Object { predicate }
                if predicate.zones == vec![Zone::Graveyard]
                    && predicate.owner.is_none()
                    && predicate.controller == ControllerRelation::Any
        ));

        let opp_fixed_2 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "opponent",
            "same_owner": true,
            "count": 2
        });
        let opp_domain = validate_object_domain(6, opp_fixed_2.as_object().unwrap(), true, true)
            .expect("v6 opponent graveyard same_owner count 2 validates");
        assert!(opp_domain.same_owner);
        assert!(!opp_domain.distinct_controllers);
        assert_eq!(opp_domain.count, TargetCount::Fixed(2));
        assert!(matches!(
            &opp_domain.requirement,
            TargetRequirement::AnyGraveyard { predicate, .. }
                if predicate.zones == vec![Zone::Graveyard]
                    && predicate.owner == Some(SeatRelation::Opponent)
                    && predicate.controller == ControllerRelation::Any
        ));

        let range_0_3 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "any",
            "same_owner": true,
            "min": 0,
            "max": 3
        });
        let range_domain = validate_object_domain(6, range_0_3.as_object().unwrap(), true, true)
            .expect("v6 graveyard same_owner range 0..=3 validates");
        assert!(range_domain.same_owner);
        assert_eq!(
            range_domain.count,
            TargetCount::Range {
                minimum: 0,
                maximum: 3
            }
        );

        with_ctx(6, |ctx| {
            // Vacuous single-target `same_owner: true` continues to lower cleanly.
            let single_card = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "same_owner": true,
                "count": 1
            });
            assert!(lower_target_group(ctx, &single_card).is_ok());
            assert!(lower_targets(ctx, &single_card).is_ok());

            let single_up_to = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "same_owner": true,
                "up_to": 1
            });
            assert!(lower_target_group(ctx, &single_up_to).is_ok());

            // Multi-card `same_owner: true` lowers into `TargetGroup { same_owner: true }`,
            // while flat `lower_targets` still rejects multi-card `same_owner`.
            for multi in [&any_up_to_2, &opp_fixed_2, &range_0_3] {
                let group = lower_target_group(ctx, multi)
                    .expect("multi-card same_owner lowers into TargetGroup::same_owner");
                assert!(
                    group.same_owner,
                    "lowered group must preserve same_owner for {multi}"
                );
                assert!(
                    lower_targets(ctx, multi).is_err(),
                    "flat lower_targets must reject multi-card same_owner: {multi}"
                );
            }

            // Cross-owner / non-graveyard / controller-conflation negatives.
            let invalid_domains = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "controller_relation": "you",
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "distinct_controllers": true,
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["exile"],
                    "categories": ["card"],
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "same_owner": true,
                    "count": 2
                }),
            ];
            for bad in invalid_domains {
                assert!(
                    validate_object_domain(6, bad.as_object().unwrap(), true, true).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });

        // Malformed refusal: non-boolean, false, unknown owner_relation, and pre-v6.
        let malformed = [
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": false,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": "true",
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": 1,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": null,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": "yes",
                    "count": 1
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "teammate",
                    "same_owner": true,
                    "count": 2
                }),
            ),
            (
                5,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "count": 1
                }),
            ),
        ];
        for (version, bad) in malformed {
            assert!(
                validate_object_domain(version, bad.as_object().unwrap(), true, true).is_err(),
                "expected v{version} refusal for {bad}"
            );
        }
    }

    #[test]
    fn announced_x_limits_check_exact_scope_and_comparison() {
        let schemas = [
            (json!({"categories":["permanent"],"count":1,"types_any":["artifact"],
                    "types_none":["creature"],"zones":["battlefield"],
                    "announced_mana_value_limit":{"comparison":"equal","parameter":"x",
                    "schema_version":3,"scope":"noncreature_artifact"}}),
                TargetPredicateFilter::ManaValueEqualsAnnouncedX),
            (json!({"categories":["card"],"count":1,"types_any":["creature"],
                    "owner_relation":"you","zones":["graveyard"],
                    "announced_mana_value_limit":{"comparison":"at_most","parameter":"x",
                    "schema_version":2,"scope":"own_graveyard_creature"}}),
                TargetPredicateFilter::ManaValueAtMostAnnouncedX),
        ];
        for (schema, expected) in schemas {
            with_ctx(5, |ctx| assert!(lower_targets(ctx, &schema).is_err()));
            with_ctx(6, |ctx| {
                let targets = lower_targets(ctx, &schema).unwrap();
                assert!(matches!(targets.as_slice(),
                    [TargetRequirement::Object { predicate }]
                    | [TargetRequirement::OwnGraveyard { predicate, .. }]
                        if predicate.target_predicate == Some(expected)));
                for (key, value) in [
                    ("parameter", json!("y")),
                    ("comparison", json!("less_than")),
                    ("scope", json!("artifact_or_creature")),
                    ("extra", json!(true)),
                ] {
                    let mut bad = schema.clone();
                    bad["announced_mana_value_limit"][key] = value;
                    assert!(lower_targets(ctx, &bad).is_err());
                }
                let mut conflict = schema.clone();
                conflict["mana_value_max"] = json!(1);
                assert!(lower_targets(ctx, &conflict).is_err());
            });
        }
    }

    #[test]
    fn grouped_target_envelope_extra_keys_fail_closed_without_runtime_support() {
        with_ctx(6, |ctx| {
            let unsupported_envelopes = [
                // P37 / Ma7b12e9894e25c: Ravenous Gigantotherium (`etb-divided-damage-per-controller-power-v1`)
                json!({
                    "groups": [{
                        "id": "creatures",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "min": 0,
                        "max": 0,
                        "distinct": true
                    }],
                    "etb_divided_damage_per_controller_power_schema_version": 1
                }),
                // Deferred: Witch Hunt (`random_target`)
                json!({
                    "groups": [{
                        "id": "recipient",
                        "zones": ["player"],
                        "categories": ["player"],
                        "player_relation": "opponent",
                        "count": 1
                    }],
                    "random_target": true
                }),
            ];
            for schema in unsupported_envelopes {
                let err = lower_target_groups(ctx, &schema).unwrap_err();
                assert_eq!(
                    err.message,
                    "unsupported grouped target schema envelope",
                    "unexpected error for {schema}"
                );
            }

            let opposing = json!({
                "opponent_graveyard_target_groups": true,
                "globally_distinct": true,
                "groups": [{
                    "id": "opponent_graveyard", "zones": ["graveyard"], "categories": ["card"],
                    "types_any": ["creature"], "token": false, "owner_relation": "opponent",
                    "min": 0, "max": 1,
                }],
            });
            let role_error = "per-opponent reanimation requires its exact mandatory entry and optional graveyard roles";
            assert_eq!(lower_target_groups(ctx, &opposing).unwrap_err().message, role_error);
            let mut ability = crate::lowering::input::AbilityIR {
                event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
                trust_level: "trusted".into(),
                provenance: json!({"template_id":"opponent-graveyard-targeted-entry-v1"}),
                capability_dependencies: [
                    "target.revalidate_resolution", "target.set.one_per_player",
                    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                    "zone.change.destination_replacement", "zone.move.fixed_public_set",
                    "zone.reanimate.opponent_graveyard_target_groups",
                ].into_iter().map(str::to_owned).collect(),
                effects: vec![json!({"op":"choose_option", "cards":"$targets", "player":"$controller",
                    "opponent_graveyard_trigger_return":1})],
                target_schema: Some(opposing.clone()),
                ..Default::default()
            };
            {
                let framed = LoweringContext { current_ability: Some(&ability), ..*ctx };
                let groups = lower_target_groups(&framed, &opposing).unwrap();
                assert_eq!(groups, [TargetGroup::opposing_graveyard_creatures_per_owner()]);
                let [group] = groups.as_slice() else { unreachable!() };
                assert_eq!(group.count, TargetCount::AnyNumber { minimum: 0 });
                assert!(group.distinct_controllers && group.globally_distinct);
                assert!(matches!(&group.requirement, TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }
                    if predicate.zones == [Zone::Graveyard] && predicate.owner == Some(SeatRelation::Opponent)
                        && predicate.types_any == [CardType::Creature] && predicate.token == Some(false)));
                for (field, value) in [("min", json!(1)), ("owner_relation", json!("any"))] {
                    let mut wrong = opposing.clone();
                    wrong["groups"][0][field] = value;
                    assert_eq!(lower_target_groups(&framed, &wrong).unwrap_err().message, role_error);
                }
            }
            ability.event = "resolve".into();
            let framed = LoweringContext { current_ability: Some(&ability), ..*ctx };
            assert_eq!(lower_target_groups(&framed, &opposing).unwrap_err().message, role_error);

            // W9B: Legerdemain & Role Reversal (`shared_permanent_type_pair`)
            let legerdemain = json!({
                "globally_distinct": true,
                "groups": [
                    { "categories": ["permanent"], "count": 1, "id": "first", "types_any": ["artifact", "creature"], "zones": ["battlefield"] },
                    { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                ],
                "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "artifact_or_creature" }
            });
            let leg_groups = lower_target_groups(ctx, &legerdemain).expect("Legerdemain");
            assert_eq!(leg_groups.len(), 2);
            assert!(leg_groups[0].globally_distinct && leg_groups[1].globally_distinct);
            assert_eq!(
                leg_groups[1].shared_permanent_type_group,
                Some(SharedPermanentTypeLink {
                    group: TargetGroupId(0),
                    scope: SharedPermanentTypeScope::ArtifactOrCreature,
                })
            );

            let role_reversal = json!({
                "globally_distinct": true,
                "groups": [
                    { "categories": ["permanent"], "count": 1, "id": "first", "zones": ["battlefield"] },
                    { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                ],
                "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "permanent" }
            });
            let rr_groups = lower_target_groups(ctx, &role_reversal).expect("Role Reversal");
            assert_eq!(
                rr_groups[1].shared_permanent_type_group,
                Some(SharedPermanentTypeLink {
                    group: TargetGroupId(0),
                    scope: SharedPermanentTypeScope::Permanent,
                })
            );

            // W9B: Keeper cycle (`activation_opponent_comparison`)
            let keeper_dead = json!({
                "activation_opponent_comparison": "two_fewer_creature_cards",
                "groups": [
                    { "id": "opponent", "zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1 },
                    { "id": "creature", "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"], "colors_none": ["B"], "retain_controller": true }
                ],
                "same_player_groups": [["opponent", "creature"]]
            });
            let kd_groups = lower_target_groups(ctx, &keeper_dead).expect("Keeper of the Dead");
            assert_eq!(
                kd_groups[0].activation_opponent_comparison,
                Some(ActivationOpponentComparison::TwoFewerCreatureCards)
            );
            assert_eq!(kd_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(kd_groups[1].activation_opponent_comparison, None);

            let keeper_light = json!({
                "activation_opponent_comparison": "more_life",
                "groups": [{ "id": "opponent", "zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1 }]
            });
            let kl_groups = lower_target_groups(ctx, &keeper_light).expect("Keeper of the Light");
            assert_eq!(
                kl_groups[0].activation_opponent_comparison,
                Some(ActivationOpponentComparison::MoreLife)
            );
        });
    }

    #[test]
    fn mode_schema_rejects_untracked_chosen_this_turn_key_v6() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "mode_count": 1,
                "exclude_chosen_this_turn": true,
                "modes": {
                    "1": {
                        "effects": [{"op": "gain_life", "amount": 2}],
                        "mechanics": ["cr-119-life"]
                    },
                    "2": {
                        "effects": [{"op": "create_token", "name": "Treasure"}],
                        "mechanics": ["cr-111-tokens"]
                    }
                }
            });
            let err = lower_mode_schema(ctx, &schema).unwrap_err();
            assert_eq!(
                err.message,
                "native mode entry requires one declared mode from a bounded domain"
            );
        });
    }

    #[test]
    fn lowers_cast_mode_limit_and_rejects_invalid_envelopes() {
        let mode_body = json!({
            "effects": [{"op": "draw", "count": 1}],
            "mechanics": ["cr-121-drawing"]
        });
        with_ctx(6, |ctx| {
            let cmd = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            let lowered_cmd = lower_mode_schema(ctx, &cmd).expect("controls_commander v1");
            assert_eq!(
                lowered_cmd.cast_mode_limit,
                Some(CastModeLimitSpec {
                    condition: CastModeLimitCondition::ControlsCommander,
                })
            );

            let wiz = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_wizard", "schema_version": 2},
                "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
            });
            let lowered_wiz = lower_mode_schema(ctx, &wiz).expect("controls_wizard v2");
            assert_eq!(
                lowered_wiz.cast_mode_limit,
                Some(CastModeLimitSpec {
                    condition: CastModeLimitCondition::ControlsWizard,
                })
            );

            for bad in [
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 2},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_wizard", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_dragon", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1, "extra": true},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 3,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "allow_repeat_modes": true,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }
        });
        with_ctx(5, |ctx| {
            let cmd = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &cmd).is_err());
        });
    }

    #[test]
    fn lowers_distinct_trigger_modes_and_optional_zero_min_modes() {
        let mode_body = json!({
            "effects": [{"op": "draw", "count": 1}],
            "mechanics": ["cr-121-drawing"]
        });
        with_ctx(6, |ctx| {
            for v in 1..=4 {
                let distinct = json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": v,
                    "modes": {
                        "mode_1": mode_body,
                        "mode_2": mode_body,
                        "mode_3": mode_body
                    }
                });
                let lowered = lower_mode_schema(ctx, &distinct).expect("distinct trigger modes");
                assert!(lowered.distinct_trigger_modes_this_turn);
                assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (1, 1, 1));
            }
            for bad in [
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": 5,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 1,
                    "allow_repeat_modes": true,
                    "distinct_trigger_modes_this_turn_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }

            // Optional zero-min: choose up to one / choose any number / Satsuki marker.
            let up_to_one = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            let lowered = lower_mode_schema(ctx, &up_to_one).expect("up to one");
            assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (0, 0, 1));
            assert!(!lowered.distinct_trigger_modes_this_turn);

            let any_num = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 3,
                "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
            });
            let lowered = lower_mode_schema(ctx, &any_num).expect("any number");
            assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (0, 0, 3));

            let satsuki = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "optional_saga_death_modes_version": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &satsuki).is_ok());

            // Reject globally_distinct, legal_mode_counts, and zero-min with repeat.
            for bad in [
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 3,
                    "globally_distinct": true,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "legal_mode_counts": [0, 2],
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "allow_repeat_modes": true,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "optional_saga_death_modes_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }
        });
        with_ctx(5, |ctx| {
            let distinct = json!({
                "mode_count": 1, "min_modes": 1, "max_modes": 1,
                "distinct_trigger_modes_this_turn_version": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &distinct).is_err());
            let up_to_one = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &up_to_one).is_err());
        });
    }

    #[test]
    fn lowers_same_player_groups_envelope_and_rejects_malformed_pairs() {
        with_ctx(6, |ctx| {
            // Yosei, the Morning Star
            let yosei = json!({
                "groups": [
                    {
                        "id": "target_0",
                        "zones": ["player"],
                        "categories": ["player"],
                        "player_relation": "any",
                        "count": 1
                    },
                    {
                        "id": "target_1",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "up_to": 5
                    }
                ],
                "same_player_groups": [["target_0", "target_1"]]
            });
            let yosei_groups = lower_target_groups(ctx, &yosei).expect("yosei same_player_groups");
            assert_eq!(yosei_groups.len(), 2);
            assert_eq!(yosei_groups[0].same_player_group, None);
            assert_eq!(yosei_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(yosei_groups[1].count, TargetCount::up_to(5));

            // Goblin Welder
            let welder = json!({
                "groups": [
                    {
                        "id": "battlefield_artifact",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["artifact"],
                        "count": 1
                    },
                    {
                        "id": "graveyard_artifact",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "types_any": ["artifact"],
                        "count": 1
                    }
                ],
                "same_player_groups": [["battlefield_artifact", "graveyard_artifact"]]
            });
            let welder_groups =
                lower_target_groups(ctx, &welder).expect("goblin welder same_player_groups");
            assert_eq!(welder_groups.len(), 2);
            assert_eq!(welder_groups[0].same_player_group, None);
            assert_eq!(welder_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(welder_groups[1].count, TargetCount::Fixed(1));

            // Dwell on the Past lowers cleanly with same_owner + same_player_group binding.
            let dwell = json!({
                "groups": [
                    {"id": "player", "zones": ["player"], "categories": ["player"], "count": 1},
                    {
                        "id": "cards",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "min": 0,
                        "max": 4,
                        "predicate": "target_player_graveyard_cards_v1",
                        "same_owner": true
                    }
                ],
                "same_player_groups": [["player", "cards"]]
            });
            let dwell_groups = lower_target_groups(ctx, &dwell).expect("dwell target groups");
            assert_eq!(dwell_groups.len(), 2);
            assert_eq!(dwell_groups[0].requirement, TargetRequirement::Player);
            assert!(dwell_groups[1].same_owner);
            assert_eq!(dwell_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(dwell_groups[1].count, TargetCount::Range { minimum: 0, maximum: 4 });
            assert!(matches!(
                &dwell_groups[1].requirement,
                TargetRequirement::Object { predicate }
                    if predicate.zones == vec![Zone::Graveyard] && predicate.target_predicate.is_none()
            ));

            // w9_target_predicate single-target v6 schemas lower to typed TargetPredicateFilter variants.
            for (schema, expected_filter) in [
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_controller_controls_island", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::ControllerControlsIsland,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "controller_three_pirate_damage_v1", "types_none": ["land"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::ControllerThreePirateDamageThisTurn,
                ),
                (
                    json!({"categories": ["card"], "count": 1, "owner_relation": "any", "predicate": "current_turn_milled_land", "types_any": ["land"], "zones": ["graveyard"]}),
                    TargetPredicateFilter::CurrentTurnMilled,
                ),
                (
                    json!({"categories": ["card"], "count": 1, "owner_relation": "opponent", "predicate": "current_turn_library_arrival", "types_any": ["artifact", "creature"], "zones": ["graveyard"]}),
                    TargetPredicateFilter::CurrentTurnLibraryArrival,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_with_activated_tap_cost", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::HasActivatedTapCost,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_power_at_most_controlled_islands", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::PowerAtMostActorIslands,
                ),
            ] {
                let reqs = lower_targets(ctx, &schema).expect("w9 target predicate should lower");
                assert_eq!(reqs.len(), 1);
                let pred = match &reqs[0] {
                    TargetRequirement::Object { predicate }
                    | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
                    other => panic!("unexpected requirement: {other:?}"),
                };
                assert_eq!(pred.target_predicate, Some(expected_filter));
            }

            // Malformed same_player_groups fail closed.
            let base_groups = json!([
                {"id": "a", "zones": ["player"], "categories": ["player"], "count": 1},
                {"id": "b", "zones": ["battlefield"], "categories": ["permanent"], "count": 1},
                {"id": "c", "zones": ["graveyard"], "categories": ["card"], "count": 1}
            ]);
            for bad_pairs in [
                json!([]),
                json!([["a"]]),
                json!([["a", "missing"]]),
                json!([["a", "a"]]),
                json!([["b", "a"]]),
                json!([["a", "c"], ["b", "c"]]),
                json!([["a", "b"], ["a", "b"]]),
            ] {
                let schema = json!({
                    "groups": base_groups,
                    "same_player_groups": bad_pairs
                });
                assert!(
                    lower_target_groups(ctx, &schema).is_err(),
                    "expected rejection for same_player_groups={bad_pairs}"
                );
            }
        });

        // Schema v5 rejects same_player_groups.
        with_ctx(5, |ctx| {
            let schema = json!({
                "groups": [
                    {"id": "target_0", "zones": ["player"], "categories": ["player"], "count": 1},
                    {"id": "target_1", "zones": ["battlefield"], "categories": ["permanent"], "count": 1}
                ],
                "same_player_groups": [["target_0", "target_1"]]
            });
            assert!(lower_target_groups(ctx, &schema).is_err());
        });
    }
}

#[cfg(test)]
#[test]
fn modal_paid_groups_preserve_commander_choice_and_any_graveyard() {
    use crate::lowering::input::{AbilityIR, CardRecord, CardProgram};
    let record = CardRecord::default();
    let program = CardProgram::default();
    for (commander, schema, caps) in [
        (true, serde_json::from_str::<Value>(r#"
            {"cast_mode_limit":{"condition":"controls_commander","schema_version":1},"max_modes":2,"min_modes":1,"mode_count":
            1,"modes":{"mode_1":{"effects":[{"amount":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":
            1},"groups":[{"controller_relation":"any","kind":"permanents","query":{"colorless":null,"colors_all":[],"colors_any":
            [],"controller":null,"exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],"excluded_types":
            [],"include_phased_out":false,"keywords_all":[],"keywords_none":["flying"],"known_to_actor":null,"minimum_color_count":
            null,"owner":null,"state_predicate":null,"subtypes_all":[],"subtypes_any":[],"supertypes_all":[],"tapped":
            null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":null}],
            "op":"damage_fixed_set","source":"$source"}],"groups":[],"mechanics":["declared-effect-amount","cr-120-damage"]},
            "mode_2":{"effects":[{"announced_target_count":true,"cards":"$target_group.target","maximum_targets":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"op":"destroy_targets"}],"group_scope":"mode","groups":
            [{"categories":["permanent"],"count_parameter":{"parameter":"x","schema_version":1,"selection":"up_to"},"id":
            "target","types_any":["artifact","enchantment"],"zones":["battlefield"]}],"mechanics":["destroy","cr-115-targets",
            "mana-announced-target-set"]}}}
            "#).unwrap(), ["choice.modal.commander_cast_both", "choice.modal.fixed_nonrepeating", "damage.amount.positive", "damage.batch.fixed_set", "damage.result.multitype_permanent", "damage.source.stack_current_or_lki", "permanent.destroy.effect", "quantity_expression.declared_effect_amount", "resolution.effect.fixed_homogeneous_target_set", "target.cardinality.mana_announced_x", "target.permanent.characteristic_predicate", "target.revalidate_resolution"].into_iter().map(String::from).collect()),
        (false, serde_json::from_str::<Value>(r#"
            {"mode_count":1,"modes":{"mode_1":{"categories":["permanent"],"count":1,"effects":[{"card":"$target.0","op":
            "modify_stats_until_end_of_turn","power":{"coefficient":-1,"kind":"cast_x_effect_amount","schema_version":
            1},"toughness":{"coefficient":-1,"kind":"cast_x_effect_amount","schema_version":1}},{"delta":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"op":"life","player":"$controller"}],"mechanics":["declared-effect-amount",
            "fixed-effect-clause-sequence","cr-611-continuous-effects","cr-115-targets","cr-119-life"],"types_any":["creature"],
            "zones":["battlefield"]},"mode_2":{"categories":["card"],"count_parameter":{"coefficient":2,"parameter":"x",
            "schema_version":4,"selection":"up_to"},"effects":[{"announced_target_count":true,"cards":"$targets","maximum_targets":
            {"coefficient":2,"kind":"cast_x_effect_amount","schema_version":2},"op":"exile_public_graveyard_targets"}],
            "mechanics":["exile","fixed-public-zone-move","cr-115-targets","mana-announced-target-set","announced-x-shrink-life-or-graveyard-exile-modal"],
            "owner_relation":"any","zones":["graveyard"]}}}
            "#).unwrap(), ["card.exile.public_graveyard", "choice.modal.announced_x_shrink_life_or_graveyard_exile", "choice.modal.fixed_one", "continuous.resolution.fixed_characteristics_until_end_of_turn", "life.change.effect", "quantity_expression.declared_effect_amount", "resolution.effect.fixed_homogeneous_target_set", "resolution.effect_sequence.fixed_clauses", "target.cardinality.mana_announced_x", "target.revalidate_resolution"].into_iter().map(String::from).collect()),
    ] {
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), target_schema: Some(schema),
            capability_dependencies: caps, ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_mode_schema(&ctx, ability.target_schema.as_ref().unwrap())
        };
        let result = lower(&ability).unwrap();
        assert_eq!(result.max_modes, if commander { 2 } else { 1 });
        let group = &result.branches[1].target_groups[0];
        assert_eq!(group.count, TargetCount::AnnouncedX {
            minimum: 0, coefficient: if commander { 1 } else { 2 }, up_to: true,
        });
        if commander {
            assert!(matches!(group.requirement, TargetRequirement::Object { .. }));
            ability.target_schema.as_mut().unwrap()["cast_mode_limit"]["condition"] =
                serde_json::json!("controls_wizard");
            ability.target_schema.as_mut().unwrap()["cast_mode_limit"]["schema_version"] =
                serde_json::json!(2);
        } else {
            assert!(matches!(group.requirement, TargetRequirement::AnyGraveyard { .. }));
            ability.target_schema.as_mut().unwrap()["modes"]["mode_2"]["owner_relation"] =
                serde_json::json!("you");
        }
        assert!(lower(&ability).is_err());
    }
}
