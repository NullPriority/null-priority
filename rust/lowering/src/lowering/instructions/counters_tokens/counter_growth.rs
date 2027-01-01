use _np_rules_native::game::artifacts::{Operation, TargetRequirement};
use serde_json::{Map, Value, json};

use crate::lowering::{
    cast_permissions::{char_slice, source_span, verified_front_text},
    context::{LoweringContext, LoweringError, LoweringResult, is_spell_source},
};
use crate::lowering::TokenDefinition;

const CAPABILITY: &str = "spell.study_the_classics.counter_double_gain_life";
const PRINTED: &str = concat!(
    "Put a +1/+1 counter on target creature, then double the number of +1/+1 counters on it. ",
    "You gain life equal to the number of +1/+1 counters on that creature.",
);

fn carrier() -> Value {
    json!({"op":"p2_b5_41_study_the_classics", "p2_b5_41_version":1, "player":"$controller"})
}

/// Import the one creature target from the complete pinned clause because this
/// upstream carrier combines all three instructions and omits target metadata.
pub(crate) fn has_printed_target(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else { return false };
    if ctx.schema_version != 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ability.ability_id != "spell:front" || ability.destination.as_deref() != Some("graveyard")
        || ability.capability_dependencies != [CAPABILITY]
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || !ability.handlers.is_empty() || !ability.modes.is_empty() || ability.cost_schema.is_some()
        || ability.target_schema.is_some() || ability.event_condition.is_some()
        || ability.effects != [carrier()]
    {
        return false;
    }
    let label = "Targeted counter growth";
    let Ok(text) = verified_front_text(ctx, ability, label) else { return false };
    let Some((start, end, line)) = source_span(ability) else { return false };
    char_slice(text, start, end) == Some(PRINTED)
        && line == 1 && text == PRINTED
}

pub(crate) fn closes_double(
    record: &crate::lowering::input::CardRecord,
    program: &crate::lowering::input::CardProgram,
    source: &crate::lowering::input::AbilityIR,
    ability: &_np_rules_native::game::artifacts::AbilityDefinition,
) -> bool {
    let ctx = LoweringContext::new(record, program, 6);
    ctx.for_ability(source).is_ok_and(|ctx| has_printed_target(&ctx))
        && ability.kind == _np_rules_native::game::artifacts::AbilityKind::Spell
        && ability.targets == [TargetRequirement::Creature]
        && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && ability.instructions == [Operation::AddDoublePlusCountersAndGainLife { target: 0 }]
}

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !has_printed_target(ctx)
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !matches!(targets, [TargetRequirement::Creature])
        || carrier().as_object() != Some(map)
    {
        return Err(LoweringError::native("counter growth requires its exact printed one-creature spell"));
    }
    Ok(Operation::AddDoublePlusCountersAndGainLife { target: 0 })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    #[test]
    fn printed_counter_growth_imports_only_its_missing_one_creature_target() {
        let pin = "907c711585b60eccf672a70af853c1dd598dc21ec372e9ce608694998ab08475";
        let mut record = CardRecord {
            oracle_id: "bfff503e-3d16-436c-afe5-ec6a03794725".into(),
            layout: "normal".into(),
            oracle_text: PRINTED.into(),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            oracle_source_hash: pin.into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text_hash: Some(pin.into()),
                ..Default::default()
            }],
            abilities: vec![AbilityIR {
                ability_id: "spell:front".into(),
                face_id: Some("front".into()),
                event: "resolve".into(),
                active_zone: "stack".into(),
                destination: Some("graveyard".into()),
                trust_level: "trusted".into(),
                capability_dependencies: vec![CAPABILITY.into()],
                effects: vec![carrier()],
                provenance: json!({"source_span":{"line":1,"start":0,"end":157}}),
                ..Default::default()
            }],
            ..Default::default()
        };
        let check = |record: &CardRecord, program: &CardProgram, targets: &[TargetRequirement]| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(record, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            lower(&ctx, ability.effects[0].as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(check(&record, &program, &[TargetRequirement::Creature]).unwrap(),
            Operation::AddDoublePlusCountersAndGainLife { target: 0 });
        assert!(check(&record, &program, &[TargetRequirement::OpponentPlayer]).is_err());
        let mut compiled: _np_rules_native::game::artifacts::AbilityDefinition = serde_json::from_value(json!({
            "id":"fixture:spell:front","kind":{"kind":"spell"},
            "targets":["creature"],"instructions":[{"op":"add_double_plus_counters_and_gain_life","target":0}]
        })).unwrap();
        assert!(closes_double(&record,&program,&program.abilities[0],&compiled));
        compiled.instructions = vec![Operation::GainLife { amount: 1 }];
        assert!(!closes_double(&record,&program,&program.abilities[0],&compiled));
        program.abilities[0].effects[0]["player"] = json!("$opponent");
        assert!(check(&record, &program, &[TargetRequirement::Creature]).is_err());
        program.abilities[0].effects[0] = carrier();
        record.oracle_text.push(' ');
        assert!(check(&record, &program, &[TargetRequirement::Creature]).is_err());
    }
}
