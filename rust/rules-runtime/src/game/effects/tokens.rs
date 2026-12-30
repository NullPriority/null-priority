//! Create loadable derivative objects and publish their committed arrivals.

use super::effect_error;
use crate::game::artifacts::recipient::RecipientRef;
use crate::game::artifacts::{CardDefinition, CardId, Catalog};
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, ErrorCode};

fn require_token<'a>(catalog: &'a Catalog, definition: &CardId) -> Result<&'a CardDefinition, Error> {
    catalog.token(definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            format!("missing token definition {definition}"),
        )
    })
}

fn create_checked(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    if count == 0 {
        return Ok(Vec::new());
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

pub(super) fn create(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    actor: SeatId,
    count: u32,
    attack_this_combat: bool,
) -> Result<Vec<ObjectRef>, Error> {
    require_token(catalog, definition)?;
    create_checked(state, catalog, entry, definition, actor, count, attack_this_combat)
}

/// Living Weapon observes a genuine Germ entry before attaching. Both
/// operations complete inside one instruction before the next SBA boundary.
pub(super) fn create_then_attach(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
) -> Result<(), Error> {
    let created = create(state, catalog, entry, definition, entry.object.controller, 1, false)?;
    let [germ] = created.as_slice() else {
        return Err(super::invalid_state(
            "ordered attachment requires its exact one created token",
        ));
    };
    // A departed Equipment produces no attachment. The Germ was nevertheless
    // created, and normal SBA determines its later fate.
    super::modifiers::attach_source(state, catalog, entry, *germ)?;
    Ok(())
}

/// Create exact predefined ability tokens (Treasure, Gold, Food, Clue, Map)
/// for any resolved recipient controller (e.g., a destroyed permanent's
/// controller for Get Lost) without card-name dispatch.
#[allow(dead_code)]
pub(super) fn create_predefined_ability_tokens(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    recipient: Option<&RecipientRef>,
    count: u32,
) -> Result<Vec<ObjectRef>, Error> {
    let token_def = require_token(catalog, definition)?;
    if catalog.schema_version() < 5
        || !crate::game::artifacts::token::is_exact_ability_token(token_def)
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("token definition {definition} is not an exact predefined ability token"),
        ));
    }
    if count == 0 {
        return Ok(Vec::new());
    }
    let Some(controller) = super::batch::token_controller(state, catalog, entry, recipient)? else {
        return Ok(Vec::new());
    };
    create_checked(state, catalog, entry, definition, controller, count, false)
}
