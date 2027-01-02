//! Thin runtime shim forwarding state-based actions to `np-rules-sba-artifacts`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub(crate) use self::choices::SbaChoiceExt;
pub(crate) use self::pass::PassBasisExt;
pub(crate) use self::pass::SbaDestructionContinuationExt;

pub use np_rules_sba_artifacts::sba::{SbaCommit, SbaEvent, SbaProgress, SbaPublicChoice};

mod choices;
mod pass;

use super::artifacts::{AbilityKind, Catalog};
use super::attachments::ongoing_attachment_is_legal_in;
use super::events::{self, EventId, EventKind};
use super::layers::{CharacteristicFacts, CharacteristicRead};
use super::state::{AttachmentTarget, ObjectRef, SeatId, State};
use super::wire::Error;
use np_rules_sba_artifacts::callbacks::{SbaCallbacks, SbaLayerRead};

pub use choices::{CommanderZoneDecision, SbaChoice, SbaContinuation, SbaSelection};
pub use pass::{SbaDestructionContinuation, SbaPlan};

pub(crate) struct RuntimeSbaLayerRead<'a> {
    read: CharacteristicRead<'a>,
}

impl SbaLayerRead for RuntimeSbaLayerRead<'_> {
    fn match_outcome_prohibited(&self, seat: SeatId, winning: bool) -> Result<bool, Error> {
        super::layers::match_outcome_prohibited(&self.read, seat, winning)
    }

    fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.read.current(object)
    }

    fn has_active_start_your_engines(&self, object: ObjectRef) -> Result<bool, Error> {
        let Some(active) = super::layers::active_source_abilities(&self.read, object)? else {
            return Ok(false);
        };
        for ability in active.programs {
            if matches!(ability.kind, AbilityKind::StartYourEngines)
                && self.read.ability_available(object, &ability.id)?
            {
                return Ok(true);
            }
        }
        Ok(false)
    }

    fn ongoing_attachment_is_legal(&self, facts: &CharacteristicFacts) -> Result<bool, Error> {
        ongoing_attachment_is_legal_in(&self.read, facts)
    }
}

pub(crate) struct RuntimeSbaCallbacks;

impl SbaCallbacks for RuntimeSbaCallbacks {
    type LayerRead<'a>
        = RuntimeSbaLayerRead<'a>
    where
        Self: 'a;

    fn layer_read<'a>(&'a self, state: &'a State, catalog: &'a Catalog) -> Self::LayerRead<'a> {
        RuntimeSbaLayerRead {
            read: CharacteristicRead::new(state, catalog),
        }
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        super::scheduler::apnap_order(state)
    }

    fn ready_finished_dungeons(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
    ) -> Result<Vec<(SeatId, np_rules_state_data::effects::dungeon::DungeonVisit, ObjectRef)>, Error>
    {
        super::effects::dungeon::rooms::ready(catalog, state, apnap)
    }

    fn finish_dungeon(
        &self,
        catalog: &Catalog,
        state: &mut State,
        owner: SeatId,
        visit: np_rules_state_data::effects::dungeon::DungeonVisit,
        source: ObjectRef,
    ) -> Result<(), Error> {
        super::effects::dungeon::rooms::finish(&super::effects::host_rules::RuntimeEffectsRulesHost, catalog, state, owner, visit, source)
    }

    fn aura_sba_host_death(
        &self,
        state: &State,
        catalog: &Catalog,
        aura: ObjectRef,
    ) -> Option<EventId> {
        super::effects::death_returns::aura_sba_host_death(state, catalog, aura)
    }

    fn emit(&self, state: &mut State, kind: EventKind) -> Result<(), Error> {
        events::emit(state, kind).map(|_| ()).map_err(Error::from)
    }

    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<(), Error> {
        events::emit_caused(state, cause, kind)
            .map(|_| ())
            .map_err(Error::from)
    }

    fn prepare_destruction_progress(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<events::DestructionProposal>,
        companions: Vec<events::ZoneProposal>,
    ) -> Result<events::DestructionProgress, Error> {
        events::prepare_destruction_progress(state, catalog, proposals, companions)
            .map_err(Error::from)
    }

    fn prepare_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<events::ZoneProposal>,
    ) -> Result<events::ZoneProgress, Error> {
        events::prepare_zone_change(state, catalog, proposals).map_err(Error::from)
    }

    fn validate_destruction_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        held: &events::DestructionContinuation,
    ) -> Result<(), Error> {
        events::validate_destruction_continuation(state, catalog, held).map_err(Error::from)
    }

    fn resume_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        held: events::DestructionContinuation,
        selection: events::DestructionSelection,
    ) -> Result<events::DestructionProgress, Error> {
        events::resume_destruction(state, catalog, held, selection).map_err(Error::from)
    }

    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: events::ZoneDraft,
    ) -> Result<Vec<events::ZoneArrival>, Error> {
        events::commit_zone_change(state, catalog, draft).map_err(Error::from)
    }

    fn commit_destructions(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: events::DestructionDraft,
    ) -> Result<events::DestructionOutcome, Error> {
        events::commit_destructions(state, catalog, draft).map_err(Error::from)
    }

    fn start_player_speed(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        events::player_speed::start(state, seat).map_err(Error::from)
    }

    fn detach(&self, state: &mut State, object: ObjectRef) -> Result<Option<AttachmentTarget>, Error> {
        state.detach(object).map_err(Error::from)
    }
}

pub fn prepare(catalog: &Catalog, state: &State, apnap: &[SeatId]) -> Result<SbaProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = super::profile::scope("sba.prepare");
    np_rules_sba_artifacts::sba::prepare(&RuntimeSbaCallbacks, catalog, state, apnap)
}

pub fn choice(continuation: &SbaContinuation) -> &SbaChoice {
    np_rules_sba_artifacts::sba::choice(continuation)
}

pub fn validate_continuation(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaContinuation,
) -> Result<(), Error> {
    np_rules_sba_artifacts::sba::validate_continuation(
        &RuntimeSbaCallbacks,
        catalog,
        state,
        apnap,
        continuation,
    )
}

pub fn resume(
    catalog: &Catalog,
    state: &mut State,
    apnap: &[SeatId],
    continuation: SbaContinuation,
    selection: SbaSelection,
) -> Result<SbaProgress, Error> {
    np_rules_sba_artifacts::sba::resume(
        &RuntimeSbaCallbacks,
        catalog,
        state,
        apnap,
        continuation,
        selection,
    )
}

pub fn destruction_choice(continuation: &SbaDestructionContinuation) -> &events::DestructionChoice {
    np_rules_sba_artifacts::sba::destruction_choice(continuation)
}

pub fn validate_destruction_continuation(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaDestructionContinuation,
) -> Result<(), Error> {
    np_rules_sba_artifacts::sba::validate_destruction_continuation(
        &RuntimeSbaCallbacks,
        catalog,
        state,
        apnap,
        continuation,
    )
}

pub fn resume_destruction(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: SbaDestructionContinuation,
    selection: events::DestructionSelection,
) -> Result<SbaProgress, Error> {
    np_rules_sba_artifacts::sba::resume_destruction(
        &RuntimeSbaCallbacks,
        catalog,
        state,
        apnap,
        continuation,
        selection,
    )
}

pub fn commit(catalog: &Catalog, state: &mut State, plan: SbaPlan) -> Result<SbaCommit, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = super::profile::scope("sba.commit");
    np_rules_sba_artifacts::sba::commit(&RuntimeSbaCallbacks, catalog, state, plan)
}

/// Compatibility for the v1 native pending commander decision. The original
/// valid response still enters the same pass and canonical zone writer.
pub fn complete_commander_zone(
    catalog: &Catalog,
    state: &mut State,
    apnap: &[SeatId],
    request: CommanderZoneDecision,
    move_to_command: bool,
) -> Result<SbaCommit, Error> {
    np_rules_sba_artifacts::sba::complete_commander_zone(
        &RuntimeSbaCallbacks,
        catalog,
        state,
        apnap,
        request,
        move_to_command,
    )
}
