//! Immutable attached permanent program contracts.

use crate::artifacts::MechanicsCatalog;

pub fn admits_transformed_aura_return(
    catalog: &impl MechanicsCatalog,
    ability: &crate::artifacts::AbilityDefinition,
) -> bool {
    use crate::artifacts::{
        AbilityKind, CardLayout, CardType, Operation, TriggerEvent,
        instruction::{AttachmentReturnGraveyardScope, AttachmentReturnTiming},
    };
    use crate::event_spec::{
        SourceRoster, death_observers::{DiesObserverFilter, DiesSubjectFilter},
    };
    catalog.schema_version() == 6 && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered { source: SourceRoster::Battlefield, filter, intervening: None },
        } if *filter == DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource, ..Default::default() })
        && catalog.card_for_ability(&ability.id).is_some_and(|definition| {
            use crate::artifacts::instruction::ReanimateReturnController;
            let Some(back) = definition.secondary_face.as_ref() else { return false; };
            let exact_aura_return = Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate, transformed: true,
            };
            definition.layout == CardLayout::Transform && definition.aura_enchant.is_some()
                && definition.abilities.iter().any(|front| front == ability)
                && back.aura_enchant.is_none()
                && (back.card_types == [CardType::Creature]
                    && ability.instructions == [exact_aura_return.clone()]
                    || back.card_types == [CardType::Land] && matches!(ability.instructions.as_slice(), [
                        Operation::ReanimateContextCardLki {
                            controller: ReanimateReturnController::Controller, tapped: false,
                            entry_counter: None, return_as_enchantment: false, transformed_entry: false,
                        },
                        aura_return,
                    ] if *aura_return == exact_aura_return))
        })
}
