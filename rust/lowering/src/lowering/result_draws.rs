//! Draw envelopes whose recipients and quantities are bound by public results.

use super::context::{LoweringContext, LoweringResult, err};
use super::input::AbilityIR;
use _np_rules_native::game::artifacts::action_targets::TargetGroup;
use _np_rules_native::game::artifacts::entry::BasicLandType;
use _np_rules_native::game::artifacts::instruction::DrawResultSource;
use _np_rules_native::game::artifacts::{AbilityKind, Operation, TargetRequirement};
use serde_json::{Value, json};

// Combat impulse and joint draw share a marker key. Leave the impulse
// envelope to lower_fixed_impulse_access, which validates its exact price,
// controller, count and capabilities. Unknown result tags still fail closed.
fn claims_combat_draw(node: &Value) -> bool {
    let Some(tag) = node.get("combat_player_hit_result") else {
        return false;
    };
    !(node.get("op").and_then(Value::as_str) == Some("fixed_impulse_access")
        && tag.as_str() == Some("trigger.result.self_combat_hit_controller_cast"))
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    kind: &AbilityKind,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Option<Operation>> {
    let spell_marker = ability
        .effects
        .iter()
        .any(|node| node.get("op") == Some(&json!("reveal_hand_draw_per_match")));
    let combat_marker = ability
        .effects
        .iter()
        .any(claims_combat_draw);
    let upkeep_marker = ability
        .effects
        .iter()
        .any(|node| node.get("upkeep_source_counter_draw").is_some());
    if !(spell_marker || combat_marker || upkeep_marker) {
        return Ok(None);
    }
    let exact_caps = |required: &[&str]| required.iter().all(|cap| ability.has_capability(cap));
    if ctx.schema_version != 6
        || !groups.is_empty()
        || !ability.modes.is_empty()
        || ability
            .cost_schema
            .as_ref()
            .is_some_and(|value| !value.is_null())
    {
        return Err(err(
            "bound draw result requires its schema-v6 unpriced body",
        ));
    }
    let result = match (spell_marker, combat_marker, upkeep_marker) {
        (true, false, false) => {
            let [effect] = ability.effects.as_slice() else {
                return Err(err(
                    "hand reveal draw requires one complete spell instruction",
                ));
            };
            let spec = effect
                .get("reveal_hand_draw_per_match")
                .ok_or_else(|| err("hand reveal draw lacks its exact predicate"))?;
            let land = match spec.get("land_subtype").and_then(Value::as_str) {
                Some("Forest") => BasicLandType::Forest,
                Some("Mountain") => BasicLandType::Mountain,
                _ => return Err(err("unsupported hand reveal land subtype")),
            };
            let (subtype, color) = match land {
                BasicLandType::Forest => ("Forest", "G"),
                BasicLandType::Mountain => ("Mountain", "R"),
                _ => unreachable!(),
            };
            let expected = json!({
                "op":"reveal_hand_draw_per_match","reveal_hand_draw_per_match_version":1,
                "target":"$target.0","reveal_hand_draw_per_match":{
                    "color":color,"controller":"$controller","land_subtype":subtype,"target":"$target.0"
                }
            });
            if *effect != expected
                || !matches!(kind, AbilityKind::Spell)
                || targets != [TargetRequirement::OpponentPlayer]
                || !exact_caps(&[
                    "choice.target_hand.fixed_inspection_move",
                    "target.revalidate_resolution",
                    "zone.draw.library_to_hand",
                ])
            {
                return Err(err(
                    "hand reveal draw needs its exact opponent, subtype and color",
                ));
            }
            DrawResultSource::RevealedOpponentHand { land }
        }
        (false, true, false) => {
            let draw = |player| {
                json!({
                    "combat_player_hit_result":"trigger.result.self_combat_hit_joint_draw",
                    "count":"$context.amount","op":"draw","player":player,"private":true
                })
            };
            let cond = json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
            ]});
            if ability.event != "damage.dealt.self"
                || ability.active_zone != "battlefield"
                || !matches!(kind, AbilityKind::Triggered { .. })
                || !targets.is_empty()
                || ability.effects != [draw("$controller"), draw("$context.target")]
                || ability.event_condition.as_ref() != Some(&cond)
                || !exact_caps(&[
                    "trigger.result.self_combat_hit_joint_draw",
                    "trigger.event.normalized_damage",
                    "zone.draw.library_to_hand",
                ])
            {
                return Err(err(
                    "combat draw needs both exact recipients and the same positive player hit",
                ));
            }
            DrawResultSource::CombatHitPlayers
        }
        (false, false, true) => {
            let expected = json!({
                "count":{"binding_id":null,"characteristic":null,"coefficient":1,"counter_name":"+1/+1",
                    "history_fact":null,"kind":"scalar_effect_amount","origin":"source_characteristic","schema_version":2},
                "op":"draw","player":"$context.player","private":true,"upkeep_source_counter_draw":1
            });
            let condition = json!({"all":[{"field":"step","op":"eq","value":"upkeep"}]});
            if ability.event != "step.begin"
                || ability.active_zone != "battlefield"
                || !matches!(kind, AbilityKind::Triggered { .. })
                || !targets.is_empty()
                || ability.effects != [expected]
                || ability.event_condition.as_ref() != Some(&condition)
                || !exact_caps(&[
                    "quantity_expression.scalar_effect_amount",
                    "resolution.scheduled_player.upkeep_source_counter_draw",
                    "trigger.event.scheduled_player_result",
                    "zone.draw.library_to_hand",
                ])
            {
                return Err(err(
                    "upkeep counter draw needs the exact upkeep participant and source counter",
                ));
            }
            DrawResultSource::UpkeepSourceCounters
        }
        _ => return Err(err("mixed bound draw results are unsupported")),
    };
    Ok(Some(Operation::DrawFromResult { result }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn combat_hit_routing_reserves_only_the_declared_impulse_pair() {
        let mut node = json!({
            "op": "fixed_impulse_access",
            "combat_player_hit_result": "trigger.result.self_combat_hit_controller_cast"
        });
        assert!(!claims_combat_draw(&node));
        node["op"] = json!("draw");
        assert!(claims_combat_draw(&node));
        node["combat_player_hit_result"] = json!("trigger.result.self_combat_hit_joint_draw");
        assert!(claims_combat_draw(&node));
        node["op"] = json!("fixed_impulse_access");
        assert!(claims_combat_draw(&node));
        node["combat_player_hit_result"] = Value::Null;
        assert!(claims_combat_draw(&node));
    }
}
