//! `choose_objects` + `copy_source` and plain `copy_stack_item` lowering helpers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, StackCopySource, StackCopyTargetMode,
};

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

fn validate_sv1_object(map: &Map<String, Value>, field: &str, label: &str) -> LoweringResult<()> {
    let inner = map
        .get(field)
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{label} `{field}` must be a JSON object")))?;
    require_exact_keys(inner, &["schema_version"], &format!("{label}.{field}"))?;
    if u64_field(inner, "schema_version") != Some(1) {
        return Err(err(format!("{label}.{field} requires `schema_version: 1`")));
    }
    Ok(())
}

/// Closed classifier/validator for `choose_objects` instructions carrying the
/// `copy_source` marker subsystem (CR 707.10).
///
/// Validates all 4 exact corpus shapes:
/// - `demonstrate` (`schema_version: 1`) — e.g. *Incarnation Technique* (8 occ)
/// - `gravestorm` (`schema_version: 1`) — e.g. *Follow the Bodies* (3 occ)
/// - `prior_qualified_cast_copy` (`schema_version: 1`) — e.g. *Thousand-Year Storm* (1 occ)
/// - `counter_kinds_cast_copy` (`schema_version: 1`) — e.g. *Storm of Forms* (1 occ)
///
/// Always fails closed with the exact minimal `Operation::CopyStackItem` delta
/// because current `Operation::CopyStackItem` only supports single-copy
/// `Retarget`/`RetainTargetsOnly` without dynamic copy counts or opponent-copy
/// semantics.
pub(crate) fn lower_choose_objects_copy_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "choose_objects[copy_source]";
    require_v6(ctx, label)?;
    if str_field(map, "op") != Some("choose_objects") {
        return Err(err(format!("{label} requires `op: \"choose_objects\"`")));
    }
    if str_field(map, "copy_source") != Some("$context.event_spell_copy_source") {
        return Err(err(format!(
            "{label} requires `copy_source: \"$context.event_spell_copy_source\"`"
        )));
    }
    if str_field(map, "stack") != Some("$context.stack") {
        return Err(err(format!("{label} requires `stack: \"$context.stack\"`")));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(format!("{label} requires `player: \"$controller\"`")));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{label} expects 0 target requirements, got {}",
            targets.len()
        )));
    }

    let marker = if map.contains_key("demonstrate") {
        "demonstrate"
    } else if map.contains_key("gravestorm") {
        "gravestorm"
    } else if map.contains_key("prior_qualified_cast_copy") {
        "prior_qualified_cast_copy"
    } else if map.contains_key("counter_kinds_cast_copy") {
        "counter_kinds_cast_copy"
    } else {
        return Err(err(format!(
            "{label} has unsupported field or marker subsystem `copy_source`"
        )));
    };

    require_exact_keys(
        map,
        &["op", "copy_source", "player", "stack", marker],
        label,
    )?;
    validate_sv1_object(map, marker, label)?;

    let spec = match marker {
        "demonstrate" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: DemonstrateChoice, target_mode: Retarget }"
        }
        "gravestorm" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: GravestormCount, target_mode: Retarget }"
        }
        "prior_qualified_cast_copy" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: PriorQualifiedSpellsCastThisTurn, target_mode: Retarget }"
        }
        "counter_kinds_cast_copy" => {
            "Operation::CopyStackItem { source: EventSpellCopySource, count: DistinctCounterKinds, target_mode: Retarget }"
        }
        _ => unreachable!("marker validated above"),
    };

    Err(err(format!(
        "{label} ({marker}) missing artifact variant: {spec}"
    )))
}

/// Lower plain `copy_stack_item` shapes expressible on existing
/// [`Operation::CopyStackItem`]. Delegates all residual/extended shapes to an
/// explicit fail-closed error so nothing silently degrades.
///
/// NOTE: `instructions.rs:218` already registers
/// `w9_exact_copy_phase_ops::lower_copy_stack_item` for this opcode. This
/// helper exists strictly for parity verification in standalone W7 tests.
pub(crate) fn lower_copy_stack_item_plain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "copy_stack_item";
    require_v6(ctx, label)?;
    let stack = str_field(map, "stack")
        .ok_or_else(|| err("copy_stack_item missing required string field `stack`"))?;
    let target_mode = match map.get("retain_targets_only") {
        None => StackCopyTargetMode::Retarget,
        Some(Value::Bool(true)) => StackCopyTargetMode::RetainTargetsOnly,
        Some(_) => {
            return Err(err(
                "copy_stack_item `retain_targets_only` must be boolean `true` when present",
            ));
        }
    };
    let expected_keys: &[&str] = match (stack, map.contains_key("retain_targets_only")) {
        ("$target.0", false) => &["op", "stack"],
        ("$target.0", true) => &["op", "stack", "retain_targets_only"],
        ("$context.stack", false) => &["op", "stack", "copy_source"],
        ("$context.stack", true) => &["op", "stack", "copy_source", "retain_targets_only"],
        _ => {
            return Err(err(format!(
                "copy_stack_item unsupported plain `stack` binding: `{stack}`"
            )));
        }
    };
    require_exact_keys(map, expected_keys, label)?;

    let source = match stack {
        "$target.0" => {
            if targets.len() != 1 || !matches!(targets[0], TargetRequirement::StackSpell { .. }) {
                return Err(err(
                    "copy_stack_item `$target.0` requires exactly one StackSpell target",
                ));
            }
            StackCopySource::Target { slot: 0 }
        }
        "$context.stack" => {
            if !targets.is_empty() {
                return Err(err(
                    "copy_stack_item `$context.stack` requires 0 declared targets",
                ));
            }
            match str_field(map, "copy_source") {
                Some("$context.event_spell_copy_source") => StackCopySource::EventSpellCopySource,
                Some("$context.activation_copy_source") => StackCopySource::ActivationCopySource,
                Some("$context.declared_attack_copy_source") => {
                    StackCopySource::DeclaredAttackCopySource
                }
                other => {
                    return Err(err(format!(
                        "copy_stack_item unsupported `copy_source`: {other:?}"
                    )));
                }
            }
        }
        _ => unreachable!("stack validated above"),
    };

    Ok(Operation::CopyStackItem {
        source,
        target_mode,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-w7-tok-tr".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{U}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-w7-tok-tr".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data("resolve", "stack", vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn copy_stack_item_plain_accepts_and_rejects_adjacent() {
        assert_eq!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
            )
            .expect("plain target copy_stack_item should lower"),
            Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }
        );
        assert_eq!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({
                    "op": "copy_stack_item",
                    "stack": "$context.stack",
                    "copy_source": "$context.event_spell_copy_source",
                    "retain_targets_only": true
                }),
                &[],
            )
            .expect("context retain_targets_only copy_stack_item should lower"),
            Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }
        );
        // Adjacent rejects: v5, retain_targets_only: false, extra field, missing StackSpell target
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                5,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
            )
            .is_err()
        );
        assert!(run_handler(
            lower_copy_stack_item_plain,
            6,
            json!({ "op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": false }),
            &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }],
        )
        .is_err());
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0", "fixed_copy_count": 3 }),
                &[TargetRequirement::StackSpell {
                    exclude_self: false,
                    predicate: None
                }],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_copy_stack_item_plain,
                6,
                json!({ "op": "copy_stack_item", "stack": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }

    #[test]
    fn choose_objects_copy_source_validates_all_4_families_and_fails_closed() {
        for marker in [
            "demonstrate",
            "gravestorm",
            "prior_qualified_cast_copy",
            "counter_kinds_cast_copy",
        ] {
            let err = run_handler(
                lower_choose_objects_copy_source,
                6,
                json!({
                    "op": "choose_objects",
                    "copy_source": "$context.event_spell_copy_source",
                    "player": "$controller",
                    "stack": "$context.stack",
                    marker: { "schema_version": 1 }
                }),
                &[],
            )
            .expect_err("copy_source marker must fail closed pending Operation delta");
            assert!(
                err.to_string().contains("missing artifact variant"),
                "expected artifact-delta message for {marker}, got: {err}"
            );
        }
        // Adjacent reject: bad schema_version, unknown marker, non-controller player
        let bad_sv = run_handler(
            lower_choose_objects_copy_source,
            6,
            json!({
                "op": "choose_objects",
                "copy_source": "$context.event_spell_copy_source",
                "player": "$controller",
                "stack": "$context.stack",
                "demonstrate": { "schema_version": 2 }
            }),
            &[],
        )
        .unwrap_err();
        assert!(bad_sv.to_string().contains("schema_version: 1"));

        let bad_player = run_handler(
            lower_choose_objects_copy_source,
            6,
            json!({
                "op": "choose_objects",
                "copy_source": "$context.event_spell_copy_source",
                "player": "$target.0",
                "stack": "$context.stack",
                "gravestorm": { "schema_version": 1 }
            }),
            &[],
        )
        .unwrap_err();
        assert!(bad_player.to_string().contains("$controller"));
    }
}
