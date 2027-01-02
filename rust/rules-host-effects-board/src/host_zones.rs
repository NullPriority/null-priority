//! Zero-sized [`EffectsZonesHost`] implementation forwarding `np-rules-effects-zones`
//! callbacks faithfully to `crate::game::*` and sibling `crate::*`.

#[allow(unused_imports)]
use crate::ext::*;

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::{
    ControlTarget, ReanimateDelayedDeparture, TokenCleanup,
};
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::CombatImpulse;
use np_card_program::artifacts::protection::ProtectionQuality;
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, Keyword, ManaBundle, ManaColor,
    ManaRetention, ManaSpendRestriction, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement,
};
use np_card_program::layer_spec::Modifier;
use np_rules_effects_zones::compat::{
    EffectDecision as ZEffectDecision, EffectProgress as ZEffectProgress,
    InstructionOutcome as ZInstructionOutcome, MatchContext as ZMatchContext,
};
use np_rules_effects_zones::host::{
    AdmittedInstruction as ZAdmittedInstruction, AuraEntry as ZAuraEntry,
    AuraEntryFailure as ZAuraEntryFailure, AuraEntryProgress as ZAuraEntryProgress,
    AuraPlacement as ZAuraPlacement, CounterDirection as ZCounterDirection,
    DamageDraft as ZDamageDraft, DamageProgress as ZDamageProgress,
    DepartureDemand as ZDepartureDemand, DestructionDraft as ZDestructionDraft,
    DestructionProgress as ZDestructionProgress, DrawMode as ZDrawMode,
    DrawProgress as ZDrawProgress, DrawResult as ZDrawResult,
    EffectsZonesHost, FaceUpExileProof as ZFaceUpExileProof, LifeBatch as ZLifeBatch,
    LifeChangeResolution as ZLifeChangeResolution, LifeGainPlan as ZLifeGainPlan,
    ManaRecipient as ZManaRecipient, PreparedAuraAttachment as ZPreparedAuraAttachment,
    PreparedCounters as ZPreparedCounters, ProtectionSource as ZProtectionSource,
    ResolvedCounterLeg as ZResolvedCounterLeg, TargetContext as ZTargetContext,
    ZoneDraft as ZZoneDraft, ZoneProgress as ZZoneProgress,
};
use np_rules_state_data::artifacts::cost::CostDeclaration;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::damage::{
    DamageContinuation, DamageProposal, DamageSource, DamageTarget, ReplacementChoice,
    ReplacementSelection,
};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionContinuation, DestructionProposal,
};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    MadnessRedirect, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, Trigger};
use np_rules_layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ExileDesignation, ExileDesignationKind, ExileLink, ExileLinkLifetime, ObjectRef,
    PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};

use crate::callbacks::EffectsBoardCallbacks;
use crate::EffectsBoardAdapter;
use crate::bridge::{attachments, combat, events};
use crate::types::{EffectDecision, EffectProgress, InstructionOutcome, invalid_state, effect_error};



fn to_rt_match(ctx: ZMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

fn to_rt_target_ctx(ctx: ZTargetContext) -> crate::types::TargetContext {
    crate::types::TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_z_target_ctx(ctx: crate::types::TargetContext) -> ZTargetContext {
    ZTargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_rt_demands(
    demands: BTreeMap<ObjectRef, ZDepartureDemand>,
) -> BTreeMap<ObjectRef, events::DepartureDemand> {
    demands
        .into_iter()
        .map(|(obj, d)| {
            (
                obj,
                events::DepartureDemand {
                    effective: d.effective,
                    offering_cost: d.offering_cost,
                    damage: d.damage,
                    attachments: d.attachments,
                    attack_declaration: d.attack_declaration,
                    quantities: d.quantities,
                    counters: d.counters,
                    modified: d.modified,
                    attacking: d.attacking,
                },
            )
        })
        .collect()
}

fn to_z_zone_progress(p: events::ZoneProgress) -> ZZoneProgress {
    match p {
        events::ZoneProgress::Complete(draft) => ZZoneProgress::Complete(ZZoneDraft::new(draft)),
        events::ZoneProgress::Awaiting(c) => ZZoneProgress::Awaiting(c),
    }
}

fn from_z_zone_progress(p: ZZoneProgress) -> Result<events::ZoneProgress, Error> {
    match p {
        ZZoneProgress::Complete(draft) => Ok(events::ZoneProgress::Complete(
            draft
                .into_inner::<events::ZoneDraft>()
                .map_err(|_| invalid_state("invalid ZoneDraft handle"))?,
        )),
        ZZoneProgress::Awaiting(c) => Ok(events::ZoneProgress::Awaiting(c)),
    }
}

fn to_z_damage_progress(p: events::DamageProgress) -> ZDamageProgress {
    match p {
        events::DamageProgress::Complete(draft) => {
            ZDamageProgress::Complete(ZDamageDraft::new(draft))
        }
        events::DamageProgress::Awaiting(c) => ZDamageProgress::Awaiting(c),
    }
}

fn from_z_damage_progress(p: ZDamageProgress) -> Result<events::DamageProgress, Error> {
    match p {
        ZDamageProgress::Complete(draft) => Ok(events::DamageProgress::Complete(
            draft
                .into_inner::<events::DamageDraft>()
                .map_err(|_| invalid_state("invalid DamageDraft handle"))?,
        )),
        ZDamageProgress::Awaiting(c) => Ok(events::DamageProgress::Awaiting(c)),
    }
}

fn from_z_destruction_progress(
    p: ZDestructionProgress,
) -> Result<events::DestructionProgress, Error> {
    match p {
        ZDestructionProgress::Complete(draft) => Ok(events::DestructionProgress::Complete(
            draft
                .into_inner::<events::DestructionDraft>()
                .map_err(|_| invalid_state("invalid DestructionDraft handle"))?,
        )),
        ZDestructionProgress::Awaiting(c) => Ok(events::DestructionProgress::Awaiting(c)),
    }
}

fn to_z_aura_placement(p: attachments::AuraPlacement) -> ZAuraPlacement {
    match p {
        attachments::AuraPlacement::Spell => ZAuraPlacement::Spell,
        attachments::AuraPlacement::Effect => ZAuraPlacement::Effect,
    }
}

fn from_z_aura_placement(p: ZAuraPlacement) -> attachments::AuraPlacement {
    match p {
        ZAuraPlacement::Spell => attachments::AuraPlacement::Spell,
        ZAuraPlacement::Effect => attachments::AuraPlacement::Effect,
    }
}

fn to_z_prepared_aura(p: attachments::PreparedAuraAttachment) -> ZPreparedAuraAttachment {
    ZPreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: to_z_aura_placement(p.placement),
    }
}

fn from_z_prepared_aura(p: &ZPreparedAuraAttachment) -> attachments::PreparedAuraAttachment {
    attachments::PreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: from_z_aura_placement(p.placement),
    }
}

pub fn to_rt_effect_progress<C: EffectsBoardCallbacks>(p: ZEffectProgress, cb: &C) -> EffectProgress {
    match p {
        ZEffectProgress::Complete(outcome) => {
            EffectProgress::Complete(to_rt_outcome(outcome))
        }
        ZEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: to_rt_outcome(outcome),
                receipt,
            }
        }
        ZEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: cb.eff_continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

pub fn to_z_effect_progress(p: EffectProgress) -> ZEffectProgress {
    match p {
        EffectProgress::Complete(outcome) => {
            ZEffectProgress::Complete(to_z_outcome(outcome))
        }
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            ZEffectProgress::CompleteWithReceipt {
                outcome: to_z_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => ZEffectProgress::Pending(ZEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn to_rt_outcome(o: ZInstructionOutcome) -> InstructionOutcome {
    match o {
        ZInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        ZInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        ZInstructionOutcome::Applied => InstructionOutcome::Applied,
        ZInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        ZInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    }
}

fn to_z_outcome(o: InstructionOutcome) -> ZInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(s) => ZInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => ZInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => ZInstructionOutcome::Applied,
        InstructionOutcome::Skipped => ZInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => ZInstructionOutcome::Exhausted,
    }
}

fn to_rt_counter_legs(legs: Vec<ZResolvedCounterLeg>) -> Vec<events::ResolvedCounterLeg> {
    legs.into_iter()
        .map(|l| events::ResolvedCounterLeg {
            object: l.object,
            counter: l.counter,
            direction: match l.direction {
                ZCounterDirection::Place => events::CounterDirection::Place,
                ZCounterDirection::Remove => events::CounterDirection::Remove,
                ZCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
            },
            amount: l.amount,
            cause: l.cause,
        })
        .collect()
}

fn take_zone_draft(draft: ZZoneDraft) -> Result<events::ZoneDraft, EventError> {
    draft
        .into_inner::<events::ZoneDraft>()
        .map_err(|_| EventError::Invalid("invalid ZoneDraft handle"))
}

fn take_damage_draft(draft: ZDamageDraft) -> Result<events::DamageDraft, EventError> {
    draft
        .into_inner::<events::DamageDraft>()
        .map_err(|_| EventError::Invalid("invalid DamageDraft handle"))
}

fn take_prepared_counters(prepared: ZPreparedCounters) -> Result<events::PreparedCounters, EventError> {
    prepared
        .into_inner::<events::PreparedCounters>()
        .map_err(|_| EventError::Invalid("invalid PreparedCounters handle"))
}

impl<C: EffectsBoardCallbacks> EffectsZonesHost for EffectsBoardAdapter<C> {
    fn pending_instruction_actor(&self, pending: &PendingInstruction) -> SeatId {
        self.0.eff_pending_instruction_actor(pending)
    }
    fn pending_instruction_owned_path(&self, pending: &PendingInstruction) -> Option<InstructionPath> {
        self.0.eff_pending_instruction_owned_path(pending)
    }
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        self.0.eff_resolution_ability(catalog, entry)
    }
    fn current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<ZAdmittedInstruction<'a>>, Error> {
        Ok(self.0.eff_current_instruction(catalog, entry)?.map(|a| ZAdmittedInstruction {
            mode: entry.paid_cost.as_ref().and_then(|r| r.declaration.mode),
            path: a.path,
            operation: a.operation,
            body: a.body,
        }))
    }
    fn next_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a Operation>, Error> {
        self.0.eff_next_operation(catalog, entry)
    }
    fn path_operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        np_rules_effects_core::path::operation_at(self, catalog, entry, path)
    }
    fn path_enter_branch(
        &self,
        operation: &Operation,
        path: &InstructionPath,
        branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error> {
        np_rules_effects_core::path::enter_branch(operation, path, branch)
    }
    fn path_after_child_commit(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<InstructionPath>, Error> {
        np_rules_effects_core::path::after_child_commit(self, catalog, entry, path)
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        crate::bridge::Ly(&self.0).current_characteristics(state, catalog, object)
    }
    fn printed_mana_value(
        &self,
        catalog: &Catalog,
        definition_id: &str,
    ) -> Result<Option<u32>, Error> {
        let def = catalog
            .card(definition_id)
            .ok_or_else(|| invalid_state("card definition missing from catalog"))?;
        Ok(Some(np_rules_layers::printed_mana_value(def)))
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: ZMatchContext,
    ) -> bool {
        np_rules_layers::matches(facts, predicate, to_rt_match(context))
    }
    fn layers_matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: ZMatchContext,
    ) -> bool {
        crate::bridge::Ly(&self.0).matches_with_state(state, catalog, card, facts, predicate, to_rt_match(context))
    }
    fn layers_select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: ZMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::bridge::Ly(&self.0).select_battlefield(state, catalog, predicate, to_rt_match(context))
    }
    fn layers_add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).add_until_end_of_turn(state, catalog, target, modifier)
    }
    fn layers_add_zone_object_keywords(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        keywords: Vec<Keyword>,
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).add_zone_object_keywords(state, catalog, object, keywords)
    }

    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: ZTargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(state, catalog, to_rt_target_ctx(context), requirement, target)
    }
    fn bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        wanted: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        self.0.actions_bound_group(groups, targets, wanted)
    }
    fn sealed_counter_prohibition(&self, entry: &StackEntry) -> bool {
        self.0.actions_sealed_counter_prohibition(entry)
    }
    fn protected_from(
        &self,
        grants: &[ProtectionQuality],
        source: Option<ZProtectionSource>,
    ) -> Result<bool, Error> {
        let converted = source.map(|s| {
            combat::protection::ProtectionSource::new(
                s.card_types.contains(&CardType::Creature),
                s.colors,
            )
        });
        combat::protection::protected_from(grants, converted)
    }
    fn combat_attack_choice_values(&self, aims: &[AttackRecipient]) -> Vec<ChoiceValue> {
        combat::attack_choice_values(aims)
    }
    fn combat_attacking_entry_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error> {
        crate::bridge::Cb(&self.0).attacking_entry_candidates(state, catalog, actor).map_err(Into::into)
    }
    fn combat_beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        combat::beginning_combat_receipt(state)
    }
    fn prepare_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        source: ObjectRef,
        controller: SeatId,
        entry: ZAuraEntry,
    ) -> Result<ZAuraEntryProgress, Error> {
        let rt_entry = match entry {
            ZAuraEntry::SpellTarget(o) => attachments::AuraEntry::SpellTarget(o),
            ZAuraEntry::SpellTargetPlayer(s) => attachments::AuraEntry::SpellTargetPlayer(s),
            ZAuraEntry::EffectRecipient(o) => attachments::AuraEntry::EffectRecipient(o),
            ZAuraEntry::EffectPlayer(s) => attachments::AuraEntry::EffectPlayer(s),
            ZAuraEntry::Unspecified => attachments::AuraEntry::Unspecified,
        };
        Ok(match crate::bridge::Cb(&self.0).prepare_aura_entry(state, catalog, spec, source, controller, rt_entry)? {
            attachments::AuraEntryProgress::Attach(p) => ZAuraEntryProgress::Attach(to_z_prepared_aura(p)),
            attachments::AuraEntryProgress::Choose(c) => ZAuraEntryProgress::Choose(c),
            attachments::AuraEntryProgress::NoEntry(f) => ZAuraEntryProgress::NoEntry(match f {
                attachments::AuraEntryFailure::RemainInOrigin => ZAuraEntryFailure::RemainInOrigin,
                attachments::AuraEntryFailure::StackToOwnersGraveyard => ZAuraEntryFailure::StackToOwnersGraveyard,
            }),
        })
    }
    fn resume_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        choice: &AuraEntryChoice,
        selected: ObjectRef,
    ) -> Result<ZPreparedAuraAttachment, Error> {
        crate::bridge::Cb(&self.0).resume_aura_entry(state, catalog, spec, choice, selected)
            .map(to_z_prepared_aura)
    }
    fn aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot {
        np_rules_effects_core::target_reveal::aura_slot(choice)
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        self.0.scheduler_stack(state)
    }
    fn zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        self.0.scheduler_zone_choice_slot(choice)
    }
    fn decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        reply: &Selection,
    ) -> Result<ZoneSelection, Error> {
        self.0.scheduler_decode_zone_choice(choice, reply)
    }
    fn damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot {
        self.0.scheduler_damage_replacement_slot(choice)
    }
    fn decode_damage_replacement(
        &self,
        choice: &ReplacementChoice,
        selection: &Selection,
    ) -> Result<ReplacementSelection, Error> {
        self.0.scheduler_decode_damage_replacement(choice, selection)
    }
    fn original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
        self.0.scheduler_original_trigger_cause(state, entry)
    }
    fn original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<EventId, Error> {
        self.0.scheduler_original_source_transform_cause(state, entry)
    }

    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event> {
        events::event_at(state, event)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn journal<'a>(&self, state: &'a State) -> &'a [Event] {
        events::journal(state)
    }
    fn has_event_time(&self, state: &State) -> bool {
        events::has_event_time(state)
    }
    fn event_turn_sequence(&self, state: &State, event: EventId) -> Option<u64> {
        events::event_time(state, event).map(|t| t.turn_sequence)
    }
    fn is_controller_end_step(&self, state: &State, controller: SeatId, occurrence: EventId) -> bool {
        crate::bridge::Ev(&self.0).is_controller_end_step(state, controller, occurrence)
    }
    fn departure<'a>(&self, state: &'a State, reference: ObjectRef) -> Option<&'a DepartureReceipt> {
        events::departure(state, reference)
    }
    fn controller_had_battlefield_departure_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> bool {
        events::controller_had_battlefield_departure_this_turn(state, controller)
    }
    fn mana_added_by_ability_this_turn(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, EventError> {
        events::mana_added_by_ability_this_turn(state, actor, source, ability)
    }
    fn shares_public_name(&self, first: &str, second: &str) -> bool {
        events::shares_public_name(first, second)
    }
    fn madness_discard_redirect(
        &self,
        definition: &CardDefinition,
    ) -> Result<Option<MadnessRedirect>, EventError> {
        events::madness_discard_redirect(definition)
    }
    fn waiting_triggers_for_source(&self, state: &State, object: ObjectRef) -> Vec<Trigger> {
        events::waiting_triggers_for_source(state, object)
    }
    fn can_pay_life_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<bool, EventError> {
        crate::bridge::Ev(&self.0).can_pay_life_with_catalog(state, catalog, seat, amount)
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
    fn move_zone(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
    ) -> Result<ZoneArrival, EventError> {
        crate::bridge::Ev(&self.0).move_zone(state, catalog, proposal)
    }
    fn zone_draft_mark_source_sacrifice(
        &self,
        draft: &mut ZZoneDraft,
        source: ObjectRef,
        controller: SeatId,
    ) -> Result<(), EventError> {
        let inner = draft
            .downcast_mut::<events::ZoneDraft>()
            .ok_or(EventError::Invalid("invalid ZoneDraft handle"))?;
        inner.mark_source_sacrifice(source, controller)
    }
    fn prepare_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_change(state, catalog, proposals).map(to_z_zone_progress)
    }
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, proposals, options).map(to_z_zone_progress)
    }
    fn resume_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: ZoneContinuation,
        selection: ZoneSelection,
    ) -> Result<ZZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).resume_zone_change(state, catalog, continuation, selection).map(to_z_zone_progress)
    }
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).validate_zone_continuation(state, catalog, continuation)
    }
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_zone_change(state, catalog, take_zone_draft(draft)?)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZZoneDraft,
        demands: BTreeMap<ObjectRef, ZDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_zone_change_with_demands(state, catalog, take_zone_draft(draft)?, to_rt_demands(demands))
    }
    fn prepare_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<ZDamageProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_damage_with_catalog(state, catalog, proposals).map(to_z_damage_progress)
    }
    fn resume_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        suspended: DamageContinuation,
        selection: ReplacementSelection,
    ) -> Result<ZDamageProgress, EventError> {
        crate::bridge::Ev(&self.0).resume_damage_with_catalog(state, catalog, suspended, selection).map(to_z_damage_progress)
    }
    fn validate_damage_continuation_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        suspended: &DamageContinuation,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).validate_damage_continuation_with_catalog(state, catalog, suspended)
    }
    fn commit_damage_with_catalog_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZDamageDraft,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).commit_damage_with_catalog_cause(state, catalog, take_damage_draft(draft)?, cause)
    }
    fn prepare_draw_one(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
    ) -> Result<ZDrawProgress, EventError> {
        Ok(match crate::bridge::Ev(&self.0).prepare_draw_one(state, catalog, seat, cause)? {
            events::DrawProgress::Prohibited => ZDrawProgress::Prohibited,
            events::DrawProgress::Empty => ZDrawProgress::Empty,
            events::DrawProgress::Zone(z) => ZDrawProgress::Zone(match z {
                np_rules_events_domains::events::ZoneProgress::Complete(draft) => {
                    match crate::bridge::Ev(&self.0).prepare_zone_with_options(
                        state,
                        catalog,
                        draft.proposals,
                        draft.options,
                    )? {
                        events::ZoneProgress::Complete(mut real_draft) => {
                            if let Some((source, controller)) = draft.source_sacrifice {
                                real_draft.mark_source_sacrifice(source, controller)?;
                            }
                            ZZoneProgress::Complete(ZZoneDraft::new(real_draft))
                        }
                        events::ZoneProgress::Awaiting(c) => ZZoneProgress::Awaiting(c),
                    }
                }
                np_rules_events_domains::events::ZoneProgress::Awaiting(c) => {
                    ZZoneProgress::Awaiting(c)
                }
            }),
        })
    }
    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        cause: Option<EventId>,
        saved: &ZoneContinuation,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).validate_draw_continuation(state, catalog, seat, cause, saved)
    }
    fn commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: ZDrawMode,
        draft: Option<ZZoneDraft>,
    ) -> Result<ZDrawResult, EventError> {
        let rt_mode = match mode {
            ZDrawMode::Opening => events::DrawMode::Opening,
            ZDrawMode::DuringPlay => events::DrawMode::DuringPlay,
        };
        let rt_draft = draft.map(take_zone_draft).transpose()?;
        Ok(match crate::bridge::Ev(&self.0).commit_draw_one(state, catalog, seat, rt_mode, rt_draft)? {
            events::DrawResult::Prohibited => ZDrawResult::Prohibited,
            events::DrawResult::ExiledForTurn => ZDrawResult::ExiledForTurn,
            events::DrawResult::Empty => ZDrawResult::Empty,
            events::DrawResult::Drawn { card, event, arrival } => {
                ZDrawResult::Drawn { card, event, arrival }
            }
            events::DrawResult::Replaced { arrival } => ZDrawResult::Replaced { arrival },
        })
    }
    fn prepare_destruction_progress(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DestructionProposal>,
        companions: Vec<ZoneProposal>,
    ) -> Result<ZDestructionProgress, EventError> {
        Ok(match crate::bridge::Ev(&self.0).prepare_destruction_progress(state, catalog, proposals, companions)? {
            events::DestructionProgress::Complete(d) => {
                ZDestructionProgress::Complete(ZDestructionDraft::new(d))
            }
            events::DestructionProgress::Awaiting(c) => ZDestructionProgress::Awaiting(c),
        })
    }
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: ZLifeBatch,
    ) -> Result<(), EventError> {
        let gain = match batch.gain {
            ZLifeGainPlan::None => events::LifeGainPlan::None,
            ZLifeGainPlan::Fixed { seat, amount } => events::LifeGainPlan::Fixed { seat, amount },
            ZLifeGainPlan::FixedMany { seats, amount } => {
                events::LifeGainPlan::FixedMany { seats, amount }
            }
            ZLifeGainPlan::ActualLossSum { seat } => events::LifeGainPlan::ActualLossSum { seat },
        };
        crate::bridge::Ev(&self.0).apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: batch.losses,
                gain,
                source: batch.source,
                cause: batch.cause,
            },
        )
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
    fn lose_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        losses: &[(SeatId, u32)],
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError> {
        crate::bridge::Ev(&self.0).lose_life_batch(state, catalog, losses, source, cause)
    }
    fn pay_life_with_event(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).pay_life_with_event(state, catalog, seat, amount, source, cause)
    }
    fn resolve_life_loss(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        is_radiation: bool,
    ) -> Result<ZLifeChangeResolution, EventError> {
        let r = crate::bridge::Ev(&self.0).resolve_life_loss(state, catalog, seat, amount, is_radiation)?;
        Ok(ZLifeChangeResolution { gain: r.gain, loss: r.loss })
    }
    fn prepare_resolved_counters(
        &self,
        state: &State,
        legs: Vec<ZResolvedCounterLeg>,
    ) -> Result<ZPreparedCounters, EventError> {
        events::prepare_resolved_counters(state, to_rt_counter_legs(legs)).map(ZPreparedCounters::new)
    }
    fn commit_counters(
        &self,
        state: &mut State,
        prepared: ZPreparedCounters,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(crate::bridge::Ev(&self.0).commit_counters(state, take_prepared_counters(prepared)?)?
            .into_iter()
            .map(|r| r.event)
            .collect())
    }
    fn commit_counters_recording_types(
        &self,
        state: &mut State,
        catalog: Option<&Catalog>,
        prepared: ZPreparedCounters,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(crate::bridge::Ev(&self.0).commit_counters_recording_types(state, catalog, take_prepared_counters(prepared)?)?
            .into_iter()
            .map(|r| r.event)
            .collect())
    }
    fn commit_effect_sacrifices(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZZoneDraft,
        demands: BTreeMap<ObjectRef, ZDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        crate::bridge::Ev(&self.0).commit_effect_sacrifices(state, catalog, take_zone_draft(draft)?, to_rt_demands(demands))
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
    fn produce_chosen_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        bundle: ManaBundle,
        amount: u32,
        combination: bool,
        colors: [bool; 5],
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).produce_chosen_effect_mana(state, catalog, entry, bundle, amount, combination, colors)
    }
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: SeatId,
        bundle: ManaBundle,
        retain_until: ManaRetention,
        restriction: Option<ManaSpendRestriction>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).produce_fixed_effect_mana(state, catalog, entry, recipient, bundle, retain_until, restriction)
    }
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).shuffle_library_for_effect(state, owner, cause)
    }
    fn publish_airbend_arrival(
        &self,
        state: &mut State,
        arrival: &ZoneArrival,
    ) -> Result<(), EventError> {
        crate::bridge::Ev(&self.0).publish_airbend_arrival(state, arrival)
    }
    fn publish_attacking_opponent_top(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<ZFaceUpExileProof, EventError> {
        crate::bridge::Ev(&self.0).publish_attacking_opponent_top(state, actor, owner, arrivals, cause)
            .map(ZFaceUpExileProof::new)
    }
    fn publish_combat_impulse_exile(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: EventId,
        mode: CombatImpulse,
    ) -> Result<ZFaceUpExileProof, EventError> {
        events::publish_combat_impulse_exile(state, actor, owner, arrivals, cause, mode)
            .map(ZFaceUpExileProof::new)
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
    fn publish_end_step_opponent_top(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrival: &ZoneArrival,
        end_step: EventId,
    ) -> Result<ZFaceUpExileProof, EventError> {
        crate::bridge::Ev(&self.0).publish_end_step_opponent_top(state, actor, owner, arrival, end_step)
            .map(ZFaceUpExileProof::new)
    }
    fn publish_exploited(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        sacrificed: ObjectRef,
        controller: SeatId,
        zone_event: EventId,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).publish_exploited(state, catalog, source, sacrificed, controller, zone_event)
    }
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: PermittedPlayPrice,
        duration: PlayPermissionDuration,
    ) -> Result<ZFaceUpExileProof, EventError> {
        events::publish_face_up_exile_with_duration(state, actor, arrivals, cause, price, duration)
            .map(ZFaceUpExileProof::new)
    }
    fn publish_opponent_top_for_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<ZFaceUpExileProof, EventError> {
        events::publish_opponent_top_for_turn(state, actor, owner, arrivals, cause)
            .map(ZFaceUpExileProof::new)
    }
    fn publish_opponent_top_prefix_until_next_own_turn(
        &self,
        state: &mut State,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<ZFaceUpExileProof, EventError> {
        events::publish_opponent_top_prefix_until_next_own_turn(state, actor, owner, arrivals, cause)
            .map(ZFaceUpExileProof::new)
    }

    fn bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::bindings::bound_player_set(self, state, entry, recipient)
    }
    fn bindings_bound_target_group<'a>(
        &self,
        entry: &'a StackEntry,
        group: u16,
    ) -> Result<&'a [Target], Error> {
        np_rules_effects_core::bindings::bound_target_group(entry, group)
    }
    fn bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> {
        np_rules_effects_core::bindings::current_bound_target(state, entry, slot)
    }
    fn bindings_declared_target_groups<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        np_rules_effects_core::bindings::declared_target_groups(entry)
    }
    fn bindings_effective_target_groups<'a>(
        &self,
        state: &'a State,
        entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        np_rules_effects_core::bindings::effective_target_groups(self, state, entry)
    }
    fn bindings_legal_target_object(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_core::bindings::legal_target_object(self, state, catalog, entry, slot)
    }
    fn bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef> {
        np_rules_effects_core::bindings::live_battlefield_source(state, entry)
    }
    fn bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error> {
        np_rules_effects_core::bindings::paid_announced_x(self, state, catalog, entry)
    }
    fn bindings_paid_spell_declaration<'catalog, 'frame>(
        &self,
        catalog: &'catalog Catalog,
        entry: &'frame StackEntry,
    ) -> Result<(&'catalog CostSpec, &'frame CostDeclaration), Error> {
        np_rules_effects_core::bindings::paid_spell_declaration(self, catalog, entry)
    }
    fn layers_mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        crate::bridge::Ly(&self.0).mana_value_of(state, catalog, object)
    }
    fn bindings_prior_zone_target_in<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        slot: usize,
        origin: Zone,
    ) -> Result<&'a DepartureReceipt, Error> {
        np_rules_effects_core::bindings::prior_zone_target_in(self, state, entry, slot, origin)
    }
    fn bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        np_rules_effects_core::bindings::source_facts(self, state, catalog, entry)
    }
    fn bindings_target_context(&self, entry: &StackEntry) -> ZTargetContext {
        let ctx = np_rules_effects_core::bindings::target_context(entry);
        ZTargetContext {
            actor: ctx.actor,
            source: ctx.source,
            source_stack: ctx.source_stack,
        }
    }
    fn amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        np_rules_effects_core::amounts::magnitude(self, state, catalog, entry, expr)
    }
    fn batch_bound_player(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error> {
        np_rules_effects_core::batch::bound_player(self, state, catalog, entry, recipient)
    }
    fn batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<DamageSource, Error> {
        np_rules_effects_core::batch::damage_source_or(self, state, catalog, entry, || {
            invalid_state("missing damage source")
        })
    }
    fn batch_validate_damageable_target(
        &self,
        state: &State,
        catalog: &Catalog,
        target: DamageTarget,
    ) -> Result<(), Error> {
        np_rules_effects_core::batch::validate_damageable_target(self, state, catalog, target)
    }
    fn ordinary_zone_options(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        proposals: &[ZoneProposal],
    ) -> Result<ZoneOptions, Error> {
        self.0.eff_ordinary_zone_options(state, catalog, entry, operation, proposals)
    }
    fn start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
        path: &InstructionPath,
    ) -> Result<ZEffectProgress, Error> {
        self.0.eff_start_zone_change(state, catalog, entry, operation, target, path)
            .map(to_z_effect_progress)
    }
    fn finish_zone_change_with_attachment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
        progress: ZZoneProgress,
        attachment: Option<&ZPreparedAuraAttachment>,
    ) -> Result<ZEffectProgress, Error> {
        let rt_att = attachment.map(from_z_prepared_aura);
        self.0.eff_finish_zone_change_with_attachment(
            state,
            catalog,
            entry,
            path,
            from_z_zone_progress(progress)?,
            rt_att,
        )
        .map(to_z_effect_progress)
    }
    fn finish_sweep_destruction(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        progress: ZDestructionProgress,
    ) -> Result<ZEffectProgress, Error> {
        self.0.eff_finish_sweep_destruction(
            state,
            catalog,
            entry,
            path,
            from_z_destruction_progress(progress)?,
        )
        .map(to_z_effect_progress)
    }
    fn finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: ZDamageProgress,
    ) -> Result<ZEffectProgress, Error> {
        self.0.eff_finish_damage(state, catalog, entry, from_z_damage_progress(progress)?)
            .map(to_z_effect_progress)
    }
    fn commit_counter_legs(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        legs: Vec<ZResolvedCounterLeg>,
    ) -> Result<bool, Error> {
        self.0.eff_commit_counter_legs(state, catalog, entry, to_rt_counter_legs(legs))
    }
    fn create_token_for(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &CardId,
        count: u32,
        recipient: Option<&RecipientRef>,
        tapped: bool,
        attacking: bool,
        cleanup: Option<TokenCleanup>,
    ) -> Result<ZEffectProgress, Error> {
        self.0.eff_create_token_for(state, catalog, entry, token, count, recipient, tapped, attacking, cleanup)
            .map(to_z_effect_progress)
    }
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<ZEffectProgress, Error> {
        self.0.sib_draws_start(state, catalog, entry, seat, amount).map(to_z_effect_progress)
    }
    fn modifiers_modify_target(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        modifier: &Modifier,
        condition: Option<&ObjectPredicate>,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::modifiers::modify_target(self, state, catalog, entry, target, modifier, condition)
    }
    fn gain_control_chosen_control_subject(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ControlTarget,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_permanents::gain_control::chosen_control_subject(self, state, catalog, entry, target)
    }
    fn gain_control_transfer_to_chosen_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ControlTarget,
        recipient: SeatId,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::gain_control::transfer_to_chosen_player(self, state, catalog, entry, target, recipient)
    }
    fn movement_proposals(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        target: Option<Target>,
    ) -> Result<Vec<ZoneProposal>, Error> {
        self.0.eff_movement_proposals(state, catalog, entry, operation, target)
    }
    fn seal_tomb_reply(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        self.0.scheduler_seal_tomb_reply(receipt, state, entry, path, selected)
    }
    fn seal_effect_objects(
        &self,
        receipt: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error> {
        self.0.scheduler_seal_effect_objects(receipt, state, entry, path, selected)
    }
    fn validate_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        self.0.scheduler_validate_effect_objects(receipt, state, entry, path, selected)
    }
    fn attached_permanent_resolve_attached_permanent(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        required_types: &[CardType],
        required_color: Option<ManaColor>,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_permanents::attached_permanent::resolve_attached_permanent(self, 
            state,
            catalog,
            source,
            required_types,
            required_color,
        )
    }
    fn counter_followup_authorize_stack_counter_target(
        &self,
        state: &State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<(), Error> {
        np_rules_effects_permanents::counter_followup::authorize_stack_counter_target(state, resolving, target)
    }
    fn counter_followup_counter_context_target_with_destination(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
        destination: np_rules_effects_zones::host::CounterDestination,
    ) -> Result<bool, Error> {
        let rt_dest = match destination {
            np_rules_effects_zones::host::CounterDestination::Graveyard => {
                np_rules_effects_permanents::counter_followup::CounterDestination::Graveyard
            }
            np_rules_effects_zones::host::CounterDestination::Exile => {
                np_rules_effects_permanents::counter_followup::CounterDestination::Exile
            }
            np_rules_effects_zones::host::CounterDestination::OwnerHand => {
                np_rules_effects_permanents::counter_followup::CounterDestination::OwnerHand
            }
            np_rules_effects_zones::host::CounterDestination::OwnerLibraryTop => {
                np_rules_effects_permanents::counter_followup::CounterDestination::OwnerLibraryTop
            }
            np_rules_effects_zones::host::CounterDestination::OwnerLibraryBottom => {
                np_rules_effects_permanents::counter_followup::CounterDestination::OwnerLibraryBottom
            }
        };
        np_rules_effects_permanents::counter_followup::counter_context_target_with_destination(
            self, catalog, state, resolving, target, rt_dest,
        )
        .map(|o| matches!(o, np_rules_effects_permanents::counter_followup::CounterOutcome::Countered { .. }))
    }
    fn counter_followup_static_uncounterable(
        &self,
        state: &State,
        catalog: &Catalog,
        target_entry: &StackEntry,
    ) -> Result<bool, Error> {
        np_rules_effects_permanents::counter_followup::static_uncounterable(self, state, catalog, target_entry)
    }
    fn delayed_schedule_register_reanimation_departure(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        arrival: &ZoneArrival,
        departure: &ReanimateDelayedDeparture,
    ) -> Result<(), Error> {
        self.0.sib_delayed_schedule_register_reanimation_departure(state, catalog, entry, path, arrival, departure)
    }
    fn discover_mana_value(&self, card: &CardDefinition) -> u32 {
        np_rules_layers::printed_mana_value(card)
    }
    fn discover_shuffle_then_discover(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        object: ObjectRef,
        owner: SeatId,
        limit: u32,
    ) -> Result<ZEffectProgress, Error> {
        self.0.sib_discover_shuffle_then_discover(state, catalog, entry, path, object, owner, limit)
            .map(to_z_effect_progress)
    }
    fn lone_blocker_slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
        let bound_target = np_rules_effects_core::bindings::current_bound_target(state, entry, 0)?;
        self.0.sib_lone_blocker_slot(state, catalog, entry, bound_target)
    }
    fn lone_blocker_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        except: Option<ObjectRef>,
    ) -> Result<ZEffectProgress, Error> {
        let bound_target = np_rules_effects_core::bindings::current_bound_target(state, entry, 0)?;
        self.0.sib_lone_blocker_commit(state, catalog, entry, bound_target, except).map(to_z_effect_progress)
    }
    fn prevention_redirect_controlled_damage_to(
        &self,
        state: &mut State,
        entry: &StackEntry,
        permanent: ObjectRef,
    ) -> Result<bool, Error> {
        np_rules_effects_core::prevention::redirect_controlled_damage_to(self, state, entry, permanent)
    }
    fn admission_is_named_hand_cast_win(
        &self,
        ability: &AbilityDefinition,
        op: &Operation,
    ) -> bool {
        np_card_program::admission::is_named_hand_cast_win(ability, op)
    }
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<ZEffectProgress, Error> {
        self.0.eff_execute_v4_path(state, catalog, entry, path.clone()).map(to_z_effect_progress)
    }
    fn bind_card_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), EventError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_card_exile_links(
            state, source, lifetime, arrivals,
        )
        .map_err(|_| EventError::Invalid("failed to bind card exile links"))
    }
    fn shuffle_library(&self, state: &mut State, owner: SeatId) -> Result<(), StateError> {
        state.shuffle_library(owner)
    }
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        bound: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, bound)
    }
    fn recognized_incarnation(&self, state: &State, reference: ObjectRef) -> bool {
        state.recognized_incarnation(reference)
    }
    fn has_terminal_source_move(&self, tail: &[Operation]) -> bool {
        self.0.eff_has_terminal_source_move(tail)
    }
    fn exile_proof_arrivals<'a>(&self, proof: &'a ZFaceUpExileProof) -> &'a [ObjectRef] {
        proof
            .downcast_ref::<events::FaceUpExileProof>()
            .map_or(&[], |p| p.arrivals())
    }
    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &ZFaceUpExileProof,
    ) -> Result<(), EventError> {
        let inner = proof
            .downcast_ref::<events::FaceUpExileProof>()
            .ok_or(EventError::Invalid("invalid FaceUpExileProof handle"))?;
        let state_proof = np_rules_state::host::FaceUpExileProof::new(
            inner.event(),
            inner.actor(),
            inner.price(),
            inner.issued_own_turn(),
            inner.duration(),
            inner.issued_turn(),
            inner.arrivals().to_vec(),
        );
        state
            .bank_play_permissions(self.0.state_host(), &state_proof)
            .map(|_| ())
            .map_err(|_| EventError::Invalid("failed to bank play permissions"))
    }
    fn mark_exile_designation(
        &self,
        state: &mut State,
        owner: SeatId,
        object: ObjectRef,
        designation: ExileDesignationKind,
    ) -> Result<(), StateError> {
        state.mark_exile_designation(owner, object, designation).map(|_| ())
    }
    fn clear_exile_designation(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Option<ExileDesignation> {
        state.clear_exile_designation(object)
    }
    fn has_live_madness(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool {
        state.has_live_madness(actor, object)
    }
    fn bind_exile_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksPureExt>::bind_exile_links(
            state, source, lifetime, arrivals,
        )
    }
    fn linked_exile_return_targets(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<(ObjectRef, SeatId)> {
        state.linked_exile_return_targets(source, lifetime)
    }
    fn validate_distinct_opponent_battlefield_targets(
        &self,
        state: &State,
        actor: SeatId,
        targets: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.validate_distinct_opponent_battlefield_targets(actor, targets)
    }
    fn mana_op_execute_for_recipient(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        color: ManaColor,
        amount: &AmountExpr,
        retain_until: ManaRetention,
        spend_restriction: Option<ManaSpendRestriction>,
        recipient: ZManaRecipient,
    ) -> Result<Option<EventId>, Error> {
        let rt_recipient = match recipient {
            ZManaRecipient::Controller => np_rules_effects_core::mana_op::ManaRecipient::Controller,
            ZManaRecipient::ContextPlayer => np_rules_effects_core::mana_op::ManaRecipient::ContextPlayer,
        };
        if catalog.schema_version() < 6 {
            return Err(Error::unsupported(
                "mana.effect.add_mana",
                entry
                    .object
                    .program
                    .ability
                    .as_deref()
                    .unwrap_or(&entry.object.program.card),
                "Operation::AddMana requires schema version 6",
            ));
        }
        let host = self;
        let seat = np_rules_effects_core::mana_op::resolve_recipient(state, entry, rt_recipient)?;
        if !state
            .player(seat)
            .map_err(|e| effect_error(entry, e))?
            .in_game
        {
            return Ok(None);
        }
        let units = np_rules_effects_core::mana_op::resolve_amount(self, state, catalog, entry, amount)?;
        if units == 0 {
            return Ok(None);
        }
        let bundle = np_rules_effects_core::mana_op::mana_bundle(color, units);
        let event = np_rules_effects_core::host::EffectsCoreHost::produce_fixed_effect_mana(
            host,
            state,
            catalog,
            entry,
            seat,
            bundle,
            retain_until,
            spend_restriction,
        )
        .map_err(|e| effect_error(entry, e))?;
        Ok(Some(event))
    }
    fn departed_return_on_departure_sources(&self, state: &State) -> Vec<ObjectRef> {
        state.departed_return_on_departure_sources()
    }
    fn return_linked_exiled_links(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        state.return_linked_exiled_links(source, lifetime)
    }
    fn prepared_counters_bind_entry_actors(
        &self,
        prepared: &mut ZPreparedCounters,
        state: &State,
    ) -> Result<(), EventError> {
        let inner = prepared
            .downcast_mut::<events::PreparedCounters>()
            .ok_or(EventError::Invalid("invalid PreparedCounters handle"))?;
        inner.bind_entry_actors(state)
    }
    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef> {
        state.top_of_library(seat)
    }
    fn scry_candidates(
        &self,
        state: &State,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        state.scry_candidates(owner, count)
    }
    fn linked_exile_return_targets_checked(
        &self,
        state: &State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ObjectRef, SeatId)>, StateError> {
        state.linked_exile_return_targets_checked(source, lifetime)
    }
    fn drain_exile_links_for_source(
        &self,
        state: &mut State,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<ExileLink> {
        state.drain_exile_links_for_source(source, lifetime)
    }
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error> {
        self.0.eff_single_declared_target_group_len(entry)
    }
}
