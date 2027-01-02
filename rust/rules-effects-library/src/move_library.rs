//! Move targeted objects or an ability's source permanent to their owner's
//! library (at an exact `LibraryPosition`) or owner's zone through the ordinary
//! replacement-aware zone-change pipeline (CR 400.7).

#[allow(unused_imports)]
use crate::ext_prelude::*;

use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::{EventKind, LibraryPlacement, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use np_rules_state_data::state::{LibraryPosition, ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{EffectProgress, EffectsLibraryHost, ZoneProgress};

fn zone_options_for_move(
    host: &dyn EffectsLibraryHost,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    position: Option<LibraryPosition>,
) -> ZoneOptions {
    let library_positions = match (destination, position) {
        (Zone::Library, Some(position)) => vec![LibraryPlacement { object, position }],
        _ => Vec::new(),
    };
    ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            host.effect_cause(entry)
        } else {
            None
        },
        ..ZoneOptions::default()
    }
}

fn prepare_and_commit_owner_move(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    position: Option<LibraryPosition>,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    let owner = state
        .object(object)
        .map_err(|error| effect_error(entry, error))?
        .owner;
    let proposal = ZoneProposal::for_object(state, object, destination, None)
        .map_err(|error| effect_error(entry, error))?;
    let options = zone_options_for_move(host, catalog, entry, object, destination, position);
    let progress = host
        .prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let demands = host.zone_results_departure_demands(catalog, entry, path)?;
            let arrivals = host
                .commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if destination == Zone::Library
                && position == Some(LibraryPosition::Shuffle)
                && !arrivals.is_empty()
            {
                if catalog.schema_version() >= 5 {
                    let shuffle_cause = arrivals
                        .first()
                        .map(|arrival| arrival.event)
                        .or_else(|| host.effect_cause(entry));
                    host.shuffle_library_for_effect(state, owner, shuffle_cause)
                        .map_err(|error| effect_error(entry, error))?;
                } else {
                    state
                        .shuffle_library(host, owner)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            Ok(completed(!arrivals.is_empty()))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

/// Execute `Operation::MoveToOwnerLibrary { target, position }`.
pub fn execute_move_to_owner_library(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    position: LibraryPosition,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    position.validate().map_err(invalid_state)?;
    let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(false));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state(
            "move to owner library requires an object target",
        ));
    };
    if state.object(object).is_err() {
        return Ok(completed(false));
    }
    prepare_and_commit_owner_move(
        host,
        state,
        catalog,
        entry,
        object,
        Zone::Library,
        Some(position),
        path,
    )
}

fn recover_source(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: Zone,
    path: &InstructionPath,
) -> Option<ObjectRef> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility {
        return None;
    }
    let source = entry.object.source?;
    let card = state.object(source).ok()?;
    if card.zone != Zone::Graveyard || card.definition != entry.object.program.card {
        return None;
    }
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return None;
    };
    let death = host.departure(state, subject)?;
    if entry.trigger_occurrence?.cause != event
        || death.event != event
        || death.before.object != subject
        || death.before.owner != card.owner
        || !death.left_battlefield_to_graveyard()
        || !death.effective()?.has_type(CardType::Creature)
        || subject.id == source.id
    {
        return None;
    }
    let ability_id = entry.object.program.ability.as_deref()?;
    if catalog.card_for_ability(ability_id)?.id != card.definition {
        return None;
    }
    let ability = catalog.ability(ability_id)?;
    if !ability.is_recover_trigger() || path.root() != 0 {
        return None;
    }
    let [child] = path.children() else {
        return None;
    };
    (child.slot == 0
        && matches!(
            (child.branch, destination),
            (InstructionBranch::Then, Zone::Hand) | (InstructionBranch::Else, Zone::Exile)
        ))
    .then_some(source)
}

pub use np_card_program::vocabulary::move_library::{
    is_counter_reset_source_exile, is_end_step_source_shuffle, is_graveyard_death_source_exile,
    is_opponent_death_battlefield_source_exile, is_opponent_target_source_exile,
};

fn graveyard_death_exile_source(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: Zone,
    path: &InstructionPath,
) -> Option<ObjectRef> {
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::TriggeredAbility
        || destination != Zone::Exile
        || *path != InstructionPath::flat(0)?
    {
        return None;
    }
    let ability = entry.object.program.ability.as_deref()?;
    if !catalog
        .ability(ability)
        .is_some_and(is_graveyard_death_source_exile)
    {
        return None;
    }
    let source = entry.object.source?;
    let card = state.object(source).ok()?;
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return None;
    };
    let death = host.departure(state, subject)?;
    (entry.trigger_occurrence?.cause == event
        && death.event == event
        && death.before.object == subject
        && death.before.owner != card.owner
        && death.left_battlefield_to_graveyard()
        && death.effective()?.has_type(CardType::Creature)
        && card.zone == Zone::Graveyard
        && !card.face_down
        && card.owner == entry.object.controller
        && card.definition == entry.object.program.card
        && catalog.card_for_ability(ability)?.id == card.definition)
        .then_some(source)
}

/// Execute `Operation::MoveSourceToOwnerZone { destination, position }`.
pub fn execute_move_source_to_owner_zone(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: Zone,
    position: Option<LibraryPosition>,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    match (destination, position) {
        (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => {}
        (Zone::Library, Some(pos)) => {
            pos.validate().map_err(invalid_state)?;
        }
        _ => {
            return Err(invalid_state(
                "source owner-zone move requires hand/exile/graveyard without position or library with position",
            ));
        }
    }
    let source = host.bindings_live_battlefield_source(state, entry).or_else(|| {
        if entry.object.kind == StackKind::TriggeredAbility {
            let path = path?;
            return recover_source(host, state, catalog, entry, destination, path).or_else(|| {
                graveyard_death_exile_source(host, state, catalog, entry, destination, path)
            });
        }
        if entry.object.kind != StackKind::Spell || entry.is_copy {
            return None;
        }
        entry.object.source.filter(|source| {
            state
                .object(*source)
                .is_ok_and(|card| card.zone == Zone::Stack && !card.phased_out)
        })
    });
    let Some(source) = source else {
        let end_step_shuffle = destination == Zone::Library
            && position == Some(LibraryPosition::Shuffle)
            && entry.object.kind == StackKind::TriggeredAbility
            && entry
                .object
                .program
                .ability
                .as_deref()
                .and_then(|id| catalog.ability(id))
                .is_some_and(is_end_step_source_shuffle);
        if !end_step_shuffle {
            return Ok(completed(false));
        }
        let source = entry
            .object
            .source
            .ok_or_else(|| invalid_state("end-step shuffle lost its source"))?;
        let occurrence = entry
            .trigger_occurrence
            .ok_or_else(|| invalid_state("end-step shuffle lost its occurrence"))?;
        if !matches!(
            host.event_at(state, occurrence.cause).map(|event| &event.kind),
            Some(EventKind::Scheduler(SchedulerEvent::StepBegan {
                step: Step::End,
                ..
            }))
        ) {
            return Err(invalid_state(
                "end-step shuffle does not bind the end-step event",
            ));
        }
        let owner = state
            .object(source)
            .ok()
            .filter(|card| card.zone == Zone::Battlefield)
            .map(|card| card.owner)
            .or_else(|| {
                host.departure(state, source)
                    .filter(|receipt| {
                        receipt.before.origin == Zone::Battlefield && receipt.before.object == source
                    })
                    .map(|receipt| receipt.before.owner)
            });
        let Some(owner) =
            owner.filter(|owner| state.player(*owner).is_ok_and(|player| player.in_game))
        else {
            return Ok(completed(false));
        };
        host.shuffle_library_for_effect(state, owner, host.effect_cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    };
    prepare_and_commit_owner_move(host, state, catalog, entry, source, destination, position, path)
}

#[cfg(test)]
mod tests {
    // Full test bodies live in rules-runtime/src/game/effects/move_library.rs
    // and require the full Game/Driver/events integration harness.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_to_owner_library_places_on_top() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_to_owner_library_places_on_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_to_owner_library_places_at_exact_depth_from_top_and_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_to_owner_library_shuffle_places_and_shuffles_owner_library() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_to_owner_library_missing_or_stale_target_skips_cleanly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_to_owner_hand_returns_battlefield_permanent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_to_owner_exile_exiles_battlefield_permanent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_to_owner_library_top_moves_permanent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_to_owner_library_bottom_moves_permanent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_to_owner_library_shuffle_moves_and_shuffles() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_absent_or_phased_out_skips_cleanly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_rejects_invalid_destination_position_combination() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn move_source_recover_trigger_uses_graveyard_source_only_on_matching_death() {}
}
