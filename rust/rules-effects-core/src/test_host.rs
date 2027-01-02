//! Minimal `EffectsCoreHost` implementation for `np-rules-effects-core` unit tests.

use std::collections::BTreeMap;

use np_card_program::artifacts::action_targets::DeclaredTargetGroup;
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::CostSlotId;
use np_rules_state_data::artifacts::cost::{PaidCostReceipt, PaidObjectCost};
use np_card_program::artifacts::instruction::{EventObjectRef, Operation};
use np_card_program::artifacts::instruction_path::{InstructionPath, ReturnToHandCheck};
use np_card_program::artifacts::quantity::{EffectiveStat, PlayerMaximumMetric, PublicCondition, QueryQuantity};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardType, CounterKind, ManaCost, ManaRetention,
    ManaSpendRestriction, ObjectPredicate, TargetRequirement, TriggerEvent,
};
use np_card_program::combat_spec::CreatureDamageMode;
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::delayed::{DelayClock, DelayedTrigger};
use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::destruction_regeneration::DeathExileMark;
use np_rules_state_data::events::{
    CommittedTapCause, DamageProposal, DamageSource, DamageTarget, DepartureCause,
    DestructionProposal, Event, EventError, EventId, EventKind, LibraryRevealReceipt, ModifierId,
    NewDamageModifier, PaidDepartureKind, TriggerContext, TriggerSpec, ZoneArrival, ZoneOptions,
    ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind;
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, CommanderDesignationId, ManaPool, ObjectRef, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::EffectProgress;
use crate::batch::canonical::PreparedCanonicalEffect;
use crate::host::{
    AuraEntry, AuraEntryProgress, BoundAbilityBody, CounterReceipt, CrimeRecord, DamageDraft,
    DamageProgress, DepartureDemand, DestructionDraft, DestructionOutcome, EffectsCoreHost,
    EventChanges, EventTimeInfo, ExtendedReduction, LifeBatch, MatchContext, Modifier,
    PaidCounterRemoval, PaymentQuote, PermanentStatusChange, PreparedAuraAttachment,
    PreparedCounters, ReadStage, ResolutionPaymentAnswer, ResolvedCounterLeg, RevealedCreature,
    ScheduledCleanup, TargetContext, ZoneDraft, ZoneProgress,
};

pub(crate) struct TestHost;

impl EffectsCoreHost for TestHost {
    fn target_is_legal(&self, _state: &State, _catalog: &Catalog, _context: TargetContext, _requirement: &TargetRequirement, _target: &Target) -> Result<bool, Error> { Ok(false) }
    fn bound_mode_parts_for_entry<'a>(&self, _ability: &'a AbilityDefinition, _entry: &StackEntry) -> Result<Vec<BoundAbilityBody<'a>>, Error> { Ok(Vec::new()) }
    fn bound_ability_body<'a>(&self, ability: &'a AbilityDefinition, _paid: Option<&PaidCostReceipt>) -> Result<BoundAbilityBody<'a>, Error> {
        Ok(BoundAbilityBody { targets: &ability.targets, target_groups: &ability.target_groups, instructions: &ability.instructions, mode: None })
    }
    fn spell_mana_spent(&self, _entry: &StackEntry) -> Option<(ObjectRef, ManaPool)> { None }
    fn resolution_mana_quote(&self, _state: &State, _catalog: &Catalog, _request: &ResolutionManaRequest, _selection: &Selection) -> Result<PaymentQuote, Error> { unreachable!("TestHost::resolution_mana_quote") }
    fn resolution_mana_slots(&self, _state: &State, _catalog: &Catalog, _request: &ResolutionManaRequest) -> Result<Vec<ChoiceSlot>, Error> { Ok(Vec::new()) }
    fn commit_resolution_mana(&self, _state: &mut State, _catalog: &Catalog, _request: &ResolutionManaRequest, _selection: &Selection) -> Result<ResolutionPaymentAnswer, Error> { unreachable!("TestHost::commit_resolution_mana") }
    fn resolution_ability<'a>(&self, _catalog: &'a Catalog, _entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error> { Ok(None) }
    fn commit_permanent_status_change(&self, _state: &mut State, _object: ObjectRef, _change: PermanentStatusChange) -> Result<(), StateError> { unreachable!("TestHost::commit_permanent_status_change") }
    fn validate_reanimate_target(&self, _state: &State, _catalog: &Catalog, _target: ObjectRef) -> Result<(), StateError> { Ok(()) }
    fn random_below(&self, _state: &mut State, _stream: Option<&str>, _upper: u64) -> Result<u64, StateError> { unreachable!("TestHost::random_below") }
    fn current_characteristics(&self, _state: &State, _catalog: &Catalog, _object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> { Ok(None) }
    fn select_battlefield(&self, _state: &State, _catalog: &Catalog, _predicate: &ObjectPredicate, _context: MatchContext) -> Result<Vec<ObjectRef>, Error> { Ok(Vec::new()) }
    fn matches_predicate(&self, _facts: &CharacteristicFacts, _predicate: &ObjectPredicate, _context: MatchContext) -> bool { false }
    fn matches_with_state(&self, _state: &State, _catalog: &Catalog, _card: &Card, _facts: &CharacteristicFacts, _predicate: &ObjectPredicate, _context: MatchContext) -> bool { false }
    fn add_until_end_of_turn(&self, _state: &mut State, _catalog: &Catalog, _object: ObjectRef, _modifier: Modifier) -> Result<(), Error> { Ok(()) }
    fn add_until_end_of_turn_set(&self, _state: &mut State, _catalog: &Catalog, _objects: &[ObjectRef], _modifier: Modifier) -> Result<(), Error> { Ok(()) }
    fn read_quantity(&self, _state: &State, _catalog: &Catalog, _quantity: &QueryQuantity, _context: MatchContext, _stage: ReadStage) -> Result<Option<i32>, Error> { Ok(None) }
    fn read_quantity_wide(&self, _state: &State, _catalog: &Catalog, _quantity: &QueryQuantity, _context: MatchContext, _stage: ReadStage) -> Result<Option<i64>, Error> { Ok(None) }
    fn read_source_stat(&self, _state: &State, _catalog: &Catalog, _source: ObjectRef, _stat: EffectiveStat) -> Result<Option<i32>, Error> { Ok(None) }
    fn read_target_stat(&self, _state: &State, _catalog: &Catalog, _target: ObjectRef, _stat: EffectiveStat) -> Result<Option<i32>, Error> { Ok(None) }
    fn reduce_extended(&self, _state: &State, _catalog: &Catalog, _predicate: &ObjectPredicate, _reduction: ExtendedReduction, _context: MatchContext, _stage: ReadStage, _members: Vec<ObjectRef>) -> Result<i64, Error> { Ok(0) }
    fn count_controlled_type(&self, _state: &State, _catalog: &Catalog, _seat: SeatId, _card_type: CardType) -> Result<i32, Error> { Ok(0) }
    fn mana_value_of(&self, _state: &State, _catalog: &Catalog, _object: ObjectRef) -> Result<Option<u32>, Error> { Ok(None) }
    fn printed_mana_value(&self, _def: &CardDefinition) -> u32 { 0 }
    fn public_effect_condition_holds(&self, _state: &State, _catalog: &Catalog, _condition: &PublicCondition, _context: MatchContext, _recipient: Option<ObjectRef>) -> Result<bool, Error> { Ok(false) }
    fn distinct_attackers_this_turn(&self, _state: &State, _controller: Option<SeatId>) -> Result<usize, Error> { Ok(0) }
    fn controller_largest_creature_type_group(&self, _state: &State, _catalog: &Catalog, _controller: SeatId) -> Result<Option<i32>, Error> { Ok(None) }
    fn unique_player_maximum(&self, _state: &State, _catalog: &Catalog, _metric: &PlayerMaximumMetric) -> Result<Option<SeatId>, Error> { Ok(None) }
    fn live_battlefield_creatures(&self, _state: &State, _catalog: &Catalog, _exclude: Option<ObjectRef>) -> Result<Vec<ObjectRef>, Error> { Ok(Vec::new()) }
    fn prepare_creature_damage(&self, _state: &State, _catalog: &Catalog, _striker: Option<ObjectRef>, _other: Option<ObjectRef>, _mode: CreatureDamageMode) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn prepare_cohort_damage(&self, _state: &State, _catalog: &Catalog, _strikers: &[ObjectRef], _recipients: &[ObjectRef], _mode: CreatureDamageMode, _skip_self: bool) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn prepare_simultaneous_self_damage(&self, _state: &State, _catalog: &Catalog) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn prepare_power_sweep(&self, _state: &State, _catalog: &Catalog, _source: ObjectRef, _spell_controller: SeatId) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn prepare_power_to_own_controller(&self, _state: &State, _catalog: &Catalog, _object: ObjectRef) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn prepare_creature_controller_hits(&self, _state: &State, _catalog: &Catalog, _amount: u32) -> Result<Vec<DamageProposal>, Error> { Ok(Vec::new()) }
    fn apnap_order(&self, _state: &State) -> Vec<SeatId> { Vec::new() }
    fn expected_source_cost(&self, _ability: &AbilityDefinition) -> Result<Option<(Zone, PaidDepartureKind)>, Error> { Ok(None) }
    fn copied_announced_x(&self, _catalog: &Catalog, _state: &State, _entry: &StackEntry) -> Option<u32> { None }
    fn latest_retarget_groups<'a>(&self, _state: &'a State, _stack_id: StackId) -> Option<&'a [DeclaredTargetGroup]> { None }
    fn seal_effect_objects(&self, grant: NativeDecisionReceipt, _state: &mut State, _entry: &StackEntry, _path: &InstructionPath, _selected: &[ObjectRef]) -> Result<NativeDecisionReceipt, Error> { Ok(grant) }
    fn validate_effect_objects(&self, _grant: &NativeDecisionReceipt, _state: &State, _entry: &StackEntry, _path: &InstructionPath, _selected: &[ObjectRef]) -> Result<(), Error> { Ok(()) }
    fn prepare_aura_entry(&self, _state: &State, _catalog: &Catalog, _spec: &AuraEnchant, _source: ObjectRef, _controller: SeatId, _entry: AuraEntry) -> Result<AuraEntryProgress, Error> { unreachable!("TestHost::prepare_aura_entry") }
    fn resume_aura_entry(&self, _state: &State, _catalog: &Catalog, _spec: &AuraEnchant, _choice: &AuraEntryChoice, _selected: ObjectRef) -> Result<PreparedAuraAttachment, Error> { unreachable!("TestHost::resume_aura_entry") }
    fn event_time_info(&self, _state: &State, _event: EventId) -> Option<EventTimeInfo> { None }
    fn has_event_time(&self, _state: &State) -> bool { false }
    fn emit(&self, _state: &mut State, _kind: EventKind) -> Result<EventId, EventError> { unreachable!("TestHost::emit") }
    fn emit_caused(&self, _state: &mut State, _cause: EventId, _kind: EventKind) -> Result<EventId, EventError> { unreachable!("TestHost::emit_caused") }
    fn departure<'a>(&self, _state: &'a State, _subject: ObjectRef) -> Option<&'a DepartureReceipt> { None }
    fn intervening_condition_holds(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry) -> Result<bool, EventError> { Ok(false) }
    fn damage_source_for_object(&self, _state: &State, _catalog: &Catalog, _object: ObjectRef) -> Result<Option<DamageSource>, EventError> { Ok(None) }
    fn damage_source_for_resolution(&self, _state: &State, _catalog: &Catalog, _reference: ObjectRef, _sealed: Option<DamageSource>) -> Result<Option<DamageSource>, EventError> { Ok(None) }
    fn damage_source_from_facts_for_catalog(&self, _facts: &CharacteristicFacts, _commander: Option<CommanderDesignationId>, _catalog: &Catalog) -> DamageSource { unreachable!("TestHost::damage_source_from_facts_for_catalog") }
    fn prepare_damage_with_catalog(&self, _state: &State, _catalog: &Catalog, _proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError> { Ok(DamageProgress::Complete(DamageDraft::default())) }
    fn commit_damage_with_catalog_cause(&self, _state: &mut State, _catalog: &Catalog, _draft: DamageDraft, _cause: Option<EventId>) -> Result<(), EventError> { Ok(()) }
    fn register_damage_modifier(&self, _state: &mut State, _spec: NewDamageModifier) -> Result<ModifierId, EventError> { unreachable!("TestHost::register_damage_modifier") }
    fn register_chosen_source_redirection(&self, _state: &mut State, _chosen_source: ObjectRef, _subject: Option<DamageTarget>, _destination: DamageTarget, _version: Option<u32>, _expires_after_turn: Option<u64>, _label: String) -> Result<ModifierId, EventError> { unreachable!("TestHost::register_chosen_source_redirection") }
    fn register_chosen_source_shield(&self, _state: &mut State, _chosen_source: ObjectRef, _subject: Option<DamageTarget>, _limit: Option<u32>, _expires_after_turn: Option<u64>, _label: String) -> Result<ModifierId, EventError> { unreachable!("TestHost::register_chosen_source_shield") }
    fn prepare_resolved_counters_with_actor(&self, _state: &State, _legs: Vec<ResolvedCounterLeg>, _actor: Option<SeatId>) -> Result<PreparedCounters, EventError> { Ok(PreparedCounters::new(())) }
    fn commit_counters(&self, _state: &mut State, _prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> { Ok(Vec::new()) }
    fn commit_counters_with_catalog(&self, _state: &mut State, _catalog: &Catalog, _prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> { Ok(Vec::new()) }
    fn commit_counters_recording_types(&self, _state: &mut State, _catalog: Option<&Catalog>, _prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> { Ok(Vec::new()) }
    fn prepare_counter_payment(&self, _state: &State, _paid: &PaidCounterRemoval) -> Result<PreparedCounters, EventError> { Ok(PreparedCounters::new(())) }
    fn validate_paid_counter_removal(&self, _state: &State, _removal: EventId, _paid: &PaidCounterRemoval) -> Result<(), EventError> { Ok(()) }
    fn prepare_zone_change(&self, _state: &State, _catalog: &Catalog, _proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, EventError> { Ok(ZoneProgress::Complete(ZoneDraft::default())) }
    fn prepare_zone_with_options(&self, _state: &State, _catalog: &Catalog, _proposals: Vec<ZoneProposal>, _options: ZoneOptions) -> Result<ZoneProgress, EventError> { Ok(ZoneProgress::Complete(ZoneDraft::default())) }
    fn commit_zone_change(&self, _state: &mut State, _catalog: &Catalog, _draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError> { Ok(Vec::new()) }
    fn commit_zone_change_with_demands(&self, _state: &mut State, _catalog: &Catalog, _draft: ZoneDraft, _demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> { Ok(Vec::new()) }
    fn commit_zone_change_attached(&self, _state: &mut State, _catalog: &Catalog, _draft: ZoneDraft, _enchant: &AuraEnchant, _prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError> { unreachable!("TestHost::commit_zone_change_attached") }
    fn move_zones_for_cost(&self, _state: &mut State, _catalog: &Catalog, _costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError> { Ok(Vec::new()) }
    fn prepare_destructions(&self, _state: &State, _catalog: &Catalog, _proposals: Vec<DestructionProposal>, _companions: Vec<ZoneProposal>) -> Result<DestructionDraft, EventError> { Ok(DestructionDraft::new(())) }
    fn commit_destructions(&self, _state: &mut State, _catalog: &Catalog, _draft: DestructionDraft) -> Result<DestructionOutcome, EventError> { Ok(DestructionOutcome::default()) }
    fn commit_destructions_with_demands(&self, _state: &mut State, _catalog: &Catalog, _draft: DestructionDraft, _demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<DestructionOutcome, EventError> { Ok(DestructionOutcome::default()) }
    fn mark_death_exile(&self, _marks: &mut Vec<DeathExileMark>, _subject: ObjectRef, _scope: np_card_program::artifacts::instruction::DeathExileScope, _expires_in_turn: u64) -> bool { false }
    fn commit_ordinary_taps(&self, _state: &mut State, _catalog: &Catalog, _objects: &[ObjectRef], _tapped: bool, _cause: CommittedTapCause) -> Result<Vec<EventId>, EventError> { Ok(Vec::new()) }
    fn commit_public_tap_state_snapshot(&self, _state: &mut State, _catalog: &Catalog, _objects: &[ObjectRef], _tapped: bool) -> Result<Vec<EventId>, EventError> { Ok(Vec::new()) }
    fn can_pay_life_with_catalog(&self, _state: &State, _catalog: &Catalog, _seat: SeatId, _amount: u32) -> Result<bool, EventError> { Ok(false) }
    fn pay_life_with_event(&self, _state: &mut State, _catalog: &Catalog, _seat: SeatId, _amount: u32, _source: Option<DamageSource>, _cause: Option<EventId>) -> Result<Option<EventId>, EventError> { Ok(None) }
    fn lose_life(&self, _state: &mut State, _catalog: &Catalog, _seat: SeatId, _amount: u32, _source: Option<DamageSource>, _cause: Option<EventId>) -> Result<Option<EventId>, EventError> { Ok(None) }
    fn lose_life_batch(&self, _state: &mut State, _catalog: &Catalog, _losses: &[(SeatId, u32)], _source: Option<DamageSource>, _cause: Option<EventId>) -> Result<Vec<EventId>, EventError> { Ok(Vec::new()) }
    fn apply_life_batch(&self, _state: &mut State, _catalog: &Catalog, _batch: LifeBatch) -> Result<(), EventError> { Ok(()) }
    fn produce_fixed_effect_mana(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _seat: SeatId, _bundle: [u32; 6], _retain_until: ManaRetention, _spend_restriction: Option<ManaSpendRestriction>) -> Result<EventId, EventError> { unreachable!("TestHost::produce_fixed_effect_mana") }
    fn publish_resolution_mana_paid_with_catalog(&self, _state: &mut State, _catalog: &Catalog, _resolving: StackId, _payer: SeatId, _spent: ManaPool, _cause: Option<EventId>, _target_spell: Option<StackId>) -> Result<EventId, EventError> { unreachable!("TestHost::publish_resolution_mana_paid_with_catalog") }
    fn publish_effect_discard(&self, _state: &mut State, _catalog: &Catalog, _actor: SeatId, _owner: SeatId, _arrivals: &[ZoneArrival], _cause: Option<EventId>) -> Result<EventId, EventError> { unreachable!("TestHost::publish_effect_discard") }
    fn optional_trigger_result_available(&self, _state: &State, _source: ObjectRef, _ability: &str) -> bool { false }
    fn claim_optional_trigger_result(&self, _state: &mut State, _source: ObjectRef, _ability: &str) -> Result<bool, EventError> { Ok(false) }
    fn reveal_public_library_top(&self, _state: &mut State, _owner: SeatId, _shuffle: EventId) -> Result<Option<LibraryRevealReceipt>, EventError> { Ok(None) }
    fn reveal_public_library_top_caused(&self, _state: &mut State, _owner: SeatId, _cause: Option<EventId>) -> Result<Option<LibraryRevealReceipt>, EventError> { Ok(None) }
    fn validate_held_public_library_reveal(&self, _state: &State, _receipt: &LibraryRevealReceipt) -> Result<(), EventError> { Ok(()) }
    fn validate_held_public_library_reveal_caused(&self, _state: &State, _receipt: &LibraryRevealReceipt, _cause: Option<EventId>) -> Result<(), EventError> { Ok(()) }
    fn shuffle_library_for_effect(&self, _state: &mut State, _owner: SeatId, _cause: Option<EventId>) -> Result<EventId, EventError> { unreachable!("TestHost::shuffle_library_for_effect") }
    fn validate_owner_library_shuffle(&self, _state: &State, _owner: SeatId, _departure: EventId, _shuffle: EventId) -> Result<(), EventError> { Ok(()) }
    fn revealed_payment_verify(&self, _state: &State, _paid: &PaidCostReceipt, _choice: PaidObjectCost, _require_colorless: bool) -> Result<RevealedCreature, Error> { unreachable!("TestHost::revealed_payment_verify") }
    fn attack_recipient_for_trigger(&self, _state: &State, _context: &TriggerContext) -> Result<Option<AttackRecipient>, EventError> { Ok(None) }
    fn defending_player_for_block_pair_trigger(&self, _state: &State, _context: &TriggerContext) -> Result<Option<SeatId>, EventError> { Ok(None) }
    fn bound_enlist_donor(&self, _state: &State, _catalog: &Catalog, _cause: EventId, _source: ObjectRef, _controller: SeatId, _card: &CardId, _ability: &str, _require_live: bool) -> Option<ObjectRef> { None }
    fn bound_zone_cohort_count(&self, _state: &State, _entry: &StackEntry) -> Result<u32, EventError> { Ok(0) }
    fn controlled_trample_damage_total(&self, _state: &State, _event: EventId, _controller: SeatId, _recipient: SeatId) -> Result<u32, EventError> { Ok(0) }
    fn controller_tokens_created_this_turn(&self, _state: &State, _creator: SeatId) -> Result<i64, EventError> { Ok(0) }
    fn is_trample_damage_cohort(&self, _event: &TriggerEvent) -> bool { false }
    fn damage_dealer_attachment_observed(&self, _state: &State, _event: EventId, _creature: ObjectRef, _provider: ObjectRef) -> bool { false }
    fn crime_events_in_turn(&self, _state: &State, _turn_sequence: u64, _actor: Option<SeatId>) -> Vec<CrimeRecord> { Vec::new() }
    fn has_committed_crime_in_turn(&self, _state: &State, _turn_sequence: u64, _actor: SeatId) -> bool { false }
    fn damage_received_in_turn_rows(&self, _rows: &[&Event], _controller: SeatId) -> Result<i64, EventError> { Ok(0) }
    fn event_changes_seats(&self, _state: &State, _id: EventId) -> Option<EventChanges> { None }
    fn hand_change_owner(&self, _state: &State, _id: EventId) -> Option<SeatId> { None }
    fn paid_departure<'a>(&self, _state: &'a State, _reference: ObjectRef, _event: EventId, _payer: SeatId, _ability: &str, _slot: CostSlotId, _kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError> { Err(EventError::Invalid("TestHost::paid_departure")) }
    fn paid_selected_departure<'a>(&self, _state: &'a State, _reference: ObjectRef, _event: EventId, _payer: SeatId, _ability: &str, _slot: CostSlotId, _occurrence: u16, _kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError> { Err(EventError::Invalid("TestHost::paid_selected_departure")) }
    fn discard_receipt(&self, _state: &State, _event: EventId) -> Option<(SeatId, Vec<ObjectRef>)> { None }
    fn occurrence_direct_attack_seats(&self, _state: &State, _context: &TriggerContext) -> Result<(EventId, SeatId, SeatId), EventError> { Err(EventError::Invalid("TestHost::occurrence_direct_attack_seats")) }
    fn occurrence_entry_was_kicked(&self, _state: &State, _source: ObjectRef, _event: EventId) -> Result<bool, EventError> { Ok(false) }
    fn occurrence_grouped_attack_drawer(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry) -> Result<Option<SeatId>, EventError> { Ok(None) }
    fn occurrence_opponent_attacking_attached_player(&self, _state: &State, _entry: &StackEntry) -> Result<Option<SeatId>, EventError> { Ok(None) }
    fn occurrence_paid_reflexive_creature_facts(&self, _state: &State, _cause: EventId, _payer: SeatId, _source: ObjectRef, _ability: &str) -> Option<CharacteristicFacts> { None }
    fn occurrence_saddled_at_source_attack(&self, _state: &State, _context: &TriggerContext, _source: ObjectRef) -> Result<bool, EventError> { Ok(false) }
    fn occurrence_entry_attached_player_attack_reward(&self, _catalog: &Catalog, _entry: &StackEntry) -> Option<AttachedPlayerAttackReward> { None }
    fn execute_v4_path(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _path: InstructionPath) -> Result<EffectProgress, Error> { unreachable!("TestHost::execute_v4_path") }
    fn enqueue_reflexive_after(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _operation: &Operation, _committed_cause: Option<EventId>) -> Result<bool, Error> { Ok(false) }
    fn attached_creature_for_move(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry) -> Result<Option<ObjectRef>, Error> { Ok(None) }
    fn attachment_controller(&self, _state: &State, _catalog: &Catalog, _source: ObjectRef, _required_type: CardType) -> Result<Option<SeatId>, Error> { Ok(None) }
    fn source_aura_attachment(&self, _state: &State, _catalog: &Catalog, _source: ObjectRef) -> Result<Option<ObjectRef>, Error> { Ok(None) }
    fn resolve_live_event_object(&self, _state: &State, _entry: &StackEntry, _reference: EventObjectRef, _purpose: &str) -> Result<Option<ObjectRef>, Error> { Ok(None) }
    fn draws_start(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _seat: SeatId, _amount: u32) -> Result<EffectProgress, Error> { unreachable!("TestHost::draws_start") }
    fn draws_start_many(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _plan: Vec<(SeatId, u32)>) -> Result<EffectProgress, Error> { unreachable!("TestHost::draws_start_many") }
    fn draws_apnap_plan(&self, _state: &State, _seats: &[SeatId], _amount: u32) -> Result<Vec<(SeatId, u32)>, Error> { Ok(Vec::new()) }
    fn library_offer_keep_or_bottom(&self, _state: &mut State, _entry: &StackEntry, _path: InstructionPath, _object: ObjectRef) -> Result<EffectProgress, Error> { unreachable!("TestHost::library_offer_keep_or_bottom") }
    fn death_combat_prepare(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry, _otherwise_damage: u32) -> Result<PreparedCanonicalEffect, Error> { unreachable!("TestHost::death_combat_prepare") }
    fn delayed_register(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _clock: DelayClock, _operation: &Operation) -> Result<DelayedTrigger, Error> { unreachable!("TestHost::delayed_register") }
    fn delayed_schedule_cleanup_for_kind(&self, _state: &mut State, _catalog: &Catalog, _controller: SeatId, _objects: &[ObjectRef], _kind: DelayedCleanupKind, _cause: EventId, _spec: Option<TriggerSpec>) -> Result<ScheduledCleanup, EventError> { unreachable!("TestHost::delayed_schedule_cleanup_for_kind") }
    fn discard_hands_optional_finish_damage(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _path: &InstructionPath, _progress: DamageProgress) -> Result<EffectProgress, Error> { unreachable!("TestHost::discard_hands_optional_finish_damage") }
    fn create_predefined_ability_tokens_with_flags(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _definition: &CardId, _recipient: Option<&RecipientRef>, _count: u32, _tapped: bool, _attacking: bool, _sacrifice_at_end: Option<DelayedCleanupKind>) -> Result<bool, Error> { Ok(false) }
    fn choose_option_result_due(&self, _state: &State, _entry: &StackEntry, _path: &InstructionPath, _opponents_only: bool) -> Result<bool, Error> { Ok(false) }
    fn conditional_counter_result_due(&self, _state: &State, _entry: &StackEntry, _price: u32, _paid_only: bool) -> bool { false }
    fn counter_followup_optional_draw_matches(&self, _state: &State, _entry: &StackEntry) -> bool { false }
    fn named_hand_cast_after_another(&self, _state: &State, _entry: &StackEntry, _name: &str) -> Result<bool, Error> { Ok(false) }
    fn zone_results_departure_demands(&self, _catalog: &Catalog, _entry: &StackEntry, _path: Option<&InstructionPath>) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error> { Ok(BTreeMap::new()) }
    fn zone_results_destroy_target_facts(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry) -> Result<Option<CharacteristicFacts>, Error> { Ok(None) }
    fn zone_results_prior_zone_has_card_type(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry, _slot: usize, _origin: Zone, _card_type: CardType) -> Result<bool, Error> { Ok(false) }
    fn zone_results_prior_zone_is_permanent_card(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry, _slot: usize, _origin: Zone) -> Result<bool, Error> { Ok(false) }
    fn zone_results_return_to_hand_result(&self, _state: &State, _catalog: &Catalog, _entry: &StackEntry, _slot: u8, _check: &ReturnToHandCheck) -> Result<bool, Error> { Ok(false) }
    fn zone_results_is_permanent_card_type(&self, card_type: CardType) -> bool { matches!(card_type, CardType::Artifact | CardType::Creature | CardType::Enchantment | CardType::Land | CardType::Planeswalker | CardType::Battle) }
    fn finish_damage(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _progress: DamageProgress) -> Result<EffectProgress, Error> { unreachable!("TestHost::finish_damage") }
    fn finish_zone_change(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _path: Option<&InstructionPath>, _progress: ZoneProgress) -> Result<EffectProgress, Error> { unreachable!("TestHost::finish_zone_change") }
    fn publish_draws_to(&self, _state: &mut State, _catalog: &Catalog, _entry: &StackEntry, _seat: SeatId, _amount: u32) -> Result<(), Error> { Ok(()) }
}
