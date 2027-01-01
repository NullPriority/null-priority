//! One authenticated resolution cohort receives damage followed by tapping.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::recipient::{DamageBatch, DamageBatchFollowup};
use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, Keyword, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TokenDefinition,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let expected = json!({"op":"etb_damage_and_tap_matching_permanents","etb_damage_and_tap_matching_version":1,
        "etb_damage_and_tap_matching":{"amount":1,"controller":"$controller","excluded_keywords":[],
            "permanent_type":"creature","required_keywords":["flying"],"scope":"opponents_control","tap_matched":true}});
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || expected.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.enter.self"
                && ability.active_zone == "battlefield"
                && ability.effects.as_slice() == [expected]
                && ability.event_condition.as_ref()
                    == Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
                && ability.has_coverage("etb-damage-and-tap-matching")
        })
    {
        return Err(err(
            "entry damage and tap require the exact self-entry flying creature cohort",
        ));
    }
    Ok(Operation::DamageBatchWithFollowup {
        batch: DamageBatch {
            amount: AmountExpr::Fixed(1),
            recipients: vec![RecipientRef::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..Default::default()
                },
            }],
        },
        followup: DamageBatchFollowup::TapOriginalRecipients,
    })
}
