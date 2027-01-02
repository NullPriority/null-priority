//! Extracted pure data types from `rules-runtime/src/game/effects.rs`.

pub mod basic_land_type;
pub mod bounded_hand_cast;
pub mod cast_targeted_graveyard;
pub mod champion;
pub mod choose_graveyard_return;
pub mod choose_mana;
pub mod choose_option;
pub mod choose_untap_lands;
pub mod cipher;
pub mod clash;
pub mod committed_sacrifice;
pub mod controlled_attachment_set;
pub mod copy_retarget;
pub mod counter_kind_choice;
pub mod counter_placement;
pub mod creature_type;
pub mod cumulative_upkeep;
pub mod death_returns;
pub mod delayed;
pub mod designations;
pub mod discard_draw_up_to;
pub mod discard_hands;
pub mod discover;
pub mod draws;
pub mod dungeon;
pub mod earthbend;
pub mod exile_top_choose;
pub mod exploit;
pub mod gain_control;
pub mod goad;
pub mod library;
pub mod library_piles;
pub mod optional;
pub mod optional_payment;
pub mod own_commander;
pub mod private_selection;
pub mod proliferate;
pub mod put_graveyard_targets_in_library;
pub mod reanimation_riders;
pub mod reveal_colored_hand;
pub mod search_departed_name;
pub mod search_named;
pub mod search_partition;
pub mod soulbond;
pub mod spell_names;
pub mod target_reveal;
pub mod tempt;
pub mod throne;
pub mod time_travel;
pub mod tokens;
pub mod tomb;
pub mod venture_wizard;
pub mod zone_results;

use crate::events::TriggerReceiptId;
pub use self::delayed::{DelayClock, DelayRepetition, DelayedTrigger, DelayedTriggerId};
pub use self::gain_control::ControlEffect;
pub use self::spell_names::SpellNameLedger;
pub use self::target_reveal::EffectResultReceipt;

use super::actions;
use super::artifacts::effect_operands::CanonicalEffect;
use super::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use super::artifacts::library::LibraryInstruction;
use super::artifacts::quantity::{AmountExpr, ObjectRead, QueryReduction};
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, CardId, CardType, Catalog,
    ControllerRelation, CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement};
use super::artifacts::instruction::{
    ChooseDamageSourceOutcome, ChooseDamageSourcePredicate, ConniveCardRef, ConnivePlayerRef,
    CopySpecOrigin, DeathExileScope, DestroyAllFollowup, EventObjectRef, LinkedReturnDestination,
    PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneSelection,
    SetLifeTotalValue, SourceLifeExchangeCharacteristic,
    StackCopyTargetMode, TemporaryCopyScope};
use super::combat;
use super::layers;
use super::events::{
    self, DamageContinuation, EventKind, ZoneContinuation, ZoneProposal};
use super::scheduler::{self, StackEntry, StackKind};
use super::state::{
    GameResult, ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};
pub use np_card_program::vocabulary::CREATURE_SUBTYPES;
use np_card_program::admission::invalid_artifact;
use np_card_program::vocabulary::activation::stack_activation;
pub use np_card_program::vocabulary::complete_creature_subtype_sequence;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EffectContinuation {
    pub frame: InstructionFrame,
    pub pending: PendingInstruction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub branch: Option<optional::OptionalBranch>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub instruction_path: Option<InstructionPath>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approved: Option<ApprovedOptional>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApprovedOptional {
    pub parent: InstructionPath,
    pub grant: scheduler::NativeDecisionReceipt}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionFrame {
    pub stack: StackId,
    pub card: CardId,
    pub ability: Option<AbilityId>,
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
    pub instruction: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<super::artifacts::cost::ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declared_modes: Vec<super::artifacts::cost::ModeId>,
    pub targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occurrence: Option<TriggerReceiptId>}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum PendingInstruction {
    RemoveCounters { request: counter_placement::CounterRemovalChoice },
    Damage {
        continuation: DamageContinuation},
    Zone {
        continuation: ZoneContinuation},
    RecycleGraveyards {
        request: zone_results::RecycleGraveyardsContinuation},
    Optional {
        request: optional::OptionalRequest},
    Library {
        request: library::LibraryRequest},
    Private {
        request: private_selection::PrivateChoice},
    PrivateMove {
        request: private_selection::PrivateMove},
    Apnap {
        request: private_selection::ApnapChoice},
    ApnapMove {
        request: private_selection::ApnapMove},
    SeatDrawOffer { seat: SeatId },
    Tomb { request: tomb::TombRequest },
    Throne { request: throne::ThroneRequest },
    CommittedSacrifice {
        request: committed_sacrifice::CommittedSacrificePending},
    Draw {
        request: draws::DrawHold},
    AuraReturn { request: death_returns::AuraReturn },
    RevealedAura {
        receipt: events::LibraryRevealReceipt,
        choice: crate::attachments::AuraEntryChoice},
    RevealedEntry {
        receipt: events::LibraryRevealReceipt,
        continuation: ZoneContinuation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attachment: Option<target_reveal::AuraHost>},
    Echo {
        request: actions::ResolutionManaRequest},
    CounterPayment {
        request: actions::ResolutionManaRequest},
    OptionalMana {
        request: optional::OptionalManaRequest},
    Soulbond {
        request: soulbond::SoulbondRequest},
    Champion { request: champion::ChampionRequest },
    CipherEncode { request: cipher::EncodeRequest },
    CipherMove { request: cipher::EncodeMove },
    CipherCopy { request: cipher::CopyRequest },
    ChampionMove { selected: Option<ObjectRef>, continuation: events::ZoneContinuation },
    ChooseAttackingTokenDestinations {
        request: tokens::attacking::AttackingTokenRequest},
    ControlledAttachmentSet {
        request: controlled_attachment_set::ControlledAttachmentChoice},
    PutGraveyardTargetsInLibrary {
        request: put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoice},
    MadnessCast {
        exiled_object: ObjectRef,
        path: InstructionPath},
    Discover {
        request: discover::DiscoverRequest},
    DiscoverMove {
        request: discover::DiscoverMove},
    DamageThenReanimate {
        continuation: DamageContinuation,
        targets: Vec<ObjectRef>,
        path: InstructionPath},
    ReturnOwnCommanderToHand {
        request: own_commander::ReturnOwnCommanderRequest},
    OwnedCommanderManaValue {
        request: own_commander::OwnedCommanderManaValueRequest},
    ChooseMana {
        request: choose_mana::ChooseManaRequest},
    ChooseOption {
        request: choose_option::ChooseOptionRequest},
    PublicLibraryPiles {
        request: Box<library_piles::PileRequest>},
    CopyRetarget {
        request: copy_retarget::CopyRetargetRequest},
    CreatureType {
        request: creature_type::Request},
    BasicLandType {
        request: basic_land_type::Request},
    DiscardHandsMove {
        request: discard_hands::DiscardHandsMove},
    OptionalHandRedraw {
        request: discard_hands::optional::Request},
    DiscardDrawUpTo {
        request: discard_draw_up_to::DiscardDrawUpToChoice},
    HandInspection {
        request: private_selection::hand_inspection::HandInspectionRequest},
    HandInspectionMove {
        request: private_selection::hand_inspection::HandInspectionMove},
    TargetLibraryInspection {
        request: private_selection::target_library_inspection::TargetLibraryInspectionRequest},
    TargetLibraryInspectionMove {
        request: private_selection::target_library_inspection::TargetLibraryInspectionMove},
    Exploit {
        request: exploit::ExploitRequest},
    ExploitZone {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source: Option<ObjectRef>,
        sacrificed: ObjectRef,
        controller: SeatId,
        continuation: ZoneContinuation},
    ChooseGraveyardOpponent {
        request: choose_graveyard_return::ChooseOpponentRequest},
    ChooseGraveyardReturn {
        request: choose_graveyard_return::ChooseGraveyardReturnRequest},
    GraveyardReturnZone {
        continuation: ZoneContinuation},
    GraveyardReturnDrawZone {
        seat: SeatId,
        continuation: ZoneContinuation},
    OptionalPayment {
        request: optional_payment::OptionalPaymentRequest},
    Proliferate {
        request: proliferate::ProliferateChoice},
    ReturnKeywordCounterChoice {
        request: reanimation_riders::ArrivalKeywordChoice},
    AdjustTargetCounterKinds {
        request: counter_kind_choice::CounterKindChoice},
    TimeTravel {
        request: time_travel::TimeTravelChoice},
    ChooseUntapLands {
        request: choose_untap_lands::ChooseUntapLandsChoice},
    DungeonCreatureUntap { request: dungeon::untap::Request },
    RevealColoredHand {
        request: reveal_colored_hand::RevealColoredHandChoice},
    SearchNamed {
        request: search_named::SearchNamedRequest},
    SearchDepartedName {
        request: Box<search_departed_name::Request>},
    SearchPartition {
        request: search_partition::Request},
    Clash {
        request: clash::Request},
    CumulativeUpkeepLife {
        request: cumulative_upkeep::LifeRequest},
    CumulativeUpkeepAddMana {
        request: cumulative_upkeep::ManaRequest},
    CumulativeUpkeepUnits {
        request: cumulative_upkeep::units::Request},
    CumulativeUpkeepObjects {
        request: cumulative_upkeep::ObjectRequest},
    CumulativeUpkeep {
        request: actions::ResolutionManaRequest},
    Extort {
        request: actions::ResolutionManaRequest},
    ModularTransfer {
        actor: SeatId,
        source: ObjectRef,
        target: u8,
        count: u32},
    GraftTransfer {
        actor: SeatId,
        source: ObjectRef,
        destination: ObjectRef},
    RingBearerChoice {
        request: tempt::RingBearerRequest},
    VentureRoomChoice {
        request: dungeon::VentureRoomRequest},
    Connive {
        actor: SeatId,
        permanent: ObjectRef,
        count: u32,
        path: InstructionPath,
        domain: PrivateDomain},
    FaceDownChoice {
        actor: SeatId,
        path: InstructionPath,
        domain: PrivateDomain},
    ManifestDread {
        actor: SeatId,
        path: InstructionPath,
        domain: PrivateDomain},
    AmassArmy {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        path: InstructionPath},
    PopulateChoice {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        path: InstructionPath},
    BolsterTie {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        amount: u32,
        path: InstructionPath},
    ChooseDamageSource {
        request: ChooseDamageSourceRequest},
    ChooseExiledForPlay {
        request: exile_top_choose::ChooseExiledForPlayRequest},
    DestroyAllReplacement {
        continuation: events::DestructionContinuation,
        path: InstructionPath},
    WizardCast {
        request: venture_wizard::WizardOffer},
    BoundedHandCast {
        request: bounded_hand_cast::BoundedHandCastRequest},
    CastTargetedGraveyard {
        request: cast_targeted_graveyard::CastTargetedGraveyardRequest},
    EffectMana}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceRequest {
    pub actor: SeatId,
    pub candidates: Vec<ObjectRef>,
    pub path: InstructionPath}

pub fn declared_mode_roster(entry: &crate::scheduler::types::StackEntry) -> &[crate::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| &paid.declaration.declared_modes)
    }
}

impl From<&crate::scheduler::types::StackEntry> for InstructionFrame {
    fn from(entry: &crate::scheduler::types::StackEntry) -> Self {
        Self {
            stack: entry.id,
            card: entry.object.program.card.clone(),
            ability: entry.object.program.ability.clone(),
            controller: entry.object.controller,
            source: entry.object.source,
            instruction: entry.instruction,
            mode: entry
                .paid_cost
                .as_ref()
                .and_then(|receipt| receipt.declaration.mode),
            declared_modes: declared_mode_roster(entry).to_vec(),
            targets: entry.object.targets.clone(),
            occurrence: entry.trigger_occurrence,
        }
    }
}
