//! Minimal `EffectsZonesHost` implementation used solely by `np-rules-effects-zones` unit tests.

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
use np_rules_state_data::events::destruction_regeneration::DestructionProposal;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    MadnessRedirect, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, Trigger};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};

use crate::compat::{EffectProgress, MatchContext};
use crate::host::{
    AdmittedInstruction, AuraEntry, AuraEntryProgress, CounterDestination, DamageDraft,
    DamageProgress, DepartureDemand, DestructionProgress, DrawMode, DrawProgress, DrawResult,
    EffectsZonesHost, FaceUpExileProof, LifeBatch, LifeChangeResolution, PreparedAuraAttachment,
    PreparedCounters, ProtectionSource, ResolvedCounterLeg, TargetContext, ZoneDraft, ZoneProgress,
};

#[allow(dead_code)]
pub(crate) struct TestHost;

impl EffectsZonesHost for TestHost {
    fn pending_instruction_actor(&self, _pending: &PendingInstruction) -> SeatId {
        SeatId(0)
    }
    fn pending_instruction_owned_path(
        &self,
        _pending: &PendingInstruction,
    ) -> Option<InstructionPath> {
        None
    }
    fn resolution_ability<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        Ok(None)
    }
    fn current_instruction<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<AdmittedInstruction<'a>>, Error> {
        Ok(None)
    }
    fn next_operation<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<&'a Operation>, Error> {
        Ok(None)
    }
    fn path_operation_at<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        unreachable!("TestHost::path_operation_at")
    }
    fn path_enter_branch(
        &self,
        _operation: &Operation,
        _path: &InstructionPath,
        _branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error> {
        Ok(None)
    }
    fn path_after_child_commit(
        &self,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<Option<InstructionPath>, Error> {
        Ok(None)
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(None)
    }
    fn printed_mana_value(
        &self,
        _catalog: &Catalog,
        _definition_id: &str,
    ) -> Result<Option<u32>, Error> {
        Ok(None)
    }
    fn layers_mana_value_of(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        Ok(None)
    }
    fn layers_matches(
        &self,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn layers_matches_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn layers_select_battlefield(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn layers_add_until_end_of_turn(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _target: ObjectRef,
        _modifier: Modifier,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn layers_add_zone_object_keywords(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _object: ObjectRef,
        _keywords: Vec<Keyword>,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn target_is_legal(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _context: TargetContext,
        _requirement: &TargetRequirement,
        _target: &Target,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn bound_group<'a>(
        &self,
        _groups: &[DeclaredTargetGroup],
        _targets: &'a [Target],
        _wanted: TargetGroupId,
    ) -> Result<&'a [Target], Error> {
        Ok(&[])
    }
    fn sealed_counter_prohibition(&self, _entry: &StackEntry) -> bool {
        false
    }
    fn protected_from(
        &self,
        _grants: &[ProtectionQuality],
        _source: Option<ProtectionSource>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn combat_attack_choice_values(&self, _aims: &[AttackRecipient]) -> Vec<ChoiceValue> {
        Vec::new()
    }
    fn combat_attacking_entry_candidates(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _actor: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error> {
        Ok(Vec::new())
    }
    fn combat_beginning_combat_receipt(&self, _state: &State) -> Option<EventId> {
        None
    }
    fn prepare_aura_entry(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _spec: &AuraEnchant,
        _source: ObjectRef,
        _controller: SeatId,
        _entry: AuraEntry,
    ) -> Result<AuraEntryProgress, Error> {
        unreachable!("TestHost::prepare_aura_entry")
    }
    fn resume_aura_entry(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _spec: &AuraEnchant,
        _choice: &AuraEntryChoice,
        _selected: ObjectRef,
    ) -> Result<PreparedAuraAttachment, Error> {
        unreachable!("TestHost::resume_aura_entry")
    }
    fn aura_slot(&self, _choice: &AuraEntryChoice) -> ChoiceSlot {
        unreachable!("TestHost::aura_slot")
    }
    fn apnap_order(&self, _state: &State) -> Vec<SeatId> {
        Vec::new()
    }
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        &state.scheduler.stack
    }
    fn zone_choice_slot(&self, _choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        unreachable!("TestHost::zone_choice_slot")
    }
    fn decode_zone_choice(
        &self,
        _choice: &ZoneChoice,
        _reply: &Selection,
    ) -> Result<ZoneSelection, Error> {
        unreachable!("TestHost::decode_zone_choice")
    }
    fn damage_replacement_slot(&self, _choice: &ReplacementChoice) -> ChoiceSlot {
        unreachable!("TestHost::damage_replacement_slot")
    }
    fn decode_damage_replacement(
        &self,
        _choice: &ReplacementChoice,
        _selection: &Selection,
    ) -> Result<ReplacementSelection, Error> {
        unreachable!("TestHost::decode_damage_replacement")
    }
    fn original_trigger_cause(&self, _state: &State, _entry: &StackEntry) -> Result<EventId, Error> {
        unreachable!("TestHost::original_trigger_cause")
    }
    fn original_source_transform_cause(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Result<EventId, Error> {
        unreachable!("TestHost::original_source_transform_cause")
    }
    fn event_at<'a>(&self, state: &'a State, event: EventId) -> Option<&'a Event> {
        state.events.journal.iter().find(|e| e.id == event)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        let idx = state.events.journal.partition_point(|e| e.id <= cursor);
        &state.events.journal[idx..]
    }
    fn journal<'a>(&self, state: &'a State) -> &'a [Event] {
        &state.events.journal
    }
    fn has_event_time(&self, state: &State) -> bool {
        state.events.event_time.is_some()
    }
    fn event_turn_sequence(&self, _state: &State, _event: EventId) -> Option<u64> {
        None
    }
    fn is_controller_end_step(
        &self,
        _state: &State,
        _controller: SeatId,
        _occurrence: EventId,
    ) -> bool {
        false
    }
    fn departure<'a>(
        &self,
        _state: &'a State,
        _reference: ObjectRef,
    ) -> Option<&'a DepartureReceipt> {
        None
    }
    fn controller_had_battlefield_departure_this_turn(
        &self,
        _state: &State,
        _controller: SeatId,
    ) -> bool {
        false
    }
    fn mana_added_by_ability_this_turn(
        &self,
        _state: &State,
        _actor: SeatId,
        _source: ObjectRef,
        _ability: &str,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn shares_public_name(&self, first: &str, second: &str) -> bool {
        first == second
    }
    fn madness_discard_redirect(
        &self,
        _definition: &CardDefinition,
    ) -> Result<Option<MadnessRedirect>, EventError> {
        Ok(None)
    }
    fn waiting_triggers_for_source(&self, _state: &State, _object: ObjectRef) -> Vec<Trigger> {
        Vec::new()
    }
    fn can_pay_life_with_catalog(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn emit(&self, _state: &mut State, _kind: EventKind) -> Result<EventId, EventError> {
        unreachable!("TestHost::emit")
    }
    fn emit_caused(
        &self,
        _state: &mut State,
        _cause: EventId,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::emit_caused")
    }
    fn move_zone(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposal: ZoneProposal,
    ) -> Result<ZoneArrival, EventError> {
        unreachable!("TestHost::move_zone")
    }
    fn zone_draft_mark_source_sacrifice(
        &self,
        _draft: &mut ZoneDraft,
        _source: ObjectRef,
        _controller: SeatId,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn prepare_zone_change(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, EventError> {
        unreachable!("TestHost::prepare_zone_change")
    }
    fn prepare_zone_with_options(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
        _options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError> {
        unreachable!("TestHost::prepare_zone_with_options")
    }
    fn resume_zone_change(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _continuation: ZoneContinuation,
        _selection: ZoneSelection,
    ) -> Result<ZoneProgress, EventError> {
        unreachable!("TestHost::resume_zone_change")
    }
    fn validate_zone_continuation(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn commit_zone_change(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        unreachable!("TestHost::commit_zone_change")
    }
    fn commit_zone_change_with_demands(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraft,
        _demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        unreachable!("TestHost::commit_zone_change_with_demands")
    }
    fn prepare_damage_with_catalog(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError> {
        unreachable!("TestHost::prepare_damage_with_catalog")
    }
    fn resume_damage_with_catalog(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _suspended: DamageContinuation,
        _selection: ReplacementSelection,
    ) -> Result<DamageProgress, EventError> {
        unreachable!("TestHost::resume_damage_with_catalog")
    }
    fn validate_damage_continuation_with_catalog(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _suspended: &DamageContinuation,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn commit_damage_with_catalog_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: DamageDraft,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        unreachable!("TestHost::commit_damage_with_catalog_cause")
    }
    fn prepare_draw_one(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _cause: Option<EventId>,
    ) -> Result<DrawProgress, EventError> {
        unreachable!("TestHost::prepare_draw_one")
    }
    fn validate_draw_continuation(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _cause: Option<EventId>,
        _saved: &ZoneContinuation,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn commit_draw_one(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _mode: DrawMode,
        _draft: Option<ZoneDraft>,
    ) -> Result<DrawResult, EventError> {
        unreachable!("TestHost::commit_draw_one")
    }
    fn prepare_destruction_progress(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<DestructionProposal>,
        _companions: Vec<ZoneProposal>,
    ) -> Result<DestructionProgress, EventError> {
        unreachable!("TestHost::prepare_destruction_progress")
    }
    fn apply_life_batch(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _batch: LifeBatch,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn apply_life_gain(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _source: Option<DamageSource>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn lose_life_batch(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _losses: &[(SeatId, u32)],
        _source: Option<DamageSource>,
        _cause: Option<EventId>,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(Vec::new())
    }
    fn pay_life_with_event(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _source: Option<DamageSource>,
        _cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn resolve_life_loss(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _is_radiation: bool,
    ) -> Result<LifeChangeResolution, EventError> {
        Ok(LifeChangeResolution { gain: 0, loss: 0 })
    }
    fn prepare_resolved_counters(
        &self,
        _state: &State,
        _legs: Vec<ResolvedCounterLeg>,
    ) -> Result<PreparedCounters, EventError> {
        unreachable!("TestHost::prepare_resolved_counters")
    }
    fn commit_counters(
        &self,
        _state: &mut State,
        _prepared: PreparedCounters,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(Vec::new())
    }
    fn commit_counters_recording_types(
        &self,
        _state: &mut State,
        _catalog: Option<&Catalog>,
        _prepared: PreparedCounters,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(Vec::new())
    }
    fn commit_effect_sacrifices(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraft,
        _demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        unreachable!("TestHost::commit_effect_sacrifices")
    }
    fn commit_ordinary_tap(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _object: ObjectRef,
        _tapped: bool,
        _cause: CommittedTapCause,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn produce_chosen_effect_mana(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _bundle: ManaBundle,
        _amount: u32,
        _combination: bool,
        _colors: [bool; 5],
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::produce_chosen_effect_mana")
    }
    fn produce_fixed_effect_mana(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _recipient: SeatId,
        _bundle: ManaBundle,
        _retain_until: ManaRetention,
        _restriction: Option<ManaSpendRestriction>,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::produce_fixed_effect_mana")
    }
    fn shuffle_library_for_effect(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::shuffle_library_for_effect")
    }
    fn publish_airbend_arrival(
        &self,
        _state: &mut State,
        _arrival: &ZoneArrival,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_attacking_opponent_top(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_attacking_opponent_top")
    }
    fn publish_combat_impulse_exile(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: EventId,
        _mode: CombatImpulse,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_combat_impulse_exile")
    }
    fn publish_effect_discard(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn publish_end_step_opponent_top(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _owner: SeatId,
        _arrival: &ZoneArrival,
        _end_step: EventId,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_end_step_opponent_top")
    }
    fn publish_exploited(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _sacrificed: ObjectRef,
        _controller: SeatId,
        _zone_event: EventId,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn publish_face_up_exile_with_duration(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
        _price: PermittedPlayPrice,
        _duration: PlayPermissionDuration,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_face_up_exile_with_duration")
    }
    fn publish_opponent_top_for_turn(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_opponent_top_for_turn")
    }
    fn publish_opponent_top_prefix_until_next_own_turn(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<FaceUpExileProof, EventError> {
        unreachable!("TestHost::publish_opponent_top_prefix_until_next_own_turn")
    }
    fn bindings_bound_player_set(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _recipient: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn bindings_bound_target_group<'a>(
        &self,
        _entry: &'a StackEntry,
        _group: u16,
    ) -> Result<&'a [Target], Error> {
        Ok(&[])
    }
    fn bindings_current_bound_target(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _slot: usize,
    ) -> Result<Option<Target>, Error> {
        Ok(None)
    }
    fn bindings_declared_target_groups<'a>(
        &self,
        _entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        Ok(&[])
    }
    fn bindings_effective_target_groups<'a>(
        &self,
        _state: &'a State,
        _entry: &'a StackEntry,
    ) -> Result<&'a [DeclaredTargetGroup], Error> {
        Ok(&[])
    }
    fn bindings_legal_target_object(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _slot: usize,
    ) -> Result<Option<ObjectRef>, Error> {
        Ok(None)
    }
    fn bindings_live_battlefield_source(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Option<ObjectRef> {
        None
    }
    fn bindings_paid_announced_x(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn bindings_paid_spell_declaration<'catalog, 'frame>(
        &self,
        _catalog: &'catalog Catalog,
        _entry: &'frame StackEntry,
    ) -> Result<(&'catalog CostSpec, &'frame CostDeclaration), Error> {
        unreachable!("TestHost::bindings_paid_spell_declaration")
    }
    fn bindings_prior_zone_target_in<'a>(
        &self,
        _state: &'a State,
        _entry: &StackEntry,
        _slot: usize,
        _origin: Zone,
    ) -> Result<&'a DepartureReceipt, Error> {
        unreachable!("TestHost::bindings_prior_zone_target_in")
    }
    fn bindings_source_facts(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        Ok(None)
    }
    fn bindings_target_context(&self, entry: &StackEntry) -> TargetContext {
        TargetContext {
            actor: entry.object.controller,
            source: entry.object.source,
            source_stack: Some(entry.id),
        }
    }
    fn amounts_magnitude(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn batch_bound_player(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _recipient: &RecipientRef,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
    }
    fn batch_damage_source_or(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<DamageSource, Error> {
        unreachable!("TestHost::batch_damage_source_or")
    }
    fn batch_validate_damageable_target(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _target: DamageTarget,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn ordinary_zone_options(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _operation: &Operation,
        _proposals: &[ZoneProposal],
    ) -> Result<ZoneOptions, Error> {
        Ok(ZoneOptions::default())
    }
    fn start_zone_change(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _operation: &Operation,
        _target: Option<Target>,
        _path: &InstructionPath,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::start_zone_change")
    }
    fn finish_zone_change_with_attachment(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: Option<&InstructionPath>,
        _progress: ZoneProgress,
        _attachment: Option<&PreparedAuraAttachment>,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::finish_zone_change_with_attachment")
    }
    fn finish_sweep_destruction(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _progress: DestructionProgress,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::finish_sweep_destruction")
    }
    fn finish_damage(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _progress: DamageProgress,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::finish_damage")
    }
    fn commit_counter_legs(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _legs: Vec<ResolvedCounterLeg>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn create_token_for(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _token: &CardId,
        _count: u32,
        _recipient: Option<&RecipientRef>,
        _tapped: bool,
        _attacking: bool,
        _cleanup: Option<TokenCleanup>,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::create_token_for")
    }
    fn draws_start(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _seat: SeatId,
        _amount: u32,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::draws_start")
    }
    fn modifiers_modify_target(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _target: ObjectRef,
        _modifier: &Modifier,
        _condition: Option<&ObjectPredicate>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn gain_control_chosen_control_subject(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _target: ControlTarget,
    ) -> Result<Option<ObjectRef>, Error> {
        Ok(None)
    }
    fn gain_control_transfer_to_chosen_player(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _target: ControlTarget,
        _recipient: SeatId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn movement_proposals(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _operation: &Operation,
        _target: Option<Target>,
    ) -> Result<Vec<ZoneProposal>, Error> {
        Ok(Vec::new())
    }
    fn seal_tomb_reply(
        &self,
        _receipt: NativeDecisionReceipt,
        _state: &mut State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<(), Error> {
        Ok(())
    }
    fn seal_effect_objects(
        &self,
        receipt: NativeDecisionReceipt,
        _state: &mut State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error> {
        Ok(receipt)
    }
    fn validate_effect_objects(
        &self,
        _receipt: &NativeDecisionReceipt,
        _state: &State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<(), Error> {
        Ok(())
    }
    fn attached_permanent_resolve_attached_permanent(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _required_types: &[CardType],
        _required_color: Option<ManaColor>,
    ) -> Result<Option<ObjectRef>, Error> {
        Ok(None)
    }
    fn counter_followup_authorize_stack_counter_target(
        &self,
        _state: &State,
        _resolving: &StackEntry,
        _target: StackId,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn counter_followup_counter_context_target_with_destination(
        &self,
        _catalog: &Catalog,
        _state: &mut State,
        _resolving: &StackEntry,
        _target: StackId,
        _destination: CounterDestination,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn counter_followup_static_uncounterable(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _target_entry: &StackEntry,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn delayed_schedule_register_reanimation_departure(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _arrival: &ZoneArrival,
        _departure: &ReanimateDelayedDeparture,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn discover_mana_value(&self, _card: &CardDefinition) -> u32 {
        0
    }
    fn discover_shuffle_then_discover(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _object: ObjectRef,
        _owner: SeatId,
        _limit: u32,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::discover_shuffle_then_discover")
    }
    fn lone_blocker_slot(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<(SeatId, ChoiceSlot)>, Error> {
        Ok(None)
    }
    fn lone_blocker_commit(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _except: Option<ObjectRef>,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::lone_blocker_commit")
    }
    fn prevention_redirect_controlled_damage_to(
        &self,
        _state: &mut State,
        _entry: &StackEntry,
        _permanent: ObjectRef,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn admission_is_named_hand_cast_win(
        &self,
        _ability: &AbilityDefinition,
        _op: &Operation,
    ) -> bool {
        false
    }
    fn execute_v4_path(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::execute_v4_path")
    }
    fn bind_card_exile_links(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
        _arrivals: &[ZoneArrival],
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn shuffle_library(
        &self,
        _state: &mut State,
        _owner: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn random_below(
        &self,
        _state: &mut State,
        _stream: Option<&str>,
        _bound: u64,
    ) -> Result<u64, np_rules_state_data::state::StateError> {
        Ok(0)
    }
    fn recognized_incarnation(&self, _state: &State, _reference: ObjectRef) -> bool {
        true
    }
    fn has_terminal_source_move(&self, _tail: &[Operation]) -> bool {
        false
    }
    fn exile_proof_arrivals<'a>(&self, _proof: &'a FaceUpExileProof) -> &'a [ObjectRef] {
        &[]
    }
    fn bank_play_permissions(
        &self,
        _state: &mut State,
        _proof: &FaceUpExileProof,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn mark_exile_designation(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _object: ObjectRef,
        _designation: np_rules_state_data::state::ExileDesignationKind,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn clear_exile_designation(
        &self,
        _state: &mut State,
        _object: ObjectRef,
    ) -> Option<np_rules_state_data::state::ExileDesignation> {
        None
    }
    fn has_live_madness(&self, _state: &State, _actor: SeatId, _object: ObjectRef) -> bool {
        false
    }
    fn bind_exile_links(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
        _arrivals: &[ZoneArrival],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn linked_exile_return_targets(
        &self,
        _state: &State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<(ObjectRef, SeatId)> {
        Vec::new()
    }
    fn validate_distinct_opponent_battlefield_targets(
        &self,
        _state: &State,
        _actor: SeatId,
        _targets: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn mana_op_execute_for_recipient(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _color: ManaColor,
        _amount: &AmountExpr,
        _retain_until: ManaRetention,
        _spend_restriction: Option<ManaSpendRestriction>,
        _recipient: crate::host::ManaRecipient,
    ) -> Result<Option<EventId>, Error> {
        Ok(None)
    }
    fn departed_return_on_departure_sources(&self, _state: &State) -> Vec<ObjectRef> {
        Vec::new()
    }
    fn return_linked_exiled_links(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Result<Vec<(np_rules_state_data::state::ExileLink, SeatId)>, np_rules_state_data::state::StateError> {
        Ok(Vec::new())
    }
    fn prepared_counters_bind_entry_actors(
        &self,
        _prepared: &mut PreparedCounters,
        _state: &State,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn top_of_library(&self, _state: &State, _seat: SeatId) -> Option<ObjectRef> {
        None
    }
    fn scry_candidates(
        &self,
        _state: &State,
        _owner: SeatId,
        _count: usize,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError> {
        Ok(Vec::new())
    }
    fn linked_exile_return_targets_checked(
        &self,
        _state: &State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Result<Vec<(ObjectRef, SeatId)>, np_rules_state_data::state::StateError> {
        Ok(Vec::new())
    }
    fn drain_exile_links_for_source(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: np_rules_state_data::state::ExileLinkLifetime,
    ) -> Vec<np_rules_state_data::state::ExileLink> {
        Vec::new()
    }
    fn single_declared_target_group_len(&self, _entry: &StackEntry) -> Result<Option<usize>, Error> {
        Ok(None)
    }
}
