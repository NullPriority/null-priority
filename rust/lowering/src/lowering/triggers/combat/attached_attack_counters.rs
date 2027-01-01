//! Counter placement followed by sacrifice of the Aura if the original attacker meets the threshold.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::instruction::EventCounterBinding;
use _np_rules_native::game::artifacts::{
    CounterKind, Operation, TargetRequirement, TokenDefinition,
};
use serde_json::{Map, Value, json};

pub(crate) fn matches_attack(version: u16, ability: &AbilityIR) -> bool {
    version >= 6
        && ability.event == "creature.attacks"
        && ability.active_zone == "battlefield"
        && ability.event_condition.as_ref()
            == Some(&json!({
                "field":"source_attachment_target_ref","op":"eq","value":"$context.card"
            }))
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.handlers.is_empty()
        && ability.modes.is_empty()
        && ability.has_coverage("fixed-event-counter-threshold-sacrifice")
        && [
            "attachment.reference.current_or_lki",
            "counter.producer.fixed_effect",
            "counter.producer.fixed_event_object",
            "counter.producer.fixed_event_trigger",
            "resolution.effect.event_counter_threshold_sacrifice",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
        && ability.effects.as_slice()
            == [
                json!({"amount":1,"card":"$event.counter_object","counter":"+1/+1","op":"place_counters","source":"$source"}),
                json!({"counter":"+1/+1","minimum":3,"observed":"$event.counter_threshold_count",
                "op":"sacrifice_source_if_event_counter_threshold","player":"$controller",
                "schema_version":1,"source":"$source.zone_object"}),
            ]
}

pub(crate) fn lower_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    if !ctx.has_capability("resolution.effect.event_counter_threshold_sacrifice") {
        return Ok(None);
    }
    check_position(ctx, map, targets, 0)?;
    Ok(Some(Operation::AddEventObjectCounters {
        binding: EventCounterBinding::CounterObject,
        kind: CounterKind::PlusOnePlusOne,
        count: 1,
    }))
}

pub(crate) fn lower_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    check_position(ctx, map, targets, 1)?;
    Ok(Operation::SacrificeSourceAtAttackerCounterThreshold { minimum: 3 })
}

fn check_position(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    index: usize,
) -> LoweringResult<()> {
    let aura = ctx
        .face
        .map_or(ctx.record.type_line.as_str(), |face| {
            face.type_line.as_str()
        })
        .split_whitespace()
        .any(|word| word == "Aura");
    if !aura
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(index)
        || !ctx.current_ability.is_some_and(|ability| {
            matches_attack(ctx.schema_version, ability)
                && ability.effects[index].as_object() == Some(map)
        })
    {
        return Err(err(
            "attached attack counters require their original Aura and exact ordered threshold result",
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn attached_attack_counter_threshold_never_drops_the_original_attacker_or_amount() {
        let mut ability = AbilityIR {
            event: "creature.attacks".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(
                json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"}),
            ),
            coverage: vec!["fixed-event-counter-threshold-sacrifice".into()],
            capability_dependencies: [
                "attachment.reference.current_or_lki",
                "counter.producer.fixed_effect",
                "counter.producer.fixed_event_object",
                "counter.producer.fixed_event_trigger",
                "resolution.effect.event_counter_threshold_sacrifice",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            effects: vec![
                json!({"amount":1,"card":"$event.counter_object","counter":"+1/+1","op":"place_counters","source":"$source"}),
                json!({"counter":"+1/+1","minimum":3,"observed":"$event.counter_threshold_count",
                    "op":"sacrifice_source_if_event_counter_threshold","player":"$controller",
                    "schema_version":1,"source":"$source.zone_object"}),
            ],
            ..AbilityIR::default()
        };
        assert!(matches_attack(6, &ability));
        let mut wrong = ability.clone();
        wrong.effects[0]["card"] = json!("$source.zone_object");
        assert!(!matches_attack(6, &wrong));
        ability.effects[1]["minimum"] = json!(4);
        assert!(!matches_attack(6, &ability));
    }
}
