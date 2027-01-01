//! Typed library outcomes after approved State mutations. Card identities
//! remain in the private selection or in their actual zone arrival receipt.

use super::library_disclosure::{emit_optional_cause, require_live_seat, require_optional_cause};
use super::{EventError, EventId, EventKind, ZoneArrival, ZoneProposal};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryRequirement {
    Normal,
    Tapped,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryActionKind {
    LookedCreatureWindow { looked: u32, bottom: u32, into_hand: bool },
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
    Surveil {
        requested: u32,
        looked: u32,
        graveyard: u32,
    },
    Mill {
        requested: u32,
        milled: u32,
    },
    Connive { subject: ObjectRef, creature: bool },
    ClashOpponent { stack: StackId },
    ClashPlacement { stack: StackId, bottom: bool },
    Explore {
        subject: ObjectRef,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creature: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        departed: bool,
        revealed_land: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        revealed_nonland: bool,
        graveyard: bool,
        counter_placed: bool,
    },
}

impl LibraryActionKind {
    fn validate(self) -> Result<(), EventError> {
        let valid = match self {
            Self::LookedCreatureWindow { looked, bottom, into_hand } =>
                looked <= 5 && bottom.saturating_add(u32::from(into_hand)) <= looked,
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
            Self::Surveil {
                requested,
                looked,
                graveyard,
            } => requested > 0 && looked <= requested && graveyard <= looked,
            Self::Mill { requested, milled } => requested > 0 && milled <= requested,
            Self::Connive { .. } | Self::ClashOpponent { .. } | Self::ClashPlacement { .. } => true,
            Self::Explore {
                revealed_land,
                revealed_nonland,
                graveyard,
                counter_placed,
                departed,
                ..
            } => {
                if revealed_land {
                    !revealed_nonland && !graveyard && !counter_placed
                } else {
                    counter_placed != departed
                }
            }
        };
        if !valid {
            return Err(EventError::Invalid(
                "library event contradicts its committed result",
            ));
        }
        Ok(())
    }

    #[allow(dead_code)]
    pub fn is_empty_action(self) -> bool {
        match self {
            Self::LookedCreatureWindow { looked, .. } => looked == 0,
            Self::Scry { looked, .. } | Self::Surveil { looked, .. } => looked == 0,
            Self::Search {
                searched,
                moved,
                shuffled,
            } => !searched && moved == 0 && !shuffled,
            Self::Mill { milled, .. } => milled == 0,
            Self::Connive { .. } | Self::Explore { .. }
            | Self::ClashOpponent { .. } | Self::ClashPlacement { .. } => false,
        }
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

impl CommittedLibraryAction {
    pub fn validate_committed(&self, state: &State) -> Result<(), EventError> {
        self.kind.validate()?;
        if let LibraryActionKind::Explore { subject, .. } | LibraryActionKind::Connive { subject, .. } = self.kind
            && !state.recognized_incarnation(subject)
        {
            return Err(EventError::Invalid(
                "explore event names an unrecognized subject",
            ));
        }
        require_live_seat(
            state,
            self.actor,
            "library event has an inactive authorized participant",
        )?;
        require_live_seat(
            state,
            self.library_owner,
            "library event has an inactive authorized participant",
        )?;
        require_optional_cause(state, self.cause, "library event cause is unavailable")
    }
}

/// Use only the original battlefield incarnation, including its departure
/// snapshot if it left before its own explore instruction resolved.
pub(crate) fn explorer_facts(
    state: &State, catalog: &Catalog, subject: ObjectRef,
) -> Result<(SeatId, bool, bool), EventError> {
    use crate::game::artifacts::CardType;
    if state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
        let facts = crate::game::layers::current_characteristics(state, catalog, subject)
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid("explorer lacks current characteristics"))?;
        return Ok((facts.controller, facts.has_type(CardType::Creature), false));
    }
    let facts = super::departure(state, subject)
        .filter(|receipt| receipt.before.origin == Zone::Battlefield)
        .and_then(|receipt| receipt.effective())
        .ok_or(EventError::Invalid("explorer lacks departure characteristics"))?;
    Ok((facts.controller, facts.has_type(CardType::Creature), true))
}

/// Call once after the actual authorized partition or search+shuffle batch.
/// The active effect retains any permitted private selection separately.
pub fn publish_library_result(
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError> {
    if let LibraryActionKind::Explore { subject, creature, departed, .. } = result.kind {
        let (controller, was_creature, was_departed) = explorer_facts(state, catalog, subject)?;
        if result.actor != controller || result.library_owner != controller
            || creature != was_creature || departed != was_departed
        {
            return Err(EventError::Invalid("explore occurrence lost its original subject"));
        }
    }
    if let LibraryActionKind::Connive { subject, creature } = result.kind {
        let (controller, was_creature, _) = explorer_facts(state, catalog, subject)?;
        if result.actor != controller || result.library_owner != controller || creature != was_creature {
            return Err(EventError::Invalid("Connive occurrence lost its permanent or controller"));
        }
    }
    result.validate_committed(state)?;
    super::history::reserve_event_ids(state, 1, "event ID exhausted")?;
    let kind = EventKind::LibraryAction {
        actor: result.actor,
        owner: result.library_owner,
        action: result.kind,
    };
    let event = emit_optional_cause(state, result.cause, kind)?;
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

    #[test]
    fn surveil_mill_and_explore_validate_committed_results() {
        let subject = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        assert!(
            LibraryActionKind::Surveil {
                requested: 2,
                looked: 0,
                graveyard: 0
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Surveil {
                requested: 2,
                looked: 2,
                graveyard: 1
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Surveil {
                requested: 0,
                looked: 0,
                graveyard: 0
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryActionKind::Surveil {
                requested: 1,
                looked: 1,
                graveyard: 2
            }
            .validate()
            .is_err()
        );

        assert!(
            LibraryActionKind::Mill {
                requested: 3,
                milled: 0
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Mill {
                requested: 3,
                milled: 3
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Mill {
                requested: 0,
                milled: 0
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryActionKind::Mill {
                requested: 2,
                milled: 3
            }
            .validate()
            .is_err()
        );

        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: true,
                revealed_nonland: false,
                graveyard: false,
                counter_placed: false
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: false,
                revealed_nonland: false,
                graveyard: true,
                counter_placed: true
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: false,
                revealed_nonland: false,
                graveyard: false,
                counter_placed: true
            }
            .validate()
            .is_ok()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: true,
                revealed_nonland: false,
                graveyard: false,
                counter_placed: true
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: true,
                revealed_nonland: false,
                graveyard: true,
                counter_placed: false
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: true,
                revealed_land: false,
                revealed_nonland: false,
                graveyard: false,
                counter_placed: false
            }.validate().is_ok()
        );
        assert!(
            LibraryActionKind::Explore {
                subject,
                creature: true,
                departed: false,
                revealed_land: false,
                revealed_nonland: false,
                graveyard: false,
                counter_placed: false
            }
            .validate()
            .is_err()
        );
    }
}
