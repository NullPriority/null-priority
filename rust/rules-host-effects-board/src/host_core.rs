//! Zero-sized [`EffectsCoreHost`] implementation forwarding `np-rules-effects-core`
//! callbacks faithfully to `crate::game::*` and sibling `crate::*`.

#[allow(unused_imports)]
use crate::ext::*;

use std::any::Any;
use std::collections::BTreeMap;
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup};
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::{
    DeathExileScope, EventObjectRef, Operation,
};
use np_card_program::artifacts::instruction_path::{InstructionPath, ReturnToHandCheck};
use np_card_program::artifacts::quantity::{
    AmountExpr, EffectiveStat, PlayerMaximumMetric, PublicCondition, QueryQuantity,
};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, ManaRetention, ManaSpendRestriction,
    ObjectPredicate, TargetRequirement, TriggerEvent,
};
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_rules_effects_core::{
    EffectDecision as CEffectDecision, EffectProgress as CEffectProgress,
    InstructionOutcome as CInstructionOutcome,
};
use np_rules_effects_core::host::{
    AuraEntry as CAuraEntry, AuraEntryFailure as CAuraEntryFailure,
    AuraEntryProgress as CAuraEntryProgress, AuraPlacement as CAuraPlacement,
    BoundAbilityBody as CBoundAbilityBody, CounterAmountUpdate as CCounterAmountUpdate,
    CounterDirection as CCounterDirection, CounterReceipt as CCounterReceipt,
    CreatureDamageMode as CCreatureDamageMode, DamageDraft as CDamageDraft,
    DamageProgress as CDamageProgress, DepartureDemand as CDepartureDemand,
    DestructionDraft as CDestructionDraft, DestructionOutcome as CDestructionOutcome,
    EffectsCoreHost, EventChanges as CEventChanges, EventTimeInfo as CEventTimeInfo,
    ExtendedReduction as CExtendedReduction, LifeBatch as CLifeBatch,
    LifeGainPlan as CLifeGainPlan, MatchContext as CMatchContext, Modifier,
    PaidCounterRemoval as CPaidCounterRemoval, PaymentQuote as CPaymentQuote,
    PermanentStatusChange as CPermanentStatusChange,
    PreparedAuraAttachment as CPreparedAuraAttachment, PreparedCounters as CPreparedCounters,
    QuoteDomainUpdate as CQuoteDomainUpdate, QuotedSlotDomain as CQuotedSlotDomain,
    ReadStage as CReadStage, ResolutionPaymentAnswer as CResolutionPaymentAnswer,
    ResolvedCounterLeg as CResolvedCounterLeg, RevealedCreature as CRevealedCreature,
    ScheduledCleanup as CScheduledCleanup, TargetContext as CTargetContext,
    ZoneDraft as CZoneDraft, ZoneProgress as CZoneProgress,
};
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PaidObjectCost};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger};
use np_rules_state_data::events::damage::{
    DamageProposal, DamageSource, DamageTarget, ModifierId, NewDamageModifier,
};
use np_rules_state_data::events::departures::{DepartureCause, DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::destruction_regeneration::{DeathExileMark, DestructionProposal};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, LibraryRevealReceipt, TriggerContext, TriggerSpec,
};
use np_rules_layers::CharacteristicFacts;
use np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, CommanderDesignationId, ManaPool, ObjectRef, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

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

fn to_rt_match(ctx: CMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

fn to_rt_target_ctx(ctx: CTargetContext) -> crate::types::TargetContext {
    crate::types::TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_rt_read_stage(stage: CReadStage) -> np_rules_layers::ReadStage {
    match stage {
        CReadStage::StablePublic => np_rules_layers::ReadStage::StablePublic,
        CReadStage::Complete => np_rules_layers::ReadStage::Complete,
    }
}

fn to_rt_reduction(reduction: CExtendedReduction) -> np_rules_layers::ExtendedReduction {
    match reduction {
        CExtendedReduction::Count => np_rules_layers::ExtendedReduction::Count,
        CExtendedReduction::MaximumNameCount => np_rules_layers::ExtendedReduction::MaximumNameCount,
        CExtendedReduction::Maximum(s) => np_rules_layers::ExtendedReduction::Maximum(s),
        CExtendedReduction::MaximumPowerOrToughness => np_rules_layers::ExtendedReduction::MaximumPowerOrToughness,
        CExtendedReduction::Minimum(s) => np_rules_layers::ExtendedReduction::Minimum(s),
        CExtendedReduction::Sum(s) => np_rules_layers::ExtendedReduction::Sum(s),
        CExtendedReduction::DistinctTypes => np_rules_layers::ExtendedReduction::DistinctTypes,
        CExtendedReduction::DistinctPermanentTypes => np_rules_layers::ExtendedReduction::DistinctPermanentTypes,
        CExtendedReduction::DistinctSubtypes => np_rules_layers::ExtendedReduction::DistinctSubtypes,
        CExtendedReduction::DistinctColors => np_rules_layers::ExtendedReduction::DistinctColors,
        CExtendedReduction::DistinctPublicNames => np_rules_layers::ExtendedReduction::DistinctPublicNames,
        CExtendedReduction::Distinct(s) => np_rules_layers::ExtendedReduction::Distinct(s),
        CExtendedReduction::MaximumManaValue => np_rules_layers::ExtendedReduction::MaximumManaValue,
        CExtendedReduction::SumManaValue => np_rules_layers::ExtendedReduction::SumManaValue,
        CExtendedReduction::DistinctManaValues => np_rules_layers::ExtendedReduction::DistinctManaValues,
        CExtendedReduction::NamedCounterTotal(k) => np_rules_layers::ExtendedReduction::NamedCounterTotal(k),
    }
}

fn to_rt_status_change(change: CPermanentStatusChange) -> np_rules_layers::PermanentStatusChange {
    match change {
        CPermanentStatusChange::BecomeMonstrous(n) => np_rules_layers::PermanentStatusChange::BecomeMonstrous(n),
        CPermanentStatusChange::BecomeRenowned => np_rules_layers::PermanentStatusChange::BecomeRenowned,
        CPermanentStatusChange::Harness => np_rules_layers::PermanentStatusChange::Harness,
        CPermanentStatusChange::SetClassLevel { expected, level } => {
            np_rules_layers::PermanentStatusChange::SetClassLevel { expected, level }
        }
        CPermanentStatusChange::Unearth => np_rules_layers::PermanentStatusChange::Unearth,
        CPermanentStatusChange::BecomeSaddled => np_rules_layers::PermanentStatusChange::BecomeSaddled,
        CPermanentStatusChange::SolveCase => np_rules_layers::PermanentStatusChange::SolveCase,
    }
}

fn to_rt_demand(d: CDepartureDemand) -> events::DepartureDemand {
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
    }
}

fn to_rt_demands(demands: BTreeMap<ObjectRef, CDepartureDemand>) -> BTreeMap<ObjectRef, events::DepartureDemand> {
    demands.into_iter().map(|(obj, d)| (obj, to_rt_demand(d))).collect()
}

fn to_c_demands(demands: BTreeMap<ObjectRef, events::DepartureDemand>) -> BTreeMap<ObjectRef, CDepartureDemand> {
    demands
        .into_iter()
        .map(|(obj, d)| {
            (
                obj,
                CDepartureDemand {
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

fn to_rt_counter_legs(legs: Vec<CResolvedCounterLeg>) -> Vec<events::ResolvedCounterLeg> {
    legs.into_iter()
        .map(|l| events::ResolvedCounterLeg {
            object: l.object,
            counter: l.counter,
            direction: match l.direction {
                CCounterDirection::Place => events::CounterDirection::Place,
                CCounterDirection::Remove => events::CounterDirection::Remove,
                CCounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
            },
            amount: l.amount,
            cause: l.cause,
        })
        .collect()
}

fn to_c_counter_receipts(receipts: Vec<events::CounterReceipt>) -> Vec<CCounterReceipt> {
    receipts
        .into_iter()
        .map(|r| CCounterReceipt {
            event: r.event,
            update: CCounterAmountUpdate {
                object: r.update.object,
                counter: r.update.counter,
                before: r.update.before,
                after: r.update.after,
            },
        })
        .collect()
}

fn to_c_zone_progress(p: events::ZoneProgress) -> CZoneProgress {
    match p {
        events::ZoneProgress::Complete(draft) => CZoneProgress::Complete(CZoneDraft::new(draft)),
        events::ZoneProgress::Awaiting(c) => CZoneProgress::Awaiting(c),
    }
}

fn from_c_zone_progress(p: CZoneProgress) -> Result<events::ZoneProgress, Error> {
    match p {
        CZoneProgress::Complete(draft) => Ok(events::ZoneProgress::Complete(
            unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?,
        )),
        CZoneProgress::Awaiting(c) => Ok(events::ZoneProgress::Awaiting(c)),
    }
}

fn to_c_damage_draft(draft: events::DamageDraft) -> CDamageDraft {
    let original_rows = draft.original_rows_snapshot();
    let originally_proposed = draft.originally_proposed_objects();
    let original_damaged_creatures = draft.original_damaged_creatures();
    CDamageDraft {
        handle: Arc::new(draft),
        original_rows,
        originally_proposed,
        original_damaged_creatures,
    }
}

fn to_c_damage_progress(p: events::DamageProgress) -> CDamageProgress {
    match p {
        events::DamageProgress::Complete(draft) => CDamageProgress::Complete(to_c_damage_draft(draft)),
        events::DamageProgress::Awaiting(c) => CDamageProgress::Awaiting(c),
    }
}

fn from_c_damage_progress(p: CDamageProgress) -> Result<events::DamageProgress, Error> {
    match p {
        CDamageProgress::Complete(draft) => Ok(events::DamageProgress::Complete(
            unwrap_arc::<events::DamageDraft>(draft.handle, "invalid DamageDraft handle")?,
        )),
        CDamageProgress::Awaiting(c) => Ok(events::DamageProgress::Awaiting(c)),
    }
}

fn to_c_prepared_aura(p: attachments::PreparedAuraAttachment) -> CPreparedAuraAttachment {
    CPreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: match p.placement {
            attachments::AuraPlacement::Spell => CAuraPlacement::Spell,
            attachments::AuraPlacement::Effect => CAuraPlacement::Effect,
        },
    }
}

fn from_c_prepared_aura(p: CPreparedAuraAttachment) -> attachments::PreparedAuraAttachment {
    attachments::PreparedAuraAttachment {
        source: p.source,
        origin: p.origin,
        controller: p.controller,
        recipient: p.recipient,
        placement: match p.placement {
            CAuraPlacement::Spell => attachments::AuraPlacement::Spell,
            CAuraPlacement::Effect => attachments::AuraPlacement::Effect,
        },
    }
}

fn to_c_effect_progress(p: EffectProgress) -> CEffectProgress {
    match p {
        EffectProgress::Complete(outcome) => CEffectProgress::Complete(to_c_outcome(outcome)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            CEffectProgress::CompleteWithReceipt {
                outcome: to_c_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => CEffectProgress::Pending(CEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn to_c_outcome(o: InstructionOutcome) -> CInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(_) | InstructionOutcome::ControllerLoses => {
            CInstructionOutcome::ControllerLoses
        }
        InstructionOutcome::Applied => CInstructionOutcome::Applied,
        InstructionOutcome::Skipped => CInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => CInstructionOutcome::Exhausted,
    }
}

fn to_c_quote(q: crate::types::PaymentQuote) -> CPaymentQuote {
    CPaymentQuote {
        next: q.next,
        can_finish: q.can_finish,
        price: q.price,
        updates: q
            .updates
            .into_iter()
            .map(|u| CQuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    crate::types::QuotedSlotDomain::Unchanged => CQuotedSlotDomain::Unchanged,
                    crate::types::QuotedSlotDomain::Inactive => CQuotedSlotDomain::Inactive,
                    crate::types::QuotedSlotDomain::Constrained { min, max, options } => {
                        CQuotedSlotDomain::Constrained { min, max, options }
                    }
                },
            })
            .collect(),
    }
}

fn to_c_destruction_outcome(o: events::DestructionOutcome) -> CDestructionOutcome {
    CDestructionOutcome {
        arrivals: o.arrivals,
        regenerated: o.regenerated,
        umbra_protected: o.umbra_protected,
        shield_protected: o.shield_protected,
    }
}

impl<C: EffectsBoardCallbacks> EffectsCoreHost for EffectsBoardAdapter<C> {
    // --- Actions ---
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: CTargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(state, catalog, to_rt_target_ctx(context), requirement, target)
    }
    fn bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<CBoundAbilityBody<'a>>, Error> {
        Ok(self.0.actions_bound_mode_parts_for_entry(ability, entry)?
            .into_iter()
            .map(|p| CBoundAbilityBody {
                targets: p.targets,
                target_groups: p.target_groups,
                instructions: p.instructions,
                mode: p.mode,
            })
            .collect())
    }
    fn bound_ability_body<'a>(
        &self,
        ability: &'a AbilityDefinition,
        paid: Option<&PaidCostReceipt>,
    ) -> Result<CBoundAbilityBody<'a>, Error> {
        let p = self.0.actions_bound_ability_body(ability, paid)?;
        Ok(CBoundAbilityBody {
            targets: p.targets,
            target_groups: p.target_groups,
            instructions: p.instructions,
            mode: p.mode,
        })
    }
    fn spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)> {
        self.0.actions_spell_mana_spent(entry)
    }
    fn resolution_mana_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<CPaymentQuote, Error> {
        let offered = self.0.actions_resolution_mana_slots(state, catalog, request)?;
        self.0.actions_resolution_mana_quote(state, catalog, request, selection)
            .map(to_c_quote)
    }
    fn resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.0.actions_resolution_mana_slots(state, catalog, request)
    }
    fn commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<CResolutionPaymentAnswer, Error> {
        Ok(match self.0.actions_commit_resolution_mana(state, catalog, request, selection)? {
            crate::types::ResolutionPaymentAnswer::Declined => CResolutionPaymentAnswer::Declined,
            crate::types::ResolutionPaymentAnswer::Paid(pool) => CResolutionPaymentAnswer::Paid(pool),
        })
    }
    fn resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        self.0.eff_resolution_ability(catalog, entry)
    }

    // --- State mutations ---
    fn commit_permanent_status_change(
        &self,
        state: &mut State,
        object: ObjectRef,
        change: CPermanentStatusChange,
    ) -> Result<(), StateError> {
        let change = match to_rt_status_change(change) {
            np_rules_layers::PermanentStatusChange::BecomeMonstrous(n) => {
                np_rules_state::host::PermanentStatusChange::BecomeMonstrous(n)
            }
            np_rules_layers::PermanentStatusChange::BecomeRenowned => {
                np_rules_state::host::PermanentStatusChange::BecomeRenowned
            }
            np_rules_layers::PermanentStatusChange::Harness => {
                np_rules_state::host::PermanentStatusChange::Harness
            }
            np_rules_layers::PermanentStatusChange::SetClassLevel { expected, level } => {
                np_rules_state::host::PermanentStatusChange::SetClassLevel { expected, level }
            }
            np_rules_layers::PermanentStatusChange::Unearth => {
                np_rules_state::host::PermanentStatusChange::Unearth
            }
            np_rules_layers::PermanentStatusChange::BecomeSaddled => {
                np_rules_state::host::PermanentStatusChange::BecomeSaddled
            }
            np_rules_layers::PermanentStatusChange::SolveCase => {
                np_rules_state::host::PermanentStatusChange::SolveCase
            }
        };
        state
            .commit_permanent_status_change(object, change)
            .map(|_| ())
    }
    fn validate_reanimate_target(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        state.validate_reanimate_target(catalog, target)
    }
    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, StateError> {
        state.random_below(stream, upper)
    }

    // --- Layers ---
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
        context: CMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::bridge::Ly(&self.0).select_battlefield(state, catalog, predicate, to_rt_match(context))
    }
    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: CMatchContext,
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
        context: CMatchContext,
    ) -> bool {
        crate::bridge::Ly(&self.0).matches_with_state(state, catalog, card, facts, predicate, to_rt_match(context))
    }
    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).add_until_end_of_turn(state, catalog, object, modifier)
    }
    fn add_until_end_of_turn_set(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        modifier: Modifier,
    ) -> Result<(), Error> {
        crate::bridge::Ly(&self.0).add_until_end_of_turn_set(state, catalog, objects, modifier)
    }
    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: CMatchContext,
        stage: CReadStage,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_quantity(state, catalog, quantity, to_rt_match(context), to_rt_read_stage(stage))
    }
    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: CMatchContext,
        stage: CReadStage,
    ) -> Result<Option<i64>, Error> {
        crate::bridge::Ly(&self.0).read_quantity_wide(state, catalog, quantity, to_rt_match(context), to_rt_read_stage(stage))
    }
    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        stat: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_source_stat(state, catalog, source, stat)
    }
    fn read_target_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        stat: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        crate::bridge::Ly(&self.0).read_target_stat(state, catalog, target, stat)
    }
    fn reduce_extended(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        reduction: CExtendedReduction,
        context: CMatchContext,
        stage: CReadStage,
        members: Vec<ObjectRef>,
    ) -> Result<i64, Error> {
        crate::bridge::Ly(&self.0).reduce_extended(
            state,
            catalog,
            predicate,
            to_rt_reduction(reduction),
            to_rt_match(context),
            to_rt_read_stage(stage),
            members,
        )
    }
    fn count_controlled_type(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        card_type: CardType,
    ) -> Result<i32, Error> {
        crate::bridge::Ly(&self.0).count_controlled_type(state, catalog, seat, card_type)
    }
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        crate::bridge::Ly(&self.0).mana_value_of(state, catalog, object)
    }
    fn printed_mana_value(&self, def: &CardDefinition) -> u32 {
        np_rules_layers::printed_mana_value(def)
    }
    fn public_effect_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: CMatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        crate::bridge::Ly(&self.0).public_effect_condition_holds(state, catalog, condition, to_rt_match(context), recipient)
    }
    fn distinct_attackers_this_turn(
        &self,
        state: &State,
        controller: Option<SeatId>,
    ) -> Result<usize, Error> {
        crate::bridge::Ly(&self.0).distinct_attackers_this_turn(state, controller)
    }
    fn controller_largest_creature_type_group(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Option<i32>, Error> {
        let count = crate::bridge::Ly(&self.0).controller_largest_creature_type_group(state, catalog, controller)?;
        i32::try_from(count)
            .map(Some)
            .map_err(|_| invalid_state("creature-type maximum exceeds i32"))
    }
    fn unique_player_maximum(
        &self,
        state: &State,
        catalog: &Catalog,
        metric: &PlayerMaximumMetric,
    ) -> Result<Option<SeatId>, Error> {
        crate::bridge::Ly(&self.0).unique_player_maximum(state, catalog, metric)
    }

    // --- Combat ---
    fn live_battlefield_creatures(
        &self,
        state: &State,
        catalog: &Catalog,
        exclude: Option<ObjectRef>,
    ) -> Result<Vec<ObjectRef>, Error> {
        crate::bridge::Cb(&self.0).creature_damage_live_battlefield_creatures(state, catalog, exclude)
    }
    fn prepare_creature_damage(
        &self,
        state: &State,
        catalog: &Catalog,
        striker: Option<ObjectRef>,
        other: Option<ObjectRef>,
        mode: CCreatureDamageMode,
    ) -> Result<Vec<DamageProposal>, Error> {
        crate::bridge::Cb(&self.0).creature_damage_prepare_creature_damage(state, catalog, striker, other, mode)
    }
    fn prepare_cohort_damage(
        &self,
        state: &State,
        catalog: &Catalog,
        strikers: &[ObjectRef],
        recipients: &[ObjectRef],
        mode: CCreatureDamageMode,
        skip_self: bool,
    ) -> Result<Vec<DamageProposal>, Error> {
        crate::bridge::Cb(&self.0).creature_damage_prepare_cohort_damage(state, catalog, strikers, recipients, mode, skip_self)
    }
    fn prepare_simultaneous_self_damage(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<Vec<DamageProposal>, Error> {
        let mut proposals = Vec::new();
        for card in state.battlefield() {
            let object = card.reference();
            proposals.extend(crate::bridge::Cb(&self.0).creature_damage_prepare_cohort_damage(
                state,
                catalog,
                &[object],
                &[object],
                combat::creature_damage::CreatureDamageMode::OneSided,
                false,
            )?);
        }
        Ok(proposals)
    }
    fn prepare_power_sweep(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        spell_controller: SeatId,
    ) -> Result<Vec<DamageProposal>, Error> {
        let Some(facts) = crate::bridge::Ly(&self.0).current_characteristics(state, catalog, source)? else {
            return Ok(Vec::new());
        };
        if !facts.has_type(CardType::Creature) || facts.controller != spell_controller {
            return Ok(Vec::new());
        }
        let power = facts.power.map(|p| p.max(0) as u32).ok_or_else(|| {
            invalid_state("A living creature has no effective power")
        })?;
        if power == 0 {
            return Ok(Vec::new());
        }
        let others: Vec<_> = state
            .battlefield()
            .map(|c| c.reference())
            .filter(|&other| other != source)
            .collect();
        let mut proposals = crate::bridge::Cb(&self.0).creature_damage_prepare_cohort_damage(
            state,
            catalog,
            &[source],
            &others,
            combat::creature_damage::CreatureDamageMode::OneSided,
            true,
        )?;
        if let Some(damage_source) = crate::bridge::Ev(&self.0).occurrences_damage_source_for_object(state, catalog, source)
            .map_err(|e| Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, e.to_string()))?
        {
            for player in state.live_seats().filter(|&seat| seat != spell_controller) {
                proposals.push(DamageProposal {
                    source: damage_source.clone(),
                    target: DamageTarget::Player(player),
                    amount: power,
                    combat: false,
                });
            }
        }
        Ok(proposals)
    }
    fn prepare_power_to_own_controller(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<DamageProposal>, Error> {
        crate::bridge::Cb(&self.0).creature_damage_prepare_power_to_own_controller(state, catalog, object)
    }
    fn prepare_creature_controller_hits(
        &self,
        state: &State,
        catalog: &Catalog,
        amount: u32,
    ) -> Result<Vec<DamageProposal>, Error> {
        if amount == 0 {
            return Ok(Vec::new());
        }
        let mut proposals = Vec::new();
        for card in state.battlefield() {
            let object = card.reference();
            let Some(facts) = crate::bridge::Ly(&self.0).current_characteristics(state, catalog, object)? else {
                continue;
            };
            if !facts.has_type(CardType::Creature) || !state.player(facts.controller)?.in_game {
                continue;
            }
            if let Some(damage_source) = crate::bridge::Ev(&self.0).occurrences_damage_source_for_object(state, catalog, object)
                .map_err(|e| Error::new(np_rules_state_data::wire::ErrorCode::InvalidState, e.to_string()))?
            {
                proposals.push(DamageProposal {
                    source: damage_source,
                    target: DamageTarget::Player(facts.controller),
                    amount,
                    combat: false,
                });
            }
        }
        Ok(proposals)
    }

    // --- Scheduler ---
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn expected_source_cost(
        &self,
        ability: &AbilityDefinition,
    ) -> Result<Option<(Zone, PaidDepartureKind)>, Error> {
        self.0.scheduler_expected_source_cost(ability)
    }
    fn copied_announced_x(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<u32> {
        self.0.scheduler_announced_x(catalog, state, entry)
    }
    fn latest_retarget_groups<'a>(
        &self,
        state: &'a State,
        stack_id: StackId,
    ) -> Option<&'a [DeclaredTargetGroup]> {
        self.0.scheduler_latest_retarget_groups(state, stack_id)
    }
    fn seal_effect_objects(
        &self,
        grant: NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error> {
        self.0.scheduler_seal_effect_objects(grant, state, entry, path, selected)
    }
    fn validate_effect_objects(
        &self,
        grant: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        self.0.scheduler_validate_effect_objects(grant, state, entry, path, selected)
    }

    // --- Attachments ---
    fn prepare_aura_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        source: ObjectRef,
        controller: SeatId,
        entry: CAuraEntry,
    ) -> Result<CAuraEntryProgress, Error> {
        let rt_entry = match entry {
            CAuraEntry::SpellTarget(o) => attachments::AuraEntry::SpellTarget(o),
            CAuraEntry::SpellTargetPlayer(s) => attachments::AuraEntry::SpellTargetPlayer(s),
            CAuraEntry::EffectRecipient(o) => attachments::AuraEntry::EffectRecipient(o),
            CAuraEntry::EffectPlayer(s) => attachments::AuraEntry::EffectPlayer(s),
            CAuraEntry::Unspecified => attachments::AuraEntry::Unspecified,
        };
        Ok(match crate::bridge::Cb(&self.0).prepare_aura_entry(state, catalog, spec, source, controller, rt_entry)? {
            attachments::AuraEntryProgress::Attach(p) => CAuraEntryProgress::Attach(to_c_prepared_aura(p)),
            attachments::AuraEntryProgress::Choose(c) => CAuraEntryProgress::Choose(c),
            attachments::AuraEntryProgress::NoEntry(f) => CAuraEntryProgress::NoEntry(match f {
                attachments::AuraEntryFailure::RemainInOrigin => CAuraEntryFailure::RemainInOrigin,
                attachments::AuraEntryFailure::StackToOwnersGraveyard => CAuraEntryFailure::StackToOwnersGraveyard,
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
    ) -> Result<CPreparedAuraAttachment, Error> {
        crate::bridge::Cb(&self.0).resume_aura_entry(state, catalog, spec, choice, selected)
            .map(to_c_prepared_aura)
    }

    // --- Events ---
    fn event_time_info(&self, state: &State, event: EventId) -> Option<CEventTimeInfo> {
        events::event_time(state, event).map(|t| CEventTimeInfo {
            turn_sequence: t.turn_sequence,
            phase: t.phase,
            active_player: t.active_player,
        })
    }
    fn has_event_time(&self, state: &State) -> bool {
        events::has_event_time(state)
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
    fn intervening_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, EventError> {
        crate::bridge::Ev(&self.0).intervening_condition_holds(state, catalog, entry)
    }
    fn damage_source_for_object(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<DamageSource>, EventError> {
        crate::bridge::Ev(&self.0).damage_source_for_object(state, catalog, object)
    }
    fn damage_source_for_resolution(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
        sealed: Option<DamageSource>,
    ) -> Result<Option<DamageSource>, EventError> {
        crate::bridge::Ev(&self.0).damage_source_for_resolution(state, catalog, reference, sealed)
    }
    fn damage_source_from_facts_for_catalog(
        &self,
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
        catalog: &Catalog,
    ) -> DamageSource {
        events::DamageSource::from_facts_for_catalog(facts, commander, catalog)
    }
    fn prepare_damage_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DamageProposal>,
    ) -> Result<CDamageProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_damage_with_catalog(state, catalog, proposals).map(to_c_damage_progress)
    }
    fn commit_damage_with_catalog_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CDamageDraft,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        let rt_draft = unwrap_arc::<events::DamageDraft>(draft.handle, "invalid DamageDraft handle")?;
        crate::bridge::Ev(&self.0).commit_damage_with_catalog_cause(state, catalog, rt_draft, cause)
    }
    fn register_damage_modifier(
        &self,
        state: &mut State,
        spec: NewDamageModifier,
    ) -> Result<ModifierId, EventError> {
        events::register_damage_modifier(state, spec)
    }
    fn register_chosen_source_redirection(
        &self,
        state: &mut State,
        chosen_source: ObjectRef,
        subject: Option<DamageTarget>,
        destination: DamageTarget,
        version: Option<u32>,
        expires_after_turn: Option<u64>,
        label: String,
    ) -> Result<ModifierId, EventError> {
        // Call `np_rules_events_core::modifiers::build_chosen_source_redirection_modifier`
        // directly so we preserve `chosen_source_redirection_version` verbatim while
        // bypassing the stale wrapper in `crate::game::events::modifiers`.
        let spec = np_rules_events_core::modifiers::build_chosen_source_redirection_modifier(
            chosen_source,
            subject,
            destination,
            version,
            expires_after_turn,
            label,
        )?;
        events::register_damage_modifier(state, spec)
    }
    fn register_chosen_source_shield(
        &self,
        state: &mut State,
        chosen_source: ObjectRef,
        subject: Option<DamageTarget>,
        limit: Option<u32>,
        expires_after_turn: Option<u64>,
        label: String,
    ) -> Result<ModifierId, EventError> {
        // Call `np_rules_events_core::modifiers::build_chosen_source_shield_modifier`
        // directly, bypassing the stale wrapper in `crate::game::events::modifiers`.
        let spec = np_rules_events_core::modifiers::build_chosen_source_shield_modifier(
            chosen_source,
            subject,
            limit,
            expires_after_turn,
            label,
        )?;
        events::register_damage_modifier(state, spec)
    }
    fn prepare_resolved_counters_with_actor(
        &self,
        state: &State,
        legs: Vec<CResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<CPreparedCounters, EventError> {
        events::prepare_resolved_counters_with_actor(state, to_rt_counter_legs(legs), actor)
            .map(CPreparedCounters::new)
    }
    fn commit_counters(
        &self,
        state: &mut State,
        prepared: CPreparedCounters,
    ) -> Result<Vec<CCounterReceipt>, EventError> {
        let rt_prepared = unwrap_arc::<events::PreparedCounters>(prepared.0, "invalid PreparedCounters handle")?;
        crate::bridge::Ev(&self.0).commit_counters(state, rt_prepared).map(to_c_counter_receipts)
    }
    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        prepared: CPreparedCounters,
    ) -> Result<Vec<CCounterReceipt>, EventError> {
        let rt_prepared = unwrap_arc::<events::PreparedCounters>(prepared.0, "invalid PreparedCounters handle")?;
        crate::bridge::Ev(&self.0).commit_counters_with_catalog(state, catalog, rt_prepared).map(to_c_counter_receipts)
    }
    fn commit_counters_recording_types(
        &self,
        state: &mut State,
        catalog: Option<&Catalog>,
        prepared: CPreparedCounters,
    ) -> Result<Vec<CCounterReceipt>, EventError> {
        let rt_prepared = unwrap_arc::<events::PreparedCounters>(prepared.0, "invalid PreparedCounters handle")?;
        crate::bridge::Ev(&self.0).commit_counters_recording_types(state, catalog, rt_prepared).map(to_c_counter_receipts)
    }
    fn prepare_counter_payment(
        &self,
        state: &State,
        paid: &CPaidCounterRemoval,
    ) -> Result<CPreparedCounters, EventError> {
        let rt_paid = events::PaidCounterRemoval {
            payer: paid.payer,
            ability: paid.ability.clone(),
            slot: paid.slot,
            subject: paid.subject,
            counter: paid.counter,
            amount: paid.amount,
        };
        events::prepare_counter_payment(state, &rt_paid).map(CPreparedCounters::new)
    }
    fn validate_paid_counter_removal(
        &self,
        state: &State,
        removal: EventId,
        paid: &CPaidCounterRemoval,
    ) -> Result<(), EventError> {
        let rt_paid = events::PaidCounterRemoval {
            payer: paid.payer,
            ability: paid.ability.clone(),
            slot: paid.slot,
            subject: paid.subject,
            counter: paid.counter,
            amount: paid.amount,
        };
        events::validate_paid_counter_removal(state, removal, &rt_paid)
    }
    fn prepare_zone_change(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<CZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_change(state, catalog, proposals).map(to_c_zone_progress)
    }
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<CZoneProgress, EventError> {
        crate::bridge::Ev(&self.0).prepare_zone_with_options(state, catalog, proposals, options).map(to_c_zone_progress)
    }
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change(state, catalog, rt_draft)
    }
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CZoneDraft,
        demands: BTreeMap<ObjectRef, CDepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change_with_demands(state, catalog, rt_draft, to_rt_demands(demands))
    }
    fn commit_zone_change_attached(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CZoneDraft,
        enchant: &AuraEnchant,
        prepared: CPreparedAuraAttachment,
    ) -> Result<ZoneArrival, EventError> {
        let rt_draft = unwrap_arc::<events::ZoneDraft>(draft.0, "invalid ZoneDraft handle")?;
        crate::bridge::Ev(&self.0).commit_zone_change_attached(state, catalog, rt_draft, enchant, from_c_prepared_aura(prepared))
    }
    fn move_zones_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        costs: Vec<(ZoneProposal, DepartureCause, CDepartureDemand)>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let rt_costs = costs
            .into_iter()
            .map(|(p, c, d)| (p, c, to_rt_demand(d)))
            .collect();
        crate::bridge::Ev(&self.0).move_zones_for_cost(state, catalog, rt_costs)
    }
    fn prepare_destructions(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<DestructionProposal>,
        companions: Vec<ZoneProposal>,
    ) -> Result<CDestructionDraft, EventError> {
        crate::bridge::Ev(&self.0).prepare_destructions(state, catalog, proposals, companions).map(CDestructionDraft::new)
    }
    fn commit_destructions(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CDestructionDraft,
    ) -> Result<CDestructionOutcome, EventError> {
        let rt_draft = unwrap_arc::<events::DestructionDraft>(draft.0, "invalid DestructionDraft handle")?;
        crate::bridge::Ev(&self.0).commit_destructions(state, catalog, rt_draft).map(to_c_destruction_outcome)
    }
    fn commit_destructions_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: CDestructionDraft,
        demands: BTreeMap<ObjectRef, CDepartureDemand>,
    ) -> Result<CDestructionOutcome, EventError> {
        let rt_draft = unwrap_arc::<events::DestructionDraft>(draft.0, "invalid DestructionDraft handle")?;
        let rt_demands = demands
            .into_iter()
            .map(|(object, demand)| {
                (
                    object,
                    np_rules_events_departures::events::departures::DepartureDemand {
                        effective: demand.effective,
                        offering_cost: demand.offering_cost,
                        damage: demand.damage,
                        attachments: demand.attachments,
                        attack_declaration: demand.attack_declaration,
                        quantities: demand.quantities,
                        counters: demand.counters,
                        modified: demand.modified,
                        attacking: demand.attacking,
                    },
                )
            })
            .collect();
        np_rules_events_departures::events::destruction_regeneration::commit_destructions_with_demands(
            self.0.events_departures_host(),
            state,
            catalog,
            rt_draft,
            rt_demands,
        )
        .map(to_c_destruction_outcome)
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
    fn can_pay_life_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<bool, EventError> {
        crate::bridge::Ev(&self.0).can_pay_life_with_catalog(state, catalog, seat, amount)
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
    fn lose_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        crate::bridge::Ev(&self.0).lose_life(state, catalog, seat, amount, source, cause)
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
    fn apply_life_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        batch: CLifeBatch,
    ) -> Result<(), EventError> {
        let gain = match batch.gain {
            CLifeGainPlan::None => events::LifeGainPlan::None,
            CLifeGainPlan::Fixed { seat, amount } => events::LifeGainPlan::Fixed { seat, amount },
            CLifeGainPlan::FixedMany { seats, amount } => {
                events::LifeGainPlan::FixedMany { seats, amount }
            }
            CLifeGainPlan::ActualLossSum { seat } => events::LifeGainPlan::ActualLossSum { seat },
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
    fn produce_fixed_effect_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        bundle: [u32; 6],
        retain_until: ManaRetention,
        spend_restriction: Option<ManaSpendRestriction>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).produce_fixed_effect_mana(state, catalog, entry, seat, bundle, retain_until, spend_restriction)
    }
    fn publish_resolution_mana_paid_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        resolving: StackId,
        payer: SeatId,
        spent: ManaPool,
        cause: Option<EventId>,
        target_spell: Option<StackId>,
    ) -> Result<EventId, EventError> {
        events::publish_resolution_mana_paid_with_catalog(state, catalog, resolving, payer, spent, cause, target_spell)
    }
    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
            .and_then(|o| o.ok_or(EventError::Invalid("effect discard emitted no event")))
    }
    fn optional_trigger_result_available(
        &self,
        state: &State,
        source: ObjectRef,
        ability: &str,
    ) -> bool {
        events::optional_trigger_result_available(state, source, ability)
    }
    fn claim_optional_trigger_result(
        &self,
        state: &mut State,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, EventError> {
        events::claim_optional_trigger_result(state, source, ability)
    }
    fn reveal_public_library_top(
        &self,
        state: &mut State,
        owner: SeatId,
        shuffle: EventId,
    ) -> Result<Option<LibraryRevealReceipt>, EventError> {
        crate::bridge::Ev(&self.0).reveal_public_library_top(state, owner, shuffle)
    }
    fn reveal_public_library_top_caused(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError> {
        crate::bridge::Ev(&self.0).reveal_public_library_top_caused(state, owner, cause)
    }
    fn validate_held_public_library_reveal(
        &self,
        state: &State,
        receipt: &LibraryRevealReceipt,
    ) -> Result<(), EventError> {
        events::validate_held_public_library_reveal(state, receipt)
    }
    fn validate_held_public_library_reveal_caused(
        &self,
        state: &State,
        receipt: &LibraryRevealReceipt,
        cause: Option<EventId>,
    ) -> Result<(), EventError> {
        events::validate_held_public_library_reveal_caused(state, receipt, cause)
    }
    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        crate::bridge::Ev(&self.0).shuffle_library_for_effect(state, owner, cause)
    }
    fn validate_owner_library_shuffle(
        &self,
        state: &State,
        owner: SeatId,
        departure: EventId,
        shuffle: EventId,
    ) -> Result<(), EventError> {
        events::validate_owner_library_shuffle(state, owner, departure, shuffle)
    }
    fn revealed_payment_verify(
        &self,
        state: &State,
        paid: &PaidCostReceipt,
        choice: PaidObjectCost,
        require_colorless: bool,
    ) -> Result<CRevealedCreature, Error> {
        let r = events::revealed_payment::verify(state, paid, choice, require_colorless)?;
        Ok(CRevealedCreature {
            object: choice.object,
            colorless: require_colorless,
            power: r.power,
            mana_value: r.mana_value,
        })
    }
    fn attack_recipient_for_trigger(
        &self,
        state: &State,
        context: &TriggerContext,
    ) -> Result<Option<AttackRecipient>, EventError> {
        Ok(crate::bridge::Ev(&self.0).attack_recipient_for_trigger(state, context)?)
    }
    fn defending_player_for_block_pair_trigger(
        &self,
        state: &State,
        context: &TriggerContext,
    ) -> Result<Option<SeatId>, EventError> {
        crate::bridge::Ev(&self.0).defending_player_for_block_pair_trigger(state, context)
    }
    fn bound_enlist_donor(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        source: ObjectRef,
        controller: SeatId,
        card: &CardId,
        ability: &str,
        require_live: bool,
    ) -> Option<ObjectRef> {
        if catalog.schema_version() < 6 {
            return None;
        }
        let row = events::event_at(state, cause)?;
        let EventKind::Combat(np_rules_state_data::combat::CombatEvent::Enlisted { receipt }) = &row.kind
        else {
            return None;
        };
        if receipt.attacker != source
            || receipt.controller != controller
            || receipt.definition != *card
            || row.cause != Some(receipt.declaration)
            || receipt.declaration >= cause
            || (require_live && receipt.program != ability)
            || !combat::enlist::receipt_is_valid(state, receipt)
        {
            return None;
        }
        let definition = catalog.card(card)?;
        if !definition.abilities.iter().any(|item| {
            matches!(&item.kind, np_card_program::artifacts::AbilityKind::EnlistAsAttacks { linked_program } if *linked_program == receipt.program)
        }) || !definition.abilities.iter().any(|item| {
            item.id == ability
                && matches!(&item.kind, np_card_program::artifacts::AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                    if matches!(sub.timing, np_card_program::event_spec::Timing::SelfEnlisted { reflexive: role } if role == require_live))
        }) {
            return None;
        }
        Some(receipt.donor)
    }
    fn bound_zone_cohort_count(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<u32, EventError> {
        events::bound_zone_cohort_count(state, entry)
    }
    fn controlled_trample_damage_total(
        &self,
        state: &State,
        event: EventId,
        controller: SeatId,
        recipient: SeatId,
    ) -> Result<u32, EventError> {
        events::controlled_trample_damage_total(state, event, controller, recipient)
    }
    fn controller_tokens_created_this_turn(
        &self,
        state: &State,
        creator: SeatId,
    ) -> Result<i64, EventError> {
        events::controller_tokens_created_this_turn(state, creator)
    }
    fn is_trample_damage_cohort(&self, event: &TriggerEvent) -> bool {
        events::is_trample_damage_cohort(event)
    }
    fn damage_dealer_attachment_observed(
        &self,
        state: &State,
        event: EventId,
        creature: ObjectRef,
        provider: ObjectRef,
    ) -> bool {
        events::damage_dealer_attachment_observed(state, event, creature, provider)
    }
    fn crime_events_in_turn(
        &self,
        state: &State,
        turn_sequence: u64,
        actor: Option<SeatId>,
    ) -> Vec<np_rules_effects_core::host::CrimeRecord> {
        events::crime_events_in_turn(state, turn_sequence, actor)
            .into_iter()
            .map(|r| np_rules_effects_core::host::CrimeRecord {
                event: r.event,
                stack: r.stack,
                actor: r.actor,
                turn_sequence: r.turn_sequence,
            })
            .collect()
    }
    fn has_committed_crime_in_turn(
        &self,
        state: &State,
        turn_sequence: u64,
        actor: SeatId,
    ) -> bool {
        events::has_committed_crime_in_turn(state, turn_sequence, actor)
    }
    fn damage_received_in_turn_rows(
        &self,
        rows: &[&Event],
        controller: SeatId,
    ) -> Result<i64, EventError> {
        events::damage_received_in_turn_rows(rows.iter().copied(), controller)
    }
    fn event_changes_seats(&self, state: &State, id: EventId) -> Option<CEventChanges> {
        events::event_changes(state, id).map(|c| CEventChanges {
            objects: c.objects,
            players: c.players,
        })
    }
    fn hand_change_owner(&self, state: &State, id: EventId) -> Option<SeatId> {
        events::hand_change_owner(state, id)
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
    ) -> Result<&'a DepartureReceipt, EventError> {
        events::paid_departure(state, reference, event, payer, ability, slot, kind)
    }
    fn paid_selected_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError> {
        events::paid_selected_departure(state, reference, event, payer, ability, slot, occurrence, kind)
    }
    fn discard_receipt(&self, state: &State, event: EventId) -> Option<(SeatId, Vec<ObjectRef>)> {
        events::discard_receipt(state, event)
    }
    fn occurrence_direct_attack_seats(
        &self,
        state: &State,
        context: &TriggerContext,
    ) -> Result<(EventId, SeatId, SeatId), EventError> {
        events::occurrences::direct_attack_seats(state, *context)
    }
    fn occurrence_entry_was_kicked(
        &self,
        state: &State,
        source: ObjectRef,
        event: EventId,
    ) -> Result<bool, EventError> {
        events::occurrences::entry_was_kicked(state, source, event)
    }
    fn occurrence_grouped_attack_drawer(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, EventError> {
        events::occurrences::grouped_attack_drawer(state, catalog, entry)
    }
    fn occurrence_opponent_attacking_attached_player(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, EventError> {
        events::occurrences::opponent_attacking_attached_player(state, entry)
    }
    fn occurrence_paid_reflexive_creature_facts(
        &self,
        state: &State,
        cause: EventId,
        payer: SeatId,
        source: ObjectRef,
        ability: &str,
    ) -> Option<CharacteristicFacts> {
        events::occurrences::paid_reflexive_creature_facts(state, cause, payer, source, ability).cloned()
    }
    fn occurrence_saddled_at_source_attack(
        &self,
        state: &State,
        context: &TriggerContext,
        source: ObjectRef,
    ) -> Result<bool, EventError> {
        events::occurrences::saddled_at_source_attack(state, context, source)
    }
    fn occurrence_entry_attached_player_attack_reward(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Option<AttachedPlayerAttackReward> {
        events::occurrences::entry_attached_player_attack_reward(catalog, entry)
    }

    // --- Sibling unextracted `effects::*` modules ---
    fn execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<CEffectProgress, Error> {
        self.0.eff_execute_v4_path(state, catalog, entry, path).map(to_c_effect_progress)
    }
    fn enqueue_reflexive_after(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        committed_cause: Option<EventId>,
    ) -> Result<bool, Error> {
        self.0.eff_enqueue_reflexive_after(state, catalog, entry, operation, committed_cause)
    }
    fn attached_creature_for_move(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_permanents::attached_permanent::enchanted_creature_for_move(self, state, catalog, entry)
    }
    fn attachment_controller(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        required_type: CardType,
    ) -> Result<Option<SeatId>, Error> {
        np_rules_effects_permanents::attached_permanent::attachment_controller(self, state, catalog, source, required_type)
    }
    fn source_aura_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error> {
        np_rules_effects_permanents::attached_permanent::source_aura_attachment(self, state, catalog, source)
    }
    fn resolve_live_event_object(
        &self,
        state: &State,
        entry: &StackEntry,
        reference: EventObjectRef,
        purpose: &str,
    ) -> Result<Option<ObjectRef>, Error> {
        self.0.eff_resolve_live_event_object(state, entry, reference, purpose)
    }
    fn draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<CEffectProgress, Error> {
        self.0.sib_draws_start(state, catalog, entry, seat, amount).map(to_c_effect_progress)
    }
    fn draws_start_many(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: Vec<(SeatId, u32)>,
    ) -> Result<CEffectProgress, Error> {
        self.0.sib_draws_start_many(state, catalog, entry, plan).map(to_c_effect_progress)
    }
    fn draws_apnap_plan(
        &self,
        state: &State,
        seats: &[SeatId],
        amount: u32,
    ) -> Result<Vec<(SeatId, u32)>, Error> {
        self.0.sib_draws_apnap_plan(state, seats, amount)
    }
    fn library_offer_keep_or_bottom(
        &self,
        state: &mut State,
        entry: &StackEntry,
        path: InstructionPath,
        object: ObjectRef,
    ) -> Result<CEffectProgress, Error> {
        self.0.sib_library_offer_keep_or_bottom(state, entry, path, object).map(to_c_effect_progress)
    }
    fn death_combat_prepare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        otherwise_damage: u32,
    ) -> Result<np_rules_effects_core::batch::canonical::PreparedCanonicalEffect, Error> {
        use np_rules_effects_core::batch::canonical::PreparedCanonicalEffect as CorePrepared;
        use np_rules_effects_zones::host::PreparedCanonicalEffect as ZonesPrepared;
        match np_rules_effects_zones::death_combat::prepare(self,
            state,
            catalog,
            entry,
            otherwise_damage,
        )? {
            ZonesPrepared::Damage(p) => Ok(CorePrepared::Damage(p)),
            ZonesPrepared::Life(b) => Ok(CorePrepared::Life(np_rules_effects_core::host::LifeBatch {
                losses: b.losses,
                gain: match b.gain {
                    np_rules_effects_zones::host::LifeGainPlan::None => {
                        np_rules_effects_core::host::LifeGainPlan::None
                    }
                    np_rules_effects_zones::host::LifeGainPlan::Fixed { seat, amount } => {
                        np_rules_effects_core::host::LifeGainPlan::Fixed { seat, amount }
                    }
                    np_rules_effects_zones::host::LifeGainPlan::FixedMany { seats, amount } => {
                        np_rules_effects_core::host::LifeGainPlan::FixedMany { seats, amount }
                    }
                    np_rules_effects_zones::host::LifeGainPlan::ActualLossSum { seat } => {
                        np_rules_effects_core::host::LifeGainPlan::ActualLossSum { seat }
                    }
                },
                source: b.source,
                cause: b.cause,
            })),
            ZonesPrepared::Draw { seat, amount } => Ok(CorePrepared::Draw { seat, amount }),
            ZonesPrepared::DrawMany { plan } => Ok(CorePrepared::DrawMany { plan }),
            ZonesPrepared::Destruction(p) => Ok(CorePrepared::Destruction(p)),
        }
    }
    fn delayed_register(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        clock: DelayClock,
        operation: &Operation,
    ) -> Result<DelayedTrigger, Error> {
        let _ = (state, catalog, entry, clock, operation);
        Err(invalid_state(
            "delayed::register is not implemented on EffectsCoreHost",
        ))
    }
    fn delayed_schedule_cleanup_for_kind(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        objects: &[ObjectRef],
        kind: DelayedCleanupKind,
        cause: EventId,
        spec: Option<TriggerSpec>,
    ) -> Result<CScheduledCleanup, EventError> {
        self.0.sib_delayed_schedule_cleanup_for_kind(state, catalog, controller, objects, kind, cause, spec)
    }
    fn discard_hands_optional_finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        progress: CDamageProgress,
    ) -> Result<CEffectProgress, Error> {
        let rt_progress = from_c_damage_progress(progress)?;
        self.0
            .sib_discard_hands_optional_finish_damage(state, catalog, entry, path, rt_progress)
            .map(to_c_effect_progress)
    }
    fn create_predefined_ability_tokens_with_flags(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        definition: &CardId,
        recipient: Option<&RecipientRef>,
        count: u32,
        tapped: bool,
        attacking: bool,
        sacrifice_at_end: Option<DelayedCleanupKind>,
    ) -> Result<bool, Error> {
        let cleanup = match sacrifice_at_end {
            Some(DelayedCleanupKind::TokenSacrificeAtEndStep) => {
                Some(np_card_program::artifacts::instruction::TokenCleanup::SacrificeAtEndStep)
            }
            Some(DelayedCleanupKind::TokenExileAtEndStep) => {
                Some(np_card_program::artifacts::instruction::TokenCleanup::ExileAtEndStep)
            }
            Some(DelayedCleanupKind::TokenSacrificeAtEndOfCombat) => {
                Some(np_card_program::artifacts::instruction::TokenCleanup::SacrificeAtEndOfCombat)
            }
            Some(DelayedCleanupKind::TokenExileAtEndOfCombat) => {
                Some(np_card_program::artifacts::instruction::TokenCleanup::ExileAtEndOfCombat)
            }
            Some(other) => {
                return Err(invalid_state(format!(
                    "unsupported token cleanup kind for predefined ability tokens: {other:?}"
                )));
            }
            None => None,
        };
        Ok(!np_rules_effects_permanents::tokens::create_predefined_ability_tokens_with_flags(self, 
            state, catalog, entry, definition, recipient, count, tapped, attacking, cleanup,
        )?
        .is_empty())
    }
    fn choose_option_result_due(
        &self,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
        opponents_only: bool,
    ) -> Result<bool, Error> {
        np_rules_effects_zones::choose_option::result_due(self,
            state,
            entry,
            path,
            opponents_only,
        )
    }
    fn conditional_counter_result_due(
        &self,
        state: &State,
        entry: &StackEntry,
        price: u32,
        paid_only: bool,
    ) -> bool {
        self.0.sib_conditional_counter_result_due(state, entry, price, paid_only)
    }
    fn counter_followup_optional_draw_matches(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> bool {
        np_rules_effects_permanents::counter_followup::optional_draw_receipt_matches(self, state, entry)
    }
    fn named_hand_cast_after_another(
        &self,
        state: &State,
        entry: &StackEntry,
        name: &str,
    ) -> Result<bool, Error> {
        self.0.sib_named_hand_cast_after_another(state, entry, name)
    }
    fn zone_results_departure_demands(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, CDepartureDemand>, Error> {
        np_rules_effects_zones::zone_results::departure_demands(self, catalog, entry, path).map(|demands| {
            demands
                .into_iter()
                .map(|(obj, d)| {
                    (
                        obj,
                        CDepartureDemand {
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
        })
    }
    fn zone_results_destroy_target_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_effects_zones::zone_results::destroy_target_facts(self,
            state,
            catalog,
            entry,
        )
    }
    fn zone_results_prior_zone_has_card_type(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        origin: Zone,
        card_type: CardType,
    ) -> Result<bool, Error> {
        np_rules_effects_zones::zone_results::prior_zone_has_card_type(self,
            state,
            catalog,
            entry,
            slot,
            origin,
            card_type,
        )
    }
    fn zone_results_prior_zone_is_permanent_card(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        origin: Zone,
    ) -> Result<bool, Error> {
        np_rules_effects_zones::zone_results::prior_zone_is_permanent_card(self,
            state,
            catalog,
            entry,
            slot,
            origin,
        )
    }
    fn zone_results_return_to_hand_result(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: u8,
        check: &ReturnToHandCheck,
    ) -> Result<bool, Error> {
        np_rules_effects_zones::zone_results::return_to_hand_result(self,
            state,
            catalog,
            entry,
            slot,
            check,
        )
    }
    fn zone_results_is_permanent_card_type(&self, card_type: CardType) -> bool {
        np_card_program::vocabulary::zone_results::is_permanent_card_type(card_type)
    }
    fn finish_damage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        progress: CDamageProgress,
    ) -> Result<CEffectProgress, Error> {
        self.0.eff_finish_damage(state, catalog, entry, from_c_damage_progress(progress)?)
            .map(to_c_effect_progress)
    }
    fn finish_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
        progress: CZoneProgress,
    ) -> Result<CEffectProgress, Error> {
        self.0.eff_finish_zone_change(state, catalog, entry, path, from_c_zone_progress(progress)?)
            .map(to_c_effect_progress)
    }
    fn publish_draws_to(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        seat: SeatId,
        amount: u32,
    ) -> Result<(), Error> {
        self.0.eff_publish_draws_to(state, catalog, entry, seat, amount)
    }
}
