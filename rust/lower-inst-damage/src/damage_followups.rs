//! Keep damage follow-ups bound to the original committed damage event.

use np_lower_inst_helpers::helpers::*;
use super::{
    AmountExpr, BoundAmountRef, CardType, ControllerRelation, CostSlotId, DamageBatch,
    LoweringContext, LoweringResult, Map, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TokenDefinition, Value, Zone, as_u16, bound_damage_amount, err, exact_keys,
    is_spell_source, lower_amount_with_bindings, str_field,
};

pub fn lower_targeted_damage_with_life_gain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::{
        ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryReduction,
    };

    require_exact_keys(
        map,
        &[
            "op",
            "source",
            "target",
            "amount",
            "dealt_life_gain_version",
        ],
    )?;
    let ab = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.has_instruction_children()
        || ab.effects.len() != 1
        || ab.effects[0].as_object() != Some(map)
        || str_field(map, "op") != Some("damage")
        || str_field(map, "source") != Some("$source")
        || str_field(map, "target") != Some("$target.0")
        || as_u16(&map["dealt_life_gain_version"]) != Some(2)
        || !has_all_caps(
            ctx,
            &[
                "damage.target.dealt_life_gain",
                "life.change.effect",
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
            ],
        )
    {
        return Err(err(
            "dealt-damage life gain needs one checked targeted spell",
        ));
    }
    let mut hit = map.clone();
    hit.remove("dealt_life_gain_version");
    let amount = match targets {
        [TargetRequirement::AnyTarget]
            if ctx.has_capability("quantity_expression.public_query_effect_amount") =>
        {
            let amount =
                lower_amount_with_bindings(&map["amount"], None, None, ctx.schema_version)?;
            if !matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
            if quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
                && quantity.predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land], subtypes_all: vec!["swamp".into()], ..Default::default()
                })
            {
                return Err(err(
                    "dealt life gain needs a live controlled Swamp count for any target",
                ));
            }
            amount
        }
        [TargetRequirement::PlayerOrPlaneswalker]
            if has_all_caps(
                ctx,
                &[
                    "casting.additional_cost.fixed_sacrifice",
                    "quantity_expression.paid_sacrifice_creature_stat",
                    "target.revalidate_resolution",
                ],
            ) =>
        {
            let Operation::DamageAmount { amount, target: 0 } =
                np_lower_costs::costs::sacrifice::lower_paid_damage_w7(
                    ctx,
                    &hit,
                    targets,
                    derivatives,
                )?
            else {
                return Err(err("unrepresented paid creature damage operand"));
            };
            if !matches!(
                amount,
                AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: CostSlotId(0),
                    characteristic: PaidObjectCharacteristic::Power,
                })
            ) {
                return Err(err("dealt life gain needs the paid creature's power"));
            }
            amount
        }
        _ => return Err(err("unsupported dealt-life-gain target role")),
    };
    Ok(Operation::TargetedDamageWithLifeGain { amount, target: 0 })
}

pub fn validate_targeted_damage_amount(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    targets: &[TargetRequirement],
    slot: u8,
    amount: &AmountExpr,
    hooks: &crate::DamageLifeHooks,
) -> LoweringResult<()> {
    np_lower_queries::quantities::validate_target_player_count(ctx, targets, amount)?;
    let mut binding = amount;
    while let AmountExpr::Adjusted { expr, .. } = binding {
        binding = expr;
    }
    if matches!(binding, AmountExpr::Captured(BoundAmountRef::SourceEntryX))
        && (amount != binding
            || bound_damage_amount(ctx, raw, targets, slot, hooks)?.as_ref() != Some(amount))
    {
        return Err(err(
            "targeted entry damage requires the source's printed X and exact self-entry amount",
        ));
    }
    Ok(())
}

pub fn targeted_turn_prohibition_frame(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
) -> LoweringResult<bool> {
    let ability = require_ability(ctx)?;
    Ok(matches!(
        targets,
        [TargetRequirement::AnyTarget | TargetRequirement::PlayerOrPlaneswalker]
    ) && !ctx.has_instruction_children()
        && matches!(ability.effects.as_slice(), [life, prevent, hit]
            if *life == serde_json::json!({"op":"life","source":"$stack","temporary_life_gain_prohibition":{
                    "affected_player_relation":"any","schema_version":1}})
                && *prevent == serde_json::json!({"op":"damage","source":"$stack",
                    "temporary_damage_prevention_prohibition":1})
                && hit.as_object().is_some_and(|hit| exact_keys(hit, &["op", "source", "target", "amount"])
                    && str_field(hit, "op") == Some("damage") && str_field(hit, "source") == Some("$source")
                    && str_field(hit, "target") == Some("$target.0") && req_positive_u32(hit, "amount").is_ok()))
        && has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "life.gain.prohibition.static",
                "damage.prevention.prohibition.static",
                "target.revalidate_resolution",
            ],
        ))
}

pub fn lower_damage_batch_followup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::recipient::DamageBatchFollowup;

    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || ctx.has_instruction_children()
        || str_field(map, "op") != Some("damage_fixed_set")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "damage.batch.fixed_set",
                "damage.source.stack_current_or_lki",
                "damage.amount.positive",
            ],
        )
    {
        return Err(err(
            "damage result rider requires one exact untargeted batch",
        ));
    }

    let groups = req_array(map, "groups")?;
    let (recipients, followup) = if map.contains_key("dealt_life_gain_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "amount",
                "groups",
                "dealt_life_gain_version",
            ],
        )?;
        if (!is_spell_source(ctx) && !is_event_zone(ctx, "step.begin", "battlefield"))
            || as_u16(&map["dealt_life_gain_version"]) != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "damage.batch.dealt_life_gain",
                    "damage.result.player_life",
                    "life.change.effect",
                ],
            )
            || !matches!(groups.as_slice(), [only] if is_opponents_player_group(only))
        {
            return Err(err("damage life gain requires its one opponent batch"));
        }
        (
            vec![RecipientRef::Opponents],
            DamageBatchFollowup::GainLifeEqualToDealt,
        )
    } else {
        require_exact_keys(
            map,
            &["op", "source", "amount", "groups", "death_exile_scope"],
        )?;
        if !is_spell_source(ctx)
            || str_field(map, "death_exile_scope") != Some("dealt_creature_incarnations")
            || !has_all_caps(
                ctx,
                &[
                    "damage.followup.exile_on_death",
                    "damage.result.multitype_permanent",
                ],
            )
        {
            return Err(err(
                "exile-on-death requires one spell that damages a creature set",
            ));
        }
        let [group] = groups.as_slice() else {
            return Err(err("exile-on-death needs one battlefield creature cohort"));
        };
        (
            vec![lower_battlefield_group(group, false, ctx.schema_version)?],
            DamageBatchFollowup::ExileDealtCreaturesOnDeath,
        )
    };
    let amount = i32::try_from(req_positive_u32(map, "amount")?)
        .map_err(|_| err("damage result batch amount exceeds i32"))?;
    let batch = DamageBatch {
        amount: AmountExpr::Fixed(amount),
        recipients,
    };
    if !batch.admits_followup(followup) {
        return Err(err("damage result rider did not bind its exact cohort"));
    }
    Ok(Operation::DamageBatchWithFollowup { batch, followup })
}
