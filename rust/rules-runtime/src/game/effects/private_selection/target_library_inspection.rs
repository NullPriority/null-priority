//! Private cross-seat target-library inspection (`Operation::InspectTargetLibrary`).
//!
//! Enforces strict hidden-info isolation:
//! - Viewer is always the resolving spell/ability controller (`entry.object.controller`).
//! - Owner is strictly the announced player target at `$target.0` (never falls back
//!   to the controller's library).
//! - Only the viewer receives `library_known_to` and the choice slot; any other
//!   caller receives `ErrorCode::ForeignPilot`.
//! - Moving a selected card to graveyard or exile flows through the standard
//!   `events::prepare_zone_with_options` / `commit_zone_change_with_demands` pipeline.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction::{Operation, TargetLibraryInspectionMode};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::effects::{bindings, effect_error, invalid_state, path};
use crate::game::events::{
    self, DepartureDemand, ZoneChoice, ZoneOptions, ZoneProgress, ZoneProposal, ZoneSelection,
};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectId, ObjectRef, PrivateDomain, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

const TARGET_LIBRARY_SLOT_ID: &str = "target_library_inspection";

pub(crate) enum TargetLibraryInspectionProgress {
    Complete { applied: bool },
    PendingRequest { request: TargetLibraryInspectionRequest },
    PendingMove { request: TargetLibraryInspectionMove },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetLibraryInspectionRequest {
    stack: StackId,
    path: InstructionPath,
    source: Option<ObjectRef>,
    actor: SeatId,
    owner: SeatId,
    count: u16,
    mode: TargetLibraryInspectionMode,
    opponent_only: bool,
    domain: PrivateDomain,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetLibraryInspectionMove {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    owner: SeatId,
    objects: Vec<ObjectRef>,
    continuation: events::ZoneContinuation,
}

fn foreign_pilot_error(message: &str) -> Error {
    Error::new(ErrorCode::ForeignPilot, message)
}

fn slot_error(message: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}

fn move_destination(mode: TargetLibraryInspectionMode) -> Option<Zone> {
    match mode {
        TargetLibraryInspectionMode::Look => None,
        TargetLibraryInspectionMode::MayGraveyard | TargetLibraryInspectionMode::OneGraveyard => {
            Some(Zone::Graveyard)
        }
        TargetLibraryInspectionMode::OneExile => Some(Zone::Exile),
    }
}

pub(crate) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    target_slot: u8,
    count: u16,
    mode: TargetLibraryInspectionMode,
    opponent_only: bool,
) -> Result<TargetLibraryInspectionProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "target library inspection has not passed resolution preflight",
        ));
    }
    let actor = entry.object.controller;
    let owner = match bindings::current_bound_target(state, entry, usize::from(target_slot))? {
        Some(Target::Player { seat }) => seat,
        Some(_) => {
            return Err(invalid_state(
                "target library inspection requires a player target",
            ));
        }
        None => return Ok(TargetLibraryInspectionProgress::Complete { applied: false }),
    };
    if opponent_only && owner == actor {
        return Err(invalid_state(
            "opponent_only target library inspection cannot target controller",
        ));
    }
    let domain = state
        .inspect_cross_seat_library_top(actor, owner, usize::from(count))
        .map_err(|error| effect_error(entry, error))?;
    if domain.subjects().is_empty() {
        return Ok(TargetLibraryInspectionProgress::Complete { applied: false });
    }
    state
        .record_library_knowledge(actor, owner, domain.subjects())
        .map_err(|error| effect_error(entry, error))?;
    if mode == TargetLibraryInspectionMode::Look {
        return Ok(TargetLibraryInspectionProgress::Complete { applied: true });
    }
    let _ = catalog;
    Ok(TargetLibraryInspectionProgress::PendingRequest {
        request: TargetLibraryInspectionRequest {
            stack: entry.id,
            path,
            source: entry.object.source,
            actor,
            owner,
            count,
            mode,
            opponent_only,
            domain,
        },
    })
}

impl TargetLibraryInspectionRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.stack != entry.id || self.actor != entry.object.controller {
            return Err(invalid_state(
                "target library inspection request does not match stack entry",
            ));
        }
        let op = path::operation_at(catalog, entry, &self.path)?;
        let Operation::InspectTargetLibrary {
            count,
            mode,
            opponent_only,
            ..
        } = *op
        else {
            return Err(invalid_state(
                "target library inspection continuation lost its operation",
            ));
        };
        if count != self.count || mode != self.mode || opponent_only != self.opponent_only {
            return Err(invalid_state(
                "target library inspection continuation parameters drifted",
            ));
        }
        if self.opponent_only && self.owner == self.actor {
            return Err(invalid_state(
                "opponent_only target library inspection cannot target controller",
            ));
        }
        let current = state
            .inspect_cross_seat_library_top(self.actor, self.owner, usize::from(self.count))
            .map_err(|error| effect_error(entry, error))?;
        if current != self.domain {
            return Err(invalid_state(
                "target library inspection domain has changed",
            ));
        }
        Ok(())
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        self.slot_for_viewer(self.actor)
    }

    pub(crate) fn slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error> {
        if viewer != self.actor {
            return Err(foreign_pilot_error(
                "target library inspection prompt belongs to another pilot",
            ));
        }
        let (min, max) = match self.mode {
            TargetLibraryInspectionMode::Look => (0, 0),
            TargetLibraryInspectionMode::MayGraveyard => (0, 1),
            TargetLibraryInspectionMode::OneGraveyard | TargetLibraryInspectionMode::OneExile => {
                (1, 1)
            }
        };
        Ok(ChoiceSlot {
            id: TARGET_LIBRARY_SLOT_ID.into(),
            min,
            max,
            options: self
                .domain
                .subjects()
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(crate) fn resume_step(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        caller: SeatId,
        selection: &Selection,
    ) -> Result<TargetLibraryInspectionProgress, Error> {
        if caller != self.actor {
            return Err(foreign_pilot_error(
                "target library inspection reply belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == TARGET_LIBRARY_SLOT_ID => choice.values.as_slice(),
            _ => {
                return Err(slot_error(
                    "selection does not match the offered target library inspection slot",
                ));
            }
        };
        let (min, max) = match self.mode {
            TargetLibraryInspectionMode::Look => (0usize, 0usize),
            TargetLibraryInspectionMode::MayGraveyard => (0, 1),
            TargetLibraryInspectionMode::OneGraveyard | TargetLibraryInspectionMode::OneExile => {
                (1, 1)
            }
        };
        if !(min..=max).contains(&values.len()) {
            return Err(slot_error(
                "target library inspection selection count is outside allowed bounds",
            ));
        }
        let allowed: BTreeSet<ObjectRef> = self.domain.subjects().iter().copied().collect();
        let mut chosen = Vec::with_capacity(values.len());
        let mut seen = BTreeSet::new();
        for value in values {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = value
            else {
                return Err(slot_error(
                    "expected object targets from target player's top library cards",
                ));
            };
            if !seen.insert(*object) || !allowed.contains(object) {
                return Err(slot_error(
                    "selected card is outside the authorized library-top domain",
                ));
            }
            chosen.push(*object);
        }
        state
            .validate_cross_seat_library_selection(&self.domain, &chosen)
            .map_err(|error| effect_error(entry, error))?;
        let Some(destination) = move_destination(self.mode) else {
            return Ok(TargetLibraryInspectionProgress::Complete { applied: true });
        };
        if chosen.is_empty() {
            return Ok(TargetLibraryInspectionProgress::Complete { applied: true });
        }
        let proposals = chosen
            .iter()
            .map(|&object| {
                ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let progress = events::prepare_zone_with_options(
            state,
            catalog,
            proposals,
            ZoneOptions {
                cause: crate::game::effects::cause(entry),
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?;
        finish_move(state, catalog, entry, self.path, self.actor, self.owner, chosen, progress)
    }
}

impl TargetLibraryInspectionMove {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn choice(&self) -> &ZoneChoice {
        self.continuation.choice()
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.stack != entry.id || self.actor != entry.object.controller {
            return Err(invalid_state(
                "target library inspection move does not match stack entry",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume_step(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<TargetLibraryInspectionProgress, Error> {
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        finish_move(
            state,
            catalog,
            entry,
            self.path,
            self.actor,
            self.owner,
            self.objects,
            progress,
        )
    }
}

#[allow(clippy::too_many_arguments)]
fn finish_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    actor: SeatId,
    owner: SeatId,
    objects: Vec<ObjectRef>,
    progress: ZoneProgress,
) -> Result<TargetLibraryInspectionProgress, Error> {
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(TargetLibraryInspectionProgress::PendingMove {
                request: TargetLibraryInspectionMove {
                    stack: entry.id,
                    path,
                    actor,
                    owner,
                    objects,
                    continuation,
                },
            });
        }
    };
    let demands = objects
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    Ok(TargetLibraryInspectionProgress::Complete { applied: true })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, GameConfig, ObjectKind};
    use crate::game::wire::ChoiceInput;

    fn place_lib(state: &mut State, owner: SeatId) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn target_library_slot_enforces_foreign_pilot_secrecy() {
        let mut state = State::empty(
            "native-state-test".into(),
            71,
            SeatId(0),
            GameConfig::default(),
            (0..3).map(|seat| (format!("player-{seat}"), 40)),
        )
        .unwrap();
        let actor = SeatId(0);
        let owner = SeatId(1);
        let bystander = SeatId(2);
        let top = place_lib(&mut state, owner);
        let domain = state.inspect_cross_seat_library_top(actor, owner, 1).unwrap();
        let req = TargetLibraryInspectionRequest {
            stack: StackId(99),
            path: InstructionPath::flat(0).unwrap(),
            source: Some(top),
            actor,
            owner,
            count: 1,
            mode: TargetLibraryInspectionMode::MayGraveyard,
            opponent_only: false,
            domain,
        };
        let slot = req.slot_for_viewer(actor).unwrap();
        assert_eq!(slot.min, 0);
        assert_eq!(slot.max, 1);
        assert_eq!(slot.options.len(), 1);
        assert_eq!(
            req.slot_for_viewer(owner).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            req.slot_for_viewer(bystander).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        let _ = ChoiceInput {
            slot: TARGET_LIBRARY_SLOT_ID.into(),
            values: vec![],
        };
    }

    #[test]
    fn empty_target_library_has_empty_domain() {
        let state = State::empty(
            "native-state-test".into(),
            72,
            SeatId(0),
            GameConfig::default(),
            (0..2).map(|seat| (format!("player-{seat}"), 40)),
        )
        .unwrap();
        let actor = SeatId(0);
        let owner = SeatId(1);
        let domain = state.inspect_cross_seat_library_top(actor, owner, 3).unwrap();
        assert!(domain.subjects().is_empty());
    }
}
