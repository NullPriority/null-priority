//! Thin forwarding shim wiring `np-rules-effects-{private,library,core,zones,permanents,rules,dispatch}`
//! into `np-rules-native`.

#![allow(unused_imports, dead_code, ambiguous_glob_reexports, clippy::all)]

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub(crate) mod host_core;
pub(crate) mod host_dispatch;
pub(crate) mod host_library;
pub(crate) mod host_permanents;
pub(crate) mod host_private;
pub(crate) mod host_rules;
pub(crate) mod host_zones;
mod shims;

pub(crate) use self::shims::*;
pub use self::admission::validate_ability_operations;

pub(crate) use self::basic_land_type::RequestExt;
pub(crate) use self::bounded_hand_cast::BoundedHandCastRequestExt;
pub(crate) use self::cast_targeted_graveyard::CastTargetedGraveyardRequestExt;
pub(crate) use self::champion::ChampionRequestExt;
pub(crate) use self::choose_graveyard_return::ChooseOpponentRequestExt;
pub(crate) use self::choose_graveyard_return::ChooseGraveyardReturnRequestExt;
pub(crate) use self::choose_mana::ChooseManaRequestExt;
pub(crate) use self::choose_option::ChooseOptionRequestExt;
pub(crate) use self::choose_untap_lands::ChooseUntapLandsChoiceExt;
pub(crate) use self::cipher::EncodeRequestExt;
pub(crate) use self::cipher::EncodeMoveExt;
pub(crate) use self::cipher::CopyRequestExt;
pub(crate) use self::clash::RequestExt2;
pub(crate) use self::committed_sacrifice::SacrificeChoiceExt;
pub(crate) use self::committed_sacrifice::CommittedSacrificePendingExt;
pub(crate) use self::controlled_attachment_set::ControlledAttachmentChoiceExt;
pub(crate) use self::copy_retarget::CopyRetargetRequestExt;
pub(crate) use self::counter_kind_choice::RuleExt;
pub(crate) use self::counter_kind_choice::CounterKindChoiceExt;
pub(crate) use self::counter_placement::CounterRemovalChoiceExt;
pub(crate) use self::creature_type::RequestExt3;
pub(crate) use self::cumulative_upkeep::RequestExt4;
pub(crate) use self::cumulative_upkeep::ObjectRequestExt;
pub(crate) use self::cumulative_upkeep::LifeRequestExt;
pub(crate) use self::cumulative_upkeep::ManaRequestExt;
pub(crate) use self::death_returns::AuraReturnExt;
pub(crate) use self::delayed::DelayClockExt;
pub(crate) use self::delayed::DelayedCleanupKindExt;
pub(crate) use self::delayed::RegistrationExt;
pub(crate) use self::delayed::DelayedTriggerExt;
pub(crate) use self::designations::DayNightDesignationExt;
pub(crate) use self::designations::DesignationStateExt;
pub(crate) use self::discard_draw_up_to::DiscardDrawUpToChoiceExt;
pub(crate) use self::discard_hands::RequestExt5;
pub(crate) use self::discard_hands::DiscardHandsMoveExt;
pub(crate) use self::discover::DiscoverRequestExt;
pub(crate) use self::discover::DiscoverMoveExt;
pub(crate) use self::draws::DrawHoldExt;
pub(crate) use self::dungeon::RequestExt6;
pub(crate) use self::dungeon::DungeonVisitExt;
pub(crate) use self::dungeon::DungeonJourneyExt;
pub(crate) use self::dungeon::DungeonStateExt;
pub(crate) use self::dungeon::VentureRoomRequestExt;
pub(crate) use self::exile_top_choose::ChooseExiledForPlayRequestExt;
pub(crate) use self::exploit::ExploitRequestExt;
pub(crate) use self::gain_control::ControlEffectExt;
pub(crate) use self::library::LibraryRequestExt;
pub(crate) use self::library_piles::RoundExt;
pub(crate) use self::library_piles::WindowExt;
pub(crate) use self::library_piles::PileRequestExt;
pub(crate) use self::optional::OptionalManaRequestExt;
pub(crate) use self::optional::OptionalRequestExt;
pub(crate) use self::optional::OptionalBranchExt;
pub(crate) use self::optional_payment::OptionalPaymentRequestExt;
pub(crate) use self::own_commander::ReturnOwnCommanderRequestExt;
pub(crate) use self::own_commander::OwnedCommanderManaValueRequestExt;
pub(crate) use self::private_selection::RevealedHandExt;
pub(crate) use self::private_selection::HandInspectionRequestExt;
pub(crate) use self::private_selection::HandInspectionMoveExt;
pub(crate) use self::private_selection::TargetLibraryInspectionRequestExt;
pub(crate) use self::private_selection::TargetLibraryInspectionMoveExt;
pub(crate) use self::private_selection::PrivateOperandExt;
pub(crate) use self::private_selection::PrivateChoiceExt;
pub(crate) use self::private_selection::PrivateChoiceExt2;
pub(crate) use self::private_selection::PrivateMoveExt;
pub(crate) use self::private_selection::ApnapChoiceExt;
pub(crate) use self::private_selection::ApnapMoveExt;
pub(crate) use self::proliferate::ProliferateChoiceExt;
pub(crate) use self::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoiceExt;
pub(crate) use self::reanimation_riders::ArrivalKeywordChoiceExt;
pub(crate) use self::reveal_colored_hand::RevealColoredHandChoiceExt;
pub(crate) use self::search_departed_name::RequestExt7;
pub(crate) use self::search_named::SearchNamedRequestExt;
pub(crate) use self::search_partition::PresentationExt;
pub(crate) use self::search_partition::RequestExt8;
pub(crate) use self::soulbond::SoulbondRequestExt;
pub(crate) use self::spell_names::ResolvingSpellNamesExt;
pub(crate) use self::spell_names::SpellNameLedgerExt;
pub(crate) use self::tempt::RingStateExt;
pub(crate) use self::tempt::RingBearerRequestExt;
pub(crate) use self::throne::ThroneRequestExt;
pub(crate) use self::time_travel::TimeTravelChoiceExt;
pub(crate) use self::tokens::AttackingTokenRequestExt;
pub(crate) use self::tomb::TombRequestExt;
pub(crate) use self::venture_wizard::WizardOfferExt;

pub use np_rules_state_data::effects::{ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame, PendingInstruction};
pub use np_card_program::vocabulary::{CREATURE_SUBTYPES, complete_creature_subtype_sequence};

pub(crate) use self::library::AuthorizedLibraryPrompt;
pub(crate) use self::private_selection::AuthorizedPrivatePrompt;
pub use self::private_selection::PrivateOperand;
pub use self::search_partition::Presentation as SearchPartitionPresentation;
pub use self::target_reveal::EffectResultReceipt;
pub(crate) use self::target_reveal::validate_previous_result;
pub(crate) use self::copy_retarget::{legal_single_change, legal_stack_single_change};
pub(crate) use self::original_retarget::validate_replacements;
pub(crate) use self::turn_result::{authored_turn_operation, extra_turn_beneficiary, turn_skip_request};
pub(crate) use self::optional::OptionalAnswer;
pub(crate) use self::gain_control::{ControlEffect, synchronize_control_effects, validate_control_journal};
pub(crate) use self::discard_hands::optional::validate_history as validate_optional_hand_redraw_history;
pub(crate) use self::goad::{DetainDesignation, detain_opposing_nonlands};
pub(crate) use self::static_permissions::{StaticActionPermission, StaticPermissionSource, HandVisibilityScope, LandPlayScope, LibrarySearchDecision};
pub(crate) use self::cast_permissions::{CastRuleWorld, SpellQueryView, StackItemKind, StackItemView, StaticCastRuleKind, StaticCastRuleSpecRuntime};

pub use np_rules_effects_dispatch::uses_trigger_context;
pub use np_rules_effects_dispatch::targets::reflexive_trigger_parts;

use super::actions;
use super::artifacts::effect_operands::CanonicalEffect;
use super::artifacts::instruction::*;
use super::artifacts::library::LibraryInstruction;
use super::artifacts::quantity::AmountExpr;
use super::artifacts::{AbilityDefinition, AbilityId, AbilityKind, CardId, CardType, Catalog, CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate, Operation, RecipientRef, TargetRequirement};
use super::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use super::events::{self, ZoneProposal};
use super::layers;
use super::scheduler::{self, StackEntry};
use super::state::{ObjectRef, PrivateZoneScope, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

#[cfg(test)]
mod library_tests;
#[cfg(test)]
mod ordered_tests;
#[cfg(test)]
mod private_selection_tests;
#[cfg(test)]
mod stateful_tests;
#[cfg(test)]
pub(crate) fn validate_continuation_binding(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    cont: &EffectContinuation,
) -> Result<(), Error> {
    np_rules_effects_runtime::effects::validate_continuation_binding(
        &host_dispatch::RuntimeEffectsCallbacksImpl,
        state,
        catalog,
        entry,
        cont,
    )
}
#[cfg(test)]
mod tests;

pub use np_rules_effects_dispatch::cause;
pub use np_rules_effects_runtime::{EffectDecision, EffectProgress, InstructionOutcome};
pub(crate) use np_rules_effects_runtime::{
    ChooseDamageSourceRequestExt, InstructionFrameExt, PendingInstructionExt,
};
pub(crate) use np_rules_effects_runtime::types::{
    completed, d_to_rt_progress, effect_error, invalid_state, match_context, pending_effect,
};
use np_rules_effects_runtime::effects as rte;
use self::host_dispatch::RuntimeEffectsCallbacksImpl as RtCb;

pub(crate) trait EffectContinuationExt: Sized {
    fn bounded_hand_cast_request(&self) -> Option<&bounded_hand_cast::BoundedHandCastRequest>;
    fn optional_effect_body<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]>;
    fn pending_child_cast_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<crate::game::wire::Offer>, Error>;
    fn quote_pending_child_cast(&self, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &crate::game::wire::Offer, prefix: &Selection) -> Result<crate::game::actions::PaymentQuote, Error>;
    fn miracle_reveal_source(&self) -> Option<ObjectRef>;
    fn choice_slots(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error>;
    fn authorized_library_prompt<'a>(&'a self, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error>;
    fn authorized_private_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn tomb_prompt(&self) -> Option<tomb::TombPrompt>;
    fn held_zone_choice(&self) -> Option<&events::ZoneChoice>;
    fn resolution_mana_request(&self) -> Option<&actions::ResolutionManaRequest>;
    fn actor(&self) -> SeatId;
}

impl EffectContinuationExt for EffectContinuation {
    fn bounded_hand_cast_request(&self) -> Option<&bounded_hand_cast::BoundedHandCastRequest> { rte::continuation_bounded_hand_cast_request(self) }
    fn optional_effect_body<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]> { rte::continuation_optional_effect_body(&RtCb, self, catalog, entry) }
    fn pending_child_cast_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<crate::game::wire::Offer>, Error> { rte::continuation_pending_child_cast_offers(&RtCb, self, state, catalog, entry) }
    fn quote_pending_child_cast(&self, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &crate::game::wire::Offer, prefix: &Selection) -> Result<crate::game::actions::PaymentQuote, Error> {
        let q = rte::continuation_quote_pending_child_cast(&RtCb, self, state, catalog, entry, offer, prefix)?;
        q.0.downcast::<crate::game::actions::PaymentQuote>().map_err(|_| invalid_state("invalid PaymentQuote handle")).and_then(|b| std::sync::Arc::try_unwrap(b).map_err(|_| invalid_state("PaymentQuote handle is shared")))
    }
    fn miracle_reveal_source(&self) -> Option<ObjectRef> { rte::continuation_miracle_reveal_source(self) }
    fn choice_slots(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error> { rte::continuation_choice_slots(&RtCb, self, state, catalog, entry) }
    fn authorized_library_prompt<'a>(&'a self, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> { rte::continuation_authorized_library_prompt(&RtCb, self, state, catalog, entry, viewer) }
    fn authorized_private_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error> { rte::continuation_authorized_private_prompt(&RtCb, self, state, catalog, entry, viewer) }
    fn tomb_prompt(&self) -> Option<tomb::TombPrompt> { rte::continuation_tomb_prompt(self) }
    fn held_zone_choice(&self) -> Option<&events::ZoneChoice> { rte::continuation_held_zone_choice(self) }
    fn resolution_mana_request(&self) -> Option<&actions::ResolutionManaRequest> { rte::continuation_resolution_mana_request(self) }
    fn actor(&self) -> SeatId { rte::continuation_actor(self) }
}

pub(crate) use np_rules_effects_dispatch::targets::SpliceStep;

pub fn resolve_next_instruction(state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> { rte::resolve_next_instruction(&RtCb, state, catalog, entry) }
pub fn validate_resolution_targets(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> { rte::validate_resolution_targets(&RtCb, state, catalog, entry) }
pub fn resolution_target_count(state: &State, catalog: &Catalog, entry: &StackEntry, index: usize) -> Result<usize, Error> { rte::resolution_target_count(&RtCb, state, catalog, entry, index) }
pub fn validate_continuation(state: &State, catalog: &Catalog, entry: &StackEntry, effect: &EffectContinuation) -> Result<(), Error> { rte::validate_continuation(&RtCb, state, catalog, entry, effect) }
pub(crate) fn resume_instruction(state: &mut State, catalog: &Catalog, entry: &StackEntry, continuation: EffectContinuation, selection: &Selection, grant: &scheduler::NativeDecisionReceipt) -> Result<EffectProgress, Error> { rte::resume_instruction(&RtCb, state, catalog, entry, continuation, selection, grant.clone()) }
pub(crate) fn public_group_destruction(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error> { rte::public_group_destruction(&RtCb, state, catalog, entry) }
pub(crate) fn execute_v4_path(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath) -> Result<EffectProgress, Error> { rte::execute_v4_path(&RtCb, state, catalog, entry, path) }
pub(crate) fn enqueue_reflexive_operation(state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<bool, Error> { rte::enqueue_reflexive_operation(&RtCb, state, catalog, entry, operation) }
pub(crate) fn enqueue_reflexive_after(state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, committed_cause: Option<events::EventId>) -> Result<bool, Error> { rte::enqueue_reflexive_after(&RtCb, state, catalog, entry, operation, committed_cause) }
pub(crate) fn granted_definition<'a>(catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a AbilityDefinition> { rte::granted_definition(catalog, entry) }
pub(crate) fn resolution_ability<'a>(catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error> { rte::resolution_ability(&RtCb, catalog, entry) }
pub(crate) fn current_instruction<'a>(catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'a>>, Error> { rte::current_instruction(&RtCb, catalog, entry) }
pub(crate) fn next_operation<'a>(catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a Operation>, Error> { rte::next_operation(&RtCb, catalog, entry) }
pub(crate) fn reflexive_operation_at<'a>(entry: &'a StackEntry, path: &InstructionPath) -> Result<&'a Operation, Error> { rte::reflexive_operation_at(entry, path) }
pub(crate) fn target_bindings<'a>(catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error> { rte::target_bindings(&RtCb, catalog, ability, entry) }
pub(crate) fn instruction_target_bindings<'a>(catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error> { rte::instruction_target_bindings(&RtCb, catalog, ability, entry) }
pub(crate) fn single_declared_target_group_len(entry: &StackEntry) -> Result<Option<usize>, Error> { rte::single_declared_target_group_len(&RtCb, entry) }
pub(crate) fn declared_mode_roster(entry: &StackEntry) -> &[np_card_program::artifacts::cost::ModeId] { rte::declared_mode_roster(entry) }
pub(crate) fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> { rte::object_operand(target) }
pub(crate) fn split_two_counter_share(original_count: usize, optional: bool) -> Result<u32, Error> { rte::split_two_counter_share(original_count, optional) }
pub(crate) fn resolve_live_event_object(state: &State, entry: &StackEntry, reference: super::artifacts::instruction::EventObjectRef, purpose: &str) -> Result<Option<ObjectRef>, Error> { rte::resolve_live_event_object(&RtCb, state, entry, reference, purpose) }
pub(crate) fn bolster_options(state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<(u32, Vec<ObjectRef>), Error> { rte::bolster_options(&RtCb, state, catalog, entry, operation) }
pub(crate) fn choose_damage_source_candidates(state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &super::artifacts::instruction::ChooseDamageSourcePredicate) -> Result<Vec<ObjectRef>, Error> { rte::choose_damage_source_candidates(&RtCb, state, catalog, entry, predicate) }
pub(crate) fn splice_step_frame(catalog: &Catalog, entry: &StackEntry) -> Result<Option<SpliceStep>, Error> { rte::splice_step_frame(&RtCb, catalog, entry) }
pub(crate) fn rebind_pending_frame(progress: EffectProgress, entry: &StackEntry) -> EffectProgress { rte::rebind_pending_frame(progress, entry) }
pub(crate) fn finish_damage(state: &mut State, catalog: &Catalog, entry: &StackEntry, progress: events::DamageProgress) -> Result<EffectProgress, Error> { rte::finish_damage(&RtCb, state, catalog, entry, progress) }
pub(crate) fn finish_zone_change(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, progress: events::ZoneProgress) -> Result<EffectProgress, Error> { rte::finish_zone_change(&RtCb, state, catalog, entry, path, progress) }
pub(crate) fn finish_zone_change_with_attachment(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, progress: events::ZoneProgress, attachment: Option<&super::attachments::PreparedAuraAttachment>) -> Result<EffectProgress, Error> { rte::finish_zone_change_with_attachment(&RtCb, state, catalog, entry, path, progress, attachment) }
pub(crate) fn finish_sweep_destruction(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, progress: events::DestructionProgress) -> Result<EffectProgress, Error> {
    let dp = match progress {
        events::DestructionProgress::Complete(d) => np_rules_effects_dispatch::host::DestructionProgress::Complete(np_rules_effects_dispatch::host::DestructionDraft(std::sync::Arc::new(d))),
        events::DestructionProgress::Awaiting(c) => np_rules_effects_dispatch::host::DestructionProgress::Awaiting(c),
    };
    rte::finish_sweep_destruction(&RtCb, state, catalog, entry, path, dp)
}
pub(crate) fn start_zone_change(state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, target: Option<Target>, path: &InstructionPath) -> Result<EffectProgress, Error> { rte::start_zone_change(&RtCb, state, catalog, entry, operation, target, path) }
pub(crate) fn movement_proposals(state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, target: Option<Target>) -> Result<Vec<events::ZoneProposal>, Error> { rte::movement_proposals(&RtCb, state, catalog, entry, operation, target) }
pub(crate) fn ordinary_zone_options(state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, proposals: &[events::ZoneProposal]) -> Result<events::ZoneOptions, Error> { rte::ordinary_zone_options(&RtCb, state, catalog, entry, operation, proposals) }
pub(crate) fn publish_draws_to(state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32) -> Result<(), Error> { rte::publish_draws_to(&RtCb, state, catalog, entry, seat, amount) }
pub(crate) fn commit_counter_legs(state: &mut State, catalog: &Catalog, entry: &StackEntry, legs: Vec<events::ResolvedCounterLeg>) -> Result<bool, Error> { rte::commit_counter_legs(&RtCb, state, catalog, entry, legs) }
pub(crate) fn place_counters(state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, counter: CounterKind, amount: u32) -> Result<EffectProgress, Error> { rte::place_counters(&RtCb, state, catalog, entry, target, counter, amount) }
pub(crate) fn create_token_for(state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, count: u32, recipient: Option<&RecipientRef>, tapped: bool, attacking: bool, cleanup: Option<super::artifacts::instruction::TokenCleanup>) -> Result<EffectProgress, Error> { rte::create_token_for(&RtCb, state, catalog, entry, token, count, recipient, tapped, attacking, cleanup) }
pub(crate) fn paid_verse_limit(state: &State, entry: &StackEntry) -> Result<u16, Error> { rte::paid_verse_limit(&RtCb, state, entry) }
pub(crate) fn source_sacrifice_search_payload(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> { rte::source_sacrifice_search_payload(&RtCb, state, catalog, entry) }
pub(crate) fn has_terminal_source_move(tail: &[Operation]) -> bool { rte::has_terminal_source_move(tail) }
pub(crate) fn terminal_source_arrival(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<events::ZoneArrival>, Error> { rte::terminal_source_arrival(&RtCb, state, catalog, entry) }
pub(crate) fn entry_stats(state: &State, catalog: &Catalog, object: ObjectRef) -> Result<(i32, i32), Error> { rte::entry_stats(&RtCb, state, catalog, object) }
pub(crate) fn entrant_power_subject(state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> { rte::entrant_power_subject(&RtCb, state, entry) }
pub(crate) fn source_death_counter_amount(state: &State, entry: &StackEntry, counter: CounterKind) -> Result<u32, Error> { rte::source_death_counter_amount(&RtCb, state, entry, counter) }
pub(crate) fn is_live_battlefield_object(state: &State, object: ObjectRef) -> bool { rte::is_live_battlefield_object(state, object) }
pub(crate) fn is_live_battlefield_artifact_creature(state: &State, catalog: &Catalog, entry: &StackEntry, object: ObjectRef) -> Result<bool, Error> { rte::is_live_battlefield_artifact_creature(&RtCb, state, catalog, entry, object) }
pub(crate) fn live_graft_source_has_plus_one_counter(state: &State, source: ObjectRef) -> bool { rte::live_graft_source_has_plus_one_counter(state, source) }
pub(crate) fn modular_source_plus_one_counters(state: &State, source: ObjectRef) -> u32 { rte::modular_source_plus_one_counters(&RtCb, state, source) }
pub(crate) fn place_source_death_counters(state: &mut State, catalog: &Catalog, entry: &StackEntry, destination: ObjectRef, death_only: bool) -> Result<EffectProgress, Error> { rte::place_source_death_counters(&RtCb, state, catalog, entry, destination, death_only) }
pub(crate) fn apply_public_zone_followup(state: &mut State, catalog: &Catalog, entry: &StackEntry, selection: &super::artifacts::instruction::PublicZoneSelection, followup: &super::artifacts::instruction::PublicZoneFollowup, arrivals: &[events::ZoneArrival]) -> Result<EffectProgress, Error> { rte::apply_public_zone_followup(&RtCb, state, catalog, entry, selection, followup, arrivals) }
pub(crate) fn ensure_supported_destroy_all_followup(catalog: &Catalog, followup: &super::artifacts::instruction::DestroyAllFollowup) -> Result<(), Error> { rte::ensure_supported_destroy_all_followup(catalog, followup) }
pub(crate) fn scoped_destroy_all_subjects(state: &State, catalog: &Catalog, entry: &StackEntry, proposals: &[events::DestructionProposal], scope: &ObjectPredicate) -> Result<Vec<ObjectRef>, Error> { rte::scoped_destroy_all_subjects(&RtCb, state, catalog, entry, proposals, scope) }
pub(crate) fn sweep_proposals(state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<Vec<events::DestructionProposal>, Error> { rte::sweep_proposals(&RtCb, state, catalog, entry, operation) }
pub(crate) fn finish_destroy_all_with_followup(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, proposals: Vec<events::DestructionProposal>, scoped: Vec<ObjectRef>, followup: &super::artifacts::instruction::DestroyAllFollowup, progress: events::DestructionProgress) -> Result<EffectProgress, Error> {
    let dp = match progress {
        events::DestructionProgress::Complete(d) => np_rules_effects_dispatch::host::DestructionProgress::Complete(np_rules_effects_dispatch::host::DestructionDraft(std::sync::Arc::new(d))),
        events::DestructionProgress::Awaiting(c) => np_rules_effects_dispatch::host::DestructionProgress::Awaiting(c),
    };
    rte::finish_destroy_all_with_followup(&RtCb, state, catalog, entry, path, proposals, scoped, followup, dp)
}
pub(crate) fn adapt_hand_inspection_progress(state: &mut State, catalog: &Catalog, entry: &StackEntry, progress: np_rules_effects_dispatch::host::HandInspectionProgress) -> Result<EffectProgress, Error> { rte::adapt_hand_inspection_progress(&RtCb, state, catalog, entry, progress) }
pub(crate) fn adapt_target_library_inspection_progress(entry: &StackEntry, progress: np_rules_effects_dispatch::host::TargetLibraryInspectionProgress) -> Result<EffectProgress, Error> { rte::adapt_target_library_inspection_progress(entry, progress) }
pub(crate) fn evaluate_set_life_total_value(state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, value: super::artifacts::instruction::SetLifeTotalValue) -> Result<i64, Error> { rte::evaluate_set_life_total_value(&RtCb, state, catalog, entry, seat, value) }
pub(crate) fn execute_instruction(state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath) -> Result<EffectProgress, Error> { rte::execute_instruction(&RtCb, state, catalog, entry, operation, path) }

#[cfg(test)]
mod modify_selection_dynamic_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::quantity::{
        AmountArithmetic, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(id: &str, card_type: CardType, instructions: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature {
                "Fixture creature"
            } else {
                "Fixture sweeper"
            }
            .into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(3),
            toughness: is_creature.then_some(3),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn run_dynamic_modifier(amount: AmountExpr) -> Vec<(Option<i32>, Option<i32>)> {
        run_selection_modifier(amount, false)
    }

    fn run_selection_modifier(amount: AmountExpr, power_only: bool) -> Vec<(Option<i32>, Option<i32>)> {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let spell = card_def(
            SPELL_ID,
            CardType::Sorcery,
            vec![if power_only {
                Operation::ModifySelectionAsymmetric {
                    predicate: creatures,
                    power: amount,
                    toughness: AmountExpr::Fixed(0),
                    keywords: Vec::new(),
                }
            } else {
                Operation::ModifySelectionDynamic {
                    predicate: creatures,
                    amount,
                    keywords: Vec::new(),
                }
            }],
        );
        let creature = card_def(CREATURE_ID, CardType::Creature, Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "modify-selection-dynamic-signed".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        state
            .battlefield()
            .map(|card| {
                let facts = layers::current_characteristics(&state, &catalog, card.reference())
                    .unwrap()
                    .unwrap();
                (facts.power, facts.toughness)
            })
            .collect()
    }

    #[test]
    fn asymmetric_selection_rejects_hidden_zone_count() {
        let amount = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        assert!(amount.validate().is_ok());
        let operation = Operation::ModifySelectionAsymmetric {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            power: amount,
            toughness: AmountExpr::Fixed(0),
            keywords: Vec::new(),
        };
        assert!(operation.validate().is_err());
    }

    #[test]
    fn dynamic_selection_modifier_preserves_signed_negative_and_positive_deltas() {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let count_expr = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: creatures,
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let negative_expr = AmountExpr::Adjusted {
            expr: Box::new(count_expr.clone()),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                ..AmountArithmetic::default()
            },
        };
        // Two 3/3 creatures on the battlefield: -X/-X gives 1/1, +X/+X gives 5/5.
        assert_eq!(
            run_dynamic_modifier(negative_expr),
            vec![(Some(1), Some(1)), (Some(1), Some(1))]
        );
        assert_eq!(
            run_selection_modifier(count_expr.clone(), true),
            vec![(Some(5), Some(3)), (Some(5), Some(3))]
        );
        assert_eq!(
            run_dynamic_modifier(count_expr),
            vec![(Some(5), Some(5)), (Some(5), Some(5))]
        );
    }
}

#[cfg(test)]
mod p1_f_effect_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        ActivationResult, CardDefinition, CardProvenance, ControllerRelation, ManaColor, ManaCost,
        fixture_catalog_v6,
    };
    use crate::game::combat;
    use crate::game::events::{EventKind, ZoneProgress};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const OPPONENT: SeatId = SeatId(1);
    const CASTER: SeatId = SeatId(0);
    const SPELL_ID: &str = "21000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "21000000-0000-0000-0000-000000000002";
    const LAND_ID: &str = "21000000-0000-0000-0000-000000000003";

    fn rider_target() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        }
    }

    fn rider_game(cards: Vec<CardDefinition>, fixtures: Vec<FixtureCard>) -> (std::sync::Arc<Catalog>, crate::game::Game) {
        let catalog = std::sync::Arc::new(fixture_catalog_v6(cards).unwrap());
        let game = crate::game::Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "closed-reanimation-rider".into(),
            seed: 23,
            first_player: CASTER,
            config: GameConfig { auto_draw: false, ..GameConfig::default() },
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: fixtures,
        }).unwrap();
        (catalog, game)
    }

    fn rider_command(
        game: &crate::game::Game,
        action: impl Fn(&crate::game::wire::Action) -> bool,
        target: Option<ObjectRef>,
    ) -> crate::game::Command {
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        let actor = game.decision_owner().unwrap();
        let decision = game.observe(crate::game::Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| action(&offer.action)).unwrap();
        crate::game::Command {
            pilot: actor, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices: target.into_iter().map(|object| ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Object { object } }],
            }).collect() },
        }
    }

    fn rider_fixture(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard { definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false }
    }

    #[test]
    fn reanimation_subtype_rider_checks_the_arrival_and_preserves_foreign_graveyard() {
        use crate::game::artifacts::instruction::ReanimateCreatureRider;
        use crate::game::wire::Action;

        let subtype_counters = Operation::ReanimateWithSubtypeEntryCounter { subtype: "hero".into(), count: 2 };
        for (operation, spell_type, subtype, expected) in [
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::AngelCounters },
                CardType::Sorcery, "angel", 2),
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::DragonCounters },
                CardType::Sorcery, "dragon", 2),
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::DragonCounters },
                CardType::Sorcery, "bear", 0),
            (subtype_counters.clone(), CardType::Instant, "hero", 2),
            (subtype_counters.clone(), CardType::Instant, "bear", 0),
        ] {
            let mut spell = card_def(SPELL_ID, "Creature Return", spell_type,
                vec![rider_target()], vec![operation]);
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            let mut creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            creature.subtypes = vec![subtype.into()];
            let (catalog, mut game) = rider_game(vec![spell, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Hand),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
                rider_fixture(CREATURE_ID, OPPONENT, Zone::Graveyard),
            ]);
            let state = game.trusted_state();
            let original = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            let foreign = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
            let cast = |action: &Action| matches!(action, Action::Cast { .. });
            let bad = rider_command(&game, cast, Some(foreign));
            let before = game.snapshot();
            assert!(game.submit(&bad).is_err());
            assert_eq!(before, game.snapshot());
            let good = rider_command(&game, cast, Some(original));
            game.submit(&good).unwrap();
            let held = game.snapshot();
            let mut restored = crate::game::Game::restore(catalog, held).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let command = rider_command(&game, |action| *action == Action::Pass, None);
                assert_eq!(game.submit(&command).unwrap().events, restored.submit(&command).unwrap().events);
            }
            let state = game.trusted_state();
            let returned = state.card(original.id).unwrap();
            assert_eq!(returned.zone, Zone::Battlefield);
            assert_ne!(returned.reference(), original);
            assert_eq!(state.counter_count(returned.reference(), "+1/+1").unwrap(), expected);
            assert_eq!(state.object(foreign).unwrap().zone, Zone::Graveyard);
            assert_eq!(game.snapshot(), restored.snapshot());
        }
    }

    #[test]
    fn reanimation_experience_threshold_uses_the_current_controllers_end_step() {
        use crate::game::artifacts::instruction::ReanimateCreatureRider;
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::{self, Step};
        use crate::game::wire::Action;

        for (mana_value, expected_zone) in [(0, Zone::Battlefield), (1, Zone::Hand)] {
            let mut root = card_def(SPELL_ID, "Experience Returner", CardType::Creature, vec![], vec![]);
            let mut trigger = root.abilities[0].clone();
            trigger.id = format!("{SPELL_ID}:trigger");
            trigger.kind = AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            };
            trigger.targets = vec![rider_target()];
            trigger.instructions = vec![Operation::ReanimateOwnCreatureWithRider {
                rider: ReanimateCreatureRider::ExperienceThreshold,
            }];
            root.abilities.push(trigger);
            let mut creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            creature.mana_cost = Some(ManaCost { generic: mana_value, colored: [0; 6] });
            let (_, mut game) = rider_game(vec![root, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Battlefield),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
            ]);
            let state = game.trusted_state();
            assert_eq!(state.player_experience(CASTER).unwrap(), 0);
            let original = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            for _ in 0..24 {
                let actor = game.decision_owner().unwrap();
                let decision = game.observe(crate::game::Viewer::Seat(actor)).unwrap().decision.unwrap();
                if decision.offers.iter().any(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })) {
                    break;
                }
                let command = rider_command(&game, |action| matches!(
                    action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), None);
                game.submit(&command).unwrap();
            }
            assert_eq!(scheduler::turn(game.trusted_state()).step, Step::End);
            assert_eq!(game.decision_owner(), Some(CASTER));
            let command = rider_command(&game,
                |action| matches!(action, Action::ChooseTriggerTargets { .. }), Some(original));
            game.submit(&command).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let pass = rider_command(&game, |action| *action == Action::Pass, None);
                game.submit(&pass).unwrap();
            }
            let returned = game.trusted_state().card(original.id).unwrap();
            assert_ne!(returned.reference(), original);
            assert_eq!(returned.zone, expected_zone);
        }
    }

    fn card_def(
        id: &str,
        name: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_land = card_type == CardType::Land;
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Green]
            },
            color_identity: if is_land {
                vec![]
            } else {
                vec![ManaColor::Green]
            },
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: if instructions.is_empty() && is_land {
                Vec::new()
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets,
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn stack_entry(source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
        }
    }

    fn fixture_state(catalog: &Catalog, game_id: &str, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: game_id.into(),
                seed: 11,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    #[test]
    fn controller_life_setting_sums_current_toughness_without_counting_opponents() {
        let creature = card_def(CREATURE_ID, "Fixture", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let permanent = |controller| FixtureCard {
            definition: CREATURE_ID.into(),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = fixture_state(
            &catalog,
            "controlled-creature-toughness",
            vec![permanent(CASTER), permanent(CASTER), permanent(SeatId(1))],
        );
        let source = state.battlefield().next().unwrap().reference();
        let entry = stack_entry(source, vec![]);
        let read = |value| evaluate_set_life_total_value(&state, &catalog, &entry, CASTER, value).unwrap();
        assert_eq!(read(SetLifeTotalValue::ControlledCreatureTotalToughness), 4);
        assert_eq!(read(SetLifeTotalValue::ControlledCreatureMaxToughness), 2);
        assert!(Operation::SetLifeTotal {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            value: SetLifeTotalValue::ControlledCreatureTotalToughness,
        }.validate().is_err());
    }

    #[test]
    fn manifest_result_counters_bind_the_new_occurrence_and_replay() {
        let spell = card_def(SPELL_ID, "Test Manifest", CardType::Sorcery, Vec::new(), vec![
            Operation::ManifestTopWithCounters { amount: AmountExpr::Fixed(2) }
        ]);
        let creature = card_def(CREATURE_ID, "Hidden", CardType::Creature, Vec::new(), vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let make = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER,
            zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "manifest-rider", vec![
            make(SPELL_ID, Zone::Hand), make(CREATURE_ID, Zone::Library),
        ]);
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let stack_source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(stack_source, vec![]);
        let run = |state: &mut State| {
            let progress = resolve_next_instruction(state, &catalog, &entry).unwrap();
            assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)));
            let actual = state.battlefield().next().unwrap();
            assert!(actual.face_down);
            assert_eq!(state.counter_count(actual.reference(), "+1/+1").unwrap(), 2);
            assert!(state.object(stack_source).unwrap().counters.is_empty());
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
        };
        let mut replay = state.clone();
        assert_eq!(run(&mut state), run(&mut replay));
    }

    #[test]
    fn controller_hexproof_grants_only_the_spell_controller_until_cleanup() {
        let spell = card_def(
            SPELL_ID,
            "Controller Protection Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ControllerHexproofUntilEndOfTurn],
        );
        let catalog = fixture_catalog_v6(vec![spell]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "controller-hexproof",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(stack_source, Vec::new());

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        for player in state.players() {
            assert_eq!(player.hexproof_until_end_of_turn, player.id == CASTER);
        }
        state.expire_player_hexproof();
        assert!(state.players().iter().all(|player| !player.hexproof_until_end_of_turn));
    }

    #[test]
    fn additional_land_play_grants_allowance_and_event() {
        let spell = card_def(
            SPELL_ID,
            "Explore Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::AdditionalLandPlay],
        );
        let catalog = fixture_catalog_v6(vec![spell]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "additional-land-play",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(stack_source, Vec::new());

        assert_eq!(state.player(CASTER).unwrap().land_plays_remaining, 1);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player(CASTER).unwrap().land_plays_remaining, 2);
        let expected_turn = state.turn_sequence();
        assert!(events::journal(&state).iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::AdditionalLandPlayGranted { seat, turn }
                    if seat == CASTER && turn == expected_turn
            )
        }));
    }

    #[test]
    fn extra_turn_and_nonland_return_recheck_each_paid_group_separately() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup,TargetCount,TargetGroup,TargetGroupId};
        use crate::game::artifacts::cost::{CostDeclaration,PaidCostReceipt};
        let opponent=SeatId(1);
        let groups=vec![
            TargetGroup::new(TargetGroupId(0),TargetRequirement::Player,TargetCount::Fixed(1)),
            TargetGroup::new(TargetGroupId(1),TargetRequirement::Object {
                predicate:ObjectPredicate{zones:vec![Zone::Battlefield],types_none:vec![CardType::Land],..Default::default()},
            },TargetCount::Range{minimum:0,maximum:1}),
        ];
        let mut body = crate::game::artifacts::target_plan::extra_turn_and_nonland_return(&groups).unwrap().to_vec();
        body.push(Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None });
        let mut spell=card_def(SPELL_ID,"Grouped Turn Fixture",CardType::Sorcery,vec![],body);
        spell.abilities[0].target_groups=groups;
        let creature=card_def(CREATURE_ID,"Return Fixture",CardType::Creature,vec![],vec![]);
        let catalog=fixture_catalog_v6(vec![spell,creature]).unwrap();
        let setup=|bounce:bool| {
            let mut state=fixture_state(&catalog,"grouped-turn",vec![
                FixtureCard{definition:SPELL_ID.into(),owner:CASTER,controller:CASTER,zone:Zone::Hand,tapped:false,commander:false},
                FixtureCard{definition:CREATURE_ID.into(),owner:opponent,controller:opponent,zone:Zone::Battlefield,tapped:false,commander:false},
            ]);
            let number=state.turn_sequence().max(1);
            state.scheduler.turn.number=number;
            events::emit(&mut state,EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan{
                active:CASTER,number,
            })).unwrap();
            let subject=state.card(state.objects_in(opponent,Zone::Battlefield)[0]).unwrap().reference();
            let hand=state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
            let source=state.move_object(hand,Zone::Stack,Some(CASTER)).unwrap();
            let mut targets=vec![Target::Player { seat:opponent }];
            if bounce { targets.push(Target::Object { object:subject }); }
            let mut entry=stack_entry(source,targets);
            entry.paid_cost=Some(PaidCostReceipt{
                payer:CASTER,announced_source:hand,ability:format!("{SPELL_ID}:spell"),
                declaration:CostDeclaration{target_groups:vec![
                    DeclaredTargetGroup{group:TargetGroupId(0),count:1,controllers:vec![]},
                    DeclaredTargetGroup{group:TargetGroupId(1),count:bounce as u16,controllers:vec![]},
                ],..Default::default()},
                mana_spent:[0;6],spent_sources:vec![],default_destination:Some(Zone::Exile),
                intrinsic_counter_prohibition:false,objects:vec![],source_damage:None,source_payment:None,
                counter:None,activation_price:None,granted_play:None,
            });
            state.scheduler.stack.push(entry.clone());
            (state,entry)
        };
        for bounce in [false,true] {
            let (mut state,mut entry)=setup(bounce);
            if bounce { state.player_mut(opponent).unwrap().hexproof_until_end_of_turn=true; }
            assert!(validate_resolution_targets(&state,&catalog,&entry).unwrap());
            resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
            assert_eq!(scheduler::extra_turns(&state).count(),(!bounce) as usize);
            entry.instruction=1;
            *state.scheduler.stack.last_mut().unwrap()=entry.clone();
            resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
            assert_eq!(state.objects_in(opponent,Zone::Hand).len(),bounce as usize);
            entry.instruction = 2;
            *state.scheduler.stack.last_mut().unwrap() = entry.clone();
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert_eq!(state.card(entry.object.source.unwrap().id).unwrap().zone, Zone::Exile);
        }
    }

    #[test]
    fn repeatable_mode_cast_quotes_independent_targets_and_seals_printed_order() {
        use std::sync::Arc;
        use crate::game::{Game, Viewer};
        use crate::game::artifacts::{ModeDefinition, cost::ModeId};
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Command, PaymentQuoteRequest};

        let mut spell = card_def(SPELL_ID, "Repeated Mode Fixture", CardType::Sorcery, vec![], vec![]);
        spell.mana_cost = Some(crate::game::artifacts::ManaCost { generic: 0, colored: [0; 6] });
        let ability = &mut spell.abilities[0];
        ability.mode_count = Some(3);
        ability.allow_repeat_modes = true;
        let branch = |id, targets, instructions| ModeDefinition {
            id: ModeId(id), targets, instructions, target_groups: vec![], distinct_this_turn: false,
        };
        ability.modes = vec![
            branch(0, vec![], vec![Operation::GainLife { amount: 5 }]),
            branch(1, vec![TargetRequirement::Creature], vec![Operation::Exile { target: 0 }]),
            branch(2, vec![], vec![Operation::GainLife { amount: 1 }]),
        ];
        let creature = card_def(CREATURE_ID, "Creature Fixture", CardType::Creature, vec![], vec![]);
        let catalog = Arc::new(fixture_catalog_v6(vec![spell, creature]).unwrap());
        let object = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "modal-offer-replay".into(), seed: 173, first_player: CASTER,
            config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![object(SPELL_ID, CASTER, Zone::Hand),
                object(CREATURE_ID, OPPONENT, Zone::Battlefield),
                object(CREATURE_ID, OPPONENT, Zone::Battlefield)],
        }).unwrap();
        let targets: Vec<_> = game.trusted_state().objects_in(OPPONENT, Zone::Battlefield).iter()
            .map(|&id| Target::Object { object: game.trusted_state().card(id).unwrap().reference() })
            .collect();
        let decision = game.observe(Viewer::Seat(CASTER)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| matches!(offer.action, Action::Cast { .. })).unwrap();
        let mode = ChoiceInput {
            slot: "mode".into(),
            values: [1, 0, 1].into_iter().map(|ordinal|
                ChoiceValue::Option { id: format!("mode_{ordinal}") }).collect(),
        };
        let target = |ordinal, target| ChoiceInput {
            slot: format!("mode_1_occurrence_{ordinal}_target_0"),
            values: vec![ChoiceValue::Target { target }],
        };
        let quote = game.quote_payment(Viewer::Seat(CASTER), &PaymentQuoteRequest {
            expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            prefix: Selection { choices: vec![mode.clone(), target(0, targets[0])] },
        }).unwrap();
        assert!(!quote.can_finish);
        assert!(quote.next.iter().any(|slot| slot.id == "mode_1_occurrence_1_target_0"));
        assert!(!quote.next.iter().any(|slot| slot.id == "mode_1_occurrence_2_target_0"));
        let cast = |choices| Command {
            pilot: CASTER, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices },
        };
        let before_denials = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut unknown_mode = mode.clone();
        unknown_mode.values[1] = ChoiceValue::Option { id: "mode_3".into() };
        assert!(game.submit(&cast(vec![unknown_mode, target(0, targets[0]), target(1, targets[1])])).is_err());
        assert!(game.submit(&cast(vec![mode.clone(), target(0, targets[0]), target(2, targets[1])])).is_err());
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before_denials);
        game.submit(&cast(vec![mode, target(0, targets[0]), target(1, targets[1])])).unwrap();
        let held = game.snapshot();
        let entry = &scheduler::stack(held.state())[0];
        assert_eq!(entry.object.targets, targets);
        assert_eq!(entry.paid_cost.as_ref().unwrap().declaration.declared_modes,
            vec![ModeId(0), ModeId(1), ModeId(1)]);
        let mut replay = Game::restore(catalog, held).unwrap();
        for actor in [CASTER, OPPONENT] {
            let pass = rider_command(&game, |action| *action == Action::Pass, None);
            assert_eq!(pass.pilot, actor);
            game.submit(&pass).unwrap();
            replay.submit(&pass).unwrap();
        }
        assert_eq!(game.trusted_state().objects_in(OPPONENT, Zone::Exile).len(), 2);
        assert_eq!(game.trusted_state().player(CASTER).unwrap().life, 45);
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), serde_json::to_vec(&replay.snapshot()).unwrap());
    }

    #[test]
    fn exact_repeatable_modes_consume_distinct_graveyard_occurrences() {
        use crate::game::artifacts::{ModeDefinition, object_predicate::TargetPredicateFilter};
        use crate::game::artifacts::cost::{CostDeclaration, ModeId, PaidCostReceipt};
        use crate::game::artifacts::instruction::GoadCreatureScope;
        let mut spell = card_def(SPELL_ID, "Modal Fixture", CardType::Sorcery, vec![], vec![]);
        let ability = &mut spell.abilities[0];
        ability.mode_count = Some(3);
        ability.allow_repeat_modes = true;
        let branch = |id, target, instruction| ModeDefinition {
            id: ModeId(id), targets: vec![target], instructions: vec![instruction],
            target_groups: vec![], distinct_this_turn: false,
        };
        ability.modes = vec![
            branch(0, TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    target_predicate: Some(TargetPredicateFilter::Monocolored),
                    ..Default::default()
                },
                maximum_mana_value: None,
            }, Operation::ReturnToHand { target: 0 }),
            branch(1, TargetRequirement::Creature, Operation::ModifyTarget {
                target: 0, modifier: layers::Modifier { power: -3, toughness: -3, ..Default::default() },
                condition: None,
            }),
            branch(2, TargetRequirement::Player, Operation::GoadCreatures {
                scope: GoadCreatureScope::TargetPlayer,
            }),
        ];
        let other = card_def(CREATURE_ID, "Monocolored Fixture", CardType::Instant, vec![],
            vec![Operation::GainLife { amount: 1 }]);
        let mut bad = spell.clone();
        bad.abilities[0].modes[0].instructions = vec![Operation::Draw { amount: 1 }];
        assert!(fixture_catalog_v6(vec![bad, other.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, other]).unwrap();
        let object = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "modal-occurrences", vec![
                object(SPELL_ID, Zone::Hand),
                object(CREATURE_ID, Zone::Graveyard),
                object(CREATURE_ID, Zone::Graveyard),
                object(CREATURE_ID, Zone::Graveyard),
            ]);
            let graveyard: Vec<_> = state.objects_in(CASTER, Zone::Graveyard).iter()
                .map(|&id| state.card(id).unwrap().reference()).collect();
            let hand = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(hand, Zone::Stack, Some(CASTER)).unwrap();
            let targets = graveyard.iter().map(|&object| Target::Object { object }).collect();
            let mut entry = stack_entry(source, targets);
            entry.paid_cost = Some(PaidCostReceipt {
                payer: CASTER, announced_source: hand, ability: format!("{SPELL_ID}:spell"),
                declaration: CostDeclaration { declared_modes: vec![ModeId(0); 3], ..Default::default() },
                mana_spent: [0; 6], spent_sources: vec![], default_destination: None,
                intrinsic_counter_prohibition: false, objects: vec![], source_damage: None,
                source_payment: None, counter: None, activation_price: None, granted_play: None,
            });
            if stale {
                let gone = state.move_object(graveyard[1], Zone::Exile, None).unwrap();
                state.move_object(gone, Zone::Graveyard, None).unwrap();
            }
            state.scheduler.stack.push(entry.clone());
            assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
            for position in 0..3 {
                entry.instruction = position;
                *state.scheduler.stack.last_mut().unwrap() = entry.clone();
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            }
            assert_eq!(state.card(graveyard[0].id).unwrap().zone, Zone::Hand);
            assert_eq!(state.card(graveyard[1].id).unwrap().zone, if stale { Zone::Graveyard } else { Zone::Hand });
            assert_eq!(state.card(graveyard[2].id).unwrap().zone, Zone::Hand);
        }
    }

    #[test]
    fn conditional_extra_turn_reads_committed_opponent_color_and_replays_order() {
        let opponent=SeatId(1);
        let spell = card_def(SPELL_ID, "Conditional Turn Fixture", CardType::Instant, vec![],
            vec![Operation::ExtraTurnIfOpponentCastColor { color: ManaColor::Blue }]);
        let mut blue_spell = card_def(CREATURE_ID, "Blue Spell Fixture", CardType::Instant, vec![],
            vec![Operation::Draw { amount: 1 }]);
        blue_spell.colors = vec![ManaColor::Blue];
        blue_spell.color_identity = vec![ManaColor::Blue];
        blue_spell.mana_cost = Some(ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] });
        let catalog = fixture_catalog_v6(vec![spell, blue_spell]).unwrap();
        let hand = |definition: &str, seat| FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone: Zone::Hand,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "opponent-cast-extra-turn", vec![
            hand(SPELL_ID, CASTER), hand(CREATURE_ID, CASTER), hand(CREATURE_ID, opponent),
        ]);
        events::enable_event_time(&mut state).unwrap();
        let start_turn = |state: &mut State, active| {
            let number = state.turn_sequence() + 1;
            state.scheduler.turn.active = active;
            state.scheduler.turn.number = number;
            state.begin_player_turn(active).unwrap();
            events::emit(state, EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan {
                active, number,
            })).unwrap();
            state.scheduler.turn.step = scheduler::Step::PrecombatMain;
            events::publish_step(state, &catalog, number, active, scheduler::Step::PrecombatMain)
                .unwrap();
        };
        start_turn(&mut state, CASTER);
        let commit_cast = |state: &mut State, seat, id: &str, spent| {
            let hand = state.objects_in(seat, Zone::Hand).iter()
                .filter_map(|&object| state.card(object))
                .find(|card| card.definition == id).unwrap().reference();
            let source = state.move_object(hand, Zone::Stack, Some(seat)).unwrap();
            let facts = layers::current_characteristics(state, &catalog, source).unwrap().unwrap();
            events::emit(state, EventKind::SpellCast {
                seat, source, origin: Zone::Hand, ability: format!("{id}:spell"), targets: vec![],
                spent, spent_sources: vec![], kicker_paid: false, warped: false, evoked: false,
                offering: None, announced_x: None, addons: vec![], default_destination: None, facts: Some(facts),
            }).unwrap();
            source
        };
        let own_blue = commit_cast(&mut state, CASTER, CREATURE_ID, [0, 1, 0, 0, 0, 0]);
        state.move_object(own_blue, Zone::Graveyard, None).unwrap();
        let source = commit_cast(&mut state, CASTER, SPELL_ID, [0, 0, 0, 0, 1, 1]);
        let entry=stack_entry(source,vec![]);
        state.scheduler.stack.push(entry.clone());
        assert!(matches!(resolve_next_instruction(&mut state,&catalog,&entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let opposed = commit_cast(&mut state, opponent, CREATURE_ID, [0, 1, 0, 0, 0, 0]);
        state.move_object(opposed,Zone::Graveyard,None).unwrap();
        let mut replay=state.clone();
        let mut later=state.clone();
        start_turn(&mut later, opponent);
        assert!(matches!(resolve_next_instruction(&mut later,&catalog,&entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        for state in [&mut state,&mut replay] {
            assert!(matches!(resolve_next_instruction(state,&catalog,&entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            let granted:Vec<_>=scheduler::extra_turns(state).collect();
            assert_eq!(granted.len(),1);
            assert_eq!(granted[0].player,CASTER);
        }
        assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn three_extra_land_plays_commit_exact_distinct_current_turn_grants() {
        let spell=card_def(SPELL_ID,"Land Fixture",CardType::Sorcery,vec![],
            vec![Operation::AdditionalLandPlays { count:3 }]);
        let catalog=fixture_catalog_v6(vec![spell]).unwrap();
        let mut state=fixture_state(&catalog,"three-land-grants",vec![FixtureCard {
            definition:SPELL_ID.into(), owner:CASTER, controller:CASTER, zone:Zone::Hand,
            tapped:false, commander:false,
        }]);
        let card=state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let source=state.move_object(card,Zone::Stack,Some(CASTER)).unwrap();
        let entry=stack_entry(source,vec![]);
        let mut replay=state.clone();
        let apply=|state:&mut State| {
            let turn=state.turn_sequence();
            assert!(matches!(resolve_next_instruction(state,&catalog,&entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.player(CASTER).unwrap().land_plays_remaining,4);
            let grants:Vec<_>=events::journal(state).iter().filter(|row| matches!(row.kind,
                EventKind::AdditionalLandPlayGranted { seat,turn:t } if seat==CASTER && t==turn
            )).map(|row|row.id).collect();
            assert_eq!(grants.len(),3);
            assert!(state.grant_additional_land_play(CASTER,grants[2]).is_err());
        };
        apply(&mut state);
        apply(&mut replay);
        assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn reveal_creature_or_graveyard_moves_only_the_revealed_top() {
        let spell = card_def(
            SPELL_ID,
            "Reveal Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::RevealCreatureOrGraveyard,
            }],
        );
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let other = card_def(
            LAND_ID, "Other", CardType::Instant, vec![], vec![Operation::Draw { amount: 1 }],
        );
        let catalog = fixture_catalog_v6(vec![spell, creature, other]).unwrap();
        for (top, enters) in [(CREATURE_ID, true), (LAND_ID, false)] {
            let fixture = |id: &str, zone| FixtureCard {
                definition: id.into(),
                owner: CASTER,
                controller: CASTER,
                zone,
                tapped: false,
                commander: false,
            };
            let mut state = fixture_state(
                &catalog,
                "reveal-creature-or-graveyard",
                vec![fixture(SPELL_ID, Zone::Hand), fixture(top, Zone::Library)],
            );
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let entry = stack_entry(source, Vec::new());
            assert!(matches!(
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert_eq!(state.battlefield().count(), usize::from(enters));
            assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), usize::from(!enters));
            assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
            assert!(state.objects_in(CASTER, Zone::Library).is_empty());
            assert_eq!(events::journal(&state).iter().filter(|event| {
                matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
            }).count(), 1);
        }
    }

    #[test]
    fn reveal_land_or_hand_handles_empty_land_and_nonland() {
        let spell = card_def(
            SPELL_ID,
            "Oracle Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand,
            }],
        );
        let creature = card_def(CREATURE_ID, "Elf Fixture", CardType::Creature, Vec::new(), Vec::new());
        let mut land = card_def(LAND_ID, "Forest Fixture", CardType::Land, Vec::new(), Vec::new());
        land.basic = true;
        land.subtypes = vec!["forest".into()];
        land.abilities = vec![AbilityDefinition {
            id: format!("{LAND_ID}:mana"),
            kind: AbilityKind::Activated {
                activation: crate::game::artifacts::ActivationSpec {
                    access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                    timing: crate::game::artifacts::ActivationTiming::Priority,
                    cost: crate::game::artifacts::ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: crate::game::artifacts::ActivationResult::Mana(
                        crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]),
                    ),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        let catalog = fixture_catalog_v6(vec![spell, creature, land]).unwrap();

        // Empty library skips without emitting a reveal event.
        let mut empty_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-empty",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let empty_spell = empty_state
            .card(empty_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let empty_source = empty_state
            .move_object(empty_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let empty_entry = stack_entry(empty_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut empty_state, &catalog, &empty_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(!events::journal(&empty_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { .. })
        }));

        // Land on top enters the battlefield.
        let mut land_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-land",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: LAND_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let land_spell = land_state
            .card(land_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let land_source = land_state
            .move_object(land_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let land_entry = stack_entry(land_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut land_state, &catalog, &land_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(land_state.battlefield().count(), 1);
        assert!(land_state.objects_in(CASTER, Zone::Library).is_empty());
        assert!(land_state.objects_in(CASTER, Zone::Hand).is_empty());
        assert!(events::journal(&land_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
        }));

        // Nonland on top goes to owner's hand.
        let mut nonland_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-nonland",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let nonland_spell = nonland_state
            .card(nonland_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let nonland_source = nonland_state
            .move_object(nonland_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let nonland_entry = stack_entry(nonland_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut nonland_state, &catalog, &nonland_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(nonland_state.battlefield().count(), 0);
        assert!(nonland_state.objects_in(CASTER, Zone::Library).is_empty());
        assert_eq!(nonland_state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert!(events::journal(&nonland_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
        }));
    }

    #[test]
    fn exchange_skips_protected_endpoint_when_the_other_remains_legal() {
        use crate::game::artifacts::instruction::ExchangePermanentRef;
        let spell = card_def(SPELL_ID, "Exchange", CardType::Sorcery,
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::Target { slot: 0 },
                right: ExchangePermanentRef::Target { slot: 1 },
            }]);
        let mut creature = card_def(CREATURE_ID, "Protected", CardType::Creature, vec![], vec![]);
        creature.keywords.push(Keyword::Hexproof);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "exchange-protection", vec![
            fixture(SPELL_ID, CASTER, Zone::Hand),
            fixture(CREATURE_ID, CASTER, Zone::Battlefield),
            fixture(CREATURE_ID, opponent, Zone::Battlefield),
        ]);
        let object = |seat, zone| state.card(state.objects_in(seat, zone)[0]).unwrap().reference();
        let left = object(CASTER, Zone::Battlefield);
        let right = object(opponent, Zone::Battlefield);
        let source = object(CASTER, Zone::Hand);
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(spell, vec![
            Target::Object { object: left }, Target::Object { object: right },
        ]);
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert_eq!(state.object(left).unwrap().controller, CASTER);
        assert_eq!(state.object(right).unwrap().controller, opponent);
    }

    #[test]
    fn bolster_ties_require_the_controller_to_choose_among_current_minima() {
        let spell = card_def(SPELL_ID, "Bolster", CardType::Sorcery, vec![],
            vec![Operation::Bolster { amount: 2 }]);
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let row = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "bolster-tie", vec![
            row(SPELL_ID, CASTER, Zone::Hand),
            row(CREATURE_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, SeatId(1), Zone::Battlefield),
        ]);
        let source = state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(spell, vec![]);
        let EffectProgress::Pending(decision) = resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
            else { panic!("a tie requires a choice") };
        assert_eq!(decision.continuation.actor(), CASTER);
        let slots = decision.continuation.choice_slots(&state, &catalog, &entry).unwrap();
        assert_eq!((slots[0].min, slots[0].max, slots[0].options.len()), (1,1,2));
        let a = state.card(state.objects_in(CASTER,Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(a, "+1/+1", 1).unwrap();
        assert!(validate_continuation_binding(&state,&catalog,&entry,&decision.continuation).is_err());
        let (count, eligible) = bolster_options(&state,&catalog,&entry,&Operation::BolsterArtifactTokenNames).unwrap();
        assert_eq!(count,0);
        assert_eq!(eligible.len(),1);
        assert_ne!(eligible[0],a);
    }

    #[test]
    fn greatest_toughness_draw_uses_current_toughness_and_accepts_a_tie() {
        use crate::game::artifacts::instruction_path::EffectCondition;
        use crate::game::artifacts::quantity::{EffectiveStat, PublicCondition};
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::Step;

        let body = vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerControlsGreatestCreatureStat {
                        stat: EffectiveStat::Toughness,
                    },
                ),
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }];
        let mut source = card_def(SPELL_ID, "Upkeep Beast", CardType::Creature, vec![], vec![]);
        source.power = Some(5);
        source.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{SPELL_ID}:upkeep"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], body));
        let mut creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        creature.toughness = Some(3);
        let land = crate::game::artifacts::fixture_forest(LAND_ID);
        let catalog = fixture_catalog_v6(vec![source, creature, land]).unwrap();
        let row = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "greatest-toughness-upkeep", vec![
            row(SPELL_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, SeatId(1), Zone::Battlefield),
            row(LAND_ID, CASTER, Zone::Library),
        ]);
        let source = state.cards().find(|card| card.definition == SPELL_ID).unwrap().reference();
        let mut entry = stack_entry(source, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:upkeep"));
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        state.add_counters(source, "+1/+1", 1).unwrap();
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    }

    #[test]
    fn tapped_creature_bolster_binds_live_amount_and_minimum_toughness_choices() {
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::Step;

        let mut source = card_def(SPELL_ID, "General", CardType::Creature, vec![], vec![]);
        source.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{SPELL_ID}:end"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::End,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::BolsterTappedCreatures]));
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, creature]).unwrap();
        let row = |id: &str, owner, tapped| FixtureCard {
            definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
            tapped, commander: false,
        };
        let mut state = fixture_state(&catalog, "tapped-bolster", vec![
            row(SPELL_ID, CASTER, true),
            row(CREATURE_ID, CASTER, false),
            row(CREATURE_ID, CASTER, true),
            row(CREATURE_ID, SeatId(1), true),
        ]);
        let source = state.cards().find(|card| card.definition == SPELL_ID).unwrap().reference();
        state.add_counters(source, "+1/+1", 1).unwrap();
        let mut entry = stack_entry(source, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:end"));
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else { panic!("the two least-tough creatures must require a choice") };
        let PendingInstruction::BolsterTie { amount, candidates, .. } = &decision.continuation.pending
        else { panic!("expected the bolster tie continuation") };
        assert_eq!(*amount, 2);
        assert_eq!(candidates.len(), 2);
        assert!(!candidates.contains(&source));
        validate_continuation_binding(&state, &catalog, &entry, &decision.continuation).unwrap();
        state.set_tapped(source, false).unwrap();
        assert!(validate_continuation_binding(&state, &catalog, &entry, &decision.continuation).is_err());
    }

    #[test]
    fn bounded_destroy_skips_protected_targets_and_accepts_an_empty_group() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let mut spell = card_def(SPELL_ID, "Destroy group", CardType::Sorcery, vec![],
            vec![Operation::DestroyTargets {
                targets: vec![], announced_target_count: true, regeneration: RegenerationPolicy::Allowed,
            }]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2),
        )];
        let mut creature = card_def(CREATURE_ID, "Protected", CardType::Creature, vec![], vec![]);
        creature.keywords.push(Keyword::Hexproof);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "destroy-group", vec![
            fixture(SPELL_ID, CASTER, Zone::Hand),
            fixture(CREATURE_ID, CASTER, Zone::Battlefield),
            fixture(CREATURE_ID, opponent, Zone::Battlefield),
        ]);
        let object = |seat, zone| state.card(state.objects_in(seat, zone)[0]).unwrap().reference();
        let own = object(CASTER, Zone::Battlefield);
        let protected = object(opponent, Zone::Battlefield);
        let source = object(CASTER, Zone::Hand);
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(spell, vec![]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 0, controllers: vec![],
        }];
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        entry.triggered_target_groups[0].count = 2;
        entry.object.targets = vec![Target::Object { object: own }, Target::Object { object: protected }];
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);
        assert_eq!(state.object(protected).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn linked_destruction_rechecks_the_creature_controller_and_incarnation() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
        let mut spell = card_def(SPELL_ID, "Linked destruction", CardType::Sorcery, vec![],
            vec![Operation::DestructionBatch { batch: DestructionBatch {
                recipients: crate::game::artifacts::RecipientRef::AnnouncedTarget { slot: 1 },
                regeneration: RegenerationPolicy::Allowed,
            }}]);
        spell.abilities[0].target_groups = vec![
            TargetGroup::new(TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::Fixed(1)),
            TargetGroup {
                same_player_group: Some(TargetGroupId(0)),
                ..TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::Fixed(1))
            },
        ];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "linked-destruction", vec![
            FixtureCard { definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Hand, tapped: false, commander: false },
            FixtureCard { definition: CREATURE_ID.into(), owner: opponent, controller: opponent,
                zone: Zone::Battlefield, tapped: false, commander: false },
        ]);
        let creature = state.battlefield().next().unwrap().reference();
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(spell, vec![Target::Player { seat: opponent }, Target::Object { object: creature }]);
        entry.triggered_target_groups = [0, 1].map(|id| DeclaredTargetGroup {
            group: TargetGroupId(id), count: 1, controllers: vec![],
        }).to_vec();
        assert_eq!(bindings::legal_target_object(&state, &catalog, &entry, 1).unwrap(), Some(creature));
        events::change_permanent_control(&mut state, creature, CASTER).unwrap();
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let left = state.move_object(creature, Zone::Exile, None).unwrap();
        let returned = state.move_object(left, Zone::Battlefield, Some(opponent)).unwrap();
        assert_ne!(returned, creature);
        assert!(bindings::legal_target_object(&state, &catalog, &entry, 1).unwrap().is_none());
    }

    #[test]
    fn entry_restraint_resolves_zero_or_one_and_separates_the_tap_from_control() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut source_card = card_def(SPELL_ID, "Source", CardType::Creature, vec![], vec![]);
        let mut trigger = source_card.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:entry");
        trigger.kind = AbilityKind::Triggered {
            event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
        };
        trigger.target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(1),
        )];
        trigger.instructions = vec![Operation::TapWhileSourceControlled { optional: true }];
        source_card.abilities.push(trigger);
        let host = card_def(CREATURE_ID, "Target", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source_card, host]).unwrap();
        let seat = SeatId(1);
        for (source_lost, already_tapped) in [(false, false), (false, true), (true, false)] {
            let mut state = fixture_state(&catalog, "entry-restraint", vec![
                FixtureCard {
                    definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                    zone: Zone::Battlefield, tapped: false, commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(), owner: seat, controller: seat,
                    zone: Zone::Battlefield, tapped: already_tapped, commander: false,
                },
            ]);
            let source = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
            let target = state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference();
            let mut entry = stack_entry(source, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.ability = Some(format!("{SPELL_ID}:entry"));
            entry.triggered_target_groups.push(DeclaredTargetGroup {
                group: TargetGroupId(0), count: 0, controllers: vec![],
            });
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Skipped)));
            assert_eq!(state.object(target).unwrap().tapped, already_tapped);
            assert!(state.object(target).unwrap().untap_locks_while_source_tapped.is_empty());
            if source_lost {
                state.change_control(source, seat).unwrap();
            }
            entry.triggered_target_groups[0].count = 1;
            entry.object.targets.push(Target::Object { object: target });
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert!(state.object(target).unwrap().tapped);
            assert_eq!(state.retain_and_check_untap_source_locks(target).unwrap(), !source_lost);
        }
    }

    #[test]
    fn grouped_recent_graveyard_return_rechecks_exact_arrival_and_declared_prefix() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        let mut spell = card_def(SPELL_ID, "Recent Return", CardType::Sorcery, vec![],
            vec![Operation::ReanimateTargets { targets:vec![0,1,2,3], tapped:false, entry_counter:None }]);
        spell.abilities[0].target_groups = vec![TargetGroup::own_recent_graveyard_creatures()];
        let creature = card_def(CREATURE_ID, "Bear", CardType::Creature, vec![], vec![]);
        let mut malformed = spell.clone();
        malformed.abilities[0].instructions[0] = Operation::ReanimateTargets {
            targets:vec![0,1], tapped:false, entry_counter:None
        };
        assert!(fixture_catalog_v6(vec![malformed]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "recent-graveyard-return", vec![
            fixture(SPELL_ID, Zone::Hand), fixture(CREATURE_ID, Zone::Battlefield),
            fixture(CREATURE_ID, Zone::Graveyard), fixture(CREATURE_ID, Zone::Battlefield),
        ]);
        if !events::has_event_time(&state) { events::enable_event_time(&mut state).unwrap(); }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let old = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let depart = |state: &mut State| {
            let subject = state.battlefield().next().unwrap().reference();
            let proposal = events::ZoneProposal::for_object(state, subject, Zone::Graveyard, None).unwrap();
            events::move_zone(state, &catalog, proposal).unwrap().object
        };
        let prior = depart(&mut state);
        state.scheduler.turn.number += 1;
        let current = depart(&mut state);
        let mut entry = stack_entry(source, Vec::new());
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group:TargetGroupId(0), count:0, controllers:vec![],
        }];
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let legal = |object| actions::target_is_legal(
            &state, &catalog,
            actions::TargetContext {
                actor: entry.object.controller,
                source: entry.object.source,
                source_stack: Some(entry.id),
            },
            &TargetGroup::own_recent_graveyard_creatures().requirement, &Target::Object {object},
        ).unwrap();
        assert!(!legal(old));
        assert!(!legal(prior));
        assert!(legal(current));
        entry.object.targets.push(Target::Object { object:current });
        entry.triggered_target_groups[0].count = 1;
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.battlefield().count(), 1);
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 2);
    }

    #[test]
    fn same_owner_graveyard_exile_binds_only_declared_cards() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(
            SPELL_ID,
            "Graveyard Exile Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ExileTargets { targets: vec![0, 1, 2, 3] }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::same_owner_graveyard_cards(4)];
        let creature = card_def(CREATURE_ID, "Bear", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(),
            owner: CASTER,
            controller: CASTER,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "same-owner-graveyard-exile",
            vec![
                fixture(SPELL_ID, Zone::Hand),
                fixture(CREATURE_ID, Zone::Graveyard),
                fixture(CREATURE_ID, Zone::Graveyard),
            ],
        );
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(source, Vec::new());
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let cards: Vec<_> = state.objects_in(CASTER, Zone::Graveyard).iter()
            .map(|id| state.card(*id).unwrap().reference()).collect();
        let mut entry = stack_entry(source, vec![
            Target::Object { object: cards[0] },
            Target::Object { object: cards[1] },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        state.move_object(cards[0], Zone::Hand, None).unwrap();
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(CASTER, Zone::Exile).len(), 1);
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
    }

    #[test]
    fn per_opponent_return_skips_a_target_that_changed_to_another_opponents_control() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::activation::{ActivationCost, ActivationSpec, ActivationTiming};

        let group = TargetGroup::opposing_artifacts_and_creatures_per_controller();
        let mut walker = card_def(SPELL_ID, "Return source", CardType::Planeswalker, vec![], vec![]);
        let mut activation = walker.abilities[0].clone();
        activation.id = format!("{SPELL_ID}:return");
        activation.target_groups = vec![group.clone()];
        activation.kind = AbilityKind::Activated {
            activation: ActivationSpec {
                access: Default::default(),
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost { generic: 0, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0,
                    energy_payment: 0, loyalty_delta: Some(-2), crew_power: None,
                    selected_cost: None, station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        };
        activation.instructions = vec![Operation::ReturnDistinctOpponentPermanentsToHand];
        walker.abilities.push(activation);
        let artifact = card_def(CREATURE_ID, "Artifact", CardType::Artifact, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![walker, artifact]).unwrap();
        let fixture = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let first = SeatId(1);
        let second = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "retained-opponent-controllers".into(), seed: 11, first_player: CASTER,
            config: GameConfig::default(),
            players: (0..3).map(|index| FixturePlayer { label: format!("P{index}"), life: 40 }).collect(),
            cards: vec![fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, first), fixture(CREATURE_ID, second)],
        }).unwrap();
        let object = |state: &State, seat| {
            state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference()
        };
        let source = object(&state, CASTER);
        let changed = object(&state, first);
        let unchanged = object(&state, second);
        let mut entry = stack_entry(source, vec![
            Target::Object { object: changed }, Target::Object { object: unchanged },
        ]);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:return"));
        entry.triggered_target_groups = vec![
            DeclaredTargetGroup { group: TargetGroupId(0), count: 2, controllers: vec![first, second] },
        ];
        state.change_control(changed, second).unwrap();
        assert!(actions::target_is_legal(&state, &catalog,
            actions::TargetContext {
                actor: entry.object.controller,
                source: entry.object.source,
                source_stack: Some(entry.id),
            },
            &group.requirement, &Target::Object { object: changed }).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.object(changed).unwrap().controller, second);
        assert!(state.objects_in(second, Zone::Hand).contains(&unchanged.id));
        assert!(state.objects_in(first, Zone::Hand).is_empty());
    }

    #[test]
    fn same_graveyard_drain_counts_committed_creature_exiles_once() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::TriggerEvent;

        let mut source = card_def(SPELL_ID, "Entry exile", CardType::Creature, vec![], vec![]);
        let mut trigger = source.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:drain");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.target_groups = vec![TargetGroup::same_owner_graveyard_cards(2)];
        trigger.instructions = vec![Operation::ExileSameGraveyardThenDrain];
        source.abilities.push(trigger);
        let card = card_def(CREATURE_ID, "Creature card", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, card]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "exile-creature-drain", vec![
                fixture(SPELL_ID, Zone::Battlefield, CASTER),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
            ]);
            let source = state.battlefield().next().unwrap().reference();
            let subjects: Vec<_> = state.objects_in(owner, Zone::Graveyard).iter()
                .map(|id| state.card(*id).unwrap().reference()).collect();
            let mut entry = stack_entry(source, subjects.iter().copied()
                .map(|object| Target::Object { object }).collect());
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.ability = Some(format!("{SPELL_ID}:drain"));
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count: 2, controllers: vec![] },
            ];
            if stale {
                for subject in &subjects {
                    state.move_object(*subject, Zone::Hand, None).unwrap();
                }
            }
            let actor_before = state.player(CASTER).unwrap().life;
            let opponent_before = state.player(owner).unwrap().life;
            let result = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!((stale, result),
                (true, EffectProgress::Complete(InstructionOutcome::Skipped))
                    | (false, EffectProgress::Complete(InstructionOutcome::Applied))));
            let shift = if stale { 0 } else { 2 };
            assert_eq!(state.player(CASTER).unwrap().life, actor_before + shift);
            assert_eq!(state.player(owner).unwrap().life, opponent_before - shift);
        }
    }

    #[test]
    fn opponent_nonland_return_uses_its_owner_and_skips_changed_controller() {
        let spell = card_def(
            SPELL_ID, "Return opposing spell or permanent", CardType::Instant,
            vec![TargetRequirement::opponent_spell_or_nonland_permanent()],
            vec![Operation::ReturnOpponentSpellOrNonlandToHand],
        );
        let artifact = card_def(CREATURE_ID, "Artifact", CardType::Artifact, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].targets[0] = TargetRequirement::Creature;
        assert!(fixture_catalog_v6(vec![wrong]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, artifact]).unwrap();
        let opponent = SeatId(1);
        let fixture = |definition: &str, zone, controller| FixtureCard {
            definition: definition.into(), owner: CASTER, controller, zone,
            tapped: false, commander: false,
        };
        for changed in [false, true] {
            let mut state = fixture_state(&catalog, "return-opponent-nonland", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Battlefield, opponent),
            ]);
            let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
            let target = state.battlefield().next().unwrap().reference();
            let entry = stack_entry(source, vec![Target::Object { object: target }]);
            if changed {
                state.change_control(target, CASTER).unwrap();
            }
            let progress = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!((changed, progress),
                (true, EffectProgress::Complete(InstructionOutcome::Skipped))
                    | (false, EffectProgress::Complete(InstructionOutcome::Applied))));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).contains(&target.id), !changed);
            assert!(state.objects_in(opponent, Zone::Hand).is_empty());
        }
    }

    #[test]
    fn targeted_player_shuffles_once_with_zero_or_some_surviving_graveyard_targets() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::instruction::GraveyardTargetScope;
        use crate::game::state::LibraryPosition;

        let mut spell = card_def(
            SPELL_ID, "Player graveyard shuffle", CardType::Instant, vec![],
            vec![Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Shuffle,
                scope: GraveyardTargetScope::AnnouncedPlayer,
            }],
        );
        spell.abilities[0].target_groups = TargetGroup::player_and_graveyard_cards(3).to_vec();
        let card = card_def(CREATURE_ID, "Card", CardType::Creature, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[1].same_player_group = None;
        assert!(fixture_catalog_v6(vec![wrong, card.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, card]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        for select_cards in [false, true] {
            let mut state = fixture_state(&catalog, "selected-target-player-shuffle", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, CASTER),
                fixture(CREATURE_ID, Zone::Library, owner),
            ]);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let cards = state.objects_in(owner, Zone::Graveyard);
            let departing = state.card(cards[0]).unwrap().reference();
            let surviving = state.card(cards[1]).unwrap().reference();
            let other_owner = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            let mut entry = stack_entry(source, vec![Target::Player { seat: owner }]);
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count: 1, controllers: vec![] },
                DeclaredTargetGroup { group: TargetGroupId(1), count: 0, controllers: vec![] },
            ];
            if select_cards {
                entry.triggered_target_groups[1].count = 2;
                entry.object.targets.extend([
                    Target::Object { object: departing },
                    Target::Object { object: surviving },
                ]);
                let mut foreign = entry.clone();
                foreign.object.targets[2] = Target::Object { object: other_owner };
                assert!(resolve_next_instruction(&mut state, &catalog, &foreign).is_err());
                state.move_object(departing, Zone::Hand, None).unwrap();
            }
            let shuffled = |state: &State| events::journal(state).iter()
                .filter(|event| matches!(event.kind, events::EventKind::LibraryShuffled { .. }))
                .count();
            let before = shuffled(&state);
            assert!(matches!(
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied),
            ));
            assert_eq!(shuffled(&state), before + 1);
            assert!(matches!(events::journal(&state).last().unwrap().kind,
                events::EventKind::LibraryShuffled { owner: seat } if seat == owner));
            assert_eq!(state.objects_in(owner, Zone::Library).contains(&surviving.id), select_cards);
            assert!(state.object(other_owner).is_ok());
        }
    }

    #[test]
    fn exile_to_graveyard_uses_the_existing_face_up_incarnation_and_its_owner() {
        let spell = card_def(
            SPELL_ID, "Exiled card return", CardType::Instant,
            vec![TargetRequirement::face_up_exiled_card()],
            vec![Operation::PutExiledCardInOwnerGraveyard { target: 0 }],
        );
        let creature = card_def(CREATURE_ID, "Exiled card", CardType::Creature, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].targets[0] = TargetRequirement::Creature;
        assert!(fixture_catalog_v6(vec![wrong, creature.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "exile-to-owner-graveyard", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Exile, owner),
            ]);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let target = state.card(state.objects_in(owner, Zone::Exile)[0]).unwrap().reference();
            let entry = stack_entry(source, vec![Target::Object { object: target }]);
            if stale {
                let previous = state.move_object(target, Zone::Hand, None).unwrap();
                state.move_object(previous, Zone::Exile, None).unwrap();
            }
            let progress = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!(
                (stale, progress),
                (false, EffectProgress::Complete(InstructionOutcome::Applied))
                    | (true, EffectProgress::Complete(InstructionOutcome::Skipped)),
            ));
            assert_eq!(state.objects_in(owner, Zone::Graveyard).contains(&target.id), !stale);
            assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        }
    }

    #[test]
    fn entry_shuffle_moves_only_the_announced_exiled_card_to_its_owners_library() {
        use crate::game::artifacts::TriggerEvent;

        let mut entrant = card_def(
            SPELL_ID,
            "Exile shuffle entrant",
            CardType::Creature,
            vec![],
            vec![],
        );
        let mut trigger = entrant.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:entry-shuffle");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.targets = vec![TargetRequirement::face_up_exiled_card()];
        trigger.instructions = vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }];
        trigger.costs = None;
        entrant.abilities.push(trigger);
        let card = card_def(CREATURE_ID, "Exiled card", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![entrant, card]).unwrap();
        let other = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "face-up-exile-shuffle",
            vec![
                fixture(SPELL_ID, Zone::Battlefield, CASTER),
                fixture(CREATURE_ID, Zone::Exile, other),
                fixture(CREATURE_ID, Zone::Exile, other),
                fixture(CREATURE_ID, Zone::Library, other),
            ],
        );
        let source = state.battlefield().next().unwrap().reference();
        let exiled = state.objects_in(other, Zone::Exile);
        let subject = state.card(exiled[0]).unwrap().reference();
        let untouched = state.card(exiled[1]).unwrap().reference();
        let mut entry = stack_entry(source, vec![Target::Object { object: subject }]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:entry-shuffle"));
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied),
        ));
        assert!(state.objects_in(other, Zone::Library).contains(&subject.id));
        assert_eq!(state.object(untouched).unwrap().zone, Zone::Exile);
        assert!(state.objects_in(CASTER, Zone::Library).is_empty());
    }

    #[test]
    fn tap_and_stun_targets_include_already_tapped_and_skip_a_departed_target() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        use crate::game::artifacts::instruction::MultiTargetCounterAmount;

        let mut spell = card_def(
            SPELL_ID,
            "Tap and stun",
            CardType::Sorcery,
            Vec::new(),
            vec![
                Operation::SetAnnouncedTargetsTapped { tapped: true },
                Operation::AddCountersToTargets {
                    targets: vec![0, 1],
                    kind: CounterKind::Stun,
                    count: MultiTargetCounterAmount::Fixed(2),
                    up_to: Some(2),
                    support_source_context: None,
                    announced_target_count: false,
                },
            ],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::up_to(2),
        )];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone, tapped| FixtureCard {
            definition: definition.into(),
            owner: CASTER,
            controller: CASTER,
            zone,
            tapped,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "tap-and-stun-targets",
            vec![
                fixture(SPELL_ID, Zone::Hand, false),
                fixture(CREATURE_ID, Zone::Battlefield, true),
                fixture(CREATURE_ID, Zone::Battlefield, false),
            ],
        );
        let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
        let target_by_tap = |state: &State, tapped| {
            state.battlefield().find(|card| card.tapped == tapped).unwrap().reference()
        };
        let already_tapped = target_by_tap(&state, true);
        let departing = target_by_tap(&state, false);
        let mut entry = stack_entry(source, vec![
            Target::Object { object: already_tapped },
            Target::Object { object: departing },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        let returned = state.move_object(departing, Zone::Hand, None).unwrap();
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped),
        ));
        entry.instruction = 1;
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied),
        ));
        assert_eq!(state.object(already_tapped).unwrap().counters.get("stun"), Some(&2));
        assert!(!state.object(returned).unwrap().counters.contains_key("stun"));
    }

    #[test]
    fn split_two_counter_share_uses_original_declaration() {
        assert_eq!(split_two_counter_share(0, true).unwrap(), 0);
        assert_eq!(split_two_counter_share(1, true).unwrap(), 2);
        assert_eq!(split_two_counter_share(2, true).unwrap(), 1);
        assert!(split_two_counter_share(0, false).is_err());
        assert!(split_two_counter_share(3, true).is_err());
    }

    #[test]
    fn two_independent_groups_can_place_counters_twice_on_one_creature() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup,TargetCount,TargetGroup,TargetGroupId};
        let mut spell = card_def(SPELL_ID,"Two placements",CardType::Instant,vec![],vec![
            Operation::PlaceCounterGroups { placements:[(CounterKind::PlusOnePlusOne,1);2] }
        ]);
        spell.abilities[0].target_groups = (0..2).map(|id| TargetGroup::new(
            TargetGroupId(id),TargetRequirement::Creature,TargetCount::Range { minimum:1,maximum:1 }
        )).collect();
        let creature = card_def(CREATURE_ID,"Bear",CardType::Creature,vec![],vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[0].count = TargetCount::up_to(1);
        assert!(fixture_catalog_v6(vec![wrong,creature.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell,creature]).unwrap();
        let mut state = fixture_state(&catalog,"two-placements",vec![
            FixtureCard { definition:SPELL_ID.into(), owner:CASTER,controller:CASTER,zone:Zone::Hand,tapped:false,commander:false },
            FixtureCard { definition:CREATURE_ID.into(), owner:CASTER,controller:CASTER,zone:Zone::Battlefield,tapped:false,commander:false },
        ]);
        let source = state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source,Zone::Stack,Some(CASTER)).unwrap();
        let object = state.card(state.objects_in(CASTER,Zone::Battlefield)[0]).unwrap().reference();
        let mut entry = stack_entry(source,vec![Target::Object { object };2]);
        entry.triggered_target_groups = (0..2).map(|id| DeclaredTargetGroup {
            group:TargetGroupId(id),count:1,controllers:vec![],
        }).collect();
        assert!(validate_resolution_targets(&state,&catalog,&entry).unwrap());
        resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
        assert_eq!(state.counter_count(object,"+1/+1").unwrap(),2);
        assert_eq!(events::journal(&state).iter().filter(|e|matches!(e.kind,
            events::EventKind::CounterPlaced { .. })).count(),2);
    }

    #[test]
    fn return_to_hand_targets_resolves_remaining_legal_target() {
        let gy_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let spell = card_def(
            SPELL_ID,
            "Duet Fixture",
            CardType::Sorcery,
            vec![gy_target.clone(), gy_target],
            vec![Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "return-to-hand-targets-partial",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let gy_refs: Vec<ObjectRef> = state
            .objects_in(CASTER, Zone::Graveyard)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        // Exile target 0 before resolution so only target 1 remains legal.
        state.move_object(gy_refs[0], Zone::Exile, None).unwrap();
        let entry = stack_entry(
            stack_source,
            vec![
                Target::Object { object: gy_refs[0] },
                Target::Object { object: gy_refs[1] },
            ],
        );

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    }

    #[test]
    fn block_restriction_requires_the_identical_announced_damage_group() {
        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};
        let mut spell = card_def(SPELL_ID, "Damage group", CardType::Instant, vec![], vec![
            Operation::AllocatedDamage { allocation: AllocatedDamage::FixedTargetRoles {
                roles: vec![RoleDamage { group: TargetGroupId(0), amount: 1 }]
            }},
            Operation::ProhibitDamageGroupBlocking,
        ]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(TargetGroupId(0),
            TargetRequirement::Creature, TargetCount::Range { minimum: 0, maximum: 3 })];
        assert!(fixture_catalog_v6(vec![spell.clone()]).is_ok());
        spell.abilities[0].target_groups[0].requirement = TargetRequirement::AnyTarget;
        assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
        spell.abilities[0].target_groups[0].requirement = TargetRequirement::Creature;
        spell.abilities[0].instructions.remove(0);
        assert!(fixture_catalog_v6(vec![spell]).is_err());
    }

    #[test]
    fn color_group_skips_creature_that_gained_shroud() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(
            SPELL_ID, "Color Fixture", CardType::Instant, Vec::new(),
            vec![Operation::SetTargetGroupColorUntilEndOfTurn { color: ManaColor::Blue }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 1 },
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let card = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "group-color-partial", vec![
            card(SPELL_ID, Zone::Hand),
            card(CREATURE_ID, Zone::Battlefield),
            card(CREATURE_ID, Zone::Battlefield),
        ]);
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let bears = state.objects_in(CASTER, Zone::Battlefield);
        let first = state.card(bears[0]).unwrap().reference();
        let second = state.card(bears[1]).unwrap().reference();
        let mut entry = stack_entry(source, vec![
            Target::Object { object: first }, Target::Object { object: second },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 2, controllers: Vec::new(),
        }];
        layers::add_until_end_of_turn(&mut state, &catalog, first, layers::Modifier {
            power: 0, toughness: 0, keywords: vec![Keyword::Shroud],
            granted_abilities: Vec::new(), remove_keywords: Vec::new(), protection: Vec::new(),
        }).unwrap();
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let colors = |object| layers::current_characteristics(&state, &catalog, object)
            .unwrap().unwrap().colors.to_vec();
        assert_eq!(colors(first), vec![ManaColor::Green]);
        assert_eq!(colors(second), vec![ManaColor::Blue]);
    }

    #[test]
    fn announced_untap_and_bonus_share_legal_creatures_at_resolution() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(SPELL_ID, "Group bonus", CardType::Instant, vec![],
            vec![Operation::UntapAndModifyAnnouncedCreatures { power: 2, toughness: 2 }]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(2),
        )];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        for (n, stale) in [(0, false), (1, false), (2, false), (2, true)] {
            let fixture = |definition: &str, zone, tapped| FixtureCard {
                definition: definition.into(), owner: CASTER, controller: CASTER,
                zone, tapped, commander: false,
            };
            let mut state = fixture_state(&catalog, "announced-untap", vec![
                fixture(SPELL_ID, Zone::Hand, false),
                fixture(CREATURE_ID, Zone::Battlefield, true),
                fixture(CREATURE_ID, Zone::Battlefield, false),
            ]);
            let host = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(host, Zone::Stack, Some(CASTER)).unwrap();
            let creatures: Vec<_> = state.battlefield().map(|c| c.reference()).collect();
            let mut entry = stack_entry(source, creatures.iter().take(n)
                .map(|&object| Target::Object { object }).collect());
            entry.triggered_target_groups = vec![DeclaredTargetGroup {
                group: TargetGroupId(0), count: n as u16, controllers: vec![],
            }];
            if stale {
                state.move_object(creatures[0], Zone::Hand, None).unwrap();
            }
            assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
            let result = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            if n == 0 {
                assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Skipped)));
            }
            for (index, object) in creatures.into_iter().enumerate() {
                if stale && index == 0 { continue; }
                let facts = layers::current_characteristics(&state, &catalog, object).unwrap().unwrap();
                if index < n {
                    assert!(!state.object(object).unwrap().tapped);
                    assert_eq!((facts.power, facts.toughness), (Some(4),Some(4)));
                } else {
                    assert_eq!((facts.power, facts.toughness), (Some(2),Some(2)));
                }
            }
        }
    }

    #[test]
    fn up_to_single_target_modify_targets_zero_skips_and_one_applies() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };

        let mut spell = card_def(
            SPELL_ID,
            "Optional Pump Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ModifyTargets {
                targets: vec![0],
                modifier: layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: -1,
                    toughness: -1,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: Some(1),
                condition: None,
            }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::UpTo(1),
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "up-to-single-target-modify-targets",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bear_ref = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();

        // Zero targets declared: legal under CR 608.2b and cleanly skips modifier.
        let mut zero_entry = stack_entry(stack_source, Vec::new());
        zero_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &zero_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let unchanged = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((unchanged.power, unchanged.toughness), (Some(2), Some(2)));
        assert!(!unchanged.keywords.contains(&Keyword::FirstStrike));

        // One legal target declared: applies modifier until end of turn.
        let mut one_entry = stack_entry(stack_source, vec![Target::Object { object: bear_ref }]);
        one_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &one_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &one_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let buffed = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((buffed.power, buffed.toughness), (Some(1), Some(1)));
        assert!(buffed.keywords.contains(&Keyword::FirstStrike));
    }

    #[test]
    fn up_to_single_target_modify_target_dynamic_zero_skips_and_one_applies() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        use crate::game::artifacts::quantity::{
            AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
            TurnMetric, ZoneScope,
        };

        let neg_life_gained = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                ..AmountArithmetic::default()
            },
        };
        let mut spell = card_def(
            SPELL_ID,
            "Gumdrop Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ModifyTargetDynamic {
                target: 0,
                power: neg_life_gained.clone(),
                toughness: neg_life_gained,
                keywords: Vec::new(),
                up_to: Some(1),
                condition: None,
            }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::UpTo(1),
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "up-to-single-target-modify-target-dynamic",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        events::emit(
            &mut state,
            events::EventKind::LifeChanged {
                seat: CASTER,
                delta: 1,
            },
        )
        .unwrap();
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bear_ref = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();

        // Zero targets declared: cleanly skips without failing.
        let mut zero_entry = stack_entry(stack_source, Vec::new());
        zero_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &zero_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let unchanged = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((unchanged.power, unchanged.toughness), (Some(2), Some(2)));

        // One legal target declared with 1 life gained this turn: gets -1/-1.
        let mut one_entry = stack_entry(stack_source, vec![Target::Object { object: bear_ref }]);
        one_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &one_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &one_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let shrunk = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((shrunk.power, shrunk.toughness), (Some(1), Some(1)));
    }

    #[test]
    fn return_to_hand_targets_bounces_battlefield_permanents_to_owners() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Double Bounce Fixture",
            CardType::Sorcery,
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "return-to-hand-targets-battlefield",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bf_refs: Vec<ObjectRef> = state
            .battlefield()
            .map(|card| card.reference())
            .collect();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(
            stack_source,
            vec![
                Target::Object { object: bf_refs[0] },
                Target::Object { object: bf_refs[1] },
            ],
        );

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.battlefield().count(), 0);
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(opponent, Zone::Hand).len(), 1);
    }

    fn emit_damage_event_to_object(
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
        affected: SeatId,
    ) -> events::EventId {
        events::emit(
            state,
            events::EventKind::Damage {
                source: events::DamageSource {
                    object: Some(source),
                    controller: CASTER,
                    keywords: events::DamageKeywords::default(),
                    colors: events::SourceColors::default(),
                    protection_creature: None,
                },
                target: events::DamageTarget::Object(target),
                attempted: 1,
                dealt: 1,
                combat: true,
                assigned_target: Some(events::DamageTarget::Object(target)),
                combat_source: None,
                affected: Some(affected),
                equipment: Vec::new(),
            },
        )
        .unwrap()
    }

    #[test]
    fn destroy_event_object_destroys_damaged_permanent_and_noops_after_zone_change() {
        use crate::game::artifacts::recipient::RegenerationPolicy;

        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Toxin Sliver Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamagedPermanent,
                regeneration: RegenerationPolicy::Allowed,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // Positive: destroys the damaged permanent.
        let mut state = fixture_state(
            &catalog,
            "destroy-event-object-positive",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let victim_ref = state.battlefield().next().unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let damage_event = emit_damage_event_to_object(&mut state, stack_source, victim_ref, opponent);
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::Damage { event: damage_event };

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.battlefield().count(), 0);
        assert_eq!(state.objects_in(opponent, Zone::Graveyard).len(), 1);

        // Departed/stale (CR 400.7): no-ops when the damaged object left the battlefield.
        let mut departed_state = fixture_state(
            &catalog,
            "destroy-event-object-departed",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let departed_spell = departed_state
            .card(departed_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let old_victim_ref = departed_state.battlefield().next().unwrap().reference();
        let departed_source = departed_state
            .move_object(departed_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let departed_damage =
            emit_damage_event_to_object(&mut departed_state, departed_source, old_victim_ref, opponent);
        departed_state
            .move_object(old_victim_ref, Zone::Hand, Some(opponent))
            .unwrap();
        let mut departed_entry = stack_entry(departed_source, Vec::new());
        departed_entry.trigger_context = events::TriggerContext::Damage {
            event: departed_damage,
        };

        assert!(matches!(
            resolve_next_instruction(&mut departed_state, &catalog, &departed_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(departed_state.objects_in(opponent, Zone::Hand).len(), 1);
        assert!(departed_state.objects_in(opponent, Zone::Graveyard).is_empty());
    }

    #[test]
    fn prohibit_next_untap_event_object_marks_damaged_permanent_and_noops_after_zone_change() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Kashi-Tribe Warriors Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps: 1,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // Positive: marks the damaged permanent with next_untap_skip_steps = 1.
        let mut state = fixture_state(
            &catalog,
            "prohibit-next-untap-event-object-positive",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let victim_ref = state.battlefield().next().unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let damage_event = emit_damage_event_to_object(&mut state, stack_source, victim_ref, opponent);
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::Damage { event: damage_event };

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(victim_ref).unwrap().next_untap_skip_steps, 1);

        // Departed/stale (CR 400.7): no-ops when the damaged object left the battlefield.
        let mut departed_state = fixture_state(
            &catalog,
            "prohibit-next-untap-event-object-departed",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let departed_spell = departed_state
            .card(departed_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let old_victim_ref = departed_state.battlefield().next().unwrap().reference();
        let departed_source = departed_state
            .move_object(departed_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let departed_damage =
            emit_damage_event_to_object(&mut departed_state, departed_source, old_victim_ref, opponent);
        departed_state
            .move_object(old_victim_ref, Zone::Hand, Some(opponent))
            .unwrap();
        let mut departed_entry = stack_entry(departed_source, Vec::new());
        departed_entry.trigger_context = events::TriggerContext::Damage {
            event: departed_damage,
        };

        assert!(matches!(
            resolve_next_instruction(&mut departed_state, &catalog, &departed_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn attached_sweep_includes_attachments_of_indestructible_creatures() {
        use crate::game::artifacts::instruction::AttachedDestructionScope;
        use crate::game::state::AttachmentTarget;
        let scope = AttachedDestructionScope::CreaturesAndAttached;
        let spell = card_def(SPELL_ID, "Sweep", CardType::Sorcery, Vec::new(),
            vec![Operation::DestroyAttachedSet { scope }]);
        let mut creature = card_def(CREATURE_ID, "Host", CardType::Creature, Vec::new(), Vec::new());
        creature.keywords.push(Keyword::Indestructible);
        let equipment_id = "21000000-0000-0000-0000-000000000084";
        let mut equipment = card_def(equipment_id, "Gear", CardType::Artifact, Vec::new(), Vec::new());
        equipment.subtypes.push("equipment".into());
        let catalog = fixture_catalog_v6(vec![spell, creature, equipment]).unwrap();
        let fixture = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER,
            zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "attached-sweep", vec![
            fixture(SPELL_ID, Zone::Hand), fixture(CREATURE_ID, Zone::Battlefield),
            fixture(equipment_id, Zone::Battlefield), fixture(equipment_id, Zone::Battlefield),
        ]);
        let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
        let host = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
        let objects: Vec<_> = state.battlefield().filter(|card| card.definition == equipment_id)
            .map(|card| card.reference()).collect();
        let gear = objects[0];
        state.object_mut(gear).unwrap().attached_to = Some(AttachmentTarget::Object(host));
        let entry = stack_entry(source, Vec::new());
        assert_eq!(public_group_destruction(&state, &catalog, &entry).unwrap(), vec![gear]);
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert!(state.object(host).is_ok());
        assert!(state.object(objects[1]).is_ok());
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);
    }

    #[test]
    fn destroy_event_object_respects_indestructible_and_shield_counter() {
        use crate::game::artifacts::recipient::RegenerationPolicy;

        const INDESTRUCTIBLE_ID: &str = "21000000-0000-0000-0000-000000000004";
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Toxin Sliver Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamagedPermanent,
                regeneration: RegenerationPolicy::Allowed,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Shielded Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let mut indestructible = card_def(
            INDESTRUCTIBLE_ID,
            "Indestructible Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        indestructible.keywords.push(Keyword::Indestructible);
        let catalog = fixture_catalog_v6(vec![spell, creature, indestructible]).unwrap();

        // Indestructible prevents destruction.
        let mut ind_state = fixture_state(
            &catalog,
            "destroy-event-object-indestructible",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: INDESTRUCTIBLE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let ind_spell = ind_state
            .card(ind_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let ind_ref = ind_state.battlefield().next().unwrap().reference();
        let ind_source = ind_state
            .move_object(ind_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let ind_damage = emit_damage_event_to_object(&mut ind_state, ind_source, ind_ref, opponent);
        let mut ind_entry = stack_entry(ind_source, Vec::new());
        ind_entry.trigger_context = events::TriggerContext::Damage { event: ind_damage };

        assert!(matches!(
            resolve_next_instruction(&mut ind_state, &catalog, &ind_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(ind_state.battlefield().count(), 1);
        assert!(ind_state.objects_in(opponent, Zone::Graveyard).is_empty());

        // Shield counter replaces destruction and is consumed.
        let mut shield_state = fixture_state(
            &catalog,
            "destroy-event-object-shield",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let shield_spell = shield_state
            .card(shield_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let shield_ref = shield_state.battlefield().next().unwrap().reference();
        let shield_source = shield_state
            .move_object(shield_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let shield_damage =
            emit_damage_event_to_object(&mut shield_state, shield_source, shield_ref, opponent);
        let mut shield_entry = stack_entry(shield_source, Vec::new());
        shield_entry.trigger_context = events::TriggerContext::Damage {
            event: shield_damage,
        };
        place_counters(&mut shield_state, &catalog, &shield_entry, shield_ref, CounterKind::Shield, 1)
            .unwrap();

        assert!(matches!(
            resolve_next_instruction(&mut shield_state, &catalog, &shield_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(shield_state.battlefield().count(), 1);
        assert!(shield_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(
            shield_state
                .object(shield_ref)
                .unwrap()
                .counters
                .get(CounterKind::Shield.name())
                .copied()
                .unwrap_or(0),
            0
        );
    }

    fn commit_fixture_zone_moves(
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<events::ZoneProposal>,
    ) -> Vec<events::ZoneArrival> {
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            state,
            catalog,
            proposals,
            events::ZoneOptions::default(),
        )
        .unwrap() else {
            panic!("unexpected replacement choice in fixture move");
        };
        events::commit_zone_change_with_demands(
            state,
            catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap()
    }

    #[test]
    fn artifact_return_haste_changes_only_the_committed_arrival() {
        use crate::game::artifacts::instruction::{PublicZoneRelationAxis, PublicZoneSeatScope};
        let artifact = card_def(CREATURE_ID, "Returning Artifact", CardType::Artifact, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![artifact]).unwrap();
        let mut state = fixture_state(&catalog, "artifact-haste-arrival", vec![
            FixtureCard { definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Battlefield, tapped: false, commander: false },
            FixtureCard { definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false },
        ]);
        let old = state.battlefield().next().unwrap().reference();
        let dead = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, dead, Zone::Battlefield, Some(CASTER)).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
        let entry = stack_entry(old, vec![]);
        let selection = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard, destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner, scope: PublicZoneSeatScope::Actor, exclude_source: false,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard], types_all: vec![CardType::Artifact],
                token: Some(false), ..Default::default()
            },
            battlefield_controller: Some(RecipientRef::Controller), battlefield_tapped: false,
        };
        let followup = PublicZoneFollowup {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            action: PublicZoneFollowupAction::GrantHasteToArrivals,
        };
        apply_public_zone_followup(&mut state, &catalog, &entry, &selection, &followup,
            std::slice::from_ref(&arrival)).unwrap();
        assert!(layers::current_characteristics(&state, &catalog, arrival.object).unwrap().unwrap().has_keyword(Keyword::Haste));
        assert!(!layers::current_characteristics(&state, &catalog, old).unwrap().unwrap().has_keyword(Keyword::Haste));
    }

    #[test]
    fn bounded_detain_tracks_only_current_opposing_nonlands() {
        let catalog = fixture_catalog_v6(vec![
            card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]),
            crate::game::artifacts::fixture_forest(LAND_ID),
        ]).unwrap();
        let other = SeatId(1);
        let mut state = fixture_state(&catalog, "bounded-detain", vec![
            FixtureCard { definition:CREATURE_ID.into(), owner:CASTER, controller:CASTER,
                zone:Zone::Battlefield, tapped:false, commander:false },
            FixtureCard { definition:CREATURE_ID.into(), owner:other, controller:other,
                zone:Zone::Battlefield, tapped:false, commander:false },
            FixtureCard { definition:LAND_ID.into(), owner:other, controller:other,
                zone:Zone::Battlefield, tapped:false, commander:false },
        ]);
        let source = state.battlefield().find(|card| card.controller == CASTER).unwrap().reference();
        let opposite = state.battlefield().find(|card| card.controller == other
            && card.definition == CREATURE_ID).unwrap().reference();
        let mv = layers::current_characteristics(&state, &catalog, opposite).unwrap().unwrap()
            .mana_value.unwrap();
        let entry = stack_entry(source, vec![]);
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv - 1).unwrap()).unwrap();
        assert!(state.detain_designations.is_empty());
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv).unwrap()).unwrap();
        assert_eq!(state.detain_designations.len(), 1);
        assert_eq!(state.detain_designations[0].permanent, opposite);
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv).unwrap()).unwrap();
        assert_eq!(state.detain_designations.len(), 1);
    }

    #[test]
    fn source_counter_sweep_keeps_departure_count_and_regeneration_policy() {
        use crate::game::artifacts::instruction::SweepManaValue;
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let catalog = fixture_catalog_v6(vec![
            card_def(SPELL_ID, "Sweep Source", CardType::Enchantment, vec![], vec![]),
            card_def(CREATURE_ID, "Creature to Sweep", CardType::Creature, vec![], vec![]),
        ]).unwrap();
        let fixture = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "counter-sweep", vec![
            fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, SeatId(1)),
        ]);
        let source = state.battlefield().find(|card| card.definition == SPELL_ID).unwrap().reference();
        let creature = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
        state.add_counters(source, "age", 2).unwrap();
        let entry = stack_entry(source, vec![]);
        let operation = Operation::DestroyByManaValue {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            },
            bound: SweepManaValue::SourceCounter {
                counter: CounterKind::Age, regeneration: RegenerationPolicy::Prohibited,
            },
        };
        let expected = sweep_proposals(&state, &catalog, &entry, &operation).unwrap();
        assert_eq!(expected.len(), 1);
        assert_eq!(expected[0].subject, creature);
        assert_eq!(expected[0].regeneration, RegenerationPolicy::Prohibited);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &state, &catalog, vec![proposal], events::ZoneOptions::default(),
        ).unwrap() else {
            panic!("ordinary source departure should commit immediately");
        };
        events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, std::collections::BTreeMap::from([(
                source, events::DepartureDemand { counters: true, ..Default::default() },
            )]),
        ).unwrap();
        assert_eq!(sweep_proposals(&state, &catalog, &entry, &operation).unwrap(), expected);
    }

    #[test]
    fn reanimation_life_uses_committed_battlefield_toughness_and_skips_replacement_destination() {
        let creature = card_def(CREATURE_ID, "Returned Creature", CardType::Creature, vec![], vec![]);
        let printed_toughness = creature.toughness.unwrap();
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = fixture_state(&catalog, "reanimation-toughness", vec![
            FixtureCard {
                definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false,
            },
            FixtureCard {
                definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false,
            },
        ]);
        let subjects = state.objects_in(CASTER, Zone::Graveyard).iter()
            .map(|&id| state.card(id).unwrap().reference()).collect::<Vec<_>>();
        let initial_life = state.player(CASTER).unwrap().life;
        let commit = |state: &mut State, source, destination| {
            let proposal = ZoneProposal::for_object(state, source, destination,
                (destination == Zone::Battlefield).then_some(CASTER)).unwrap();
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                state, &catalog, vec![proposal], events::ZoneOptions::default(),
            ).unwrap() else { panic!("fixture needs fixed zone proposals"); };
            events::commit_zone_change(state, &catalog, draft).unwrap().remove(0)
        };
        let entered = commit(&mut state, subjects[0], Zone::Battlefield);
        state.add_counters(entered.object, "+1/+1", 2).unwrap();
        np_rules_effects_dispatch::EffectsDispatchHost::zone_results_gain_returned_toughness(
            &host_dispatch::RuntimeEffectsDispatchHost,
            &mut state,
            &catalog,
            CASTER,
            &entered,
        )
        .unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, initial_life + printed_toughness + 2);
        let exiled = commit(&mut state, subjects[1], Zone::Exile);
        np_rules_effects_dispatch::EffectsDispatchHost::zone_results_gain_returned_toughness(
            &host_dispatch::RuntimeEffectsDispatchHost,
            &mut state,
            &catalog,
            CASTER,
            &exiled,
        )
        .unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, initial_life + printed_toughness + 2);
        assert!(events::journal(&state).iter().any(|event|
            event.cause == Some(entered.event) && matches!(event.kind,
                EventKind::LifeGained { seat: CASTER, .. })));
    }

    #[test]
    fn controlled_creature_death_uses_sealed_attack_status_to_draw_or_damage() {
        use crate::game::artifacts::{TriggerEvent, fixture_ability};
        use crate::game::events::death_observers::{DiesObserverFilter, DiesControllerRelation};

        let mut observer = card_def(SPELL_ID, "Death Combat Observer", CardType::Creature, vec![], vec![]);
        observer.abilities.push(fixture_ability(
            format!("{SPELL_ID}:death"), AbilityKind::Triggered {
                event: TriggerEvent::DiesObserverFiltered {
                    source: events::SourceRoster::Battlefield,
                    filter: DiesObserverFilter { require_creature: true,
                        controller: DiesControllerRelation::SourceController, exclude_self: true,
                        ..Default::default() },
                    intervening: None,
                },
            },
            vec![], vec![Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage: 1 }],
        ));
        let mut subject_definition = card_def(CREATURE_ID, "Departing Creature", CardType::Creature, vec![], vec![]);
        subject_definition.keywords.push(Keyword::Haste);
        let catalog = fixture_catalog_v6(vec![observer, subject_definition]).unwrap();
        let other = SeatId(1);
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        for attacking in [false, true] {
            let mut state = fixture_state(&catalog, "death-combat-branch", vec![
                fixture(SPELL_ID, Zone::Battlefield), fixture(CREATURE_ID, Zone::Battlefield),
                fixture(CREATURE_ID, Zone::Library),
            ]);
            let source = state.battlefield().find(|card| card.definition == SPELL_ID).unwrap().reference();
            let subject = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
            state.scheduler.turn.number = 1;
            if attacking {
                state.scheduler.turn.step = crate::game::scheduler::Step::DeclareAttackers;
                crate::game::combat::begin_combat(&mut state);
                crate::game::combat::declare_attackers(&catalog, &mut state, CASTER, &[
                    crate::game::combat::AttackAssignment { attacker: subject, defender: other, permanent: None },
                ]).unwrap();
            }
            let proposal = ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
            events::move_zone(&mut state, &catalog, proposal).unwrap();
            let receipt = events::departure(&state, subject).unwrap();
            assert_eq!(receipt.attacking_before(), Some(attacking));
            let trigger = events::waiting_triggers_for_source(&state, source).pop().unwrap();
            let mut frame = stack_entry(source, vec![]);
            frame.object.kind = StackKind::TriggeredAbility;
            frame.object.program.ability = Some(trigger.ability.clone());
            frame.trigger_context = trigger.context;
            frame.trigger_occurrence = Some(events::TriggerReceiptId {
                id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
            });
            let mut wrong = frame.clone();
            wrong.object.source = Some(subject);
            assert!(resolve_next_instruction(&mut state, &catalog, &wrong).is_err());
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), usize::from(attacking));
            assert_eq!(state.player(other).unwrap().life, if attacking { 40 } else { 39 });
        }
    }

    #[test]
    fn death_return_moves_the_exact_arrival_to_its_owner_tapped() {
        let creature = card_def(CREATURE_ID, "Death Return", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let owner = SeatId(1);
        let mut state = fixture_state(&catalog, "death-owner-return", vec![FixtureCard {
            definition: CREATURE_ID.into(), owner, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let subject = state.battlefield().next().unwrap().reference();
        state.add_counters(subject, "+1/+1", 1).unwrap();
        let death = ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![death]).remove(0);
        let mut entry = stack_entry(subject, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_context = events::TriggerContext::SubscribedZone { subject, event: arrival.event };
        let operation = Operation::ReturnDeathArrivalTappedToOwner;
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: arrival.event, discovery: None,
        });
        let proposals = movement_proposals(&state, &catalog, &entry, &operation, None).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, arrival.object);
        assert_eq!(proposals[0].controller, Some(owner));
        let options = ordinary_zone_options(&state, &catalog, &entry, &operation, &proposals).unwrap();
        assert_eq!(options.enters_tapped, vec![arrival.object]);
        let moved = ZoneProposal::for_object(&state, arrival.object, Zone::Exile, None).unwrap();
        let exiled = commit_fixture_zone_moves(&mut state, &catalog, vec![moved]).remove(0);
        let back = ZoneProposal::for_object(&state, exiled.object, Zone::Graveyard, None).unwrap();
        commit_fixture_zone_moves(&mut state, &catalog, vec![back]);
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).unwrap().is_empty());
    }

    #[test]
    fn linked_return_respects_incarnation_destination_and_trigger_controller() {
        let creature = card_def(CREATURE_ID, "Linked permanent", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        for destination in [Zone::Graveyard, Zone::Exile] {
            let mut state = fixture_state(&catalog, "linked-departure", vec![FixtureCard {
                definition: CREATURE_ID.into(), owner: SeatId(1), controller: SeatId(1),
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let subject = state.battlefield().next().unwrap().reference();
            let proposal = ZoneProposal::for_object(&state, subject, destination, None).unwrap();
            let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
            let mut entry = stack_entry(subject, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.trigger_context = events::TriggerContext::SubscribedZone { subject, event: arrival.event };
            let op = Operation::ReanimateDepartedPermanent;
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).is_err());
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: arrival.event, discovery: None,
            });
            let proposals = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            assert_eq!(proposals.len(), 1);
            assert_eq!(proposals[0].object, arrival.object);
            assert_eq!(proposals[0].controller, Some(CASTER));
            let returned = commit_fixture_zone_moves(&mut state, &catalog, proposals).remove(0);
            assert_eq!(state.object(returned.object).unwrap().controller, CASTER);
            let again = ZoneProposal::for_object(&state, returned.object, destination, None).unwrap();
            commit_fixture_zone_moves(&mut state, &catalog, vec![again]);
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap().is_empty());
        }
    }

    #[test]
    fn move_event_card_from_private_origin_exiles_only_the_original_arrival() {
        let opponent = SeatId(1);
        let spell = card_def(SPELL_ID, "Event Exile Fixture", CardType::Sorcery, vec![],
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Exile, position: None, require_zone_change_counter: true,
            }]);
        let creature = card_def(CREATURE_ID, "Creature Fixture", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, seat| FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone: Zone::Hand,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "exact-event-exile", vec![
            fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, opponent),
        ]);
        let held = state.card(state.objects_in(opponent, Zone::Hand)[0]).unwrap().reference();
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let proposal = events::ZoneProposal::for_object(&state, held, Zone::Graveyard, None).unwrap();
        let [arrival] = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal])
            .try_into().unwrap();
        assert!(matches!(events::event_at(&state, arrival.event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged { from: None, origin: Zone::Hand, .. })));
        let mut entry = stack_entry(source, vec![]);
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: arrival.object, event: arrival.event,
        };

        let mut changed = state.clone();
        let hand = changed.move_object(arrival.object, Zone::Hand, None).unwrap();
        let returned = changed.move_object(hand, Zone::Graveyard, None).unwrap();
        assert_ne!(returned, arrival.object);
        assert!(matches!(resolve_next_instruction(&mut changed, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert_eq!(changed.object(returned).unwrap().zone, Zone::Graveyard);

        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.objects_in(opponent, Zone::Exile), &[arrival.object.id]);
    }

    #[test]
    fn move_event_card_to_owner_zone_moves_to_owner_library_hand_and_shuffles() {
        use crate::game::state::LibraryPosition;

        let opponent = SeatId(1);
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());

        // 1. Move to owner's library bottom (owner != controller) and respect CR 400.7.
        let bottom_spell = card_def(
            SPELL_ID,
            "Event Library Bottom Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Bottom),
                require_zone_change_counter: true,
            }],
        );
        let bottom_catalog = fixture_catalog_v6(vec![bottom_spell, creature.clone()]).unwrap();
        let mut bottom_state = fixture_state(
            &bottom_catalog,
            "move-event-card-bottom",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let existing_lib = bottom_state.objects_in(opponent, Zone::Library)[0];
        let spell_ref = bottom_state
            .card(bottom_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let perm_ref = bottom_state.battlefield().next().unwrap().reference();
        let stack_source = bottom_state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let proposal = events::ZoneProposal::for_object(&bottom_state, perm_ref, Zone::Graveyard, None)
            .unwrap();
        let [arrival] = commit_fixture_zone_moves(&mut bottom_state, &bottom_catalog, vec![proposal])
            .try_into()
            .unwrap();
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: arrival.previous,
            event: arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut bottom_state, &bottom_catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let owner_lib = bottom_state.objects_in(opponent, Zone::Library);
        assert_eq!(owner_lib.len(), 2);
        assert_eq!(owner_lib[0], arrival.object.id);
        assert_eq!(owner_lib[1], existing_lib);
        assert!(bottom_state.objects_in(CASTER, Zone::Library).is_empty());

        // Stale / departed (CR 400.7): second resolution skips without moving.
        assert!(matches!(
            resolve_next_instruction(&mut bottom_state, &bottom_catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        // 2. Move to owner's library with shuffle emits LibraryShuffled.
        let shuffle_spell = card_def(
            SPELL_ID,
            "Event Library Shuffle Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
                require_zone_change_counter: true,
            }],
        );
        let shuffle_catalog = fixture_catalog_v6(vec![shuffle_spell, creature.clone()]).unwrap();
        let mut shuffle_state = fixture_state(
            &shuffle_catalog,
            "move-event-card-shuffle",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let s_spell = shuffle_state
            .card(shuffle_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let s_perm = shuffle_state.battlefield().next().unwrap().reference();
        let s_source = shuffle_state
            .move_object(s_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let s_proposal =
            events::ZoneProposal::for_object(&shuffle_state, s_perm, Zone::Graveyard, None).unwrap();
        let [s_arrival] =
            commit_fixture_zone_moves(&mut shuffle_state, &shuffle_catalog, vec![s_proposal])
                .try_into()
                .unwrap();
        let mut s_entry = stack_entry(s_source, Vec::new());
        s_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: s_arrival.previous,
            event: s_arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut shuffle_state, &shuffle_catalog, &s_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(shuffle_state.objects_in(opponent, Zone::Library).len(), 1);
        assert!(events::journal(&shuffle_state).iter().any(|row| {
            matches!(row.kind, events::EventKind::LibraryShuffled { owner } if owner == opponent)
        }));

        // 3. Move to owner's hand returns to owner, not controller.
        let hand_spell = card_def(
            SPELL_ID,
            "Event Hand Return Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }],
        );
        let hand_catalog = fixture_catalog_v6(vec![hand_spell, creature]).unwrap();
        let mut hand_state = fixture_state(
            &hand_catalog,
            "move-event-card-hand",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let h_spell = hand_state
            .card(hand_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let h_perm = hand_state.battlefield().next().unwrap().reference();
        let h_source = hand_state
            .move_object(h_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let h_proposal =
            events::ZoneProposal::for_object(&hand_state, h_perm, Zone::Graveyard, None).unwrap();
        let [h_arrival] =
            commit_fixture_zone_moves(&mut hand_state, &hand_catalog, vec![h_proposal])
                .try_into()
                .unwrap();
        let mut h_entry = stack_entry(h_source, Vec::new());
        h_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: h_arrival.previous,
            event: h_arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut hand_state, &hand_catalog, &h_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(hand_state.objects_in(opponent, Zone::Hand).len(), 1);
        assert!(hand_state.objects_in(CASTER, Zone::Hand).is_empty());
    }

    #[test]
    fn reanimate_with_followup_uses_announced_graveyard_scope_after_restore() {
        use crate::game::artifacts::instruction::{EntryCounterOperand, ReanimateFollowup, ReanimateHasteDuration};
        use crate::game::artifacts::object_predicate::SeatRelation;
        use crate::game::wire::Action;

        let predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        for (requirement, owner, forbidden) in [
            (rider_target(), CASTER, Some(OPPONENT)),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate { owner: Some(SeatRelation::Opponent), ..predicate.clone() },
                    maximum_mana_value: Some(2),
                },
                OPPONENT,
                Some(CASTER),
            ),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: predicate.clone(),
                    maximum_mana_value: None,
                },
                CASTER,
                None,
            ),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: predicate.clone(),
                    maximum_mana_value: None,
                },
                OPPONENT,
                None,
            ),
        ] {
            let mut spell = card_def(
                SPELL_ID, "Return Witness", CardType::Sorcery, vec![requirement],
                vec![Operation::ReanimateWithFollowup {
                    target: 0,
                    tapped: true,
                    entry_counter: None,
                    followup: Box::new(ReanimateFollowup {
                        haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                        power_boost: 2,
                        entry_counter: Some(EntryCounterOperand {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                            required_type: CardType::Creature,
                        }),
                        ..Default::default()
                    }),
                }],
            );
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            let creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            let (catalog, mut game) = rider_game(vec![spell, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Hand),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
                rider_fixture(CREATURE_ID, OPPONENT, Zone::Graveyard),
            ]);
            let graveyard_card = |game: &crate::game::Game, seat| {
                let state = game.trusted_state();
                state.card(state.objects_in(seat, Zone::Graveyard)[0]).unwrap().reference()
            };
            let original = graveyard_card(&game, owner);
            let other = graveyard_card(&game, if owner == CASTER { OPPONENT } else { CASTER });
            let cast = |action: &Action| matches!(action, Action::Cast { .. });
            if let Some(forbidden) = forbidden {
                let bad = rider_command(&game, cast, Some(graveyard_card(&game, forbidden)));
                let before = game.snapshot();
                assert!(game.submit(&bad).is_err());
                assert_eq!(game.snapshot(), before);
            }
            let good = rider_command(&game, cast, Some(original));
            game.submit(&good).unwrap();
            let mut restored = crate::game::Game::restore(catalog.clone(), game.snapshot()).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let pass = rider_command(&game, |action| *action == Action::Pass, None);
                assert_eq!(game.submit(&pass).unwrap().events, restored.submit(&pass).unwrap().events);
            }
            let state = game.trusted_state();
            let returned = state.card(original.id).unwrap();
            assert_eq!((returned.zone, returned.owner, returned.controller), (Zone::Battlefield, owner, CASTER));
            assert_ne!(returned.reference(), original);
            assert!(returned.tapped);
            assert_eq!(state.counter_count(returned.reference(), "+1/+1").unwrap(), 1);
            let facts = layers::current_characteristics(state, &catalog, returned.reference()).unwrap().unwrap();
            assert!(facts.has_keyword(Keyword::Haste));
            assert_eq!((facts.power, facts.toughness), (Some(5), Some(3)));
            assert_eq!(state.object(other).unwrap().zone, Zone::Graveyard);
            assert_eq!(game.snapshot(), restored.snapshot());
        }
    }

    #[test]
    fn reanimate_top_creature_is_read_at_resolution_from_the_correct_graveyard() {
        use crate::game::artifacts::{
            ReanimateDelayedDeparture, ReanimateDeparture, ReanimateEndStep,
            ReanimateFollowup, ReanimateHasteDuration,
        };
        let op = Operation::ReanimateControllerGraveyardTop {
            tapped: false,
            followup: Some(Box::new(ReanimateFollowup {
                haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                delayed_departure: Some(ReanimateDelayedDeparture {
                    departure: ReanimateDeparture::Exile,
                    end_step: ReanimateEndStep::Next,
                    exile_on_leave: false,
                }),
                ..ReanimateFollowup::default()
            })),
        };
        let catalog = fixture_catalog_v6(vec![
            card_def(SPELL_ID, "Top Creature", CardType::Instant, vec![], vec![op.clone()]),
            card_def(CREATURE_ID, "Bear", CardType::Creature, vec![], vec![]),
        ]).unwrap();
        let dead = |id: &str, owner| FixtureCard {
            definition: id.into(), owner, controller: owner, zone: Zone::Graveyard,
            tapped: false, commander: false,
        };
        for mask in 0_u32..16 {
            let mut cards = vec![FixtureCard {
                definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Hand, tapped: false, commander: false,
            }];
            for position in 0..4 {
                cards.push(dead(if mask & (1_u32 << position) != 0 {
                    CREATURE_ID
                } else {
                    SPELL_ID
                }, CASTER));
            }
            cards.push(dead(CREATURE_ID, SeatId(1)));
            let mut state = fixture_state(&catalog, "top-creature-mask", cards);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let entry = stack_entry(source, Vec::new());
            let grave = state.objects_in(CASTER, Zone::Graveyard).to_vec();
            let result = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            if mask == 0 {
                assert!(result.is_empty());
            } else {
                let expected = grave[mask.ilog2() as usize];
                assert_eq!(result.len(), 1);
                assert_eq!(result[0].object, state.card(expected).unwrap().reference());
                assert_eq!(result[0].origin, Zone::Graveyard);
                assert_eq!(result[0].destination, Zone::Battlefield);
                assert_eq!(result[0].controller, Some(CASTER));
            }
            assert_eq!(state.objects_in(CASTER, Zone::Graveyard), grave.as_slice());

            // Removing the other seat’s newest creature cannot alter the result.
            let newest = state.card(state.objects_in(SeatId(1), Zone::Graveyard)[0]).unwrap().reference();
            let shift = ZoneProposal::for_object(&state, newest, Zone::Exile, None).unwrap();
            let moved = commit_fixture_zone_moves(&mut state, &catalog, vec![shift]);
            assert_eq!(moved.len(), 1);
            assert_eq!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap(), result);

            if let Some(candidate) = result.first() {
                let leave = ZoneProposal::for_object(&state, candidate.object, Zone::Exile, None).unwrap();
                let removed = commit_fixture_zone_moves(&mut state, &catalog, vec![leave]);
                assert_eq!(removed.len(), 1);
                let remaining = mask ^ (1_u32 << mask.ilog2());
                let again = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
                if remaining == 0 {
                    assert!(again.is_empty());
                } else {
                    assert_eq!(again.len(), 1);
                    assert_eq!(again[0].object.id, grave[remaining.ilog2() as usize]);
                }
            }
        }
    }

    #[test]
    fn source_death_counter_snapshot_survives_return_and_checks_source() {
        use crate::game::artifacts::TriggerEvent;
        let mut creature = card_def(CREATURE_ID, "Counter Fixture", CardType::Creature, vec![], vec![]);
        let mut trigger = creature.abilities[0].clone();
        trigger.id = format!("{CREATURE_ID}:death");
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscription(events::Subscription {
                source: events::SourceRoster::Battlefield,
                timing: events::Timing::Zone {
                    transition: events::ZoneTiming::Dies,
                    subject: events::SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: events::Cardinality::EachMember,
                limit: None, intervening: None,
            }),
        };
        trigger.targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            },
        }];
        trigger.instructions = vec![Operation::PlaceSourceDepartureCounters { target: 0, death_only: true }];
        let mut draw_and_lose = trigger.clone();
        draw_and_lose.id = format!("{CREATURE_ID}:death-draw-loss");
        draw_and_lose.targets.clear();
        draw_and_lose.instructions = vec![
            Operation::DrawForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne },
            Operation::LoseLifeForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne },
        ];
        creature.abilities.push(trigger);
        creature.abilities.push(draw_and_lose);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = fixture_state(&catalog, "death-counter-transfer",
            [Zone::Battlefield, Zone::Battlefield, Zone::Library, Zone::Library].into_iter()
                .map(|zone| FixtureCard {
                    definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                    zone, tapped: false, commander: false,
                }).collect());
        let objects: Vec<_> = state.battlefield().map(|card| card.reference()).collect();
        let (source, recipient) = (objects[0], objects[1]);
        let mut entry = stack_entry(source, vec![Target::Object { object: recipient }]);
        place_counters(&mut state, &catalog, &entry, source, CounterKind::PlusOnePlusOne, 2).unwrap();
        place_counters(&mut state, &catalog, &entry, source, CounterKind::Stun, 1).unwrap();
        place_counters(&mut state, &catalog, &entry, source, CounterKind::Age, 3).unwrap();
        let proposal = events::ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: source, event: arrival.event,
        };
        let grave = state.card(source.id).unwrap().reference();
        let returned = state.move_object(grave, Zone::Battlefield, Some(CASTER)).unwrap();
        entry.object.source = Some(returned);
        assert!(place_source_death_counters(&mut state, &catalog, &entry, recipient, true).is_err());
        entry.object.source = Some(source);
        assert!(source_death_counter_amount(&state, &entry, CounterKind::Age).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: arrival.event, discovery: None,
        });
        assert_eq!(source_death_counter_amount(&state, &entry, CounterKind::Age).unwrap(), 3);
        let restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        assert_eq!(source_death_counter_amount(&state, &restored, CounterKind::Age).unwrap(), 3);
        let mut forged = restored;
        forged.object.controller = SeatId(1);
        assert!(source_death_counter_amount(&state, &forged, CounterKind::Age).is_err());
        place_source_death_counters(&mut state, &catalog, &entry, recipient, true).unwrap();
        assert_eq!(state.counter_count(recipient, CounterKind::PlusOnePlusOne.name()).unwrap(), 2);
        assert_eq!(state.counter_count(recipient, CounterKind::Stun.name()).unwrap(), 1);

        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program = ProgramRef {
            card: CREATURE_ID.into(), ability: Some(format!("{CREATURE_ID}:death-draw-loss")),
        };
        entry.object.targets.clear();
        entry.instruction = 0;
        state.scheduler.stack.push(entry.clone());
        let mut replay = state.clone();
        let run = |state: &mut State, mut frame: StackEntry| {
            assert!(matches!(resolve_next_instruction(state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(_) | EffectProgress::CompleteWithReceipt { .. }));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 2);
            assert_eq!(state.player(CASTER).unwrap().life, 40);
            frame.instruction = 1;
            *state.scheduler.stack.last_mut().unwrap() = frame.clone();
            assert!(matches!(resolve_next_instruction(state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.player(CASTER).unwrap().life, 38);
        };
        let restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        run(&mut state, entry);
        run(&mut replay, restored);
        assert_eq!(serde_json::to_vec(&state).unwrap(), serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn exile_death_arrivals_handles_single_cohort_and_rejects_non_death() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Exile Death Arrivals Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ExileDeathArrivals],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // 1. Single death arrival is exiled from graveyard.
        let mut single_state = fixture_state(
            &catalog,
            "exile-death-arrivals-single",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let s_spell = single_state
            .card(single_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let s_perm = single_state.battlefield().next().unwrap().reference();
        let s_source = single_state
            .move_object(s_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let s_prop =
            events::ZoneProposal::for_object(&single_state, s_perm, Zone::Graveyard, None).unwrap();
        let [s_arr] = commit_fixture_zone_moves(&mut single_state, &catalog, vec![s_prop])
            .try_into()
            .unwrap();
        let mut s_entry = stack_entry(s_source, Vec::new());
        s_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: s_arr.previous,
            event: s_arr.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut single_state, &catalog, &s_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(single_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(single_state.objects_in(opponent, Zone::Exile).len(), 1);

        // 2. Cohort of two deaths where one already left graveyard exiles only the survivor.
        let mut cohort_state = fixture_state(
            &catalog,
            "exile-death-arrivals-cohort",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let c_spell = cohort_state
            .card(cohort_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let c_perms: Vec<ObjectRef> = cohort_state
            .battlefield()
            .map(|card| card.reference())
            .collect();
        let c_source = cohort_state
            .move_object(c_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let c_props: Vec<events::ZoneProposal> = c_perms
            .iter()
            .map(|&perm| {
                events::ZoneProposal::for_object(&cohort_state, perm, Zone::Graveyard, None)
                    .unwrap()
            })
            .collect();
        let c_arrs = commit_fixture_zone_moves(&mut cohort_state, &catalog, c_props);
        let cohort_event = events::emit_caused(
            &mut cohort_state,
            c_arrs[0].event,
            events::EventKind::ZoneCohort {
                members: c_arrs
                    .iter()
                    .map(|arr| events::BoundMember {
                        event: arr.event,
                        subject: arr.previous,
                    })
                    .collect(),
            },
        )
        .unwrap();
        // Move the second card to hand before resolution so only the first remains in graveyard.
        cohort_state
            .move_object(c_arrs[1].object, Zone::Hand, Some(opponent))
            .unwrap();
        let mut c_entry = stack_entry(c_source, Vec::new());
        c_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: c_arrs[0].previous,
            event: cohort_event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut cohort_state, &catalog, &c_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(cohort_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(cohort_state.objects_in(opponent, Zone::Exile).len(), 1);
        assert_eq!(cohort_state.objects_in(opponent, Zone::Hand).len(), 1);

        // 3. Non-death event (hand -> graveyard) fails closed.
        let mut non_death = fixture_state(
            &catalog,
            "exile-death-arrivals-non-death",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let n_spell = non_death
            .card(non_death.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let n_card = non_death
            .card(non_death.objects_in(opponent, Zone::Hand)[0])
            .unwrap()
            .reference();
        let n_source = non_death
            .move_object(n_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let n_prop =
            events::ZoneProposal::for_object(&non_death, n_card, Zone::Graveyard, None).unwrap();
        let [n_arr] = commit_fixture_zone_moves(&mut non_death, &catalog, vec![n_prop])
            .try_into()
            .unwrap();
        let mut n_entry = stack_entry(n_source, Vec::new());
        n_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: n_arr.previous,
            event: n_arr.event,
        };
        assert_eq!(
            resolve_next_instruction(&mut non_death, &catalog, &n_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
    }

    #[test]
    fn fixed_counter_graveyard_return_enters_with_counter_and_rejects_reentered_source() {
        use crate::game::artifacts::instruction::LinkedEntryCounter;
        use crate::game::artifacts::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, fixture_ability};
        let operation = Operation::ReanimateSourceWithCounter { tapped: true,
            counter: LinkedEntryCounter { kind: CounterKind::Finality, count: 1 } };
        let mut definition = card_def(CREATURE_ID, "Returning creature",
            CardType::Creature, vec![], vec![]);
        let ability = format!("{CREATURE_ID}:return");
        definition.abilities.push(fixture_ability(
            ability.clone(), AbilityKind::Activated { activation: ActivationSpec {
                access: ActivationAccess::OwnGraveyard, timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 1, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                    loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
                },
                result: ActivationResult::Stack, spend_restriction: None, requirements: Default::default(),
            } },
            vec![], vec![operation.clone()],
        ));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = fixture_state(&catalog, "fixed-counter-return", vec![FixtureCard {
            definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let before = state.battlefield().next().unwrap().reference();
        let departure = ZoneProposal::for_object(&state, before, Zone::Graveyard, None).unwrap();
        let grave = commit_fixture_zone_moves(&mut state, &catalog, vec![departure]).remove(0);
        let mut entry = stack_entry(grave.object, vec![]);
        entry.action_announcement = Some(grave.event);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.program = ProgramRef { card: CREATURE_ID.into(), ability: Some(ability) };
        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(
            start_zone_change(&mut state, &catalog, &entry, &operation, None, &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let arrived = state.battlefield().next().unwrap();
        assert!(!state.object(grave.object).is_ok());
        assert!(arrived.tapped);
        assert_eq!(arrived.counters.get("finality"), Some(&1));
        let proposed = ZoneProposal::for_object(&state, arrived.reference(), Zone::Graveyard, None).unwrap();
        let exile = commit_fixture_zone_moves(&mut state, &catalog, vec![proposed]).remove(0);
        assert_eq!(exile.destination, Zone::Exile);
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).is_err());
        assert!(Operation::ReanimateSourceWithCounter { tapped: false, counter: LinkedEntryCounter {
            kind: CounterKind::Finality, count: 2,
        }}.validate().is_err());
    }

    #[test]
    fn counterless_return_uses_death_incarnation_owner_and_two_stun_counters() {
        let creature = card_def(CREATURE_ID, "Stun return", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        for had_counter in [false, true] {
            let mut state = fixture_state(&catalog, "counterless-return", vec![FixtureCard {
                definition: CREATURE_ID.into(), owner: SeatId(1), controller: CASTER,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let source = state.battlefield().next().unwrap().reference();
            if had_counter {
                state.object_mut(source).unwrap().counters.insert("charge".into(), 1);
            }
            let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, vec![proposal], events::ZoneOptions::default(),
            ).unwrap() else { panic!("unexpected death replacement") };
            let demand = events::DepartureDemand { counters: true, ..Default::default() };
            let death = events::commit_zone_change_with_demands(
                &mut state, &catalog, draft, std::collections::BTreeMap::from([(source, demand)]),
            ).unwrap().remove(0);
            let mut entry = stack_entry(source, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.trigger_context = events::TriggerContext::SubscribedZone { subject: source, event: death.event };
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: death.event, discovery: None,
            });
            let op = Operation::ReturnCounterlessDeathTapped;
            let proposals = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            if had_counter {
                assert!(proposals.is_empty());
                continue;
            }
            let options = ordinary_zone_options(&state, &catalog, &entry, &op, &proposals).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, proposals, options,
            ).unwrap() else { panic!("unexpected return replacement") };
            let returned = events::commit_zone_change_with_demands(
                &mut state, &catalog, draft, Default::default(),
            ).unwrap().remove(0);
            let card = state.object(returned.object).unwrap();
            assert_eq!(card.controller, SeatId(1));
            assert!(card.tapped);
            assert_eq!(card.counters.get("stun"), Some(&2));
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap().is_empty());
        }
    }

    #[test]
    fn require_blocking_this_combat_fails_closed_before_untap_and_records_requirement() {
        let opponent = SeatId(1);
        let mut attacker_def = card_def(
            SPELL_ID,
            "Provoke Attacker Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        attacker_def.keywords.push(Keyword::Haste);
        attacker_def.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:provoke"),
            kind: AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::SelfAttacked,
            },
            targets: vec![TargetRequirement::Creature],
            instructions: vec![Operation::RequireBlockingThisCombat {
                blocker: 0,
                untap_blocker: true,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let blocker_def = card_def(
            CREATURE_ID,
            "Tapped Blocker Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![attacker_def, blocker_def]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "provoke-fail-closed-cause",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let attacker_ref = state
            .battlefield()
            .find(|card| card.controller == CASTER)
            .unwrap()
            .reference();
        let blocker_ref = state
            .battlefield()
            .find(|card| card.controller == opponent)
            .unwrap()
            .reference();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            CASTER,
            &[combat::AttackAssignment {
                attacker: attacker_ref,
                defender: opponent,
                permanent: None,
            }],
        )
        .unwrap();

        // Missing cause fails closed BEFORE untapping blocker.
        let mut missing_entry =
            stack_entry(attacker_ref, vec![Target::Object { object: blocker_ref }]);
        missing_entry.object.kind = StackKind::TriggeredAbility;
        missing_entry.object.program = ProgramRef {
            card: SPELL_ID.into(),
            ability: Some(format!("{SPELL_ID}:provoke")),
        };
        assert_eq!(
            resolve_next_instruction(&mut state, &catalog, &missing_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
        assert!(state.object(blocker_ref).unwrap().tapped);
        assert!(state.combat.blocking_requirements().is_empty());

        // Zero EventId fails closed BEFORE untapping blocker.
        let mut zero_entry = missing_entry.clone();
        zero_entry.action_announcement = Some(events::EventId(0));
        assert_eq!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
        assert!(state.object(blocker_ref).unwrap().tapped);
        assert!(state.combat.blocking_requirements().is_empty());

        // Valid cause untaps blocker AND records the blocking requirement.
        let cause_event = events::emit(
            &mut state,
            events::EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan {
                active: CASTER,
                number: 1,
            }),
        )
        .unwrap();
        let mut valid_entry = missing_entry;
        valid_entry.action_announcement = Some(cause_event);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &valid_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!state.object(blocker_ref).unwrap().tapped);
        assert_eq!(
            state.combat.blocking_requirements(),
            &[combat::BlockingRequirement {
                cause: cause_event,
                member: 0,
                attacker: attacker_ref,
                blocker: Some(blocker_ref),
            }]
        );
    }

    fn discard_exile_play_setup(
        card_owner: SeatId,
        controller: SeatId,
        duration: crate::game::artifacts::library::ImpulseDuration,
        name: &str,
    ) -> (Catalog, State, ObjectRef, ObjectRef, events::EventId, StackEntry) {
        let mut source_def = card_def(
            SPELL_ID,
            "Discard Exile Play Fixture",
            CardType::Enchantment,
            Vec::new(),
            Vec::new(),
        );
        assert!(matches!(source_def.abilities.as_slice(), [spell] if matches!(spell.kind, AbilityKind::Spell)));
        source_def.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:on-discard"),
            kind: AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::CardDiscarded {
                    player: crate::game::artifacts::trigger::PlayerRelation::Any,
                    predicate: None,
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::ExileDiscardedCardForPlay { duration }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let card_def_item = card_def(
            CREATURE_ID,
            "Discarded Card Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![source_def, card_def_item]).unwrap();
        let mut state = fixture_state(
            &catalog,
            name,
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: controller,
                    controller,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: card_owner,
                    controller: card_owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = scheduler::Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let source_ref = state
            .battlefield()
            .find(|card| card.definition == SPELL_ID)
            .unwrap()
            .reference();
        let hand_ref = state
            .objects_in(card_owner, Zone::Hand)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .unwrap();
        let proposal =
            events::ZoneProposal::for_object(&state, hand_ref, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&mut state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected complete discard zone draft");
        };
        let arrivals = events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap();
        assert_eq!(arrivals.len(), 1);
        let gy_ref = arrivals[0].object;
        let discard_event = arrivals[0].event;
        let mut entry = stack_entry(source_ref, Vec::new());
        entry.object.controller = controller;
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program = ProgramRef {
            card: SPELL_ID.into(),
            ability: Some(format!("{SPELL_ID}:on-discard")),
        };
        entry.trigger_context = events::TriggerContext::Discard {
            event: discard_event,
        };
        (catalog, state, source_ref, gy_ref, discard_event, entry)
    }

    #[test]
    fn exile_discarded_card_for_play_grants_permission_for_owner_and_opponent() {
        // Same seat (owner == controller) with ThisTurn.
        let (catalog, mut state, _source, gy_ref, _ev, entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-self-this-turn",
        );
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let exiled = state
            .objects_in(CASTER, Zone::Exile)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .expect("discarded card should be exiled");
        assert_ne!(exiled, gy_ref);
        assert!(state.play_permission(CASTER, exiled).is_some());

        // Opponent discarded, controller gets UntilEndOfNextTurn permission.
        let opponent = SeatId(1);
        let (catalog, mut state, _source, _gy_ref, _ev, entry) = discard_exile_play_setup(
            opponent,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::UntilEndOfNextTurn,
            "exile-discarded-play-opponent-next-turn",
        );
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let exiled = state
            .objects_in(opponent, Zone::Exile)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .expect("opponent discarded card should be exiled");
        assert!(state.play_permission(CASTER, exiled).is_some());
        assert!(state.play_permission(opponent, exiled).is_none());
    }

    #[test]
    fn exile_discarded_card_for_play_fails_closed_when_redirected_or_stale() {
        // Stale incarnation: card already moved out of graveyard before trigger resolves.
        let (catalog, mut state, _source, gy_ref, _ev, entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-stale",
        );
        let proposal =
            events::ZoneProposal::for_object(&state, gy_ref, Zone::Exile, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&mut state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected complete exile draft");
        };
        let moved = events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap();
        let already_exiled = moved[0].object;
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.play_permission(CASTER, already_exiled).is_none());

        // Redirected discard (e.g., Hand -> Exile instead of Hand -> Graveyard).
        let (catalog, mut state, source_ref, _gy_ref, _ev, mut entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-redirected",
        );
        let redirected_event = events::emit(
            &mut state,
            events::EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(source_ref),
                destination: Zone::Exile,
                entry: None,
                details: None,
            },
        )
        .unwrap();
        entry.trigger_context = events::TriggerContext::Discard {
            event: redirected_event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.play_permission(CASTER, source_ref).is_none());
    }
}

