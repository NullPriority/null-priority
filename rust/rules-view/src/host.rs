//! Host trait and narrow boundary types decoupling `np-rules-view` from unextracted
//! `np-rules-native` modules (`layers`, `combat`, `events`, `actions`, `scheduler`, `effects`).

use std::collections::BTreeMap;

use np_rules_state_data::artifacts::action_targets::TargetGroupId;
use np_rules_state_data::artifacts::cost::{CostSlotId, ModeId};
use np_rules_state_data::artifacts::library::LibraryInstruction;
use np_rules_state_data::artifacts::object_predicate::ObjectPredicate;
use np_rules_state_data::artifacts::protection::ProtectionQuality;
use np_card_program::permission_spec::static_permissions::StaticActionPermission;
use np_rules_state_data::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CardPrinting, CardType, Catalog, ManaColor,
    ModeDefinition, Operation,
};
use np_rules_state_data::effects::private_selection::PrivateOperand;
use np_rules_state_data::events::event_time_index::EventTimePhase;
use np_rules_state_data::events::subscriptions::DrawFacts;
use np_rules_state_data::events::{Event, EventId, ZoneChoice};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{
    DecisionRole, PriorityEdit, PriorityHoldView, PriorityStatus, ProgramRef, StackEntry,
    StackKind, Step, TurnState,
};
use np_rules_state_data::state::{
    Card, ExileDesignationKind, FaceDownForm, ManaPool, ObjectRef, SeatId, SiegeMode, State,
};
use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Command, Decision, Error, Offer, OfferId, PaymentQuoteRequest,
    Viewer,
};
use np_rule_kernel::priority::window::{HoldStop, SeatStops};
use serde::{Deserialize, Serialize};

/// Pure context passed to `actions::offer_advice`.
#[derive(Clone, Copy, Debug)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    pub fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

/// Advisory summary for an issued action offer.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ActionAdvice {
    pub is_mana: bool,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub mana_cost: Option<(ManaPool, u64)>,
}

/// Declaration slot classification for grouped target / quote rendering.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DeclarationSlot {
    Mode,
    X,
    TargetGroup(TargetGroupId),
    DamageShare {
        group: TargetGroupId,
        occurrence: u16,
    },
    Addon(CostSlotId),
    PriceOption,
}

/// Dynamic domain update returned by payment quote evaluation.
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

/// Opening decision phase indicator.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OpeningDecisionKind {
    Declare,
    Bottom,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
pub struct OpeningDecisionScope {
    pub kind: OpeningDecisionKind,
    pub simultaneous: bool,
    pub round: u32,
    pub penalty: usize,
}

/// Active yield view for priority UI presentation.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct ActiveYieldView(pub serde_json::Value);

/// Predicate matching context.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Timestamp attached to a committed event.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventTimeStamp {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub phase: EventTimePhase,
    pub step: Step,
    pub step_occurrence: u64,
}

/// Visibility scope of a committed event.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventScope {
    Public,
    Seat(SeatId),
    Internal,
}

/// Provenance record for an owner's private draw.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PrivateDrawOccurrence {
    pub event: EventId,
    pub object: ObjectRef,
    pub definition: CardId,
    pub facts: Option<DrawFacts>,
    pub reason: String,
}

/// Borrowed view of an authorized library prompt.
#[derive(Clone, Debug)]
pub struct AuthorizedLibraryPrompt {
    pub owner: SeatId,
    pub instruction: LibraryInstruction,
    pub observed: Vec<ObjectRef>,
}

/// Owned view of an authorized private selection prompt.
#[derive(Clone, Debug)]
pub struct AuthorizedPrivatePrompt {
    pub owner: SeatId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub observed: Vec<ObjectRef>,
}

/// Tomb of Annihilation prompt view (hand selection identity stays hidden).
#[derive(Clone, Debug)]
pub struct TombPrompt {
    pub title: &'static str,
    pub prior: Vec<(SeatId, bool, Option<ObjectRef>)>,
}

/// Active static visibility permission source on the battlefield.
#[derive(Clone, Copy, Debug)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub permission: StaticActionPermission,
}

/// Canonical scheduler slot identifiers used by view/decision/form projection.
pub const MIRACLE_REVEAL_SLOT: &str = "miracle_reveal";
pub const MIRACLE_DECLINE_SLOT: &str = "miracle_decline";
pub const CASCADE_DECLINE_SLOT: &str = "cascade_decline";
pub const SUSPEND_DECLINE_SLOT: &str = "suspend_decline";
pub const LIBRARY_GRAVEYARD_ORDER_SLOT: &str = "library_graveyard_order";
pub const YIELD_LIMIT_SLOTS: [&str; 7] = [
    "yield_expires_turn_sequence",
    "yield_expire_on_stack_change",
    "yield_expire_on_hand_change",
    "yield_expire_on_battlefield_change",
    "yield_stop_phase",
    "yield_stop_step",
    "yield_note",
];

/// Transition summary returned by `BrowserGameHost::submit`.
#[derive(Clone, Debug)]
pub struct SubmitTransition {
    pub revision: u64,
    pub events: Vec<Event>,
}

/// Quoted mana price returned by `BrowserGameHost::quote_payment`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct QuotedPrice {
    pub generic: u64,
    pub colored: [u32; 6],
}

/// Payment quote summary returned by `BrowserGameHost::quote_payment`.
#[derive(Clone, Debug)]
pub struct PaymentQuoteSummary {
    pub can_finish: bool,
    pub next: Vec<ChoiceSlot>,
    pub price: Option<QuotedPrice>,
    pub updates: Vec<QuoteDomainUpdate>,
}

/// Read-only hooks into unextracted `rules-runtime` modules required to build
/// `Observation`, advice, event pages, motion cues, and protocol 3.0 forms.
pub trait ViewHost {
    // --- Scheduler ---
    fn decision_role(&self, state: &State, viewer: SeatId) -> Result<Option<DecisionRole>, Error>;
    fn opening_decision_scope(
        &self,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<OpeningDecisionScope>, Error>;
    fn library_prompt<'a>(
        &self,
        catalog: &Catalog,
        state: &'a State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, AuthorizedLibraryPrompt)>, Error>;
    fn private_selection_prompt(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, AuthorizedPrivatePrompt)>, Error>;
    fn entry_prompt<'a>(
        &self,
        catalog: &Catalog,
        state: &'a State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, &'a ZoneChoice)>, Error>;
    fn tomb_prompt(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<TombPrompt>, Error>;
    fn priority_pass_count(&self, state: &State) -> usize;
    fn turn<'a>(&self, state: &'a State) -> &'a TurnState;
    fn priority_auto_pass_empty(&self, state: &State) -> bool;
    fn active_yield_for_seat(&self, state: &State, seat: SeatId) -> Option<ActiveYieldView>;
    fn manual_active_main(&self, state: &State, seat: SeatId) -> bool;
    fn decision_owner(&self, state: &State) -> Option<SeatId>;
    fn miracle_reveal_source(&self, state: &State, viewer: SeatId) -> Option<ObjectRef>;
    fn miracle_public_hand_source(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> bool;
    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn public_stack_card<'a>(
        &self,
        catalog: &'a Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<&'a CardDefinition>;
    fn stack_note<'a>(&self, state: &'a State, entry: &StackEntry, author: SeatId) -> Option<&'a str>;
    fn equivalent_trigger_order(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<Vec<ChoiceValue>>, Error>;
    fn trigger_order_previews(
        &self,
        state: &State,
        viewer: SeatId,
    ) -> Vec<(ChoiceValue, ObjectRef)>;
    fn priority_context(&self, state: &State, actor: SeatId) -> PriorityContext;
    fn optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        state: &State,
        seat: SeatId,
    ) -> Option<(OfferId, &'a [Operation])>;
    fn is_cascade_program(&self, program: &ProgramRef) -> bool;
    fn is_inherent_speed_program(&self, program: &ProgramRef) -> bool;
    fn is_library_remainder_order(&self, slot_id: &str) -> bool;

    // --- Combat ---
    fn public_damage_step(&self, state: &State) -> (u8, bool);
    fn protected_from(
        &self,
        protection: &[ProtectionQuality],
        source_is_creature: bool,
        source_colors: &[ManaColor],
    ) -> Option<bool>;
    fn declaration_slot_id(&self, source: ObjectRef) -> String;
    fn parse_attack_aim_option_id(
        &self,
        id: &str,
    ) -> Option<(ObjectRef, np_rules_state_data::combat::AttackedPermanentKind)>;

    // --- Events ---
    fn event_tail(&self, state: &State) -> EventId;
    fn event_time(&self, state: &State, event: EventId) -> Option<EventTimeStamp>;
    fn event_journal<'a>(&self, state: &'a State) -> &'a [Event];
    fn event_scope(&self, event: &Event) -> EventScope;
    fn owner_draw_occurrence(
        &self,
        state: &State,
        viewer: &Viewer,
        event: EventId,
    ) -> Option<PrivateDrawOccurrence>;
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;
    fn drawn_card_matches(
        &self,
        state: &State,
        owner: SeatId,
        card: ObjectRef,
        event: EventId,
    ) -> bool;

    // --- Actions ---
    fn is_disguised_spell(&self, entry: &StackEntry) -> bool;
    fn offered_modal_branches<'a>(
        &self,
        offer: &'a Offer,
        ability: &'a AbilityDefinition,
    ) -> Vec<&'a ModeDefinition>;
    fn offer_advice(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        offer: &Offer,
    ) -> Result<Option<ActionAdvice>, Error>;
    fn target_index(&self, slot_id: &str) -> Option<usize>;
    fn offers_paid_kicker(&self, offer: &Offer) -> bool;
    fn requires_declaration_quote(&self, offer: &Offer) -> bool;
    fn mode_id(&self, choice: &ChoiceValue) -> Option<ModeId>;
    fn offer_quote_dependencies(&self, offer: &Offer) -> Vec<(String, Vec<String>)>;
    fn declaration_slot(&self, slot: &str) -> Option<DeclarationSlot>;

    // --- Layers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;
    fn active_source_abilities<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<(&'a CardDefinition, Vec<AbilityDefinition>)>, Error>;
    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;
    fn matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<bool, Error>;
    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        query: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        owner: &CardDefinition,
        ability_id: &str,
    ) -> bool;
    fn live_soulbond_partner(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error>;
    fn printed_mana_value(&self, definition: &CardDefinition) -> u32;

    // --- Effects / Permissions ---
    fn public_group_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn visible_library_top_for_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        owner: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Option<ObjectRef>;
    fn is_hand_publicly_visible_to_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        owner: SeatId,
        sources: &[StaticPermissionSource],
    ) -> bool;

    // --- State helpers not yet on `np-rules-state-data` ---
    fn is_prepared(&self, card: &Card) -> bool;
    fn permanent_case_solved(&self, card: &Card) -> bool;
    fn world_supertype_timestamp(&self, card: &Card) -> Option<u64>;
    fn live_programs<'a>(&self, definition: &'a CardDefinition, card: &Card) -> Vec<&'a AbilityDefinition>;
    fn has_library_top_life_play_turn(&self, state: &State, seat: SeatId) -> bool;
    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef>;
    fn departed_life(&self, state: &State, seat: SeatId) -> Option<i32>;
    fn library_candidate<'a>(
        &self,
        state: &'a State,
        owner: SeatId,
        object: ObjectRef,
    ) -> Result<&'a Card, Error>;
    fn library_top_is_revealed(&self, state: &State, object: ObjectRef) -> bool;
    fn library_known_to(&self, state: &State, seat: SeatId, object: ObjectRef) -> bool;
    fn face_down_form(&self, state: &State, object: ObjectRef) -> Option<FaceDownForm>;
    fn exile_designation_kind(&self, state: &State, object: ObjectRef) -> Option<ExileDesignationKind>;
    fn public_encoded_host(&self, state: &State, object: ObjectRef) -> Option<ObjectRef>;
    fn copied_token_form_present(&self, state: &State, object: ObjectRef) -> bool;
    fn controlled_since_own_turn_start(&self, state: &State, card: &Card) -> Option<bool>;
    fn synthetic_token_info(
        &self,
        state: &State,
        object: ObjectRef,
    ) -> Option<(String, Vec<CardType>, (i32, i32), Vec<ManaColor>)>;
    fn registered_printing<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Option<&'a CardPrinting>;
    fn chosen_siege_mode(&self, state: &State, object: ObjectRef) -> Option<SiegeMode>;
    fn soulbond_pairs_empty(&self, state: &State) -> bool;
    fn uses_commander_designation(&self, state: &State) -> bool;
    fn commander_definition(
        &self,
        state: &State,
        id: np_rules_state_data::state::CommanderDesignationId,
    ) -> Option<CardId>;
    fn starting_player(&self, state: &State) -> SeatId;
    fn effective_first_player_draws(&self, state: &State, seats: usize) -> bool;
    fn effective_free_mulligans(&self, state: &State, seats: usize) -> u32;
}

/// Narrow host interface used by browser protocol entrypoints that previously
/// accepted `&Game` / `&mut Game`.
pub trait BrowserGameHost {
    fn view_host(&self) -> &dyn ViewHost;
    fn priority_status(&self, viewer: Viewer) -> Result<PriorityStatus, Error>;
    fn observe_viewer(&self, viewer: Viewer) -> Result<crate::Observation, Error>;
    fn quote_payment(
        &self,
        viewer: Viewer,
        request: &PaymentQuoteRequest,
    ) -> Result<PaymentQuoteSummary, Error>;
    fn decision_owner(&self) -> Option<SeatId>;
    fn submit_command(&mut self, command: &Command) -> Result<SubmitTransition, Error>;
    fn is_over(&self) -> bool;
    fn edit_priority(
        &mut self,
        viewer: Viewer,
        edit: &PriorityEdit,
    ) -> Result<PriorityStatus, Error>;
}

/// Normalized priority-hold update request sent to `BrowserGameHost`.
#[derive(Clone, Debug)]
pub struct PriorityHoldUpdate {
    pub expected_policy_revision: u64,
    pub request_id: String,
    pub legacy: bool,
    pub steps: Vec<HoldStop>,
    pub seat_steps: BTreeMap<SeatId, SeatStops<HoldStop>>,
    pub preserve_empty: bool,
    pub resume_turn_after: Option<u64>,
    pub concede_on_return: bool,
}
