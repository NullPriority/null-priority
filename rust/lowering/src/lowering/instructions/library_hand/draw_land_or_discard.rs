use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::instruction::PublicObjectChoice;
use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone,
    ObjectPredicate, Operation, RecipientRef, TargetRequirement, TokenDefinition};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

pub(crate) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>,
    targets: &[TargetRequirement], _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let node = |op| json!({"op":op,"p2_b6_53_version":1,"player":"$controller"});
    let expected = [node("p2_b6_53_tragic_lesson_draw"),node("p2_b6_53_tragic_lesson_choose")];
    let invalid = || err("Draw then land return or discard needs the exact ordered spell body");
    let (ability,index) = ctx.current_ability.zip(ctx.current_instruction_index).ok_or_else(invalid)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !targets.is_empty() || !ability.modes.is_empty() || ability.event != "resolve"
        || ability.active_zone != "stack" || ability.effects.as_slice() != expected
        || !ctx.has_capability("spell.tragic_lesson.draw_two_bounce_land_or_discard")
        || expected.get(index).and_then(Value::as_object) != Some(map)
    {
        return Err(invalid());
    }
    Ok(if index == 0 { Operation::Draw { amount:2 } }
        else { Operation::ChooseOption { player:RecipientRef::Controller,target:None,options:vec![
            vec![Operation::ChooseCardsApnap { selection:ApnapSelection {
                players:RecipientRef::Controller,zone:ApnapZone::Hand,
                predicate:ObjectPredicate { zones:vec![Zone::Hand],..Default::default() },
                action:ApnapAction::Discard,hidden:true,count:1,count_expr:None,minimum:None,alternative_discard:None,
            }}],
            vec![Operation::ChoosePublicObject {choice:PublicObjectChoice::ControlledLandToHand}],
        ]}})
}
