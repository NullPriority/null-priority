//! Host boundary trait decoupling `np-rules-events-zones` from unextracted
//! `np-rules-native` subsystems (`layers`, `combat`, `attachments`, `effects`,
//! `actions`, `scheduler`, and sibling `events` modules).

use std::any::Any;
use std::collections::{BTreeMap, BTreeSet};

use crate::data_ext::{CounterAmountUpdate, DepartureDemand};
use np_rules_state_data::events::departures::DepartureCause;
use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::{CostSlotId, CostSpec, KickerEntryCounterSpec};
use np_card_program::artifacts::instruction::ReanimatedForm;
use np_card_program::artifacts::quantity::QueryQuantity;
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CounterKind, Keyword, ManaBundle, ManaCost,
    ObjectPredicate,
};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::replacement_order::{
    Application, ReplacementChoice, RuleOccurrence, Selection,
};
use np_rules_state_data::events::subscriptions::EntryPaidMethod;
use np_rules_state_data::events::{EventError, EventId, ZoneArrival, ZoneDeparture, ZoneProposal};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;
use serde::{Deserialize, Serialize};

/// Read stage passed to `read_quantity` / `read_quantity_wide`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Predicate matching context.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Owned active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Opaque pre-commit zone-observer snapshot produced by [`EventsZonesHost::capture_zone_before`].
pub struct ZoneBeforeWindow(pub Box<dyn Any>);

impl ZoneBeforeWindow {
    pub fn empty() -> Self {
        Self(Box::new(()))
    }

    pub fn needs_departure_counters(&self, host: &dyn EventsZonesHost) -> bool {
        host.zone_before_needs_departure_counters(self)
    }

    pub fn retain_death_facts(
        &mut self,
        host: &dyn EventsZonesHost,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), EventError> {
        host.zone_before_retain_death_facts(self, state, catalog, object)
    }

    pub fn facts(
        &mut self,
        host: &dyn EventsZonesHost,
        subject: ObjectRef,
    ) -> Option<CharacteristicFacts> {
        host.zone_before_take_facts(self, subject)
    }

    pub fn equipped(
        &mut self,
        host: &dyn EventsZonesHost,
        subject: ObjectRef,
    ) -> Option<bool> {
        host.zone_before_take_equipped(self, subject)
    }

    pub fn needs_prior_blocking(
        &self,
        host: &dyn EventsZonesHost,
        subject: ObjectRef,
    ) -> bool {
        host.zone_before_needs_prior_blocking(self, subject)
    }
}

/// Opaque committed tap plan produced and consumed by the host's `events::tap` module.
pub struct TapPlan(pub Box<dyn Any>);

/// Opaque batch of captured departures produced by [`EventsZonesHost::capture_departures`]
/// and recorded via [`EventsZonesHost::record_captured_departure`].
pub struct CapturedDepartures(pub Box<dyn Any>);

/// Attachment approval receipt carried through zone pre-commit and commit.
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
    pub recipient: np_rules_state_data::state::AttachmentTarget,
    pub placement: AuraPlacement,
}

/// Read by Actions before paying a return-cost, then bound to that exact committed departure.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PaidUnblockedDeparture {
    pub attacker: ObjectRef,
    pub combat: EventId,
    pub aim: AttackRecipient,
    pub cause: EventId,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryAim {
    Chosen(AttackRecipient),
    FromPaidAttacker(PaidUnblockedDeparture),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EnteringAttack {
    pub controller: SeatId,
    pub arrival: ObjectRef,
    pub arrival_event: EventId,
    pub combat: EventId,
    pub aim: EntryAim,
}

/// CR 616 replacement classes ordered within an event.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReplacementClass {
    SelfReplacement,
    EntersControl,
    EntersCopy,
    EntersBackFace,
    Other,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Candidate {
    pub application: Application,
    pub affected: SeatId,
    pub class: ReplacementClass,
    pub optional: bool,
    pub shared_use: Option<RuleOccurrence>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ReplacementOffer {
    pub actor: SeatId,
    pub choices: Vec<Selection>,
}

impl ReplacementOffer {
    pub fn forced(&self) -> Option<&Selection> {
        let [selection] = self.choices.as_slice() else {
            return None;
        };
        (selection.choice == ReplacementChoice::Apply).then_some(selection)
    }

    pub fn accepts(&self, selection: &Selection) -> bool {
        self.actor == selection.actor && self.choices.contains(selection)
    }
}

/// Object-safe boundary into unextracted `np-rules-native` subsystems.
///
/// Only cross-module rules queries, effects, and sibling `events` callbacks live
/// here. Pure journal reads/appends, event-time capture, and data-only helpers
/// stay directly inside `np-rules-events-zones`.
pub trait EventsZonesHost {
    // --- Layers / characteristics ---

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error>;

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;

    fn is_enchantment_subtype(&self, subtype: &str) -> bool;

    fn is_current_resolving_spell(&self, state: &State, object: ObjectRef) -> bool;

    fn component_ability_active(
        &self,
        state: &State,
        source: ObjectRef,
        definition: &CardDefinition,
        ability: &str,
    ) -> bool;

    fn stack_spell_color(
        &self,
        state: &State,
        object: ObjectRef,
    ) -> Option<Vec<np_card_program::artifacts::ManaColor>>;

    fn add_zone_object_keywords(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
        keywords: Vec<Keyword>,
    ) -> Result<(), Error>;

    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error>;

    fn kicker_counters_for(
        &self,
        spec: &KickerEntryCounterSpec,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error>;

    fn paid_cost_validate_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error>;

    fn paid_cost_checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error>;

    fn permits_foreign_exile_placement(
        &self,
        quote: &np_rules_state_data::scheduler::child_cast::ChildQuote,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool;

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn capture_departures(
        &self,
        state: &State,
        catalog: &Catalog,
        prior: &[ZoneDeparture],
        requests: BTreeMap<ObjectRef, (DepartureCause, DepartureDemand)>,
    ) -> Result<CapturedDepartures, EventError>;

    fn record_captured_departure(
        &self,
        state: &mut State,
        captures: &mut CapturedDepartures,
        subject: ObjectRef,
        event: EventId,
        destination: Zone,
        arrival: ObjectRef,
        include_event_time: bool,
    ) -> Result<(), EventError>;

    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        cards: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;

    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;

    // --- State mutations for zone commit / face-down / play permissions ---

    fn commit_resolved_zone_moves(
        &self,
        state: &mut State,
        resolved: &crate::events::zone::ResolvedZoneMoves,
    ) -> Result<Vec<ObjectRef>, np_rules_state_data::state::StateError>;

    fn install_room_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        initial: Option<np_rules_state_data::state::RoomDoor>,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_face_down_manifest(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_face_down_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        form: np_rules_state_data::state::FaceDownForm,
        price: Option<ManaCost>,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn attach_to_object(
        &self,
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn attach_to_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        target: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_bestowed_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_declared_back_face(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        zone: Zone,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_transformed_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_enchantment_return(
        &self,
        state: &mut State,
        object: ObjectRef,
        death: EventId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn commit_prepared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_entry_color(
        &self,
        state: &mut State,
        object: ObjectRef,
        color: np_card_program::artifacts::ManaColor,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_entry_creature_type(
        &self,
        state: &mut State,
        object: ObjectRef,
        creature_type: &str,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_entry_player(
        &self,
        state: &mut State,
        object: ObjectRef,
        player: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_entry_opponent(
        &self,
        state: &mut State,
        object: ObjectRef,
        opponent: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_entry_siege_mode(
        &self,
        state: &mut State,
        object: ObjectRef,
        mode: np_rules_state_data::state::SiegeMode,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn reveal_hand_card_to(
        &self,
        state: &mut State,
        revealed: ObjectRef,
        controller: SeatId,
        viewers: &[SeatId],
    ) -> Result<(), EventError>;

    fn commit_counter_amounts(
        &self,
        state: &mut State,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn mark_exile_designation(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        kind: np_rules_state_data::state::ExileDesignationKind,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn mark_special_exile_face_down(
        &self,
        state: &mut State,
        object: ObjectRef,
        actor: SeatId,
        face_down: bool,
    ) -> Result<(), EventError>;

    fn bind_manifest_receipt(
        &self,
        state: &mut State,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn install_disguised_stack_face(
        &self,
        state: &mut State,
        object: ObjectRef,
        actor: SeatId,
    ) -> Result<(), np_rules_state_data::state::StateError>;

    fn clear_stack_exile_on_departure(
        &self,
        state: &mut State,
        object: np_rules_state_data::state::ObjectId,
    ) -> bool;

    fn valid_play_permission_departure(
        &self,
        state: &State,
        permission: &np_rules_state_data::state::ConsumedPlayPermission,
    ) -> bool;

    fn play_permission_consumed(
        &self,
        state: &State,
        permission: &np_rules_state_data::state::ConsumedPlayPermission,
    ) -> bool;

    fn carry_stack_spell_color(
        &self,
        state: &mut State,
        from: ObjectRef,
        to: ObjectRef,
    );

    fn carry_suspend_haste(
        &self,
        state: &mut State,
        from: ObjectRef,
        to: ObjectRef,
        controller: SeatId,
    ) -> Result<(), Error>;

    fn install_reanimated_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        form: ReanimatedForm,
    ) -> Result<(), Error>;

    fn prune_stale_modifiers(&self, state: &mut State);

    // --- Attachments ---

    fn bestowed_enchant(&self, catalog: &Catalog, card: &Card) -> Option<AuraEnchant>;

    fn validate_prepared_aura_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        prepared: &PreparedAuraAttachment,
    ) -> Result<(), Error>;

    // --- Combat ---

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId>;

    fn commit_attacking_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: EnteringAttack,
    ) -> Result<(), Error>;

    // --- Effects & actions ---

    fn cipher_authorizes_copy_cast_move(
        &self,
        state: &State,
        catalog: &Catalog,
        proposal: &ZoneProposal,
        creation: EventId,
    ) -> bool;

    fn day_night_enters_on_night_face(
        &self,
        state: &State,
        catalog: &Catalog,
        definition: &np_card_program::artifacts::CardId,
        face_down: bool,
    ) -> bool;

    fn day_night_on_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), Error>;

    fn earthbend_record_zone_arrivals(
        &self,
        state: &mut State,
        arrivals: &[ZoneArrival],
    );

    fn reconcile_departed_attachment_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ZoneArrival],
    ) -> Result<(), Error>;

    fn is_reflexive_own_death_power(&self, ability: &AbilityDefinition) -> bool;

    fn throne_validate_entry_option(
        &self,
        state: &State,
        catalog: &Catalog,
        options: &np_rules_state_data::events::zone::ZoneOptions,
        proposals: &[ZoneProposal],
    ) -> Result<(), Error>;

    fn disguise_is_disguised_spell(&self, entry: &StackEntry) -> bool;

    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost>;

    fn sneak_is_cast(&self, entry: &StackEntry) -> bool;

    fn sneak_proof(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<PaidUnblockedDeparture>, Error>;

    // --- Sibling `events` modules ---

    fn apply_intrinsic_entry_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        entry_event: EventId,
        counters: &[(CounterKind, u32)],
    ) -> Result<Vec<EventId>, EventError>;

    fn assign_battle_entry_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        entry_event: EventId,
        protector: SeatId,
    ) -> Result<(), EventError>;

    fn record_entry_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        event: EventId,
        counter: CounterKind,
        amount: u32,
    ) -> Result<Option<EventId>, EventError>;

    fn apply_entry_life_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError>;

    fn mana_bundle_before(
        &self,
        state: &State,
        production: EventId,
        before: Option<EventId>,
        original: ManaBundle,
    ) -> ManaBundle;

    fn capture_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, EventError>;

    fn capture_zone_before(
        &self,
        state: &State,
        catalog: &Catalog,
        departures: &[ZoneDeparture],
    ) -> Result<ZoneBeforeWindow, EventError>;

    fn zone_before_needs_departure_counters(&self, window: &ZoneBeforeWindow) -> bool;

    fn zone_before_retain_death_facts(
        &self,
        window: &mut ZoneBeforeWindow,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), EventError>;

    fn zone_before_take_facts(
        &self,
        window: &mut ZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<CharacteristicFacts>;

    fn zone_before_take_equipped(
        &self,
        window: &mut ZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<bool>;

    fn zone_before_needs_prior_blocking(
        &self,
        window: &ZoneBeforeWindow,
        subject: ObjectRef,
    ) -> bool;

    fn publish_zone_subscriptions(
        &self,
        state: &mut State,
        catalog: &Catalog,
        before: ZoneBeforeWindow,
        events: &[EventId],
    ) -> Result<(), EventError>;

    fn catalog_counts_filtered_deaths(&self, catalog: &Catalog) -> bool;

    fn commit_departure_phase_returns(
        &self,
        state: &mut State,
        arrivals: &[ZoneArrival],
    ) -> Result<(), EventError>;

    fn discover_attachment_changed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        attachment: ObjectRef,
        target_is_player: bool,
    ) -> Result<(), EventError>;

    fn publish_timing_subscribers_with_read(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        zones: &[Zone],
        resolve: &mut dyn FnMut(
            &State,
            &np_rules_state_data::events::subscriptions::Subscription,
            crate::data_ext::Observer,
        ) -> Result<Vec<TriggerContext>, EventError>,
    ) -> Result<(), EventError>;

    fn record_entry_paid_method(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<EntryPaidMethod>, EventError>;

    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError>;

    fn publish_room_unlocked(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: Option<EventId>,
        permanent: ObjectRef,
        door: np_rules_state_data::state::RoomDoor,
        from_special_action: bool,
    ) -> Result<(), EventError>;

    fn enchantment_return_authorized(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: Option<EventId>,
        death: EventId,
        object: ObjectRef,
    ) -> bool;

    fn advance_entry_delays_at(
        &self,
        state: &mut State,
        event: EventId,
    ) -> Result<(), EventError>;

    fn has_leave_to_exile(&self, state: &State, object: ObjectRef) -> bool;

    fn opponent_dealt_damage_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError>;

    fn record_created_tokens(
        &self,
        state: &mut State,
        creator: SeatId,
        arrivals: &[(ObjectRef, EventId)],
    ) -> Result<Option<EventId>, EventError>;

    fn replacement_order_next_offer(
        &self,
        candidates: Vec<Candidate>,
        apnap: &[SeatId],
        applied: &BTreeSet<Application>,
    ) -> Result<Option<ReplacementOffer>, EventError>;
}

/// Borrowed read frame pairing immutable state, catalog, and [`EventsZonesHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    host: &'a dyn EventsZonesHost,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn EventsZonesHost) -> Self {
        Self { state, catalog, host }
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
    pub fn host(&self) -> &'a dyn EventsZonesHost {
        self.host
    }

    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }

    #[inline]
    pub fn active_source_abilities(
        &self,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error> {
        self.host.active_source_abilities(self.state, self.catalog, object)
    }
}
