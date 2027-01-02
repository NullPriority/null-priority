//! Host boundary trait decoupling `np-rules-actions-targets` from unextracted
//! `np-rules-native` modules (including sibling `actions/*` modules outside this crate).
//!
//! All calls into `layers`, `events`, `combat`, `attachments`, `effects`, `scheduler`,
//! and unextracted `actions/*` submodules flow through [`ActionsTargetsHost`], keeping
//! `np-rules-actions-targets` pure, deterministic, `#![forbid(unsafe_code)]`, and free
//! of circular dependencies.

use std::collections::BTreeSet;

use crate::actions::payment::{PaymentQuote, Price};
use crate::actions::{ActionAdvice, ActionOutcome, PriorityContext};
use crate::artifacts::cost::CostSlotId;
use crate::artifacts::object_predicate::PowerBound;
use crate::artifacts::quantity::{PublicCondition, QueryQuantity};
use crate::artifacts::{
    AbilityDefinition, AbilityId, CardType, Catalog, CounterKind, Keyword, ManaColor, ManaCost,
    ObjectPredicate,
};
use crate::events::departures::DepartureReceipt;
use crate::events::{Event, EventError, EventId, EventKind, ZoneArrival, ZoneProposal};
use crate::layers::CharacteristicFacts;
use crate::scheduler::StackEntry;
use crate::state::{
    Card, ConsumedPlayPermission, ObjectId, ObjectRef, PlayPermissionId, Player, SeatId, State,
    Zone,
};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, Offer, Selection, Target};

/// Exact paid counter removal specification passed across the host boundary.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub subject: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
}

/// Opaque zone-departure demand handle matching `events::DepartureDemand`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DepartureDemand {
    pub cause: Option<EventId>,
}

/// Opaque prepared zone-change draft handle matching `events::ZoneDraft`.
#[derive(Clone, Debug)]
pub struct ZoneDraft {
    pub proposals: Vec<ZoneProposal>,
    pub payload: Option<std::sync::Arc<dyn std::any::Any + Send + Sync>>,
}

/// Opaque provisional-cast handle matching `scheduler::ProvisionalCast`.
#[derive(Clone, Debug)]
pub struct ProvisionalCast {
    pub source: ObjectRef,
    pub actor: SeatId,
}

/// Prepared play permission token returned by `prepare_play_permission`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PreparedPlayPermission {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub id: PlayPermissionId,
}

/// Live ability-program pair iterator matching `rules-combat`/`rules-runtime`.
#[derive(Clone, Copy, Debug)]
pub struct LiveAbilityPrograms<'a>(pub [&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub fn single(abilities: &'a [AbilityDefinition]) -> Self {
        Self([abilities, &[]])
    }

    pub fn iter(&self) -> impl Iterator<Item = &'a AbilityDefinition> + '_ {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

/// Read stage passed to `read_quantity_wide`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Predicate matching context passed to layer queries.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Effective creature projection returned by the layers host.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectiveCreature {
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

impl EffectiveCreature {
    #[inline]
    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

/// Owned active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Current attachment link snapshot returned by `current_object_attachment`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub attachment: ObjectRef,
    pub recipient: ObjectRef,
}

/// Owned ward grant snapshot returned by `active_ward_abilities`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct WardGrant {
    pub mana: Option<ManaCost>,
    pub sacrifice_creature: bool,
    pub discard_card: bool,
    pub life: Option<u32>,
}

/// Static permission source snapshot for activation timing checks.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub allow_equip_as_instant: bool,
}

/// Spending scope opaque handle carried across the host boundary for declaration quoting.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeclarationFunding {
    pub upper_generic_capacity: i64,
    pub available_funding_ids: BTreeSet<ObjectId>,
}

/// Counter payment receipt returned by `pay_source_counter`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterPaymentReceipt {
    pub event: EventId,
}

/// Locked target allocation entry matching `scheduler::locked_allocation::AllocatedTarget`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AllocatedTarget {
    pub target: Target,
    pub amount: u32,
}

/// Quantity rule matching `scheduler::locked_allocation::QuantityRule`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum QuantityRule {
    Divide { total: u32 },
    PerTarget { amount: u32 },
}

/// Reply completeness matching `scheduler::replies::ReplyCompleteness`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReplyCompleteness {
    Prefix,
    Complete,
}

/// Progress snapshot matching `scheduler::locked_allocation::AllocationProgress`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AllocationProgress {
    pub remaining_amount: Option<u32>,
    pub remaining_required_targets: usize,
    pub can_finish: bool,
}

/// Cast quote context passed between `actions.rs` and `actions/declaration.rs` via the host.
#[derive(Clone, Debug)]
pub struct CastQuoteSummary {
    pub ability_id: AbilityId,
    pub before_reduction: Price,
    pub price: Price,
    pub reduction: i64,
    pub default_destination: Zone,
    pub printed_symbol: Option<ManaColor>,
    pub has_life_choices: bool,
}

/// Object-safe boundary into unextracted `np-rules-native` subsystems
/// (`layers`, `events`, `combat`, `attachments`, `effects`, `scheduler`, and
/// unextracted sibling `actions/*` modules).
pub trait ActionsTargetsHost {
    // --- Layers / characteristics / predicates ---

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    fn effective_creature(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<EffectiveCreature>, Error>;

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;

    fn active_ward_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<crate::artifacts::continuous::GrantedAbility>, Error>;

    fn has_active_activated_tap_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
        facts: &CharacteristicFacts,
    ) -> Result<bool, Error>;

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error>;

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: MatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error>;

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error>;

    fn share_creature_type(&self, left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool;

    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool;

    fn matches_live_combat_state(
        &self,
        state: &State,
        card: &Card,
        filter: crate::artifacts::object_predicate::CombatStateFilter,
        ctx: MatchContext,
    ) -> bool;

    fn matches_with_source_power(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
        source_power: Option<i32>,
    ) -> bool;

    fn attachment_flags(&self, state: &State, catalog: &Catalog, card: &Card) -> (bool, bool, bool);

    fn has_other_aura(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        source: Option<ObjectRef>,
    ) -> Result<bool, Error>;

    fn target_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    // --- Combat / protection ---

    fn hexproof_from_blocks(
        &self,
        colors: &[ManaColor],
        controller: SeatId,
        actor: SeatId,
        source_facts: Option<&CharacteristicFacts>,
    ) -> Result<bool, Error>;

    fn blocked_by_target_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: Option<ObjectRef>,
        source_stack: Option<crate::state::StackId>,
        target_ref: ObjectRef,
        target_controller: SeatId,
        target_zone: Zone,
        target_facts: &CharacteristicFacts,
    ) -> Result<bool, Error>;

    fn counter_subject_is_live(&self, state: &State, object: ObjectRef) -> bool;

    fn zone_proposal_for_object(
        &self,
        state: &State,
        object: ObjectRef,
        destination: Zone,
        cause: Option<EventId>,
    ) -> Result<ZoneProposal, Error>;

    fn prepare_and_consume_play_permission(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        id: PlayPermissionId,
    ) -> Result<ConsumedPlayPermission, Error>;

    fn validate_life_payment_receipt(
        &self,
        receipt: &crate::artifacts::cost::PaidCostReceipt,
        cost: Option<&crate::artifacts::cost::CostSpec>,
    ) -> Result<u32, Error>;

    fn mentor_eligible_target(
        &self,
        catalog: &Catalog,
        state: &State,
        declaration: EventId,
        attacker: ObjectRef,
        target: ObjectRef,
    ) -> Result<bool, Error>;

    // --- Events / counters / life / zones ---

    fn departure(&self, state: &State, reference: ObjectRef) -> Option<DepartureReceipt>;

    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;

    fn event_time(&self, state: &State, id: EventId) -> Option<u64>;

    fn has_event_time(&self, state: &State) -> bool;

    fn attack_target_limit(&self, state: &State, controller: SeatId, cause: EventId) -> Result<u16, Error>;

    fn self_entry_mana_spent(
        &self,
        state: &State,
        entering: ObjectRef,
        cause: EventId,
    ) -> Result<u32, EventError>;

    fn life_loss_event_seat(&self, kind: &EventKind) -> Option<SeatId>;

    fn can_pay_life_with_catalog(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
    ) -> Result<bool, EventError>;

    fn pay_life_with_event(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
        source: Option<ObjectRef>,
    ) -> Result<Option<EventId>, EventError>;

    fn counter_name(&self, kind: CounterKind) -> &'static str;

    fn commit_counter_payment(
        &self,
        state: &mut State,
        removal: &PaidCounterRemoval,
    ) -> Result<CounterPaymentReceipt, Error>;

    fn commit_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
    ) -> Result<Vec<ZoneArrival>, Error>;

    fn commit_permitted_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        consumed: ConsumedPlayPermission,
    ) -> Result<Vec<ZoneArrival>, Error>;

    fn move_zones_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<(ZoneProposal, crate::events::DepartureCause, DepartureDemand)>,
    ) -> Result<Vec<ZoneArrival>, Error>;

    // --- Attachments / static permissions ---

    fn current_object_attachment(
        &self,
        state: &State,
        attachment: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error>;

    fn can_activate_equip_at_instant(
        &self,
        state: &State,
        controller: SeatId,
        static_permissions: &[StaticPermissionSource],
    ) -> bool;

    // --- Scheduler ---

    fn active_player(&self, state: &State) -> SeatId;

    fn announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32>;

    fn validate_locked_allocation(
        &self,
        targets: &[Target],
        minimum: usize,
        maximum: usize,
        quantity: QuantityRule,
        selected: &[AllocatedTarget],
        completeness: ReplyCompleteness,
    ) -> Result<AllocationProgress, Error>;

    // --- Unextracted sibling `actions/*` modules ---

    fn splice_body<'a>(&self, card: &'a crate::artifacts::CardDefinition) -> Option<&'a AbilityDefinition>;

    fn printed_symbol_life_cost(&self, symbol: Option<ManaColor>) -> u32;

    fn is_colored_life_slot(&self, slot: &str) -> bool;

    fn colored_life_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        sources: &[np_rules_state_data::actions::colored_life::Authority],
    ) -> Result<Vec<ChoiceSlot>, Error>;

    fn colored_life_payable(
        &self,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        sources: &[np_rules_state_data::actions::colored_life::Authority],
        raw: Price,
        reduction: i64,
        minimum_mana_floor: u16,
        other_life: u32,
        kicker_paid: bool,
    ) -> Result<bool, Error>;

    fn colored_life_optimistic_price(
        &self,
        sources: &[np_rules_state_data::actions::colored_life::Authority],
        raw: Price,
        reduction: i64,
        minimum_mana_floor: u16,
    ) -> Price;

    fn spell_payment_slots(
        &self,
        state: &State,
        player: &Player,
        catalog: &Catalog,
        price: Price,
        kicker_paid: bool,
    ) -> Result<(bool, Vec<ChoiceSlot>), Error>;

    fn escape_candidate_is_valid(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        candidate: ObjectRef,
    ) -> bool;

    fn validate_escape_graveyard_cost(
        &self,
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        required: u16,
        chosen: &[ObjectRef],
    ) -> Result<(), Error>;

    fn squad_discard_slot(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        slot: CostSlotId,
    ) -> Result<ChoiceSlot, Error>;

    fn hybrid_colors_for_cost(
        &self,
        cost: Option<&crate::artifacts::cost::CostSpec>,
    ) -> Option<Vec<ManaColor>>;

    fn has_sacrifice_or_mana_alternative(
        &self,
        cost: &crate::artifacts::cost::CostSpec,
    ) -> bool;

    fn is_sibling_quote_slot(&self, slot: &str) -> bool;

    fn is_sibling_declaration_slot(&self, slot: &str) -> bool;

    fn is_sibling_modifier_slot(&self, slot: &str) -> bool;

    fn is_sibling_object_payment_slot(&self, slot: &str) -> bool;

    fn is_storage_slot(&self, slot: &str) -> bool;

    fn is_waterbend_slot(&self, slot: &str) -> bool;

    // --- Cohesive high-level orchestrators delegated to sibling `actions/*` ---

    fn priority_offers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
    ) -> Result<Vec<Offer>, Error>;

    fn play_land(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
    ) -> Result<ActionOutcome, Error>;

    #[allow(clippy::too_many_arguments)]
    fn cast(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        source: ObjectRef,
        ability: &AbilityId,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<ActionOutcome, Error>;

    fn apply_sibling_priority_offer(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        selection: &Selection,
    ) -> Result<ActionOutcome, Error>;

    fn quote_payment_for_window(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: &SeatId,
        context: PriorityContext,
        offer: &Offer,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;

    fn offer_advice(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        offer: &Offer,
    ) -> Result<Option<ActionAdvice>, Error>;

    fn types_from_card_types(&self, _types: &[CardType]) -> () {}
}

/// Read-only frame carrying `(state, catalog, host)` across targeting, modal,
/// grouped-target, and activation-requirement queries without changing call patterns.
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    host: &'a dyn ActionsTargetsHost,
    bestow_announcement: bool,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn ActionsTargetsHost) -> Self {
        Self {
            state,
            catalog,
            host,
            bestow_announcement: false,
        }
    }

    #[inline]
    pub fn state(&self) -> &'a State {
        self.state
    }

    #[inline]
    pub fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    #[inline]
    pub fn host(&self) -> &'a dyn ActionsTargetsHost {
        self.host
    }

    #[inline]
    pub fn with_bestow_announcement(self, enabled: bool) -> Self {
        Self {
            bestow_announcement: enabled,
            ..self
        }
    }

    #[inline]
    pub fn bestow_announcement(&self) -> bool {
        self.bestow_announcement
    }

    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }

    #[inline]
    pub fn target_facts(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.target_facts(self.state, self.catalog, object)
    }

    #[inline]
    pub fn ability_available(&self, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        self.host.ability_available(self.state, self.catalog, source, ability)
    }

    #[inline]
    pub fn effective_creature(&self, object: ObjectRef) -> Result<Option<EffectiveCreature>, Error> {
        self.host.effective_creature(self.state, self.catalog, object)
    }

    #[inline]
    pub fn active_source_abilities(&self, object: ObjectRef) -> Result<Option<ActiveAbilities>, Error> {
        self.host.active_source_abilities(self.state, self.catalog, object)
    }
}

/// Helper re-export used by extracted code calling `choice_values`.
#[inline]
pub(crate) fn extract_choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|entry| entry.slot == slot)
        .map_or(&[], |entry| entry.values.as_slice())
}
