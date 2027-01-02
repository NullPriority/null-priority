//! Immutable death returns program contracts.

use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::TriggerEvent;
use crate::artifacts::instruction::Operation;
use crate::artifacts::instruction::ReanimateReturnController;
use crate::event_spec as events;
use crate::event_spec::death_observers::DiesSubjectFilter;

pub fn has_death_binding(ability: &crate::artifacts::AbilityDefinition, self_return: bool) -> bool {
    match &ability.kind {
        AbilityKind::Triggered {
            event:
                TriggerEvent::DiesObserverFiltered {
                    source: events::SourceRoster::Battlefield,
                    filter,
                    ..
                },
        } => {
            filter.require_creature
                && filter.subject
                    == if self_return {
                        DiesSubjectFilter::SelfIncarnation
                    } else {
                        DiesSubjectFilter::AttachedToSource
                    }
        }
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } if self_return => {
            subscription.source == events::SourceRoster::Battlefield
                && matches!(
                    subscription.timing,
                    events::Timing::Zone {
                        transition: events::ZoneTiming::Dies,
                        subject: events::SubjectRelation::Source,
                        ..
                    }
                )
        }
        _ => false,
    }
}

pub fn admits_tapped_transformed_self_return(
    catalog: &impl MechanicsCatalog,
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    catalog.schema_version() == 6 && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && has_death_binding(ability, true)
        && matches!(ability.instructions.as_slice(), [Operation::ReanimateContextCardLki {
            controller: ReanimateReturnController::ContextOwner, tapped: true,
            entry_counter: None, return_as_enchantment: false, transformed_entry: true,
        }])
        && catalog.card_for_ability(&ability.id).is_some_and(|card| {
            card.layout == crate::artifacts::CardLayout::Transform
                && card.has_type(CardType::Creature)
                && card.abilities.iter().any(|form| form == ability)
                && card.secondary_face.as_ref().is_some_and(|back| back.card_types == [CardType::Land])
        })
}
