//! Delayed reanimation companions derived from the pinned parent operation.

use super::instruction::{DelayedFixedObjectAction, ReanimateDelayedDeparture, ReanimateDeparture};
use super::instruction_path::{InstructionPath, visit_instruction_paths};
use super::{AbilityDefinition, AbilityKind, ArtifactError, CardDefinition, Operation, TriggerEvent};
use std::collections::BTreeMap;

pub(super) type Companions = BTreeMap<String, (usize, AbilityDefinition)>;

pub(crate) fn departure(operation: &Operation) -> Option<ReanimateDelayedDeparture> {
    match operation {
        Operation::ReanimateWithFollowup { followup, .. } => followup.delayed_departure,
        Operation::ReanimateControllerGraveyardTop { followup: Some(followup), .. } =>
            followup.delayed_departure,
        _ => None,
    }
}

pub(crate) fn action(departure: ReanimateDeparture) -> DelayedFixedObjectAction {
    match departure {
        ReanimateDeparture::Exile => DelayedFixedObjectAction::Exile,
        ReanimateDeparture::Bounce => DelayedFixedObjectAction::ReturnToOwnerHand,
        ReanimateDeparture::Sacrifice => DelayedFixedObjectAction::Sacrifice,
    }
}

pub(crate) fn companion_id(parent: &str, departure: ReanimateDeparture) -> String {
    let action = match departure {
        ReanimateDeparture::Exile => "exile",
        ReanimateDeparture::Bounce => "bounce",
        ReanimateDeparture::Sacrifice => "sacrifice",
    };
    format!("{parent}:reanimate_departure:{action}")
}

pub(crate) fn parent_operation<'a>(
    parent: &'a AbilityDefinition,
    address: &InstructionPath,
) -> Option<&'a Operation> {
    let mut operation = parent.instructions.get(address.root())?;
    for child in address.children() {
        operation = child.branch.body(operation)?.get(usize::from(child.slot))?;
    }
    Some(operation)
}

pub(super) fn derive(
    cards: &[CardDefinition],
    authored: &BTreeMap<String, (usize, super::ProgramLocation)>,
) -> Result<Companions, ArtifactError> {
    let mut result = BTreeMap::new();
    for (index, card) in cards.iter().enumerate() {
        for ability in card.all_face_abilities() {
            for body in ability.all_instruction_bodies() {
                let mut conflict = false;
                visit_instruction_paths(body, |_, operation| {
                    let Some(delay) = departure(operation) else { return; };
                    let id = companion_id(&ability.id, delay.departure);
                    if authored.contains_key(&id) {
                        conflict = true;
                        return;
                    }
                    result.entry(id.clone()).or_insert_with(|| (index, AbilityDefinition {
                        id,
                        kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                        targets: vec![],
                        instructions: vec![Operation::ApplyDelayedReferredObject {
                            action: action(delay.departure),
                        }],
                        costs: None,
                        modes: vec![],
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: vec![],
                    }));
                }).map_err(ArtifactError::new)?;
                if conflict {
                    return Err(ArtifactError::new("Authored ability shadows a reanimation companion"));
                }
            }
        }
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        CardType, ManaColor, ManaCost, ModeId, effect_operands::CanonicalEffect,
        fixture_ability, fixture_catalog_v6, fixture_forest,
        instruction::{ReanimateEndStep, ReanimateFollowup, ReanimateHasteDuration},
    };

    #[test]
    fn derived_reanimation_companion_normalizes_only_its_own_root() {
        let id = "ebbe79d6-5f32-4f35-83dd-f791ccb08342";
        let parent = format!("{id}:spell:front");
        let mut card = fixture_forest(id);
        card.name = "Test reanimation spell".into();
        card.card_types = vec![CardType::Sorcery];
        card.basic = false;
        card.subtypes.clear();
        card.colors = vec![ManaColor::Black];
        card.color_identity = card.colors.clone();
        card.mana_cost = Some(ManaCost { generic: 1, colored: [0, 0, 1, 0, 0, 0] });
        card.abilities = vec![fixture_ability(
            &parent,
            AbilityKind::Spell,
            vec![],
            vec![Operation::ReanimateControllerGraveyardTop {
                tapped: false,
                followup: Some(Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::Next,
                        exile_on_leave: false,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                    ..Default::default()
                })),
            }],
        )];
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let id = companion_id(&parent, ReanimateDeparture::Exile);
        let root = InstructionPath::flat(0).unwrap();
        assert_eq!(
            catalog.normalized_effect(&id, &root),
            Some(&CanonicalEffect::Other)
        );
        assert!(catalog.normalized_effect(&id, &InstructionPath::flat(1).unwrap()).is_none());
        assert!(catalog.normalized_effect_in_mode(&id, ModeId(0), &root).is_none());
        assert!(catalog.normalized_effect(&companion_id(&parent, ReanimateDeparture::Sacrifice), &root).is_none());
    }
}
