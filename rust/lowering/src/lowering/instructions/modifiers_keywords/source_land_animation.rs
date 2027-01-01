//! Decode a source-bound, derived-base temporary land animation.

use super::*;
use _np_rules_native::game::artifacts::instruction::LandAnimationBase;
use serde_json::json;

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let bad = || {
        err("source land animation needs its own paid activation and closed characteristic recipe")
    };
    let ability = ctx.current_ability.ok_or_else(bad)?;
    let face = ctx.face.ok_or_else(bad)?;
    let cost = ability.cost_schema.as_ref().ok_or_else(bad)?;
    if ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || !face
            .type_line
            .split('—')
            .next()
            .is_some_and(|text| text.split_whitespace().any(|word| word == "Land"))
        || !matches!(ability.effects.as_slice(), [bound] if bound.as_object() == Some(map))
        || !has_all_caps(
            ctx,
            &[
                "continuous.resolution.derived_base_power_toughness",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            ],
        )
    {
        return Err(bad());
    }

    let spec = map.get("characteristics").ok_or_else(bad)?;
    let quantity = spec.get("quantity").ok_or_else(bad)?;
    let base = if *quantity
        == json!({"coefficient":1,"kind":"cast_x_effect_amount","schema_version":1})
        && cost.get("announced_x_symbols").and_then(Value::as_u64) == Some(1)
        && cost.get("announced_x_minimum").and_then(Value::as_u64) == Some(1)
        && has_all_caps(
            ctx,
            &[
                "quantity_expression.declared_effect_amount",
                "activation.mana_cost.announced_x",
            ],
        ) {
        LandAnimationBase::PaidX
    } else if quantity.as_str() == Some("greatest_owned_commander_mana_value")
        && cost.get("announced_x_symbols").is_none_or(Value::is_null)
        && ctx.has_capability("continuous.resolution.commander_max_animation")
    {
        LandAnimationBase::GreatestOwnedCommanderManaValue
    } else {
        return Err(bad());
    };

    let settings = spec.get("settings").ok_or_else(bad)?;
    let [color] = settings
        .get("colors")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .ok_or_else(bad)?
    else {
        return Err(bad());
    };
    let color: ManaColor = match color.as_str() {
        Some("W") => ManaColor::White,
        Some("U") => ManaColor::Blue,
        Some("B") => ManaColor::Black,
        Some("R") => ManaColor::Red,
        Some("G") => ManaColor::Green,
        _ => return Err(bad()),
    };
    let [subtype] = settings
        .get("creature_subtypes")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .ok_or_else(bad)?
    else {
        return Err(bad());
    };
    let subtype_text = subtype.as_str().ok_or_else(bad)?;
    let raw_keywords = settings.get("keywords").ok_or_else(bad)?;
    let keywords = lower_modifier_keywords(raw_keywords, ctx.schema_version)?;
    let expected = json!({
        "op":"apply_source_characteristics_until_end_of_turn",
        "card":"$source.zone_object",
        "schema_version":16,
        "characteristics": {
            "offset":0, "quantity":quantity, "settings":{
                "card_types":["Creature"],"colors":settings["colors"],
                "creature_subtypes":[subtype],"keywords":raw_keywords,
                "remove_all_abilities":false, "retain_creature_subtypes":true,
                "retain_types":true,"schema_version":2
            }
        }
    });
    if expected.as_object() != Some(map) {
        return Err(bad());
    }
    let op = Operation::AnimateSourceLand {
        base,
        color,
        subtype: subtype_text.to_lowercase(),
        keywords,
    };
    op.validate().map_err(|error| err(error.to_string()))?;
    Ok(op)
}

pub(in crate::lowering) fn uses_announced_land(schema: &Value, effects: &[Value]) -> bool {
    *schema
        == json!({"categories":["permanent"],"controller_relation":"you",
        "types_any":["land"],"up_to":1,"zones":["battlefield"]})
        && matches!(effects, [effect] if effect.get("animate_land_source_power_version") == Some(&json!(1))
            && effect.get("op") == Some(&json!("apply_source_characteristics_until_end_of_turn")))
}

pub(in crate::lowering) fn lower_announced_land(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::TargetGroup],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::quantity::{EffectiveStat, ObjectRead};
    use _np_rules_native::game::artifacts::{ControllerRelation, TargetGroup};
    let Some(ability) = ctx.current_ability else {
        return Ok(None);
    };
    if !ability
        .target_schema
        .as_ref()
        .is_some_and(|schema| uses_announced_land(schema, &ability.effects))
        || !matches!(ability.effects.as_slice(), [bound] if bound == effect)
    {
        return Ok(None);
    }
    let recipe = json!({"op":"apply_source_characteristics_until_end_of_turn",
        "card":"$target.0","animate_land_source_power_version":1,
        "animate_land_source_power":{"creature_subtypes":["Elemental"],"keywords":["Trample","Haste"],
            "retain_creature_subtypes":false,"retain_types":true,"up_to":1}});
    let group = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        },
        TargetCount::up_to(1),
    );
    if ctx.schema_version < 6
        || ctx.current_instruction_index != Some(0)
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || !has_all_caps(
            ctx,
            &[
                "quantity_expression.scalar_effect_amount",
                "target.revalidate_resolution",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ],
        )
        || !targets.is_empty()
        || groups != [group]
        || *effect != recipe
    {
        return Err(err(
            "source-power animation requires its exact optional controlled land",
        ));
    }
    Ok(Some(Operation::AnimateAnnouncedLand {
        base: AmountExpr::SourceStat {
            characteristic: EffectiveStat::Power,
            read: ObjectRead::CurrentOrDeparture,
        },
        subtype: "elemental".into(),
        keywords: vec![Keyword::Trample, Keyword::Haste],
    }))
}
