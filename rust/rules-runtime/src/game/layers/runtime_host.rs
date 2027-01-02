//! Zero-sized host adapter wiring `np-rules-layers` back into `np-rules-native`.

use np_rules_layers::host::{AttachmentLink, LayerHost};

use crate::game::{
    artifacts::{CardFaceDefinition, Catalog},
    attachments,
    combat::{self, BlockAssignment, CombatStateExt as _},
    events,
    layers::SourceContinuityHistory,
    scheduler,
    state::{
        ExileLink, ExileLinkLifetime, ObjectRef, SeatId, State, StateError,
        StateExileLinksExt as _, StateExileLinksPureExt as _, StateExt as _,
        StateObjectFormsExt as _, StateObjectFormsPureExt as _, StatePlayPermissionsExt as _,
        StatePlayPermissionsPureExt as _, StatePreparationExt as _, StatePureExt as _,
    },
    wire::Error,
};
use np_rules_state_data::state::ExileDesignation;

pub(crate) struct RuntimeLayerHost;

impl LayerHost for RuntimeLayerHost {
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error> {
        Ok(attachments::current_object_attachment(state, source)?.map(|a| AttachmentLink {
            source: a.source,
            recipient: a.recipient,
            timestamp: a.timestamp,
            effect: a.effect,
        }))
    }

    fn attack_recipient(
        &self,
        state: &State,
        attacker: ObjectRef,
    ) -> Option<np_rules_state_data::combat::AttackRecipient> {
        combat::attack_recipient(state, attacker)
    }

    fn attack_scope_receipt(&self, state: &State) -> Option<events::EventId> {
        combat::attack_scope_receipt(state)
    }

    fn event_turn_sequence(&self, state: &State, id: events::EventId) -> Option<u64> {
        events::event_time(state, id).map(|t| t.turn_sequence)
    }

    fn event_change_players(&self, state: &State, id: events::EventId) -> Vec<SeatId> {
        events::event_changes(state, id)
            .map(|c| c.players)
            .unwrap_or_default()
    }

    fn crime_actors_in_turn(&self, state: &State, turn_sequence: u64) -> Vec<SeatId> {
        events::crime_events_in_turn(state, turn_sequence, None)
            .into_iter()
            .map(|r| r.actor)
            .collect()
    }

    fn has_committed_crime_in_turn(
        &self,
        state: &State,
        turn_sequence: u64,
        actor: SeatId,
    ) -> bool {
        events::has_committed_crime_in_turn(state, turn_sequence, actor)
    }

    fn controller_created_token_this_turn(&self, state: &State, creator: SeatId) -> bool {
        events::controller_created_token_this_turn(state, creator)
    }

    fn controller_tokens_created_this_turn(
        &self,
        state: &State,
        creator: SeatId,
    ) -> Result<i64, Error> {
        events::controller_tokens_created_this_turn(state, creator).map_err(Into::into)
    }

    fn suspend_creature_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        receipt: events::EventId,
    ) -> Result<Option<(events::EventId, ObjectRef, SeatId)>, Error> {
        scheduler::child_cast::suspend_creature_cast(state, catalog, receipt)
    }

    fn start_source_continuity(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<SourceContinuityHistory, StateError> {
        state.start_source_continuity(object)
    }

    fn next_timestamp(&self, state: &mut State) -> Result<u64, StateError> {
        state.next_timestamp()
    }

    fn paid_prepared_inset<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        actor: SeatId,
        source: ObjectRef,
    ) -> Option<&'a CardFaceDefinition> {
        state.paid_prepared_inset(catalog, actor, source)
    }

    fn exile_designation(&self, state: &State, object: ObjectRef) -> Option<ExileDesignation> {
        state.exile_designation(object)
    }

    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_suspended(actor, object)
    }

    fn has_live_foretold(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_foretold(actor, object)
    }

    fn linked_exile_return_targets(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<(ObjectRef, SeatId)> {
        state.linked_exile_return_targets(source, lifetime)
    }

    fn linked_exile_return_targets_checked(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ObjectRef, SeatId)>, StateError> {
        state.linked_exile_return_targets_checked(source, lifetime)
    }

    fn return_linked_exiled_links(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        state.return_linked_exiled_links(source, lifetime)
    }

    fn has_completed_dungeon(&self, state: &State, seat: SeatId) -> bool {
        state.dungeon_journey(seat).is_some_and(|j| j.completed > 0)
    }

    fn effective_blocks(&self, state: &State) -> Vec<BlockAssignment> {
        state.combat().effective_blocks()
    }
}
