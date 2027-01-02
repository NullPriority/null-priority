//! Pure extension traits on `np-rules-state-data` types used by `damage`,
//! `life`, `life_replacement`, and `protection`.

use crate::events::{Event, EventError, EventId, EventKind, EventState, EventTimePhase, EventTimeStamp};
use crate::game::artifacts::CardType;
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{
    CommanderDesignationId, ObjectRef, Player, PlayerCounterName, SeatId, State, StateError, Zone,
};
use np_rules_state_data::events::event_time_index::{
    EventTimeIndex, EventTimeVersion, TimeKey, TimeSegment,
};
use np_rules_state_data::events::triggers::{Trigger, TriggerState};

pub(crate) trait CharacteristicFactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
}

impl CharacteristicFactsExt for CharacteristicFacts {
    #[inline]
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
}

pub(crate) trait EventStateExt {
    fn last_event(&self) -> EventId;
    fn append_at(
        &mut self,
        cause: Option<EventId>,
        kind: EventKind,
        time: Option<EventTimeStamp>,
    ) -> Result<EventId, EventError>;
}

impl EventStateExt for EventState {
    #[inline]
    fn last_event(&self) -> EventId {
        self.journal
            .last()
            .map_or(self.prefix_through, |event| event.id)
    }

    fn append_at(
        &mut self,
        cause: Option<EventId>,
        kind: EventKind,
        time: Option<EventTimeStamp>,
    ) -> Result<EventId, EventError> {
        let previous = self.last_event();
        if cause.is_some_and(|c| c.0 == 0 || c > previous) {
            return Err(EventError::Invalid("event cause is absent"));
        }
        let id = EventId(
            previous
                .0
                .checked_add(1)
                .ok_or(EventError::Invalid("event id overflow"))?,
        );
        match (&mut self.event_time, time) {
            (Some(index), Some(time)) => index.append(id, time)?,
            (None, None) => {}
            _ => {
                return Err(EventError::Invalid(
                    "committed event lacks its authorized timing scope",
                ));
            }
        }
        self.journal.push(Event { id, cause, kind });
        Ok(id)
    }
}

pub(crate) trait EventTimeIndexExt: Sized {
    fn append(&mut self, id: EventId, time: EventTimeStamp) -> Result<(), EventError>;
}

impl EventTimeIndexExt for EventTimeIndex {
    fn append(&mut self, id: EventId, time: EventTimeStamp) -> Result<(), EventError> {
        let key = TimeKey {
            revision: time.revision,
            turn_sequence: time.turn_sequence,
            active_player: time.active_player,
            step: time.step,
            step_occurrence: time.step_occurrence,
        };
        if let Some(last) = self.segments.last() {
            if id <= last.first {
                return Err(EventError::Invalid("event time segment is not ascending"));
            }
            if last.time == key {
                return Ok(());
            }
        }
        let _ = EventTimeVersion::V1;
        self.segments.push(TimeSegment { first: id, time: key });
        Ok(())
    }
}

pub(crate) fn capture_event_time(state: &State) -> EventTimeStamp {
    let turn = &state.scheduler.turn;
    EventTimeStamp {
        revision: state.revision(),
        turn_sequence: turn.number,
        active_player: (turn.number != 0).then_some(turn.active),
        phase: EventTimePhase::for_step(turn.step),
        step: turn.step,
        step_occurrence: state.scheduler.step_occurrence,
    }
}

pub(crate) trait TriggerStateExt {
    fn waiting(&self) -> impl Iterator<Item = &Trigger>;
}

impl TriggerStateExt for TriggerState {
    #[inline]
    fn waiting(&self) -> impl Iterator<Item = &Trigger> {
        self.pending.iter().flat_map(|batch| batch.triggers.iter())
    }
}

pub(crate) trait StateDataExt {
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
    fn require_live_seat_mut(
        &mut self,
        seat: SeatId,
        reason: &'static str,
    ) -> Result<&mut Player, StateError>;
    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError>;
    fn commander_damage(
        &mut self,
        seat: SeatId,
        commander: CommanderDesignationId,
        amount: u32,
    ) -> Result<(), StateError>;
    fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef);
    fn mark_damage(
        &mut self,
        reference: ObjectRef,
        amount: u32,
        deathtouch: bool,
    ) -> Result<(), StateError>;
    fn add_player_counters(
        &mut self,
        seat: SeatId,
        name: &PlayerCounterName,
        amount: u32,
    ) -> Result<u32, StateError>;
}

impl StateDataExt for State {
    #[inline]
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError> {
        self.players
            .get_mut(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))
    }

    #[inline]
    fn require_live_seat_mut(
        &mut self,
        seat: SeatId,
        reason: &'static str,
    ) -> Result<&mut Player, StateError> {
        let player = self.player_mut(seat)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
    }

    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError> {
        let player = self.require_live_seat_mut(seat, "life total is final after departure")?;
        player.life = player
            .life
            .checked_add(delta)
            .ok_or(StateError::Limit("life"))?;
        Ok(player.life)
    }

    fn commander_damage(
        &mut self,
        seat: SeatId,
        commander: CommanderDesignationId,
        amount: u32,
    ) -> Result<(), StateError> {
        let damage = self
            .player_mut(seat)?
            .commander_damage
            .entry(commander)
            .or_default();
        *damage = damage
            .checked_add(amount)
            .ok_or(StateError::Limit("commander damage"))?;
        Ok(())
    }

    fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef) {
        if !self.damage_pairs_this_turn.contains(&(source, target)) {
            self.damage_pairs_this_turn.push((source, target));
        }
    }

    fn mark_damage(
        &mut self,
        reference: ObjectRef,
        amount: u32,
        deathtouch: bool,
    ) -> Result<(), StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "damage requires a phased-in battlefield object",
            ));
        }
        let card = self
            .cards
            .get_mut(&reference.id)
            .ok_or(StateError::UnknownObject(reference.id))?;
        card.marked_damage = card
            .marked_damage
            .checked_add(amount)
            .ok_or(StateError::Limit("marked damage"))?;
        card.deathtouch_damage |= deathtouch && amount != 0;
        Ok(())
    }

    fn add_player_counters(
        &mut self,
        seat: SeatId,
        name: &PlayerCounterName,
        amount: u32,
    ) -> Result<u32, StateError> {
        let player = self.require_live_seat_mut(seat, "player counter owner is out of the game")?;
        let entry = player.player_counters.entry(name.clone()).or_default();
        let after = entry
            .checked_add(amount)
            .ok_or(StateError::Limit("player counters"))?;
        *entry = after;
        Ok(after)
    }
}
