//! Copiable base and face-down status of exact object occurrences.

use std::collections::BTreeSet;

use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::{
    CharacteristicRead, PermanentStatusChange, PermanentStatuses, PhaseReturn, PhaseStatusUpdate,
    PhasingRecord, PreparedSoulbond, SoulbondPair, SourceContinuityHistory, SourceTransition,
    expired_soulbond_pairs, prepare_soulbond, validate_soulbond_book,
};
use serde::{Deserialize, Deserializer, Serialize};

use super::{
    Card, CardId, CardType, Catalog, ObjectKind, ObjectRef, SeatId, State, StateError, Zone,
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopiedTokenForm {
    pub definition: CardId,
    pub source: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub additional_type: Option<CardType>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FaceDownForm {
    Manifest,
}

pub(super) fn deserialize_soulbond_pairs<'de, D>(
    deserializer: D,
) -> Result<Option<Vec<SoulbondPair>>, D::Error>
where
    D: Deserializer<'de>,
{
    Vec::deserialize(deserializer).map(Some)
}

impl State {
    pub(crate) fn commit_permanent_status_change(
        &mut self,
        object: ObjectRef,
        change: PermanentStatusChange,
    ) -> Result<PermanentStatuses, StateError> {
        let current = self.object(object)?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority
            || current.zone != Zone::Battlefield
            || current.phased_out
        {
            return Err(StateError::InvalidMutation(
                "permanent status change requires a present battlefield occurrence",
            ));
        }
        let statuses = current
            .permanent_statuses
            .applying(change)
            .map_err(|_| StateError::InvalidMutation("invalid permanent status change"))?;
        self.object_mut(object)?.permanent_statuses = statuses;
        Ok(statuses)
    }

    pub(super) fn validate_permanent_status_state(&self, card: &Card) -> Result<(), StateError> {
        if (card.world_supertype_timestamp.is_some() || !card.permanent_statuses.is_empty())
            && (self.rules_profile().edition() != super::RulesEdition::StateAuthority
                || card.zone != Zone::Battlefield
                || card
                    .world_supertype_timestamp
                    .is_some_and(|stamp| stamp == 0 || stamp > self.timestamp)
                || card.permanent_statuses.validate().is_err())
        {
            return Err(StateError::InvalidSnapshot(
                "invalid retained permanent status",
            ));
        }
        Ok(())
    }

    pub(crate) fn commit_soulbond(
        &mut self,
        catalog: &Catalog,
        prepared: PreparedSoulbond,
    ) -> Result<SoulbondPair, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
            || !self.player(prepared.controller)?.in_game
        {
            return Err(StateError::InvalidMutation(
                "soulbond requires current continuity rules and an active controller",
            ));
        }
        let read = CharacteristicRead::new(self, catalog);
        let current = prepare_soulbond(
            &read,
            prepared.first.object,
            prepared.second.object,
            prepared.controller,
        )
        .map_err(|_| StateError::InvalidMutation("soulbond members are no longer eligible"))?;
        if prepared != current {
            return Err(StateError::InvalidMutation("soulbond continuity changed"));
        }
        let expired = expired_soulbond_pairs(&read)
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

    pub(crate) fn reconcile_soulbond(
        &mut self,
        catalog: &Catalog,
    ) -> Result<Vec<SoulbondPair>, StateError> {
        let expired = expired_soulbond_pairs(&CharacteristicRead::new(self, catalog))
            .map_err(|_| StateError::InvalidMutation("cannot reconcile soulbond pairs"))?;
        self.remove_soulbond_pairs(&expired);
        Ok(expired)
    }

    fn remove_soulbond_pairs(&mut self, expired: &[SoulbondPair]) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            let ids: BTreeSet<_> = expired.iter().map(|pair| pair.id).collect();
            pairs.retain(|pair| !ids.contains(&pair.id));
        }
    }

    pub(super) fn forget_soulbond_member(&mut self, object: ObjectRef) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            pairs.retain(|pair| pair.partner(object).is_none());
        }
    }

    pub(super) fn validate_retained_soulbond(&self, catalog: &Catalog) -> Result<(), StateError> {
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
            return Err(StateError::InvalidSnapshot(
                "invalid soulbond clock or controller",
            ));
        }
        validate_soulbond_book(&CharacteristicRead::new(self, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid retained soulbond pair"))
    }

    pub(crate) fn set_battle_protector(
        &mut self,
        catalog: &Catalog,
        object: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError> {
        let current = self.object(object)?;
        if catalog.schema_version() < 6
            || current.zone != Zone::Battlefield
            || current.phased_out
            || protector == current.controller
            || !self.player(protector)?.in_game
            || !catalog
                .card(&current.definition)
                .is_some_and(|card| card.has_type(CardType::Battle))
        {
            return Err(StateError::InvalidMutation(
                "Battle protector requires the current Battle and an eligible opponent",
            ));
        }
        self.object_mut(object)?.battle_protector = Some(protector);
        Ok(())
    }

    pub(crate) fn start_source_continuity(
        &mut self,
        object: ObjectRef,
    ) -> Result<SourceContinuityHistory, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
        {
            return Err(StateError::Unsupported(
                "source continuity needs its active control rule mode",
            ));
        }
        let card = self.object_mut(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "source continuity needs a present battlefield occurrence",
            ));
        }
        Ok(*card
            .source_continuity
            .get_or_insert_with(SourceContinuityHistory::default))
    }

    pub(crate) fn apply_phase_status_updates(
        &mut self,
        updates: &[PhaseStatusUpdate],
    ) -> Result<(), StateError> {
        if !updates.is_empty() && self.rules_profile().layers_modes().phasing.is_none() {
            return Err(StateError::Unsupported(
                "phasing needs an active lifecycle mode",
            ));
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
                return Err(StateError::InvalidMutation(
                    "phasing plan differs from the current exact battlefield state",
                ));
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

    fn validate_phase_record(
        &self,
        object: ObjectRef,
        record: PhasingRecord,
    ) -> Result<(), StateError> {
        record
            .validate()
            .map_err(|_| StateError::InvalidSnapshot("invalid phasing return shape"))?;
        self.player(record.return_seat)?;
        match record.remembered_attachment {
            Some(super::AttachmentTarget::Object(host))
                if host == object || !self.recognized_incarnation(host) =>
            {
                return Err(StateError::InvalidSnapshot(
                    "phasing attachment occurrence is unknown",
                ));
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
            return Err(StateError::InvalidSnapshot(
                "phasing return source occurrence is unknown",
            ));
        }
        Ok(())
    }

    pub(super) fn validate_phasing_and_continuity(&self, card: &Card) -> Result<(), StateError> {
        if card.phased_out != card.phasing_record.is_some() {
            return Err(StateError::InvalidSnapshot(
                "phased status conflicts with its return record",
            ));
        }
        if let Some(record) = card.phasing_record {
            if self.rules_profile().layers_modes().phasing.is_none()
                || card.zone != Zone::Battlefield
            {
                return Err(StateError::InvalidSnapshot(
                    "phasing record is outside its admitted battlefield scope",
                ));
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
                return Err(StateError::InvalidSnapshot(
                    "source continuity clocks are outside their actual rules state",
                ));
            }
        }
        Ok(())
    }

    pub fn copied_token_form(&self, occurrence: ObjectRef) -> Option<&CopiedTokenForm> {
        self.object(occurrence).ok()?.copied_token_form.as_ref()
    }

    pub(crate) fn create_copied_token(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        form: CopiedTokenForm,
    ) -> Result<ObjectRef, StateError> {
        let source = self.object(form.source)?;
        if catalog.schema_version() < 6
            || source.zone != Zone::Graveyard
            || source.kind != ObjectKind::Card
            || source.definition != form.definition
            || source.face_down
            || !self.player(owner)?.in_game
            || !self.player(controller)?.in_game
            || !copiable_graveyard_creature(catalog, &form)
        {
            return Err(StateError::Unsupported(
                "copy token lacks its admitted exact graveyard creature",
            ));
        }
        let occurrence = self.insert_token(form.definition.clone(), owner, controller)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        Ok(occurrence)
    }

    pub fn face_down_form(&self, occurrence: ObjectRef) -> Option<FaceDownForm> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && card.zone == Zone::Battlefield).then_some(FaceDownForm::Manifest)
    }

    /// Called within the authorized library-to-battlefield transaction before
    /// the arrival or an after-entry ability can become observable.
    pub(crate) fn install_face_down_manifest(
        &mut self,
        arrival: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object_mut(arrival)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
            || card.manifest_arrival.is_some()
        {
            return Err(StateError::InvalidMutation(
                "manifest requires a new battlefield card occurrence",
            ));
        }
        card.face_down = true;
        card.known_to = BTreeSet::from([card.controller]);
        card.revealed_to.clear();
        Ok(())
    }

    pub(crate) fn bind_manifest_receipt(
        &mut self,
        arrival: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError> {
        let card = self.object(arrival)?;
        if !card.face_down
            || card.manifest_arrival.is_some()
            || !self.manifest_receipt_matches(card, event, Some(card.controller))
        {
            return Err(StateError::InvalidMutation(
                "manifest arrival lacks its actual private-safe event chain",
            ));
        }
        self.object_mut(arrival)?.manifest_arrival = Some(event);
        Ok(())
    }

    /// The authorized special action pays the printed cost before this call.
    /// Turning a permanent face up does not change its zone or incarnation.
    pub(crate) fn turn_manifest_face_up(
        &mut self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object(occurrence)?;
        if catalog.schema_version() < 6
            || self.face_down_form(occurrence) != Some(FaceDownForm::Manifest)
            || card.manifest_arrival.is_none()
            || card.controller != actor
            || !self.player(actor)?.in_game
            || !catalog.card(&card.definition).is_some_and(|definition| {
                definition.has_type(CardType::Creature) && definition.mana_cost.is_some()
            })
        {
            return Err(StateError::InvalidMutation(
                "manifest cannot turn face up with this actor or printed card",
            ));
        }
        let everyone: BTreeSet<_> = self.players().iter().map(|player| player.id).collect();
        let card = self.object_mut(occurrence)?;
        card.face_down = false;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        self.reconcile_soulbond(catalog).map(|_| ())
    }

    pub(super) fn validate_face_down_form(
        &self,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<(), StateError> {
        if (card.face_down || card.manifest_arrival.is_some())
            && (catalog.schema_version() < 6
                || card.zone != Zone::Battlefield
                || card.kind != ObjectKind::Card
                || !card
                    .manifest_arrival
                    .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
                || (card.face_down
                    && (!card.known_to.iter().copied().eq([card.controller])
                        || !card.revealed_to.is_empty())))
        {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
        }
        Ok(())
    }

    fn manifest_receipt_matches(&self, card: &Card, id: EventId, initial: Option<SeatId>) -> bool {
        let Some(fact) = events::event_at(self, id) else {
            return false;
        };
        let EventKind::ObjectManifested { object, controller } = fact.kind else {
            return false;
        };
        if object != card.reference()
            || initial.is_some_and(|seat| seat != controller)
            || self.player(controller).is_err()
        {
            return false;
        }
        matches!(fact.cause.and_then(|id| events::event_at(self, id)).map(|event| &event.kind),
            Some(EventKind::ZoneChanged { origin: Zone::Library, to: Some(arrival), destination: Zone::Battlefield, .. })
                if *arrival == object)
    }

    pub(super) fn valid_synthetic_form(
        &self,
        catalog: &Catalog,
        definition: &CardId,
        form: Option<&CopiedTokenForm>,
    ) -> bool {
        if let Some(form) = form {
            catalog.schema_version() >= 6
                && &form.definition == definition
                && self.recognized_incarnation(form.source)
                && copiable_graveyard_creature(catalog, form)
        } else {
            catalog.card(definition).is_some_and(|row| row.token)
        }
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

fn copiable_graveyard_creature(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    matches!(form.additional_type, None | Some(CardType::Artifact))
        && catalog
            .card(&form.definition)
            .is_some_and(|row| !row.token && row.has_type(CardType::Creature))
}
