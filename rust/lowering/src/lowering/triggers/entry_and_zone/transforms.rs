//! Exact destination-face operands for source transform triggers.

use _np_rules_native::game::events::Timing;
use serde_json::{Value, json};

use super::super::common::{all_exact, conjuncts, source_object_clause};
use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::input::{AbilityIR, CardProgram};

/// Day/night forms have no committed transform producer on the native turn boundary.
pub(in crate::lowering::triggers) fn require_named_transform_producer(
    schema_version: u16,
    program: &CardProgram,
    ability: &AbilityIR,
) -> LoweringResult<()> {
    if schema_version < 6 || ability.event != "permanent.transforms" {
        return Ok(());
    }
    let has_named_branch = ability.event_condition.as_ref().is_some_and(|condition| {
        named_source_transform(schema_version, ability, condition).is_some()
            || condition
                .get("event_subscriptions")
                .and_then(Value::as_array)
                .is_some_and(|branches| {
                    branches.iter().any(|branch| {
                        branch.get("event").and_then(Value::as_str) == Some("permanent.transforms")
                            && branch.get("condition").is_some_and(|condition| {
                                named_source_transform(schema_version, ability, condition).is_some()
                            })
                    })
                })
    });
    let day_or_night = program.abilities.iter().any(|face| {
        matches!(
            face.template_id(),
            Some("daybound-static-v1" | "nightbound-static-v1")
        ) && face.has_capability("card_form.day_night")
    });
    if has_named_branch && day_or_night {
        return Err(LoweringError::native(
            "named day/night transformation requires a committed turn-boundary face change before trigger observation",
        ));
    }
    Ok(())
}

pub(in crate::lowering::triggers) fn named_source_transform(
    schema_version: u16,
    ability: &AbilityIR,
    condition: &Value,
) -> Option<Timing> {
    if schema_version < 6 {
        return None;
    }
    let name = ability.resolved_face_id()?;
    all_exact(
        &conjuncts(Some(condition)),
        &[
            source_object_clause(),
            json!({"field":"transformed_name","op":"eq","value":name}),
        ],
    )
    .then(|| Timing::SourceTransformedInto {
        name: name.to_owned(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn named_day_night_trigger_requires_its_actual_turn_boundary_producer() {
        let mut program = CardProgram::default();
        let trigger = AbilityIR {
            event: "permanent.transforms".into(),
            face_id: Some("Day Example".into()),
            event_condition: Some(json!({"event_subscriptions":[
                {"event":"permanent.transforms","condition":{"all":[
                    source_object_clause(),
                    {"field":"transformed_name","op":"eq","value":"Day Example"}
                ]}},
                {"event":"permanent.enter","condition":source_object_clause()}
            ]})),
            ..AbilityIR::default()
        };
        assert!(require_named_transform_producer(6, &program, &trigger).is_ok());
        program.abilities.push(AbilityIR {
            provenance: json!({"template_id":"daybound-static-v1"}),
            capability_dependencies: vec!["card_form.day_night".into()],
            ..AbilityIR::default()
        });
        let error = require_named_transform_producer(6, &program, &trigger).unwrap_err();
        assert!(
            error
                .message
                .contains("committed turn-boundary face change")
        );
    }
}
