//! Explicit fail-closed classifier for `apply_if_public_condition` extensions
//! from Wave 7M modal/choice lowering and `condition_target` envelopes.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::choose_option::modes::missing_variant;
use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err};

/// Classification of an `apply_if_public_condition` node carrying `condition_target`.
pub(crate) enum ConditionTargetClassification<'a> {
    /// Controller-scoped `bound_preparation_condition` whose inner condition does
    /// not depend on the targeted object's characteristics.
    ControllerCondition(&'a Value),
    /// Target-scoped `bound_preparation_condition` bound to `$target.<slot>`.
    TargetCondition { slot: u8, inner: &'a Value },
    /// Game-wide night designation check (`bound_preparation_condition`, `scope: "night"`).
    NightScope,
    /// Target- or night-scoped condition requiring `PublicCondition::TargetMatches`
    /// or `PublicCondition::IsNight` (for non-v16 envelopes still held out).
    TargetPredicateRequired { kind: &'a str, scope: &'a str },
}

/// Parse an optional `condition_target: "$target.<slot>"` slot index.
pub(crate) fn extract_condition_target_slot(map: &Map<String, Value>) -> LoweringResult<Option<u8>> {
    let Some(val) = map.get("condition_target") else {
        return Ok(None);
    };
    let raw_target = val
        .as_str()
        .ok_or_else(|| err("apply_if_public_condition `condition_target` must be a string"))?;
    let Some(slot_str) = raw_target.strip_prefix("$target.") else {
        return Err(err(format!(
            "apply_if_public_condition `condition_target` must reference `$target.<slot>`, got `{raw_target}`"
        )));
    };
    slot_str
        .parse::<u8>()
        .map(Some)
        .map_err(|_| err(format!("apply_if_public_condition `condition_target` has invalid slot `{raw_target}`")))
}

/// Validate and classify an `apply_if_public_condition` envelope with `condition_target`.
///
/// Rejects malformed or out-of-bounds target slots, unsupported schema versions,
/// and unrecognized condition kinds fail-closed so the condition operand is never
/// silently dropped or rebound to `$source`.
pub(crate) fn classify_condition_target_envelope<'a>(
    map: &'a Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ConditionTargetClassification<'a>> {
    let raw_target = map
        .get("condition_target")
        .and_then(Value::as_str)
        .ok_or_else(|| err("apply_if_public_condition `condition_target` must be a string"))?;
    let Some(slot_str) = raw_target.strip_prefix("$target.") else {
        return Err(err(format!(
            "apply_if_public_condition `condition_target` must reference `$target.<slot>`, got `{raw_target}`"
        )));
    };
    let slot: u8 = slot_str.parse().map_err(|_| {
        err(format!(
            "apply_if_public_condition `condition_target` has invalid slot `{raw_target}`"
        ))
    })?;
    if usize::from(slot) >= targets.len() {
        return Err(err(format!(
            "apply_if_public_condition `condition_target` slot {slot} exceeds {} target(s)",
            targets.len()
        )));
    }

    let cond_obj = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| err("apply_if_public_condition `condition` must be an object"))?;
    let schema_version = map.get("schema_version").and_then(as_u16);
    let cond_kind = cond_obj.get("kind").and_then(Value::as_str);

    match (schema_version, cond_kind) {
        (Some(16), Some("bound_preparation_condition")) => {
            let scope = cond_obj
                .get("scope")
                .and_then(Value::as_str)
                .ok_or_else(|| err("bound_preparation_condition requires string `scope`"))?;
            match scope {
                "controller" => {
                    let inner = cond_obj
                        .get("condition")
                        .filter(|v| v.is_object())
                        .ok_or_else(|| {
                            err("bound_preparation_condition `controller` scope requires object `condition`")
                        })?;
                    Ok(ConditionTargetClassification::ControllerCondition(inner))
                }
                "target" => {
                    let inner = cond_obj
                        .get("condition")
                        .filter(|v| v.is_object())
                        .ok_or_else(|| {
                            err("bound_preparation_condition `target` scope requires object `condition`")
                        })?;
                    Ok(ConditionTargetClassification::TargetCondition { slot, inner })
                }
                "night" => Ok(ConditionTargetClassification::NightScope),
                other => Err(err(format!(
                    "bound_preparation_condition has unsupported scope `{other}`"
                ))),
            }
        }
        (Some(17), Some("current_target_replacement_condition")) => {
            let scope = cond_obj
                .get("scope")
                .and_then(Value::as_str)
                .ok_or_else(|| {
                    err("current_target_replacement_condition requires string `scope`")
                })?;
            match scope {
                "target" | "night" => Ok(ConditionTargetClassification::TargetPredicateRequired {
                    kind: "current_target_replacement_condition",
                    scope,
                }),
                other => Err(err(format!(
                    "current_target_replacement_condition has unsupported scope `{other}`"
                ))),
            }
        }
        (
            Some(40),
            Some(
                kind @ ("untap_then_subtype_counter"
                | "untap_then_counter"
                | "counter_then_animate"),
            ),
        ) => {
            if !cond_obj.get("predicate").is_some_and(Value::is_object) {
                return Err(err(format!(
                    "apply_if_public_condition `{kind}` requires object `predicate`"
                )));
            }
            Ok(ConditionTargetClassification::TargetPredicateRequired {
                kind,
                scope: "target",
            })
        }
        _ => Err(err(
            "apply_if_public_condition has unsupported field `condition_target`",
        )),
    }
}

/// Explicit fail-closed classifier for `apply_if_public_condition` extensions
/// not yet representable on `EffectCondition::PublicCondition`.
pub(crate) fn lower_apply_if_public_condition_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target_binding") {
        return missing_variant(
            "apply_if_public_condition `target_binding`",
            "EffectCondition::TargetBindingCondition",
        );
    }
    if map.contains_key("condition_target") {
        return missing_variant(
            "apply_if_public_condition `condition_target`",
            "PublicCondition::TargetMatches / PublicCondition::IsNight",
        );
    }
    Err(err(
        "apply_if_public_condition unsupported sub-shape in w7_inst_modal_choice",
    ))
}
