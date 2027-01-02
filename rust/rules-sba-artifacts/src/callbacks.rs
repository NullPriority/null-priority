//! Callback traits decoupling `np-rules-sba-artifacts` from higher runtime modules.

use np_game_catalog::artifacts::Catalog;
use np_game_catalog::wire::Error;
use np_rules_events_departures::events::destruction_regeneration::{
    DestructionDraft, DestructionOutcome, DestructionProgress,
};
use np_rules_events_zones::events::zone::{ZoneDraft, ZoneProgress};
use np_rules_state_data::effects::dungeon::DungeonVisit;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionContinuation, DestructionProposal, DestructionSelection,
};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneProposal};
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{AttachmentTarget, ObjectRef, SeatId, State};

/// Cached characteristic reader scoped to a single SBA `capture` pass.
pub trait SbaLayerRead {
    fn match_outcome_prohibited(&self, seat: SeatId, winning: bool) -> Result<bool, Error>;
    fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn has_active_start_your_engines(&self, object: ObjectRef) -> Result<bool, Error>;
    fn ongoing_attachment_is_legal(&self, facts: &CharacteristicFacts) -> Result<bool, Error>;
}

/// Host adapter for upward runtime calls made by state-based actions.
pub trait SbaCallbacks {
    type LayerRead<'a>: SbaLayerRead
    where
        Self: 'a;

    // --- Layers & attachments ---
    fn layer_read<'a>(&'a self, state: &'a State, catalog: &'a Catalog) -> Self::LayerRead<'a>;

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;

    // --- Effects ---
    fn ready_finished_dungeons(
        &self,
        catalog: &Catalog,
        state: &State,
        apnap: &[SeatId],
    ) -> Result<Vec<(SeatId, DungeonVisit, ObjectRef)>, Error>;
    fn finish_dungeon(
        &self,
        catalog: &Catalog,
        state: &mut State,
        owner: SeatId,
        visit: DungeonVisit,
        source: ObjectRef,
    ) -> Result<(), Error>;
    fn aura_sba_host_death(
        &self,
        state: &State,
        catalog: &Catalog,
        aura: ObjectRef,
    ) -> Option<EventId>;

    // --- Events ---
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<(), Error>;
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<(), Error>;
    fn prepare_destruction_progress(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DestructionProposal>,
        companions: Vec<ZoneProposal>,
    ) -> Result<DestructionProgress, Error>;
    fn prepare_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, Error>;
    fn validate_destruction_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        held: &DestructionContinuation,
    ) -> Result<(), Error>;
    fn resume_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        held: DestructionContinuation,
        selection: DestructionSelection,
    ) -> Result<DestructionProgress, Error>;
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn commit_destructions(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DestructionDraft,
    ) -> Result<DestructionOutcome, Error>;
    fn start_player_speed(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;

    // --- State runtime mutations ---
    fn detach(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<Option<AttachmentTarget>, Error>;
}
