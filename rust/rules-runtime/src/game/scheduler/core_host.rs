//! Thin callback adapter wiring `np-rules-host-scheduler` back into `np-rules-native`.

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{TargetGroup, TargetGroupId};
use np_card_program::artifacts::instruction::TurnSkipScope;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CastMethod, DamageHistoryFilter, InstructionPath, ManaCost,
    ObjectPredicate, Operation, TargetRequirement,
};
use np_rules_combat::host::CombatHost;
use np_rules_layers::host::LayerHost;
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_host_scheduler::{SchedulerAdapter, SchedulerHostCallbacks};
use np_rules_scheduler_core::host::{
    ActionOutcome, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt,
    BoundModePart, BoundedHandCastInfo, DeclaredTriggerTargets, EarthbendReturnOutcome,
    EffectDecision, EffectProgress, InstructionOutcome, LinkedReturnKey,
    LinkedReturnOutcome, MatchContext, PaymentQuote, PendingLandPlay, PreparedWard,
    PriorityContext, QuoteDomainUpdate, SbaCommit, SbaPlan, SbaProgress, TombPrompt,
    WardResolutionOutcome, ZoneDraft,
};
use np_rules_scheduler_flows::host::{
    ChildProposal, PaymentQuote as FlowPaymentQuote,
    ReplyCompleteness, StaticPermissionSource, TargetContext,
};
use np_rules_state_data::actions::land_entry::LandAnnouncement;
use np_rules_state_data::actions::{ResolutionManaRequest, WardPaymentRequest};
use np_rules_state_data::artifacts::action_targets::DeclaredTargetGroup;
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PrintedSymbolPayment};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::EffectContinuation;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionChoice, DestructionSelection,
};
use np_rules_state_data::events::{
    Event, EventId, EventKind, Trigger, ZoneArrival, ZoneChoice, ZoneOptions,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::sba::{
    CommanderZoneDecision, SbaChoice, SbaContinuation, SbaDestructionContinuation, SbaSelection,
};
use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildMana, ChildQuote};
use np_rules_state_data::scheduler::types::StackEntry;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, SkippableBoundary};
use np_rules_state_data::state::{
    Card, ExileLink, FaceState, ModeId, ObjectRef, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, OfferId, Selection, Target, Viewer};

use crate::game::{
    actions::{
        self, PaymentQuote as RtPaymentQuote, PriorityContext as RtPriorityContext,
        TargetContext as RtTargetContext, WardResolutionOutcome as RtWardOutcome,
        child_cast::Proposal as RtChildProposal,
    },
    combat,
    effects::{
        self, EffectContinuationExt as _, EffectProgress as RtEffectProgress,
        InstructionOutcome as RtInstructionOutcome, StaticCastRuleSpecRuntime as _,
        earthbend::EarthbendReturnOutcome as RtEarthbendReturnOutcome,
        linked_exile::LinkedReturnOutcome as RtLinkedReturnOutcome,
        static_permissions::StaticPermissionSource as RtStaticPermissionSource,
    },
    events,
    layers::{self, MatchContext as RtMatchContext},
    sba::{self, SbaPlan as RtSbaPlan, SbaProgress as RtSbaProgress},
    scheduler::{self, replies::ReplyCompleteness as RtReplyCompleteness},
    state::{
        StateExt as _, StateObjectFormsExt as _, StateObjectFormsPureExt as _, StateObjectsExt as _,
    },
};

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct RuntimeSchedulerCallbacks;

pub(crate) type RuntimeSchedulerCoreHost = SchedulerAdapter<RuntimeSchedulerCallbacks>;
#[allow(non_upper_case_globals)]
pub(crate) const RuntimeSchedulerCoreHost: RuntimeSchedulerCoreHost =
    SchedulerAdapter(RuntimeSchedulerCallbacks);

const STATE_HOST: crate::game::state::runtime_host::RuntimeStateHost =
    crate::game::state::runtime_host::RuntimeStateHost;
const LAYER_HOST: layers::runtime_host::RuntimeLayerHost =
    layers::runtime_host::RuntimeLayerHost;
const COMBAT_HOST: combat::runtime_host::RuntimeCombatHost =
    combat::runtime_host::RuntimeCombatHost;
const EVENTS_CORE_HOST: np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks> =
    events::host_core::RuntimeEventsCoreHost;
const EVENTS_OCC_HOST: np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks> =
    events::host_occurrences::RuntimeEventOccurrencesHost;
const EVENTS_ZONES_HOST: np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks> =
    events::host_zones::RuntimeEventsZonesHost;
const EVENTS_DOMAINS_HOST: np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks> =
    events::host_domains::RuntimeEventsDomainsHost;

#[inline]
fn rt_priority_context(ctx: PriorityContext) -> RtPriorityContext {
    RtPriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
fn rt_match_context(ctx: MatchContext) -> RtMatchContext {
    RtMatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

fn quote_from_rt(quote: RtPaymentQuote) -> PaymentQuote {
    PaymentQuote {
        next: quote.next,
        can_finish: quote.can_finish,
        price: quote.price,
        updates: quote
            .updates
            .into_iter()
            .map(|u| QuoteDomainUpdate {
                slot: u.slot,
                domain: serde_json::to_value(u.domain).unwrap_or(serde_json::Value::Null),
            })
            .collect(),
    }
}

fn sba_progress_from_rt(progress: RtSbaProgress) -> SbaProgress {
    match progress {
        RtSbaProgress::Stable => SbaProgress::Stable,
        RtSbaProgress::Awaiting(cont) => SbaProgress::Awaiting(cont),
        RtSbaProgress::AwaitingDestruction(cont) => SbaProgress::AwaitingDestruction(cont),
        RtSbaProgress::Ready(plan) => SbaProgress::Ready(SbaPlan(Box::new(plan))),
    }
}

fn instruction_outcome_from_rt(o: RtInstructionOutcome) -> InstructionOutcome {
    match o {
        RtInstructionOutcome::TargetLoses(seat) => InstructionOutcome::TargetLoses(seat),
        RtInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        RtInstructionOutcome::Applied => InstructionOutcome::Applied,
        RtInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        RtInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    }
}

fn effect_progress_from_rt(p: RtEffectProgress) -> EffectProgress {
    match p {
        RtEffectProgress::Complete(o) => EffectProgress::Complete(instruction_outcome_from_rt(o)),
        RtEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: instruction_outcome_from_rt(outcome),
                receipt,
            }
        }
        RtEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn rt_static_sources(sources: &[StaticPermissionSource]) -> Vec<RtStaticPermissionSource> {
    sources
        .iter()
        .copied()
        .map(|s| RtStaticPermissionSource {
            source: s.source,
            controller: s.controller,
            permission: s.permission,
        })
        .collect()
}

fn rt_child_proposal(p: &ChildProposal) -> RtChildProposal {
    RtChildProposal {
        offer: p.offer.clone(),
        price: p.price.clone(),
        spend: p.spend.clone(),
        selection: p.selection.clone(),
        targets: p.targets.clone(),
        announced_x: p.announced_x,
        selections: p.selections.clone(),
        default_destination: p.default_destination,
    }
}

fn child_proposal_from_rt(p: RtChildProposal) -> ChildProposal {
    ChildProposal {
        offer: p.offer,
        price: p.price,
        spend: p.spend,
        selection: p.selection,
        targets: p.targets,
        announced_x: p.announced_x,
        selections: p.selections,
        default_destination: p.default_destination,
    }
}

fn action_outcome_from_rt(out: actions::ActionOutcome) -> ActionOutcome {
    ActionOutcome {
        stack: out.stack,
        provisional_cast: out.provisional_cast,
        events: out.events,
        paid_cost: out.paid_cost,
        pending_land: out.pending_land.map(|pl| PendingLandPlay {
            source: pl.announcement.source,
            raw: Box::new(pl),
        }),
        note: out.note,
        wards: out
            .wards
            .into_iter()
            .map(|w| PreparedWard {
                source: w.source,
                controller: w.controller,
                card: w.card,
                cost: w.cost,
            })
            .collect(),
    }
}

impl SchedulerHostCallbacks for RuntimeSchedulerCallbacks {
    type StateHost = crate::game::state::runtime_host::RuntimeStateHost;
    fn state_host(&self) -> &Self::StateHost { &STATE_HOST }
    fn layer_host(&self) -> &dyn LayerHost { &LAYER_HOST }
    fn combat_host(&self) -> &dyn CombatHost { &COMBAT_HOST }
    fn events_core_host(&self) -> &dyn EventsCoreHost { &EVENTS_CORE_HOST }
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost { &EVENTS_OCC_HOST }
    fn events_zones_host(&self) -> &dyn EventsZonesHost { &EVENTS_ZONES_HOST }
    fn events_domains_host(&self) -> &dyn EventsDomainsHost { &EVENTS_DOMAINS_HOST }
    fn events_departures_host(&self) -> &dyn np_rules_events_departures::host::EventsDeparturesHost { &EVENTS_ZONES_HOST }


    fn events_state_condition_holds(&self, state: &State, catalog: &Catalog, sub: &np_card_program::event_spec::Subscription, ctx: MatchContext) -> Result<bool, Error> {
        use crate::game::events::subscriptions::SubscriptionRuntime as _;
        sub.state_condition_holds(state, catalog, rt_match_context(ctx))
    }

    fn sba_prepare(&self, catalog: &Catalog, state: &State, apnap: &[SeatId]) -> Result<SbaProgress, Error> {
        sba::prepare(catalog, state, apnap).map(sba_progress_from_rt)
    }
    fn sba_commit(&self, catalog: &Catalog, state: &mut State, plan: SbaPlan) -> Result<SbaCommit, Error> {
        let plan = plan.0.downcast::<RtSbaPlan>().map(|b| *b).map_err(|_| scheduler::invalid_state("Invalid opaque SbaPlan"))?;
        let c = sba::commit(catalog, state, plan)?;
        Ok(SbaCommit { state_changed: c.state_changed, performed: c.performed, defeated: c.defeated })
    }
    fn sba_choice(&self, cont: &SbaContinuation) -> SbaChoice { sba::choice(cont).clone() }
    fn sba_destruction_choice(&self, cont: &SbaDestructionContinuation) -> DestructionChoice { sba::destruction_choice(cont).clone() }
    fn sba_resume(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], cont: SbaContinuation, selection: SbaSelection) -> Result<SbaProgress, Error> {
        sba::resume(catalog, state, apnap, cont, selection).map(sba_progress_from_rt)
    }
    fn sba_resume_destruction(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], cont: SbaDestructionContinuation, selection: DestructionSelection) -> Result<SbaProgress, Error> {
        sba::resume_destruction(catalog, state, apnap, cont, selection).map(sba_progress_from_rt)
    }
    fn sba_complete_commander_zone(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], decision: CommanderZoneDecision, move_to_command: bool) -> Result<SbaCommit, Error> {
        let c = sba::complete_commander_zone(catalog, state, apnap, decision, move_to_command)?;
        Ok(SbaCommit { state_changed: c.state_changed, performed: c.performed, defeated: c.defeated })
    }
    fn sba_validate_continuation(&self, catalog: &Catalog, state: &State, apnap: &[SeatId], cont: &SbaContinuation) -> Result<(), Error> {
        sba::validate_continuation(catalog, state, apnap, cont)
    }
    fn sba_validate_destruction_continuation(&self, catalog: &Catalog, state: &State, apnap: &[SeatId], cont: &SbaDestructionContinuation) -> Result<(), Error> {
        sba::validate_destruction_continuation(catalog, state, apnap, cont)
    }

    fn actions_priority_offers(&self, state: &State, catalog: &Catalog, actor: SeatId, context: PriorityContext) -> Result<Vec<Offer>, Error> {
        actions::priority_offers(state, catalog, &actor, rt_priority_context(context))
    }
    fn actions_apply_priority_offer(&self, state: &mut State, catalog: &Catalog, actor: &SeatId, context: PriorityContext, offer: &Offer, selection: &Selection) -> Result<ActionOutcome, Error> {
        actions::apply_priority_offer(state, catalog, actor, rt_priority_context(context), offer, selection).map(action_outcome_from_rt)
    }
    fn actions_quote_payment(&self, state: &State, catalog: &Catalog, actor: &SeatId, context: PriorityContext, offer: &Offer, prefix: &Selection) -> Result<PaymentQuote, Error> {
        actions::quote_payment(state, catalog, actor, rt_priority_context(context), offer, prefix).map(quote_from_rt)
    }
    fn actions_quote_payment_for_window(&self, catalog: &Catalog, state: &State, actor: SeatId, context: PriorityContext, offer: &Offer, selection: &Selection, child: Option<ChildMana>) -> Result<FlowPaymentQuote, Error> {
        actions::quote_payment_for_window(state, catalog, &actor, rt_priority_context(context), offer, selection, child).map(super::flows_host::quote_from_rt)
    }
    fn actions_resolution_mana_quote(&self, state: &State, catalog: &Catalog, request: &ResolutionManaRequest, prefix: &Selection) -> Result<PaymentQuote, Error> {
        actions::resolution_mana_quote(state, catalog, request, prefix).map(quote_from_rt)
    }
    fn actions_quote_trigger_targets(&self, state: &State, catalog: &Catalog, trigger: &Trigger, ability: &AbilityDefinition, prefix: &Selection) -> Result<PaymentQuote, Error> {
        actions::quote_trigger_targets(state, catalog, trigger, ability, prefix).map(quote_from_rt)
    }
    fn actions_quote_reflexive_trigger_targets(&self, state: &State, catalog: &Catalog, trigger: &Trigger, targets: &[TargetRequirement], groups: &[TargetGroup], prefix: &Selection) -> Result<PaymentQuote, Error> {
        actions::quote_reflexive_trigger_targets(state, catalog, trigger, targets, groups, prefix).map(quote_from_rt)
    }
    fn actions_bound_mode_parts_for_entry(&self, ability: &AbilityDefinition, entry: &StackEntry) -> Result<Vec<BoundModePart>, Error> {
        Ok(actions::bound_mode_parts_for_entry(ability, entry)?.into_iter().map(|p| BoundModePart { targets: p.targets.to_vec(), target_groups: p.target_groups.to_vec() }).collect())
    }
    fn actions_validate_stack_declaration(&self, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition) -> Result<(), Error> {
        actions::validate_stack_declaration(&actions::hosts::RuntimeTargetsHost, catalog, entry, ability).map(|_| ())
    }
    fn actions_validate_stack_declaration_with_x(&self, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, x: Option<u32>) -> Result<(), Error> {
        actions::validate_stack_declaration_with_x(&actions::hosts::RuntimeTargetsHost, catalog, entry, ability, x).map(|_| ())
    }
    fn actions_validate_reflexive_stack_declaration(&self, _catalog: &Catalog, entry: &StackEntry, targets: &[TargetRequirement], groups: &[TargetGroup]) -> Result<(), Error> {
        actions::validate_reflexive_stack_declaration(entry, targets, groups)
    }
    fn actions_trigger_target_slots(&self, state: &State, catalog: &Catalog, trigger: &Trigger, ability: &AbilityDefinition) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        actions::trigger_target_slots(state, catalog, trigger, ability)
    }
    fn actions_reflexive_trigger_target_slots(&self, state: &State, catalog: &Catalog, trigger: &Trigger, targets: &[TargetRequirement], groups: &[TargetGroup]) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        actions::reflexive_trigger_target_slots(state, catalog, trigger, targets, groups)
    }
    fn actions_announced_trigger_declaration(&self, state: &State, catalog: &Catalog, trigger: &Trigger, ability: &AbilityDefinition, selection: &Selection) -> Result<DeclaredTriggerTargets, Error> {
        let d = actions::announced_trigger_declaration(state, catalog, trigger, ability, selection)?;
        Ok(DeclaredTriggerTargets { modes: d.modes, targets: d.targets, target_groups: d.target_groups, damage_shares: d.damage_shares })
    }
    fn actions_announced_reflexive_trigger_declaration(&self, state: &State, catalog: &Catalog, trigger: &Trigger, targets: &[TargetRequirement], groups: &[TargetGroup], selection: &Selection) -> Result<DeclaredTriggerTargets, Error> {
        let d = actions::announced_reflexive_trigger_declaration(state, catalog, trigger, targets, groups, selection)?;
        Ok(DeclaredTriggerTargets { modes: d.modes, targets: d.targets, target_groups: d.target_groups, damage_shares: d.damage_shares })
    }
    fn actions_spell_default_destination(&self, catalog: &Catalog, entry: &StackEntry) -> Result<Zone, Error> {
        actions::spell_default_destination(catalog, entry)
    }
    fn actions_open_ward_payment(&self, state: &State, catalog: &Catalog, request: &WardPaymentRequest) -> Result<Option<Offer>, Error> {
        actions::open_ward_payment(state, catalog, request).map(|o| Some(Offer { id: OfferId(0), action: np_rules_state_data::wire::Action::Choose, choices: o.slots }))
    }
    fn actions_submit_ward_payment(&self, state: &mut State, catalog: &Catalog, request: &WardPaymentRequest, selection: &Selection) -> Result<WardResolutionOutcome, Error> {
        match actions::submit_ward_payment(state, catalog, request, selection)? {
            RtWardOutcome::Paid(_) => Ok(WardResolutionOutcome::Paid(None)),
            RtWardOutcome::CounterSpell { target_spell } => Ok(WardResolutionOutcome::CounterSpell { target_spell }),
        }
    }
    fn actions_prepare_ward_triggers(&self, state: &State, catalog: &Catalog, actor: SeatId, targets: &[Target]) -> Result<Vec<PreparedWard>, Error> {
        Ok(actions::prepare_ward_triggers(state, catalog, actor, targets)?.into_iter().map(|w| PreparedWard { source: w.source, controller: w.controller, card: w.card, cost: w.cost }).collect())
    }
    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool { actions::uses_native_prepayment_placement(state) }
    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool { actions::uses_native_mana_receipts(state) }
    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool {
        actions::paid_mana_counter_prohibition(&actions::hosts::RuntimeCastingHost, state, entry)
    }
    fn actions_sealed_counter_prohibition(&self, entry: &StackEntry) -> bool { actions::sealed_counter_prohibition(entry) }
    fn actions_can_ignore_ordinary_mana(&self, state: &State, catalog: &Catalog, actor: SeatId, offer: &Offer) -> Result<bool, Error> {
        actions::can_ignore_ordinary_mana(&actions::hosts::RuntimeCastingHost, state, catalog, actor, offer)
    }
    fn actions_is_disguised_spell(&self, entry: &StackEntry) -> bool { actions::disguise::is_disguised_spell(entry) }
    fn actions_disguise_spell_ability(&self, id: &str) -> Option<AbilityDefinition> {
        (id == actions::disguise::PROGRAM).then(|| actions::disguise::spell_program().clone())
    }
    fn actions_disguise_reveal_eliminated(&self, state: &mut State, seats: Option<&[SeatId]>) -> Result<(), Error> {
        actions::disguise::reveal_current(state, seats)
    }
    fn actions_graveyard_flashback_expire(&self, state: &mut State) -> Result<(), Error> { actions::graveyard_flashback::expire(state) }
    fn actions_graveyard_flashback_disclosed_modes(&self, catalog: &Catalog, entry: &StackEntry) -> Vec<ModeId> {
        actions::graveyard_flashback::disclosed_modes(catalog, entry)
    }
    fn actions_prepared_cast_has_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, paid: &PaidCostReceipt) -> bool {
        actions::prepared_cast::has_binding(&actions::hosts::RuntimeCastingHost, state, catalog, entry, paid)
    }
    fn actions_has_route_bound_life_price(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition) -> bool {
        actions::has_route_bound_life_price(&actions::hosts::RuntimeCastingHost, state, catalog, entry, ability)
    }
    fn actions_validate_paid_activation_price(&self, state: &State, entry: &StackEntry, ability: &AbilityDefinition) -> Result<(), Error> {
        actions::validate_paid_activation_price(&actions::hosts::RuntimeCastingHost, state, entry, ability)
    }
    fn actions_harmonize_priced_spell(&self, definition: &CardDefinition, ability: &AbilityDefinition, tapped_creature: bool) -> Result<Box<AbilityDefinition>, Error> {
        Ok(Box::new(actions::harmonize::priced_spell(definition, ability, tapped_creature)?.into_owned()))
    }
    fn actions_paid_cost_validate_for(&self, paid: &PaidCostReceipt, costs: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), Error> {
        use crate::game::artifacts::PaidCostReceiptExt as _;
        paid.validate_for(costs)
    }
    fn actions_cast_permissions_priced_spell(&self, definition: &CardDefinition, ability: &AbilityDefinition, method: CastMethod) -> Result<Box<AbilityDefinition>, Error> {
        Ok(Box::new(crate::game::artifacts::cast_permissions::priced_spell(definition, ability, method)?.into_owned()))
    }
    fn actions_buyback_priced_ability(&self, schema_version: u16, definition: &CardDefinition, face: FaceState, ability: AbilityDefinition) -> Result<AbilityDefinition, Error> {
        let price = actions::buyback_price(schema_version, definition, face)
            .filter(|price| price.graveyard_resolution)
            .ok_or_else(|| scheduler::invalid_state("Paid Buyback has no exact printed price"))?;
        Ok(price.paid_ability(std::borrow::Cow::Owned(ability))?.into_owned())
    }
    fn actions_supported_sacrifice_or_mana<'a>(&self, costs: &'a np_card_program::artifacts::cost::CostSpec) -> Option<(&'a np_card_program::artifacts::cost::ObjectCost, ManaCost)> {
        actions::supported_sacrifice_or_mana(costs)
    }
    fn actions_printed_symbol_validate_receipt(&self, state: &State, action: &Event, paid: &PaidCostReceipt, costs: Option<&np_card_program::artifacts::cost::CostSpec>) -> Result<(), Error> {
        actions::printed_symbol::validate_receipt(state, action, paid, costs)
    }
    fn actions_validate_cast_method_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, printed_ability: &AbilityDefinition, origin: Zone) -> Result<(), Error> {
        actions::validate_cast_method_receipt(state, catalog, entry, printed_ability, origin)
    }
    fn actions_matches_damage_history_before(&self, state: &State, target_ref: ObjectRef, actor: SeatId, filter: DamageHistoryFilter, before: Option<EventId>) -> bool {
        actions::matches_damage_history_before(state, target_ref, actor, filter, before)
    }
    fn actions_validate_paid_ninjutsu_return(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, paid: &PaidCostReceipt, action_id: EventId) -> Result<(), Error> {
        actions::ninjutsu::validate_paid_ninjutsu_return(&actions::hosts::RuntimeCastingHost, state, catalog, entry, ability, paid, action_id).map(|_| ())
    }
    fn actions_validate_paid_splice(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, paid: &PaidCostReceipt, action_id: EventId) -> Result<(), Error> {
        actions::splice::validate_paid_splice(&actions::hosts::RuntimePaymentHost, state, catalog, entry, ability, paid, action_id)
    }
    fn actions_bound_group<'a>(&self, groups: &[DeclaredTargetGroup], targets: &'a [Target], group: TargetGroupId) -> Result<&'a [Target], Error> {
        actions::bound_group(groups, targets, group)
    }
    fn actions_commit_land_play(&self, state: &mut State, catalog: &Catalog, context: PriorityContext, announcement: LandAnnouncement, draft: ZoneDraft) -> Result<EventKind, Error> {
        let draft = draft.0.downcast::<events::ZoneDraft>().map(|b| *b).map_err(|_| scheduler::invalid_state("Invalid opaque ZoneDraft"))?;
        actions::commit_land_play(state, catalog, rt_priority_context(context), announcement, draft)
    }
    fn actions_sneak_is_cast(&self, entry: &StackEntry) -> bool { actions::sneak::is_cast(entry) }
    fn actions_sneak_resolution_options(&self, state: &State, entry: &StackEntry, source: ObjectRef) -> Result<ZoneOptions, Error> {
        actions::sneak::resolution_options(&actions::hosts::RuntimeCastingHost, state, entry, source)
    }
    fn actions_rebind_copy_groups_for_entry(&self, state: &State, catalog: &Catalog, controller: SeatId, ability: &AbilityDefinition, original: &StackEntry, choices_groups: &mut [DeclaredTargetGroup], replacements: &[Target]) -> Result<(), Error> {
        let parts = actions::bound_mode_parts_for_entry(ability, original)?;
        let mut start = 0usize;
        let mut group_start = 0usize;
        for part in parts {
            start += part.targets.len();
            let group_end = group_start + part.target_groups.len();
            let declarations = choices_groups.get_mut(group_start..group_end).ok_or_else(|| scheduler::invalid_state("copy lost its authored target group"))?;
            let end = start + declarations.iter().map(|row| usize::from(row.count)).sum::<usize>();
            let before = original.object.targets.get(start..end).ok_or_else(|| scheduler::invalid_state("copy lost its original target slice"))?;
            let after = replacements.get(start..end).ok_or_else(|| scheduler::invalid_state("copy lost its changed target slice"))?;
            actions::rebind_copy_groups(&actions::hosts::RuntimeTargetsHost, state, catalog, controller, part.target_groups, declarations, before, after)?;
            start = end;
            group_start = group_end;
        }
        Ok(())
    }
    fn actions_target_is_legal(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error> {
        actions::target_is_legal(state, catalog, RtTargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, requirement, target)
    }
    fn actions_child_cast_supports_declarations(&self, ability: &AbilityDefinition) -> bool { actions::child_cast::supports_declarations(ability) }
    fn actions_child_cast_supports_miracle_declarations(&self, ability: &AbilityDefinition) -> bool { actions::child_cast::supports_miracle_declarations(ability) }
    fn actions_suspend_hand_opportunity(&self, state: &State, catalog: &Catalog, actor: SeatId, context: PriorityContext, card: &Card, definition: &CardDefinition) -> Result<bool, Error> {
        actions::suspend_hand_opportunity(state, catalog, actor, rt_priority_context(context), card, definition)
    }
    fn actions_validate_suspend_action(&self, state: &State, catalog: &Catalog, source: ObjectRef, controller: SeatId, card_id: &str, action_event: EventId, trigger_cause: EventId) -> bool {
        actions::validate_suspend_action(&actions::hosts::RuntimeCastingHost, state, catalog, source, controller, card_id, action_event, trigger_cause)
    }
    fn actions_child_cast_action_propose(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, context: PriorityContext, limit: u32) -> Result<Option<Offer>, Error> {
        Ok(actions::child_cast::propose(state, catalog, actor, source, rt_priority_context(context), limit)?.map(|p| p.offer))
    }
    fn actions_resolution_spell_faces<'a>(&self, card: &'a CardDefinition) -> Vec<(FaceState, &'a AbilityDefinition, Option<ManaCost>)> {
        actions::child_cast::resolution_spell_faces(card)
    }
    fn actions_resolution_paid_spell_faces<'a>(&self, card: &'a CardDefinition) -> Vec<(FaceState, &'a AbilityDefinition, ManaCost, CastMethod)> {
        actions::child_cast::resolution_paid_spell_faces(card)
    }
    fn actions_runestone_symbols(&self, spell: &AbilityDefinition, method: CastMethod) -> Result<Vec<Option<PrintedSymbolPayment>>, Error> {
        actions::child_cast::runestone_symbols(&actions::hosts::RuntimeCastingHost, spell, method)
    }
    fn actions_matches_runestone_symbol(&self, offer: &Offer, symbol: Option<PrintedSymbolPayment>) -> bool {
        actions::child_cast::matches_runestone_symbol(&actions::hosts::RuntimeCastingHost, offer, symbol)
    }
    fn actions_child_cast_declared_offer(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, context: PriorityContext, limit: u32, mana: ChildMana) -> Result<Option<Offer>, Error> {
        actions::child_cast::declared_offer(state, catalog, actor, source, rt_priority_context(context), limit, mana)
    }
    fn actions_child_cast_selected(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, context: PriorityContext, limit: u32, mana: ChildMana, selection: &Selection) -> Result<Option<ChildProposal>, Error> {
        let cast_context = np_rules_actions_casting::host::PriorityContext { is_active_player: context.is_active_player, in_main_phase: context.in_main_phase, stack_is_empty: context.stack_is_empty };
        Ok(actions::child_cast::selected(&actions::hosts::RuntimeCastingHost, state, catalog, actor, source, cast_context, limit, mana, selection)?.map(child_proposal_from_rt))
    }
    fn actions_child_cast_propose(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, context: PriorityContext, limit: u32) -> Result<Option<ChildProposal>, Error> {
        Ok(actions::child_cast::propose(state, catalog, actor, source, rt_priority_context(context), limit)?.map(child_proposal_from_rt))
    }
    fn actions_child_cast_commit_and_get_action(&self, state: &mut State, catalog: &Catalog, actor: SeatId, context: PriorityContext, proposal: &ChildProposal, quote: &ChildQuote) -> Result<ActionOutcome, Error> {
        actions::child_cast::commit(state, catalog, actor, rt_priority_context(context), &rt_child_proposal(proposal), quote).map(action_outcome_from_rt)
    }
    fn actions_pending_land_to_flow(&self, pending: PendingLandPlay) -> Result<np_rules_scheduler_flows::host::PendingLandPlay, Error> {
        let rt_pending = pending.raw.downcast::<actions::PendingLandPlay>().map(|b| *b).map_err(|_| scheduler::invalid_state("Invalid PendingLandPlay"))?;
        Ok(np_rules_scheduler_flows::host::PendingLandPlay { announcement: rt_pending.announcement, continuation: rt_pending.continuation })
    }

    fn effects_validate_continuation(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<(), Error> {
        effects::validate_continuation(state, catalog, entry, cont)
    }
    fn effects_continuation_actor(&self, cont: &EffectContinuation) -> SeatId { cont.actor() }
    fn effects_resolve_next_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
        effects::resolve_next_instruction(state, catalog, entry).map(effect_progress_from_rt)
    }
    fn effects_resume_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, cont: EffectContinuation, selection: &Selection, grant: NativeDecisionReceipt) -> Result<EffectProgress, Error> {
        effects::resume_instruction(state, catalog, entry, cont, selection, &grant).map(effect_progress_from_rt)
    }
    fn effects_optional_effect_body<'a>(&self, catalog: &'a Catalog, cont: &EffectContinuation, entry: &StackEntry) -> Option<&'a [Operation]> {
        cont.optional_effect_body(catalog, entry)
    }
    fn effects_authorized_library_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt>, Error> {
        Ok(cont.authorized_library_prompt(state, catalog, entry, viewer)?.map(|p| AuthorizedLibraryPrompt { instruction: p.instruction, owner: p.owner, observed: p.observed.to_vec() }))
    }
    fn effects_authorized_private_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        Ok(cont.authorized_private_prompt(state, catalog, entry, viewer)?.map(|p| AuthorizedPrivatePrompt { owner: p.owner, operand: p.operand, ordered: p.ordered, observed: p.observed }))
    }
    fn effects_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt> {
        cont.tomb_prompt().map(|p| TombPrompt { title: p.title, prior: p.prior })
    }
    fn effects_held_zone_choice<'a>(&self, cont: &'a EffectContinuation) -> Option<&'a ZoneChoice> { cont.held_zone_choice() }
    fn effects_bounded_hand_cast_request(&self, cont: &EffectContinuation) -> Option<BoundedHandCastInfo> {
        cont.bounded_hand_cast_request().map(|r| BoundedHandCastInfo { origin: r.origin, limit: r.limit, authority: ChildAuthority::BoundedHand })
    }
    fn effects_bounded_hand_cast_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<Option<Vec<Offer>>, Error> {
        let Some(request) = cont.bounded_hand_cast_request() else { return Ok(None); };
        use crate::game::effects::BoundedHandCastRequestExt as _;
        effects::validate_continuation(state, catalog, entry, cont)?;
        request.offers(&effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry).map(Some)
    }
    fn effects_choice_slots(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<Vec<ChoiceSlot>, Error> {
        cont.choice_slots(state, catalog, entry)
    }
    fn effects_resolution_mana_request(&self, cont: &EffectContinuation) -> Option<ResolutionManaRequest> { cont.resolution_mana_request().cloned() }
    fn effects_pending_child_cast_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<Vec<Offer>, Error> {
        cont.pending_child_cast_offers(state, catalog, entry)
    }
    fn effects_quote_pending_child_cast(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, offer: &Offer, prefix: &Selection) -> Result<PaymentQuote, Error> {
        cont.quote_pending_child_cast(state, catalog, entry, offer, prefix).map(quote_from_rt)
    }
    fn effects_reconcile_linked_exile_departures(&self, catalog: &Catalog, state: &mut State) -> Result<LinkedReturnOutcome, Error> {
        Ok(match effects::linked_exile::reconcile_linked_exile_departures(catalog, state, None)? {
            RtLinkedReturnOutcome::None => LinkedReturnOutcome::None,
            RtLinkedReturnOutcome::Returned(a) => LinkedReturnOutcome::Returned(a),
            RtLinkedReturnOutcome::Awaiting { links, continuation } => LinkedReturnOutcome::Awaiting {
                links: links.into_iter().map(|k| LinkedReturnKey { source: k.source, lifetime: k.lifetime }).collect(),
                continuation,
            },
        })
    }
    fn effects_reconcile_earthbend_returns(&self, catalog: &Catalog, state: &mut State) -> Result<EarthbendReturnOutcome, Error> {
        Ok(match effects::earthbend::reconcile_earthbend_returns(catalog, state, None)? {
            RtEarthbendReturnOutcome::None => EarthbendReturnOutcome::None,
            RtEarthbendReturnOutcome::Returned(a) => EarthbendReturnOutcome::Returned(a),
            RtEarthbendReturnOutcome::Awaiting { marks, continuation } => EarthbendReturnOutcome::Awaiting { marks, continuation },
        })
    }
    fn effects_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        effects::designations::reconcile_static_ascend(catalog, state)
    }
    fn effects_day_night_advance(&self, state: &mut State, catalog: &Catalog, beginning: EventId, prior_number: u64, prior_active: SeatId) -> Result<(), Error> {
        effects::day_night::advance(&effects::host_rules::RuntimeEffectsRulesHost, state, catalog, beginning, prior_number, prior_active)
    }
    fn effects_expire_end_of_turn_control(&self, state: &mut State) -> Result<bool, Error> {
        let mut journal = std::mem::take(&mut state.control_effects);
        let result = effects::gain_control::expire_end_of_turn_control(&effects::host_permanents::RuntimeEffectsPermanentsHost, state, &mut journal);
        state.control_effects = journal;
        result
    }
    fn effects_untap_turn_attackers(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        effects::extra_combat::untap_turn_attackers(&effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog)
    }
    fn effects_spell_names_begin_resolution(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        effects::spell_names::begin_resolution(&effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry)
    }
    fn effects_spell_names_finish_resolution(&self, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        effects::spell_names::finish_resolution(state, entry)
    }
    fn effects_capture_departing_artifacts(&self, state: &mut State, catalog: &Catalog, seats: &[SeatId]) -> Result<BTreeMap<SeatId, u32>, Error> {
        effects::damage_recipient_tokens::capture_departing_artifacts(state, catalog, seats)
    }
    fn effects_split_second_granted_active(&self, state: &State, catalog: &Catalog) -> bool {
        let entries = super::stack(state);
        if entries.is_empty() { return false; }
        let mut rules = Vec::new();
        for card in state.battlefield() {
            if card.phased_out || card.face_down || state.synthetic_token_form(card.reference()).is_some() { continue; }
            let Some(definition) = catalog.card(&card.definition) else { continue; };
            for rule in definition.cast_static_rules() {
                if rule.kind == effects::cast_permissions::StaticCastRuleKind::SplitSecond {
                    rules.push(rule.bind(card.reference(), card.controller, card.tapped, String::new(), None, false, std::collections::BTreeSet::new()));
                }
            }
        }
        if rules.is_empty() { return false; }
        let stack_items: Vec<effects::cast_permissions::StackItemView> = entries
            .iter()
            .filter(|entry| entry.object.kind == super::StackKind::Spell)
            .map(|entry| {
                let face_down = entry.object.source.and_then(|source| state.object(source).ok()).is_some_and(|card| card.face_down);
                let spell = if face_down {
                    Some(effects::cast_permissions::SpellQueryView { face_down: true, ..effects::cast_permissions::SpellQueryView::default() })
                } else {
                    catalog.card(&entry.object.program.card).map(|def| effects::cast_permissions::SpellQueryView {
                        printed_name: def.name.clone(),
                        types: def.card_types.iter().copied().collect(),
                        subtypes: def.subtypes.iter().cloned().collect(),
                        ..effects::cast_permissions::SpellQueryView::default()
                    })
                };
                effects::cast_permissions::StackItemView { kind: effects::cast_permissions::StackItemKind::Spell, controller: entry.object.controller, object: entry.object.source, spell }
            })
            .collect();
        let world = effects::cast_permissions::CastRuleWorld { rules, ..effects::cast_permissions::CastRuleWorld::default() };
        effects::cast_permissions::split_second_granted_active(&world, &stack_items)
    }
    fn effects_authorize_stack_counter_target(&self, state: &State, resolving: &StackEntry, target: StackId) -> Result<(), Error> {
        effects::counter_followup::authorize_stack_counter_target(state, resolving, target)
    }
    fn effects_authorize_context_stack_counter_target(&self, state: &State, resolving: &StackEntry, target: StackId) -> Result<(), Error> {
        effects::counter_followup::authorize_context_stack_counter_target(state, resolving, target)
    }
    fn effects_validate_resolution_targets(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        effects::validate_resolution_targets(state, catalog, entry)
    }
    fn effects_validate_previous_result(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        effects::validate_previous_result(&effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry)
    }
    fn effects_legal_single_change(&self, state: &State, catalog: &Catalog, entry: &StackEntry, target: Target) -> Result<bool, Error> {
        effects::legal_single_change(&effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, &target)
    }
    fn effects_legal_stack_single_change(&self, state: &State, catalog: &Catalog, entry: &StackEntry, target: Target) -> Result<bool, Error> {
        effects::legal_stack_single_change(&effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, target)
    }
    fn effects_reflexive_trigger_parts<'a>(&self, body: &'a [Operation]) -> (Option<&'a [Operation]>, &'a [TargetRequirement], &'a [TargetGroup]) {
        let (ops, targets, groups) = effects::reflexive_trigger_parts(body);
        (Some(ops), targets, groups)
    }
    fn effects_validate_replacements(&self, state: &State, catalog: &Catalog, entry: &StackEntry, replacements: &[Target]) -> Result<Vec<DeclaredTargetGroup>, Error> {
        effects::validate_replacements(&effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, replacements)
    }
    fn effects_temporary_activation_validate_activation(&self, state: &State, catalog: &Catalog, entry: &StackEntry, id: &str) -> Result<(), Error> {
        effects::temporary_activation::validate_activation(state, catalog, entry, id)
    }
    fn effects_temporary_activation_validate_journal(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        effects::temporary_activation::validate_journal(state, catalog)
    }
    fn effects_temporary_activation_publish_copy(&self, catalog: &Catalog, state: &mut State, original: StackId, copy: StackId) -> Result<(), Error> {
        effects::temporary_activation::publish_copy(catalog, state, original, copy)
    }
    fn effects_temporary_activation_definition(&self, catalog: &Catalog, id: &str) -> Option<AbilityDefinition> {
        effects::temporary_activation::definition(catalog, id).cloned()
    }
    fn effects_granted_definition(&self, catalog: &Catalog, entry: &StackEntry) -> Option<AbilityDefinition> {
        effects::granted_definition(catalog, entry).cloned()
    }
    fn effects_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error> {
        effects::paid_verse_limit(state, entry)
    }
    fn effects_terminal_source_arrival(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<ZoneArrival>, Error> {
        effects::terminal_source_arrival(state, catalog, entry)
    }
    fn effects_uses_trigger_context(&self, ability: &AbilityDefinition) -> bool { effects::uses_trigger_context(ability) }
    fn effects_bounded_hand_cast_disclosed_equipped_parent(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, cause: Option<EventId>) -> bool {
        effects::bounded_hand_cast::disclosed_equipped_parent(state, catalog, entry, source, cause)
    }
    fn effects_cipher_disclosed_origin(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool {
        effects::cipher::disclosed_origin(state, catalog, entry, source)
    }
    fn effects_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool { effects::venture_wizard::is_room(catalog, entry) }
    fn effects_venture_wizard_disclosed_copy(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool {
        effects::venture_wizard::disclosed_copy(state, catalog, entry, source)
    }
    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool { effects::admission::is_hand_channel_damage_x(ability) }
    fn effects_spell_gift_fish_token(&self, ability: &AbilityDefinition) -> Option<String> {
        effects::spell_gift::fish_token(ability).map(ToOwned::to_owned)
    }
    fn effects_cause(&self, entry: &StackEntry) -> Option<EventId> { effects::cause(entry) }
    fn effects_extra_turn_beneficiary(&self, state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<Option<SeatId>, Error> {
        effects::extra_turn_beneficiary(&effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, path)
    }
    fn effects_authored_turn_operation<'a>(&self, catalog: &'a Catalog, entry: &'a StackEntry, path: &InstructionPath) -> Result<&'a Operation, Error> {
        effects::authored_turn_operation(&effects::host_core::RuntimeEffectsCoreHost, catalog, entry, path)
    }
    fn effects_turn_skip_request(&self, state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<Option<(Vec<SeatId>, SkippableBoundary, u32, TurnSkipScope)>, Error> {
        effects::turn_skip_request(&effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, path)
    }
    fn effects_is_opening_hand_battlefield_eligible(&self, state: &State, actor: SeatId, card: ObjectRef, sources: &[StaticPermissionSource]) -> bool {
        effects::static_permissions::is_opening_hand_battlefield_eligible(state, actor, card, &rt_static_sources(sources))
    }
    fn effects_visible_opening_hand_candidates_for_viewer(&self, state: &State, viewer: Viewer, seat: SeatId, sources: &[StaticPermissionSource]) -> Vec<ObjectRef> {
        effects::static_permissions::visible_opening_hand_candidates_for_viewer(state, viewer, seat, &rt_static_sources(sources))
    }
    fn effects_additional_land_plays_for_player(&self, state: &State, seat: SeatId, sources: &[StaticPermissionSource]) -> Result<u32, Error> {
        effects::static_permissions::additional_land_plays_for_player(state, seat, &rt_static_sources(sources))
    }
    fn effects_spell_grants_cascade_instances(&self, state: &State, cast: EventId, seat: SeatId, origin: Zone, facts: &CharacteristicFacts) -> usize {
        effects::spell_grants::cascade_instances(state, cast, seat, origin, facts)
    }
    fn effects_reveal_until_decode_remainder_order(&self, slot: &str, selection: &Selection, expected: &[ObjectRef]) -> Result<Vec<ObjectRef>, Error> {
        effects::reveal_until::decode_remainder_order(slot, selection, expected)
    }
    fn effects_may_play_own_discarded_land(&self, state: &State, printed: &CardDefinition, actor: SeatId, source: ObjectRef) -> bool {
        effects::static_permissions::may_play_own_discarded_land(state, printed, actor, source)
    }
    fn effects_can_play_land_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, candidate: ObjectRef, sources: &[StaticPermissionSource]) -> bool {
        effects::static_permissions::can_play_land_from_own_graveyard(state, catalog, actor, candidate, &rt_static_sources(sources))
    }
    fn effects_can_play_forest_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, candidate: ObjectRef) -> Result<bool, Error> {
        effects::action_permission_rules::can_play_forest_from_own_graveyard(state, catalog, actor, candidate)
    }
    fn effects_has_battlefield_top_library_land_action_permission(&self, state: &State, catalog: &Catalog, actor: SeatId) -> bool {
        effects::action_permission_rules::has_battlefield_top_library_land_action_permission(state, catalog, actor).unwrap_or(false)
    }
    fn effects_cipher_copy_creation_event(&self, state: &State, announcement: EventId, parent: StackId, actor: SeatId, original: ObjectRef, transient: ObjectRef) -> Option<EventId> {
        effects::cipher::copy_creation_event(state, announcement, parent, actor, original, transient)
    }
    fn effects_cipher_valid_child(&self, state: &State, catalog: &Catalog, announcement: EventId, parent: StackId, controller: SeatId, link: ExileLink, damage: EventId, source: ObjectRef) -> bool {
        effects::cipher::valid_child(state, catalog, announcement, parent, controller, link, damage, source)
    }
    fn effects_discover_authorized_exile_hit(&self, state: &State, parent: StackId, announcement: EventId, path: &InstructionPath, source: ObjectRef, limit: u32) -> Option<SeatId> {
        effects::discover::authorized_exile_hit(state, parent, announcement, path, source, limit)
    }
    fn effects_discover_validates_declared_settlement(&self, state: &State, parent: StackId, source: ObjectRef, limit: u32, committed: EventId) -> bool {
        effects::discover::validates_declared_settlement(state, parent, source, limit, committed)
    }
    fn effects_venture_wizard_was_free_cast_source(&self, state: &State, parent: StackId, announcement: EventId, source: ObjectRef) -> bool {
        effects::venture_wizard::was_free_cast_source(state, parent, announcement, source)
    }
    fn effects_venture_wizard_validate_free_cast(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> Result<(), Error> {
        effects::venture_wizard::validate_free_cast(state, catalog, entry, source)
    }
    fn effects_bounded_hand_cast_permits_child(&self, state: &State, catalog: &Catalog, op: &Operation, actor: SeatId, announcement: EventId, source: ObjectRef, origin: Zone, limit: u32, _authority: ChildAuthority) -> bool {
        effects::bounded_hand_cast::permits_child(state, catalog, op, actor, announcement, origin, limit, source)
    }

    fn scheduler_seals_child_reply(&self, state: &State, receipt: &NativeDecisionReceipt, actor: SeatId, slots: &[ChoiceSlot], selection: &Selection) -> bool {
        use scheduler::NativeDecisionReceiptExt as _;
        receipt.seals_child_reply(state, actor, slots, selection)
    }
    fn scheduler_latest_retarget_groups<'a>(&self, state: &'a State, stack: StackId) -> Option<&'a [DeclaredTargetGroup]> {
        scheduler::latest_retarget_groups(state, stack)
    }
    fn scheduler_validate_reply(&self, catalog: &Catalog, offer: &Offer, selection: &Selection, completeness: ReplyCompleteness) -> Result<(), Error> {
        let mode = match completeness {
            ReplyCompleteness::Prefix => RtReplyCompleteness::Prefix,
            ReplyCompleteness::Complete => RtReplyCompleteness::Complete,
        };
        scheduler::replies::validate_reply(catalog, offer, selection, mode)
    }
    fn scheduler_validate_public_announcement(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
        scheduler::placement::validate_public_announcement(catalog, state, entry)
    }
    fn scheduler_validate_trigger_declaration(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
        scheduler::placement::validate_trigger_declaration(catalog, state, entry)
    }
    fn scheduler_restored_targets_match(&self, catalog: &Catalog, state: &State, entry: &StackEntry, targets: &[Target]) -> bool {
        scheduler::placement::restored_target_matches(catalog, state, entry, targets)
    }
    fn scheduler_prepare_aura_spell_placement_valid(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<Option<bool>, Error> {
        let Some(enchant) = scheduler::execution::spell_aura_enchant(catalog, state, entry) else { return Ok(None); };
        Ok(Some(matches!(scheduler::execution::prepare_aura_spell_placement(catalog, state, entry, &enchant)?, crate::game::attachments::AuraEntryProgress::Attach(_))))
    }
}
