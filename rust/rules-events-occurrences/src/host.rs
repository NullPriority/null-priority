//! Object-safe host boundary decoupling `np-rules-events-occurrences` from unextracted
//! `np-rules-native` subsystems (`layers`, `combat`, `actions`, `attachments`, `effects`,
//! `scheduler`, and sibling `events/*` modules).

use std::cell::Cell;
use std::collections::BTreeMap;

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition};
use np_card_program::artifacts::trigger::PlayerRelation;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardType, ManaCost, ObjectPredicate, TriggerEvent,
};
use np_game_catalog::artifacts::Catalog;
use np_game_types::identity::CostSlotId;
use np_card_program::event_spec::death_observers::DiesObserverFilter;
use np_card_program::event_spec::subscriptions::{Subscription, Timing};
use np_card_program::event_spec::InterveningCondition;
use np_rules_state_data::attachments::AttachedCombatObserver;
use np_rules_state_data::combat::enlist::EnlistReceipt;
use np_rules_state_data::combat::{AttackRecipient, BlockAssignment};
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::subscriptions::DrawFacts;
use np_rules_state_data::events::{
    Event, EventError, EventId, EventKind, Trigger, TriggerContext,
};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn, PhasingRecord};
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{
    AttachmentEffect, Card, ExileLink, GoadDesignation, GoadExpiry, ManaPool, ObjectRef, SeatId,
    State, StateError, Zone,
};
use np_rules_state_data::wire::Error;

pub type CombatError = Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub timestamp: Option<u64>,
    pub effect: Option<AttachmentEffect>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PhaseStatusUpdate {
    pub object: ObjectRef,
    pub expected: Option<PhasingRecord>,
    pub after: Option<PhasingRecord>,
    pub tap_on_return: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Observer {
    pub source: ObjectRef,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
}

pub use np_card_program::event_spec::subscriptions::ObservationWindow;

pub struct ZoneMember<'a> {
    pub event: EventId,
    pub origin: Zone,
    pub destination: Zone,
    pub before: Option<&'a CharacteristicFacts>,
    pub arrival: Option<&'a CharacteristicFacts>,
    pub token: bool,
    pub mana_value: Option<u32>,
    pub commander_owner: Option<SeatId>,
    pub kicked_entry: bool,
    pub paid_entry_copy: Option<&'a np_rules_state_data::events::subscriptions::PaidEntryCopyReceipt>,
    pub equipped: Option<bool>,
    pub sacrificed: bool,
    pub participants: Option<np_rules_state_data::events::event_context::ZoneChangeParticipants>,
    pub active_player: Option<SeatId>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum SubscriptionContext {
    Zone { members: Vec<np_rules_state_data::events::subscriptions::BoundMember> },
    ActualStep { event: EventId, turn: u64, active: SeatId, step: Step },
}

/// Predicate matching context passed to layer queries.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Owned/borrowed pair of active ability slices for a permanent.
#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }
    pub fn pair(first: &'a [AbilityDefinition], second: &'a [AbilityDefinition]) -> Self {
        Self([first, second])
    }
    pub fn iter(
        self,
    ) -> std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    > {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    >;
    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

/// Active source abilities snapshot returned by the layers host.
#[derive(Clone, Copy)]
pub struct ActiveAbilities<'a> {
    pub registry_owner: &'a CardDefinition,
    pub programs: LiveAbilityPrograms<'a>,
}

/// Hit summary from `combat_observers::source_hits`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourceCombatHit {
    pub event: EventId,
    pub source: ObjectRef,
    pub controller: SeatId,
    pub target: np_rules_state_data::events::DamageTarget,
    pub dealt: u32,
}

/// Crime summary record returned by `history::crime_for_placement`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CrimeRecord {
    pub event: EventId,
    pub stack: np_rules_state_data::state::StackId,
    pub actor: SeatId,
    pub turn_sequence: u64,
}

/// Dies-observer filter passed across `death_observers`.
pub struct DiesObserverFilterRef<'a> {
    pub _marker: std::marker::PhantomData<&'a ()>,
}

/// Lightweight per-read context carrying state, catalog, host, and local caches.
pub struct CharacteristicRead<'a> {
    host: &'a dyn EventOccurrencesHost,
    state: &'a State,
    catalog: &'a Catalog,
    pub(crate) no_static_trigger_grants: Cell<bool>,
}

impl<'a> CharacteristicRead<'a> {
    pub fn new(host: &'a dyn EventOccurrencesHost, state: &'a State, catalog: &'a Catalog) -> Self {
        Self { host, state, catalog, no_static_trigger_grants: Cell::new(false) }
    }
    #[inline] pub fn host(&self) -> &'a dyn EventOccurrencesHost { self.host }
    #[inline] pub fn state(&self) -> &'a State { self.state }
    #[inline] pub fn catalog(&self) -> &'a Catalog { self.catalog }
    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }
}

/// Object-safe host boundary for unextracted `np-rules-native` modules.
pub trait EventOccurrencesHost {
    // --- layers ---
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn active_source_abilities<'a>(&self, read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<ActiveAbilities<'a>>, Error>;
    fn active_granted_abilities(&self, read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<GrantedAbility>, Error>;
    fn active_granted_triggers(&self, read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<AbilityDefinition>, Error>;
    fn retains_ability_granted_at(&self, state: &State, catalog: &Catalog, source: ObjectRef, timestamp: u64) -> Result<bool, Error>;
    fn component_ability_active(&self, state: &State, card: &Card, owner: &CardDefinition, ability_id: &str) -> bool;
    fn station_ability_active(&self, card: &Card, owner: &CardDefinition, ability_id: &str) -> bool;
    fn base_power(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<i32>, Error>;
    fn read_target_stat(&self, state: &State, catalog: &Catalog, target: ObjectRef, stat: EffectiveStat) -> Result<Option<i32>, Error>;
    fn current_turn_events<'s>(&self, state: &'s State) -> Result<Vec<&'s Event>, Error>;
    fn matches_facts(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: MatchContext) -> bool;
    fn select_battlefield(&self, state: &State, catalog: &Catalog, query: &ObjectPredicate, context: MatchContext) -> Result<Vec<ObjectRef>, Error>;
    fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error>;
    fn plan_departure_phase_in(&self, state: &State, departures: &[ObjectRef]) -> Result<Vec<PhaseStatusUpdate>, Error>;
    fn plan_phase_out(&self, state: &State, roots: &[ObjectRef], requested: PhaseReturn) -> Result<Vec<PhaseStatusUpdate>, Error>;
    fn plan_untap_phasing(&self, state: &State, catalog: &Catalog, active: SeatId) -> Result<Vec<PhaseStatusUpdate>, Error>;
    fn soulbond_candidates(&self, read: &CharacteristicRead<'_>, source: ObjectRef, controller: SeatId, entered: Option<ObjectRef>) -> Result<Vec<ObjectRef>, Error>;

    // --- attachments / combat ---
    fn current_object_attachment(&self, state: &State, source: ObjectRef) -> Result<Option<AttachmentLink>, Error>;
    fn current_equipment_observer(&self, read: &CharacteristicRead<'_>, equipment: ObjectRef) -> Result<Option<AttachedCombatObserver>, Error>;
    fn enlist_receipt_is_valid(&self, state: &State, receipt: &EnlistReceipt) -> bool;
    fn attack_recipient(&self, state: &State, attacker: ObjectRef) -> Option<AttackRecipient>;
    fn attack_recipient_for_declaration(&self, state: &State, declaration: EventId, attacker: ObjectRef) -> Result<Option<AttackRecipient>, CombatError>;
    fn current_attackers(&self, state: &State) -> Vec<ObjectRef>;
    fn declaration_id(&self, state: &State) -> Option<EventId>;
    fn finalized_block_pairs(&self, state: &State, declaration: EventId) -> Result<Vec<BlockAssignment>, CombatError>;

    // --- actions / state mutations ---
    fn uses_native_mana_receipts(&self, state: &State) -> bool;
    fn uses_native_prepayment_placement(&self, state: &State) -> bool;
    fn validate_cast_method_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, ability: &AbilityDefinition, origin: Zone) -> Result<(), Error>;
    fn disguise_arrival(&self, state: &State, permanent: ObjectRef) -> Option<EventId>;
    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost>;
    fn printed_manifest_price(&self, catalog: &Catalog, card: &Card) -> Option<ManaCost>;
    fn manifest_origin(&self, state: &State, reference: ObjectRef) -> Option<EventId>;
    fn has_live_suspended(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn encoded_cipher_at_damage(&self, state: &State, damage: EventId) -> Vec<(ExileLink, SeatId)>;
    fn prepare_goad_designation(&self, state: &State, object: ObjectRef, goader: SeatId, rest_of_game: bool) -> Result<Option<GoadExpiry>, StateError>;
    fn commit_goad_designation(&self, state: &mut State, object: ObjectRef, designation: GoadDesignation) -> Result<(), StateError>;
    fn apply_phase_status_updates(&self, state: &mut State, updates: &[PhaseStatusUpdate]) -> Result<(), StateError>;

    // --- effects ---
    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId>;
    fn granted_definition<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a AbilityDefinition>;
    fn validate_cipher_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), Error>;
    fn reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn reconcile_attached_source_control(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, cause: EventId) -> Result<(), Error>;
    fn record_cast_spell_name(&self, state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), Error>;

    // --- scheduler ---
    fn original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error>;
    fn read_ahead_allows_chapter_trigger(&self, has_read_ahead: bool, entered_turn: Option<u64>, current_turn: u64, prev_lore: u32, new_lore: u32, chapter: u8) -> bool;
    fn cascade_discover(&self, state: &mut State, catalog: &Catalog, cast: EventId) -> Result<(), Error>;
    fn cascade_is_trigger(&self, trigger: &Trigger) -> bool;
    fn cascade_validate_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), Error>;
    fn miracle_is_permission(&self, ability: &AbilityDefinition) -> bool;
    fn miracle_validate_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), Error>;
    fn suspend_is_permission(&self, ability: &AbilityDefinition) -> bool;
    fn suspend_permission<'a>(&self, catalog: &'a Catalog, definition: &str) -> Option<&'a AbilityDefinition>;
    fn suspend_upkeep_candidates(&self, state: &State, active: SeatId) -> Vec<(ObjectRef, u32)>;
    fn suspend_validate_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), Error>;

    // --- sibling events/* ---
    fn intervening_condition_holds_in_state(&self, condition: &InterveningCondition, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, EventError>;
    fn match_actual_step_in_state(&self, state: &State, subscription: &Subscription, observer: Observer, event: EventId, turn: u64, active: SeatId, actual: Step) -> Result<Option<SubscriptionContext>, EventError>;
    fn match_zone_batch(&self, subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>]) -> Result<Vec<SubscriptionContext>, EventError>;
    fn match_zone_batch_with_counters(&self, subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>], counters_before: &dyn Fn(EventId, ObjectRef) -> Option<BTreeMap<String, u32>>) -> Result<Vec<SubscriptionContext>, EventError>;
    fn matches_spell_cast_base(&self, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool;
    fn matches_spell_cast_base_with_state(&self, state: &State, catalog: &Catalog, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool;
    fn matches_spell_cast_facts(&self, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool;
    fn matches_attachment_changed(&self, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts, target_is_player: bool) -> bool;
    fn matches_card_cycled(&self, subscription: &Subscription, observer: Observer, cycled_by: SeatId, cycled_source: ObjectRef) -> bool;
    fn matches_counter_placed(&self, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts, counter: &str, amount: u32, actor: Option<SeatId>) -> bool;
    fn matches_counter_removed(&self, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts, counter: &str, before: u32, after: u32) -> bool;
    fn matches_cycled(&self, subscription: &Subscription, observer: Observer, cycled_by: SeatId, cycled_source: ObjectRef) -> bool;
    fn matches_discard(&self, subscription: &Subscription, observer: Observer, owner: SeatId) -> bool;
    fn matches_draw(&self, subscription: &Subscription, observer: Observer, seat: SeatId, facts: DrawFacts) -> bool;
    fn matches_land_played(&self, subscription: &Subscription, observer: Observer, actor: SeatId, land: ObjectRef, origin: Zone, legendary: bool) -> bool;
    fn matches_self_became_monstrous(&self, subscription: &Subscription, observer: Observer, controller: SeatId, permanent: ObjectRef) -> bool;
    fn matches_self_exerted(&self, subscription: &Subscription, observer: Observer, controller: SeatId, permanent: ObjectRef, linked_program: &str) -> bool;
    fn matches_self_exploited(&self, subscription: &Subscription, observer: Observer, controller: SeatId, exploiter: ObjectRef) -> bool;
    fn crime_for_placement(&self, state: &State, id: EventId) -> Option<CrimeRecord>;
    fn crime_matches_actor(&self, actor: SeatId, relative_to: SeatId, relation: PlayerRelation) -> bool;
    fn crime_object_at(&self, state: &State, event: EventId, object: ObjectRef) -> Option<(Zone, SeatId)>;
    fn matches_dies_observer_with_chosen_type(&self, receipt: &DepartureReceipt, observer: Observer, filter: &DiesObserverFilter, counters_before: Option<&BTreeMap<String, u32>>, chosen_creature_type: Option<&str>) -> bool;
    fn combat_defending_player_has_most_life(&self, state: &State, declaration: EventId, member: u32) -> Result<bool, EventError>;
    fn combat_has_stronger_co_attacker(&self, state: &State, declaration: EventId, attacker: ObjectRef) -> Result<bool, EventError>;
    fn combat_matches_receipt(&self, state: &State, trigger: &Trigger, subscription: &Subscription, source: ObjectRef) -> Result<bool, EventError>;
    fn combat_publish_blocks(&self, state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError>;
    fn combat_source_hits(&self, state: &State, event: EventId, source: ObjectRef, opponents_only: bool, include_object_targets: bool) -> Result<Vec<SourceCombatHit>, EventError>;
    fn combat_source_player_hit_amount(&self, state: &State, event: EventId, source: ObjectRef, recipient: SeatId) -> Result<u32, EventError>;
    fn controlled_trample_damage_total(&self, state: &State, event: EventId, controller: SeatId, recipient: SeatId) -> Result<u32, EventError>;
    fn is_trample_damage_cohort(&self, event: &TriggerEvent) -> bool;
    fn committed_tokens_observes(&self, state: &State, catalog: &Catalog, cause: EventId, subscription: &Subscription, source: ObjectRef, controller: SeatId) -> bool;
    fn committed_tokens_publish(&self, state: &mut State, catalog: &Catalog, cause: EventId) -> Result<(), EventError>;
    fn is_draw_beyond_first_own_step(&self, state: &State, drawer: SeatId, event: EventId) -> bool;
    fn validate_draw_arrival(&self, state: &State, owner: SeatId, movement: Option<EventId>) -> Result<(), EventError>;
    fn entrant_name_absent(&self, state: &State, catalog: &Catalog, controller: SeatId, subject: ObjectRef, event: EventId, resolving: bool) -> Result<bool, EventError>;
    fn needs_departure_names(&self, state: &State, catalog: &Catalog, subject: ObjectRef) -> bool;
    fn other_entered_land_subtype_count(&self, state: &State, catalog: &Catalog, controller: SeatId, entrant: ObjectRef, event: EventId, subtype: &str, minimum: i32) -> Result<bool, EventError>;
    fn hand_change_owner(&self, state: &State, id: EventId) -> Option<SeatId>;
    fn first_draw_reveal_validates(&self, state: &State, catalog: &Catalog, trigger: &Trigger, basic_land: bool) -> bool;
    fn haunt_discover(&self, state: &mut State, catalog: &Catalog, events: &[EventId]) -> Result<(), EventError>;
    fn haunt_validates(&self, state: &State, trigger: &Trigger) -> bool;
    fn initiative_holder_at(&self, state: &State, declaration: EventId) -> Option<SeatId>;
    fn initiative_is_program(&self, catalog: &Catalog, card: &str, ability: Option<&str>) -> bool;
    fn initiative_publish_upkeep(&self, state: &mut State, catalog: &Catalog, active: SeatId, step: Step, cause: EventId) -> Result<(), EventError>;
    fn initiative_validate_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError>;
    fn investigations_is_first(&self, state: &State, event: EventId, seat: SeatId) -> bool;
    fn discard_receipt(&self, state: &State, event: EventId) -> Option<(SeatId, Vec<ObjectRef>)>;
    fn mana_added_by_ability_this_turn(&self, state: &State, actor: SeatId, source: ObjectRef, ability: &str) -> Result<bool, EventError>;
    fn mana_was_produced_by_treasure(&self, state: &State, event: EventId, provider: ObjectRef) -> Option<bool>;
    fn validate_final_action_mana(&self, state: &State, kind: &EventKind) -> Result<(), EventError>;
    fn exact_mana_cost_payment(&self, spent: &ManaPool, price: &ManaCost) -> bool;
    fn paid_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn paid_selected_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError>;
    fn player_speed_discover_increase(&self, state: &mut State, catalog: &Catalog, loser: SeatId, loss: EventId) -> Result<(), EventError>;
    fn player_speed_is_inherent_trigger(&self, trigger: &Trigger) -> bool;
    fn player_speed_validate_trigger(&self, state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError>;
    fn renown_matches_receipt(&self, state: &State, trigger: &Trigger, subscription: &Subscription, source: ObjectRef) -> bool;
    fn chosen_type_matches(&self, state: &State, source: ObjectRef, facts: &CharacteristicFacts) -> bool;
    fn validate_tap_subscription(&self, state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef) -> bool;
    fn token_observers_matches_receipt(&self, state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription) -> Result<bool, EventError>;
    fn advance_delays(&self, state: &mut State, clock: np_rules_state_data::effects::DelayClock) -> Result<(), EventError>;
    fn advance_attack_delays_at(&self, state: &mut State, event: EventId) -> Result<(), EventError>;
    fn advance_delays_at(&self, state: &mut State, boundary: EventId) -> Result<(), EventError>;
    fn advance_spell_cast_delays_at(&self, state: &mut State, cast_event: EventId, facts: &CharacteristicFacts) -> Result<(), EventError>;
    fn valid_delayed_binding(&self, state: &State, trigger: &Trigger, event: EventId) -> bool;
    fn counter_count_at_occurrence(&self, state: &State, event: EventId, subject: ObjectRef, counter: &str) -> Option<u32>;
    fn ward_receipt(&self, state: &State, trigger: &Trigger) -> Option<np_rules_state_data::actions::WardPaymentCost>;
    fn bound_expend(&self, state: &State, event: EventId, trigger: &Trigger, threshold: u32) -> bool;
    fn entered_using_escape(&self, state: &State, subject: ObjectRef, event: EventId) -> bool;
    fn entered_using_surge(&self, state: &State, subject: ObjectRef, event: EventId) -> bool;
    fn record_entry_paid_method(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<np_rules_state_data::events::subscriptions::EntryPaidMethod>, EventError>;
    fn entry_cast_population_holds(&self, state: &State, catalog: &Catalog, controller: SeatId, subject: ObjectRef, event: EventId, population: &np_card_program::event_spec::subscriptions::EntryCastPopulation, source_entry_cast_holds: &dyn Fn(&State, SeatId, ObjectRef, EventId, Option<Zone>, np_card_program::event_spec::subscriptions::CasterScope) -> bool) -> Result<bool, EventError>;
    fn spell_targets_candidates(&self, state: &State, catalog: &Catalog, event: EventId) -> Option<(SeatId, Vec<(ObjectRef, SeatId)>)>;
    fn spell_targets_source_observes(&self, subscription: &Subscription, controller: SeatId, caster: SeatId) -> bool;
    fn spell_targets_matches_receipt(&self, state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef) -> bool;
    fn bound_enlist_donor(&self, state: &State, catalog: &Catalog, cause: EventId, source: ObjectRef, controller: SeatId, definition: &str, ability: &str, reflexive: bool) -> Option<ObjectRef>;
    fn phasing_enlisted_power(&self, state: &State, catalog: &Catalog, phased_out: &[ObjectRef]) -> Result<Vec<(ObjectRef, i32)>, EventError>;
    fn phasing_attached_damage_sources(&self, state: &State, catalog: &Catalog, phased_out: &[ObjectRef]) -> Result<Vec<np_rules_state_data::events::damage::DamageSource>, EventError>;
    fn equipped_phasing_activation<'a>(&self, state: &'a State, entry: &StackEntry) -> Option<(&'a Event, Option<ObjectRef>)>;
    fn copied_phase_trigger_event(&self, state: &State, entry: &StackEntry) -> Option<EventId>;
    fn profile_scope(&self, _name: &'static str) {}
}
