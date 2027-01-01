//! Transform and flip lowering helpers (`transform`, `flip`) extracted
//! verbatim from `w9_copy_clone_phase`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

// ============================================================================
// 2. transform -> Operation::Transform
// ============================================================================

/// Lower closed `transform` instructions into [`Operation::Transform`].
///
/// Mirrors the strict contract in `instructions::lower_transform` and emits
/// exact gap messages for the 3 non-plain corpus shapes (`Moonmist` subtype
/// transform, `The Emperor of Palamecia` paid-cast counter threshold, and
/// `Wedding Announcement` end-step reward counter threshold).
pub(crate) fn lower_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "transform")?;

    if map.contains_key("subtype") || map.contains_key("subtype_transform_version") {
        return lower_subtype_transform(ctx, map, targets);
    }
    if map.contains_key("paid_cast_source_counter_threshold") {
        return Err(err(
            "transform with `paid_cast_source_counter_threshold` requires a conditional counter-threshold transform shape",
        ));
    }
    if map.contains_key("end_step_reward_counter_threshold") {
        return Err(err(
            "transform with `end_step_reward_counter_threshold` requires an end-step reward counter-threshold transform shape",
        ));
    }

    const ALLOWED_KEYS: &[&str] = &["op", "card", "expected_transform_count"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("transform has unsupported field `{key}`")));
        }
    }

    match str_field(map, "card") {
        None | Some("$source.zone_object" | "$source") => {
            if !targets.is_empty() {
                return Err(err("source transform does not accept targets"));
            }
            if let Some(expected) = map.get("expected_transform_count") {
                if expected.as_str() != Some("$source.transform_count") {
                    return Err(err(
                        "transform `expected_transform_count` must be `$source.transform_count`",
                    ));
                }
            }
            Ok(Operation::Transform { target: None })
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err("target transform requires exactly one target"));
            }
            if map.contains_key("expected_transform_count") {
                return Err(err(
                    "target transform does not accept `expected_transform_count`",
                ));
            }
            Ok(Operation::Transform { target: Some(0) })
        }
        Some(other) => Err(err(format!(
            "transform has unsupported card binding `{other}`"
        ))),
    }
}

/// Lower the exact mass transform followed by its non-Wolf combat shield.
pub(crate) fn lower_subtype_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    let transform = json!({"op":"transform","subtype":"human","subtype_transform_version":1});
    let prevention = json!({
        "damage_kind":"combat","duration":"until_end_of_turn","mode":"all",
        "op":"create_damage_prevention_shield","source":"$source","subject":"*",
        "scope":{
            "excluded_source_ref":null,"excluded_target_ref":null,
            "source_characteristics_all":["creature"],"source_characteristics_any":[],
            "source_characteristics_none":["werewolf","wolf"],"source_colors_any":[],
            "source_colors_none":[],"source_controller_relation":"any","source_ref":null,
            "target_characteristics_all":[],"target_characteristics_any":[],
            "target_characteristics_none":[],"target_controller_relation":"any",
            "target_kinds":[],"target_ref":null
        }
    });
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
        || !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || transform.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.effects == [transform, prevention]
                && ability.target_schema.is_none() && ability.modes.is_empty()
                && ["damage.prevention.persistent_amount", "permanent.transform.face_change",
                    "permanent.transform.fixed_subtype_set", "resolution.effect_sequence.fixed_clauses"]
                    .into_iter().all(|cap| ability.has_capability(cap))
        })
    {
        return Err(err("mass transform requires its exact subtype and ordered combat shield"));
    }
    Ok(Operation::TransformSubtypeSet { subtype: "human".into() })
}

/// Fail-closed handler for `flip` (0 exact corpus rows; corpus uses
/// `flip_source_permanent` [5]).
pub(crate) fn lower_flip(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `flip` requires a new Operation::Flip variant (corpus uses `flip_source_permanent`)",
    ))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn mass_transform_requires_the_original_ordered_subtype_and_prevention() {
        let transform = json!({"op":"transform","subtype":"human","subtype_transform_version":1});
        let prevention = json!({
            "damage_kind":"combat","duration":"until_end_of_turn","mode":"all",
            "op":"create_damage_prevention_shield","source":"$source","subject":"*",
            "scope":{
                "excluded_source_ref":null,"excluded_target_ref":null,
                "source_characteristics_all":["creature"],"source_characteristics_any":[],
                "source_characteristics_none":["werewolf","wolf"],"source_colors_any":[],
                "source_colors_none":[],"source_controller_relation":"any","source_ref":null,
                "target_characteristics_all":[],"target_characteristics_any":[],
                "target_characteristics_none":[],"target_controller_relation":"any",
                "target_kinds":[],"target_ref":null
            }
        });
        let (record, mut program) = make_ctx_data("resolve", "stack", vec![
            "damage.prevention.persistent_amount", "permanent.transform.face_change",
            "permanent.transform.fixed_subtype_set", "resolution.effect_sequence.fixed_clauses",
        ], transform);
        program.abilities[0].effects.push(prevention);
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ability)
                .unwrap().for_instruction(0);
            lower_subtype_transform(&ctx, as_map(&ability.effects[0]), &[])
        };
        assert_eq!(lower(&program).unwrap(), Operation::TransformSubtypeSet { subtype: "human".into() });
        program.abilities[0].effects[1]["scope"]["source_characteristics_none"] = json!(["wolf"]);
        assert!(lower(&program).is_err());
    }

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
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
            capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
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

    #[test]
    fn transform_lowers_source_and_target_and_rejects_thresholds() {
        let src = json!({
            "op": "transform",
            "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        });
        let tgt = json!({ "op": "transform", "card": "$target.0" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], src.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_transform(&ctx, as_map(&src), &[], &mut derivs).unwrap(),
            Operation::Transform { target: None }
        );
        assert_eq!(
            lower_transform(
                &ctx,
                as_map(&tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Transform { target: Some(0) }
        );

        assert!(
            lower_transform(
                &ctx,
                as_map(&src),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        let bad_tgt = json!({
            "op": "transform",
            "card": "$target.0",
            "expected_transform_count": "$source.transform_count",
        });
        assert!(
            lower_transform(
                &ctx,
                as_map(&bad_tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        for bad in [
            json!({ "op": "transform", "subtype": "human", "subtype_transform_version": 1 }),
            json!({
                "op": "transform",
                "card": "$source.zone_object",
                "expected_transform_count": "$source.transform_count",
                "paid_cast_source_counter_threshold": { "counter": "+1/+1", "minimum": 3, "schema_version": 1 },
            }),
            json!({
                "op": "transform",
                "card": "$source.zone_object",
                "end_step_reward_counter_threshold": 1,
                "expected_transform_count": "$source.transform_count",
            }),
        ] {
            assert!(lower_transform(&ctx, as_map(&bad), &[], &mut derivs).is_err());
        }
    }
}
