//! Zero-sized [`EffectsPermanentsHost`] implementation forwarding `np-rules-effects-permanents`
//! callbacks faithfully to `crate::game::*` and sibling `crate::*`.

#[allow(unused_imports)]
use crate::ext::*;

use std::any::Any;
use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DamageShare, DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::{
    CreatureSubtypeSet, DeathExileScope, TokenCleanup, TokenCopyException,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::{
    AmountExpr, PlayerMaximumMetric, PublicCondition, QuantityModifier, QueryQuantity,
};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, CounterKind, Keyword, ManaColor,
    ObjectPredicate, Operation, RecipientRef, TargetGroup, TargetRequirement,
};
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier};
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_game_state::object_forms::FaceDownForm;
use np_game_state::private_domains::PreparedLibraryParcel;
use np_rules_effects_permanents::{
    EffectDecision as PEffectDecision, EffectProgress as PEffectProgress,
    InstructionOutcome as PInstructionOutcome,
};
use np_rules_effects_permanents::host::{
    AttachmentLink as PAttachmentLink, AttachmentPurpose as PAttachmentPurpose,
    AuraEntry as PAuraEntry, AuraEntryFailure as PAuraEntryFailure,
    AuraEntryProgress as PAuraEntryProgress, AuraPlacement as PAuraPlacement,
    BoundAbilityBody as PBoundAbilityBody, CombatError as PCombatError,
    CounterAmountUpdate as PCounterAmountUpdate, CounterDirection as PCounterDirection,
    CounterReceipt as PCounterReceipt, EffectsPermanentsHost,
    EventTimeStamp as PEventTimeStamp, LayerDuration as PLayerDuration,
    LifeBatch as PLifeBatch, ManifestArrival as PManifestArrival,
    MatchContext as PMatchContext, PreparedAuraAttachment as PPreparedAuraAttachment,
    PreparedControlledAttachment as PPreparedControlledAttachment,
    PreparedCounters as PPreparedCounters, ReadStage as PReadStage,
    ResolvedCounterLeg as PResolvedCounterLeg, TargetContext as PTargetContext,
    TokenBatchEntry as PTokenBatchEntry, TokenDescriptor as PTokenDescriptor,
    ZoneDraft as PZoneDraft, ZoneProgress as PZoneProgress,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::events::damage::{DamageProposal, DamageSource, ModifierId, NewDamageModifier};
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::destruction_regeneration::{DeathExileMark, DestructionProposal};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, TriggerContext, TriggerSpec};
use np_rules_layers::{
    CharacteristicFacts, CopyValues, PhaseReturn, SoulbondPair, SourceContinuityHistory,
    SourceContinuitySnapshot,
};
use np_rules_state_data::scheduler::{
    DelayedCleanupKind, ExtraCombatScheduleKind, StackEntry, TurnGrantSource,
};
use np_rules_state_data::state::{
    AttachmentEffect, AttachmentTarget, Card, CopiedTokenForm, FaceState, ManaPool, ObjectRef,
    PlayerCounterName, PlayerCounterTransition, PrivateDomain, SeatId, StackId, State, StateError,
    Zone,
};
use np_rules_state_data::wire::{ChoiceValue, Error, Selection, Target};

use crate::callbacks::EffectsBoardCallbacks;
use crate::EffectsBoardAdapter;
use crate::bridge::{attachments, combat, events};
use crate::types::{EffectProgress, InstructionOutcome, invalid_state};



fn unwrap_arc<T: Any + Send + Sync>(handle: Arc<dyn Any + Send + Sync>, label: &'static str) -> Result<T, EventError> {
    handle
        .downcast::<T>()
        .map_err(|_| EventError::Invalid(label))
        .and_then(|arc| Arc::try_unwrap(arc).map_err(|_| EventError::Invalid(label)))
}

fn to_rt_match(ctx: PMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

fn to_rt_target_ctx(ctx: PTargetContext) -> crate::types::TargetContext {
    crate::types::TargetContext {
        actor: ctx.controller,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_p_target_ctx(ctx: crate::types::TargetContext) -> PTargetContext {
    PTargetContext {
        controller: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_rt_read_stage(stage: PReadStage) -> Result<np_rules_layers::ReadStage, Error> {
    match stage {
        PReadStage::Printed | PReadStage::Base => Err(Error::unsupported(
            "layers.read_stage",
            "ReadStage",
            "Printed/Base ReadStage variants are not supported",
        )),
        PReadStage::Complete => Ok(np_rules_layers::ReadStage::Complete),
        PReadStage::StablePublic => Ok(np_rules_layers::ReadStage::StablePublic),
    }
}

fn to_rt_counter_legs(legs: Vec<PResolvedCounterLeg>) -> Vec<events::ResolvedCounterLeg> {
    legs.into_iter()
        .map(|l| events::ResolvedCounterLeg {
            object: l.object,
            counter: l.counter,
            direction: match l.direction {
                PCounterDirection::Place => events::CounterDirection::Place,
                PCounterDirection::Remove => events::CounterDirection::Remove,
                PCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
            },
            amount: l.amount,
            cause: l.cause,
        })
        .collect()
}

fn to_p_counter_receipts(receipts: Vec<events::CounterReceipt>) -> Vec<PCounterReceipt> {
    receipts
        .into_iter()
        .map(|r| PCounterReceipt {
            event: r.event,
            update: PCounterAmountUpdate {
                object: r.update.object,
                counter: r.update.counter,
                before: r.update.before,
                after: r.update.after,
            },
        })
        .collect()
}

fn to_p_zone_progress(p: events::ZoneProgress) -> PZoneProgress {
    match p {
        events::ZoneProgress::Complete(draft) => PZoneProgress::Complete(PZoneDraft::new(draft)),
        events::ZoneProgress::Awaiting(c) => PZoneProgress::Awaiting(c),
    }
}

fn to_p_prepared_aura(p: attachments::PreparedAuraAttachment) -> PPreparedAuraAttachment {
    PPreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: match p.placement {
            attachments::AuraPlacement::Spell => PAuraPlacement::Spell,
            attachments::AuraPlacement::Effect => PAuraPlacement::Effect,
        },
    }
}

fn from_p_prepared_aura(p: PPreparedAuraAttachment) -> attachments::PreparedAuraAttachment {
    attachments::PreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: match p.placement {
            PAuraPlacement::Spell => attachments::AuraPlacement::Spell,
            PAuraPlacement::Effect => attachments::AuraPlacement::Effect,
        },
    }
}

fn to_p_controlled_attachment(p: attachments::PreparedControlledAttachment) -> PPreparedControlledAttachment {
    PPreparedControlledAttachment {
        source: p.source,
        recipient: p.recipient,
        previous: p.previous,
        effect: p.effect,
    }
}

fn to_p_attachment_link(l: attachments::AttachmentLink) -> PAttachmentLink {
    PAttachmentLink {
        source: l.source,
        recipient: l.recipient,
        timestamp: l.timestamp,
        effect: l.effect,
    }
}

fn z_to_p_effect_progress(p: EffectProgress) -> PEffectProgress {
    let map_o = |o: InstructionOutcome| match o {
        InstructionOutcome::TargetLoses(s) => PInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => PInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => PInstructionOutcome::Applied,
        InstructionOutcome::Skipped => PInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => PInstructionOutcome::Exhausted,
    };
    match p {
        EffectProgress::Complete(o) => PEffectProgress::Complete(map_o(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            PEffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => PEffectProgress::Pending(PEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn to_p_effect_progress(p: EffectProgress) -> PEffectProgress {
    match p {
        EffectProgress::Complete(outcome) => PEffectProgress::Complete(to_p_outcome(outcome)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            PEffectProgress::CompleteWithReceipt {
                outcome: to_p_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => PEffectProgress::Pending(PEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn to_p_outcome(o: InstructionOutcome) -> PInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(s) => PInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => PInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => PInstructionOutcome::Applied,
        InstructionOutcome::Skipped => PInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => PInstructionOutcome::Exhausted,
    }
}

fn to_rt_purpose<'a>(purpose: PAttachmentPurpose<'a>) -> attachments::AttachmentPurpose<'a> {
    match purpose {
        PAttachmentPurpose::Effect => attachments::AttachmentPurpose::Effect,
        PAttachmentPurpose::Equip { activator, requirement } => {
            attachments::AttachmentPurpose::Equip { activator, requirement }
        }
        PAttachmentPurpose::OpponentCreature { activator, requirement } => {
            attachments::AttachmentPurpose::OpponentCreature { activator, requirement }
        }
    }
}

fn to_rt_token_entries(entries: Vec<PTokenBatchEntry>) -> Vec<events::TokenBatchEntry> {
    entries
        .into_iter()
        .map(|e| events::TokenBatchEntry {
            controller: e.controller,
            descriptor: match e.descriptor {
                PTokenDescriptor::Original(i) => events::TokenDescriptor::Original(i),
                PTokenDescriptor::Replaced(r) => events::TokenDescriptor::Replaced(r),
            },
            count: e.count,
            card_types: e.card_types,
            subtypes: e.subtypes,
        })
        .collect()
}

fn to_p_token_entries(entries: Vec<events::TokenBatchEntry>) -> Vec<PTokenBatchEntry> {
    entries
        .into_iter()
        .map(|e| PTokenBatchEntry {
            controller: e.controller,
            descriptor: match e.descriptor {
                events::TokenDescriptor::Original(i) => PTokenDescriptor::Original(i),
                events::TokenDescriptor::Replaced(r) => PTokenDescriptor::Replaced(r),
            },
            count: e.count,
            card_types: e.card_types,
            subtypes: e.subtypes,
        })
        .collect()
}

impl<C: EffectsBoardCallbacks> EffectsPermanentsHost for EffectsBoardAdapter<C> {
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        events::event_at(state, id)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn journal<'a>(&self, state: &'a State) -> &'a [Event] {
        events::journal(state)
    }
    fn tail(&self, state: &State) -> EventId {
        events::tail(state)
    }
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        events::emit(state, kind)
    }
    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        events::emit_caused(state, cause, kind)
    }
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        events::departure(state, subject)
    }
    fn paid_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        kind: PaidDepartureKind,
    ) -> Option<&'a DepartureReceipt> {
        events::paid_departure(state, reference, event, payer, ability, slot, kind).ok()
    }
    fn commit_ordinary_tap(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).commit_ordinary_tap(state, catalog, object, tapped, cause)
    }
    fn commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).commit_ordinary_taps(state, catalog, objects, tapped, cause)
    }
    fn commit_public_tap_state_snapshot(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).commit_public_tap_state_snapshot(state, catalog, objects, tapped)
    }
    fn prepare_resolved_counters(
        &self,
        state: &State,
        legs: Vec<PResolvedCounterLeg>,
    ) -> Result<PPreparedCounters, EventError> {
        events::prepare_resolved_counters(state, to_rt_counter_legs(legs)).map(PPreparedCounters::new)
    }
    fn prepare_resolved_counters_with_actor(
        &self,
        state: &State,
        legs: Vec<PResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<PPreparedCounters, EventError> {
        events::prepare_resolved_counters_with_actor(state, to_rt_counter_legs(legs), actor)
            .map(PPreparedCounters::new)
    }
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        prepared: PPreparedCounters,
    ) -> Result<Vec<PCounterReceipt>, EventError> {
        let rt_prepared = unwrap_arc::<events::PreparedCounters>(prepared.0, "invalid PreparedCounters handle")?;
        crate::bridge::Ev(&self.0).commit_counters_with_catalog(state, catalog, rt_prepared).map(to_p_counter_receipts)
    }
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<PZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, proposals, options).map(to_p_zone_progress)
    }
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change(state, catalog, rt_draft)
    }
    fn commit_zone_change_attached(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraft,
        enchant: &AuraEnchant,
        prepared: PPreparedAuraAttachment,
    ) -> Result<ZoneArrival, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change_attached(state, catalog, rt_draft, enchant, from_p_prepared_aura(prepared))
    }
    fn prepare_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        source: ObjectRef,
        controller: SeatId,
        entry: PAuraEntry,
    ) -> Result<PAuraEntryProgress, Error> {
        let rt_entry = match entry {
            PAuraEntry::SpellTarget(o) => attachments::AuraEntry::SpellTarget(o),
            PAuraEntry::SpellTargetPlayer(s) => attachments::AuraEntry::SpellTargetPlayer(s),
            PAuraEntry::EffectRecipient(o) => attachments::AuraEntry::EffectRecipient(o),
            PAuraEntry::EffectPlayer(s) => attachments::AuraEntry::EffectPlayer(s),
            PAuraEntry::Unspecified => attachments::AuraEntry::Unspecified,
        };
        Ok(match crate::bridge::Cb(&self.0).prepare_aura_entry(state, catalog, spec, source, controller, rt_entry)? {
            attachments::AuraEntryProgress::Attach(p) => PAuraEntryProgress::Attach(to_p_prepared_aura(p)),
            attachments::AuraEntryProgress::Choose(c) => PAuraEntryProgress::Choose(c),
            attachments::AuraEntryProgress::NoEntry(f) => PAuraEntryProgress::NoEntry(match f {
                attachments::AuraEntryFailure::RemainInOrigin => PAuraEntryFailure::RemainInOrigin,
                attachments::AuraEntryFailure::StackToOwnersGraveyard => PAuraEntryFailure::StackToOwnersGraveyard,
            }),
        })
    }
    fn enter_face_down(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        object: ObjectRef,
        form: FaceDownForm,
        cause: Option<EventId>,
    ) -> Result<PManifestArrival, EventError> {
        let a = crate::bridge::Ev(&self.0).enter_face_down(state, catalog, actor, object, form, cause)?;
        Ok(PManifestArrival {
            event: a.arrival.event,
            object: a.arrival.object,
            manifest_event: a.manifest_event,
        })
    }
    fn commit_goad(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        permanent: ObjectRef,
        rest_of_game: bool,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).commit_goad(state, catalog, entry, permanent, rest_of_game)
    }
    fn grant_regeneration_shield(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).grant_regeneration_shield(state, catalog, entry, slot)
    }
    fn grant_attached_regeneration_shield(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        host: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_departures::events::destruction_regeneration::grant_attached_regeneration_shield(
            self.0.events_departures_host(),
            state,
            catalog,
            entry,
            host,
        )
    }
    fn publish_distributed_token_entries(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ObjectRef],
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_distributed_token_entries(state, catalog, arrivals)
    }
    fn publish_created_token_entries(
        &self,
        state: &mut State,
        catalog: &Catalog,
        creator: SeatId,
        arrivals: &[ObjectRef],
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_created_token_entries(state, catalog, creator, arrivals)
    }
    fn publish_token_entries(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ObjectRef],
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_token_entries(state, catalog, arrivals)
    }
    fn committed_tokens_publish(
        &self,
        state: &mut State,
        catalog: &Catalog,
        roll: EventId,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).committed_tokens_publish(state, catalog, roll)
    }
    fn change_permanent_control_caused(
        &self,
        state: &mut State,
        permanent: ObjectRef,
        controller: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).change_permanent_control_caused(state, permanent, controller, cause)
    }
    fn discover_attachment_changed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        attachment: ObjectRef,
        target_is_player: bool,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).discover_attachment_changed(state, catalog, event, attachment, target_is_player)
    }
    fn apply_life_gain(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).apply_life_gain(state, catalog, seat, amount, source)
    }
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: PLifeBatch,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: batch.losses,
                gain: events::LifeGainPlan::None,
                source: batch.source,
                cause: batch.cause,
            },
        )
    }
    fn mark_death_exile(
        &self,
        marks: &mut Vec<DeathExileMark>,
        subject: ObjectRef,
        scope: DeathExileScope,
        expires_in_turn: u64,
    ) -> bool {
        events::mark_death_exile(marks, subject, scope, expires_in_turn)
    }
    fn register_damage_modifier(
        &self,
        state: &mut State,
        spec: NewDamageModifier,
    ) -> Result<ModifierId, EventError> {
        events::register_damage_modifier(state, spec)
    }
    fn publish_investigation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        cause: Option<EventId>,
    ) -> Result<Vec<ObjectRef>, EventError> {
        crate::bridge::Ev(&self.0).investigations_publish(state, catalog, actor, cause).map(|()| Vec::new())
    }
    fn direct_attack_seats(
        &self,
        state: &State,
        context: TriggerContext,
    ) -> Result<(EventId, SeatId, SeatId), EventError> {
        events::occurrences::direct_attack_seats(state, context)
    }
    fn attack_recipient_for_trigger(
        &self,
        state: &State,
        context: TriggerContext,
    ) -> Option<AttackRecipient> {
        crate::bridge::Ev(&self.0).attack_recipient_for_trigger(state, &context).ok().flatten()
    }
    fn entry_attached_player_attack_reward(
        &self,
        _state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<AttachedPlayerAttackReward>, Error> {
        Ok(events::occurrences::entry_attached_player_attack_reward(catalog, entry))
    }
    fn opponent_attacking_attached_player(
        &self,
        state: &State,
        _catalog: &Catalog,
        entry: &StackEntry,
        _reward: AttachedPlayerAttackReward,
    ) -> Result<bool, Error> {
        Ok(events::occurrences::opponent_attacking_attached_player(state, entry)?.is_some())
    }
    fn bound_soulbond_entry(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<ObjectRef>, EventError> {
        events::bound_soulbond_entry(state, entry)
    }
    fn commit_soulbond(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        partner: ObjectRef,
        controller: SeatId,
    ) -> Result<SoulbondPair, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let prepared = np_rules_layers::prepare_soulbond(&read, source, partner, controller)?;
        let st_prepared = np_rules_state::host::PreparedSoulbond {
            controller: prepared.controller,
            first: prepared.first,
            second: prepared.second,
        };
        state.commit_soulbond(self.0.state_host(), catalog, st_prepared).map_err(Into::into)
    }
    fn publish_soulbond(
        &self,
        state: &mut State,
        pair: SoulbondPair,
        cause: EventId,
    ) -> Result<(), EventError> {
        events::publish_soulbond(state, pair, cause).map(|_| ())
    }
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::bridge::Ly(&self.0).current_characteristics(state, catalog, object)
    }
    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: PMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::bridge::Ly(&self.0).select_battlefield(state, catalog, predicate, to_rt_match(context))
    }
    fn matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: PMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, to_rt_match(context))
    }
    fn matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: PMatchContext,
    ) -> bool {
        crate::bridge::Ly(&self.0).matches_with_state(state, catalog, card, facts, predicate, to_rt_match(context))
    }
    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: PMatchContext,
        stage: PReadStage,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_quantity(state, catalog, quantity, to_rt_match(context), to_rt_read_stage(stage)?)
    }
    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: PMatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).public_condition_holds(state, catalog, condition, to_rt_match(context), recipient)
    }
    fn copy_values_from_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CopyValues>, Error> {
        crate::bridge::Ly(&self.0).copy_values_from_object(state, catalog, object)
    }
    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        modifier: Modifier,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_until_end_of_turn(state, catalog, target, modifier).map(|()| true)
    }
    fn add_until_end_of_turn_set(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[ObjectRef],
        modifier: Modifier,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_until_end_of_turn_set(state, catalog, recipients, modifier).map(|()| true)
    }
    fn add_modifier_through_next_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        seat: SeatId,
        modifier: Modifier,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_modifier_through_next_turn(state, catalog, &[target], seat, modifier)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: PZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change_with_demands(state, catalog, rt_draft, BTreeMap::new())
    }
    fn prepare_controlled_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        recipient: AttachmentTarget,
    ) -> Result<Option<PPreparedControlledAttachment>, Error> {
        crate::bridge::Cb(&self.0).prepare_controlled_attachment(state, catalog, actor, source, recipient)
            .map(|opt| opt.map(to_p_controlled_attachment))
    }
    fn prepare_controlled_attachments(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        recipient: AttachmentTarget,
    ) -> Result<BTreeMap<ObjectRef, PPreparedControlledAttachment>, Error> {
        crate::bridge::Cb(&self.0).prepare_controlled_attachments(state, catalog, actor, recipient).map(|m| {
            m.into_iter()
                .map(|(k, v)| (k, to_p_controlled_attachment(v)))
                .collect()
        })
    }
    fn attach_to_object(
        &self,
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        state.attach_to_object(self.0.state_host(), source, target)
    }
    fn attach_to_object_with_effect(
        &self,
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
        effect: Option<AttachmentEffect>,
    ) -> Result<(), StateError> {
        state.attach_to_object_with_effect(self.0.state_host(), source, target, effect)
    }
    fn attach_to_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        target: SeatId,
    ) -> Result<(), StateError> {
        state.attach_to_player(self.0.state_host(), catalog, source, target)
    }
    fn turn_face_down_face_up(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        state
            .turn_face_down_face_up(self.0.state_host(), catalog, actor, occurrence, None)
            .map(|_| ())
    }
    fn protected_from(
        &self,
        target: &[ProtectionQuality],
        source: &CharacteristicFacts,
    ) -> Result<bool, Error> {
        combat::protection::protected_from(
            target,
            Some(combat::protection::ProtectionSource::from_facts(source)),
        )
    }
    fn prior_zone_target_in<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        slot: usize,
        zone: Zone,
    ) -> Result<&'a DepartureReceipt, Error> {
        np_rules_effects_core::bindings::prior_zone_target_in(self, state, entry, slot, zone)
    }
    fn decode_selection_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.0.scheduler_decode_selection_cards(selection, candidates, min, max)
    }
    fn validate_private_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.validate_private_selection(domain, selected)
    }
    fn library_known_to(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.library_known_to(actor, object)
    }
    fn earthbend_target_is_live_land(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::modifiers::earthbend_target_is_live_land(self, state, catalog, object,
        )
    }
    fn resolve_earthbend_counter_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        amount: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_permanents::modifiers::resolve_earthbend_counter_amount(self, state, catalog, entry, amount,
        )
    }
    fn place_earthbend_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        count: u32,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::modifiers::place_earthbend_counters(self, state, catalog, entry, object, count,
        )
    }
    fn add_land_creature_animation_persistent_default(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_land_creature_animation_persistent(state, catalog, object)
    }
    fn set_base_pt_persistent(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        power: i32,
        toughness: i32,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).set_base_pt_persistent(state, catalog, object, power, toughness)
    }
    fn set_base_pt_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        power: i32,
        toughness: i32,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).set_base_pt_until_end_of_turn(state, catalog, object, power, toughness)
    }
    fn add_creature_subtype_persistent(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        subtype: String,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_creature_subtype_persistent(state, catalog, object, subtype)
    }
    fn add_creature_subtype_set_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        set: CreatureSubtypeSet,
        delta: Option<[i32; 2]>,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_creature_subtype_set_until_end_of_turn(state, catalog, objects, set, delta)
    }
    fn add_zone_object_keywords(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        keywords: Vec<Keyword>,
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).add_zone_object_keywords(state, catalog, object, keywords)
    }
    fn add_declaration_restriction_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        restriction: DeclarationRestriction,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_declaration_restriction_until_end_of_turn(state, catalog, object, restriction)
            .map(|()| true)
    }
    fn set_source_characteristics_for_duration(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        power: Option<i32>,
        toughness: Option<i32>,
        card_types: Option<Vec<CardType>>,
        colors: Option<Vec<ManaColor>>,
        subtypes: Option<Vec<String>>,
        keywords: Vec<Keyword>,
        keep_types: bool,
        keep_colors: bool,
        keep_subtypes: bool,
        duration: PLayerDuration,
    ) -> Result<bool, Error> {
        let rt_duration = match duration {
            PLayerDuration::UntilEndOfTurn => Duration::UntilEndOfTurn,
            PLayerDuration::Persistent => Duration::UntilEndOfGame,
            PLayerDuration::ThroughNextTurn(seat) => Duration::UntilControllerNextTurn {
                controller: seat,
                turns_begun: state.player(seat)?.turns_begun,
            },
        };
        crate::bridge::Ly(&self.0).set_source_characteristics_for_duration(
            state,
            catalog,
            target,
            power,
            toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            keep_types,
            keep_colors,
            keep_subtypes,
            rt_duration,
        )
    }
    fn become_aura_enchant_creature_persistent(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).become_aura_enchant_creature_persistent(state, catalog, object)
    }
    fn apply_citizen_bonus_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        citizens: &[ObjectRef],
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).apply_citizen_bonus_until_end_of_turn(state, catalog, citizens)
    }
    fn soulbond_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        entered: Option<ObjectRef>,
    ) -> Result<Vec<ObjectRef>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        np_rules_layers::soulbond_candidates(&read, source, controller, entered)
    }
    fn unique_player_maximum(
        &self,
        state: &State,
        catalog: &Catalog,
        metric: &PlayerMaximumMetric,
    ) -> Result<Option<SeatId>, Error> {
        crate::bridge::Ly(&self.0).unique_player_maximum(state, catalog, metric)
    }
    fn printed_mana_value_for_face(
        &self,
        definition: &CardDefinition,
        face: FaceState,
        zone: Zone,
    ) -> u32 {
        np_rules_layers::printed_mana_value_for_face(definition, face, zone)
    }
    fn is_non_creature_subtype(&self, subtype: &str) -> bool {
        np_rules_layers::is_non_creature_subtype(subtype)
    }
    fn validate_layer_journal(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).validate_journal(state, catalog)
    }
    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        combat::beginning_combat_receipt(state)
    }
    fn defending_players(&self, state: &State) -> Vec<SeatId> {
        crate::bridge::Cb(&self.0).defending_players(state)
    }
    fn remove_from_combat(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<bool, PCombatError> {
        combat::remove_from_combat(state, object).map_err(|_| PCombatError("remove_from_combat failed"))
    }
    fn current_attackers(&self, state: &State) -> Vec<ObjectRef> {
        combat::current_attackers(state).collect()
    }
    fn attack_choice_values(&self, aims: &[AttackRecipient]) -> Vec<ChoiceValue> {
        combat::attack_choice_values(aims)
    }
    fn install_created_attack_grants(
        &self,
        state: &mut State,
        catalog: &Catalog,
        beginning: EventId,
        controller: SeatId,
        recipients: &[ObjectRef],
    ) -> Result<(), PCombatError> {
        crate::bridge::Cb(&self.0).install_created_attack_grants(state, catalog, beginning, controller, recipients)
            .map_err(|_| PCombatError("install_created_attack_grants failed"))
    }
    fn attacking_entry_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<Vec<AttackRecipient>, PCombatError> {
        crate::bridge::Cb(&self.0).attacking_entry_candidates(state, catalog, actor)
            .map_err(|_| PCombatError("attacking_entry_candidates failed"))
    }
    fn declaration_id(&self, state: &State) -> Option<EventId> {
        combat::declaration_id(state)
    }
    fn attack_recipient(&self, state: &State, attacker: ObjectRef) -> Option<AttackRecipient> {
        combat::attack_recipient(state, attacker)
    }
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: PTargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(state, catalog, to_rt_target_ctx(context), requirement, target)
    }
    fn legal_target_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        context: PTargetContext,
        requirement: &TargetRequirement,
    ) -> Result<Vec<Target>, Error> {
        self.0.actions_legal_target_candidates(state, catalog, to_rt_target_ctx(context), requirement)
    }
    fn bound_group<'a>(
        &self,
        declared: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: u16,
    ) -> Result<&'a [Target], Error> {
        self.0.actions_bound_group(declared, targets, TargetGroupId(group))
    }
    fn validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        x: Option<u32>,
    ) -> Result<usize, Error> {
        self.0.actions_validate_stack_declaration_with_x(catalog, entry, ability, x)
    }
    fn bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<PBoundAbilityBody<'a>>, Error> {
        Ok(self.0.actions_bound_mode_parts_for_entry(ability, entry)?
            .into_iter()
            .map(|p| PBoundAbilityBody {
                targets: p.targets,
                target_groups: p.target_groups,
                instructions: p.instructions,
                mode: p.mode,
            })
            .collect())
    }
    fn bind_copy_announced_target(
        &self,
        requirement: &TargetRequirement,
        x: u32,
    ) -> TargetRequirement {
        self.0.actions_bind_copy_announced_target(requirement, x)
    }
    fn rebind_copy_groups(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        authored: &[TargetGroup],
        declared: &mut [DeclaredTargetGroup],
        original: &[Target],
        copied: &[Target],
    ) -> Result<(), Error> {
        self.0.actions_rebind_copy_groups(state, catalog, actor, authored, declared, original, copied)
    }
    fn spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)> {
        self.0.actions_spell_mana_spent(entry)
    }
    fn sealed_counter_prohibition(&self, entry: &StackEntry) -> bool {
        self.0.actions_sealed_counter_prohibition(entry)
    }
    fn paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool {
        self.0.actions_paid_mana_counter_prohibition(state, entry)
    }
    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<PAttachmentLink>, Error> {
        attachments::current_object_attachment(state, source)
            .map(|opt| opt.map(to_p_attachment_link))
    }
    fn prepare_reconfigure_detach(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<PAttachmentLink>, Error> {
        attachments::prepare_reconfigure_detach(state, source)
            .map(|opt| opt.map(to_p_attachment_link))
    }
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
        self.0.scheduler_original_trigger_cause(state, entry)
    }
    fn change_stack_targets(
        &self,
        state: &mut State,
        catalog: &Catalog,
        resolver: &StackEntry,
        original: StackId,
        replacements: Vec<Target>,
    ) -> Result<bool, Error> {
        self.0.scheduler_change_stack_targets(state, catalog, resolver, original, replacements)
    }
    fn change_single_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        original: StackId,
        previous: Target,
        replacement: Target,
        any_stack_item: bool,
    ) -> Result<(), Error> {
        self.0.scheduler_change_single_target(state, catalog, entry, original, previous, replacement, any_stack_item)
    }
    fn counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error> {
        self.0.scheduler_counter_stack(catalog, state, resolving, target)
    }
    fn counter_context_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error> {
        self.0.scheduler_counter_context_stack(catalog, state, resolving, target)
    }
    fn is_first_combat_phase_of_turn(&self, state: &State, turn_num: u64, active: SeatId) -> bool {
        self.0.scheduler_is_first_combat_phase_of_turn(state, turn_num, active)
    }
    fn copy_stack_item_during_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        parent: &StackEntry,
        original: StackId,
        targets: Option<Vec<Target>>,
    ) -> Result<Option<StackId>, Error> {
        self.0.scheduler_copy_stack_item_during_resolution(
            catalog,
            state,
            parent,
            original,
            targets,
        )
    }
    fn schedule_extra_combat(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        kind: ExtraCombatScheduleKind,
    ) -> Result<(), Error> {
        self.0.scheduler_schedule_extra_combat(catalog, state, entry, path, kind)
    }
    fn delayed_cleanup_for_token(&self, cleanup: TokenCleanup) -> DelayedCleanupKind {
        match cleanup {
            TokenCleanup::SacrificeAtEndStep | TokenCleanup::SacrificeCreatedGroupAtEndStep => {
                DelayedCleanupKind::TokenSacrificeAtEndStep
            }
            TokenCleanup::ExileAtEndStep => DelayedCleanupKind::TokenExileAtEndStep,
            TokenCleanup::SacrificeAtEndOfCombat => DelayedCleanupKind::TokenSacrificeAtEndOfCombat,
            TokenCleanup::ExileAtEndOfCombat => DelayedCleanupKind::TokenExileAtEndOfCombat,
        }
    }
    fn copied_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32> {
        self.0.scheduler_announced_x(catalog, state, entry)
    }
    fn operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        np_rules_effects_core::path::operation_at(self, catalog, entry, path)
    }
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        self.0.eff_resolution_ability(catalog, entry)
    }
    fn target_bindings<'a>(
        &self,
        catalog: &'a Catalog,
        ability: Option<&'a AbilityDefinition>,
        entry: &'a StackEntry,
    ) -> Result<Vec<&'a TargetRequirement>, Error> {
        self.0.eff_target_bindings(catalog, ability, entry)
    }
    fn live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef> {
        np_rules_effects_core::bindings::live_battlefield_source(state, entry)
    }
    fn current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> {
        np_rules_effects_core::bindings::current_bound_target(state, entry, slot)
    }
    fn bound_target_group<'a>(
        &self,
        entry: &'a StackEntry,
        group: u16,
    ) -> Result<&'a [Target], Error> {
        np_rules_effects_core::bindings::bound_target_group(entry, group)
    }
    fn effective_target_groups<'a>(
        &self,
        state: &'a State,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        np_rules_effects_core::bindings::effective_target_groups(self, state, entry)
    }
    fn bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> {
        np_rules_effects_core::bindings::bound_entry_controller(state, entry)
    }
    fn legal_target_object(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_core::bindings::legal_target_object(self, state, catalog, entry, slot)
    }
    fn legal_bound_object(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_core::bindings::legal_target_object(self, state, catalog, entry, slot)
    }
    fn target_context(&self, entry: &StackEntry) -> PTargetContext {
        let ctx = np_rules_effects_core::bindings::target_context(entry);
        PTargetContext {
            controller: ctx.actor,
            source: ctx.source,
            source_stack: ctx.source_stack,
        }
    }
    fn paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error> {
        np_rules_effects_core::bindings::paid_announced_x(self, state, catalog, entry)
    }
    fn signed_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<i32, Error> {
        np_rules_effects_core::amounts::signed_value(self, state, catalog, entry, expr)
    }
    fn magnitude_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude(self, state, catalog, entry, expr)
    }
    fn start_draws(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        count: u32,
    ) -> Result<PEffectProgress, Error> {
        self.0.sib_draws_start(state, catalog, entry, actor, count).map(to_p_effect_progress)
    }
    fn schedule_token_cleanup(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        created: &[ObjectRef],
        cleanup: TokenCleanup,
        cause: Option<EventId>,
    ) -> Result<(), Error> {
        let cause_event = cause.ok_or_else(|| invalid_state("token cleanup missing cause event"))?;
        self.0.sib_delayed_schedule_token_cleanup(state, catalog, actor, created, cleanup, cause_event, None)
            .map(|_| ())
            .map_err(Into::into)
    }
    fn retarget_declined(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> {
        np_rules_effects_core::optional::retarget_declined(state, entry)
    }
    fn execute_child_instruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<PEffectProgress, Error> {
        self.0
            .eff_execute_child_instruction(state, catalog, entry, operation)
            .map(z_to_p_effect_progress)
    }
    fn create_token(
        &self,
        state: &mut State,
        token: CardId,
        controller: SeatId,
    ) -> Result<ObjectRef, StateError> {
        state.create_token(token, controller)
    }
    fn time_counter_cohort(&self, state: &State, actor: Option<SeatId>) -> Vec<ObjectRef> {
        state.time_counter_cohort(actor)
    }
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, upper)
    }
    fn change_control(
        &self,
        state: &mut State,
        permanent: ObjectRef,
        controller: SeatId,
    ) -> Result<(), StateError> {
        state.change_control(self.0.state_host(), permanent, controller)
    }
    fn event_time(&self, state: &State, event: EventId) -> Option<PEventTimeStamp> {
        events::event_time(state, event).map(|t| PEventTimeStamp {
            revision: t.revision,
            turn_sequence: t.turn_sequence,
            active_player: t.active_player,
            phase: t.phase,
            step: t.step,
            step_occurrence: t.step_occurrence,
        })
    }
    fn source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        np_rules_effects_core::bindings::source_facts(self, state, catalog, entry)
    }
    fn cast_during_own_main_phase(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> {
        np_rules_effects_core::path::cast_during_own_main_phase(self,
            state,
            entry,
        )
    }
    fn defending_creature_selection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_effects_core::bindings::defending_creature_selection(self, state, catalog, entry, predicate)
    }
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        crate::bridge::Ly(&self.0).mana_value_of(state, catalog, target)
    }
    fn grouped_player_hit(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
        self.0.eff_grouped_player_hit(state, entry)
    }
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: SeatId,
        bundle: [u32; 6],
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).produce_fixed_effect_mana(
            state,
            catalog,
            entry,
            recipient,
            bundle,
            np_card_program::artifacts::ManaRetention::EndOfStep,
            None,
        )
        .map(|_| ())
    }
    fn empty_mana_pool(&self, state: &mut State, seat: SeatId) -> Result<(), StateError> {
        state.empty_mana_pool(seat)
    }
    fn prohibit_actor_untap(
        &self,
        state: &mut State,
        object: ObjectRef,
        seat: SeatId,
    ) -> Result<(), StateError> {
        state.prohibit_actor_untap(object, seat)
    }
    fn prohibit_next_untap(
        &self,
        state: &mut State,
        object: ObjectRef,
        count: u32,
    ) -> Result<(), StateError> {
        let steps = u8::try_from(count)
            .map_err(|_| StateError::InvalidMutation("untap prohibition steps exceed u8"))?;
        state.prohibit_next_untap(object, steps)
    }
    fn lock_untap_while_source_tapped(
        &self,
        state: &mut State,
        object: ObjectRef,
        source: ObjectRef,
    ) -> Result<bool, StateError> {
        let h = state.start_source_continuity(source)?;
        let snapshot = np_rules_layers::SourceContinuitySnapshot {
            control_epoch: h.control_epoch,
            untap_epoch: h.untap_epoch,
            phase_epoch: h.phase_epoch,
        };
        state.lock_untap_while_source_tapped(object, source, snapshot)
    }
    fn has_any_counter(&self, state: &State, object: ObjectRef) -> bool {
        state.has_any_counter(object)
    }
    fn is_goaded(&self, state: &State, permanent: ObjectRef) -> bool {
        state.is_goaded(permanent)
    }
    fn active_goaders(&self, state: &State, permanent: ObjectRef) -> Vec<SeatId> {
        state.active_goaders(permanent).collect()
    }
    fn clear_goad_designations(
        &self,
        state: &mut State,
        permanent: ObjectRef,
    ) -> Result<(), StateError> {
        state.clear_goad_designations(permanent)
    }
    fn attached_goaders_count(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<usize, Error> {
        state.attached_goaders(self.0.state_host(), catalog, object).map(|v| v.len())
    }
    fn player_hit(
        &self,
        state: &State,
        entry: &StackEntry,
        self_combat: bool,
    ) -> Result<(ObjectRef, SeatId), Error> {
        self.0.eff_player_hit(state, entry, self_combat)
    }
    fn prepare_enchanted_fight(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        enchanted: Option<ObjectRef>,
        opponent: Option<ObjectRef>,
    ) -> Result<Vec<DamageProposal>, Error> {
        crate::bridge::Cb(&self.0).creature_damage_prepare_creature_damage(
            state,
            catalog,
            enchanted,
            opponent,
            combat::creature_damage::CreatureDamageMode::Fight,
        )
    }
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error> {
        self.0.eff_single_declared_target_group_len(entry)
    }
    fn counter_kind_count(
        &self,
        state: &State,
        object: ObjectRef,
        kind: CounterKind,
    ) -> Result<u32, StateError> {
        state.counter_kind_count(object, kind)
    }
    fn schedule_copy_token_cleanup(
        &self,
        state: &mut State,
        token: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: DelayedCleanupKind,
        source: Option<TurnGrantSource>,
    ) -> Result<u64, Error> {
        self.0.scheduler_schedule_copy_token_cleanup(state, token, controller, due_turn, kind, source)
    }
    fn install_transformed_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        state.install_transformed_entry(catalog, occurrence)
    }
    fn create_token_copy_extended(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
        controller: SeatId,
        count: u32,
        tapped: bool,
        attacking: bool,
        copy_exception: Option<&TokenCopyException>,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_effects_permanents::tokens::create_token_copy_extended(self, 
            state,
            catalog,
            entry,
            source,
            controller,
            count,
            tapped,
            attacking,
            None,
            np_card_program::artifacts::instruction::CopySpecOrigin::Target,
            copy_exception,
            &[],
            None,
        )
    }
    fn bestow_resolution_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<TargetRequirement>, Error> {
        self.0.eff_bestow_resolution_target(state, catalog, entry)
    }
    fn validate_resolution_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        self.0.eff_validate_resolution_targets(state, catalog, entry)
    }
    fn validate_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<usize, Error> {
        self.0.actions_validate_stack_declaration(catalog, entry, ability)
    }
    fn declared_target_groups<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        np_rules_effects_core::bindings::declared_target_groups(entry)
    }
    fn select_controlled_by_target_player_recipients(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target_slot: u8,
        predicate: &ObjectPredicate,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_effects_core::selection_targets::select_controlled_by_target_player_recipients(
            self,
            state,
            catalog,
            entry,
            target_slot,
            predicate,
        )
    }
    fn power_above_base(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<u32, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        read.power_above_base(object)
    }
    fn bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
        msg: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::batch::Binding::new(
            self,
            state,
            catalog,
            entry,
        )
        .bind_players(recipient, msg)
    }
    fn validate_distinct_targets_in(
        &self,
        group: &TargetGroup,
        declared: &[DeclaredTargetGroup],
        announced: &[Target],
    ) -> Result<(), Error> {
        np_rules_effects_core::batch::allocated::validate_distinct_targets_in(
            group, declared, announced,
        )
    }
    fn validate_split_shares(
        &self,
        group: TargetGroupId,
        count: u16,
        expected_total: u32,
        shares: &[DamageShare],
    ) -> Result<Vec<u32>, Error> {
        np_rules_effects_core::batch::allocated::validate_split_shares(
            group,
            count,
            expected_total,
            shares,
        )
    }
    fn instruction_target_bindings<'a>(
        &self,
        catalog: &'a Catalog,
        ability: Option<&'a AbilityDefinition>,
        entry: &'a StackEntry,
    ) -> Result<Vec<&'a TargetRequirement>, Error> {
        self.0.eff_instruction_target_bindings(catalog, ability, entry)
    }
    fn player_counter(
        &self,
        state: &State,
        seat: SeatId,
        counter: &PlayerCounterName,
    ) -> Result<u32, StateError> {
        state.player_counter(seat, counter)
    }
    fn player_poison(&self, state: &State, seat: SeatId) -> Result<u32, StateError> {
        state.player_poison(seat)
    }
    fn stack_spell_mana_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<u32>, Error> {
        let Some(source) = entry.object.source else {
            return Ok(None);
        };
        let Some(base) = crate::bridge::Ly(&self.0).current_characteristics(state, catalog, source)?
            .and_then(|facts| facts.mana_value)
        else {
            return Ok(None);
        };
        let units = entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|id| catalog.ability(id))
            .and_then(|ability| ability.costs.as_ref())
            .map_or(0, |spec| u32::from(spec.x_units));
        if units == 0 {
            return Ok(Some(base));
        }
        let Some(x) = entry
            .paid_cost
            .as_ref()
            .and_then(|p| p.declaration.announced_x)
            .or_else(|| self.0.scheduler_announced_x(catalog, state, entry))
        else {
            return Ok(None);
        };
        Ok(units.checked_mul(x).and_then(|value| base.checked_add(value)))
    }
    fn next_cast_is_uncounterable(&self, state: &State, entry: &StackEntry) -> bool {
        state.next_cast_is_uncounterable(entry)
    }
    fn static_uncounterable(
        &self,
        state: &State,
        catalog: &Catalog,
        target_entry: &StackEntry,
    ) -> Result<bool, Error> {
        self.0.eff_static_uncounterable(state, catalog, target_entry)
    }
    fn commit_destruction_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<DestructionProposal>,
    ) -> Result<(), Error> {
        np_rules_effects_core::batch::canonical::commit_destruction_batch(self,
            state,
            catalog,
            entry,
            proposals,
            Vec::new(),
        )
        .map(|_| ())
    }
    fn commit_stack_spell_zone(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target_entry: &StackEntry,
        draft: PZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_stack_spell_zone(state, catalog, target_entry, rt_draft)
    }
    fn execute_child_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<PEffectProgress, Error> {
        self.0.eff_execute_v4_path(state, catalog, entry, path).map(to_p_effect_progress)
    }
    fn add_modifier_through_next_turn_set(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipients: &[ObjectRef],
        seat: SeatId,
        modifier: Modifier,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).add_modifier_through_next_turn(state, catalog, recipients, seat, modifier)
    }
    fn snapshot_maximum_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        quantity: &QueryQuantity,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::snapshot_maximum_stat(self, state, catalog, entry, quantity).map(|s| s.magnitude)
    }
    fn quantity_stat_deltas(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QuantityModifier,
        context: PMatchContext,
    ) -> Result<Option<(i32, i32)>, Error> {
        crate::bridge::Ly(&self.0).quantity_stat_deltas(state, catalog, quantity, to_rt_match(context))
    }
    fn prepare_equipment_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        target: ObjectRef,
        _entry: &StackEntry,
        purpose: PAttachmentPurpose<'_>,
    ) -> Result<Option<PPreparedControlledAttachment>, Error> {
        let opt = crate::bridge::Cb(&self.0).prepare_equipment_attachment(
            state,
            catalog,
            source,
            target,
            to_rt_purpose(purpose),
        )?;
        Ok(opt.map(|p| PPreparedControlledAttachment {
            source: p.source,
            recipient: AttachmentTarget::Object(p.recipient),
            previous: p.previous.map(AttachmentTarget::Object),
            effect: p.effect,
        }))
    }
    fn detach_object(
        &self,
        state: &mut State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentTarget>, StateError> {
        state.detach(self.0.state_host(), source)
    }
    fn release_control_effects(
        &self,
        state: &mut State,
        departing: &[SeatId],
    ) -> Result<(), Error> {
        let mut journal = std::mem::take(&mut state.control_effects);
        let res = np_rules_effects_permanents::gain_control::eliminate_players_release(self, state, &mut journal, departing);
        state.control_effects = journal;
        res.map(|_| ())
    }
    fn is_attacking(&self, state: &State, object: ObjectRef) -> bool {
        state.combat.is_attacking(object)
    }
    fn start_source_continuity(
        &self,
        state: &mut State,
        source: ObjectRef,
    ) -> Result<SourceContinuityHistory, StateError> {
        state.start_source_continuity(source)
    }
    fn source_continuity_holds(
        &self,
        duration: Duration,
        history: SourceContinuityHistory,
        snapshot: SourceContinuitySnapshot,
    ) -> Result<bool, Error> {
        np_rules_layers::source_continuity_holds(duration, history, snapshot)
    }
    fn active_attached_control_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<Vec<(ObjectPredicate, Option<ObjectPredicate>)>, Error> {
        use np_card_program::artifacts::continuous::{ControlChange, RecipientBinding};
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let Some(active) = np_rules_layers::active_source_abilities(&read, source)? else {
            return Ok(Vec::new());
        };
        let mut out = Vec::new();
        for ability in active.programs {
            match &ability.kind {
                np_card_program::artifacts::AbilityKind::QualifiedContinuous { modifier } => {
                    if let (
                        RecipientBinding::AttachedObject { predicate },
                        Some(ControlChange::AttachedSourceController { recipient_predicate }),
                    ) = (&modifier.base.recipients, &modifier.control_change)
                    {
                        out.push((predicate.clone(), recipient_predicate.clone()));
                    }
                }
                np_card_program::artifacts::AbilityKind::QualifiedContinuousGroup { modifiers } => {
                    for modifier in modifiers {
                        if let (
                            RecipientBinding::AttachedObject { predicate },
                            Some(ControlChange::AttachedSourceController { recipient_predicate }),
                        ) = (&modifier.base.recipients, &modifier.control_change)
                        {
                            out.push((predicate.clone(), recipient_predicate.clone()));
                        }
                    }
                }
                _ => {}
            }
        }
        Ok(out)
    }
    fn resolve_token_creation_batch(
        &self,
        state: &State,
        catalog: &Catalog,
        root: EventId,
        entries: Vec<PTokenBatchEntry>,
    ) -> Result<Vec<PTokenBatchEntry>, Error> {
        let entries = to_rt_token_entries(entries);
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let mut rules = Vec::new();
        for permanent in state.battlefield() {
            let source_ref = permanent.reference();
            let Some(abilities) = np_rules_layers::active_source_abilities(&read, source_ref)? else {
                continue;
            };
            for ability in abilities.programs {
                if let np_card_program::artifacts::AbilityKind::TokenCreationReplacement { rule } =
                    &ability.kind
                {
                    rules.push(events::TokenReplacementRuleRef {
                        provider: source_ref,
                        provider_controller: permanent.controller,
                        ability: ability.id.clone(),
                        rule: rule.clone(),
                    });
                }
            }
        }
        if rules.is_empty() {
            return Ok(to_p_token_entries(entries));
        }
        rules.sort_by(|left, right| {
            (left.provider, &left.ability).cmp(&(right.provider, &right.ability))
        });
        let apnap = self.0.scheduler_apnap_order(state);
        let outcome = events::apply_token_creation_replacements(
            root,
            true,
            entries,
            &rules,
            &apnap,
            &std::collections::BTreeSet::new(),
            &std::collections::BTreeMap::new(),
        )?;
        match outcome {
            events::TokenBatchOutcome::NeedsCreatureChoice { .. } => Err(Error::new(
                np_rules_state_data::wire::ErrorCode::UnsupportedCapability,
                "optional token definition choice requires a PendingInstruction choice API",
            )),
            events::TokenBatchOutcome::Applied { entries, .. } => {
                if entries
                    .iter()
                    .any(|entry| matches!(entry.descriptor, events::TokenDescriptor::Replaced(_)))
                {
                    return Err(Error::new(
                        np_rules_state_data::wire::ErrorCode::UnsupportedCapability,
                        "token replacement descriptor materialization requires catalog/synthetic token storage",
                    ));
                }
                Ok(to_p_token_entries(entries))
            }
        }
    }
    fn token_controllers(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: Option<&RecipientRef>,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::batch::token_controllers(self, state, catalog, entry, recipient)
    }
    fn create_token_copy_of_permanent_with_exception(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        permanent: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
        exception: Option<TokenCopyException>,
    ) -> Result<ObjectRef, StateError> {
        state.create_token_copy_of_permanent_with_exception(
            catalog,
            owner,
            controller,
            permanent,
            tapped,
            additional_type,
            exception,
        )
    }
    fn create_copied_token(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        form: CopiedTokenForm,
    ) -> Result<ObjectRef, StateError> {
        state.create_copied_token(catalog, owner, controller, form)
    }
    fn copy_departed_squad_source(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        subject: ObjectRef,
        event: EventId,
    ) -> Result<ObjectRef, StateError> {
        state.copy_departed_squad_source(catalog, controller, subject, event)
    }
    fn create_synthetic_army_token(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        subtype: String,
    ) -> Result<ObjectRef, StateError> {
        state.create_synthetic_army_token(catalog, owner, controller, source, subtype)
    }
    fn mark_arrival_tapped(
        &self,
        state: &mut State,
        token: ObjectRef,
    ) -> Result<(), StateError> {
        state.mark_arrival_tapped(token)
    }
    fn commit_entering_attack(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        arrival: ObjectRef,
        arrival_event: EventId,
        combat: EventId,
        aim: AttackRecipient,
        require_tapped: bool,
    ) -> Result<(), Error> {
        let _ = require_tapped;
        crate::bridge::Cb(&self.0).commit_attacking_entry(
            state,
            catalog,
            combat::EnteringAttack {
                controller,
                arrival,
                arrival_event,
                combat,
                aim: combat::EntryAim::Chosen(aim),
            },
        )
        .map(|_| ())
        .map_err(Into::into)
    }
    fn schedule_token_group_cleanup(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        created: &[ObjectRef],
        cleanup: TokenCleanup,
        cause: EventId,
        spec: Option<TriggerSpec>,
    ) -> Result<(), Error> {
        self.0.sib_delayed_schedule_token_cleanup(state, catalog, actor, created, cleanup, cause, spec)
            .map(|_| ())
            .map_err(Into::into)
    }
    fn ongoing_attachment_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        token: ObjectRef,
    ) -> Result<bool, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let Some(facts) = crate::bridge::Ly(&self.0).current_characteristics(state, catalog, token)? else {
            return Ok(false);
        };
        crate::bridge::Cb(&self.0).ongoing_attachment_is_legal_in(&read, &facts)
    }
    fn magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude_with_source_counter_lki(self, state, catalog, entry, expr)
    }
    fn object_lki_copy_info(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<(CardId, bool, bool), StateError> {
        let card = state.object(source)?;
        Ok((
            card.definition.clone(),
            card.face_down,
            card.synthetic_token_form.is_some(),
        ))
    }
    fn continuous_effect_overrides_copiable(&self, state: &State, source: ObjectRef) -> bool {
        state
            .continuous_effects
            .iter()
            .any(|effect| effect.target == source && effect.copy_values.is_some())
    }
    fn all_player_counters(
        &self,
        state: &State,
        seat: SeatId,
    ) -> Result<Vec<(PlayerCounterName, u32)>, StateError> {
        state.all_player_counters(seat).map(|m| m.into_iter().collect())
    }
    fn player_counter_total(&self, state: &State, seat: SeatId) -> Result<u32, StateError> {
        let total = state.player_counter_total(seat)?;
        u32::try_from(total)
            .map_err(|_| StateError::InvalidMutation("player counter total exceeds u32"))
    }
    fn commit_player_counter_transitions(
        &self,
        state: &mut State,
        transitions: &[PlayerCounterTransition],
    ) -> Result<(), StateError> {
        state.commit_player_counter_transitions(transitions)
    }
    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: PMatchContext,
        stage: PReadStage,
    ) -> Result<Option<i64>, Error> {
        crate::bridge::Ly(&self.0).read_quantity_wide(state, catalog, quantity, to_rt_match(context), to_rt_read_stage(stage)?)
    }
    fn commit_effect_phase_out(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        objects: &[ObjectRef],
        return_at: PhaseReturn,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).commit_effect_phase_out(state, catalog, entry, objects, return_at).map(|_| ())
    }
    fn is_first_postcombat_main_of_turn(
        &self,
        state: &State,
        event_id: EventId,
        turn_num: u64,
        active: SeatId,
    ) -> bool {
        let mut current_turn = None;
        for row in &state.events.journal {
            if row.id == event_id {
                return current_turn == Some(turn_num)
                    && matches!(
                        row.kind,
                        EventKind::Scheduler(
                            np_rules_state_data::scheduler::SchedulerEvent::StepBegan {
                                active: a,
                                step: np_rules_state_data::scheduler::Step::PostcombatMain,
                            }
                        ) if a == active
                    );
            }
            match row.kind {
                EventKind::Scheduler(
                    np_rules_state_data::scheduler::SchedulerEvent::TurnBegan { number, .. },
                ) => current_turn = Some(number),
                EventKind::Scheduler(
                    np_rules_state_data::scheduler::SchedulerEvent::StepBegan {
                        active: a,
                        step: np_rules_state_data::scheduler::Step::PostcombatMain,
                    },
                ) if current_turn == Some(turn_num) && a == active => return false,
                _ => {}
            }
        }
        false
    }
    fn original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error> {
        self.0.scheduler_original_source_transform_cause(state, entry)
    }
    fn is_bound_aura_death(
        &self,
        state: &State,
        departure: &DepartureReceipt,
        host: ObjectRef,
        cause: EventId,
    ) -> bool {
        np_rules_effects_zones::death_returns::is_bound_aura_death(
            self,
            state,
            departure,
            host,
            cause,
        )
    }
    fn prepare_library_parcel(
        &self,
        state: &State,
        domain: &PrivateDomain,
        removals: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<PreparedLibraryParcel, StateError> {
        state.prepare_library_parcel(domain, removals, keep_top, put_bottom)
    }
    fn finish_library_parcel(
        &self,
        state: &mut State,
        parcel: PreparedLibraryParcel,
        actual_arrivals: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.finish_library_parcel(parcel, actual_arrivals)
    }
    fn zone_draft_single_battlefield_arrival_controller(
        &self,
        draft: &PZoneDraft,
        source: ObjectRef,
        owner: SeatId,
    ) -> Option<SeatId> {
        draft
            .downcast_ref::<events::ZoneDraft>()
            .and_then(|d| d.single_battlefield_arrival_controller(source, owner))
    }
    fn forget_random_bottom(&self, state: &mut State, cards: &[ObjectRef]) {
        state.forget_random_bottom(cards)
    }
    fn set_battle_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        battle: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError> {
        state.set_battle_protector(catalog, battle, protector)
    }
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: np_rules_state_data::state::ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_card_exile_links(
            state, source, lifetime, arrivals,
        )
    }
    fn publish_library_result(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        action: np_rules_state_data::events::LibraryActionKind,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).publish_library_result(
            state,
            catalog,
            events::CommittedLibraryAction {
                actor,
                library_owner: owner,
                kind: action,
                cause,
            },
        )
    }
    fn draw_and_publish(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error> {
        let draft = match crate::bridge::Ev(&self.0).prepare_draw_one(state, catalog, seat, None)? {
            events::DrawProgress::Prohibited => return Ok(false),
            events::DrawProgress::Empty => None,
            events::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) => {
                match crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, draft.proposals, draft.options)? {
                    events::ZoneProgress::Complete(z_draft) => Some(z_draft),
                    events::ZoneProgress::Awaiting(_) => {
                        return Err(invalid_state("draw requires a pending replacement choice"));
                    }
                }
            }
            events::DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Awaiting(_)) => {
                return Err(invalid_state("draw requires a pending replacement choice"));
            }
        };
        Ok(matches!(
            crate::bridge::Ev(&self.0).commit_draw_one(state, catalog, seat, events::DrawMode::DuringPlay, draft)?,
            events::DrawResult::Drawn { .. }
        ))
    }
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }
    fn commit_zone_change_proposals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Vec<ZoneArrival>, Error> {
        let draft = match crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, proposals, options)? {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => {
                return Err(invalid_state(
                    "zone change requires a pending replacement choice",
                ));
            }
        };
        crate::bridge::Ev(&self.0).commit_zone_change(state, catalog, draft).map_err(Error::from)
    }
    fn commit_resolved_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        legs: Vec<np_rules_effects_permanents::host::ResolvedCounterLeg>,
    ) -> Result<Vec<np_rules_effects_permanents::host::CounterReceipt>, Error> {
        use np_rules_effects_permanents::host::{
            CounterAmountUpdate as PCounterAmountUpdate,
            CounterDirection as PCounterDirection,
            CounterReceipt as PCounterReceipt,
        };
        let rt_legs: Vec<events::ResolvedCounterLeg> = legs
            .into_iter()
            .map(|l| events::ResolvedCounterLeg {
                object: l.object,
                counter: l.counter,
                direction: match l.direction {
                    PCounterDirection::Place => events::CounterDirection::Place,
                    PCounterDirection::Remove => events::CounterDirection::Remove,
                    PCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
                },
                amount: l.amount,
                cause: l.cause,
            })
            .collect();
        let draft = events::prepare_resolved_counters(state, rt_legs)
            .map_err(Error::from)?;
        let receipts = crate::bridge::Ev(&self.0).commit_counters_with_catalog(state, catalog, draft)
            .map_err(Error::from)?;
        Ok(receipts
            .into_iter()
            .map(|r| PCounterReceipt {
                event: r.event,
                update: PCounterAmountUpdate {
                    object: r.update.object,
                    counter: r.update.counter,
                    before: r.update.before,
                    after: r.update.after,
                },
            })
            .collect())
    }
}
