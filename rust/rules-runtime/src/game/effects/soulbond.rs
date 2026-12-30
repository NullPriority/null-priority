//! The optional, non-targeted pairing choice of a resolving soulbond ability.

use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::events::{self, EventId};
use crate::game::layers::{self, CharacteristicRead};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ControlHistoryMode, ObjectRef, SeatId, State, Zone};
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
        if !entry.targets_checked {
            return Err(invalid_state(
                "soulbond has not passed resolution preflight",
            ));
        }
        if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
            return Err(invalid_state(
                "soulbond requires current continuity rules",
            ));
        }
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
        candidates.dedup();
        if candidates.iter().any(|candidate| candidate.id == source.id) {
            return Err(invalid_state(
                "soulbond cannot offer its source as its own partner",
            ));
        }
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

/// Fail-closed check that `candidate` is still an eligible, unpaired creature
/// controlled by `controller` that can legally pair with `source` (CR 702.95a).
#[allow(dead_code)]
pub(crate) fn candidate_still_unpaired(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    candidate: ObjectRef,
) -> Result<bool, Error> {
    if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
        return Err(invalid_state(
            "soulbond unpaired check requires continuity rules",
        ));
    }
    if source.id == candidate.id {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog);
    Ok(!layers::soulbond_candidates(&read, source, controller, Some(candidate))?.is_empty())
}

/// Fail-closed continuity verification for an already-formed `SoulbondPair`.
/// Returns `Err` if continuity rules are inactive or a member lacks its
/// recorded `SourceContinuityHistory`; returns `Ok(false)` if control, zone,
/// phasing, or controller survival broke the pairing (CR 702.95e).
#[allow(dead_code)]
pub(crate) fn pair_still_continuous(
    state: &State,
    pair: &layers::SoulbondPair,
) -> Result<bool, Error> {
    if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
        return Err(invalid_state(
            "soulbond continuity check requires continuity rules",
        ));
    }
    if !state.player(pair.controller)?.in_game {
        return Ok(false);
    }
    for member in pair.members() {
        let Ok(card) = state.object(member.object) else {
            return Ok(false);
        };
        if card.zone != Zone::Battlefield
            || card.phased_out
            || card.controller != pair.controller
        {
            return Ok(false);
        }
        let history = card.source_continuity.ok_or_else(|| {
            invalid_state("retained soulbond member lacks continuity history")
        })?;
        if !history.control_continues(member.history) {
            return Ok(false);
        }
    }
    Ok(true)
}
