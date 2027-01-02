//! Lowering for `fixed_bolster` (and alias `bolster`).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value, json};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;

use np_lowering_input::input::AbilityIR;
use np_lowering_input::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

use super::support::{as_positive_u32, req_field, req_str, require_ability, require_exact_keys};

fn tapped_creature_count_effect() -> Value {
    json!({"op": "dragonscale_general_end_step_bolster", "player": "$controller"})
}

pub fn matches_tapped_creature_end_step(ability: &AbilityIR) -> bool {
    ability.event == "step.begin"
        && ability.active_zone == "battlefield"
        && ability.has_capability("trigger.end_step.bolster_tapped_creatures")
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
        && ability.target_schema.as_ref().is_none_or(Value::is_null)
        && ability.cost_schema.as_ref().is_none_or(Value::is_null)
        && ability.trigger_limit.as_ref().is_none_or(Value::is_null)
        && ability.modes.is_empty()
        && ability.handlers.is_empty()
        && ability.destination.is_none()
        && !ability.has_coverage("intervening_condition")
        && ability.effects.as_slice() == [tapped_creature_count_effect()]
}

pub fn lower_tapped_creature_count(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "bolster by tapped creature count")?;
    if !matches_tapped_creature_end_step(require_ability(ctx)?)
        || ctx.instruction_child_depth != 0
        || !targets.is_empty()
        || tapped_creature_count_effect().as_object() != Some(map)
    {
        return Err(err("bolster by tapped creature count requires its exact end step frame"));
    }
    Ok(Operation::BolsterTappedCreatures)
}

/// Lower `fixed_bolster` (and alias `bolster`) into [`Operation::Bolster`].
///
/// Covers 20/21 corpus nodes with exact keys `["op", "player", "amount"]`,
/// `player == "$controller"`, and positive integer `amount`.
///
/// `Operation::Bolster { amount }` is untargeted and does not consume any target
/// slots, so sibling target slots belonging to other instructions on the same
/// spell/ability (e.g., `Enduring Victory`, `Pinion Feast`, `Abzan Advantage`)
/// are permitted.
///
/// Note for wiring: `effects/admission.rs` enforces `amount > 0` via
/// `operation.validate()?` in its explicit match list.
///
/// The named-artifact-token count is evaluated when the trigger resolves.
pub fn lower_bolster(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "bolster")?;
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "player", "amount"])?;

    let op = req_str(map, "op")?;
    if !matches!(op, "fixed_bolster" | "bolster") {
        return Err(err(format!("unexpected bolster opcode `{op}`")));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("bolster requires `player: \"$controller\"`"));
    }

    let amount_val = req_field(map, "amount")?;
    if amount_val.as_str() == Some("differently_named_artifact_tokens")
        && op == "fixed_bolster" && ability.event == "step.begin"
        && ability.active_zone == "battlefield" && ability.has_capability("counter.producer.bolster")
        && _targets.is_empty() && ability.target_schema.is_none()
    {
        return Ok(Operation::BolsterArtifactTokenNames);
    }
    if !amount_val.is_u64() {
        return Err(err(format!(
            "bolster dynamic amount `{amount_val}` is unrepresented; \
             minimal artifact addition: change `Operation::Bolster::amount` from `u32` to `AmountExpr`"
        )));
    }
    let amount = as_positive_u32(amount_val)
        .ok_or_else(|| err("bolster `amount` must be a positive integer"))?;

    Ok(Operation::Bolster { amount })
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::support::{as_map, make_ctx_data};
    use serde_json::json;

    #[test]
    fn bolster_lowers_fixed_and_rejects_dynamic_amount() {
        let ok = json!({
            "op": "fixed_bolster",
            "player": "$controller",
            "amount": 3
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![ok.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_bolster(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::Bolster { amount: 3 }
        );

        // Sibling target slots on the same spell (e.g. Enduring Victory, Pinion Feast,
        // Abzan Advantage) do not block untargeted bolster.
        assert_eq!(
            lower_bolster(
                &ctx,
                as_map(&ok),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Bolster { amount: 3 }
        );
        assert_eq!(
            lower_bolster(&ctx, as_map(&ok), &[TargetRequirement::Player], &mut derivs).unwrap(),
            Operation::Bolster { amount: 3 }
        );

        let dyn_bolster = json!({
            "op": "fixed_bolster",
            "player": "$controller",
            "amount": "differently_named_artifact_tokens"
        });
        assert!(lower_bolster(&ctx, as_map(&dyn_bolster), &[], &mut derivs).is_err());

        let (record, mut program) = make_ctx_data("step.begin", "battlefield", None, vec![dyn_bolster.clone()]);
        program.abilities[0].capability_dependencies.push("counter.producer.bolster".into());
        let triggered = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        assert_eq!(lower_bolster(&triggered, as_map(&dyn_bolster), &[], &mut derivs).unwrap(),
            Operation::BolsterArtifactTokenNames);
        let mut wrong = dyn_bolster;
        wrong["amount"] = json!("all_artifact_tokens");
        assert!(lower_bolster(&triggered, as_map(&wrong), &[], &mut derivs).is_err());
        let zero = json!({ "op": "fixed_bolster", "player": "$controller", "amount": 0 });
        assert!(lower_bolster(&ctx, as_map(&zero), &[], &mut derivs).is_err());
    }
}
