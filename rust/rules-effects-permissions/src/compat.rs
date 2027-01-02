//! Pure-data extension helpers over `np-rules-state-data` and `np-card-program`
//! used internally across `np-rules-effects-permissions`.

use np_card_program::artifacts::{CardType, ManaColor};
use np_rules_state_data::effects::spell_names::SpellNameLedger;
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::TurnState;
use np_rules_state_data::state::{Card, ObjectId, ObjectRef, Player, SeatId, State, Zone};

pub fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_color(&self, color: ManaColor) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }

    fn has_color(&self, color: ManaColor) -> bool {
        self.colors.contains(&color)
    }
}

pub trait NativeDecisionReceiptAccessExt {
    fn actor(&self) -> SeatId;
    fn revision(&self) -> u64;
    fn matches_child_action(&self, action: &np_rules_state_data::wire::Action) -> bool;
}

impl NativeDecisionReceiptAccessExt for np_rules_state_data::scheduler::NativeDecisionReceipt {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn revision(&self) -> u64 {
        self.revision
    }
    fn matches_child_action(&self, action: &np_rules_state_data::wire::Action) -> bool {
        self.submitted_child_action.as_ref() == Some(action)
    }
}

pub trait ZoneDetailsAccessExt {
    fn departing_controller(&self) -> Option<SeatId>;
}

impl ZoneDetailsAccessExt for np_rules_state_data::events::ZoneDetails {
    fn departing_controller(&self) -> Option<SeatId> {
        self.participants.as_ref().map(|p| p.controller)
    }
}

pub trait ZoneProposalAccessExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, np_rules_state_data::events::EventError>;
}

impl ZoneProposalAccessExt for np_rules_state_data::events::ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, np_rules_state_data::events::EventError> {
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

pub trait ZoneContinuationAccessExt {
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice;
    fn proposals(&self) -> &[np_rules_state_data::events::ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions;
}

impl ZoneContinuationAccessExt for np_rules_state_data::events::ZoneContinuation {
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice {
        &self.choice
    }
    fn proposals(&self) -> &[np_rules_state_data::events::ZoneProposal] {
        &self.proposals
    }
    fn options(&self) -> &np_rules_state_data::events::ZoneOptions {
        &self.options
    }
}

pub trait DepartureReceiptAccessExt {
    fn left_battlefield_to_graveyard(&self) -> bool;
    fn had_attachment(&self, attachment: ObjectRef) -> bool;
    fn effective(&self) -> Option<&CharacteristicFacts>;
}

impl DepartureReceiptAccessExt for np_rules_state_data::events::departures::DepartureReceipt {
    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
    fn had_attachment(&self, attachment: ObjectRef) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|facts| facts.attachments.contains(&attachment))
    }
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
}

pub trait NextCastSpellScopeAccessExt: Sized {
    fn matches_facts(self, facts: &CharacteristicFacts) -> bool;
}

impl NextCastSpellScopeAccessExt for np_card_program::artifacts::instruction::NextCastSpellScope {
    fn matches_facts(self, facts: &CharacteristicFacts) -> bool {
        match self {
            Self::Creature => facts.has_type(CardType::Creature),
            Self::Noncreature => !facts.has_type(CardType::Creature),
            Self::InstantOrSorcery => {
                facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery)
            }
            Self::Lesson => facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("lesson")),
            Self::Any => true,
        }
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn scheduler(&self) -> &np_rules_state_data::scheduler::SchedulerState;
    fn spell_name_ledger(&self) -> Option<&SpellNameLedger>;
    fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger>;
}

impl StateAccessExt for State {
    fn players(&self) -> &[Player] {
        &self.players
    }

    fn retained_object_definition(&self, object: ObjectId) -> Option<&str> {
        self.card(object)
            .map(|card| card.definition.as_str())
            .or_else(|| {
                self.tombstones
                    .get(&object)
                    .map(|last| last.definition.as_str())
            })
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        self.objects_in(seat, Zone::Library)
            .last()
            .and_then(|id| self.card(*id))
            .map(Card::reference)
    }

    fn scheduler(&self) -> &np_rules_state_data::scheduler::SchedulerState {
        &self.scheduler
    }

    fn spell_name_ledger(&self) -> Option<&SpellNameLedger> {
        self.spell_name_ledger.as_ref()
    }

    fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger> {
        self.spell_name_ledger.as_mut()
    }
}
