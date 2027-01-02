//! Copiable base and face-down status of exact object occurrences.

use crate::ext_prelude::*;
pub use np_game_state::object_forms::{CopiedTokenForm, SyntheticTokenForm, RoomDoorTransition, SharedTypeDoors, FaceDownForm, FaceDownMetadata};

use std::collections::BTreeSet;

use crate::host::{
    PermanentStatusChange, PhaseStatusUpdate, PreparedSoulbond, SourceTransition,
    departure, event_at, event_journal, scheduler_stack,
};
use np_rules_state_data::artifacts::instruction::TokenCopyException;
use np_rules_state_data::artifacts::{CardDefinition, CardLayout, ManaColor, ManaCost};
use np_rules_state_data::events::{EventId, EventKind};
use np_rules_state_data::layers::{
    PermanentStatuses, PhaseReturn, PhasingRecord, SoulbondPair, SourceContinuityHistory,
};
use serde::{Deserialize, Deserializer, Serialize};

use super::{
    Card, CardId, CardType, Catalog, ObjectKind, ObjectRef, SeatId, State, StateError, Zone,
};

pub use np_game_types::object::{FaceState, RoomDoor};

pub(super) fn is_permanent_definition(definition: &CardDefinition) -> bool {
    definition.card_types.iter().any(|kind| {
        matches!(
            kind,
            CardType::Land
                | CardType::Creature
                | CardType::Artifact
                | CardType::Enchantment
                | CardType::Planeswalker
                | CardType::Battle
        )
    })
}

pub(super) fn deserialize_soulbond_pairs<'de, D>(
    deserializer: D,
) -> Result<Option<Vec<SoulbondPair>>, D::Error>
where
    D: Deserializer<'de>,
{
    Vec::deserialize(deserializer).map(Some)
}

pub trait StateObjectFormsPureExt: Sized {
    fn set_world_supertype_timestamp(&mut self, object: ObjectRef, timestamp: u64) -> Result<(), StateError>;
    fn clear_world_supertype_timestamp(&mut self, object: ObjectRef) -> Result<(), StateError>;
    fn validate_permanent_status_state(&self, card: &Card) -> Result<(), StateError>;
    fn remove_soulbond_pairs(&mut self, expired: &[SoulbondPair]);
    fn forget_soulbond_member(&mut self, object: ObjectRef);
    fn set_battle_protector(&mut self, catalog: &Catalog, object: ObjectRef, protector: SeatId) -> Result<(), StateError>;
    fn start_source_continuity(&mut self, object: ObjectRef) -> Result<SourceContinuityHistory, StateError>;
    fn validate_phase_record(&self, object: ObjectRef, record: PhasingRecord) -> Result<(), StateError>;
    fn validate_phasing_and_continuity(&self, card: &Card) -> Result<(), StateError>;
    fn face_state(&self, occurrence: ObjectRef) -> Option<FaceState>;
    fn is_transformed(&self, occurrence: ObjectRef) -> bool;
    fn transformed_timestamp(&self, occurrence: ObjectRef) -> Option<u64>;
    fn change_transform_face(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError>;
    fn install_transformed_entry(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<(), StateError>;
    fn install_room_entry(&mut self, catalog: &Catalog, object: ObjectRef, initial: Option<RoomDoor>) -> Result<(), StateError>;
    fn unlock_room_door(&mut self, object: ObjectRef, actor: SeatId, door: RoomDoor) -> Result<RoomDoorTransition, StateError>;
    fn saga_final_chapter(&self, occurrence: ObjectRef) -> Option<u32>;
    fn saga_lore_counters(&self, occurrence: ObjectRef) -> u32;
    fn saga_is_at_final_chapter(&self, occurrence: ObjectRef) -> bool;
    fn set_saga_final_chapter(&mut self, catalog: &Catalog, occurrence: ObjectRef, final_chapter: u32) -> Result<(), StateError>;
    fn clear_saga_final_chapter(&mut self, occurrence: ObjectRef) -> Result<(), StateError>;
    fn validate_saga_state(&self, catalog: &Catalog, card: &Card, definition: &CardDefinition) -> Result<(), StateError>;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn create_synthetic_army_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, subtype: String) -> Result<ObjectRef, StateError>;
    fn create_synthetic_incubator_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef) -> Result<ObjectRef, StateError>;
    fn create_copied_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, form: CopiedTokenForm) -> Result<ObjectRef, StateError>;
    fn copy_departed_squad_source(&mut self, catalog: &Catalog, controller: SeatId, source: ObjectRef, entry: EventId) -> Result<ObjectRef, StateError>;
    fn create_token_copy_of_permanent(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError>;
    fn create_token_copy_of_permanent_with_exception(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
        exception: Option<TokenCopyException>,
    ) -> Result<ObjectRef, StateError>;
    fn create_cipher_copy(&mut self, actor: SeatId, original: ObjectRef) -> Result<ObjectRef, StateError>;
    fn validate_face_down_entry(&self, catalog: &Catalog, card: &Card, form: FaceDownForm, turn_face_up_cost: Option<ManaCost>) -> Result<FaceDownMetadata, StateError>;
    fn install_disguised_stack_face(&mut self, arrival: ObjectRef, actor: SeatId) -> Result<(), StateError>;
    fn install_face_down_form(&mut self, catalog: &Catalog, arrival: ObjectRef, form: FaceDownForm, turn_face_up_cost: Option<ManaCost>) -> Result<FaceDownMetadata, StateError>;
    fn set_face_down_form_for_test(&mut self, occurrence: ObjectRef, form: Option<FaceDownForm>) -> Result<(), StateError>;
    fn validate_face_down_turn_face_up(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        form: FaceDownForm,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<(), StateError>;
    fn install_face_down_manifest(&mut self, arrival: ObjectRef) -> Result<(), StateError>;
    fn bind_manifest_receipt(&mut self, arrival: ObjectRef, event: EventId) -> Result<(), StateError>;
    fn printed_manifest_price(catalog: &Catalog, card: &Card) -> Option<ManaCost>;
    fn manifest_origin(&self, reference: ObjectRef) -> Option<EventId>;
    fn manifest_receipt_matches(&self, card: &Card, id: EventId, initial: Option<SeatId>) -> bool;
    fn manifest_receipt_for(&self, reference: ObjectRef, owner: SeatId, id: EventId, initial: Option<SeatId>) -> bool;
    fn valid_synthetic_form(&self, catalog: &Catalog, definition: &CardId, form: Option<&CopiedTokenForm>) -> bool;
    fn valid_synthetic_token_form(&self, catalog: &Catalog, definition: &CardId, form: &SyntheticTokenForm) -> bool;
    fn provenance_definition(&self, source: ObjectRef) -> Option<&CardId>;
}

pub trait StateObjectFormsExt: StateObjectFormsPureExt {
    fn commit_permanent_status_change(&mut self, object: ObjectRef, change: PermanentStatusChange) -> Result<PermanentStatuses, StateError>;
    fn commit_soulbond(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, prepared: PreparedSoulbond) -> Result<SoulbondPair, StateError>;
    fn reconcile_soulbond(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<Vec<SoulbondPair>, StateError>;
    fn validate_retained_soulbond(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError>;
    fn apply_phase_status_updates(&mut self, host: &impl crate::host::StateHost, updates: &[PhaseStatusUpdate]) -> Result<(), StateError>;
    fn flip_permanent(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, occurrence: ObjectRef) -> Result<bool, StateError>;
    fn transform_object(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError>;
    fn transform_cohort(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, members: &[ObjectRef]) -> Result<(), StateError>;
    fn transform_object_if_untransformed_since(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        occurrence: ObjectRef,
        ability_timestamp: u64,
    ) -> Result<Option<FaceState>, StateError>;
    fn install_declared_back_face(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), StateError>;
    fn validate_face_state(&self, host: &impl crate::host::StateHost, catalog: &Catalog, card: &Card) -> Result<(), StateError>;
    fn create_copy_of_object(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        zone: Zone,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError>;
    fn turn_face_down_face_up(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<FaceDownForm, StateError>;
    fn face_up_special_action_price(&self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost>;
    fn turn_disguise_face_up(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Result<(), np_rules_state_data::wire::Error>;
    fn manifest_turn_price(&self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost>;
    fn turn_manifest_face_up(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError>;
    fn validate_manifest_turns(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_face_down_form(&self, host: &impl crate::host::StateHost, catalog: &Catalog, card: &Card) -> Result<(), StateError>;
}

impl StateObjectFormsPureExt for State {
    fn set_world_supertype_timestamp(&mut self, object: ObjectRef, timestamp: u64) -> Result<(), StateError> {
        let current = self.require_present_permanent(
            object,
            "world supertype timestamp requires a present battlefield occurrence",
        )?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority
            || current.face_down
            || timestamp == 0
            || timestamp > self.timestamp
            || (current.legacy_identity.is_none() && timestamp < current.timestamp)
        {
            return Err(StateError::InvalidMutation("world supertype timestamp is outside this occurrence's clock"));
        }
        self.object_mut(object)?.world_supertype_timestamp = Some(timestamp);
        Ok(())
    }
    fn clear_world_supertype_timestamp(&mut self, object: ObjectRef) -> Result<(), StateError> {
        self.require_present_permanent(
            object,
            "world supertype timestamp requires a present battlefield occurrence",
        )?;
        self.object_mut(object)?.world_supertype_timestamp = None;
        Ok(())
    }
    fn validate_permanent_status_state(&self, card: &Card) -> Result<(), StateError> {
        if (card.world_supertype_timestamp.is_some() || !card.permanent_statuses.is_empty())
            && (self.rules_profile().edition() != super::RulesEdition::StateAuthority
                || card.zone != Zone::Battlefield
                || card.world_supertype_timestamp.is_some_and(|stamp| {
                    card.face_down
                        || stamp == 0
                        || stamp > self.timestamp
                        || (card.legacy_identity.is_none() && stamp < card.timestamp)
                })
                || card.permanent_statuses.validate().is_err())
        {
            return Err(StateError::InvalidSnapshot("invalid retained permanent status"));
        }
        Ok(())
    }
    fn remove_soulbond_pairs(&mut self, expired: &[SoulbondPair]) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            let ids: BTreeSet<_> = expired.iter().map(|pair| pair.id).collect();
            pairs.retain(|pair| !ids.contains(&pair.id));
        }
    }
    fn forget_soulbond_member(&mut self, object: ObjectRef) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            pairs.retain(|pair| pair.partner(object).is_none());
        }
    }
    fn set_battle_protector(&mut self, catalog: &Catalog, object: ObjectRef, protector: SeatId) -> Result<(), StateError> {
        let current = self.require_present_permanent(
            object,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        self.require_live_seat(
            protector,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        if catalog.schema_version() < 6
            || current.face_down
            || current.face_state != FaceState::Front
            || protector == current.controller
            || !catalog
                .card(&current.definition)
                .is_some_and(|card| card.has_type(CardType::Battle))
        {
            return Err(StateError::InvalidMutation("Battle protector requires the current Battle and an eligible opponent"));
        }
        self.object_mut(object)?.battle_protector = Some(protector);
        Ok(())
    }
    fn start_source_continuity(&mut self, object: ObjectRef) -> Result<SourceContinuityHistory, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
        {
            return Err(StateError::Unsupported("source continuity needs its active control rule mode"));
        }
        self.require_present_permanent(
            object,
            "source continuity needs a present battlefield occurrence",
        )?;
        let card = self.object_mut(object).expect("checked permanent");
        Ok(*card
            .source_continuity
            .get_or_insert_with(SourceContinuityHistory::default))
    }
    fn validate_phase_record(&self, object: ObjectRef, record: PhasingRecord) -> Result<(), StateError> {
        record
            .validate()
            .map_err(|_| StateError::InvalidSnapshot("invalid phasing return shape"))?;
        self.player(record.return_seat)?;
        match record.remembered_attachment {
            Some(super::AttachmentTarget::Object(host))
                if host == object || !self.recognized_incarnation(host) =>
            {
                return Err(StateError::InvalidSnapshot("phasing attachment occurrence is unknown"));
            }
            Some(super::AttachmentTarget::Player(seat)) => {
                self.player(seat)?;
            }
            _ => {}
        }
        let source = match record.return_rule {
            PhaseReturn::WhileSourceControlled {
                source, controller, ..
            } => {
                self.player(controller)?;
                Some(source)
            }
            PhaseReturn::UntilSourceLeaves { source, .. } => Some(source),
            _ => None,
        };
        if source.is_some_and(|source| !self.recognized_incarnation(source)) {
            return Err(StateError::InvalidSnapshot("phasing return source occurrence is unknown"));
        }
        Ok(())
    }
    fn validate_phasing_and_continuity(&self, card: &Card) -> Result<(), StateError> {
        if card.phased_out != card.phasing_record.is_some() {
            return Err(StateError::InvalidSnapshot("phased status conflicts with its return record"));
        }
        if let Some(record) = card.phasing_record {
            if self.rules_profile().layers_modes().phasing.is_none()
                || card.zone != Zone::Battlefield
            {
                return Err(StateError::InvalidSnapshot("phasing record is outside its admitted battlefield scope"));
            }
            self.validate_phase_record(card.reference(), record)?;
        }
        if let Some(history) = card.source_continuity {
            if self.rules_profile().state_modes().control_history
                != super::ControlHistoryMode::Continuity
                || card.zone != Zone::Battlefield
                || history.last_control_timestamp > self.timestamp
                || history.last_tap_timestamp > self.timestamp
                || history.last_phase_in_timestamp > self.timestamp
                || (history.control_epoch == 0) != (history.last_control_timestamp == 0)
            {
                return Err(StateError::InvalidSnapshot("source continuity clocks are outside their actual rules state"));
            }
        }
        Ok(())
    }
    fn face_state(&self, occurrence: ObjectRef) -> Option<FaceState> {
        let card = self.object(occurrence).ok()?;
        (!card.face_down).then_some(card.face_state())
    }
    fn is_transformed(&self, occurrence: ObjectRef) -> bool {
        self.object(occurrence).is_ok_and(|card| {
            !card.face_down && card.face_state == FaceState::Back
                && card.transformed_timestamp.is_some()
        })
    }
    fn transformed_timestamp(&self, occurrence: ObjectRef) -> Option<u64> {
        self.object(occurrence).ok()?.transformed_timestamp
    }
    fn change_transform_face(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("transforming double-faced objects require catalog schema v6 or newer"));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transform requires a phased-in battlefield permanent",
        )?;
        if card.face_down || card.kind == ObjectKind::Copy
            || catalog.card(&card.definition).is_some_and(|definition| definition.layout == CardLayout::Flip)
        {
            return Err(StateError::InvalidMutation("permanent cannot transform"));
        }
        let next_face = card.face_state.toggled();
        let stamp = self.next_timestamp()?;
        let card = self.object_mut(occurrence)?;
        card.face_state = next_face;
        card.transformed_timestamp = Some(stamp);
        if next_face == FaceState::Back {
            card.battle_protector = None;
            card.saga_final_chapter = None;
            card.world_supertype_timestamp = None;
        }
        Ok(next_face)
    }
    fn install_transformed_entry(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("transforming double-faced objects require catalog schema v6 or newer"));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transformed entry requires a fresh battlefield permanent",
        )?;
        if card.kind == ObjectKind::Copy
            || card.incarnation == 0
            || card.face_down
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
        {
            return Err(StateError::InvalidMutation("transformed entry requires a clean front-face arrival"));
        }
        let stamp = self.next_timestamp()?;
        let card = self.object_mut(occurrence)?;
        card.face_state = FaceState::Back;
        card.transformed_timestamp = Some(stamp);
        Ok(())
    }
    fn install_room_entry(&mut self, catalog: &Catalog, object: ObjectRef, initial: Option<RoomDoor>) -> Result<(), StateError> {
        let card = self.object_mut(object)?;
        if card.zone != Zone::Battlefield || card.face_down || card.unlocked_doors.is_some() {
            return Err(StateError::InvalidMutation("invalid Room battlefield arrival"));
        }
        let definition = catalog.card(&card.definition)
            .ok_or(StateError::InvalidMutation("Room definition is missing"))?;
        let names = definition.printed_room_faces()
            .ok_or(StateError::InvalidMutation("Room definition is not a shared-type split"))?;
        card.unlocked_doors = Some(SharedTypeDoors::with_initial_door(
            names.map(str::to_owned), initial, true,
        )?);
        Ok(())
    }
    fn unlock_room_door(&mut self, object: ObjectRef, actor: SeatId, door: RoomDoor) -> Result<RoomDoorTransition, StateError> {
        let card = self.object_mut(object)?;
        if card.zone != Zone::Battlefield || card.face_down || card.phased_out || card.controller != actor {
            return Err(StateError::InvalidMutation("Room unlock requires a live controlled Room"));
        }
        let doors = card.unlocked_doors.as_mut()
            .ok_or(StateError::InvalidMutation("Room unlock lacks its shared-type state"))?;
        if doors.is_unlocked(door) {
            return Err(StateError::InvalidMutation("Room door is already unlocked"));
        }
        Ok(doors.unlock_door(door))
    }
    fn saga_final_chapter(&self, occurrence: ObjectRef) -> Option<u32> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down && card.face_state == FaceState::Front)
            .then_some(card.saga_final_chapter)
            .flatten()
    }
    fn saga_lore_counters(&self, occurrence: ObjectRef) -> u32 {
        self.require_present_permanent(occurrence, "lore counters require a present permanent")
            .ok()
            .and_then(|card| card.counters.get("lore").copied())
            .unwrap_or(0)
    }
    fn saga_is_at_final_chapter(&self, occurrence: ObjectRef) -> bool {
        let Some(final_chapter) = self.saga_final_chapter(occurrence) else {
            return false;
        };
        self.require_present_permanent(occurrence, "saga requires a present permanent")
            .is_ok_and(|card| card.counters.get("lore").copied().unwrap_or(0) >= final_chapter)
    }
    fn set_saga_final_chapter(&mut self, catalog: &Catalog, occurrence: ObjectRef, final_chapter: u32) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("Saga chapter tracking requires catalog schema v6 or newer"));
        }
        if final_chapter == 0 {
            return Err(StateError::InvalidMutation("Saga final chapter must be at least 1"));
        }
        let card = self.require_present_permanent(
            occurrence,
            "Saga final chapter requires a phased-in battlefield permanent",
        )?;
        if card.face_down
            || card.face_state != FaceState::Front
            || !catalog
                .card(&card.definition)
                .is_some_and(is_saga_definition)
        {
            return Err(StateError::InvalidMutation("Saga final chapter requires a face-up Enchantment Saga"));
        }
        self.object_mut(occurrence)?.saga_final_chapter = Some(final_chapter);
        Ok(())
    }
    fn clear_saga_final_chapter(&mut self, occurrence: ObjectRef) -> Result<(), StateError> {
        self.require_present_permanent(
            occurrence,
            "Saga final chapter requires a phased-in battlefield permanent",
        )?;
        self.object_mut(occurrence)?.saga_final_chapter = None;
        Ok(())
    }
    fn validate_saga_state(&self, catalog: &Catalog, card: &Card, definition: &CardDefinition) -> Result<(), StateError> {
        let Some(final_chapter) = card.saga_final_chapter else {
            return Ok(());
        };
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("Saga chapter tracking requires catalog schema v6 or newer"));
        }
        if final_chapter == 0
            || card.zone != Zone::Battlefield
            || card.face_down
            || card.face_state != FaceState::Front
            || !is_saga_definition(definition)
        {
            return Err(StateError::InvalidSnapshot("invalid retained Saga final chapter state"));
        }
        Ok(())
    }
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }
    fn create_synthetic_army_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, subtype: String) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("synthetic Army tokens require catalog schema v6 or newer"));
        }
        self.require_live_seat(owner, "synthetic Army token owner is no longer in the game")?;
        self.require_live_seat(
            controller,
            "synthetic Army token controller is no longer in the game",
        )?;
        let form = SyntheticTokenForm::Army { source, subtype };
        form.validate()?;
        let definition = self
            .provenance_definition(source)
            .cloned()
            .ok_or(StateError::InvalidMutation(
                "synthetic Army token source is not a recognized object incarnation",
            ))?;
        if catalog.card(&definition).is_none() {
            return Err(StateError::UnknownCard(definition));
        }
        let occurrence = self.insert_token(definition, owner, controller)?;
        self.object_mut(occurrence)?.synthetic_token_form = Some(form);
        Ok(occurrence)
    }
    fn create_synthetic_incubator_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("synthetic Incubator tokens require catalog schema v6 or newer"));
        }
        self.require_live_seat(
            owner,
            "synthetic Incubator token owner is no longer in the game",
        )?;
        self.require_live_seat(
            controller,
            "synthetic Incubator token controller is no longer in the game",
        )?;
        let form = SyntheticTokenForm::Incubator { source };
        form.validate()?;
        let definition = self
            .provenance_definition(source)
            .cloned()
            .ok_or(StateError::InvalidMutation(
                "synthetic Incubator token source is not a recognized object incarnation",
            ))?;
        if catalog.card(&definition).is_none() {
            return Err(StateError::UnknownCard(definition));
        }
        let occurrence = self.insert_token(definition, owner, controller)?;
        self.object_mut(occurrence)?.synthetic_token_form = Some(form);
        Ok(occurrence)
    }
    fn create_copied_token(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, form: CopiedTokenForm) -> Result<ObjectRef, StateError> {
        let source = self.object(form.source)?;
        if catalog.schema_version() < 6
            || !matches!(source.zone, Zone::Graveyard | Zone::Exile)
            || source.kind != ObjectKind::Card
            || source.definition != form.definition
            || source.face_down
            || !self.player(owner)?.in_game
            || !self.player(controller)?.in_game
            || !copiable_graveyard_creature(catalog, &form)
        {
            return Err(StateError::Unsupported("copy token lacks its admitted exact graveyard or exiled creature"));
        }
        let occurrence = self.insert_token(form.definition.clone(), owner, controller)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        Ok(occurrence)
    }
    fn copy_departed_squad_source(&mut self, catalog: &Catalog, controller: SeatId, source: ObjectRef, entry: EventId) -> Result<ObjectRef, StateError> {
        self.require_live_seat(controller, "squad copy controller left the game")?;
        let Some(receipt) = departure(self, source) else {
            return Err(StateError::InvalidMutation("squad source has no departure facts"));
        };
        if catalog.schema_version() < 6 || !receipt.facts.ordinary_squad_source
            || receipt.event <= entry || receipt.before.origin != Zone::Battlefield
            || !receipt.before.is_physical_card()
            || !receipt.effective().is_some_and(|facts| facts.reference == source)
            || !matches!(event_at(self, entry).map(|row| &row.kind),
                Some(EventKind::ZoneChanged { origin:Zone::Stack, destination:Zone::Battlefield,
                    to:Some(arrival), details:Some(details), .. })
                    if *arrival == source && details.paid_entry_copy.as_ref().is_some_and(|paid| paid.count > 0))
        {
            return Err(StateError::InvalidMutation("squad copy lacks exact paid arrival and departure"));
        }
        let form = CopiedTokenForm {
            definition: receipt.before.definition.clone(), source, additional_type:None, exception:None,
        };
        if !copiable_token_definition(catalog, &form) {
            return Err(StateError::Unsupported("squad departure lacks a copiable permanent definition"));
        }
        let occurrence = self.insert_token(form.definition.clone(), controller, controller)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        Ok(occurrence)
    }
    fn create_token_copy_of_permanent(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError> {
        self.create_token_copy_of_permanent_with_exception(
            catalog,
            owner,
            controller,
            source,
            tapped,
            additional_type,
            None,
        )
    }
    fn create_token_copy_of_permanent_with_exception(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
        exception: Option<TokenCopyException>,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("token copy creation requires catalog schema v6 or newer"));
        }
        self.require_live_seat(owner, "token copy owner is no longer in the game")?;
        self.require_live_seat(controller, "token copy controller is no longer in the game")?;
        let source_card = self.require_present_permanent(
            source,
            "token copy source must be a phased-in battlefield permanent",
        )?;
        if source_card.face_down {
            return Err(StateError::Unsupported("copying a face-down permanent is not supported without a face-down token form"));
        }
        let form = CopiedTokenForm {
            definition: source_card.definition.clone(),
            source,
            additional_type,
            exception: exception.and_then(TokenCopyException::into_option),
        };
        if !copiable_token_definition(catalog, &form) {
            return Err(StateError::InvalidMutation(
                "token copy requires a supported permanent definition, additional type, and copy exception",
            ));
        }
        let occurrence = self.insert_token(form.definition.clone(), owner, controller)?;
        let card = self.object_mut(occurrence)?;
        card.copied_token_form = Some(form);
        card.tapped = tapped;
        Ok(occurrence)
    }
    fn create_cipher_copy(&mut self, actor: SeatId, original: ObjectRef) -> Result<ObjectRef, StateError> {
        self.require_live_seat(actor, "Cipher caster left the game")?;
        let card = self.object(original)?;
        if card.zone != Zone::Exile || card.face_down || card.kind != ObjectKind::Card {
            return Err(StateError::InvalidMutation("Cipher may copy only its face-up card in exile"));
        }
        let definition = card.definition.clone();
        let copy = self.insert_card(super::FixtureCard {
            definition: definition.clone(), owner: actor, controller: actor, zone: Zone::Exile,
            tapped: false, commander: false,
        }, ObjectKind::Copy)?;
        self.object_mut(copy)?.copied_token_form = Some(CopiedTokenForm {
            definition, source: original, additional_type: None, exception: None,
        });
        Ok(copy)
    }
    fn validate_face_down_entry(&self, catalog: &Catalog, card: &Card, form: FaceDownForm, turn_face_up_cost: Option<ManaCost>) -> Result<FaceDownMetadata, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation("face-down entry requires a new battlefield card occurrence"));
        }
        let definition = face_down_definition(catalog, card)?;
        FaceDownMetadata::from_definition(form, definition, turn_face_up_cost)
    }
    fn install_disguised_stack_face(&mut self, arrival: ObjectRef, actor: SeatId) -> Result<(), StateError> {
        let card = self.object_mut(arrival)?;
        if card.zone != Zone::Stack || card.controller != actor {
            return Err(StateError::InvalidMutation("Disguise cast lost its stack arrival"));
        }
        card.face_down = true;
        card.face_down_form = Some(FaceDownForm::Disguise);
        card.known_to = BTreeSet::from([actor]);
        card.revealed_to.clear();
        Ok(())
    }
    fn install_face_down_form(&mut self, catalog: &Catalog, arrival: ObjectRef, form: FaceDownForm, turn_face_up_cost: Option<ManaCost>) -> Result<FaceDownMetadata, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        if form == FaceDownForm::Manifest {
            return Err(StateError::InvalidMutation("manifest requires install_face_down_manifest and event receipt binding"));
        }
        let metadata = {
            let card = self.object(arrival)?;
            if card.manifest_arrival.is_some() {
                return Err(StateError::InvalidMutation("face-down entry cannot overwrite a manifest arrival receipt"));
            }
            self.validate_face_down_entry(catalog, card, form, turn_face_up_cost)?
        };
        let card = self.object_mut(arrival)?;
        card.face_down = true;
        card.face_down_form = Some(form);
        card.turn_face_up_cost = turn_face_up_cost;
        card.known_to = BTreeSet::from([card.controller]);
        card.revealed_to.clear();
        Ok(metadata)
    }
    fn set_face_down_form_for_test(&mut self, occurrence: ObjectRef, form: Option<FaceDownForm>) -> Result<(), StateError> {
        let card = self.object_mut(occurrence)?;
        card.face_down_form = form;
        Ok(())
    }
    fn validate_face_down_turn_face_up(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        form: FaceDownForm,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        let reason = "face-down permanent cannot turn face up with this actor or state";
        let card = self.require_present_permanent(occurrence, reason)?;
        self.require_live_seat(actor, reason)?;
        if !card.face_down
            || card.controller != actor
            || !form.is_turn_face_up_special_action()
            || card.face_down_form.unwrap_or(FaceDownForm::Manifest) != form
        {
            return Err(StateError::InvalidMutation(reason));
        }
        let definition = face_down_definition(catalog, card)?;
        match form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if card.turn_face_up_cost.is_some()
                    || !form.can_turn_face_up_with_mana_cost(definition)
                {
                    return Err(StateError::InvalidMutation("manifest or cloak cannot turn face up without a creature card mana cost"));
                }
                if let Some(meta) = metadata {
                    meta.validate()?;
                    if meta.form != form || !meta.can_turn_face_up {
                        return Err(StateError::InvalidMutation("face-down metadata does not authorize turning face up"));
                    }
                }
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                let meta = metadata.ok_or(StateError::InvalidMutation(
                    "morph, disguise, and megamorph require recorded turn-face-up metadata",
                ))?;
                meta.validate()?;
                if meta.form != form
                    || !meta.can_turn_face_up
                    || card.turn_face_up_cost.is_none()
                    || meta.turn_face_up_cost != card.turn_face_up_cost
                {
                    return Err(StateError::InvalidMutation("face-down metadata does not authorize turning face up"));
                }
            }
        }
        Ok(())
    }
    fn install_face_down_manifest(&mut self, arrival: ObjectRef) -> Result<(), StateError> {
        let card = self.object_mut(arrival)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
            || card.manifest_arrival.is_some()
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation("manifest requires a new battlefield card occurrence"));
        }
        card.face_down = true;
        card.face_down_form = Some(FaceDownForm::Manifest);
        card.turn_face_up_cost = None;
        card.known_to = BTreeSet::from([card.controller]);
        card.revealed_to.clear();
        Ok(())
    }
    fn bind_manifest_receipt(&mut self, arrival: ObjectRef, event: EventId) -> Result<(), StateError> {
        let card = self.object(arrival)?;
        if !card.face_down
            || card.manifest_arrival.is_some()
            || !self.manifest_receipt_matches(card, event, Some(card.controller))
        {
            return Err(StateError::InvalidMutation("manifest arrival lacks its actual private-safe event chain"));
        }
        self.object_mut(arrival)?.manifest_arrival = Some(event);
        Ok(())
    }
    fn printed_manifest_price(catalog: &Catalog, card: &Card) -> Option<ManaCost> {
        let definition = catalog.card(&card.definition)?;
        if catalog.schema_version() < 6
            || !matches!(definition.layout, CardLayout::Single | CardLayout::Transform
                | CardLayout::ModalDfc | CardLayout::Adventure)
            || !FaceDownForm::Manifest.can_turn_face_up_with_mana_cost(definition)
            || definition.abilities.iter().any(|ability| {
                matches!(ability.kind, np_rules_state_data::artifacts::AbilityKind::Spell)
                    // X is zero off the stack. Never silently discard special symbols.
                    && ability.costs.as_ref().and_then(|spec| spec.extended_mana.as_ref())
                        .is_some_and(|price| !price.symbols.is_empty())
            })
        {
            return None;
        }
        definition.mana_cost
    }
    fn manifest_origin(&self, reference: ObjectRef) -> Option<EventId> {
        let card = self.object(reference).ok()?;
        card.manifest_arrival.filter(|id| self.manifest_receipt_matches(card, *id, None))
    }
    fn manifest_receipt_matches(&self, card: &Card, id: EventId, initial: Option<SeatId>) -> bool {
        self.manifest_receipt_for(card.reference(), card.owner, id, initial)
    }
    fn manifest_receipt_for(&self, reference: ObjectRef, owner: SeatId, id: EventId, initial: Option<SeatId>) -> bool {
        let Some(fact) = event_at(self, id) else {
            return false;
        };
        let EventKind::ObjectManifested { object, controller } = fact.kind else {
            return false;
        };
        if object != reference || controller != owner
            || initial.is_some_and(|seat| seat != controller)
            || self.player(controller).is_err()
        {
            return false;
        }
        let Some(move_event) = fact.cause.filter(|parent| *parent < id)
            .and_then(|parent| event_at(self, parent)) else {
            return false;
        };
        matches!(&move_event.kind, EventKind::ZoneChanged {
            from: None, origin: Zone::Library | Zone::Hand, to: Some(arrival),
            destination: Zone::Battlefield, entry: Some(entry), details: Some(details),
        } if *arrival == object && entry.reference == object && entry.zone == Zone::Battlefield
            && entry.controller == controller && details.mana_value == Some(0)
            && details.matches_participants_if_known(owner, controller))
    }
    fn valid_synthetic_form(&self, catalog: &Catalog, definition: &CardId, form: Option<&CopiedTokenForm>) -> bool {
        if let Some(form) = form {
            catalog.schema_version() >= 6
                && &form.definition == definition
                && self.recognized_incarnation(form.source)
                && form
                    .exception
                    .as_ref()
                    .is_none_or(|exception| exception.validate().is_ok())
                && copiable_token_definition(catalog, form)
        } else {
            catalog.card(definition).is_some_and(|row| row.token)
        }
    }
    fn valid_synthetic_token_form(&self, catalog: &Catalog, definition: &CardId, form: &SyntheticTokenForm) -> bool {
        if catalog.schema_version() < 6 || form.validate().is_err() {
            return false;
        }
        match form {
            SyntheticTokenForm::Army { source, .. }
            | SyntheticTokenForm::Incubator { source } => {
                self.provenance_definition(*source) == Some(definition)
                    && catalog.card(definition).is_some()
            }
        }
    }
    fn provenance_definition(&self, source: ObjectRef) -> Option<&CardId> {
        if let Some(card) = self.card(source.id) {
            (card.incarnation >= source.incarnation).then_some(&card.definition)
        } else {
            self.tombstones
                .get(&source.id)
                .filter(|last| last.reference.incarnation >= source.incarnation)
                .map(|last| &last.definition)
        }
    }
}

impl StateObjectFormsExt for State {
    fn commit_permanent_status_change(&mut self, object: ObjectRef, change: PermanentStatusChange) -> Result<PermanentStatuses, StateError> {
        let current = self.require_present_permanent(
            object,
            "permanent status change requires a present battlefield occurrence",
        )?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority {
            return Err(StateError::InvalidMutation("permanent status change requires a present battlefield occurrence"));
        }
        let statuses = current
            .permanent_statuses
            .applying(change)
            .map_err(|_| StateError::InvalidMutation("invalid permanent status change"))?;
        self.object_mut(object)?.permanent_statuses = statuses;
        Ok(statuses)
    }
    fn commit_soulbond(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, prepared: PreparedSoulbond) -> Result<SoulbondPair, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
        {
            return Err(StateError::InvalidMutation("soulbond requires current continuity rules and an active controller"));
        }
        self.require_live_seat(
            prepared.controller,
            "soulbond requires current continuity rules and an active controller",
        )?;
        let current = host.prepare_soulbond(
            self, catalog,
            prepared.first.object,
            prepared.second.object,
            prepared.controller,
        )
        .map_err(|_| StateError::InvalidMutation("soulbond members are no longer eligible"))?;
        if prepared != current {
            return Err(StateError::InvalidMutation("soulbond continuity changed"));
        }
        let expired = host.expired_soulbond_pairs(self, catalog)
            .map_err(|_| StateError::InvalidMutation("cannot reconcile soulbond pairs"))?;
        let pair = SoulbondPair {
            id: self.next_timestamp()?,
            controller: current.controller,
            first: current.first,
            second: current.second,
        };
        for member in pair.members() {
            let card = self
                .object_mut(member.object)
                .expect("eligible soulbond member");
            card.source_continuity
                .get_or_insert_with(SourceContinuityHistory::default);
        }
        self.remove_soulbond_pairs(&expired);
        self.soulbond_pairs.get_or_insert_with(Vec::new).push(pair);
        Ok(pair)
    }
    fn reconcile_soulbond(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<Vec<SoulbondPair>, StateError> {
        let expired = host.expired_soulbond_pairs(self, catalog)
            .map_err(|_| StateError::InvalidMutation("cannot reconcile soulbond pairs"))?;
        self.remove_soulbond_pairs(&expired);
        Ok(expired)
    }
    fn validate_retained_soulbond(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError> {
        let Some(pairs) = &self.soulbond_pairs else {
            return Ok(());
        };
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
            || pairs.last().is_some_and(|pair| pair.id > self.timestamp)
            || pairs.windows(2).any(|pair| pair[0].id >= pair[1].id)
            || pairs.iter().any(|pair| {
                !self
                    .player(pair.controller)
                    .is_ok_and(|player| player.in_game)
            })
        {
            return Err(StateError::InvalidSnapshot("invalid soulbond clock or controller"));
        }
        host.validate_soulbond_book(self, catalog)
            .map_err(|_| StateError::InvalidSnapshot("invalid retained soulbond pair"))
    }
    fn apply_phase_status_updates(&mut self, host: &impl crate::host::StateHost, updates: &[PhaseStatusUpdate]) -> Result<(), StateError> {
        if !updates.is_empty() && self.rules_profile().layers_modes().phasing.is_none() {
            return Err(StateError::Unsupported("phasing needs an active lifecycle mode"));
        }
        let mut seen = BTreeSet::new();
        let mut plan = Vec::with_capacity(updates.len());
        let mut clock = self.timestamp;
        for update in updates {
            let card = self.object(update.object)?;
            if card.zone != Zone::Battlefield
                || !seen.insert(update.object)
                || card.phasing_record != update.expected
                || card.phased_out != update.expected.is_some()
                || (update.tap_on_return && (update.expected.is_none() || update.after.is_some()))
                || (update.expected == update.after && !update.tap_on_return)
            {
                return Err(StateError::InvalidMutation("phasing plan differs from the current exact battlefield state"));
            }
            if let Some(record) = update.after {
                self.validate_phase_record(update.object, record)?;
            }
            let mut continuity = card.source_continuity;
            if update.expected.is_some() != update.after.is_some() {
                let transition = if update.after.is_some() {
                    SourceTransition::PhasedOut
                } else {
                    SourceTransition::PhasedIn
                };
                continuity = continued_source(continuity, transition, &mut clock)?;
            }
            if update.tap_on_return && !card.tapped {
                continuity = continued_source(continuity, SourceTransition::Tapped, &mut clock)?;
            }
            plan.push((update, continuity));
        }
        for (update, continuity) in plan {
            if update.expected.is_none() && update.after.is_some() {
                self.forget_soulbond_member(update.object);
                host.expire_tapped_source_modifiers(self, update.object);
                host.expire_bound_land_source(self, update.object, true);
            }
            let card = self
                .object_mut(update.object)
                .expect("preflighted phasing occurrence");
            card.phasing_record = update.after;
            card.phased_out = update.after.is_some();
            card.tapped |= update.tap_on_return;
            card.source_continuity = continuity;
        }
        self.timestamp = clock;
        Ok(())
    }
    fn flip_permanent(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, occurrence: ObjectRef) -> Result<bool, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("flipping requires catalog schema v6"));
        }
        let Ok(card) = self.object(occurrence) else {
            return Ok(false);
        };
        if card.zone != Zone::Battlefield || card.phased_out || card.face_down || card.flipped {
            return Ok(false);
        }
        if card.face_state != FaceState::Front || card.transformed_timestamp.is_some()
            || !catalog.card(&card.definition).is_some_and(|definition| {
                definition.layout == CardLayout::Flip && definition.secondary_face.is_some()
            }) {
            return Ok(false);
        }
        self.object_mut(occurrence)?.flipped = true;
        self.reconcile_soulbond(host, catalog)?;
        Ok(true)
    }
    fn transform_object(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError> {
        let face = self.change_transform_face(catalog, occurrence)?;
        self.reconcile_soulbond(host, catalog)?;
        Ok(face)
    }
    fn transform_cohort(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, members: &[ObjectRef]) -> Result<(), StateError> {
        for &member in members {
            self.change_transform_face(catalog, member)?;
        }
        self.reconcile_soulbond(host, catalog).map(|_| ())
    }
    fn transform_object_if_untransformed_since(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        occurrence: ObjectRef,
        ability_timestamp: u64,
    ) -> Result<Option<FaceState>, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("transforming double-faced objects require catalog schema v6 or newer"));
        }
        if ability_timestamp == 0 || ability_timestamp > self.timestamp {
            return Err(StateError::InvalidMutation("transform guard timestamp is outside the game clock"));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transform requires a phased-in battlefield permanent",
        )?;
        if card.face_down || card.kind == ObjectKind::Copy {
            return Err(StateError::InvalidMutation("face-down permanents and non-token copies cannot transform"));
        }
        if card
            .transformed_timestamp
            .is_some_and(|stamp| stamp >= ability_timestamp)
        {
            return Ok(None);
        }
        self.transform_object(host, catalog, occurrence).map(Some)
    }
    fn install_declared_back_face(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), StateError> {
        let object = self.object(arrival)?;
        let definition = catalog.card(&object.definition)
            .ok_or(StateError::InvalidMutation("selected face has no registered definition"))?;
        let allowed = match destination {
            Zone::Stack => (definition.layout.allows_back_face_on_stack()
                && (definition.layout != CardLayout::Prepare || object.kind == ObjectKind::Copy))
                || host.has_siege_back_spell(definition),
            Zone::Battlefield => definition.layout.allows_non_transformed_back_on_battlefield(),
            _ => false,
        };
        if catalog.schema_version() < 6 || !allowed || definition.secondary_face.is_none()
            || object.zone != destination || object.face_down
            || !(object.kind.is_card()
                || (object.kind == ObjectKind::Copy && object.copied_token_form.is_some()))
            || object.face_state != FaceState::Front || object.transformed_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation("invalid selected face arrival"));
        }
        self.object_mut(arrival)?.face_state = FaceState::Back;
        Ok(())
    }
    fn validate_face_state(&self, host: &impl crate::host::StateHost, catalog: &Catalog, card: &Card) -> Result<(), StateError> {
        if card.flipped {
            if catalog.schema_version() >= 6 && card.zone == Zone::Battlefield
                && card.face_state == FaceState::Front && card.transformed_timestamp.is_none()
                && catalog.card(&card.definition).is_some_and(|definition| {
                    definition.layout == CardLayout::Flip && definition.secondary_face.is_some()
                })
            {
                return Ok(());
            }
            return Err(StateError::InvalidSnapshot("invalid flipped permanent status"));
        }
        if card.face_state == FaceState::Front && card.transformed_timestamp.is_none() {
            return Ok(());
        }
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("transforming double-faced objects require catalog schema v6 or newer"));
        }
        if card.face_down {
            return Err(StateError::InvalidSnapshot("invalid transformed face state scope"));
        }
        if card.face_state == FaceState::Back && card.transformed_timestamp.is_none() {
            let layout = catalog.card(&card.definition)
                .filter(|def| def.secondary_face.is_some())
                .map(|def| def.layout);
            let allowed = match card.zone {
                // CR 712.11: ModalDfc back face may enter/exist on battlefield without transform.
                Zone::Battlefield => {
                    layout.is_some_and(CardLayout::allows_non_transformed_back_on_battlefield)
                }
                // CR 712.11 / CR 715.3b: ModalDfc and Adventure back faces may exist on stack.
                Zone::Stack => layout.is_some_and(|layout| layout.allows_back_face_on_stack()
                    && (layout != CardLayout::Prepare || card.kind == ObjectKind::Copy))
                    || catalog.card(&card.definition)
                        .is_some_and(|d| host.has_siege_back_spell(d)),
                _ => false,
            };
            if allowed && (card.kind.is_card()
                || (card.kind == ObjectKind::Copy && card.copied_token_form.is_some()))
            {
                return Ok(());
            }
        }
        if card.zone != Zone::Battlefield || card.kind == ObjectKind::Copy {
            return Err(StateError::InvalidSnapshot("invalid transformed face state scope"));
        }
        match card.transformed_timestamp {
            Some(stamp) if stamp > 0 && stamp <= self.timestamp && stamp >= card.timestamp => Ok(()),
            _ => Err(StateError::InvalidSnapshot(
                "invalid transformed face timestamp",
            )),
        }
    }
    fn create_copy_of_object(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        zone: Zone,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("non-token copy creation requires catalog schema v6 or newer"));
        }
        if !matches!(zone, Zone::Stack | Zone::Battlefield) {
            return Err(StateError::WrongZone(zone));
        }
        if tapped && zone != Zone::Battlefield {
            return Err(StateError::InvalidMutation("only a battlefield copy may enter tapped"));
        }
        if !matches!(additional_type, None | Some(CardType::Artifact)) {
            return Err(StateError::InvalidMutation("unsupported additional type on copied object"));
        }
        self.require_live_seat(owner, "copy owner is no longer in the game")?;
        self.require_live_seat(controller, "copy controller is no longer in the game")?;
        let source_card = self.object(source)?;
        if source_card.face_down || source_card.zone == Zone::Outside {
            return Err(StateError::InvalidMutation("copy source must be a live face-up object"));
        }
        let definition = catalog
            .card(&source_card.definition)
            .ok_or_else(|| StateError::UnknownCard(source_card.definition.clone()))?;
        if definition.token
            || (zone == Zone::Battlefield && !is_permanent_definition(definition))
        {
            return Err(StateError::InvalidMutation("non-token copy requires a non-token definition valid for the target zone"));
        }
        let back = crate::host::live_secondary_face(definition, source_card, host.has_siege_back_spell(definition)).is_some();
        if back && !(zone == Zone::Stack && source_card.zone == Zone::Stack
            && definition.layout.allows_back_face_on_stack())
        {
            return Err(StateError::Unsupported("copying this active secondary permanent needs its copiable face"));
        }
        let form = CopiedTokenForm {
            definition: source_card.definition.clone(),
            source,
            additional_type,
            exception: None,
        };
        let occurrence = self.insert_copy(form.definition.clone(), owner, controller, zone, tapped)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        if back {
            self.install_declared_back_face(host, catalog, occurrence, Zone::Stack)?;
        }
        Ok(occurrence)
    }
    fn turn_face_down_face_up(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<FaceDownForm, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        let form = self.face_down_form(occurrence).ok_or(StateError::InvalidMutation(
            "object is not a face-down battlefield permanent",
        ))?;
        if form == FaceDownForm::Manifest {
            self.turn_manifest_face_up(host, catalog, actor, occurrence)?;
            return Ok(form);
        }
        self.validate_face_down_turn_face_up(catalog, actor, occurrence, form, metadata)?;
        if form.grants_megamorph_counter() {
            self.object(occurrence)?
                .counters
                .get("+1/+1")
                .copied()
                .unwrap_or(0)
                .checked_add(1)
                .ok_or(StateError::Limit("counters"))?;
        }
        let everyone: BTreeSet<_> = self.players().iter().map(|player| player.id).collect();
        let card = self.object_mut(occurrence)?;
        card.face_down = false;
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        if form.grants_megamorph_counter() {
            self.add_counters(occurrence, "+1/+1", 1)?;
        }
        self.reconcile_soulbond(host, catalog).map(|_| form)
    }
    fn face_up_special_action_price(&self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost> {
        if self.face_down_form(reference) != Some(FaceDownForm::Disguise) {
            return self.manifest_turn_price(host, catalog, actor, reference);
        }
        let card = self.object(reference).ok()?;
        let definition = catalog.card(&card.definition)?;
        let price = host.disguise_turn_price(definition)?;
        let metadata = FaceDownMetadata::from_definition(FaceDownForm::Disguise, definition, Some(price)).ok()?;
        self.validate_face_down_turn_face_up(
            catalog, actor, reference, FaceDownForm::Disguise, Some(&metadata),
        ).ok()?;
        host.disguise_arrival(self, reference)?;
        Some(price)
    }
    fn turn_disguise_face_up(
        &mut self,
        host: &impl crate::host::StateHost,
        catalog: &Catalog,
        actor: SeatId,
        reference: ObjectRef,
    ) -> Result<(), np_rules_state_data::wire::Error> {
        let invalid = || np_rules_state_data::wire::Error::new(
            np_rules_state_data::wire::ErrorCode::IllegalAction, "Disguised permanent cannot turn face up",
        );
        let price = self.face_up_special_action_price(host, catalog, actor, reference).ok_or_else(invalid)?;
        let definition = catalog.card(&self.object(reference)?.definition).ok_or_else(invalid)?;
        let metadata = FaceDownMetadata::from_definition(FaceDownForm::Disguise, definition, Some(price))?;
        self.turn_face_down_face_up(host, catalog, actor, reference, Some(&metadata))?;
        if !host.current_characteristics(self, catalog, reference)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            host.remove_from_combat(self, reference)?;
        }
        Ok(())
    }
    fn manifest_turn_price(&self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost> {
        let card = self.object(reference).ok()?;
        if !host.uses_native_mana_receipts(self)
            || self.face_down_form(reference) != Some(FaceDownForm::Manifest)
            || card.kind != ObjectKind::Card
            || !card.known_to.contains(&actor)
            || !self.manifest_receipt_matches(card, card.manifest_arrival?, None)
        {
            return None;
        }
        self.validate_face_down_turn_face_up(
            catalog, actor, reference, FaceDownForm::Manifest, None,
        ).ok()?;
        Self::printed_manifest_price(catalog, card)
    }
    fn turn_manifest_face_up(&mut self, host: &impl crate::host::StateHost, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        let card = self.object(occurrence)?;
        self.require_live_seat(
            actor,
            "manifest cannot turn face up with this actor or printed card",
        )?;
        if self.face_down_form(occurrence) != Some(FaceDownForm::Manifest)
            || card.manifest_arrival.is_none()
            || card.controller != actor
            || !catalog.card(&card.definition).is_some_and(|definition| {
                definition.has_type(CardType::Creature) && definition.mana_cost.is_some()
            })
        {
            return Err(StateError::InvalidMutation("manifest cannot turn face up with this actor or printed card"));
        }
        let everyone: BTreeSet<_> = self.players().iter().map(|player| player.id).collect();
        let card = self.object_mut(occurrence)?;
        card.face_down = false;
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        self.reconcile_soulbond(host, catalog).map(|_| ())
    }
    fn validate_manifest_turns(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError> {
        let invalid = || StateError::InvalidSnapshot("invalid paid manifest turn");
        let mut seen = BTreeSet::new();
        for row in event_journal(self) {
            let EventKind::TurnedFaceUp { permanent, controller, facts, spent, .. } = &row.kind else {
                continue;
            };
            let card = self.card(permanent.id).ok_or_else(invalid)?;
            let origin = row.cause.ok_or_else(invalid)?;
            if host.disguise_arrival(self, *permanent) == Some(origin) {
                if !seen.insert(*permanent)
                    || !host.validate_disguise_turn_receipt(
                        self, catalog, row.id, *permanent, *controller, facts, spent,
                    )
                {
                    return Err(invalid());
                }
                continue;
            }
            let price = Self::printed_manifest_price(catalog, card).ok_or_else(invalid)?;
            if !host.uses_native_mana_receipts(self)
                || !seen.insert(*permanent)
                || !self.recognized_incarnation(*permanent)
                || self.player(*controller).is_err()
                || facts.reference != *permanent
                || facts.zone != Zone::Battlefield || facts.controller != *controller
                || origin >= row.id
                || !self.manifest_receipt_for(*permanent, card.owner, origin, None)
                || !host.exact_mana_cost_payment(spent, &price)
                || !host.historical_battlefield_control(self, row.id, *permanent, *controller)
                || (card.reference() == *permanent
                    && (card.face_down || card.manifest_arrival != Some(origin)))
            {
                return Err(invalid());
            }
        }
        for card in self.battlefield() {
            let printed_price = catalog.card(&card.definition).and_then(|d| host.disguise_turn_price(d));
            let disguised = printed_price.is_some()
                && host.disguise_arrival(self, card.reference()).is_some();
            if disguised && card.face_down &&
                (card.face_down_form != Some(FaceDownForm::Disguise)
                    || card.turn_face_up_cost != printed_price)
            {
                return Err(invalid());
            }
            if (card.manifest_arrival.is_some() || disguised)
                && !card.face_down && !seen.contains(&card.reference()) {
                return Err(invalid());
            }
        }
        Ok(())
    }
    fn validate_face_down_form(&self, host: &impl crate::host::StateHost, catalog: &Catalog, card: &Card) -> Result<(), StateError> {
        let has_face_down_state = card.face_down
            || card.face_down_form.is_some()
            || card.turn_face_up_cost.is_some()
            || card.manifest_arrival.is_some();
        if !has_face_down_state {
            return Ok(());
        }
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("face-down occurrences require catalog schema v6 or newer"));
        }
        // Foretell is a private exile orientation rather than a permanent form.
        // The exact action and zone receipts are checked by validate_hand_special_exiles.
        if card.zone == Zone::Exile && card.kind == ObjectKind::Card && card.face_down
            && card.face_down_form.is_none() && card.turn_face_up_cost.is_none()
            && card.manifest_arrival.is_none() && card.face_state == FaceState::Front
            && card.known_to.iter().copied().eq([card.owner]) && card.revealed_to.is_empty()
            && self.exile_designation(card.reference()).is_some_and(|designation|
                designation.kind == super::ExileDesignationKind::Foretell
                    && designation.actor == card.owner && designation.action_event.is_some())
        {
            return Ok(());
        }
        if card.zone == Zone::Stack
            && card.kind == ObjectKind::Card
            && card.face_down && !card.phased_out
            && card.known_to.iter().copied().eq([card.controller])
            && card.revealed_to.is_empty()
            && card.face_down_form == Some(FaceDownForm::Disguise)
            && card.turn_face_up_cost.is_none()
            && card.manifest_arrival.is_none()
            && catalog.card(&card.definition).and_then(|d| host.disguise_turn_price(d)).is_some()
            && scheduler_stack(self).iter().any(|entry|
                entry.object.source == Some(card.reference())
                && host.is_disguised_spell(entry))
        {
            return Ok(());
        }
        if card.zone != Zone::Battlefield || card.kind != ObjectKind::Card {
            return Err(StateError::InvalidSnapshot("unsupported or invalid face-down occurrence"));
        }
        if !card.face_down {
            if card.face_down_form.is_some()
                || card.turn_face_up_cost.is_some()
                || !card
                    .manifest_arrival
                    .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
            {
                return Err(StateError::InvalidSnapshot("unsupported or invalid face-down occurrence"));
            }
            return Ok(());
        }
        if !card.known_to.iter().copied().eq([card.controller])
            || !card.revealed_to.is_empty()
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidSnapshot("unsupported or invalid face-down occurrence"));
        }
        let form = card.face_down_form.unwrap_or(FaceDownForm::Manifest);
        let valid = match form {
            FaceDownForm::Manifest => {
                card.turn_face_up_cost.is_none()
                    && card
                        .manifest_arrival
                        .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
            }
            FaceDownForm::Cloak => {
                card.turn_face_up_cost.is_none() && card.manifest_arrival.is_none()
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                card.turn_face_up_cost.is_some() && card.manifest_arrival.is_none()
            }
        };
        if !valid {
            return Err(StateError::InvalidSnapshot("unsupported or invalid face-down occurrence"));
        }
        Ok(())
    }
}

pub(super) fn continued_source(
    history: Option<SourceContinuityHistory>,
    transition: SourceTransition,
    clock: &mut u64,
) -> Result<Option<SourceContinuityHistory>, StateError> {
    let Some(history) = history else {
        return Ok(None);
    };
    if matches!(
        transition,
        SourceTransition::ControlChanged | SourceTransition::Tapped | SourceTransition::PhasedIn
    ) {
        *clock = clock
            .checked_add(1)
            .ok_or(StateError::Limit("source continuity timestamp"))?;
    }
    Ok(Some(history.observed(transition, *clock)?))
}

fn face_down_definition<'a>(
    catalog: &'a Catalog,
    card: &Card,
) -> Result<&'a CardDefinition, StateError> {
    catalog.card(&card.definition).ok_or(StateError::InvalidSnapshot(
        "face-down card lacks its catalog definition",
    ))
}

fn is_saga_definition(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Enchantment)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

fn is_permanent_card_type(card_type: CardType) -> bool {
    matches!(
        card_type,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

fn valid_copy_exception(form: &CopiedTokenForm) -> bool {
    matches!(form.additional_type, None | Some(CardType::Artifact))
        && form.exception.as_ref().is_none_or(|exception| {
            exception.validate().is_ok()
                && exception
                    .add_card_types
                    .iter()
                    .copied()
                    .all(is_permanent_card_type)
        })
}

fn copiable_graveyard_creature(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    valid_copy_exception(form)
        && catalog
            .card(&form.definition)
            .is_some_and(|row| !row.token && row.has_type(CardType::Creature))
}

fn copiable_token_definition(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    valid_copy_exception(form)
        && catalog
            .card(&form.definition)
            .is_some_and(is_permanent_definition)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn flip_uses_the_back_face_once_and_resets_for_a_new_incarnation() {}
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn all_five_face_down_forms_metadata_gating_and_serde_round_trip() {}
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn synthetic_army_token_form_serde_validation_and_creation() {}
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn synthetic_incubator_token_form_validates_faces_serde_and_creates_with_anchor() {}
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn create_copied_token_accepts_graveyard_and_exiled_source_and_rejects_other_zones_or_face_down() {}
    #[test]
    #[ignore = "requires game-catalog pub(crate) fixture_catalog/fixture_ability helpers"]
    fn shared_type_doors_mask_transitions_and_serde_round_trip() {}
}
