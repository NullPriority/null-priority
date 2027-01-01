//! Token creation based on the last power of the exact dying source.
use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;
use super::tokens::{lower_fixed_token, register_token};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
use _np_rules_native::game::artifacts::{AbilityKind, CardType, ObjectPredicate, Operation, TargetRequirement, TokenDefinition, TriggerEvent};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value};

pub(super) fn has_source_death_power(ability: &AbilityIR) -> bool {
    ability.effects.iter().any(|effect| effect.get("source_death_power_tokens").is_some())
}

pub(super) fn lower_trigger(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let fail = || LoweringError::native("source-death power tokens require their sole untargeted dies trigger");
    if ctx.schema_version != 6 || ability.event != "creature.dies.self" || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.effects.len() != 1 || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.as_ref().is_some_and(|value| !value.is_null())
        || ability.cost_schema.as_ref().is_some_and(|value| !value.is_null())
        || ability.event_condition.as_ref().is_some_and(|value| !value.is_null())
        || ability.trigger_limit.as_ref().is_some_and(|value| !value.is_null())
        || ability.destination.is_some()
        || !["combat.declaration.typed_components", "quantity_expression.scalar_effect_amount",
            "token.creation.fixed_definition", "trigger.dies.create_x_tribble_tokens_lki_power",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || ability.effects[0]["source_death_power_tokens"].as_u64() != Some(1)
    {
        return Err(fail());
    }
    Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None,
        },
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
    }) })
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let fail = || LoweringError::native("source-death power token needs the exact departure amount and declaration fragment");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    lower_trigger(ctx, ability)?;
    if !targets.is_empty() || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0) || ability.effects[0].as_object() != Some(map)
        || map.get("op").and_then(Value::as_str) != Some("create_token")
        || map.get("controller").and_then(Value::as_str) != Some("$controller")
        || !map["quantity"]["binding_id"].is_null()
    {
        return Err(fail());
    }
    let amount = super::quantities::lower_amount(&map["quantity"], ctx.schema_version)?;
    if amount != (AmountExpr::SourceStat {
        characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture,
    }) {
        return Err(fail());
    }
    let mut normalized = map.clone();
    normalized.remove("source_death_power_tokens");
    normalized.insert("quantity".into(), Value::from(1));
    let definition = lower_fixed_token(ctx, &Value::Object(normalized))?;
    if definition.card_types != [CardType::Creature] || !matches!(definition.abilities.as_slice(),
        [ability] if matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == [DeclarationRestriction::CantBlock]))
    {
        return Err(fail());
    }
    Ok(Operation::CreateTokenAmount {
        token: register_token(derivatives, definition), amount,
        recipient: None, tapped: false, attacking: false, cleanup: None,
    })
}
