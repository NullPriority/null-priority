#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::events::event_context::{ZoneChangeParticipants};

use super::{Event, EventError, EventId, EventKind, event_at, history::event_kind_at, journal};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::sba::SbaEvent;
use np_rules_state_data::scheduler::SchedulerEvent;
use np_rules_state_data::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use super::DamageTarget;
use crate::ext_prelude::*;
use crate::host::EventsCoreHost;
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
            | S::LibraryTopLifeAuthorized { actor, .. }

            | S::EnergyChoicePaid { actor, .. }
            | S::ReflexiveCreatureSacrificed { actor, .. }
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
            S::StackConcluded { .. } | S::OpeningHandExileRedraw { .. }
            | S::WardObserved { .. }
            | S::WardAnswered { .. }
            | S::RetargetPaymentDeclined { .. } | S::SpellTargetChanged { .. } | S::StackSingleTargetChanged { .. } | S::StackTargetsChanged { .. } | S::SpellPlaced { .. }
            | S::ResolutionCastCommitted { .. }
            | S::LibrarySearchPlacementAccepted { .. }
            | S::PreparedCopyMade { .. } | S::CipherCopyMade { .. }
            | S::HarmonizeCostLocked { .. }
            | S::CommanderFlashbackLocked { .. }
            | S::RunestoneLandPlayed { .. }
            | S::RunestoneClosed { .. }
            | S::TopLibraryCastOpened { .. }
            | S::TopLibraryCastClosed { .. }
            | S::TopLibraryOpponentChosen { .. }
            | S::TopLibraryCardExcluded { .. }
            | S::TriggerDeclared { .. }
            | S::AwakenCopyDeclared { .. }
            | S::StackExileCopyDeclared { .. }
            | S::OriginalSpellChoices { .. }
            | S::CopiedSpellChoices { .. }
            | S::TriggerCopyDeclared { .. }
            | S::TurnDepartureReconciled { .. }
            | S::DepartedTurnVisited { .. }
            | S::BeginningPhaseAdvanced { .. }
            | S::ExtraCombatAdvanced { .. }
            | S::DiscoverShuffledTarget { .. }
            | S::DiscoverScan { .. }
            | S::CascadeScan { .. }
            | S::CascadeGrantsLocked { .. }
            | S::CascadeFinished { .. }
            | S::DiscoverDeclined { .. }
            | S::CreatedTokenGroupCleanup { .. }
            | S::DrawOfferAnswered { .. }
            | S::DrawOfferStage { .. }
            | S::ReanimationDepartureRegistered { .. }
            | S::PublicDrawCountSealed { .. }
            | S::TurnAgendaInitialized { .. }
            | S::ExtraTurnDeparted { .. }
            | S::TurnEntryBegan { .. },
        )
        | EventKind::TriggerDiscovered { .. }
        | EventKind::EventObjectAttachmentObservers { .. }
        | EventKind::DamageRecipientSoulbond { .. }
        | EventKind::DamageRecipientAttachments { .. }
        | EventKind::DepartedPlayerArtifactCount { .. }
        | EventKind::SpellManaPaid { .. }
        | EventKind::OptionalHandRedrawDecision { .. }
        | EventKind::OptionalHandRedrawCommitted { .. }
        | EventKind::StaticCastPaymentCommitted { .. }
        | EventKind::ColoredLifeReductionPaid { .. }
        | EventKind::PrintedManaSymbolPaid { .. }
        | EventKind::TargetsAnnounced { .. }
        | EventKind::TemporaryActivationGranted { .. }
        | EventKind::TemporaryGrantCopyDeclared { .. }
        | EventKind::ZoneCohort { .. }
        | EventKind::FixedAlternateAuthorized { .. }
        | EventKind::UpkeepAnchored { .. } => EventScope::Internal,
        EventKind::Scheduler(
            S::MulliganRound { .. }
            | S::TurnBegan { .. }
            | S::ExtraTurnScheduled { .. }
            | S::LibraryPileReply { .. }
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
            | S::ManaRecolored { .. }
            | S::CreatureSubtypeChosen { .. }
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
        | EventKind::LoneBlockerChosen { .. }
        | EventKind::ManaUndone { .. }
        | EventKind::ResolutionManaPaid { .. }
        | EventKind::Cycled { .. }
        | EventKind::Exploited { .. }
        | EventKind::BecameMonstrous { .. }
        | EventKind::BecameRenowned { .. }
        | EventKind::PermanentExerted { .. }
        | EventKind::AbilityActivated { .. }
        | EventKind::HauntLinked { .. }
        | EventKind::SpellCast { .. }
        | EventKind::ZoneChanged { .. }
        | EventKind::UnlimitedHandSizeGranted { .. }
        | EventKind::Investigated { .. }
        | EventKind::TokensCreated { .. }
        | EventKind::LibraryShuffled { .. }
        | EventKind::LibraryTopRevealed { .. }
        | EventKind::SelectedLibraryRevealed { .. }
        | EventKind::HandRevealed { .. }
        | EventKind::CastCreatureRevealPaid { .. }
        | EventKind::HandExileSpecialAction { .. }
        | EventKind::ForetoldCardsRevealed { .. }
        | EventKind::DisguiseRevealed { .. }
        | EventKind::HandLooked { .. }
        | EventKind::EffectDiscarded { .. }
        | EventKind::FaceUpExiled { .. }
        | EventKind::TurnedFaceUp { .. }
        | EventKind::ObjectManifested { .. }
        | EventKind::AdditionalLandPlayGranted { .. }
        | EventKind::SpellModifiersGranted { .. }
        | EventKind::GraveyardFlashbackGranted { .. }
        | EventKind::GraveyardFlashbackExpired { .. }
        | EventKind::CardDrawn { .. }
        | EventKind::LifeChanged { .. }
        | EventKind::PlayerSpeedChanged { .. }
        | EventKind::LifeGained { .. }
        | EventKind::EntryLifePaid { .. }
        | EventKind::ActivationLifePaid { .. }
        | EventKind::LifeLost { .. }
        | EventKind::ControlChanged { .. }
        | EventKind::PermanentPhased { .. }
        | EventKind::PermanentTransformed { .. }
        | EventKind::DayNightChanged { .. }
        | EventKind::AttackerBecameBlocked { .. }
        | EventKind::CreatureKept { .. }
        | EventKind::PermanentKeptByType { .. }
        | EventKind::GoadDesignationCleared { .. }
        | EventKind::PermanentGoaded { .. }
        | EventKind::Mutated { .. }
        | EventKind::ClassLevelChanged { .. }
        | EventKind::RoomUnlocked { .. }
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
        | EventKind::InitiativeChanged { .. }
        | EventKind::DungeonEntered { .. }
        | EventKind::DungeonCompleted { .. }
        | EventKind::DieRolled { .. }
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

/// Only the closed counted hold may supply a departure-linked phase return.
fn counted_phase_hold_source(
    state: &State,
    catalog: &np_rules_state_data::artifacts::Catalog,
    cause: &Event,
) -> Option<ObjectRef> {
    use np_card_program::artifacts::Operation;

    let (source, ability) = match &cause.kind {
        EventKind::TriggerDiscovered { occurrence } => (occurrence.source?, occurrence.ability.as_str()),
        EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { original, .. }) => {
            let parent = event_at(state, cause.cause?)?;
            let EventKind::Scheduler(SchedulerEvent::StackAdded { stack, disclosure: Some(source), .. }) =
                &parent.kind else { return None; };
            if stack != original { return None; }
            (source.source, source.program.ability.as_deref()?)
        }
        _ => return None,
    };
    let card = catalog.card_for_ability(ability)?;
    (state.retained_object_definition(source.id) == Some(card.id.as_str())
        && catalog.ability(ability).is_some_and(|ability|
            ability.instructions == [Operation::UntapAndHoldCreaturesWithTimeCounters]))
        .then_some(source)
}

pub fn validate_untap_phasing_receipts(
    state: &State, catalog: &np_rules_state_data::artifacts::Catalog,
) -> Result<(), EventError> {
    use np_rules_state_data::scheduler::Step;
    use std::collections::{BTreeMap, BTreeSet};

    let mut held = BTreeMap::new();
    let time_index = state.events.event_time.as_ref();
    let mut committed_boundaries = BTreeSet::new();
    for row in journal(state) {
        let EventKind::PermanentPhased { active, phased_in, phased_out, enlisted_power, attached_damage_sources } = &row.kind else {
            continue;
        };
        let Some(cause) = row.cause.and_then(|id| event_at(state, id)) else {
            return Err(EventError::Invalid("phasing receipt lacks its exact untap occurrence"));
        };
        let mut affected = BTreeSet::new();
        let valid_objects = !(phased_in.is_empty() && phased_out.is_empty())
            && is_strictly_sorted(phased_in)
            && is_strictly_sorted(phased_out)
            && enlisted_power.windows(2).all(|pair| pair[0].0 < pair[1].0)
            && enlisted_power.iter().all(|(subject, _)| phased_out.binary_search(subject).is_ok()
                && journal(state).iter().take_while(|event| event.id < row.id).any(|event|
                    matches!(&event.kind, EventKind::Combat(np_rules_state_data::combat::CombatEvent::Enlisted { receipt })
                        if receipt.donor == *subject)))
            && attached_damage_sources.windows(2).all(|pair| pair[0].object < pair[1].object)
            && attached_damage_sources.iter().all(|source| source.object.is_some_and(|object| {
                phased_out.binary_search(&object).is_ok() && state.player(source.controller).is_ok()
                    && journal(state).iter().take_while(|event| event.id < row.id).any(|event|
                        matches!(&event.kind, EventKind::DamageRecipientAttachments { creature, .. }
                            | EventKind::EventObjectAttachmentObservers { creature, .. }
                            if *creature == object))
            }))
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
            if !valid_boundary || !valid_objects || phased_in.iter().any(|object| held.contains_key(object)) {
                return Err(EventError::Invalid("phasing receipt lacks its exact untap occurrence"));
            }
        } else if let EventKind::ZoneChanged {
            from: Some(source), origin: Zone::Battlefield, destination, details: Some(details), ..
        } = &cause.kind
            && *destination != Zone::Battlefield
        {
            let cohort: Vec<_> = held.iter().filter_map(|(object, holder)|
                (holder == source).then_some(*object)).collect();
            if !valid_objects || !phased_out.is_empty() || cohort != *phased_in
                || details.participants.is_none_or(|roles| roles.controller != *active)
                || !same_event_time(time_index, cause.id, row.id)
            {
                return Err(EventError::Invalid("phasing return differs from its committed source departure"));
            }
            for object in phased_in {
                held.remove(object);
            }
        } else {
            let holder = counted_phase_hold_source(state, catalog, cause);
            let valid_effect_phase_out = time_index.is_some()
                && cause.id < row.id
                && phased_in.is_empty()
                && !phased_out.is_empty()
                && state.player(*active).is_ok()
                && (is_resolving_effect_cause(&cause.kind) || holder.is_some());
            if !valid_effect_phase_out || !valid_objects {
                return Err(EventError::Invalid("phasing receipt lacks its exact resolving effect cause"));
            }
            if let Some(holder) = holder {
                for object in phased_out {
                    if held.insert(*object, holder).is_some() {
                        return Err(EventError::Invalid("phasing repeats an outstanding source hold"));
                    }
                }
            }
        }
    }
    Ok(())
}

pub fn validate_dealer_attachment_receipts(state: &State) -> Result<(), EventError> {
    use super::DamageTarget;
    let mut seen = std::collections::BTreeSet::new();
    for row in journal(state) {
        let EventKind::EventObjectAttachmentObservers { creature, providers } = &row.kind else { continue; };
        let Some(cause) = row.cause.filter(|cause| *cause < row.id && seen.insert(*cause)) else {
            return Err(EventError::Invalid("attachment receipt requires one exact earlier cause"));
        };
        let authentic = match event_at(state, cause).map(|event| &event.kind) {
            Some(EventKind::TapChanged { before, tapped: true, .. }) =>
                before.reference == *creature && before.has_type(np_card_program::artifacts::CardType::Creature),
            Some(EventKind::Damage { source, dealt: 1.., combat: true, target: DamageTarget::Player(_), .. }) =>
                source.object == Some(*creature) && source.protection_creature == Some(true),
            _ => false,
        };
        if !authentic || providers.is_empty() || providers.windows(2).any(|pair| pair[0] >= pair[1])
            || providers.iter().any(|provider| provider == creature || !state.recognized_incarnation(*provider))
        {
            return Err(EventError::Invalid("attachment dealer receipt does not match a committed creature occurrence"));
        }
    }
    Ok(())
}

pub fn validate_damage_soulbond_receipts(state: &State) -> Result<(), EventError> {
    let mut occurrences = std::collections::BTreeSet::new();
    for row in journal(state) {
        let EventKind::DamageRecipientSoulbond { recipient, partner } = row.kind else { continue; };
        if recipient == partner || !state.recognized_incarnation(partner)
            || !row.cause.is_some_and(|cause| cause < row.id && occurrences.insert(cause)
                && matches!(event_at(state, cause).map(|event| &event.kind),
                    Some(EventKind::Damage { target: DamageTarget::Object(actual), dealt: 1.., .. }) if *actual == recipient))
        {
            return Err(EventError::Invalid("soulbond damage witness does not match its committed damage"));
        }
    }
    Ok(())
}

pub fn validate_zone_participants(
    host: &dyn EventsCoreHost,
    state: &State,
) -> Result<(), EventError> {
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
                roles.owner == roles.controller
                    && host.private_zone_link_validate_participants(link, state, event.id, roles.owner)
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
        E::DieRolled { roller, source, .. } => {
            result.player(*roller);
            result.object(*source);
        }
        E::DungeonEntered { owner, source, .. } | E::DungeonCompleted { owner, source, .. } => {
            result.player(*owner);
            result.object(*source);
        }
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
        E::PermanentKeptByType { seat, chooser, permanent, .. } => {
            result.player(*chooser);
            result.player(*seat);
            result.object(*permanent);
        }
        E::PermanentGoaded { permanent, .. } => result.object(*permanent),
        E::Mutated { permanent, .. } => result.object(*permanent),
        E::TurnedFaceUp { permanent, controller, .. }
        | E::ClassLevelChanged { permanent, controller, .. }
        | E::RoomUnlocked { permanent, controller, .. } => {
            result.object(*permanent);
            result.player(*controller);
        }
        E::Exploited { source, sacrificed, controller, .. } => {
            result.object(*source);
            result.object(*sacrificed);
            result.player(*controller);
        }
        E::BecameRenowned { permanent } => {
            result.object(permanent.reference);
            result.player(permanent.controller);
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
        | E::PlayerSpeedChanged { seat, .. }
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
        E::UnlimitedHandSizeGranted { player, .. } => result.player(*player),
        E::TokensCreated { creator, objects, .. } => {
            result.player(*creator);
            for &object in objects {
                result.object(object);
            }
        }
        E::PermanentTransformed { after, .. } => {
            result.object(after.reference);
            result.player(after.controller);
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
        E::StateBased(SbaEvent::UnattachedAuraDeath { aura, .. }) => result.object(*aura),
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
