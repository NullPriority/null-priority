//! `exile_death_then_create_linked_copy` strict validator and fail-closed handler.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

/// Strict validator + fail-closed handler for
/// `exile_death_then_create_linked_copy` (3 corpus occ / 2 cards).
///
/// Closed shapes:
/// - `schema_version: 1` (*Hofri Ghostforge*): requires `return_ability`
///   object `{ kind: "granted_triggered", value: { ability_id, event, label, schema_version: 1, semantic_key } }`.
/// - `schema_version: 2` (*Nightmare Shepherd*): requires `additional_subtype`
///   (non-empty string), `power` (integer), `toughness` (integer).
pub(crate) fn lower_exile_death_then_create_linked_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "exile_death_then_create_linked_copy";
    require_v6(ctx, label)?;
    if str_field(map, "op") != Some(label) {
        return Err(err(format!("{label} requires `op: \"{label}\"`")));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{label} expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err(format!("{label} missing integer `schema_version`")))?;
    match sv {
        1 => {
            require_exact_keys(map, &["op", "return_ability", "schema_version"], label)?;
            let ra = map
                .get("return_ability")
                .and_then(Value::as_object)
                .ok_or_else(|| err(format!("{label} `return_ability` must be an object")))?;
            require_exact_keys(ra, &["kind", "value"], &format!("{label}.return_ability"))?;
            if str_field(ra, "kind") != Some("granted_triggered") {
                return Err(err(format!(
                    "{label}.return_ability `kind` must be \"granted_triggered\""
                )));
            }
            let val = ra
                .get("value")
                .and_then(Value::as_object)
                .ok_or_else(|| err(format!("{label}.return_ability `value` must be an object")))?;
            require_exact_keys(
                val,
                &[
                    "ability_id",
                    "event",
                    "label",
                    "schema_version",
                    "semantic_key",
                ],
                &format!("{label}.return_ability.value"),
            )?;
            if u64_field(val, "schema_version") != Some(1) {
                return Err(err(format!(
                    "{label}.return_ability.value requires `schema_version: 1`"
                )));
            }
            for k in ["ability_id", "event", "label", "semantic_key"] {
                if str_field(val, k).unwrap_or("").is_empty() {
                    return Err(err(format!(
                        "{label}.return_ability.value `{k}` must be a non-empty string"
                    )));
                }
            }
            Err(err(format!(
                "{label} v1 missing artifact variant: Operation::ExileDeathThenCreateLinkedCopy {{ exception: None, leave_return_ability: Some(GrantedTriggered) }}"
            )))
        }
        2 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "additional_subtype",
                    "power",
                    "schema_version",
                    "toughness",
                ],
                label,
            )?;
            let subtype = str_field(map, "additional_subtype")
                .filter(|s| !s.is_empty())
                .ok_or_else(|| {
                    err(format!(
                        "{label} `additional_subtype` must be a non-empty string"
                    ))
                })?;
            let power = u64_field(map, "power")
                .ok_or_else(|| err(format!("{label} `power` must be a non-negative integer")))?;
            let toughness = u64_field(map, "toughness").ok_or_else(|| {
                err(format!(
                    "{label} `toughness` must be a non-negative integer"
                ))
            })?;
            Err(err(format!(
                "{label} v2 missing artifact variant: Operation::ExileDeathThenCreateLinkedCopy {{ exception: Some(AdditionalSubtype({subtype:?}), PowerToughness({power}, {toughness})), leave_return_ability: None }}"
            )))
        }
        other => Err(err(format!(
            "{label} unsupported `schema_version`: {other}"
        ))),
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
    fn exile_death_then_create_linked_copy_validates_v1_v2_and_rejects_bad() {
        let v1 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 1,
                "return_ability": {
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n2:granted:token:1",
                        "event": "permanent.leave.self",
                        "label": "When this token leaves the battlefield, return the exiled card to its owner's graveyard.",
                        "schema_version": 1,
                        "semantic_key": "abc:trigger:front:n2:granted:token:1"
                    }
                }
            }),
            &[],
        )
        .unwrap_err();
        assert!(v1.to_string().contains("ExileDeathThenCreateLinkedCopy"));

        let v2 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 2,
                "additional_subtype": "nightmare",
                "power": 1,
                "toughness": 1
            }),
            &[],
        )
        .unwrap_err();
        assert!(v2.to_string().contains("nightmare"));

        // Adjacent reject: v3, missing field in v2
        let v3 = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({ "op": "exile_death_then_create_linked_copy", "schema_version": 3 }),
            &[],
        )
        .unwrap_err();
        assert!(v3.to_string().contains("unsupported `schema_version`: 3"));

        let missing = run_handler(
            lower_exile_death_then_create_linked_copy,
            6,
            json!({
                "op": "exile_death_then_create_linked_copy",
                "schema_version": 2,
                "additional_subtype": "nightmare",
                "power": 1
            }),
            &[],
        )
        .unwrap_err();
        assert!(missing.to_string().contains("toughness"));
    }
}
