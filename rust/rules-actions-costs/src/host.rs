//! Host boundary trait decoupling `np-rules-actions-payment` from unextracted
//! `np-rules-native` modules (`layers`, `events`, `combat`, `effects`, `scheduler`,
//! and sibling `actions` files outside the payment extraction set).

use np_card_program::artifacts::cost::ModeId;
use np_card_program::artifacts::object_predicate::{DamageHistoryFilter, StackItemFilter};
use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, ManaBundle, ManaColor, ManaCost, ManaOutput,
    ManaSpendRestriction, ObjectPredicate, Operation, TargetGroup, TargetRequirement,
};
use np_game_catalog::artifacts::Catalog;
use np_rules_state_data::actions::PaidCostReceipt;
use np_rules_state_data::artifacts::activation::ActivationSpec;
use np_rules_state_data::artifacts::cast_permissions::CastMethod;
use np_rules_state_data::artifacts::continuous::WardSacrificeScope;
use np_rules_state_data::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec};
use np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource;
use np_rules_state_data::combat::AttackRecipient;
use std::collections::BTreeMap;

use np_game_state::object_forms::RoomDoorTransition;
use np_rules_state_data::events::{
    DamageSource, DepartureCause, DepartureReceipt, Event, EventError, EventId, EventKind,
    PaidDepartureKind, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildMana;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, CommanderDesignationId, FaceState, ManaPool, ObjectRef, PlayPermissionId, Player,
    RoomDoor, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{Error, ManaModeId, Offer, Target};

use crate::events::{DepartureDemand, PaidCounterRemoval, ResolvedCounterLeg};
use crate::payment::PaymentPlan;

/// Priority window context passed to cost/route evaluation.
#[derive(Clone, Copy, Debug)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    #[inline]
    pub fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

/// Read stage passed to `read_quantity_wide`.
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

/// Subject being cast for prospective characteristic reads.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastingSubject {
    pub source: ObjectRef,
    pub actor: SeatId,
    pub origin: Zone,
}

/// Target evaluation context.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

impl TargetContext {
    #[inline]
    pub const fn announcing(actor: SeatId, source: ObjectRef) -> Self {
        Self {
            actor,
            source: Some(source),
            source_stack: None,
        }
    }
}

/// Owned active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Immutable portions of an announced ability body in printed mode order.
#[derive(Clone, Debug, Default)]
pub struct OwnedBoundAbilityBody {
    pub targets: Vec<TargetRequirement>,
    pub target_groups: Vec<TargetGroup>,
    pub instructions: Vec<Operation>,
    pub mode: Option<ModeId>,
}

/// Source authority for an offered cast path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OriginAuthority {
    Ordinary,
    Commander(CommanderDesignationId),
    PrintedPublicZone,
    Flashback,
    Escape,
    AlternateCost,
    GrantedExile(PlayPermissionId),
    GrantedGraveyard,
    GrantedFreeCast(Option<CommanderDesignationId>),
    ResolutionFreeCast(Option<CommanderDesignationId>),
    Prepared { hybrid: Option<ManaColor> },
}

/// Offered cast route identifier carried across `cast_costs` and `cast_paths`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OfferedCastRoute {
    Printed,
    PrintedPublicZone,
    GrantedPrinted,
    Flashback,
    GrantedFlashback,
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Disguise,
    Warp,
    AlternativeFixedMana,
    WebSlinging,
    GraveyardDiscard,
    GraveyardPaid,
    JumpStart,
    Aftermath,
    Harmonize,
    Offering,
    Sneak,
    WithoutManaCost,
    LibraryTopLife,
    Overload,
    GrantedOverload,
    Cleave,
    GrantedCleave,
    Awaken,
    GrantedAwaken,
}

/// Cast path returned by sibling `actions::cast_paths`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CastPath {
    pub method: CastMethod,
    pub authority: OriginAuthority,
    pub base: ManaCost,
    pub alternate_ability: Option<String>,
    pub face: FaceState,
}

impl CastPath {
    #[inline]
    pub fn prepared(&self) -> bool {
        matches!(self.authority, OriginAuthority::Prepared { .. })
    }

    #[inline]
    pub fn prepared_hybrid(&self) -> Option<ManaColor> {
        match self.authority {
            OriginAuthority::Prepared { hybrid } => hybrid,
            _ => None,
        }
    }

    #[inline]
    pub fn commander(&self) -> Option<CommanderDesignationId> {
        match self.authority {
            OriginAuthority::Commander(id) => Some(id),
            OriginAuthority::GrantedFreeCast(id) | OriginAuthority::ResolutionFreeCast(id) => id,
            _ => None,
        }
    }

    #[inline]
    pub fn permission(&self) -> Option<PlayPermissionId> {
        match self.authority {
            OriginAuthority::GrantedExile(id) => Some(id),
            _ => None,
        }
    }

    pub fn offered_route(&self) -> OfferedCastRoute {
        match (self.method, self.authority) {
            (CastMethod::Flashback, _) => OfferedCastRoute::Flashback,
            (CastMethod::GrantedFlashback, _) => OfferedCastRoute::GrantedFlashback,
            (CastMethod::Escape, _) => OfferedCastRoute::Escape,
            (CastMethod::Evoke, _) => OfferedCastRoute::Evoke,
            (CastMethod::Bestow, _) => OfferedCastRoute::Bestow,
            (CastMethod::Madness, _) => OfferedCastRoute::Madness,
            (CastMethod::Spectacle, _) => OfferedCastRoute::Spectacle,
            (CastMethod::Foretell, _) => OfferedCastRoute::Foretell,
            (CastMethod::Plot, _) => OfferedCastRoute::Plot,
            (CastMethod::Disguise, _) => OfferedCastRoute::Disguise,
            (CastMethod::Warp, _) => OfferedCastRoute::Warp,
            (CastMethod::AlternativeFixedMana, _) => OfferedCastRoute::AlternativeFixedMana,
            (CastMethod::WebSlinging, _) => OfferedCastRoute::WebSlinging,
            (CastMethod::GraveyardDiscard, _) => OfferedCastRoute::GraveyardDiscard,
            (CastMethod::GraveyardPaid, _) => OfferedCastRoute::GraveyardPaid,
            (CastMethod::JumpStart, _) => OfferedCastRoute::JumpStart,
            (CastMethod::Aftermath, _) => OfferedCastRoute::Aftermath,
            (CastMethod::Harmonize, _) => OfferedCastRoute::Harmonize,
            (CastMethod::Offering, _) => OfferedCastRoute::Offering,
            (CastMethod::Sneak, _) => OfferedCastRoute::Sneak,
            (CastMethod::WithoutManaCost, _) => OfferedCastRoute::WithoutManaCost,
            (CastMethod::LibraryTopLife, _) => OfferedCastRoute::LibraryTopLife,
            (CastMethod::Overload, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedOverload
            }
            (CastMethod::Overload, _) => OfferedCastRoute::Overload,
            (CastMethod::Cleave, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedCleave
            }
            (CastMethod::Cleave, _) => OfferedCastRoute::Cleave,
            (CastMethod::Awaken, OriginAuthority::GrantedExile(_)) => OfferedCastRoute::GrantedAwaken,
            (CastMethod::Awaken, _) => OfferedCastRoute::Awaken,
            (CastMethod::Printed, OriginAuthority::PrintedPublicZone) => {
                OfferedCastRoute::PrintedPublicZone
            }
            (CastMethod::Printed, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedPrinted
            }
            (CastMethod::Printed, _) => OfferedCastRoute::Printed,
        }
    }
}

/// Discount contributed by an additional cast path modifier.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct AdditionalCastDiscount {
    pub generic_reduction: i64,
    pub colored_reduction: [u32; 6],
}

impl AdditionalCastDiscount {
    /// Validate and sum Convoke taps (CR 702.51).
    pub fn validate_convoke(
        frame: &crate::layers::CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        choices: &[(ObjectRef, Option<ManaColor>)],
    ) -> Result<Self, Error> {
        use crate::data_ext::CharacteristicFactsExt as _;
        use np_card_program::artifacts::CardType;
        use np_rules_state_data::wire::ErrorCode;
        use std::collections::BTreeSet;

        let mut seen = BTreeSet::new();
        let mut discount = Self::default();
        for &(creature, chosen_color) in choices {
            if creature.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "A spell cannot tap itself to pay Convoke",
                ));
            }
            if !seen.insert(creature.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Convoke requires distinct creatures",
                ));
            }
            let card = frame.state().object(creature)?;
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Convoke requires untapped creatures controlled by the caster",
                ));
            }
            let Some(facts) = frame.current(creature)? else {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Convoke creature characteristics are unavailable",
                ));
            };
            if !facts.has_type(CardType::Creature) {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Only creatures may be tapped to pay Convoke",
                ));
            }
            match chosen_color {
                None => {
                    discount.generic_reduction = discount.generic_reduction.saturating_add(1);
                }
                Some(color) => {
                    if color == ManaColor::Colorless || !facts.colors.contains(&color) {
                        return Err(Error::new(
                            ErrorCode::IllegalAction,
                            "Convoke colored payment must match one of the tapped creature's colors",
                        ));
                    }
                    let slot = &mut discount.colored_reduction[color.index()];
                    *slot = slot.checked_add(1).ok_or_else(|| {
                        Error::new(ErrorCode::InvalidState, "Convoke color reduction overflow")
                    })?;
                }
            }
        }
        Ok(discount)
    }

    /// Validate and sum Delve exiles (CR 702.66).
    pub fn validate_delve(
        state: &State,
        actor: SeatId,
        spell_source: ObjectRef,
        exiles: &[ObjectRef],
    ) -> Result<Self, Error> {
        use np_rules_state_data::wire::ErrorCode;
        use std::collections::BTreeSet;

        let mut seen = BTreeSet::new();
        for &candidate in exiles {
            if candidate.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Delve cannot exile the spell being cast",
                ));
            }
            if !seen.insert(candidate.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Delve requires distinct graveyard cards",
                ));
            }
            if !crate::actions_root::escape_candidate_is_valid(state, actor, spell_source, candidate)
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Delve requires known face-up cards from the caster's own graveyard",
                ));
            }
        }
        Ok(Self {
            generic_reduction: i64::try_from(exiles.len()).unwrap_or(i64::MAX),
            colored_reduction: [0; 6],
        })
    }

    /// Validate and sum Improvise taps (CR 702.126).
    pub fn validate_improvise(
        frame: &crate::layers::CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        artifacts: &[ObjectRef],
    ) -> Result<Self, Error> {
        use crate::data_ext::CharacteristicFactsExt as _;
        use np_card_program::artifacts::CardType;
        use np_rules_state_data::wire::ErrorCode;
        use std::collections::BTreeSet;

        let mut seen = BTreeSet::new();
        for &artifact in artifacts {
            if artifact.id == spell_source.id {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "A spell cannot tap itself to pay Improvise",
                ));
            }
            if !seen.insert(artifact.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Improvise requires distinct artifacts",
                ));
            }
            let card = frame.state().object(artifact)?;
            if card.zone != Zone::Battlefield
                || card.controller != actor
                || card.phased_out
                || card.tapped
            {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Improvise requires untapped artifacts controlled by the caster",
                ));
            }
            let Some(facts) = frame.current(artifact)? else {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Improvise artifact characteristics are unavailable",
                ));
            };
            if !facts.has_type(CardType::Artifact) {
                return Err(Error::new(
                    ErrorCode::IllegalAction,
                    "Only artifacts may be tapped to pay Improvise",
                ));
            }
        }
        Ok(Self {
            generic_reduction: i64::try_from(artifacts.len()).unwrap_or(i64::MAX),
            colored_reduction: [0; 6],
        })
    }

    /// CR 702.41 Affinity generic cost reduction from matching controlled permanents.
    pub fn affinity_reduction(matching_permanents: u64, per_permanent: u16) -> Self {
        let units = i64::try_from(matching_permanents).unwrap_or(i64::MAX);
        Self {
            generic_reduction: units.saturating_mul(i64::from(per_permanent)),
            colored_reduction: [0; 6],
        }
    }

    /// Evaluate CR 702.41 Affinity generic reduction against a live read frame.
    pub fn affinity_for_predicate(
        frame: &crate::layers::CharacteristicRead<'_>,
        actor: SeatId,
        spell_source: ObjectRef,
        predicate: &ObjectPredicate,
    ) -> Result<Self, Error> {
        let context = MatchContext {
            controller: actor,
            source: Some(spell_source),
        };
        let mut matching = 0u64;
        for permanent in frame
            .state()
            .battlefield()
            .filter(|card| card.controller == actor && !card.phased_out)
        {
            if frame
                .current(permanent.reference())?
                .as_ref()
                .is_some_and(|facts| frame.host().matches_facts(facts, predicate, context))
            {
                matching = matching.saturating_add(1);
            }
        }
        Ok(Self::affinity_reduction(matching, 1))
    }
}

/// Harmonize tap-choice snapshot.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HarmonizeChoice {
    pub subject: ObjectRef,
    pub power: i32,
}

/// Ward cost classification.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WardCost {
    Mana(ManaCost),
    PayLife(u32),
    CollectEvidence(u16),
    DiscardOrGeneric(u16),
    Discard(u16),
    DiscardRandom,
    SacrificePermanent,
    Sacrifice(WardSacrificeScope),
}

impl From<WardCost> for np_rules_state_data::actions::WardPaymentCost {
    fn from(cost: WardCost) -> Self {
        match cost {
            WardCost::Mana(mana) => Self::Mana { mana, snow: 0 },
            WardCost::PayLife(amount) => Self::PayLife { amount },
            WardCost::CollectEvidence(minimum) => Self::CollectEvidence { minimum },
            WardCost::DiscardOrGeneric(generic) => Self::DiscardOrGeneric { generic },
            WardCost::Discard(count) => Self::Discard { count },
            WardCost::DiscardRandom => Self::DiscardRandom,
            WardCost::SacrificePermanent => Self::SacrificePermanent,
            WardCost::Sacrifice(scope) => Self::Sacrifice { scope },
        }
    }
}

/// Candidate ward trigger collected from target declarations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WardTriggerCandidate {
    pub permanent: ObjectRef,
    pub controller: SeatId,
    pub cost: WardCost,
}

/// Candidate attacker returnable for ninjutsu payment.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct NinjutsuReturnCandidate {
    pub attacker: ObjectRef,
    pub payer: SeatId,
    pub combat: EventId,
    pub recipient: AttackRecipient,
}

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

/// Host-issued draft receipt for zone-change transactions.
#[derive(Clone, Debug)]
pub struct ZoneDraft {
    pub token: u64,
    pub payload: Option<std::sync::Arc<dyn std::any::Any + Send + Sync>>,
}

#[derive(Clone, Debug)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// Opaque counter-payment token carried between `prepare_*` and `commit_counters_with_catalog`.
#[derive(Clone, Debug)]
pub struct PreparedCountersOpaque {
    pub payload: Vec<u8>,
    pub handle: Option<std::sync::Arc<dyn std::any::Any + Send + Sync>>,
}

/// Receipt emitted by `commit_counters_with_catalog`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CounterReceiptOpaque {
    pub event: EventId,
}

/// Object-safe host boundary for unextracted `np-rules-native` subsystems
/// (`layers`, `events`, `combat`, `effects`, `scheduler`, and sibling `actions`).
pub trait ActionsPaymentHost {
    // --- Layers / characteristics ---

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    fn prospective_disguise_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        subject: CastingSubject,
    ) -> Result<CharacteristicFacts, Error>;

    fn casting_characteristics_for_method(
        &self,
        state: &State,
        catalog: &Catalog,
        subject: CastingSubject,
        face: FaceState,
        bestow: bool,
    ) -> Result<CharacteristicFacts, Error>;

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;

    fn component_ability_active(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        owner: &CardDefinition,
        ability_id: &str,
    ) -> bool;

    fn current_fixed_mana_cost(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<ManaCost>, Error>;

    fn matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        query: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;

    fn matches_facts(
        &self,
        facts: &CharacteristicFacts,
        query: &ObjectPredicate,
        context: MatchContext,
    ) -> bool;

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability_id: &str,
    ) -> Result<bool, Error>;

    fn offered_cast_route(&self, offer: &Offer) -> Option<OfferedCastRoute>;

    fn current_turn_events(&self, state: &State) -> Result<Vec<Event>, Error>;

    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error>;

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: MatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error>;

    fn public_effect_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        context: MatchContext,
        recipient: Option<ObjectRef>,
    ) -> Result<bool, Error>;

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        context: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error>;

    fn turn_events_count(&self, state: &State, catalog: &Catalog) -> usize;

    // --- Events / departures / life / tap / counters / mana ---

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
        source: Option<DamageSource>,
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;

    fn pay_activation_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        payer: SeatId,
        source: ObjectRef,
        ability: &str,
        amount: u32,
    ) -> Result<EventId, EventError>;

    fn pay_selected_tap(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<EventId, EventError>;

    fn validate_selected_tap_payment(
        &self,
        state: &State,
        event: EventId,
        object: ObjectRef,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
    ) -> Result<(), EventError>;

    fn move_zones_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>,
    ) -> Result<Vec<ZoneArrival>, EventError>;

    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;

    fn publish_effect_discard(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        owner: SeatId,
        arrivals: &[ZoneArrival],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError>;

    fn publish_hand_disclosure(
        &self,
        state: &mut State,
        cause: Option<EventId>,
        kind: EventKind,
    ) -> Result<EventId, EventError>;

    fn revealed_payment_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        source: ObjectRef,
        ability: &str,
        slot: CostSlotId,
        object: ObjectRef,
        require_colorless: bool,
    ) -> Result<EventId, Error>;

    fn paid_selected_departure<'a>(
        &self,
        state: &'a State,
        reference: ObjectRef,
        event: EventId,
        payer: SeatId,
        ability: &str,
        slot: CostSlotId,
        occurrence: u16,
        kind: PaidDepartureKind,
    ) -> Result<&'a DepartureReceipt, EventError>;

    fn prepare_resolved_counters_with_actor(
        &self,
        state: &State,
        legs: Vec<ResolvedCounterLeg>,
        actor: Option<SeatId>,
    ) -> Result<PreparedCountersOpaque, EventError>;

    fn prepare_selected_counter_payment(
        &self,
        state: &State,
        paid: &PaidCounterRemoval,
        include_suspended_exile: bool,
    ) -> Result<PreparedCountersOpaque, EventError>;

    fn commit_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        prepared: PreparedCountersOpaque,
    ) -> Result<Vec<CounterReceiptOpaque>, EventError>;

    fn damage_source_for_resolution(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
        sealed: Option<DamageSource>,
    ) -> Result<Option<DamageSource>, EventError>;

    fn mana_modes(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        output: &ManaOutput,
    ) -> Result<Vec<(ManaModeId, ManaBundle)>, Error>;

    fn quote_mana_lots(
        &self,
        state: &State,
        catalog: &Catalog,
        proposal: &crate::events::ManaProductionProposal,
    ) -> Result<Vec<crate::events::ManaLotSpec>, EventError>;

    fn random_below(
        &self,
        state: &mut State,
        stream: Option<&str>,
        upper: u64,
    ) -> Result<u64, Error>;

    fn opponent_colorless_land_count(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<u32, Error>;

    fn cast_has_printed_x(&self, catalog: &Catalog, ability: &str) -> bool;

    fn is_paid_sacrifice_mana_output(&self, output: &ManaOutput) -> bool;

    // --- Combat ---

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId>;

    fn declaration_id(&self, state: &State) -> Option<EventId>;

    fn ninjutsu_return_candidates(
        &self,
        catalog: &Catalog,
        state: &State,
        actor: SeatId,
    ) -> Result<Vec<NinjutsuReturnCandidate>, Error>;

    fn commit_attacking_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entering: EnteringAttack,
    ) -> Result<Option<EventId>, Error>;

    // --- Rooms & Ninjutsu zone transactions ---

    fn apply_room_unlock_cost_modifiers(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        base: ManaCost,
    ) -> Result<ManaCost, Error>;

    fn unlock_room_door(
        &self,
        state: &mut State,
        object: ObjectRef,
        actor: SeatId,
        door: RoomDoor,
    ) -> Result<RoomDoorTransition, Error>;

    fn publish_room_unlocked(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: Option<EventId>,
        source: ObjectRef,
        door: RoomDoor,
        became_fully_unlocked: bool,
    ) -> Result<(), Error>;

    fn move_zone_for_cost(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        cause: DepartureCause,
        demand: DepartureDemand,
    ) -> Result<ZoneArrival, Error>;

    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<ZoneProgress, Error>;

    fn commit_zone_change_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: ZoneDraft,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<Vec<ZoneArrival>, Error>;

    // --- Effects ---

    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId>;

    fn payment_modifiers(
        &self,
        state: &State,
        actor: SeatId,
        authored: Option<&CostSpec>,
    ) -> Vec<CostPaymentModifier>;

    fn active_static_payment_grants(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        card: &Card,
        face: FaceState,
        method: CastMethod,
    ) -> Result<Vec<StaticCastPaymentSource>, Error>;

    fn controller_at_payment(&self, state: &State, at: EventId, source: ObjectRef) -> Option<SeatId>;

    // --- State queries needing rules-runtime helpers ---

    fn eligible_restricted_mana(
        &self,
        state: &State,
        seat: SeatId,
        permits: &dyn Fn(&ManaSpendRestriction) -> bool,
    ) -> Result<(ManaPool, ManaPool), Error>;

    fn snow_pool(
        &self,
        state: &State,
        seat: SeatId,
        allow_creature_only: bool,
    ) -> Result<ManaPool, Error>;

    fn next_spell_cost_reduction(
        &self,
        state: &State,
        actor: SeatId,
        facts: &CharacteristicFacts,
        face_down: bool,
    ) -> i64;

    // --- Sibling actions modules ---

    fn activation_available_in(
        &self,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        card: &Card,
        spec: &ActivationSpec,
        ability: &AbilityId,
        context: Option<PriorityContext>,
    ) -> Result<bool, Error>;

    fn activation_commit_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        plan: PaymentPlan,
    ) -> Result<ManaBundle, Error>;

    fn synthesized_intrinsic_mana_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Vec<AbilityDefinition>, Error>;

    fn synthesized_intrinsic_mana_ability(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        ability_id: &str,
    ) -> Result<Option<AbilityDefinition>, Error>;

    fn cast_paths_for_window(
        &self,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        definition: &CardDefinition,
        resolving: Option<ChildMana>,
    ) -> Result<Vec<CastPath>, Error>;

    fn cast_source_paths(
        &self,
        state: &State,
        catalog: &Catalog,
        player: &Player,
        context: PriorityContext,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<Vec<CastPath>, Error>;

    fn commander_flashback_reduction(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
    ) -> Result<u32, Error>;

    fn disguise_spell_program(&self) -> AbilityDefinition;

    fn harmonize_choices(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        source: ObjectRef,
        ability: &AbilityDefinition,
    ) -> Result<Vec<HarmonizeChoice>, Error>;

    fn harmonize_matches_offer(&self, offer: &Offer, choice: Option<HarmonizeChoice>) -> bool;

    fn harmonize_priced_spell(
        &self,
        definition: &CardDefinition,
        ability: &AbilityDefinition,
        tap: bool,
    ) -> Result<AbilityDefinition, Error>;

    fn prepared_cast_matches_offer(&self, offer: &Offer, color: Option<ManaColor>) -> bool;

    fn sneak_in_window(&self, state: &State, actor: SeatId) -> bool;

    fn bound_ability_body(
        &self,
        ability: &AbilityDefinition,
        paid: Option<&PaidCostReceipt>,
    ) -> Result<OwnedBoundAbilityBody, Error>;

    fn bound_mode_parts_for_entry(
        &self,
        ability: &AbilityDefinition,
        entry: &StackEntry,
    ) -> Result<Vec<OwnedBoundAbilityBody>, Error>;

    fn collect_ward_trigger_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        targets: &[Target],
    ) -> Result<Vec<WardTriggerCandidate>, Error>;

    fn legal_target_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
    ) -> Result<Vec<Target>, Error>;

    fn stack_item_targets_match(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        entry: &StackEntry,
        filter: StackItemFilter,
    ) -> Result<bool, Error>;

    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;

    fn matches_damage_history_before(
        &self,
        state: &State,
        target: ObjectRef,
        actor: SeatId,
        filter: &DamageHistoryFilter,
        before: Option<EventId>,
    ) -> bool;
}
