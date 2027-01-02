//! Minimal `EffectsPrivateHost` implementation used solely by
//! `np-rules-effects-private` unit tests.

use std::collections::BTreeMap;

use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::quantity::{AmountExpr, EffectiveStat, TurnMetric};
use np_card_program::artifacts::{
    AbilityDefinition, CardId, CardType, ControllerRelation, ManaColor, ManaCost, ObjectPredicate,
    Operation, RecipientRef,
};
use np_card_program::layer_spec::{Duration, Modifier};
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::effects::EffectContinuation;
use np_rules_state_data::events::damage::{DamageProposal, DamageSource};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId, EventKind, PaidDepartureKind};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    ExileLinkLifetime, ManaPool, ObjectRef, PermittedPlayPrice, PlayPermissionDuration,
    PlayPermissionId, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, StateError, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, ErrorCode, Selection};

use crate::compat::{CardAccessExt, CharacteristicFactsAccessExt};
use crate::host::{
    CommittedLibraryAction, DamageProgress, DepartureDemand, EffectProgress, EffectsPrivateHost,
    EventTimeStamp, FaceUpExileProof, GoadBatchResult, LibrarySearchDecision, LifeBatch,
    MatchContext, PreparedCountersHandle, PreparedLibraryParcelHandle, ResolutionPaymentAnswer,
    ResolvedCounterLeg, StaticPermissionSource, ZoneDraftHandle, ZoneProgress,
};

// Compile-time assertion that `EffectsPrivateHost` is object-safe.
const _: fn(&dyn EffectsPrivateHost) = |_| {};

pub(crate) struct TestHost;

/// Lightweight characteristic facts builder for pure unit tests.
pub(crate) fn printed_facts(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Option<CharacteristicFacts> {
    let card = state.object(object).ok()?;
    let def = catalog.card(&card.definition)?;
    let mana_value = def
        .mana_cost
        .as_ref()
        .map(|cost| u32::from(cost.generic) + cost.colored.iter().map(|&c| u32::from(c)).sum::<u32>());
    Some(CharacteristicFacts {
        reference: card.reference(),
        zone: card.zone,
        controller: card.controller,
        name: def.name.clone(),
        types: def.card_types.clone(),
        subtypes: def.subtypes.clone(),
        all_creature_types: false,
        legendary: def.legendary,
        basic: def.basic,
        snow: def.snow,
        world: def.world,
        colors: def.colors.clone(),
        mana_value,
        power: def.power,
        toughness: def.toughness,
        keywords: def.keywords.clone(),
        protection: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        toxic_value: 0,
        declaration_rules: Vec::new(),
        band_qualities: Vec::new(),
    })
}

pub(crate) fn match_facts(
    facts: &CharacteristicFacts,
    predicate: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    if !predicate.zones.is_empty() && !predicate.zones.contains(&facts.zone) {
        return false;
    }
    if predicate.is_source && context.source != Some(facts.reference) {
        return false;
    }
    if predicate.exclude_source && context.source == Some(facts.reference) {
        return false;
    }
    let controller_ok = match predicate.controller {
        ControllerRelation::Any => true,
        ControllerRelation::ContextController => facts.controller == context.controller,
        ControllerRelation::Opponent => facts.controller != context.controller,
    };
    if !controller_ok {
        return false;
    }
    if !predicate.types_all.iter().all(|ty| facts.has_type(*ty)) {
        return false;
    }
    if !predicate.types_any.is_empty()
        && !predicate.types_any.iter().any(|ty| facts.has_type(*ty))
    {
        return false;
    }
    if predicate.types_none.iter().any(|ty| facts.has_type(*ty)) {
        return false;
    }
    if let Some(legendary) = predicate.legendary
        && facts.legendary != legendary
    {
        return false;
    }
    if let Some(ref cmp) = predicate.mana_value {
        let Some(mv) = facts.mana_value else {
            return false;
        };
        if !cmp.matches(mv) {
            return false;
        }
    }
    true
}

impl EffectsPrivateHost for TestHost {
    fn inspect_private_domain(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, StateError> {
        let subjects = match scope {
            PrivateZoneScope::Hand => self.hand_objects(state, owner)?,
            PrivateZoneScope::Library => self.library_objects(state, owner)?,
            PrivateZoneScope::LibraryTop { requested } => self
                .library_objects(state, owner)?
                .into_iter()
                .take(requested)
                .collect(),
        };
        Ok(PrivateDomain {
            actor,
            owner,
            scope,
            subjects,
        })
    }
    fn inspect_cross_seat_library_top(
        &self,
        state: &State,
        actor: SeatId,
        owner: SeatId,
        requested: usize,
    ) -> Result<PrivateDomain, StateError> {
        let subjects = self
            .library_objects(state, owner)?
            .into_iter()
            .take(requested)
            .collect();
        Ok(PrivateDomain {
            actor,
            owner,
            scope: PrivateZoneScope::LibraryTop { requested },
            subjects,
        })
    }
    fn validate_private_selection(
        &self,
        _state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        if selected.iter().any(|obj| !domain.subjects.contains(obj)) {
            return Err(StateError::InvalidMutation("selection outside private domain"));
        }
        Ok(())
    }
    fn validate_cross_seat_library_selection(
        &self,
        state: &State,
        domain: &PrivateDomain,
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        self.validate_private_selection(state, domain, selected)
    }
    fn record_library_knowledge(
        &self,
        _state: &mut State,
        _viewer: SeatId,
        _owner: SeatId,
        _inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        Ok(())
    }
    fn scry_candidates(
        &self,
        state: &State,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        Ok(self
            .library_objects(state, owner)?
            .into_iter()
            .take(count)
            .collect())
    }
    fn begin_scry_knowledge(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _requested: usize,
        _inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        Ok(())
    }
    fn finish_scry(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _requested: usize,
        _original_top: &[ObjectRef],
        _keep_top: &[ObjectRef],
        _put_bottom: &[ObjectRef],
    ) -> Result<(), StateError> {
        Ok(())
    }
    fn bind_card_exile_links(
        &self,
        _state: &mut State,
        _source: ObjectRef,
        _lifetime: ExileLinkLifetime,
        _arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        Ok(())
    }
    fn random_below(
        &self,
        _state: &mut State,
        _stream: Option<&str>,
        _upper: u64,
    ) -> Result<u64, StateError> {
        Ok(0)
    }
    fn first_random_draw_for_stream(
        &self,
        _state: &State,
        _stream: &str,
        _upper: u64,
    ) -> Result<(u64, u64), StateError> {
        Ok((0, 0))
    }
    fn rng_position(&self, _state: &State, _stream: Option<&str>) -> u64 {
        0
    }
    fn hand_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        Ok(state
            .objects_in(owner, Zone::Hand)
            .iter()
            .filter_map(|id| state.card(*id).map(|card| card.reference()))
            .collect())
    }
    fn library_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        Ok(state
            .objects_in(owner, Zone::Library)
            .iter()
            .rev()
            .filter_map(|id| state.card(*id).map(|card| card.reference()))
            .collect())
    }
    fn shuffle_library(&self, _state: &mut State, _owner: SeatId) -> Result<(), StateError> {
        Ok(())
    }
    fn prepare_library_parcel(
        &self,
        _state: &State,
        _domain: &PrivateDomain,
        _removals: &[ObjectRef],
        _keep_top: &[ObjectRef],
        _put_bottom: &[ObjectRef],
    ) -> Result<PreparedLibraryParcelHandle, StateError> {
        Ok(PreparedLibraryParcelHandle::new(()))
    }
    fn finish_library_parcel(
        &self,
        _state: &mut State,
        _parcel: PreparedLibraryParcelHandle,
        _actual_arrivals: &[ObjectRef],
    ) -> Result<(), StateError> {
        Ok(())
    }
    fn bank_play_permissions(
        &self,
        _state: &mut State,
        _proof: &FaceUpExileProof,
    ) -> Result<Vec<PlayPermissionId>, StateError> {
        Ok(Vec::new())
    }
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        Ok(printed_facts(state, catalog, object))
    }
    fn layers_matches(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        match_facts(facts, predicate, context)
    }
    fn layers_matches_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        match_facts(facts, predicate, context)
    }
    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        Ok(printed_facts(state, catalog, source).and_then(|facts| match characteristic {
            EffectiveStat::Power => facts.power,
            EffectiveStat::Toughness => facts.toughness,
        }))
    }
    fn read_target_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        characteristic: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        self.read_source_stat(state, catalog, target, characteristic)
    }
    fn count_controlled_type(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
        _card_type: CardType,
    ) -> Result<i32, Error> {
        Ok(0)
    }
    fn count_devotion(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
        _colors: &[ManaColor],
    ) -> Result<Option<i64>, Error> {
        Ok(Some(0))
    }
    fn share_creature_type(&self, _left: &CharacteristicFacts, _right: &CharacteristicFacts) -> bool {
        false
    }
    fn share_land_type(&self, _left: &CharacteristicFacts, _right: &CharacteristicFacts) -> bool {
        false
    }
    fn active_source_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Vec<AbilityDefinition>, Error> {
        Ok(Vec::new())
    }
    fn add_copy_values_for_duration(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _recipients: &[ObjectRef],
        _values: CopyValues,
        _duration: Duration,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn copy_values_from_object(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _model_ref: ObjectRef,
    ) -> Result<Option<CopyValues>, Error> {
        Ok(None)
    }
    fn chosen_type_matches(
        &self,
        _state: &State,
        _source: ObjectRef,
        _facts: &CharacteristicFacts,
    ) -> bool {
        false
    }
    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        Ok(printed_facts(state, catalog, object).and_then(|facts| facts.mana_value))
    }
    fn attacking_entry_candidates(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
    ) -> Result<Vec<AttackRecipient>, Error> {
        Ok(Vec::new())
    }
    fn beginning_combat_receipt(&self, _state: &State) -> Option<EventId> {
        None
    }
    fn attack_recipient_for_declaration(
        &self,
        _state: &State,
        _declaration: EventId,
        _attacker: ObjectRef,
    ) -> Result<Option<AttackRecipient>, Error> {
        Ok(None)
    }
    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        state.players.iter().filter(|p| p.in_game).map(|p| p.id).collect()
    }
    fn decode_zone_choice(
        &self,
        _choice: &ZoneChoice,
        _selection: &Selection,
        _actor: SeatId,
    ) -> Result<ZoneSelection, Error> {
        Ok(ZoneSelection::Normal)
    }
    fn zone_choice_slot(&self, _choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn effect_continuation_actor(&self, continuation: &EffectContinuation) -> SeatId {
        continuation.frame.controller
    }
    fn receipt_seal_effect_objects(
        &self,
        receipt: NativeDecisionReceipt,
        _state: &mut State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<NativeDecisionReceipt, Error> {
        Ok(receipt)
    }
    fn receipt_committed_effect_objects_event(
        &self,
        receipt: &NativeDecisionReceipt,
        _state: &State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<EventId, Error> {
        receipt
            .event
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing receipt event"))
    }
    fn receipt_validate_effect_objects(
        &self,
        _receipt: &NativeDecisionReceipt,
        _state: &State,
        _entry: &StackEntry,
        _path: &InstructionPath,
        _selected: &[ObjectRef],
    ) -> Result<(), Error> {
        Ok(())
    }
    fn receipt_seal_optional_effect(
        &self,
        receipt: NativeDecisionReceipt,
        _state: &mut State,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<NativeDecisionReceipt, Error> {
        Ok(receipt)
    }
    fn receipt_validate_optional_effect(
        &self,
        _receipt: &NativeDecisionReceipt,
        _state: &State,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn resolution_mana_slots(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _request: &ResolutionManaRequest,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        Ok(Vec::new())
    }
    fn commit_resolution_mana(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _request: &ResolutionManaRequest,
        _selection: &Selection,
    ) -> Result<ResolutionPaymentAnswer, Error> {
        Ok(ResolutionPaymentAnswer::Declined)
    }
    fn event_time(&self, _state: &State, _event: EventId) -> Option<EventTimeStamp> {
        None
    }
    fn emit_event(&self, _state: &mut State, _kind: EventKind) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn emit_caused(
        &self,
        _state: &mut State,
        _cause: EventId,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn departure<'a>(&self, _state: &'a State, _object: ObjectRef) -> Option<&'a DepartureReceipt> {
        None
    }
    fn paid_departure<'a>(
        &self,
        _state: &'a State,
        _reference: ObjectRef,
        _event: EventId,
        _payer: SeatId,
        _ability: &str,
        _slot: CostSlotId,
        _kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError> {
        Err(EventError::Invalid("test host paid_departure"))
    }
    fn opponent_has_more_lands(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _controller: SeatId,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn prepare_zone_with_options(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<ZoneProposal>,
        _options: ZoneOptions,
    ) -> Result<ZoneProgress, EventError> {
        Ok(ZoneProgress::Complete(ZoneDraftHandle::new(())))
    }
    fn resume_zone_change(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _continuation: ZoneContinuation,
        _selection: ZoneSelection,
    ) -> Result<ZoneProgress, EventError> {
        Ok(ZoneProgress::Complete(ZoneDraftHandle::new(())))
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
        _draft: ZoneDraftHandle,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        Ok(Vec::new())
    }
    fn commit_zone_change_with_demands(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraftHandle,
        _demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        Ok(Vec::new())
    }
    fn commit_effect_sacrifices(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _draft: ZoneDraftHandle,
        _demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        Ok(Vec::new())
    }
    fn mark_zone_draft_effect_sacrifice(
        &self,
        draft: ZoneDraftHandle,
    ) -> Result<ZoneDraftHandle, EventError> {
        Ok(draft)
    }
    fn mark_zone_draft_opponent_sacrifices(
        &self,
        draft: ZoneDraftHandle,
        _state: &State,
        _proposal_owners: &[SeatId],
    ) -> Result<ZoneDraftHandle, EventError> {
        Ok(draft)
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
    fn prepare_player_counter_choices(
        &self,
        _state: &State,
        _choices: &[(SeatId, ObjectRef)],
        _cause: Option<EventId>,
    ) -> Result<PreparedCountersHandle, EventError> {
        Ok(PreparedCountersHandle::new(()))
    }
    fn prepare_resolved_counters_with_actor(
        &self,
        _state: &State,
        _legs: Vec<ResolvedCounterLeg>,
        _actor: Option<SeatId>,
    ) -> Result<PreparedCountersHandle, EventError> {
        Ok(PreparedCountersHandle::new(()))
    }
    fn commit_counters_with_catalog(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _prepared: PreparedCountersHandle,
    ) -> Result<Vec<crate::host::CounterReceipt>, EventError> {
        Ok(Vec::new())
    }
    fn prepare_damage_with_catalog(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _proposals: Vec<DamageProposal>,
    ) -> Result<DamageProgress, EventError> {
        Ok(DamageProgress::Complete(crate::host::DamageDraftHandle::new(())))
    }
    fn finish_damage(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _progress: DamageProgress,
    ) -> Result<EffectProgress, Error> {
        Ok(crate::compat::completed(true))
    }
    fn apply_life_batch(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _batch: LifeBatch,
    ) -> Result<Vec<EventId>, EventError> {
        Ok(Vec::new())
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
    fn publish_face_up_exile_with_duration(
        &self,
        _state: &mut State,
        _actor: SeatId,
        arrivals: &[ZoneArrival],
        _cause: Option<EventId>,
        _price: PermittedPlayPrice,
        _duration: PlayPermissionDuration,
    ) -> Result<FaceUpExileProof, EventError> {
        Ok(FaceUpExileProof {
            event: None,
            arrivals: arrivals.to_vec(),
        })
    }
    fn publish_hand_disclosure(
        &self,
        _state: &mut State,
        _cause: Option<EventId>,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn publish_library_result(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _result: CommittedLibraryAction,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn publish_resolution_mana_paid_with_catalog(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _resolving: StackId,
        _payer: SeatId,
        _spent: ManaPool,
        _cause: Option<EventId>,
        _target_spell: Option<StackId>,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn publish_selected_library_reveal(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _selected: &[ObjectRef],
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
    fn shuffle_library_below_selection(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
        _top: &[ObjectRef],
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn shuffle_library_for_effect(
        &self,
        _state: &mut State,
        _owner: SeatId,
        _cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        Ok(EventId(1))
    }
    fn operation_at<'a>(
        &self,
        _catalog: &'a Catalog,
        _entry: &StackEntry,
        _path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn reflexive_operation_at<'a>(
        &self,
        _entry: &'a StackEntry,
        _path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn source_sacrifice_search_payload(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn paid_verse_limit(&self, _state: &State, _entry: &StackEntry) -> Result<u16, Error> {
        Ok(0)
    }
    fn evaluate_library_search_permission(
        &self,
        _state: &State,
        _searcher: SeatId,
        _effect_controller: SeatId,
        _sources: &[StaticPermissionSource],
    ) -> LibrarySearchDecision {
        LibrarySearchDecision::Allowed
    }
    fn amounts_contains_fraction_of_subject(&self, _expr: &AmountExpr) -> bool {
        false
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
    fn amounts_magnitude_with_source_counter_lki(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn amounts_magnitude_with_subject(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
        _subject_value: i32,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn amounts_paid_sacrifice_receipt<'a>(
        &self,
        _state: &'a State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _slot: CostSlotId,
    ) -> Result<(ObjectRef, &'a DepartureReceipt), Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn amounts_read_turn_history(
        &self,
        _state: &State,
        _controller: SeatId,
        _metric: &TurnMetric,
    ) -> Result<Option<i32>, Error> {
        Ok(Some(0))
    }
    fn amounts_signed_value(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _expr: &AmountExpr,
    ) -> Result<i32, Error> {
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
    fn batch_bind_players(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _recipient: &RecipientRef,
        _message: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn batch_damage_source_or(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        Ok(None)
    }
    fn bindings_bound_entry_controller(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn bindings_bound_object_controller(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _object: ObjectRef,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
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
    ) -> Result<&'a [np_rules_state_data::wire::Target], Error> {
        Ok(&[])
    }
    fn bindings_current_bound_target(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _slot: usize,
    ) -> Result<Option<np_rules_state_data::wire::Target>, Error> {
        Ok(None)
    }
    fn bindings_defending_player_for_trigger(
        &self,
        _state: &State,
        _entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        Ok(None)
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
        entry: &StackEntry,
    ) -> Option<ObjectRef> {
        entry.object.source
    }
    fn bindings_paid_announced_x(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<u32, Error> {
        Ok(0)
    }
    fn bindings_paid_spell_receipt<'a>(
        &self,
        entry: &'a StackEntry,
    ) -> Result<&'a PaidCostReceipt, Error> {
        entry
            .paid_cost
            .as_ref()
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing paid cost"))
    }
    fn bindings_source_facts(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        Ok(None)
    }
    fn bindings_validate_targeted_damage_source(&self, _entry: &StackEntry) -> Result<(), Error> {
        Ok(())
    }
    fn conditional_counter_begin_dynamic(
        &self,
        _state: &State,
        _entry: &StackEntry,
        _slot: usize,
        _generic_amount: u32,
    ) -> Result<EffectProgress, Error> {
        Ok(crate::compat::completed(true))
    }
    fn draws_start(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _seat: SeatId,
        _amount: u32,
    ) -> Result<EffectProgress, Error> {
        Ok(crate::compat::completed(true))
    }
    fn goad_execute_many(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _permanents: &[ObjectRef],
        _rest_of_game: bool,
    ) -> Result<GoadBatchResult, Error> {
        Ok(GoadBatchResult {
            goaded: Vec::new(),
            skipped: Vec::new(),
        })
    }
    fn library_finish_creature_window(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _looked: usize,
        _bottom: usize,
        _into_hand: bool,
    ) -> Result<EffectProgress, Error> {
        Ok(crate::compat::completed(true))
    }
    fn library_finish_search(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _actor: SeatId,
        _owner: SeatId,
        _moved: usize,
    ) -> Result<(), Error> {
        Ok(())
    }
    fn library_move_cards_with_cause(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _cards: &[ObjectRef],
        _destination: Zone,
        _move_cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        Ok(Vec::new())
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
        Ok(true)
    }
    fn optional_prepare_optional_mana(
        &self,
        _entry: &StackEntry,
        _payer: SeatId,
        _price: &ManaCost,
        _target_spell: Option<StackId>,
    ) -> Result<ResolutionManaRequest, Error> {
        Err(Error::new(ErrorCode::UnsupportedCapability, "test host"))
    }
    fn tokens_create(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _definition: &CardId,
        _actor: SeatId,
        _count: u32,
        _attack_this_combat: bool,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
    }
    fn tokens_create_predefined_ability_tokens(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _entry: &StackEntry,
        _definition: &CardId,
        _recipient: Option<&RecipientRef>,
        _count: u32,
    ) -> Result<Vec<ObjectRef>, Error> {
        Ok(Vec::new())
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
        Ok(crate::compat::completed(true))
    }
}
