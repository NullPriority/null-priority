//! Interactive basic land type choice for `Operation::ChooseBasicLandType` (CR 305.7).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::basic_land_type::{Request};

use crate::host::EffectsPermanentsHost;
use super::{invalid_state};
use crate::artifacts::entry::BasicLandType;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::{Catalog, Operation};
use crate::scheduler::StackEntry;
use crate::state::{SeatId, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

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


fn offered_types(choices: &[BasicLandType]) -> Vec<BasicLandType> {
    if choices.is_empty() {
        ALL_BASIC_LAND_TYPES.to_vec()
    } else {
        choices.to_vec()
    }
}

fn plan(
    host: &dyn EffectsPermanentsHost,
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
    let operation = host.operation_at(catalog, entry, at)?;
    operation.validate()?;
    let Operation::ChooseBasicLandType { choices, .. } = operation else {
        return Err(invalid_state("basic land type path changed"));
    };
    if choices.len() == 1 && matches!(operation, Operation::ChooseBasicLandType {
        targets: crate::artifacts::instruction::BasicLandTypeTargetSet::Target0, ..
    }) {
        return Err(invalid_state("fixed land type cannot carry a pending choice"));
    }
    if let Some(slot) = operation.target_slot()
        && host.current_bound_target(state, entry, slot)?.is_none()
    {
        return Ok(None);
    }
    let seat = entry.object.controller;
    if !state.player(seat).map_err(invalid_state)?.in_game {
        return Ok(None);
    }
    Ok(Some((seat, offered_types(choices))))
}

pub trait RequestExt: Sized {
    fn begin(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn checked(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<BasicLandType>, Error>;
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error>;
    fn answer(self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, pilot: SeatId, selection: &Selection) -> Result<BasicLandType, Error>;
}

impl RequestExt for Request {
    fn begin(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath) -> Result<Option<Self>, Error> {
        let Some((actor, _)) = plan(host, state, catalog, entry, &at)? else { return Ok(None); };
        Ok(Some(Self { stack: entry.id, path: at, actor }))
    }
    fn actor(&self) -> SeatId { self.actor }
    fn path(&self) -> &InstructionPath { &self.path }
    fn checked(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<BasicLandType>, Error> {
        let (seat, options) = plan(host, state, catalog, entry, &self.path)?
            .ok_or_else(|| invalid_state("basic land type target or controller departed"))?;
        if self.stack != entry.id || self.actor != seat {
            return Err(invalid_state("basic land type prompt no longer matches entry"));
        }
        Ok(options)
    }
    fn slot(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        let options = self.checked(host, state, catalog, entry)?;
        Ok(ChoiceSlot {
            id: SLOT.into(), min: 1, max: 1,
            options: options.into_iter().map(|basic| ChoiceValue::Option { id: basic.as_str().into() }).collect(),
        })
    }
    fn answer(self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, pilot: SeatId, selection: &Selection) -> Result<BasicLandType, Error> {
        let options = self.checked(host, state, catalog, entry)?;
        if pilot != self.actor { return Err(Error::new(ErrorCode::ForeignPilot, "Wrong basic land type chooser")); }
        let [choice] = selection.choices.as_slice() else { return Err(selection_error()); };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else { return Err(selection_error()); };
        if choice.slot != SLOT { return Err(selection_error()); }
        let parsed = BasicLandType::parse(id).ok_or_else(selection_error)?;
        if !options.contains(&parsed) { return Err(selection_error()); }
        Ok(parsed)
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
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
