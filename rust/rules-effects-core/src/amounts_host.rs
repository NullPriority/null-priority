//! Adapter implementing `np_rules_effects_amounts::host::EffectsAmountsHost`
//! over `&dyn EffectsCoreHost` and `np-rules-effects-core` helpers.

use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::quantity::{EffectiveStat, QueryQuantity};
use np_card_program::artifacts::recipient::RecipientRef;
use np_card_program::artifacts::{
    AbilityDefinition, CardId, CardType, ObjectPredicate, TargetRequirement, TriggerEvent,
};
use np_rules_effects_amounts::host::{
    CounterReceipt, CrimeRecord, DepartureDemand, EffectsAmountsHost, EventChanges, EventTimeInfo,
    ExtendedReduction, MatchContext, PaidCounterRemoval, PreparedCounters, ReadStage,
    ResolvedCounterLeg, RevealedCreature, TargetContext,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::cost::{
    CostDeclaration, CostSpec, PaidCostReceipt, PaidObjectCost,
};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::{
    CommittedTapCause, DamageSource, DepartureCause, Event, EventError, EventId, EventKind,
    PaidDepartureKind, ZoneArrival, ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, StackId, State, StateError, Zone};
use np_rules_state_data::wire::{Error, Target};

use crate::host::EffectsCoreHost;
use crate::{EffectProgress, bindings, optional, path, single_declared_target_group_len};

pub(crate) struct CoreAmountsHost<'a>(pub(crate) &'a dyn EffectsCoreHost);

impl EffectsAmountsHost for CoreAmountsHost<'_> {
    fn target_is_legal(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error> {
        self.0.target_is_legal(state, catalog, context, requirement, target)
    }
    fn resolution_ability<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a AbilityDefinition>, Error> {
        self.0.resolution_ability(catalog, entry)
    }
    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, StateError> {
        self.0.random_below(state, stream, upper)
    }
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.0.current_characteristics(state, catalog, object)
    }
    fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool {
        self.0.matches_predicate(facts, predicate, context)
    }
    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool {
        self.0.matches_with_state(state, catalog, card, facts, predicate, context)
    }
    fn read_quantity(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error> {
        self.0.read_quantity(state, catalog, quantity, context, stage)
    }
    fn read_source_stat(&self, state: &State, catalog: &Catalog, source: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error> {
        self.0.read_source_stat(state, catalog, source, stat)
    }
    fn read_target_stat(&self, state: &State, catalog: &Catalog, target: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error> {
        self.0.read_target_stat(state, catalog, target, stat)
    }
    fn reduce_extended(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, reduction: ExtendedReduction, context: MatchContext, stage: ReadStage, members: Vec<ObjectRef>) -> Result<i64, Error> {
        self.0.reduce_extended(state, catalog, predicate, reduction, context, stage, members)
    }
    fn count_controlled_type(&self, state: &State, catalog: &Catalog, seat: SeatId, card_type: CardType) -> Result<i32, Error> {
        self.0.count_controlled_type(state, catalog, seat, card_type)
    }
    fn mana_value_of(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<u32>, Error> {
        self.0.mana_value_of(state, catalog, object)
    }
    fn controller_largest_creature_type_group(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i32>, Error> {
        self.0.controller_largest_creature_type_group(state, catalog, controller)
    }
    fn event_time_info(&self, state: &State, event: EventId) -> Option<EventTimeInfo> {
        self.0.event_time_info(state, event)
    }
    fn has_event_time(&self, state: &State) -> bool {
        self.0.has_event_time(state)
    }
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        self.0.emit(state, kind)
    }
    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError> {
        self.0.emit_caused(state, cause, kind)
    }
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        self.0.departure(state, subject)
    }
    fn damage_source_for_object(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<DamageSource>, EventError> {
        self.0.damage_source_for_object(state, catalog, object)
    }
    fn prepare_resolved_counters_with_actor(&self, state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<PreparedCounters, EventError> {
        self.0.prepare_resolved_counters_with_actor(state, legs, actor)
    }
    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError> {
        self.0.commit_counters_with_catalog(state, catalog, prepared)
    }
    fn prepare_counter_payment(&self, state: &State, paid: &PaidCounterRemoval) -> Result<PreparedCounters, EventError> {
        self.0.prepare_counter_payment(state, paid)
    }
    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError> {
        self.0.move_zones_for_cost(state, catalog, costs)
    }
    fn commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError> {
        self.0.commit_ordinary_taps(state, catalog, objects, tapped, cause)
    }
    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError> {
        self.0.can_pay_life_with_catalog(state, catalog, seat, amount)
    }
    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
        self.0.pay_life_with_event(state, catalog, seat, amount, source, cause)
    }
    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<EventId, EventError> {
        self.0.publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }
    fn revealed_payment_verify(&self, state: &State, paid: &PaidCostReceipt, choice: PaidObjectCost, require_colorless: bool) -> Result<RevealedCreature, Error> {
        self.0.revealed_payment_verify(state, paid, choice, require_colorless)
    }
    fn bound_enlist_donor(&self, state: &State, catalog: &Catalog, cause: EventId, source: ObjectRef, controller: SeatId, card: &CardId, ability: &str, require_live: bool) -> Option<ObjectRef> {
        self.0.bound_enlist_donor(state, catalog, cause, source, controller, card, ability, require_live)
    }
    fn controlled_trample_damage_total(&self, state: &State, event: EventId, controller: SeatId, recipient: SeatId) -> Result<u32, EventError> {
        self.0.controlled_trample_damage_total(state, event, controller, recipient)
    }
    fn controller_tokens_created_this_turn(&self, state: &State, creator: SeatId) -> Result<i64, EventError> {
        self.0.controller_tokens_created_this_turn(state, creator)
    }
    fn is_trample_damage_cohort(&self, event: &TriggerEvent) -> bool {
        self.0.is_trample_damage_cohort(event)
    }
    fn crime_events_in_turn(&self, state: &State, turn_sequence: u64, actor: Option<SeatId>) -> Vec<CrimeRecord> {
        self.0.crime_events_in_turn(state, turn_sequence, actor)
    }
    fn has_committed_crime_in_turn(&self, state: &State, turn_sequence: u64, actor: SeatId) -> bool {
        self.0.has_committed_crime_in_turn(state, turn_sequence, actor)
    }
    fn damage_received_in_turn_rows(&self, rows: &[&Event], controller: SeatId) -> Result<i64, EventError> {
        self.0.damage_received_in_turn_rows(rows, controller)
    }
    fn event_changes_seats(&self, state: &State, id: EventId) -> Option<EventChanges> {
        self.0.event_changes_seats(state, id)
    }
    fn paid_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError> {
        self.0.paid_departure(state, reference, event, payer, ability, slot, kind)
    }
    fn paid_selected_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError> {
        self.0.paid_selected_departure(state, reference, event, payer, ability, slot, occurrence, kind)
    }
    fn occurrence_paid_reflexive_creature_facts(&self, state: &State, cause: EventId, payer: SeatId, source: ObjectRef, ability: &str) -> Option<CharacteristicFacts> {
        self.0.occurrence_paid_reflexive_creature_facts(state, cause, payer, source, ability)
    }
    fn execute_v4_path(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath) -> Result<EffectProgress, Error> {
        self.0.execute_v4_path(state, catalog, entry, instruction_path)
    }
    fn enqueue_reflexive_after(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, committed_cause: Option<EventId>) -> Result<bool, Error> {
        self.0.enqueue_reflexive_after(state, catalog, entry, operation, committed_cause)
    }
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error> {
        single_declared_target_group_len(entry)
    }
    fn target_context(&self, entry: &StackEntry) -> TargetContext {
        bindings::target_context(entry)
    }
    fn current_bound_target(&self, state: &State, entry: &StackEntry, slot: usize) -> Result<Option<Target>, Error> {
        bindings::current_bound_target(state, entry, slot)
    }
    fn context_player(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
        bindings::context_player(state, entry)
    }
    fn blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
        bindings::blocked_attacker(state, entry)
    }
    fn bound_player_set(&self, state: &State, entry: &StackEntry, recipient: &RecipientRef) -> Result<Vec<SeatId>, Error> {
        bindings::bound_player_set(self.0, state, entry, recipient)
    }
    fn legal_target_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error> {
        bindings::legal_target_object(self.0, state, catalog, entry, slot)
    }
    fn prior_zone_target<'a>(&self, state: &'a State, entry: &StackEntry, slot: usize) -> Result<&'a DepartureReceipt, Error> {
        bindings::prior_zone_target(self.0, state, entry, slot)
    }
    fn prior_zone_target_in<'a>(&self, state: &'a State, entry: &StackEntry, slot: usize, origin: Zone) -> Result<&'a DepartureReceipt, Error> {
        bindings::prior_zone_target_in(self.0, state, entry, slot, origin)
    }
    fn paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
        bindings::paid_announced_x(self.0, state, catalog, entry)
    }
    fn paid_spell_receipt<'a>(&self, entry: &'a StackEntry) -> Result<&'a PaidCostReceipt, Error> {
        bindings::paid_spell_receipt(entry)
    }
    fn paid_spell_declaration<'catalog, 'frame>(&self, catalog: &'catalog Catalog, entry: &'frame StackEntry) -> Result<(&'catalog CostSpec, &'frame CostDeclaration), Error> {
        bindings::paid_spell_declaration(self.0, catalog, entry)
    }
    fn optional_choice_anchor(&self, entry: &StackEntry) -> Result<(StackId, usize), Error> {
        optional::optional_choice_anchor(entry)
    }
    fn path_operation_at<'a>(&self, catalog: &'a Catalog, entry: &StackEntry, instruction_path: &InstructionPath) -> Result<&'a Operation, Error> {
        path::operation_at(self.0, catalog, entry, instruction_path)
    }
    fn path_enter_branch(&self, operation: &Operation, instruction_path: &InstructionPath, branch: InstructionBranch) -> Result<Option<InstructionPath>, Error> {
        path::enter_branch(operation, instruction_path, branch)
    }
    fn path_after_child_commit(&self, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath) -> Result<Option<InstructionPath>, Error> {
        path::after_child_commit(self.0, catalog, entry, instruction_path)
    }
}
