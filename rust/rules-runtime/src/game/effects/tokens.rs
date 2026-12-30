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
) -> Result<(), Error> {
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
    // Commit the complete group before any of its entry facts are observed.
    events::publish_token_entries(state, catalog, &created)
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}
