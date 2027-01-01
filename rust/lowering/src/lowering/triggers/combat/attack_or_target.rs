//! A source that attacks or becomes the target of a spell.

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use serde_json::json;

pub(super) fn lower_self_attack_or_spell_target(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    let source = super::super::common::source_object_clause();
    let target_condition = json!({"all": [
        source,
        {"field": "stack_kind", "op": "in", "value": ["spell", "spell_copy"]},
    ]});
    if schema_version < 6
        || ability.event != "creature.attacks"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.modes.is_empty()
        || !ability.has_coverage(super::super::COVERAGE_MULTI_EVENT)
        || ability.has_coverage(super::super::COVERAGE_BATCH)
        || ability.has_coverage(super::super::COVERAGE_INTERVENING)
        || ![
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_target_announcement",
            "trigger.placement.apnap",
            "trigger.subscription.fixed_multi_event",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
        || ability.event_condition.as_ref()
            != Some(&json!({"event_subscriptions": [
                {"event": "creature.attacks", "condition": source},
                {"event": "object.became_target", "condition": target_condition},
            ]}))
    {
        return Ok(None);
    }
    let mut target = ability.clone();
    target.event = "object.became_target".into();
    target.event_condition = Some(target_condition);
    let Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(target),
    }) = super::super::targeting::lower_became_target_hook(schema_version, &target)?
    else {
        return Ok(None);
    };
    let event = TriggerEvent::Subscriptions(vec![
        Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        },
        target,
    ]);
    Ok(event.is_closed().then_some(event))
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::events::{BecameTargetSubject, StackKindFilter};

    #[test]
    fn combined_self_attack_and_spell_target_keeps_both_committed_branches() {
        let source = super::super::super::common::source_object_clause();
        let mut ability = AbilityIR {
            event: "creature.attacks".into(),
            active_zone: "battlefield".into(),
            effects: vec![
                json!({"op": "draw", "player": "$controller", "count": 1, "private": true}),
            ],
            coverage: vec![super::super::super::COVERAGE_MULTI_EVENT.into()],
            event_condition: Some(json!({"event_subscriptions": [
                {"event": "creature.attacks", "condition": source},
                {"event": "object.became_target", "condition": {"all": [
                    source, {"field": "stack_kind", "op": "in", "value": ["spell", "spell_copy"]},
                ]}},
            ]})),
            capability_dependencies: [
                "trigger.effect.fixed_event",
                "trigger.event.normalized_public_action",
                "trigger.event.normalized_target_announcement",
                "trigger.placement.apnap",
                "trigger.subscription.fixed_multi_event",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            ..AbilityIR::default()
        };
        let event = lower_self_attack_or_spell_target(6, &ability)
            .unwrap()
            .unwrap();
        assert!(matches!(event.subscriptions(), [attack, target]
            if matches!(attack.timing, Timing::Attack { subject: AttackSubject::Source })
                && matches!(&target.timing, Timing::BecameTarget {
                    subject: BecameTargetSubject::Source, stack_kinds, ..
                } if stack_kinds == &[StackKindFilter::Spell, StackKindFilter::SpellCopy])));
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][1]["condition"]["all"]
            [1]["value"][1] = json!("activated_ability");
        assert!(
            lower_self_attack_or_spell_target(6, &ability)
                .unwrap()
                .is_none()
        );
    }
}
