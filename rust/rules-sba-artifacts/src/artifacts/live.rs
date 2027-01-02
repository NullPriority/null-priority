//! Queries that bind immutable card programs to a live game object.

use super::{AbilityDefinition, AuraEnchant, CardDefinition, CardFaceDefinition, CardLayout, CardType};
use np_rules_state::CardExt as _;
use np_rules_state_data::state::{Card, FaceState, RoomDoor, Zone};

#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub fn iter(
        self,
    ) -> std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    > {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    >;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

pub trait CardDefinitionExt: Sized {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition>;

    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant>;

    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool;

    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition];

    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition> {
        if card.face_state() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => {
                matches!(
                    self.layout,
                    CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
                )
            }
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card)
            .map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }

    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool {
        stack_card.zone == Zone::Stack
            && self.layout.allows_non_transformed_back_on_battlefield()
            && self.live_secondary_face(stack_card).is_some_and(|face| {
                !face
                    .card_types
                    .iter()
                    .any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery))
            })
    }

    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card)
            .map_or(&self.abilities, |face| &face.abilities)
    }

    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a> {
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |face| face.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else {
                    return LiveAbilityPrograms::single(&[]);
                };
                let left = if doors.is_unlocked(RoomDoor::Left) {
                    self.abilities.as_slice()
                } else {
                    &[]
                };
                let right = if doors.is_unlocked(RoomDoor::Right) {
                    secondary
                } else {
                    &[]
                };
                return LiveAbilityPrograms([left, right]);
            }
            if card.zone != Zone::Stack {
                return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
            }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }
}
