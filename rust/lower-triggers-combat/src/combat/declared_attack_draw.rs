//! Draw results scoped to a whole attack declaration.

use np_lowering_input::context::{LoweringResult, exact_u32};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::TriggerEvent;
use np_card_program::event_spec::{
    AttackSubject, Cardinality, PlayerAttackedAttacker, SourceRoster, Subscription, Timing,
};
use serde_json::{Value, json};

pub fn lower_declaration_draw(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    if schema_version < 6
        || ability.event != "creature.attacks"
        || ability.active_zone != "battlefield"
        || !ability.has_coverage(np_lower_triggers_core::COVERAGE_BATCH)
        || ability.has_coverage(np_lower_triggers_core::COVERAGE_INTERVENING)
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || ![
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Ok(None);
    }
    let Some(condition) = ability.event_condition.as_ref() else {
        return Ok(None);
    };
    let Some([first, second]) = condition
        .get("all")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
    else {
        return Ok(None);
    };
    let Some(comparison) = [first, second]
        .into_iter()
        .find(|clause| clause.get("field").and_then(Value::as_str) == Some("attacker_count"))
    else {
        return Ok(None);
    };
    let Some(threshold) = comparison.get("value") else {
        return Ok(None);
    };
    let Ok(minimum) = exact_u32(threshold, "attacker count threshold") else {
        return Ok(None);
    };
    if minimum == 0 {
        return Ok(None);
    }
    let clause = json!({"field": "attacker_count", "op": "gte", "value": minimum});
    let controller_clause =
        |op| json!({"field": "controller", "op": op, "value": "$source.controller"});
    let exact = |role| {
        let controller = controller_clause(role);
        condition == &json!({"all": [controller, clause]})
            || condition == &json!({"all": [clause, controller]})
    };
    let attacker = if exact("eq")
        && matches!(ability.effects.as_slice(), [effect]
        if effect == &json!({"op": "draw", "count": 1, "player": "$controller", "private": true}))
    {
        PlayerAttackedAttacker::Controller
    } else if exact("ne")
        && minimum == 2
        && ability.has_capability("trigger.effect.other_declared_attack_draw")
        && matches!(ability.effects.as_slice(), [effect]
            if effect == &json!({"op": "draw", "other_attack_draw_version": 1}))
    {
        PlayerAttackedAttacker::Opponent
    } else {
        return Ok(None);
    };
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Attack {
            subject: AttackSubject::PlayerAttacks {
                attacker,
                min_attackers: minimum,
            },
        },
        cardinality: Cardinality::OneOrMore,
        limit: None,
        intervening: None,
    });
    Ok(event.is_closed().then_some(event))
}
