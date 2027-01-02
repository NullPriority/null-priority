//! Pure extension traits over `np-rules-state-data` types used by
//! `np-rules-scheduler-core`.
//!
//! Contains only field accessors and trivial local queries — all cross-module
//! rules execution goes through [`crate::host::SchedulerCoreHost`].

use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardFaceDefinition, CardLayout, CardType, Keyword,
};
use np_rules_state_data::artifacts::cost::{CostDeclaration, PaidCostReceipt};
use np_rules_state_data::combat::CombatState;
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, EventKind, ReplacementChoice, TriggerContext, ZoneDetails,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::sba::SbaChoice;
use np_rules_state_data::state::{Card, FaceState, GameConfig, ObjectId, ObjectRef, Player, SeatId, State, StateError, Zone};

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

pub trait CardDefinitionExt {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition>;
    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition];
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition> {
        if card.face_state_eff() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => {
                matches!(self.layout, CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc)
            }
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card).map_or(&self.abilities, |f| &f.abilities)
    }
}

pub trait CardExt {
    fn face_state(&self) -> FaceState;
    fn face_state_eff(&self) -> FaceState;
    fn is_bestowed(&self) -> bool;
    fn bestow_reverted_on_stack(&self) -> bool;
    fn is_commander(&self) -> bool;
}

impl CardExt for Card {
    #[inline]
    fn face_state(&self) -> FaceState {
        self.face_state
    }
    #[inline]
    fn face_state_eff(&self) -> FaceState {
        self.face_state
    }
    #[inline]
    fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(np_rules_state_data::state::BestowForm::Bestowed)
    }
    #[inline]
    fn bestow_reverted_on_stack(&self) -> bool {
        self.bestow_form == Some(np_rules_state_data::state::BestowForm::RevertedOnStack)
    }
    #[inline]
    fn is_commander(&self) -> bool {
        self.commander.is_some()
    }
}

pub trait CardObjectsExt {}
impl CardObjectsExt for Card {}

pub trait PlayerExt {
    fn is_in_game(&self) -> bool;
}
impl PlayerExt for Player {
    #[inline]
    fn is_in_game(&self) -> bool {
        self.in_game
    }
}

pub trait GameConfigExt {}
impl GameConfigExt for GameConfig {}

pub trait StateExt {
    fn starting_player(&self) -> SeatId;
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
    fn card_mut(&mut self, id: np_rules_state_data::state::ObjectId) -> Option<&mut Card>;
}

impl StateExt for State {
    #[inline]
    fn starting_player(&self) -> SeatId {
        self.first_player
    }
    #[inline]
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players.get_mut(usize::from(seat.0)).ok_or(StateError::UnknownSeat(seat))
    }
    #[inline]
    fn card_mut(&mut self, id: ObjectId) -> Option<&mut Card> {
        self.cards.get_mut(&id)
    }
}

pub trait StateManaExt {}
impl StateManaExt for State {}

pub trait StateObjectsExt {}
impl StateObjectsExt for State {}

pub trait StatePlayPermissionsExt {}
impl StatePlayPermissionsExt for State {}

pub trait StateTransactionExt {}
impl StateTransactionExt for State {}

pub trait CombatStateExt {}
impl CombatStateExt for CombatState {}

pub trait CostDeclarationExt {
    fn modes(&self) -> &[np_rules_state_data::state::ModeId];
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32>;
}
impl CostDeclarationExt for CostDeclaration {
    #[inline]
    fn modes(&self) -> &[np_rules_state_data::state::ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }
    #[inline]
    fn repetitions(&self, slot: np_card_program::artifacts::cost::CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }
}

pub trait PaidCostReceiptExt {}
impl PaidCostReceiptExt for PaidCostReceipt {}

pub trait EventKindExt {}
impl EventKindExt for EventKind {}

pub trait TriggerContextExt {}
impl TriggerContextExt for TriggerContext {}

pub trait ZoneDetailsZoneExt {}
impl ZoneDetailsZoneExt for ZoneDetails {}

pub trait SbaChoiceExt {
    fn actor(&self) -> SeatId;
}

impl SbaChoiceExt for SbaChoice {
    #[inline]
    fn actor(&self) -> SeatId {
        match self {
            Self::Legend { controller, .. } => *controller,
            Self::Commander(decision) => decision.owner,
            Self::BattleProtector { controller, .. } => *controller,
        }
    }
}

pub trait DamageContinuationExt {
    fn choice(&self) -> &ReplacementChoice;
    fn proposals(&self) -> &[DamageProposal];
}

impl DamageContinuationExt for DamageContinuation {
    #[inline]
    fn choice(&self) -> &ReplacementChoice {
        &self.choice
    }
    #[inline]
    fn proposals(&self) -> &[DamageProposal] {
        &self.proposals
    }
}

// Convenience helper for ObjectRef lookups
#[allow(dead_code)]
pub(crate) fn _unused_ref(_: ObjectRef) {}
