//! Pure read-only extension traits over `np-rules-state-data` types used by
//! `np-rules-actions-targets`.
//!
//! Contains only field accessors and trivial local queries — no cross-module rules
//! execution (those flow through [`crate::host::ActionsTargetsHost`]).

use crate::artifacts::attachment::AuraEnchant;
use crate::artifacts::cost::{ModeId};
use crate::artifacts::{AbilityDefinition, AbilityId, CardDefinition, CardLayout, CardType, Keyword};
use crate::combat::aims::AttackRecipient;
use crate::events::departures::DepartureReceipt;
use crate::host::LiveAbilityPrograms;
use crate::layers::CharacteristicFacts;
use crate::state::{
    Card, FaceState, GoadDesignation, ObjectRef, RoomDoor, SeatId, State, SyntheticTokenForm, Zone,
};
use std::collections::BTreeSet;

pub const PACKED_ACTIVATION_USE_TAG: u64 = np_game_state::objects::PACKED_ACTIVATION_USE_TAG;
pub const PACKED_ACTIVATION_COUNT_SHIFT: u32 = np_game_state::objects::PACKED_ACTIVATION_COUNT_SHIFT;
pub const PACKED_ACTIVATION_COUNT_MASK: u64 = np_game_state::objects::PACKED_ACTIVATION_COUNT_MASK;
pub const PACKED_ACTIVATION_TURN_MASK: u64 = np_game_state::objects::PACKED_ACTIVATION_TURN_MASK;

fn decode_activation_use(encoded: u64) -> Option<(u64, u32)> {
    if encoded == Card::PACKED_EXHAUST_USED {
        return None;
    }
    if encoded & PACKED_ACTIVATION_USE_TAG == 0 {
        (encoded > 0 && encoded <= PACKED_ACTIVATION_TURN_MASK).then_some((encoded, 1))
    } else {
        let turn = encoded & PACKED_ACTIVATION_TURN_MASK;
        let count =
            ((encoded >> PACKED_ACTIVATION_COUNT_SHIFT) & PACKED_ACTIVATION_COUNT_MASK) as u32;
        (turn > 0 && count >= 2).then_some((turn, count))
    }
}

pub trait CharacteristicFactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: Keyword) -> bool;
}

impl CharacteristicFactsExt for CharacteristicFacts {
    #[inline]
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }

    #[inline]
    fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

pub trait CardDefinitionExt: Sized {
    fn live_secondary_face(&self, card: &Card) -> Option<&crate::artifacts::CardFaceDefinition>;
    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant>;
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
    fn reconfigure_attach_ability(&self) -> Option<&AbilityDefinition>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &Card) -> Option<&crate::artifacts::CardFaceDefinition> {
        if card.face_state != FaceState::Back || card.face_down {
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
            return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
        }
        LiveAbilityPrograms::single(
            self.live_secondary_face(card)
                .map_or(&self.abilities, |face| &face.abilities),
        )
    }

    fn reconfigure_attach_ability(&self) -> Option<&AbilityDefinition> {
        use crate::artifacts::activation_requirements::AttachmentActivation;
        use crate::artifacts::AbilityKind;
        self.abilities.iter().find(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment == Some(AttachmentActivation::ReconfigureAttach)
            )
        })
    }
}

pub trait CardActionsExt {
    fn goad_designations(&self) -> &[GoadDesignation];
    fn is_prepared(&self) -> bool;
}

impl CardActionsExt for Card {
    #[inline]
    fn goad_designations(&self) -> &[GoadDesignation] {
        &self.goad_designations
    }

    #[inline]
    fn is_prepared(&self) -> bool {
        !self.prepared.is_empty()
    }
}

pub trait AttackRecipientExt {
    fn defending_player(self) -> SeatId;
}

impl AttackRecipientExt for AttackRecipient {
    #[inline]
    fn defending_player(self) -> SeatId {
        match self {
            AttackRecipient::Player(seat) => seat,
            AttackRecipient::Object(object) => object.defending_player,
        }
    }
}

pub trait DepartureReceiptExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn left_battlefield_to_graveyard(&self) -> bool;
}

impl DepartureReceiptExt for DepartureReceipt {
    #[inline]
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }

    #[inline]
    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
}

pub trait CostDeclarationExt {
    fn modes(&self) -> &[ModeId];
}

impl CostDeclarationExt for crate::artifacts::cost::CostDeclaration {
    #[inline]
    fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }
}

pub trait StateActionsExt {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn active_player(&self) -> SeatId;
    fn turn_sequence(&self) -> u64;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn activation_exhausted(&self, source: ObjectRef, ability: &AbilityId) -> bool;
    fn activation_uses_this_turn(&self, source: ObjectRef, ability: &AbilityId) -> u32;
    fn chosen_creature_type(&self, source: ObjectRef) -> Option<&str>;
    fn distinct_trigger_modes_used(&self, source: ObjectRef, ability: &str) -> BTreeSet<ModeId>;
}

impl StateActionsExt for State {
    #[inline]
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    #[inline]
    fn active_player(&self) -> SeatId {
        self.scheduler.turn.active
    }

    #[inline]
    fn turn_sequence(&self) -> u64 {
        self.scheduler.turn.number
    }

    #[inline]
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    #[inline]
    fn activation_exhausted(&self, source: ObjectRef, ability: &AbilityId) -> bool {
        self.object(source).ok().is_some_and(|card| {
            card.activation_uses
                .get(ability)
                .copied()
                .is_some_and(|encoded| encoded == Card::PACKED_EXHAUST_USED)
        })
    }

    #[inline]
    fn activation_uses_this_turn(&self, source: ObjectRef, ability: &AbilityId) -> u32 {
        let current_turn = self.turn_sequence();
        if current_turn == 0 {
            return 0;
        }
        self.object(source)
            .ok()
            .and_then(|card| card.activation_uses.get(ability).copied())
            .and_then(decode_activation_use)
            .filter(|(turn, _)| *turn == current_turn)
            .map_or(0, |(_, count)| count)
    }

    #[inline]
    fn chosen_creature_type(&self, source: ObjectRef) -> Option<&str> {
        let card = self.object(source).ok()?;
        (card.zone == Zone::Battlefield && !card.phased_out)
            .then_some(card.chosen_creature_type.as_deref())
            .flatten()
    }

    #[inline]
    fn distinct_trigger_modes_used(&self, source: ObjectRef, ability: &str) -> BTreeSet<ModeId> {
        self.distinct_trigger_modes_this_turn
            .iter()
            .find(|entry| entry.source == source && entry.ability == ability)
            .map(|entry| entry.modes.iter().copied().collect())
            .unwrap_or_default()
    }
}
