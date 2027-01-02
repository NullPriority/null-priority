//! Pure extension traits on `np-rules-state-data` types used by the extracted
//! event domain modules.
//!
//! No runtime side effects or unextracted module dependencies live here; these
//! traits provide method-call parity with `rules-runtime/src/game/{state,layers,events}`.

use crate::events::{Event, EventError, EventId, EventKind, EventState, EventTimePhase, EventTimeStamp};
use crate::game::artifacts::CardType;
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{
    CommanderDesignationId, GameResult, ManaPool, ObjectRef, Player, PlayerCounterName, SeatId,
    State, StateError, Zone,
};
use np_game_state::mana::ManaSourceLot;
use np_rules_state_data::events::event_time_index::{
    EventTimeIndex, EventTimeVersion, TimeKey, TimeSegment,
};
use np_rules_state_data::events::triggers::{Trigger, TriggerId, TriggerState};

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
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError>;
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

    #[inline]
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        self.append_at(cause, kind, None)
    }
}

pub(crate) trait TimeKeyExt: Sized {
    fn stamp(self) -> EventTimeStamp;
}

impl TimeKeyExt for TimeKey {
    fn stamp(self) -> EventTimeStamp {
        EventTimeStamp {
            revision: self.revision,
            turn_sequence: self.turn_sequence,
            active_player: self.active_player,
            phase: EventTimePhase::for_step(self.step),
            step: self.step,
            step_occurrence: self.step_occurrence,
        }
    }
}

pub(crate) trait EventTimeIndexExt: Sized {
    fn append(&mut self, id: EventId, time: EventTimeStamp) -> Result<(), EventError>;
    fn time(&self, id: EventId) -> Option<EventTimeStamp>;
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

    fn time(&self, id: EventId) -> Option<EventTimeStamp> {
        let idx = self.segments.partition_point(|seg| seg.first <= id);
        if idx == 0 {
            return None;
        }
        Some(self.segments[idx - 1].time.stamp())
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
    fn last_id(&self) -> TriggerId;
    fn waiting(&self) -> impl Iterator<Item = &Trigger>;
}

impl TriggerStateExt for TriggerState {
    #[inline]
    fn last_id(&self) -> TriggerId {
        TriggerId(self.last_trigger)
    }

    #[inline]
    fn waiting(&self) -> impl Iterator<Item = &Trigger> {
        self.pending.iter().flat_map(|batch| batch.triggers.iter())
    }
}

pub(crate) trait StateDataExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn player_mut(&mut self, seat: SeatId) -> Result<&mut Player, StateError>;
    fn require_live_seat(&self, seat: SeatId, reason: &'static str) -> Result<&Player, StateError>;
    fn require_live_seat_mut(
        &mut self,
        seat: SeatId,
        reason: &'static str,
    ) -> Result<&mut Player, StateError>;
    fn set_result(&mut self, value: GameResult);
    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError>;
    fn add_mana(&mut self, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, StateError>;
    fn commander_damage(
        &mut self,
        seat: SeatId,
        commander: CommanderDesignationId,
        amount: u32,
    ) -> Result<(), StateError>;
    fn record_damage_pair(&mut self, source: ObjectRef, target: ObjectRef);
    fn mana_source_lots(&self, seat: SeatId) -> Result<&[ManaSourceLot], StateError>;
    fn has_stun_counter(&self, object: ObjectRef) -> bool;
    fn has_plus_one_counter(&self, object: ObjectRef) -> bool;
    fn mark_damage(
        &mut self,
        reference: ObjectRef,
        amount: u32,
        deathtouch: bool,
    ) -> Result<(), StateError>;
    fn set_tapped(&mut self, reference: ObjectRef, tapped: bool) -> Result<(), StateError>;
    fn add_player_counters(
        &mut self,
        seat: SeatId,
        name: &PlayerCounterName,
        amount: u32,
    ) -> Result<u32, StateError>;
    fn dungeon_journey(
        &self,
        seat: SeatId,
    ) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney>;
    fn initiative(&self) -> Option<SeatId>;
    fn take_dungeon_state(&mut self) -> np_rules_state_data::effects::dungeon::DungeonState;
    fn set_dungeon_state(&mut self, value: np_rules_state_data::effects::dungeon::DungeonState);
    fn commander_colors(
        &self,
        catalog: &crate::game::artifacts::Catalog,
        seat: SeatId,
    ) -> Result<Vec<crate::game::artifacts::ManaColor>, StateError>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn counter_subject_is_live(
        &self,
        card: &crate::game::state::Card,
        counter: crate::game::artifacts::CounterKind,
    ) -> bool;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn scry_candidates(&self, owner: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
    fn mark_empty_draw_attempt(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn synthetic_token_form(
        &self,
        reference: ObjectRef,
    ) -> Option<&np_rules_state_data::state::SyntheticTokenForm>;
}

pub(crate) trait ZoneProposalExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError>;
}

impl ZoneProposalExt for np_rules_state_data::events::zone::ZoneProposal {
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
    fn proposals(&self) -> &[np_rules_state_data::events::zone::ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions;
}

impl ZoneContinuationExt for np_rules_state_data::events::zone::ZoneContinuation {
    #[inline]
    fn proposals(&self) -> &[np_rules_state_data::events::zone::ZoneProposal] {
        &self.proposals
    }

    #[inline]
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions {
        &self.options
    }
}

pub(crate) trait PrivateZoneLinkExt {
    fn owned_draw_predecessor(&self, owner: SeatId) -> Option<ObjectRef>;
}

impl PrivateZoneLinkExt for np_rules_state_data::events::departures::PrivateZoneLink {
    #[inline]
    fn owned_draw_predecessor(&self, owner: SeatId) -> Option<ObjectRef> {
        (self.owner == owner && self.origin == Zone::Library && self.destination == Zone::Hand)
            .then_some(self.prior)
    }
}

pub(crate) trait DrawHistoryExt {
    fn advance(
        &mut self,
        seat: SeatId,
        turn: u64,
        in_own_step: bool,
    ) -> Result<np_rules_state_data::events::subscriptions::DrawFacts, EventError>;
}

impl DrawHistoryExt for np_rules_state_data::events::subscriptions::DrawHistory {
    fn advance(
        &mut self,
        seat: SeatId,
        turn: u64,
        in_own_step: bool,
    ) -> Result<np_rules_state_data::events::subscriptions::DrawFacts, EventError> {
        if self.turn != Some(turn) {
            self.turn = Some(turn);
            self.seats.clear();
        }
        let counts = self.seats.entry(seat).or_default();
        counts.total = counts
            .total
            .checked_add(1)
            .ok_or(EventError::Invalid("draw count overflow"))?;
        let own_step_ordinal = if in_own_step {
            counts.own_step = counts
                .own_step
                .checked_add(1)
                .ok_or(EventError::Invalid("own draw step count overflow"))?;
            Some(counts.own_step)
        } else {
            None
        };
        Ok(np_rules_state_data::events::subscriptions::DrawFacts {
            turn,
            ordinal: counts.total,
            own_step_ordinal,
        })
    }
}

pub(crate) trait DungeonJourneyExt {
    fn has_completed_any(&self) -> bool;
}

impl DungeonJourneyExt for np_rules_state_data::effects::dungeon::DungeonJourney {
    #[inline]
    fn has_completed_any(&self) -> bool {
        self.completed > 0 || !self.completed_by_dungeon.is_empty()
    }
}

pub(crate) trait PlayerSpeedExt {
    fn start_your_engines_speed(&mut self) -> bool;
}

impl PlayerSpeedExt for Player {
    fn start_your_engines_speed(&mut self) -> bool {
        if self.speed.is_none() {
            self.speed = Some(1);
            true
        } else {
            false
        }
    }
}

impl StateDataExt for State {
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
    fn require_live_seat(&self, seat: SeatId, reason: &'static str) -> Result<&Player, StateError> {
        let player = self
            .players
            .get(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(player)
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

    #[inline]
    fn set_result(&mut self, value: GameResult) {
        self.result = Some(value);
    }

    fn add_life(&mut self, seat: SeatId, delta: i32) -> Result<i32, StateError> {
        let player = self.require_live_seat_mut(seat, "life total is final after departure")?;
        player.life = player
            .life
            .checked_add(delta)
            .ok_or(StateError::Limit("life"))?;
        Ok(player.life)
    }

    fn add_mana(&mut self, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, StateError> {
        let player = self.player_mut(seat)?;
        let mut next = [0u32; 6];
        for i in 0..6 {
            next[i] = player.mana[i]
                .checked_add(bundle[i])
                .ok_or(StateError::Limit("mana pool"))?;
        }
        player.mana = next;
        Ok(next)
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

    fn mana_source_lots(&self, seat: SeatId) -> Result<&[ManaSourceLot], StateError> {
        let player = self
            .players
            .get(usize::from(seat.0))
            .ok_or(StateError::UnknownSeat(seat))?;
        Ok(&player.mana_lots)
    }

    fn has_stun_counter(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|c| c.counters.get("stun").copied().unwrap_or(0) > 0)
    }

    fn has_plus_one_counter(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|c| c.counters.get("+1/+1").copied().unwrap_or(0) > 0)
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

    fn set_tapped(&mut self, reference: ObjectRef, tapped: bool) -> Result<(), StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "only a phased-in battlefield object can tap or untap",
            ));
        }
        let card = self
            .cards
            .get_mut(&reference.id)
            .ok_or(StateError::UnknownObject(reference.id))?;
        card.tapped = tapped;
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

    fn dungeon_journey(
        &self,
        seat: SeatId,
    ) -> Option<&np_rules_state_data::effects::dungeon::DungeonJourney> {
        self.dungeon_state.as_ref().and_then(|d| d.journeys.get(&seat))
    }

    #[inline]
    fn initiative(&self) -> Option<SeatId> {
        self.dungeon_state.as_ref().and_then(|d| d.initiative)
    }

    fn take_dungeon_state(&mut self) -> np_rules_state_data::effects::dungeon::DungeonState {
        self.dungeon_state.take().unwrap_or_default()
    }

    fn set_dungeon_state(&mut self, value: np_rules_state_data::effects::dungeon::DungeonState) {
        self.dungeon_state = if value.initiative.is_none() && value.journeys.is_empty() {
            None
        } else {
            Some(value)
        };
    }

    fn commander_colors(
        &self,
        catalog: &crate::game::artifacts::Catalog,
        seat: SeatId,
    ) -> Result<Vec<crate::game::artifacts::ManaColor>, StateError> {
        use crate::game::artifacts::ManaColor;
        self.player(seat)?;
        let mut mask = [false; 6];
        for card in self
            .cards
            .values()
            .filter(|card| card.owner == seat && card.commander.is_some())
        {
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| StateError::UnknownCard(card.definition.clone()))?;
            for color in &definition.color_identity {
                if *color != ManaColor::Colorless {
                    mask[color.index()] = true;
                }
            }
        }
        Ok(ManaColor::ALL
            .into_iter()
            .filter(|color| mask[color.index()])
            .collect())
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.cards
            .get(&reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn counter_subject_is_live(
        &self,
        card: &crate::game::state::Card,
        counter: crate::game::artifacts::CounterKind,
    ) -> bool {
        if card.zone == Zone::Battlefield {
            return !card.phased_out;
        }
        counter == crate::game::artifacts::CounterKind::Time
            && card.zone == Zone::Exile
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        let id = self.objects_in(seat, Zone::Library).last().copied()?;
        self.cards.get(&id).map(crate::game::state::Card::reference)
    }

    fn scry_candidates(&self, owner: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        self.require_live_seat(owner, "library owner is out of the game")?;
        Ok(self
            .objects_in(owner, Zone::Library)
            .iter()
            .rev()
            .take(count)
            .filter_map(|id| self.cards.get(id).map(crate::game::state::Card::reference))
            .collect())
    }

    fn mark_empty_draw_attempt(&mut self, seat: SeatId) -> Result<(), StateError> {
        self.require_live_seat_mut(seat, "drawer is out of the game")?
            .attempted_empty_draw = true;
        Ok(())
    }

    #[inline]
    fn synthetic_token_form(
        &self,
        reference: ObjectRef,
    ) -> Option<&np_rules_state_data::state::SyntheticTokenForm> {
        self.cards
            .get(&reference.id)
            .and_then(|card| card.synthetic_token_form.as_ref())
    }
}
