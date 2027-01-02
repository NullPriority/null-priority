#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

//! Zero-sized [`EffectsDispatchHost`] implementation forwarding
//! `np-rules-effects-dispatch` callbacks faithfully to `crate::game::*` and
//! sibling `crate::game::effects::*` handlers.

#![allow(unused_imports, unused_variables, clippy::all)]

use np_rules_state::{
    StateCountersExt, StateCountersExt2, StateEntryDesignationExt, StateExileLinksExt,
    StateGoadExt, StateLegacyExt, StateLibraryExt, StateManaExt,
    StateObjectFormsExt, StateObjectsExt, StatePlayPermissionsExt, StatePlayerCountersExt,
    StatePreparationExt, StateRngExt,
    StateTransactionExt, StateUpkeepClockExt, StateExileLinksPureExt, StateGoadPureExt, StateLibraryPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt };
use np_rules_layers::{
    CharacteristicFactsExt, CopyValuesExt, PermanentStatusesExt, PhaseReturnExt,
    PhasingLifecycleExt, PhasingRecordExt, SoulbondPairExt, SourceContinuityHistoryExt,
    TimedModifierExt,
};
use np_rules_combat::{
};
use np_rules_events_core::{
    EventStateExt, EventTimeIndexExt, TimeKeyExt, TriggerUsageExt,
    DrawHistoryExt,
};
use np_rules_events_departures::{
    DepartureHistoryExt, DepartureReceiptExt, DepartureRowExt, DestructionCauseExt,
    DestructionContinuationExt, LibraryRevealReceiptExt, PrivateZoneLinkExt,
    RegenerationStateExt, ZoneDepartureDeparturesExt,
};
use np_rules_events_zones::{
    EventKindExt, ZoneBasisExt, ZoneChoiceKindExt, ZoneContinuationExt,
    ZoneDepartureZoneExt, ZoneDetailsZoneExt, ZoneOptionsExt,
    ZoneProposalExt,
};
use np_rules_events_domains::{
};
use np_rules_layers as layers;

use std::any::Any;
use std::collections::BTreeMap;
use std::ops::Range;
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::cost::{CostSlotId, ModeId};
use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::instruction::*;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::*;
use np_card_program::artifacts::quantity::*;
use np_card_program::artifacts::recipient::*;
use np_card_program::artifacts::token_die::D20TokenResult;
use np_card_program::artifacts::*;
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier, SourceContinuitySnapshot};
use np_rules_effects_dispatch::host::{
    self as dh,
    AdmittedInstruction, AdmittedModeBody, ApnapStep, AttachmentPurpose, AuraEntry,
    AuraEntryProgress, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt, BoundAbilityBody,
    CharacteristicRead, CombatError, CounterAmountUpdate, CounterDestination, CounterDirection,
    CounterDraft, CounterFollowupPolicy, CounterOutcome, CounterReceipt, DamageDraft,
    DamageProgress, DepartureDemand, DestructionDraft, DestructionProgress, DrawMode,
    DrawProgress, DrawResult, EffectsDispatchHost, EnteringAttack, EntryAim, FaceDownArrival,
    FaceUpExileProof, GoadBatchResult, HandInspectionProgress, LibraryProgress, LifeBatch,
    LifeGainPlan, ManaEffectOutcome, ManaRecipient, ManifestDreadResult, ManifestResult,
    MatchContext, Occurrence, OpaqueValue, PaidSourceDeparture, PaymentQuote,
    PermanentStatusChange, PredicateFacts, PrefixPlan, PreparedAuraAttachment,
    PreparedCanonicalEffect, PreparedCounters, QuantitySnapshot, ResolvedCounterLeg, RevealedTop,
    SacrificeStep, SearchNamedProgress, TargetContext, TargetLibraryInspectionProgress,
    TemptProgress, TextBoxSnapshot, TombPrompt, VentureMode, VentureProgress, ZoneDraft,
    ZoneProgress,
};
use np_rules_effects_dispatch::types::{
    EffectDecision as DEffectDecision, EffectProgress as DEffectProgress,
    InstructionOutcome as DInstructionOutcome,
};
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::attack_obligations::BlockingRequirement;
use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
use np_rules_state_data::effects::choose_mana::ChooseManaRequest;
use np_rules_state_data::effects::counter_kind_choice::Rule;
use np_rules_state_data::effects::private_selection::hand_inspection::{
    HandInspectionMove, HandInspectionRequest,
};
use np_rules_state_data::effects::private_selection::target_library_inspection::{
    TargetLibraryInspectionMove, TargetLibraryInspectionRequest,
};
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::effects::*;
use np_rules_state_data::events::damage::ReplacementChoice;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind, QuantityDemand};
use np_rules_state_data::events::destruction_regeneration::{
    DeathExileMark, DestructionChoice, DestructionContinuation, DestructionProposal,
};
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind,
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues, PhaseReturn};
use np_rules_state_data::scheduler::types::{CounterTargetSnapshot, TurnState};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, ChampionPairKey, ExileLinkLifetime, LibraryPosition, ObjectRef, PermittedPlayPrice,
    PlayPermissionDuration, PlayerCounterName, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::events_shim as events;
use np_rules_combat::combat::CombatStateExt;
use np_rules_combat::data_ext::CardDefinitionExt;
use np_rules_state::{CardExt, StateExt, StatePrivateDomainsExt, StatePureExt };


type CounterObject = ObjectRef;

use crate::{EffectsFlowAdapter, EffectsFlowCallbacks};





















fn take_zone_draft(draft: ZoneDraft) -> Result<events::ZoneDraft, EventError> {
    draft.0.downcast::<events::ZoneDraft>().map(|b| std::sync::Arc::unwrap_or_clone(b)).map_err(|_| EventError::Invalid("invalid ZoneDraft handle"))
}

fn take_damage_draft(draft: DamageDraft) -> Result<events::DamageDraft, EventError> {
    draft.0.downcast::<events::DamageDraft>().map(|b| std::sync::Arc::unwrap_or_clone(b)).map_err(|_| EventError::Invalid("invalid DamageDraft handle"))
}

fn take_destruction_draft(draft: DestructionDraft) -> Result<events::DestructionDraft, EventError> {
    draft.0.downcast::<events::DestructionDraft>().map(|b| std::sync::Arc::unwrap_or_clone(b)).map_err(|_| EventError::Invalid("invalid DestructionDraft handle"))
}

fn take_prepared_counters(p: PreparedCounters) -> Result<events::PreparedCounters, EventError> {
    p.0.downcast::<events::PreparedCounters>().map_err(|_| EventError::Invalid("invalid PreparedCounters handle")).and_then(|b| std::sync::Arc::try_unwrap(b).map_err(|_| EventError::Invalid("PreparedCounters handle is shared")))
}

fn to_d_zone_progress(p: events::ZoneProgress) -> ZoneProgress {
    match p {
        events::ZoneProgress::Complete(d) => ZoneProgress::Complete(ZoneDraft(Arc::new(d))),
        events::ZoneProgress::Awaiting(c) => ZoneProgress::Awaiting(c),
    }
}

fn to_d_damage_progress(p: events::DamageProgress) -> DamageProgress {
    match p {
        events::DamageProgress::Complete(d) => DamageProgress::Complete(DamageDraft(Arc::new(d))),
        events::DamageProgress::Awaiting(c) => DamageProgress::Awaiting(c),
    }
}

fn to_d_destruction_progress(p: events::DestructionProgress) -> DestructionProgress {
    match p {
        events::DestructionProgress::Complete(d) => DestructionProgress::Complete(DestructionDraft(Arc::new(d))),
        events::DestructionProgress::Awaiting(c) => DestructionProgress::Awaiting(c),
    }
}

fn to_rt_demands(demands: BTreeMap<ObjectRef, DepartureDemand>) -> BTreeMap<ObjectRef, events::DepartureDemand> {
    demands.into_iter().map(|(k, d)| (k, events::DepartureDemand {
        effective: d.effective,
        offering_cost: d.offering_cost,
        damage: d.damage,
        attachments: d.attachments,
        attack_declaration: d.attack_declaration,
        quantities: d.quantities,
        counters: d.counters,
        modified: d.modified,
        attacking: d.attacking,
    })).collect()
}



fn to_rt_counter_legs(legs: Vec<ResolvedCounterLeg>) -> Vec<events::ResolvedCounterLeg> {
    legs.into_iter().map(|l| events::ResolvedCounterLeg {
        object: l.object,
        counter: l.counter,
        direction: match l.direction {
            CounterDirection::Place => events::CounterDirection::Place,
            CounterDirection::Remove => events::CounterDirection::Remove,
            CounterDirection::PayRemoval => events::CounterDirection::PayRemoval,
        },
        amount: l.amount,
        cause: l.cause,
    }).collect()
}

fn to_d_counter_receipts(receipts: Vec<events::CounterReceipt>) -> Vec<CounterReceipt> {
    receipts.into_iter().map(|r| CounterReceipt {
        event: r.event,
        update: CounterAmountUpdate {
            object: r.update.object,
            counter: r.update.counter,
            before: r.update.before,
            after: r.update.after,
        },
    }).collect()
}





fn to_rt_draw_mode(m: DrawMode) -> events::DrawMode {
    match m {
        DrawMode::Opening => events::DrawMode::Opening,
        DrawMode::DuringPlay => events::DrawMode::DuringPlay,
    }
}

fn to_rt_life_batch(b: LifeBatch) -> events::LifeBatch {
    events::LifeBatch {
        losses: b.losses,
        gain: match b.gain {
            LifeGainPlan::None => events::LifeGainPlan::None,
            LifeGainPlan::Fixed { seat, amount } => events::LifeGainPlan::Fixed { seat, amount },
            LifeGainPlan::FixedMany { seats, amount } => events::LifeGainPlan::FixedMany { seats, amount },
            LifeGainPlan::ActualLossSum { seat } => events::LifeGainPlan::ActualLossSum { seat },
        },
        source: b.source,
        cause: b.cause,
    }
}



fn to_rt_aura_entry(e: AuraEntry) -> np_rules_combat::attachments::AuraEntry {
    match e {
        AuraEntry::SpellTarget(o) => np_rules_combat::attachments::AuraEntry::SpellTarget(o),
        AuraEntry::SpellTargetPlayer(s) => np_rules_combat::attachments::AuraEntry::SpellTargetPlayer(s),
        AuraEntry::EffectRecipient(o) => np_rules_combat::attachments::AuraEntry::EffectRecipient(o),
        AuraEntry::EffectPlayer(s) => np_rules_combat::attachments::AuraEntry::EffectPlayer(s),
        AuraEntry::Unspecified => np_rules_combat::attachments::AuraEntry::Unspecified,
    }
}

fn to_d_aura_entry_progress(p: np_rules_combat::attachments::AuraEntryProgress) -> AuraEntryProgress {
    match p {
        np_rules_combat::attachments::AuraEntryProgress::Attach(a) => AuraEntryProgress::Complete(Some(PreparedAuraAttachment(Arc::new(a)))),
        np_rules_combat::attachments::AuraEntryProgress::Choose(c) => AuraEntryProgress::Complete(Some(PreparedAuraAttachment(Arc::new(c)))),
        np_rules_combat::attachments::AuraEntryProgress::NoEntry(_) => AuraEntryProgress::Complete(None),
    }
}



















fn to_d_draw_progress(cb: &impl EffectsFlowCallbacks, state: &State, catalog: &Catalog, p: events::DrawProgress) -> Result<DrawProgress, EventError> {
    Ok(match p {
        events::DrawProgress::Prohibited => DrawProgress::Prohibited,
        events::DrawProgress::Empty => DrawProgress::Empty,
        events::DrawProgress::Zone(z) => DrawProgress::Zone(match z {
            np_rules_events_domains::events::ZoneProgress::Complete(d) => {
                match events::prepare_zone_with_options(cb, state, catalog, d.proposals, d.options)? {
                    events::ZoneProgress::Complete(mut real_draft) => {
                        if let Some((source, controller)) = d.source_sacrifice {
                            real_draft.mark_source_sacrifice(source, controller)?;
                        }
                        ZoneProgress::Complete(ZoneDraft(Arc::new(real_draft)))
                    }
                    events::ZoneProgress::Awaiting(c) => ZoneProgress::Awaiting(c),
                }
            }
            np_rules_events_domains::events::ZoneProgress::Awaiting(c) => ZoneProgress::Awaiting(c),
        }),
    })
}

fn to_d_draw_result(r: events::DrawResult) -> DrawResult {
    match r {
        events::DrawResult::Prohibited => DrawResult::Prohibited,
        events::DrawResult::ExiledForTurn => DrawResult::ExiledForTurn,
        events::DrawResult::Empty => DrawResult::Empty,
        events::DrawResult::Drawn { card, event, arrival } => DrawResult::Drawn { card, event, arrival },
        events::DrawResult::Replaced { arrival } => DrawResult::Replaced { arrival },
    }
}

fn to_d_face_down_arrival(a: np_rules_events_zones::events::zone::FaceDownArrival) -> FaceDownArrival {
    FaceDownArrival { arrival: a.arrival, manifest_event: a.manifest_event }
}



fn to_rt_entering_attack(input: EnteringAttack) -> np_rules_combat::combat::EnteringAttack {
    np_rules_combat::combat::EnteringAttack {
        controller: input.controller,
        arrival: input.arrival,
        arrival_event: input.arrival_event,
        combat: input.combat,
        aim: match input.aim {
            EntryAim::Chosen(r) => np_rules_combat::combat::EntryAim::Chosen(r),
        },
    }
}



























fn to_rt_match_layers(ctx: MatchContext) -> crate::layers_shim::MatchContext {
    crate::layers_shim::MatchContext { controller: ctx.controller, source: ctx.source }
}

impl<C: EffectsFlowCallbacks> EffectsDispatchHost for EffectsFlowAdapter<C> {
    fn actions_bound_ability_body<'a>(&self,  ability: &'a AbilityDefinition, paid: Option<&np_rules_state_data::actions::PaidCostReceipt>,) -> Result<BoundAbilityBody<'a>, Error> { self.0.disp_actions_bound_ability_body(ability, paid) }
    fn actions_bound_group<'a>(&self,  groups: &[DeclaredTargetGroup], targets: &'a [Target], wanted: TargetGroupId,) -> Result<&'a [Target], Error> { self.0.disp_actions_bound_group(groups, targets, wanted) }
    fn actions_bound_mode_parts_for_entry<'a>(&self,  ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Vec<BoundAbilityBody<'a>>, Error> { self.0.disp_actions_bound_mode_parts_for_entry(ability, entry) }
    fn actions_count_legal_targets(&self,  state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement,) -> Result<usize, Error> { self.0.disp_actions_count_legal_targets(state, catalog, context, requirement) }
    fn actions_disguise_reveal_current(&self,  state: &mut State, departing: Option<&[SeatId]>,) -> Result<(), Error> { self.0.disp_actions_disguise_reveal_current(state, departing) }
    fn actions_disguise_spell_program(&self) -> &'static AbilityDefinition { self.0.disp_actions_disguise_spell_program() }
    fn actions_ninjutsu_execute_ninjutsu_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_actions_ninjutsu_execute_ninjutsu_entry(state, catalog, entry) }
    fn actions_resolution_mana_slots(&self,  state: &State, catalog: &Catalog, request: &ResolutionManaRequest,) -> Result<Vec<ChoiceSlot>, Error> { self.0.disp_actions_resolution_mana_slots(state, catalog, request) }
    fn actions_target_is_legal(&self,  state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target,) -> Result<bool, Error> { self.0.disp_actions_target_is_legal(state, catalog, context, requirement, target) }
    fn actions_validate_resolution_shared_types(&self,  state: &State, catalog: &Catalog, authored: &[TargetGroup], declared: &[DeclaredTargetGroup], targets: &[Target],) -> Result<bool, Error> { self.0.disp_actions_validate_resolution_shared_types(state, catalog, authored, declared, targets) }
    fn admission_is_fixed_discard_x_activation(&self, ability: &AbilityDefinition, min_x: u16, color: ManaColor) -> bool { self.0.disp_admission_is_fixed_discard_x_activation(ability, min_x, color) }
    fn admission_is_named_hand_cast_win(&self, ability: &AbilityDefinition, operation: &Operation) -> bool { self.0.disp_admission_is_named_hand_cast_win(ability, operation) }
    fn airbend_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, subjects: AirbendSubjects,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_airbend_proposals(state, catalog, entry, subjects) }
    fn airbend_publish_permissions(&self,  state: &mut State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<(), Error> { self.0.disp_airbend_publish_permissions(state, entry, arrivals) }
    fn amounts_committed_cast_mana_value(&self, state: &State, entry: &StackEntry) -> Result<u32, Error> { self.0.disp_amounts_committed_cast_mana_value(state, entry) }
    fn amounts_magnitude(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error> { self.0.disp_amounts_magnitude(state, catalog, entry, expr) }
    fn amounts_signed_value(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<i32, Error> { self.0.disp_amounts_signed_value(state, catalog, entry, expr) }
    fn amounts_snapshot_maximum_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity,) -> Result<QuantitySnapshot, Error> { self.0.disp_amounts_snapshot_maximum_stat(state, catalog, entry, quantity) }
    fn amounts_token_quantity(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error> { self.0.disp_amounts_token_quantity(state, catalog, entry, expr) }
    fn attached_permanent_add_counters_after_source_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, counter: CounterKind, amount: u32,) -> Result<bool, Error> { self.0.disp_attached_permanent_add_counters_after_source_return(state, catalog, entry, counter, amount) }
    fn attached_permanent_add_counters_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, counter: CounterKind, amount: u32,) -> Result<Vec<CounterReceipt>, Error> { self.0.disp_attached_permanent_add_counters_attached(state, catalog, entry, source, required_types, required_color, counter, amount) }
    fn attached_permanent_apply_bound_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<bool, Error> { self.0.disp_attached_permanent_apply_bound_counter_rule(state, catalog, entry, op) }
    fn attached_permanent_enchanted_creature_for_move(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ObjectRef>, Error> { self.0.disp_attached_permanent_enchanted_creature_for_move(state, catalog, entry) }
    fn attached_permanent_live_or_departed_attached_creature(&self,  state: &State, catalog: &Catalog, source: ObjectRef,) -> Result<Option<ObjectRef>, Error> { self.0.disp_attached_permanent_live_or_departed_attached_creature(state, catalog, source) }
    fn attached_permanent_prepare_enchanted_fight(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: Option<u8>,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error> { self.0.disp_attached_permanent_prepare_enchanted_fight(state, catalog, entry, slot) }
    fn attached_permanent_regenerate_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> { self.0.disp_attached_permanent_regenerate_attached(state, catalog, entry, source, required_types, required_color) }
    fn attached_permanent_resolve_attached_permanent(&self,  state: &State, catalog: &Catalog, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<Option<ObjectRef>, Error> { self.0.disp_attached_permanent_resolve_attached_permanent(state, catalog, source, required_types, required_color) }
    fn attached_permanent_tap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> { self.0.disp_attached_permanent_tap_attached(state, catalog, entry, source, required_types, required_color) }
    fn attached_permanent_transformed_aura_return_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> { self.0.disp_attached_permanent_transformed_aura_return_proposals(state, catalog, entry) }
    fn attached_permanent_untap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> { self.0.disp_attached_permanent_untap_attached(state, catalog, entry, source, required_types, required_color) }
    fn attack_milestone_threshold_met(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> { self.0.disp_attack_milestone_threshold_met(state, entry) }
    fn attack_modifiers_modify_attackers_with_artifact_entry_bonus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, base: &Modifier, bonus: &Modifier,) -> Result<DEffectProgress, Error> { self.0.disp_attack_modifiers_modify_attackers_with_artifact_entry_bonus(state, catalog, entry, subtype, base, bonus) }
    fn attack_modifiers_other_creatures_attacking_opponents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<DEffectProgress, Error> { self.0.disp_attack_modifiers_other_creatures_attacking_opponents(state, catalog, entry, modifier) }
    fn basic_land_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::basic_land_type::Request>, Error> { self.0.disp_basic_land_type_request_begin(state, catalog, entry, at) }
    fn batch_bound_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Option<SeatId>, Error> { self.0.disp_batch_bound_player(state, catalog, entry, recipient) }
    fn batch_canonical_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, effect: &CanonicalEffect, cause: Option<EventId>,) -> Result<Option<PreparedCanonicalEffect>, Error> { self.0.disp_batch_canonical_prepare(state, catalog, entry, effect, cause) }
    fn batch_canonical_prepare_creature_cohort(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<DamageProposal>, Error> { self.0.disp_batch_canonical_prepare_creature_cohort(state, catalog, entry, operation) }
    fn batch_damage_source_or(&self, state: &State, catalog: &Catalog, entry: &StackEntry, missing: &str) -> Result<DamageSource, Error> { self.0.disp_batch_damage_source_or(state, catalog, entry, missing) }
    fn batch_destruction_event_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch, cause: Option<EventId>,) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, Error> { self.0.disp_batch_destruction_event_proposals(state, catalog, entry, batch, cause) }
    fn batch_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_batch_destruction_proposals(state, catalog, entry, batch) }
    fn batch_token_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Option<&RecipientRef>,) -> Result<Vec<SeatId>, Error> { self.0.disp_batch_token_controllers(state, catalog, entry, recipient) }
    fn bindings_battlefield_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate,) -> Result<Vec<SeatId>, Error> { self.0.disp_bindings_battlefield_controllers(state, catalog, entry, predicate) }
    fn bindings_blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> { self.0.disp_bindings_blocked_attacker(state, entry) }
    fn bindings_bound_entry_controller(&self, state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error> { self.0.disp_bindings_bound_entry_controller(state, entry) }
    fn bindings_bound_object_controller(&self,  state: &State, entry: &StackEntry, object: ObjectRef,) -> Result<Option<SeatId>, Error> { self.0.disp_bindings_bound_object_controller(state, entry, object) }
    fn bindings_bound_player_set(&self,  state: &State, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Vec<SeatId>, Error> { self.0.disp_bindings_bound_player_set(state, entry, recipient) }
    fn bindings_bound_target_group<'a>(&self, entry: &'a StackEntry, group: u16) -> Result<&'a [Target], Error> { self.0.disp_bindings_bound_target_group(entry, group) }
    fn bindings_current_bound_target(&self,  state: &State, entry: &StackEntry, slot: usize,) -> Result<Option<Target>, Error> { self.0.disp_bindings_current_bound_target(state, entry, slot) }
    fn bindings_declared_target_groups<'a>(&self, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error> { self.0.disp_bindings_declared_target_groups(entry) }
    fn bindings_event_counter_object(&self,  state: &State, entry: &StackEntry, binding: EventCounterBinding,) -> Option<ObjectRef> { self.0.disp_bindings_event_counter_object(state, entry, binding) }
    fn bindings_event_plus_one_counter_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, amount: np_card_program::artifacts::instruction::EventPlusOneCounterAmount,) -> Result<Option<(ObjectRef, u32)>, Error> { self.0.disp_bindings_event_plus_one_counter_amount(state, catalog, entry, amount) }
    fn bindings_legal_bound_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error> { self.0.disp_bindings_legal_bound_object(state, catalog, entry, slot) }
    fn bindings_legal_target_object(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize,) -> Result<Option<ObjectRef>, Error> { self.0.disp_bindings_legal_target_object(state, catalog, entry, slot) }
    fn bindings_live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef> { self.0.disp_bindings_live_battlefield_source(state, entry) }
    fn bindings_paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> { self.0.disp_bindings_paid_announced_x(state, catalog, entry) }
    fn bindings_paid_tapped_activation_source(&self, entry: &StackEntry) -> Result<ObjectRef, Error> { self.0.disp_bindings_paid_tapped_activation_source(entry) }
    fn bindings_source_facts(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<DamageSource>, Error> { self.0.disp_bindings_source_facts(state, catalog, entry) }
    fn bindings_target_context(&self, entry: &StackEntry) -> TargetContext { self.0.disp_bindings_target_context(entry) }
    fn bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error> { self.0.disp_bindings_validate_targeted_damage_source(entry) }
    fn bounded_hand_cast_execute_bounded_hand_cast(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_bounded_hand_cast_execute_bounded_hand_cast(state, catalog, entry, path) }
    fn cases_resolve_solve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_cases_resolve_solve(state, catalog, entry) }
    fn cast_permissions_execute_grant_cast_permission(&self,  state: &mut np_rules_state_data::state::State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, grant: &np_card_program::artifacts::instruction::CastPermissionGrant,) -> Result<DEffectProgress, Error> { self.0.disp_cast_permissions_execute_grant_cast_permission(state, catalog, entry, grant) }
    fn cast_targeted_graveyard_execute_cast_targeted_graveyard(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: &GraveyardSpellSource, owner: GraveyardSpellOwner, payment: GraveyardSpellPayment, exile_on_graveyard: GraveyardSpellExile, mana_value_max: Option<u32>, types_any: &[CardType], subtype: Option<&str>, allow_land_play: bool, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_cast_targeted_graveyard_execute_cast_targeted_graveyard(state, catalog, entry, source, owner, payment, exile_on_graveyard, mana_value_max, types_any, subtype, allow_land_play, path) }
    fn champion_source(&self,  state: &State, entry: &StackEntry, entering: bool,) -> Result<ObjectRef, Error> { self.0.disp_champion_source(state, entry, entering) }
    fn champion_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, pair: ChampionPairKey, predicate: &ObjectPredicate,) -> Result<DEffectProgress, Error> { self.0.disp_champion_start(state, catalog, entry, pair, predicate) }
    fn choose_graveyard_return_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, spec: &ChooseGraveyardReturnSpec,) -> Result<DEffectProgress, Error> { self.0.disp_choose_graveyard_return_start(state, catalog, entry, spec) }
    fn choose_mana_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, amount: u32, combination: bool, colors: [bool; 5],) -> Result<DEffectProgress, Error> { self.0.disp_choose_mana_begin(state, _catalog, entry, amount, combination, colors) }
    fn choose_mana_optional_islands_request(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ChooseManaRequest>, Error> { self.0.disp_choose_mana_optional_islands_request(state, catalog, entry) }
    fn choose_option_chooseoptionrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath,) -> Result<Option<np_rules_state_data::effects::choose_option::ChooseOptionRequest>, Error> { self.0.disp_choose_option_chooseoptionrequest_prepare(state, catalog, entry, instruction_path) }
    fn choose_option_chosen_attack(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, object: np_rules_state_data::state::ObjectRef,) -> Result< ( np_rules_state_data::events::EventId, np_rules_state_data::combat::AttackRecipient, ), Error, > { self.0.disp_choose_option_chosen_attack(state, catalog, entry, object) }
    fn choose_option_chosen_creature(&self,  state: &State, entry: &StackEntry,) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), Error> { self.0.disp_choose_option_chosen_creature(state, entry) }
    fn choose_option_chosen_movement(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, returning: bool,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> { self.0.disp_choose_option_chosen_movement(state, catalog, entry, returning) }
    fn choose_option_chosen_transfer(&self, op: &Operation) -> bool {
        matches!(op, Operation::MoveCounters {
            from: Some(0), to: Some(1), kind: None, count: Some(1), optional: false
        })
    }
    fn choose_option_draw_target_opponent_hand_surplus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_choose_option_draw_target_opponent_hand_surplus(state, catalog, entry) }
    fn choose_option_transfer_domain(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_card_program::artifacts::CounterKind>,Error> { self.0.disp_choose_option_transfer_domain(state, catalog, entry) }
    fn choose_option_transfer_one(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: np_card_program::artifacts::CounterKind,) -> Result<DEffectProgress,Error> { self.0.disp_choose_option_transfer_one(state, catalog, entry, kind) }
    fn choose_untap_lands_chooseuntaplandschoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope,) -> Result<Option<np_rules_state_data::effects::choose_untap_lands::ChooseUntapLandsChoice>, Error> { self.0.disp_choose_untap_lands_chooseuntaplandschoice_prepare(state, catalog, entry, maximum, controller_scope) }
    fn cipher_decline_slot(&self) -> ChoiceSlot { self.0.disp_cipher_decline_slot() }
    fn cipher_start_copy(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_cipher_start_copy(state, catalog, entry) }
    fn cipher_start_encode(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_cipher_start_encode(state, catalog, entry) }
    fn cipher_valid_encode_departure(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, departure: &DepartureReceipt,) -> bool { self.0.disp_cipher_valid_encode_departure(state, catalog, entry, departure) }
    fn clash_begin(&self, state: &State, entry: &StackEntry, path: InstructionPath) -> DEffectProgress { self.0.disp_clash_begin(state, entry, path) }
    fn combat_become_blocked_by_effect(&self,  state: &mut State, catalog: &Catalog, attacker: ObjectRef, cause: Option<np_rules_state_data::events::EventId>,) -> Result<bool, CombatError> {
        events::combat_become_blocked_by_effect(&self.0, state, catalog, attacker, cause)
    }
    fn combat_commit_attacking_entry(&self,  state: &mut State, catalog: &Catalog, input: EnteringAttack,) -> Result<Option<EventId>, CombatError> {
        events::combat_commit_attacking_entry(&self.0, state, catalog, to_rt_entering_attack(input))
    }
    fn combat_creature_damage_prepare_fight_cohort(&self,  state: &State, catalog: &Catalog, pairs: &[(ObjectRef, ObjectRef)],) -> Result<Vec<DamageProposal>, Error> {
        events::combat_prepare_fight_cohort(&self.0, state, catalog, pairs)
    }
    fn combat_require_blocking_this_combat(&self,  state: &mut State, requirement: BlockingRequirement,) -> Result<bool, CombatError> {
        events::combat_require_blocking_this_combat(state, requirement)
    }
    fn combat_suppress_combat_damage(&self,  state: &mut State, source: ObjectRef, cause: np_rules_state_data::events::EventId,) -> Result<bool, CombatError> {
        events::combat_suppress_combat_damage(&self.0, state, source, cause)
    }
    fn committed_sacrifice_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<SacrificeStep, Error> { self.0.disp_committed_sacrifice_begin(state, catalog, entry, path) }
    fn conditional_counter_begin(&self,  state: &State, entry: &StackEntry, slot: usize, price: &ManaCost,) -> Result<DEffectProgress, Error> { self.0.disp_conditional_counter_begin(state, entry, slot, price) }
    fn conditional_counter_begin_dynamic(&self,  state: &State, entry: &StackEntry, slot: usize, generic_amount: u32,) -> Result<DEffectProgress, Error> { self.0.disp_conditional_counter_begin_dynamic(state, entry, slot, generic_amount) }
    fn conditional_counter_dynamic_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr,) -> Result<u32, Error> { self.0.disp_conditional_counter_dynamic_amount(state, catalog, entry, slot, amount) }
    fn conditional_counter_generic_price(&self, generic_amount: u32) -> Result<ManaCost, Error> { self.0.disp_conditional_counter_generic_price(generic_amount) }
    fn conditional_counter_is_post_counter_power_tax(&self, ability: &AbilityDefinition, groups: &[TargetGroup]) -> bool { self.0.disp_conditional_counter_is_post_counter_power_tax(ability, groups) }
    fn conditional_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, target: u8, condition: CreatureDestructionCondition,) -> Result<Vec<DestructionProposal>, Error> { self.0.disp_conditional_destruction_proposals(state, catalog, entry, target, condition) }
    fn conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<DEffectProgress, Error> { self.0.disp_conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(state, catalog, entry, target) }
    fn conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(state, catalog, entry, path) }
    fn conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(state, catalog, entry, target, path) }
    fn connive_equipped_subject(&self,  state: &State, entry: &StackEntry,) -> Result<(ObjectRef, u32), Error> { self.0.disp_connive_equipped_subject(state, entry) }
    fn connive_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef, actor: SeatId,) -> Result<(), Error> { self.0.disp_connive_publish(state, catalog, entry, subject, actor) }
    fn controlled_attachment_set_controlledattachmentchoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target,) -> Result<Option<np_rules_state_data::effects::controlled_attachment_set::ControlledAttachmentChoice>, Error> { self.0.disp_controlled_attachment_set_controlledattachmentchoice_prepare(state, catalog, entry, recipient) }
    fn controlled_attachment_set_attach_announced_pair(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_controlled_attachment_set_attach_announced_pair(state, catalog, entry) }
    fn controlled_attachment_set_attach_source_aura(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_controlled_attachment_set_attach_source_aura(state, catalog, entry) }
    fn copy_retarget_copyretargetrequest_mandatory(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> { self.0.disp_copy_retarget_copyretargetrequest_mandatory(state, catalog, entry, original, any_stack_item) }
    fn copy_retarget_copyretargetrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> { self.0.disp_copy_retarget_copyretargetrequest_prepare(state, catalog, entry, original) }
    fn copy_retarget_copyretargetrequest_prepare_original(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> { self.0.disp_copy_retarget_copyretargetrequest_prepare_original(state, catalog, entry, original) }
    fn copy_retarget_copyretargetrequest_prepare_source_redirect(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> { self.0.disp_copy_retarget_copyretargetrequest_prepare_source_redirect(state, catalog, entry, original, optional) }
    fn copy_retarget_original_for_copy(&self,  state: &State, entry: &StackEntry, source: &StackCopySource,) -> Result<Option<StackId>, Error> { self.0.disp_copy_retarget_original_for_copy(state, entry, source) }
    fn copy_transform_token_cleanup_due_turn(&self, state: &State, cleanup: TokenCleanup) -> u64 { self.0.disp_copy_transform_token_cleanup_due_turn(state, cleanup) }
    fn counter_followup_counter_ability_and_destroy_source(&self,  state: &mut State, catalog: &Catalog, resolving: &StackEntry, target: StackId,) -> Result<DEffectProgress, Error> { self.0.disp_counter_followup_counter_ability_and_destroy_source(state, catalog, resolving, target) }
    fn counter_followup_counter_context_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination,) -> Result<CounterOutcome, Error> { self.0.disp_counter_followup_counter_context_target_with_destination(catalog, state, resolving, target, destination) }
    fn counter_followup_counter_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination,) -> Result<CounterOutcome, Error> { self.0.disp_counter_followup_counter_target_with_destination(catalog, state, resolving, target, destination) }
    fn counter_followup_execute_with_options(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath, destination: CounterDestination, guard: Option<np_card_program::artifacts::instruction::CounterSpellGuard>, policy: CounterFollowupPolicy,) -> Result<DEffectProgress, Error> { self.0.disp_counter_followup_execute_with_options(state, catalog, entry, target_slot, body, path, destination, guard, policy) }
    fn counter_followup_record_snapshot(&self,  state: &mut State, resolving_id: StackId, snapshot: CounterTargetSnapshot,) -> Result<(), Error> { self.0.disp_counter_followup_record_snapshot(state, resolving_id, snapshot) }
    fn counter_followup_spell_condition_met(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, condition: np_card_program::artifacts::instruction::CounterSpellCondition,) -> Result<bool, Error> { self.0.disp_counter_followup_spell_condition_met(state, catalog, resolving, target, condition) }
    fn counter_followup_target_spell_has_color(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, color: np_card_program::artifacts::ManaColor,) -> Result<bool, Error> { self.0.disp_counter_followup_target_spell_has_color(state, catalog, resolving, target, color) }
    fn counter_kind_choice_counterkindchoice_read(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rule: Rule,) -> Result<Option<np_rules_state_data::effects::counter_kind_choice::CounterKindChoice>, Error> { self.0.disp_counter_kind_choice_counterkindchoice_read(state, catalog, entry, rule) }
    fn counter_kind_choice_rule_for_operation(&self, operation: &np_card_program::artifacts::Operation) -> np_rules_state_data::effects::counter_kind_choice::Rule { self.0.disp_counter_kind_choice_rule_for_operation(operation) }
    fn counter_placement_counterremovalchoice_prepare(&self,  state: &State, entry: &StackEntry, subject: CounterObject, up_to_three: bool,) -> Result<Option<np_rules_state_data::effects::counter_placement::CounterRemovalChoice>, Error> { self.0.disp_counter_placement_counterremovalchoice_prepare(state, entry, subject, up_to_three) }
    fn counter_placement_add_double_plus_counters_and_gain_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_add_double_plus_counters_and_gain_life(state, catalog, entry, target) }
    fn counter_placement_apply_creature_clause(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, domain: &np_card_program::artifacts::action_targets::TargetGroup, action: np_card_program::artifacts::instruction::CreatureClauseAction,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_apply_creature_clause(state, catalog, entry, domain, action) }
    fn counter_placement_clear_opponent_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_counter_placement_clear_opponent_player_counters(state, catalog, entry) }
    fn counter_placement_controlled_creature_counter_total(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> { self.0.disp_counter_placement_controlled_creature_counter_total(state, catalog, entry) }
    fn counter_placement_counter_qualified_attackers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_counter_qualified_attackers(state, catalog, entry) }
    fn counter_placement_distribute_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: CounterKind,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_distribute_counters(state, catalog, entry, kind) }
    fn counter_placement_execute_captured_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, followup: np_card_program::artifacts::instruction::CounterSetFollowup,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_captured_set(state, catalog, entry, followup) }
    fn counter_placement_execute_controller_power_above_base_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_controller_power_above_base_counters(state, catalog, entry) }
    fn counter_placement_execute_counter_group(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, include_source: bool, kind: CounterKind, count: u32,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_counter_group(state, catalog, entry, include_source, kind, count) }
    fn counter_placement_execute_creature_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_creature_counter_rule(state, catalog, entry, op) }
    fn counter_placement_execute_double_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_double_counters_on_set(state, catalog, entry, predicate, kind) }
    fn counter_placement_execute_place_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_place_counters_on_set(state, catalog, entry, predicate, kind, count) }
    fn counter_placement_execute_place_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, counter: &PlayerCounterName, amount: u32,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_place_player_counters(state, catalog, entry, recipient, counter, amount) }
    fn counter_placement_execute_target_player_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_execute_target_player_counters_on_set(state, catalog, entry, target, predicate, kind, count) }
    fn counter_placement_place_kinds_on_announced_groups(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2],) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_place_kinds_on_announced_groups(state, catalog, entry, kinds) }
    fn counter_placement_place_scaled_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_counter_placement_place_scaled_counters(state, catalog, entry) }
    fn creature_modifiers_apply_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: CreatureCohortModifierPlan,) -> Result<DEffectProgress, Error> { self.0.disp_creature_modifiers_apply_cohort(state, catalog, entry, plan) }
    fn creature_modifiers_apply_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: &CreatureModifierPlan,) -> Result<DEffectProgress, Error> { self.0.disp_creature_modifiers_apply_target(state, catalog, entry, plan) }
    fn creature_modifiers_protect_countered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_creature_modifiers_protect_countered(state, catalog, entry) }
    fn creature_modifiers_set_controller_base_to_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, all_creature_types: bool,) -> Result<bool, Error> { self.0.disp_creature_modifiers_set_controller_base_to_x(state, catalog, entry, amount, all_creature_types) }
    fn creature_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::creature_type::Request>, Error> { self.0.disp_creature_type_request_begin(state, catalog, entry, at) }
    fn cumulative_upkeep_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost_per_counter: &ManaCost,) -> Result<DEffectProgress, Error> { self.0.disp_cumulative_upkeep_begin(state, catalog, entry, cost_per_counter) }
    fn cumulative_upkeep_begin_add_mana(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:np_card_program::artifacts::ManaColor,) -> Result<DEffectProgress,Error> { self.0.disp_cumulative_upkeep_begin_add_mana(state, catalog, entry, color) }
    fn cumulative_upkeep_begin_hybrid(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, colors: [ManaColor; 2],) -> Result<DEffectProgress, Error> { self.0.disp_cumulative_upkeep_begin_hybrid(state, catalog, entry, colors) }
    fn cumulative_upkeep_begin_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, life_per_counter: u16,) -> Result<DEffectProgress, Error> { self.0.disp_cumulative_upkeep_begin_life(state, catalog, entry, path, life_per_counter) }
    fn cumulative_upkeep_begin_objects(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, unit: &OptionalPaymentCost,) -> Result<DEffectProgress, Error> { self.0.disp_cumulative_upkeep_begin_objects(state, catalog, entry, path, unit) }
    fn cumulative_upkeep_can_sacrifice(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> { self.0.disp_cumulative_upkeep_can_sacrifice(state, entry) }
    fn cumulative_upkeep_units_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost: UpkeepUnitCost,) -> Result<DEffectProgress, Error> { self.0.disp_cumulative_upkeep_units_begin(state, catalog, entry, cost) }
    fn damage_recipient_tokens_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<DEffectProgress, Error> { self.0.disp_damage_recipient_tokens_execute(state, catalog, entry, token) }
    fn death_combat_observed_death_return(&self,  state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> { self.0.disp_death_combat_observed_death_return(state, entry) }
    fn death_combat_own_death_damage_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error> { self.0.disp_death_combat_own_death_damage_proposals(state, catalog, entry) }
    fn death_returns_needs_aura_entry(&self,  state: &State, catalog: &Catalog, operation: &Operation, proposals: &[ZoneProposal],) -> bool { self.0.disp_death_returns_needs_aura_entry(state, catalog, operation, proposals) }
    fn death_returns_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_death_returns_proposals(state, catalog, entry, operation) }
    fn death_returns_start_aura_entry(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, proposals: &[ZoneProposal],) -> Result<Option<DEffectProgress>, Error> { self.0.disp_death_returns_start_aura_entry(state, catalog, entry, proposals) }
    fn delayed_schedule_execute_delayed_referred_object_action(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction, path: &InstructionPath,) -> Result<bool, Error> { self.0.disp_delayed_schedule_execute_delayed_referred_object_action(state, catalog, entry, action, path) }
    fn delayed_schedule_execute_schedule_delayed_trigger(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming, ability_id: &AbilityId, bind_source: bool, object_binding: Option<DelayedObjectBinding>,) -> Result<bool, Error> { self.0.disp_delayed_schedule_execute_schedule_delayed_trigger(state, catalog, entry, timing, ability_id, bind_source, object_binding) }
    fn delayed_schedule_is_reanimation_departure(&self, catalog: &Catalog, entry: &StackEntry) -> bool { self.0.disp_delayed_schedule_is_reanimation_departure(catalog, entry) }
    fn delayed_schedule_reanimation_departure_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> { self.0.disp_delayed_schedule_reanimation_departure_proposals(state, catalog, entry, action) }
    fn designations_execute_transform_operation(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>,) -> Result<DEffectProgress, Error> { self.0.disp_designations_execute_transform_operation(state, catalog, entry, target_slot, ability_timestamp) }
    fn designations_execute_transform_subtype_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<DEffectProgress, Error> { self.0.disp_designations_execute_transform_subtype_set(state, catalog, entry, subtype) }
    fn designations_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error> { self.0.disp_designations_reconcile_static_ascend(catalog, state) }
    fn designations_try_grant_citys_blessing(&self,  state: &mut State, seat: SeatId, has_active_ascend: bool,) -> Result<bool, StateError> { self.0.disp_designations_try_grant_citys_blessing(state, seat, has_active_ascend) }
    fn discard_draw_up_to_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum: Option<u32>, draw_offset: u8,) -> Result<DEffectProgress, Error> { self.0.disp_discard_draw_up_to_execute(state, catalog, entry, maximum, draw_offset) }
    fn discard_hands_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, random_count: Option<u32>,) -> Result<DEffectProgress, Error> { self.0.disp_discard_hands_execute(state, catalog, entry, path, players, random_count) }
    fn discard_hands_execute_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, all_players: bool,) -> Result<DEffectProgress, Error> { self.0.disp_discard_hands_execute_shuffle(state, catalog, entry, path, all_players) }
    fn discard_hands_execute_then_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32,) -> Result<DEffectProgress, Error> { self.0.disp_discard_hands_execute_then_draw(state, catalog, entry, path, players, draw_offset) }
    fn discard_hands_execute_wheel(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32, greatest: bool,) -> Result<DEffectProgress, Error> { self.0.disp_discard_hands_execute_wheel(state, catalog, entry, path, players, draw_offset, greatest) }
    fn discard_hands_optional_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: OptionalHandRedrawPlan,) -> Result<DEffectProgress, Error> { self.0.disp_discard_hands_optional_begin(state, catalog, entry, path, plan) }
    fn discover_execute_discover(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_discover_execute_discover(state, catalog, entry, amount, path) }
    fn draws_public_count_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,) -> Result<DEffectProgress, Error> { self.0.disp_draws_public_count_execute(state, catalog, entry, quantity) }
    fn draws_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32,) -> Result<DEffectProgress, Error> { self.0.disp_draws_start(state, catalog, entry, seat, amount) }
    fn draws_start_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>,) -> Result<DEffectProgress, Error> { self.0.disp_draws_start_many(state, catalog, entry, plan) }
    fn dungeon_rooms_begin(&self,  catalog: &Catalog, state: &mut State, owner: SeatId,) -> Result<VentureProgress, Error> { self.0.disp_dungeon_rooms_begin(catalog, state, owner) }
    fn dungeon_rooms_begin_with_mode(&self,  catalog: &Catalog, state: &mut State, owner: SeatId, mode: VentureMode, authority: Option<np_rules_state_data::events::EventId>,) -> Result<VentureProgress, Error> { self.0.disp_dungeon_rooms_begin_with_mode(catalog, state, owner, mode, authority) }
    fn dungeon_untap_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_dungeon_untap_resolve(state, catalog, entry) }
    fn earthbend_execute_earthbend(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: &AmountExpr,) -> Result<DEffectProgress, Error> { self.0.disp_earthbend_execute_earthbend(state, catalog, entry, target, amount) }
    fn echo_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, price: &ManaCost,) -> Result<DEffectProgress, Error> { self.0.disp_echo_begin(state, _catalog, entry, price) }
    fn events_apply_life_batch(&self,  state: &mut State, catalog: &Catalog, batch: LifeBatch,) -> Result<(), EventError> {
        events::apply_life_batch(&self.0, state, catalog, to_rt_life_batch(batch))
    }
    fn events_attack_recipient_for_trigger(&self,  state: &State, context: &TriggerContext,) -> Result<Option<AttackRecipient>, EventError> {
        events::attack_recipient_for_trigger(&self.0, state, context)
    }
    fn events_bound_zone_cohort_count(&self, state:&State,entry:&np_rules_state_data::scheduler::StackEntry) -> Result<u32,EventError> {
        events::bound_zone_cohort_count(state, entry)
    }
    fn events_commit_counters_with_catalog(&self,  state: &mut State, catalog: &Catalog, prepared: PreparedCounters,) -> Result<Vec<CounterReceipt>, EventError> {
        events::commit_counters_with_catalog(&self.0, state, catalog, take_prepared_counters(prepared)?).map(to_d_counter_receipts)
    }
    fn events_commit_damage_with_catalog_cause(&self,  state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>,) -> Result<(), EventError> {
        events::commit_damage_with_catalog_cause(&self.0, state, catalog, take_damage_draft(draft)?, cause)
    }
    fn events_commit_draw_one(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>,) -> Result<DrawResult, EventError> {
        events::commit_draw_one(&self.0, state, catalog, seat, to_rt_draw_mode(mode), draft.map(take_zone_draft).transpose()?).map(to_d_draw_result)
    }
    fn events_commit_effect_phase_out(&self,  state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, roots: &[ObjectRef], requested: np_rules_state_data::layers::PhaseReturn,) -> Result<Option<EventId>, EventError> {
        events::commit_effect_phase_out(&self.0, state, catalog, entry, roots, requested)
    }
    fn events_commit_ordinary_tap(&self,  state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause,) -> Result<Option<EventId>, EventError> {
        events::commit_ordinary_tap(&self.0, state, catalog, object, tapped, cause)
    }
    fn events_commit_ordinary_taps(&self,  state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause,) -> Result<Vec<EventId>, EventError> {
        events::commit_ordinary_taps(&self.0, state, catalog, objects, tapped, cause)
    }
    fn events_commit_public_tap_state_snapshot(&self,  state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool,) -> Result<Vec<EventId>, EventError> {
        events::commit_public_tap_state_snapshot(&self.0, state, catalog, objects, tapped)
    }
    fn events_commit_zone_change_attached(&self,  state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &AuraEnchant, prepared: PreparedAuraAttachment,) -> Result<ZoneArrival, EventError> {
        events::commit_zone_change_attached_shim(&self.0, state, catalog, take_zone_draft(draft)?, enchant, *prepared.0.downcast::<np_rules_combat::attachments::PreparedAuraAttachment>().map_err(|_| EventError::Invalid("invalid PreparedAuraAttachment"))?)
    }
    fn events_commit_zone_change_with_demands(&self,  state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>,) -> Result<Vec<ZoneArrival>, EventError> {
        events::commit_zone_change_with_demands(&self.0, state, catalog, take_zone_draft(draft)?, to_rt_demands(demands))
    }
    fn events_counter_name(&self, kind: CounterKind) -> &'static str {
        events::counter_name(kind)
    }
    fn events_created_token_group_firing<'a>(&self, state: &'a State, entry: &np_rules_state_data::scheduler::StackEntry) -> Option<&'a [ObjectRef]> {
        events::created_token_group_firing(&self.0, state, entry)
    }
    fn events_departure<'a>(&self, state: &'a State, reference: ObjectRef) -> Option<&'a DepartureReceipt> {
        events::departure(state, reference)
    }
    fn events_discard_receipt(&self,  state: &State, event: EventId,) -> Option<(SeatId, Vec<ObjectRef>)> {
        events::discard_receipt(state, event)
    }
    fn events_emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        events::emit(state, kind)
    }
    fn events_emit_caused(&self,  state: &mut State, cause: EventId, kind: EventKind,) -> Result<EventId, EventError> {
        events::emit_caused(state, cause, kind)
    }
    fn events_enqueue_reflexive_trigger(&self,  state: &mut State, spec: TriggerSpec, cause: EventId, context: TriggerContext, reflexive_body: Vec<np_card_program::artifacts::instruction::Operation>, reflexive_paid_x: Option<u32>,) -> Result<Trigger, EventError> {
        events::enqueue_reflexive_trigger(state, spec, cause, context, reflexive_body, reflexive_paid_x)
    }
    fn events_enter_face_down(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: np_rules_state_data::state::FaceDownForm, cause: Option<EventId>,) -> Result<FaceDownArrival, EventError> {
        events::enter_face_down(&self.0, state, catalog, actor, object, form, cause).map(to_d_face_down_arrival)
    }
    fn events_event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        events::event_at(state, id)
    }
    fn events_events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        events::events_after(state, cursor)
    }
    fn events_exchange_life_totals(&self,  state: &mut State, catalog: &Catalog, first: SeatId, second: SeatId, source: Option<DamageSource>, cause: Option<EventId>,) -> Result<bool, EventError> {
        events::exchange_life_totals(&self.0, state, catalog, first, second, source, cause)
    }
    fn events_exchange_life_with_value(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, characteristic_value: i32, source: Option<DamageSource>, cause: Option<EventId>,) -> Result<Option<i32>, EventError> {
        events::exchange_life_with_value(&self.0, state, catalog, seat, characteristic_value, source, cause)
    }
    fn events_grant_controlled_regeneration_shields(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, EventError> {
        events::grant_controlled_regeneration_shields(&self.0, state, catalog, entry)
    }
    fn events_grant_regeneration_shield(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, slot: usize,) -> Result<EventId, EventError> {
        events::grant_regeneration_shield(&self.0, state, catalog, entry, slot)
    }
    fn events_grant_source_regeneration_shield(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, EventError> {
        events::grant_source_regeneration_shield(&self.0, state, catalog, entry)
    }
    fn events_granted_turn_loss_firing(&self, state: &State, entry: &np_rules_state_data::scheduler::StackEntry) -> bool {
        events::granted_turn_loss_firing(&self.0, state, entry)
    }
    fn events_haunt_record_link(&self,  state: &mut State, death: EventId, movement: &ZoneArrival, haunted: ObjectRef,) -> Result<bool, EventError> {
        events::record_link(state, death, movement, haunted)
    }
    fn events_initiative_beneficiary(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<SeatId, Error> {
        events::beneficiary(&self.0, state, catalog, entry)
    }
    fn events_initiative_take_on_resolution(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error> {
        events::take_on_resolution(&self.0, state, catalog, entry, path)
    }
    fn events_initiative_venture_cause(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<EventId, Error> {
        events::venture_cause(&self.0, state, catalog, entry)
    }
    fn events_journal<'a>(&self, state: &'a State) -> &'a [Event] {
        events::journal(state)
    }
    fn events_lock_life_total_this_turn(&self, state: &mut State, seat: SeatId) {
        events::lock_life_total_this_turn(state, seat)
    }
    fn events_lose_life(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>,) -> Result<Option<EventId>, EventError> {
        events::lose_life(&self.0, state, catalog, seat, amount, source, cause)
    }
    fn events_lose_life_batch(&self,  state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>,) -> Result<Vec<EventId>, EventError> {
        events::lose_life_batch(&self.0, state, catalog, losses, source, cause)
    }
    fn events_mark_death_exile(&self,  marks: &mut Vec<DeathExileMark>, subject: ObjectRef, scope: DeathExileScope, expires_in_turn: u64,) -> bool {
        events::mark_death_exile(marks, subject, scope, expires_in_turn)
    }
    fn events_occurrences_attacking_opponent_for_exile(&self,  state: &State, actor: SeatId, discovery: EventId,) -> Option<SeatId> {
        events::attacking_opponent_for_exile(state, actor, discovery)
    }
    fn events_occurrences_attacking_opponent_for_token(&self,  state: &State, catalog: &Catalog, controller: SeatId, context: TriggerContext,) -> Result<Option<SeatId>, EventError> {
        events::attacking_opponent_for_token(&self.0, state, catalog, controller, context)
    }
    fn events_occurrences_copied_phase_trigger_event(&self,  state: &State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Option<EventId> {
        events::copied_phase_trigger_event(state, entry)
    }
    fn events_occurrences_entered_using_escape(&self, state: &State, subject: ObjectRef, event: EventId) -> bool {
        events::entered_using_escape(state, subject, event)
    }
    fn events_occurrences_entry_spent_color(&self,  state: &State, subject: ObjectRef, event: EventId, color: np_card_program::artifacts::ManaColor,) -> Result<bool, EventError> {
        events::entry_spent_color(&self.0, state, subject, event, color)
    }
    fn events_occurrences_equipped_phasing_activation<'a>(&self,  state: &'a State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Option<(&'a Event, Option<ObjectRef>)> {
        events::equipped_phasing_activation(state, entry)
    }
    fn events_occurrences_is_source_sacrifice_event(&self,  state: &State, event: EventId, source: ObjectRef, actor: SeatId,) -> bool {
        events::is_source_sacrifice_event(state, event, source, actor)
    }
    fn events_own_graveyard_play_declaration(&self,  state: &State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Result<EventId, Error> {
        events::own_graveyard_play_declaration(&self.0, state, entry)
    }
    fn events_paid_departure<'a>(&self,  state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind,) -> Result<&'a DepartureReceipt, EventError> {
        events::paid_departure(state, reference, event, payer, ability, slot, kind)
    }
    fn events_prepare_damage_with_catalog(&self,  state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>,) -> Result<DamageProgress, EventError> {
        events::prepare_damage_with_catalog(&self.0, state, catalog, proposals).map(to_d_damage_progress)
    }
    fn events_prepare_destruction_progress(&self,  state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>, companions: Vec<ZoneProposal>,) -> Result<DestructionProgress, EventError> {
        events::prepare_destruction_progress(&self.0, state, catalog, proposals, companions).map(to_d_destruction_progress)
    }
    fn events_prepare_draw_one(&self,  state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>,) -> Result<DrawProgress, EventError> {
        let progress = events::prepare_draw_one(&self.0, state, catalog, seat, cause)?;
        to_d_draw_progress(&self.0, state, catalog, progress)
    }
    fn events_prepare_resolved_counters_with_actor(&self,  state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>,) -> Result<PreparedCounters, EventError> {
        events::prepare_resolved_counters_with_actor(state, to_rt_counter_legs(legs), actor).map(|p| PreparedCounters(Arc::new(p)))
    }
    fn events_prepare_zone_change(&self,  state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>,) -> Result<ZoneProgress, EventError> {
        events::prepare_zone_change(&self.0, state, catalog, proposals).map(to_d_zone_progress)
    }
    fn events_prepare_zone_with_options(&self,  state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions,) -> Result<ZoneProgress, EventError> {
        events::prepare_zone_with_options(&self.0, state, catalog, proposals, options).map(to_d_zone_progress)
    }
    fn events_prohibit_life_gain_this_turn(&self, state: &mut State, actor: SeatId, opponents_only: bool) {
        events::prohibit_life_gain_this_turn(state, actor, opponents_only)
    }
    fn events_prohibit_prevention_this_turn(&self, state: &mut State) {
        events::prohibit_prevention_this_turn(state)
    }
    fn events_publish_became_monstrous(&self,  state: &mut State, catalog: &Catalog, permanent: ObjectRef, amount: u32,) -> Result<Option<EventId>, EventError> {
        events::publish_became_monstrous(&self.0, state, catalog, permanent, amount)
    }
    fn events_publish_class_level_changed(&self,  state: &mut State, catalog: &Catalog, permanent: ObjectRef, level: u8,) -> Result<Option<EventId>, EventError> {
        events::publish_class_level_changed(&self.0, state, catalog, permanent, level)
    }
    fn events_publish_committed_draw(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode,) -> Result<EventId, EventError> {
        events::publish_committed_draw(&self.0, state, catalog, seat, to_rt_draw_mode(mode))
    }
    fn events_publish_created_token_entries(&self,  state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef],) -> Result<Vec<EventId>, EventError> {
        events::publish_created_token_entries(&self.0, state, catalog, creator, arrivals)
    }
    fn events_publish_face_up_exile_with_duration(&self,  state: &mut State, actor: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>, price: PermittedPlayPrice, duration: PlayPermissionDuration,) -> Result<FaceUpExileProof, EventError> {
        events::publish_face_up_exile_with_duration(state, actor, arrivals, cause, price, duration).map(|p| FaceUpExileProof(Arc::new(p), arrivals.to_vec()))
    }
    fn events_publish_hand_disclosure(&self,  state: &mut State, cause: Option<EventId>, kind: EventKind,) -> Result<EventId, EventError> {
        events::publish_hand_disclosure(state, cause, kind)
    }
    fn events_publish_own_graveyard_permanent_play(&self,  state: &mut State, actor: SeatId, arrival: &ZoneArrival,) -> Result<FaceUpExileProof, EventError> {
        events::publish_own_graveyard_permanent_play(state, actor, arrival).map(|p| FaceUpExileProof(Arc::new(p), vec![arrival.clone()]))
    }
    fn events_publish_renown(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, cause: Option<EventId>) -> Result<(), EventError> {
        events::publish_renown(&self.0, state, catalog, source, cause)
    }
    fn events_publish_selected_library_reveal(&self,  state: &mut State, owner: SeatId, selected: &[ObjectRef], cause: Option<EventId>,) -> Result<Option<EventId>, EventError> {
        events::publish_selected_library_reveal(state, owner, selected, cause)
    }
    fn events_reveal_foretold_cards(&self,  state: &mut State, departing: Option<&[SeatId]>,) -> Result<(), EventError> {
        events::reveal_foretold_cards(state, departing)
    }
    fn events_shuffle_library_for_effect(&self,  state: &mut State, owner: SeatId, cause: Option<EventId>,) -> Result<EventId, EventError> {
        events::shuffle_library_for_effect(&self.0, state, owner, cause)
    }
    fn events_tail(&self, state: &State) -> EventId {
        events::tail(state)
    }
    fn exile_top_choose_execute_exile_top_and_choose_for_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u16, duration: ImpulseDuration, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_exile_top_choose_execute_exile_top_and_choose_for_play(state, catalog, entry, count, duration, path) }
    fn exploit_exploitrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::exploit::ExploitRequest>, Error> { self.0.disp_exploit_exploitrequest_prepare(state, catalog, entry) }
    fn extra_combat_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: ExtraCombatPlan,) -> Result<DEffectProgress, Error> { self.0.disp_extra_combat_execute(state, catalog, entry, path, plan) }
    fn gain_control_apply_exchange_permanent_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef,) -> Result<bool, Error> { self.0.disp_gain_control_apply_exchange_permanent_control(state, journal, entry, left, right) }
    fn gain_control_apply_gain_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target_slot: u8, duration: Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>,) -> Result<bool, Error> { self.0.disp_gain_control_apply_gain_control(state, journal, entry, target_slot, duration, source_bound, source_snapshot) }
    fn gain_control_apply_give_control(&self,  state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ControlTarget, recipient: &RecipientRef, duration: Duration,) -> Result<bool, Error> { self.0.disp_gain_control_apply_give_control(state, catalog, journal, entry, target, recipient, duration) }
    fn gain_control_give_source_to_unique_maximum(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric,) -> Result<bool, Error> { self.0.disp_gain_control_give_source_to_unique_maximum(state, catalog, entry, metric) }
    fn gain_control_set_announced_creatures(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<Vec<ObjectRef>, Error> { self.0.disp_gain_control_set_announced_creatures(state, catalog, entry, groups) }
    fn gain_control_set_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool,) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_execute(state, catalog, entry, predicate, duration, untap, haste, untap_before_control) }
    fn gain_control_set_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_execute_announced(state, catalog, entry, groups) }
    fn gain_control_set_execute_paid_x_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_execute_paid_x_control(state, catalog, entry, groups) }
    fn gain_control_set_execute_role_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_execute_role_control(state, catalog, entry, groups) }
    fn gain_control_set_give_other_controlled_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_give_other_controlled_permanents(state, catalog, entry) }
    fn gain_control_set_restore_to_owners(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, required_type: Option<np_card_program::artifacts::CardType>, nontoken_only: bool,) -> Result<DEffectProgress, Error> { self.0.disp_gain_control_set_restore_to_owners(state, catalog, entry, required_type, nontoken_only) }
    fn goad_detain_opposing_nonlands(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum_mana_value: u16,) -> Result<DEffectProgress, Error> { self.0.disp_goad_detain_opposing_nonlands(state, catalog, entry, maximum_mana_value) }
    fn goad_execute_creature_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::GoadCreatureScope,) -> Result<DEffectProgress, Error> { self.0.disp_goad_execute_creature_set(state, catalog, entry, scope) }
    fn goad_execute_goad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool,) -> Result<DEffectProgress, Error> { self.0.disp_goad_execute_goad(state, catalog, entry, permanent, rest_of_game) }
    fn goad_execute_goad_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanents: &[ObjectRef], rest_of_game: bool,) -> Result<GoadBatchResult, Error> { self.0.disp_goad_execute_goad_many(state, catalog, entry, permanents, rest_of_game) }
    fn graveyard_aura_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: ZoneDraft,) -> Result<DEffectProgress, Error> { self.0.disp_graveyard_aura_commit(state, catalog, entry, minimum, draft) }
    fn graveyard_aura_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_graveyard_aura_proposals(state, catalog, entry, minimum) }
    fn keyword_share_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, suite: CombatKeywordSuite,) -> Result<DEffectProgress, Error> { self.0.disp_keyword_share_execute(state, catalog, entry, suite) }
    fn kinship_execute_kinship_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, current_path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_kinship_execute_kinship_reveal(state, catalog, entry, operation, current_path) }
    fn land_animation_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, base: LandAnimationBase, color: ManaColor, subtype: &str, keywords: &[Keyword],) -> Result<DEffectProgress, Error> { self.0.disp_land_animation_execute(state, catalog, entry, base, color, subtype, keywords) }
    fn land_animation_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[Keyword],) -> Result<DEffectProgress, Error> { self.0.disp_land_animation_execute_announced(state, catalog, entry, amount, subtype, keywords) }
    fn layers_copyvalues_from_snapshot(&self, snapshot: &TextBoxSnapshot) -> np_rules_state_data::layers::CopyValues {
        layers::CopyValues {
            name: Some(snapshot.name.clone()),
            text: Some(snapshot.text.clone()),
            executable_text: Some(snapshot.executable_text.clone()),
            abilities: Some(snapshot.abilities.clone()),
            mana_value: snapshot.mana_value,
            colors: Some(snapshot.colors.clone()),
            supertypes: Some(snapshot.supertypes.clone()),
            card_types: Some(snapshot.card_types.clone()),
            subtypes: Some(snapshot.subtypes.clone()),
            power: Some(snapshot.power),
            toughness: Some(snapshot.toughness),
            keywords: None,
        }
    }
    fn layers_add_card_types_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, types: Vec<CardType>,) -> Result<bool, Error> {
        crate::layers_shim::add_card_types_until_end_of_turn(&self.0, state, catalog, target, types)
    }
    fn layers_add_copy_values_for_duration(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], values: CopyValues, duration: Duration,) -> Result<bool, Error> {
        crate::layers_shim::add_copy_values_for_duration(&self.0, state, catalog, recipients, values, duration)
    }
    fn layers_add_creature_subtype_persistent(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, subtype: String,) -> Result<bool, Error> {
        crate::layers_shim::add_creature_subtype_persistent(&self.0, state, catalog, target, subtype)
    }
    fn layers_add_creature_subtype_set_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], set: np_card_program::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>,) -> Result<bool, Error> {
        crate::layers_shim::add_creature_subtype_set_until_end_of_turn(&self.0, state, catalog, recipients, set, delta)
    }
    fn layers_add_declaration_restriction_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, rule: DeclarationRestriction,) -> Result<(), Error> {
        crate::layers_shim::add_declaration_restriction_until_end_of_turn(&self.0, state, catalog, target, rule)
    }
    fn layers_add_modifier_through_next_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], controller: SeatId, modifier: Modifier,) -> Result<bool, Error> {
        crate::layers_shim::add_modifier_through_next_turn(&self.0, state, catalog, recipients, controller, modifier)
    }
    fn layers_add_permanent_color_until_end_of_turn(&self,  state:&mut State, catalog:&Catalog, target:ObjectRef, color:ManaColor,) -> Result<(),Error> {
        crate::layers_shim::add_permanent_color_until_end_of_turn(&self.0, state, catalog, target, color)
    }
    fn layers_add_subtypes_and_modifier_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, added_subtypes: Vec<String>, modifier: Option<Modifier>,) -> Result<(), Error> {
        crate::layers_shim::add_subtypes_and_modifier_until_end_of_turn(&self.0, state, catalog, target, added_subtypes, modifier)
    }
    fn layers_add_switch_pt_for_duration(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], duration: Duration,) -> Result<bool, Error> {
        crate::layers_shim::add_switch_pt_for_duration(&self.0, state, catalog, recipients, duration)
    }
    fn layers_add_until_controller_next_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, controller: SeatId, change: np_card_program::artifacts::instruction::NextTurnCreatureChange,) -> Result<(), Error> {
        crate::layers_shim::add_until_controller_next_turn(&self.0, state, catalog, target, controller, change)
    }
    fn layers_add_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: Modifier,) -> Result<(), Error> {
        crate::layers_shim::add_until_end_of_turn(&self.0, state, catalog, target, modifier)
    }
    fn layers_add_until_end_of_turn_set(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: Modifier,) -> Result<(), Error> {
        crate::layers_shim::add_until_end_of_turn_set(&self.0, state, catalog, recipients, modifier)
    }
    fn layers_add_while_source_tapped(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, target: ObjectRef, modifier: Modifier,) -> Result<bool, Error> {
        crate::layers_shim::add_while_source_tapped(&self.0, state, catalog, source, target, modifier)
    }
    fn layers_add_while_source_tapped_set(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, recipients: &[ObjectRef], modifier: Modifier,) -> Result<bool, Error> {
        crate::layers_shim::add_while_source_tapped_set(&self.0, state, catalog, source, recipients, modifier)
    }
    fn layers_add_zone_object_keywords(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, keywords: Vec<Keyword>,) -> Result<(), Error> {
        crate::layers_shim::add_zone_object_keywords(&self.0, state, catalog, target, keywords)
    }
    fn layers_current_characteristics(&self,  state: &State, catalog: &Catalog, target: ObjectRef,) -> Result<Option<CharacteristicFacts>, Error> {
        crate::layers_shim::current_characteristics(&self.0, state, catalog, target)
    }
    fn layers_match_outcome_prohibited(&self, state: &State, catalog: &Catalog, seat: SeatId, winning: bool) -> Result<bool, Error> {
        crate::layers_shim::match_outcome_prohibited(&crate::layers_shim::CharacteristicRead::new(self.0.layer_host(), state, catalog), seat, winning)
    }
    fn layers_matches(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool {
        crate::layers_shim::matches(facts, predicate, to_rt_match_layers(context))
    }
    fn layers_predicates_matches_with_state(&self,  state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: MatchContext,) -> bool {
        crate::layers_shim::matches_with_state(self.0.layer_host(), state, catalog, card, facts, query, to_rt_match_layers(context))
    }
    fn layers_read_source_stat(&self,  state: &State, catalog: &Catalog, source: ObjectRef, characteristic: EffectiveStat,) -> Result<Option<i32>, Error> {
        crate::layers_shim::read_source_stat(&self.0, state, catalog, source, characteristic)
    }
    fn layers_select_battlefield(&self,  state: &State, catalog: &Catalog, query: &ObjectPredicate, context: MatchContext,) -> Result<Vec<ObjectRef>, Error> {
        crate::layers_shim::select_battlefield(self.0.layer_host(), state, catalog, query, to_rt_match_layers(context))
    }
    fn layers_set_base_characteristic_persistent(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>,) -> Result<bool, Error> {
        crate::layers_shim::set_base_characteristic_persistent(&self.0, state, catalog, target, base_power, base_toughness)
    }
    fn layers_set_basic_land_type_for_duration(&self,  state:&mut State, catalog:&Catalog, recipients:&[ObjectRef], basic_land_type:BasicLandType, duration:Duration,) -> Result<bool,Error> {
        crate::layers_shim::set_basic_land_type_for_duration(&self.0, state, catalog, recipients, basic_land_type, duration)
    }
    fn layers_set_basic_land_type_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], basic_land_type: BasicLandType,) -> Result<bool, Error> {
        crate::layers_shim::set_basic_land_type_until_end_of_turn(&self.0, state, catalog, recipients, basic_land_type)
    }
    fn layers_set_basic_land_type_while_bound(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, source: ObjectRef, basic: BasicLandType, requires_presence: bool,) -> Result<bool, Error> {
        crate::layers_shim::set_basic_land_type_while_bound(&self.0, state, catalog, target, source, basic, requires_presence)
    }
    fn layers_set_controller_creature_bases_to_hand_size(&self,  state: &mut State, catalog: &Catalog, controller: np_rules_state_data::state::SeatId,) -> Result<bool, Error> {
        crate::layers_shim::set_controller_creature_bases_to_hand_size(&self.0, state, catalog, controller)
    }
    fn layers_set_creature_type_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], creature_type: String,) -> Result<bool, Error> {
        crate::layers_shim::set_creature_type_until_end_of_turn(&self.0, state, catalog, recipients, creature_type)
    }
    fn layers_set_source_characteristics_for_duration(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration,) -> Result<bool, Error> {
        crate::layers_shim::set_source_characteristics_for_duration(&self.0, state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
    }
    fn layers_set_source_characteristics_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool,) -> Result<bool, Error> {
        crate::layers_shim::set_source_characteristics_until_end_of_turn(&self.0, state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities)
    }
    fn layers_set_source_characteristics_with_protection(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, protection_color: Option<ManaColor>, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration,) -> Result<bool, Error> {
        crate::layers_shim::set_source_characteristics_with_protection(&self.0, state, catalog, target, protection_color, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
    }
    fn layers_set_stack_spell_color(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, colors: Vec<ManaColor>,) -> Result<(), Error> {
        crate::layers_shim::set_stack_spell_color(&self.0, state, catalog, source, colors)
    }
    fn layers_suppress_source_damage_rule(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, id: String, announcement: np_rules_state_data::events::EventId,) -> Result<bool, Error> {
        crate::layers_shim::suppress_source_damage_rule(&self.0, state, catalog, source, id, announcement)
    }
    fn library_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, instruction: LibraryInstruction,) -> Result<LibraryProgress, Error> { self.0.disp_library_begin(state, catalog, entry, path, instruction) }
    fn library_finish_creature_window(&self,  state:&mut State, catalog:&Catalog, entry:&StackEntry, looked:usize, bottom:usize, into_hand:bool,) -> Result<DEffectProgress,Error> { self.0.disp_library_finish_creature_window(state, catalog, entry, looked, bottom, into_hand) }
    fn library_look_at_each_library_top(&self,  state: &mut State, _catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_library_look_at_each_library_top(state, _catalog, entry) }
    fn library_mill_enchanted_player_by_graveyard_arrivals(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_library_mill_enchanted_player_by_graveyard_arrivals(state, catalog, entry) }
    fn library_reveal_each_top_lose_mana_value_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_library_reveal_each_top_lose_mana_value_to_hand(state, catalog, entry) }
    fn library_reveal_top_draw_if_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_library_reveal_top_draw_if_creature(state, catalog, entry) }
    fn library_piles_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_library_piles_begin(state, catalog, entry, path) }
    fn linked_exile_cohorts_battlefield_creature_sacrifice_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_linked_exile_cohorts_battlefield_creature_sacrifice_proposals(state, catalog, entry) }
    fn linked_exile_cohorts_cast_entry_exchange_cause(&self,  entry: &StackEntry,) -> Result<np_rules_state_data::events::EventId, Error> { self.0.disp_linked_exile_cohorts_cast_entry_exchange_cause(entry) }
    fn linked_exile_cohorts_cast_entry_exchange_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_linked_exile_cohorts_cast_entry_exchange_proposals(state, catalog, entry, operation) }
    fn linked_exile_commit_linked_exile_setup(&self,  state: &mut State, entry: &StackEntry, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival],) -> Result<bool, Error> { self.0.disp_linked_exile_commit_linked_exile_setup(state, entry, lifetime, arrivals) }
    fn linked_exile_committed_subtype_draw(&self, state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error> { self.0.disp_linked_exile_committed_subtype_draw(state, entry, subtypes) }
    fn linked_exile_finish_subtype_counter_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], subtype: &str, counter: &LinkedEntryCounter,) -> Result<(), Error> { self.0.disp_linked_exile_finish_subtype_counter_return(state, catalog, entry, arrivals, subtype, counter) }
    fn linked_exile_grant_arrival_keyword(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], keyword: np_card_program::artifacts::Keyword,) -> Result<(), Error> { self.0.disp_linked_exile_grant_arrival_keyword(state, catalog, entry, arrivals, keyword) }
    fn linked_exile_linked_exile_setup_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_linked_exile_linked_exile_setup_proposals(state, catalog, entry, lifetime, subject) }
    fn linked_exile_owner_return_proposals(&self,  state: &State, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_linked_exile_owner_return_proposals(state, entry) }
    fn linked_exile_place_return_entry_counters(&self,  state: &mut State, catalog: &Catalog, arrivals: &[ZoneArrival], entry_counters: &[LinkedEntryCounter], cause: Option<EventId>,) -> Result<(), Error> { self.0.disp_linked_exile_place_return_entry_counters(state, catalog, arrivals, entry_counters, cause) }
    fn linked_exile_start_linked_exile_setup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_linked_exile_start_linked_exile_setup(state, catalog, entry, lifetime, subject, path) }
    fn lone_blocker_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, except: Option<ObjectRef>,) -> Result<DEffectProgress, Error> { self.0.disp_lone_blocker_commit(state, catalog, entry, except) }
    fn mana_op_execute_entry_land_subtype(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:ManaColor,subtype:&str,) -> Result<Option<ManaEffectOutcome>, Error> { self.0.disp_mana_op_execute_entry_land_subtype(state, catalog, entry, color, subtype) }
    fn mana_op_execute_for_recipient(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: ManaColor, amount: &AmountExpr, retain_until: ManaRetention, spend_restriction: Option<ManaSpendRestriction>, recipient: ManaRecipient,) -> Result<Option<ManaEffectOutcome>, Error> { self.0.disp_mana_op_execute_for_recipient(state, catalog, entry, color, amount, retain_until, spend_restriction, recipient) }
    fn manifest_execute_manifest_dread(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<ObjectRef>, cause: Option<EventId>,) -> Result<ManifestDreadResult, Error> { self.0.disp_manifest_execute_manifest_dread(state, catalog, actor, domain, selected, cause) }
    fn manifest_execute_manifest_top(&self,  state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, cause: Option<EventId>,) -> Result<Option<ManifestResult>, Error> { self.0.disp_manifest_execute_manifest_top(state, catalog, owner, controller, cause) }
    fn manifest_execute_manifest_top_attach_source_as_aura(&self,  state: &mut State, catalog: &Catalog, source: Option<ObjectRef>, controller: SeatId, cause: Option<EventId>,) -> Result<bool, Error> { self.0.disp_manifest_execute_manifest_top_attach_source_as_aura(state, catalog, source, controller, cause) }
    fn manifest_place_manifest_result_counters(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, result: ManifestResult, count: u32,) -> Result<(), Error> { self.0.disp_manifest_place_manifest_result_counters(state, catalog, actor, result, count) }
    fn manifest_target_controller(&self, state: &State, catalog:&Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<SeatId>, Error> { self.0.disp_manifest_target_controller(state, catalog, entry) }
    fn modal_occurrence_active<'a>(&self,  catalog: &'a Catalog, ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Option<Occurrence<'a>>, Error> { self.0.disp_modal_occurrence_active(catalog, ability, entry) }
    fn modal_occurrence_frame(&self, catalog: &Catalog, entry: &StackEntry) -> Result<Option<StackEntry>, Error> { self.0.disp_modal_occurrence_frame(catalog, entry) }
    fn modal_occurrence_legal(&self, catalog: &Catalog, state: &State, scoped: &StackEntry) -> Result<bool, Error> { self.0.disp_modal_occurrence_legal(catalog, state, scoped) }
    fn mode_body_at<'body>(&self,  bodies: &[AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<AdmittedInstruction<'body>>, Error> { self.0.disp_mode_body_at(bodies, stack_instruction) }
    fn mode_body_at_checked_occurrence<'body>(&self,  bodies: &[AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<AdmittedInstruction<'body>>, Error> { self.0.disp_mode_body_at_checked_occurrence(bodies, stack_instruction) }
    fn modifiers_attach_entry_to_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error> { self.0.disp_modifiers_attach_entry_to_target(state, catalog, entry, target) }
    fn modifiers_attach_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, target: ObjectRef, purpose: AttachmentPurpose<'_>,) -> Result<bool, Error> { self.0.disp_modifiers_attach_equipment(state, catalog, entry, source, target, purpose) }
    fn modifiers_attach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error> { self.0.disp_modifiers_attach_source(state, catalog, entry, target) }
    fn modifiers_attach_source_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_modifiers_attach_source_to_entry(state, catalog, entry) }
    fn modifiers_attach_target_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, to_source: bool,) -> Result<bool, Error> { self.0.disp_modifiers_attach_target_equipment(state, catalog, entry, to_source) }
    fn modifiers_attach_target_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<bool, Error> { self.0.disp_modifiers_attach_target_to_entry(state, catalog, entry, target) }
    fn modifiers_double_target_power_by_announced_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_modifiers_double_target_power_by_announced_x(state, catalog, entry) }
    fn modifiers_grant_temporary_land_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: np_card_program::artifacts::continuous::TemporaryLandMana,) -> Result<DEffectProgress, Error> { self.0.disp_modifiers_grant_temporary_land_mana(state, catalog, entry, grant) }
    fn modifiers_growth_of_turned_face_up_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32,) -> Result<bool, Error> { self.0.disp_modifiers_growth_of_turned_face_up_creature(state, catalog, entry, power, toughness) }
    fn modifiers_modify_bound_attacker_dynamic(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword],) -> Result<bool, Error> { self.0.disp_modifiers_modify_bound_attacker_dynamic(state, catalog, entry, power_amount, toughness_amount, keywords) }
    fn modifiers_modify_bound_entry_object(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> { self.0.disp_modifiers_modify_bound_entry_object(state, catalog, entry, modifier) }
    fn modifiers_modify_counted_attacker(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: np_card_program::artifacts::instruction::AttackerCount,) -> Result<bool, Error> { self.0.disp_modifiers_modify_counted_attacker(state, catalog, entry, count) }
    fn modifiers_modify_power_cost_permanent(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> { self.0.disp_modifiers_modify_power_cost_permanent(state, catalog, entry, modifier) }
    fn modifiers_modify_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier,) -> Result<bool, Error> { self.0.disp_modifiers_modify_selection(state, catalog, entry, predicate, modifier) }
    fn modifiers_modify_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> { self.0.disp_modifiers_modify_source(state, catalog, entry, modifier) }
    fn modifiers_modify_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, modifier: &Modifier, condition: Option<&ObjectPredicate>,) -> Result<bool, Error> { self.0.disp_modifiers_modify_target(state, catalog, entry, target, modifier, condition) }
    fn modifiers_multiply_stats(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: &np_card_program::artifacts::instruction::MultiplyStatsTarget, stat: np_card_program::artifacts::instruction::MultipliedStat, factor: u32, keywords: &[Keyword], bound_target: Option<ObjectRef>,) -> Result<bool, Error> { self.0.disp_modifiers_multiply_stats(state, catalog, entry, target, stat, factor, keywords, bound_target) }
    fn modifiers_tap_and_unattach_enchanted_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_modifiers_tap_and_unattach_enchanted_equipment(state, catalog, entry) }
    fn modifiers_unattach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_modifiers_unattach_source(state, catalog, entry) }
    fn move_library_execute_move_source_to_owner_zone(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, destination: Zone, position: Option<LibraryPosition>, path: Option<&InstructionPath>,) -> Result<DEffectProgress, Error> { self.0.disp_move_library_execute_move_source_to_owner_zone(state, catalog, entry, destination, position, path) }
    fn move_library_execute_move_to_owner_library(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, position: LibraryPosition, path: Option<&InstructionPath>,) -> Result<DEffectProgress, Error> { self.0.disp_move_library_execute_move_to_owner_library(state, catalog, entry, target, position, path) }
    fn normalized_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<DEffectProgress>, Error> { self.0.disp_normalized_execute(state, catalog, entry, path) }
    fn optional_optionalmanarequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, price: &ManaCost, then_body: &[Operation], else_body: &[Operation],) -> Result<Option<np_rules_state_data::effects::optional::OptionalManaRequest>, Error> { self.0.disp_optional_optionalmanarequest_prepare(state, entry, instruction_path, payer_ref, price, then_body, else_body) }
    fn optional_optionalmanarequest_prepare_flexible(&self,  entry: &StackEntry, path: InstructionPath, cost: np_card_program::artifacts::instruction::FlexibleManaPrice,) -> Result<np_rules_state_data::effects::optional::OptionalManaRequest, Error> { self.0.disp_optional_optionalmanarequest_prepare_flexible(entry, path, cost) }
    fn optional_prepare_optional_hybrid_wb_mana(&self,  entry: &StackEntry, payer: SeatId, price: &ManaCost,) -> Result<ResolutionManaRequest, Error> { self.0.disp_optional_prepare_optional_hybrid_wb_mana(entry, payer, price) }
    fn optional_result_available(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> { self.0.disp_optional_result_available(state, catalog, entry) }
    fn optional_payment_optionalpaymentrequest_is_payable(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost,) -> Result<bool, Error> { self.0.disp_optional_payment_optionalpaymentrequest_is_payable(state, catalog, entry, payer_ref, cost) }
    fn optional_payment_optionalpaymentrequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, then_body: &[Operation], else_body: &[Operation], mandatory: bool,) -> Result<Option<np_rules_state_data::effects::optional_payment::OptionalPaymentRequest>, Error> { self.0.disp_optional_payment_optionalpaymentrequest_prepare(state, entry, instruction_path, payer_ref, cost, then_body, else_body, mandatory) }
    fn optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(state, catalog, entry, instruction_path) }
    fn own_commander_execute_owned_commander_mv_draw_lose_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_own_commander_execute_owned_commander_mv_draw_lose_life(state, catalog, entry, path) }
    fn own_commander_execute_return_own_commander_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_own_commander_execute_return_own_commander_to_hand(state, catalog, entry, path) }
    fn parley_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, reward: &ParleyReward,) -> Result<DEffectProgress, Error> { self.0.disp_parley_resolve(state, catalog, entry, reward) }
    fn path_after_child_commit(&self,  catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error> { self.0.disp_path_after_child_commit(catalog, entry, path) }
    fn path_enter_branch(&self,  operation: &Operation, path: &InstructionPath, branch: InstructionBranch,) -> Result<Option<InstructionPath>, Error> { self.0.disp_path_enter_branch(operation, path, branch) }
    fn path_operation_at<'a>(&self,  catalog: &'a Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<&'a Operation, Error> { self.0.disp_path_operation_at(catalog, entry, path) }
    fn path_select_branch(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error> { self.0.disp_path_select_branch(state, catalog, entry, operation, path) }
    fn player_hit_player_hit(&self,  state: &State, entry: &StackEntry, self_combat: bool,) -> Result<(ObjectRef, SeatId), Error> { self.0.disp_player_hit_player_hit(state, entry, self_combat) }
    fn player_hit_resolve_received_combat_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, controller_gains: bool,) -> Result<DEffectProgress, Error> { self.0.disp_player_hit_resolve_received_combat_life(state, catalog, entry, controller_gains) }
    fn prevention_apply(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, damage_kind: DamagePreventionKind, application_group: Option<&str>, scope: Option<&DamagePreventionScope>, aftermath: Option<&ShieldAftermath>,) -> Result<bool, Error> { self.0.disp_prevention_apply(state, catalog, entry, subject, mode, damage_kind, application_group, scope, aftermath) }
    fn prevention_apply_redirection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: DamageRedirectionScope, destination: DamageRedirectionDestination, maximum_damage: Option<u32>, consume_on_application: bool,) -> Result<bool, Error> { self.0.disp_prevention_apply_redirection(state, catalog, entry, scope, destination, maximum_damage, consume_on_application) }
    fn prevention_apply_target_players_creature_combat(&self,  state: &mut State, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_prevention_apply_target_players_creature_combat(state, entry) }
    fn private_selection_apnapchoice_begin_with_payments(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<ApnapStep, Error> { self.0.disp_private_selection_apnapchoice_begin_with_payments(state, catalog, entry, path) }
    fn private_selection_privatechoice_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_state_data::effects::private_selection::PrivateChoice, Error> { self.0.disp_private_selection_privatechoice_begin(state, catalog, entry, path) }
    fn private_selection_hand_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target: HandInspectionTarget, visibility: HandVisibility, chooser: HandChooser, action: HandInspectionAction, predicate: Option<&ObjectPredicate>, optional_owner_play_tax: Option<ManaCost>,) -> Result<HandInspectionProgress, Error> { self.0.disp_private_selection_hand_inspection_begin(state, catalog, entry, path, target, visibility, chooser, action, predicate, optional_owner_play_tax) }
    fn private_selection_hand_redraw_player(&self,  state: &State, entry: &StackEntry, event_player: bool,) -> Result<Option<SeatId>, Error> { self.0.disp_private_selection_hand_redraw_player(state, entry, event_player) }
    fn private_selection_target_library_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target_slot: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool,) -> Result<TargetLibraryInspectionProgress, Error> { self.0.disp_private_selection_target_library_inspection_begin(state, catalog, entry, path, target_slot, count, mode, opponent_only) }
    fn proliferate_proliferatechoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::proliferate::ProliferateChoice>, Error> { self.0.disp_proliferate_proliferatechoice_prepare(state, entry) }
    fn proliferate_double_controller_counters(&self, state: &mut State, entry: &StackEntry) -> Result<DEffectProgress, Error> { self.0.disp_proliferate_double_controller_counters(state, entry) }
    fn proliferate_increment_target_counter_kinds(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: Target,) -> Result<DEffectProgress, Error> { self.0.disp_proliferate_increment_target_counter_kinds(state, catalog, entry, target) }
    fn proliferate_remaining_for_creature_arrivals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<(np_card_program::artifacts::InstructionPath, usize), Error> { self.0.disp_proliferate_remaining_for_creature_arrivals(state, catalog, entry) }
    fn public_object_choice_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<DestructionProposal>, Error> { self.0.disp_public_object_choice_destruction_proposals(state, catalog, entry, choice) }
    fn public_object_choice_force_sole_least(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<DEffectProgress>, Error> { self.0.disp_public_object_choice_force_sole_least(state, catalog, entry, operation, path) }
    fn public_object_choice_is_land_return_or_discard(&self, operation: &Operation) -> bool {
        use np_card_program::artifacts::{ApnapAction, ApnapZone, ObjectPredicate, RecipientRef};
        matches!(operation, Operation::ChooseOption { player: RecipientRef::Controller, target: None, options }
            if matches!(options.as_slice(), [discard, land]
                if matches!(land.as_slice(), [Operation::ChoosePublicObject { choice: PublicObjectChoice::ControlledLandToHand }])
                    && matches!(discard.as_slice(), [Operation::ChooseCardsApnap { selection }]
                        if selection.players == RecipientRef::Controller && selection.action == ApnapAction::Discard
                            && selection.zone == ApnapZone::Hand && selection.count == 1 && selection.hidden
                            && selection.count_expr.is_none() && selection.minimum.is_none() && selection.alternative_discard.is_none()
                            && selection.predicate == (ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() }))))
    }
    fn public_object_choice_slot(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Option<ChoiceSlot>, Error> { self.0.disp_public_object_choice_slot(state, catalog, entry, choice) }
    fn public_object_choice_zone_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_public_object_choice_zone_proposals(state, catalog, entry, choice) }
    fn put_graveyard_targets_in_library_announced_player(&self, entry: &StackEntry) -> Result<SeatId, Error> { self.0.disp_put_graveyard_targets_in_library_announced_player(entry) }
    fn put_graveyard_targets_in_library_announced_player_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_put_graveyard_targets_in_library_announced_player_proposals(state, catalog, entry) }
    fn put_graveyard_targets_in_library_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, position: LibraryPosition, scope: GraveyardTargetScope, path: Option<&InstructionPath>,) -> Result<DEffectProgress, Error> { self.0.disp_put_graveyard_targets_in_library_execute(state, catalog, entry, position, scope, path) }
    fn put_graveyard_targets_in_library_valid_announced_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<SeatId>, Error> { self.0.disp_put_graveyard_targets_in_library_valid_announced_player(state, catalog, entry) }
    fn reanimation_entry_counters(&self,  operation: &Operation, proposals: &[ZoneProposal],) -> Vec<np_rules_state_data::events::ConditionalEntryCounter> { self.0.disp_reanimation_entry_counters(operation, proposals) }
    fn reanimation_expected_arrival(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<ObjectRef, Error> { self.0.disp_reanimation_expected_arrival(state, catalog, entry, operation) }
    fn reanimation_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, operation: &Operation, expected: ObjectRef, arrivals: &[np_rules_state_data::events::ZoneArrival],) -> Result<DEffectProgress, Error> { self.0.disp_reanimation_finish(state, catalog, entry, path, operation, expected, arrivals) }
    fn reanimation_is_followup_return(&self, operation: &Operation) -> bool { self.0.disp_reanimation_is_followup_return(operation) }
    fn reanimation_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_reanimation_proposals(state, catalog, entry, operation) }
    fn reanimation_riders_choose_returned_creature_counter(&self,  state: &State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<DEffectProgress, Error> { self.0.disp_reanimation_riders_choose_returned_creature_counter(state, entry, arrivals) }
    fn reanimation_riders_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider, arrivals: &[ZoneArrival],) -> Result<(), Error> { self.0.disp_reanimation_riders_finish(state, catalog, entry, rider, arrivals) }
    fn reanimation_riders_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_reanimation_riders_proposals(state, catalog, entry, rider) }
    fn remove_from_combat_execute_ordered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool,) -> Result<DEffectProgress, Error> { self.0.disp_remove_from_combat_execute_ordered(state, catalog, entry, subject, untap_before, untap_after) }
    fn result_draws_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, result: DrawResultSource,) -> Result<DEffectProgress, Error> { self.0.disp_result_draws_execute(state, catalog, entry, result) }
    fn return_random_gy_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: RandomGraveyardCount, subject: RandomGraveyardSubject, subtype: Option<&str>, creature_to_battlefield: bool,) -> Result<DEffectProgress, Error> { self.0.disp_return_random_gy_execute(state, catalog, entry, count, subject, subtype, creature_to_battlefield) }
    fn reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: Option<ManaColor>, followup: ColoredHandFollowup,) -> Result<Option<np_rules_state_data::effects::reveal_colored_hand::RevealColoredHandChoice>, Error> { self.0.disp_reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(state, catalog, entry, color, followup) }
    fn reveal_colored_hand_execute_followup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, followup: &ColoredHandFollowup, count: usize,) -> Result<DEffectProgress, Error> { self.0.disp_reveal_colored_hand_execute_followup(state, catalog, entry, actor, followup, count) }
    fn reveal_until_prefix_plan(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool,) -> Result<PrefixPlan, Error> { self.0.disp_reveal_until_prefix_plan(state, catalog, entry, damaged_player) }
    fn reveal_until_resolve_prefix(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, damaged_player: bool, first: bool,) -> Result<DEffectProgress, Error> { self.0.disp_reveal_until_resolve_prefix(state, catalog, entry, path, damaged_player, first) }
    fn revealed_exile_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, targeted: bool,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_revealed_exile_proposals(state, catalog, entry, targeted) }
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId> { self.0.disp_scheduler_apnap_order(state) }
    fn scheduler_copy_stack_item_during_resolution(&self,  catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>,) -> Result<Option<StackId>, Error> { self.0.disp_scheduler_copy_stack_item_during_resolution(catalog, state, parent, original, targets) }
    fn scheduler_counter_opponents_stack_abilities(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_scheduler_counter_opponents_stack_abilities(state, catalog, entry) }
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot { self.0.disp_scheduler_damage_replacement_slot(choice) }
    fn scheduler_damage_source_choice_slot(&self, candidates: &[ObjectRef]) -> Result<ChoiceSlot, Error> { self.0.disp_scheduler_damage_source_choice_slot(candidates) }
    fn scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot { self.0.disp_scheduler_destruction_replacement_slot(choice) }
    fn scheduler_exile_stack_spells(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<bool, Error> { self.0.disp_scheduler_exile_stack_spells(state, catalog, entry, operation) }
    fn scheduler_move_spell_by_effect(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_card_program::artifacts::instruction::MixedOwnerDestination,) -> Result<bool, Error> { self.0.disp_scheduler_move_spell_by_effect(catalog, state, resolving, target, destination) }
    fn scheduler_optional_effect_slot(&self) -> ChoiceSlot { self.0.disp_scheduler_optional_effect_slot() }
    fn scheduler_placement_granted_stack_program(&self,  catalog: &Catalog, state: &State, entry: &StackEntry,) -> Option<AbilityDefinition> { self.0.disp_scheduler_placement_granted_stack_program(catalog, state, entry) }
    fn scheduler_return_spell_to_hand(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,) -> Result<bool, Error> { self.0.disp_scheduler_return_spell_to_hand(catalog, state, resolving, target) }
    fn scheduler_schedule_extra_turn(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error> { self.0.disp_scheduler_schedule_extra_turn(catalog, state, entry, path) }
    fn scheduler_schedule_turn_skip(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error> { self.0.disp_scheduler_schedule_turn_skip(catalog, state, entry, path) }
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry] { self.0.disp_scheduler_stack(state) }
    fn scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState { self.0.disp_scheduler_turn(state) }
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> { self.0.disp_scheduler_zone_choice_slot(choice) }
    fn search_departed_name_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, at: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_search_departed_name_begin(state, catalog, entry, at) }
    fn search_named_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, name: String, optional: bool,) -> Result<SearchNamedProgress, Error> { self.0.disp_search_named_begin(state, catalog, entry, instruction_path, name, optional) }
    fn search_named_begin_target_library(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, slot: u8, name: String, optional: bool,) -> Result<SearchNamedProgress, Error> { self.0.disp_search_named_begin_target_library(state, catalog, entry, instruction_path, slot, name, optional) }
    fn search_partition_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, partition: RevealedSearchPartition,) -> Result<DEffectProgress, Error> { self.0.disp_search_partition_begin(state, catalog, entry, path, partition) }
    fn seat_draw_offer_advance(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, offer: &DrawOffer) -> Result<DEffectProgress, Error> { self.0.disp_seat_draw_offer_advance(state, catalog, entry, offer) }
    fn seat_draw_offer_slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId) -> Result<ChoiceSlot, Error> { self.0.disp_seat_draw_offer_slot(state, catalog, entry, seat) }
    fn selection_targets_modify_controller_then_untap(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32, subtypes: Option<&[String]>,) -> Result<bool, Error> { self.0.disp_selection_targets_modify_controller_then_untap(state, catalog, entry, power, toughness, subtypes) }
    fn selection_targets_modify_target_bound_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, selector: &TargetBoundSelection, modifier: &Modifier, untap: bool,) -> Result<bool, Error> { self.0.disp_selection_targets_modify_target_bound_selection(state, catalog, entry, selector, modifier, untap) }
    fn soulbond_soulbondrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::soulbond::SoulbondRequest>, Error> { self.0.disp_soulbond_soulbondrequest_prepare(state, catalog, entry) }
    fn spell_gift_deliver(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<DEffectProgress, Error> { self.0.disp_spell_gift_deliver(state, catalog, entry, token) }
    fn spell_gift_skip_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming,) -> Result<bool, Error> { self.0.disp_spell_gift_skip_return(state, catalog, entry, timing) }
    fn spell_grants_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &np_card_program::artifacts::InstructionPath, benefits: &[CastBenefit],) -> Result<(), Error> { self.0.disp_spell_grants_publish(state, catalog, entry, path, benefits) }
    fn spell_names_named_hand_cast_after_another(&self,  state: &State, entry: &StackEntry, name: &str,) -> Result<bool, Error> { self.0.disp_spell_names_named_hand_cast_after_another(state, entry, name) }
    fn tap_state_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_execute(state, catalog, entry, predicate, tapped, exclude_source, target_player) }
    fn tap_state_execute_freeze_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::UntapSnapshotScope,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_execute_freeze_snapshot(state, catalog, entry, scope) }
    fn tap_state_execute_tap_lands_and_empty_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_execute_tap_lands_and_empty_mana(state, catalog, entry, target) }
    fn tap_state_execute_untap_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_execute_untap_snapshot(state, catalog, entry, predicate, target_player, use_target_player_untap) }
    fn tap_state_tap_selection_while_source_remains_tapped(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_tap_selection_while_source_remains_tapped(state, catalog, entry, predicate) }
    fn tap_state_tap_target_for_mana_value(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_tap_state_tap_target_for_mana_value(state, catalog, entry) }
    fn target_reveal_aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot { self.0.disp_target_reveal_aura_slot(choice) }
    fn target_reveal_begin_controller_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction,) -> Result<Option<RevealedTop>, Error> { self.0.disp_target_reveal_begin_controller_reveal(state, catalog, entry, instruction) }
    fn target_reveal_begin_defending_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<RevealedTop>, Error> { self.0.disp_target_reveal_begin_defending_reveal(state, catalog, entry) }
    fn target_reveal_begin_top_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, prior: &EffectResultReceipt,) -> Result<Option<RevealedTop>, Error> { self.0.disp_target_reveal_begin_top_reveal(state, catalog, entry, authored, prior) }
    fn target_reveal_commit_target_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, arrivals: &[ZoneArrival],) -> Result<EffectResultReceipt, Error> { self.0.disp_target_reveal_commit_target_shuffle(state, catalog, entry, authored, arrivals) }
    fn target_reveal_prepare_revealed_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, revealed: RevealedTop,) -> Result<DEffectProgress, Error> { self.0.disp_target_reveal_prepare_revealed_entry(state, catalog, entry, revealed) }
    fn target_reveal_reveal_creature_otherwise_may_bottom(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_target_reveal_reveal_creature_otherwise_may_bottom(state, catalog, entry, path) }
    fn target_reveal_reveal_land_tapped_or_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_target_reveal_reveal_land_tapped_or_draw(state, catalog, entry) }
    fn temporary_activation_definition<'a>(&self, catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition> { self.0.disp_temporary_activation_definition(catalog, id) }
    fn temporary_activation_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_temporary_activation_publish(state, catalog, entry) }
    fn tempt_begin_tempt_with_ring(&self,  ring_state: &mut RingState, state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<TemptProgress, Error> { self.0.disp_tempt_begin_tempt_with_ring(ring_state, state, catalog, entry) }
    fn throne_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_throne_start(state, catalog, entry, path) }
    fn time_travel_timetravelchoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::time_travel::TimeTravelChoice>, Error> { self.0.disp_time_travel_timetravelchoice_prepare(state, entry) }
    fn time_travel_adjust_all(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, add: bool, amount: u16,) -> Result<DEffectProgress, Error> { self.0.disp_time_travel_adjust_all(state, catalog, entry, add, amount) }
    fn token_die_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult,) -> Result<DEffectProgress, Error> { self.0.disp_token_die_execute(state, catalog, entry, token, result) }
    fn token_die_start_draw(&self, state:&mut State,catalog:&Catalog,entry:&StackEntry) -> Result<DEffectProgress,Error> { self.0.disp_token_die_start_draw(state, catalog, entry) }
    fn tokens_amass(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, subtype: &str, path: &np_card_program::artifacts::InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_amass(state, catalog, entry, amount, subtype, path) }
    fn tokens_attacking_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_attacking_begin(state, catalog, entry, operation) }
    fn tokens_copy_committed_graveyard_exiles(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], copies: np_card_program::artifacts::instruction::GraveyardExileCopies,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_copy_committed_graveyard_exiles(state, catalog, entry, arrivals, copies) }
    fn tokens_copy_departed_squad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_copy_departed_squad(state, catalog, entry, count) }
    fn tokens_create(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_create(state, catalog, entry, definition, actor, count, attack_this_combat) }
    fn tokens_create_attached_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, host: ObjectRef,) -> Result<bool, Error> { self.0.disp_tokens_create_attached_role(state, catalog, entry, definition, host) }
    fn tokens_create_by_source_counter_threshold(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, counter: np_card_program::artifacts::CounterKind, minimum: u32,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_create_by_source_counter_threshold(state, catalog, entry, token, counter, minimum) }
    fn tokens_create_controlled_token_copies(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subjects: TokenCopyBatchSubjects,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_create_controlled_token_copies(state, catalog, entry, subjects) }
    fn tokens_create_entry_x_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation],) -> Result<DEffectProgress, Error> { self.0.disp_tokens_create_entry_x_cohort(state, catalog, entry, body) }
    fn tokens_create_for_controllers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, controllers: Vec<SeatId>,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_create_for_controllers(state, catalog, entry, token, controllers) }
    fn tokens_create_grouped_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16,) -> Result<bool, Error> { self.0.disp_tokens_create_grouped_role(state, catalog, entry, token, group) }
    fn tokens_create_predefined_ability_tokens_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_create_predefined_ability_tokens_with_flags(state, catalog, entry, definition, recipient, count, tapped, attacking, cleanup) }
    fn tokens_create_then_attach(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId,) -> Result<(), Error> { self.0.disp_tokens_create_then_attach(state, catalog, entry, definition) }
    fn tokens_create_token_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], count: u32,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_create_token_cohort(state, catalog, entry, body, count) }
    fn tokens_create_token_copy_extended(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, origin: CopySpecOrigin, copy_exception: Option<&TokenCopyException>, temporary_keywords: &[Keyword], keyword_duration: Option<TokenKeywordDuration>,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_create_token_copy_extended(state, catalog, entry, source, controller, count, tapped, attacking, cleanup, origin, copy_exception, temporary_keywords, keyword_duration) }
    fn tokens_create_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_create_with_flags(state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat) }
    fn tokens_create_with_flags_and_base_pt(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_tokens_create_with_flags_and_base_pt(state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, base_pt) }
    fn tokens_declared_attack_actor(&self,  state: &State, entry: &StackEntry,) -> Result<Option<SeatId>, Error> { self.0.disp_tokens_declared_attack_actor(state, entry) }
    fn tokens_declared_attack_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, attacking: bool,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_declared_attack_execute(state, catalog, entry, token, attacking) }
    fn tokens_encore_execute_encore_tokens(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_encore_execute_encore_tokens(state, catalog, entry) }
    fn tokens_execute_choose_myriad_token_destinations(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_execute_choose_myriad_token_destinations(state, catalog, entry) }
    fn tokens_investigate_sequential(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, clue_token: &CardId, count: &InvestigateCount,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_investigate_sequential(state, catalog, entry, clue_token, count) }
    fn tokens_player_total_count(&self,  state: &State, actor: SeatId, measure: np_card_program::artifacts::instruction::TokenPlayerMeasure,) -> Result<u32, Error> { self.0.disp_tokens_player_total_count(state, actor, measure) }
    fn tokens_populate(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, path: &InstructionPath,) -> Result<DEffectProgress, Error> { self.0.disp_tokens_populate(state, catalog, entry, operation, path) }
    fn tokens_token_base_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expression: &AmountExpr,) -> Result<i32, Error> { self.0.disp_tokens_token_base_stat(state, catalog, entry, expression) }
    fn tomb_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, room: TombChoiceRoom,) -> Result<DEffectProgress, Error> { self.0.disp_tomb_begin(state, catalog, entry, path, room) }
    fn turn_result_tap_target_player_announced_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_turn_result_tap_target_player_announced_permanents(state, catalog, entry) }
    fn venture_limits_can_venture(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> { self.0.disp_venture_limits_can_venture(state, catalog, actor) }
    fn venture_wizard_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<DEffectProgress, Error> { self.0.disp_venture_wizard_start(state, catalog, entry) }
    fn zone_results_apply_movement_life_result(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, arrivals: &[ZoneArrival],) -> Result<bool, Error> { self.0.disp_zone_results_apply_movement_life_result(state, catalog, entry, operation, arrivals) }
    fn zone_results_clue_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], token: &np_card_program::artifacts::CardId,) -> Result<DEffectProgress, Error> { self.0.disp_zone_results_clue_after_graveyard_exile(state, catalog, entry, arrivals, token) }
    fn zone_results_departure_demands(&self,  catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>,) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error> { self.0.disp_zone_results_departure_demands(catalog, entry, path) }
    fn zone_results_drain_after_creature_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<DEffectProgress, Error> { self.0.disp_zone_results_drain_after_creature_exile(state, catalog, entry, arrivals) }
    fn zone_results_execute_recycle_graveyards_into_libraries(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, players: &RecipientRef, include_hand: bool, include_source: bool, nonland_only: bool, return_owned_commanders: bool, placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement,) -> Result<DEffectProgress, Error> { self.0.disp_zone_results_execute_recycle_graveyards_into_libraries(state, catalog, entry, players, include_hand, include_source, nonland_only, return_owned_commanders, placement) }
    fn zone_results_exile_attacking_opponent_top(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> { self.0.disp_zone_results_exile_attacking_opponent_top(state, catalog, entry, owner) }
    fn zone_results_exile_controller_top_for_free_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_zone_results_exile_controller_top_for_free_play(state, catalog, entry) }
    fn zone_results_exile_opponent_prefix_through_next_own_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> { self.0.disp_zone_results_exile_opponent_prefix_through_next_own_turn(state, catalog, entry, owner) }
    fn zone_results_exile_opponent_top_for_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> { self.0.disp_zone_results_exile_opponent_top_for_turn(state, catalog, entry, owner) }
    fn zone_results_exile_opponents_top_while_exiled(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_zone_results_exile_opponents_top_while_exiled(state, catalog, entry) }
    fn zone_results_exile_top_and_permit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: usize, graveyard_free: bool, duration: np_card_program::artifacts::library::ImpulseDuration,) -> Result<Vec<ObjectRef>, Error> { self.0.disp_zone_results_exile_top_and_permit(state, catalog, entry, count, graveyard_free, duration) }
    fn zone_results_exile_top_for_combat_impulse(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, mode: np_card_program::artifacts::library::CombatImpulse,) -> Result<bool, Error> { self.0.disp_zone_results_exile_top_for_combat_impulse(state, catalog, entry, mode) }
    fn zone_results_exile_top_grant_play_and_modify_source_power(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> { self.0.disp_zone_results_exile_top_grant_play_and_modify_source_power(state, catalog, entry) }
    fn zone_results_gain_returned_toughness(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, arrival: &np_rules_state_data::events::ZoneArrival,) -> Result<(), Error> { self.0.disp_zone_results_gain_returned_toughness(state, catalog, actor, arrival) }
    fn zone_results_life_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], outcome: GraveyardExileLife,) -> Result<DEffectProgress, Error> { self.0.disp_zone_results_life_after_graveyard_exile(state, catalog, entry, arrivals, outcome) }
    fn zone_results_life_from_destroy_target_subtype(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<DEffectProgress, Error> { self.0.disp_zone_results_life_from_destroy_target_subtype(state, catalog, entry, subtype) }
    fn zone_results_public_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, selection: &np_card_program::artifacts::instruction::PublicZoneSelection,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_zone_results_public_moves(state, catalog, entry, selection) }
    fn zone_results_public_moves_enters_tapped(&self,  selection: &np_card_program::artifacts::instruction::PublicZoneSelection, proposals: &[ZoneProposal],) -> Vec<ObjectRef> { self.0.disp_zone_results_public_moves_enters_tapped(selection, proposals) }
    fn zone_results_retained_player_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, group: &np_card_program::artifacts::action_targets::TargetGroup, destination: Zone,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_zone_results_retained_player_moves(state, catalog, entry, group, destination) }
    fn zone_results_selected_graveyard_exiles(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u16,) -> Result<Vec<ZoneProposal>, Error> { self.0.disp_zone_results_selected_graveyard_exiles(state, catalog, entry, maximum) }
    fn zone_results_validate_madness_cast_choice(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, exiled_object: ObjectRef, cast_instead: bool,) -> Result<Option<np_rules_state_data::events::MadnessRedirect>, Error> { self.0.disp_zone_results_validate_madness_cast_choice(state, catalog, entry, authored, exiled_object, cast_instead) }
    fn continuation_operation<'a>(&self, catalog: &'a Catalog, entry: &'a StackEntry, instruction_path: Option<&InstructionPath>, branch: Option<np_rules_state_data::effects::optional::OptionalBranch>) -> Result<&'a Operation, Error> { self.0.disp_continuation_operation(catalog, entry, instruction_path, branch) }
    fn validate_continuation_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, effect: &EffectContinuation) -> Result<(), Error> { self.0.disp_validate_continuation_binding(state, catalog, entry, effect) }
    fn private_choice_expose_look(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, entry: &StackEntry) -> Result<(), Error> { self.0.disp_private_choice_expose_look(request, state, entry) }
    fn private_choice_needs_choice(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> { self.0.disp_private_choice_needs_choice(request, state, catalog, entry) }
    fn private_choice_commit_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<DEffectProgress, Error> { self.0.disp_private_choice_commit_prohibited_shuffle(request, state, catalog, entry) }
    fn private_choice_requires_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool { self.0.disp_private_choice_requires_prohibited_shuffle(request) }
    fn private_choice_has_nonempty_variable_window(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool { self.0.disp_private_choice_has_nonempty_variable_window(request) }
    fn private_choice_commit_empty_remainder(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<DEffectProgress, Error> { self.0.disp_private_choice_commit_empty_remainder(request, state, catalog, entry) }
    fn attachments_prepare_aura_entry(&self, state: &State, catalog: &Catalog, source: ObjectRef, entry: AuraEntry) -> Result<AuraEntryProgress, Error> {
        let card = state.object(source)?;
                let def = catalog.card(&card.definition).ok_or_else(|| crate::invalid_state("aura definition missing"))?;
                let spec = def
                    .aura_enchant
                    .clone()
                    .or_else(|| events::attachments_bestowed_enchant(catalog, card))
                    .ok_or_else(|| crate::invalid_state("missing aura enchant spec"))?;
                events::attachments_prepare_aura_entry(&self.0, state, catalog, &spec, source, card.controller, to_rt_aura_entry(entry)).map(to_d_aura_entry_progress)
    }
    fn attachments_bestowed_enchant(&self, catalog: &Catalog, card: &Card) -> Option<np_card_program::artifacts::AuraEnchant> {
        events::attachments_bestowed_enchant(catalog, card)
    }
    fn card_has_bestow_enchant(&self, definition: &np_card_program::artifacts::CardDefinition) -> bool {
        np_card_program::artifacts::attachment::bestow_enchant(definition).is_some()
    }
    fn state_inspect_private_domain(&self, state: &State, actor: SeatId, owner: SeatId, scope: np_rules_state_data::state::PrivateZoneScope) -> Result<np_rules_state_data::state::PrivateDomain, StateError> {
        state.inspect_private_domain(actor, owner, scope)
    }
    fn state_commit_permanent_status_change(&self, state: &mut State, object: ObjectRef, change: PermanentStatusChange) -> Result<(), StateError> {
        let rt_change = match change {
            PermanentStatusChange::BecomeMonstrous(v) => np_rules_state::host::PermanentStatusChange::BecomeMonstrous(v),
            PermanentStatusChange::BecomeRenowned => np_rules_state::host::PermanentStatusChange::BecomeRenowned,
            PermanentStatusChange::Harness => np_rules_state::host::PermanentStatusChange::Harness,
            PermanentStatusChange::SetClassLevel { expected, level } => np_rules_state::host::PermanentStatusChange::SetClassLevel { expected, level },
            PermanentStatusChange::Unearth => np_rules_state::host::PermanentStatusChange::Unearth,
            PermanentStatusChange::BecomeSaddled => np_rules_state::host::PermanentStatusChange::BecomeSaddled,
            PermanentStatusChange::SolveCase => np_rules_state::host::PermanentStatusChange::SolveCase,
        };
        state.commit_permanent_status_change(object, rt_change).map(|_| ())
    }
    fn state_validate_reanimate_target(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<(), StateError> {
        state.validate_reanimate_target(catalog, target)
    }
    fn pending_owned_path<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a InstructionPath> { self.0.disp_pending_owned_path(pending) }
    fn pending_actor(&self, pending: &PendingInstruction) -> SeatId { self.0.disp_pending_actor(pending) }
    fn pending_held_zone_choice<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ZoneChoice> { self.0.disp_pending_held_zone_choice(pending) }
    fn pending_resolution_mana_request<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ResolutionManaRequest> { self.0.disp_pending_resolution_mana_request(pending) }
    fn continuation_optional_effect_body<'a>(&self, cont: &EffectContinuation, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]> { self.0.disp_continuation_optional_effect_body(cont, catalog, entry) }
    fn continuation_child_cast_offers(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<np_rules_state_data::wire::Offer>, Error> { self.0.disp_continuation_child_cast_offers(cont, state, catalog, entry) }
    fn continuation_quote_child_cast(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &np_rules_state_data::wire::Offer, prefix: &Selection) -> Result<PaymentQuote, Error> { self.0.disp_continuation_quote_child_cast(cont, state, catalog, entry, offer, prefix) }
    fn continuation_miracle_reveal_source(&self, cont: &EffectContinuation) -> Option<ObjectRef> { self.0.disp_continuation_miracle_reveal_source(cont) }
    fn continuation_choice_slots(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error> { self.0.disp_continuation_choice_slots(cont, state, catalog, entry) }
    fn continuation_authorized_library_prompt<'a>(&self, cont: &'a EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> { self.0.disp_continuation_authorized_library_prompt(cont, state, catalog, entry, viewer) }
    fn continuation_authorized_private_prompt(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error> { self.0.disp_continuation_authorized_private_prompt(cont, state, catalog, entry, viewer) }
    fn continuation_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt> { self.0.disp_continuation_tomb_prompt(cont) }
    fn draft_commit_zone_with_demands(&self, draft: ZoneDraft, state: &mut State, catalog: &Catalog, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> {
        events::commit_zone_change_with_demands(&self.0, state, catalog, take_zone_draft(draft)?, to_rt_demands(demands))
    }
    fn draft_commit_destruction_with_demands(&self, draft: DestructionDraft, state: &mut State, catalog: &Catalog, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<(Vec<ZoneArrival>, OpaqueValue), EventError> {
        let dep_demands = demands
            .into_iter()
            .map(|(k, d)| {
                (
                    k,
                    np_rules_events_departures::events::departures::DepartureDemand {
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
            .collect();
        let draft = take_destruction_draft(draft)?;
        let outcome = self.0.with_events_departures_host(|host| {
            np_rules_events_departures::events::destruction_regeneration::DestructionDraft::commit_with_demands(
                draft,
                host,
                state,
                catalog,
                dep_demands,
            )
        })?;
        let arrivals = outcome.arrivals.clone();
        Ok((arrivals, OpaqueValue(Arc::new(outcome))))
    }
    fn draft_as_effect_sacrifice(&self, draft: ZoneDraft) -> Result<ZoneDraft, EventError> {
        take_zone_draft(draft).map(|d| ZoneDraft(Arc::new(d.as_effect_sacrifice())))
    }
    fn draft_mark_source_sacrifice(&self, draft: &mut ZoneDraft, source: ObjectRef, controller: SeatId) -> Result<(), EventError> {
        std::sync::Arc::get_mut(&mut draft.0).ok_or(EventError::Invalid("ZoneDraft handle is shared"))?.downcast_mut::<events::ZoneDraft>().ok_or(EventError::Invalid("invalid ZoneDraft handle"))?.mark_source_sacrifice(source, controller)
    }
    fn draft_physical_battlefield_exile_departures(&self, draft: &ZoneDraft) -> Vec<ObjectRef> {
        draft.0.downcast_ref::<events::ZoneDraft>().map(|d| d.physical_battlefield_exile_departures().collect()).unwrap_or_default()
    }
    fn draft_enters_battlefield(&self, draft: &ZoneDraft, object: ObjectRef) -> bool {
        draft.0.downcast_ref::<events::ZoneDraft>().is_some_and(|d| d.enters_battlefield(object))
    }
    fn state_bank_play_permissions(&self, state: &mut State, proof: &FaceUpExileProof) -> Result<(), StateError> { self.0.disp_state_bank_play_permissions(state, proof) }
    fn state_bind_card_exile_links(&self, state: &mut State, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError> {
        state.bind_card_exile_links(source, lifetime, arrivals)
    }
    fn state_record_hand_knowledge(&self, state: &mut State, viewer: SeatId, owner: SeatId, refs: &[ObjectRef]) -> Result<(), StateError> {
        state.record_hand_knowledge(viewer, owner, refs)
    }
    fn state_scry_candidates(&self, state: &State, actor: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        state.scry_candidates(actor, count)
    }
    fn state_can_return_departed_permanent(&self, state: &State, catalog: &Catalog, object: ObjectRef, from: Zone) -> bool {
        state.can_return_departed_permanent(catalog, object, from)
    }
    fn state_draw(&self, state: &mut State, actor: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        state.draw(self.0.state_host(), actor, count)
    }
    fn state_grant_additional_land_play(&self, state: &mut State, seat: SeatId, event: EventId) -> Result<(), StateError> {
        state.grant_additional_land_play(seat, event)
    }
    fn state_lock_untap_while_source_controlled(&self, state: &mut State, target: ObjectRef, source: ObjectRef, controller: SeatId) -> Result<bool, StateError> {
        state.lock_untap_while_source_controlled(target, source, controller)
    }
    fn state_lock_untap_while_source_tapped(&self, state: &mut State, target: ObjectRef, source: ObjectRef, snapshot: SourceContinuitySnapshot) -> Result<bool, StateError> {
        state.lock_untap_while_source_tapped(target, source, snapshot)
    }
    fn state_start_source_continuity(&self, state: &mut State, source: ObjectRef) -> Result<SourceContinuitySnapshot, StateError> {
        state.start_source_continuity(source).map(|history| history.snapshot())
    }
    fn state_flip_permanent(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError> {
        state.flip_permanent(self.0.state_host(), catalog, object)
    }
    fn state_validate_madness_exiled_card(&self, state: &State, controller: SeatId, object: ObjectRef) -> Result<(), StateError> {
        state.validate_madness_exiled_card(controller, object)
    }
    fn state_has_live_madness(&self, state: &State, controller: SeatId, object: ObjectRef) -> bool {
        state.has_live_madness(controller, object)
    }
    fn state_prohibit_actor_untap(&self, state: &mut State, source: ObjectRef, actor: SeatId) -> Result<(), StateError> {
        state.prohibit_actor_untap(source, actor)
    }
    fn state_prohibit_next_untap(&self, state: &mut State, object: ObjectRef, steps: u8) -> Result<(), StateError> {
        state.prohibit_next_untap(object, steps)
    }
    fn state_take_ring_state(&self, state: &mut State, seat: SeatId) -> Option<RingState> {
        Some(state.take_ring_state(seat))
    }
    fn state_set_ring_state(&self, state: &mut State, seat: SeatId, ring: RingState) {
        state.set_ring_state(seat, ring)
    }
    fn state_begin_scry_knowledge(&self, state: &mut State, actor: SeatId, count: usize, subjects: &[ObjectRef]) -> Result<(), StateError> {
        state.begin_scry_knowledge(actor, count, subjects)
    }
    fn state_create_emblem(&self, state: &mut State, seat: SeatId, card: CardId, abilities: Vec<AbilityId>, source: Option<ObjectRef>) -> Result<(), StateError> {
        state.create_emblem(seat, card, abilities, source).map(|_| ())
    }
    fn state_create_synthetic_incubator_token(&self, state: &mut State, catalog: &Catalog, controller: SeatId, owner: SeatId, source: ObjectRef) -> Result<ObjectRef, StateError> {
        state.create_synthetic_incubator_token(catalog, controller, owner, source)
    }
    fn state_grant_next_uncounterable(&self, state: &mut State, seat: SeatId, scope: np_card_program::artifacts::instruction::NextUncounterableScope) -> Result<(), StateError> {
        state.grant_next_uncounterable(seat, scope)
    }
    fn state_grant_next_spell_cost(&self, state: &mut State, actor: SeatId, predicate: ObjectPredicate, generic_reduction: Option<u32>, opponent_count: bool, face_down_only: bool, recurring: bool, until_controller_next_turn: bool) -> Result<(), StateError> {
        state.grant_next_spell_cost(actor, predicate, generic_reduction, opponent_count, face_down_only, recurring, until_controller_next_turn)
    }
    fn state_set_result(&self, state: &mut State, result: np_rules_state_data::state::GameResult) {
        state.set_result(result)
    }
    fn state_prepare_target_if_eligible(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError> {
        state.prepare_target_if_eligible(catalog, object)
    }
    fn state_commit_prepared(&self, state: &mut State, catalog: &Catalog, source: ObjectRef) -> Result<bool, StateError> {
        state.commit_prepared(catalog, source)
    }
    fn hand_inspection_apply_side_effects(&self, state: &mut State, entry: &StackEntry, progress: &HandInspectionProgress) -> Result<(), Error> { self.0.disp_hand_inspection_apply_side_effects(state, entry, progress) }
    fn copy_values_apply_exception(&self, values: &mut CopyValues, exception: &TokenCopyException) -> Result<(), Error> {
        values.apply_token_copy_exception(exception)
    }
    fn copy_values_validate(&self, values: &CopyValues) -> Result<(), Error> {
        values.validate()
    }
    fn state_counter_subject_is_live(&self, state: &State, card: &Card, kind: CounterKind) -> bool {
        state.counter_subject_is_live(card, kind)
    }
    fn state_linked_exile_return_targets_checked(&self, state: &State, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ObjectRef, SeatId)>, StateError> {
        state.linked_exile_return_targets_checked(source, lifetime)
    }
    fn state_is_suspected(&self, state: &State, object: ObjectRef) -> bool {
        state.object(object).is_ok_and(|card| card.is_suspected())
    }
    fn state_set_suspected(&self, state: &mut State, object: ObjectRef, suspected: bool) -> Result<(), StateError> {
        state.object_mut(object)?.set_suspected(suspected);
        Ok(())
    }
    fn state_permanent_class_level(&self, state: &State, object: ObjectRef) -> Option<u8> {
        state.object(object).ok().and_then(|card| card.permanent_statuses().class_level)
    }
    fn state_execute_monarch(&self, state: &mut State, catalog: &Catalog, designations: &mut np_rules_state_data::effects::designations::DesignationState, player: SeatId, entry: Option<&StackEntry>) -> Result<bool, Error> { self.0.disp_state_execute_monarch(state, catalog, designations, player, entry) }
    fn draft_destroyed_matching_proposals(&self, outcome: &OpaqueValue, proposals: &[np_rules_state_data::events::destruction_regeneration::DestructionProposal]) -> Vec<ZoneArrival> {
        outcome
            .0
            .downcast_ref::<events::DestructionOutcome>()
            .map(|o| o.destroyed_matching_proposals(proposals))
            .unwrap_or_default()
    }
    fn events_departure_is_physical_card(&self, receipt: &DepartureReceipt) -> bool {
        receipt.before.is_physical_card()
    }
    fn paid_cost_departure_for_source(&self, paid: &PaidCostReceipt) -> Option<PaidSourceDeparture> { self.0.disp_paid_cost_departure_for_source(paid) }
    fn operation_validate(&self, op: &Operation) -> Result<(), Error> {
        op.validate()
    }
    fn optional_request_prepare_simple(&self, entry: &StackEntry, optional: &np_card_program::artifacts::recipient::OptionalControlled, actor: SeatId) -> Result<np_rules_state_data::effects::optional::OptionalRequest, Error> { self.0.disp_optional_request_prepare_simple(entry, optional, actor) }
    fn tempt_begin_with_ring_state(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, ring_state: &mut RingState) -> Result<TemptProgress, Error> { self.0.disp_tempt_begin_with_ring_state(state, catalog, entry, ring_state) }
    fn layers_match_outcome_prohibited_live(&self, state: &State, catalog: &Catalog, seat: SeatId, winning: bool) -> Result<bool, Error> {
        crate::layers_shim::match_outcome_prohibited(&crate::layers_shim::CharacteristicRead::new(self.0.layer_host(), state, catalog), seat, winning)
    }
    fn events_departure_quantity(&self, receipt: &DepartureReceipt, demand: &QuantityDemand) -> Option<i32> {
        receipt.quantity(demand).and_then(|s| s.value)
    }
    fn scheduler_schedule_end_cleanup(&self, state: &mut State, object: ObjectRef, controller: SeatId, due_turn: u64, kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind, live: &[SeatId]) -> Result<(), StateError> { self.0.disp_scheduler_schedule_end_cleanup(state, object, controller, due_turn, kind, live) }
    fn combat_blocker_count(&self, state: &State, attacker: ObjectRef) -> usize {
        state.combat().blocks().filter(|block| block.attacker == attacker).count()
    }
    fn draft_enters_battlefield_attached(&self, draft: &ZoneDraft, attachment: &OpaqueValue) -> bool {
        draft.0.downcast_ref::<events::ZoneDraft>().zip(attachment.0.downcast_ref::<np_rules_combat::attachments::PreparedAuraAttachment>()).is_some_and(|(d, a)| d.enters_battlefield(a.source))
    }
    fn events_commit_zone_change_attached_opaque(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, attachment: OpaqueValue) -> Result<ZoneArrival, EventError> {
        let prepared = *attachment.0.downcast::<np_rules_combat::attachments::PreparedAuraAttachment>().map_err(|_| EventError::Invalid("invalid attachment handle"))?;
        let card = state.object(prepared.source).map_err(|_| EventError::Invalid("missing aura source"))?;
        let enchant = catalog
            .card(&card.definition)
            .and_then(|definition| definition.live_aura_enchant(card))
            .cloned()
            .or_else(|| events::attachments_bestowed_enchant(catalog, card))
            .ok_or(EventError::Invalid("aura lacks an admitted enchant restriction"))?;
        events::commit_zone_change_attached_shim(&self.0, state, catalog, take_zone_draft(draft)?, &enchant, prepared)
    }
    fn state_source_continuity_snapshot(&self, state: &State, source: ObjectRef) -> Result<SourceContinuitySnapshot, StateError> {
        state.require_present_permanent(source, "source continuity needs a present battlefield occurrence")?;
        Ok(state.object(source)?.source_continuity.unwrap_or_default().snapshot())
    }
}
