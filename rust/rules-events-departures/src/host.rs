//! Host boundary trait decoupling `np-rules-events-departures` from
//! unextracted `np-rules-native` subsystems and `np-rules-events-zones`.

use std::any::Any;
use std::collections::{BTreeMap, BTreeSet};

use crate::data_ext::CounterAmountUpdate;
use crate::events::departures::DepartureDemand;
use crate::events::library_disclosure::FaceUpExileProof;
use crate::events::library_results::{CommittedLibraryAction, EntryRequirement};
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition, QueryQuantity};
use np_card_program::artifacts::{AbilityDefinition, AbilityId, CardDefinition, CounterKind, ManaCost};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::events::replacement_order::{
    Application, ReplacementChoice, Selection,
};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::ZoneOptions;
use np_rules_state_data::events::{EventError, EventId, ZoneArrival, ZoneDeparture, ZoneProposal};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{Card, ObjectRef, PlayPermissionId, SeatId, State, StateError};
use np_rules_state_data::wire::Error;
use serde::{Deserialize, Serialize};

/// Read stage passed to `read_quantity`.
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

/// Source-local Umbra Armor replacement link.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UmbraLink {
    pub aura: ObjectRef,
    pub wearer: ObjectRef,
    pub aura_controller: SeatId,
    pub affected_controller: SeatId,
    pub attachment_timestamp: u64,
    pub ability: AbilityId,
}

/// Opaque pre-commit zone-observer snapshot produced by
/// [`EventsDeparturesHost::capture_zone_before`].
pub struct ZoneBeforeWindow(pub Box<dyn Any>);

impl ZoneBeforeWindow {
    pub fn empty() -> Self {
        Self(Box::new(()))
    }

    pub fn needs_departure_counters(&self, host: &dyn EventsDeparturesHost) -> bool {
        host.zone_before_needs_departure_counters(self)
    }

    pub fn facts(
        &mut self,
        host: &dyn EventsDeparturesHost,
        subject: ObjectRef,
    ) -> Option<CharacteristicFacts> {
        host.zone_before_take_facts(self, subject)
    }

    pub fn equipped(
        &mut self,
        host: &dyn EventsDeparturesHost,
        subject: ObjectRef,
    ) -> Option<bool> {
        host.zone_before_take_equipped(self, subject)
    }
}

/// Opaque committed tap plan produced and consumed by the host's `events::tap` module.
pub struct TapPlan(pub Box<dyn Any>);

/// Object-safe wrapper around the host crate's concrete `ZoneDraft` so
/// `DestructionDraft` preserves `Clone + Debug + Eq + PartialEq` without
/// `np-rules-events-departures` depending on `np-rules-events-zones`.
pub trait ZoneDraftObject: Any + Send + Sync + std::fmt::Debug {
    fn as_any(&self) -> &dyn Any;
    fn into_any(self: Box<Self>) -> Box<dyn Any>;
    fn clone_box(&self) -> Box<dyn ZoneDraftObject>;
    fn eq_box(&self, other: &dyn ZoneDraftObject) -> bool;
}

/// Opaque prepared zone-change draft paired with its proposals.
#[derive(Debug)]
pub struct ZoneDraftHandle {
    proposals: Vec<ZoneProposal>,
    inner: Box<dyn ZoneDraftObject>,
}

impl ZoneDraftHandle {
    pub fn new(proposals: Vec<ZoneProposal>, inner: Box<dyn ZoneDraftObject>) -> Self {
        Self { proposals, inner }
    }

    pub fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }

    pub fn into_inner(self) -> Box<dyn Any> {
        self.inner.into_any()
    }
}

impl Clone for ZoneDraftHandle {
    fn clone(&self) -> Self {
        Self {
            proposals: self.proposals.clone(),
            inner: self.inner.clone_box(),
        }
    }
}

impl PartialEq for ZoneDraftHandle {
    fn eq(&self, other: &Self) -> bool {
        self.proposals == other.proposals && self.inner.eq_box(other.inner.as_ref())
    }
}

impl Eq for ZoneDraftHandle {}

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
    pub shared_use: Option<np_rules_state_data::events::replacement_order::RuleOccurrence>,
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

/// Object-safe boundary into unextracted `np-rules-native` subsystems and
/// `np-rules-events-zones`.
pub trait EventsDeparturesHost {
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

    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i32>, Error>;

    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        stat: EffectiveStat,
    ) -> Result<Option<i32>, Error>;

    fn attachment_flags(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> (bool, bool, bool);

    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;

    fn current_fixed_mana_cost(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Option<ManaCost>;

    // --- State mutations ---

    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &FaceUpExileProof,
    ) -> Result<Vec<PlayPermissionId>, StateError>;

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError>;

    fn clear_regeneration_damage(
        &self,
        state: &mut State,
        reference: ObjectRef,
    ) -> Result<(), StateError>;

    fn commit_ordered_counter_amounts(
        &self,
        state: &mut State,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError>;

    fn shuffle_library_under_top(
        &self,
        state: &mut State,
        owner: SeatId,
        top: &[ObjectRef],
    ) -> Result<(), StateError>;

    fn reveal_exact_library_top(
        &self,
        state: &mut State,
        owner: SeatId,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError>;

    // --- Combat ---

    fn attack_recipient_for_declaration(
        &self,
        state: &State,
        declaration: EventId,
        source: ObjectRef,
    ) -> Option<AttackRecipient>;

    fn validate_removal_from_combat(
        &self,
        state: &State,
        subject: ObjectRef,
    ) -> Result<(), Error>;

    fn remove_from_combat(
        &self,
        state: &mut State,
        subject: ObjectRef,
    ) -> Result<bool, Error>;

    // --- Scheduler ---

    fn original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<EventId>, EventError>;

    // --- Sibling `events` modules & `np-rules-events-zones` bridge ---

    fn ordered_removal_updates(
        &self,
        state: &State,
        counter: CounterKind,
        subjects: &[ObjectRef],
    ) -> Result<Vec<CounterAmountUpdate>, EventError>;

    fn capture_zone_before(
        &self,
        state: &State,
        catalog: &Catalog,
        departures: &[ZoneDeparture],
    ) -> Result<ZoneBeforeWindow, EventError>;

    fn zone_before_needs_departure_counters(&self, window: &ZoneBeforeWindow) -> bool;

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

    fn current_umbra_sources(
        &self,
        state: &State,
        catalog: &Catalog,
        wearer: ObjectRef,
    ) -> Result<Vec<UmbraLink>, Error>;

    fn publish_prior_zone_subscriptions(
        &self,
        state: &mut State,
        before: ZoneBeforeWindow,
        events: &[EventId],
    ) -> Result<(), EventError>;

    fn attacking_opponent_for_exile(
        &self,
        state: &State,
        actor: SeatId,
        discovery: EventId,
    ) -> Option<SeatId>;

    fn publish_discard_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), EventError>;

    fn publish_library_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        result: CommittedLibraryAction,
    ) -> Result<(), EventError>;

    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError>;

    fn tracks_defended_attack(&self, ability: &AbilityDefinition) -> bool;

    fn bound_enlist_donor(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        source: ObjectRef,
        controller: SeatId,
        definition: &str,
        program: &str,
        require_live: bool,
    ) -> Option<ObjectRef>;

    fn exact_source_attack_power(&self, condition: &PublicCondition) -> Option<i32>;

    fn append_committed_tap(
        &self,
        state: &mut State,
        plan: &TapPlan,
        cause: CommittedTapCause,
    ) -> Result<EventId, EventError>;

    fn publish_tap_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        plan: &TapPlan,
        cause: CommittedTapCause,
    ) -> Result<bool, EventError>;

    fn prepare_tap_plan(
        &self,
        state: &State,
        catalog: &Catalog,
        subject: ObjectRef,
        tapped: bool,
    ) -> Result<Option<TapPlan>, EventError>;

    fn has_leave_to_exile(&self, state: &State, object: ObjectRef) -> bool;

    fn is_step_begin(
        &self,
        state: &State,
        event: EventId,
        active: SeatId,
        step: Step,
    ) -> bool;

    fn replacement_order_next_offer(
        &self,
        candidates: Vec<Candidate>,
        apnap: &[SeatId],
        applied: &BTreeSet<Application>,
    ) -> Result<Option<ReplacementOffer>, EventError>;

    /// Returns `Ok(Some(draft))` when zone preparation completes without a
    /// separate destination replacement choice, or `Ok(None)` when awaiting.
    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Option<ZoneDraftHandle>, EventError>;

    fn commit_zone_change_before_publication_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraftHandle,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
        together: &mut dyn FnMut(&mut State) -> Result<(), EventError>,
    ) -> Result<Vec<ZoneArrival>, EventError>;

    fn move_zone_with_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        entry: EntryRequirement,
    ) -> Result<ZoneArrival, EventError>;
}

/// Borrowed read frame pairing immutable state, catalog, and [`EventsDeparturesHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    host: &'a dyn EventsDeparturesHost,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn EventsDeparturesHost) -> Self {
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
    pub fn host(&self) -> &'a dyn EventsDeparturesHost {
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
