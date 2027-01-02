//! Host trait bridging `np-rules-scheduler-flows` to unextracted `np-rules-native` runtime code.
//!
//! All calls into unextracted `actions`, `effects`, `events`, `layers`, `state` runtime methods,
//! and sibling `scheduler` modules (`choices`, `execution`, `placement`, `policies`, `replies`,
//! `retarget_groups`, `rule_modes`, `dungeon_disclosure`) go through [`SchedulerFlowsHost`].

use np_card_program::permission_spec::static_permissions::StaticActionPermission;
use np_rules_state_data::actions::payment::QuotedManaPrice;
use np_rules_state_data::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use np_rules_state_data::artifacts::instruction::TurnSkipScope;
use np_rules_state_data::artifacts::{
    AbilityDefinition, CardDefinition, CardFaceDefinition, Catalog, InstructionPath,
    TargetRequirement,
};
use np_rules_state_data::effects::delayed::{DelayClock, DelayRepetition};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, Trigger, TriggerSpec};
use np_rules_state_data::scheduler::child_cast::{ChildAuthority, ChildSelections};
use np_rules_state_data::scheduler::rule_modes::MulliganBottomTiming;
use np_rules_state_data::scheduler::types::{AfterChecks, PendingKind};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, SchedulerEvent, StackEntry, Step};
use np_rules_state_data::state::{
    Card, ExileDesignation, FaceState, ManaClearBoundary, ManaPool, ObjectId, ObjectRef, SeatId,
    StackId, State, StateError, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Error, Offer, Selection, Target, Viewer,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// Pending land play awaiting a zone entry choice.
#[derive(Clone, Debug, PartialEq)]
pub struct PendingLandPlay {
    pub announcement: np_rules_state_data::actions::LandAnnouncement,
    pub continuation: ZoneContinuation,
}

/// Static permission bound to a live source occurrence and controller.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub permission: StaticActionPermission,
}

/// Demand flags for committed zone departures.
#[derive(Clone, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
}

/// Opening draw reason matching `rules-runtime/src/game/events/draw_progress.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OpeningDrawReason {
    OpeningHand,
    Mulligan,
    HandExileRedraw(EventId),
}

/// Scheduler work queue item matching `rules-runtime/src/game/scheduler/execution.rs`.
#[derive(Clone, Debug, PartialEq)]
pub enum Work {
    Issue(SeatId, PendingKind),
    Priority(SeatId),
    OpenRound,
    ContinueOpening,
    BeginTurn { fixture: bool },
    Enter(Step),
    Resolve,
    DamageAssignments,
    Check(AfterChecks),
    PlaceWaiting { resume: AfterChecks, recheck: bool },
    PlaceBatch { triggers: Vec<Trigger>, resume: AfterChecks },
    Done,
}

/// Reply completeness mode matching `rules-runtime/src/game/scheduler/replies.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReplyCompleteness {
    Prefix,
    Complete,
}

/// Payment quote matching `rules-runtime/src/game/actions/payment.rs`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: QuotedSlotDomain,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain {
    Unchanged,
    Inactive,
    Constrained {
        min: u16,
        max: u16,
        options: Vec<ChoiceValue>,
    },
}

/// Target validation context matching `rules-runtime/src/game/actions/targets.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

/// Child cast proposal matching `rules-runtime/src/game/actions/child_cast.rs`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ChildProposal {
    pub offer: Offer,
    pub price: QuotedManaPrice,
    pub spend: ManaPool,
    pub selection: Selection,
    pub targets: Vec<Target>,
    pub announced_x: Option<u32>,
    pub selections: ChildSelections,
    pub default_destination: Option<Zone>,
}

/// Owned snapshot of active source abilities across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Opaque host-owned draft returned by `SchedulerFlowsHost::prepare_zone_with_options`.
pub struct ZoneDraft(pub Box<dyn std::any::Any>);

/// Result of preparing a zone change across the host boundary.
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// Object-safe host boundary for unextracted `np-rules-native` subsystems.
///
/// Covers only the calls required by the extracted scheduler-flow modules:
/// `actions`, `effects`, `events`, `layers`, runtime `state` helpers, and
/// sibling `scheduler` modules outside this crate.
pub trait SchedulerFlowsHost {
    // --- Scheduler sibling hooks ---
    fn mulligan_bottom_timing(&self, state: &State) -> MulliganBottomTiming;
    fn clock_step(&self, state: &State) -> Step;
    fn validate_reply(
        &self,
        catalog: &Catalog,
        offer: &Offer,
        selection: &Selection,
        completeness: ReplyCompleteness,
    ) -> Result<(), Error>;
    fn latest_retarget_groups<'a>(
        &self,
        state: &'a State,
        stack: StackId,
    ) -> Option<&'a [DeclaredTargetGroup]>;
    fn exact_option_id(&self, selection: &Selection, slot: &str) -> Result<String, Error>;
    fn exact_single_value<'a>(
        &self,
        selection: &'a Selection,
        slot: &str,
    ) -> Result<&'a ChoiceValue, Error>;
    fn stack_has_split_second(&self, catalog: &Catalog, state: &State) -> bool;
    fn granted_split_second_active(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> bool;
    fn zone_replacement_slot(&self) -> &'static str;
    fn decode_zone_replacement(&self, offer: &Offer, selection: &Selection) -> Result<usize, Error>;
    fn validate_public_announcement(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate_trigger_declaration(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn owner_draw_is_first_in_hand(
        &self,
        state: &State,
        actor: SeatId,
        draw: EventId,
    ) -> Option<(ObjectRef, String)>;
    fn enqueue_trigger_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(TriggerSpec, np_rules_state_data::events::TriggerContext, Option<np_rules_state_data::events::DamageSource>)>,
    ) -> Result<(), EventError>;
    fn draw_reason_is_occurrence_cause(
        &self,
        state: &State,
        viewer: &Viewer,
        draw: EventId,
        beginning: EventId,
    ) -> bool;
    fn restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        target: &Target,
    ) -> Result<bool, Error>;
    fn restored_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        targets: &[Target],
    ) -> bool;
    fn rebind_copy_groups_for_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        ability: &AbilityDefinition,
        original: &StackEntry,
        choices_groups: &mut [DeclaredTargetGroup],
        replacements: &[Target],
    ) -> Result<(), Error>;
    fn advance_after_mana(&self, catalog: &Catalog, state: &mut State) -> Result<Work, Error>;
    fn finish_resolution(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
    ) -> Result<Work, Error>;
    fn finish_resolution_flag(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        resolved: bool,
    ) -> Result<Work, Error>;
    fn commit_countered_stack_action(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: StackId,
    ) -> Result<bool, Error>;
    fn record_stack_terminal(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        arrival: Option<&ZoneArrival>,
        event: SchedulerEvent,
    ) -> Result<(), Error>;
    fn draw_opening(
        &self,
        catalog: &Catalog,
        state: &mut State,
        seat: SeatId,
        count: usize,
        reason: OpeningDrawReason,
    ) -> Result<(), Error>;
    fn objects_for(&self, selection: &Selection, slot: &str) -> Result<Vec<ObjectRef>, Error>;
    fn zone_choice_slot(
        &self,
        choice: &np_rules_state_data::events::zone::ZoneChoice,
    ) -> Result<ChoiceSlot, Error>;

    // --- Actions hooks ---
    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;
    fn validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        announced_x: Option<u32>,
    ) -> Result<(), Error>;
    fn quote_payment_for_window(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
        offer: &Offer,
        selection: &Selection,
        child: Option<np_rules_state_data::scheduler::child_cast::ChildMana>,
    ) -> Result<PaymentQuote, Error>;
    fn child_cast_supports_declarations(
        &self,
        catalog: &Catalog,
        ability: &AbilityDefinition,
    ) -> bool;
    fn uses_native_mana_receipts(&self, state: &State) -> bool;
    fn uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn bound_group<'a>(
        &self,
        groups: &[DeclaredTargetGroup],
        targets: &'a [Target],
        group: TargetGroupId,
    ) -> Result<&'a [Target], Error>;
    fn rebind_copy_groups(
        &self,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        declarations: &mut [DeclaredTargetGroup],
        before: &[Target],
        after: &[Target],
    ) -> Result<(), Error>;

    // --- Effects hooks ---
    fn spell_gift_fish_token(&self, ability: &AbilityDefinition) -> Option<String>;
    fn spell_gift_fish_token_by_id(&self, catalog: &Catalog, ability: &str) -> Option<String>;
    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId>;
    fn cascade_instances(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<usize, Error>;
    fn siege_back_spell<'a>(&self, card: &'a CardDefinition) -> Option<&'a AbilityDefinition>;
    fn siege_defeat_program<'a>(&self, card: &'a CardDefinition) -> Option<&'a AbilityDefinition>;
    fn extra_turn_beneficiary(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<SeatId>, Error>;
    fn authored_turn_operation<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a np_rules_state_data::artifacts::Operation, Error>;
    fn turn_skip_request(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<
        Option<(
            Vec<SeatId>,
            np_rules_state_data::scheduler::SkippableBoundary,
            u32,
            TurnSkipScope,
        )>,
        Error,
    >;
    fn is_opening_hand_battlefield_eligible(
        &self,
        state: &State,
        actor: SeatId,
        card: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool;
    fn visible_opening_hand_candidates_for_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Vec<ObjectRef>;
    fn additional_land_plays_for_player(
        &self,
        state: &State,
        seat: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Result<u32, Error>;

    // --- Layers hooks ---
    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;
    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error>;
    fn component_ability_active(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        registry_owner: &str,
        ability: &str,
    ) -> Result<bool, Error>;
    fn has_dungeon_turn_change(&self, state: &State, owner: SeatId) -> bool;
    fn expire_dungeon_turn_changes(&self, state: &mut State, owner: SeatId);
    fn printed_mana_value(&self, card: &CardDefinition) -> u32;
    fn printed_mana_value_for_face(&self, card: &CardDefinition, face: FaceState) -> u32;
    fn install_suspend_creature_haste(
        &self,
        state: &mut State,
        catalog: &Catalog,
        receipt: EventId,
    ) -> Result<(), Error>;

    // --- Events hooks ---
    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused_event(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn is_first_postcombat_main_of_turn(
        &self,
        state: &State,
        step_event: EventId,
        turn: u64,
        actor: SeatId,
    ) -> bool;
    fn prepare_zone_with_options(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, Error>;
    fn prepare_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
    ) -> Result<ZoneProgress, Error>;
    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, Error>;
    fn validate_zone_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        zone: &ZoneContinuation,
    ) -> Result<(), Error>;
    fn resume_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        zone: ZoneContinuation,
        choice: np_rules_state_data::events::zone::ZoneSelection,
    ) -> Result<ZoneProgress, Error>;
    fn validate_trigger_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
    ) -> Result<(), EventError>;
    fn schedule_registered_trigger(
        &self,
        state: &mut State,
        catalog: &Catalog,
        clock: DelayClock,
        spec: TriggerSpec,
        cause: EventId,
        repetition: DelayRepetition,
        expires_turn: Option<u64>,
    ) -> Result<(), Error>;
    fn cascade_grant_source_at(
        &self,
        state: &State,
        cast: EventId,
        source: ObjectRef,
    ) -> Option<(Zone, SeatId)>;
    fn mana_was_produced_by_treasure(
        &self,
        state: &State,
        production: EventId,
        source: ObjectRef,
    ) -> Option<bool>;
    fn treasure_funded(&self, state: &State, event: EventId) -> bool;

    // --- Runtime state helpers not yet in `np-game-state` ---
    fn object_lki(&self, state: &State, object: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, StateError>;
    fn retained_object_definition<'a>(&self, state: &'a State, id: ObjectId) -> Option<&'a str>;
    fn retained_object_owner(&self, state: &State, id: ObjectId) -> Option<SeatId>;
    fn recognized_incarnation(&self, state: &State, object: ObjectRef) -> bool;
    fn library_objects(&self, state: &State, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn clear_stack_exile_on_departure(&self, state: &mut State, id: ObjectId);
    fn mana_would_empty(
        &self,
        state: &State,
        seat: SeatId,
        boundary: ManaClearBoundary,
        keep: [bool; 6],
    ) -> Result<bool, StateError>;
    fn clear_mana_at_boundary(
        &self,
        state: &mut State,
        boundary: ManaClearBoundary,
        keep: &dyn Fn(SeatId) -> [bool; 6],
    ) -> Result<(), StateError>;
    fn convert_mana_loss(
        &self,
        state: &mut State,
        seat: SeatId,
        boundary: ManaClearBoundary,
        keep: [bool; 6],
        color: np_rules_state_data::artifacts::ManaColor,
    ) -> Result<Vec<np_game_state::mana::ManaConversionLot>, StateError>;
    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_warped(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn synthetic_token_form<'a>(
        &self,
        state: &'a State,
        object: ObjectRef,
    ) -> Option<&'a SyntheticTokenForm>;
    fn exile_designation(&self, state: &State, object: ObjectRef) -> Option<ExileDesignation>;
    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef>;
    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, StateError>;
    fn finish_scry(
        &self,
        state: &mut State,
        seat: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), Error>;
    fn scry_candidates(&self, state: &State, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, Error>;
    fn suspend_hand_opportunity(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<bool, Error>;
    fn validate_suspend_action(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        controller: SeatId,
        card_id: &str,
        action_event: EventId,
        trigger_cause: EventId,
    ) -> bool;
    fn place_time_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        amount: u32,
        remove: bool,
        cause: EventId,
        actor: SeatId,
    ) -> Result<(), Error>;
    fn child_cast_supports_miracle_declarations(
        &self,
        catalog: &Catalog,
        ability: &AbilityDefinition,
    ) -> bool;
    fn enqueue_discoveries(
        &self,
        state: &mut State,
        cause: EventId,
        pending: Vec<(
            TriggerSpec,
            np_rules_state_data::events::TriggerContext,
            Option<np_rules_state_data::events::DamageSource>,
        )>,
    ) -> Result<(), Error>;
    fn miracle_waiting_for(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> bool;
    fn historical_first_draw(
        &self,
        state: &State,
        seat: SeatId,
        source: ObjectRef,
        definition: &str,
        draw: EventId,
    ) -> bool;
    fn owner_draw_occurrence_is_beginning(
        &self,
        state: &State,
        viewer: &Viewer,
        draw: EventId,
        beginning: EventId,
    ) -> bool;
    fn effective_draw_amount_before_attempts(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        base: u32,
        attempt: u32,
    ) -> Result<u32, Error>;
    fn spell_grants_cascade_instances(
        &self,
        state: &State,
        cast: EventId,
        seat: SeatId,
        origin: Zone,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
    ) -> usize;
    fn reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        expected: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error>;
    fn dungeon_disclosure_announcement(
        &self,
        state: &State,
        catalog: &Catalog,
        stack: StackId,
        room: np_rules_state_data::effects::dungeon::DungeonRoomRef,
    ) -> Option<(EventId, SeatId, ObjectRef, EventId)>;
    fn dungeon_disclosure_copy_predecessor<'a>(
        &self,
        state: &'a State,
        catalog: &Catalog,
        stack: StackId,
        controller: SeatId,
        before: Option<EventId>,
    ) -> Option<&'a Event>;
    fn dungeon_disclosure_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        room: np_rules_state_data::effects::dungeon::DungeonRoomRef,
        source: ObjectRef,
    ) -> bool;
    fn child_cast_action_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        offer: &Offer,
        selection: &Selection,
        authority: &ChildAuthority,
    ) -> Result<EventId, Error>;
    fn child_cast_action_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        origin: Zone,
        limit: u32,
        authority: &ChildAuthority,
    ) -> Result<Option<Offer>, Error>;
    fn face_state(&self, state: &State, object: ObjectRef) -> Result<FaceState, StateError>;
    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: np_rules_state_data::artifacts::cost::CostSlotId,
        occurrence: u16,
    ) -> Result<(), Error>;
    fn spell_default_destination(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Zone, Error>;
    fn library_known_to(&self, state: &State, actor: SeatId, card: ObjectRef) -> bool;
    fn begin_scry_knowledge(
        &self,
        state: &mut State,
        actor: SeatId,
        requested: usize,
        candidates: &[ObjectRef],
    ) -> Result<(), Error>;
    fn forget_random_bottom(&self, state: &mut State, actor: SeatId, bottom: &[ObjectRef]);
    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        cause: EventId,
        actor: SeatId,
        cards: &[ObjectRef],
    ) -> Result<EventId, Error>;
    fn publish_face_up_exile_with_duration(
        &self,
        state: &mut State,
        actor: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
        price: np_rules_state_data::state::PermittedPlayPrice,
        duration: np_rules_state_data::state::PlayPermissionDuration,
    ) -> Result<EventId, Error>;
    fn resolution_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(FaceState, &'a AbilityDefinition, Option<np_rules_state_data::artifacts::ManaCost>)>;
    fn resolution_paid_spell_faces<'a>(
        &self,
        card: &'a CardDefinition,
    ) -> Vec<(
        FaceState,
        &'a AbilityDefinition,
        np_rules_state_data::artifacts::ManaCost,
        np_rules_state_data::artifacts::CastMethod,
    )>;
    fn clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), StateError>;
    fn spend_land_play(&self, state: &mut State, actor: SeatId) -> Result<(), StateError>;
    fn seals_child_reply(
        &self,
        state: &State,
        receipt: &NativeDecisionReceipt,
        actor: SeatId,
        slots: &[ChoiceSlot],
        selection: &Selection,
    ) -> bool;
    fn runestone_symbols(
        &self,
        spell: &AbilityDefinition,
        method: np_rules_state_data::artifacts::CastMethod,
    ) -> Result<Vec<Option<np_rules_state_data::artifacts::cost::PrintedSymbolPayment>>, Error>;
    fn matches_runestone_symbol(
        &self,
        offer: &Offer,
        symbol: Option<np_rules_state_data::artifacts::cost::PrintedSymbolPayment>,
    ) -> bool;
    fn validate_child_cast_selected(
        &self,
        state: &State,
        catalog: &Catalog,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<(), Error>;
    fn effective_draw_amount(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        base: u32,
    ) -> Result<u32, Error>;
    fn validate_draw_continuation(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        beginning: Option<EventId>,
        zone: &ZoneContinuation,
    ) -> Result<(), Error>;
    fn prepare_play_permission(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        permission_id: u64,
    ) -> Result<(), Error>;
    fn spell_aura_enchant_is_valid_attach(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<bool>, Error>;
    fn sneak_entry_options(
        &self,
        state: &State,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<Option<ZoneOptions>, Error>;
    fn may_play_own_discarded_land(
        &self,
        state: &State,
        printed: &CardDefinition,
        actor: SeatId,
        source: ObjectRef,
    ) -> bool;
    fn can_play_land_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
        sources: &[StaticPermissionSource],
    ) -> bool;
    fn can_play_forest_from_own_graveyard(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        candidate: ObjectRef,
    ) -> Result<bool, Error>;
    fn has_battlefield_top_library_land_action_permission(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> bool;
    fn cipher_copy_creation_event(
        &self,
        state: &State,
        announcement: EventId,
        parent: StackId,
        actor: SeatId,
        original: ObjectRef,
        transient: ObjectRef,
    ) -> Option<EventId>;
    fn cipher_valid_child(
        &self,
        state: &State,
        catalog: &Catalog,
        announcement: EventId,
        parent: StackId,
        controller: SeatId,
        link: np_rules_state_data::state::ExileLink,
        damage: EventId,
        source: ObjectRef,
    ) -> bool;
    fn discover_authorized_exile_hit(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        path: &InstructionPath,
        source: ObjectRef,
        limit: u32,
    ) -> Option<SeatId>;
    fn discover_validates_declared_settlement(
        &self,
        state: &State,
        parent: StackId,
        source: ObjectRef,
        limit: u32,
        committed: EventId,
    ) -> bool;
    fn venture_wizard_was_free_cast_source(
        &self,
        state: &State,
        parent: StackId,
        announcement: EventId,
        source: ObjectRef,
    ) -> bool;
    fn venture_wizard_disclosed_copy(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> bool;
    fn venture_wizard_validate_free_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        source: ObjectRef,
    ) -> Result<(), Error>;
    fn bounded_hand_cast_permits_child(
        &self,
        state: &State,
        catalog: &Catalog,
        op: &np_rules_state_data::artifacts::Operation,
        actor: SeatId,
        announcement: EventId,
        source: ObjectRef,
        origin: Zone,
        limit: u32,
        authority: ChildAuthority,
    ) -> bool;
    fn child_cast_declared_offer(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
        mana: &np_rules_state_data::scheduler::child_cast::ChildMana,
    ) -> Result<Option<Offer>, Error>;
    fn child_cast_selected(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
        mana: &np_rules_state_data::scheduler::child_cast::ChildMana,
        selection: &Selection,
    ) -> Result<Option<ChildProposal>, Error>;
    fn child_cast_propose(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        limit: u32,
    ) -> Result<Option<ChildProposal>, Error>;
    fn child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        proposal: &ChildProposal,
        quote: &np_rules_state_data::scheduler::child_cast::ChildQuote,
    ) -> Result<Option<np_rules_state_data::artifacts::cost::PaidCostReceipt>, Error>;
    fn validate_selected_tap_payment_event(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: np_rules_state_data::artifacts::cost::CostSlotId,
        occurrence: u16,
    ) -> Result<(), Error>;
}
