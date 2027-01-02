//! Prepared is a battlefield designation of an exact object incarnation.

use crate::ext_prelude::*;
pub use np_game_state::preparation::{PreparedStatus};

use super::{Card, Catalog, FaceState, ObjectKind, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::artifacts::CardFaceDefinition;
use np_rules_state_data::rules_profile::RulesEdition;
use serde::{Deserialize, Serialize};

pub trait StatePreparationExt: Sized {
    fn printed_prepared_inset<'a>(&self, catalog: &'a Catalog, card: &Card) -> Option<&'a CardFaceDefinition>;
    fn prepared_inset<'a>(&self, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition>;
    fn paid_prepared_inset<'a>(&self, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition>;
    fn preparation_inset_is_overridden(&self, object: ObjectRef) -> bool;
    fn prepare_target_if_eligible(&mut self, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError>;
    fn spend_prepared(&mut self, original: ObjectRef) -> Result<(), StateError>;
    fn commit_prepared(&mut self, catalog: &Catalog, source: ObjectRef) -> Result<bool, StateError>;
    fn validate_prepared_state(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError>;
}

impl StatePreparationExt for State {
    fn printed_prepared_inset<'a>(&self, catalog: &'a Catalog, card: &Card) -> Option<&'a CardFaceDefinition> {
        if catalog.schema_version() < 6
            || self.rules_profile().edition() != RulesEdition::StateAuthority
            || card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.face_state != FaceState::Front
        {
            return None;
        }
        catalog.card(&card.definition)?.prepared_inset()
    }
    fn prepared_inset<'a>(&self, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition> {
        let card = self.object(source).ok()?;
        if !card.is_prepared()
            || card.controller != actor
            || card.face_down
            || card.phased_out
            || !self.player(actor).is_ok_and(|player| player.in_game)
        {
            return None;
        }
        self.printed_prepared_inset(catalog, card)
    }
    fn paid_prepared_inset<'a>(&self, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition> {
        self.prepared_inset(catalog, actor, source)?;
        let card = self.object(source).ok()?;
        // A temporary copy of a different permanent can suppress the inset.
        if self.preparation_inset_is_overridden(source) {
            return None;
        }
        catalog.card(&card.definition)?.paid_prepared_inset()
    }
    fn preparation_inset_is_overridden(&self, object: ObjectRef) -> bool {
        self.copied_token_form(object).is_some()
            || self.continuous_effects.iter().any(|effect| effect.overrides_copiable_values_on(object))
    }
    fn prepare_target_if_eligible(&mut self, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError> {
        if !self.object(object).is_ok_and(|card| {
            !card.face_down && !card.phased_out && self.printed_prepared_inset(catalog, card).is_some()
        }) || self.preparation_inset_is_overridden(object)
        {
            return Ok(false);
        }
        self.commit_prepared(catalog, object)
    }
    fn spend_prepared(&mut self, original: ObjectRef) -> Result<(), StateError> {
        if let Ok(card) = self.object_mut(original) {
            if card.zone != Zone::Battlefield || !card.is_prepared() {
                return Err(StateError::InvalidMutation("prepared cast lost its original designation"));
            }
            card.prepared = PreparedStatus::default();
        }
        // A mana payment may have moved the carrier. Its old incarnation is
        // already gone, so the successor is never changed.
        Ok(())
    }
    fn commit_prepared(&mut self, catalog: &Catalog, source: ObjectRef) -> Result<bool, StateError> {
        let card = self.require_present_permanent(
            source,
            "preparation requires the exact battlefield occurrence",
        )?;
        if self.printed_prepared_inset(catalog, card).is_none() {
            return Err(StateError::InvalidMutation("preparation has no matching printed inset"));
        }
        let changed = !card.is_prepared();
        self.object_mut(source)?.prepared = PreparedStatus(true);
        Ok(changed)
    }
    fn validate_prepared_state(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError> {
        // Phasing does not create a new object. A phased-out object may still
        // carry the designation even though it cannot offer the inset.
        if card.is_prepared() && self.printed_prepared_inset(catalog, card).is_none() {
            return Err(StateError::InvalidSnapshot("invalid prepared occurrence"));
        }
        Ok(())
    }
}
