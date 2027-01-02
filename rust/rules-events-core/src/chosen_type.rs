//! Match an entry designation against immutable occurrence facts.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EventError, EventKind, journal};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{ObjectRef, State, Zone};

pub use np_card_program::vocabulary::is_known_creature_subtype as is_known;

pub fn requires_receipt(definition: &np_card_program::artifacts::CardDefinition) -> bool {
    use np_card_program::artifacts::{AbilityKind, EntryRule, LibraryInstruction, Operation, VariableSelectionPolicy};
    use np_card_program::artifacts::entry::ExternalEntryCounterAmount;
    use super::{AttackSubject, Timing};
    if definition.all_face_abilities().any(|ability|
        matches!(&ability.kind, AbilityKind::Entry {
            rule: EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::SourceChosenCreatureType, ..
            },
        }) || matches!(ability.instructions.as_slice(),
            [Operation::Library { instruction: LibraryInstruction::VariableSelection {
                selection_policy: VariableSelectionPolicy::UpToSourceChosenCreatureType { .. }, ..
            }}]))
    {
        return true;
    }
    definition.all_face_abilities()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::Triggered { event } => Some(event),
            _ => None,
        }).flat_map(|event| event.subscriptions().iter())
        .any(|sub| matches!(sub.timing, Timing::ChosenTypeEntry { .. }
            | Timing::Attack { subject: AttackSubject::ControlledChosenType }))
}

fn designation(state: &State, source: ObjectRef) -> Option<&str> {
    // This reference cannot be reused by a later incarnation. A simultaneous
    // entrant may establish its designation in a later member of the same cohort.
    journal(state).iter().rev().find_map(|event| match &event.kind {
        EventKind::ZoneChanged {
            to: Some(arrival), destination: Zone::Battlefield, details: Some(details), ..
        } if *arrival == source => details.chosen_entry_type.as_deref(),
        _ => None,
    })
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    let mut seen = std::collections::BTreeSet::new();
    for row in journal(state) {
        let EventKind::ZoneChanged {
            to: Some(source), destination: Zone::Battlefield, details: Some(details), ..
        } = &row.kind else { continue; };
        let Some(chosen) = &details.chosen_entry_type else { continue; };
        if catalog.schema_version() != 6 || !seen.insert(*source)
            || !state.recognized_incarnation(*source)
            || !state.retained_object_definition(source.id).and_then(|id| catalog.card(id))
                .is_some_and(requires_receipt)
            || (state.object(*source).is_ok_and(|card| !card.face_down)
                && state.chosen_creature_type(*source) != Some(chosen.as_str()))
        {
            return Err(EventError::Invalid("chosen subtype differs from its entry incarnation"));
        }
    }
    Ok(())
}

pub fn matches(state: &State, source: ObjectRef, facts: &CharacteristicFacts) -> bool {
    designation(state, source).is_some_and(|chosen| {
        facts.all_creature_types || facts.subtypes.iter().any(|value| value.eq_ignore_ascii_case(chosen))
    })
}
