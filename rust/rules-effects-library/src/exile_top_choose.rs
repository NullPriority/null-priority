//! Controller chosen-impulse exile helper (`Operation::ExileTopAndChooseForPlay`).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::exile_top_choose::ChooseExiledForPlayRequest;

use std::collections::{BTreeMap, BTreeSet};

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::ImpulseDuration;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{ZoneArrival, ZoneProposal};
use crate::host::DepartureDemand;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use crate::compat::{completed, effect_error, invalid_state, pending_effect};
use crate::host::{EffectProgress, EffectsLibraryHost, ZoneProgress};

pub const EXILE_TOP_CHOOSE_SLOT: &str = "exile_top_choose_play";

pub trait ChooseExiledForPlayRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self) -> Result<ChoiceSlot, Error>;
}

impl ChooseExiledForPlayRequestExt for ChooseExiledForPlayRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "exile-top chosen-play continuation lost its resolving controller",
            ));
        }
        if !state.player(self.actor).is_ok_and(|seat| seat.in_game) {
            return Err(invalid_state(
                "exile-top chosen-play continuation lost its active controller",
            ));
        }
        if self.arrivals.is_empty() {
            return Err(invalid_state(
                "exile-top chosen-play continuation has no exiled candidates",
            ));
        }
        let mut seen = BTreeSet::new();
        for arrival in &self.arrivals {
            if !seen.insert(arrival.object) {
                return Err(invalid_state(
                    "exile-top chosen-play continuation repeats an exiled incarnation",
                ));
            }
            if arrival.destination != Zone::Exile {
                return Err(invalid_state(
                    "exile-top chosen-play candidate did not enter exile",
                ));
            }
            let card = state
                .object(arrival.object)
                .map_err(|error| effect_error(entry, error))?;
            if card.zone != Zone::Exile || card.owner != self.actor || card.face_down {
                return Err(invalid_state(
                    "exile-top chosen-play candidate is no longer face-up in its owner's exile zone",
                ));
            }
        }
        Ok(())
    }
    fn slot(&self) -> Result<ChoiceSlot, Error> {
        if self.arrivals.is_empty() {
            return Err(invalid_state(
                "exile-top chosen-play choice requires at least one candidate",
            ));
        }
        Ok(ChoiceSlot {
            id: EXILE_TOP_CHOOSE_SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .arrivals
                .iter()
                .map(|arrival| ChoiceValue::Target {
                    target: Target::Object {
                        object: arrival.object,
                    },
                })
                .collect(),
        })
    }
}

fn selection_error(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

pub fn decode_choice(
    arrivals: &[ZoneArrival],
    selection: &Selection,
) -> Result<ZoneArrival, Error> {
    if selection.choices.len() != 1 || selection.choices[0].slot != EXILE_TOP_CHOOSE_SLOT {
        return Err(selection_error(
            "expected exactly one exile_top_choose_play choice slot",
        ));
    }
    let [ChoiceValue::Target {
        target: Target::Object { object },
    }] = selection.choices[0].values.as_slice()
    else {
        return Err(selection_error(
            "expected exactly one exiled card object selection",
        ));
    };
    arrivals
        .iter()
        .find(|arrival| arrival.object == *object)
        .cloned()
        .ok_or_else(|| selection_error("selected card is not among the exiled candidates"))
}

fn grant_exile_play_permission(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    entry: &StackEntry,
    actor: SeatId,
    duration: ImpulseDuration,
    arrival: &ZoneArrival,
) -> Result<(), Error> {
    let proof = host
        .publish_face_up_exile_with_duration(
            state,
            actor,
            std::slice::from_ref(arrival),
            host.effect_cause(entry),
            PermittedPlayPrice::Printed,
            PlayPermissionDuration::from_impulse_duration(duration),
        )
        .map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        host.bank_play_permissions(state, &proof)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

/// Execute `Operation::ExileTopAndChooseForPlay { count, duration }`.
pub fn execute_exile_top_and_choose_for_play(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: u16,
    duration: ImpulseDuration,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "exile_top_and_choose_for_play requires artifact schema 6",
        ));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let cards = state
        .scry_candidates(actor, usize::from(count))
        .map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(completed(false));
    }
    let demands: BTreeMap<_, _> = cards
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) = host
        .prepare_zone_change(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "face-up exile encountered an unrepresented destination choice",
        ));
    };
    let arrivals = host
        .commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    let exiled: Vec<ZoneArrival> = arrivals
        .into_iter()
        .filter(|arrival| {
            arrival.destination == Zone::Exile
                && state
                    .object(arrival.object)
                    .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
        })
        .collect();
    if exiled.is_empty() {
        return Ok(completed(false));
    }
    if exiled.len() == 1 {
        grant_exile_play_permission(host, state, entry, actor, duration, &exiled[0])?;
        return Ok(completed(true));
    }
    let request = ChooseExiledForPlayRequest {
        actor,
        duration,
        arrivals: exiled,
        path: path.clone(),
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::ChooseExiledForPlay { request },
    ))
}

/// Resume a suspended `PendingInstruction::ChooseExiledForPlay` choice.
pub fn resume_exile_top_and_choose_for_play(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: ChooseExiledForPlayRequest,
    selection: &Selection,
    pilot: SeatId,
) -> Result<EffectProgress, Error> {
    if pilot != request.actor() {
        return Err(Error::new(
            ErrorCode::ForeignPilot,
            "exile-top chosen-play reply belongs to another pilot",
        ));
    }
    request.validate(state, entry)?;
    let chosen = decode_choice(&request.arrivals, selection)?;
    grant_exile_play_permission(host, state, entry, request.actor, request.duration, &chosen)?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    // Full integration tests live in rules-runtime/src/game/effects/exile_top_choose.rs.
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_zero_cards_skips() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_one_card_grants_immediately() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_two_cards_suspends_and_grants_only_chosen() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_rejects_foreign_pilot_and_invalid_selection() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_request_serde_round_trip() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_top_choose_rejects_schema_below_6() {}
}
