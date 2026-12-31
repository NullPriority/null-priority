//! Fail-closed handler for `time_travel` (CR 701.55).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Fail-closed handler for `time_travel` (CR 701.55).
pub(crate) fn lower_time_travel(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("time_travel requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("time_travel does not accept targets"));
    }
    require_exact_keys(map, &["op"])?;
    if str_field(map, "op") != Some("time_travel") {
        return Err(err("expected op `time_travel`"));
    }
    Err(err(
        "unsupported effect instruction opcode `time_travel`: requires Operation::TimeTravel (CR 701.55)",
    ))
}



#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn time_travel_validates_and_reports_missing_variant() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();


        let tt = parse_obj(json!({"op": "time_travel"}));
        assert!(
            lower_time_travel(&ctx, &tt, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::TimeTravel")
        );

        // Adjacent reject: extra key on time_travel
        let bad_tt = parse_obj(json!({"op": "time_travel", "extra": 1}));
        assert!(
            lower_time_travel(&ctx, &bad_tt, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("unexpected field")
        );
    }
}
