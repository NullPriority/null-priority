//! Shared JSON, clause, shell, subscription, and scalar/field parsing helpers for triggers.

use _np_rules_native::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ManaValueFilter, ObjectPredicate};
use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{Cardinality, InterveningCondition, SourceRoster, Subscription, Timing, UsageLimit};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};
use super::super::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;
use super::super::predicates::{parse_card_type, parse_color, parse_keyword};

use super::{COVERAGE_BATCH, COVERAGE_FRAGMENT, COVERAGE_INTERVENING};

pub(super) fn json_exact_eq(actual: &Value, expected: &Value) -> bool {
    match (actual, expected) {
        (Value::Null, Value::Null) => true,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Number(a), Value::Number(b)) => {
            if let (Some(ai), Some(bi)) = (a.as_i64(), b.as_i64()) {
                ai == bi
            } else if let (Some(au), Some(bu)) = (a.as_u64(), b.as_u64()) {
                au == bu
            } else if let (Some(af), Some(bf)) = (a.as_f64(), b.as_f64()) {
                a.is_f64() && b.is_f64() && af == bf
            } else {
                false
            }
        }
        (Value::String(a), Value::String(b)) => a == b,
        (Value::Array(a), Value::Array(b)) => {
            a.len() == b.len() && a.iter().zip(b).all(|(l, r)| json_exact_eq(l, r))
        }
        (Value::Object(a), Value::Object(b)) => {
            a.len() == b.len()
                && b.iter()
                    .all(|(k, v)| a.get(k).is_some_and(|av| json_exact_eq(av, v)))
        }
        _ => false,
    }
}

pub(super) fn all_exact(clauses: &[&Value], expected: &[Value]) -> bool {
    if clauses.len() != expected.len() {
        return false;
    }
    let mut used = vec![false; clauses.len()];
    for target in expected {
        let matched = clauses
            .iter()
            .enumerate()
            .position(|(idx, clause)| !used[idx] && json_exact_eq(clause, target));
        match matched {
            Some(idx) => used[idx] = true,
            None => return false,
        }
    }
    true
}

pub(super) fn exact_i32_value(value: &Value) -> Option<i32> {
    let raw = value.as_i64()?;
    i32::try_from(raw).ok()
}

pub(super) fn exact_nonneg_i32_value(value: &Value) -> Option<i32> {
    let raw = exact_i32_value(value)?;
    (raw >= 0).then_some(raw)
}

pub(super) fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

pub(super) fn condition_opt(ability: &AbilityIR) -> Option<&Value> {
    non_null_opt(&ability.event_condition)
}

pub(super) fn controller_clause() -> Value {
    json!({"field": "controller", "op": "eq", "value": "$source.controller"})
}

pub(super) fn source_object_clause() -> Value {
    json!({"field": "card", "op": "eq", "value": "$source.ref"})
}

pub(super) fn is_atom<'a>(node: &'a Value, field: &str, operator: &str) -> Option<&'a Value> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) {
        return None;
    }
    if map.get("field")?.as_str()? == field && map.get("op")?.as_str()? == operator {
        map.get("value")
    } else {
        None
    }
}

pub(super) fn flatten_conjuncts<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    if map.len() == 1
        && let Some(all_val) = map.get("all")
    {
        if depth == 0 {
            return false;
        }
        let Some(children) = all_val.as_array() else {
            return false;
        };
        if children.is_empty() {
            return false;
        }
        for child in children {
            if !flatten_conjuncts(child, depth - 1, out) {
                return false;
            }
        }
        return true;
    }
    out.push(node);
    true
}

pub(super) fn conjuncts(condition: Option<&Value>) -> Vec<&Value> {
    let Some(node) = condition else {
        return Vec::new();
    };
    let mut out = Vec::new();
    if flatten_conjuncts(node, 8, &mut out) {
        out
    } else {
        Vec::new()
    }
}

pub(super) fn controller_conjuncts(condition: Option<&Value>) -> Option<Vec<&Value>> {
    let clauses = conjuncts(condition);
    let target = controller_clause();
    let count = clauses
        .iter()
        .filter(|clause| json_exact_eq(clause, &target))
        .count();
    if count != 1 {
        return None;
    }
    Some(
        clauses
            .into_iter()
            .filter(|clause| !json_exact_eq(clause, &target))
            .collect(),
    )
}

#[allow(clippy::too_many_arguments)]
pub(super) fn eligible_shell(
    ability: &AbilityIR,
    zones: &[&str],
    allow_effects: bool,
    allow_targets: bool,
    allow_limit: bool,
    allow_batch: bool,
    allow_intervening: bool,
    require_fragment: bool,
) -> bool {
    zones.contains(&ability.active_zone.as_str())
        && ability.handlers.is_empty()
        && non_null_opt(&ability.cost_schema).is_none()
        && ability.destination.is_none()
        && if allow_effects {
            !ability.effects.is_empty()
        } else {
            ability.effects.is_empty()
        }
        && (allow_targets || non_null_opt(&ability.target_schema).is_none())
        && (allow_limit || non_null_opt(&ability.trigger_limit).is_none())
        && (allow_batch || !ability.has_coverage(COVERAGE_BATCH))
        && (allow_intervening || !ability.has_coverage(COVERAGE_INTERVENING))
        && (!require_fragment || ability.has_coverage(COVERAGE_FRAGMENT))
}

pub(super) fn has_modal_body(ability: &AbilityIR, schema_version: u16) -> bool {
    schema_version >= 6
        && ability.effects.is_empty()
        && non_null_opt(&ability.target_schema)
            .and_then(Value::as_object)
            .is_some_and(|map| map.contains_key("modes"))
}

pub(super) fn is_self_spell_cast_envelope(ability: &AbilityIR) -> bool {
    if ability.event != "spell.cast" {
        return false;
    }
    let src = source_object_clause();
    conjuncts(condition_opt(ability))
        .into_iter()
        .any(|clause| json_exact_eq(clause, &src))
}

pub(super) fn battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    }
}

pub(super) fn source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

pub(super) fn build_subscription(
    source: SourceRoster,
    timing: Timing,
    aggregate: bool,
    limit: Option<UsageLimit>,
    intervening: Option<InterveningCondition>,
) -> LoweringResult<AbilityKind> {
    let subscription = Subscription {
        source,
        timing,
        cardinality: if aggregate {
            Cardinality::OneOrMore
        } else {
            Cardinality::EachMember
        },
        limit,
        intervening,
    };
    subscription
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    })
}

pub(super) fn parse_live_limit(raw: Option<&Value>) -> Option<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Some(None);
    };
    if json_exact_eq(raw, &json!({"kind": "once_per_turn", "schema_version": 1})) {
        Some(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else {
        None
    }
}

pub(super) fn parse_normalized_counter_name(raw: &str) -> Option<String> {
    let normalized = raw.trim().to_ascii_lowercase();
    if normalized.is_empty()
        || normalized.len() > 64
        || normalized != raw
        || !normalized.bytes().all(|byte| {
            byte.is_ascii_lowercase()
                || byte.is_ascii_digit()
                || matches!(byte, b'+' | b'-' | b'/' | b' ')
        })
    {
        return None;
    }
    Some(normalized)
}

pub(super) fn push_unique<T: PartialEq>(target: &mut Vec<T>, item: T) -> bool {
    if target.contains(&item) {
        false
    } else {
        target.push(item);
        true
    }
}

pub(super) fn is_truthy_atom(node: &Value, field: &str, expected: bool) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    let (Some(f), Some(op)) = (
        map.get("field").and_then(Value::as_str),
        map.get("op").and_then(Value::as_str),
    ) else {
        return false;
    };
    if f != field {
        return false;
    }
    match (map.len(), op) {
        (2, "truthy") => expected,
        (2, "falsy") => !expected,
        (3, "truthy") => expected && map.get("value").and_then(Value::as_bool) == Some(true),
        (3, "falsy") => !expected && map.get("value").and_then(Value::as_bool) == Some(true),
        (3, "eq") => map.get("value").and_then(Value::as_bool) == Some(expected),
        _ => false,
    }
}

pub(super) fn parse_bool_flag(node: &Value, field: &str) -> Option<bool> {
    if is_truthy_atom(node, field, true) {
        Some(true)
    } else if is_truthy_atom(node, field, false) {
        Some(false)
    } else {
        None
    }
}

pub(super) fn parse_controller_relation(node: &Value, field: &str) -> Option<ControllerRelation> {
    if let Some(val) = is_atom(node, field, "eq")
        && val.as_str() == Some("$source.controller")
    {
        return Some(ControllerRelation::ContextController);
    }
    if let Some(val) = is_atom(node, field, "ne")
        && val.as_str() == Some("$source.controller")
    {
        return Some(ControllerRelation::Opponent);
    }
    None
}

pub(super) fn parse_player_relation(node: &Value, field: &str) -> Option<PlayerRelation> {
    if let Some(val) = is_atom(node, field, "eq")
        && val.as_str() == Some("$source.controller")
    {
        return Some(PlayerRelation::Controller);
    }
    if let Some(val) = is_atom(node, field, "ne")
        && val.as_str() == Some("$source.controller")
    {
        return Some(PlayerRelation::Opponent);
    }
    None
}

pub(super) fn parse_mana_value_filter(node: &Value, field: &str) -> Option<ManaValueFilter> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) || map.get("field")?.as_str()? != field {
        return None;
    }
    let op = map.get("op")?.as_str()?;
    let raw = exact_nonneg_i32_value(map.get("value")?)? as u32;
    match op {
        "eq" => Some(ManaValueFilter::Equal(raw)),
        "lte" => Some(ManaValueFilter::AtMost(raw)),
        "gte" => Some(ManaValueFilter::AtLeast(raw)),
        _ => None,
    }
}

pub(super) fn parse_single_color(node: &Value, field: &str) -> Option<ManaColor> {
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    parse_color(arr[0].as_str()?).ok()
}

pub(super) fn parse_colors_any(node: &Value, field: &str, schema_version: u16) -> Option<Vec<ManaColor>> {
    if schema_version < 6 {
        return None;
    }
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() < 2 {
        return None;
    }
    let mut colors = Vec::with_capacity(arr.len());
    for item in arr {
        let color = parse_color(item.as_str()?).ok()?;
        if color == ManaColor::Colorless {
            return None;
        }
        push_unique(&mut colors, color);
    }
    (colors.len() >= 2).then_some(colors)
}

pub(super) fn parse_colorless(node: &Value, field: &str, schema_version: u16) -> Option<bool> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if map.get("field")?.as_str()? != field {
        return None;
    }
    match map.get("op")?.as_str()? {
        "falsy" => match map.len() {
            2 => Some(true),
            3 => (map.get("value")?.as_bool() == Some(true)).then_some(true),
            _ => None,
        },
        "eq" if map.len() == 3 => map
            .get("value")?
            .as_array()
            .is_some_and(Vec::is_empty)
            .then_some(true),
        _ => None,
    }
}

pub(super) fn parse_min_color_count(node: &Value, field: &str, schema_version: u16) -> Option<u8> {
    if schema_version < 6 {
        return None;
    }
    let count = exact_nonneg_i32_value(is_atom(node, field, "count_gte")?)?;
    (1..=5).contains(&count).then_some(count as u8)
}

pub(super) fn parse_single_keyword(node: &Value, field: &str, schema_version: u16) -> Option<Keyword> {
    if schema_version < 5 {
        return None;
    }
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    let keyword = parse_keyword(arr[0].as_str()?).ok()?;
    if keyword.requires_v6() && schema_version < 6 {
        return None;
    }
    Some(keyword)
}

pub(super) fn parse_legendary_supertype(node: &Value, field: &str) -> Option<bool> {
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    (arr[0].as_str()? == "legendary").then_some(true)
}

pub(super) fn parse_union_card_type(term: &str, schema_version: u16) -> Option<CardType> {
    let card_type = parse_card_type(term).ok()?;
    if matches!(card_type, CardType::Planeswalker | CardType::Battle) && schema_version < 6 {
        return None;
    }
    Some(card_type)
}

pub(super) fn parse_colors_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<ManaColor>> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let inner = map.get("not")?;
    let arr = is_atom(inner, field, "contains_any")?.as_array()?;
    if arr.is_empty() {
        return None;
    }
    let mut colors = Vec::with_capacity(arr.len());
    for item in arr {
        let color = parse_color(item.as_str()?).ok()?;
        if color == ManaColor::Colorless {
            return None;
        }
        push_unique(&mut colors, color);
    }
    Some(colors)
}
