//! Pure extension traits and compact data types over `np-rules-state-data`
//! used by `np-rules-events-departures`.

use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardType, CounterKind, Keyword, ManaColor,
};
use np_card_program::event_spec::EventTimePhase;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::CombatState;
use np_rules_state_data::events::damage::{DamageKeywords, DamageSource, SourceColors};
use np_rules_state_data::events::event_time_index::{
    EventTimeIndex, EventTimeVersion, TimeKey, TimeSegment,
};
use np_rules_state_data::events::triggers::{Trigger, TriggerState};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, EventState};
use np_rules_state_data::layers::{CharacteristicFacts, PermanentStatuses};
use np_rules_state_data::scheduler::Step;
use np_rules_state_data::state::{
    Card, CommanderDesignationId, FaceState, ObjectId, ObjectRef, SeatId, State,
    SyntheticTokenForm, Zone,
};
use serde::{Deserialize, Serialize};

/// Compact event-time snapshot matching `rules-runtime`'s `EventTimeStamp`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventTimeStamp {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub phase: EventTimePhase,
    pub step: Step,
    pub step_occurrence: u64,
}

/// The caller supplies the source from the correct before/after roster.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Observer {
    pub source: ObjectRef,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
}

/// Counter-amount delta consumed by `destruction_regeneration.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub before: u32,
    pub after: u32,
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
    fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition>;
}

impl CardDefinitionExt for CardDefinition {
    fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition> {
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |face| face.abilities.as_slice());
        self.abilities.iter().chain(secondary.iter())
    }
}

pub trait CardAccessExt {
    fn face_state(&self) -> FaceState;
    fn permanent_statuses(&self) -> PermanentStatuses;
}

impl CardAccessExt for Card {
    #[inline]
    fn face_state(&self) -> FaceState {
        if self.flipped {
            FaceState::Back
        } else {
            self.face_state
        }
    }

    #[inline]
    fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }
}

pub trait StateAccessExt {
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn combat(&self) -> &CombatState;
    fn live_seats(&self) -> Box<dyn Iterator<Item = SeatId> + '_>;
    fn has_finality_counter(&self, object: ObjectRef) -> bool;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
}

impl StateAccessExt for State {
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> {
        self.card(object)
            .map(|c| c.owner)
            .or_else(|| self.tombstones.get(&object).map(|t| t.owner))
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|c| c.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|t| t.reference.incarnation >= reference.incarnation)
    }

    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    #[inline]
    fn combat(&self) -> &CombatState {
        &self.combat
    }

    fn live_seats(&self) -> Box<dyn Iterator<Item = SeatId> + '_> {
        Box::new(self.players.iter().filter(|p| p.in_game).map(|p| p.id))
    }

    fn has_finality_counter(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.counters.get("finality").copied().unwrap_or(0) > 0)
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        self.objects_in(seat, Zone::Library)
            .last()
            .and_then(|id| self.card(*id))
            .map(Card::reference)
    }
}

pub trait TriggerStateExt {
    fn waiting(&self) -> impl Iterator<Item = &Trigger>;
}

impl TriggerStateExt for TriggerState {
    fn waiting(&self) -> impl Iterator<Item = &Trigger> {
        self.pending.iter().flat_map(|batch| batch.triggers.iter())
    }
}

pub trait SourceColorsExt: Sized {
    fn from_colors(colors: &[ManaColor]) -> Self;
}

impl SourceColorsExt for SourceColors {
    fn from_colors(colors: &[ManaColor]) -> Self {
        let mut bits = 0;
        for color in colors.iter().filter(|&&color| color != ManaColor::Colorless) {
            bits |= 1 << color.index();
        }
        Self(bits)
    }
}

pub trait DamageSourceExt: Sized {
    fn from_facts(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>) -> Self;
    fn from_facts_for_catalog(
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
        catalog: &Catalog,
    ) -> Self;
}

impl DamageSourceExt for DamageSource {
    fn from_facts(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>) -> Self {
        Self {
            object: Some(facts.reference),
            controller: facts.controller,
            colors: SourceColors::from_colors(&facts.colors),
            protection_creature: None,
            keywords: DamageKeywords {
                lifelink: facts.keywords.contains(&Keyword::Lifelink),
                deathtouch: facts.keywords.contains(&Keyword::Deathtouch),
                infect: facts.keywords.contains(&Keyword::Infect),
                wither: facts.keywords.contains(&Keyword::Wither),
                toxic: facts.toxic_value,
                commander,
                ..DamageKeywords::default()
            },
        }
    }

    fn from_facts_for_catalog(
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
        catalog: &Catalog,
    ) -> Self {
        let mut source = Self::from_facts(facts, commander);
        if catalog.schema_version() >= 4 {
            source.protection_creature = Some(facts.has_type(CardType::Creature));
        }
        source
    }
}

pub trait ConsumedPlayPermissionAccessExt {
    fn actor(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn cause(&self) -> EventId;
}

impl ConsumedPlayPermissionAccessExt for np_rules_state_data::state::ConsumedPlayPermission {
    #[inline]
    fn actor(&self) -> SeatId {
        self.permission.actor
    }
    #[inline]
    fn object(&self) -> ObjectRef {
        self.permission.object
    }
    #[inline]
    fn cause(&self) -> EventId {
        self.permission.cause
    }
}

pub trait ZoneDepartureExt: Sized {
    fn from_card(card: &Card, discard_actor: Option<SeatId>) -> Self;
}

impl ZoneDepartureExt for np_rules_state_data::events::ZoneDeparture {
    fn from_card(card: &Card, discard_actor: Option<SeatId>) -> Self {
        Self {
            object: card.reference(),
            origin: card.zone,
            definition: card.definition.clone(),
            owner: card.owner,
            controller: card.controller,
            physical: card.physical,
            commander: card.commander,
            discard_actor,
        }
    }
}

pub trait ZoneProposalExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError>;
}

impl ZoneProposalExt for np_rules_state_data::events::ZoneProposal {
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

pub trait ZoneDetailsExt: Sized {
    fn departure(
        participants: Option<np_rules_state_data::events::event_context::ZoneChangeParticipants>,
        before: Option<CharacteristicFacts>,
        token: bool,
        equipped: Option<bool>,
    ) -> Self;
}

impl ZoneDetailsExt for np_rules_state_data::events::subscriptions::ZoneDetails {
    fn departure(
        participants: Option<np_rules_state_data::events::event_context::ZoneChangeParticipants>,
        before: Option<CharacteristicFacts>,
        token: bool,
        equipped: Option<bool>,
    ) -> Self {
        Self {
            before,
            token,
            mana_value: None,
            commander: None,
            kicked_entry: None,
            paid_entry_copy: None,
            unpaid_tribute_link: None,
            madness_cast: None,
            entry_paid_method: None,
            promised_gift: None,
            equipped,
            blocking_before: None,
            controller_attachments: Vec::new(),
            sacrificed: false,
            milled: false,
            entered_face_down: false,
            entered_tapped: None,
            chosen_entry_type: None,
            participants,
        }
    }
}

pub trait EventStateExt {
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
        if cause.is_some_and(|cause| cause.0 == 0 || cause > previous) {
            return Err(EventError::Invalid("event cause is absent"));
        }
        let id = EventId(
            previous
                .0
                .checked_add(1)
                .ok_or(EventError::Invalid("event ID exhausted"))?,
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

    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        self.append_at(cause, kind, None)
    }
}

pub trait TimeKeyExt: Sized {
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

pub trait EventTimeIndexExt: Sized {
    fn start() -> Self;
    fn append(&mut self, id: EventId, time: EventTimeStamp) -> Result<(), EventError>;
    fn time(&self, id: EventId) -> Option<EventTimeStamp>;
}

impl EventTimeIndexExt for EventTimeIndex {
    fn start() -> Self {
        Self {
            version: EventTimeVersion::V1,
            segments: Vec::new(),
        }
    }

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

/// Resolve a trimmed keyword label using `Keyword::label()` (case-insensitive).
pub fn keyword_from_label(label: &str) -> Option<Keyword> {
    let trimmed = label.trim();
    const ALL_KEYWORDS: [Keyword; 63] = [
        Keyword::Flying,
        Keyword::Reach,
        Keyword::Vigilance,
        Keyword::Haste,
        Keyword::Defender,
        Keyword::FirstStrike,
        Keyword::DoubleStrike,
        Keyword::Trample,
        Keyword::Deathtouch,
        Keyword::Lifelink,
        Keyword::Menace,
        Keyword::Hexproof,
        Keyword::Shroud,
        Keyword::Indestructible,
        Keyword::Phasing,
        Keyword::Banding,
        Keyword::Annihilator,
        Keyword::BattleCry,
        Keyword::Cascade,
        Keyword::Changeling,
        Keyword::Convoke,
        Keyword::Decayed,
        Keyword::Delve,
        Keyword::Dethrone,
        Keyword::Devoid,
        Keyword::Exalted,
        Keyword::Extort,
        Keyword::Fear,
        Keyword::Flanking,
        Keyword::Flash,
        Keyword::Forestwalk,
        Keyword::Horsemanship,
        Keyword::Infect,
        Keyword::Intimidate,
        Keyword::Islandwalk,
        Keyword::ArtifactLandwalk,
        Keyword::LegendaryLandwalk,
        Keyword::Desertwalk,
        Keyword::NonbasicLandwalk,
        Keyword::SnowForestwalk,
        Keyword::SnowLandwalk,
        Keyword::SnowSwampwalk,
        Keyword::Melee,
        Keyword::Modular,
        Keyword::Mountainwalk,
        Keyword::Myriad,
        Keyword::Persist,
        Keyword::Plainswalk,
        Keyword::Protection,
        Keyword::Prowess,
        Keyword::Rebound,
        Keyword::Riot,
        Keyword::Shadow,
        Keyword::Skulk,
        Keyword::SplitSecond,
        Keyword::Storm,
        Keyword::Sunburst,
        Keyword::Swampwalk,
        Keyword::Toxic,
        Keyword::Training,
        Keyword::Undying,
        Keyword::Ward,
        Keyword::Wither,
    ];
    ALL_KEYWORDS
        .into_iter()
        .find(|keyword| keyword.label().eq_ignore_ascii_case(trimmed))
}
