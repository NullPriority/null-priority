//! Wave 9 misc-tail closed 3-key `extra_turn` lowering (`Operation::ExtraTurn`).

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

/// Lower closed 3-key `extra_turn` instructions (33/39 corpus cards) into
/// [`Operation::ExtraTurn`].
///
/// Extends `instructions::lower_extra_turn` by also accepting
/// `player: "$controller"` (27 corpus cards) alongside `player: "$target.0"`
/// (6 corpus cards). Extended variants (`extra_turn_end_step_loss_version`,
/// `spell_color_history_version`, `$target_group.*`) fail closed.
pub(crate) fn lower_extra_turn_tail(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("extra_turn requires schema version 5+"));
    }
    if str_field(map, "op") != Some("extra_turn") {
        return Err(err("expected opcode `extra_turn`"));
    }
    if map.contains_key("extra_turn_end_step_loss_version") {
        return Err(err(
            "extra_turn with `extra_turn_end_step_loss_version` awaits delayed end-step loss hook",
        ));
    }
    if map.contains_key("spell_color_history_version") {
        return Err(err(
            "extra_turn with `spell_color_history_version` awaits cast-color history condition",
        ));
    }
    require_exact_keys(map, &["op", "player", "source"], "extra_turn")?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("extra_turn requires `source: \"$source\"`"));
    }

    let recipient = match str_field(map, "player") {
        Some("$controller") => {
            if !targets.is_empty() {
                return Err(err(
                    "extra_turn for `$controller` does not accept announced targets",
                ));
            }
            RecipientRef::Controller
        }
        Some("$target.0") => {
            if !is_sole_player_target(targets) {
                return Err(err(
                    "extra_turn for `$target.0` requires sole announced Player or OpponentPlayer target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) if other.starts_with("$target_group.") => {
            return Err(err(format!(
                "extra_turn with `{other}` awaits multi-group target slot resolution"
            )));
        }
        Some(other) => {
            return Err(err(format!("extra_turn has unsupported player `{other}`")));
        }
        None => return Err(err("extra_turn `player` must be a string")),
    };

    Ok(Operation::ExtraTurn { recipient })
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
    fn extra_turn_tail_lowers_controller_and_target_and_rejects_extensions() {
        let controller = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source"
        });
        let (rec, prog) = make_ctx_data(vec![controller.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_extra_turn_tail(&ctx, as_map(&controller), &[], &mut derivs).unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::Controller
            }
        );

        let targeted = json!({
            "op": "extra_turn",
            "player": "$target.0",
            "source": "$source"
        });
        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        let target_group = json!({
            "op": "extra_turn",
            "player": "$target_group.clause_0.0",
            "source": "$source"
        });
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&target_group),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .to_string()
            .contains("$target_group.clause_0.0")
        );

        // Controller extra turn with stray target fails.
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&controller),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Extended variants fail closed with explicit diagnostics.
        let end_step_loss = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "extra_turn_end_step_loss_version": 1
        });
        assert!(
            lower_extra_turn_tail(&ctx, as_map(&end_step_loss), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("extra_turn_end_step_loss_version")
        );

        let color_history = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "spell_color_history_version": 1,
            "opponent_cast_color": "U"
        });
        assert!(
            lower_extra_turn_tail(&ctx, as_map(&color_history), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("spell_color_history_version")
        );

        // Schema < 5 fails.
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_extra_turn_tail(&ctx_v4, as_map(&controller), &[], &mut derivs).is_err());
    }
}
