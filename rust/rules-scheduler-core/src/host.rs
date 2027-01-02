//! Host boundary trait decoupling `np-rules-scheduler-core` from unextracted
//! `np-rules-native` subsystems (`actions`, `attachments`, `combat`, `effects`,
//! `events`, `layers`, `sba`, non-trivial `state` mutations, and sibling
//! `scheduler` flow modules).

use std::any::Any;

use np_card_program::artifacts::instruction::TopLibraryCast;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceDefinition, CardType, CounterKind,
    Keyword, ObjectPredicate, Operation, TargetRequirement, UntapStepRule,
};
use np_card_program::event_spec::{InterveningCondition, Timing};
use np_card_program::layer_spec::Modifier;
use np_card_program::artifacts::action_targets::TargetGroup;
use np_card_program::artifacts::library::LibraryInstruction;
use np_rules_state_data::actions::{
    QuotedManaPrice, ResolutionManaRequest, WardPaymentRequest,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::action_targets::DeclaredTargetGroup;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::CombatPrompt;
use np_rules_state_data::effects::dungeon::DungeonRoomRef;
use np_rules_state_data::effects::earthbend::EarthbendReturnMark;
use np_rules_state_data::effects::private_selection::PrivateOperand;
use np_rules_state_data::effects::tomb::TombRequest;
use np_rules_state_data::effects::{
    EffectContinuation, EffectResultReceipt,
};
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, DestructionChoice, DestructionSelection, Event, EventId,
    EventKind, ReplacementChoice, ReplacementSelection, Trigger, TriggerId, TriggerOrder,
    TriggerSpec, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
    ZoneSelection,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::sba::{
    CommanderZoneDecision, SbaChoice, SbaContinuation, SbaDestructionContinuation, SbaSelection,
};
use np_rules_state_data::scheduler::child_cast::ChildAuthority;
use np_rules_state_data::scheduler::copied_choices::Choices;
use np_rules_state_data::scheduler::entry::EntryFrame;
use np_rules_state_data::scheduler::mana_retention::{BoundaryChoice, Resume as ManaRetentionResume};
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::rule_modes::MulliganBottomTiming;
use np_rules_state_data::scheduler::runestone::Window as RunestoneWindow;
use np_rules_state_data::scheduler::siege::Decision as SiegeDefeatDecision;
use np_rules_state_data::scheduler::top_library_cast::Window as TopLibraryCastWindow;
use np_rules_state_data::scheduler::turn_agenda::{
    ScheduledEndCleanupQueue, SkippableBoundary, TurnEntry, TurnEntryId,
};
use np_rules_state_data::scheduler::types::{
    AfterChecks, PendingDecision, PendingKind, ProgramRef, SchedulerEvent, StackEntry, Step,
};
use np_rules_state_data::scheduler::NativeDecisionReceipt;
use np_rules_state_data::state::{
    AttachmentTarget, ObjectRef, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, Error, Offer, Selection, Target};
use crate::scheduler::execution::Work;

// ---------------------------------------------------------------------------
// Transient runtime types shared across the object-safe host boundary
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
    pub price: Option<QuotedManaPrice>,
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HandLimit {
    Limited(usize),
    Unlimited,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawMode {
    Opening,
    DuringPlay,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OpeningDrawReason {
    OpeningHand,
    Mulligan,
    HandExileRedraw(EventId),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawResult {
    Prohibited,
    ExiledForTurn,
    Empty,
    Drawn {
        card: ObjectRef,
        event: EventId,
        arrival: ZoneArrival,
    },
    Replaced {
        arrival: ZoneArrival,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventScope {
    Public,
    Seat(SeatId),
    Internal,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum OptionalAnswer {
    Apply,
    Decline,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LinkedReturnKey {
    pub source: ObjectRef,
    pub lifetime: np_rules_state_data::state::ExileLinkLifetime,
}

#[derive(Clone, Debug)]
pub enum LinkedReturnOutcome {
    None,
    Returned(Vec<ZoneArrival>),
    Awaiting {
        links: Vec<LinkedReturnKey>,
        continuation: ZoneContinuation,
    },
}

#[derive(Clone, Debug)]
pub enum EarthbendReturnOutcome {
    None,
    Returned(Vec<ZoneArrival>),
    Awaiting {
        marks: Vec<EarthbendReturnMark>,
        continuation: ZoneContinuation,
    },
}

#[derive(Clone, Debug)]
pub struct TombPrompt {
    pub title: &'static str,
    pub prior: Vec<(SeatId, bool, Option<ObjectRef>)>,
}

#[derive(Clone, Debug)]
pub struct AuthorizedLibraryPrompt {
    pub instruction: LibraryInstruction,
    pub owner: SeatId,
    pub observed: Vec<ObjectRef>,
}

#[derive(Clone, Debug)]
pub struct AuthorizedPrivatePrompt {
    pub owner: SeatId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub observed: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntry {
    SpellTarget(ObjectRef),
    SpellTargetPlayer(SeatId),
    EffectRecipient(ObjectRef),
    EffectPlayer(SeatId),
    Unspecified,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntryFailure {
    RemainInOrigin,
    StackToOwnersGraveyard,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraPlacement {
    Spell,
    Effect,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedAuraAttachment {
    pub source: ObjectRef,
    pub origin: Zone,
    pub controller: SeatId,
    pub recipient: AttachmentTarget,
    pub placement: AuraPlacement,
}

#[derive(Clone, Debug)]
pub enum AuraEntryProgress {
    Attach(PreparedAuraAttachment),
    Choose(AuraEntryChoice),
    NoEntry(AuraEntryFailure),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SbaCommit {
    pub state_changed: bool,
    pub performed: bool,
    pub defeated: Vec<SeatId>,
}

/// Opaque host-owned plan returned by `sba_prepare` / `sba_resume` and passed
/// directly into `sba_commit`.
pub struct SbaPlan(pub Box<dyn Any>);

pub enum SbaProgress {
    Stable,
    Awaiting(Box<SbaContinuation>),
    AwaitingDestruction(Box<SbaDestructionContinuation>),
    Ready(SbaPlan),
}

/// Opaque host-owned draft returned by zone preparation and passed into commit.
pub struct ZoneDraft(pub Box<dyn Any>);

pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// Opaque host-owned draft returned by damage preparation and passed into commit.
pub struct DamageDraft(pub Box<dyn Any>);

pub enum DamageProgress {
    Complete(DamageDraft),
    Awaiting(DamageContinuation),
}

#[derive(Clone, Debug)]
pub enum TriggerProgress {
    Ready(Vec<Trigger>),
    Awaiting(TriggerOrder),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ChildRequest {
    pub source: ObjectRef,
    pub origin: Zone,
    pub limit: u32,
    pub authority: ChildAuthority,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TurnBoundary {
    Begun(TurnEntry),
    Skipped { entry: TurnEntry, grant: u64 },
    Departed(TurnEntry),
}

#[derive(Clone, Debug)]
pub struct DamageStageFacts {
    pub receipt: Option<EventId>,
}

#[derive(Clone, Debug)]
pub struct ActiveAbilitiesSnapshot {
    pub owner_definition_id: String,
    pub abilities: Vec<AbilityDefinition>,
}

/// Object-safe host boundary for unextracted `np-rules-native` subsystems.
///
/// The parent integration implements this trait on a zero-sized adapter struct
/// inside `rules-runtime`, forwarding each method straight to the existing
/// runtime module without introducing circular crate dependencies.
pub trait SchedulerCoreHost {
    // --- Profiling ---
    fn profile_scope(&self, _name: &'static str) {}

    // --- Actions ---
    fn actions_priority_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
    ) -> Result<Vec<Offer>, Error>;

    fn actions_apply_priority_offer(&self, state: &mut State, catalog: &Catalog, actor: &SeatId, context: PriorityContext, offer: &Offer, selection: &Selection) -> Result<ActionOutcome, Error>;

    fn actions_quote_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;

    fn actions_resolution_mana_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &ResolutionManaRequest,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;

    fn actions_quote_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;

    fn actions_quote_reflexive_trigger_targets(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;

    fn actions_bound_mode_parts_for_entry<'a>(
        &self,
        ability: &'a AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<BoundModePart>, Error>;

    fn actions_validate_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
    ) -> Result<(), Error>;

    fn actions_validate_stack_declaration_with_x(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        ability: &AbilityDefinition,
        x: Option<u32>,
    ) -> Result<(), Error>;

    fn actions_validate_reflexive_stack_declaration(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<(), Error>;

    fn actions_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
    ) -> Result<Option<Vec<ChoiceSlot>>, Error>;

    fn actions_reflexive_trigger_target_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> Result<Option<Vec<ChoiceSlot>>, Error>;

    fn actions_announced_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        ability: &AbilityDefinition,
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error>;

    fn actions_announced_reflexive_trigger_declaration(
        &self,
        state: &State,
        catalog: &Catalog,
        trigger: &Trigger,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
        selection: &Selection,
    ) -> Result<DeclaredTriggerTargets, Error>;

    fn actions_spell_default_destination(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Zone, Error>;

    fn actions_open_ward_payment(
        &self,
        state: &State,
        catalog: &Catalog,
        request: &WardPaymentRequest,
    ) -> Result<Option<Offer>, Error>;

    fn actions_submit_ward_payment(&self, state: &mut State, catalog: &Catalog, request: &WardPaymentRequest, selection: &Selection) -> Result<WardResolutionOutcome, Error>;

    fn actions_prepare_ward_triggers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        targets: &[Target],
    ) -> Result<Vec<PreparedWard>, Error>;

    fn actions_uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn actions_uses_native_mana_receipts(&self, state: &State) -> bool;
    fn actions_paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool;
    fn actions_sealed_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool;
    fn actions_can_ignore_ordinary_mana(&self, state: &State, catalog: &Catalog, actor: SeatId, offer: &Offer) -> Result<bool, Error>;
    fn actions_validate_cast_method_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_validate_paid_activation_price(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_validate_paid_ninjutsu_return(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_validate_paid_splice(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_validate_printed_symbol_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_is_disguised_spell(&self, state: &State, entry: &StackEntry) -> bool;
    fn actions_disguise_spell_ability(&self, id: &str) -> Option<AbilityDefinition>;
    fn actions_disguise_spell_program(&self, catalog: &Catalog, entry: &StackEntry) -> Option<ProgramRef>;
    fn actions_disguise_reveal_current(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn actions_disguise_reveal_eliminated(&self, state: &mut State, seats: Option<&[SeatId]>) -> Result<(), Error>;
    fn actions_graveyard_flashback_expire(&self, state: &mut State) -> Result<(), Error>;
    fn actions_graveyard_flashback_disclosed_modes(&self, catalog: &Catalog, entry: &StackEntry) -> Vec<np_rules_state_data::state::ModeId>;
    fn actions_prepared_cast_has_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, paid: &PaidCostReceipt) -> bool;
    fn actions_validate_paid_action_receipts(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, source_damage: bool) -> Result<(), Error>;
    fn actions_bound_group(&self, groups: &[DeclaredTargetGroup], targets: &[Target], group: np_card_program::artifacts::action_targets::TargetGroupId) -> Result<Vec<Target>, Error>;
    fn actions_commit_land_play(&self, state: &mut State, catalog: &Catalog, context: PriorityContext, announcement: &np_rules_state_data::actions::land_entry::LandAnnouncement, draft: ZoneDraft) -> Result<EventKind, Error>;
    fn actions_sneak_resolution_options(&self, state: &State, entry: &StackEntry, source: ObjectRef) -> Result<ZoneOptions, Error>;
    fn actions_disguise_spell_program_for_entry(&self, catalog: &Catalog, entry: &StackEntry) -> Option<ProgramRef>;
    fn actions_validate_stack_entry_paid_cost(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition) -> Result<(), Error>;
    fn actions_validate_ward_payment_request(&self, state: &State, catalog: &Catalog, request: &WardPaymentRequest, entry: &StackEntry) -> Result<(), Error>;

    // --- Attachments ---
    fn attachments_prepare_aura_entry(&self, state: &State, catalog: &Catalog, enchant: &np_card_program::artifacts::attachment::AuraEnchant, source: ObjectRef, controller: SeatId, entry: AuraEntry) -> Result<AuraEntryProgress, Error>;

    fn attachments_bestowed_enchant(&self, catalog: &Catalog, card: &np_rules_state_data::state::Card) -> Option<np_card_program::artifacts::attachment::AuraEnchant>;

    // --- Combat ---
    fn combat_reconcile_after_departure(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn combat_damage_stage_facts(&self, state: &State) -> Option<DamageStageFacts>;
    fn combat_in_first_strike_step(&self, state: &State) -> bool;
    fn combat_has_attackers(&self, state: &State) -> bool;
    fn combat_has_second_damage_step(&self, state: &State) -> bool;
    fn combat_defenders(&self, state: &State) -> Vec<SeatId>;
    fn combat_begin_with_receipt_and_taxes(&self, catalog: &Catalog, state: &mut State, step_event: EventId) -> Result<(), Error>;
    fn combat_begin_damage_step(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn combat_end(&self, state: &mut State) -> Result<(), Error>;
    fn combat_automatic_damage(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Option<Vec<np_rules_state_data::combat::damage::DamageAssignment>>, Error>;
    fn combat_pending_damage_actor(&self, state: &State) -> Option<SeatId>;
    fn combat_damage_proposals(&self, catalog: &Catalog, state: &State) -> Result<Vec<DamageProposal>, Error>;
    fn combat_attacker_offers(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<CombatAttackOption>, Error>;
    fn combat_blocker_offers(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<CombatBlockOption>, Error>;
    fn combat_declare_attackers(&self, catalog: &Catalog, state: &mut State, actor: SeatId, attackers: &[np_rules_state_data::combat::AttackAssignment]) -> Result<(), Error>;
    fn combat_declare_blockers(&self, catalog: &Catalog, state: &mut State, actor: SeatId, blockers: &[np_rules_state_data::combat::BlockAssignment]) -> Result<(), Error>;
    fn combat_assign_damage(&self, catalog: &Catalog, state: &mut State, actor: SeatId, assignments: &[np_rules_state_data::combat::damage::DamageAssignment]) -> Result<(), Error>;
    fn combat_offer(&self, state: &State, catalog: &Catalog, prompt: &CombatPrompt, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn combat_submit(&self, catalog: &Catalog, state: &mut State, actor: SeatId, prompt: CombatPrompt, selection: &Selection) -> Result<(), Error>;
    fn combat_publish_blocking_outcome(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn combat_finish_damage_step_with_receipt(&self, state: &mut State, receipts: Vec<EventId>) -> Result<Option<EventId>, Error>;
    fn combat_validate_checkpoint(&self, catalog: &Catalog, state: &State) -> Result<(), Error>;
    fn combat_enlist_validate_restored(&self, catalog: &Catalog, state: &State) -> Result<(), Error>;

    // --- Effects ---
    fn effects_validate_continuation(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<(), Error>;
    fn effects_continuation_actor(&self, cont: &EffectContinuation) -> SeatId;
    fn effects_resolve_next_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error>;
    fn effects_resume_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, cont: EffectContinuation, selection: &Selection, grant: NativeDecisionReceipt) -> Result<EffectProgress, Error>;
    fn effects_optional_effect_body<'a>(&self, catalog: &'a Catalog, cont: &EffectContinuation, entry: &StackEntry) -> Option<&'a [Operation]>;
    fn effects_authorized_library_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt>, Error>;
    fn effects_authorized_private_prompt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn effects_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt>;
    fn effects_held_zone_choice<'a>(&self, cont: &'a EffectContinuation) -> Option<&'a ZoneChoice>;
    fn effects_bounded_hand_cast_request(&self, cont: &EffectContinuation) -> Option<BoundedHandCastInfo>;
    fn effects_resolution_mana_request(&self, cont: &EffectContinuation) -> Option<ResolutionManaRequest>;
    fn effects_pending_child_cast_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<Vec<Offer>, Error>;
    fn effects_quote_pending_child_cast(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation, offer: &Offer, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn effects_reconcile_linked_exile_departures(&self, catalog: &Catalog, state: &mut State, actor: Option<SeatId>) -> Result<LinkedReturnOutcome, Error>;
    fn effects_reconcile_earthbend_returns(&self, catalog: &Catalog, state: &mut State, actor: Option<SeatId>) -> Result<EarthbendReturnOutcome, Error>;
    fn effects_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn effects_day_night_advance(&self, state: &mut State, catalog: &Catalog, beginning: EventId, prior_number: u64, prior_active: SeatId) -> Result<(), Error>;
    fn effects_expire_end_of_turn_control(&self, state: &mut State) -> Result<bool, Error>;
    fn effects_untap_turn_attackers(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn effects_spell_names_begin_resolution(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn effects_spell_names_finish_resolution(&self, state: &mut State, entry: &StackEntry) -> Result<(), Error>;
    fn effects_capture_departing_artifacts(&self, state: &mut State, catalog: &Catalog, seats: &[SeatId]) -> Result<std::collections::BTreeMap<SeatId, u32>, Error>;
    fn effects_split_second_granted_active(&self, state: &State, catalog: &Catalog) -> bool;
    fn effects_authorize_stack_counter_target(&self, state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId) -> Result<(), Error>;
    fn effects_authorize_context_stack_counter_target(&self, state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId) -> Result<(), Error>;
    fn effects_validate_resolution_targets(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn effects_validate_previous_result(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn effects_legal_single_change(&self, state: &State, catalog: &Catalog, entry: &StackEntry, target: Target) -> Result<bool, Error>;
    fn effects_legal_stack_single_change(&self, state: &State, catalog: &Catalog, entry: &StackEntry, target: Target) -> Result<bool, Error>;
    fn effects_reflexive_trigger_parts<'a>(&self, body: &'a [Operation]) -> (Option<&'a [Operation]>, &'a [TargetRequirement], &'a [TargetGroup]);
    fn effects_validate_replacements(&self, state: &State, catalog: &Catalog, entry: &StackEntry, replacements: &[Target]) -> Result<Vec<DeclaredTargetGroup>, Error>;
    fn effects_temporary_activation_validate_activation(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn effects_temporary_activation_validate_journal(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn effects_temporary_activation_publish_copy(&self, catalog: &Catalog, state: &mut State, original: StackId, copy: StackId) -> Result<(), Error>;
    fn effects_temporary_activation_definition(&self, catalog: &Catalog, id: &str) -> Option<AbilityDefinition>;
    fn effects_granted_definition(&self, catalog: &Catalog, entry: &StackEntry) -> Option<AbilityDefinition>;
    fn effects_paid_verse_limit(&self, state: &State, entry: &StackEntry) -> Result<u16, Error>;
    fn effects_terminal_source_arrival(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<ZoneArrival>, Error>;
    fn effects_uses_trigger_context(&self, ability: &AbilityDefinition) -> bool;
    fn effects_bounded_hand_cast_disclosed_equipped_parent(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, cause: Option<EventId>) -> bool;
    fn effects_cipher_disclosed_origin(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool;
    fn effects_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn effects_venture_wizard_disclosed_copy(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool;
    fn effects_is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool;

    // --- Events ---
    fn events_emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, Error>;
    fn events_emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, Error>;
    fn events_commit_opening_draw(&self, state: &mut State, catalog: &Catalog, seat: SeatId, reason: OpeningDrawReason) -> Result<DrawResult, Error>;
    fn events_publish_committed_draw(&self, state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode) -> Result<(), Error>;
    fn events_publish_step(&self, state: &mut State, catalog: &Catalog, number: u64, active: SeatId, step: Step) -> Result<EventId, Error>;
    fn events_publish_action_event(&self, state: &mut State, catalog: &Catalog, event: EventKind) -> Result<EventId, Error>;
    fn events_capture_elimination_departures(&self, state: &State, catalog: &Catalog, seats: &[SeatId]) -> Result<EliminationDeparturePlan, Error>;
    fn events_publish_elimination_departures(&self, state: &mut State, catalog: &Catalog, plan: EliminationDeparturePlan, actual: &[(ObjectRef, ObjectRef)], eliminated: &[(SeatId, EventId)]) -> Result<(), Error>;
    fn events_reveal_foretold_cards(&self, state: &mut State, seats: Option<&[SeatId]>) -> Result<(), Error>;
    fn events_initiative_departed(&self, state: &mut State, catalog: &Catalog, event: EventId, active_before: SeatId, next: Option<SeatId>) -> Result<(), Error>;
    fn events_waiting_triggers_for_source<'a>(&self, state: &'a State, source: ObjectRef) -> Vec<&'a Trigger>;
    fn events_enqueue_state_trigger(&self, state: &mut State, spec: TriggerSpec, cause: EventId) -> Result<bool, Error>;
    fn events_state_condition_holds(&self, state: &State, catalog: &Catalog, sub: &np_card_program::event_spec::Subscription, ctx: MatchContext) -> Result<bool, Error>;
    fn events_validate_paid_counter_removal(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_validate_payer_cost(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_validate_selected_tap_payment(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_validate_random_spell_discard(&self, state: &State, spell: ObjectRef, payer: SeatId, ability: &str, cast: EventId) -> Result<(), Error>;
    fn events_revealed_payment_verify(&self, state: &State, paid: &PaidCostReceipt) -> Result<(), Error>;
    fn events_attack_target_limit(&self, state: &State, seat: SeatId, cause: EventId) -> Result<u16, Error>;
    fn events_counter_name(&self, counter: &CounterKind) -> String;
    fn events_paid_departure(&self, state: &State, event: EventId, object: ObjectRef) -> bool;
    fn events_paid_selected_departure(&self, state: &State, event: EventId, objects: &[ObjectRef]) -> bool;
    fn events_equipped_phasing_activation(&self, state: &State, entry: &StackEntry) -> Option<(EventId, ObjectRef)>;
    fn events_publish_committed_crime(&self, state: &mut State, catalog: &Catalog, placement: EventId) -> Result<(), Error>;
    fn events_publish_ward_triggers(&self, state: &mut State, cause: EventId, source_stack: StackId, controller: SeatId, wards: Vec<PreparedWard>) -> Result<(), Error>;
    fn events_ward_receipt(&self, state: &State, trigger: &Trigger) -> Option<np_rules_state_data::actions::WardPaymentCost>;
    fn events_initiative_is_authored_take(&self, catalog: &Catalog, id: Option<&str>) -> bool;
    fn events_publish_attack_declaration(&self, state: &mut State, catalog: &Catalog) -> Result<(), Error>;
    fn events_publish_combat_damage_observers(&self, state: &mut State, catalog: &Catalog, receipt: EventId) -> Result<(), Error>;
    fn events_publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<(), Error>;
    fn events_publish_face_up_exile_with_duration(&self, state: &mut State, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>, price: np_rules_state_data::state::PermittedPlayPrice, duration: np_rules_state_data::state::PlayPermissionDuration) -> Result<FaceUpExileProof, Error>;
    fn events_attached_untap_prohibited(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error>;
    fn events_effective_draw_amount(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<u32, Error>;
    fn events_prepare_resolved_counters(&self, state: &mut State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<ZoneDraft, Error>;
    fn events_prepare_draw_one(&self, state: &mut State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>) -> Result<DrawProgress, Error>;
    fn events_commit_draw_with_miracle_window(&self, state: &mut State, catalog: &Catalog, seat: SeatId, draft: Option<ZoneDraft>, cause: Option<EventId>) -> Result<DrawWithReplacementResult, Error>;
    fn events_commit_combat_damage(&self, state: &mut State, catalog: &Catalog, draft: DamageDraft) -> Result<Vec<EventId>, Error>;
    fn events_commit_stack_spell_zone(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, draft: ZoneDraft, attachment: Option<(&np_card_program::artifacts::attachment::AuraEnchant, PreparedAuraAttachment)>) -> Result<ZoneArrival, Error>;
    fn events_move_stack_spell_zone_positioned(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, proposal: ZoneProposal, position: Option<np_rules_state_data::state::LibraryPosition>) -> Result<ZoneArrival, Error>;
    fn events_move_zones(&self, state: &mut State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<Vec<ZoneArrival>, Error>;
    fn events_commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: std::collections::BTreeMap<ObjectRef, bool>) -> Result<Vec<ZoneArrival>, Error>;
    fn events_prepare_resolved_counters_unused(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, counter: CounterKind, amount: u32) -> Result<ZoneProgress, Error>;
    fn events_commit_counters(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<(), Error>;
    fn events_retarget_controller_witness(&self, state: &State, event: EventId, object: ObjectRef, seat: SeatId) -> bool;
    fn events_prepare_zone_with_options(&self, state: &mut State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, Error>;
    fn events_resume_zone_change(&self, state: &mut State, catalog: &Catalog, cont: ZoneContinuation, answer: ZoneSelection) -> Result<ZoneProgress, Error>;
    fn events_commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, Error>;
    fn events_prepare_damage(&self, state: &mut State, catalog: &Catalog, proposals: Vec<DamageProposal>) -> Result<DamageProgress, Error>;
    fn events_resume_damage(&self, state: &mut State, catalog: &Catalog, cont: DamageContinuation, selected: ReplacementSelection) -> Result<DamageProgress, Error>;
    fn events_commit_damage(&self, state: &mut State, catalog: &Catalog, draft: DamageDraft) -> Result<Option<EventId>, Error>;
    fn events_next_triggers(&self, state: &mut State, catalog: &Catalog) -> Result<TriggerProgress, Error>;
    fn events_order_triggers(&self, state: &mut State, catalog: &Catalog, order: TriggerOrder, chosen: Vec<TriggerId>) -> Result<Vec<Trigger>, Error>;
    fn events_has_waiting_triggers(&self, state: &State) -> bool;
    fn events_intervening_condition_holds(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn events_validate_trigger_order(&self, state: &State, catalog: &Catalog, order: &TriggerOrder) -> Result<(), Error>;
    fn events_validate_trigger_receipt(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), Error>;
    fn events_validate_waiting_trigger_receipts(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn events_validate_damage_continuation(&self, state: &State, catalog: &Catalog, cont: &DamageContinuation) -> Result<(), Error>;
    fn events_expire_damage_modifiers(&self, state: &mut State, turn_number: u64) -> Result<(), Error>;
    fn events_expire_death_exile_marks(&self, state: &mut State, turn_seq: u64) -> Result<(), Error>;
    fn events_expire_life_gain_prohibitions(&self, state: &mut State) -> Result<(), Error>;
    fn events_expire_regeneration_shields(&self, state: &mut State) -> Result<(), Error>;
    fn events_commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: np_rules_state_data::events::CommittedTapCause) -> Result<(), Error>;
    fn events_move_stack_spell_zone(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, proposal: ZoneProposal) -> Result<ZoneArrival, Error>;
    fn events_resolve_disguised_spell(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, proposal: ZoneProposal) -> Result<ZoneArrival, Error>;
    fn events_granted_turn_loss_firing(&self, state: &State, entry: &StackEntry) -> bool;
    fn events_initiative_is_program(&self, catalog: &Catalog, card: &str, ability: Option<&str>) -> bool;
    fn events_initiative_validate_stack(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_player_speed_is_inherent_program(&self, program: &ProgramRef) -> bool;
    fn events_player_speed_is_inherent_trigger(&self, trigger: &Trigger) -> bool;
    fn events_player_speed_resolve_increase(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_player_speed_validate_stack(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn events_subscriptions_reconcile(&self, state: &mut State, catalog: &Catalog) -> Result<(), Error>;
    fn events_event_scope(&self, event: &Event) -> EventScope;
    fn events_hand_change_owner(&self, state: &State, event: EventId) -> Option<SeatId>;

    // --- Layers ---
    fn layers_current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn layers_hand_limit(&self, state: &State, catalog: &Catalog, seat: SeatId) -> Result<HandLimit, Error>;
    fn layers_public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &np_card_program::artifacts::quantity::PublicCondition, ctx: MatchContext, subject: Option<ObjectRef>) -> Result<bool, Error>;
    fn layers_matches(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, object: ObjectRef, ctx: MatchContext) -> Result<bool, Error>;
    fn layers_select_battlefield(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, ctx: MatchContext) -> Result<Vec<ObjectRef>, Error>;
    fn layers_active_source_abilities(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<ActiveAbilitiesSnapshot>, Error>;
    fn layers_expire_end_of_combat(&self, state: &mut State) -> Result<(), Error>;
    fn layers_expire_end_of_turn(&self, state: &mut State) -> Result<(), Error>;
    fn layers_expire_on_recipient_controller_untap(&self, state: &mut State, active: SeatId) -> Result<(), Error>;
    fn layers_expire_on_turn_advance(&self, state: &mut State) -> Result<(), Error>;
    fn layers_expire_on_upkeep(&self, state: &mut State) -> Result<(), Error>;
    fn layers_printed_mana_value_for_face(&self, card: &CardDefinition, face: np_rules_state_data::state::FaceState, zone: Zone) -> u32;

    // --- SBA ---
    fn sba_prepare(&self, catalog: &Catalog, state: &State, apnap: &[SeatId]) -> Result<SbaProgress, Error>;
    fn sba_commit(&self, catalog: &Catalog, state: &mut State, plan: SbaPlan) -> Result<SbaCommit, Error>;
    fn sba_choice<'a>(&self, catalog: &Catalog, state: &State, cont: &'a SbaContinuation) -> Result<SbaChoice, Error>;
    fn sba_destruction_choice(&self, catalog: &Catalog, state: &State, cont: &SbaDestructionContinuation) -> Result<DestructionChoice, Error>;
    fn sba_resume(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], cont: SbaContinuation, selection: SbaSelection) -> Result<SbaProgress, Error>;
    fn sba_resume_destruction(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], cont: SbaDestructionContinuation, selection: DestructionSelection) -> Result<SbaProgress, Error>;
    fn sba_complete_commander_zone(&self, catalog: &Catalog, state: &mut State, apnap: &[SeatId], decision: CommanderZoneDecision, move_to_command: bool) -> Result<SbaCommit, Error>;
    fn sba_validate_continuation(&self, catalog: &Catalog, state: &State, cont: &SbaContinuation) -> Result<(), Error>;
    fn sba_validate_destruction_continuation(&self, catalog: &Catalog, state: &State, cont: &SbaDestructionContinuation) -> Result<(), Error>;

    // --- State mutations & complex queries ---
    fn state_advance_revision(&self, state: &mut State) -> Result<u64, Error>;
    fn state_bottom_hand(&self, state: &mut State, seat: SeatId, cards: &[ObjectRef]) -> Result<(), Error>;
    fn state_return_hand_to_library(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;
    fn state_shuffle_library(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;
    fn state_clear_mana(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;
    fn state_clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;
    fn state_begin_player_turn(&self, state: &mut State, active: SeatId) -> Result<(), Error>;
    fn state_begin_player_upkeep(&self, state: &mut State, active: SeatId, number: u64, occurrence: u64) -> Result<(), Error>;
    fn state_expire_play_permissions_after_upkeep(&self, state: &mut State, active: SeatId, own_turn: u64);
    fn state_expire_play_permissions_at_upkeep(&self, state: &mut State, active: SeatId, own_turn: u64);
    fn state_expire_play_permissions_at_cleanup(&self, state: &mut State, active: SeatId, own_turn: u64);
    fn state_consume_next_untap_skip(&self, state: &mut State, object: ObjectRef) -> Result<bool, Error>;
    fn state_retain_and_check_untap_source_locks(&self, state: &mut State, object: ObjectRef) -> Result<bool, Error>;
    fn state_expire_actor_untap(&self, state: &mut State, active: SeatId) -> Vec<ObjectRef>;
    fn state_set_tapped(&self, state: &mut State, object: ObjectRef, tapped: bool) -> Result<(), Error>;
    fn state_end_bestow_on_stack(&self, state: &mut State, source: ObjectRef) -> Result<(), Error>;
    fn state_record_ability_resolution(&self, state: &mut State, source: ObjectRef, ability: &str);
    fn state_next_cast_is_uncounterable(&self, state: &State, entry: &StackEntry) -> bool;
    fn state_mark_exile_designation(&self, state: &mut State, owner: SeatId, object: ObjectRef, kind: np_rules_state_data::state::ExileDesignationKind) -> Result<(), Error>;
    fn state_bank_play_permissions(&self, state: &mut State, proof: &FaceUpExileProof) -> Result<(), Error>;
    fn state_cleanup_end_of_turn(&self, state: &mut State) -> Result<(), Error>;
    fn state_has_stun_counter(&self, state: &State, object: ObjectRef) -> bool;
    fn state_synthetic_token_exists(&self, state: &State, object: ObjectRef) -> bool;
    fn state_exile_designation(&self, state: &State, object: ObjectRef) -> Option<np_rules_state_data::state::ExileDesignation>;
    fn state_effective_first_player_draws(&self, state: &State) -> bool;
    fn state_draw(&self, state: &mut State, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, Error>;
    fn state_reconcile_soulbond(&self, state: &mut State, catalog: &Catalog) -> Result<(), Error>;
    fn state_recognized_incarnation(&self, state: &State, object: ObjectRef) -> bool;
    fn state_object_lki(&self, state: &State, object: ObjectRef) -> Result<np_rules_state_data::state::ObjectLki, Error>;
    fn state_eliminate_player(&self, state: &mut State, seat: SeatId, event: EventId) -> Result<(), Error>;
    fn state_eliminate_many(&self, state: &mut State, seats: &[SeatId]) -> Result<Vec<(ObjectRef, ObjectRef)>, Error>;
    fn state_monarch_on_elimination(&self, state: &mut State, seats: &[SeatId], next: Option<SeatId>) -> Result<(), Error>;
    fn state_initiative(&self, state: &State) -> Option<SeatId>;
    fn state_set_result(&self, state: &mut State, result: np_rules_state_data::state::GameResult);
    fn state_record_distinct_trigger_mode(&self, state: &mut State, source: ObjectRef, ability_id: &str, mode: np_rules_state_data::state::ModeId);
    fn state_create_copy_of_object(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, zone: Zone, tapped: bool, token: Option<np_rules_state_data::state::SyntheticTokenForm>) -> Result<ObjectRef, Error>;
    fn state_install_bestowed_form(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<(), Error>;

    // --- Sibling unextracted scheduler flow modules ---
    fn flow_cascade_is_program(&self, program: &ProgramRef) -> bool;
    fn flow_cascade_is_trigger(&self, trigger: &Trigger) -> bool;
    fn flow_cascade_decision_offers(&self, state: &State, catalog: &Catalog, parent: StackId, scan: EventId, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_cascade_resolve(&self, catalog: &Catalog, state: &mut State, entry: &StackEntry) -> Result<Work, Error>;
    fn flow_cascade_respond(&self, state: &mut State, catalog: &Catalog, parent: StackId, scan: EventId, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_cascade_payment_quote(&self, state: &State, catalog: &Catalog, parent: StackId, scan: EventId, actor: SeatId, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn flow_cascade_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn flow_cascade_validate_stack(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;

    fn flow_child_cast_accepted(&self, state: &State, entry: &StackEntry, grant: &NativeDecisionReceipt) -> bool;
    fn flow_copied_choices_to_copy(&self, catalog: &Catalog, state: &State, original: &StackEntry, controller: SeatId, replacements: Option<&[Target]>) -> Result<Option<(EventId, Choices)>, Error>;
    fn flow_child_cast_is_parent(&self, state: &State, entry: &StackEntry) -> bool;
    fn flow_child_cast_is_cipher_child(&self, state: &State, child: &StackEntry) -> bool;
    fn flow_child_cast_is_closed_cohort_parent(&self, state: &State, parent: &StackEntry) -> bool;
    fn flow_child_quote_permits_placement(&self, state: &State, quote: &np_rules_state_data::scheduler::child_cast::ChildQuote, object: &np_rules_state_data::scheduler::types::StackObject, declaration: &np_rules_state_data::artifacts::cost::CostDeclaration) -> bool;
    fn flow_child_cast_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn flow_child_cast_quote_declared(&self, state: &State, catalog: &Catalog, parent: &StackEntry, request: ChildRequest, prefix: &Selection) -> Result<PaymentQuote, Error>;

    fn flow_copied_choices_announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32>;
    fn flow_copied_choices_recorded_x(&self, state: &State, stack: StackId) -> Option<u32>;
    fn flow_copied_choices_has_original(&self, state: &State, stack: StackId) -> bool;
    fn flow_copied_choices_stored_copy<'a>(&self, state: &'a State, stack: StackId) -> Option<&'a Event>;
    fn flow_copied_choices_valid_original(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn flow_copied_choices_checked<'a>(&self, catalog: &Catalog, state: &'a State, entry: &StackEntry, arrival: Option<&ZoneArrival>) -> Option<(EventId, &'a Choices)>;
    fn flow_copied_choices_from_paid(&self, catalog: &Catalog, paid: &PaidCostReceipt) -> Choices;

    fn flow_departed_turns_retire(&self, state: &mut State, owner: SeatId, elimination: EventId) -> Result<(), Error>;
    fn flow_departed_turns_visit(&self, state: &mut State, owner: SeatId, extra: Option<(TurnEntryId, EventId)>, next_normal: Option<SeatId>) -> Result<(), Error>;

    fn flow_entry_decode_zone_choice(&self, choice: &ZoneChoice, reply: &Selection) -> Result<ZoneSelection, Error>;
    fn flow_entry_authorized_prompt<'a>(&self, frame: &'a EntryFrame, catalog: &Catalog, state: &'a State, viewer: SeatId) -> Result<Option<(np_rules_state_data::wire::OfferId, &'a ZoneChoice)>, Error>;
    fn flow_effect_decision_offers(&self, state: &State, catalog: &Catalog, entry: &StackEntry, cont: &EffectContinuation) -> Result<Vec<Offer>, Error>;
    fn flow_miracle_reveal_offers(&self, frame: &MiracleReveal, state: &State, catalog: &Catalog, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_entry_offers(&self, frame: &EntryFrame, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_opening_validate_bottom(&self, state: &State, actor: SeatId) -> Result<(), Error>;

    fn flow_mana_retention_begin(&self, catalog: &Catalog, state: &mut State, resume: ManaRetentionResume) -> Result<Work, Error>;
    fn flow_mana_retention_offers(&self, catalog: &Catalog, state: &State, seat: SeatId, request: &BoundaryChoice) -> Result<Vec<Offer>, Error>;
    fn flow_mana_retention_respond(&self, catalog: &Catalog, state: &mut State, seat: SeatId, request: BoundaryChoice, selection: &Selection) -> Result<Work, Error>;

    fn flow_miracle_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn flow_miracle_is_permission(&self, ability: &AbilityDefinition) -> bool;
    fn flow_miracle_disclosed_origin(&self, catalog: &Catalog, state: &State, entry: &StackEntry, source: ObjectRef) -> bool;
    fn flow_miracle_request(&self, state: &State, catalog: &Catalog, actor: SeatId, draw: EventId) -> Option<MiracleReveal>;
    fn flow_miracle_cast_offers(&self, state: &State, catalog: &Catalog, parent: StackId, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_miracle_resolve(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<Work, Error>;
    fn flow_miracle_respond_reveal(&self, frame: MiracleReveal, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &Selection) -> Result<(), Error>;
    fn flow_miracle_cast_respond(&self, state: &mut State, catalog: &Catalog, parent: StackId, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_miracle_quote(&self, state: &State, catalog: &Catalog, parent: StackId, actor: SeatId, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn flow_miracle_validate_stack(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;

    fn flow_opening_validate_round_history(&self, state: &State) -> Result<(), Error>;
    fn flow_opening_mulligan_penalty(&self, state: &State, seat: SeatId) -> Result<usize, Error>;
    fn flow_opening_bottom_timing(&self, state: &State) -> MulliganBottomTiming;
    fn flow_opening_validate_objects(&self, state: &State, actor: SeatId, chosen: &[ObjectRef]) -> Result<(), Error>;
    fn flow_opening_mulligan_reason_slot(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Option<ChoiceSlot>, Error>;
    fn flow_opening_redraw_commit(&self, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &Selection) -> Result<(), Error>;
    fn flow_opening_redraw_offer_slot(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Option<ChoiceSlot>, Error>;
    fn flow_opening_redraw_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;

    fn flow_phase_in_inserted_beginning(&self, state: &State) -> bool;
    fn flow_phase_should_untap_turn_attackers(&self, state: &State) -> bool;
    fn flow_phase_advance_inserted_beginning(&self, state: &mut State, catalog: &Catalog, step: Step) -> Result<Option<Step>, Error>;
    fn flow_phase_advance_inserted_extra_combat(&self, state: &mut State, step: Step) -> Result<Option<Step>, Error>;
    fn flow_phase_after_skipped_combat(&self, state: &mut State, player: SeatId, number: u64) -> Result<Step, Error>;
    fn flow_phase_clear_extra_combats_at_cleanup(&self, state: &mut State) -> Result<(), Error>;
    fn flow_phase_validate_restored_beginning(&self, catalog: &Catalog, state: &State) -> Result<(), Error>;
    fn flow_phase_validate_restored_extra_combats(&self, catalog: &Catalog, state: &State) -> Result<(), Error>;

    fn flow_runestone_is_room(&self, catalog: &Catalog, parent: &StackEntry) -> bool;
    fn flow_runestone_disclosed_copy(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool;
    fn flow_runestone_begin(&self, state: &mut State, catalog: &Catalog, parent: &StackEntry) -> Result<Work, Error>;
    fn flow_runestone_offers(&self, state: &State, catalog: &Catalog, window: &RunestoneWindow, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_runestone_respond(&self, state: &mut State, catalog: &Catalog, window: RunestoneWindow, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_runestone_quote_payment(&self, state: &State, catalog: &Catalog, window: &RunestoneWindow, offer: &Offer, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn flow_runestone_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;

    fn flow_siege_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn flow_siege_offers(&self, state: &State, catalog: &Catalog, decision: &SiegeDefeatDecision, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_siege_resolve(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<Work, Error>;
    fn flow_siege_respond(&self, state: &mut State, catalog: &Catalog, decision: SiegeDefeatDecision, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_siege_payment_quote(&self, state: &State, catalog: &Catalog, decision: &SiegeDefeatDecision, actor: SeatId, prefix: &Selection) -> Result<PaymentQuote, Error>;

    fn flow_suspend_is_entry(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn flow_suspend_is_permission(&self, ability: &AbilityDefinition) -> bool;
    fn flow_suspend_decision_offers(&self, state: &State, catalog: &Catalog, parent: StackId, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_suspend_resolve(&self, catalog: &Catalog, state: &mut State, entry: &StackEntry) -> Result<Work, Error>;
    fn flow_suspend_respond(&self, state: &mut State, catalog: &Catalog, parent: StackId, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_suspend_payment_quote(&self, state: &State, catalog: &Catalog, parent: StackId, actor: SeatId, prefix: &Selection) -> Result<PaymentQuote, Error>;

    fn flow_top_library_plan(&self, catalog: &Catalog, entry: &StackEntry) -> Option<TopLibraryCast>;
    fn flow_top_library_is_ripple(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn flow_top_library_disclosed_ripple_copy(&self, state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef) -> bool;
    fn flow_top_library_begin(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: TopLibraryCast) -> Result<Work, Error>;
    fn flow_top_library_offers(&self, state: &State, catalog: &Catalog, window: &TopLibraryCastWindow, actor: SeatId) -> Result<Vec<Offer>, Error>;
    fn flow_top_library_respond(&self, state: &mut State, catalog: &Catalog, window: TopLibraryCastWindow, offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt) -> Result<Work, Error>;
    fn flow_top_library_quote_payment(&self, state: &State, catalog: &Catalog, window: &TopLibraryCastWindow, offer: &Offer, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn flow_top_library_validate_history(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;

    fn flow_turn_directed_from(&self, state: &State, anchor: SeatId, include_anchor: bool) -> Vec<SeatId>;
    fn flow_turn_following_for_holds(&self, state: &State) -> Result<Option<SeatId>, Error>;
    fn flow_turn_apply_additional_land_plays(&self, catalog: &Catalog, state: &mut State, active: SeatId) -> Result<u32, Error>;
    fn flow_turn_consume_scheduled_boundary_skip(&self, state: &mut State, player: SeatId, boundary: SkippableBoundary, turn_number: u64) -> Result<Option<u64>, Error>;
    fn flow_turn_note_began(&self, state: &mut State, player: SeatId, turn_number: u64);
    fn flow_turn_validate_restored_agenda(&self, catalog: &Catalog, state: &State) -> Result<(), Error>;
    fn flow_turn_validate_step_clock(&self, state: &State) -> Result<(), Error>;
    fn flow_turn_drive_boundary(&self, state: &mut State) -> Result<Option<TurnBoundary>, Error>;
    fn flow_turn_initialize_v6_agenda(&self, state: &mut State) -> Result<(), Error>;
    fn flow_turn_record_entry(&self, state: &mut State, kind: SchedulerEvent) -> Result<EventId, Error>;
    fn flow_turn_successor_step(&self, step: Step) -> Option<Step>;
    fn flow_opening_bottom_next_actor(&self, cohort: &np_rules_state_data::scheduler::opening::BottomCohort) -> Option<SeatId>;
    fn flow_opening_bottom_validate(&self, cohort: &np_rules_state_data::scheduler::opening::BottomCohort, state: &State, actor: SeatId) -> Result<(), Error>;
    fn flow_entry_validate(&self, frame: &EntryFrame, catalog: &Catalog, state: &State, actor: SeatId) -> Result<(), Error>;
    fn flow_entry_from_land(&self, state: &mut State, pending: PendingLandPlay, grant: NativeDecisionReceipt) -> Result<EntryFrame, Error>;
    fn flow_miracle_reveal_validate(&self, frame: &np_rules_state_data::scheduler::miracle::TurnReveal, state: &State, catalog: &Catalog, actor: SeatId) -> Result<(), Error>;
    fn flow_miracle_reveal_respond(&self, request: &MiracleReveal, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &Selection) -> Result<(), Error>;
    fn flow_turn_peek_next_extra(&self, state: &State) -> Option<TurnEntry>;
    fn flow_turn_pop_extra_skipped_by_static(&self, state: &mut State) -> Option<TurnEntry>;
    fn flow_turn_drain_due_cleanups(&self, state: &mut State, step: Step, number: u64, live_seats: &[SeatId]) -> Vec<np_rules_state_data::scheduler::turn_agenda::ScheduledEndCleanupEntry>;
    fn attachments_live_aura_enchant(&self, catalog: &Catalog, card: &CardDefinition, source: &np_rules_state_data::state::Card) -> Option<np_card_program::artifacts::attachment::AuraEnchant>;
    fn events_single_battlefield_arrival_controller(&self, draft: &ZoneDraft, source: ObjectRef, controller: SeatId) -> bool;
    fn flow_turn_retire_scheduled_cleanups_on_elimination(&self, queue: &mut ScheduledEndCleanupQueue, owner: SeatId) -> Vec<u64>;
}

#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: serde_json::Value,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum WardResolutionOutcome {
    Paid(Option<EventId>),
    CounterSpell { target_spell: StackId },
    NoEffect,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection {
    Place,
    Remove,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

pub enum DrawProgress {
    Prohibited,
    Empty,
    Zone(ZoneProgress),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawReplacementOutcome {
    WonEmptyLibrary { winner: SeatId },
    Other,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawWithReplacementResult {
    Draw(DrawResult),
    Replaced(DrawReplacementOutcome),
}

pub struct PendingLandPlay { pub source: ObjectRef, pub raw: Box<dyn Any> }

pub struct ActionOutcome {
    pub stack: Option<np_rules_state_data::scheduler::types::StackObject>,
    pub provisional_cast: Option<crate::scheduler::placement::ProvisionalCast>,
    pub events: Vec<EventKind>,
    pub paid_cost: Option<PaidCostReceipt>,
    pub pending_land: Option<PendingLandPlay>,
    pub note: Option<np_rules_state_data::actions::StackNote>,
    pub wards: Vec<PreparedWard>,
}

pub struct FaceUpExileProof {
    pub arrivals: Vec<ZoneArrival>,
    pub raw: Box<dyn Any>,
}

pub struct DeclaredTriggerTargets {
    pub modes: Vec<np_rules_state_data::state::ModeId>,
    pub targets: Vec<Target>,
    pub target_groups: Vec<DeclaredTargetGroup>,
    pub damage_shares: Vec<np_card_program::artifacts::action_targets::DamageShare>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PreparedWard {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub card: String,
    pub cost: np_rules_state_data::actions::WardPaymentCost,
}

/// Owned projection of a pending bounded-hand-cast request.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BoundedHandCastInfo {
    pub origin: Zone,
    pub limit: u32,
    pub authority: ChildAuthority,
}

/// Opaque attacker offer returned by `combat_attacker_offers`.
pub struct CombatAttackOption(pub Box<dyn std::any::Any>);

/// Opaque blocker offer returned by `combat_blocker_offers`.
pub struct CombatBlockOption(pub Box<dyn std::any::Any>);

/// Opaque elimination departure plan captured before `state_eliminate_many`.
pub struct EliminationDeparturePlan(pub Box<dyn std::any::Any>);

/// Owned projection of bound mode parts returned across the object-safe boundary.
#[derive(Clone, Debug, Default)]
pub struct BoundModePart {
    pub targets: Vec<TargetRequirement>,
    pub target_groups: Vec<TargetGroup>,
}
