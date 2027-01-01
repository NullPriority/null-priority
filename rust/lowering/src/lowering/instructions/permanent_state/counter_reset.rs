//! Verified counter threshold and untap sequence from a life-gain trigger.

use super::super::helpers::{has_all_caps, require_ability};
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::{
    CounterKind, Operation, TargetRequirement, TokenDefinition,
};
use serde_json::{Map, Value, json};

pub(crate) fn lower_clear_named_counters_then_untap_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let [place, reset] = ability.effects.as_slice() else {
        return Err(err(
            "counter reset requires its exact preceding event counter result",
        ));
    };
    let life_scope = json!({"field":"player","op":"eq","value":"$source.controller"});
    if ctx.schema_version != 6
        || ability.event != "life.gained"
        || ability.active_zone != "battlefield"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || ability.event_condition.as_ref() != Some(&life_scope)
        || ctx.current_instruction_index != Some(1)
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || !has_all_caps(
            ctx,
            &[
                "counter.placement.quantity_replacement",
                "counter.resolution.fixed_life_gain_named_reset",
                "counter.removal.all_named_source_effect",
                "permanent.untap.effect",
                "trigger.event.normalized_life_gain",
            ],
        )
        || *place
            != json!({"op":"place_counters","card":"$source.zone_object","counter":"ribbon","source":"$source",
            "amount":{"kind":"scalar_effect_amount","schema_version":1,"origin":"committed_event_amount",
                "coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null}})
        || reset.as_object() != Some(map)
        || *reset
            != json!({"op":"clear_named_counters_then_untap_source","schema_version":1,
            "source":"$source.zone_object","player":"$controller","minimum":3,"counter":"ribbon",
            "observed":{"kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":2,
                "counter_name":"ribbon","coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null}})
    {
        return Err(err(
            "counter reset does not match its proved life-gain source and counter sequence",
        ));
    }
    Ok(Operation::ClearSourceCountersThenUntap {
        counter: CounterKind::Ribbon,
        minimum: 3,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    #[test]
    fn life_gain_counter_reset_is_a_single_ordered_result() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "life.gained".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(json!({"field":"player","op":"eq","value":"$source.controller"})),
            capability_dependencies: [
                "counter.placement.quantity_replacement",
                "counter.resolution.fixed_life_gain_named_reset",
                "counter.removal.all_named_source_effect",
                "permanent.untap.effect",
                "trigger.event.normalized_life_gain",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            effects: vec![
                json!({"op":"place_counters","card":"$source.zone_object","counter":"ribbon","source":"$source",
                    "amount":{"kind":"scalar_effect_amount","schema_version":1,"origin":"committed_event_amount",
                        "coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null}}),
                json!({"op":"clear_named_counters_then_untap_source","schema_version":1,
                    "source":"$source.zone_object","player":"$controller","minimum":3,"counter":"ribbon",
                    "observed":{"kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":2,
                    "counter_name":"ribbon","coefficient":1,"binding_id":null,"history_fact":null,"characteristic":null}}),
            ],
            ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_clear_named_counters_then_untap_source(
                &ctx.for_instruction(1),
                ability.effects[1].as_object().unwrap(),
                &[],
                &mut vec![],
            )
        };
        assert_eq!(
            lower(&ability).unwrap(),
            Operation::ClearSourceCountersThenUntap {
                counter: CounterKind::Ribbon,
                minimum: 3
            }
        );
        ability.effects[0]["counter"] = json!("time");
        assert!(lower(&ability).is_err());
    }
}
