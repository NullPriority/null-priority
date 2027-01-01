//! Same-face spell clauses that move the exact, already-announced public group.

use _np_rules_native::game::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use _np_rules_native::game::artifacts::instruction::{AnnouncedTargetMove, Operation};
use serde_json::{Value, json};

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use crate::lowering::input::AbilityIR;

const MOVE_OPS: &[&str] = &[
    "return_permanent_targets_to_owner_hand",
    "exile_permanent_targets",
    "exile_public_graveyard_targets",
    "reanimate_targets",
];

pub(crate) fn has_announced_target_move(ability: &AbilityIR) -> bool {
    ability.event == "resolve"
        && ability.active_zone == "stack"
        && matches!(ability.effects.as_slice(), [node]
        if node.get("op").and_then(Value::as_str).is_some_and(|op| MOVE_OPS.contains(&op))
            && node.get("followup").is_none()
            && node.get("announced_target_count").and_then(Value::as_bool) == Some(true))
        && ability
            .target_schema
            .as_ref()
            .and_then(|schema| schema.pointer("/count_parameter/parameter"))
            .and_then(Value::as_str)
            .is_some_and(|p| matches!(p, "x" | "any_number"))
}

fn unpriced_public_move(
    ability: &AbilityIR,
    group: &TargetGroup,
    node: &Value,
) -> LoweringResult<Operation> {
    let invalid = || err("unpriced move requires its exact owned or counter-marked battlefield group");
    if ability.cost_schema.is_some() || !ability.has_capability("target.cardinality.any_number") {
        return Err(invalid());
    }
    let op = node.get("op").and_then(Value::as_str).ok_or_else(invalid)?;
    let movement = match op {
        "return_permanent_targets_to_owner_hand" if ability.has_capability("permanent.return.owner_hand") =>
            AnnouncedTargetMove::BattlefieldToOwnerHand,
        "exile_permanent_targets" if ability.has_capability("permanent.exile.effect")
            && ability.has_capability("state_query.permanent.public_state_predicate") =>
            AnnouncedTargetMove::BattlefieldToExile,
        _ => return Err(invalid()),
    };
    if !group.accepts_unpriced_public_move(movement)
        || *node != json!({
            "op":op, "cards":"$targets", "announced_target_count":true,
            "maximum_targets":{"kind":"selected_target_count","schema_version":1}
        })
    {
        return Err(invalid());
    }
    Ok(Operation::MoveAnnouncedTargets { movement })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unpriced_moves_keep_ownership_separate_from_control_and_reject_weaker_filters() {
        use crate::lowering::input::{CardRecord, CardProgram};
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![crate::lowering::input::FaceIR {
                face_id: "front".into(), type_line: "Sorcery".into(),
                mana_cost: Some("{1}{W}".into()), ..Default::default()
            }], ..Default::default()
        };
        for (op, extra, movement) in [
            ("return_permanent_targets_to_owner_hand", json!({"owner_relation":"you"}),
                AnnouncedTargetMove::BattlefieldToOwnerHand),
            ("exile_permanent_targets", json!({"types_any":["creature"],"state_predicate":{
                "counter_name":"-1/-1","minimum_counter_count":1,
                "entered_this_turn":false,"tapped":null
            }}), AnnouncedTargetMove::BattlefieldToExile),
        ] {
            let mut schema = json!({"categories":["permanent"],"zones":["battlefield"],
                "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}});
            schema.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
            let node = json!({"op":op,"cards":"$targets","announced_target_count":true,
                "maximum_targets":{"kind":"selected_target_count","schema_version":1}});
            let ability = AbilityIR {
                event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
                effects:vec![node.clone()],target_schema:Some(schema.clone()),
                capability_dependencies:["target.cardinality.any_number","permanent.exile.effect",
                    "permanent.return.owner_hand","resolution.effect.fixed_homogeneous_target_set",
                    "state_query.permanent.public_state_predicate","target.revalidate_resolution"]
                    .map(str::to_string).to_vec(),..Default::default()
            };
            let base = LoweringContext::new(&record, &program, 6);
            assert!(lower(&base, &node, &[], &[]).is_err());
            let ctx = base.for_ability(&ability).unwrap().for_instruction(0);
            let groups=crate::lowering::targets::lower_target_groups(&ctx,&schema).unwrap();
            assert_eq!(lower(&ctx,&node,&[],&groups).unwrap(),Operation::MoveAnnouncedTargets { movement });
            let mut other = groups[0].clone();
            other.requirement=TargetRequirement::Creature;
            assert!(unpriced_public_move(&ability,&other,&node).is_err());
            let mut wrong=node.clone();
            wrong["maximum_targets"]["coefficient"]=json!(2);
            assert!(unpriced_public_move(&ability,&groups[0],&wrong).is_err());
            let mut no_cap = ability.clone();
            no_cap.capability_dependencies.retain(|c|c!="target.cardinality.any_number");
            assert!(unpriced_public_move(&no_cap,&groups[0],&node).is_err());
        }
    }

    #[test]
    fn announced_move_dispatch_retains_the_spell_and_loyalty_boundaries() {
        let mut ability = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            target_schema: Some(json!({
                "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                "distinct_controllers":true,"retain_controller":true,
                "controller_relation":"opponent","types_any":["artifact","creature"],
                "categories":["permanent"],"zones":["battlefield"]
            })),
            effects: vec![json!({
                "op":"return_permanent_targets_to_owner_hand","cards":"$targets",
                "announced_target_count":true,
                "maximum_targets":{"kind":"selected_target_count","schema_version":1}
            })],
            ..Default::default()
        };
        assert!(has_announced_target_move(&ability));
        ability.event = "activate".into();
        ability.active_zone = "battlefield".into();
        ability.cost_schema = Some(json!({"loyalty_delta":-2}));
        assert!(!has_announced_target_move(&ability));
    }
}

pub(crate) fn is_modal_twice_x_graveyard_exile(node: &Value) -> bool {
    *node == json!({"op":"exile_public_graveyard_targets","cards":"$targets",
        "announced_target_count":true,
        "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2}})
}

pub(crate) fn lower_modal_twice_x_graveyard_exile(
    ctx: &LoweringContext<'_>, node: &Value, flat: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let bad = || err("modal graveyard exile needs its exact twice-X group and price");
    let (Some(ability), Some(mode)) = (ctx.current_ability, ctx.current_mode) else { return Err(bad()); };
    let [group] = groups else { return Err(bad()); };
    let schema = ability.target_schema.as_ref().ok_or_else(bad)?;
    let modes = crate::lowering::targets::lower_mode_schema(ctx, schema)?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !flat.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !ability.effects.is_empty() || !is_modal_twice_x_graveyard_exile(node)
        || modes.mode_count != 1 || modes.min_modes != 1 || modes.max_modes != 1 || modes.allow_repeat_modes
        || !["card.exile.public_graveyard", "target.cardinality.mana_announced_x",
            "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || group.count != (TargetCount::AnnouncedX { minimum: 0, coefficient: 2, up_to: true })
        || !matches!(&group.requirement, TargetRequirement::AnyGraveyard {
            predicate, maximum_mana_value: None
        } if *predicate == (_np_rules_native::game::artifacts::ObjectPredicate {
            zones: vec![_np_rules_native::game::state::Zone::Graveyard],
            ..Default::default()
        }))
        || group != &TargetGroup::new(
            _np_rules_native::game::artifacts::action_targets::TargetGroupId(0), group.requirement.clone(), group.count)
        || !modes.branches.iter().any(|branch| branch.mode_id == u16::from(mode)
            && branch.targets.is_empty() && branch.target_groups == [group.clone()]
            && branch.effects == std::slice::from_ref(node))
        || !crate::lowering::costs::lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.x_units == 1)
    {
        return Err(bad());
    }
    Ok(Operation::MoveAnnouncedTargets { movement: AnnouncedTargetMove::GraveyardToExile })
}

pub(crate) fn is_activated_creature_return(ability: &AbilityIR) -> bool {
    ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("activation.mana_cost.announced_x_fixed_discard")
        && ability.effects == [json!({
            "op":"return_permanent_targets_to_owner_hand","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}
        })]
}

fn lower_activated_creature_return(
    ctx:&LoweringContext<'_>,ability:&AbilityIR,node:&Value,flat:&[TargetRequirement],group:&TargetGroup,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType,ManaColor,ObjectPredicate,action_targets::TargetGroupId};
    use _np_rules_native::game::state::Zone;
    let allowed = |types_all,types_any| TargetRequirement::Object {predicate:ObjectPredicate {
        zones:vec![Zone::Battlefield],types_all,types_any,..Default::default()
    }};
    let count = TargetCount::AnnouncedX {minimum:0,coefficient:1,up_to:false};
    if !flat.is_empty() || !ability.modes.is_empty() || ability.effects.as_slice()!=std::slice::from_ref(node)
        || group != &TargetGroup::new(TargetGroupId(0),group.requirement.clone(),count)
        || ![TargetRequirement::Creature,allowed(vec![],vec![CardType::Creature]),allowed(vec![CardType::Creature],vec![])]
            .contains(&group.requirement)
        || !["target.cardinality.mana_announced_x","target.revalidate_resolution",
            "permanent.return.owner_hand","resolution.effect.fixed_homogeneous_target_set"]
            .iter().all(|cap|ability.has_capability(cap))
        || !crate::lowering::activations::verified_fixed_discard_x(ctx,2,ManaColor::Blue)?
    {
        return Err(err("activated creature return needs its complete X, tap and fixed discard price"));
    }
    Ok(Operation::MoveAnnouncedTargets {movement:AnnouncedTargetMove::BattlefieldToOwnerHand})
}

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    node: &Value,
    flat: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let [group] = groups else {
        return Err(err("announced move requires one public target group"));
    };
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("announced move lacks its resolving spell"))?;
    if is_activated_creature_return(ability) {
        return lower_activated_creature_return(ctx,ability,node,flat,group);
    }
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !flat.is_empty()
        || group.id.0 != 0
        || group.division.is_some()
        || group.division_spec.is_some()
        || ctx.has_instruction_children()
        || ability.effects.as_slice() != std::slice::from_ref(node)
        || ![
            "resolution.effect.fixed_homogeneous_target_set",
            "target.revalidate_resolution",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(err(
            "announced move lacks its exact spell and target authority",
        ));
    }

    let Some(price) = crate::lowering::costs::lower_spell_cost(ctx, ability)? else {
        return unpriced_public_move(ability, group, node);
    };
    let cap = match group.count {
        TargetCount::AnnouncedX {
            minimum: 0,
            coefficient: 1,
            up_to: false,
        } if ability.has_capability("target.cardinality.mana_announced_x")
            && (price.x_units > 0 || price.has_announced_x_discard()) =>
        {
            json!({"kind":"cast_x_effect_amount", "coefficient":1, "schema_version":1})
        }
        TargetCount::AnyNumber { minimum: 0 }
            if ability.has_capability("target.cardinality.any_number")
                && (price.per_target_mana.is_some()
                    || (price.has_fixed_controlled_creature_sacrifice()
                        && group.is_any_number_of_controlled_creatures()
                        && ability.has_capability("casting.additional_cost.fixed_sacrifice")
                        && node["op"] == "return_permanent_targets_to_owner_hand")) =>
        {
            json!({"kind":"selected_target_count", "schema_version":1})
        }
        _ => return Err(err("announced move does not match its priced target count")),
    };
    let op = node
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| err("missing announced move opcode"))?;
    let mut expected = json!({
        "op":op, "cards":"$targets", "announced_target_count":true, "maximum_targets":cap
    });
    let movement = match op {
        "return_permanent_targets_to_owner_hand"
            if group.requirement.is_battlefield_object()
                && ability.has_capability("permanent.return.owner_hand") =>
        {
            AnnouncedTargetMove::BattlefieldToOwnerHand
        }
        "exile_permanent_targets"
            if group.requirement.is_battlefield_object()
                && ability.has_capability("permanent.exile.effect")
                && price.per_target_mana.is_none() =>
        {
            AnnouncedTargetMove::BattlefieldToExile
        }
        "exile_public_graveyard_targets"
            if group.same_owner
                && price.x_units > 0
                && (matches!(group.requirement, TargetRequirement::AnyGraveyard { .. })
                    || group.is_exact_x_single_graveyard())
                && ability.has_capability("card.exile.public_graveyard") =>
        {
            AnnouncedTargetMove::GraveyardToExile
        }
        "reanimate_targets"
            if price.x_units > 0
                && matches!(group.requirement, TargetRequirement::OwnGraveyard { .. })
                && ability.has_capability("zone.reanimate.fixed_target_set") =>
        {
            expected["schema_version"] = json!(2);
            expected["battlefield_controller"] = json!("actor");
            expected["battlefield_tapped"] = json!(false);
            AnnouncedTargetMove::OwnGraveyardToBattlefield
        }
        _ => {
            return Err(err(
                "announced move target group or capability does not match the instruction",
            ));
        }
    };
    if *node != expected {
        return Err(err("announced move contains unrepresented operands"));
    }
    Ok(Operation::MoveAnnouncedTargets { movement })
}
