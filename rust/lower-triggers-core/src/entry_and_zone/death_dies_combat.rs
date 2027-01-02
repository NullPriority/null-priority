//! Death and zone-departure lowering split from `w8_trig_dies_combat.rs`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, PowerBound, SeatRelation,
};
use np_card_program::artifacts::{CardType, TriggerEvent};
use np_card_program::event_spec::death_observers::{
    DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
};
use np_card_program::event_spec::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringResult, err};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::{parse_card_type, parse_keyword};

pub const MAX_ALL_DEPTH: usize = 8;

pub fn strict_eq_bool(value: &Value, expected: bool) -> bool {
    value.as_bool() == Some(expected)
}

pub fn strict_eq_str(value: &Value, expected: &str) -> bool {
    value.as_str() == Some(expected)
}

pub fn parse_string_array(value: &Value) -> Option<Vec<String>> {
    let arr = value.as_array()?;
    if arr.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str()?.trim();
        if s.is_empty() || s != item.as_str()? || s.to_lowercase() != s {
            return None;
        }
        if !out.iter().any(|existing: &String| existing == s) {
            out.push(s.to_string());
        }
    }
    Some(out)
}

pub fn push_unique<T: PartialEq>(target: &mut Vec<T>, item: T) {
    if !target.contains(&item) {
        target.push(item);
    }
}

/// Recursively flatten only `{"all": [...]}` conjunction nodes into leaf clauses.
/// Rejects unknown wrapper keys, non-object nodes, and depth > `MAX_ALL_DEPTH`.
pub fn flatten_all_clauses<'a>(
    node: &'a Value,
    depth: usize,
    out: &mut Vec<&'a Map<String, Value>>,
) -> LoweringResult<()> {
    if depth > MAX_ALL_DEPTH {
        return Err(err("trigger condition `all` nesting exceeds MAX_ALL_DEPTH"));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| err("trigger condition node must be a JSON object"))?;
    if obj.len() == 1
        && let Some(items) = obj.get("all")
    {
        let arr = items
            .as_array()
            .ok_or_else(|| err("trigger condition `all` must be a JSON array"))?;
        if arr.is_empty() {
            return Err(err("trigger condition `all` must not be empty"));
        }
        for item in arr {
            flatten_all_clauses(item, depth + 1, out)?;
        }
        return Ok(());
    }
    out.push(obj);
    Ok(())
}

/// Ensure a leaf clause object contains only `field`, `op`, and `value` (exact keys).
pub fn as_exact_predicate(clause: &Map<String, Value>) -> Option<(&str, &str, &Value)> {
    if clause.len() != 3 {
        return None;
    }
    let field = clause.get("field")?.as_str()?;
    let op = clause.get("op")?.as_str()?;
    let value = clause.get("value")?;
    Some((field, op, value))
}

pub fn parse_i32_strict(value: &Value) -> Option<i32> {
    if value.is_boolean() {
        return None;
    }
    let n = value.as_i64()?;
    i32::try_from(n).ok()
}

pub fn parse_u32_strict(value: &Value) -> Option<u32> {
    if value.is_boolean() {
        return None;
    }
    let n = value.as_u64()?;
    u32::try_from(n).ok()
}

fn parse_source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

/// Lossless conjunction matcher for `creature.dies`, `permanent.graveyard`, and
/// `permanent.leave` (when `require_to_graveyard` is true and exact `to == "graveyard"`
/// is present). Maps onto `TriggerEvent::Subscription(Subscription { timing: Timing::Zone { .. } })`.
pub fn lower_zone_subscription_exact(
    ability: &AbilityIR,
    condition: &Value,
    transition: ZoneTiming,
    allowed_active_zones: &[&str],
    require_to_graveyard: bool,
) -> LoweringResult<Option<TriggerEvent>> {
    if !allowed_active_zones.contains(&ability.active_zone.as_str()) {
        return Ok(None);
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return Ok(None);
    };

    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..Default::default()
    };
    let mut subject = SubjectRelation::Any;
    let mut token: Option<bool> = None;
    let mut saw_to_graveyard = false;
    let mut saw_narrowing = false;

    for clause in clauses {
        // Support `{"not": {"field": "types" | "keywords" | "subtypes", "op": "contains_any", "value": [...]}}`
        // De Morgan's law makes negated `contains_any` strictly equivalent to `*_none`.
        if clause.len() == 1
            && let Some(inner_val) = clause.get("not")
        {
            let Some(inner_obj) = inner_val.as_object() else {
                return Ok(None);
            };
            let Some((field, op, value)) = as_exact_predicate(inner_obj) else {
                return Ok(None);
            };
            if op != "contains_any" {
                return Ok(None);
            }
            let Some(names) = parse_string_array(value) else {
                return Ok(None);
            };
            match field {
                "types" => {
                    for name in names {
                        let Ok(card_type) = parse_card_type(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.types_none, card_type);
                    }
                }
                "keywords" => {
                    for name in names {
                        let Ok(keyword) = parse_keyword(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.keywords_none, keyword);
                    }
                }
                "subtypes" => {
                    for name in names {
                        push_unique(&mut predicate.subtypes_none, name);
                    }
                }
                _ => return Ok(None),
            }
            saw_narrowing = true;
            continue;
        }

        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };

        match (field, op) {
            ("from", "eq") if strict_eq_str(value, "battlefield") => {}
            ("to", "eq") if require_to_graveyard && strict_eq_str(value, "graveyard") => {
                saw_to_graveyard = true;
            }
            ("card", "eq") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Other {
                    return Ok(None);
                }
                subject = SubjectRelation::Source;
                saw_narrowing = true;
            }
            ("card", "ne") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Source {
                    return Ok(None);
                }
                subject = SubjectRelation::Other;
                saw_narrowing = true;
            }
            ("owner", "eq") => {
                let relation = match value.as_str() {
                    Some("$source.controller") => SeatRelation::ContextController,
                    Some("$source.owner") => SeatRelation::SourceOwner,
                    _ => return Ok(None),
                };
                if predicate.owner.is_some() && predicate.owner != Some(relation) {
                    return Ok(None);
                }
                predicate.owner = Some(relation);
                saw_narrowing = true;
            }
            ("owner", "ne") if strict_eq_str(value, "$source.controller") => {
                if predicate.owner.is_some() && predicate.owner != Some(SeatRelation::Opponent) {
                    return Ok(None);
                }
                predicate.owner = Some(SeatRelation::Opponent);
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "eq")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::Opponent {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::ContextController;
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "ne")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::ContextController {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::Opponent;
                saw_narrowing = true;
            }
            ("types", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    let Ok(card_type) = parse_card_type(&name) else {
                        return Ok(None);
                    };
                    push_unique(&mut predicate.types_any, card_type);
                }
                saw_narrowing = true;
            }
            ("subtypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    push_unique(&mut predicate.subtypes_any, name);
                }
                saw_narrowing = true;
            }
            ("supertypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() != 1 {
                    return Ok(None);
                }
                if names[0] == "legendary" {
                    if predicate.legendary == Some(false) {
                        return Ok(None);
                    }
                    predicate.legendary = Some(true);
                } else {
                    push_unique(&mut predicate.supertypes_all, names[0].clone());
                }
                saw_narrowing = true;
            }
            ("keywords", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                // Only lossless when there is a single keyword (otherwise `any` != `all`).
                if names.len() != 1 {
                    return Ok(None);
                }
                let Ok(keyword) = parse_keyword(&names[0]) else {
                    return Ok(None);
                };
                push_unique(&mut predicate.keywords_all, keyword);
                saw_narrowing = true;
            }
            ("token", "eq") => {
                let Some(flag) = value.as_bool() else {
                    return Ok(None);
                };
                if token.is_some() && token != Some(flag) {
                    return Ok(None);
                }
                token = Some(flag);
                saw_narrowing = true;
            }
            ("token", "falsy") if strict_eq_bool(value, true) => {
                if token == Some(true) {
                    return Ok(None);
                }
                token = Some(false);
                saw_narrowing = true;
            }
            ("token", "truthy") if strict_eq_bool(value, true) => {
                if token == Some(false) {
                    return Ok(None);
                }
                token = Some(true);
                saw_narrowing = true;
            }
            ("token", "in") => {
                let Some(arr) = value.as_array() else {
                    return Ok(None);
                };
                if arr.is_empty() {
                    return Ok(None);
                }
                let mut saw_false = false;
                let mut saw_true = false;
                for item in arr {
                    match item.as_bool() {
                        Some(false) => saw_false = true,
                        Some(true) => saw_true = true,
                        None => return Ok(None),
                    }
                }
                match (saw_false, saw_true) {
                    (true, false) => {
                        if token == Some(true) {
                            return Ok(None);
                        }
                        token = Some(false);
                        saw_narrowing = true;
                    }
                    (false, true) => {
                        if token == Some(false) {
                            return Ok(None);
                        }
                        token = Some(true);
                        saw_narrowing = true;
                    }
                    (true, true) => {
                        // Tautology (matches both tokens and nontokens).
                    }
                    (false, false) => return Ok(None),
                }
            }
            ("power", "lte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtMost(bound));
                saw_narrowing = true;
            }
            ("power", "gte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtLeast(bound));
                saw_narrowing = true;
            }
            ("mana_value", "eq" | "lte" | "gte") => {
                let Some(bound) = parse_u32_strict(value) else {
                    return Ok(None);
                };
                if predicate.mana_value.is_some() {
                    return Ok(None);
                }
                predicate.mana_value = Some(match op {
                    "eq" => ManaValueFilter::Equal(bound),
                    "lte" => ManaValueFilter::AtMost(bound),
                    "gte" => ManaValueFilter::AtLeast(bound),
                    _ => unreachable!(),
                });
                saw_narrowing = true;
            }
            _ => return Ok(None),
        }
    }

    if require_to_graveyard && !saw_to_graveyard {
        return Ok(None);
    }
    if !saw_narrowing {
        return Ok(None);
    }

    // For `creature.dies`, ensure creature type is enforced without dropping existing `types_any`.
    if transition == ZoneTiming::Dies
        && predicate.types_any.is_empty()
        && predicate.types_all.is_empty()
    {
        predicate.types_any.push(CardType::Creature);
    }

    if predicate.validate().is_err() {
        return Ok(None);
    }

    // For `creature.dies` from graveyard, `Timing::Zone` rejects `SourceRoster::Graveyard`.
    // When only `owner == $source.owner` (plus optional `card != $source.ref`, which is
    // tautological under CR 400.7 because a graveyard observer is never on the battlefield),
    // map losslessly onto `TriggerEvent::DiesObserverFiltered`.
    if transition == ZoneTiming::Dies
        && source == SourceRoster::Graveyard
        && matches!(subject, SubjectRelation::Any | SubjectRelation::Other)
        && predicate.owner == Some(SeatRelation::SourceOwner)
        && predicate.controller == ControllerRelation::Any
        && predicate.types_any == [CardType::Creature]
        && predicate.types_all.is_empty()
        && predicate.types_none.is_empty()
        && predicate.subtypes_any.is_empty()
        && predicate.subtypes_none.is_empty()
        && predicate.supertypes_all.is_empty()
        && predicate.keywords_all.is_empty()
        && predicate.keywords_none.is_empty()
        && predicate.power.is_none()
        && predicate.mana_value.is_none()
        && predicate.legendary.is_none()
        && token.is_none()
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Graveyard,
            filter: DiesObserverFilter {
                subject: DiesSubjectFilter::Any,
                require_creature: true,
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        };
        return if event.is_closed() {
            Ok(Some(event))
        } else {
            Ok(None)
        };
    }

    let event = TriggerEvent::Subscription(Subscription {
        source,
        timing: Timing::Zone {
            transition,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

// NOTE: `#[cfg(test)] mod tests` calls `combat::damage_dies_combat::{MissingTriggerVariant, classify_missing_trigger, lower_w8_trig_dies_combat}`
// and remains in `np-lowering`.
