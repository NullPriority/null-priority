//! Pure-data helpers and shims over `np-rules-state-data` / `np-card-program` for `np-rules-effects-permanents`.

use std::collections::BTreeMap;
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, CardType};
use np_game_catalog::artifacts::Catalog;
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PaidObjectCost};
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::{EffectContinuation, PendingInstruction};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::{EventId, ZoneDeparture, ZoneProposal};
use np_rules_state_data::layers::{CharacteristicFacts, SourceContinuityHistory, SourceContinuitySnapshot, SoulbondMember, SoulbondPair};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{AttachmentTarget, Card, CopiedTokenForm, FaceState, ObjectKind, ObjectRef, Player, SeatId, State, StateError, SyntheticTokenForm, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext, Target};

pub use np_card_program::admission::invalid_artifact;

pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source, ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller), ..ErrorContext::default()
    })
}

pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry.trigger_occurrence.map(|r| r.discovery.unwrap_or(r.cause)).or(entry.action_announcement)
}

pub fn completed(applied: bool) -> crate::EffectProgress {
    crate::EffectProgress::Complete(if applied { crate::InstructionOutcome::Applied } else { crate::InstructionOutcome::Skipped })
}

pub fn pending_actor(pending: &PendingInstruction, fallback: SeatId) -> SeatId {
    match pending {
        PendingInstruction::ChooseAttackingTokenDestinations { request } => request.actor,
        PendingInstruction::BasicLandType { request } => request.actor,
        PendingInstruction::CreatureType { request } => request.actor,
        PendingInstruction::ChooseUntapLands { request } => request.actor,
        PendingInstruction::ControlledAttachmentSet { request } => request.actor,
        PendingInstruction::CopyRetarget { request } => request.actor,
        PendingInstruction::AdjustTargetCounterKinds { request } => request.actor,
        PendingInstruction::RemoveCounters { request } => request.actor,
        PendingInstruction::Proliferate { request } => request.actor,
        PendingInstruction::Soulbond { request } => request.controller,
        PendingInstruction::TimeTravel { request } => request.actor,
        PendingInstruction::PopulateChoice { actor, .. } | PendingInstruction::AmassArmy { actor, .. } => *actor,
        _ => fallback,
    }
}

pub fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> crate::EffectProgress {
    let actor = pending_actor(&pending, entry.object.controller);
    let effect = EffectContinuation { frame: entry.into(), pending, branch: None, instruction_path: None, approved: None };
    crate::EffectProgress::Pending(crate::EffectDecision { actor, continuation: effect })
}

pub fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state("operation needs an announced object incarnation")),
    }
}

pub fn is_live_battlefield_object(state: &State, object: ObjectRef) -> bool {
    state.object(object).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)
}

pub fn zone_proposal_for_object(state: &State, object: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<ZoneProposal, Error> {
    let card = state.object(object).map_err(invalid_state)?;
    Ok(ZoneProposal { object, origin: card.zone, owner: card.owner, destination, controller, discard_actor: None })
}

pub trait CharacteristicFactsAccessExt { fn has_type(&self, card_type: CardType) -> bool; }
impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool { self.types.contains(&card_type) }
}

pub trait CardDefAccessExt { fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_>; }
impl CardDefAccessExt for CardDefinition {
    fn all_face_abilities(&self) -> Box<dyn Iterator<Item = &AbilityDefinition> + '_> {
        match self.secondary_face.as_ref() {
            Some(back) => Box::new(self.abilities.iter().chain(back.abilities.iter())),
            None => Box::new(self.abilities.iter()),
        }
    }
}

pub trait SoulbondPairExt: Sized {
    fn partner(self, object: ObjectRef) -> Option<ObjectRef>;
    fn members(self) -> [SoulbondMember; 2];
}
impl SoulbondPairExt for SoulbondPair {
    fn partner(self, object: ObjectRef) -> Option<ObjectRef> {
        if object == self.first.object { Some(self.second.object) }
        else if object == self.second.object { Some(self.first.object) }
        else { None }
    }
    fn members(self) -> [SoulbondMember; 2] { [self.first, self.second] }
}

pub trait AttackRecipientAccessExt: Copy { fn defending_player(self) -> SeatId; }
impl AttackRecipientAccessExt for AttackRecipient {
    fn defending_player(self) -> SeatId {
        match self { Self::Player(seat) => seat, Self::Object(obj) => obj.defending_player }
    }
}

pub trait PaidCostReceiptAccessExt { fn departure_for_source(&self) -> Option<&PaidObjectCost>; }
impl PaidCostReceiptAccessExt for PaidCostReceipt {
    fn departure_for_source(&self) -> Option<&PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| self.objects.iter().find(|p| p.object == self.announced_source))
    }
}

pub trait DepartureReceiptAccessExt {
    fn counters_before(&self) -> Option<&BTreeMap<String, u32>>;
    fn left_battlefield_to_graveyard(&self) -> bool;
    fn had_attachment(&self, attachment: ObjectRef) -> bool;
    fn attached_object_before_departure(&self) -> Option<ObjectRef>;
}
impl DepartureReceiptAccessExt for DepartureReceipt {
    fn counters_before(&self) -> Option<&BTreeMap<String, u32>> { self.facts.counters_before.as_ref() }
    fn left_battlefield_to_graveyard(&self) -> bool { self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard }
    fn had_attachment(&self, attachment: ObjectRef) -> bool {
        self.facts.attachments.as_ref().is_some_and(|f| f.attachments.contains(&attachment))
    }
    fn attached_object_before_departure(&self) -> Option<ObjectRef> {
        match self.facts.attachments.as_ref()?.attached_to {
            Some(AttachmentTarget::Object(o)) => Some(o),
            _ => None,
        }
    }
}

pub trait ZoneDepartureAccessExt { fn is_physical_card(&self) -> bool; }
impl ZoneDepartureAccessExt for ZoneDeparture {
    fn is_physical_card(&self) -> bool { self.physical.is_some() }
}

pub trait SourceContinuityHistoryAccessExt: Copy {
    fn snapshot(self) -> SourceContinuitySnapshot;
    fn phase_continues(self, captured: SourceContinuitySnapshot) -> bool;
    fn control_continues(self, captured: SourceContinuitySnapshot) -> bool;
}
impl SourceContinuityHistoryAccessExt for SourceContinuityHistory {
    fn snapshot(self) -> SourceContinuitySnapshot {
        SourceContinuitySnapshot { control_epoch: self.control_epoch, untap_epoch: self.untap_epoch, phase_epoch: self.phase_epoch }
    }
    fn phase_continues(self, captured: SourceContinuitySnapshot) -> bool { self.phase_epoch == captured.phase_epoch }
    fn control_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_continues(captured) && self.control_epoch == captured.control_epoch
    }
}

pub trait StateAccessExt {
    fn players(&self) -> &[Player];
    fn live_seats(&self) -> Vec<SeatId>;
    fn timestamp(&self) -> u64;
    fn next_timestamp(&mut self) -> Result<u64, StateError>;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn copied_token_form(&self, occurrence: ObjectRef) -> Option<&CopiedTokenForm>;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn face_state(&self, object: ObjectRef) -> Result<FaceState, StateError>;
    fn can_return_departed_permanent(&self, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> bool;
}
impl StateAccessExt for State {
    fn players(&self) -> &[Player] { &self.players }
    fn live_seats(&self) -> Vec<SeatId> { self.players.iter().filter(|p| p.in_game).map(|p| p.id).collect() }
    fn timestamp(&self) -> u64 { self.timestamp }
    fn next_timestamp(&mut self) -> Result<u64, StateError> {
        self.timestamp = self.timestamp.checked_add(1).ok_or(StateError::Limit("timestamp"))?;
        Ok(self.timestamp)
    }
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }
    fn copied_token_form(&self, occurrence: ObjectRef) -> Option<&CopiedTokenForm> {
        self.object(occurrence).ok()?.copied_token_form.as_ref()
    }
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        self.objects_in(seat, Zone::Library).last().and_then(|id| self.card(*id)).map(Card::reference)
    }
    fn face_state(&self, object: ObjectRef) -> Result<FaceState, StateError> { Ok(self.object(object)?.face_state) }
    fn can_return_departed_permanent(&self, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> bool {
        matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command)
            && self.object(arrival).is_ok_and(|c| {
                c.zone == destination && c.kind == ObjectKind::Card && !c.face_down
                    && self.player(c.owner).is_ok_and(|o| o.in_game)
                    && catalog.card(&c.definition).is_some_and(|d| d.card_types.iter().any(|t| matches!(t, CardType::Land | CardType::Creature | CardType::Artifact | CardType::Enchantment | CardType::Planeswalker | CardType::Battle)))
            })
    }
}

pub fn recognized_incarnation(state: &State, reference: ObjectRef) -> bool {
    state.card(reference.id).is_some_and(|c| c.incarnation >= reference.incarnation)
        || state.tombstones.get(&reference.id).is_some_and(|t| t.reference.incarnation >= reference.incarnation)
}

pub fn order_layer_effects<T>(items: &mut Vec<T>, timestamp: impl Fn(&T) -> u64, depends: impl Fn(&T, &T) -> bool) {
    if items.len() <= 1 { return; }
    let mut ordered = Vec::with_capacity(items.len());
    let mut remaining: Vec<T> = std::mem::take(items);
    while !remaining.is_empty() {
        let mut next = None;
        for i in 0..remaining.len() {
            if !(0..remaining.len()).any(|j| j != i && depends(&remaining[i], &remaining[j])) {
                next = Some(i); break;
            }
        }
        let idx = next.unwrap_or_else(|| (0..remaining.len()).min_by_key(|&i| timestamp(&remaining[i])).unwrap_or(0));
        ordered.push(remaining.remove(idx));
    }
    *items = ordered;
}
