//! Helpers for `apply_if_public_condition` target-binding validation and
//! `bound_preparation_condition` lowering (`schema_version: 16`,
//! `condition_target: "$target.<slot>"`).
//!
//! Handles:
//! - Exact `target_binding` equality (e.g. v8 grouped-target abilities).
//! - Slot-scoped `target_binding` matching `ability.target_schema.groups[slot]`
//!   without the group-level `"id"` key (v16 `bound_preparation_condition`).
//! - `scope: "target"` conditions (`source_matches_query`, `all_of`,
//!   `source_entered_this_turn`) lowered to `PublicCondition::TargetMatches` /
//!   `PublicCondition::TargetEnteredThisTurn`.
//! - `scope: "night"` lowered to `PublicCondition::IsNight`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::quantity::PublicCondition;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys};
use crate::lowering::predicates::lower_object_predicate;

/// Verify whether `target_binding` matches the enclosing ability's `target_schema`.
///
/// - When `condition_slot` is `None`, requires exact structural equality.
/// - When `condition_slot` is `Some(slot)`, accepts either exact structural
///   equality or equality with `expected["groups"][slot]` after removing the
///   group-local `"id"` label.
pub(crate) fn target_binding_matches_ability_schema(
    target_binding: &Value,
    expected: &Value,
    condition_slot: Option<usize>,
) -> bool {
    if target_binding == expected {
        return true;
    }
    let Some(slot) = condition_slot else {
        return false;
    };
    let Some(group_obj) = expected
        .get("groups")
        .and_then(Value::as_array)
        .and_then(|groups| groups.get(slot))
        .and_then(Value::as_object)
    else {
        return false;
    };
    let mut normalized: Map<String, Value> = group_obj.clone();
    normalized.remove("id");
    target_binding.as_object() == Some(&normalized)
}

/// Bind a current-target replacement or a conditional counter after an untap
/// to the already announced battlefield creature. The runtime tests the
/// predicate against the legal current incarnation when the branch is reached.
pub(crate) fn lower_current_target_branch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    kind: &str,
    scope: &str,
) -> LoweringResult<Option<PublicCondition>> {
    use serde_json::json;
    if !matches!(kind, "current_target_replacement_condition" | "untap_then_subtype_counter") {
        return Ok(None);
    }
    let invalid = || err("current target branch requires its exact source, target, and effect shape");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let condition = map["condition"].as_object().ok_or_else(invalid)?;
    if ctx.schema_version < 6 || ctx.has_instruction_children()
        || !ability.has_capability("target.revalidate_resolution")
        || !ability.has_capability("resolution.effect.public_condition")
        || map.get("condition_target").and_then(Value::as_str) != Some("$target.0")
        || !matches!(targets, [TargetRequirement::Creature] | [TargetRequirement::Object { .. }])
        || map.get("cast_fact").is_some() || map.get("source_binding").is_some()
    {
        return Err(invalid());
    }
    let predicate = |raw: &Value| {
        if raw.get("zones") != Some(&json!(["battlefield"])) {
            return Err(err("current target query must read the battlefield"));
        }
        lower_object_predicate(raw, &[Zone::Battlefield], ControllerRelation::Any, false,
            ctx.schema_version, true, false)
    };
    if kind == "untap_then_subtype_counter" {
        let subtype = condition.get("subtype").and_then(Value::as_str)
            .filter(|value| !value.is_empty() && value.to_ascii_lowercase() == *value)
            .ok_or_else(invalid)?;
        if !exact_keys(condition, &["kind", "subtype", "predicate"])
            || !exact_keys(map, &["op","schema_version","player","condition","condition_target","effects"])
            || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
            || !ability.has_capability("permanent.untap.effect")
            || !ability.has_capability("counter.producer.fixed_effect")
            || ctx.current_instruction_index != Some(1)
            || !matches!(ability.effects.as_slice(), [untap, current]
                if untap == &json!({"card":"$target.0","op":"untap"}) && current.as_object() == Some(map))
            || map["effects"] != json!([{"amount":1,"card":"$target.0","counter":"+1/+1","op":"place_counters","source":"$source"}])
        {
            return Err(invalid());
        }
        let parsed = predicate(&condition["predicate"])?;
        if parsed != (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            subtypes_any: vec![subtype.to_owned()], ..Default::default()
        }) {
            return Err(invalid());
        }
        return Ok(Some(PublicCondition::TargetMatches { slot: 0, predicate: parsed }));
    }
    if !exact_keys(condition, &["kind", "schema_version", "scope", "queries_any"])
        || condition.get("schema_version").and_then(Value::as_u64) != Some(1)
        || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.has_capability("resolution.effect.current_target_self_replacement")
        || map.get("target_binding").is_none()
        || !matches!(ability.effects.as_slice(), [current] if current.as_object() == Some(map))
    {
        return Err(invalid());
    }
    let check_branch = |key| map.get(key).and_then(Value::as_array).is_some_and(|body| {
        (1..=2).contains(&body.len()) && body.iter().all(|leaf| {
            leaf.get("card").and_then(Value::as_str) == Some("$target.0")
                && matches!(leaf.get("op").and_then(Value::as_str), Some(
                    "modify_stats_until_end_of_turn" | "grant_keyword_until_end_of_turn" | "place_counters"
                ))
        })
    });
    if !check_branch("effects") || !check_branch("otherwise_effects") {
        return Err(invalid());
    }
    let queries = condition["queries_any"].as_array().ok_or_else(invalid)?;
    if scope == "night" {
        if !queries.is_empty() || !ability.has_capability("card_form.day_night") {
            return Err(invalid());
        }
        return Ok(Some(PublicCondition::IsNight));
    }
    if scope != "target" || !(1..=4).contains(&queries.len()) {
        return Err(invalid());
    }
    let conditions = queries.iter().map(|raw| {
        let predicate = predicate(raw)?;
        if predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }) {
            return Err(invalid());
        }
        let condition = PublicCondition::TargetMatches { slot: 0, predicate };
        condition.validate().map_err(|error| err(error.to_string()))?;
        Ok(condition)
    }).collect::<LoweringResult<Vec<_>>>()?;
    Ok(Some(match conditions.as_slice() {
        [condition] => condition.clone(),
        _ => PublicCondition::Any { conditions },
    }))
}

/// Lower `bound_preparation_condition` with `scope: "night"`.
pub(crate) const fn lower_night_scope_condition() -> PublicCondition {
    PublicCondition::IsNight
}

/// Lower `bound_preparation_condition` with `scope: "target"` bound to `$target.<slot>`.
///
/// Supports:
/// - `source_entered_this_turn` -> `PublicCondition::TargetEnteredThisTurn { slot }`
/// - `source_matches_query` -> `PublicCondition::TargetMatches { slot, predicate }`
/// - `all_of` -> `PublicCondition::All { conditions }`
pub(crate) fn lower_target_scope_condition(
    raw: &Value,
    slot: u8,
    schema_version: u16,
) -> LoweringResult<PublicCondition> {
    let map = raw
        .as_object()
        .ok_or_else(|| err("bound_preparation_condition `target` scope requires object `condition`"))?;
    let kind = map
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| err("bound_preparation_condition target condition requires string `kind`"))?;

    match kind {
        "source_entered_this_turn" => {
            if !map.get("amount").is_none_or(Value::is_null)
                || !map.get("counter_name").is_none_or(Value::is_null)
            {
                return Err(err(
                    "bound_preparation_condition `source_entered_this_turn` rejects non-null amount/counter_name",
                ));
            }
            Ok(PublicCondition::TargetEnteredThisTurn { slot })
        }
        "source_matches_query" => {
            if !map.get("amount").is_none_or(Value::is_null)
                || !map.get("quantity").is_none_or(Value::is_null)
                || !map.get("counter_name").is_none_or(Value::is_null)
            {
                return Err(err(
                    "bound_preparation_condition `source_matches_query` rejects non-null amount/quantity/counter_name",
                ));
            }
            let pred_val = map.get("predicate").ok_or_else(|| {
                err("bound_preparation_condition `source_matches_query` requires `predicate`")
            })?;
            let predicate = lower_object_predicate(
                pred_val,
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                true,
                false,
            )?;
            let cond = PublicCondition::TargetMatches { slot, predicate };
            cond.validate().map_err(|e| err(e.to_string()))?;
            Ok(cond)
        }
        "all" => {
            if !exact_keys(map, &["amount","counter_name","kind","schema_version","terms"])
                || map.get("schema_version").and_then(Value::as_u64) != Some(6)
                || !map["amount"].is_null() || !map["counter_name"].is_null()
            {
                return Err(err("bound target conjunction has an invalid schema"));
            }
            let terms = map["terms"].as_array().filter(|terms| (2..=4).contains(&terms.len()))
                .ok_or_else(|| err("bound target conjunction needs two to four terms"))?;
            let mut conditions = Vec::with_capacity(terms.len());
            for term in terms {
                let leaf = term.as_object().ok_or_else(|| err("bound target conjunction needs a query term"))?;
                if !exact_keys(leaf, &["amount","counter_name","kind","predicate","quantity","schema_version"])
                    || leaf.get("schema_version").and_then(Value::as_u64) != Some(2)
                    || leaf.get("kind").and_then(Value::as_str) != Some("source_matches_query")
                {
                    return Err(err("bound target conjunction needs exact query terms"));
                }
                conditions.push(lower_target_scope_condition(term, slot, schema_version)?);
            }
            let condition = PublicCondition::All { conditions };
            condition.validate().map_err(|error| err(error.to_string()))?;
            Ok(condition)
        }
        "all_of" => {
            let items = map
                .get("conditions")
                .and_then(Value::as_array)
                .ok_or_else(|| err("bound_preparation_condition `all_of` requires array `conditions`"))?;
            if items.is_empty() {
                return Err(err(
                    "bound_preparation_condition `all_of` requires at least one child condition",
                ));
            }
            let mut conditions = Vec::with_capacity(items.len());
            for item in items {
                let child = lower_target_scope_condition(item, slot, schema_version)?;
                conditions.push(child);
            }
            let cond = PublicCondition::All { conditions };
            cond.validate().map_err(|e| err(e.to_string()))?;
            Ok(cond)
        }
        other => Err(err(format!(
            "bound_preparation_condition target scope has unsupported condition kind `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::object_predicate::PowerBound;
    use serde_json::json;

    #[test]
    fn target_binding_matches_exact_or_slot_group_without_id() {
        let grouped = json!({
            "groups": [
                {
                    "id": "damage_role_0",
                    "categories": ["player", "permanent"],
                    "min": 0,
                    "max": 3,
                    "predicate": "damageable",
                    "zones": ["player", "battlefield"]
                }
            ]
        });
        assert!(target_binding_matches_ability_schema(&grouped, &grouped, None));

        let fight = json!({
            "globally_distinct": true,
            "groups": [
                {
                    "id": "fighter",
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "count": 1,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                },
                {
                    "id": "opponent",
                    "categories": ["permanent"],
                    "controller_relation": "opponent",
                    "count": 1,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }
            ]
        });
        let binding = json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        assert!(target_binding_matches_ability_schema(&binding, &fight, Some(0)));
        assert!(!target_binding_matches_ability_schema(&binding, &fight, Some(1)));
        assert!(!target_binding_matches_ability_schema(&binding, &fight, None));
        assert!(!target_binding_matches_ability_schema(&binding, &fight, Some(2)));
    }

    #[test]
    fn lowers_target_entered_this_turn_and_night() {
        assert_eq!(lower_night_scope_condition(), PublicCondition::IsNight);
        let raw = json!({
            "kind": "source_entered_this_turn",
            "amount": null,
            "counter_name": null,
            "schema_version": 1
        });
        assert_eq!(
            lower_target_scope_condition(&raw, 0, 6).expect("should lower"),
            PublicCondition::TargetEnteredThisTurn { slot: 0 }
        );
    }

    #[test]
    fn lowers_target_matches_supertype_subtype_and_power_bounds() {
        let legendary = json!({
            "kind": "source_matches_query",
            "amount": null,
            "quantity": null,
            "counter_name": null,
            "schema_version": 2,
            "predicate": {
                "zones": ["battlefield"],
                "supertypes_all": ["legendary"],
                "subtypes_all": [],
                "types_all": [],
                "types_any": [],
                "excluded_types": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "include_phased_out": false,
                "known_to_actor": null,
                "tapped": null,
                "token": null
            }
        });
        let cond = lower_target_scope_condition(&legendary, 0, 6).expect("legendary should lower");
        match cond {
            PublicCondition::TargetMatches { slot, predicate } => {
                assert_eq!(slot, 0);
                assert_eq!(predicate.legendary, Some(true));
                assert!(predicate.supertypes_all.is_empty());
            }
            other => panic!("unexpected condition: {other:?}"),
        }

        let power_exact_2 = json!({
            "kind": "all_of",
            "conditions": [
                {
                    "kind": "source_matches_query",
                    "amount": null,
                    "quantity": null,
                    "counter_name": null,
                    "schema_version": 2,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "numeric_characteristic": {
                            "characteristic": "power",
                            "comparison": "at_least",
                            "value": 2
                        }
                    }
                },
                {
                    "kind": "source_matches_query",
                    "amount": null,
                    "quantity": null,
                    "counter_name": null,
                    "schema_version": 2,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "numeric_characteristic": {
                            "characteristic": "power",
                            "comparison": "at_most",
                            "value": 2
                        }
                    }
                }
            ]
        });
        let cond = lower_target_scope_condition(&power_exact_2, 0, 6).expect("all_of should lower");
        match cond {
            PublicCondition::All { conditions } => {
                assert_eq!(conditions.len(), 2);
                assert!(matches!(
                    &conditions[0],
                    PublicCondition::TargetMatches {
                        slot: 0,
                        predicate
                    } if predicate.power == Some(PowerBound::AtLeast(2))
                ));
                assert!(matches!(
                    &conditions[1],
                    PublicCondition::TargetMatches {
                        slot: 0,
                        predicate
                    } if predicate.power == Some(PowerBound::AtMost(2))
                ));
            }
            other => panic!("unexpected condition: {other:?}"),
        }
    }

    #[test]
    fn rejects_unsupported_target_scope_kind_and_empty_all_of() {
        let bad = json!({ "kind": "unknown_kind" });
        assert!(lower_target_scope_condition(&bad, 0, 6).is_err());

        let empty = json!({ "kind": "all_of", "conditions": [] });
        assert!(lower_target_scope_condition(&empty, 0, 6).is_err());
    }
}
