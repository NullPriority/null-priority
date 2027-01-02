use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, ActivationTiming, CostSpec,
    CounterKind, EffectiveStat, ManaColor, ManaOutput, ObjectPredicate, Operation, TriggerEvent,
};
use np_program_mechanics::artifacts::activation::{ManaColorDomain, ScalarManaAmount};
use np_program_mechanics::artifacts::cost::{GiftCostSpec, GiftKind};
use np_program_mechanics::artifacts::quantity::{
    OpponentCharacteristicMetric, QueryDomain, QueryQuantity, QueryReduction,
};
use np_program_mechanics::event_spec::{
    Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use np_game_types::object::Zone;

pub fn conspire_instance_matches(spell: &AbilityDefinition, line: u32) -> bool {
    matches!(spell.kind, AbilityKind::Spell)
        && spell.costs.as_ref().is_some_and(|cost| {
            let instance = format!("front:conspire:line:{line}");
            cost.conspire.iter().filter(|cost| cost.instance_id == instance).count() == 1
        })
}

pub fn permanent_gift_pair(entry: &AbilityDefinition, spell: &AbilityDefinition) -> bool {
    let cost = CostSpec {
        gift: Some(GiftCostSpec { kind: GiftKind::Octopus }),
        ..Default::default()
    };
    let expected = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(InterveningCondition::SourceGiftPromised),
    });
    matches!(spell.kind, AbilityKind::Spell)
        && super::empty_x_body(spell)
        && spell.costs.as_ref() == Some(&cost)
        && entry.costs.is_none() && !entry.has_mode_shape()
        && entry.targets.is_empty() && entry.target_groups.is_empty()
        && matches!(&entry.kind, AbilityKind::Triggered { event } if *event == expected)
        && matches!(entry.instructions.as_slice(), [Operation::CreatePromisedToken { token }]
            if *token == format!("token:{}:0", entry.id))
}

pub fn time_counter_mana(ability: &AbilityDefinition, version: u16) -> bool {
    let output = ManaOutput::Scalar {
        amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
            domain: QueryDomain::SourceCounter { counter: CounterKind::Time },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }},
        domain: ManaColorDomain::FixedColors(vec![ManaColor::Colorless]),
        per_unit: 1,
    };
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == ActivationAccess::BattlefieldController
            && activation.timing == ActivationTiming::Priority
            && activation.cost == (np_program_mechanics::artifacts::ActivationCost {
                mana: np_program_mechanics::artifacts::ManaCost { generic: 0, colored: [0; 6] },
                tap_source: true, untap_source: false, sacrifice_source: false,
                exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
            })
            && activation.spend_restriction.is_none()
            && activation.requirements.is_empty()
            && activation.result == ActivationResult::Mana(output)
            && activation.validate_for_version(None, version).is_ok())
        && ability.costs.is_none() && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.instructions.is_empty()
}

pub fn is_opponent_stat_definition(
    ability: &AbilityDefinition,
    axis: EffectiveStat,
    metric: OpponentCharacteristicMetric,
) -> bool {
    matches!(&ability.kind, AbilityKind::StatDefinition { definition }
        if definition.characteristic == axis && definition.offset == 0
            && definition.quantity == (QueryQuantity {
                domain: QueryDomain::OpponentCharacteristicValue(metric),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }))
}
