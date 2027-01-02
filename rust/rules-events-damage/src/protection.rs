//! Minimal protection matching helper used by `damage.rs`, delegating to
//! `np_card_program::artifacts::protection::eval_protection`.

use crate::damage::SourceColors;
use crate::game::artifacts::protection::{
    ProtectionQuality, ProtectionSubject, eval_protection,
};
use crate::game::artifacts::CardType;
use crate::game::state::SeatId;
use crate::game::wire::Error;

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ProtectionSource {
    pub controller: Option<SeatId>,
    pub card_types: Vec<CardType>,
    pub colors: SourceColors,
    pub mana_value: Option<u32>,
}

impl ProtectionSource {
    pub(crate) fn new(creature: bool, colors: SourceColors) -> Self {
        Self {
            controller: None,
            card_types: if creature {
                vec![CardType::Creature]
            } else {
                Vec::new()
            },
            colors,
            mana_value: None,
        }
    }

    pub(crate) fn from_object(
        card_types: &[CardType],
        colors: SourceColors,
        mana_value: Option<u32>,
    ) -> Self {
        Self {
            controller: None,
            card_types: card_types.to_vec(),
            colors,
            mana_value,
        }
    }

    pub(crate) fn with_controller(mut self, controller: SeatId) -> Self {
        self.controller = Some(controller);
        self
    }
}

pub(crate) fn protected_from(
    grants: &[ProtectionQuality],
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    if grants.is_empty() {
        return Ok(false);
    }
    let Some(src) = source else {
        return Ok(false);
    };
    use crate::damage::SourceColorsExt;
    let (colors, len) = src.colors.unpack();
    let subject = ProtectionSubject {
        controller: src.controller,
        card_types: &src.card_types,
        subtypes: &[],
        colors: &colors[..len],
        mana_value: src.mana_value,
        basic: false,
        legendary: false,
        ongoing: false,
        snow: false,
        world: false,
        is_player: false,
    };
    eval_protection(grants, Some(subject))
}
