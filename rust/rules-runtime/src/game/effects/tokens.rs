//! Create loadable derivative objects and publish their committed arrivals.

use super::effect_error;
use crate::game::artifacts::{CardId, Catalog};
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::{Error, ErrorCode};

pub(super) fn create(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    attack_this_combat: bool,
) -> Result<Vec<crate::game::state::ObjectRef>, Error> {
    if catalog.token(definition).is_none() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("missing token definition {definition}"),
        ));
    }
    let mut created = Vec::new();
    for _ in 0..count {
        created.push(
            state
                .create_token(definition.clone(), actor)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    if attack_this_combat {
        let events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
            return Err(super::invalid_state(
                "token attack grant has no actual beginning-combat occurrence",
            ));
        };
        if !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
            || !events::event_at(state, event).is_some_and(|row| {
                matches!(row.kind,
                events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
                    active, step: crate::game::scheduler::Step::BeginningCombat
                }) if active == actor)
            })
        {
            return Err(super::invalid_state(
                "token attack grant belongs to another combat",
            ));
        }
        crate::game::combat::install_created_attack_grants(state, catalog, event, actor, &created)?;
    }
    // Commit the complete group before any of its entry facts are observed.
    if catalog.schema_version() >= 5 {
        events::publish_created_token_entries(state, catalog, actor, &created)
            .map_err(|error| effect_error(entry, error))?;
    } else {
        events::publish_token_entries(state, catalog, &created)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(created)
}

/// Living Weapon observes a genuine Germ entry before attaching. Both
/// operations complete inside one instruction before the next SBA boundary.
pub(super) fn create_then_attach(
    state:&mut State,catalog:&Catalog,entry:&StackEntry,definition:&CardId,
) -> Result<(),Error> {
    let created = create(state, catalog, entry, definition, entry.object.controller, 1, false)?;
    let [germ] = created.as_slice() else {
        return Err(super::invalid_state("ordered attachment requires its exact one created token"));
    };
    // A departed Equipment produces no attachment. The Germ was nevertheless
    // created, and normal SBA determines its later fate.
    super::modifiers::attach_source(state, catalog, entry, *germ)?;
    Ok(())
}
