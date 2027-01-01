//! Lower a closed untargeted cross-zone exile clause.

use serde_json::{Map, Value};

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use _np_rules_native::game::artifacts::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, PublicZoneSelection};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Map<String, Value>,
    set: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("mixed_zone_exile requires its exact untargeted resolving clause");
    let include_artifacts_creatures_and_lands =
        match set.get("mixed_zone_exile").and_then(Value::as_str) {
            Some("hands_and_graveyards") => false,
            Some("artifacts_creatures_lands_hands_and_graveyards") => true,
            _ => return Err(invalid()),
        };
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || effect.len() != 3
        || effect.get("source").and_then(Value::as_str) != Some("$source")
        || effect.get("op").and_then(Value::as_str) != Some("move_public_zone_set")
        || set.len() != 2
        || set.get("schema_version").and_then(Value::as_u64) != Some(1)
    {
        return Err(invalid());
    }
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let index = if include_artifacts_creatures_and_lands {
        if ability.effects.len() != 1 {
            return Err(invalid());
        }
        0
    } else {
        let [first, _, life] = ability.effects.as_slice() else {
            return Err(invalid());
        };
        if first.get("op").and_then(Value::as_str) != Some("move_public_zone_set")
            || first.pointer("/set/origin").and_then(Value::as_str) != Some("battlefield")
            || first.pointer("/set/destination").and_then(Value::as_str) != Some("exile")
            || *life
                != serde_json::json!({"op":"set_life_total","schema_version":1,
                "scope":"all_active_players","value":{"kind":"fixed","schema_version":1,"total":1}})
        {
            return Err(invalid());
        }
        1
    };
    if ctx.current_instruction_index != Some(index)
        || ability.effects[index].as_object() != Some(effect)
        || ability.target_schema.is_some()
        || !ability.has_capability("zone.move.fixed_public_set")
        || !ability.has_capability("zone.exile.fixed_mixed_sets")
    {
        return Err(invalid());
    }
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::ExileAllHandsAndGraveyards {
            include_artifacts_creatures_and_lands,
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn mixed_exile_lowering_rejects_the_wrong_zone_scope_and_authored_order() {
        let effect = serde_json::json!({
            "op":"move_public_zone_set","source":"$source","set":{
                "mixed_zone_exile":"artifacts_creatures_lands_hands_and_graveyards","schema_version":1,
            },
        });
        let ability = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            effects: vec![effect.clone()],
            capability_dependencies: vec![
                "zone.move.fixed_public_set".into(),
                "zone.exile.fixed_mixed_sets".into(),
            ],
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let resolver = |ability: &AbilityIR, index| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx.current_instruction_index = Some(index);
            lower(
                &ctx,
                effect.as_object().unwrap(),
                effect["set"].as_object().unwrap(),
                &[],
            )
        };
        assert_eq!(
            resolver(&ability, 0).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::ExileAllHandsAndGraveyards {
                    include_artifacts_creatures_and_lands: true,
                },
            }
        );
        assert!(resolver(&ability, 1).is_err());
        let mut changed = ability.clone();
        changed.effects[0]["set"]["mixed_zone_exile"] = serde_json::json!("hands_and_graveyards");
        assert!(resolver(&changed, 0).is_err());
    }
}
