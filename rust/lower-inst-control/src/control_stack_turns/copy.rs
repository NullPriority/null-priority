//! Verbatim split of `copy_stack_item` lowering from `w9_exact_copy_phase_ops.rs`.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, StackCopySource, StackCopyTargetMode,
};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}

fn require_target_slot(
    targets: &[TargetRequirement],
    index: usize,
    label: &str,
) -> LoweringResult<()> {
    if index >= targets.len() {
        return Err(err(format!(
            "{label} references `$target.{index}` but only {} target(s) declared",
            targets.len()
        )));
    }
    Ok(())
}

/// Closed validator + fail-closed handler for `copy_stack_item` (168 corpus rows).
///
/// Validated closed shapes:
/// - Target stack copy: `stack: "$target.0"` (85 plain, 4 `retain_targets_only`,
///   2 `fixed_copy_count: 3`, 2 `announced_ability_copies: 1`, 2
///   `copy_single_target_all_others` v1, 2 `permanent_spell_copy` kind=`nonlegendary`).
/// - Context stack copy: `stack: "$context.stack"` with `copy_source` in
///   `{"$context.event_spell_copy_source", "$context.activation_copy_source",
///   "$context.declared_attack_copy_source"}` (40 plain, 17 `retain_targets_only`,
///   4 `permanent_spell_copy` v2/v3, 4 `cast_creature_set_copy` v1, 2
///   `fixed_source_cast_copy_version: 1`, 1 `permanent_spell_copy` kind=`artifact`).
/// - Activation copy: `stack: "$context.stack"`, `activation_copy_source: "$context.activation_copy_source"` (2).
/// - Resolving source copy: `stack: "$stack"`, `resolving_source_copy: true` (1).
pub fn lower_copy_stack_item(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_stack_item")?;
    let label = "copy_stack_item";

    let stack = str_field(map, "stack")
        .ok_or_else(|| err("copy_stack_item missing required string field `stack`"))?;

    let spec = match stack {
        "$target.0" => {
            require_target_slot(targets, 0, label)?;
            let retain = bool_field(map, "retain_targets_only").unwrap_or(false);
            if map.contains_key("retain_targets_only")
                && bool_field(map, "retain_targets_only") != Some(true)
            {
                return Err(err(
                    "copy_stack_item `retain_targets_only` must be boolean `true` when present",
                ));
            }

            if map.len() == 2 {
                require_exact_keys(map, &["op", "stack"], label)?;
                if targets.len() == 1 && targets[0].is_stack() {
                    return Ok(Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::Retarget,
                    });
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else if map.contains_key("fixed_copy_count") {
                require_exact_keys(
                    map,
                    &["op", "stack", "retain_targets_only", "fixed_copy_count"],
                    label,
                )?;
                let count = u64_field(map, "fixed_copy_count")
                    .filter(|&c| c > 0 && c <= u8::MAX as u64)
                    .ok_or_else(|| err("copy_stack_item `fixed_copy_count` must be 1..=255"))?;
                if !retain {
                    return Err(err(
                        "copy_stack_item `fixed_copy_count` requires `retain_targets_only: true`",
                    ));
                }
                if targets.len() == 1 && targets[0].is_stack() {
                    let copy_op = Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    };
                    let op = if count == 1 {
                        copy_op
                    } else {
                        Operation::Sequence {
                            body: vec![copy_op; count as usize],
                        }
                    };
                    op.validate().map_err(|e| err(e.to_string()))?;
                    return Ok(op);
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else if map.contains_key("announced_ability_copies") {
                require_exact_keys(map, &["op", "stack", "announced_ability_copies"], label)?;
                let ver = u64_field(map, "announced_ability_copies").ok_or_else(|| {
                    err("copy_stack_item `announced_ability_copies` must be integer")
                })?;
                if ver != 1 {
                    return Err(err(format!(
                        "copy_stack_item unsupported `announced_ability_copies`: {ver}"
                    )));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::AnnouncedX, target_mode: Retarget, permanent_exception: None }"
            } else if map.contains_key("copy_single_target_all_others") {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "stack",
                        "copy_single_target_all_others",
                        "copy_single_target_all_others_version",
                    ],
                    label,
                )?;
                if u64_field(map, "copy_single_target_all_others_version") != Some(1) {
                    return Err(err(
                        "copy_stack_item `copy_single_target_all_others_version` must be 1",
                    ));
                }
                let inner = map
                    .get("copy_single_target_all_others")
                    .and_then(Value::as_object)
                    .ok_or_else(|| {
                        err("copy_stack_item `copy_single_target_all_others` must be an object")
                    })?;
                require_exact_keys(
                    inner,
                    &["controller"],
                    "copy_stack_item.copy_single_target_all_others",
                )?;
                if str_field(inner, "controller") != Some("$controller") {
                    return Err(err(
                        "copy_stack_item `copy_single_target_all_others.controller` must be `$controller`",
                    ));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::AllOtherValidSingleTargets, target_mode: SingleTargetEach, permanent_exception: None }"
            } else if map.contains_key("permanent_spell_copy") {
                require_exact_keys(
                    map,
                    &["op", "stack", "retain_targets_only", "permanent_spell_copy"],
                    label,
                )?;
                let psc = map
                    .get("permanent_spell_copy")
                    .and_then(Value::as_object)
                    .ok_or_else(|| {
                        err("copy_stack_item `permanent_spell_copy` must be an object")
                    })?;
                require_exact_keys(
                    psc,
                    &["kind", "schema_version"],
                    "copy_stack_item.permanent_spell_copy",
                )?;
                if str_field(psc, "kind") != Some("nonlegendary")
                    || u64_field(psc, "schema_version") != Some(1)
                {
                    return Err(err(
                        "copy_stack_item target `permanent_spell_copy` must be { kind: \"nonlegendary\", schema_version: 1 }",
                    ));
                }
                "Operation::CopyStackItem { source: StackRef::Target(0), count: CopyCount::One, target_mode: RetainTargetsOnly, permanent_exception: Some(PermanentSpellCopy::Nonlegendary) }"
            } else if retain {
                require_exact_keys(map, &["op", "stack", "retain_targets_only"], label)?;
                if targets.len() == 1 && targets[0].is_stack() {
                    return Ok(Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    });
                }
                return Err(err(
                    "copy_stack_item `$target.0` lowering requires exactly one stack item target (spell or ability)",
                ));
            } else {
                return Err(err(
                    "copy_stack_item `$target.0` shape contains unsupported field combination",
                ));
            }
        }
        "$context.stack" => {
            if map.contains_key("activation_copy_source") {
                require_exact_keys(map, &["op", "stack", "activation_copy_source"], label)?;
                if str_field(map, "activation_copy_source")
                    != Some("$context.activation_copy_source")
                {
                    return Err(err(
                        "copy_stack_item `activation_copy_source` must be `$context.activation_copy_source`",
                    ));
                }
                return Ok(Operation::CopyStackItem {
                    source: StackCopySource::ActivationCopySource,
                    target_mode: StackCopyTargetMode::Retarget,
                });
            } else {
                let copy_source = str_field(map, "copy_source")
                    .ok_or_else(|| err("copy_stack_item `$context.stack` missing `copy_source`"))?;
                if !matches!(
                    copy_source,
                    "$context.event_spell_copy_source"
                        | "$context.activation_copy_source"
                        | "$context.declared_attack_copy_source"
                ) {
                    return Err(err(format!(
                        "copy_stack_item unsupported `copy_source`: `{copy_source}`"
                    )));
                }
                if map.contains_key("retain_targets_only")
                    && bool_field(map, "retain_targets_only") != Some(true)
                {
                    return Err(err(
                        "copy_stack_item `retain_targets_only` must be boolean `true` when present",
                    ));
                }

                if map.contains_key("cast_creature_set_copy") {
                    require_exact_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "player",
                            "cast_creature_set_copy",
                        ],
                        label,
                    )?;
                    let player = str_field(map, "player").unwrap_or("");
                    if !matches!(player, "$context.controller" | "$controller") {
                        return Err(err(format!(
                            "copy_stack_item unsupported `player` for cast_creature_set_copy: `{player}`"
                        )));
                    }
                    let cfg = map
                        .get("cast_creature_set_copy")
                        .and_then(Value::as_object)
                        .ok_or_else(|| {
                            err("copy_stack_item `cast_creature_set_copy` must be an object")
                        })?;
                    require_exact_keys(
                        cfg,
                        &["controller_scope", "schema_version"],
                        "copy_stack_item.cast_creature_set_copy",
                    )?;
                    let cscope = str_field(cfg, "controller_scope").unwrap_or("");
                    if u64_field(cfg, "schema_version") != Some(1)
                        || !matches!(cscope, "observed_caster" | "ability_controller")
                    {
                        return Err(err(
                            "copy_stack_item `cast_creature_set_copy` must have schema_version=1 and controller_scope in {observed_caster, ability_controller}",
                        ));
                    }
                    "Operation::CopyStackItem { source: StackRef::Context(copy_source), count: CopyCount::EachOtherControlledCreature, target_mode: Retarget, permanent_exception: None }"
                } else if map.contains_key("fixed_source_cast_copy_version") {
                    require_exact_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "fixed_source_cast_copy_version",
                        ],
                        label,
                    )?;
                    if u64_field(map, "fixed_source_cast_copy_version") != Some(1) {
                        return Err(err(
                            "copy_stack_item `fixed_source_cast_copy_version` must be 1",
                        ));
                    }
                    "Operation::CopyStackItem { source: StackRef::Context(EventSpellCopySource), count: CopyCount::One, target_mode: RetargetToSource, permanent_exception: None }"
                } else if map.contains_key("permanent_spell_copy") {
                    require_allowed_keys(
                        map,
                        &[
                            "op",
                            "stack",
                            "copy_source",
                            "retain_targets_only",
                            "permanent_spell_copy",
                        ],
                        label,
                    )?;
                    let psc = map
                        .get("permanent_spell_copy")
                        .and_then(Value::as_object)
                        .ok_or_else(|| {
                            err("copy_stack_item `permanent_spell_copy` must be an object")
                        })?;
                    let kind = str_field(psc, "kind").ok_or_else(|| {
                        err("copy_stack_item.permanent_spell_copy missing `kind`")
                    })?;
                    let sv = u64_field(psc, "schema_version").ok_or_else(|| {
                        err("copy_stack_item.permanent_spell_copy missing `schema_version`")
                    })?;
                    match (kind, sv) {
                        ("artifact", 1) => {
                            require_exact_keys(
                                map,
                                &[
                                    "op",
                                    "stack",
                                    "copy_source",
                                    "retain_targets_only",
                                    "permanent_spell_copy",
                                ],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                        }
                        ("second_cast_nonlegendary", 3) => {
                            require_exact_keys(
                                map,
                                &["op", "stack", "copy_source", "permanent_spell_copy"],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                        }
                        ("exile_cast_grant", 2) => {
                            require_exact_keys(
                                map,
                                &["op", "stack", "copy_source", "permanent_spell_copy"],
                                label,
                            )?;
                            require_exact_keys(
                                psc,
                                &["kind", "schema_version", "grant"],
                                "copy_stack_item.permanent_spell_copy",
                            )?;
                            let grant = psc
                                .get("grant")
                                .and_then(Value::as_object)
                                .ok_or_else(|| {
                                    err("copy_stack_item.permanent_spell_copy `grant` must be an object")
                                })?;
                            require_exact_keys(
                                grant,
                                &[
                                    "ability_id",
                                    "event",
                                    "label",
                                    "schema_version",
                                    "semantic_key",
                                ],
                                "copy_stack_item.permanent_spell_copy.grant",
                            )?;
                            if u64_field(grant, "schema_version") != Some(1) {
                                return Err(err(
                                    "copy_stack_item.permanent_spell_copy.grant requires `schema_version: 1`",
                                ));
                            }
                            for sk in ["ability_id", "event", "label", "semantic_key"] {
                                if str_field(grant, sk).unwrap_or("").is_empty() {
                                    return Err(err(format!(
                                        "copy_stack_item.permanent_spell_copy.grant `{sk}` must be non-empty string"
                                    )));
                                }
                            }
                        }
                        _ => {
                            return Err(err(format!(
                                "copy_stack_item unsupported `permanent_spell_copy` ({kind}, v{sv})"
                            )));
                        }
                    }
                    let target_mode = if bool_field(map, "retain_targets_only") == Some(true) {
                        "RetainTargetsOnly"
                    } else {
                        "Retarget"
                    };
                    return Err(err(format!(
                        "copy_stack_item missing artifact variant: Operation::CopyStackItem {{ source: StackRef::Context({copy_source}), count: CopyCount::One, target_mode: {target_mode}, permanent_exception: Some({kind}/v{sv}) }}"
                    )));
                } else if map.contains_key("retain_targets_only") {
                    require_exact_keys(
                        map,
                        &["op", "stack", "copy_source", "retain_targets_only"],
                        label,
                    )?;
                    let source = match copy_source {
                        "$context.event_spell_copy_source" => {
                            if !targets.is_empty() {
                                return Err(err(
                                    "copy_stack_item `$context.event_spell_copy_source` lowering requires no declared targets",
                                ));
                            }
                            StackCopySource::EventSpellCopySource
                        }
                        "$context.activation_copy_source" => StackCopySource::ActivationCopySource,
                        "$context.declared_attack_copy_source" => {
                            StackCopySource::DeclaredAttackCopySource
                        }
                        _ => unreachable!("copy_source validated above"),
                    };
                    return Ok(Operation::CopyStackItem {
                        source,
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    });
                } else {
                    require_exact_keys(map, &["op", "stack", "copy_source"], label)?;
                    let source = match copy_source {
                        "$context.event_spell_copy_source" => {
                            if !targets.is_empty() {
                                return Err(err(
                                    "copy_stack_item `$context.event_spell_copy_source` lowering requires no declared targets",
                                ));
                            }
                            StackCopySource::EventSpellCopySource
                        }
                        "$context.activation_copy_source" => StackCopySource::ActivationCopySource,
                        "$context.declared_attack_copy_source" => {
                            StackCopySource::DeclaredAttackCopySource
                        }
                        _ => unreachable!("copy_source validated above"),
                    };
                    return Ok(Operation::CopyStackItem {
                        source,
                        target_mode: StackCopyTargetMode::Retarget,
                    });
                }
            }
        }
        "$stack" => {
            require_exact_keys(map, &["op", "stack", "resolving_source_copy"], label)?;
            if bool_field(map, "resolving_source_copy") != Some(true) {
                return Err(err(
                    "copy_stack_item `resolving_source_copy` must be boolean `true`",
                ));
            }
            "Operation::CopyStackItem { source: StackRef::ResolvingSource, count: CopyCount::One, target_mode: Retarget, permanent_exception: None }"
        }
        other => {
            return Err(err(format!(
                "copy_stack_item unsupported `stack` binding: `{other}`"
            )));
        }
    };

    Err(err(format!(
        "copy_stack_item missing artifact variant: {spec}"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(event: &str, active_zone: &str, effect: Value) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn assert_missing_variant(res: LoweringResult<Operation>, expected_substr: &str) {
        let msg = res.expect_err("expected fail-closed error").message;
        assert!(
            msg.contains("missing artifact variant") && msg.contains(expected_substr),
            "expected missing artifact variant containing `{expected_substr}`, got `{msg}`"
        );
    }

    #[test]
    fn copy_stack_item_validates_closed_shapes_and_fails_closed() {
        let plain = json!({ "op": "copy_stack_item", "stack": "$target.0" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", plain.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let spell_targets = [TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        }];
        let creature_targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        // Clean lowered shapes
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&plain), &spell_targets, &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let retain_target =
            json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": true });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&retain_target), &spell_targets, &mut derivs)
                .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        // StackAbility and StackSpellOrAbility match admission.rs `is_stack()`
        let ability_targets = [TargetRequirement::StackAbility {
            kind: np_card_program::artifacts::action_targets::StackAbilityKind::Any,
            source_predicate: None,
        }];
        let spell_or_ability_targets = [TargetRequirement::StackSpellOrAbility {
            exclude_self: false,
            predicate: None,
        }];
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&plain), &ability_targets, &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&retain_target), &ability_targets, &mut derivs)
                .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        assert_eq!(
            lower_copy_stack_item(
                &ctx,
                as_map(&plain),
                &spell_or_ability_targets,
                &mut derivs
            )
            .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            lower_copy_stack_item(
                &ctx,
                as_map(&retain_target),
                &spell_or_ability_targets,
                &mut derivs
            )
            .unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        let event_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&event_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let activation_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.activation_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&activation_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::ActivationCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        let attack_copy = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.declared_attack_copy_source",
            "retain_targets_only": true
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&attack_copy), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::DeclaredAttackCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );

        let activation_copy_key = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "activation_copy_source": "$context.activation_copy_source"
        });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&activation_copy_key), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::ActivationCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }
        );

        // Non-StackSpell target and targeted event_spell_copy_source fail closed
        assert!(
            lower_copy_stack_item(&ctx, as_map(&plain), &creature_targets, &mut derivs).is_err()
        );
        assert!(
            lower_copy_stack_item(&ctx, as_map(&event_copy), &creature_targets, &mut derivs)
                .is_err()
        );

        // Fixed copy count with retain_targets_only lowers to Operation::Sequence of CopyStackItem.
        let myojin = json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": true, "fixed_copy_count": 3 });
        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&myojin), &spell_targets, &mut derivs).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 },
                        target_mode: StackCopyTargetMode::RetainTargetsOnly,
                    };
                    3
                ],
            }
        );
        assert!(
            lower_copy_stack_item(&ctx, as_map(&myojin), &creature_targets, &mut derivs).is_err()
        );
        assert!(lower_copy_stack_item(&ctx, as_map(&myojin), &[], &mut derivs).is_err());

        // Rare/tail shapes remain strictly failing closed
        for (sample, needle) in [
            (
                json!({ "op": "copy_stack_item", "stack": "$target.0", "announced_ability_copies": 1 }),
                "CopyCount::AnnouncedX",
            ),
            (
                json!({
                    "op": "copy_stack_item",
                    "stack": "$target.0",
                    "copy_single_target_all_others": { "controller": "$controller" },
                    "copy_single_target_all_others_version": 1
                }),
                "AllOtherValidSingleTargets",
            ),
            (
                json!({
                    "op": "copy_stack_item",
                    "stack": "$stack",
                    "resolving_source_copy": true
                }),
                "ResolvingSource",
            ),
        ] {
            assert_missing_variant(
                lower_copy_stack_item(&ctx, as_map(&sample), &spell_targets, &mut derivs),
                needle,
            );
        }

        // Reject missing target slot and unknown field
        assert!(lower_copy_stack_item(&ctx, as_map(&plain), &[], &mut derivs).is_err());
        let bad = json!({ "op": "copy_stack_item", "stack": "$target.0", "bogus": 1 });
        let msg = lower_copy_stack_item(&ctx, as_map(&bad), &spell_targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");
    }

    #[test]
    fn copy_stack_item_permanent_spell_copy_and_thurid_shapes() {
        let thurid = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "retain_targets_only": true
        });
        let (rec, prog) = make_ctx_data("spell.cast", "battlefield", thurid.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_copy_stack_item(&ctx, as_map(&thurid), &[], &mut derivs).unwrap(),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );

        let nalfeshnee = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": {
                "kind": "exile_cast_grant",
                "schema_version": 2,
                "grant": {
                    "ability_id": "trigger:front:n2:granted:token:1",
                    "event": "step.begin",
                    "label": "At the beginning of the end step, sacrifice this permanent.",
                    "schema_version": 1,
                    "semantic_key": "97a85a3e-258e-49b7-8ebe-7efee808da7a:trigger:front:n2:granted:token:1"
                }
            }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&nalfeshnee), &[], &mut derivs),
            "exile_cast_grant/v2",
        );

        let tawnos = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "retain_targets_only": true,
            "permanent_spell_copy": { "kind": "artifact", "schema_version": 1 }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&tawnos), &[], &mut derivs),
            "target_mode: RetainTargetsOnly, permanent_exception: Some(artifact/v1)",
        );

        let saruman = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": { "kind": "second_cast_nonlegendary", "schema_version": 3 }
        });
        assert_missing_variant(
            lower_copy_stack_item(&ctx, as_map(&saruman), &[], &mut derivs),
            "target_mode: Retarget, permanent_exception: Some(second_cast_nonlegendary/v3)",
        );

        let bad_grant = json!({
            "op": "copy_stack_item",
            "stack": "$context.stack",
            "copy_source": "$context.event_spell_copy_source",
            "permanent_spell_copy": {
                "kind": "exile_cast_grant",
                "schema_version": 2,
                "grant": { "schema_version": 1 }
            }
        });
        let msg = lower_copy_stack_item(&ctx, as_map(&bad_grant), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");
    }
}
