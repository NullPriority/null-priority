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
        return Err(err(
            "transform with `subtype` / `subtype_transform_version` requires a set-based transform Operation",
        ));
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
