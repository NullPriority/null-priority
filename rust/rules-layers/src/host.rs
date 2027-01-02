//! Host trait and minimal pure-data helpers bridging `np-rules-layers` to `np-rules-native`.

use std::collections::BTreeSet;
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, CardFaceDefinition, CardLayout};
use np_rules_state_data::artifacts::{Catalog, CounterKind};
use np_rules_state_data::combat::{AttackAssignment, AttackBand, AttackRecipient, BlockAssignment, CombatState};
use np_rules_state_data::effects::designations::DayNightDesignation;
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::events::{DamageTarget, Event, EventError, EventId, EventKind, ZoneDetails};
use np_rules_state_data::layers::{PermanentStatuses, SoulbondPair, SourceContinuityHistory};
use np_rules_state_data::scheduler::{StackEntry, TurnState};
use np_rules_state_data::state::{
    AttachmentEffect, BestowForm, Card, ExileDesignation, ExileLink, ExileLinkLifetime, FaceState,
    GoadDesignation, ObjectId, ObjectRef, Player, PlayerCounterName, RoomDoor, SeatId, State,
    StateError, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::Error;

/// Active object-to-object attachment link returned by [`LayerHost::current_object_attachment`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    pub effect: Option<AttachmentEffect>,
}

/// Host callbacks for unextracted runtime queries used during layer evaluation.
pub trait LayerHost {
    fn current_object_attachment(&self, state: &State, source: ObjectRef) -> Result<Option<AttachmentLink>, Error>;
    fn attack_recipient(&self, state: &State, attacker: ObjectRef) -> Option<AttackRecipient>;
    fn attack_scope_receipt(&self, state: &State) -> Option<EventId>;
    fn event_turn_sequence(&self, state: &State, id: EventId) -> Option<u64>;
    fn event_change_players(&self, state: &State, id: EventId) -> Vec<SeatId>;
    fn crime_actors_in_turn(&self, state: &State, turn_sequence: u64) -> Vec<SeatId>;
    fn has_committed_crime_in_turn(&self, state: &State, turn_sequence: u64, actor: SeatId) -> bool {
        self.crime_actors_in_turn(state, turn_sequence).contains(&actor)
    }
    fn controller_created_token_this_turn(&self, state: &State, creator: SeatId) -> bool;
    fn controller_tokens_created_this_turn(&self, state: &State, creator: SeatId) -> Result<i64, Error>;
    fn suspend_creature_cast(&self, state: &State, catalog: &Catalog, receipt: EventId) -> Result<Option<(EventId, ObjectRef, SeatId)>, Error>;
    fn start_source_continuity(&self, state: &mut State, object: ObjectRef) -> Result<SourceContinuityHistory, StateError>;
    fn next_timestamp(&self, state: &mut State) -> Result<u64, StateError>;
    fn paid_prepared_inset<'a>(&self, state: &State, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition>;
    fn exile_designation(&self, state: &State, object: ObjectRef) -> Option<ExileDesignation>;
    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_foretold(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn linked_exile_return_targets(&self, state: &State, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<(ObjectRef, SeatId)>;
    fn linked_exile_return_targets_checked(&self, state: &State, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ObjectRef, SeatId)>, StateError>;
    fn return_linked_exiled_links(&self, state: &State, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ExileLink, SeatId)>, StateError>;
    fn has_completed_dungeon(&self, state: &State, seat: SeatId) -> bool;
    fn effective_blocks(&self, state: &State) -> Vec<BlockAssignment>;
    fn profile_scope(&self, _name: &'static str) {}
}

pub(crate) mod prelude {
    pub(crate) use super::{
        CardAccessExt as _, CardDefinitionExt as _, CombatAccessExt as _, LayerHost,
        PlayerAccessExt as _, RingStateAccessExt as _, StateAccessExt as _,
        ZoneDetailsAccessExt as _,
    };
    pub(crate) use crate::SourceContinuityHistoryExt as _;
    pub(crate) use crate::CharacteristicFactsExt as _;
    pub(crate) use crate::CopyValuesExt as _;
}

#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);
impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self { Self([programs, &[]]) }
    pub const fn as_pair(self) -> (&'a [AbilityDefinition], &'a [AbilityDefinition]) { (self.0[0], self.0[1]) }
    pub fn iter(self) -> impl Iterator<Item = &'a AbilityDefinition> { self.into_iter() }
}
impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<std::slice::Iter<'a, AbilityDefinition>, std::slice::Iter<'a, AbilityDefinition>>;
    fn into_iter(self) -> Self::IntoIter { self.0[0].iter().chain(self.0[1].iter()) }
}

pub(crate) trait CardDefinitionExt: Sized {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition>;
    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition];
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
}
impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition> {
        if card.face_state_eff() != FaceState::Back || card.face_down { return None; }
        let active = match card.zone {
            Zone::Battlefield => matches!(self.layout, CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc),
            Zone::Stack => self.layout.allows_back_face_on_stack() || np_card_program::vocabulary::siege::back_spell(self).is_some(),
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }
    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out { return &[]; }
        self.live_secondary_face(card).map_or(&self.abilities, |f| &f.abilities)
    }
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a> {
        if card.face_down || card.phased_out { return LiveAbilityPrograms::single(&[]); }
        let secondary = self.secondary_face.as_ref().map_or(&[][..], |f| f.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else { return LiveAbilityPrograms::single(&[]); };
                let left = if doors.is_unlocked(RoomDoor::Left) { self.abilities.as_slice() } else { &[] };
                let right = if doors.is_unlocked(RoomDoor::Right) { secondary } else { &[] };
                return LiveAbilityPrograms([left, right]);
            }
            if card.zone != Zone::Stack { return LiveAbilityPrograms([self.abilities.as_slice(), secondary]); }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }
}

pub(crate) trait CardAccessExt {
    fn goad_designations(&self) -> &[GoadDesignation];
    fn permanent_statuses(&self) -> PermanentStatuses;
    fn face_state_eff(&self) -> FaceState;
    fn is_bestowed(&self) -> bool;
    fn entered_as_enchantment_only(&self) -> bool;
}
impl CardAccessExt for Card {
    fn goad_designations(&self) -> &[GoadDesignation] { &self.goad_designations }
    fn permanent_statuses(&self) -> PermanentStatuses { self.permanent_statuses }
    fn face_state_eff(&self) -> FaceState { if self.flipped { FaceState::Back } else { self.face_state } }
    fn is_bestowed(&self) -> bool { self.bestow_form == Some(BestowForm::Bestowed) }
    fn entered_as_enchantment_only(&self) -> bool { self.enchantment_return.is_some() }
}

pub(crate) trait StateAccessExt {
    fn live_seats(&self) -> Box<dyn Iterator<Item = SeatId> + '_>;
    fn monarch(&self) -> Option<SeatId>;
    fn is_night(&self) -> bool;
    fn initiative(&self) -> Option<SeatId>;
    fn has_citys_blessing(&self, seat: SeatId) -> bool;
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError>;
    fn is_renowned(&self, object: ObjectRef) -> bool;
    fn is_transformed(&self, occurrence: ObjectRef) -> bool;
    fn counter_timestamp(&self, object: ObjectRef, counter: CounterKind) -> Result<Option<u64>, StateError>;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn all_exile_links(&self) -> &[ExileLink];
    fn timestamp(&self) -> u64;
    fn combat(&self) -> &CombatState;
    fn players(&self) -> &[Player];
    fn soulbond_pairs(&self) -> &[SoulbondPair];
}
impl StateAccessExt for State {
    fn live_seats(&self) -> Box<dyn Iterator<Item = SeatId> + '_> { Box::new(self.players.iter().filter(|p| p.in_game).map(|p| p.id)) }
    fn monarch(&self) -> Option<SeatId> { self.designations.monarch }
    fn is_night(&self) -> bool { self.designations.day_night == Some(DayNightDesignation::Night) }
    fn initiative(&self) -> Option<SeatId> { self.dungeon_state.as_ref().and_then(|d| d.initiative) }
    fn has_citys_blessing(&self, seat: SeatId) -> bool { self.player(seat).is_ok_and(|p| p.citys_blessing) }
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError> { Ok(self.player(seat)?.player_counters.get(&PlayerCounterName::experience()).copied().unwrap_or(0)) }
    fn is_renowned(&self, object: ObjectRef) -> bool { self.object(object).is_ok_and(|c| c.permanent_statuses.renowned) }
    fn is_transformed(&self, occurrence: ObjectRef) -> bool { self.object(occurrence).is_ok_and(|c| !c.face_down && c.face_state == FaceState::Back && c.transformed_timestamp.is_some()) }
    fn counter_timestamp(&self, object: ObjectRef, counter: CounterKind) -> Result<Option<u64>, StateError> { Ok(self.object(object)?.counter_timestamps.get(counter.name()).copied()) }
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> { self.card(object).map(|c| c.owner).or_else(|| self.tombstones.get(&object).map(|t| t.owner)) }
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id).is_some_and(|c| c.incarnation >= reference.incarnation)
            || self.tombstones.get(&reference.id).is_some_and(|t| t.reference.incarnation >= reference.incarnation)
    }
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> { self.object(occurrence).ok()?.synthetic_token_form.as_ref() }
    fn all_exile_links(&self) -> &[ExileLink] { &self.exile_links }
    fn timestamp(&self) -> u64 { self.timestamp }
    fn combat(&self) -> &CombatState { &self.combat }
    fn players(&self) -> &[Player] { &self.players }
    fn soulbond_pairs(&self) -> &[SoulbondPair] { self.soulbond_pairs.as_deref().unwrap_or_default() }
}

pub(crate) trait PlayerAccessExt { fn attachments(&self) -> &BTreeSet<ObjectRef>; }
impl PlayerAccessExt for Player { fn attachments(&self) -> &BTreeSet<ObjectRef> { &self.attachments } }
pub(crate) trait ZoneDetailsAccessExt { fn committed_owner(&self) -> Option<SeatId>; }
impl ZoneDetailsAccessExt for ZoneDetails { fn committed_owner(&self) -> Option<SeatId> { self.participants.map(|r| r.owner) } }
pub(crate) trait RingStateAccessExt { fn current_ring_bearer(&self, state: &State, seat: SeatId) -> Option<ObjectRef>; }
impl RingStateAccessExt for RingState {
    fn current_ring_bearer(&self, state: &State, seat: SeatId) -> Option<ObjectRef> {
        let c = state.object(self.bearer?).ok()?;
        (c.zone == Zone::Battlefield && !c.phased_out && c.controller == seat && c.control_since == self.bearer_control_since?).then_some(c.reference())
    }
}
pub(crate) trait CombatAccessExt {
    fn attacks(&self) -> impl Iterator<Item = AttackAssignment> + '_;
    fn blocks(&self) -> impl Iterator<Item = BlockAssignment> + '_;
    fn is_attacking(&self, attacker: ObjectRef) -> bool;
    fn is_blocking(&self, blocker: ObjectRef) -> bool;
    fn is_blocked_attacker(&self, attacker: ObjectRef) -> bool;
    fn attack_bands(&self) -> &[AttackBand];
    fn blockers_declared(&self) -> &BTreeSet<SeatId>;
}
impl CombatAccessExt for CombatState {
    fn attacks(&self) -> impl Iterator<Item = AttackAssignment> + '_ { self.attacks.iter().map(|a| a.assignment) }
    fn blocks(&self) -> impl Iterator<Item = BlockAssignment> + '_ { self.blocks.iter().map(|b| b.assignment) }
    fn is_attacking(&self, attacker: ObjectRef) -> bool { self.attacks().any(|a| a.attacker == attacker) }
    fn is_blocking(&self, blocker: ObjectRef) -> bool { self.blocks().any(|b| b.blocker == blocker) }
    fn is_blocked_attacker(&self, attacker: ObjectRef) -> bool { self.attacks.iter().any(|a| a.assignment.attacker == attacker && a.was_blocked) }
    fn attack_bands(&self) -> &[AttackBand] { &self.attack_bands }
    fn blockers_declared(&self) -> &BTreeSet<SeatId> { &self.blockers_declared }
}

pub(crate) fn journal(state: &State) -> &[Event] { &state.events.journal }
pub(crate) fn events_after(state: &State, cursor: EventId) -> &[Event] { let r = journal(state); &r[r.partition_point(|e| e.id <= cursor)..] }
pub(crate) fn event_at(state: &State, id: EventId) -> Option<&Event> { let r = journal(state); r.binary_search_by_key(&id, |e| e.id).ok().map(|i| &r[i]) }
pub(crate) fn has_event_time(state: &State) -> bool { state.events.event_time.is_some() }
pub(crate) fn counter_name(kind: CounterKind) -> &'static str { kind.name() }
pub(crate) fn is_case(catalog: &Catalog, card: &Card) -> bool { catalog.card(&card.definition).is_some_and(np_card_program::vocabulary::cases::is_printed_case) }
pub(crate) fn scheduler_stack(state: &State) -> &[StackEntry] { &state.scheduler.stack }
pub(crate) fn scheduler_turn(state: &State) -> &TurnState { &state.scheduler.turn }
pub(crate) fn damage_received_in_turn_rows<'a>(rows: impl IntoIterator<Item = &'a Event>, controller: SeatId) -> Result<i64, EventError> {
    rows.into_iter().filter_map(|row| match &row.kind {
        EventKind::Damage { target: DamageTarget::Player(seat), dealt, .. } if *seat == controller => Some(i64::from(*dealt)),
        _ => None,
    }).try_fold(0i64, |acc, n| acc.checked_add(n).ok_or(EventError::Invalid("damage received total overflow")))
}
