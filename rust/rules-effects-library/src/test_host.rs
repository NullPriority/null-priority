//! Minimal `EffectsLibraryHost` implementation used solely by
//! `np-rules-effects-library` unit tests.

use std::collections::BTreeMap;

use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::quantity::{AmountExpr, PublicCondition, TurnMetric};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardType, CounterKind, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement,
};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::{
    DamageProposal, DamageSource, Event, EventError, EventId, EventKind, ZoneArrival, ZoneChoice,
    ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::host::{
    AdmittedInstruction, CommittedLibraryAction, CounterDraft, DamageDraft, DamageProgress,
    DepartureDemand, DrawMode, DrawProgress, DrawReplacementOutcome, DrawReplacementSpec,
    DrawResult, DrawWithReplacementResult, EffectProgress, EffectsLibraryHost, ExilePlayProof,
    LifeBatch, MatchContext, PreparedCanonicalEffect, ZoneDraft, ZoneProgress,
};

pub(crate) struct TestHost;

impl EffectsLibraryHost for TestHost {
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        state
            .players
            .iter()
            .filter(|p| p.in_game)
            .map(|p| p.id)
            .collect()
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
        _selection: &Selection,
    ) -> Result<ZoneSelection, Error> {
        unreachable!("TestHost::decode_zone_choice")
    }
    fn miracle_request(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _draw_event: EventId,
    ) -> Option<MiracleReveal> {
        None
    }
    fn miracle_slot(
        &self,
        _reveal: &MiracleReveal,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Result<ChoiceSlot, Error> {
        unreachable!("TestHost::miracle_slot")
    }
    fn miracle_respond(
        &self,
        _reveal: &MiracleReveal,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _selection: &Selection,
    ) -> Result<(), Error> {
        unreachable!("TestHost::miracle_respond")
    }
    fn journal<'a>(&self, state: &'a State) -> &'a [Event] {
        &state.events.journal
    }
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        state.events.journal.iter().find(|event| event.id == id)
    }
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event] {
        let events = &state.events.journal;
        &events[events.partition_point(|event| event.id <= cursor)..]
    }
    fn event_tail(&self, state: &State) -> EventId {
        state
            .events
            .journal
            .last()
            .map_or(state.events.prefix_through, |event| event.id)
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
    fn departure<'a>(&self, _state: &'a State, _subject: ObjectRef) -> Option<&'a DepartureReceipt> {
        None
    }
    fn hand_change_owner(&self, _state: &State, _event: EventId) -> Option<SeatId> {
        None
    }
    fn is_library_departure_for(&self, _state: &State, _event: &Event, _seat: SeatId) -> bool {
        false
    }
    fn drawn_card_matches(
        &self,
        _state: &State,
        _seat: SeatId,
        _arrival: ObjectRef,
        _draw_event: EventId,
    ) -> bool {
        false
    }
    fn prepare_zone_change(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, EventError> {
        unreachable!("TestHost::prepare_zone_change")
    }
    fn prepare_zone_with_options(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
        _options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError> {
        unreachable!("TestHost::prepare_zone_with_options")
    }
    fn resume_zone_change(
        &self,
        _state: &mut State,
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
    fn move_zone_search_result(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposal: ZoneProposal,
        _requirement: crate::host::EntryRequirement,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        Ok(Vec::new())
    }
    fn shuffle_library_for_effect(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_library_result(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _action: CommittedLibraryAction,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::publish_library_result")
    }
    fn publish_selected_library_reveal(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cards: &[ObjectRef],
        _cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        Ok(None)
    }
    fn reveal_public_library_top_caused(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<Option<LibraryRevealReceipt>, EventError> {
        Ok(None)
    }
    fn validate_held_public_library_reveal_caused(
        &self,
        _state: &State,
        _receipt: &LibraryRevealReceipt,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_effect_discard(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _actor: SeatId,
        _owner: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn publish_hand_disclosure(
        &self,
        _state: &mut State,
        _cause: Option<EventId>,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        unreachable!("TestHost::publish_hand_disclosure")
    }
    fn publish_face_up_exile_with_duration(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
        _price: PermittedPlayPrice,
        _duration: PlayPermissionDuration,
    ) -> Result<ExilePlayProof, EventError> {
        unreachable!("TestHost::publish_face_up_exile_with_duration")
    }
    fn bank_play_permissions(
        &self,
        _state: &mut State,
        _proof: &ExilePlayProof,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn prepare_draw_one(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _cause: Option<EventId>,
    ) -> Result<DrawProgress, EventError> {
        Ok(DrawProgress::Prohibited)
    }
    fn commit_draw_one(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _mode: DrawMode,
        _draft: Option<ZoneDraft>,
    ) -> Result<DrawResult, EventError> {
        Ok(DrawResult::Prohibited)
    }
    fn commit_draw_one_with_replacements(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _mode: DrawMode,
        _draft: Option<ZoneDraft>,
        _cause: Option<EventId>,
        _dredge_source: Option<ObjectRef>,
    ) -> Result<DrawWithReplacementResult, EventError> {
        Ok(DrawWithReplacementResult::Draw(DrawResult::Prohibited))
    }
    fn commit_draw_with_miracle_window(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _draft: Option<ZoneDraft>,
        _cause: Option<EventId>,
    ) -> Result<DrawWithReplacementResult, EventError> {
        Ok(DrawWithReplacementResult::Draw(DrawResult::Prohibited))
    }
    fn validate_draw_continuation(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        _cause: Option<EventId>,
        _continuation: &ZoneContinuation,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn effective_draw_amount(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        amount: u32,
    ) -> Result<u32, EventError> {
        Ok(amount)
    }
    fn effective_draw_amount_before_attempts(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
        amount: u32,
        _drawn: usize,
    ) -> Result<u32, EventError> {
        Ok(amount)
    }
    fn multiply_draw_amount(
        &self,
        _state: &State,
        _seat: SeatId,
        amount: u32,
        _replacements: &[DrawReplacementSpec],
    ) -> Result<u32, EventError> {
        Ok(amount)
    }
    fn can_apply_dredge(
        &self,
        _state: &State,
        _seat: SeatId,
        _source: ObjectRef,
        _mill_count: u16,
    ) -> bool {
        false
    }
    fn commit_dredge_draw(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _source: ObjectRef,
        _mill_count: u16,
        _cause: Option<EventId>,
    ) -> Result<DrawReplacementOutcome, EventError> {
        unreachable!("TestHost::commit_dredge_draw")
    }
    fn commit_win_empty_library(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _cause: Option<EventId>,
    ) -> Result<DrawReplacementOutcome, EventError> {
        Ok(DrawReplacementOutcome::WinProhibited)
    }
    fn available_dredge_options(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Vec<ObjectRef> {
        Vec::new()
    }
    fn apply_life_gain(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _source: Option<DamageSource>,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn apply_simultaneous_life_gains(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _recipients: &[SeatId],
        _amount: u32,
        _source: Option<DamageSource>,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn apply_life_batch(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _batch: LifeBatch,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn lose_life(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _seat: SeatId,
        _amount: u32,
        _source: Option<DamageSource>,
        _cause: Option<EventId>,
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
    fn prepare_damage_with_catalog(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError> {
        unreachable!("TestHost::prepare_damage_with_catalog")
    }
    fn commit_damage_with_catalog_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: DamageDraft,
        _cause: Option<EventId>,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn commit_public_tap_state_snapshot(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _creatures: &[ObjectRef],
        _tapped: bool,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn place_counters(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _object: ObjectRef,
        _counter: CounterKind,
        _amount: u32,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn commit_counters_with_catalog(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: CounterDraft,
    ) -> Result<(), EventError> {
        Ok(())
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(None)
    }
    fn printed_mana_value_for_face(&self, _definition: &CardDefinition) -> Option<u32> {
        None
    }
    fn count_controlled_distinct_basic_land_types(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
    ) -> Result<Option<usize>, Error> {
        Ok(None)
    }
    fn count_controlled_type(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
        _card_type: CardType,
    ) -> Result<usize, Error> {
        Ok(0)
    }
    fn public_condition_holds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _condition: &PublicCondition,
        _context: MatchContext,
        _recipient: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn select_battlefield(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn layers_matches(
        &self,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn target_is_legal(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _context: MatchContext,
        _requirement: &TargetRequirement,
        _target: &Target,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn effect_cause(&self, _entry: &StackEntry) -> Option<EventId> {
        None
    }
    fn current_instruction<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<AdmittedInstruction<'a>>, Error> {
        Ok(None)
    }
    fn operation_at<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        unreachable!("TestHost::operation_at")
    }
    fn enter_branch(
        &self,
        _operation: &Operation,
        _current: &InstructionPath,
        _branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error> {
        Ok(None)
    }
    fn execute_v4_path(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: InstructionPath,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::execute_v4_path")
    }
    fn resolution_ability<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        Ok(None)
    }
    fn bindings_live_battlefield_source(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Option<ObjectRef> {
        None
    }
    fn bindings_current_bound_target(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _slot: usize,
    ) -> Result<Option<Target>, Error> {
        Ok(None)
    }
    fn bindings_declared_player_target(
        &self,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _slot: usize,
        _requirement: TargetRequirement,
    ) -> Result<SeatId, Error> {
        unreachable!("TestHost::bindings_declared_player_target")
    }
    fn bindings_legal_player_target(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _slot: usize,
        _requirement: TargetRequirement,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
    }
    fn bindings_paid_announced_x(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn bindings_source_facts(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        Ok(None)
    }
    fn bindings_bind_players(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _players: &RecipientRef,
        _msg: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn batch_damage_source_or(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _msg: &'static str,
    ) -> Result<DamageSource, Error> {
        unreachable!("TestHost::batch_damage_source_or")
    }
    fn amounts_current_turn_events<'a>(&self, state: &'a State) -> Result<Vec<&'a Event>, Error> {
        Ok(state.events.journal.iter().collect())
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
    fn amounts_magnitude_with_subject_value(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
        _subject_value: i32,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn amounts_read_turn_history(
        &self,
        _state: &State,
        _seat: SeatId,
        _metric: &TurnMetric,
    ) -> Result<Option<i64>, Error> {
        Ok(None)
    }
    fn normalized_prepare(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<Option<PreparedCanonicalEffect>, Error> {
        Ok(None)
    }
    fn tokens_create(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _token: &str,
        _controller: SeatId,
        _count: u32,
        _tapped: bool,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn tokens_create_with_flags(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _token: &str,
        _controller: SeatId,
        _count: u32,
        _tapped: bool,
        _attacking: bool,
        _exile_at_eoc: Option<bool>,
        _sac_at_eoc: bool,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn tokens_create_one_definition_batch(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _token: &str,
        _assigned: &[(SeatId, u32)],
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn modifiers_modify_all_matching_permanents_until_end_of_turn(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _predicate: &ObjectPredicate,
        _modifier: &Modifier,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn zone_results_departure_demands(
        &self,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error> {
        Ok(BTreeMap::new())
    }
    fn counter_placement_entered_creature_draw_committed(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> bool {
        false
    }
    fn linked_exile_committed_subtype_draw(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _subtypes: &[String],
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn linked_exile_copied_subtype_return(&self, _catalog: &Catalog, _entry: &StackEntry) -> bool {
        false
    }
    fn creature_modifiers_toxic_target(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn source_death_counter_amount(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _counter: CounterKind,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn entrant_power_subject(&self, _state: &State, _entry: &StackEntry) -> Result<ObjectRef, Error> {
        unreachable!("TestHost::entrant_power_subject")
    }
    fn entry_stats(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<(i32, i32), Error> {
        Ok((0, 0))
    }
    fn private_selection_hand_redraw_player(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _event_player: bool,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
    }
    fn token_die_draw_count(&self, _state: &State, _entry: &StackEntry) -> Result<u32, Error> {
        Ok(0)
    }
    fn choose_option_hand_surplus_receipt(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _drawn: usize,
        _required_opponent: Option<SeatId>,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn venture_wizard_is_room(&self, _catalog: &Catalog, _entry: &StackEntry) -> bool {
        false
    }
    fn venture_wizard_frame(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn venture_wizard_finish_draws(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<EffectProgress, Error> {
        Ok(EffectProgress::Complete(
            crate::host::InstructionOutcome::Applied,
        ))
    }
    fn is_creature_subtype(&self, name: &str) -> bool {
        np_card_program::vocabulary::CREATURE_SUBTYPES
            .binary_search(&name)
            .is_ok()
    }
    fn is_known_creature_type_list(&self, name: &str) -> bool {
        self.is_creature_subtype(name)
    }
    fn event_time_turn_sequence(&self, _state: &State, _event: EventId) -> Option<u64> {
        None
    }
    fn printed_mana_value_for_face_in_zone(
        &self,
        _definition: &CardDefinition,
        _face: np_rules_state_data::state::FaceState,
        _zone: Zone,
    ) -> u32 {
        0
    }
    fn child_cast_quote(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _hit: ObjectRef,
        _origin: Zone,
        _max_mana_value: u32,
    ) -> Result<Option<np_rules_state_data::scheduler::child_cast::ChildQuote>, Error> {
        Ok(None)
    }
    fn discover_execute_for_player(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _actor: SeatId,
        _max_mana_value: u32,
    ) -> Result<EffectProgress, Error> {
        Ok(EffectProgress::Complete(
            crate::host::InstructionOutcome::Skipped,
        ))
    }
    fn discover_resume(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: np_rules_state_data::effects::discover::DiscoverRequest,
        _selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::discover_resume")
    }
    fn discover_move_validate(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::discover::DiscoverMove,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn discover_move_resume(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: np_rules_state_data::effects::discover::DiscoverMove,
        _selection: np_rules_state_data::events::ZoneSelection,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::discover_move_resume")
    }
    fn discover_request_validate_receipt(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::discover::DiscoverRequest,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn discover_declared_offers(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::discover::DiscoverRequest,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error> {
        Ok(Vec::new())
    }
    fn discover_quote_declared(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::discover::DiscoverRequest,
        _offer: &np_rules_state_data::wire::Offer,
        _prefix: &Selection,
    ) -> Result<crate::host::PaymentQuote, Error> {
        unreachable!("TestHost::discover_quote_declared")
    }
    fn discover_resume_declared(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: np_rules_state_data::effects::discover::DiscoverRequest,
        _selection: &Selection,
        _grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::discover_resume_declared")
    }
    fn library_begin(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _instruction: &np_card_program::artifacts::library::LibraryInstruction,
    ) -> Result<EffectProgress, Error> {
        Ok(EffectProgress::Complete(
            crate::host::InstructionOutcome::Skipped,
        ))
    }
    fn library_request_validate(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::library::LibraryRequest,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn library_request_slots(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: &np_rules_state_data::effects::library::LibraryRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        Ok(Vec::new())
    }
    fn library_request_resume(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _request: np_rules_state_data::effects::library::LibraryRequest,
        _selection: &Selection,
        _actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        unreachable!("TestHost::library_request_resume")
    }
    fn library_move_cards_with_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _cards: &[ObjectRef],
        _destination: Zone,
        _position: Option<np_rules_state_data::state::LibraryPosition>,
        _cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        Ok(Vec::new())
    }
    fn library_mill_enchanted_player_by_graveyard_arrivals(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _arrivals: &[ZoneArrival],
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn library_reveal_each_top_lose_mana_value_to_hand(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn library_mill(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _player: &np_card_program::artifacts::library::MillPlayer,
        _count: u16,
    ) -> Result<EffectProgress, Error> {
        Ok(EffectProgress::Complete(
            crate::host::InstructionOutcome::Skipped,
        ))
    }
    fn random_below(
        &self,
        _state: &mut State,
        _stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, np_rules_state_data::state::StateError> {
        if upper == 0 {
            return Err(np_rules_state_data::state::StateError::InvalidMutation(
                "random bound must be positive",
            ));
        }
        Ok(0)
    }
    fn retained_object_owner(
        &self,
        state: &State,
        id: np_rules_state_data::state::ObjectId,
    ) -> Option<SeatId> {
        state.cards.get(&id).map(|card| card.owner)
    }
    fn retained_object_definition<'a>(
        &self,
        state: &'a State,
        id: np_rules_state_data::state::ObjectId,
    ) -> Option<&'a str> {
        state.cards.get(&id).map(|card| card.definition.as_str())
    }
    fn library_objects(
        &self,
        state: &State,
        seat: SeatId,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError> {
        let player = state.player(seat)?;
        let ids = player
            .zones
            .get(&Zone::Library)
            .map_or(&[][..], Vec::as_slice);
        ids.iter()
            .map(|&id| {
                state
                    .cards
                    .get(&id)
                    .map(np_rules_state_data::state::Card::reference)
                    .ok_or(np_rules_state_data::state::StateError::UnknownObject(id))
            })
            .collect()
    }
    fn shuffle_library_for_effect_event(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn mana_value_of(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        Ok(None)
    }
    fn decode_binary_choice(
        &self,
        _selection: &Selection,
        _slot: &str,
        _yes_option: &str,
        _no_option: &str,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn child_cast_declare_candidates(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _actor: SeatId,
        _hit: ObjectRef,
        _origin: Zone,
        _max_mana_value: u32,
        _ordinary: bool,
    ) -> Result<Vec<np_rules_state_data::wire::Offer>, Error> {
        Ok(Vec::new())
    }
    fn child_cast_quote_declared_action(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _hit: ObjectRef,
        _origin: Zone,
        _max_mana_value: u32,
        _ordinary: bool,
        _action: &np_rules_state_data::wire::Action,
        _prefix: &Selection,
    ) -> Result<crate::host::PaymentQuote, Error> {
        unreachable!("TestHost::child_cast_quote_declared_action")
    }
    fn child_cast_commit_declared_action(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _hit: ObjectRef,
        _origin: Zone,
        _max_mana_value: u32,
        _ordinary: bool,
        _action: &np_rules_state_data::wire::Action,
        _selection: &Selection,
        _grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn child_cast_commit(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _hit: ObjectRef,
        _origin: Zone,
        _max_mana_value: u32,
        _selection: &Selection,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn grant_matches_child_action(
        &self,
        _grant: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        _action: &np_rules_state_data::wire::Action,
    ) -> bool {
        false
    }
    fn prepare_zone_would_await(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
        _options: ZoneOptions,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn source_sacrifice_search_payload(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn reflexive_operation_at<'a>(
        &self,
        _entry: &'a StackEntry,
        _path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        unreachable!("TestHost::reflexive_operation_at")
    }
    fn enqueue_reflexive_operation(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _operation: &Operation,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn bindings_bound_entry_controller(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> {
        unreachable!("TestHost::bindings_bound_entry_controller")
    }
    fn bindings_bound_player_set(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _players: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn bindings_bound_target_group(
        &self,
        _entry: &StackEntry,
        _group: u16,
    ) -> Result<Vec<Target>, Error> {
        Ok(Vec::new())
    }
    fn bindings_target_context(&self, entry: &StackEntry) -> MatchContext {
        MatchContext {
            controller: entry.object.controller,
            source: entry.object.source,
        }
    }
    fn amounts_contains_fraction_of_subject(&self, _expr: &AmountExpr) -> bool {
        false
    }
    fn private_selection_matches_land_selector(
        &self,
        _definition: &CardDefinition,
        _selector: Option<&np_card_program::artifacts::private_selection::LandSelector>,
    ) -> bool {
        false
    }
    fn explorer_facts(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<(SeatId, bool, bool), Error> {
        Ok((SeatId(0), false, false))
    }
    fn layers_matches_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &np_rules_state_data::state::Card,
        _facts: &CharacteristicFacts,
        _predicate: &ObjectPredicate,
        _context: MatchContext,
    ) -> bool {
        false
    }
    fn state_set_face_down(
        &self,
        _state: &mut State,
        _object: ObjectRef,
        _face_down: bool,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn state_attacked_opponents(&self, _state: &State, _actor: SeatId) -> Vec<SeatId> {
        Vec::new()
    }
    fn reveal_until_begin_library(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: InstructionPath,
        _instruction: &np_card_program::artifacts::library::LibraryInstruction,
    ) -> Result<crate::library::LibraryProgress, Error> {
        Ok(crate::library::LibraryProgress::Complete)
    }
    fn reveal_until_prefix_plan_damaged(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _damaged_player: bool,
    ) -> Result<crate::host::PrefixPlan, Error> {
        Ok(crate::host::PrefixPlan::Skip)
    }
    fn reveal_until_resolve_prefix_damaged(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _damaged_player: bool,
        _top: bool,
    ) -> Result<EffectProgress, Error> {
        Ok(EffectProgress::Complete(
            crate::host::InstructionOutcome::Skipped,
        ))
    }
    fn reveal_until_decode_remainder_order(
        &self,
        _slot: &str,
        _selection: &Selection,
        _cards: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn replies_decode_scry_partition(
        &self,
        _selection: &Selection,
        _candidates: &[ObjectRef],
    ) -> Result<crate::host::ScryPartition, Error> {
        Ok(crate::host::ScryPartition::default())
    }
    fn replies_decode_search_cards(
        &self,
        _selection: &Selection,
        _candidates: &[ObjectRef],
        _min: usize,
        _max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn state_begin_scry_knowledge(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _count: usize,
        _cards: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn state_record_library_knowledge(
        &self,
        _state: &mut State,
        _viewer: SeatId,
        _owner: SeatId,
        _cards: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn state_library_known_to(&self, _state: &State, _actor: SeatId, _object: ObjectRef) -> bool {
        false
    }
    fn state_validate_library_selection(
        &self,
        _state: &State,
        _owner: SeatId,
        _observed: &[ObjectRef],
        _chosen: &[ObjectRef],
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn state_grant_resolution_graveyard_cast(
        &self,
        _state: &mut State,
        _actor: SeatId,
        _object: ObjectRef,
        _b1: bool,
        _b2: bool,
        _b3: bool,
        _b4: bool,
        _b5: bool,
        _b6: bool,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        Ok(())
    }
    fn zone_details_committed_owner(
        &self,
        _details: &np_rules_state_data::events::subscriptions::ZoneDetails,
    ) -> Option<SeatId> {
        None
    }
    fn receipt_seal_effect_objects(
        &self,
        _receipt: &np_rules_state_data::scheduler::NativeDecisionReceipt,
        _state: &mut State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _objects: &[ObjectRef],
    ) -> Result<(), Error> {
        Ok(())
    }
    fn prepare_resolved_counters_legs(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _legs: &[crate::host::ResolvedCounterLeg],
        _actor: SeatId,
    ) -> Result<CounterDraft, EventError> {
        unreachable!("TestHost::prepare_resolved_counters_legs")
    }
}
