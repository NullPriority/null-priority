//! Create loadable derivative objects and publish their committed arrivals.

use super::{event_error, invalid_state};
use crate::game::artifacts::{CardId, Catalog};
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::{Error, ErrorCode};

pub(super) fn create(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    definition: &CardId,
    count: u32,
) -> Result<(), Error> {
    if catalog.token(definition).is_none() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("missing token definition {definition}"),
        ));
    }
    let actor = entry.object.controller;
    let mut created = Vec::new();
    for _ in 0..count {
        created.push(
            state
                .create_token(definition.clone(), actor)
                .map_err(invalid_state)?,
        );
    }
    // Commit the complete group before any of its entry facts are observed.
    for token in created {
        events::publish_token_entry(state, catalog, token)
            .map_err(|error| event_error(entry, "token.creation.fixed_definition", error))?;
    }
    Ok(())
}
