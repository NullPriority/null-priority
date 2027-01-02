//! Extracted pure data types from `rules-runtime/src/game/events.rs`.

pub mod counters;
pub mod damage;
pub mod departures;
pub mod destruction_regeneration;
pub mod entry_precommit;
pub mod event_context;
pub mod event_time_index;
pub mod initiative;
pub mod library_disclosure;
pub mod library_results;
pub mod life_replacement;
pub mod modifiers;
pub mod occurrences;
pub mod replacement_order;
pub mod subscriptions;
pub mod tap;
pub mod triggers;
pub mod turn_occurrences;
pub mod zone;

use crate::effects::{DelayClock, DelayedTriggerId};
pub use np_game_types::identity::EventId;
pub use self::counters::CounterPaymentCause;
pub use self::damage::{
    CombatDamageSourceFacts, CounterRemovalSpec, DamageBasis, DamageContinuation, DamageKeywords,
    DamageModifier, DamageModifierEffect, DamageProposal, DamageProtectionFacts, DamageScope,
    DamageSource, DamageTarget, DynamicShieldFilter, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption,
    ReplacementSelection, SourceColors};
pub use self::departures::{
    AttachmentFacts, AttackFacts, DepartureCause, DepartureFacts, DepartureHistory,
    DepartureReceipt, PaidDepartureKind, QuantityDemand, QuantitySeal};
pub use self::destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation,
    DestructionOption, DestructionProposal, DestructionReplacement, DestructionSelection};
pub use self::event_context::ZoneChangeParticipants;
pub use self::initiative::InitiativeOrigin;
pub use self::library_disclosure::{ExileFace, LibraryRevealReceipt};
pub use self::library_results::LibraryActionKind;
pub use self::occurrences::{TargetedPermanent, TriggerContext, TriggerReceiptId};
pub use self::subscriptions::{
    BoundMember, DrawFacts, EntryPaidMethod, PaidEntryCopyReceipt, TriggerUsage, ZoneDetails};
pub use self::tap::{CommittedTapCause, SelectedTapPayment};
pub use self::triggers::{Trigger, TriggerId, TriggerOrder, TriggerSpec};
pub use self::zone::{
    AttackingHandEntry, ConditionalEntryCounter, LibraryPlacement, MadnessRedirect, ZoneArrival,
    ZoneChoice, ZoneChoiceKind, ZoneContinuation, ZoneDeparture, ZoneOptions, ZoneProposal,
    ZoneSelection};

use super::artifacts::{AbilityId, Catalog, ManaColor};
use super::layers::CharacteristicFacts;
use super::scheduler::SchedulerEvent;
use super::state::{ObjectRef, SeatId, State, StateError, Zone};
use super::wire::Target;
use serde::{Deserialize, Serialize};
pub use np_game_types::error::EventError;

/// A public attachment reference captured by the authorized activation owner.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationAttachmentSnapshot {
    pub equipped: Option<ObjectRef>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    pub id: EventId,
    pub cause: Option<EventId>,
    pub kind: EventKind}

/// Locked Offering price and the exact sacrifice occurrence paid for the cast.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OfferingPayment {
    pub subject: ObjectRef,
    pub departure: EventId,
    pub credit: crate::artifacts::ManaCost,
    pub colored: [u32; 6],
    pub generic: u64}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "data", rename_all = "snake_case")]
pub enum EventKind {
    Scheduler(SchedulerEvent),
    Combat(super::combat::CombatEvent),
    StateBased(super::sba::SbaEvent),
    InitiativeChanged {
        previous: Option<SeatId>,
        current: Option<SeatId>,
        origin: initiative::InitiativeOrigin},
    DungeonEntered {
        owner: SeatId,
        visit: super::effects::dungeon::DungeonVisit,
        source: ObjectRef,
        mode: super::effects::dungeon::VentureMode},
    DungeonCompleted {
        owner: SeatId,
        visit: super::effects::dungeon::DungeonVisit,
        source: ObjectRef},
    TriggerDiscovered {
        occurrence: Trigger},
    LandPlayed {
        seat: SeatId,
        land: ObjectRef},
    /// The exact exile movement is the cause. A foretold face stays private.
    HandExileSpecialAction {
        seat: SeatId,
        action: crate::wire::ExileForLaterKind,
        spent: super::state::ManaPool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>},
    ManaAdded {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        color: ManaColor,
        amount: u32},
    ManaProduced {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: [u32; 6],
        #[serde(default, skip_serializing_if = "Option::is_none")]
        input_spent: Option<crate::artifacts::ManaBundle>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        restriction: Option<crate::artifacts::ManaSpendRestriction>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        treasure: bool},
    TriggeredManaProduced {
        seat: SeatId,
        producer: ObjectRef,
        provider: ObjectRef,
        ability: AbilityId,
        bundle: crate::artifacts::ManaBundle,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        treasure: bool},
    DayNightChanged {
        previous: Option<crate::effects::designations::DayNightDesignation>,
        current: crate::effects::designations::DayNightDesignation},
    PermanentTransformed {
        before: CharacteristicFacts,
        after: CharacteristicFacts,
        from_face: super::state::FaceState,
        to_face: super::state::FaceState},
    TapChanged {
        before: CharacteristicFacts,
        tapped: bool,
        cause: CommittedTapCause,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payment: Option<SelectedTapPayment>},
    LibraryAction {
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind},
    ManaUndone {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: crate::artifacts::ManaBundle,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool},
    SpellManaPaid {
        seat: SeatId,
        source: ObjectRef,
        spent: crate::state::ManaPool},
    ResolutionManaPaid {
        stack: crate::state::StackId,
        payer: SeatId,
        spent: super::state::ManaPool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_spell: Option<crate::state::StackId>},
    Cycled {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        discard_event: EventId},
    /// CR 701.31a: emitted once when a permanent transitions from not monstrous
    /// to monstrous. Never emitted when the permanent is already monstrous.
    BecameRenowned {
        permanent: CharacteristicFacts},
    BecameMonstrous {
        permanent: ObjectRef,
        controller: SeatId,
        amount: u32},
    /// CR 701.39a: emitted when a permanent is exerted as part of an optional
    /// attack cost, linked to the exact companion trigger `linked_program`.
    PermanentExerted {
        permanent: ObjectRef,
        controller: SeatId,
        linked_program: String},
    /// CR 702.110b/c: emitted when an exploit ability's controller actually
    /// sacrifices a creature as that ability resolves while the exploiting
    /// creature is on the battlefield (or sacrifices itself).
    Exploited {
        source: ObjectRef,
        sacrificed: ObjectRef,
        controller: SeatId,
        zone_event: EventId},
    FixedAlternateAuthorized {
        seat: SeatId,
        source: ObjectRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        land: Option<CharacteristicFacts>},
    AbilityActivated {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        equipment_attachment: Option<ActivationAttachmentSnapshot>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payer_cost: Option<super::artifacts::activation_requirements::PayerCostReceipt>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        permanent_types: Vec<super::artifacts::CardType>,
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
        /// Fixed at announcement, even if a price modifier later leaves play.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        waterbend: Option<super::artifacts::cost::WaterbendPayment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        loyalty_x: Option<u32>,
        /// Authored mana X for a Channel damage activation, sealed at commitment.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        channel_x: Option<u32>},
    TargetsAnnounced {
        stack: super::state::StackId,
        actor: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        targets: Vec<Target>,
        permanents: Vec<TargetedPermanent>},
    GraveyardFlashbackExpired { turn: u64 },
    GraveyardFlashbackGranted {
        actor: SeatId,
        source: super::state::StackId,
        ability: AbilityId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mode: Option<super::artifacts::cost::ModeId>,
        cards: Vec<ObjectRef>},
    PrintedManaSymbolPaid {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        // LifeChanged points to this payment via its cause. The journal
        // validates that exact debit before the cast, without a forward ID.
        payment: super::artifacts::cost::PrintedSymbolPayment},
    ColoredLifeReductionPaid {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        payments: Vec<super::actions::colored_life::Payment>},
    StaticCastPaymentCommitted {
        spell: ObjectRef,
        actor: SeatId,
        ability: AbilityId,
        payments: Vec<super::artifacts::static_payment::StaticCastPayment>},
    TemporaryGrantCopyDeclared {
        original: super::state::StackId,
        copy: super::state::StackId,
        controller: SeatId,
        source: ObjectRef,
        program: super::scheduler::ProgramRef,
        target: Target,
        activation: Option<EventId>},
    TemporaryActivationGranted {
        recipient: ObjectRef,
        stack: super::state::StackId},
    SpellModifiersGranted {
        stack: super::state::StackId,
        controller: SeatId,
        benefits: Vec<crate::artifacts::instruction::CastBenefit>},
    OptionalHandRedrawDecision {
        stack: crate::state::StackId,
        path: crate::artifacts::instruction_path::InstructionPath,
        seat: SeatId,
        accepted: bool},
    OptionalHandRedrawCommitted {
        stack: crate::state::StackId,
        path: crate::artifacts::instruction_path::InstructionPath},
    SpellCast {
        seat: SeatId,
        source: ObjectRef,
        origin: Zone,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        kicker_paid: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        warped: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        evoked: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        offering: Option<OfferingPayment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        announced_x: Option<u32>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        addons: Vec<crate::artifacts::cost::DeclaredAddon>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        default_destination: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<CharacteristicFacts>},
    ZoneChanged {
        from: Option<ObjectRef>,
        origin: Zone,
        to: Option<ObjectRef>,
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry: Option<CharacteristicFacts>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        details: Option<ZoneDetails>},
    UnlimitedHandSizeGranted { player: SeatId, timestamp: u64 },
    DieRolled {
        source: ObjectRef,
        stack: crate::state::StackId,
        roller: SeatId,
        sides: u8,
        result: u8},
    Investigated { seat: SeatId },
    TokensCreated {
        creator: SeatId,
        turn_sequence: u64,
        objects: Vec<ObjectRef>},
    UpkeepAnchored {
        active: SeatId,
        timestamp: u64,
        previous: Option<EventId>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        imported_previous_control_clock: Option<u64>,
        echo_eligible: Vec<ObjectRef>},
    LibraryShuffled {
        owner: SeatId},
    LibraryTopRevealed {
        owner: SeatId,
        object: ObjectRef,
        definition: crate::artifacts::CardId},
    SelectedLibraryRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>},
    ForetoldCardsRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>},
    DisguiseRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>},
    HandRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>},
    CastCreatureRevealPaid {
        owner: SeatId,
        source: ObjectRef,
        ability: crate::artifacts::AbilityId,
        slot: crate::artifacts::cost::CostSlotId,
        object: ObjectRef,
        colorless: bool,
        power: Option<i32>,
        mana_value: u32},
    HandLooked {
        viewer: SeatId,
        owner: SeatId,
        count: usize},
    EffectDiscarded {
        actor: SeatId,
        owner: SeatId,
        members: Vec<EventId>},
    FaceUpExiled {
        actor: SeatId,
        price: super::state::PermittedPlayPrice,
        issued_own_turn: u64,
        #[serde(default, skip_serializing_if = "super::state::PlayPermissionDuration::is_default")]
        duration: super::state::PlayPermissionDuration,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        issued_turn: Option<u64>,
        contents: Vec<ExileFace>},
    /// Public only after payment and the in-place turn. The cause identifies
    /// the original manifest receipt on this exact battlefield incarnation.
    TurnedFaceUp {
        permanent: ObjectRef,
        controller: SeatId,
        facts: Box<CharacteristicFacts>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        spent_sources: Vec<super::state::SpentManaPortion>},
    ObjectManifested {
        object: ObjectRef,
        controller: SeatId},
    AdditionalLandPlayGranted {
        seat: SeatId,
        turn: u64},
    ZoneCohort {
        members: Vec<BoundMember>},
    CardDrawn {
        seat: SeatId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<DrawFacts>},
    LifeChanged {
        seat: SeatId,
        delta: i32},
    PlayerSpeedChanged {
        seat: SeatId,
        before: Option<u8>,
        after: u8},
    LifeGained {
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>},
    EntryLifePaid {
        seat: SeatId,
        amount: u32},
    ActivationLifePaid {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        amount: u32},
    LifeLost {
        seat: SeatId,
        amount: u32,
        source: DamageSource},
    ControlChanged {
        permanent: ObjectRef,
        owner: SeatId,
        previous: SeatId,
        controller: SeatId},
    PermanentPhased {
        active: SeatId,
        phased_in: Vec<ObjectRef>,
        phased_out: Vec<ObjectRef>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        enlisted_power: Vec<(ObjectRef, i32)>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        attached_damage_sources: Vec<DamageSource>},
    AttackerBecameBlocked {
        attacker: ObjectRef,
        controller: SeatId,
        attached: Vec<ObjectRef>},
    CreatureKept { seat: SeatId, creature: ObjectRef },
    /// A same-turn rule amendment with one exact battlefield incarnation exempted.
    LoneBlockerChosen { defender: SeatId, except: Option<ObjectRef>, turn: u64 },
    PermanentKeptByType {
        seat: SeatId,
        chooser: SeatId,
        permanent: ObjectRef,
        role: crate::artifacts::private_selection::KeepPermanentRole},
    GoadDesignationCleared { permanent: ObjectRef },
    PermanentGoaded {
        permanent: ObjectRef,
        goader: SeatId,
        expiry: super::state::GoadExpiry},
    Mutated {
        permanent: ObjectRef,
        merged_card: crate::artifacts::CardId},
    /// CR 716.2a: emitted when a Class permanent's level advances to `level` (2 or 3).
    RoomUnlocked {
        permanent: ObjectRef,
        controller: SeatId,
        door: super::state::RoomDoor,
        unlocked_mask: u8},
    ClassLevelChanged {
        permanent: ObjectRef,
        controller: SeatId,
        level: u8},
    SoulbondPaired {
        first: ObjectRef,
        second: ObjectRef,
        controller: SeatId,
        pair: u64},
    AttachmentChanged {
        source: ObjectRef,
        target: ObjectRef,
        previous: Option<ObjectRef>},
    PlayerAttachmentChanged {
        source: ObjectRef,
        target: SeatId,
        previous: Option<SeatId>},
    CounterRemoved {
        subject: ObjectRef,
        counter: String,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payment: Option<CounterPaymentCause>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        actor: Option<SeatId>},
    CounterPlaced {
        subject: ObjectRef,
        counter: String,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        actor: Option<SeatId>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        was_creature: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient_controller: Option<SeatId>},
    Damage {
        source: DamageSource,
        target: DamageTarget,
        attempted: u32,
        dealt: u32,
        combat: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        assigned_target: Option<DamageTarget>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat_source: Option<CombatDamageSourceFacts>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        affected: Option<SeatId>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        equipment: Vec<crate::attachments::AttachedCombatObserver>},
    /// Public characteristic count sealed immediately before a player left the game.
    DepartedPlayerArtifactCount { seat: SeatId, count: u32 },
    /// Exact attachments to the damaged creature when the causal damage was committed.
    EventObjectAttachmentObservers {
        creature: ObjectRef,
        providers: Vec<ObjectRef>},
    DamageRecipientSoulbond {
        recipient: ObjectRef,
        partner: ObjectRef},
    DamageRecipientAttachments {
        creature: ObjectRef,
        providers: Vec<ObjectRef>},
    RegenerationShieldCreated {
        subject: ObjectRef,
        creator: SeatId,
        stack: crate::state::StackId,
        slot: u16,
        expires_in_turn: u64},
    RegenerationSourceShieldCreated {
        subject: ObjectRef,
        creator: SeatId,
        stack: crate::state::StackId,
        expires_in_turn: u64,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        controlled_creature: Option<CharacteristicFacts>},
    RegenerationApplied {
        subject: ObjectRef,
        shield: EventId,
        cause: DestructionCause,
        marked_damage: u32,
        deathtouch_damage: bool,
        removed_from_combat: bool},
    UmbraArmorApplied {
        subject: ObjectRef,
        aura: ObjectRef,
        stamp: u64,
        cause: DestructionCause,
        marked_damage: u32,
        deathtouch_damage: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        aura_departure: Option<EventId>},
    DamageReplaced {
        modifier: ModifierId,
        target: DamageTarget,
        previous_amount: u32,
        resulting_amount: u32},
    DamagePrevented {
        modifier: ModifierId,
        target: DamageTarget,
        amount: u32},
    /// CR 702.55: the card exiled by haunt and the exact creature it haunts.
    HauntLinked { exile: ObjectRef, haunted: ObjectRef, owner: SeatId, card: String, death: EventId },
    DelayedTriggerFired {
        trigger: DelayedTriggerId,
        controller: SeatId,
        clock: DelayClock,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        boundary: Option<EventId>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        referred: Vec<ObjectRef>}}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventState {
    pub journal: Vec<Event>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub event_time: Option<event_time_index::EventTimeIndex>,
    #[serde(default, skip_serializing_if = "event_id_is_zero")]
    pub prefix_through: EventId,
    #[serde(default, skip_serializing_if = "DepartureHistory::is_empty")]
    pub departures: DepartureHistory,
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub private_zone_links: std::collections::BTreeMap<EventId, departures::PrivateZoneLink>,
    #[serde(default, skip_serializing_if = "subscriptions::TriggerUsage::is_empty")]
    pub trigger_usage: subscriptions::TriggerUsage,
    #[serde(default, skip_serializing_if = "subscriptions::DrawHistory::is_empty")]
    pub draws: subscriptions::DrawHistory,
    #[serde(
        default,
        skip_serializing_if = "turn_occurrences::TurnOccurrences::is_empty"
    )]
    pub turn_occurrences: turn_occurrences::TurnOccurrences,
    pub damage: damage::ModifierState,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub life_gain_prohibition: Option<life_replacement::TurnGainProhibition>,
    #[serde(
        default,
        skip_serializing_if = "destruction_regeneration::RegenerationState::is_empty"
    )]
    pub regeneration: destruction_regeneration::RegenerationState,
    pub triggers: triggers::TriggerState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub attack_departures: Vec<departures::LegacyAttackDeparture>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub damage_departures: Vec<departures::LegacyDamageDeparture>}

pub fn event_id_is_zero(event: &EventId) -> bool {
    event.0 == 0
}
