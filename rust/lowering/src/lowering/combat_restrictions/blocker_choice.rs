use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, PublicObjectChoice};

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// Let the announced opponent choose the exception to a same-turn blocking rule.
pub(crate) fn lower_opponent_choose_lone_blocker(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || targets != [TargetRequirement::OpponentPlayer]
        || !ctx.current_ability.is_some_and(|ability| ability.event == "resolve"
            && ability.active_zone == "stack" && ability.effects.len() == 1 && ability.modes.is_empty())
        || !["combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn",
             "target.revalidate_resolution"].iter().all(|cap| ctx.has_capability(cap))
        || serde_json::json!({"op":"opponent_choose_lone_blocker","opponent_choose_lone_blocker_version":1,
                           "player":"$target.0","restriction":"cant_block"}).as_object() != Some(map)
    {
        return Err(err("Lone blocker requires the exact targeted opponent blocking rule"));
    }
    Ok(Operation::ChoosePublicObject { choice: PublicObjectChoice::OpponentLoneBlocker })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: Vec::new(),
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test Card".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            other => panic!("expected JSON object, got {other:?}"),
        }
    }

    #[test]
    fn opponent_choose_lone_blocker_requires_exact_opponent_source() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let war_cry = as_map(json!({
            "op": "opponent_choose_lone_blocker",
            "opponent_choose_lone_blocker_version": 1,
            "player": "$target.0",
            "restriction": "cant_block"
        }));
        assert!(
            lower_opponent_choose_lone_blocker(
                &ctx,
                &war_cry,
                &[TargetRequirement::OpponentPlayer],
                &mut defs
            )
            .is_err()
        );
    }
}
