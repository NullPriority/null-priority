//! The optional, non-targeted pairing choice of a resolving soulbond ability.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::soulbond::{SoulbondRequest};

use super::{effect_error, invalid_state};
use crate::artifacts::Catalog;
use crate::host::EffectsPermanentsHost;
use crate::scheduler::StackEntry;
use crate::state::{ControlHistoryMode, ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

const SLOT: &str = "soulbond_partner";
const DECLINE: &str = "decline";


pub trait SoulbondRequestExt: Sized {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self) -> ChoiceSlot;
    fn resume(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<bool, Error>;
}

impl SoulbondRequestExt for SoulbondRequest {
    fn prepare(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<Self>, Error> {
        if !entry.targets_checked { return Err(invalid_state("soulbond has not passed resolution preflight")); }
        if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
            return Err(invalid_state("soulbond requires current continuity rules"));
        }
        let entered = host.bound_soulbond_entry(state, entry).map_err(|e| effect_error(entry, e))?;
        let cause = entry.trigger_occurrence.and_then(|r| r.discovery).ok_or_else(|| invalid_state("soulbond lost its actual discovery event"))?;
        let source = entry.object.source.ok_or_else(|| invalid_state("soulbond lost its original source"))?;
        let controller = entry.object.controller;
        let mut candidates = host.soulbond_candidates(state, catalog, source, controller, entered)?;
        candidates.sort_unstable();
        candidates.dedup();
        if candidates.iter().any(|c| c.id == source.id) { return Err(invalid_state("soulbond cannot offer its source as its own partner")); }
        Ok((!candidates.is_empty()).then_some(Self { controller, cause, source, candidates }))
    }
    fn actor(&self) -> SeatId { self.controller }
    fn validate(&self, host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        if Self::prepare(host, state, catalog, entry)?.as_ref() != Some(self) {
            return Err(invalid_state("soulbond offer differs from its current occurrence"));
        }
        Ok(())
    }
    fn slot(&self) -> ChoiceSlot {
        let options = self.candidates.iter().map(|&object| ChoiceValue::Target { target: Target::Object { object } })
            .chain(std::iter::once(ChoiceValue::Option { id: DECLINE.into() })).collect();
        ChoiceSlot { id: SLOT.into(), min: 1, max: 1, options }
    }
    fn resume(self, host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &Selection, actor: SeatId) -> Result<bool, Error> {
        self.validate(host, state, catalog, entry)?;
        let invalid = || Error::new(ErrorCode::InvalidSelection, "Select one offered soulbond answer");
        if actor != self.controller { return Err(invalid()); }
        let [choice] = selection.choices.as_slice() else { return Err(invalid()); };
        let [value] = choice.values.as_slice() else { return Err(invalid()); };
        if choice.slot != SLOT { return Err(invalid()); }
        let partner = match value {
            ChoiceValue::Option { id } if id == DECLINE => return Ok(false),
            ChoiceValue::Target { target: Target::Object { object } } if self.candidates.binary_search(object).is_ok() => *object,
            _ => return Err(invalid()),
        };
        let pair = host.commit_soulbond(state, catalog, self.source, partner, actor)?;
        host.publish_soulbond(state, pair, self.cause).map_err(|e| effect_error(entry, e))?;
        Ok(true)
    }
}

pub fn candidate_still_unpaired(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, source: ObjectRef, controller: SeatId, candidate: ObjectRef) -> Result<bool, Error> {
    if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
        return Err(invalid_state("soulbond unpaired check requires continuity rules"));
    }
    if source.id == candidate.id { return Ok(false); }
    Ok(!host.soulbond_candidates(state, catalog, source, controller, Some(candidate))?.is_empty())
}

/// Fail-closed continuity verification for an already-formed `SoulbondPair`.
/// Returns `Err` if continuity rules are inactive or a member lacks its
/// recorded `SourceContinuityHistory`; returns `Ok(false)` if control, zone,
/// phasing, or controller survival broke the pairing (CR 702.95e).
#[allow(dead_code)]
pub fn pair_still_continuous(
    state: &State,
    pair: &crate::layers::SoulbondPair,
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
