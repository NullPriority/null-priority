//! Thin runtime callback implementation wiring `np-rules-effects-runtime`
//! and `np_rules_host_effects_flow::EffectsFlowAdapter` back into `np-rules-native`.

#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::instruction::{CastPermissionGrant, MixedOwnerDestination, Operation};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{AbilityDefinition, TargetRequirement};
use np_rules_combat::host::CombatHost;
use np_rules_effects_dispatch::host::{BoundAbilityBody, OpaqueValue, TargetContext};
use np_rules_effects_library::host::{PaymentQuote as LPaymentQuote, ScryPartition as LScryPartition};
use np_rules_effects_rules::host::{
    ChildRequest as RChildRequest, ResolutionPaymentAnswer as RResolutionPaymentAnswer,
};
use np_rules_effects_runtime::callbacks::EffectsRuntimeCallbacks;
use np_rules_effects_runtime::types::{
    EffectProgress as REffectProgress, EffectDecision as REffectDecision,
    InstructionOutcome as RInstructionOutcome,
};
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_host_effects_flow::EffectsFlowAdapter;
use np_rules_layers::host::LayerHost;
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::dungeon::DungeonRoomRef;
use np_rules_state_data::events::damage::{ReplacementChoice, ReplacementSelection};
use np_rules_state_data::events::destruction_regeneration::{DestructionChoice, DestructionSelection};
use np_rules_state_data::events::triggers::Trigger;
use np_rules_state_data::events::zone::{ZoneChoice, ZoneSelection};
use np_rules_state_data::events::{Event, EventId};
use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildQuote};
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::types::TurnState;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, Selection, Target};

use crate::game::ext_prelude::*;
use crate::game::{actions, scheduler};
use super::host_core::RuntimeEffectsBoardCallbacks;

#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct RuntimeEffectsCallbacksImpl;

pub(crate) type RuntimeEffectsFlowCallbacks =
    np_rules_effects_runtime::EffectsRuntimeFlowCallbacks<RuntimeEffectsCallbacksImpl>;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsFlowCallbacks: RuntimeEffectsFlowCallbacks =
    np_rules_effects_runtime::EffectsRuntimeFlowCallbacks(RuntimeEffectsCallbacksImpl);

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsDispatchHost: EffectsFlowAdapter<RuntimeEffectsFlowCallbacks> =
    EffectsFlowAdapter(RuntimeEffectsFlowCallbacks);

fn to_rt_target_ctx(ctx: TargetContext) -> actions::TargetContext {
    actions::TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

fn to_rt_child_request(req: RChildRequest) -> scheduler::child_cast::ChildRequest {
    scheduler::child_cast::ChildRequest {
        source: req.source,
        origin: req.origin,
        limit: req.limit,
        authority: req.authority,
    }
}

impl EffectsRuntimeCallbacks for RuntimeEffectsCallbacksImpl {
    type StateHost = crate::game::state::runtime_host::RuntimeStateHost;
    type BoardCallbacks = RuntimeEffectsBoardCallbacks;

    fn state_host(&self) -> &Self::StateHost {
        &crate::game::state::runtime_host::RuntimeStateHost
    }
    fn layer_host(&self) -> &dyn LayerHost {
        &crate::game::layers::runtime_host::RuntimeLayerHost
    }
    fn combat_host(&self) -> &dyn CombatHost {
        &crate::game::combat::runtime_host::RuntimeCombatHost
    }
    fn events_core_host(&self) -> &dyn EventsCoreHost {
        &crate::game::events::host_core::RuntimeEventsCoreHost
    }
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost {
        &crate::game::events::host_occurrences::RuntimeEventOccurrencesHost
    }
    fn events_zones_host(&self) -> &dyn EventsZonesHost {
        &crate::game::events::host_zones::RuntimeEventsZonesHost
    }
    fn events_domains_host(&self) -> &dyn EventsDomainsHost {
        &crate::game::events::host_domains::RuntimeEventsDomainsHost
    }
    fn board_callbacks(&self) -> Self::BoardCallbacks {
        RuntimeEffectsBoardCallbacks
    }

    // --- actions::* ---
    fn actions_resolution_mana_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        actions::resolution_mana_slots(state, catalog, request)
    }
    fn actions_commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<RResolutionPaymentAnswer, Error> {
        Ok(match actions::commit_resolution_mana(state, catalog, request, selection)? {
            actions::ResolutionPaymentAnswer::Paid(pool) => RResolutionPaymentAnswer::Paid(pool),
            actions::ResolutionPaymentAnswer::Declined => RResolutionPaymentAnswer::Declined,
        })
    }
    fn actions_bound_ability_body<'a>(
        &self,
        ability: &'a AbilityDefinition,
        paid: Option<&PaidCostReceipt>,
    ) -> Result<BoundAbilityBody<'a>, Error> {
        np_rules_actions_targets::actions::modal_targets::bound_ability_body(ability, paid).map(|b| {
            BoundAbilityBody {
                targets: b.targets,
                target_groups: b.target_groups,
                instructions: b.instructions,
                mode: b.mode,
            }
        })
    }
    fn actions_bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        wanted: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        actions::bound_group(groups, targets, wanted)
    }
    fn actions_bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
        np_rules_actions_targets::actions::modal_targets::bound_mode_parts_for_entry(ability, entry)
            .map(|v| {
                v.into_iter()
                    .map(|b| BoundAbilityBody {
                        targets: b.targets,
                        target_groups: b.target_groups,
                        instructions: b.instructions,
                        mode: b.mode,
                    })
                    .collect()
            })
    }
    fn actions_count_legal_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<usize, Error> {
        actions::count_legal_targets(state, catalog, to_rt_target_ctx(context), requirement)
    }
    fn actions_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        np_rules_actions_targets::actions::targets::target_is_legal(
            &actions::hosts::RuntimeTargetsHost,
            state,
            catalog,
            to_rt_target_ctx(context),
            requirement,
            target,
        )
    }
    fn actions_validate_resolution_shared_types(
        &self,
        state: &State,
        catalog: &Catalog,
        authored: &[TargetGroup],
        declared: &[DeclaredTargetGroup],
        targets: &[Target],
    ) -> Result<bool, Error> {
        np_rules_actions_targets::actions::grouped_targets::validate_resolution_shared_types(
            &actions::hosts::RuntimeTargetsHost,
            state,
            catalog,
            authored,
            declared,
            targets,
        )
    }
    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool {
        actions::uses_native_prepayment_placement(state)
    }
    fn actions_disguise_reveal_current(
        &self,
        state: &mut State,
        departing: Option<&[SeatId]>,
    ) -> Result<(), Error> {
        actions::disguise::reveal_current(state, departing)
    }
    fn actions_disguise_is_program(&self, ability: Option<&str>) -> bool {
        ability == Some(actions::disguise::PROGRAM)
    }
    fn actions_disguise_spell_program(&self) -> &'static AbilityDefinition {
        actions::disguise::spell_program()
    }
    fn actions_ninjutsu_execute_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        actions::ninjutsu::execute_ninjutsu_entry(state, catalog, entry)
    }

    // --- scheduler::* ---
    fn scheduler_dungeon_announcement(
        &self,
        state: &State,
        stack: StackId,
        room: DungeonRoomRef,
    ) -> Option<(EventId, EventId, SeatId, bool)> {
        scheduler::dungeon_disclosure::announcement(state, stack, room)
            .map(|a| (a.id, a.entered, a.controller, a.copied))
    }
    fn scheduler_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger> {
        scheduler::pending_trigger_frames(state).collect()
    }
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        scheduler::stack(state)
    }
    fn scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState {
        scheduler::turn::turn(state)
    }
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId> {
        scheduler::turn::apnap_order(state)
    }
    fn scheduler_child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
    ) -> Result<Option<Offer>, Error> {
        scheduler::child_cast::declare(state, catalog, entry, to_rt_child_request(request))
    }
    fn scheduler_child_cast_quote_declared_opaque(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
        prefix: &Selection,
    ) -> Result<OpaqueValue, Error> {
        let q = scheduler::child_cast::quote_declared(
            state,
            catalog,
            entry,
            to_rt_child_request(request),
            prefix,
        )?;
        Ok(OpaqueValue(std::sync::Arc::new(q)))
    }
    fn scheduler_child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: RChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> {
        scheduler::child_cast::cast_declared(
            state,
            catalog,
            entry,
            to_rt_child_request(request),
            selection,
            grant,
        )
    }
    fn scheduler_discover_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<ChildQuote>, Error> {
        np_rules_scheduler_flows::child_cast::quote(
            &scheduler::flows_host::RuntimeSchedulerFlowsHost,
            state,
            catalog,
            entry,
            hit,
            origin,
            max_mana_value,
        )
    }
    fn scheduler_discover_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Vec<Offer>, Error> {
        let face = state.object(hit)?.face_state;
        let req = scheduler::child_cast::ChildRequest {
            source: hit,
            origin,
            limit: max_mana_value,
            authority: ChildAuthority::DiscoverDeclaration { face },
        };
        scheduler::child_cast::declare(state, catalog, entry, req)
            .map(|opt| opt.into_iter().collect())
    }
    fn scheduler_discover_quote_declared(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        prefix: &Selection,
    ) -> Result<LPaymentQuote, Error> {
        let face = state.object(hit)?.face_state;
        let req = scheduler::child_cast::ChildRequest {
            source: hit,
            origin,
            limit: max_mana_value,
            authority: ChildAuthority::DiscoverDeclaration { face },
        };
        let q = scheduler::child_cast::quote_declared(state, catalog, entry, req, prefix)?;
        Ok(np_rules_effects_library::host::PaymentQuote(std::sync::Arc::new(q)))
    }
    fn scheduler_discover_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> {
        let face = state.object(hit)?.face_state;
        let req = scheduler::child_cast::ChildRequest {
            source: hit,
            origin,
            limit: max_mana_value,
            authority: ChildAuthority::DiscoverDeclaration { face },
        };
        scheduler::child_cast::cast_declared(state, catalog, entry, req, selection, grant)
    }
    fn scheduler_discover_cast(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error> {
        np_rules_scheduler_flows::child_cast::cast(
            &scheduler::flows_host::RuntimeSchedulerFlowsHost,
            state,
            catalog,
            entry,
            hit,
            origin,
            max_mana_value,
            selection,
        )
    }
    fn scheduler_historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        placement: &Event,
        receipt: EventId,
        initial: &[Target],
        expected: &[Target],
    ) -> bool {
        scheduler::placement::historical_spell_targets_match(
            catalog, state, placement, receipt, initial, expected,
        )
    }
    fn scheduler_restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool {
        scheduler::placement::restored_target_matches(catalog, state, entry, expected)
    }
    fn scheduler_original_source_transform_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<EventId> {
        scheduler::original_source_transform_cause(state, entry).ok()
    }
    fn scheduler_paid_or_inherited_gift(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        scheduler::copied_choices::paid_or_inherited_gift(catalog, state, entry)
    }
    fn scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error> {
        scheduler::counter_stack(catalog, state, entry, target)
    }
    fn scheduler_counter_opponents_stack_abilities(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        scheduler::counter_opponents_stack_abilities(state, catalog, entry)
    }
    fn scheduler_copy_stack_item_during_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        parent: &StackEntry,
        original: StackId,
        targets: Option<Vec<Target>>,
    ) -> Result<Option<StackId>, Error> {
        scheduler::placement::copy_stack_item_during_resolution(
            catalog, state, parent, original, targets,
        )
    }
    fn scheduler_exile_stack_spells(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<bool, Error> {
        scheduler::stack_exile::exile_stack_spells(state, catalog, entry, operation)
    }
    fn scheduler_move_spell_by_effect(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
        destination: MixedOwnerDestination,
    ) -> Result<bool, Error> {
        scheduler::execution::move_spell_by_effect(catalog, state, resolving, target, destination)
    }
    fn scheduler_return_spell_to_hand(
        &self,
        catalog: &Catalog,
        state: &mut State,
        resolving: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error> {
        scheduler::execution::return_spell_to_hand(catalog, state, resolving, target)
    }
    fn scheduler_granted_stack_program(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<AbilityDefinition> {
        scheduler::placement::granted_stack_program(catalog, state, entry)
    }
    fn scheduler_schedule_extra_turn(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<bool, Error> {
        scheduler::turn::schedule_extra_turn(catalog, state, entry, path)
    }
    fn scheduler_schedule_turn_skip(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<bool, Error> {
        scheduler::turn::schedule_turn_skip(catalog, state, entry, path)
    }
    fn scheduler_miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal> {
        scheduler::miracle::request(state, catalog, seat, draw_event)
    }
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        scheduler::entry::zone_choice_slot(choice)
    }
    fn scheduler_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error> {
        scheduler::decode_zone_choice(choice, selection)
    }
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot {
        scheduler::choices::damage_replacement_slot(choice)
    }
    fn scheduler_decode_damage_replacement(
        &self,
        choice: &ReplacementChoice,
        selection: &Selection,
    ) -> Result<ReplacementSelection, Error> {
        scheduler::choices::decode_damage_replacement(choice, selection)
    }
    fn scheduler_damage_source_choice_slot(
        &self,
        candidates: &[ObjectRef],
    ) -> Result<ChoiceSlot, Error> {
        scheduler::choices::damage_source_choice_slot(candidates)
    }
    fn scheduler_decode_damage_source_choice(
        &self,
        candidates: &[ObjectRef],
        selection: &Selection,
    ) -> Result<ObjectRef, Error> {
        scheduler::choices::decode_damage_source_choice(candidates, selection)
    }
    fn scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot {
        scheduler::choices::destruction_replacement_slot(choice)
    }
    fn scheduler_decode_destruction_replacement(
        &self,
        choice: &DestructionChoice,
        selection: &Selection,
    ) -> Result<DestructionSelection, Error> {
        scheduler::choices::decode_destruction_replacement(choice, selection)
    }
    fn scheduler_optional_effect_slot(&self) -> ChoiceSlot {
        scheduler::choices::optional_effect_slot()
    }
    fn scheduler_decode_optional_effect(&self, selection: &Selection) -> Result<bool, Error> {
        Ok(matches!(
            scheduler::choices::decode_optional_effect(selection)?,
            super::OptionalAnswer::Apply
        ))
    }
    fn scheduler_madness_cast_slot(&self) -> ChoiceSlot {
        scheduler::choices::madness_cast_slot()
    }
    fn scheduler_decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error> {
        scheduler::replies::decode_binary_choice(selection, slot, yes_option, no_option)
    }
    fn scheduler_decode_selection_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        scheduler::replies::decode_selection_cards(selection, candidates, min, max)
    }
    fn scheduler_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_scheduler_core::scheduler::replies::decode_search_cards(
            selection, candidates, min, max,
        )
    }
    fn scheduler_decode_scry_partition(
        &self,
        selection: &Selection,
        offered: &[ObjectRef],
    ) -> Result<LScryPartition, Error> {
        let p = np_rules_scheduler_core::scheduler::replies::decode_scry_partition(
            selection, offered,
        )?;
        Ok(LScryPartition {
            top: p.top,
            bottom: p.bottom,
        })
    }
    fn scheduler_reply_madness_cast_slot_id(&self) -> &'static str {
        scheduler::replies::MADNESS_CAST
    }
    fn scheduler_reply_selection_cards_slot_id(&self) -> &'static str {
        scheduler::replies::SELECTION_CARDS
    }
    fn scheduler_receipt_seal_repeated_effect_choice(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        slot: ChoiceSlot,
        selection: &Selection,
    ) -> Result<(), Error> {
        use crate::game::scheduler::NativeDecisionReceiptExt as _;
        receipt.clone().seal_repeated_effect_choice(state, entry, path, slot, selection)
    }
    fn scheduler_receipt_validate_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<(), Error> {
        use crate::game::scheduler::NativeDecisionReceiptExt as _;
        receipt.validate_optional_effect(state, entry, path)
    }
    fn scheduler_receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error> {
        receipt
            .clone()
            .seal_effect_objects(state, entry, path, objects)
            .map(|_| ())
    }
    fn scheduler_receipt_seal_optional_effect(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<NativeDecisionReceipt, Error> {
        receipt.clone().seal_optional_effect(state, entry, path)
    }
    fn scheduler_end_cleanups_schedule(
        &self,
        state: &mut State,
        object: ObjectRef,
        controller: SeatId,
        due_turn: u64,
        kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind,
        live: &[SeatId],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        state
            .scheduler
            .end_cleanups
            .schedule(object, controller, due_turn, kind, None, |seat| live.contains(&seat))
            .map(|_| ())
            .map_err(np_rules_state_data::state::StateError::Deck)
    }
    fn events_bank_play_permissions(
        &self,
        state: &mut State,
        proof: &np_rules_effects_dispatch::host::FaceUpExileProof,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        let inner = proof
            .0
            .downcast_ref::<np_rules_events_departures::events::library_disclosure::FaceUpExileProof>()
            .ok_or(np_rules_state_data::state::StateError::InvalidMutation(
                "invalid FaceUpExileProof handle",
            ))?;
        let state_proof = np_rules_state::host::FaceUpExileProof::new(
            inner.event(),
            inner.actor(),
            inner.price(),
            inner.issued_own_turn(),
            inner.duration(),
            inner.issued_turn(),
            inner.arrivals().to_vec(),
        );
        state.bank_play_permissions(&state_proof).map(|_| ())
    }
    fn events_departure_effective<'a>(
        &self,
        receipt: &'a np_rules_state_data::events::departures::DepartureReceipt,
    ) -> Option<&'a np_rules_state_data::layers::CharacteristicFacts> {
        receipt.effective()
    }
    fn scheduler_miracle_slot(
        &self,
        reveal: &MiracleReveal,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<ChoiceSlot, Error> {
        reveal.slot(state, catalog, seat)
    }
    fn scheduler_miracle_respond(
        &self,
        reveal: &MiracleReveal,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<(), Error> {
        reveal.respond(state, catalog, actor, selection)
    }
    fn actions_paid_cost_departure_for_source(
        &self,
        paid: &PaidCostReceipt,
    ) -> Option<np_rules_effects_dispatch::host::PaidSourceDeparture> {
        paid.departure_for_source()
            .map(|d| np_rules_effects_dispatch::host::PaidSourceDeparture {
                object: d.object,
                departure_event: d.departure_event,
                slot: d.slot,
            })
    }
    fn layers_active_source_abilities<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<np_rules_effects_rules::host::ActiveAbilities<'a>>, Error> {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        Ok(crate::game::layers::active_source_abilities(&read, object)?.map(|active| {
            np_rules_effects_rules::host::ActiveAbilities {
                registry_owner: active.registry_owner,
                programs: active.programs.into_iter().collect(),
            }
        }))
    }
    fn events_commit_draw_one(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: np_rules_events_core::subscriptions::DrawMode,
        draft: Option<np_rules_events_zones::events::zone::ZoneDraft>,
    ) -> Result<np_rules_events_domains::draw_progress::DrawResult, np_rules_state_data::events::EventError> {
        let dom_mode = match mode {
            np_rules_events_core::subscriptions::DrawMode::Opening => {
                np_rules_events_domains::events::DrawMode::Opening
            }
            np_rules_events_core::subscriptions::DrawMode::DuringPlay => {
                np_rules_events_domains::events::DrawMode::DuringPlay
            }
        };
        let dom_draft = draft.map(|d| np_rules_events_domains::events::ZoneDraft {
            proposals: d.proposals().to_vec(),
            options: d.options().clone(),
            source_sacrifice: None,
        });
        np_rules_events_domains::draw_progress::commit_draw_one(
            state,
            catalog,
            &crate::game::events::host_domains::RuntimeEventsDomainsHost,
            seat,
            dom_mode,
            dom_draft,
        )
    }

    // --- events_departures callbacks ---
    fn events_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
    ) -> Option<&'a np_rules_state_data::events::departures::DepartureReceipt> {
        crate::game::events::departure(state, reference)
    }
    fn events_publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: np_rules_state_data::events::EventKind,
    ) -> Result<EventId, np_rules_state_data::events::EventError> {
        crate::game::events::publish_hand_disclosure(state, cause, kind)
    }
    fn events_publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, np_rules_state_data::events::EventError> {
        crate::game::events::publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }
    fn events_publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[np_rules_state_data::events::ZoneArrival],
        cause: Option<EventId>,
        price: np_rules_state_data::state::PermittedPlayPrice,
        duration: np_rules_state_data::state::PlayPermissionDuration,
    ) -> Result<np_rules_effects_dispatch::host::FaceUpExileProof, np_rules_state_data::events::EventError> {
        crate::game::events::publish_face_up_exile_with_duration(
            state, actor, arrivals, cause, price, duration,
        )
        .map(|p| np_rules_effects_dispatch::host::FaceUpExileProof(std::sync::Arc::new(p), arrivals.to_vec()))
    }
    fn events_validate_destruction_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: &np_rules_state_data::events::destruction_regeneration::DestructionContinuation,
    ) -> Result<(), np_rules_state_data::events::EventError> {
        crate::game::events::validate_destruction_continuation(state, catalog, continuation)
    }
    fn events_resume_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        continuation: np_rules_state_data::events::destruction_regeneration::DestructionContinuation,
        selection: DestructionSelection,
    ) -> Result<np_rules_effects_dispatch::host::DestructionProgress, np_rules_state_data::events::EventError> {
        let p = crate::game::events::resume_destruction(state, catalog, continuation, selection)?;
        Ok(match p {
            crate::game::events::DestructionProgress::Complete(d) => {
                np_rules_effects_dispatch::host::DestructionProgress::Complete(
                    np_rules_effects_dispatch::host::DestructionDraft(std::sync::Arc::new(d)),
                )
            }
            crate::game::events::DestructionProgress::Awaiting(c) => {
                np_rules_effects_dispatch::host::DestructionProgress::Awaiting(c)
            }
        })
    }

    // --- Runtime-only helpers ---
    fn runtime_execute_grant_cast_permission(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        grant: &CastPermissionGrant,
    ) -> Result<REffectProgress, Error> {
        let p = np_rules_host_effects_flow::host_rules::execute_grant_cast_permission(
            &RuntimeEffectsFlowCallbacks,
            state,
            catalog,
            entry,
            grant,
            super::bindings::declared_attack_defending_player,
            actions::graveyard_flashback::publish,
        )?;
        np_rules_effects_runtime::types::r_to_rt_effect_progress(p)
    }
}
