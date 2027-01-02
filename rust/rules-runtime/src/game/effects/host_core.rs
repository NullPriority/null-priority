//! Thin `EffectsBoardCallbacks` binding wiring `np-rules-host-effects-board`
//! back into `np-rules-native`.

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_card_program::artifacts::instruction::{
    EventObjectRef, Operation, ReanimateDelayedDeparture, TokenCleanup,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{AbilityDefinition, CardId, TargetRequirement};
use np_rules_effects_private::host::{
    LibrarySearchDecision as PrivLibrarySearchDecision,
    StaticPermissionSource as PrivStaticPermissionSource,
};
use np_rules_events_domains::counters::ResolvedCounterLeg;
use np_rules_events_domains::damage::DamageProgress;
use np_rules_events_departures::events::destruction_regeneration::DestructionProgress;
use np_rules_events_zones::events::zone::ZoneProgress;
use np_rules_host_effects_board::callbacks::EffectsBoardCallbacks;
use np_rules_host_effects_board::types::{
    AdmittedInstruction, BoundAbilityBody, EffectDecision as BEffectDecision,
    EffectProgress as BEffectProgress, InstructionOutcome as BInstructionOutcome,
    PaymentQuote as BPaymentQuote, QuoteDomainUpdate as BQuoteDomainUpdate,
    QuotedSlotDomain as BQuotedSlotDomain, ResolutionPaymentAnswer as BResolutionPaymentAnswer,
    TargetContext as BTargetContext,
};
use np_rules_host_effects_board::EffectsBoardAdapter;
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::{EffectContinuation, PendingInstruction};
use np_rules_state_data::events::damage::{ReplacementChoice, ReplacementSelection};
use np_rules_state_data::events::departures::PaidDepartureKind;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId, TriggerSpec};
use np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind;
use np_rules_state_data::scheduler::{ExtraCombatScheduleKind, NativeDecisionReceipt, StackEntry, TurnGrantSource};
use np_rules_state_data::state::{ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::game::ext_prelude::*;
use crate::game::{actions, combat, events, layers, scheduler};
use super::{
    EffectDecision, EffectProgress, InstructionOutcome, conditional_counter, delayed,
    delayed_schedule, discard_hands, discover, draws, library, lone_blocker, spell_names,
    static_permissions,
};

#[derive(Copy, Clone, Debug, Default)]
pub(crate) struct RuntimeEffectsBoardCallbacks;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsCoreHost: EffectsBoardAdapter<RuntimeEffectsBoardCallbacks> =
    EffectsBoardAdapter(RuntimeEffectsBoardCallbacks);

pub(super) fn from_board_progress(p: BEffectProgress) -> EffectProgress {
    let map_o = |o: BInstructionOutcome| match o {
        BInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        BInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        BInstructionOutcome::Applied => InstructionOutcome::Applied,
        BInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        BInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    match p {
        BEffectProgress::Complete(o) => EffectProgress::Complete(map_o(o)),
        BEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt { outcome: map_o(outcome), receipt }
        }
        BEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub(super) fn to_board_progress(p: EffectProgress) -> BEffectProgress {
    let map_o = |o: InstructionOutcome| match o {
        InstructionOutcome::TargetLoses(s) => BInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => BInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => BInstructionOutcome::Applied,
        InstructionOutcome::Skipped => BInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => BInstructionOutcome::Exhausted,
    };
    match p {
        EffectProgress::Complete(o) => BEffectProgress::Complete(map_o(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            BEffectProgress::CompleteWithReceipt { outcome: map_o(outcome), receipt }
        }
        EffectProgress::Pending(d) => BEffectProgress::Pending(BEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

fn to_rt_target_ctx(ctx: BTargetContext) -> actions::TargetContext {
    actions::TargetContext { actor: ctx.actor, source: ctx.source, source_stack: ctx.source_stack }
}

impl EffectsBoardCallbacks for RuntimeEffectsBoardCallbacks {
    type StateHost = crate::game::state::runtime_host::RuntimeStateHost;
    type LayerHost = layers::runtime_host::RuntimeLayerHost;
    type CombatHost = combat::runtime_host::RuntimeCombatHost;
    type EventsCoreHost = np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks>;
    type EventsDomainsHost = np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks>;
    type EventsOccurrencesHost = np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks>;
    type EventsZonesHost = np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks>;
    type EventsDeparturesHost = np_rules_host_events::EventsAdapter<events::host_core::RuntimeEventsCallbacks>;

    fn state_host(&self) -> &Self::StateHost { &crate::game::state::runtime_host::RuntimeStateHost }
    fn layer_host(&self) -> &Self::LayerHost { &layers::runtime_host::RuntimeLayerHost }
    fn combat_host(&self) -> &Self::CombatHost { &combat::runtime_host::RuntimeCombatHost }
    fn events_core_host(&self) -> &Self::EventsCoreHost { &events::host_core::RuntimeEventsCoreHost }
    fn events_domains_host(&self) -> &Self::EventsDomainsHost { &events::host_domains::RuntimeEventsDomainsHost }
    fn events_occurrences_host(&self) -> &Self::EventsOccurrencesHost { &events::host_occurrences::RuntimeEventOccurrencesHost }
    fn events_zones_host(&self) -> &Self::EventsZonesHost { &events::host_zones::RuntimeEventsZonesHost }
    fn events_departures_host(&self) -> &Self::EventsDeparturesHost { &events::host_zones::RuntimeEventsZonesHost }

    // --- Actions ---
    fn actions_bind_copy_announced_target(&self, requirement: &TargetRequirement, x: u32) -> TargetRequirement {
        actions::bind_copy_announced_target(requirement, x)
    }
    fn actions_bound_ability_body<'a>(&self, ability: &'a AbilityDefinition, paid: Option<&PaidCostReceipt>) -> Result<BoundAbilityBody<'a>, Error> {
        let p = actions::bound_ability_body(ability, paid)?;
        Ok(BoundAbilityBody { targets: p.targets, target_groups: p.target_groups, instructions: p.instructions, mode: p.mode })
    }
    fn actions_bound_group<'a>(&self, declared: &[DeclaredTargetGroup], targets: &'a [Target], wanted: TargetGroupId) -> Result<&'a [Target], Error> {
        actions::bound_group(declared, targets, wanted)
    }
    fn actions_bound_mode_parts_for_entry<'a>(&self, ability: &'a AbilityDefinition, entry: &StackEntry) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
        Ok(actions::bound_mode_parts_for_entry(ability, entry)?.into_iter().map(|p| BoundAbilityBody { targets: p.targets, target_groups: p.target_groups, instructions: p.instructions, mode: p.mode }).collect())
    }
    fn actions_commit_resolution_mana(&self, state: &mut State, catalog: &Catalog, request: &ResolutionManaRequest, selection: &Selection) -> Result<BResolutionPaymentAnswer, Error> {
        Ok(match actions::commit_resolution_mana(state, catalog, request, selection)? {
            actions::ResolutionPaymentAnswer::Declined => BResolutionPaymentAnswer::Declined,
            actions::ResolutionPaymentAnswer::Paid(pool) => BResolutionPaymentAnswer::Paid(pool),
        })
    }
    fn actions_legal_target_candidates(&self, state: &State, catalog: &Catalog, context: BTargetContext, requirement: &TargetRequirement) -> Result<Vec<Target>, Error> {
        actions::legal_target_candidates(state, catalog, to_rt_target_ctx(context), requirement)
    }
    fn actions_rebind_copy_groups(&self, state: &State, catalog: &Catalog, actor: SeatId, authored: &[np_card_program::artifacts::action_targets::TargetGroup], declared: &mut [DeclaredTargetGroup], original: &[Target], copied: &[Target]) -> Result<(), Error> {
        np_rules_actions_targets::actions::grouped_targets::rebind_copy_groups(&crate::game::actions::hosts::RuntimeTargetsHost, state, catalog, actor, authored, declared, original, copied)
    }
    fn actions_resolution_mana_quote(&self, state: &State, catalog: &Catalog, request: &ResolutionManaRequest, prefix: &Selection) -> Result<BPaymentQuote, Error> {
        let q = actions::resolution_mana_quote(state, catalog, request, prefix)?;
        Ok(BPaymentQuote {
            next: q.next,
            can_finish: q.can_finish,
            price: q.price,
            updates: q.updates.into_iter().map(|u| BQuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    actions::QuotedSlotDomain::Unchanged => BQuotedSlotDomain::Unchanged,
                    actions::QuotedSlotDomain::Inactive => BQuotedSlotDomain::Inactive,
                    actions::QuotedSlotDomain::Constrained { min, max, options } => BQuotedSlotDomain::Constrained { min, max, options },
                },
            }).collect(),
        })
    }
    fn actions_resolution_mana_slots(&self, state: &State, catalog: &Catalog, request: &ResolutionManaRequest) -> Result<Vec<ChoiceSlot>, Error> {
        actions::resolution_mana_slots(state, catalog, request)
    }
    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool {
        np_rules_actions_casting::cast_paths::paid_mana_counter_prohibition(&crate::game::actions::hosts::RuntimeCastingHost, state, entry)
    }
    fn actions_sealed_counter_prohibition(&self, entry: &StackEntry) -> bool {
        actions::sealed_counter_prohibition(entry)
    }
    fn actions_spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)> {
        actions::spell_mana_spent(entry)
    }
    fn actions_target_is_legal(&self, state: &State, catalog: &Catalog, context: BTargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error> {
        actions::target_is_legal(state, catalog, to_rt_target_ctx(context), requirement, target)
    }
    fn actions_validate_stack_declaration(&self, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition) -> Result<usize, Error> {
        np_rules_actions_targets::actions::modal_targets::validate_stack_declaration(&crate::game::actions::hosts::RuntimeTargetsHost, catalog, entry, ability)
    }
    fn actions_validate_stack_declaration_with_x(&self, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, x: Option<u32>) -> Result<usize, Error> {
        np_rules_actions_targets::actions::modal_targets::validate_stack_declaration_with_x(&crate::game::actions::hosts::RuntimeTargetsHost, catalog, entry, ability, x)
    }

    // --- Scheduler ---
    fn scheduler_announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32> {
        scheduler::copied_choices::announced_x(catalog, state, entry)
    }
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId> { scheduler::apnap_order(state) }
    fn scheduler_change_single_target(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, original: StackId, previous: Target, replacement: Target, any_stack_item: bool) -> Result<(), Error> {
        scheduler::change_single_target(state, catalog, entry, original, previous, replacement, any_stack_item)
    }
    fn scheduler_change_stack_targets(&self, state: &mut State, catalog: &Catalog, resolver: &StackEntry, original: StackId, replacements: Vec<Target>) -> Result<bool, Error> {
        scheduler::change_stack_targets(state, catalog, resolver, original, replacements)
    }
    fn scheduler_copy_stack_item_during_resolution(&self, catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>) -> Result<Option<StackId>, Error> {
        scheduler::copy_stack_item_during_resolution(catalog, state, parent, original, targets)
    }
    fn scheduler_counter_context_stack(&self, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
        scheduler::counter_context_stack(catalog, state, resolving, target)
    }
    fn scheduler_counter_stack(&self, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
        scheduler::counter_stack(catalog, state, resolving, target)
    }
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot {
        scheduler::damage_replacement_slot(choice)
    }
    fn scheduler_decode_damage_replacement(&self, choice: &ReplacementChoice, selection: &Selection) -> Result<ReplacementSelection, Error> {
        scheduler::decode_damage_replacement(choice, selection)
    }
    fn scheduler_decode_selection_cards(&self, selection: &Selection, candidates: &[ObjectRef], min: usize, max: usize) -> Result<Vec<ObjectRef>, Error> {
        np_rules_scheduler_core::scheduler::replies::decode_selection_cards(selection, candidates, min, max)
    }
    fn scheduler_decode_zone_choice(&self, choice: &ZoneChoice, reply: &Selection) -> Result<ZoneSelection, Error> {
        scheduler::decode_zone_choice(choice, reply)
    }
    fn scheduler_expected_source_cost(&self, ability: &AbilityDefinition) -> Result<Option<(Zone, PaidDepartureKind)>, Error> {
        scheduler::expected_source_cost(ability)
    }
    fn scheduler_is_first_combat_phase_of_turn(&self, state: &State, turn_num: u64, active: SeatId) -> bool {
        scheduler::is_first_combat_phase_of_turn(state, turn_num, active)
    }
    fn scheduler_latest_retarget_groups<'a>(&self, state: &'a State, stack_id: StackId) -> Option<&'a [DeclaredTargetGroup]> {
        scheduler::latest_retarget_groups(state, stack_id)
    }
    fn scheduler_original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
        scheduler::original_source_transform_cause(state, entry)
    }
    fn scheduler_original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
        scheduler::placement::original_trigger_cause(state, entry)
    }
    fn scheduler_schedule_copy_token_cleanup(&self, state: &mut State, token: ObjectRef, controller: SeatId, due_turn: u64, kind: DelayedCleanupKind, source: Option<TurnGrantSource>) -> Result<u64, Error> {
        use np_rules_scheduler_flows::turn_agenda::ScheduledEndCleanupQueueExt as _;
        let live: std::collections::BTreeSet<SeatId> = state.live_seats().collect();
        state.scheduler.end_cleanups.schedule(token, controller, due_turn, kind, source, |s| live.contains(&s))
    }
    fn scheduler_schedule_extra_combat(&self, catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath, kind: ExtraCombatScheduleKind) -> Result<(), Error> {
        np_rules_scheduler_flows::phase_insertion::schedule_extra_combat(&scheduler::flows_host::RuntimeSchedulerFlowsHost, catalog, state, entry, path, kind)
    }
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry] { scheduler::stack(state) }
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        scheduler::zone_choice_slot(choice)
    }
    fn scheduler_seal_tomb_reply(&self, receipt: NativeDecisionReceipt, state: &mut State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<(), Error> {
        receipt.seal_tomb_reply(state, entry, path, selected)
    }
    fn scheduler_seal_effect_objects(&self, grant: NativeDecisionReceipt, state: &mut State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<NativeDecisionReceipt, Error> {
        grant.seal_effect_objects(state, entry, path, selected)
    }
    fn scheduler_committed_effect_objects_event(&self, grant: &NativeDecisionReceipt, state: &State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<EventId, Error> {
        grant.committed_effect_objects_event(state, entry, path, selected)
    }
    fn scheduler_validate_effect_objects(&self, grant: &NativeDecisionReceipt, state: &State, entry: &StackEntry, path: &InstructionPath, selected: &[ObjectRef]) -> Result<(), Error> {
        grant.validate_effect_objects(state, entry, path, selected)
    }
    fn scheduler_seal_optional_effect(&self, grant: NativeDecisionReceipt, state: &mut State, entry: &StackEntry, path: &InstructionPath) -> Result<NativeDecisionReceipt, Error> {
        grant.seal_optional_effect(state, entry, path)
    }
    fn scheduler_validate_optional_effect(&self, grant: &NativeDecisionReceipt, state: &State, entry: &StackEntry, path: &InstructionPath) -> Result<(), Error> {
        grant.validate_optional_effect(state, entry, path)
    }

    // --- Effects runtime hooks ---
    fn eff_pending_instruction_actor(&self, pending: &PendingInstruction) -> SeatId {
        match pending {
            PendingInstruction::Damage { continuation } | PendingInstruction::DamageThenReanimate { continuation, .. } => continuation.choice().actor,
            PendingInstruction::Zone { continuation } | PendingInstruction::RevealedEntry { continuation, .. } | PendingInstruction::ExploitZone { continuation, .. } | PendingInstruction::GraveyardReturnZone { continuation } | PendingInstruction::GraveyardReturnDrawZone { continuation, .. } | PendingInstruction::ChampionMove { continuation, .. } => continuation.choice().actor,
            PendingInstruction::RecycleGraveyards { request } => request.continuation.choice().actor,
            PendingInstruction::Private { request } => request.actor(),
            PendingInstruction::PrivateMove { request } => request.choice().actor,
            PendingInstruction::Apnap { request } => request.actor(),
            PendingInstruction::ApnapMove { request } => request.actor(),
            PendingInstruction::Tomb { request } => request.actor(),
            PendingInstruction::Throne { request } => request.actor(),
            PendingInstruction::CommittedSacrifice { request } => request.actor(),
            PendingInstruction::DiscardHandsMove { request } => request.actor(),
            PendingInstruction::OptionalHandRedraw { request } => request.actor(),
            PendingInstruction::DiscardDrawUpTo { request } => request.actor(),
            PendingInstruction::HandInspection { request } => request.actor(),
            PendingInstruction::HandInspectionMove { request } => request.actor(),
            PendingInstruction::TargetLibraryInspection { request } => request.actor(),
            PendingInstruction::TargetLibraryInspectionMove { request } => request.actor(),
            PendingInstruction::Draw { request } => request.actor(),
            PendingInstruction::SeatDrawOffer { seat } => *seat,
            PendingInstruction::Echo { request } | PendingInstruction::CounterPayment { request } | PendingInstruction::CumulativeUpkeep { request } | PendingInstruction::Extort { request } => request.payer,
            PendingInstruction::ModularTransfer { actor, .. } | PendingInstruction::GraftTransfer { actor, .. } => *actor,
            PendingInstruction::CumulativeUpkeepLife { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepAddMana { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepUnits { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepObjects { request } => request.actor(),
            PendingInstruction::OptionalMana { request } => request.actor(),
            PendingInstruction::OptionalPayment { request } => request.actor(),
            PendingInstruction::ChooseMana { request } => request.actor(),
            PendingInstruction::ChooseOption { request } => request.actor(),
            PendingInstruction::PublicLibraryPiles { request } => request.actor(),
            PendingInstruction::CopyRetarget { request } => request.actor(),
            PendingInstruction::CreatureType { request } => request.actor(),
            PendingInstruction::BasicLandType { request } => request.actor(),
            PendingInstruction::Exploit { request } => request.actor(),
            PendingInstruction::ChooseGraveyardOpponent { request } => request.actor(),
            PendingInstruction::ChooseGraveyardReturn { request } => request.actor(),
            PendingInstruction::Proliferate { request } => request.actor(),
            PendingInstruction::ReturnKeywordCounterChoice { request } => request.actor,
            PendingInstruction::AdjustTargetCounterKinds { request } => request.actor,
            PendingInstruction::TimeTravel { request } => request.actor(),
            PendingInstruction::RemoveCounters { request } => request.actor(),
            PendingInstruction::ChooseUntapLands { request } => request.actor(),
            PendingInstruction::DungeonCreatureUntap { request } => request.actor(),
            PendingInstruction::RevealColoredHand { request } => request.actor(),
            PendingInstruction::SearchNamed { request } => request.actor(),
            PendingInstruction::SearchDepartedName { request } => request.actor(),
            PendingInstruction::SearchPartition { request } => request.actor(),
            PendingInstruction::Clash { request } => request.actor(),
            PendingInstruction::RingBearerChoice { request } => request.actor(),
            PendingInstruction::VentureRoomChoice { request } => request.actor(),
            PendingInstruction::Connive { actor, .. } | PendingInstruction::FaceDownChoice { actor, .. } | PendingInstruction::ManifestDread { actor, .. } | PendingInstruction::AmassArmy { actor, .. } | PendingInstruction::BolsterTie { actor, .. } | PendingInstruction::PopulateChoice { actor, .. } => *actor,
            PendingInstruction::ChooseDamageSource { request } => request.actor(),
            PendingInstruction::ChooseExiledForPlay { request } => request.actor(),
            PendingInstruction::DestroyAllReplacement { continuation, .. } => continuation.choice().actor,
            PendingInstruction::BoundedHandCast { request } => request.actor(),
            PendingInstruction::CastTargetedGraveyard { request } => request.actor(),
            PendingInstruction::DiscoverMove { request } => request.zone.choice().actor,
            PendingInstruction::Discover { request } => request.actor(),
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.actor(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.actor(),
            PendingInstruction::Soulbond { request } => request.actor(),
            PendingInstruction::Champion { request } => request.actor(),
            PendingInstruction::CipherEncode { request } => request.actor,
            PendingInstruction::CipherCopy { request } => request.actor,
            PendingInstruction::CipherMove { request } => request.continuation.choice().actor,
            PendingInstruction::ChooseAttackingTokenDestinations { request } => request.actor(),
            PendingInstruction::ControlledAttachmentSet { request } => request.actor(),
            PendingInstruction::PutGraveyardTargetsInLibrary { request } => request.actor(),
            PendingInstruction::AuraReturn { request } => request.actor(),
            PendingInstruction::RevealedAura { choice, .. } => choice.controller,
            PendingInstruction::Optional { request } => request.actor(),
            PendingInstruction::Library { request } => request.actor(),
            PendingInstruction::MadnessCast { .. } | PendingInstruction::WizardCast { .. } | PendingInstruction::EffectMana => {
                unreachable!("pending_instruction_actor requires a stack frame for controller-owned pending instructions")
            }
        }
    }
    fn eff_pending_instruction_owned_path(&self, pending: &PendingInstruction) -> Option<InstructionPath> {
        pending.owned_path().cloned()
    }
    fn eff_continuation_actor(&self, continuation: &EffectContinuation) -> SeatId {
        continuation.actor()
    }
    fn eff_commit_counter_legs(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, legs: Vec<ResolvedCounterLeg>) -> Result<bool, Error> {
        super::commit_counter_legs(state, catalog, entry, legs)
    }
    fn eff_create_token_for(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, count: u32, recipient: Option<&RecipientRef>, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>) -> Result<BEffectProgress, Error> {
        super::create_token_for(state, catalog, entry, token, count, recipient, tapped, attacking, cleanup).map(to_board_progress)
    }
    fn eff_current_instruction<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<AdmittedInstruction<'a>>, Error> {
        Ok(super::current_instruction(catalog, entry)?.map(|a| AdmittedInstruction {
            mode: entry.paid_cost.as_ref().and_then(|r| r.declaration.mode),
            path: a.path,
            operation: a.operation,
            body: a.body,
        }))
    }
    fn eff_enqueue_reflexive_after(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, committed_cause: Option<EventId>) -> Result<bool, Error> {
        super::enqueue_reflexive_after(state, catalog, entry, operation, committed_cause)
    }
    fn eff_execute_child_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<BEffectProgress, Error> {
        let path = InstructionPath::flat(entry.instruction).ok_or_else(|| super::invalid_state("invalid instruction path root"))?;
        let p = np_rules_effects_dispatch::exec::execute_instruction(&super::host_dispatch::RuntimeEffectsDispatchHost, state, catalog, entry, operation, &path)?;
        Ok(match p {
            np_rules_effects_dispatch::EffectProgress::Complete(o) => BEffectProgress::Complete(map_disp_outcome(o)),
            np_rules_effects_dispatch::EffectProgress::CompleteWithReceipt { outcome, receipt } => BEffectProgress::CompleteWithReceipt { outcome: map_disp_outcome(outcome), receipt },
            np_rules_effects_dispatch::EffectProgress::Pending(d) => BEffectProgress::Pending(BEffectDecision { actor: d.continuation.actor(), continuation: d.continuation }),
        })
    }
    fn eff_execute_v4_path(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath) -> Result<BEffectProgress, Error> {
        super::execute_v4_path(state, catalog, entry, path).map(to_board_progress)
    }
    fn eff_finish_damage(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, progress: DamageProgress) -> Result<BEffectProgress, Error> {
        super::finish_damage(state, catalog, entry, progress).map(to_board_progress)
    }
    fn eff_finish_sweep_destruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, progress: DestructionProgress) -> Result<BEffectProgress, Error> {
        super::finish_sweep_destruction(state, catalog, entry, path, progress).map(to_board_progress)
    }
    fn eff_finish_zone_change(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, progress: ZoneProgress) -> Result<BEffectProgress, Error> {
        super::finish_zone_change(state, catalog, entry, path, progress).map(to_board_progress)
    }
    fn eff_finish_zone_change_with_attachment(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, progress: ZoneProgress, attachment: Option<np_rules_combat::attachments::PreparedAuraAttachment>) -> Result<BEffectProgress, Error> {
        super::finish_zone_change_with_attachment(state, catalog, entry, path, progress, attachment.as_ref()).map(to_board_progress)
    }
    fn eff_has_terminal_source_move(&self, tail: &[Operation]) -> bool { super::has_terminal_source_move(tail) }
    fn eff_instruction_target_bindings<'a>(&self, catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error> {
        super::instruction_target_bindings(catalog, ability, entry)
    }
    fn eff_movement_proposals(&self, state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, target: Option<Target>) -> Result<Vec<ZoneProposal>, Error> {
        super::movement_proposals(state, catalog, entry, operation, target)
    }
    fn eff_next_operation<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a Operation>, Error> {
        super::next_operation(catalog, entry)
    }
    fn eff_ordinary_zone_options(&self, state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, proposals: &[ZoneProposal]) -> Result<ZoneOptions, Error> {
        super::ordinary_zone_options(state, catalog, entry, operation, proposals)
    }
    fn eff_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error> {
        super::paid_verse_limit(state, entry)
    }
    fn eff_publish_draws_to(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32) -> Result<(), Error> {
        super::publish_draws_to(state, catalog, entry, seat, amount)
    }
    fn eff_reflexive_operation_at<'a>(&self, entry: &'a StackEntry, path: &InstructionPath) -> Result<&'a Operation, Error> {
        super::reflexive_operation_at(entry, path)
    }
    fn eff_resolution_ability<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error> {
        super::resolution_ability(catalog, entry)
    }
    fn eff_resolve_live_event_object(&self, state: &State, entry: &StackEntry, reference: EventObjectRef, purpose: &str) -> Result<Option<ObjectRef>, Error> {
        super::resolve_live_event_object(state, entry, reference, purpose)
    }
    fn eff_single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error> {
        super::single_declared_target_group_len(entry)
    }
    fn eff_source_sacrifice_search_payload(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        super::source_sacrifice_search_payload(state, catalog, entry)
    }
    fn eff_start_zone_change(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, target: Option<Target>, path: &InstructionPath) -> Result<BEffectProgress, Error> {
        super::start_zone_change(state, catalog, entry, operation, target, path).map(to_board_progress)
    }
    fn eff_target_bindings<'a>(&self, catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error> {
        super::target_bindings(catalog, ability, entry)
    }
    fn eff_validate_resolution_targets(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        super::validate_resolution_targets(state, catalog, entry)
    }
    fn eff_bestow_resolution_target(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<TargetRequirement>, Error> {
        np_rules_effects_dispatch::targets::bestow_resolution_target(&super::host_dispatch::RuntimeEffectsDispatchHost, state, catalog, entry)
    }
    fn eff_grouped_player_hit(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
        np_rules_effects_rules::player_hit::grouped_player_hit(state, entry, |s, ev, ctrl, rec| {
            events::controlled_player_hit(s, ev, ctrl, rec).map_err(|e| super::effect_error(entry, e))
        })
    }
    fn eff_player_hit(&self, state: &State, entry: &StackEntry, self_combat: bool) -> Result<(ObjectRef, SeatId), Error> {
        np_rules_effects_rules::player_hit::player_hit(state, entry, self_combat)
    }
    fn eff_static_uncounterable(&self, state: &State, catalog: &Catalog, target_entry: &StackEntry) -> Result<bool, Error> {
        use super::cast_permissions::{CastRuleWorld, SpellQueryView, StackItemKind, StackItemView, StaticCastRuleKind, StaticCastRuleSpecRuntime, stack_uncounterable_query};
        use np_rules_state_data::scheduler::StackKind;
        let mut rules = Vec::new();
        for card in state.battlefield() {
            if card.phased_out || card.face_down || state.synthetic_token_form(card.reference()).is_some() { continue; }
            let Some(def) = catalog.card(&card.definition) else { continue; };
            for spec in def.cast_static_rules() {
                if spec.kind != StaticCastRuleKind::Uncounterable { continue; }
                rules.push(spec.bind(card.reference(), card.controller, card.tapped, String::new(), None, false, std::collections::BTreeSet::new()));
            }
        }
        if rules.is_empty() { return Ok(false); }
        let kind = match target_entry.object.kind { StackKind::Spell => StackItemKind::Spell, _ => StackItemKind::Ability };
        let spell = match (target_entry.object.kind, target_entry.object.source) {
            (StackKind::Spell, Some(src)) => {
                let Some(facts) = layers::current_characteristics(state, catalog, src)? else { return Ok(false); };
                Some(SpellQueryView { printed_name: facts.name, types: facts.types.into_iter().collect(), subtypes: facts.subtypes.into_iter().collect(), colors: facts.colors.into_iter().collect(), legendary: facts.legendary, base_mana_value: facts.mana_value.unwrap_or(0), effective_power: facts.power, ..SpellQueryView::default() })
            }
            _ => None,
        };
        let active_seats = state.players().iter().filter(|p| p.in_game).map(|p| p.id).collect();
        let world = CastRuleWorld { rules, active_seats, active_player: state.scheduler.turn.active, step: state.scheduler.turn.step, ..CastRuleWorld::default() };
        Ok(stack_uncounterable_query(&world, &StackItemView { kind, controller: target_entry.object.controller, object: target_entry.object.source, spell }))
    }
    // --- Non-board sibling effect crates ---
    fn sib_conditional_counter_begin_dynamic(&self, state: &State, entry: &StackEntry, slot: usize, generic_amount: u32) -> Result<BEffectProgress, Error> {
        conditional_counter::begin_dynamic(state, entry, slot, generic_amount)
            .map(super::host_rules::to_rt_effect_progress)
            .map(|r| r.map(to_board_progress))?
    }
    fn sib_conditional_counter_result_due(&self, state: &State, entry: &StackEntry, price: u32, paid_only: bool) -> bool {
        conditional_counter::result_due(state, entry, price, paid_only)
    }
    fn sib_delayed_schedule_cleanup_for_kind(&self, state: &mut State, catalog: &Catalog, controller: SeatId, objects: &[ObjectRef], kind: DelayedCleanupKind, cause: EventId, spec: Option<TriggerSpec>) -> Result<np_rules_effects_core::host::ScheduledCleanup, EventError> {
        use np_rules_effects_permissions::delayed::{CleanupBoundary as RCB, DelayedCleanupKind as RDK};
        let rt_kind = match kind {
            DelayedCleanupKind::DashReturnToHand => RDK::DashReturnToHandAtEndStep,
            DelayedCleanupKind::BlitzSacrifice => RDK::BlitzSacrificeAtEndStep,
            DelayedCleanupKind::WarpExile => RDK::WarpExileAtEndStep,
            DelayedCleanupKind::TokenSacrificeAtEndStep => RDK::TokenSacrificeAtEndStep,
            DelayedCleanupKind::TokenExileAtEndStep => RDK::TokenExileAtEndStep,
            DelayedCleanupKind::TokenExileAtEndOfCombat => RDK::TokenExileAtEndOfCombat,
            DelayedCleanupKind::TokenSacrificeAtEndOfCombat => RDK::TokenSacrificeAtEndOfCombat,
        };
        let s = delayed::schedule_cleanup_for_kind(state, catalog, controller, objects, rt_kind, cause, spec)?;
        Ok(np_rules_effects_core::host::ScheduledCleanup {
            kind,
            boundary: match s.boundary { RCB::EndStep { .. } | RCB::EndOfCombat { .. } | RCB::NextOwnUpkeep { .. } => np_rules_effects_core::host::CleanupBoundary::EndStep },
            controller: s.controller,
            objects: s.objects,
            cause: s.cause,
            scheduled_trigger: s.scheduled_trigger,
        })
    }
    fn sib_delayed_schedule_token_cleanup(&self, state: &mut State, catalog: &Catalog, actor: SeatId, created: &[ObjectRef], cleanup: TokenCleanup, cause: EventId, spec: Option<TriggerSpec>) -> Result<(), Error> {
        delayed::schedule_token_cleanup(state, catalog, actor, created, cleanup, cause, spec).map(|_| ()).map_err(Into::into)
    }
    fn sib_delayed_schedule_register_reanimation_departure(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, arrival: &ZoneArrival, departure: &ReanimateDelayedDeparture) -> Result<(), Error> {
        delayed_schedule::register_reanimation_departure(&super::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, path, arrival, departure)
    }
    fn sib_discard_hands_optional_finish_damage(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, progress: DamageProgress) -> Result<BEffectProgress, Error> {
        let lp = match progress {
            DamageProgress::Complete(d) => np_rules_effects_library::host::DamageProgress::Complete(np_rules_effects_library::host::DamageDraft(std::sync::Arc::new(d))),
            DamageProgress::Awaiting(c) => np_rules_effects_library::host::DamageProgress::Awaiting(c),
        };
        discard_hands::optional::finish_damage(state, catalog, entry, path, lp).map(to_board_progress)
    }
    fn sib_discover_shuffle_then_discover(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, object: ObjectRef, owner: SeatId, limit: u32) -> Result<BEffectProgress, Error> {
        discover::shuffle_then_discover(state, catalog, entry, path, object, owner, limit).map(to_board_progress)
    }
    fn sib_draws_apnap_plan(&self, state: &State, seats: &[SeatId], amount: u32) -> Result<Vec<(SeatId, u32)>, Error> {
        draws::apnap_plan(state, seats, amount)
    }
    fn sib_draws_start(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32) -> Result<BEffectProgress, Error> {
        draws::start(state, catalog, entry, seat, amount).map(to_board_progress)
    }
    fn sib_draws_start_many(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>) -> Result<BEffectProgress, Error> {
        draws::start_many(state, catalog, entry, plan).map(to_board_progress)
    }
    fn sib_library_finish_creature_window(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, looked: usize, bottom: usize, into_hand: bool) -> Result<BEffectProgress, Error> {
        library::finish_creature_window(state, catalog, entry, looked, bottom, into_hand).map(to_board_progress)
    }
    fn sib_library_finish_search(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, owner: SeatId, moved: usize) -> Result<(), Error> {
        library::finish_search(state, catalog, entry, actor, owner, moved)
    }
    fn sib_library_move_cards_with_cause(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, cards: &[ObjectRef], destination: Zone, move_cause: Option<EventId>) -> Result<Vec<ZoneArrival>, Error> {
        library::move_library_cards_with_cause(state, catalog, entry, cards, destination, move_cause)
    }
    fn sib_library_offer_keep_or_bottom(&self, state: &mut State, entry: &StackEntry, path: InstructionPath, object: ObjectRef) -> Result<BEffectProgress, Error> {
        library::offer_keep_or_bottom(state, entry, path, object).map(to_board_progress)
    }
    fn sib_lone_blocker_commit(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, bound_target: Option<Target>, except: Option<ObjectRef>) -> Result<BEffectProgress, Error> {
        lone_blocker::commit(state, catalog, entry, bound_target, except).map(to_board_progress)
    }
    fn sib_lone_blocker_slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry, bound_target: Option<Target>) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
        lone_blocker::slot(state, catalog, entry, bound_target)
    }
    fn sib_named_hand_cast_after_another(&self, state: &State, entry: &StackEntry, name: &str) -> Result<bool, Error> {
        spell_names::named_hand_cast_after_another(state, entry, name)
    }
    fn sib_evaluate_library_search_permission(&self, state: &State, searcher: SeatId, effect_controller: SeatId, sources: &[PrivStaticPermissionSource]) -> PrivLibrarySearchDecision {
        let rt_sources: Vec<static_permissions::StaticPermissionSource> = sources.iter().map(|s| static_permissions::StaticPermissionSource { source: s.source, controller: s.controller, permission: s.permission.clone() }).collect();
        match static_permissions::evaluate_library_search_permission(state, searcher, effect_controller, &rt_sources) {
            static_permissions::LibrarySearchDecision::Allowed => PrivLibrarySearchDecision::Allowed,
            static_permissions::LibrarySearchDecision::Prohibited => PrivLibrarySearchDecision::Prohibited,
            static_permissions::LibrarySearchDecision::TopOnly { count } => PrivLibrarySearchDecision::TopOnly { count },
        }
    }
}

fn map_disp_outcome(o: np_rules_effects_dispatch::InstructionOutcome) -> BInstructionOutcome {
    match o {
        np_rules_effects_dispatch::InstructionOutcome::TargetLoses(s) => BInstructionOutcome::TargetLoses(s),
        np_rules_effects_dispatch::InstructionOutcome::ControllerLoses => BInstructionOutcome::ControllerLoses,
        np_rules_effects_dispatch::InstructionOutcome::Applied => BInstructionOutcome::Applied,
        np_rules_effects_dispatch::InstructionOutcome::Skipped => BInstructionOutcome::Skipped,
        np_rules_effects_dispatch::InstructionOutcome::Exhausted => BInstructionOutcome::Exhausted,
    }
}
