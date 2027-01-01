//! Exact object relationships and retained source facts.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{
    AttachmentTarget, Card, CardId, Catalog, CommanderDesignationId, ObjectKind, ObjectRef,
    PhysicalCardId, SeatId, State, StateError, Zone,
};
use crate::game::artifacts::ManaColor;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectLki {
    pub reference: ObjectRef,
    pub physical: Option<PhysicalCardId>,
    pub definition: CardId,
    pub kind: ObjectKind,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub timestamp: u64,
    pub commander: Option<CommanderDesignationId>,
    pub counters: BTreeMap<String, u32>,
    pub tapped: bool,
    pub face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub copied_token_form: Option<super::CopiedTokenForm>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub synthetic_token_form: Option<super::SyntheticTokenForm>,
    pub phased_out: bool,
}

impl From<&Card> for ObjectLki {
    fn from(card: &Card) -> Self {
        Self {
            reference: card.reference(),
            physical: card.physical,
            definition: card.definition.clone(),
            kind: card.kind,
            owner: card.owner,
            controller: card.controller,
            zone: card.zone,
            timestamp: card.timestamp,
            commander: card.commander,
            counters: card.counters.clone(),
            tapped: card.tapped,
            face_down: card.face_down,
            copied_token_form: card.copied_token_form.clone(),
            synthetic_token_form: card.synthetic_token_form.clone(),
            phased_out: card.phased_out,
        }
    }
}

impl State {
    /// Ownership is immutable across exact incarnations, including a ceased token.
    pub(crate) fn retained_object_owner(&self, object: super::ObjectId) -> Option<SeatId> {
        self.card(object)
            .map(|card| card.owner)
            .or_else(|| self.tombstones.get(&object).map(|last| last.owner))
    }

    /// Retain printed source identity for abilities of objects that have ceased.
    pub(crate) fn retained_object_definition(&self, object: super::ObjectId) -> Option<&str> {
        self.card(object).map(|card| card.definition.as_str())
            .or_else(|| self.tombstones.get(&object).map(|last| last.definition.as_str()))
    }

    /// A row can be historical even when it no longer participates in the game.
    pub fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    /// Freeze a current object or recover the exact final incarnation of a
    /// ceased synthetic object. Zone-transition callers freeze facts before
    /// movement; a prior live incarnation must never read its successor.
    pub fn object_lki(&self, reference: ObjectRef) -> Result<ObjectLki, StateError> {
        match self.object(reference) {
            Ok(card) => Ok(ObjectLki::from(card)),
            Err(error) => self
                .tombstones
                .get(&reference.id)
                .filter(|last| last.reference == reference)
                .cloned()
                .ok_or(error),
        }
    }

    /// CR 704.5d / 704.5e: a synthetic token or copy in a ceasing zone ceases to
    /// exist without moving zones.
    pub(crate) fn cease_object(&mut self, reference: ObjectRef) -> Result<ObjectLki, StateError> {
        let card = self.object(reference)?;
        if !card.kind.is_synthetic()
            || card.physical.is_some()
            || !card.kind.ceases_in_zone(card.zone)
        {
            return Err(StateError::InvalidMutation(
                "only a ceasing synthetic token or copy can cease",
            ));
        }
        let last = ObjectLki::from(card);
        let index = card.index_seat();
        if super::zone_is_indexed(card.zone) && !self.objects_in(index, card.zone).contains(&reference.id) {
            return Err(StateError::InvalidSnapshot(
                "ceasing token has no current membership",
            ));
        }
        self.detach_for_departure(reference);
        self.index_remove(index, last.zone, reference.id);
        self.cards.remove(&reference.id);
        self.tombstones.insert(reference.id, last.clone());
        Ok(last)
    }

    /// Change an attachment edge after the mechanic owner has established
    /// legality. Both edges change together and use exact incarnations.
    pub(crate) fn attach_to_object(
        &mut self,
        source: ObjectRef,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        self.attach_to_object_with_effect(source, target, None)
    }

    pub(crate) fn attach_to_object_with_effect(
        &mut self,
        source: ObjectRef,
        target: ObjectRef,
        effect: Option<super::AttachmentEffect>,
    ) -> Result<(), StateError> {
        for reference in [source, target] {
            self.require_present_permanent(
                reference,
                "attachment requires live battlefield objects",
            )?;
        }
        self.validate_attachment_chain(source, target)?;
        let already_attached =
            self.object(source)?.attached_to == Some(AttachmentTarget::Object(target));
        let reciprocal = self.object(target)?.attachments.contains(&source);
        if already_attached != reciprocal {
            return Err(StateError::InvalidSnapshot(
                "non-reciprocal attachment destination",
            ));
        }
        if !already_attached {
            self.timestamp
                .checked_add(1)
                .ok_or(StateError::Limit("attachment timestamp"))?;
            let bestow_form = self.object(source)?.bestow_form;
            self.detach_raw(source)?;
            let timestamp = self.next_timestamp()?;
            let attachment = self.object_mut(source)?;
            attachment.attached_to = Some(AttachmentTarget::Object(target));
            attachment.bestow_form = bestow_form;
            attachment.attachment_timestamp = Some(timestamp);
            attachment.attachment_effect = effect;
            self.object_mut(target)?.attachments.insert(source);
            self.sync_control_effects_on_link_change()?;
        }
        Ok(())
    }

    pub(crate) fn install_bestowed_form(
        &mut self,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object(source)?;
        if catalog.schema_version() < 6
            || card.face_down
            || !catalog.card(&card.definition).is_some_and(|definition|
                crate::game::artifacts::attachment::bestow_enchant(definition).is_some())
            || match card.zone {
                Zone::Stack => card.attached_to.is_some(),
                Zone::Battlefield => !matches!(card.attached_to, Some(AttachmentTarget::Object(_))),
                _ => true,
            }
        {
            return Err(StateError::InvalidMutation("bestowed form requires its spell or attached permanent"));
        }
        self.object_mut(source)?.bestow_form = Some(super::BestowForm::Bestowed);
        Ok(())
    }

    pub(crate) fn end_bestow_on_stack(&mut self, source: ObjectRef) -> Result<(), StateError> {
        let card = self.object_mut(source)?;
        if card.zone != Zone::Stack || !card.is_bestowed() {
            return Err(StateError::InvalidMutation("ending Bestow requires its exact stack spell"));
        }
        card.bestow_form = Some(super::BestowForm::RevertedOnStack);
        Ok(())
    }

    pub(crate) fn attach_to_player(
        &mut self,
        catalog: &Catalog,
        source: ObjectRef,
        target: SeatId,
    ) -> Result<(), StateError> {
        let reason = "player attachment needs a present verified Aura and live player";
        let card = self.require_present_permanent(source, reason)?;
        let player = self.require_live_seat(target, reason)?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority
            || card.face_down
            || !catalog
                .card(&card.definition)
                .and_then(|definition| definition.aura_enchant.as_ref())
                .is_some_and(|enchant| enchant.player.is_some())
        {
            return Err(StateError::InvalidMutation(reason));
        }
        let already_attached = card.attached_to == Some(AttachmentTarget::Player(target));
        if already_attached != player.attachments.contains(&source) {
            return Err(StateError::InvalidSnapshot(
                "non-reciprocal player attachment destination",
            ));
        }
        if !already_attached {
            self.timestamp
                .checked_add(1)
                .ok_or(StateError::Limit("attachment timestamp"))?;
            self.detach(source)?;
            let timestamp = self.next_timestamp()?;
            let attachment = self.object_mut(source)?;
            attachment.attached_to = Some(AttachmentTarget::Player(target));
            attachment.attachment_timestamp = Some(timestamp);
            self.player_mut(target)?.attachments.insert(source);
        }
        Ok(())
    }

    fn validate_attachment_chain(&self, source: ObjectRef, cursor: ObjectRef) -> Result<(), StateError> {
        if self.attachment_chain_cycles(source, cursor)? {
            return Err(StateError::InvalidMutation("attachment relationship has a cycle"));
        }
        Ok(())
    }

    pub(in crate::game) fn attachment_chain_cycles(
        &self,
        source: ObjectRef,
        mut cursor: ObjectRef,
    ) -> Result<bool, StateError> {
        let mut seen = std::collections::BTreeSet::new();
        loop {
            if cursor == source || !seen.insert(cursor) {
                return Ok(true);
            }
            match self.object(cursor)?.attached_to {
                Some(AttachmentTarget::Object(next)) => cursor = next,
                _ => return Ok(false),
            }
        }
    }

    pub(super) fn validate_object_links(
        &self,
        card: &Card,
        supported_object_attachment: bool,
        supported_player_attachment: bool,
    ) -> Result<(), StateError> {
        let reference = card.reference();
        if card
            .attachment_timestamp
            .is_some_and(|stamp| stamp == 0 || stamp > self.timestamp || card.attached_to.is_none())
        {
            return Err(StateError::InvalidSnapshot(
                "invalid attachment relationship timestamp",
            ));
        }
        if card.attachment_effect.is_some()
            && (card.attachment_timestamp.is_none()
                || !matches!(card.attached_to, Some(AttachmentTarget::Object(_))))
        {
            return Err(StateError::InvalidSnapshot(
                "attachment effect has no exact timestamped object edge",
            ));
        }
        match card.attached_to {
            Some(AttachmentTarget::Object(target)) => {
                let receiver = self.object(target)?;
                if !supported_object_attachment
                    || card.zone != Zone::Battlefield
                    || receiver.zone != Zone::Battlefield
                    || !receiver.attachments.contains(&reference)
                {
                    return Err(StateError::InvalidSnapshot(
                        "invalid or non-reciprocal attachment",
                    ));
                }
                self.validate_attachment_chain(reference, target)?;
            }
            Some(AttachmentTarget::Player(target)) => {
                let player = self.player(target)?;
                if !supported_player_attachment
                    || card.attachment_timestamp.is_none()
                    || card.zone != Zone::Battlefield
                    || card.face_down
                    || !player.in_game
                    || !player.attachments.contains(&reference)
                {
                    return Err(StateError::InvalidSnapshot(
                        "invalid or non-reciprocal player attachment",
                    ));
                }
            }
            None => {}
        }
        for source in &card.attachments {
            if self.object(*source)?.attached_to != Some(AttachmentTarget::Object(reference))
                || card.zone != Zone::Battlefield
            {
                return Err(StateError::InvalidSnapshot(
                    "non-reciprocal attached object",
                ));
            }
        }
        Ok(())
    }

    /// CR 303.4: detach one exact attachment, preserving other relationships.
    pub(crate) fn detach(
        &mut self,
        reference: ObjectRef,
    ) -> Result<Option<AttachmentTarget>, StateError> {
        let target = self.detach_raw(reference)?;
        if target.is_some() {
            self.sync_control_effects_on_link_change()?;
        }
        Ok(target)
    }

    fn detach_raw(
        &mut self,
        reference: ObjectRef,
    ) -> Result<Option<AttachmentTarget>, StateError> {
        let target = self.object(reference)?.attached_to;
        match target {
            Some(AttachmentTarget::Object(target)) => {
                if !self.object(target)?.attachments.contains(&reference) {
                    return Err(StateError::InvalidSnapshot(
                        "non-reciprocal object attachment",
                    ));
                }
                self.object_mut(target)?.attachments.remove(&reference);
            }
            Some(AttachmentTarget::Player(seat)) => {
                if !self.player(seat)?.attachments.contains(&reference) {
                    return Err(StateError::InvalidSnapshot(
                        "non-reciprocal player attachment",
                    ));
                }
                self.player_mut(seat)?.attachments.remove(&reference);
            }
            None => return Ok(None),
        }
        self.object_mut(reference)?.clear_attachment();
        Ok(target)
    }

    /// Synchronize persisted Layer 2 control effects after an attachment edge
    /// changes when attached-source entries exist and combat removal is safe.
    fn sync_control_effects_on_link_change(&mut self) -> Result<(), StateError> {
        if !self
            .control_effects
            .iter()
            .any(crate::game::effects::gain_control::is_attached_source_control)
        {
            return Ok(());
        }
        let unsafe_combat = self.control_effects.iter().any(|effect| {
            self.object(effect.target)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                && crate::game::combat::validate_removal_from_combat(self, effect.target).is_err()
        });
        if unsafe_combat {
            return Ok(());
        }
        let mut journal = std::mem::take(&mut self.control_effects);
        let result = crate::game::effects::synchronize_control_effects(self, &mut journal, None);
        self.control_effects = journal;
        result
            .map(|_| ())
            .map_err(|_| StateError::InvalidMutation("failed to synchronize control effects"))
    }

    /// CR 704.5q: equal +1/+1 and -1/-1 counters are removed as one SBA.
    pub(crate) fn cancel_opposed_counters(
        &mut self,
        reference: ObjectRef,
    ) -> Result<u32, StateError> {
        self.require_battlefield_object(reference)?;
        let card = self.object_mut(reference).expect("checked battlefield object");
        let added = card.counters.get("+1/+1").copied().unwrap_or(0);
        let subtracted = card.counters.get("-1/-1").copied().unwrap_or(0);
        let paired = added.min(subtracted);
        if paired == 0 {
            return Ok(0);
        }
        for (kind, remaining) in [("+1/+1", added - paired), ("-1/-1", subtracted - paired)] {
            if remaining == 0 {
                card.counters.remove(kind);
                card.counter_timestamps.remove(kind);
            } else {
                card.counters.insert(kind.into(), remaining);
            }
        }
        Ok(paired)
    }

    /// Commander color identity is registered to its physical owner's deck.
    /// It is independent of zone, visibility, control, and copiable color.
    pub fn commander_colors(
        &self,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<Vec<ManaColor>, StateError> {
        self.player(seat)?;
        let mut mask = [false; 6];
        for card in self
            .cards
            .values()
            .filter(|card| card.owner == seat && card.commander.is_some())
        {
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| StateError::UnknownCard(card.definition.clone()))?;
            for color in &definition.color_identity {
                if *color != ManaColor::Colorless {
                    mask[color.index()] = true;
                }
            }
        }
        Ok(ManaColor::ALL
            .into_iter()
            .filter(|color| mask[color.index()])
            .collect())
    }

    pub(super) fn validate_token_tombstones(&self, catalog: &Catalog) -> Result<(), StateError> {
        for (id, last) in &self.tombstones {
            self.player(last.owner)?;
            self.player(last.controller)?;
            let valid_kind = match last.kind {
                ObjectKind::Card => false,
                ObjectKind::Token => match &last.synthetic_token_form {
                    Some(syn) => {
                        last.copied_token_form.is_none()
                            && self.valid_synthetic_token_form(catalog, &last.definition, syn)
                            && syn.source().id != *id
                    }
                    None => {
                        self.valid_synthetic_form(
                            catalog,
                            &last.definition,
                            last.copied_token_form.as_ref(),
                        ) && last
                            .copied_token_form
                            .as_ref()
                            .is_none_or(|form| form.source.id != *id)
                    }
                },
                ObjectKind::Copy => {
                    catalog
                        .card(&last.definition)
                        .is_some_and(|definition| !definition.token)
                        && last.synthetic_token_form.is_none()
                        && last.copied_token_form.as_ref().is_none_or(|form| {
                            catalog.schema_version() >= 6
                                && form.definition == last.definition
                                && form.source.id != *id
                                && form.exception.is_none()
                                && self.recognized_incarnation(form.source)
                                && matches!(
                                    form.additional_type,
                                    None | Some(super::CardType::Artifact)
                                )
                        })
                }
            };
            if *id != last.reference.id
                || id.0 == 0
                || id.0 > self.next_object
                || self.cards.contains_key(id)
                || !last.kind.is_synthetic()
                || last.physical.is_some()
                || last.commander.is_some()
                || !last.kind.ceases_in_zone(last.zone)
                || !valid_kind
                || last.timestamp == 0
                || last.timestamp > self.timestamp
            {
                return Err(StateError::InvalidSnapshot("invalid ceased-token identity"));
            }
        }
        Ok(())
    }
}
