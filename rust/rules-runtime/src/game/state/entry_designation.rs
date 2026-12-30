//! Per-incarnation battlefield designation installed by an actual entry choice.

use crate::game::artifacts::{CardDefinition, EntryRule, ManaColor};
use serde::{Deserialize, Serialize};

use super::{Card, ObjectRef, State, StateError, Zone};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SiegeMode {
    Khans,
    Dragons,
}

impl State {
    pub fn chosen_color(&self, occurrence: ObjectRef) -> Option<ManaColor> {
        self.object(occurrence).ok().and_then(|card| {
            (card.zone == Zone::Battlefield)
                .then_some(card.chosen_color)
                .flatten()
        })
    }

    pub fn chosen_siege_mode(&self, occurrence: ObjectRef) -> Option<SiegeMode> {
        let card = self.object(occurrence).ok()?;
        (card.zone == Zone::Battlefield && !card.face_down)
            .then_some(card.chosen_siege_mode)
            .flatten()
    }

    /// The Events owner supplies the exact fresh successor from its private
    /// resolved entry plan. Install before the public entry occurrence.
    pub(crate) fn install_entry_color(
        &mut self,
        occurrence: ObjectRef,
        color: ManaColor,
    ) -> Result<(), StateError> {
        let card = self.object(occurrence)?;
        if color == ManaColor::Colorless
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.phased_out
            || card.chosen_color.is_some()
        {
            return Err(StateError::InvalidMutation(
                "entry color requires a fresh present arrival and one actual color",
            ));
        }
        self.object_mut(occurrence)?.chosen_color = Some(color);
        Ok(())
    }

    pub(crate) fn install_entry_siege_mode(
        &mut self,
        occurrence: ObjectRef,
        mode: SiegeMode,
    ) -> Result<(), StateError> {
        let card = self.object_mut(occurrence)?;
        if card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.phased_out
            || card.face_down
            || card.chosen_siege_mode.is_some()
        {
            return Err(StateError::InvalidMutation(
                "Siege mode requires a fresh exact battlefield arrival",
            ));
        }
        card.chosen_siege_mode = Some(mode);
        Ok(())
    }

    pub(super) fn validate_entry_designation(
        &self,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<(), StateError> {
        let face_up_entry =
            card.zone == Zone::Battlefield && !card.face_down && card.manifest_arrival.is_none();
        let requires = face_up_entry
            && definition
                .entry_rules()
                .any(|rule| matches!(rule, EntryRule::ChooseColor));
        if card.chosen_color.is_some() != requires
            || card.chosen_color == Some(ManaColor::Colorless)
        {
            return Err(StateError::InvalidSnapshot(
                "battlefield designation differs from the admitted entry choice",
            ));
        }
        let requires_siege_mode = face_up_entry
            && definition
                .entry_rules()
                .any(|rule| matches!(rule, EntryRule::ChooseSiegeMode));
        if card.chosen_siege_mode.is_some() != requires_siege_mode {
            return Err(StateError::InvalidSnapshot(
                "battlefield Siege mode differs from the admitted entry choice",
            ));
        }
        Ok(())
    }
}
