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
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_color).flatten()
    }

    pub fn chosen_siege_mode(&self, occurrence: ObjectRef) -> Option<SiegeMode> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down)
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
        let card = self.require_present_permanent(
            occurrence,
            "entry color requires a fresh present arrival and one actual color",
        )?;
        if color == ManaColor::Colorless
            || card.incarnation == 0
            || card.face_down
            || card.manifest_arrival.is_some()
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
        let card = self.require_present_permanent(
            occurrence,
            "Siege mode requires a fresh exact battlefield arrival",
        )?;
        if card.incarnation == 0
            || card.face_down
            || card.manifest_arrival.is_some()
            || card.chosen_siege_mode.is_some()
        {
            return Err(StateError::InvalidMutation(
                "Siege mode requires a fresh exact battlefield arrival",
            ));
        }
        self.object_mut(occurrence)?.chosen_siege_mode = Some(mode);
        Ok(())
    }

    pub(super) fn validate_entry_designation(
        &self,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<(), StateError> {
        let color_rules = definition
            .entry_rules()
            .filter(|rule| matches!(rule, EntryRule::ChooseColor))
            .count();
        let siege_mode_rules = definition
            .entry_rules()
            .filter(|rule| matches!(rule, EntryRule::ChooseSiegeMode))
            .count();
        if color_rules > 1 || siege_mode_rules > 1 {
            return Err(StateError::InvalidSnapshot(
                "card definition repeats an entry designation choice",
            ));
        }
        let face_up_entry =
            card.zone == Zone::Battlefield && !card.face_down && card.manifest_arrival.is_none();
        let requires = face_up_entry && color_rules == 1;
        if card.chosen_color.is_some() != requires
            || card.chosen_color == Some(ManaColor::Colorless)
        {
            return Err(StateError::InvalidSnapshot(
                "battlefield designation differs from the admitted entry choice",
            ));
        }
        let requires_siege_mode = face_up_entry && siege_mode_rules == 1;
        if card.chosen_siege_mode.is_some() != requires_siege_mode {
            return Err(StateError::InvalidSnapshot(
                "battlefield Siege mode differs from the admitted entry choice",
            ));
        }
        Ok(())
    }
}
