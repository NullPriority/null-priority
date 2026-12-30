//! The optional, non-targeted pairing choice of a resolving soulbond ability.

use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::events::{self, EventId};
use crate::game::layers::{self, CharacteristicRead};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

const SLOT: &str = "soulbond_partner";
const DECLINE: &str = "decline";

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SoulbondRequest {
    controller: SeatId,
    cause: EventId,
    source: ObjectRef,
    candidates: Vec<ObjectRef>,
}

impl SoulbondRequest {
    pub(super) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<Self>, Error> {
        let entered = events::bound_soulbond_entry(state, entry)
            .map_err(|error| effect_error(entry, error))?;
        let cause = entry
            .trigger_occurrence
            .and_then(|receipt| receipt.discovery)
            .ok_or_else(|| invalid_state("soulbond lost its actual discovery event"))?;
        let source = entry
            .object
            .source
            .ok_or_else(|| invalid_state("soulbond lost its original source"))?;
        let controller = entry.object.controller;
        let read = CharacteristicRead::new(state, catalog);
        let mut candidates = layers::soulbond_candidates(&read, source, controller, entered)?;
        candidates.sort_unstable();
        Ok((!candidates.is_empty()).then_some(Self {
            controller,
            cause,
            source,
            candidates,
        }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.controller
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if Self::prepare(state, catalog, entry)?.as_ref() != Some(self) {
            return Err(invalid_state(
                "soulbond offer differs from its current occurrence",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self) -> ChoiceSlot {
        let options = self
            .candidates
            .iter()
            .map(|&object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .chain(std::iter::once(ChoiceValue::Option { id: DECLINE.into() }))
            .collect();
        ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options,
        }
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<bool, Error> {
        self.validate(state, catalog, entry)?;
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Select one offered soulbond answer",
            )
        };
        if actor != self.controller {
            return Err(invalid());
        }
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        let [value] = choice.values.as_slice() else {
            return Err(invalid());
        };
        if choice.slot != SLOT {
            return Err(invalid());
        }
        let partner = match value {
            ChoiceValue::Option { id } if id == DECLINE => return Ok(false),
            ChoiceValue::Target {
                target: Target::Object { object },
            } if self.candidates.binary_search(object).is_ok() => *object,
            _ => return Err(invalid()),
        };
        let read = CharacteristicRead::new(state, catalog);
        let prepared = layers::prepare_soulbond(&read, self.source, partner, actor)?;
        let pair = state.commit_soulbond(catalog, prepared)?;
        events::publish_soulbond(state, pair, self.cause)
            .map_err(|error| effect_error(entry, error))?;
        Ok(true)
    }
}
