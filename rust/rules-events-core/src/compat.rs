//! Pure-data extension helpers over `np-rules-state-data` and `np-card-program`
//! used internally across `np-rules-events-core`. Zero rules execution logic.

use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardType, CounterKind, ManaColor,
};
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition, DelayedTrigger, DelayStatus};
use np_rules_state_data::events::departures::{DepartureHistory, DepartureReceipt, DepartureRow};
use np_rules_state_data::events::{Event, EventId, EventKind, SourceColors, TriggerContext, ZoneDeparture};
use np_rules_state_data::layers::{CharacteristicFacts, PermanentStatuses};
use np_rules_state_data::scheduler::TurnState;
use np_rules_state_data::state::{Card, ExileDesignation, ExileDesignationKind, ObjectId, ObjectRef, Player, SeatId, State, Zone};

pub fn counter_name(kind: CounterKind) -> &'static str {
    kind.name()
}

pub fn require_live_seat(
    state: &State,
    seat: SeatId,
    message: &'static str,
) -> Result<(), np_rules_state_data::events::EventError> {
    if !state.player(seat)?.in_game {
        return Err(np_rules_state_data::events::EventError::Invalid(message));
    }
    Ok(())
}

pub fn require_optional_cause(
    state: &State,
    cause: Option<EventId>,
    message: &'static str,
) -> Result<(), np_rules_state_data::events::EventError> {
    if cause.is_some_and(|event| crate::event_at(state, event).is_none()) {
        return Err(np_rules_state_data::events::EventError::Invalid(message));
    }
    Ok(())
}

pub fn emit_optional_cause(
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, np_rules_state_data::events::EventError> {
    match cause {
        Some(cause) => crate::emit_caused(state, cause, kind),
        None => crate::emit(state, kind),
    }
}

pub(crate) fn turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub(crate) trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}

pub(crate) trait SourceColorsAccessExt {
    fn from_colors(colors: &[ManaColor]) -> Self;
    fn contains(self, color: ManaColor) -> bool;
    fn unpack(self) -> ([ManaColor; 5], usize);
}

impl SourceColorsAccessExt for SourceColors {
    fn from_colors(colors: &[ManaColor]) -> Self {
        let mut bits = 0;
        for color in colors
            .iter()
            .filter(|&&color| color != ManaColor::Colorless)
        {
            bits |= 1 << color.index();
        }
        Self(bits)
    }

    fn contains(self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && (self.0 & (1 << color.index())) != 0
    }

    fn unpack(self) -> ([ManaColor; 5], usize) {
        let mut colors = [ManaColor::Colorless; 5];
        let mut len = 0;
        for color in ManaColor::ALL[..5].iter().copied() {
            if self.contains(color) {
                colors[len] = color;
                len += 1;
            }
        }
        (colors, len)
    }
}

pub(crate) trait CardAccessExt {
    fn permanent_statuses(&self) -> PermanentStatuses;
}

impl CardAccessExt for Card {
    fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }
}

pub(crate) trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn is_renowned(&self, object: ObjectRef) -> bool;
    fn hand_special_exile_actions(&self) -> impl Iterator<Item = &ExileDesignation>;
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
            .or_else(|| self.tombstones.get(&object).map(|last| last.definition.as_str()))
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn is_renowned(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().renowned)
    }

    fn hand_special_exile_actions(&self) -> impl Iterator<Item = &ExileDesignation> {
        self.play_permissions
            .exile_designations
            .values()
            .filter(|row| {
                row.action_event.is_some()
                    || matches!(
                        row.kind,
                        ExileDesignationKind::Foretell | ExileDesignationKind::Plot
                    )
            })
    }
}

pub(crate) trait TriggerContextAccessExt {
    fn is_none(&self) -> bool;
}

impl TriggerContextAccessExt for TriggerContext {
    fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

pub(crate) trait ZoneDepartureAccessExt {
    fn is_physical_card(&self) -> bool;
}

impl ZoneDepartureAccessExt for ZoneDeparture {
    fn is_physical_card(&self) -> bool {
        self.physical.is_some()
    }
}

pub(crate) trait DepartureReceiptAccessExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn damage_while_enchanted(&self) -> Option<bool>;
    fn had_attachment(&self, attachment: ObjectRef) -> bool;
    fn left_battlefield_to_graveyard(&self) -> bool;
}

impl DepartureReceiptAccessExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }

    fn damage_while_enchanted(&self) -> Option<bool> {
        self.facts.damage_while_enchanted
    }

    fn had_attachment(&self, attachment: ObjectRef) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|facts| facts.attachments.contains(&attachment))
    }

    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
}

pub(crate) trait DepartureHistoryAccessExt {
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt>;
    fn discard_member(&self, event: EventId) -> Option<&DepartureReceipt>;
    fn at_event(&self, reference: ObjectRef, event: EventId) -> Option<&DepartureReceipt>;
}

impl DepartureHistoryAccessExt for DepartureHistory {
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt> {
        let index = self
            .0
            .binary_search_by_key(&reference, |row| match row {
                DepartureRow::Committed(receipt) => receipt.before.object,
                DepartureRow::Legacy(legacy) => legacy.subject,
            })
            .ok()?;
        match self.0.get(index)? {
            DepartureRow::Committed(receipt) => Some(receipt),
            DepartureRow::Legacy(_) => None,
        }
    }

    fn discard_member(&self, event: EventId) -> Option<&DepartureReceipt> {
        let mut rows = self.0.iter().filter_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.event == event => Some(receipt),
            _ => None,
        });
        let row = rows.next()?;
        rows.next().is_none().then_some(row)
    }

    fn at_event(&self, reference: ObjectRef, event: EventId) -> Option<&DepartureReceipt> {
        self.get(reference).filter(|receipt| receipt.event == event)
    }
}

pub(crate) trait DelayedTriggerAccessExt {
    fn first_turn(clock: DelayClock) -> u64;
    fn exact_linked_boundary_registration(&self, next_combat: bool) -> bool;
    fn exact_reanimation_registration(&self) -> bool;
    fn repeats(&self) -> bool;
    fn awaits_attack(&self) -> bool;
    fn referred(&self) -> &[ObjectRef];
}

impl DelayedTriggerAccessExt for DelayedTrigger {
    fn first_turn(clock: DelayClock) -> u64 {
        match clock {
            DelayClock::EndStep { turn }
            | DelayClock::EndOfCombat { turn }
            | DelayClock::BeginningCombat { turn }
            | DelayClock::Upkeep { turn, .. }
            | DelayClock::AnyUpkeep { turn }
            | DelayClock::SameTurnAttack { turn, .. }
            | DelayClock::SameTurnSpellCast { turn, .. }
            | DelayClock::SameTurnCreatureOrEnchantmentEntry { turn, .. } => turn,
        }
    }

    fn exact_linked_boundary_registration(&self, next_combat: bool) -> bool {
        self.registration.as_ref().is_some_and(|r| {
            r.repetition == DelayRepetition::Once
                && r.expiration.is_none()
                && r.referred.is_empty()
                && self.clock
                    == if next_combat {
                        DelayClock::BeginningCombat { turn: r.created_turn }
                    } else {
                        DelayClock::EndStep { turn: r.created_turn }
                    }
        })
    }

    fn exact_reanimation_registration(&self) -> bool {
        self.registration.as_ref().is_some_and(|r| {
            r.created_turn == Self::first_turn(self.clock)
                && r.created_after == self.cause
                && r.repetition == DelayRepetition::Once
                && r.expiration.is_none()
                && r.referred.len() == 1
        }) && !self.requires_live_source
    }

    fn repeats(&self) -> bool {
        self.registration
            .as_ref()
            .is_some_and(|registration| registration.repetition == DelayRepetition::EachBoundary)
    }

    fn awaits_attack(&self) -> bool {
        matches!(self.clock, DelayClock::SameTurnAttack { .. })
            && self
                .registration
                .as_ref()
                .is_some_and(|r| r.status == DelayStatus::Waiting)
    }

    fn referred(&self) -> &[ObjectRef] {
        self.registration
            .as_ref()
            .map_or(&[], |registration| registration.referred.as_slice())
    }
}

pub(crate) trait CardDefAccessExt {
    fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_>;
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CardDefAccessExt for CardDefinition {
    fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_> {
        let secondary = self
            .secondary_face
            .as_ref()
            .map(|face| face.abilities.iter())
            .into_iter()
            .flatten();
        Box::new(self.abilities.iter().chain(secondary))
    }

    fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }
}

/// Pure helper matching `Event::kind` when the event is a `PrivateZoneLink`.
pub(crate) fn _keep_event_used(_: &Event) {}
