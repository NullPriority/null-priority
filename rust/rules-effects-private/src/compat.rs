//! Pure-data helpers and extension traits over `np-rules-state-data` and
//! `np-card-program` used across `np-rules-effects-private`. Zero rules
//! execution logic.

use np_card_program::artifacts::CardType;
use np_rules_state_data::effects::library::LibraryRequest;
use np_rules_state_data::effects::{EffectContinuation, InstructionFrame, PendingInstruction};
use np_rules_state_data::events::departures::{DepartureFacts, DepartureReceipt};
use np_rules_state_data::events::zone::{ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{Event, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, Player, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext};

use crate::host::{EffectDecision, EffectProgress, EffectsPrivateHost, InstructionOutcome};

pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub fn pending_effect(
    host: &dyn EffectsPrivateHost,
    entry: &StackEntry,
    pending: PendingInstruction,
) -> EffectProgress {
    let effect = EffectContinuation {
        frame: InstructionFrame::from(entry),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    let actor = host.effect_continuation_actor(&effect);
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation: effect,
    })
}

pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    let rows = &state.events.journal;
    let index = rows.binary_search_by_key(&id, |event| event.id).ok()?;
    rows.get(index)
}

pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

pub fn zone_is_public(zone: Zone) -> bool {
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Stack | Zone::Command
    )
}

pub trait CardAccessExt {
    fn reference(&self) -> ObjectRef;
}

impl CardAccessExt for Card {
    fn reference(&self) -> ObjectRef {
        ObjectRef {
            id: self.id,
            incarnation: self.incarnation,
        }
    }
}

pub trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}

pub trait DepartureReceiptAccessExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn quantity(
        &self,
        demand: &np_rules_state_data::events::departures::QuantityDemand,
    ) -> Option<&np_rules_state_data::events::departures::QuantitySeal>;
}

impl DepartureReceiptAccessExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
    fn quantity(
        &self,
        demand: &np_rules_state_data::events::departures::QuantityDemand,
    ) -> Option<&np_rules_state_data::events::departures::QuantitySeal> {
        self.facts
            .quantities
            .iter()
            .find(|seal| &seal.demand == demand)
    }
}

pub trait ZoneContinuationAccessExt {
    fn choice(&self) -> &np_rules_state_data::events::zone::ZoneChoice;
    fn proposals(&self) -> &[np_rules_state_data::events::zone::ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions;
}

impl ZoneContinuationAccessExt for np_rules_state_data::events::zone::ZoneContinuation {
    fn choice(&self) -> &np_rules_state_data::events::zone::ZoneChoice {
        &self.choice
    }
    fn proposals(&self) -> &[np_rules_state_data::events::zone::ZoneProposal] {
        &self.proposals
    }
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions {
        &self.options
    }
}

pub trait NativeDecisionReceiptAccessExt {
    fn actor(&self) -> SeatId;
}

impl NativeDecisionReceiptAccessExt for np_rules_state_data::scheduler::NativeDecisionReceipt {
    fn actor(&self) -> SeatId {
        self.actor
    }
}

pub trait PrivateDomainAccessExt {
    fn actor(&self) -> SeatId;
    fn owner(&self) -> SeatId;
    fn scope(&self) -> np_rules_state_data::state::PrivateZoneScope;
    fn subjects(&self) -> &[ObjectRef];
}

impl PrivateDomainAccessExt for np_rules_state_data::state::PrivateDomain {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn owner(&self) -> SeatId {
        self.owner
    }
    fn scope(&self) -> np_rules_state_data::state::PrivateZoneScope {
        self.scope
    }
    fn subjects(&self) -> &[ObjectRef] {
        &self.subjects
    }
}

pub trait ZoneProposalAccessExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError>;
    fn with_discard_actor(self, actor: SeatId) -> Self;
}

impl ZoneProposalAccessExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, StateError> {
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
    fn with_discard_actor(mut self, actor: SeatId) -> Self {
        self.discard_actor = Some(actor);
        self
    }
}

pub trait PaidCostReceiptAccessExt {
    fn departure_for_source(&self) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost>;
}

impl PaidCostReceiptAccessExt for np_rules_state_data::actions::PaidCostReceipt {
    fn departure_for_source(&self) -> Option<&np_rules_state_data::artifacts::cost::PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| {
            self.objects
                .iter()
                .find(|paid| paid.object == self.announced_source)
        })
    }
}

pub trait AttackRecipientAccessExt {
    fn defending_player(self) -> SeatId;
}

impl AttackRecipientAccessExt for np_rules_state_data::combat::AttackRecipient {
    fn defending_player(self) -> SeatId {
        match self {
            Self::Player(seat) => seat,
            Self::Object(object) => object.defending_player,
        }
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn active_player(&self) -> SeatId;
    fn revision(&self) -> u64;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn require_live_seat(&self, seat: SeatId, message: &'static str) -> Result<(), StateError>;
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
}

impl StateAccessExt for State {
    fn players(&self) -> &[Player] {
        &self.players
    }

    fn active_player(&self) -> SeatId {
        self.scheduler.turn.active
    }

    fn revision(&self) -> u64 {
        self.revision
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.object(reference).is_ok()
    }

    fn require_live_seat(&self, seat: SeatId, message: &'static str) -> Result<(), StateError> {
        if !self.player(seat)?.in_game {
            return Err(StateError::InvalidMutation(message));
        }
        Ok(())
    }

    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players
            .get_mut(seat.0 as usize)
            .ok_or(StateError::UnknownSeat(seat))
    }
}

pub trait LibraryRequestAccessExt {
    fn reveal_until_order_request(
        entry: &StackEntry,
        owner: SeatId,
        path: np_card_program::artifacts::instruction_path::InstructionPath,
        instruction: np_card_program::artifacts::library::LibraryInstruction,
        cards: Vec<ObjectRef>,
    ) -> Self;
}

impl LibraryRequestAccessExt for LibraryRequest {
    fn reveal_until_order_request(
        entry: &StackEntry,
        actor: SeatId,
        path: np_card_program::artifacts::instruction_path::InstructionPath,
        instruction: np_card_program::artifacts::library::LibraryInstruction,
        remainder: Vec<ObjectRef>,
    ) -> Self {
        Self {
            stack: entry.id,
            actor,
            path,
            instruction,
            inspected: remainder,
            subject: None,
        }
    }
}

/// Pure reply slot constants and closed-domain decoders mirrored from
/// `rules-runtime/src/game/scheduler/replies.rs`.
pub(crate) mod replies {
    use np_rules_state_data::state::ObjectRef;
    use np_rules_state_data::wire::{ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
    use std::collections::BTreeSet;

    pub(crate) const SEARCH_CARDS: &str = "search_cards";
    pub(crate) const SELECTION_CARDS: &str = "selection_cards";
    pub(crate) const ALTERNATIVE_DISCARD_QUALIFYING: &str = "alternative_discard_qualifying";
    pub(crate) const LIBRARY_BOTTOM_ORDER: &str = "library_bottom_order";
    pub(crate) const LIBRARY_GRAVEYARD_ORDER: &str = "library_graveyard_order";

    pub(crate) fn decode_search_cards(
        selection: &Selection,
        offered: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        decode_card_selection(selection, SEARCH_CARDS, offered, min, max)
    }

    pub(crate) fn decode_library_remainder_order(
        selection: &Selection,
        slot: &str,
        remaining: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error> {
        decode_card_selection(selection, slot, remaining, remaining.len(), remaining.len())
    }

    pub(crate) fn decode_selection_cards(
        selection: &Selection,
        offered: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        decode_card_selection(selection, SELECTION_CARDS, offered, min, max)
    }

    pub(crate) fn decode_alternative_discard(
        selection: &Selection,
        qualifying: &[ObjectRef],
        eligible: &[ObjectRef],
        fallback_count: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        let qualifying_allowed = exact_domain(qualifying)?;
        let eligible_allowed = exact_domain(eligible)?;
        if fallback_count == 0 || fallback_count > eligible_allowed.len() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Issued alternative discard bounds are inconsistent",
            ));
        }
        let mut qual_values: Option<&[ChoiceValue]> = None;
        let mut fallback_values: Option<&[ChoiceValue]> = None;
        for choice in &selection.choices {
            match choice.slot.as_str() {
                ALTERNATIVE_DISCARD_QUALIFYING if qual_values.is_none() => {
                    qual_values = Some(choice.values.as_slice());
                }
                SELECTION_CARDS if fallback_values.is_none() => {
                    fallback_values = Some(choice.values.as_slice());
                }
                ALTERNATIVE_DISCARD_QUALIFYING => {
                    return Err(slot_error(
                        ALTERNATIVE_DISCARD_QUALIFYING,
                        "Repeated alternative discard slot",
                    ));
                }
                SELECTION_CARDS => {
                    return Err(slot_error(
                        SELECTION_CARDS,
                        "Repeated alternative discard slot",
                    ));
                }
                _ => {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Invalid alternative discard reply slots",
                    ));
                }
            }
        }
        let qual_slice = qual_values.unwrap_or(&[]);
        let fallback_slice = fallback_values.unwrap_or(&[]);
        match (qual_slice.is_empty(), fallback_slice.is_empty()) {
            (false, true) => {
                if qual_slice.len() != 1 {
                    return Err(slot_error(
                        ALTERNATIVE_DISCARD_QUALIFYING,
                        "Alternative discard qualifying branch requires exactly one card",
                    ));
                }
                let mut found = Vec::with_capacity(1);
                append_objects(
                    &mut found,
                    &mut BTreeSet::new(),
                    &qualifying_allowed,
                    qual_slice,
                    ALTERNATIVE_DISCARD_QUALIFYING,
                )?;
                Ok(found)
            }
            (true, false) => {
                if fallback_slice.len() != fallback_count {
                    return Err(slot_error(
                        SELECTION_CARDS,
                        "Invalid number of fallback discard selections",
                    ));
                }
                let mut found = Vec::with_capacity(fallback_count);
                append_objects(
                    &mut found,
                    &mut BTreeSet::new(),
                    &eligible_allowed,
                    fallback_slice,
                    SELECTION_CARDS,
                )?;
                Ok(found)
            }
            _ => Err(Error::new(
                ErrorCode::InvalidSelection,
                "Alternative discard must choose either the qualifying card or the fallback subset",
            )),
        }
    }

    fn decode_card_selection(
        selection: &Selection,
        slot: &str,
        offered: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        let allowed = exact_domain(offered)?;
        if min > max || min > allowed.len() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Issued card choice domain and bounds are inconsistent",
            ));
        }
        let values = match selection.choices.as_slice() {
            [] => &[][..],
            [choice] if choice.slot == slot => choice.values.as_slice(),
            _ => return Err(slot_error(slot, "Invalid card reply slots")),
        };
        if !(min..=max).contains(&values.len()) {
            return Err(slot_error(slot, "Invalid number of card selections"));
        }
        let mut found = Vec::with_capacity(values.len());
        append_objects(&mut found, &mut BTreeSet::new(), &allowed, values, slot)?;
        Ok(found)
    }

    fn exact_domain(domain: &[ObjectRef]) -> Result<BTreeSet<ObjectRef>, Error> {
        let objects: BTreeSet<_> = domain.iter().copied().collect();
        if objects.len() != domain.len() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Issued private choice contains duplicate incarnations",
            ));
        }
        Ok(objects)
    }

    fn append_objects(
        output: &mut Vec<ObjectRef>,
        seen: &mut BTreeSet<ObjectRef>,
        allowed: &BTreeSet<ObjectRef>,
        values: &[ChoiceValue],
        slot: &str,
    ) -> Result<(), Error> {
        for value in values {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = value
            else {
                return Err(slot_error(slot, "Expected an offered object"));
            };
            if !allowed.contains(object) || !seen.insert(*object) {
                return Err(slot_error(
                    slot,
                    "Object was duplicated or outside the current offer",
                ));
            }
            output.push(*object);
        }
        Ok(())
    }

    fn slot_error(slot: &str, detail: &str) -> Error {
        Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
            slot: Some(slot.into()),
            ..ErrorContext::default()
        })
    }
}
