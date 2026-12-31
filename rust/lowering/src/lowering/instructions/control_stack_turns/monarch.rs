//! Monarch opcode lowerer (ecome_monarch -> Operation::AcquireMonarch).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

/// Lower `become_monarch` (`{"op": "become_monarch", "player": "$controller"}`)
/// into [`Operation::AcquireMonarch`].
///
/// Corpus audit (wave 5): 50/50 blocked findings share exact shape
/// `{"op": "become_monarch", "player": "$controller"}` (43 directly blocked on
/// missing opcode).
pub(crate) fn lower_become_monarch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("become_monarch requires schema version 6+"));
    }
    require_exact_keys("become_monarch", map, &["op", "player"])?;
    if !targets.is_empty() {
        return Err(err(format!(
            "become_monarch expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    match str_field(map, "player") {
        Some("$controller") => Ok(Operation::AcquireMonarch {
            recipient: RecipientRef::Controller,
        }),
        Some(other) => Err(err(format!(
            "become_monarch unsupported player binding `{other}` (only `$controller` is lowered)"
        ))),
        None => Err(err("become_monarch field `player` must be a string")),
    }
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
            oracle_id: "card-w9".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{W}".to_string()),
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
            oracle_id: "card-w9".to_string(),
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
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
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
    fn lowers_become_monarch_controller() {
        let op = run_handler(
            lower_become_monarch,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$controller" }),
            &[],
        )
        .expect("become_monarch for $controller should lower");
        assert_eq!(
            op,
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller,
            }
        );
    }

    #[test]
    fn become_monarch_fails_closed_on_schema_or_binding() {
        assert!(
            run_handler(
                lower_become_monarch,
                5,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "become_monarch", "player": "$controller" }),
                &[],
            )
            .is_err()
        );

        assert!(
            run_handler(
                lower_become_monarch,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "become_monarch", "player": "$target.0" }),
                &[],
            )
            .is_err()
        );

        assert!(
            run_handler(
                lower_become_monarch,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "become_monarch", "player": "$controller", "extra": true }),
                &[],
            )
            .is_err()
        );

        assert!(
            run_handler(
                lower_become_monarch,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "become_monarch", "player": "$controller" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }
}
