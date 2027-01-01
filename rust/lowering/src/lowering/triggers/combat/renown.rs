//! Lowering for CR 702.112 Renown (`damage.dealt.self` + `fixed_self_counter_keyword_action` `renown`).
//!
//! Covers all Renown N triggered abilities (CR 702.112a):
//! "When this creature deals combat damage to a player, if it isn't renowned,
//! put N +1/+1 counters on it and it becomes renowned."
//!
//! Zero card-name dispatch, strict exact-key validation, fail-closed on any
//! malformed envelope or mismatched handler/effect amount.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::events::{
    InterveningCondition, SelfCombatDamageRecipient, SourceRoster, Timing,
};

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, require_v6, str_field};
use crate::lowering::input::AbilityIR;
use crate::lowering::instructions::counters_tokens::support::{
    SOURCE_COUNTER_EVENTS, as_positive_u32, req_field, req_str, require_ability,
    require_exact_keys,
};

use super::super::common::{build_subscription, exact_i32_value, non_null_opt};
use super::super::{COVERAGE_BATCH, COVERAGE_INTERVENING};

pub(crate) const RENOWN_HANDLER_ID: &str = "ability.trigger.renown.v1";

/// Lower a CR 702.112 Renown `damage.dealt.self` triggered ability into a
/// `Timing::SelfCombatDamage { recipient: Player, opponents_only: false }`
/// subscription guarded by `InterveningCondition::SourceNotRenowned`.
///
/// Called before `eligible_shell` in `triggers/mod.rs` because the corpus IR
/// carries a single structured `ability.trigger.renown.v1` handler entry.
pub(crate) fn lower_renown_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "damage.dealt.self"
        || ability.active_zone != "battlefield"
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let Some(handler_amount) = parse_renown_handler(&ability.handlers[0]) else {
        return Ok(None);
    };
    if schema_version < 6 {
        return Ok(None);
    }
    if ability.destination.is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || !ability.modes.is_empty()
        || ability.has_coverage(COVERAGE_BATCH)
        || !ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Ok(None);
    }
    if !is_renown_event_condition(ability.event_condition.as_ref()) {
        return Ok(None);
    }
    if ability.effects.len() != 1 {
        return Ok(None);
    }
    let Some(effect_amount) = parse_renown_effect(&ability.effects[0]) else {
        return Ok(None);
    };
    if effect_amount != handler_amount {
        return Err(err(format!(
            "renown handler amount ({handler_amount}) does not match effect amount ({effect_amount})"
        )));
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::Player,
            opponents_only: false,
        },
        false,
        None,
        Some(InterveningCondition::SourceNotRenowned),
    )
    .map(Some)
}

/// Strictly validate and lower `fixed_self_counter_keyword_action` with
/// `action == "renown"` into `Operation::Renown { amount }`.
pub(crate) fn lower_renown_operation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_v6(ctx, "renown")?;
    let ab = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "action", "amount"])?;
    if req_str(map, "op")? != "fixed_self_counter_keyword_action" {
        return Err(err("renown requires op `fixed_self_counter_keyword_action`"));
    }
    if req_str(map, "action")? != "renown" {
        return Err(err("renown requires action `renown`"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("renown requires `source: \"$source\"`"));
    }
    if !targets.is_empty() {
        return Err(err("renown does not accept target slots"));
    }
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if event_zone != ("damage.dealt.self", "battlefield")
        && !SOURCE_COUNTER_EVENTS.contains(&event_zone)
    {
        return Err(err(format!(
            "renown requires an admitted battlefield event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }
    let amount = as_positive_u32(req_field(map, "amount")?)
        .ok_or_else(|| err("renown `amount` must be a positive integer"))?;
    Ok(Operation::Renown { amount })
}

fn is_renown_event_condition(cond: Option<&Value>) -> bool {
    let Some(map) = cond.and_then(Value::as_object) else {
        return false;
    };
    exact_keys(map, &["field", "op"])
        && map.get("field").and_then(Value::as_str)
            == Some("renown_combat_damage_player_unrenowned")
        && map.get("op").and_then(Value::as_str) == Some("truthy")
}

fn parse_renown_handler(raw: &Value) -> Option<u32> {
    let map = raw.as_object()?;
    if !exact_keys(map, &["event", "fragment", "handler_id", "schema_version"])
        || map.get("handler_id")?.as_str()? != RENOWN_HANDLER_ID
        || map.get("event")?.as_str()? != "damage.dealt.self"
        || exact_i32_value(map.get("schema_version")?) != Some(1)
    {
        return None;
    }
    let frag = map.get("fragment")?.as_object()?;
    if !exact_keys(frag, &["kind", "value"])
        || frag.get("kind")?.as_str()? != "damage_keyword_trigger"
    {
        return None;
    }
    let value = frag.get("value")?.as_object()?;
    if !exact_keys(value, &["amount", "kind", "schema_version"])
        || value.get("kind")?.as_str()? != "renown"
        || exact_i32_value(value.get("schema_version")?) != Some(1)
    {
        return None;
    }
    as_positive_u32(value.get("amount")?)
}

fn parse_renown_effect(raw: &Value) -> Option<u32> {
    let map = raw.as_object()?;
    if !exact_keys(map, &["op", "action", "amount", "source"])
        || map.get("op")?.as_str()? != "fixed_self_counter_keyword_action"
        || map.get("action")?.as_str()? != "renown"
        || map.get("source")?.as_str()? != "$source"
    {
        return None;
    }
    as_positive_u32(map.get("amount")?)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::{Cardinality, Subscription};
    use serde_json::json;

    use crate::lowering::instructions::counters_tokens::support::{as_map, make_ctx_data};

    fn make_renown_ability(handler_amount: u32, effect_amount: u32) -> AbilityIR {
        AbilityIR {
            key: "trigger:front:n1".to_string(),
            ability_id: "trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "damage.dealt.self".to_string(),
            active_zone: "battlefield".to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "triggered_ability".to_string(),
                "current_ability_fragment_required".to_string(),
                "intervening_condition".to_string(),
                "cr-122-counters".to_string(),
                "renown".to_string(),
            ],
            capability_dependencies: vec!["counter.producer.renown".to_string()],
            effects: vec![json!({
                "action": "renown",
                "amount": effect_amount,
                "op": "fixed_self_counter_keyword_action",
                "source": "$source",
            })],
            modes: Vec::new(),
            handlers: vec![json!({
                "event": "damage.dealt.self",
                "fragment": {
                    "kind": "damage_keyword_trigger",
                    "value": {
                        "amount": handler_amount,
                        "kind": "renown",
                        "schema_version": 1,
                    }
                },
                "handler_id": RENOWN_HANDLER_ID,
                "schema_version": 1,
            })],
            target_schema: None,
            cost_schema: None,
            event_condition: Some(json!({
                "field": "renown_combat_damage_player_unrenowned",
                "op": "truthy",
            })),
            trigger_limit: None,
            provenance: json!({
                "template_id": "renown-combat-damage-counter-designation-v1"
            }),
        }
    }

    #[test]
    fn lowers_renown_trigger_for_positive_amounts() {
        for amount in [1, 2, 6] {
            let ab = make_renown_ability(amount, amount);
            assert_eq!(
                lower_renown_trigger(6, &ab).unwrap(),
                Some(AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::SelfCombatDamage {
                            recipient: SelfCombatDamageRecipient::Player,
                            opponents_only: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: Some(InterveningCondition::SourceNotRenowned),
                    }),
                })
            );
        }
    }

    #[test]
    fn rejects_malformed_or_mismatched_renown_triggers() {
        assert_eq!(lower_renown_trigger(5, &make_renown_ability(1, 1)).unwrap(), None);

        let mut wrong_zone = make_renown_ability(1, 1);
        wrong_zone.active_zone = "graveyard".to_string();
        assert_eq!(lower_renown_trigger(6, &wrong_zone).unwrap(), None);

        let mut with_target = make_renown_ability(1, 1);
        with_target.target_schema = Some(json!({"categories": ["creature"]}));
        assert_eq!(lower_renown_trigger(6, &with_target).unwrap(), None);

        let mut with_limit = make_renown_ability(1, 1);
        with_limit.trigger_limit = Some(json!({"kind": "once_per_turn"}));
        assert_eq!(lower_renown_trigger(6, &with_limit).unwrap(), None);

        let mut no_intervening = make_renown_ability(1, 1);
        no_intervening.coverage.retain(|c| c != COVERAGE_INTERVENING);
        assert_eq!(lower_renown_trigger(6, &no_intervening).unwrap(), None);

        let mismatched = make_renown_ability(2, 1);
        assert!(lower_renown_trigger(6, &mismatched).is_err());
    }

    #[test]
    fn lowers_renown_operation_and_rejects_invalid_shapes() {
        let ok = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "renown",
            "amount": 2,
        });
        let (rec, prog) = make_ctx_data("damage.dealt.self", "battlefield", None, vec![ok.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        assert_eq!(
            lower_renown_operation(&ctx, as_map(&ok), &[]).unwrap(),
            Operation::Renown { amount: 2 }
        );

        assert!(lower_renown_operation(&ctx, as_map(&ok), &[TargetRequirement::Player]).is_err());

        let zero = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "renown",
            "amount": 0,
        });
        assert!(lower_renown_operation(&ctx, as_map(&zero), &[]).is_err());

        let wrong_src = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$target.0",
            "action": "renown",
            "amount": 1,
        });
        assert!(lower_renown_operation(&ctx, as_map(&wrong_src), &[]).is_err());

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_renown_operation(&ctx_v5, as_map(&ok), &[]).is_err());
    }
}
