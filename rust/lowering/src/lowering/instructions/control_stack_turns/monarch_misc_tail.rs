//! Wave 9 misc-tail `become_monarch` lowering (`Operation::AcquireMonarch`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

fn is_sole_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
    )
}

/// Lower `become_monarch` (51 corpus cards: 50 `$controller`, 1 `$target.0`)
/// into [`Operation::AcquireMonarch`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player"]`
/// - `player`: `"$controller"` (no target requirement) or `"$target.0"`
///   (requires sole `Player` or `OpponentPlayer` target; e.g. M'Baku, Jabari Chieftain).
pub(crate) fn lower_become_monarch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("become_monarch requires schema version 6+"));
    }
    if str_field(map, "op") != Some("become_monarch") {
        return Err(err("expected opcode `become_monarch`"));
    }
    require_exact_keys(map, &["op", "player"], "become_monarch")?;

    let recipient = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.0") => {
            if !is_sole_player_target(targets) {
                return Err(err(
                    "become_monarch with `player: \"$target.0\"` requires sole Player or OpponentPlayer target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) => {
            return Err(err(format!(
                "become_monarch has unsupported player `{other}`"
            )));
        }
        None => return Err(err("become_monarch `player` must be a string")),
    };

    Ok(Operation::AcquireMonarch { recipient })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn become_monarch_lowers_controller_and_target_and_fails_closed() {
        let payload = json!({ "op": "become_monarch", "player": "$controller" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_become_monarch(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller
            }
        );

        let target_payload = json!({ "op": "become_monarch", "player": "$target.0" });
        assert_eq!(
            lower_become_monarch(
                &ctx,
                as_map(&target_payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::AcquireMonarch {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        assert_eq!(
            lower_become_monarch(
                &ctx,
                as_map(&target_payload),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs
            )
            .unwrap(),
            Operation::AcquireMonarch {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        // Missing player target must fail.
        assert!(lower_become_monarch(&ctx, as_map(&target_payload), &[], &mut derivs).is_err());

        // Unknown field must fail.
        let extra = json!({ "op": "become_monarch", "player": "$controller", "extra": 1 });
        assert!(lower_become_monarch(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Bad player ref must fail.
        let bad_player = json!({ "op": "become_monarch", "player": "$opponent" });
        assert!(lower_become_monarch(&ctx, as_map(&bad_player), &[], &mut derivs).is_err());

        // Schema < 6 must fail.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_become_monarch(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }
}
