//! Typed library outcomes after approved State mutations. Card identities
//! remain in the private selection or in their actual zone arrival receipt.

use super::{EventError, EventId, EventKind, ZoneArrival, ZoneProposal, emit, emit_caused};
use crate::game::artifacts::Catalog;
use crate::game::state::{SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryRequirement {
    Normal,
    Tapped,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryActionKind {
    Scry {
        requested: u32,
        looked: u32,
        bottom: u32,
    },
    Search {
        searched: bool,
        moved: u32,
        shuffled: bool,
    },
}

impl LibraryActionKind {
    fn validate(self) -> Result<(), EventError> {
        let valid = match self {
            Self::Scry {
                requested,
                looked,
                bottom,
            } => requested > 0 && looked <= requested && bottom <= looked,
            Self::Search {
                searched,
                moved,
                shuffled,
            } => searched || (moved == 0 && shuffled),
        };
        if !valid {
            return Err(EventError::Invalid(
                "library event contradicts its committed result",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedLibraryAction {
    pub actor: SeatId,
    pub library_owner: SeatId,
    pub kind: LibraryActionKind,
    pub cause: Option<EventId>,
}

/// Call once after the actual authorized partition or search+shuffle batch.
/// The active effect retains any permitted private selection separately.
pub fn publish_library_result(
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError> {
    result.kind.validate()?;
    if !state.player(result.actor)?.in_game || !state.player(result.library_owner)?.in_game {
        return Err(EventError::Invalid(
            "library event has an inactive authorized participant",
        ));
    }
    if result
        .cause
        .is_some_and(|cause| super::event_at(state, cause).is_none())
    {
        return Err(EventError::Invalid("library event cause is unavailable"));
    }
    let kind = EventKind::LibraryAction {
        actor: result.actor,
        owner: result.library_owner,
        action: result.kind,
    };
    let event = match result.cause {
        Some(cause) => emit_caused(state, cause, kind)?,
        None => emit(state, kind)?,
    };
    super::occurrences::publish_library_subscribers(state, catalog, event, result)?;
    Ok(event)
}

/// This first proof shape uses an actual selected library card entering the
/// battlefield. Owner-hand/library replacement continuations use ZoneProgress.
pub fn move_zone_search_result(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: EntryRequirement,
) -> Result<ZoneArrival, EventError> {
    if proposal.origin != Zone::Library || proposal.destination != Zone::Battlefield {
        return Err(EventError::Unsupported(
            "search arrival has no represented battlefield entry",
        ));
    }
    super::zone::move_zone_with_entry(state, catalog, proposal, entry)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_actual_scry_on_empty_library_is_not_a_missing_action() {
        assert!(
            LibraryActionKind::Scry {
                requested: 2,
                looked: 0,
                bottom: 0
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Scry {
                requested: 0,
                looked: 0,
                bottom: 0
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryActionKind::Scry {
                requested: 1,
                looked: 1,
                bottom: 2
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn unsuccessful_search_is_distinct_from_decline_with_movement() {
        assert!(
            LibraryActionKind::Search {
                searched: true,
                moved: 0,
                shuffled: true
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Search {
                searched: false,
                moved: 1,
                shuffled: true
            }
            .validate()
            .is_err()
        );
    }
}
