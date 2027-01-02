//! Pure-data extension helpers over `np-rules-state-data` and `np-card-program`
//! used internally across `np-rules-effects-rules`.

use np_card_program::artifacts::{CardType, ManaColor};
use np_rules_state_data::effects::designations::{DayNightDesignation, DesignationState};
use np_rules_state_data::effects::dungeon::{DungeonJourney, DungeonState};
use np_rules_state_data::effects::spell_names::SpellNameLedger;
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::layers::{CharacteristicFacts, PermanentStatuses};
use np_rules_state_data::scheduler::TurnState;
use np_rules_state_data::state::{
    Card, FaceState, ObjectId, ObjectRef, Player, SeatId, State, StateError, Zone,
};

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

pub trait CardAccessExt {
    fn permanent_statuses(&self) -> PermanentStatuses;
    fn face_state(&self) -> FaceState;
    fn transformed_timestamp(&self) -> Option<u64>;
}

impl CardAccessExt for Card {
    fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }

    fn face_state(&self) -> FaceState {
        self.face_state
    }

    fn transformed_timestamp(&self) -> Option<u64> {
        self.transformed_timestamp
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

pub trait PlayerAccessExt {
    fn has_citys_blessing(&self) -> bool;
}

impl PlayerAccessExt for Player {
    fn has_citys_blessing(&self) -> bool {
        self.citys_blessing
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn face_state(&self, occurrence: ObjectRef) -> Option<FaceState>;
    fn transformed_timestamp(&self, occurrence: ObjectRef) -> Option<u64>;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn scheduler(&self) -> &np_rules_state_data::scheduler::SchedulerState;
    fn spell_name_ledger(&self) -> Option<&SpellNameLedger>;
    fn spell_name_ledger_mut(&mut self) -> Option<&mut SpellNameLedger>;
    fn designations_mut(&mut self) -> &mut DesignationState;
    fn is_night(&self) -> bool;
    fn monarch(&self) -> Option<SeatId>;
    fn initiative(&self) -> Option<SeatId>;
    fn dungeon_journey(&self, seat: SeatId) -> Option<&DungeonJourney>;
    fn take_dungeon_state(&mut self) -> DungeonState;
    fn set_dungeon_state(&mut self, dungeon: DungeonState);
    fn take_ring_state(&mut self, seat: SeatId) -> RingState;
    fn set_ring_state(&mut self, seat: SeatId, ring: RingState);
    fn has_citys_blessing(&self, seat: SeatId) -> bool;
    fn grant_citys_blessing(&mut self, seat: SeatId) -> Result<bool, StateError>;
    fn exile_link_for_subject(&self, subject: ObjectRef) -> Option<&np_rules_state_data::state::ExileLink>;
    fn drain_exile_link_for_subject(&mut self, subject: ObjectRef) -> Option<np_rules_state_data::state::ExileLink>;
    fn verify_exile_link_occurrence(
        &self,
        source: ObjectRef,
        subject: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrival_event: np_rules_state_data::events::EventId,
    ) -> Result<np_rules_state_data::state::ExileLink, StateError>;
}

impl StateAccessExt for State {
    fn players(&self) -> &[Player] {
        &self.players
    }

    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> {
        self.card(object)
            .map(|card| card.owner)
            .or_else(|| self.tombstones.get(&object).map(|last| last.owner))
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

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn face_state(&self, occurrence: ObjectRef) -> Option<FaceState> {
        self.object(occurrence).ok().map(|card| card.face_state)
    }

    fn transformed_timestamp(&self, occurrence: ObjectRef) -> Option<u64> {
        self.object(occurrence)
            .ok()
            .and_then(|card| card.transformed_timestamp)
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

    fn designations_mut(&mut self) -> &mut DesignationState {
        &mut self.designations
    }

    fn is_night(&self) -> bool {
        matches!(self.designations.day_night, Some(DayNightDesignation::Night))
    }

    fn monarch(&self) -> Option<SeatId> {
        self.designations.monarch
    }

    fn initiative(&self) -> Option<SeatId> {
        self.dungeon_state.as_ref().and_then(|d| d.initiative)
    }

    fn dungeon_journey(&self, seat: SeatId) -> Option<&DungeonJourney> {
        self.dungeon_state.as_ref().and_then(|d| d.journeys.get(&seat))
    }

    fn take_dungeon_state(&mut self) -> DungeonState {
        self.dungeon_state.take().unwrap_or_default()
    }

    fn set_dungeon_state(&mut self, mut dungeon: DungeonState) {
        use crate::dungeon::DungeonStateExt as _;
        dungeon.prune_empty();
        self.dungeon_state = (!dungeon.is_empty()).then_some(dungeon);
    }

    fn take_ring_state(&mut self, seat: SeatId) -> RingState {
        self.players
            .iter_mut()
            .find(|player| player.id == seat)
            .and_then(|player| player.ring_state.take())
            .unwrap_or_default()
    }

    fn set_ring_state(&mut self, seat: SeatId, ring: RingState) {
        use crate::tempt::RingStateExt as _;
        if let Some(player) = self.players.iter_mut().find(|player| player.id == seat) {
            player.ring_state = (!ring.is_empty()).then_some(ring);
        }
    }

    fn has_citys_blessing(&self, seat: SeatId) -> bool {
        self.player(seat).is_ok_and(|p| p.citys_blessing)
    }

    fn grant_citys_blessing(&mut self, seat: SeatId) -> Result<bool, StateError> {
        let player = self
            .players
            .iter_mut()
            .find(|player| player.id == seat)
            .ok_or(StateError::UnknownSeat(seat))?;
        let gained = !player.citys_blessing;
        player.citys_blessing = true;
        Ok(gained)
    }

    fn exile_link_for_subject(
        &self,
        subject: ObjectRef,
    ) -> Option<&np_rules_state_data::state::ExileLink> {
        self.exile_links.iter().find(|link| link.subject == subject)
    }

    fn drain_exile_link_for_subject(
        &mut self,
        subject: ObjectRef,
    ) -> Option<np_rules_state_data::state::ExileLink> {
        let idx = self
            .exile_links
            .iter()
            .position(|link| link.subject == subject)?;
        Some(self.exile_links.remove(idx))
    }

    fn verify_exile_link_occurrence(
        &self,
        source: ObjectRef,
        subject: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrival_event: np_rules_state_data::events::EventId,
    ) -> Result<np_rules_state_data::state::ExileLink, StateError> {
        self.exile_links
            .iter()
            .copied()
            .find(|link| {
                link.source == source
                    && link.subject == subject
                    && link.lifetime == lifetime
                    && link.arrival_event == arrival_event
            })
            .ok_or(StateError::InvalidMutation(
                "exile link occurrence mismatch or missing",
            ))
    }
}
