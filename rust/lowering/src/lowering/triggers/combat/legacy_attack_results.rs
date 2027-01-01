//! Typed self-attack routing for pinned legacy effect envelopes.

use super::super::common::build_subscription;
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, CombatStateFilter, ControllerRelation, CounterKind, ObjectPredicate,
    Operation, TargetRequirement,
};
use _np_rules_native::game::events::{AttackSubject, InterveningCondition, SourceRoster, Timing};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

enum AttackEffect {
    CountersPerAttackingCreature,
    PumpWhileControllingTwoArtifacts,
    ControlledLowPowerDamage,
}

fn classify(ability: &AbilityIR) -> Option<AttackEffect> {
    if ability.active_zone != "battlefield"
        || ability
            .event_condition
            .as_ref()
            .is_some_and(|condition| !condition.is_null())
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.effects.len() != 1
    {
        return None;
    }
    let [effect] = ability.effects.as_slice() else {
        return None;
    };
    if ability.event == "attacks"
        && ability.has_capability("trigger.attacks.rubblebelt_raiders_counters_per_attacker")
        && *effect
            == json!({"op":"p2_b7_35_rubblebelt_raiders","p2_b7_35_version":1,"player":"$controller"})
    {
        return Some(AttackEffect::CountersPerAttackingCreature);
    }
    if ability.event == "creature.attacks"
        && ability.has_capability("trigger.brazen_blademaster.attack_two_artifacts_pump")
        && *effect
            == json!({"op":"p2_b6_14_brazen_blademaster_attack","p2_b6_14_version":1,"player":"$controller"})
    {
        return Some(AttackEffect::PumpWhileControllingTwoArtifacts);
    }
    if ability.event == "creature.attacks"
        && ability.has_capability("trigger.attacks.cavalcade_of_calamity_power_1_or_less_damage")
        && *effect
            == json!({"op":"p2_b7_28_cavalcade_of_calamity","p2_b7_28_version":1,"player":"$controller"})
    {
        return Some(AttackEffect::ControlledLowPowerDamage);
    }
    None
}

fn controlled_count(card_type: CardType, combat_state: Option<CombatStateFilter>) -> QueryQuantity {
    QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![card_type],
            controller: ControllerRelation::ContextController,
            combat_state,
            ..Default::default()
        },
        reduction: QueryReduction::Count,
    }
}

pub(crate) fn lower_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 {
        return Ok(None);
    }
    let Some(effect) = classify(ability) else {
        return Ok(None);
    };
    let (subject, condition) = match effect {
        AttackEffect::CountersPerAttackingCreature => (AttackSubject::Source, None),
        AttackEffect::ControlledLowPowerDamage => (
            AttackSubject::QualifiedControlled {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(
                        _np_rules_native::game::artifacts::object_predicate::PowerBound::AtMost(1),
                    ),
                    ..Default::default()
                },
            },
            None,
        ),
        AttackEffect::PumpWhileControllingTwoArtifacts => (
            AttackSubject::Source,
            Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: controlled_count(CardType::Artifact, None),
                minimum: 2,
            }),
        ),
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Attack { subject },
        false,
        None,
        condition,
    )
    .map(Some)
}

pub(crate) fn lower_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<_np_rules_native::game::artifacts::TokenDefinition>,
) -> LoweringResult<Operation> {
    let bad = || err("attack result lacks the exact self-attacker clause and effect envelope");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || !targets.is_empty()
        || ability.effects.first().and_then(Value::as_object) != Some(map)
    {
        return Err(bad());
    }
    match classify(ability).ok_or_else(bad)? {
        AttackEffect::CountersPerAttackingCreature => Ok(Operation::AddSourceCountersAmount {
            kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: controlled_count(CardType::Creature, Some(CombatStateFilter::Attacking)),
                read: ObjectRead::Current,
            },
        }),
        AttackEffect::ControlledLowPowerDamage => Ok(Operation::DamageAttackedPlayerOrPlaneswalker),
        AttackEffect::PumpWhileControllingTwoArtifacts => Ok(Operation::ModifySource {
            modifier: Modifier {
                power: 2,
                toughness: 1,
                ..Default::default()
            },
        }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn legacy_attacker_effects_lower_the_exact_self_cohort_or_intervening_condition() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        for pump in [false, true] {
            let (event, effect, capability) = if pump {
                (
                    "creature.attacks",
                    json!({"op":"p2_b6_14_brazen_blademaster_attack","p2_b6_14_version":1,"player":"$controller"}),
                    "trigger.brazen_blademaster.attack_two_artifacts_pump",
                )
            } else {
                (
                    "attacks",
                    json!({"op":"p2_b7_35_rubblebelt_raiders","p2_b7_35_version":1,"player":"$controller"}),
                    "trigger.attacks.rubblebelt_raiders_counters_per_attacker",
                )
            };
            let mut ability = AbilityIR {
                event: event.into(),
                active_zone: "battlefield".into(),
                effects: vec![effect],
                capability_dependencies: vec![capability.into()],
                ..Default::default()
            };
            assert!(lower_trigger(6, &ability).unwrap().is_some());
            let check = |ability: &AbilityIR| {
                let mut context = LoweringContext::new(&record, &program, 6).for_instruction(0);
                context.current_ability = Some(ability);
                lower_effect(
                    &context,
                    ability.effects[0].as_object().unwrap(),
                    &[],
                    &mut vec![],
                )
            };
            assert!(match check(&ability).unwrap() {
                Operation::ModifySource { modifier } =>
                    pump && modifier.power == 2 && modifier.toughness == 1,
                Operation::AddSourceCountersAmount {
                    amount: AmountExpr::PublicQuery { quantity, .. },
                    ..
                } => !pump && quantity.predicate.combat_state == Some(CombatStateFilter::Attacking),
                _ => false,
            });
            ability.event_condition =
                Some(json!({"field":"controller","op":"ne","value":"$source.controller"}));
            assert!(check(&ability).is_err());
            assert!(lower_trigger(6, &ability).unwrap().is_none());
        }
    }
}
