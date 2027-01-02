//! Pure extension traits and compact data types over `np-rules-state-data`
//! used by `np-rules-events-zones`.

use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardFaceDefinition, CardLayout, CardType, CounterKind,
    Keyword, ManaColor,
};
use np_card_program::event_spec::EventTimePhase;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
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
    BestowForm, Card, CommanderDesignationId, FaceState, ObjectId, ObjectRef, Player, RoomDoor,
    SeatId, State, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{Error, ErrorCode};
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

/// Counter-amount delta consumed by `zone.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub before: u32,
    pub after: u32,
}

/// Demand flags passed into `zone.rs` departure capture.
/// Matches `np_rules_events_departures::events::departures::DepartureDemand`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<np_rules_state_data::events::departures::QuantityDemand>,
    #[serde(default)]
    pub counters: bool,
    #[serde(default)]
    pub modified: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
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

#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub fn iter(
        self,
    ) -> std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    > {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    >;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

pub trait CardDefinitionExt: Sized {
    fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition>;
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition>;
    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool;
    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant>;
    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition];
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
}

impl CardDefinitionExt for CardDefinition {
    fn all_face_abilities(&self) -> impl Iterator<Item = &AbilityDefinition> {
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |face| face.abilities.as_slice());
        self.abilities.iter().chain(secondary.iter())
    }

    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition> {
        let face_state = if card.flipped {
            FaceState::Back
        } else {
            card.face_state
        };
        if face_state != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(
                self.layout,
                CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
            ),
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool {
        stack_card.zone == Zone::Stack
            && self.layout.allows_non_transformed_back_on_battlefield()
            && self.live_secondary_face(stack_card).is_some_and(|face| {
                !face
                    .card_types
                    .iter()
                    .any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery))
            })
    }

    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card)
            .map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }

    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card)
            .map_or(&self.abilities, |face| &face.abilities)
    }

    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a> {
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |f| f.abilities.as_slice());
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
            if card.zone != Zone::Stack {
                return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
            }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }
}

pub trait CardAccessExt {
    fn is_bestowed(&self) -> bool;
    fn entered_as_enchantment_only(&self) -> bool;
    fn has_room_unlocked(&self, door: RoomDoor) -> bool;
    fn face_state(&self) -> FaceState;
    fn permanent_statuses(&self) -> PermanentStatuses;
}

impl CardAccessExt for Card {
    #[inline]
    fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(BestowForm::Bestowed)
    }

    #[inline]
    fn entered_as_enchantment_only(&self) -> bool {
        self.enchantment_return.is_some()
    }

    #[inline]
    fn has_room_unlocked(&self, door: RoomDoor) -> bool {
        self.unlocked_doors
            .as_ref()
            .is_some_and(|doors| doors.is_unlocked(door))
    }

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
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> Box<dyn Iterator<Item = SeatId> + '_>;
    fn has_finality_counter(&self, object: ObjectRef) -> bool;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn graveyard_exile_this_turn(&self, owner: SeatId) -> bool;
    fn exile_designation(
        &self,
        object: ObjectRef,
    ) -> Option<np_rules_state_data::state::ExileDesignation>;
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

    #[inline]
    fn players(&self) -> &[Player] {
        &self.players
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

    fn graveyard_exile_this_turn(&self, owner: SeatId) -> bool {
        let turn = self.turn_sequence();
        turn > 0
            && self.player(owner).is_ok_and(|player| player.in_game)
            && (self.play_permissions.graveyard_play_with_exile.get(&owner) == Some(&turn)
                || self.play_permissions.graveyard_cast_with_exile.get(&owner) == Some(&turn))
    }

    fn exile_designation(
        &self,
        object: ObjectRef,
    ) -> Option<np_rules_state_data::state::ExileDesignation> {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .copied()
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

pub trait PaidCostReceiptAccessExt: Sized {
    fn total_mana_spent(&self) -> Result<u32, Error>;
    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_;
}

impl PaidCostReceiptAccessExt for PaidCostReceipt {
    fn total_mana_spent(&self) -> Result<u32, Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Paid mana total overflow"))
        })
    }

    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_ {
        ManaColor::ALL
            .into_iter()
            .filter(move |&color| color != ManaColor::Colorless && self.mana_spent[color.index()] > 0)
    }
}

pub trait ChildQuoteAccessExt {
    fn mana(&self) -> np_rules_state_data::scheduler::child_cast::ChildMana;
}

impl ChildQuoteAccessExt for np_rules_state_data::scheduler::child_cast::ChildQuote {
    #[inline]
    fn mana(&self) -> np_rules_state_data::scheduler::child_cast::ChildMana {
        self.mana
    }
}

pub trait ChildManaAccessExt {
    fn face(self) -> FaceState;
}

impl ChildManaAccessExt for np_rules_state_data::scheduler::child_cast::ChildMana {
    fn face(self) -> FaceState {
        use np_rules_state_data::scheduler::child_cast::ChildMana;
        match self {
            ChildMana::PrintedFace { face, .. }
            | ChildMana::FreeDeclaration { face }
            | ChildMana::TopLibraryDeclaration { face }
            | ChildMana::ExileCohortDeclaration { face } => face,
            ChildMana::SiegeBack => FaceState::Back,
            _ => FaceState::Front,
        }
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

pub trait ExileDesignationKindAccessExt {
    fn expects_face_down(self) -> bool;
}

impl ExileDesignationKindAccessExt for np_rules_state_data::state::ExileDesignationKind {
    #[inline]
    fn expects_face_down(self) -> bool {
        matches!(self, Self::Foretell)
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
