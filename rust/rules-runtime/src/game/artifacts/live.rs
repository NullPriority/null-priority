//! Queries that bind immutable card programs to a live game object.

use super::{AbilityDefinition, AuraEnchant, CardDefinition, CardFaceDefinition, CardLayout, CardType};

#[derive(Clone, Copy)]
pub(crate) struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub(crate) const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub(crate) fn iter(self) -> std::iter::Chain<std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>>
    {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>>;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

pub(crate) trait CardDefinitionExt {
    fn live_secondary_face(&self, card: &crate::game::state::Card) -> Option<&CardFaceDefinition>;

    fn live_aura_enchant(&self, card: &crate::game::state::Card) -> Option<&AuraEnchant>;

    fn modal_back_resolves_to_battlefield(&self, stack_card: &crate::game::state::Card) -> bool;

    fn live_face_abilities(&self, card: &crate::game::state::Card) -> &[AbilityDefinition];

    fn live_programs<'a>(&'a self, card: &crate::game::state::Card) -> LiveAbilityPrograms<'a>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &crate::game::state::Card) -> Option<&CardFaceDefinition> {
        use crate::game::state::{FaceState, Zone};
        if card.face_state() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(self.layout, CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc),
            Zone::Stack => self.layout.allows_back_face_on_stack()
                || crate::game::effects::siege_defeat::back_spell(self).is_some(),
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_aura_enchant(&self, card: &crate::game::state::Card) -> Option<&AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card).map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }

    fn modal_back_resolves_to_battlefield(&self, stack_card: &crate::game::state::Card) -> bool {
        stack_card.zone == crate::game::state::Zone::Stack
            && self.layout.allows_non_transformed_back_on_battlefield()
            && self.live_secondary_face(stack_card).is_some_and(|face| {
                !face.card_types.iter().any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery))
            })
    }

    fn live_face_abilities(&self, card: &crate::game::state::Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card).map_or(&self.abilities, |face| &face.abilities)
    }

    fn live_programs<'a>(&'a self, card: &crate::game::state::Card) -> LiveAbilityPrograms<'a> {
        use crate::game::state::{RoomDoor, Zone};
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self.secondary_face.as_ref().map_or(&[][..], |face| face.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else {
                    return LiveAbilityPrograms::single(&[]);
                };
                let left = if doors.is_unlocked(RoomDoor::Left) { self.abilities.as_slice() } else { &[] };
                let right = if doors.is_unlocked(RoomDoor::Right) { secondary } else { &[] };
                return LiveAbilityPrograms([left, right]);
            }
            if card.zone != Zone::Stack {
                return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
            }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }
}
