//! Copiable base and face-down status of exact object occurrences.

use std::collections::BTreeSet;

use crate::game::artifacts::{CardDefinition, ManaCost};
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceDownForm {
    /// CR 701.34: Manifested permanent (2/2 colorless nameless creature; may turn face up for its mana cost if it is a creature card).
    Manifest,
    /// CR 702.37: Face-down permanent cast with morph (2/2 colorless nameless creature; turns face up via morph cost special action).
    Morph,
    /// CR 702.168: Face-down permanent cast with disguise (2/2 colorless nameless creature with ward {2}; turns face up via disguise cost special action).
    Disguise,
    /// CR 701.58: Cloaked permanent (2/2 colorless nameless creature with ward {2}; may turn face up for its mana cost if it is a creature card).
    Cloak,
    /// CR 702.37b: Face-down permanent cast with megamorph (2/2 colorless nameless creature; turns face up via megamorph cost special action with a +1/+1 counter).
    Megamorph,
}

impl FaceDownForm {
    /// CR 708.2: Face-down permanents are 2/2 creatures by default.
    pub const fn base_power_toughness(self) -> (i32, i32) {
        (2, 2)
    }

    /// CR 708.2: Face-down permanents have no name, no colors, and no subtypes.
    pub const fn is_colorless_nameless(self) -> bool {
        true
    }

    /// CR 701.58a / 702.168a: Disguise and cloak grant ward {2} while face down.
    pub const fn grants_ward_two(self) -> bool {
        matches!(self, Self::Disguise | Self::Cloak)
    }

    /// CR 116.2b / 708.5 / 708.6: Turning these face-down forms face up is a special action.
    pub const fn is_turn_face_up_special_action(self) -> bool {
        matches!(
            self,
            Self::Manifest | Self::Morph | Self::Disguise | Self::Cloak | Self::Megamorph
        )
    }

    /// CR 701.34b / 701.58b: Manifest and cloak turn face up by paying the card's printed mana cost if it is a creature card.
    pub const fn uses_printed_mana_cost(self) -> bool {
        matches!(self, Self::Manifest | Self::Cloak)
    }

    /// CR 702.37 / 702.168: Morph, disguise, and megamorph track an explicit turn-face-up keyword cost.
    pub const fn uses_face_down_keyword_cost(self) -> bool {
        matches!(self, Self::Morph | Self::Disguise | Self::Megamorph)
    }

    /// CR 702.37b: Turning a megamorph permanent face up puts a +1/+1 counter on it.
    pub const fn grants_megamorph_counter(self) -> bool {
        matches!(self, Self::Megamorph)
    }

    /// True when the printed definition may be turned face up via its printed mana cost (Manifest / Cloak).
    pub fn can_turn_face_up_with_mana_cost(self, definition: &CardDefinition) -> bool {
        self.uses_printed_mana_cost()
            && definition.has_type(CardType::Creature)
            && definition.mana_cost.is_some()
    }
}

/// Fail-closed metadata describing a face-down permanent's form and turn-face-up eligibility.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FaceDownMetadata {
    pub form: FaceDownForm,
    /// Explicit turn-face-up cost for Morph / Disguise / Megamorph (must be `None` for Manifest / Cloak).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub turn_face_up_cost: Option<ManaCost>,
    /// Whether this face-down permanent currently qualifies for a turn-face-up special action.
    pub can_turn_face_up: bool,
    /// Whether the underlying card is a permanent card (Manifest / Cloak eligibility).
    pub card_is_permanent: bool,
    /// Whether the underlying card is a creature card (Manifest / Cloak printed-cost eligibility).
    pub card_is_creature: bool,
}

impl FaceDownMetadata {
    /// Construct validated face-down metadata from a card's printed definition.
    pub fn from_definition(
        form: FaceDownForm,
        definition: &CardDefinition,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<Self, StateError> {
        let card_is_permanent = is_permanent_definition(definition);
        let card_is_creature = definition.has_type(CardType::Creature);
        let can_turn_face_up = match form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if turn_face_up_cost.is_some() {
                    return Err(StateError::InvalidMutation(
                        "manifest and cloak use the printed mana cost, not a keyword cost",
                    ));
                }
                card_is_creature && definition.mana_cost.is_some()
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                turn_face_up_cost.is_some()
            }
        };
        let metadata = Self {
            form,
            turn_face_up_cost,
            can_turn_face_up,
            card_is_permanent,
            card_is_creature,
        };
        metadata.validate()?;
        Ok(metadata)
    }

    /// Fail-closed invariant check for face-down metadata.
    pub fn validate(&self) -> Result<(), StateError> {
        if self.card_is_creature && !self.card_is_permanent {
            return Err(StateError::InvalidSnapshot(
                "creature card must be classified as a permanent card",
            ));
        }
        match self.form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if self.turn_face_up_cost.is_some() {
                    return Err(StateError::InvalidSnapshot(
                        "manifest and cloak cannot carry a separate keyword turn-face-up cost",
                    ));
                }
                if self.can_turn_face_up && (!self.card_is_permanent || !self.card_is_creature) {
                    return Err(StateError::InvalidSnapshot(
                        "manifest and cloak turn-face-up requires a permanent creature card",
                    ));
                }
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                if self.can_turn_face_up && self.turn_face_up_cost.is_none() {
                    return Err(StateError::InvalidSnapshot(
                        "morph, disguise, and megamorph turn-face-up requires a recorded cost",
                    ));
                }
            }
        }
        Ok(())
    }
}

pub fn is_permanent_definition(definition: &CardDefinition) -> bool {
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

impl State {
    pub(crate) fn commit_permanent_status_change(
        &mut self,
        object: ObjectRef,
        change: PermanentStatusChange,
    ) -> Result<PermanentStatuses, StateError> {
        let current = self.require_present_permanent(
            object,
            "permanent status change requires a present battlefield occurrence",
        )?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority {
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
        {
            return Err(StateError::InvalidMutation(
                "soulbond requires current continuity rules and an active controller",
            ));
        }
        self.require_live_seat(
            prepared.controller,
            "soulbond requires current continuity rules and an active controller",
        )?;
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
        let current = self.require_present_permanent(
            object,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        self.require_live_seat(
            protector,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        if catalog.schema_version() < 6
            || protector == current.controller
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
        self.require_present_permanent(
            object,
            "source continuity needs a present battlefield occurrence",
        )?;
        let card = self.object_mut(object).expect("checked permanent");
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

    /// Return the persisted `FaceDownForm` for a battlefield face-down occurrence,
    /// defaulting legacy `face_down == true && face_down_form.is_none()` to `Manifest`.
    pub fn face_down_form(&self, occurrence: ObjectRef) -> Option<FaceDownForm> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && card.zone == Zone::Battlefield)
            .then_some(card.face_down_form.unwrap_or(FaceDownForm::Manifest))
    }

    /// Return the persisted explicit turn-face-up keyword cost for a battlefield
    /// face-down occurrence, if any.
    pub fn turn_face_up_cost(&self, occurrence: ObjectRef) -> Option<ManaCost> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && card.zone == Zone::Battlefield)
            .then_some(card.turn_face_up_cost)
            .flatten()
    }

    /// Validate a face-down entry for any supported `FaceDownForm` and derive its metadata.
    pub(crate) fn validate_face_down_entry(
        &self,
        catalog: &Catalog,
        card: &Card,
        form: FaceDownForm,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<FaceDownMetadata, StateError> {
        if catalog.schema_version() < 6
            || card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
        {
            return Err(StateError::InvalidMutation(
                "face-down entry requires a new battlefield card occurrence",
            ));
        }
        let definition = face_down_definition(catalog, card)?;
        FaceDownMetadata::from_definition(form, definition, turn_face_up_cost)
    }

    /// Fail-closed check before paying and committing a turn-face-up special action.
    pub(crate) fn validate_face_down_turn_face_up(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        form: FaceDownForm,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<(), StateError> {
        let reason = "face-down permanent cannot turn face up with this actor or state";
        let card = self.require_present_permanent(occurrence, reason)?;
        self.require_live_seat(actor, reason)?;
        if catalog.schema_version() < 6
            || !card.face_down
            || card.controller != actor
            || !form.is_turn_face_up_special_action()
        {
            return Err(StateError::InvalidMutation(reason));
        }
        let definition = face_down_definition(catalog, card)?;
        match form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if !form.can_turn_face_up_with_mana_cost(definition) {
                    return Err(StateError::InvalidMutation(
                        "manifest or cloak cannot turn face up without a creature card mana cost",
                    ));
                }
                if let Some(meta) = metadata {
                    meta.validate()?;
                    if meta.form != form || !meta.can_turn_face_up {
                        return Err(StateError::InvalidMutation(
                            "face-down metadata does not authorize turning face up",
                        ));
                    }
                }
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                let meta = metadata.ok_or(StateError::InvalidMutation(
                    "morph, disguise, and megamorph require recorded turn-face-up metadata",
                ))?;
                meta.validate()?;
                if meta.form != form || !meta.can_turn_face_up || meta.turn_face_up_cost.is_none() {
                    return Err(StateError::InvalidMutation(
                        "face-down metadata does not authorize turning face up",
                    ));
                }
            }
        }
        Ok(())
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
        card.face_down_form = Some(FaceDownForm::Manifest);
        card.turn_face_up_cost = None;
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
        self.require_live_seat(
            actor,
            "manifest cannot turn face up with this actor or printed card",
        )?;
        if catalog.schema_version() < 6
            || self.face_down_form(occurrence) != Some(FaceDownForm::Manifest)
            || card.manifest_arrival.is_none()
            || card.controller != actor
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
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        self.reconcile_soulbond(catalog).map(|_| ())
    }

    pub(super) fn validate_face_down_form(
        &self,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<(), StateError> {
        let has_face_down_state = card.face_down
            || card.face_down_form.is_some()
            || card.turn_face_up_cost.is_some()
            || card.manifest_arrival.is_some();
        if !has_face_down_state {
            return Ok(());
        }
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        if card.zone != Zone::Battlefield || card.kind != ObjectKind::Card {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
        }
        if !card.face_down {
            if card.face_down_form.is_some()
                || card.turn_face_up_cost.is_some()
                || !card
                    .manifest_arrival
                    .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
            {
                return Err(StateError::InvalidSnapshot(
                    "unsupported or invalid face-down occurrence",
                ));
            }
            return Ok(());
        }
        if !card.known_to.iter().copied().eq([card.controller]) || !card.revealed_to.is_empty() {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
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
                card.manifest_arrival.is_none()
            }
        };
        if !valid {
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

fn face_down_definition<'a>(
    catalog: &'a Catalog,
    card: &Card,
) -> Result<&'a CardDefinition, StateError> {
    catalog.card(&card.definition).ok_or(StateError::InvalidSnapshot(
        "face-down card lacks its catalog definition",
    ))
}

fn copiable_graveyard_creature(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    matches!(form.additional_type, None | Some(CardType::Artifact))
        && catalog
            .card(&form.definition)
            .is_some_and(|row| !row.token && row.has_type(CardType::Creature))
}
