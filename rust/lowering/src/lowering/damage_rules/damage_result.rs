//! Controller-bound damage life-floor replacement.
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::LifeReplacementRule;
use serde_json::json;

pub(super) fn lower_controller_life_floor(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let expected = json!({
        "handler_id":"replacement.damage.result.controller_life_floor.v2",
        "schema_version":2,"event":"damage.results",
        "condition":{"affected_player_relation":"source_controller","requires_controlled_creature":false},
        "modification":{"minimum_life":1}
    });
    if ctx.schema_version < 6
        || !super::has_static_battlefield_shell(ability, "damage.results")
        || !ability.modes.is_empty()
        || !ability.has_capability("damage.result.replacement_order")
        || ability.handlers.as_slice() != [expected]
    {
        return Err(err(
            "damage life floor requires its exact controller-bound battlefield replacement",
        ));
    }
    Ok(AbilityKind::LifeReplacement {
        rule: LifeReplacementRule::ControllerDamageLifeFloor,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn controller_damage_life_floor_rejects_other_result_shapes() {
        let mut ability = AbilityIR {
            event: "damage.results".into(),
            active_zone: "battlefield".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: vec!["damage.result.replacement_order".into()],
            handlers: vec![json!({
                "handler_id":"replacement.damage.result.controller_life_floor.v2",
                "schema_version":2,"event":"damage.results",
                "condition":{"affected_player_relation":"source_controller","requires_controlled_creature":false},
                "modification":{"minimum_life":1}
            })],
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        assert_eq!(
            lower_controller_life_floor(&ctx, &ability).unwrap(),
            AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::ControllerDamageLifeFloor
            }
        );
        ability.handlers[0]["modification"]["minimum_life"] = json!(2);
        assert!(lower_controller_life_floor(&ctx, &ability).is_err());
        ability.handlers[0]["modification"]["minimum_life"] = json!(1);
        ability.handlers[0]["condition"]["affected_player_relation"] = json!("any");
        assert!(lower_controller_life_floor(&ctx, &ability).is_err());
    }
}
