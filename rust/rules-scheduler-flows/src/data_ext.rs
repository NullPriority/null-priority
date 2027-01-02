//! Minimal pure-data extension traits on `np-rules-state-data` types used by
//! `np-rules-scheduler-flows`. Mirrors the exact pattern in `np-rules-combat/src/data_ext.rs`.

use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::cost::{CostDeclaration, ModeId};
use np_rules_state_data::events::zone::{ZoneChoice, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventError, ZoneContinuation};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::rule_modes::{MulliganBottomTiming, SchedulerRuleModes};
use np_rules_state_data::scheduler::NativeDecisionReceipt;
use np_rules_state_data::state::{
    Card, GameConfig, ObjectRef, Player, SeatId, State, StateError, Zone,
};
use np_rules_state_data::wire::{Action, DecisionId};

pub(crate) trait GameConfigExt {
    fn effective_free_mulligans(&self, player_count: usize) -> u32;
}

impl GameConfigExt for GameConfig {
    #[inline]
    fn effective_free_mulligans(&self, player_count: usize) -> u32 {
        self.free_mulligans.unwrap_or(u32::from(player_count >= 3))
    }
}

pub(crate) trait StateFlowAccessExt {
    fn starting_player(&self) -> SeatId;
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
    fn config(&self) -> &GameConfig;
    fn battlefield(&self) -> impl Iterator<Item = &Card> + '_;
}

impl StateFlowAccessExt for State {
    #[inline]
    fn starting_player(&self) -> SeatId {
        self.first_player
    }

    #[inline]
    fn players(&self) -> &[Player] {
        &self.players
    }

    #[inline]
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    #[inline]
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players
            .get_mut(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }

    #[inline]
    fn config(&self) -> &GameConfig {
        &self.config
    }

    #[inline]
    fn battlefield(&self) -> impl Iterator<Item = &Card> + '_ {
        self.cards
            .values()
            .filter(|card| card.zone == Zone::Battlefield)
    }
}

pub(crate) trait SchedulerRuleModesExt {
    fn mulligan_bottom_timing(self) -> MulliganBottomTiming;
    fn tracks_upkeep_completion(self) -> bool;
}

impl SchedulerRuleModesExt for SchedulerRuleModes {
    #[inline]
    fn mulligan_bottom_timing(self) -> MulliganBottomTiming {
        self.mulligan_bottom_timing
    }

    #[inline]
    fn tracks_upkeep_completion(self) -> bool {
        self.upkeep_completion
    }
}

pub(crate) trait NativeDecisionReceiptExt {
    fn actor(&self) -> SeatId;
    fn revision(&self) -> u64;
    fn decision(&self) -> DecisionId;
    fn matches_child_action(&self, action: &Action) -> bool;
}

impl NativeDecisionReceiptExt for NativeDecisionReceipt {
    #[inline]
    fn actor(&self) -> SeatId {
        self.actor
    }

    #[inline]
    fn revision(&self) -> u64 {
        self.revision
    }

    #[inline]
    fn decision(&self) -> DecisionId {
        self.decision
    }

    #[inline]
    fn matches_child_action(&self, action: &Action) -> bool {
        self.submitted_child_action.as_ref() == Some(action)
    }
}

pub(crate) trait ZoneProposalExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError>;
}

impl ZoneProposalExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }
}

pub(crate) trait ZoneContinuationExt {
    fn choice(&self) -> &ZoneChoice;
    fn proposals(&self) -> &[ZoneProposal];
    fn options(&self) -> &ZoneOptions;
}

impl ZoneContinuationExt for ZoneContinuation {
    #[inline]
    fn choice(&self) -> &ZoneChoice {
        &self.choice
    }

    #[inline]
    fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }

    #[inline]
    fn options(&self) -> &ZoneOptions {
        &self.options
    }
}

pub(crate) trait CostDeclarationModesExt {
    fn modes(&self) -> &[ModeId];
}

impl CostDeclarationModesExt for CostDeclaration {
    #[inline]
    fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }
}

pub(crate) trait CharacteristicFactsTypeExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CharacteristicFactsTypeExt for CharacteristicFacts {
    #[inline]
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}
