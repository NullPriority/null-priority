//! Interactive basic land type choice for `Operation::ChooseBasicLandType` (CR 305.7).
use super::{bindings, invalid_state, path};
use crate::game::artifacts::entry::BasicLandType;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

const SLOT: &str = "choose_basic_land_type";
const ALL_BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains,
    BasicLandType::Island,
    BasicLandType::Swamp,
    BasicLandType::Mountain,
    BasicLandType::Forest,
];

fn selection_error() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "Expected one offered basic land type",
    )
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
}

fn offered_types(choices: &[BasicLandType]) -> Vec<BasicLandType> {
    if choices.is_empty() {
        ALL_BASIC_LAND_TYPES.to_vec()
    } else {
        choices.to_vec()
    }
}

fn plan(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    at: &InstructionPath,
) -> Result<Option<(SeatId, Vec<BasicLandType>)>, Error> {
    if catalog.schema_version() < 6
        || !entry.targets_checked
        || at.root() != entry.instruction
        || !entry.reflexive_body.is_empty()
    {
        return Err(invalid_state("invalid basic land type preflight"));
    }
    let operation = path::operation_at(catalog, entry, at)?;
    operation.validate()?;
    let Operation::ChooseBasicLandType { choices, .. } = operation else {
        return Err(invalid_state("basic land type path changed"));
    };
    if choices.len() == 1 && matches!(operation, Operation::ChooseBasicLandType {
        targets: crate::game::artifacts::instruction::BasicLandTypeTargetSet::Target0, ..
    }) {
        return Err(invalid_state("fixed land type cannot carry a pending choice"));
    }
    if let Some(slot) = operation.target_slot()
        && bindings::current_bound_target(state, entry, slot)?.is_none()
    {
        return Ok(None);
    }
    let seat = entry.object.controller;
    if !state.player(seat).map_err(invalid_state)?.in_game {
        return Ok(None);
    }
    Ok(Some((seat, offered_types(choices))))
}

impl Request {
    pub(crate) fn begin(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        at: InstructionPath,
    ) -> Result<Option<Self>, Error> {
        let Some((actor, _)) = plan(state, catalog, entry, &at)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            stack: entry.id,
            path: at,
            actor,
        }))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    fn checked(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<BasicLandType>, Error> {
        let (seat, options) = plan(state, catalog, entry, &self.path)?
            .ok_or_else(|| invalid_state("basic land type target or controller departed"))?;
        if self.stack != entry.id || self.actor != seat {
            return Err(invalid_state("basic land type prompt no longer matches entry"));
        }
        Ok(options)
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let options = self.checked(state, catalog, entry)?;
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options: options
                .into_iter()
                .map(|basic| ChoiceValue::Option {
                    id: basic.as_str().into(),
                })
                .collect(),
        })
    }

    pub(crate) fn answer(
        self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        pilot: SeatId,
        selection: &Selection,
    ) -> Result<BasicLandType, Error> {
        let options = self.checked(state, catalog, entry)?;
        if pilot != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "Wrong basic land type chooser",
            ));
        }
        let [choice] = selection.choices.as_slice() else {
            return Err(selection_error());
        };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
            return Err(selection_error());
        };
        if choice.slot != SLOT {
            return Err(selection_error());
        }
        let parsed = BasicLandType::parse(id).ok_or_else(selection_error)?;
        if !options.contains(&parsed) {
            return Err(selection_error());
        }
        Ok(parsed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn offered_types_defaults_to_all_five_and_respects_subset() {
        assert_eq!(offered_types(&[]), ALL_BASIC_LAND_TYPES.to_vec());
        assert_eq!(
            offered_types(&[BasicLandType::Plains, BasicLandType::Island]),
            vec![BasicLandType::Plains, BasicLandType::Island]
        );
    }
}
