use super::*;
use _np_rules_native::game::artifacts::instruction::OptionalHandRedrawPlan;

pub(in crate::lowering::instructions) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6 || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || !ctx.is_current_face(ability)
        || !ctx.has_capability("choice.hand.optional_apnap_whole_hand_redraw")
        || str_field(map, "actor") != Some("$controller")
    {
        return Err(err("Optional whole-hand redraw requires its authenticated root and controller"));
    }
    if ctx.current_mode.is_none()
        && (ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map))
    {
        return Err(err("Optional whole-hand redraw requires its exact sole authored body"));
    }
    let spell = ability.event == "resolve" && ability.active_zone == "stack";
    let battlefield = ability.active_zone == "battlefield";
    let plan = match map.get("schema_version").and_then(as_u16) {
        Some(1) if targets.is_empty() && (spell
            || (battlefield && ability.event == "creature.dies.self" && ctx.current_mode.is_none())) => {
            require_exact_keys(map, &["op", "actor", "count", "schema_version"])?;
            let draw = map.get("count").and_then(as_u16).filter(|count| *count != 0)
                .ok_or_else(|| err("Optional whole-hand redraw needs a positive fixed draw"))?;
            OptionalHandRedrawPlan::Table { draw, damage_to_discarding_opponents: None }
        }
        Some(2) if battlefield && ability.event == "permanent.enter.self"
            && ctx.current_mode.is_none() && matches!(targets, [TargetRequirement::OpponentPlayer])
            && ctx.has_capability("choice.hand.controller_redraw_for_target_damage")
            && str_field(map, "target") == Some("$target.0") => {
            require_exact_keys(map, &["op", "actor", "target", "schema_version"])?;
            OptionalHandRedrawPlan::ControllerForTargetDamage { target: 0 }
        }
        Some(3) if spell && targets.is_empty() && ctx.current_mode.is_none()
            && ctx.has_capability("resolution.effect.optional_table_redraw_then_damage")
            && ctx.has_capability("damage.result.player_life")
            && map.get("count").and_then(as_u16) == Some(5) => {
            require_exact_keys(map, &["op", "actor", "count", "schema_version"])?;
            OptionalHandRedrawPlan::Table { draw: 5, damage_to_discarding_opponents: Some(5) }
        }
        _ => return Err(err("Unsupported optional redraw scope, price, or result")),
    };
    Ok(Operation::OptionalWholeHandRedraw { plan })
}
