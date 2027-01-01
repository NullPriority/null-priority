//! The untargeted controller draw or opponent damage branch of a death trigger.

use super::{LoweringContext, LoweringResult, Map, Operation, TargetRequirement, Value, err};
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("attacking_death_branch requires the exact untargeted death result");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let amount = map
        .get("attacking_death_branch")
        .and_then(|branch| branch.pointer("/otherwise/amount"))
        .and_then(Value::as_u64)
        .and_then(|value| u32::try_from(value).ok())
        .filter(|value| *value > 0)
        .ok_or_else(invalid)?;
    let exact = json!({
        "op":"draw","count":1,"player":"$controller","private":true,
        "attacking_death_branch":{"schema_version":1,
            "otherwise":{"op":"damage_each_opponent","amount":amount,"source":"$source"}},
    });
    if ctx.schema_version != 6
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || ability.event != "creature.dies"
        || ability.active_zone != "battlefield"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || ability.effects.as_slice() != std::slice::from_ref(&exact)
        || exact.as_object() != Some(map)
        || !ability.has_capability("resolution.event_player.attacking_death_branch")
        || !ability.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(invalid());
    }
    Ok(Operation::DrawIfAnotherCreatureDiedAttacking {
        otherwise_damage: amount,
    })
}
