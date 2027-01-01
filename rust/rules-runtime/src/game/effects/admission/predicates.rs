use super::{invalid_artifact, stack_activation};
use crate::game::events;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, CardType, ObjectPredicate,
    TargetRequirement, TriggerEvent,
};
use crate::game::state::Zone;
use crate::game::wire::Error;

pub(super) fn is_spell_or_triggered(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Spell
            | AbilityKind::OverloadedSpell { .. }
            | AbilityKind::CleavedSpell { .. }
            | AbilityKind::AwakenedSpell { .. }
            | AbilityKind::Triggered { .. }
    )
}

pub(super) fn is_resolving_kind(kind: &AbilityKind) -> bool {
    is_spell_or_triggered(kind) || stack_activation(kind)
}

pub(super) fn is_controlled_land_entry(kind: &AbilityKind) -> bool {
    use crate::game::artifacts::ControllerRelation;
    use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Land],
        controller: ControllerRelation::ContextController,
        ..ObjectPredicate::default()
    };
    match kind {
        AbilityKind::Triggered { event: TriggerEvent::EnteredBattlefield { predicate } }
        | AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate,
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }) } => *predicate == expected,
        _ => false,
    }
}

pub(super) fn is_attack_occurrence_binding(version: u16, kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Attacked { .. } | TriggerEvent::SelfAttacked
        }
    ) || (version >= 6
        && matches!(
            kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription)
            } if matches!(subscription.timing, events::Timing::Attack { .. })
                && subscription.cardinality == events::Cardinality::EachMember
        ))
}

/// Admits defending-player life-loss bindings for attack triggers and v6+
/// `creature.becomes_blocked` triggers (both `Timing::BecomesBlocked` and
/// legacy `Timing::Block { subject: BlockSubject::SourceBecomesBlocked }`).
pub(super) fn is_defending_player_occurrence_binding(version: u16, kind: &AbilityKind) -> bool {
    is_attack_occurrence_binding(version, kind)
        || (version >= 6
            && matches!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(subscription)
                } if subscription.cardinality == events::Cardinality::EachMember
                    && matches!(
                        subscription.timing,
                        events::Timing::BecomesBlocked { .. }
                            | events::Timing::Block {
                                subject: events::BlockSubject::SourceBecomesBlocked
                            }
                    )
            ))
}

/// Admits occurrence-controller life-loss bindings (`occurrence_controller_information`)
/// for v6+ battlefield triggers whose subscriptions are strictly drawn from
/// `Timing::Attack`, `Timing::Block`, `Timing::BecomesBlockedBy`, or `Timing::Tap`
/// with `Cardinality::EachMember` (covering both single `TriggerEvent::Subscription`
/// and multi-event `TriggerEvent::Subscriptions`).
pub(in crate::game::effects) fn is_attached_creature_damage_binding(version: u16, kind: &AbilityKind) -> bool {
    use crate::game::artifacts::{DamageDealtFilter, DamageRecipientFilter};
    version >= 6 && matches!(kind, AbilityKind::Triggered {
        event: TriggerEvent::DamageDealtFiltered {
            filter, batch: false, limit: None, intervening: None,
        }
    } if *filter == DamageDealtFilter {
        recipient: DamageRecipientFilter::SourceAttachedCreature,
        ..DamageDealtFilter::default()
    })
}

pub(super) fn is_occurrence_controller_binding(version: u16, kind: &AbilityKind) -> bool {
    if version >= 6 && matches!(kind, AbilityKind::Triggered {
        event: TriggerEvent::EnteredBattlefield { .. }
    }) {
        return true;
    }
    version >= 6
        && matches!(
            kind,
            AbilityKind::Triggered { event } if {
                let subs = event.subscriptions();
                !subs.is_empty()
                    && subs.iter().all(|subscription| {
                        subscription.cardinality == events::Cardinality::EachMember
                            && matches!(
                                subscription.timing,
                                events::Timing::Attack { .. }
                                    | events::Timing::Block { .. }
                                    | events::Timing::BecomesBlockedBy { .. }
                                    | events::Timing::Zone { transition: events::ZoneTiming::Enter, .. }
                                    | events::Timing::Tap { .. }
                            )
                    })
            }
        )
}

pub(super) fn is_granted_equip(version: u16, kind: &AbilityKind) -> bool {
    version >= 6
        && matches!(
            kind,
            AbilityKind::GrantedEquip { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Sorcery
                    && activation.access
                        == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                    && !activation.cost.tap_source
                    && !activation.cost.sacrifice_source
        )
}

pub(super) fn battlefield_only(predicate: &ObjectPredicate) -> bool {
    predicate.zones == [Zone::Battlefield]
}

pub(super) fn validate_battlefield_predicate(predicate: &ObjectPredicate, detail: &str) -> Result<(), Error> {
    predicate.validate()?;
    if !battlefield_only(predicate) {
        return Err(invalid_artifact(detail));
    }
    Ok(())
}

pub(super) fn subtype_only_selection_v6(version: u16, predicate: &ObjectPredicate) -> bool {
    version >= 6
        && predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && !predicate.types_none.contains(&CardType::Creature)
        && ((!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
            || (!predicate.any_of.is_empty()
                && predicate
                    .any_of
                    .iter()
                    .all(|branch| subtype_only_selection_v6(version, branch))))
}

pub(super) fn battlefield_creature(predicate: &ObjectPredicate) -> bool {
    battlefield_only(predicate)
        && (predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any == [CardType::Creature])
}

pub(super) fn battlefield_creature_or_subtype_v6(version: u16, predicate: &ObjectPredicate) -> bool {
    battlefield_creature(predicate)
        || (battlefield_only(predicate) && subtype_only_selection_v6(version, predicate))
}

pub(super) fn is_permanent_target_requirement(requirement: &TargetRequirement, schema_version: u16) -> bool {
    let creature = matches!(requirement, TargetRequirement::Creature)
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate));
    creature
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_only(predicate))
        || (schema_version >= 6
            && (matches!(
                requirement,
                TargetRequirement::CreatureOrPlaneswalker
                    | TargetRequirement::Planeswalker
                    | TargetRequirement::Battle
            ) || matches!(
                requirement,
                TargetRequirement::ObjectAlternatives { predicates }
                    if !predicates.is_empty() && predicates.iter().all(battlefield_only)
            )))
}

pub(super) fn tapped_controller_source(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if subscription.source == events::SourceRoster::Battlefield
            && subscription.cardinality == events::Cardinality::EachMember
            && subscription.limit.is_none()
            && subscription.intervening.is_none()
            && matches!(&subscription.timing, events::Timing::Tap {
                subject: events::SubjectRelation::Source,
                predicate,
                becomes_tapped: true,
                mana_scope: events::TapManaScope::AnyTap,
            } if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() }))
}

pub(super) fn is_self_tap(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if matches!(&subscription.timing, events::Timing::Tap {
            subject: events::SubjectRelation::Source,
            ..
        }))
}

pub(super) fn is_self_death(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
    if matches!(&subscription.timing, events::Timing::Zone {
        transition: events::ZoneTiming::Dies,
        subject: events::SubjectRelation::Source,
        ..
    }))
}

pub(super) fn is_self_left_battlefield(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if matches!(&subscription.timing, events::Timing::Zone {
            transition: events::ZoneTiming::Leave,
            subject: events::SubjectRelation::Source,
            ..
        }))
}

pub(super) fn is_creature_token(token: &crate::game::artifacts::CardDefinition) -> bool {
    token.has_type(CardType::Creature) && token.power.is_some() && token.toughness.is_some()
}

pub(super) fn has_selected_sacrifice(ability: &AbilityDefinition) -> bool {
    stack_activation(&ability.kind)
        && ability.costs.as_ref().is_some_and(|costs| {
            matches!(
                costs.objects.as_slice(),
                [crate::game::artifacts::cost::ObjectCost::Sacrifice { .. }]
            ) && costs.x_units == 0
                && costs.kicker.is_none()
        })
}
