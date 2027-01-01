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

#[cfg(test)]
mod tests {
    use super::*;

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

    let price = crate::lowering::costs::lower_spell_cost(ctx, ability)?
        .ok_or_else(|| err("announced move lacks its declared price"))?;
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
