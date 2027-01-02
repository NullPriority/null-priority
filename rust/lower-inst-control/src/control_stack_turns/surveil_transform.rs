//! A resolution-time graveyard threshold after the controller's committed surveil.
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::*;
use np_card_program::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
};

pub(super) fn lower_surveil_transform(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || err("surveil transform requires its exact controller upkeep and prior surveil");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let surveil = serde_json::json!({"op":"surveil","count":1,"player":"$controller"});
    let transform = serde_json::json!({
        "op":"transform","card":"$source.zone_object","expected_transform_count":"$source.transform_count"
    });
    let effect = serde_json::json!({
        "op":"offer_optional_effect","player":"$controller","schema_version":4,
        "surveil_graveyard_threshold_optional_transform_version":1,
        "effects":[transform],
    });
    if ctx.schema_version < 6
        || ctx.current_instruction_index != Some(1)
        || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some()
        || !targets.is_empty()
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || ![
            "effect.choice.optional_fixed",
            "library.surveil.fixed_controller",
            "permanent.transform.face_change",
            "resolution.effect.surveil_graveyard_threshold_optional_transform",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|cap| ctx.has_capability(cap))
        || ability.event_condition.as_ref()
            != Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]}))
        || effect.as_object() != Some(map)
        || ability.effects.as_slice() != [surveil, effect]
    {
        return Err(fail());
    }
    Ok(Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 7,
        }),
        then_body: vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Transform { target: None }],
            },
        }],
        else_body: vec![],
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    #[test]
    fn upkeep_surveil_transforms_only_after_graveyard_threshold_and_approval() {
        let wire = json!({
            "op":"offer_optional_effect","player":"$controller","schema_version":4,
            "surveil_graveyard_threshold_optional_transform_version":1,
            "effects":[{"op":"transform","card":"$source.zone_object",
                "expected_transform_count":"$source.transform_count"}]
        });
        let mut ability = AbilityIR {
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]})),
            effects: vec![
                json!({"op":"surveil","count":1,"player":"$controller"}),
                wire.clone(),
            ],
            capability_dependencies: [
                "effect.choice.optional_fixed",
                "library.surveil.fixed_controller",
                "permanent.transform.face_change",
                "resolution.effect.surveil_graveyard_threshold_optional_transform",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut context = LoweringContext::new(&record, &program, 6).for_instruction(1);
            context.current_ability = Some(ability);
            lower_surveil_transform(&context, wire.as_object().unwrap(), &[])
        };
        let op = lower(&ability).unwrap();
        assert!(op.validate().is_ok());
        assert!(matches!(&op, Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtLeast { minimum: 7, .. }),
            then_body, else_body,
        } if else_body.is_empty() && matches!(then_body.as_slice(), [Operation::OptionalControlled {
            optional,
        }] if optional.actor == RecipientRef::Controller
            && optional.body.as_slice() == [Operation::Transform { target: None }])));
        ability.effects[0]["op"] = json!("scry");
        assert!(lower(&ability).is_err());
    }
}
