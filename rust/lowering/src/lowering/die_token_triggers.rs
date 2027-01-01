//! Authenticated d20 token results on a single committed combat occurrence.

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;
use super::tokens::{lower_fixed_token, register_token};
use _np_rules_native::game::artifacts::token_die::D20TokenResult;
use _np_rules_native::game::artifacts::{AbilityKind, CardType, Operation, TargetRequirement, TokenDefinition, TriggerEvent};
use _np_rules_native::game::events::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
use serde_json::{Map, Value, json};

pub(super) fn result_rule(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<D20TokenResult>> {
    let Some(effect) = ability.effects.iter().find(|effect|
        effect.pointer("/quantity/combat_d20_token_count_version").is_some()) else {
        return Ok(None);
    };
    let fail = || LoweringError::native("d20 tokens require their exact unguarded source combat trigger");
    let attack = json!({"field":"card","op":"eq","value":"$source.ref"});
    let player_damage = json!({"all":[
        {"field":"target_kind","op":"eq","value":"player"},
        {"field":"combat","op":"truthy","value":true},
        {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
    ]});
    if ctx.schema_version != 6 || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.effects.len() != 1 || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.trigger_limit.as_ref().is_some_and(|value| !value.is_null())
        || ability.target_schema.as_ref().is_some_and(|value| !value.is_null())
        || ability.cost_schema.as_ref().is_some_and(|value| !value.is_null())
        || ability.destination.is_some()
        || !["token.creation.fixed_definition", "trigger.effect.fixed_event", "trigger.placement.apnap"]
            .into_iter().all(|capability| ability.has_capability(capability))
        || effect.get("op").and_then(Value::as_str) != Some("create_token")
        || effect.get("controller").and_then(Value::as_str) != Some("$controller")
    {
        return Err(fail());
    }
    let result = match ability.event.as_str() {
        "damage.dealt.self" if ability.event_condition.as_ref() == Some(&player_damage)
            && ability.has_capability("random.die.combat_d20_token_count")
            && ability.has_capability("trigger.event.normalized_damage")
            && effect["quantity"] == json!({"combat_d20_token_count_version":1}) => D20TokenResult::FaceValue,
        "creature.attacks" if ability.event_condition.as_ref() == Some(&attack)
            && ability.has_capability("random.die.attack_d20_treasure_table")
            && ability.has_capability("trigger.event.normalized_public_action")
            && effect["quantity"] == json!({"combat_d20_token_count_version":2}) => D20TokenResult::ThreeBands,
        _ => return Err(fail()),
    };
    Ok(Some(result))
}

pub(super) fn trigger(result: D20TokenResult) -> AbilityKind {
    let event = match result {
        D20TokenResult::FaceValue => TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only: false },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
        D20TokenResult::ThreeBands => TriggerEvent::SelfAttacked,
    };
    AbilityKind::Triggered { event }
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let fail = || LoweringError::native("d20 token result requires its native derivative at the authenticated instruction");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let result = result_rule(ctx, ability)?.ok_or_else(fail)?;
    if !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || ability.effects[0].as_object() != Some(map)
    {
        return Err(fail());
    }
    let mut normalized = map.clone();
    normalized.insert("quantity".into(), Value::from(1));
    let token = lower_fixed_token(ctx, &Value::Object(normalized))?;
    if result == D20TokenResult::ThreeBands
        && (token.card_types != [CardType::Artifact] || token.subtypes != ["treasure"])
    {
        return Err(fail());
    }
    Ok(Operation::CreateTokensFromD20 { token: register_token(derivatives, token), result })
}
