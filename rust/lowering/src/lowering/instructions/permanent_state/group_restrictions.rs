//! Ordered fixed declaration restrictions over optional announced creature cohorts.

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{
    Operation, RecipientRef, TargetGroup, TargetRequirement,
    action_targets::TargetGroupId,
    instruction::CreatureClauseAction,
    recipient::{DestructionBatch, RegenerationPolicy},
};
use serde_json::{Value, json};

pub(in crate::lowering) fn target_groups(ability: &AbilityIR) -> Option<Vec<TargetGroup>> {
    if ability.event != "resolve" || ability.active_zone != "stack" || !ability.modes.is_empty()
        || !["combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn",
            "target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let schema = ability.target_schema.as_ref()?;
    if ability.has_capability("permanent.destroy.effect")
        && *schema == json!({"groups":[
            {"categories":["permanent"],"id":"clause_0","max":1,"min":1,"types_any":["land"],"zones":["battlefield"]},
            {"categories":["permanent"],"id":"clause_1","max":2,"min":0,"types_any":["creature"],"zones":["battlefield"]},
        ]})
        && ability.effects == [
            json!({"op":"destroy","card":"$target_group.clause_0.0"}),
            json!({"op":"grant_declaration_restriction_until_end_of_turn","restriction":"cant_block","cards":"$target_group.clause_1"}),
        ]
    {
        return Some(TargetGroup::land_then_optional_creatures().into());
    }
    if ability.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        && *schema == json!({"categories":["permanent"],"count":2,"types_any":["creature"],"up_to":2,"zones":["battlefield"]})
        && ability.effects == [
            json!({"op":"modify_stats_until_end_of_turn","cards":"$targets","power":1,"toughness":0}),
            json!({"op":"grant_declaration_restriction_until_end_of_turn","cards":"$targets","restriction":"unblockable"}),
        ]
    {
        return Some(vec![TargetGroup::optional_creature_pair(TargetGroupId(0))]);
    }
    None
}

pub(in crate::lowering::instructions) fn lower(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Option<Operation>> {
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    let Some(authored) = target_groups(ability) else { return Ok(None); };
    let bad = || err("ordered declaration restriction lost its authored target group");
    let Some(index) = ctx.current_instruction_index else { return Err(bad()); };
    if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || !targets.is_empty() || groups != authored
        || ability.effects.get(index) != Some(effect)
    {
        return Err(bad());
    }
    let operation = match (groups.len(), index) {
        (2, 0) => Operation::DestructionBatch { batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 }, regeneration: RegenerationPolicy::Allowed,
        }},
        (2, 1) => Operation::ApplyCreatureClause { group:1, action:CreatureClauseAction::CantBlockUntilEndOfTurn },
        (1, 0) => Operation::ApplyCreatureClause { group:0, action:CreatureClauseAction::ModifyFixedStats { power:1, toughness:0 }},
        (1, 1) => Operation::ApplyCreatureClause { group:0, action:CreatureClauseAction::CantBeBlockedUntilEndOfTurn },
        _ => return Err(bad()),
    };
    Ok(Some(operation))
}
