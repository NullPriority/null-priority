use super::{Event, EventError, EventId, EventKind, event_at, history::event_kind_at, journal};
use crate::game::combat::CombatEvent;
use crate::game::sba::SbaEvent;
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use super::DamageTarget;
use serde::{Deserialize, Serialize};

/// Access to an occurrence; presentation may omit events even when public.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventScope {
    Public,
    Seat(SeatId),
    Internal,
}

pub fn event_scope(event: &Event) -> EventScope {
    use SchedulerEvent as S;
    match &event.kind {
        EventKind::Scheduler(
            S::PriorityControlEdited { seat, .. }
            | S::PriorityOpportunity { seat, .. }
            | S::PriorityYieldAccepted { seat, .. }
            | S::Kept { seat, .. }
            | S::MulliganDeclared { seat, .. }
            | S::MulliganRedrawn { seat, .. },
        ) => EventScope::Seat(*seat),
        EventKind::Scheduler(
            S::LandEntryAccepted { actor, .. }

            | S::EnergyChoicePaid { actor, .. }
            | S::CastLifeReply { actor, .. }
            | S::PublicCardChosen { actor, .. }
            | S::PermanentSpared { actor, .. }
            | S::EnteringAttackChosen { actor, .. }
            | S::HandSurplusChosen { actor, .. }
            | S::CollectiveDamageReply { actor, .. }
            | S::EffectChoiceAccepted { actor, .. }
            | S::EffectObjectsAccepted { actor, .. },
        ) => EventScope::Seat(*actor),
        EventKind::Scheduler(S::StackNoteAuthored { note, .. }) => EventScope::Seat(note.author),
        EventKind::Scheduler(
            S::StackConcluded { .. }
            | S::RetargetPaymentDeclined { .. } | S::SpellTargetChanged { .. } | S::SpellPlaced { .. }
            | S::TriggerDeclared { .. }
            | S::TriggerCopyDeclared { .. }
            | S::TurnDepartureReconciled { .. }
            | S::DepartedTurnVisited { .. }
            | S::BeginningPhaseAdvanced { .. }
            | S::ExtraCombatAdvanced { .. }
            | S::TurnAgendaInitialized { .. }
            | S::ExtraTurnDeparted { .. }
            | S::TurnEntryBegan { .. },
        )
        | EventKind::TriggerDiscovered { .. }
        | EventKind::TargetsAnnounced { .. }
        | EventKind::ZoneCohort { .. }
        | EventKind::UpkeepAnchored { .. } => EventScope::Internal,
        EventKind::Scheduler(
            S::MulliganRound { .. }
            | S::TurnBegan { .. }
            | S::ExtraTurnScheduled { .. }
            | S::TurnSkipped { .. }
            | S::ExtraTurnSkippedByStatic { .. }
            | S::BeginningPhaseScheduled { .. }
            | S::ExtraCombatScheduled { .. }
            | S::TurnSkipScheduled { .. }
            | S::BoundarySkipScheduled { .. }
            | S::BoundarySkipConsumed { .. }
            | S::TurnOrderReversed { .. }
            | S::StepBegan { .. }
            | S::PriorityPassed { .. }
            | S::StackAdded { .. }
            | S::StackResolved { .. }
            | S::StackFizzled { .. }
            | S::StackTriggerConditionFailed { .. }
            | S::StackCountered { .. }
            | S::StackRemovedByEffect { .. }
            | S::TriggerUnavailable { .. }
            | S::PlayerEliminated { .. }
            | S::GameEnded { .. },
        )
        | EventKind::Combat(_)
        | EventKind::StateBased(_)
        | EventKind::LandPlayed { .. }
        | EventKind::ManaAdded { .. }
        | EventKind::ManaProduced { .. }
        | EventKind::TriggeredManaProduced { .. }
        | EventKind::TapChanged { .. }
        | EventKind::LibraryAction { .. }
        | EventKind::ManaUndone { .. }
        | EventKind::ResolutionManaPaid { .. }
        | EventKind::Cycled { .. }
        | EventKind::Exploited { .. }
        | EventKind::BecameMonstrous { .. }
        | EventKind::PermanentExerted { .. }
        | EventKind::AbilityActivated { .. }
        | EventKind::SpellCast { .. }
        | EventKind::ZoneChanged { .. }
        | EventKind::TokensCreated { .. }
        | EventKind::LibraryShuffled { .. }
        | EventKind::LibraryTopRevealed { .. }
        | EventKind::SelectedLibraryRevealed { .. }
        | EventKind::HandRevealed { .. }
        | EventKind::HandLooked { .. }
        | EventKind::EffectDiscarded { .. }
        | EventKind::FaceUpExiled { .. }
        | EventKind::ObjectManifested { .. }
        | EventKind::AdditionalLandPlayGranted { .. }
        | EventKind::CardDrawn { .. }
        | EventKind::LifeChanged { .. }
        | EventKind::LifeGained { .. }
        | EventKind::EntryLifePaid { .. }
        | EventKind::ActivationLifePaid { .. }
        | EventKind::LifeLost { .. }
        | EventKind::ControlChanged { .. }
        | EventKind::PermanentPhased { .. }
        | EventKind::AttackerBecameBlocked { .. }
        | EventKind::CreatureKept { .. }
        | EventKind::PermanentGoaded { .. }
        | EventKind::Mutated { .. }
        | EventKind::ClassLevelChanged { .. }
        | EventKind::SoulbondPaired { .. }
        | EventKind::AttachmentChanged { .. }
        | EventKind::PlayerAttachmentChanged { .. }
        | EventKind::CounterRemoved { .. }
        | EventKind::CounterPlaced { .. }
        | EventKind::Damage { .. }
        | EventKind::RegenerationShieldCreated { .. }
        | EventKind::RegenerationSourceShieldCreated { .. }
        | EventKind::RegenerationApplied { .. }
        | EventKind::UmbraArmorApplied { .. }
        | EventKind::DamageReplaced { .. }
        | EventKind::DamagePrevented { .. }
        | EventKind::DelayedTriggerFired { .. } => EventScope::Public,
    }
}

/// Public changes tied to an exact committed occurrence. References are
/// public at that event's time; a view still applies its alias policy.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EventChanges {
    pub objects: Vec<ObjectRef>,
    pub players: Vec<SeatId>,
}

impl EventChanges {
    fn object(&mut self, object: ObjectRef) {
        if !self.objects.contains(&object) {
            self.objects.push(object);
        }
    }

    fn player(&mut self, seat: SeatId) {
        if !self.players.contains(&seat) {
            self.players.push(seat);
        }
    }

    fn combat_recipient(&mut self, target: DamageTarget) {
        match target {
            DamageTarget::Player(player) => self.player(player),
            DamageTarget::Object(object) => self.object(object),
        }
    }
}

/// Emission-time roles carried only when zone facts omit the participant.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChangeParticipants {
    pub owner: SeatId,
    pub controller: SeatId,
}

fn is_strictly_sorted(objects: &[ObjectRef]) -> bool {
    !objects.windows(2).any(|pair| pair[0] >= pair[1])
}

fn same_event_time(
    index: Option<&super::event_time_index::EventTimeIndex>,
    first: EventId,
    second: EventId,
) -> bool {
    index.and_then(|index| index.time(first)) == index.and_then(|index| index.time(second))
}

fn is_resolving_effect_cause(kind: &EventKind) -> bool {
    matches!(
        kind,
        EventKind::SpellCast { .. }
            | EventKind::AbilityActivated { .. }
            | EventKind::TriggerDiscovered { .. }
            | EventKind::DelayedTriggerFired { .. }
            | EventKind::Scheduler(
                SchedulerEvent::StackAdded { .. }
                    | SchedulerEvent::StackResolved { .. }
                    | SchedulerEvent::TriggerDeclared { .. }
            )
    )
}

pub(super) fn validate_untap_phasing_receipts(state: &State) -> Result<(), EventError> {
    use crate::game::scheduler::Step;
    use std::collections::BTreeSet;

    let time_index = state.events.event_time.as_ref();
    let mut committed_boundaries = BTreeSet::new();
    for row in journal(state) {
        let EventKind::PermanentPhased { active, phased_in, phased_out } = &row.kind else {
            continue;
        };
        let Some(cause) = row.cause.and_then(|id| event_at(state, id)) else {
            return Err(EventError::Invalid("phasing receipt lacks its exact untap occurrence"));
        };
        let mut affected = BTreeSet::new();
        let valid_objects = !(phased_in.is_empty() && phased_out.is_empty())
            && is_strictly_sorted(phased_in)
            && is_strictly_sorted(phased_out)
            && phased_in.iter().chain(phased_out)
                .all(|&object| affected.insert(object) && state.recognized_incarnation(object));
        let is_untap_boundary = matches!(
            cause.kind,
            EventKind::Scheduler(SchedulerEvent::StepBegan { step: Step::Untap, .. })
        );
        if is_untap_boundary {
            let valid_boundary = committed_boundaries.insert(cause.id)
                && same_event_time(time_index, cause.id, row.id)
                && matches!(cause.kind,
                    EventKind::Scheduler(SchedulerEvent::StepBegan { active: owner, step: Step::Untap })
                        if owner == *active);
            if !valid_boundary || !valid_objects {
                return Err(EventError::Invalid("phasing receipt lacks its exact untap occurrence"));
            }
        } else {
            let valid_effect_phase_out = time_index.is_some()
                && cause.id < row.id
                && phased_in.is_empty()
                && !phased_out.is_empty()
                && state.player(*active).is_ok()
                && is_resolving_effect_cause(&cause.kind);
            if !valid_effect_phase_out || !valid_objects {
                return Err(EventError::Invalid("phasing receipt lacks its exact resolving effect cause"));
            }
        }
    }
    Ok(())
}

pub(super) fn validate_zone_participants(state: &State) -> Result<(), EventError> {
    for event in journal(state) {
        let EventKind::ZoneChanged { from, to, origin, destination, entry, details } = &event.kind else {
            continue;
        };
        let details = details.as_ref().ok_or(EventError::Invalid("zone movement lacks its event details"))?;
        let roles = details.participants.ok_or(EventError::Invalid("zone movement lacks its exact participants"))?;
        let actual = if let Some(reference) = (*to).or(*from) {
            state.recognized_incarnation(reference)
                && state.retained_object_owner(reference.id) == Some(roles.owner)
        } else {
            state.events.private_zone_links.get(&event.id).is_some_and(|link| {
                roles.owner == roles.controller && link.validate_participants(state, event.id, roles.owner)
            })
        };
        let controller = if *origin == Zone::Battlefield {
            details.before.as_ref()
        } else {
            entry.as_ref()
        };
        if !actual || state.player(roles.owner).is_err() || state.player(roles.controller).is_err()
            || controller.is_some_and(|facts| facts.controller != roles.controller)
            || (*origin == Zone::Battlefield && from.is_none())
            || (*destination == Zone::Battlefield && to.is_none())
            || (*origin == Zone::Battlefield && details.before.as_ref()
                .is_some_and(|facts| Some(facts.reference) != *from))
            || (*destination == Zone::Battlefield && entry.as_ref()
                .is_some_and(|facts| Some(facts.reference) != *to))
        {
            return Err(EventError::Invalid("zone participation differs from its exact movement"));
        }
    }
    Ok(())
}

pub fn hand_change_owner(state: &State, id: EventId) -> Option<SeatId> {
    match event_kind_at(state, id)? {
        EventKind::ZoneChanged { origin, destination, details: Some(details), .. }
            if *origin == Zone::Hand || *destination == Zone::Hand =>
        {
            details.participants.map(|participants| participants.owner)
        }
        _ => None,
    }
}

pub fn event_changes(state: &State, id: EventId) -> Option<EventChanges> {
    let event = event_at(state, id)?;
    if event_scope(event) != EventScope::Public {
        return None;
    }
    let mut result = EventChanges::default();
    use EventKind as E;
    match &event.kind {
        E::ZoneChanged { from, to, origin, destination, entry, details } => {
            if let Some(object) = (*to).or(*from) {
                result.object(object);
            }
            if let Some(roles) = details.as_ref().and_then(|details| details.participants) {
                result.player(roles.owner);
                if *origin == Zone::Battlefield || *destination == Zone::Battlefield {
                    result.player(roles.controller);
                }
            } else if let Some(facts) = entry.as_ref().or_else(|| details.as_ref()?.before.as_ref()) {
                result.player(facts.controller);
            }
        }
        E::TapChanged { before, .. } => {
            result.object(before.reference);
            result.player(before.controller);
        }
        E::ControlChanged { permanent, owner, previous, controller } => {
            result.object(*permanent);
            for seat in [owner, previous, controller] { result.player(*seat); }
        }
        E::PermanentPhased { phased_in, phased_out, .. } => {
            for object in phased_in.iter().chain(phased_out) {
                result.object(*object);
            }
        }
        E::AttackerBecameBlocked { attacker, controller, .. } => {
            result.object(*attacker);
            result.player(*controller);
        }
        E::CreatureKept { seat, creature } => {
            result.player(*seat);
            result.object(*creature);
        }
        E::PermanentGoaded { permanent, .. } => result.object(*permanent),
        E::Mutated { permanent, .. } => result.object(*permanent),
        E::ClassLevelChanged { permanent, controller, .. } => {
            result.object(*permanent);
            result.player(*controller);
        }
        E::Exploited { source, sacrificed, controller, .. } => {
            result.object(*source);
            result.object(*sacrificed);
            result.player(*controller);
        }
        E::BecameMonstrous { permanent, controller, .. } => {
            result.object(*permanent);
            result.player(*controller);
        }
        E::PermanentExerted { permanent, controller, .. } => {
            result.object(*permanent);
            result.player(*controller);
        }
        E::SoulbondPaired { first, second, .. } => {
            result.object(*first);
            result.object(*second);
        }
        E::AttachmentChanged { source, target, previous } => {
            result.object(*source);
            result.object(*target);
            if let Some(previous) = previous {
                result.object(*previous);
            }
        }
        E::PlayerAttachmentChanged { source, target, previous } => {
            result.object(*source);
            result.player(*target);
            if let Some(previous) = previous { result.player(*previous); }
        }
        E::CounterPlaced { subject, .. }
        | E::CounterRemoved { subject, .. }
        | E::RegenerationApplied { subject, .. }
        | E::RegenerationShieldCreated { subject, .. }
        | E::RegenerationSourceShieldCreated { subject, .. } => result.object(*subject),
        E::UmbraArmorApplied { subject, marked_damage, deathtouch_damage, .. }
            if *marked_damage > 0 || *deathtouch_damage => result.object(*subject),
        E::ManaUndone { seat, source, .. } | E::LandPlayed { seat, land: source } => {
            result.object(*source);
            result.player(*seat);
        }
        E::ManaAdded { seat, .. }
        | E::ManaProduced { seat, .. }
        | E::TriggeredManaProduced { seat, .. }
        | E::ResolutionManaPaid { payer: seat, .. }
        | E::CardDrawn { seat, .. }
        | E::LifeChanged { seat, .. }
        | E::LifeGained { seat, .. }
        | E::LifeLost { seat, .. }
        | E::EntryLifePaid { seat, .. }
        | E::ActivationLifePaid { seat, .. }
        | E::LibraryShuffled { owner: seat }
        | E::AdditionalLandPlayGranted { seat, .. } => result.player(*seat),
        E::EffectDiscarded { owner, members, .. } => {
            result.player(*owner);
            for member in members {
                if let Some(E::ZoneChanged { to: Some(arrival), .. }) = event_kind_at(state, *member) {
                    result.object(*arrival);
                }
            }
        }
        E::Damage { target, dealt, .. } if *dealt > 0 => result.combat_recipient(*target),
        E::TokensCreated { creator, objects, .. } => {
            result.player(*creator);
            for &object in objects {
                result.object(object);
            }
        }
        E::ObjectManifested { object, controller } => {
            result.object(*object);
            result.player(*controller);
        }
        E::Scheduler(SchedulerEvent::PlayerEliminated { seat }) => result.player(*seat),
        E::Scheduler(SchedulerEvent::TurnBegan { active, .. }) => result.player(*active),
        E::Combat(CombatEvent::AttackersDeclared { player, attackers, .. }) => {
            result.player(*player);
            for assignment in attackers { result.object(assignment.attacker); }
        }
        E::Combat(CombatEvent::BlockersDeclared { player, blockers, .. }) => {
            result.player(*player);
            for assignment in blockers { result.object(assignment.blocker); }
        }
        E::StateBased(SbaEvent::LegendKept { controller, kept }) => {
            result.player(*controller);
            result.object(*kept);
        }
        E::StateBased(SbaEvent::CommanderZone { owner, object, .. }) => {
            result.player(*owner);
            result.object(*object);
        }
        E::StateBased(SbaEvent::BattleProtectorAssigned { object, protector }) => {
            result.object(*object);
            result.player(*protector);
        }
        E::StateBased(SbaEvent::BattleProtectorAnnounced { actor, protector, .. }) => {
            result.player(*actor);
            result.player(*protector);
        }
        E::StateBased(SbaEvent::ChoiceAnnounced { actor, .. }) => result.player(*actor),
        E::StateBased(SbaEvent::ObjectCeased { object, origin, owner }) => {
            result.player(*owner);
            if matches!(origin, Zone::Battlefield | Zone::Graveyard | Zone::Stack | Zone::Command) {
                result.object(*object);
            }
        }
        E::StateBased(SbaEvent::OpposedCountersCanceled { object, .. }) => result.object(*object),
        E::StateBased(SbaEvent::Detached { object, target }) => {
            result.object(*object);
            match *target {
                AttachmentTarget::Object(target) => result.object(target),
                AttachmentTarget::Player(seat) => result.player(seat),
            }
        }
        _ => {}
    }
    Some(result)
}
