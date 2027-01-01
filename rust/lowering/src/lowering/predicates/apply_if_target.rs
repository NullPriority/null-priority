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

use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::artifacts::quantity::PublicCondition;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringResult, err};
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
