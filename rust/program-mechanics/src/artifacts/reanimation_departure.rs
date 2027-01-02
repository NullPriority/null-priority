//! Delayed reanimation companions derived from the pinned parent operation.

use super::instruction::{DelayedFixedObjectAction, ReanimateDelayedDeparture, ReanimateDeparture};
use super::instruction_path::{InstructionPath, visit_instruction_paths};
use super::{AbilityDefinition, AbilityKind, ArtifactError, CardDefinition, Operation, TriggerEvent};
use std::collections::BTreeMap;

pub type Companions = BTreeMap<String, (usize, AbilityDefinition)>;

pub fn departure(operation: &Operation) -> Option<ReanimateDelayedDeparture> {
    match operation {
        Operation::ReanimateWithFollowup { followup, .. } => followup.delayed_departure,
        Operation::ReanimateControllerGraveyardTop { followup: Some(followup), .. } =>
            followup.delayed_departure,
        _ => None,
    }
}

pub fn action(departure: ReanimateDeparture) -> DelayedFixedObjectAction {
    match departure {
        ReanimateDeparture::Exile => DelayedFixedObjectAction::Exile,
        ReanimateDeparture::Bounce => DelayedFixedObjectAction::ReturnToOwnerHand,
        ReanimateDeparture::Sacrifice => DelayedFixedObjectAction::Sacrifice,
    }
}

pub fn companion_id(parent: &str, departure: ReanimateDeparture) -> String {
    let action = match departure {
        ReanimateDeparture::Exile => "exile",
        ReanimateDeparture::Bounce => "bounce",
        ReanimateDeparture::Sacrifice => "sacrifice",
    };
    format!("{parent}:reanimate_departure:{action}")
}

pub fn parent_operation<'a>(
    parent: &'a AbilityDefinition,
    address: &InstructionPath,
) -> Option<&'a Operation> {
    let mut operation = parent.instructions.get(address.root())?;
    for child in address.children() {
        operation = child.branch.body(operation)?.get(usize::from(child.slot))?;
    }
    Some(operation)
}

pub fn derive<V>(
    cards: &[CardDefinition],
    authored: &BTreeMap<String, V>,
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
