//! Per-incarnation battlefield designation installed by an actual entry choice.

use crate::game::artifacts::{CardDefinition, EntryRule, ManaColor};

use super::{Card, ObjectRef, State, StateError, Zone};

impl State {
    pub fn chosen_color(&self, occurrence: ObjectRef) -> Option<ManaColor> {
        self.object(occurrence).ok().and_then(|card| {
            (card.zone == Zone::Battlefield)
                .then_some(card.chosen_color)
                .flatten()
        })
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

    pub(super) fn validate_entry_designation(
        &self,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<(), StateError> {
        let requires = card.zone == Zone::Battlefield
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
        Ok(())
    }
}
