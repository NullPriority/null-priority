#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Core authoritative event journal, timing index, history/crime queries,
//! subscriptions, triggers, replacement ordering, damage modifiers, and
//! committed-event helpers extracted from `rules-runtime/src/game/events.rs`.

#[cfg(all(test, feature = "native-game"))]
mod test_host;
#[cfg(feature = "native-game")]
mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub use host::{
    AttachmentLink, DelayBoundary, DelayCut, DelayedRegistration, DelayedTriggerRef,
    EventsCoreHost, MatchContext, ReadStage,
};

#[cfg(feature = "native-game")]
use crate::ext_prelude::*;

#[cfg(feature = "native-game")]
pub use self::event_time_index::EventTimeIndexExt;
#[cfg(feature = "native-game")]
pub use self::event_time_index::TimeKeyExt;
#[cfg(feature = "native-game")]
pub use self::modifiers::CatalogModifierExt;
#[cfg(feature = "native-game")]
pub use self::modifiers::ScopedPreventionRuleExt;
#[cfg(feature = "native-game")]
pub use self::replacement_order::EventPathExt;
#[cfg(feature = "native-game")]
pub use self::subscriptions::DrawHistoryExt;
#[cfg(feature = "native-game")]
pub use self::subscriptions::TriggerUsageExt;
#[cfg(feature = "native-game")]
pub use self::subscriptions::ZoneDetailsSubscriptionsExt;
#[cfg(feature = "native-game")]
pub use self::triggers::TriggerStateExt;

#[cfg(feature = "native-game")]
pub use np_game_types::error::EventError;
#[cfg(feature = "native-game")]
pub use np_game_types::identity::EventId;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::{
    ActivationAttachmentSnapshot, Event, EventKind, EventState, OfferingPayment,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::counters::CounterPaymentCause;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::damage::{
    CombatDamageSourceFacts, CounterRemovalSpec, DamageBasis, DamageContinuation, DamageKeywords,
    DamageModifier, DamageModifierEffect, DamageProposal, DamageProtectionFacts, DamageScope,
    DamageSource, DamageTarget, DynamicShieldFilter, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementChoice as DamageReplacementChoice,
    ReplacementOption, ReplacementSelection, SourceColors,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::departures::{
    AttachmentFacts, AttackFacts, DepartureCause, DepartureFacts, DepartureHistory,
    DepartureReceipt, PaidDepartureKind, PrivateZoneLink, QuantityDemand, QuantitySeal,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation,
    DestructionOption, DestructionProposal, DestructionReplacement, DestructionSelection,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::library_disclosure::{ExileFace, LibraryRevealReceipt};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::library_results::LibraryActionKind;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::occurrences::{TargetedPermanent, TriggerContext, TriggerReceiptId};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::zone::{
    AttackingHandEntry, ConditionalEntryCounter, LibraryPlacement, MadnessRedirect, ZoneArrival,
    ZoneChoice, ZoneChoiceKind, ZoneContinuation, ZoneDeparture, ZoneOptions, ZoneProposal,
    ZoneSelection,
};

#[cfg(feature = "native-game")]
use np_card_program::artifacts::{AbilityId, ManaColor};
#[cfg(feature = "native-game")]
use np_rules_state_data::artifacts::Catalog;
#[cfg(feature = "native-game")]
use np_rules_state_data::layers::CharacteristicFacts;
#[cfg(feature = "native-game")]
use np_rules_state_data::scheduler::SchedulerEvent;
#[cfg(feature = "native-game")]
use np_rules_state_data::state::{ObjectRef, SeatId, State, StateError, Zone};
#[cfg(feature = "native-game")]
use np_rules_state_data::wire::Target;
#[cfg(feature = "native-game")]
use serde::{Deserialize, Serialize};

#[cfg(feature = "native-game")]
pub mod chosen_type;
#[cfg(feature = "native-game")]
pub mod committed_tokens;
#[cfg(feature = "native-game")]
pub mod counters;
#[cfg(feature = "native-game")]
pub mod enlist;
#[cfg(feature = "native-game")]
pub mod entry;
#[cfg(feature = "native-game")]
pub mod entry_cast_population;
#[cfg(feature = "native-game")]
pub mod event_context;
#[cfg(feature = "native-game")]
pub mod event_time_index;
#[cfg(feature = "native-game")]
pub mod expend;
#[cfg(feature = "native-game")]
pub mod first_draw_reveal;
#[cfg(feature = "native-game")]
pub mod haunt;
#[cfg(feature = "native-game")]
pub mod history;
#[cfg(feature = "native-game")]
pub mod investigations;
#[cfg(feature = "native-game")]
pub mod modifiers;
#[cfg(feature = "native-game")]
pub mod owner;
#[cfg(feature = "native-game")]
pub mod paid_entry_method;
#[cfg(feature = "native-game")]
pub mod phasing;
#[cfg(feature = "native-game")]
pub mod renown;
#[cfg(feature = "native-game")]
pub mod replacement_order;
#[cfg(feature = "native-game")]
pub mod revealed_payment;
#[cfg(feature = "native-game")]
pub mod spell_targets;
#[cfg(feature = "native-game")]
pub mod subscriptions;
#[cfg(feature = "native-game")]
pub mod triggers;
#[cfg(feature = "native-game")]
pub mod ward;

#[cfg(feature = "native-game")]
pub use self::event_context::{EventChanges, EventScope, event_changes, event_scope, hand_change_owner};
#[cfg(feature = "native-game")]
pub use self::event_time_index::{EventTimePhase, EventTimeStamp};
#[cfg(feature = "native-game")]
pub use self::history::event_at;
#[cfg(feature = "native-game")]
pub use self::owner::{change_permanent_control, change_permanent_control_caused};
#[cfg(feature = "native-game")]
pub use self::renown::publish as publish_renown;
#[cfg(feature = "native-game")]
pub use self::replacement_order::{
    ReplacementClass, ReplacementResumeKind, ReplacementResumeTarget, TokenBatchEntry,
    TokenBatchOutcome, TokenCreatureChoice, TokenDescriptor, TokenReplacementRuleRef,
    apply_token_creation_replacements, next_offer_for_resume, validate_resume_candidates,
};
#[cfg(feature = "native-game")]
pub use self::subscriptions::{
    AttachmentTargetKind, AttackSubject, BecameTargetSubject, BecomesBlockedSubject, BlockSubject,
    BoundMember, Cardinality, CaseSolveCondition, CasterScope, DamageRecipientKind, DrawFacts,
    DrawMode, EntryCastPopulation, EntryComparison, InterveningCondition, LibraryTiming,
    LifeGainScope, PaidEntryCopyReceipt, PlayerAttackedAttacker, PlayerAttackedDefender,
    SelfCombatDamageRecipient, SourceRoster, StackKindFilter, StepPlayer, SubjectRelation,
    Subscription, Timing, UsageLimit, ZoneDetails, ZoneTiming,
};
#[cfg(feature = "native-game")]
pub use self::triggers::{
    DelayClock, DelayRepetition, DelayedTriggerId, Trigger, TriggerId, TriggerOrder,
    TriggerProgress, TriggerSpec, advance_delays, enqueue_reflexive_trigger,
    has_waiting_trigger_from, has_waiting_triggers, next_triggers, order_triggers,
    schedule_registered_trigger, schedule_trigger, validate_trigger_order,
    waiting_triggers_for_source,
};
#[cfg(feature = "native-game")]
pub use self::triggers::reanimation::{bound_departure, has_leave_to_exile, register_departure};
#[cfg(feature = "native-game")]
pub use self::triggers::{created_token_group_firing, granted_turn_loss_firing};
#[cfg(feature = "native-game")]
pub use self::compat::{
    counter_name, emit_optional_cause, require_live_seat, require_optional_cause,
};
#[cfg(feature = "native-game")]
pub use self::history::{
    crime_count_in_turn, crime_events_in_turn, event_at_rows, has_committed_crime_in_turn,
    controller_had_battlefield_departure_this_turn,
};
#[cfg(feature = "native-game")]
pub use self::modifiers::{
    build_chosen_source_redirection_modifier, build_chosen_source_shield_modifier,
    register_chosen_source_redirection, register_chosen_source_shield,
};

#[cfg(feature = "native-game")]
pub fn mana_added_by_ability_this_turn(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    ability: &str,
) -> Result<bool, EventError> {
    if !has_event_time(state) {
        return Err(EventError::Unsupported("mana result limit requires event time"));
    }
    Ok(journal(state).iter().rev().any(|event| {
        matches!(&event.kind, EventKind::ManaProduced {
            seat, source: actual, ability: key, bundle, ..
        } if *seat == actor && *actual == source && key == ability && bundle.iter().any(|&n| n > 0))
            && event_time(state, event.id)
                .is_some_and(|time| time.turn_sequence == state.turn_sequence())
    }))
}

#[cfg(feature = "native-game")]
pub fn historical_battlefield_control(
    state: &State,
    event: EventId,
    object: ObjectRef,
    controller: SeatId,
) -> bool {
    history::crime_object_at(state, event, object) == Some((Zone::Battlefield, controller))
}

#[cfg(feature = "native-game")]
fn event_id_is_zero(event: &EventId) -> bool {
    event.0 == 0
}


#[cfg(feature = "native-game")]
/// Uniquely owned history temporarily held by the state transaction.
/// The only permitted write here removes entries after a saved checkpoint.
pub struct TransactionJournal {
    rows: Vec<Event>,
    time: Option<event_time_index::EventTimeIndex>,
    private_zone_links: std::collections::BTreeMap<EventId, PrivateZoneLink>,
}

#[cfg(feature = "native-game")]
impl TransactionJournal {
    pub fn len(&self) -> usize {
        self.rows.len()
    }

    pub fn truncate(&mut self, committed_len: usize) {
        self.rows.truncate(committed_len);
        let tail = self.rows.last().map(|row| row.id);
        if let Some(time) = &mut self.time {
            time.truncate_after(tail);
        }
        if let Some(tail) = tail {
            if let Some(first_rejected) = tail.0.checked_add(1) {
                drop(self.private_zone_links.split_off(&EventId(first_rejected)));
            }
        } else {
            self.private_zone_links.clear();
        }
    }
}

#[cfg(feature = "native-game")]
pub trait EventStateExt: Sized {
    fn take_transaction_journal(&mut self) -> TransactionJournal;
    fn install_transaction_journal(&mut self, journal: TransactionJournal);
    fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError>;
    fn normalize_legacy_departures(&mut self, host: &dyn EventsCoreHost) -> Result<(), EventError>;
    fn validate(&self, host: &dyn EventsCoreHost) -> Result<(), EventError>;
    fn validate_timing(&self, host: &dyn EventsCoreHost, committed_turn: u64) -> Result<(), EventError>;
    fn validate_catalog(&self, host: &dyn EventsCoreHost, catalog: &Catalog) -> Result<(), EventError>;
    fn last_event(&self) -> EventId;
    fn append_at(&mut self, cause: Option<EventId>, kind: EventKind, time: Option<EventTimeStamp>) -> Result<EventId, EventError>;
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError>;
}

#[cfg(feature = "native-game")]
impl EventStateExt for EventState {
    fn take_transaction_journal(&mut self) -> TransactionJournal {
        TransactionJournal {
            rows: std::mem::take(&mut self.journal),
            time: self.event_time.take(),
            private_zone_links: std::mem::take(&mut self.private_zone_links),
        }
    }
    fn install_transaction_journal(&mut self, journal: TransactionJournal) {
        self.journal = journal.rows;
        self.event_time = journal.time;
        self.private_zone_links = journal.private_zone_links;
    }
    fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError> {
        if !self.journal.is_empty() || !event_id_is_zero(&self.prefix_through) {
            return Err(EventError::Invalid(
                "event prefix must be restored before native publication",
            ));
        }
        self.prefix_through = through;
        Ok(())
    }
    fn normalize_legacy_departures(&mut self, host: &dyn EventsCoreHost) -> Result<(), EventError> {
        host.normalize_legacy_departures(self)
    }
    fn validate(&self, host: &dyn EventsCoreHost) -> Result<(), EventError> {
        let mut renowned = std::collections::BTreeSet::new();
        for (index, event) in self.journal.iter().enumerate() {
            if let EventKind::DepartedPlayerArtifactCount { seat, .. } = event.kind
                && index.checked_sub(1).and_then(|i| self.journal.get(i)).is_none_or(|prior|
                    event.cause != Some(prior.id) || !matches!(prior.kind,
                        EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat: actual }) if actual == seat))
            {
                return Err(EventError::Invalid("artifact count is not bound to its seat's elimination"));
            }
            if let EventKind::BecameRenowned { permanent } = &event.kind
                && (permanent.zone != Zone::Battlefield || !renowned.insert(permanent.reference))
            {
                return Err(EventError::Invalid("invalid or duplicate renown receipt"));
            }
            if self.prefix_through.0.checked_add(index as u64 + 1) != Some(event.id.0)
                || event
                    .cause
                    .is_some_and(|cause| cause.0 == 0 || cause >= event.id)
            {
                return Err(EventError::Invalid("journal is missing a causal event"));
            }
            if let EventKind::StateBased(np_rules_state_data::sba::SbaEvent::UnattachedAuraDeath { aura, host_death }) = event.kind {
                let valid = event.cause.is_some_and(|departure|
                    host_death < departure && history::event_at_rows(&self.journal, departure).is_some_and(|row|
                        matches!(row.kind, EventKind::ZoneChanged { from: Some(prior), origin: np_rules_state_data::state::Zone::Battlefield,
                            destination: np_rules_state_data::state::Zone::Graveyard, .. } if prior == aura)))
                    && history::event_at_rows(&self.journal, host_death).is_some_and(|row|
                        matches!(row.kind, EventKind::ZoneChanged { from: Some(host), .. }
                            if self.departures.at_event(host, host_death).is_some_and(|receipt|
                                receipt.left_battlefield_to_graveyard() && receipt.had_attachment(aura))));
                if !valid {
                    return Err(EventError::Invalid("Aura state-based receipt does not match its two departures"));
                }
            }
            if let EventKind::PermanentTransformed { before, after, from_face, to_face } = &event.kind
                && (before.reference != after.reference || before.controller != after.controller
                    || before.zone != Zone::Battlefield || after.zone != Zone::Battlefield
                    || from_face.toggled() != *to_face)
            {
                return Err(EventError::Invalid("malformed committed transformation"));
            }
            if matches!(event.kind, EventKind::SpellCast { evoked: true, origin, .. }
                if origin != Zone::Hand || self.event_time.is_none())
            {
                return Err(EventError::Invalid("Evoke requires a committed V6 hand cast"));
            }
            if let EventKind::SpellCast { offering: Some(proof), origin, .. } = &event.kind
                && (*origin != Zone::Hand || self.event_time.is_none()
                    || event_id_is_zero(&proof.departure) || proof.departure >= event.id)
            {
                return Err(EventError::Invalid("Offering requires a committed hand cast and earlier sacrifice"));
            }
            if matches!(event.kind, EventKind::Damage { combat, combat_source: Some(_), .. }
                if !combat || self.event_time.is_none())
            {
                return Err(EventError::Invalid("combat damage source facts use the wrong event carrier"));
            }
            if matches!(event.kind, EventKind::Damage { assigned_target, .. }
                if assigned_target.is_some() != self.event_time.is_some())
            {
                return Err(EventError::Invalid("damage assignment facts use the wrong event carrier"));
            }
            if let EventKind::ZoneChanged { details: Some(details), destination, to, entry, .. } = &event.kind
                && details.entered_face_down
                && (self.event_time.is_none() || *destination != Zone::Battlefield
                    || !entry.as_ref().is_some_and(|facts| {
                        Some(facts.reference) == *to && facts.zone == Zone::Battlefield
                    }))
            {
                return Err(EventError::Invalid("invalid face-down arrival receipt"));
            }
            if let EventKind::ZoneChanged { details: Some(details), destination, to, entry, .. } = &event.kind
                && let Some(chosen) = &details.chosen_entry_type
                && (self.event_time.is_none() || *destination != Zone::Battlefield
                    || details.entered_face_down || !chosen_type::is_known(chosen)
                    || !entry.as_ref().is_some_and(|facts| Some(facts.reference) == *to))
            {
                return Err(EventError::Invalid("invalid chosen creature-type arrival receipt"));
            }
            if let EventKind::ZoneChanged { details, .. } = &event.kind
                && details.as_ref().and_then(|details| details.participants).is_some()
                    != self.event_time.is_some()
            {
                return Err(EventError::Invalid("zone participation facts use the wrong event carrier"));
            }
        }
        host.validate_remaining_event_state(self)?;
        self.draws.validate()?;
        if !self.attack_departures.is_empty() || !self.damage_departures.is_empty() {
            return Err(EventError::Invalid(
                "legacy departure receipts require normalization",
            ));
        }
        self.triggers.validate(host, self.last_event())
    }
    fn validate_timing(&self, host: &dyn EventsCoreHost, committed_turn: u64) -> Result<(), EventError> {
        if self.damage.prevention_prohibited_turn.is_some_and(|turn| turn != committed_turn) {
            return Err(EventError::Invalid("damage prevention prohibition belongs to another turn"));
        }
        host.validate_remaining_event_timing(self, committed_turn)?;
        self.trigger_usage.validate(committed_turn)?;
        self.draws.validate_turn(committed_turn)?;
        Ok(())
    }
    fn validate_catalog(&self, host: &dyn EventsCoreHost, catalog: &Catalog) -> Result<(), EventError> {
        if catalog.schema_version() < 6 && (self.damage.prevention_prohibited_turn.is_some()
            || self.life_gain_prohibition.is_some()
            || self.event_time.is_some()
            || self.journal.iter().any(|event| matches!(event.kind,
                EventKind::PermanentPhased { .. } | EventKind::PermanentGoaded { .. }
                    | EventKind::CreatureKept { .. } | EventKind::LoneBlockerChosen { .. }
                    | EventKind::PermanentKeptByType { .. }
                    | EventKind::AttackerBecameBlocked { .. }
                    | EventKind::SoulbondPaired { .. } | EventKind::TargetsAnnounced { .. }
                    | EventKind::Exploited { .. }
                    | EventKind::BecameMonstrous { .. }
                    | EventKind::BecameRenowned { .. }
                    | EventKind::PermanentTransformed { .. }
                    | EventKind::TurnedFaceUp { .. }
                    | EventKind::ClassLevelChanged { .. }
                    | EventKind::RoomUnlocked { .. }
                    | EventKind::StaticCastPaymentCommitted { .. }
                    | EventKind::ColoredLifeReductionPaid { .. }
                    | EventKind::PrintedManaSymbolPaid { .. }
                    | EventKind::OptionalHandRedrawDecision { .. }
                    | EventKind::OptionalHandRedrawCommitted { .. }
                    | EventKind::AbilityActivated { payer_cost: Some(_), .. }
                    | EventKind::AbilityActivated { waterbend: Some(_), .. }
                    | EventKind::AbilityActivated { loyalty_x: Some(_), .. }
                    | EventKind::AbilityActivated { channel_x: Some(_), .. }
                    | EventKind::AbilityActivated { equipment_attachment: Some(_), .. }
                    | EventKind::PermanentExerted { .. })))
        {
            return Err(EventError::Invalid("event time index requires the V6 carrier"));
        }
        let mut lone_blocker_casts = std::collections::BTreeSet::new();
        let mut observed_turn = None;
        for event in &self.journal {
            if let EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::TurnBegan { number, .. }) =
                &event.kind
            {
                observed_turn = Some(*number);
            }
            if let EventKind::LoneBlockerChosen { defender, turn, .. } = event.kind {
                let anchor = event.cause.filter(|cause| *cause < event.id)
                    .ok_or(EventError::Invalid("Lone blocker lacks its resolving cast"))?;
                let source = self.journal.iter().find(|row| row.id == anchor);
                let exact = matches!(source.map(|row| &row.kind), Some(EventKind::Scheduler(
                    np_rules_state_data::scheduler::SchedulerEvent::StackAdded {
                        controller, disclosure: Some(disclosure), ..
                    })) if *controller != defender && disclosure.program.ability.as_deref()
                        .and_then(|id| catalog.ability(id)).is_some_and(|ability|
                            matches!(ability.instructions.as_slice(), [np_card_program::artifacts::Operation::ChoosePublicObject {
                                choice: np_card_program::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
                            }])));
                if !exact || observed_turn.is_some_and(|current| current != turn)
                    || !lone_blocker_casts.insert(anchor)
                {
                    return Err(EventError::Invalid("Lone blocker changed its cast or turn"));
                }
            }
            if let EventKind::AbilityActivated { ability, equipment_attachment, .. } = &event.kind {
                let needs_snapshot = catalog.ability(ability).is_some_and(|definition| matches!(
                    definition.instructions.as_slice(),
                    [np_card_program::artifacts::Operation::PhaseOutEquippedCreature],
                ));
                if equipment_attachment.is_some() != needs_snapshot {
                    return Err(EventError::Invalid("activation attachment snapshot differs from its admitted ability"));
                }
            }
        }
        if catalog.schema_version() < 5 && !self.private_zone_links.is_empty() {
            return Err(EventError::Invalid(
                "private movement receipts require the V5 carrier",
            ));
        }
        for (index, event) in self.journal.iter().enumerate() {
            let EventKind::ManaProduced { seat, source, ability, .. } = &event.kind else { continue; };
            let needs_exert = catalog.ability(ability).is_some_and(|definition|
                matches!(&definition.kind, np_card_program::artifacts::AbilityKind::Activated { activation }
                    if activation.requirements.mana_aftermath == Some(
                        np_card_program::artifacts::activation_requirements::ManaAftermath::ExertSource)));
            if !needs_exert {
                continue;
            }
            let Some(tap) = event.cause else {
                return Err(EventError::Invalid("exert mana lacks its original tap receipt"));
            };
            let Some(tap_record) = history::event_at_rows(&self.journal, tap) else {
                if tap <= self.prefix_through { continue; }
                return Err(EventError::Invalid("exert mana lost its exact tap"));
            };
            if !matches!(&tap_record.kind, EventKind::TapChanged { before, tapped:true, .. }
                if before.reference == *source && before.controller == *seat)
                || self.journal[..index].iter().rev().take_while(|row| row.id > tap).filter(|row|
                    matches!(&row.kind, EventKind::PermanentExerted { permanent, controller, linked_program }
                        if permanent == source && controller == seat && linked_program == ability)).count() != 1
            {
                return Err(EventError::Invalid("exert mana lacks its single original exert payment"));
            }
        }
        host.validate_remaining_event_catalog(self, catalog)?;
        self.triggers.validate_catalog(host, catalog)
    }
    fn last_event(&self) -> EventId {
        self.journal
            .last()
            .map_or(self.prefix_through, |event| event.id)
    }
    fn append_at(&mut self, cause: Option<EventId>, kind: EventKind, time: Option<EventTimeStamp>) -> Result<EventId, EventError> {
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
            (None, None) => {},
            _ => return Err(EventError::Invalid("committed event lacks its authorized timing scope")),
        }
        self.journal.push(Event { id, cause, kind });
        Ok(id)
    }
    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        self.append_at(cause, kind, None)
    }
}

#[cfg(feature = "native-game")]
/// Opt in only a newly authorized V6 lineage, before any raw native emit.
pub fn enable_event_time(state: &mut State) -> Result<(), EventError> {
    if !state.events.journal.is_empty() || !event_id_is_zero(&state.events.prefix_through)
        || state.events.event_time.is_some() {
        return Err(EventError::Invalid("event time starts before a new native journal"));
    }
    state.events.event_time = Some(event_time_index::EventTimeIndex::start());
    Ok(())
}

#[cfg(feature = "native-game")]
pub fn event_time(state: &State, event: EventId) -> Option<EventTimeStamp> {
    event_at(state, event)?;
    state.events.event_time.as_ref()?.time(event)
}

#[cfg(feature = "native-game")]
pub fn has_event_time(state: &State) -> bool {
    state.events.event_time.is_some()
}

#[cfg(feature = "native-game")]
pub fn validate_event_time(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    let Some(index) = &state.events.event_time else { return Ok(()); };
    let actual = &state.events.journal;
    let bounds = actual.first().zip(actual.last()).map(|(first, last)| (first.id, last.id));
    index.validate(bounds, state.revision(), state.turn_sequence(), state.players().len())?;
    host.validate_graveyard_flashback_history(state, catalog)?;
    triggers::validate_saga_cast_rider_history(host, state, catalog)?;
    event_context::validate_untap_phasing_receipts(state, catalog)
}

#[cfg(feature = "native-game")]
pub fn validate_turn_occurrences(
    host: &dyn EventsCoreHost,
    state: &State,
) -> Result<(), EventError> {
    host.validate_remaining_turn_occurrences(state)?;
    if let Some(time) = &state.events.event_time {
        time.validate_journal(&state.events.journal, state.scheduler.step_occurrence)?;
        event_context::validate_dealer_attachment_receipts(state)?;
        event_context::validate_damage_soulbond_receipts(state)?;
        event_context::validate_zone_participants(host, state)?;
        triggers::validate_delayed_firings(host, state)?;
    }
    Ok(())
}

#[cfg(feature = "native-game")]
/// Commander color identity uses designated physical cards and their original
/// Oracle definitions, regardless of the commanders' current zones or control.
pub fn commander_identity_life_due(
    state: &State, catalog: &np_rules_state_data::artifacts::Catalog, seat: SeatId,
) -> Result<u32, EventError> {
    let mut colors = [false; 5];
    for card in state.cards().filter(|card| card.commander.is_some() && card.owner == seat) {
        let definition = catalog.card(&card.definition)
            .ok_or(EventError::Invalid("commander definition is absent from the catalog"))?;
        for color in &definition.color_identity {
            if let Some(seen) = colors.get_mut(color.index()) {
                *seen = true;
            }
        }
    }
    Ok(colors.into_iter().map(u32::from).sum())
}

#[cfg(feature = "native-game")]
/// Validate against the private departure ledger without copying hand or
/// library identities into the activation announcement.
pub fn validate_payer_cost(
    state: &State, catalog: &np_rules_state_data::artifacts::Catalog, activation: &Event,
    price: Option<np_card_program::artifacts::activation_requirements::ActivationSourcePayment>,
    chosen_color_mana_price: bool,
) -> Result<(), EventError> {
    use np_card_program::artifacts::activation_requirements::ActivationSourcePayment as Price;
    use np_rules_state_data::artifacts::activation_requirements::PayerCostReceipt as Paid;
    use np_card_program::artifacts::cost::CostSlotId;
    let EventKind::AbilityActivated { seat, source, ability, payer_cost, spent, .. } = &activation.kind else {
        return Err(EventError::Invalid("activation cost lacks an announcement"));
    };
    let invalid = || EventError::Invalid("activation price differs from committed events");
    if chosen_color_mana_price {
        let Some(Paid::SourceChosenColorMana { color }) = *payer_cost else {
            return Err(invalid());
        };
        if price.is_some() || color == np_card_program::artifacts::ManaColor::Colorless
            || spent.iter().enumerate().any(|(index, amount)| index != color.index() && *amount != 0)
            || state.object(*source).is_ok_and(|card| card.zone == Zone::Battlefield
                && !card.phased_out && state.chosen_color(*source) != Some(color))
        {
            return Err(invalid());
        }
        return Ok(());
    }
    let fresh = |id: EventId| {
        id < activation.id && !journal(state).iter().rev().filter(|row|row.id < activation.id)
            .take_while(|row| row.id > id)
            .any(|row| matches!(&row.kind, EventKind::AbilityActivated { .. }))
    };
    match (price, *payer_cost) {
        (Some(Price::DiscardHand), Some(Paid::DiscardHand { count:0, batch:None })) => {}
        (Some(Price::DiscardHand), Some(Paid::DiscardHand { count, batch:Some(id) })) => {
            let EventKind::EffectDiscarded { actor, owner, members } =
                &event_at(state,id).ok_or_else(invalid)?.kind else { return Err(invalid()) };
            if !fresh(id) || actor != seat || owner != seat || count == 0 || members.len() != usize::from(count) {
                return Err(invalid());
            }
            let mut ordinals = std::collections::BTreeSet::new();
            for &member in members {
                let receipt = state.events.departures.discard_member(member).ok_or_else(invalid)?;
                let DepartureCause::SelectedPaidCost { payer, ability: name, cost_slot, occurrence,
                    operation: PaidDepartureKind::Discard } = &receipt.cause else { return Err(invalid()) };
                if member >= id || !fresh(member) || payer != seat || name != ability || *cost_slot != CostSlotId::DISCARD_HAND
                    || *occurrence >= count || !ordinals.insert(*occurrence)
                    || receipt.before.origin != Zone::Hand || receipt.before.owner != *seat
                {
                    return Err(invalid());
                }
            }
        }
        (Some(Price::MillOne), Some(Paid::MillOne { action })) => {
            let record = event_at(state,action).ok_or_else(invalid)?;
            let EventKind::LibraryAction { actor,owner,action:LibraryActionKind::Mill { requested:1, milled } } =
                &record.kind else { return Err(invalid()) };
            let cause = record.cause.ok_or_else(invalid)?;
            let EventKind::ZoneChanged { origin:Zone::Library,destination,details:Some(details),.. } =
                &event_at(state,cause).ok_or_else(invalid)?.kind else { return Err(invalid()) };
            if !fresh(action) || !fresh(cause) || cause >= action || actor != seat || owner != seat
                || *milled != u32::from(*destination == Zone::Graveyard)
                || details.milled != (*milled == 1)
                || details.participants.as_ref().is_none_or(|p| p.owner != *seat)
            {
                return Err(invalid());
            }
        }
        (Some(Price::CommanderIdentityLife), Some(Paid::CommanderIdentityLife { amount, paid })) => {
            if amount != commander_identity_life_due(state, catalog, *seat)? {
                return Err(invalid());
            }
            match paid {
                None if amount == 0 => {}
                Some(id) if fresh(id) && amount > 0 && matches!(event_at(state,id).map(|row| &row.kind),
                    Some(EventKind::ActivationLifePaid { seat:actor,source:object,ability:name,amount: actual })
                        if actor == seat && object == source && name == ability && *actual == amount) => {}
                _ => return Err(invalid()),
            }
        }
        (Some(Price::HalfLifeUp), Some(Paid::HalfLifeUp { basis, paid })) => {
            let due = Price::half_life_up(basis);
            match paid {
                None if due == 0 => {}
                Some(id) if fresh(id) && due > 0 && matches!(event_at(state,id).map(|row| &row.kind),
                    Some(EventKind::ActivationLifePaid { seat:actor,source:object,ability:name,amount })
                        if actor == seat && object == source && name == ability && *amount == due) => {}
                _ => return Err(invalid()),
            }
        }
        // Source counter placement is bound to the announcement by the paid continuation.
        (None | Some(Price::ReturnToOwnerHand | Price::Exert | Price::PlaceMinusOneMinusOne), None) => {}
        _ => return Err(invalid()),
    }
    Ok(())
}

#[cfg(feature = "native-game")]
/// Sum committed damage dealt to the player, including damage that changed
/// counters instead of life. Attempted, prevented and redirected-away damage
/// do not contribute.
pub fn damage_received_in_turn_rows<'a>(
    rows: impl IntoIterator<Item = &'a Event>,
    controller: SeatId,
) -> Result<i64, EventError> {
    rows.into_iter().filter_map(|row| match &row.kind {
        EventKind::Damage { target: DamageTarget::Player(seat), dealt, .. } if *seat == controller =>
            Some(i64::from(*dealt)),
        _ => None,
    }).try_fold(0i64, |total, amount| total.checked_add(amount)
        .ok_or(EventError::Invalid("damage received total overflow")))
}

#[cfg(feature = "native-game")]
pub fn enchantment_return_authorized(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    discovery: Option<EventId>,
    death: EventId,
    graveyard: ObjectRef,
) -> bool {
    let Some(discovered) = discovery.and_then(|id| event_at(state, id)) else { return false };
    let EventKind::TriggerDiscovered { occurrence } = &discovered.kind else { return false };
    let TriggerContext::SubscribedZone { subject, event } = occurrence.context else { return false };
    if event != death || occurrence.cause != death || discovered.cause != Some(death)
        || occurrence.discovery != Some(discovered.id) || occurrence.source != Some(subject)
    {
        return false;
    }
    catalog.card(&occurrence.card).is_some_and(|card|
        card.all_face_abilities().any(|ability| ability.id == occurrence.ability
            && matches!(ability.instructions.as_slice(),
                [np_card_program::artifacts::instruction::Operation::ReanimateContextCardLki {
                    controller: np_card_program::artifacts::instruction::ReanimateReturnController::ContextOwner,
                    tapped: false, return_as_enchantment: true, transformed_entry: false, entry_counter: None,
                }])))
        && host.departure(state, subject).is_some_and(|receipt|
            receipt.event == death && receipt.arrival == graveyard && receipt.left_battlefield_to_graveyard()
                && receipt.before.is_physical_card() && receipt.effective().is_some_and(|facts|
                    facts.has_type(np_card_program::artifacts::CardType::Creature)))
}

#[cfg(feature = "native-game")]
pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

#[cfg(feature = "native-game")]
pub fn tail(state: &State) -> EventId {
    state.events.last_event()
}

#[cfg(feature = "native-game")]
pub fn miracle_waiting_for(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> bool {
    state.events.triggers.waiting()
        .chain(host.pending_trigger_frames(state))
        .any(|trigger| trigger.source == Some(source)
            && host
                .miracle_permission_ability_id(catalog, &trigger.card)
                .is_some_and(|ability| ability == trigger.ability)
            && host.miracle_revealed(
                state, trigger.controller, source, &trigger.card, trigger.cause,
            ))
}

#[cfg(feature = "native-game")]
pub fn last_event_id(state: &State) -> Option<EventId> {
    let id = state.events.last_event();
    (id.0 != 0).then_some(id)
}

#[cfg(feature = "native-game")]
pub fn damage_dealer_attachment_observed(
    state: &State, event: EventId, creature: ObjectRef, provider: ObjectRef,
) -> bool {
    events_after(state, event).iter().any(|row| matches!(&row.kind,
        EventKind::EventObjectAttachmentObservers { creature: host, providers }
            if row.cause == Some(event) && *host == creature && providers.contains(&provider)))
}

#[cfg(feature = "native-game")]
pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

#[cfg(feature = "native-game")]
pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
    let time = state.events.event_time.as_ref().map(|_| EventTimeStamp::capture(state));
    state.events.append_at(None, kind, time)
}

#[cfg(feature = "native-game")]
/// Disclose foretold identities at departure or after a terminal result.
pub fn reveal_foretold_cards(
    state: &mut State,
    departing: Option<&[SeatId]>,
) -> Result<(), EventError> {
    if departing.is_none() && state.result().is_none() {
        return Err(EventError::Invalid("foretell disclosure requires a terminal result"));
    }
    let mut revealed = std::collections::BTreeMap::<SeatId, Vec<ExileFace>>::new();
    for designation in state.hand_special_exile_actions() {
        if designation.kind != np_rules_state_data::state::ExileDesignationKind::Foretell
            || departing.is_some_and(|seats| !seats.contains(&designation.actor))
        {
            continue;
        }
        let card = state.object(designation.object)?;
        revealed.entry(designation.actor).or_default().push(ExileFace {
            object: designation.object,
            definition: card.definition.clone(),
        });
    }
    for (owner, contents) in revealed {
        emit(state, EventKind::ForetoldCardsRevealed { owner, contents })?;
    }
    Ok(())
}

#[cfg(feature = "native-game")]
pub fn publish_hand_exile_action(
    host: &dyn EventsCoreHost,
    state: &mut State,
    movement: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    host.validate_final_action_mana(state, &kind)?;
    emit_caused(state, movement, kind)
}

#[cfg(feature = "native-game")]
pub fn cascade_grant_source_at(
    state: &State, event: EventId, object: ObjectRef,
) -> Option<(Zone, SeatId)> {
    history::crime_object_at(state, event, object)
}

#[cfg(feature = "native-game")]
pub fn retarget_controller_witness(
    state: &State, event: EventId, object: ObjectRef, controller: SeatId,
) -> bool {
    history::crime_object_at(state, event, object)
        .is_some_and(|role| role == (Zone::Battlefield, controller))
}

#[cfg(feature = "native-game")]
pub fn emit_caused(
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    let time = state.events.event_time.as_ref().map(|_| EventTimeStamp::capture(state));
    state.events.append_at(Some(cause), kind, time)
}

#[cfg(all(test, feature = "native-game"))]
mod transaction_tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;

    #[test]
    fn transferred_journal_rolls_back_its_suffix_and_preserves_causal_history() {
        let mut original = EventState::default();
        let start = original
            .append(
                None,
                EventKind::CardDrawn {
                    seat: SeatId(0),
                    facts: None,
                },
            )
            .unwrap();
        let cause = original
            .append(
                Some(start),
                EventKind::LifeChanged {
                    seat: SeatId(0),
                    delta: 2,
                },
            )
            .unwrap();
        let sibling = original.clone();
        let before = serde_json::to_vec(&original).unwrap();
        let prefix_allocation = original.journal.as_ptr();

        let journal = original.take_transaction_journal();
        let committed_len = journal.len();
        let mut staged = original.clone();
        staged.install_transaction_journal(journal);
        assert_eq!(staged.journal.as_ptr(), prefix_allocation);
        assert_eq!(staged.journal, sibling.journal);

        let rejected = staged
            .append(
                Some(cause),
                EventKind::CardDrawn {
                    seat: SeatId(1),
                    facts: None,
                },
            )
            .unwrap();
        let mut journal = staged.take_transaction_journal();
        journal.truncate(committed_len);
        original.install_transaction_journal(journal);
        assert_eq!(serde_json::to_vec(&original).unwrap(), before);
        original.validate(&crate::test_host::TestHost).unwrap();

        let accepted = original
            .append(
                Some(cause),
                EventKind::LifeChanged {
                    seat: SeatId(1),
                    delta: 1,
                },
            )
            .unwrap();
        assert_eq!(accepted, rejected);
        assert_eq!(original.journal[..committed_len], sibling.journal);
        assert_eq!(original.journal.last().unwrap().cause, Some(cause));
        assert_eq!(sibling.last_event(), cause);
        assert_eq!(serde_json::to_vec(&sibling).unwrap(), before);
        original.validate(&crate::test_host::TestHost).unwrap();
    }

    #[test]
    fn class_level_changed_event_kind_serde_roundtrip() {
        let event = EventKind::ClassLevelChanged {
            permanent: ObjectRef {
                id: np_rules_state_data::state::ObjectId(11),
                incarnation: 3,
            },
            controller: SeatId(0),
            level: 2,
        };
        let encoded = serde_json::to_string(&event).expect("serialize class level event");
        assert!(encoded.contains("\"kind\":\"class_level_changed\""));
        assert!(encoded.contains("\"level\":2"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize class level event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn mutated_event_kind_serde_roundtrip() {
        let event = EventKind::Mutated {
            permanent: ObjectRef {
                id: np_rules_state_data::state::ObjectId(7),
                incarnation: 2,
            },
            merged_card: "card-gemrazer".to_string(),
        };
        let encoded = serde_json::to_string(&event).expect("serialize mutated event");
        assert!(encoded.contains("\"kind\":\"mutated\""));
        assert!(encoded.contains("\"merged_card\":\"card-gemrazer\""));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize mutated event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn exploited_event_kind_serde_roundtrip() {
        let event = EventKind::Exploited {
            source: ObjectRef {
                id: np_rules_state_data::state::ObjectId(3),
                incarnation: 1,
            },
            sacrificed: ObjectRef {
                id: np_rules_state_data::state::ObjectId(4),
                incarnation: 1,
            },
            controller: SeatId(0),
            zone_event: EventId(9),
        };
        let encoded = serde_json::to_string(&event).expect("serialize exploited event");
        assert!(encoded.contains("\"kind\":\"exploited\""));
        assert!(encoded.contains("\"zone_event\":9"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize exploited event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn became_monstrous_event_kind_serde_roundtrip() {
        let event = EventKind::BecameMonstrous {
            permanent: ObjectRef {
                id: np_rules_state_data::state::ObjectId(5),
                incarnation: 2,
            },
            controller: SeatId(1),
            amount: 3,
        };
        let encoded = serde_json::to_string(&event).expect("serialize became_monstrous event");
        assert!(encoded.contains("\"kind\":\"became_monstrous\""));
        assert!(encoded.contains("\"amount\":3"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize became_monstrous event");
        assert_eq!(decoded, event);
    }

    #[test]
    fn waterbend_announcement_is_optional_and_preserves_the_locked_price() {
        let mut event = EventKind::AbilityActivated {
            equipment_attachment: None,
                permanent_types: Vec::new(), payer_cost: None,
            seat: SeatId(0),
            source: ObjectRef { id: np_rules_state_data::state::ObjectId(7), incarnation: 1 },
            ability: "card:activate:one".into(),
            targets: vec![],
            spent: [0; 6],
            spent_sources: vec![],
            waterbend: None, loyalty_x: None, channel_x: None,
        };
        let legacy = serde_json::to_string(&event).unwrap();
        assert!(!legacy.contains("waterbend"));
        assert!(!legacy.contains("permanent_types"));
        assert_eq!(serde_json::from_str::<EventKind>(&legacy).unwrap(), event);
        let EventKind::AbilityActivated { waterbend, source, .. } = &mut event else { unreachable!() };
        *waterbend = Some(np_rules_state_data::artifacts::cost::WaterbendPayment {
            adjusted_generic: 1,
            taps: vec![(*source, EventId(3))],
        });
        let encoded = serde_json::to_string(&event).unwrap();
        assert_eq!(serde_json::from_str::<EventKind>(&encoded).unwrap(), event);
        assert_ne!(serde_json::from_str::<EventKind>(&legacy).unwrap(), event);
    }

    #[test]
    fn permanent_exerted_event_kind_serde_roundtrip() {
        let event = EventKind::PermanentExerted {
            permanent: ObjectRef {
                id: np_rules_state_data::state::ObjectId(7),
                incarnation: 1,
            },
            controller: SeatId(0),
            linked_program: "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2".to_owned(),
        };
        let encoded = serde_json::to_string(&event).expect("serialize permanent_exerted event");
        assert!(encoded.contains("\"kind\":\"permanent_exerted\""));
        assert!(encoded.contains("04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2"));
        let decoded: EventKind =
            serde_json::from_str(&encoded).expect("deserialize permanent_exerted event");
        assert_eq!(decoded, event);
    }
}
