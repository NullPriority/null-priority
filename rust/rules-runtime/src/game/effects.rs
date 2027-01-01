//! Executes one closed card instruction within the scheduler's transaction.

pub(crate) mod bounded_hand_cast;
pub(crate) mod cast_targeted_graveyard;
pub(crate) mod cipher;
pub(crate) mod spell_gift;
pub(crate) mod connive;
pub(crate) mod counter_placement;
pub(crate) mod earthbend;
pub(crate) mod discover;
pub(crate) mod own_commander;
pub(crate) mod goad;
pub(crate) mod kinship;
pub(crate) mod manifest;

pub(crate) mod damage_recipient_tokens;

use super::actions;
use super::artifacts::effect_operands::CanonicalEffect;
use super::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use super::artifacts::library::LibraryInstruction;
use super::artifacts::quantity::{AmountExpr, ObjectRead, QueryReduction};
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, CardId, CardType, Catalog,
    ControllerRelation, CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement,
};
use super::artifacts::instruction::{
    ChooseDamageSourceOutcome, ChooseDamageSourcePredicate, ConniveCardRef, ConnivePlayerRef,
    CopySpecOrigin, DeathExileScope, DestroyAllFollowup, EventObjectRef, LinkedReturnDestination,
    PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneSelection,
    SetLifeTotalValue, SourceLifeExchangeCharacteristic,
    StackCopyTargetMode, TemporaryCopyScope,
};
use super::combat;
use super::layers;
use super::events::{
    self, DamageContinuation, DamageProgress, EventKind, ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::scheduler::{self, StackEntry, StackKind, TriggerReceiptId};
use super::state::{
    GameResult, ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use super::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) mod admission;
pub use admission::validate_ability_operations;
mod amounts;
mod batch;
mod basic_land_type;
mod bindings;
mod choose_mana;
mod choose_option;
mod public_object_choice;
mod lone_blocker;
mod attack_milestone;
mod attack_modifiers;
mod keyword_share;
mod choose_untap_lands;
mod conditional_counter;
mod conditional_zone_moves;
mod conditional_destruction;
mod controlled_attachment_set;
mod creature_type;
mod creature_modifiers;
mod land_animation;
/// CR 205.3m vocabulary shared by creature-type choices and the native lowerer.
pub const CREATURE_SUBTYPES: &[&str] = creature_type::TYPES;
pub(crate) mod counter_followup;
mod cumulative_upkeep;
mod death_combat;
pub(crate) mod death_returns;
pub(crate) use death_combat::is_reflexive_own_death_power;
pub(crate) mod delayed;
mod delayed_schedule;
pub mod designations;
pub(crate) mod day_night;
pub(crate) mod cases;
mod discard_draw_up_to;
mod discard_hands;
pub(crate) use discard_hands::optional::validate_history as validate_optional_hand_redraw_history;
mod return_random_gy;
mod token_die;
mod draws;
mod seat_draw_offer;
mod result_draws;
pub(crate) mod venture_wizard;
mod echo;
mod choose_graveyard_return;
pub(crate) mod exile_top_choose;
mod exploit;
mod extra_combat;
pub(crate) use extra_combat::untap_turn_attackers;
mod selection_targets;
pub(crate) mod gain_control;
mod gain_control_set;
mod player_hit;
#[allow(unused_imports)]
pub(crate) use gain_control::{
    ControlEffect, eliminate_players_release, expire_end_of_turn_control,
    prune_stale_control_effects, synchronize_control_effects, validate_control_journal,
};
pub mod intrinsic;
mod library;
mod library_piles;
mod parley;
pub(crate) use library::AuthorizedLibraryPrompt;
pub(crate) mod champion;
pub(crate) mod linked_exile;
mod reanimation;
mod reanimation_riders;
mod mana_op;
mod mode_body;
mod modal_occurrence;
mod modifiers;
mod move_library;
mod normalized;
mod optional;
mod optional_payment;
mod path;
mod prevention;
mod committed_sacrifice;
pub(crate) mod tomb;
pub(crate) mod throne;
pub mod private_selection;
mod proliferate;
mod counter_kind_choice;
mod time_travel;
mod put_graveyard_targets_in_library;
mod remove_from_combat;
mod reveal_colored_hand;
mod revealed_exile;
pub(crate) mod reveal_until;
mod search_named;
mod search_departed_name;
mod search_partition;
mod clash;
mod soulbond;
pub(crate) mod spell_names;
pub(crate) mod spell_grants;
pub(crate) mod static_payment;
pub(crate) mod temporary_activation;
mod tap_state;
mod target_reveal;
pub(crate) mod dungeon;
pub(crate) mod venture_limits;
pub(crate) mod tempt;
pub(crate) use private_selection::{AuthorizedPrivatePrompt, PrivateOperand};
pub use target_reveal::EffectResultReceipt;
pub(crate) use target_reveal::validate_previous_result;
pub(crate) mod tokens;
mod turn_result;
mod airbend;
pub(crate) mod attached_permanent;
mod graveyard_aura;
pub mod siege_defeat;
pub mod cast_permissions;
mod copy_retarget;
mod original_retarget;
pub(crate) use original_retarget::validate_replacements;
pub(crate) use copy_retarget::{legal_single_change, legal_stack_single_change};
pub mod copy_transform;
pub mod static_permissions;
pub mod action_permission_rules;
pub mod opening_hand_reveal;
pub(crate) use turn_result::{authored_turn_operation, extra_turn_beneficiary, turn_skip_request};
mod zone_results;
pub(crate) use optional::OptionalAnswer;

#[cfg(test)]
mod library_tests;
#[cfg(test)]
mod ordered_tests;
#[cfg(test)]
mod private_selection_tests;
#[cfg(test)]
mod stateful_tests;
#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    /// The scheduler must retire the paid-or-declined trigger before eliminating its controller.
    /// Retire the resolving ability before the named player leaves the game.
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EffectContinuation {
    frame: InstructionFrame,
    pending: PendingInstruction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    branch: Option<optional::OptionalBranch>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    instruction_path: Option<InstructionPath>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approved: Option<ApprovedOptional>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ApprovedOptional {
    parent: InstructionPath,
    grant: scheduler::NativeDecisionReceipt,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct InstructionFrame {
    stack: StackId,
    card: CardId,
    ability: Option<AbilityId>,
    controller: SeatId,
    source: Option<ObjectRef>,
    instruction: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    mode: Option<super::artifacts::cost::ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    declared_modes: Vec<super::artifacts::cost::ModeId>,
    targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    occurrence: Option<TriggerReceiptId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
enum PendingInstruction {
    RemoveCounters { request: counter_placement::CounterRemovalChoice },
    Damage {
        continuation: DamageContinuation,
    },
    Zone {
        continuation: ZoneContinuation,
    },
    RecycleGraveyards {
        request: zone_results::RecycleGraveyardsContinuation,
    },
    Optional {
        request: optional::OptionalRequest,
    },
    Library {
        request: library::LibraryRequest,
    },
    Private {
        request: private_selection::PrivateChoice,
    },
    PrivateMove {
        request: private_selection::PrivateMove,
    },
    Apnap {
        request: private_selection::ApnapChoice,
    },
    ApnapMove {
        request: private_selection::ApnapMove,
    },
    SeatDrawOffer { seat: SeatId },
    Tomb { request: tomb::TombRequest },
    Throne { request: throne::ThroneRequest },
    CommittedSacrifice {
        request: committed_sacrifice::CommittedSacrificePending,
    },
    Draw {
        request: draws::DrawHold,
    },
    AuraReturn { request: death_returns::AuraReturn },
    RevealedAura {
        receipt: events::LibraryRevealReceipt,
        choice: crate::game::attachments::AuraEntryChoice,
    },
    RevealedEntry {
        receipt: events::LibraryRevealReceipt,
        continuation: ZoneContinuation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attachment: Option<target_reveal::AuraHost>,
    },
    Echo {
        request: actions::ResolutionManaRequest,
    },
    CounterPayment {
        request: actions::ResolutionManaRequest,
    },
    OptionalMana {
        request: optional::OptionalManaRequest,
    },
    Soulbond {
        request: soulbond::SoulbondRequest,
    },
    Champion { request: champion::ChampionRequest },
    CipherEncode { request: cipher::EncodeRequest },
    CipherMove { request: cipher::EncodeMove },
    CipherCopy { request: cipher::CopyRequest },
    ChampionMove { selected: Option<ObjectRef>, continuation: events::ZoneContinuation },
    ChooseAttackingTokenDestinations {
        request: tokens::attacking::AttackingTokenRequest,
    },
    ControlledAttachmentSet {
        request: controlled_attachment_set::ControlledAttachmentChoice,
    },
    PutGraveyardTargetsInLibrary {
        request: put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoice,
    },
    MadnessCast {
        exiled_object: ObjectRef,
        path: InstructionPath,
    },
    Discover {
        request: discover::DiscoverRequest,
    },
    DiscoverMove {
        request: discover::DiscoverMove,
    },
    DamageThenReanimate {
        continuation: DamageContinuation,
        targets: Vec<ObjectRef>,
        path: InstructionPath,
    },
    ReturnOwnCommanderToHand {
        request: own_commander::ReturnOwnCommanderRequest,
    },
    OwnedCommanderManaValue {
        request: own_commander::OwnedCommanderManaValueRequest,
    },
    ChooseMana {
        request: choose_mana::ChooseManaRequest,
    },
    ChooseOption {
        request: choose_option::ChooseOptionRequest,
    },
    PublicLibraryPiles {
        request: Box<library_piles::PileRequest>,
    },
    CopyRetarget {
        request: copy_retarget::CopyRetargetRequest,
    },
    CreatureType {
        request: creature_type::Request,
    },
    BasicLandType {
        request: basic_land_type::Request,
    },
    DiscardHandsMove {
        request: discard_hands::DiscardHandsMove,
    },
    OptionalHandRedraw {
        request: discard_hands::optional::Request,
    },
    DiscardDrawUpTo {
        request: discard_draw_up_to::DiscardDrawUpToChoice,
    },
    HandInspection {
        request: private_selection::hand_inspection::HandInspectionRequest,
    },
    HandInspectionMove {
        request: private_selection::hand_inspection::HandInspectionMove,
    },
    TargetLibraryInspection {
        request: private_selection::target_library_inspection::TargetLibraryInspectionRequest,
    },
    TargetLibraryInspectionMove {
        request: private_selection::target_library_inspection::TargetLibraryInspectionMove,
    },
    Exploit {
        request: exploit::ExploitRequest,
    },
    ExploitZone {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source: Option<ObjectRef>,
        sacrificed: ObjectRef,
        controller: SeatId,
        continuation: ZoneContinuation,
    },
    ChooseGraveyardOpponent {
        request: choose_graveyard_return::ChooseOpponentRequest,
    },
    ChooseGraveyardReturn {
        request: choose_graveyard_return::ChooseGraveyardReturnRequest,
    },
    GraveyardReturnZone {
        continuation: ZoneContinuation,
    },
    GraveyardReturnDrawZone {
        seat: SeatId,
        continuation: ZoneContinuation,
    },
    OptionalPayment {
        request: optional_payment::OptionalPaymentRequest,
    },
    Proliferate {
        request: proliferate::ProliferateChoice,
    },
    ReturnKeywordCounterChoice {
        request: reanimation_riders::ArrivalKeywordChoice,
    },
    AdjustTargetCounterKinds {
        request: counter_kind_choice::CounterKindChoice,
    },
    TimeTravel {
        request: time_travel::TimeTravelChoice,
    },
    ChooseUntapLands {
        request: choose_untap_lands::ChooseUntapLandsChoice,
    },
    DungeonCreatureUntap { request: dungeon::untap::Request },
    RevealColoredHand {
        request: reveal_colored_hand::RevealColoredHandChoice,
    },
    SearchNamed {
        request: search_named::SearchNamedRequest,
    },
    SearchDepartedName {
        request: Box<search_departed_name::Request>,
    },
    SearchPartition {
        request: search_partition::Request,
    },
    Clash {
        request: clash::Request,
    },
    CumulativeUpkeepLife {
        request: cumulative_upkeep::LifeRequest,
    },
    CumulativeUpkeepAddMana {
        request: cumulative_upkeep::ManaRequest,
    },
    CumulativeUpkeepUnits {
        request: cumulative_upkeep::units::Request,
    },
    CumulativeUpkeepObjects {
        request: cumulative_upkeep::ObjectRequest,
    },
    CumulativeUpkeep {
        request: actions::ResolutionManaRequest,
    },
    Extort {
        request: actions::ResolutionManaRequest,
    },
    ModularTransfer {
        actor: SeatId,
        source: ObjectRef,
        target: u8,
        count: u32,
    },
    GraftTransfer {
        actor: SeatId,
        source: ObjectRef,
        destination: ObjectRef,
    },
    RingBearerChoice {
        request: tempt::RingBearerRequest,
    },
    VentureRoomChoice {
        request: dungeon::VentureRoomRequest,
    },
    Connive {
        actor: SeatId,
        permanent: ObjectRef,
        count: u32,
        path: InstructionPath,
        domain: PrivateDomain,
    },
    FaceDownChoice {
        actor: SeatId,
        path: InstructionPath,
        domain: PrivateDomain,
    },
    ManifestDread {
        actor: SeatId,
        path: InstructionPath,
        domain: PrivateDomain,
    },
    AmassArmy {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        path: InstructionPath,
    },
    PopulateChoice {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        path: InstructionPath,
    },
    BolsterTie {
        actor: SeatId,
        candidates: Vec<ObjectRef>,
        amount: u32,
        path: InstructionPath,
    },
    ChooseDamageSource {
        request: ChooseDamageSourceRequest,
    },
    ChooseExiledForPlay {
        request: exile_top_choose::ChooseExiledForPlayRequest,
    },
    DestroyAllReplacement {
        continuation: events::DestructionContinuation,
        path: InstructionPath,
    },
    WizardCast {
        request: venture_wizard::WizardOffer,
    },
    BoundedHandCast {
        request: bounded_hand_cast::BoundedHandCastRequest,
    },
    CastTargetedGraveyard {
        request: cast_targeted_graveyard::CastTargetedGraveyardRequest,
    },
    EffectMana,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ChooseDamageSourceRequest {
    actor: SeatId,
    candidates: Vec<ObjectRef>,
    path: InstructionPath,
}

impl ChooseDamageSourceRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }

    fn path(&self) -> &InstructionPath {
        &self.path
    }
}

impl PendingInstruction {
    fn owned_path(&self) -> Option<&InstructionPath> {
        match self {
            Self::Library { request } => Some(request.path()),
            Self::Private { request } => Some(request.path()),
            Self::PrivateMove { request } => Some(request.path()),
            Self::Apnap { request } => Some(request.path()),
            Self::ApnapMove { request } => Some(request.path()),
            Self::Tomb { request } => Some(request.path()),
            Self::Throne { request } => Some(request.path()),
            Self::CommittedSacrifice { request } => Some(request.path()),
            Self::OptionalMana { request } => Some(request.path()),
            Self::ChooseOption { request } => Some(request.path()),
            Self::PublicLibraryPiles { request } => Some(request.path()),
            Self::CreatureType { request } => Some(request.path()),
            Self::DiscardHandsMove { request } => Some(request.path()),
            Self::OptionalHandRedraw { request } => Some(request.path()),
            Self::HandInspection { request } => Some(request.path()),
            Self::HandInspectionMove { request } => Some(request.path()),
            Self::TargetLibraryInspection { request } => Some(request.path()),
            Self::TargetLibraryInspectionMove { request } => Some(request.path()),
            Self::OptionalPayment { request } => Some(request.path()),
            Self::CumulativeUpkeepObjects { request } => Some(request.path()),
            Self::SearchNamed { request } => Some(request.path()),
            Self::SearchDepartedName { request } => Some(request.path()),
            Self::SearchPartition { request } => Some(request.path()),
            Self::Clash { request } => Some(request.path()),
            Self::Connive { path, .. } => Some(path),
            Self::FaceDownChoice { path, .. } | Self::ManifestDread { path, .. } => Some(path),
            Self::AmassArmy { path, .. } | Self::BolsterTie { path, .. }
            | Self::PopulateChoice { path, .. } => Some(path),
            Self::ChooseDamageSource { request } => Some(request.path()),
            Self::ChooseExiledForPlay { request } => Some(request.path()),
            Self::DestroyAllReplacement { path, .. } => Some(path),
            Self::MadnessCast { path, .. } => Some(path),
            Self::BoundedHandCast { request } => Some(request.path()),
            Self::CastTargetedGraveyard { request } => Some(request.path()),
            Self::DiscoverMove { request } => Some(&request.path),
            Self::Discover { request } => Some(request.path()),
            Self::DamageThenReanimate { path, .. } => Some(path),
            _ => None,
        }
    }
}

impl From<&StackEntry> for InstructionFrame {
    fn from(entry: &StackEntry) -> Self {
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

impl InstructionFrame {
    fn matches_entry(&self, entry: &StackEntry) -> bool {
        self.stack == entry.id
            && self.card == entry.object.program.card
            && self.ability == entry.object.program.ability
            && self.controller == entry.object.controller
            && self.source == entry.object.source
            && self.instruction == entry.instruction
            && self.mode
                == entry
                    .paid_cost
                    .as_ref()
                    .and_then(|receipt| receipt.declaration.mode)
            && self.declared_modes == declared_mode_roster(entry)
            && self.targets == entry.object.targets
            && self.occurrence == entry.trigger_occurrence
    }
}

impl EffectContinuation {
    pub(crate) fn bounded_hand_cast_request(&self) -> Option<&bounded_hand_cast::BoundedHandCastRequest> {
        match &self.pending {
            PendingInstruction::BoundedHandCast { request } => Some(request),
            _ => None,
        }
    }

    pub fn optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]> {
        let PendingInstruction::Optional { request } = &self.pending else {
            return None;
        };
        if self.branch.is_some() || !self.frame.matches_entry(entry) {
            return None;
        }
        let parent = if let Some(path) = &self.instruction_path {
            let Operation::OptionalControlled { optional } =
                path::operation_at(catalog, entry, path).ok()?
            else {
                return None;
            };
            optional
        } else {
            optional_parent(catalog, entry).ok()?
        };
        request.validate(entry, parent).ok()?;
        Some(&parent.body)
    }
    pub(crate) fn pending_child_cast_offers(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<crate::game::wire::Offer>, Error> {
        match &self.pending {
            PendingInstruction::Discover { request } => request.declared_offers(state, catalog, entry),
            PendingInstruction::WizardCast { request } => request.declared_offers(state, catalog, entry),
            PendingInstruction::CipherCopy { request } => Ok(request.offer(state, catalog, entry)?.into_iter().collect()),
            _ => Ok(Vec::new()),
        }
    }

    pub(crate) fn quote_pending_child_cast(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
        offer: &crate::game::wire::Offer, prefix: &Selection,
    ) -> Result<crate::game::actions::PaymentQuote, Error> {
        validate_continuation_binding(state, catalog, entry, self)?;
        match &self.pending {
            PendingInstruction::Discover { request } => request.quote_declared(state, catalog, entry, offer, prefix),
            PendingInstruction::WizardCast { request } => request.quote_declared(state, catalog, entry, offer, prefix),
            PendingInstruction::CipherCopy { request } => request.quote(state, catalog, entry, prefix),
            _ => Err(invalid_state("Expected a pending copy or Discover cast")),
        }
    }

    pub(crate) fn miracle_reveal_source(&self) -> Option<ObjectRef> {
        let PendingInstruction::Draw { request } = &self.pending else { return None };
        request.miracle_reveal_source()
    }

    pub fn choice_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        let scoped = modal_occurrence::frame(catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        Ok(vec![match &self.pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => {
                scheduler::damage_replacement_slot(continuation.choice())
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::ChampionMove { continuation, .. }
            | PendingInstruction::RevealedEntry { continuation, .. } => {
                scheduler::zone_choice_slot(continuation.choice())?
            }
            PendingInstruction::RecycleGraveyards { request } => {
                scheduler::zone_choice_slot(request.continuation.choice())?
            }
            PendingInstruction::PrivateMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::ApnapMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::Draw { request } => request.slot(state, catalog)?,
            PendingInstruction::SeatDrawOffer { seat } => seat_draw_offer::slot(state, catalog, entry, *seat)?,
            PendingInstruction::Private { request } => {
                let cards = request.slot(state, catalog, entry)?;
                let placement = if cards.options.is_empty() { None } else {
                    request.placement_slot(state, catalog)?
                };
                let order = request.bottom_order_slot(&cards)?;
                return Ok(std::iter::once(cards).chain(placement).chain(order).collect());
            }
            PendingInstruction::Apnap { request } => return request.slots(state, catalog, entry),
            PendingInstruction::Tomb { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::Throne { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::CommittedSacrifice { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::AuraReturn { request } => request.slot()?,
            PendingInstruction::RevealedAura { choice, .. } => target_reveal::aura_slot(choice),
            PendingInstruction::Soulbond { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::CipherEncode { request } => request.slot(),
            PendingInstruction::CipherCopy { .. } => cipher::decline_slot(),
            PendingInstruction::CipherMove { request } => scheduler::zone_choice_slot(request.continuation.choice())?,
            PendingInstruction::Champion { request } => {
                let Operation::ChooseChampionExile { predicate, .. } = continuation_operation(
                    catalog, entry, self.instruction_path.as_ref(), self.branch,
                )? else {
                    return Err(invalid_state("champion offer lost its authored effect"));
                };
                request.validate(state, catalog, entry, predicate)?;
                request.slot()
            }
            PendingInstruction::ChooseAttackingTokenDestinations { request } => {
                let operation = continuation_operation(
                    catalog,
                    entry,
                    self.instruction_path.as_ref(),
                    self.branch,
                )?;
                request.validate(state, catalog, entry, operation)?;
                return Ok(request.choice_slots());
            }
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => {
                return actions::resolution_mana_slots(state, catalog, request);
            }
            PendingInstruction::CumulativeUpkeepLife { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::CumulativeUpkeepAddMana { request } => request.slot(),
            PendingInstruction::CumulativeUpkeepUnits { request } => {
                return request.slots(state, catalog, entry);
            }
            PendingInstruction::CumulativeUpkeepObjects { request } => {
                return request.slots(state, catalog, entry);
            }
            PendingInstruction::OptionalMana { request } => {
                request.validate_operation(state, catalog, entry)?;
                return actions::resolution_mana_slots(state, catalog, request.mana_request());
            }
            PendingInstruction::OptionalPayment { request } => {
                let Operation::OfferOptionalPayment { payer, cost, .. } =
                    path::operation_at(catalog, entry, request.path())?
                else {
                    return Err(invalid_state(
                        "optional payment continuation lost its authored parent",
                    ));
                };
                return request.slots(state, catalog, entry, payer, cost);
            }
            PendingInstruction::RemoveCounters { request } => request.slot(),
            PendingInstruction::ChooseMana { request } => request.slot()?,
            PendingInstruction::ChooseOption { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::PublicLibraryPiles { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::CopyRetarget { request } => {
                return request.slots(state, catalog, entry);
            }
            // Multi-seat APNAP requires a public choice event journal in events.rs;
            // passing &[] fails closed on any non-empty answered vector during restore.
            PendingInstruction::CreatureType { request } => {
                request.slot(state, catalog, entry, &[])?
            }
            PendingInstruction::BasicLandType { request } => {
                request.slot(state, catalog, entry)?
            }
            PendingInstruction::OptionalHandRedraw { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::DiscardHandsMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::DiscardDrawUpTo { request } => {
                request.slot(state, entry)?
            }
            PendingInstruction::HandInspection { request } => {
                request.slot(state, catalog, entry)?
            }
            PendingInstruction::HandInspectionMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::TargetLibraryInspection { request } => {
                request.slot(state, catalog, entry)?
            }
            PendingInstruction::TargetLibraryInspectionMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::Exploit { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. } => {
                scheduler::zone_choice_slot(continuation.choice())?
            }
            PendingInstruction::ChooseGraveyardOpponent { request } => {
                request.validate(state, entry)?;
                request.slot()
            }
            PendingInstruction::ChooseGraveyardReturn { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::Proliferate { request } => request.slot(state, entry)?,
            PendingInstruction::ReturnKeywordCounterChoice { request } => {
                request.validate(state, entry)?;
                request.slot()
            }
            PendingInstruction::AdjustTargetCounterKinds { request } => {
                let operation = continuation_operation(
                    catalog, entry, self.instruction_path.as_ref(), self.branch,
                )?;
                if !matches!(operation, Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. }) {
                    return Err(invalid_state("counter choice lost its instruction"));
                }
                request.validate(state, catalog, entry, counter_kind_choice::Rule::for_operation(operation))?;
                request.slot()?
            }
            PendingInstruction::TimeTravel { request } => return request.slots(state, entry),
            PendingInstruction::ChooseUntapLands { request } => {
                request.slot(state, catalog, entry)?
            }
            PendingInstruction::DungeonCreatureUntap { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::RevealColoredHand { request } => {
                request.slot(state, catalog, entry)?
            }
            PendingInstruction::SearchNamed { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::SearchDepartedName { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::SearchPartition { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::Clash { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::RingBearerChoice { request } => {
                request.validate(state, catalog, entry.object.controller)?;
                request.slot()
            }
            PendingInstruction::VentureRoomChoice { request } => {
                let dungeon_state = state.dungeon_state.as_ref().cloned().unwrap_or_default();
                request.validate(state, &dungeon_state, request.actor())?;
                request.slot()
            }
            PendingInstruction::ControlledAttachmentSet { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::PutGraveyardTargetsInLibrary { request } => request.slot(state, entry)?,
            PendingInstruction::Connive {
                actor,
                count,
                domain,
                ..
            } => {
                if domain.actor() != *actor
                    || domain.owner() != *actor
                    || domain.scope() != PrivateZoneScope::Hand
                {
                    return Err(invalid_state(
                        "connive discard lost its authorized hand scope",
                    ));
                }
                let offered = domain.subjects();
                let exact = offered.len().min(*count as usize);
                let bound = u16::try_from(exact)
                    .map_err(|_| invalid_state("connive discard count exceeds wire bound"))?;
                ChoiceSlot {
                    id: scheduler::replies::SELECTION_CARDS.into(),
                    min: bound,
                    max: bound,
                    options: offered
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }
            }
            PendingInstruction::FaceDownChoice { actor,domain,.. } => {
                if domain.owner()!=*actor || domain.actor()!=*actor || *actor!=entry.object.controller
                    || domain.subjects().is_empty() { return Err(invalid_state("foreign face-down prompt")); }
                state.validate_private_selection(domain,&[])?;
                let count = match domain.scope() {
                    PrivateZoneScope::Hand => 1,
                    PrivateZoneScope::LibraryTop { requested:5 } => domain.subjects().len().min(2) as u16,
                    _ => return Err(invalid_state("unknown face-down domain")),
                };
                ChoiceSlot {
                    id:scheduler::replies::SELECTION_CARDS.into(), min:count, max:count,
                    options:domain.subjects().iter().copied().map(|object|
                        ChoiceValue::Target { target:Target::Object { object } }).collect(),
                }
            }
            PendingInstruction::ManifestDread { actor, domain, .. } => {
                if domain.actor() != *actor
                    || domain.owner() != *actor
                    || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 })
                    || domain.subjects().len() != 2
                {
                    return Err(invalid_state(
                        "manifest dread lost its authorized top-2 library scope",
                    ));
                }
                ChoiceSlot {
                    id: scheduler::replies::SELECTION_CARDS.into(),
                    min: 1,
                    max: 1,
                    options: domain
                        .subjects()
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }
            }
            PendingInstruction::AmassArmy { candidates, .. }
            | PendingInstruction::BolsterTie { candidates, .. }
            | PendingInstruction::PopulateChoice { candidates, .. } => ChoiceSlot {
                id: scheduler::replies::SELECTION_CARDS.into(),
                min: 1, max: 1,
                options: candidates.iter().map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                }).collect(),
            },
            PendingInstruction::ChooseDamageSource { request } => {
                scheduler::damage_source_choice_slot(&request.candidates)?
            }
            PendingInstruction::ChooseExiledForPlay { request } => {
                request.validate(state, entry)?;
                request.slot()?
            }
            PendingInstruction::DestroyAllReplacement { continuation, .. } => {
                scheduler::destruction_replacement_slot(continuation.choice())
            }
            PendingInstruction::MadnessCast { .. } => madness_cast_slot(),
            PendingInstruction::WizardCast { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::BoundedHandCast { request } => request.decline_slot(),
            PendingInstruction::CastTargetedGraveyard { request } => request.choice_slot(),
            PendingInstruction::Discover { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::DiscoverMove { request } => scheduler::zone_choice_slot(request.zone.choice())?,
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.choice_slot(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.choice_slot(),
            PendingInstruction::EffectMana => effect_mana_slot(),
            PendingInstruction::Optional { .. }
            | PendingInstruction::ModularTransfer { .. }
            | PendingInstruction::GraftTransfer { .. } => scheduler::optional_effect_slot(),
            PendingInstruction::Library { request } => return request.slots(state, catalog, entry),
        }])
    }

    pub(crate) fn authorized_library_prompt<'a>(
        &'a self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "library inspection no longer belongs to the active frame",
            ));
        }
        let scoped = modal_occurrence::frame(catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        match &self.pending {
            PendingInstruction::Library { request } => request
                .authorized_prompt(state, catalog, entry, viewer)
                .map(Some),
            _ => Ok(None),
        }
    }

    pub(crate) fn authorized_private_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "private inspection no longer belongs to the active frame",
            ));
        }
        let scoped = modal_occurrence::frame(catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        match &self.pending {
            PendingInstruction::SearchPartition { request } => request.prompt(state, catalog, entry, viewer),
            PendingInstruction::SearchDepartedName { request } => request.prompt(state, catalog, entry, viewer),
            PendingInstruction::Private { request } => {
                request.prompt(state, catalog, entry, viewer).map(Some)
            }
            PendingInstruction::Connive {
                actor,
                count,
                domain,
                ..
            } => {
                if viewer != *actor {
                    return Err(Error::new(
                        ErrorCode::ForeignPilot,
                        "only the conniving player may inspect their hand",
                    ));
                }
                let current = state
                    .inspect_private_domain(*actor, *actor, PrivateZoneScope::Hand)
                    .map_err(|error| effect_error(entry, error))?;
                if &current != domain {
                    return Err(invalid_state("connive private hand domain has changed"));
                }
                let discard_count = u16::try_from((*count as usize).min(domain.subjects().len()))
                    .map_err(|_| invalid_state("connive discard count exceeds wire bound"))?;
                Ok(Some(AuthorizedPrivatePrompt {
                    owner: *actor,
                    operand: PrivateOperand::Hand(
                        super::artifacts::private_selection::HandSelection::Discard {
                            count: discard_count,
                        },
                    ),
                    ordered: false,
                    observed: domain.subjects().to_vec(),
                }))
            }
            _ => Ok(None),
        }
    }

    pub(crate) fn tomb_prompt(&self) -> Option<tomb::TombPrompt> {
        match &self.pending {
            PendingInstruction::Tomb { request } => request.prompt(),
            _ => None,
        }
    }

    pub(crate) fn held_zone_choice(&self) -> Option<&events::ZoneChoice> {
        match &self.pending {
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => Some(continuation.choice()),
            PendingInstruction::DiscoverMove { request } => Some(request.zone.choice()),
            PendingInstruction::RecycleGraveyards { request } => Some(request.continuation.choice()),
            PendingInstruction::PrivateMove { request } => Some(request.choice()),
            PendingInstruction::SearchPartition { request } => request.zone_choice(),
            PendingInstruction::SearchDepartedName { request } => request.zone_choice(),
            PendingInstruction::AuraReturn { request } => request.zone_choice(),
            PendingInstruction::ApnapMove { request } => Some(request.choice()),
            PendingInstruction::Tomb { request } => request.held_zone_choice(),
            PendingInstruction::Throne { request } => request.held_zone_choice(),
            PendingInstruction::PublicLibraryPiles { request } => request.held_zone_choice(),
            PendingInstruction::CommittedSacrifice { request } => request.held_zone_choice(),
            PendingInstruction::DiscardHandsMove { request } => Some(request.choice()),
            PendingInstruction::HandInspectionMove { request } => Some(request.choice()),
            PendingInstruction::TargetLibraryInspectionMove { request } => Some(request.choice()),
            PendingInstruction::Draw { request } => request.choice(),
            _ => None,
        }
    }

    pub(crate) fn resolution_mana_request(&self) -> Option<&actions::ResolutionManaRequest> {
        match &self.pending {
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => Some(request),
            PendingInstruction::Apnap { request } => request.mana_request(),
            PendingInstruction::OptionalMana { request } => Some(request.mana_request()),
            _ => None,
        }
    }

    pub fn actor(&self) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => {
                continuation.choice().actor
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => continuation.choice().actor,
            PendingInstruction::RecycleGraveyards { request } => request.continuation.choice().actor,
            PendingInstruction::Private { request } => request.actor(),
            PendingInstruction::PrivateMove { request } => request.choice().actor,
            PendingInstruction::Apnap { request } => request.actor(),
            PendingInstruction::ApnapMove { request } => request.actor(),
            PendingInstruction::Tomb { request } => request.actor(),
            PendingInstruction::Throne { request } => request.actor(),
            PendingInstruction::CommittedSacrifice { request } => request.actor(),
            PendingInstruction::DiscardHandsMove { request } => request.actor(),
            PendingInstruction::OptionalHandRedraw { request } => request.actor(),
            PendingInstruction::DiscardDrawUpTo { request } => request.actor(),
            PendingInstruction::HandInspection { request } => request.actor(),
            PendingInstruction::HandInspectionMove { request } => request.actor(),
            PendingInstruction::TargetLibraryInspection { request } => request.actor(),
            PendingInstruction::TargetLibraryInspectionMove { request } => request.actor(),
            PendingInstruction::Draw { request } => request.actor(),
            PendingInstruction::SeatDrawOffer { seat } => *seat,
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => request.payer,
            PendingInstruction::ModularTransfer { actor, .. }
            | PendingInstruction::GraftTransfer { actor, .. } => *actor,
            PendingInstruction::CumulativeUpkeepLife { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepAddMana { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepUnits { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepObjects { request } => request.actor(),
            PendingInstruction::OptionalMana { request } => request.actor(),
            PendingInstruction::OptionalPayment { request } => request.actor(),
            PendingInstruction::ChooseMana { request } => request.actor(),
            PendingInstruction::ChooseOption { request } => request.actor(),
            PendingInstruction::PublicLibraryPiles { request } => request.actor(),
            PendingInstruction::CopyRetarget { request } => request.actor(),
            PendingInstruction::CreatureType { request } => request.actor(),
            PendingInstruction::BasicLandType { request } => request.actor(),
            PendingInstruction::Exploit { request } => request.actor(),
            PendingInstruction::ChooseGraveyardOpponent { request } => request.actor(),
            PendingInstruction::ChooseGraveyardReturn { request } => request.actor(),
            PendingInstruction::Proliferate { request } => request.actor(),
            PendingInstruction::ReturnKeywordCounterChoice { request } => request.actor,
            PendingInstruction::AdjustTargetCounterKinds { request } => request.actor,
            PendingInstruction::TimeTravel { request } => request.actor(),
            PendingInstruction::RemoveCounters { request } => request.actor(),
            PendingInstruction::ChooseUntapLands { request } => request.actor(),
            PendingInstruction::DungeonCreatureUntap { request } => request.actor(),
            PendingInstruction::RevealColoredHand { request } => request.actor(),
            PendingInstruction::SearchNamed { request } => request.actor(),
            PendingInstruction::SearchDepartedName { request } => request.actor(),
            PendingInstruction::SearchPartition { request } => request.actor(),
            PendingInstruction::Clash { request } => request.actor(),
            PendingInstruction::RingBearerChoice { request } => request.actor(),
            PendingInstruction::VentureRoomChoice { request } => request.actor(),
            PendingInstruction::Connive { actor, .. } => *actor,
            PendingInstruction::FaceDownChoice { actor, .. } | PendingInstruction::ManifestDread { actor, .. } => *actor,
            PendingInstruction::AmassArmy { actor, .. }
            | PendingInstruction::BolsterTie { actor, .. }
            | PendingInstruction::PopulateChoice { actor, .. } => *actor,
            PendingInstruction::ChooseDamageSource { request } => request.actor(),
            PendingInstruction::ChooseExiledForPlay { request } => request.actor(),
            PendingInstruction::DestroyAllReplacement { continuation, .. } => {
                continuation.choice().actor
            }
            PendingInstruction::MadnessCast { .. } => self.frame.controller,
            PendingInstruction::WizardCast { .. } => self.frame.controller,
            PendingInstruction::BoundedHandCast { request } => request.actor(),
            PendingInstruction::CastTargetedGraveyard { request } => request.actor(),
            PendingInstruction::DiscoverMove { request } => request.zone.choice().actor,
            PendingInstruction::Discover { request } => request.actor(),
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.actor(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.actor(),
            PendingInstruction::EffectMana => self.frame.controller,
            PendingInstruction::Soulbond { request } => request.actor(),
            PendingInstruction::Champion { request } => request.actor(),
            PendingInstruction::CipherEncode { request } => request.actor,
            PendingInstruction::CipherCopy { request } => request.actor,
            PendingInstruction::CipherMove { request } => request.continuation.choice().actor,
            PendingInstruction::ChooseAttackingTokenDestinations { request } => request.actor(),
            PendingInstruction::ControlledAttachmentSet { request } => request.actor(),
            PendingInstruction::PutGraveyardTargetsInLibrary { request } => request.actor(),
            PendingInstruction::AuraReturn { request } => request.actor(),
            PendingInstruction::RevealedAura { choice, .. } => choice.controller,
            PendingInstruction::Optional { request } => request.actor(),
            PendingInstruction::Library { request } => request.actor(),
        }
    }
}

fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

fn stack_activation(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Activated { activation } | AbilityKind::GrantedEquip { activation }
            if activation.result == ActivationResult::Stack
    )
}

/// A complete ordered expansion of CR 205.3m, matching the existing
/// creature-type choice domain. Omitted, duplicate and foreign entries fail.
pub fn complete_creature_subtype_sequence<'a>(names: impl Iterator<Item = &'a str>) -> bool {
    names.map(str::to_ascii_lowercase).eq(creature_type::TYPES.iter().copied())
}

pub fn uses_trigger_context(ability: &AbilityDefinition) -> bool {
    ability.instructions.iter().any(|instruction| {
        matches!(
            instruction,
            Operation::DamageTo { .. } | Operation::DamageToAmount { .. }
                | Operation::ModifyBoundPowerCostPermanent { .. }
        ) || matches!(ability.kind, AbilityKind::Triggered { .. })
            && instruction.uses_damage_source()
    })
}

/// Current public subjects of fixed, untargeted destruction on a publicly
/// presented stack entry. The rules-owner selection also drives resolution.
pub(crate) fn public_group_destruction(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(ability) = resolution_ability(catalog, entry)? else {
        return Ok(Vec::new());
    };
    let mut affected = Vec::new();
    let parts = checked_mode_parts(ability, entry)?;
    for part in parts {
        for operation in part.instructions {
            if matches!(operation, Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::SpareBeforeDestruction { .. } | Operation::DestroyEventObject { .. }) {
                affected.extend(sweep_proposals(state, catalog, entry, operation)?
                    .into_iter().map(|proposal| proposal.subject));
            }
            if let Operation::DestructionBatch { batch }
            | Operation::DestroyAllWithFollowup { batch, .. } = operation
                && matches!(batch.recipients, RecipientRef::Battlefield { .. })
            {
                affected.extend(
                    batch::destruction_proposals(state, catalog, entry, batch)?
                        .into_iter()
                        .map(|proposal| proposal.object),
                );
            }
        }
    }
    affected.sort_unstable();
    affected.dedup();
    Ok(affected)
}

// The recipient does not own the printed ability. Resolve the sealed
// body against its authored grant. Restore separately authenticates the
// occurrence, including its controller, source and discovery event.
pub(crate) fn granted_definition<'a>(
    catalog: &'a Catalog, entry: &StackEntry,
) -> Option<&'a AbilityDefinition> {
    use crate::game::artifacts::continuous::GrantedAbility;
    if entry.object.kind != StackKind::TriggeredAbility || entry.is_copy
        || entry.reflexive_body.is_empty() || entry.trigger_occurrence?.discovery.is_none()
    {
        return None;
    }
    let id = entry.object.program.ability.as_deref()?;
    let (body, targets, groups) = reflexive_trigger_parts(&entry.reflexive_body);
    for card in catalog.cards() {
        for ability in card.all_face_abilities() {
            let AbilityKind::Continuous { modifier } = &ability.kind else { continue };
            for grant in &modifier.modifier.granted_abilities {
                if let GrantedAbility::Triggered { body: Some(def), .. } = grant
                    && def.id == id && def.instructions == body
                    && def.targets == targets && def.target_groups == groups
                {
                    return Some(def.as_ref());
                }
            }
        }
    }
    None
}

fn resolution_ability<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a AbilityDefinition>, Error> {
    let program = &entry.object.program;
    if program.ability.as_deref() == Some(crate::game::actions::disguise::PROGRAM) {
        return Ok(Some(crate::game::actions::disguise::spell_program()));
    }
    let card = catalog.card(&program.card).ok_or_else(|| {
        invalid_state(format!(
            "resolving card {} is absent from the catalog",
            program.card
        ))
    })?;
    let Some(ability_id) = &program.ability else {
        if !matches!(entry.object.kind, StackKind::Spell)
            || card.all_face_abilities().any(|ability| matches!(ability.kind, AbilityKind::Spell))
        {
            return Err(invalid_state("resolving entry has no required ability ID"));
        }
        return Ok(None);
    };
    let ability = card
        .all_face_abilities()
        .find(|ability| &ability.id == ability_id)
        .or_else(|| catalog.reanimation_companion(&program.card, ability_id))
        .or_else(|| granted_definition(catalog, entry))
        .or_else(|| {
            if entry.object.kind == StackKind::ActivatedAbility {
                temporary_activation::definition(catalog, ability_id)
            } else {
                None
            }
        })
        .ok_or_else(|| {
            invalid_state(format!(
                "resolving ability {ability_id} does not belong to card {}",
                card.id
            ))
        })?;
    if matches!(&ability.kind, AbilityKind::GrantedEquip { .. }) && catalog.schema_version() < 6 {
        return Err(invalid_state(
            "granted Equip ability requires artifact schema 6",
        ));
    }
    if !matches!(
        (&entry.object.kind, &ability.kind),
        (
            StackKind::Spell,
            AbilityKind::Spell
                | AbilityKind::OverloadedSpell { .. }
                | AbilityKind::CleavedSpell { .. }
                | AbilityKind::AwakenedSpell { .. }
        ) | (StackKind::TriggeredAbility, AbilityKind::Triggered { .. })
    ) && !(entry.object.kind == StackKind::ActivatedAbility && stack_activation(&ability.kind))
    {
        return Err(invalid_state(format!(
            "stack entry cannot resolve ability {ability_id} of this kind"
        )));
    }
    let overloaded = entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == super::artifacts::cast_permissions::CastMethod::Overload
    });
    if overloaded != matches!(ability.kind, AbilityKind::OverloadedSpell { .. }) {
        return Err(invalid_state(
            "spell body contradicts its sealed Overload method",
        ));
    }
    let cleaved = entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == super::artifacts::cast_permissions::CastMethod::Cleave
    });
    let awakened = entry.paid_cost.as_ref().is_some_and(|paid|
        paid.declaration.cast_method == super::artifacts::cast_permissions::CastMethod::Awaken);
    let copied_awaken = entry.is_copy && entry.paid_cost.is_none()
        && matches!(ability.kind, AbilityKind::AwakenedSpell { .. });
    if !copied_awaken && awakened != matches!(ability.kind, AbilityKind::AwakenedSpell { .. }) {
        return Err(invalid_state("spell body contradicts its sealed Awaken method"));
    }
    if cleaved != matches!(ability.kind, AbilityKind::CleavedSpell { .. }) {
        return Err(invalid_state(
            "spell body contradicts its sealed Cleave method",
        ));
    }
    Ok(Some(ability))
}

fn declared_mode_roster(entry: &StackEntry) -> &[super::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| &paid.declaration.declared_modes)
    }
}

fn selected_modes(entry: &StackEntry) -> &[super::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| paid.declaration.modes())
    }
}

fn checked_mode_parts<'a>(
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Vec<actions::BoundAbilityBody<'a>>, Error> {
    if !entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Err(invalid_state(
            "stack carries both triggered and paid modal choices",
        ));
    }
    actions::bound_mode_parts_for_entry(ability, entry)
}

/// CR 601.2d. Each original recipient must receive at least one counter.
/// A target becoming illegal never redistributes its announced share.
fn split_two_counter_share(original_count: usize, optional: bool) -> Result<u32, Error> {
    match original_count {
        0 if optional => Ok(0),
        1 => Ok(2),
        2 => Ok(1),
        _ => Err(invalid_state("invalid original two-counter distribution")),
    }
}

fn single_declared_target_group_len(entry: &StackEntry) -> Result<Option<usize>, Error> {
    let declared = bindings::declared_target_groups(entry)?;
    let [group] = declared else {
        return Ok(None);
    };
    let bound = actions::bound_group(declared, &entry.object.targets, group.group)?;
    Ok(Some(bound.len()))
}

/// Extract `(body, targets, target_groups)` for a stored reflexive trigger.
/// Targeted reflexive triggers carry their single `Operation::ReflexiveTrigger`
/// wrapper inside `reflexive_body` without widening `Trigger` or `StackEntry`.
pub(crate) fn reflexive_trigger_parts(
    reflexive_body: &[Operation],
) -> (
    &[Operation],
    &[TargetRequirement],
    &[super::artifacts::action_targets::TargetGroup],
) {
    match reflexive_body {
        [
            Operation::ReflexiveTrigger {
                targets,
                target_groups,
                body,
                ..
            },
        ] if !targets.is_empty() || !target_groups.is_empty() => {
            (body.as_slice(), targets.as_slice(), target_groups.as_slice())
        }
        other => (other, &[], &[]),
    }
}

enum SpliceStep {
    Exhausted,
    Frame(StackEntry),
}

fn splice_host_counts(
    ability: Option<&AbilityDefinition>,
    entry: &StackEntry,
) -> Result<(usize, usize), Error> {
    let Some(ability) = ability else {
        return Ok((0, 0));
    };
    let parts = checked_mode_parts(ability, entry)?;
    let declared = entry
        .paid_cost
        .as_ref()
        .map_or(entry.triggered_target_groups.as_slice(), |paid| {
            paid.declaration.target_groups.as_slice()
        });
    let mut inst_len = 0usize;
    let mut target_len = 0usize;
    for part in parts {
        inst_len = inst_len.saturating_add(part.instructions.len());
        target_len = target_len.saturating_add(part.targets.len());
        for group in part.target_groups {
            let actual = actions::bound_group(declared, &entry.object.targets, group.id)?;
            target_len = target_len.saturating_add(actual.len());
        }
    }
    Ok((inst_len, target_len))
}

fn splice_step_frame(
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<SpliceStep>, Error> {
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(None);
    };
    if paid.declaration.splice_paid.is_empty() {
        return Ok(None);
    }
    let host_ability = resolution_ability(catalog, entry)?;
    let (host_inst_len, host_target_len) = splice_host_counts(host_ability, entry)?;
    if entry.instruction < host_inst_len {
        return Ok(None);
    }
    let mut inst_cursor = host_inst_len;
    let mut target_cursor = host_target_len;
    for sp in &paid.declaration.splice_paid {
        let sp_card = catalog
            .card(&sp.card)
            .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
        let sp_ability = sp_card
            .spell_ability()
            .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
        let sp_inst_len = sp_ability.instructions.len();
        let sp_target_len = sp_ability.targets.len();
        let target_end = target_cursor
            .checked_add(sp_target_len)
            .filter(|&end| end <= entry.object.targets.len())
            .ok_or_else(|| invalid_state("resolving entry lost its spliced target slots"))?;
        if entry.instruction < inst_cursor.saturating_add(sp_inst_len) {
            let mut scoped = entry.clone();
            scoped.object.program = scheduler::ProgramRef {
                card: sp_card.id.clone(),
                ability: Some(sp_ability.id.clone()),
            };
            scoped.object.targets = entry.object.targets[target_cursor..target_end].to_vec();
            scoped.instruction = entry.instruction - inst_cursor;
            scoped.paid_cost = None;
            return Ok(Some(SpliceStep::Frame(scoped)));
        }
        inst_cursor = inst_cursor.saturating_add(sp_inst_len);
        target_cursor = target_end;
    }
    Ok(Some(SpliceStep::Exhausted))
}

fn rebind_pending_frame(mut progress: EffectProgress, entry: &StackEntry) -> EffectProgress {
    if let EffectProgress::Pending(decision) = &mut progress {
        decision.continuation.frame = InstructionFrame::from(entry);
    }
    progress
}

fn splice_extra_target_count(
    catalog: &Catalog,
    splice_paid: &[super::artifacts::cost::SplicePayment],
) -> Result<usize, Error> {
    let mut count = 0usize;
    for sp in splice_paid {
        let sp_card = catalog
            .card(&sp.card)
            .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
        let sp_ability = sp_card
            .spell_ability()
            .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
        count = count.saturating_add(sp_ability.targets.len());
    }
    Ok(count)
}

fn target_bindings<'a>(
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if !entry.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = reflexive_trigger_parts(&entry.reflexive_body);
        let mut requirements = Vec::new();
        if !r_targets.is_empty() {
            requirements.extend(r_targets.iter());
        } else if !r_groups.is_empty() {
            for group in r_groups {
                let actual = actions::bound_group(
                    entry.triggered_target_groups.as_slice(),
                    &entry.object.targets,
                    group.id,
                )?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
        if entry.object.targets.len() != requirements.len() {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return Ok(requirements);
    }
    let mut requirements = Vec::new();
    if let Some(ability) = ability {
        let parts = checked_mode_parts(ability, entry)?;
        let declared = entry
            .paid_cost
            .as_ref()
            .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                paid.declaration.target_groups.as_slice()
            });
        for part in parts {
            requirements.extend(part.targets.iter());
            for group in part.target_groups {
                let actual = actions::bound_group(declared, &entry.object.targets, group.id)?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
    }
    if let Some(paid) = entry.paid_cost.as_ref() {
        for sp in &paid.declaration.splice_paid {
            let sp_card = catalog
                .card(&sp.card)
                .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
            let sp_ability = sp_card
                .spell_ability()
                .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
            requirements.extend(sp_ability.targets.iter());
        }
    }
    if entry.object.targets.len() != requirements.len() {
        return Err(invalid_state(
            "resolving entry lost its announced target slots",
        ));
    }
    Ok(requirements)
}

fn instruction_target_bindings<'a>(
    catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if let Some(ability) = ability
        && let Some(active) = modal_occurrence::active(catalog, ability, entry)?
    {
        if entry.object.targets.len() != active.requirements.len() {
            return Err(invalid_state("instruction does not hold its local mode targets"));
        }
        return Ok(active.requirements.iter().collect());
    }
    target_bindings(catalog, ability, entry)
}

fn bestow_resolution_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<TargetRequirement>, Error> {
    if entry.object.kind != StackKind::Spell {
        return Ok(None);
    }
    let Some(source) = entry.object.source else { return Ok(None) };
    let source = state.object(source)?;
    if !source.is_bestowed() {
        return Ok(None);
    }
    let enchant = crate::game::attachments::bestowed_enchant(catalog, source)
        .ok_or_else(|| invalid_state("Bestow lost its admitted Enchant creature"))?;
    if !matches!(entry.object.targets.as_slice(), [Target::Object { .. }]) {
        return Err(invalid_state("Bestow does not bind exactly one object target"));
    }
    Ok(Some(enchant.target_requirement()))
}

/// Trusted replay diagnostics can count the legal domain of the actual top
/// frame without exposing targets or choosing an action.
pub fn resolution_target_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    index: usize,
) -> Result<usize, Error> {
    if scheduler::stack(state).last() != Some(entry) {
        return Err(invalid_state(
            "target count does not name the current stack frame",
        ));
    }
    if let Some(requirement) = bestow_resolution_target(state, catalog, entry)? {
        if index != 0 {
            return Err(invalid_state("target count names an undeclared Bestow occurrence"));
        }
        return actions::count_legal_targets(
            state, catalog, bindings::target_context(entry), &requirement,
        );
    }
    let ability = resolution_ability(catalog, entry)?;
    let requirements = target_bindings(catalog, ability, entry)?;
    let requirement = requirements
        .get(index)
        .ok_or_else(|| invalid_state("target count names an undeclared occurrence"))?;
    actions::count_legal_targets(state, catalog, bindings::target_context(entry), requirement)
}

/// Check all announced targets once, before the first instruction may mutate state.
pub fn validate_resolution_targets(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    if bestow_resolution_target(state, catalog, entry)?.is_some() {
        use crate::game::attachments::{AuraEntry, AuraEntryProgress, prepare_aura_entry};
        let [Target::Object { object }] = entry.object.targets.as_slice() else {
            return Err(invalid_state("Bestow lost its exact enchanted creature target"));
        };
        let source = entry.object.source.ok_or_else(|| invalid_state("Bestow lost its source"))?;
        let enchant = crate::game::attachments::bestowed_enchant(catalog, state.object(source)?)
            .ok_or_else(|| invalid_state("Bestow lost its admitted Enchant creature"))?;
        return Ok(matches!(prepare_aura_entry(
            state, catalog, &enchant, source, entry.object.controller, AuraEntry::SpellTarget(*object),
        )?, AuraEntryProgress::Attach(_)));
    }
    let ability = resolution_ability(catalog, entry)?;
    let requirements = target_bindings(catalog, ability, entry)?;
    if requirements.is_empty() {
        return Ok(true);
    }
    if entry.reflexive_body.is_empty()
        && let Some(ability) = ability
        && matches!(ability.instructions.first(), Some(Operation::GainControlAnnouncedCreatures))
        && !matches!(ability.instructions.as_slice(),
            [Operation::GainControlAnnouncedCreatures, Operation::CreateAttachedRoleToken { target: 1, .. }])
    {
        return Ok(!gain_control_set::announced_creatures(state, catalog, entry, &ability.target_groups)?.is_empty());
    }
    if entry.reflexive_body.is_empty() {
        if let Some(ability) = ability {
            let parts = checked_mode_parts(ability, entry)?;
            let declared = entry
                .paid_cost
                .as_ref()
                .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                    paid.declaration.target_groups.as_slice()
                });
            for part in parts {
                if part
                    .target_groups
                    .iter()
                    .any(|group| group.shared_permanent_type_group.is_some())
                    && !actions::validate_resolution_shared_types(
                        state,
                        catalog,
                        part.target_groups,
                        declared,
                        &entry.object.targets,
                    )?
                {
                    return Ok(false);
                }
            }
        }
    }
    let context = bindings::target_context(entry);
    for (requirement, target) in requirements.into_iter().zip(&entry.object.targets) {
        if actions::target_is_legal(state, catalog, context, requirement, target)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn current_instruction<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<mode_body::AdmittedInstruction<'a>>, Error> {
    let Some(ability) = resolution_ability(catalog, entry)? else {
        target_bindings(catalog, None, entry)?;
        if entry.instruction == 0 {
            return Ok(None);
        }
        return Err(invalid_state("entry has no authored instruction"));
    };
    if entry.paid_cost.as_ref().is_some_and(|paid|
        paid.declaration.cast_method == super::artifacts::CastMethod::Bestow)
    {
        // The Enchant target is supplied by Bestow, not the permanent spell's
        // empty instruction body. Resolution checks attachment legality separately.
        let valid_shell = catalog.card(&entry.object.program.card).is_some_and(|definition|
            super::artifacts::attachment::bestow_enchant(definition).is_some()
                && definition.spell_ability().is_some_and(|spell| spell.id == ability.id));
        if entry.object.kind != StackKind::Spell
            || !valid_shell || entry.instruction != 0
            || !matches!(entry.object.targets.as_slice(), [Target::Object { .. }])
        {
            return Err(invalid_state("Bestow lost its exact permanent spell shell"));
        }
        return Ok(None);
    }
    if ability.has_mode_shape()
        && entry.triggered_modes.is_empty()
        && entry.paid_cost.is_none()
        && ability.effective_mode_bounds().is_some_and(|(min, _)| min == 0)
    {
        return Ok(None);
    }
    if selected_modes(entry).len() <= 1 && entry.triggered_modes.is_empty() {
        let body = actions::bound_ability_body(ability, entry.paid_cost.as_ref())?;
        let splice_target_count = entry
            .paid_cost
            .as_ref()
            .map_or(Ok(0usize), |paid| {
                splice_extra_target_count(catalog, &paid.declaration.splice_paid)
            })?;
        if body.target_groups.is_empty()
            && body.targets.len().saturating_add(splice_target_count) != entry.object.targets.len()
        {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return mode_body::at(
            &[mode_body::AdmittedModeBody {
                mode: body.mode,
                instructions: body.instructions,
            }],
            entry.instruction,
        );
    }
    let program = checked_mode_parts(ability, entry)?;
    let bodies = program
        .iter()
        .map(|part| mode_body::AdmittedModeBody {
            mode: part.mode,
            instructions: part.instructions,
        })
        .collect::<Vec<_>>();
    if crate::game::artifacts::target_plan::uses_occurrence_local_modes(ability, catalog.schema_version()) {
        mode_body::at_checked_occurrence(&bodies, entry.instruction)
    } else {
        mode_body::at(&bodies, entry.instruction)
    }
}

fn reflexive_operation_at<'a>(
    entry: &'a StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if path.children().len() > super::artifacts::instruction_path::MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "reflexive instruction path exceeds maximum child depth",
        ));
    }
    let (body, _, _) = reflexive_trigger_parts(&entry.reflexive_body);
    let mut operation = body
        .get(path.root())
        .ok_or_else(|| invalid_state("reflexive instruction path has no active root"))?;
    for child in path.children() {
        operation = child
            .branch
            .body(operation)
            .and_then(|body| body.get(usize::from(child.slot)))
            .ok_or_else(|| {
                invalid_state("reflexive instruction path names an absent authored child")
            })?;
    }
    Ok(operation)
}

fn context_card_lki_ref(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    match &entry.trigger_context {
        events::TriggerContext::SubscribedZone { subject, event } => {
            if let Some(events::EventKind::ZoneChanged {
                from: Some(from),
                to: Some(arrival),
                destination: Zone::Graveyard,
                ..
            }) = events::event_at(state, *event).map(|row| &row.kind)
                && *from == *subject
            {
                Some(*arrival)
            } else {
                Some(*subject)
            }
        }
        events::TriggerContext::Entry { permanent } => Some(*permanent),
        events::TriggerContext::Cast { spell, .. } => Some(*spell),
        events::TriggerContext::Attack { attacker, .. } => Some(*attacker),
        events::TriggerContext::CounterPlaced { subject, .. }
        | events::TriggerContext::CounterRemoved { subject, .. } => Some(*subject),
        events::TriggerContext::AttachmentChanged { attachment, .. } => Some(*attachment),
        events::TriggerContext::Mutated { permanent, .. }
        | events::TriggerContext::TurnedFaceUp { permanent, .. }
        | events::TriggerContext::ClassLevelChanged { permanent, .. } => Some(*permanent),
        events::TriggerContext::Damage { event } => {
            match events::event_at(state, *event).map(|row| &row.kind) {
                Some(events::EventKind::Damage {
                    target: events::DamageTarget::Object(obj),
                    ..
                }) => Some(*obj),
                _ => None,
            }
        }
        events::TriggerContext::Discard { event } => {
            match events::event_at(state, *event).map(|row| &row.kind) {
                Some(events::EventKind::ZoneChanged { to, .. }) => *to,
                _ => None,
            }
        }
        _ => None,
    }
}

fn resolve_event_card_arrival(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<(ObjectRef, Zone)>, Error> {
    match &entry.trigger_context {
        events::TriggerContext::SubscribedZone { subject, event } => {
            match events::event_at(state, *event).map(|row| &row.kind) {
                Some(events::EventKind::ZoneChanged {
                    from,
                    to,
                    destination,
                    ..
                }) => {
                    if *from != Some(*subject) && *to != Some(*subject) {
                        return Err(invalid_state(
                            "move_event_card_to_owner_zone event does not match its bound subject",
                        ));
                    }
                    Ok(to.map(|arrival| (arrival, *destination)))
                }
                Some(events::EventKind::ZoneCohort { members }) => {
                    let mut matched = members.iter().filter(|member| member.subject == *subject);
                    let member = matched.next().ok_or_else(|| {
                        invalid_state(
                            "move_event_card_to_owner_zone cohort does not contain its bound subject",
                        )
                    })?;
                    if matched.next().is_some() {
                        return Err(invalid_state(
                            "move_event_card_to_owner_zone cohort repeats its bound subject",
                        ));
                    }
                    match events::event_at(state, member.event).map(|row| &row.kind) {
                        Some(events::EventKind::ZoneChanged {
                            from,
                            to,
                            destination,
                            ..
                        }) => {
                            if *from != Some(*subject) && *to != Some(*subject) {
                                return Err(invalid_state(
                                    "move_event_card_to_owner_zone cohort member does not match its bound subject",
                                ));
                            }
                            Ok(to.map(|arrival| (arrival, *destination)))
                        }
                        _ => Err(invalid_state(
                            "move_event_card_to_owner_zone cohort member lacks a committed zone change",
                        )),
                    }
                }
                _ => Err(invalid_state(
                    "move_event_card_to_owner_zone requires a committed zone-change or cohort event",
                )),
            }
        }
        events::TriggerContext::Discard { event } => {
            match events::event_at(state, *event).map(|row| &row.kind) {
                Some(events::EventKind::ZoneChanged {
                    origin: Zone::Hand,
                    destination,
                    to,
                    ..
                }) => Ok(to.map(|arrival| (arrival, *destination))),
                Some(events::EventKind::EffectDiscarded { members, .. }) => {
                    let Some(receipt) = entry.trigger_occurrence else {
                        return Err(invalid_state("opponent discard return lost its trigger receipt"));
                    };
                    let Some(source) = entry.object.source else {
                        return Err(invalid_state("opponent discard return lost its subject"));
                    };
                    if receipt.cause != *event || !events::discard_receipt(state, *event)
                        .is_some_and(|(owner, arrivals)| owner == entry.object.controller && arrivals.contains(&source))
                    {
                        return Err(invalid_state("opponent discard return does not name its exact public arrival"));
                    }
                    let destination = members.iter().find_map(|id| {
                        match &events::event_at(state, *id)?.kind {
                            events::EventKind::ZoneChanged { origin: Zone::Hand, to: Some(to), destination, .. }
                                if *to == source => Some(*destination),
                            _ => None,
                        }
                    }).ok_or_else(|| invalid_state("opponent discard return lacks the original destination"))?;
                    Ok(Some((source, destination)))
                }
                _ => Err(invalid_state(
                    "move_event_card_to_owner_zone discard context lacks a hand zone change",
                )),
            }
        }
        events::TriggerContext::Entry { permanent } => Ok(Some((*permanent, Zone::Battlefield))),
        _ => Err(invalid_state(
            "move_event_card_to_owner_zone requires a zone-change trigger context",
        )),
    }
}

fn resolve_live_event_object(
    state: &State,
    entry: &StackEntry,
    ref_kind: EventObjectRef,
    op_name: &str,
) -> Result<Option<ObjectRef>, Error> {
    let raw = match ref_kind {
        EventObjectRef::DamagedPermanent => match &entry.trigger_context {
            events::TriggerContext::Damage { event } => {
                match events::event_at(state, *event).map(|row| &row.kind) {
                    Some(events::EventKind::Damage {
                        target: events::DamageTarget::Object(obj),
                        ..
                    }) => Some(*obj),
                    _ => None,
                }
            }
            _ => None,
        },
        EventObjectRef::DamageDealer | EventObjectRef::DamageDealerPermanent => {
            match &entry.trigger_context {
                events::TriggerContext::Damage { event } => {
                    match events::event_at(state, *event).map(|row| &row.kind) {
                        Some(events::EventKind::Damage { source, .. }) => source.object,
                        _ => None,
                    }
                }
                _ => None,
            }
        }
        EventObjectRef::AttackingSource => {
            if op_name != "prohibit_next_untap_event_object" {
                return Err(invalid_state("attack source requires its untap prohibition"));
            }
            entry.object.source
        }
        EventObjectRef::PermanentObject => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                format!("{op_name} PermanentObject requires explicit trigger context binding"),
            ));
        }
        EventObjectRef::EntryObject => match &entry.trigger_context {
            events::TriggerContext::Entry { permanent } => Some(*permanent),
            events::TriggerContext::SubscribedZone { subject, .. } => Some(*subject),
            _ => None,
        },
        EventObjectRef::BlockCounterpart => {
            match (&entry.trigger_context, entry.object.source) {
                (events::TriggerContext::BlockPair { event, pair }, Some(self_obj)) => {
                    match events::event_at(state, *event).map(|row| &row.kind) {
                        Some(events::EventKind::Combat(
                            combat::CombatEvent::BlockingPairs { pairs, .. },
                        )) => pairs.get(*pair as usize).and_then(|row| {
                            if row.attacker == self_obj {
                                Some(row.blocker)
                            } else if row.blocker == self_obj {
                                Some(row.attacker)
                            } else {
                                None
                            }
                        }),
                        _ => None,
                    }
                }
                _ => None,
            }
        }
    };
    Ok(raw.filter(|&obj| {
        state
            .object(obj)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    }))
}

fn bolster_options(
    state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,
) -> Result<(u32, Vec<ObjectRef>), Error> {
    let mut names = std::collections::BTreeSet::new();
    let mut tapped_creatures = 0u32;
    let mut minimum = i32::MAX;
    let mut candidates = Vec::new();
    let read = layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| {
        card.controller == entry.object.controller && !card.phased_out
    }) {
        let Some(facts) = read.current(card.reference())? else { continue };
        if matches!(operation, Operation::BolsterArtifactTokenNames)
            && card.kind == crate::game::state::ObjectKind::Token
            && facts.has_type(CardType::Artifact) && !facts.name.is_empty()
        {
            names.insert(facts.name.clone());
        }
        if matches!(operation, Operation::BolsterTappedCreatures)
            && card.tapped
            && facts.has_type(CardType::Creature)
        {
            tapped_creatures = tapped_creatures
                .checked_add(1)
                .ok_or_else(|| invalid_state("tapped creature count exceeds the counter range"))?;
        }
        if facts.has_type(CardType::Creature) && let Some(toughness) = facts.toughness {
            if toughness < minimum {
                minimum = toughness;
                candidates.clear();
            }
            if toughness == minimum { candidates.push(card.reference()); }
        }
    }
    let amount = match operation {
        Operation::Bolster { amount } => *amount,
        Operation::BolsterTappedCreatures => tapped_creatures,
        Operation::BolsterArtifactTokenNames => u32::try_from(names.len())
            .map_err(|_| invalid_state("artifact name count exceeds the counter range"))?,
        _ => return Err(invalid_state("bolster choice lost its authored operation")),
    };
    Ok((amount, candidates))
}

fn choose_damage_source_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source_predicate: &ChooseDamageSourcePredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let context = layers::MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    let mut candidates = Vec::new();
    match source_predicate {
        ChooseDamageSourcePredicate::Object { predicate } => {
            for card in state.cards() {
                if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if layers::predicates::matches_with_state(
                    state, catalog, card, &facts, predicate, context,
                ) {
                    candidates.push(reference);
                }
            }
        }
        ChooseDamageSourcePredicate::SourceEntryDesignation { designation } => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            match designation.as_str() {
                "chosen_color" => {
                    let Some(color) = state.chosen_color(source) else {
                        return Ok(Vec::new());
                    };
                    for card in state.cards() {
                        if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out
                        {
                            continue;
                        }
                        let reference = card.reference();
                        let Some(facts) =
                            layers::current_characteristics(state, catalog, reference)
                                .map_err(|error| effect_error(entry, error))?
                        else {
                            continue;
                        };
                        if facts.colors.contains(&color) {
                            candidates.push(reference);
                        }
                    }
                }
                "chosen_creature_type" => {
                    let Some(creature_type) = state.chosen_creature_type(source) else {
                        return Ok(Vec::new());
                    };
                    for card in state.cards() {
                        if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out
                        {
                            continue;
                        }
                        let reference = card.reference();
                        let Some(facts) =
                            layers::current_characteristics(state, catalog, reference)
                                .map_err(|error| effect_error(entry, error))?
                        else {
                            continue;
                        };
                        if facts
                            .subtypes
                            .iter()
                            .any(|st| st.eq_ignore_ascii_case(creature_type))
                        {
                            candidates.push(reference);
                        }
                    }
                }
                other => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        format!(
                            "choose_damage_source does not support source entry designation '{other}'"
                        ),
                    ));
                }
            }
        }
    }
    candidates.sort();
    candidates.dedup();
    Ok(candidates)
}

fn next_operation<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    Ok(current_instruction(catalog, entry)?.map(|current| current.operation))
}

fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced object incarnation",
        )),
    }
}

pub(crate) fn cause(entry: &StackEntry) -> Option<events::EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

fn finish_damage(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Damage { continuation },
        )),
    }
}

fn ensure_supported_public_zone_followup(
    catalog: &Catalog,
    followup: &PublicZoneFollowup,
) -> Result<(), Error> {
    if let PublicZoneFollowupAction::CreateTokenPerCard { token, .. } = &followup.action
        && catalog.token(token).is_none()
    {
        return Err(invalid_artifact(format!(
            "move_public_zone_set followup token '{token}' is not registered in catalog"
        )));
    }
    Ok(())
}

fn apply_public_zone_followup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &PublicZoneSelection,
    followup: &PublicZoneFollowup,
    arrivals: &[events::ZoneArrival],
) -> Result<EffectProgress, Error> {
    ensure_supported_public_zone_followup(catalog, followup)?;
    let expected_destination = selection.destination();
    let default_predicate = ObjectPredicate {
        zones: vec![expected_destination],
        ..ObjectPredicate::default()
    };
    let mut effective_predicate = followup.predicate.clone();
    effective_predicate.zones = vec![expected_destination];
    let match_all = effective_predicate == default_predicate;
    let context = layers::MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    let mut matched = 0u32;
    for arrival in arrivals {
        if arrival.destination != expected_destination {
            continue;
        }
        let qualifies = if match_all {
            true
        } else {
            layers::current_characteristics(state, catalog, arrival.object)?
                .is_some_and(|facts| layers::matches(&facts, &effective_predicate, context))
        };
        if qualifies {
            matched = matched
                .checked_add(1)
                .ok_or_else(|| invalid_state("public zone move followup count overflow"))?;
        }
    }
    if matched == 0 {
        return Ok(completed(!arrivals.is_empty()));
    }
    match &followup.action {
        PublicZoneFollowupAction::GrantHasteToArrivals => {
            let subjects: Vec<ObjectRef> = arrivals.iter()
                .filter(|arrival| arrival.destination == Zone::Battlefield)
                .map(|arrival| arrival.object).collect();
            layers::add_until_end_of_turn_set(state, catalog, &subjects, layers::Modifier {
                keywords: vec![Keyword::Haste], ..Default::default()
            })?;
            Ok(completed(!subjects.is_empty()))
        }
        PublicZoneFollowupAction::GainLifePerCard { amount_per_card } => {
            let amount = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup life gain overflow"))?;
            events::apply_life_batch(
                state,
                catalog,
                events::LifeBatch {
                    losses: Vec::new(),
                    gain: events::LifeGainPlan::Fixed {
                        seat: entry.object.controller,
                        amount,
                    },
                    source: bindings::source_facts(state, catalog, entry)?,
                    cause: cause(entry),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        PublicZoneFollowupAction::AddSourceCountersPerCard {
            counter,
            amount_per_card,
        } => {
            let total = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup counter overflow"))?;
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(!arrivals.is_empty()));
            };
            place_counters(state, catalog, entry, source, *counter, total)?;
            Ok(completed(true))
        }
        PublicZoneFollowupAction::CreateTokenPerCard {
            token,
            quantity_per_card,
        } => {
            let total = matched
                .checked_mul(*quantity_per_card)
                .ok_or_else(|| invalid_state("public zone move followup token count overflow"))?;
            match create_token_for(
                state, catalog, entry, token, total, None, false, false, None,
            )? {
                EffectProgress::Complete(_) => Ok(completed(true)),
                other => Ok(other),
            }
        }
        PublicZoneFollowupAction::LoseLifeEachOpponentPerCard { amount_per_card } => {
            let amount = matched
                .checked_mul(*amount_per_card)
                .ok_or_else(|| invalid_state("public zone move followup life loss overflow"))?;
            let actor = entry.object.controller;
            let losses: Vec<(SeatId, u32)> = scheduler::apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != actor)
                .map(|seat| (seat, amount))
                .collect();
            if losses.is_empty() {
                return Ok(completed(!arrivals.is_empty()));
            }
            let source = bindings::source_facts(state, catalog, entry)?;
            events::lose_life_batch(state, catalog, &losses, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
    }
}

fn ensure_supported_destroy_all_followup(
    catalog: &Catalog,
    followup: &DestroyAllFollowup,
) -> Result<(), Error> {
    match followup {
        DestroyAllFollowup::GainLifePerDestroyed { .. }
        | DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness
        | DestroyAllFollowup::LoseLifePerDestroyed { .. }
        | DestroyAllFollowup::DrawPerDestroyed { .. }
        | DestroyAllFollowup::AddSourceCountersPerDestroyed { .. }
        | DestroyAllFollowup::DeadlyTempestLifeLoss => Ok(()),
        DestroyAllFollowup::CreateTokenPerDestroyed { token, .. } => {
            if catalog.token(token).is_none() {
                return Err(invalid_artifact(format!(
                    "destroy_all_with_followup token '{token}' is not registered in catalog"
                )));
            }
            Ok(())
        }
        DestroyAllFollowup::CullingRitualMana => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup culling_ritual_mana requires a held sweep mana-choice continuation",
        )),
        DestroyAllFollowup::SeedsOfInnocenceLife => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup seeds_of_innocence_life requires indestructible-inclusive binding and multi-seat life gain batch",
        )),
        DestroyAllFollowup::NecromanticSelectionReturn => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "destroy_all_with_followup necromantic_selection_return requires held graveyard return continuation and resolved-spell exile hook",
        )),
    }
}

fn scoped_destroy_all_subjects(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: &[events::DestructionProposal],
    scope: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let matches: std::collections::BTreeSet<ObjectRef> =
        layers::select_battlefield(state, catalog, scope, match_context(entry))?
            .into_iter()
            .collect();
    Ok(proposals
        .iter()
        .map(|proposal| proposal.subject)
        .filter(|subject| matches.contains(subject))
        .collect())
}

pub(crate) fn paid_verse_limit(state: &State, entry: &StackEntry) -> Result<u16, Error> {
    use crate::game::artifacts::cost::CostSlotId;
    let paid = entry.paid_cost.as_ref().ok_or_else(|| invalid_state("verse activation lacks payment"))?;
    let source = paid.source_payment.as_ref().ok_or_else(|| invalid_state("verse activation lacks source departure"))?;
    if entry.object.kind != crate::game::scheduler::StackKind::ActivatedAbility
        || entry.object.source != Some(paid.announced_source)
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || source.object != paid.announced_source || source.slot != CostSlotId::SOURCE
        || source.occurrence != 0 || source.tap_paid
    {
        return Err(invalid_state("verse source payment differs from the resolving ability"));
    }
    let receipt = events::paid_departure(
        state, source.object, source.departure_event, paid.payer, &paid.ability,
        CostSlotId::SOURCE, events::PaidDepartureKind::Sacrifice,
    ).map_err(|error| effect_error(entry, error))?;
    let counters = receipt.counters_before().ok_or_else(|| invalid_state("missing pre-sacrifice counters"))?;
    Ok(u16::try_from(counters.get("verse").copied().unwrap_or(0)).unwrap_or(u16::MAX))
}

fn verse_destruction_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    regeneration: super::artifacts::recipient::RegenerationPolicy,
) -> Result<Option<Vec<events::DestructionProposal>>, Error> {
    use super::artifacts::action_targets::TargetCount;
    let Some(ability) = resolution_ability(catalog, entry)? else { return Ok(None) };
    let [group] = ability.target_groups.as_slice() else { return Ok(None) };
    if group.count != TargetCount::UpToSourceVerse {
        return Ok(None);
    }
    let declared = bindings::bound_target_group(entry, 0)?;
    if declared.len() > usize::from(paid_verse_limit(state, entry)?)
        || declared.len() != entry.object.targets.len()
        || declared.iter().collect::<std::collections::BTreeSet<_>>().len() != declared.len()
    {
        return Err(invalid_state("invalid paid verse target group"));
    }
    let mut proposals = Vec::new();
    for target in declared {
        if !actions::target_is_legal(state, catalog, bindings::target_context(entry),
            &group.requirement, target)?
        {
            continue;
        }
        let Target::Object { object } = *target else { return Err(invalid_state("verse target is not an object")) };
        if layers::current_characteristics(state, catalog, object)?
            .is_some_and(|facts| !facts.has_keyword(Keyword::Indestructible))
        {
            proposals.push(events::DestructionProposal {
                subject: object, cause:events::DestructionCause::Effect {event:cause(entry)}, regeneration,
            });
        }
    }
    Ok(Some(proposals))
}

fn sweep_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<events::DestructionProposal>, Error> {
    use super::artifacts::instruction::SweepManaValue;
    use super::artifacts::object_predicate::ManaValueFilter;
    use super::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let (predicate, bound) = match operation {
        Operation::ChoosePublicObject { choice }
            if matches!(choice, crate::game::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | crate::game::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy) => {
            return public_object_choice::destruction_proposals(state, catalog, entry, *choice);
        }
        Operation::DestroyCreatureIf { target, condition } => {
            return conditional_destruction::proposals(state, catalog, entry, *target, *condition);
        }
        Operation::DestroyEventObject { ref_kind, regeneration } => {
            let subject = resolve_live_event_object(state, entry, *ref_kind, "destroy_event_object")?;
            return Ok(subject.into_iter().map(|subject| events::DestructionProposal {
                subject,
                cause: events::DestructionCause::Effect { event: cause(entry) },
                regeneration: *regeneration,
            }).collect());
        }
        Operation::DestroyForControllerTokens { .. } => {
            return sweep_proposals(state, catalog, entry, &Operation::DestroyTargets {
                targets: vec![], regeneration: RegenerationPolicy::Allowed, announced_target_count: true,
            });
        }
        Operation::DestroyTargets {
            targets,
            regeneration,
            announced_target_count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "destroy_targets with announced_target_count requires artifact schema 6",
                ));
            }
            if *announced_target_count && targets.is_empty()
                && let Some(proposals) = verse_destruction_proposals(state, catalog, entry, *regeneration)?
            {
                return Ok(proposals);
            }
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut proposals = Vec::new();
            let op_cause = cause(entry);
            for slot_index in slots {
                let Some(obj) = bindings::legal_target_object(state, catalog, entry, slot_index)? else {
                    continue;
                };
                let Ok(card) = state.object(obj) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out || !seen.insert(obj) {
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, obj)? else {
                    continue;
                };
                if facts.zone != Zone::Battlefield || facts.has_keyword(Keyword::Indestructible) {
                    continue;
                }
                proposals.push(events::DestructionProposal {
                    subject: obj,
                    cause: events::DestructionCause::Effect { event: op_cause },
                    regeneration: *regeneration,
                });
            }
            return Ok(proposals);
        }
        Operation::DestroyAttachedSet { scope } =>
            return attached_destruction_proposals(state, catalog, entry, *scope),
        Operation::DestroyByManaValue { predicate, bound } => (predicate, *bound),
        _ => return Err(invalid_state("destruction lost its authored set")),
    };
    let value = if let SweepManaValue::SourceCounter { counter, .. } = bound {
        let source = entry.object.source.ok_or_else(|| invalid_state("counter sweep lacks its source"))?;
        if let Ok(card) = state.object(source)
            && card.zone == Zone::Battlefield
        {
            card.counters.get(events::counter_name(counter)).copied().unwrap_or(0)
        } else {
            let receipt = events::departure(state, source)
                .filter(|receipt| receipt.before.origin == Zone::Battlefield)
                .ok_or_else(|| invalid_state("counter sweep lacks its source departure"))?;
            receipt.counters_before()
                .ok_or_else(|| invalid_state("counter sweep lacks the pre-departure counters"))?
                .get(events::counter_name(counter)).copied().unwrap_or(0)
        }
    } else if bound == SweepManaValue::CastSpell {
        amounts::committed_cast_mana_value(state, entry)?
    } else if bound == SweepManaValue::AtMostPaidX
        && (entry.object.kind == super::scheduler::StackKind::Spell
            || entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .is_some_and(|ability| admission::is_fixed_discard_x_activation(
                    ability, 1, crate::game::artifacts::ManaColor::Red,
                )))
    {
        bindings::paid_announced_x(state, catalog, entry)?
    } else {
        let paid = entry.paid_cost.as_ref().ok_or_else(|| invalid_state("missing sweep payment"))?;
        let cost = paid.source_payment.ok_or_else(|| invalid_state("missing source sacrifice"))?;
        if Some(cost.object) != entry.object.source || cost.object != paid.announced_source
            || paid.payer != entry.object.controller
            || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        {
            return Err(invalid_state("mana value sweep changed its paid source"));
        }
        let receipt = events::paid_departure(state, cost.object, cost.departure_event,
            paid.payer, &paid.ability, cost.slot, events::PaidDepartureKind::Sacrifice)
            .map_err(|error| effect_error(entry, error))?;
        if receipt.before.origin != Zone::Battlefield {
            return Err(invalid_state("mana value sweep lost its battlefield source"));
        }
        match bound {
            SweepManaValue::ChargeCounters | SweepManaValue::FuseCounters => {
                let counter = if bound == SweepManaValue::ChargeCounters {
                    CounterKind::Charge
                } else {
                    CounterKind::Fuse
                };
                receipt.counters_before()
                    .ok_or_else(|| invalid_state("missing pre-sacrifice counter snapshot"))?
                    .get(events::counter_name(counter)).copied().unwrap_or(0)
            }
            SweepManaValue::EqualPaidX | SweepManaValue::AtMostPaidX =>
                bindings::paid_announced_x(state, catalog, entry)?,
            SweepManaValue::CastSpell | SweepManaValue::SourceCounter { .. } =>
                return Err(invalid_state("unpaid sweep has no payment")),
        }
    };
    let mut predicate = predicate.clone();
    predicate.mana_value = Some(if bound == SweepManaValue::AtMostPaidX {
        ManaValueFilter::AtMost(value)
    } else {
        ManaValueFilter::Equal(value)
    });
    let batch = DestructionBatch {
        recipients: RecipientRef::Battlefield { predicate },
        regeneration: match bound {
            SweepManaValue::SourceCounter { regeneration, .. } => regeneration,
            _ => RegenerationPolicy::Allowed,
        },
    };
    batch::destruction_event_proposals(state, catalog, entry, &batch, cause(entry))
}

fn attached_destruction_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: super::artifacts::instruction::AttachedDestructionScope,
) -> Result<Vec<events::DestructionProposal>, Error> {
    use super::artifacts::instruction::AttachedDestructionScope as Scope;
    use super::artifacts::recipient::RegenerationPolicy;
    use super::state::AttachmentTarget;
    let mut hosts = std::collections::BTreeSet::new();
    if scope == Scope::CreaturesAndAttached {
        for card in state.battlefield().filter(|card| !card.phased_out) {
            if layers::current_characteristics(state, catalog, card.reference())?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
            {
                hosts.insert(card.reference());
            }
        }
    } else if let Some(Target::Object { object }) = bindings::current_bound_target(state, entry, 0)? {
        hosts.insert(object);
    }
    let mut proposals = Vec::new();
    // Select against one snapshot, including attachments of indestructible hosts.
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let subject = card.reference();
        let destroy_host = matches!(scope, Scope::CreaturesAndAttached | Scope::FlyingCreatureAndEquipment)
            && hosts.contains(&subject);
        if !destroy_host && !matches!(card.attached_to,
            Some(AttachmentTarget::Object(host)) if hosts.contains(&host))
        {
            continue;
        }
        let facts = layers::current_characteristics(state, catalog, subject)?
            .ok_or_else(|| invalid_state("attachment destruction lost public characteristics"))?;
        let has = |subtype: &str| facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case(subtype));
        let selected = destroy_host || match scope {
            Scope::EquipmentOnCreature | Scope::FlyingCreatureAndEquipment => has("equipment"),
            Scope::AurasOnLand => has("aura"),
            Scope::AurasEquipmentOnCreature => has("aura") || has("equipment"),
            Scope::CreaturesAndAttached => true,
        };
        if selected && !facts.has_keyword(Keyword::Indestructible) {
            proposals.push(events::DestructionProposal {
                subject,
                cause: events::DestructionCause::Effect { event: cause(entry) },
                regeneration: RegenerationPolicy::Allowed,
            });
        }
    }
    Ok(proposals)
}

fn finish_sweep_destruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    progress: events::DestructionProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        events::DestructionProgress::Awaiting(continuation) => Ok(pending_effect(
            entry, PendingInstruction::DestroyAllReplacement { continuation, path: path.clone() },
        )),
        events::DestructionProgress::Complete(draft) => {
            if entry.reflexive_body.is_empty()
                && let Operation::DestroyForControllerTokens { token, destroyed_only, graveyard_only } =
                    path::operation_at(catalog, entry, path)?
            {
                let proposals = sweep_proposals(state, catalog, entry, &Operation::DestroyTargets {
                    targets: vec![], regeneration: super::artifacts::recipient::RegenerationPolicy::Allowed,
                    announced_target_count: true,
                })?;
                let controllers = proposals.iter().map(|proposal| {
                    Ok((proposal.subject, state.object(proposal.subject)?.controller))
                }).collect::<Result<std::collections::BTreeMap<_, _>, Error>>()?;
                let outcome = draft.commit_with_demands(state, catalog,
                    zone_results::departure_demands(catalog, entry, Some(path))?)
                    .map_err(|error| effect_error(entry, error))?;
                let seats = if *destroyed_only {
                    outcome.destroyed_matching_proposals(&proposals).iter()
                        .filter(|arrival| !*graveyard_only || arrival.destination == Zone::Graveyard)
                        .map(|arrival| controllers.get(&arrival.previous).copied()
                            .ok_or_else(|| invalid_state("lost destroyed creature's controller")))
                        .collect::<Result<Vec<_>, _>>()?
                } else {
                    controllers.into_values().collect()
                };
                return tokens::create_for_controllers(state, catalog, entry, token, seats);
            }
            let outcome = draft.commit_with_demands(state, catalog,
                zone_results::departure_demands(catalog, entry, Some(path))?)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!outcome.arrivals.is_empty()))
        }
    }
}

fn execute_destroy_all_with_followup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    batch: &super::artifacts::recipient::DestructionBatch,
    scope: &ObjectPredicate,
    followup: &DestroyAllFollowup,
) -> Result<EffectProgress, Error> {
    followup.validate()?;
    ensure_supported_destroy_all_followup(catalog, followup)?;
    let proposals =
        batch::destruction_event_proposals(state, catalog, entry, batch, cause(entry))?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let scoped = scoped_destroy_all_subjects(state, catalog, entry, &proposals, scope)?;
    let progress =
        events::prepare_destruction_progress(state, catalog, proposals.clone(), Vec::new())
            .map_err(|error| effect_error(entry, error))?;
    finish_destroy_all_with_followup(
        state, catalog, entry, path, proposals, scoped, followup, progress,
    )
}

#[allow(clippy::too_many_arguments)]
fn finish_destroy_all_with_followup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    proposals: Vec<events::DestructionProposal>,
    scoped: Vec<ObjectRef>,
    followup: &DestroyAllFollowup,
    progress: events::DestructionProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        events::DestructionProgress::Complete(draft) => draft,
        events::DestructionProgress::Awaiting(continuation) => {
            return Ok(pending_effect(
                entry,
                PendingInstruction::DestroyAllReplacement {
                    continuation,
                    path: path.clone(),
                },
            ));
        }
    };
    let mut demands = zone_results::departure_demands(catalog, entry, Some(path))?;
    if matches!(followup, DestroyAllFollowup::DeadlyTempestLifeLoss
        | DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness)
    {
        for proposal in &proposals {
            demands.entry(proposal.subject).or_default().effective = true;
        }
    }
    let outcome = draft
        .commit_with_demands(state, catalog, demands)
        .map_err(|error| effect_error(entry, error))?;
    let destroyed = outcome.destroyed_matching_proposals(&proposals);
    let destroyed_any = !destroyed.is_empty();
    let scoped_set: std::collections::BTreeSet<ObjectRef> = scoped.into_iter().collect();
    let counted: Vec<events::ZoneArrival> = destroyed
        .into_iter()
        .filter(|arrival| scoped_set.contains(&arrival.previous))
        .collect();
    if counted.is_empty() {
        return Ok(completed(destroyed_any));
    }
    match followup {
        DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness => {
            let [arrival] = counted.as_slice() else {
                return Err(invalid_state("destruction toughness requires a single committed target"));
            };
            let receipt = events::departure(state, arrival.previous)
                .filter(|receipt| receipt.event == arrival.event)
                .and_then(events::DepartureReceipt::effective)
                .ok_or_else(|| invalid_state("destruction toughness lacks its departure facts"))?;
            let amount = receipt.toughness
                .and_then(|value| u32::try_from(value).ok()).unwrap_or(0);
            if amount == 0 { return Ok(completed(destroyed_any)); }
            let source = bindings::source_facts(state, catalog, entry)?;
            events::apply_life_batch(state, catalog, events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount },
                source,
                cause: cause(entry),
            }).map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::GainLifePerDestroyed { multiplier } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let amount = count
                .checked_mul(*multiplier)
                .ok_or_else(|| invalid_state("destroy-all life gain overflow"))?;
            if amount == 0 {
                return Ok(completed(destroyed_any));
            }
            events::apply_life_batch(
                state,
                catalog,
                events::LifeBatch {
                    losses: Vec::new(),
                    gain: events::LifeGainPlan::Fixed {
                        seat: entry.object.controller,
                        amount,
                    },
                    source: bindings::source_facts(state, catalog, entry)?,
                    cause: cause(entry),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::LoseLifePerDestroyed { multiplier } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let amount = count.checked_mul(*multiplier)
                .ok_or_else(|| invalid_state("destroy-all life loss overflow"))?;
            let source = bindings::source_facts(state, catalog, entry)?;
            events::lose_life_batch(
                state, catalog, &[(entry.object.controller, amount)], source, cause(entry),
            ).map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::DrawPerDestroyed { amount } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let total = count
                .checked_mul(*amount)
                .ok_or_else(|| invalid_state("destroy-all draw count overflow"))?;
            if total == 0 {
                return Ok(completed(destroyed_any));
            }
            if catalog.schema_version() >= 5 {
                let progress =
                    draws::start(state, catalog, entry, entry.object.controller, total)?;
                if matches!(progress, EffectProgress::Pending(_)) {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "destroy_all_with_followup does not yet support interactive draw-replacement continuations",
                    ));
                }
                Ok(progress)
            } else {
                publish_draws_to(state, catalog, entry, entry.object.controller, total)?;
                Ok(completed(true))
            }
        }
        DestroyAllFollowup::AddSourceCountersPerDestroyed { counter, amount } => {
            let count = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            let total = count
                .checked_mul(*amount)
                .ok_or_else(|| invalid_state("destroy-all counter count overflow"))?;
            if total == 0 {
                return Ok(completed(destroyed_any));
            }
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(destroyed_any));
            };
            place_counters(state, catalog, entry, source, *counter, total)?;
            Ok(completed(true))
        }
        DestroyAllFollowup::CreateTokenPerDestroyed { token, tapped } => {
            let total = u32::try_from(counted.len())
                .map_err(|_| invalid_state("destroy-all count exceeds u32"))?;
            match create_token_for(
                state, catalog, entry, token, total, None, *tapped, false, None,
            )? {
                EffectProgress::Complete(_) => Ok(completed(true)),
                other => Ok(other),
            }
        }
        DestroyAllFollowup::DeadlyTempestLifeLoss => {
            let mut by_seat = std::collections::BTreeMap::<SeatId, u32>::new();
            for arrival in &counted {
                let controller = events::departure(state, arrival.previous)
                    .and_then(|receipt| receipt.effective())
                    .ok_or_else(|| {
                        invalid_state(
                            "destroy-all per-controller loss lacks retained pre-departure facts",
                        )
                    })?
                    .controller;
                let slot = by_seat.entry(controller).or_default();
                *slot = slot
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("destroy-all per-controller loss overflow"))?;
            }
            let losses: Vec<(SeatId, u32)> = scheduler::apnap_order(state)
                .into_iter()
                .filter_map(|seat| {
                    let amount = *by_seat.get(&seat)?;
                    (amount > 0).then_some((seat, amount))
                })
                .collect();
            if losses.is_empty() {
                return Ok(completed(destroyed_any));
            }
            let source = bindings::source_facts(state, catalog, entry)?;
            events::lose_life_batch(state, catalog, &losses, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DestroyAllFollowup::CullingRitualMana
        | DestroyAllFollowup::SeedsOfInnocenceLife
        | DestroyAllFollowup::NecromanticSelectionReturn => {
            ensure_supported_destroy_all_followup(catalog, followup)?;
            unreachable!()
        }
    }
}

fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    let effect = EffectContinuation {
        frame: entry.into(),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    EffectProgress::Pending(EffectDecision {
        actor: effect.actor(),
        continuation: effect,
    })
}

fn publish_draws_to(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    amount: u32,
) -> Result<(), Error> {
    for _ in 0..amount {
        if state
            .draw(actor, 1)
            .map_err(|error| effect_error(entry, error))?
            .is_empty()
        {
            break;
        }
        events::publish_committed_draw(state, catalog, actor, events::DrawMode::DuringPlay)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

fn movement_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<ZoneProposal>, Error> {
    if let Operation::ReturnGraveyardAuraAttached { minimum_mana_value } = operation {
        return graveyard_aura::proposals(state, catalog, entry, *minimum_mana_value);
    }
    if matches!(operation, Operation::ReanimateAttachmentDeparture { transformed: true, .. }) {
        return attached_permanent::transformed_aura_return_proposals(state, catalog, entry);
    }
    if matches!(operation, Operation::ReanimateContextCardLki { .. } | Operation::ReanimateAttachmentDeparture { transformed: false, .. }) {
        return death_returns::proposals(state, catalog, entry, operation);
    }
    if let Operation::ReanimateOwnCreatureWithRider { rider } = operation {
        return reanimation_riders::proposals(state, catalog, entry, *rider);
    }
    if matches!(operation, Operation::ReanimateSmallGraveyardCreaturesThenCounter) {
        let count = single_declared_target_group_len(entry)?
            .filter(|count| *count <= 2)
            .ok_or_else(|| invalid_state("upkeep return lost its single up-to-two graveyard group"))?;
        let mut proposals = Vec::new();
        for slot in 0..count {
            let Some(object) = bindings::legal_bound_object(state, catalog, entry, slot)? else {
                continue;
            };
            state.validate_reanimate_target(catalog, object)
                .map_err(|error| effect_error(entry, error))?;
            if state.object(object).map_err(invalid_state)?.owner != entry.object.controller {
                return Err(invalid_state("upkeep return changed its owned graveyard target"));
            }
            proposals.push(ZoneProposal::for_object(
                state, object, Zone::Battlefield, Some(entry.object.controller),
            ).map_err(|error| effect_error(entry, error))?);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::ReanimateObservedDeathWithForm { .. }) {
        return death_combat::observed_death_return(state, entry);
    }
    if matches!(operation, Operation::ReanimateOpposingGraveyardCohort) {
        let group = crate::game::artifacts::action_targets::TargetGroup::opposing_graveyard_creatures_per_owner();
        return zone_results::retained_player_moves(state, catalog, entry, &group, Zone::Battlefield);
    }
    if let Operation::ReanimateWithForm { target, .. } = operation {
        let slot = usize::from(*target);
        if bindings::current_bound_target(state, entry, slot)?.is_none() {
            return Ok(Vec::new());
        }
        let Some(object) = bindings::legal_bound_object(state, catalog, entry, slot)? else {
            return Ok(Vec::new());
        };
        state.validate_reanimate_target(catalog, object).map_err(|error| effect_error(entry, error))?;
        return Ok(vec![ZoneProposal::for_object(state, object, Zone::Battlefield, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::ReanimateTargetToOwner { target } = operation {
        let Some(object) = bindings::legal_bound_object(state, catalog, entry, usize::from(*target))?
        else {
            return Ok(Vec::new());
        };
        state.validate_reanimate_target(catalog, object)
            .map_err(|error| effect_error(entry, error))?;
        let owner = state.object(object).map_err(invalid_state)?.owner;
        return Ok(vec![ZoneProposal::for_object(state, object, Zone::Battlefield, Some(owner))
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::ChoosePublicObject { choice } = operation {
        return public_object_choice::zone_proposals(state, catalog, entry, *choice);
    }
    if matches!(operation, Operation::ReanimateAfterMill | Operation::BounceForPowerCounters) {
        return choose_option::chosen_movement(state, catalog, entry, matches!(operation, Operation::BounceForPowerCounters));
    }
    if let Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } } = operation {
        return match reveal_until::prefix_plan(state,catalog,entry,*damaged_player)? {
            reveal_until::PrefixPlan::Ready(proposals) => Ok(proposals),
            reveal_until::PrefixPlan::Order(..) => Err(invalid_state("graveyard orders are incomplete")),
        };
    }
    if let Operation::ApplyDelayedReferredObject { action } = operation {
        use crate::game::artifacts::instruction::DelayedFixedObjectAction as Action;
        if *action == Action::SacrificeCreatedTokenGroup {
            let referred = events::created_token_group_firing(state, entry)
                .ok_or_else(|| invalid_state("created token sacrifice lacks its exact fired group"))?;
            return referred.iter().copied().filter(|object| state.object(*object).is_ok_and(|card|
                card.zone == Zone::Battlefield && !card.phased_out && card.kind == crate::game::state::ObjectKind::Token
                    && card.controller == entry.object.controller))
                .map(|object| ZoneProposal::for_object(state, object, Zone::Graveyard, None))
                .collect::<Result<Vec<_>, _>>().map_err(|error| effect_error(entry, error));
        }
        if delayed_schedule::is_reanimation_departure(catalog, entry) {
            return delayed_schedule::reanimation_departure_proposals(state, catalog, entry, *action);
        }
        let destination = match action {
            Action::ReturnDeathArrivalToOwnerHand => Zone::Hand,
            Action::ReturnSacrificeArrivalToOwnerBattlefield
            | Action::ReturnDeathArrivalToOwnerBattlefield => Zone::Battlefield,
            Action::ReturnWhileSourcePresent => {
                if bindings::live_battlefield_source(state, entry).is_none() {
                    return Ok(vec![]);
                }
                Zone::Battlefield
            }
            _ => return Err(invalid_state("unexpected delayed movement")),
        };
        let events::TriggerContext::Delayed { event } = entry.trigger_context else {
            return Err(invalid_state("delayed graveyard return has no firing event"));
        };
        let Some(events::EventKind::DelayedTriggerFired { referred, controller, .. }) =
            events::event_at(state, event).map(|row| &row.kind)
        else { return Err(invalid_state("missing delayed graveyard return event")); };
        let [object] = referred.as_slice() else {
            return Err(invalid_state("delayed graveyard return needs one referred card"));
        };
        if entry.object.controller != *controller || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("delayed graveyard return changed its binding"));
        }
        let Ok(card) = state.object(*object) else { return Ok(vec![]); };
        if card.zone != Zone::Graveyard || card.physical.is_none()
            || !state.player(card.owner).is_ok_and(|p| p.in_game)
            || (destination == Zone::Battlefield
                && !state.can_return_departed_permanent(catalog, *object, Zone::Graveyard))
        {
            return Ok(vec![]);
        }
        if matches!(action, Action::ReturnWhileSourcePresent) && card.owner != entry.object.controller {
            return Err(invalid_state("delayed source-bound return lost its controller"));
        }
        let owner = (destination == Zone::Battlefield).then_some(card.owner);
        return Ok(vec![ZoneProposal::for_object(state, *object, destination, owner)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter)
    {
        let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("death return lacks a death occurrence"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("death equipment return changed its triggering event"));
        }
        let receipt = events::departure(state, subject)
            .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
            .ok_or_else(|| invalid_state("death equipment return lost its exact arrival"))?;
        let controlled_counter = matches!(operation, Operation::ReturnControlledDeathWithFlyingCounter);
        if !receipt.effective().is_some_and(|facts| facts.has_type(CardType::Creature)
            && (!controlled_counter || (facts.controller == entry.object.controller && !facts.has_keyword(Keyword::Flying))))
            || (!controlled_counter && (receipt.before.owner != entry.object.controller || !receipt.before.is_physical_card()))
        {
            return Err(invalid_state("death return changed its required creature or participant"));
        }
        if state.validate_reanimate_target(catalog, receipt.arrival).is_err() {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, receipt.arrival, Zone::Battlefield, Some(receipt.before.owner),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner) {
        let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("tapped return lacks a death occurrence"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || entry.object.source != Some(subject)
            || !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == event)
        {
            return Err(invalid_state("counterless return changed its source or death event"));
        }
        let (arrival, owner) = if matches!(operation, Operation::ReturnCounterlessDeathTapped) {
            let receipt = events::departure(state, subject)
                .filter(|receipt| receipt.event == event && receipt.left_battlefield_to_graveyard())
                .ok_or_else(|| invalid_state("counterless return lost its source departure"))?;
            if !receipt.counters_before().ok_or_else(|| invalid_state("counterless return lacks counters"))?
                .values().all(|&count| count == 0)
            {
                return Ok(Vec::new());
            }
            (receipt.arrival, receipt.before.owner)
        } else {
            let Some(events::EventKind::ZoneChanged {
                from: Some(prior), to: Some(arrival), origin: Zone::Battlefield,
                destination: Zone::Graveyard, ..
            }) = events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("tapped return lacks its committed death move")) };
            if *prior != subject || arrival.id != subject.id
                || subject.incarnation.checked_add(1) != Some(arrival.incarnation)
            {
                return Err(invalid_state("tapped return changed its death incarnation"));
            }
            let Ok(card) = state.object(*arrival) else { return Ok(Vec::new()) };
            (*arrival, card.owner)
        };
        if state.validate_reanimate_target(catalog, arrival).is_err() {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, arrival, Zone::Battlefield, Some(owner),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if reanimation::is_followup_return(operation) {
        return reanimation::proposals(state, catalog, entry, operation);
    }
    if let Operation::ReturnContextCardLkiToOwnerHand {
        require_graveyard,
        expected_zone_change_counter,
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "return_context_card_lki_to_owner_hand requires artifact schema 6",
            ));
        }
        let Some(context_card) = context_card_lki_ref(state, entry) else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(context_card) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if *require_graveyard && card.zone != Zone::Graveyard {
            return Ok(Vec::new());
        }
        if *expected_zone_change_counter && card.incarnation != context_card.incarnation {
            return Ok(Vec::new());
        }
        if card.zone == Zone::Hand {
            return Ok(Vec::new());
        }
        // CR 400.3: always return to the card's owner's hand, not controller's.
        let proposal = ZoneProposal::for_object(state, context_card, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if let Operation::MoveEnchantedCreature { destination, .. } = operation {
        operation.validate()?;
        let Some(host) = attached_permanent::enchanted_creature_for_move(state, catalog, entry)?
            else { return Ok(Vec::new()) };
        return Ok(vec![ZoneProposal::for_object(state, host, *destination, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::MoveEventCardToOwnerZone {
        destination,
        position,
        require_zone_change_counter,
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "move_event_card_to_owner_zone requires artifact schema 6",
            ));
        }
        match (destination, position) {
            (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => {}
            (Zone::Library, Some(pos)) => {
                pos.validate().map_err(invalid_state)?;
            }
            _ => {
                return Err(invalid_state(
                    "move_event_card_to_owner_zone requires hand/exile/graveyard without position or library with position",
                ));
            }
        }
        let blocked_event = entry.trigger_occurrence.and_then(|receipt|
            events::event_at(state, receipt.cause)).is_some_and(|row| matches!(row.kind,
                events::EventKind::Combat(combat::CombatEvent::BlockingPairs { .. })
                | events::EventKind::AttackerBecameBlocked { .. }));
        let opponent_discard = matches!(entry.trigger_context, events::TriggerContext::Discard { event }
            if matches!(events::event_at(state, event).map(|row| &row.kind),
                Some(events::EventKind::EffectDiscarded { .. })));
        if opponent_discard && ((*destination, *position, *require_zone_change_counter) != (Zone::Hand, None, true)
            || !resolution_ability(catalog, entry)?.is_some_and(|ability| matches!(ability.kind,
                AbilityKind::Triggered { event: crate::game::artifacts::TriggerEvent::SelfDiscardedByOpponentEffect })))
        {
            return Err(invalid_state("public opponent discard movement requires its exact owner-hand result"));
        }
        let arrival = if blocked_event {
            if (*destination, *position, *require_zone_change_counter) != (Zone::Hand, None, true) {
                return Err(invalid_state("blocked-attacker zone result requires return to its owner's hand"));
            }
            let authorized = resolution_ability(catalog, entry)?.is_some_and(|ability| {
                matches!(&ability.kind, AbilityKind::Triggered { event } if
                    matches!(event.subscriptions(), [sub] if matches!(sub.timing,
                        events::Timing::BecomesBlocked { subject: events::BecomesBlockedSubject::Controlled })))
                    && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation))
            });
            if !authorized {
                return Err(invalid_state("blocked attacker return requires the authored optional result"));
            }
            Some((bindings::blocked_attacker(state, entry)?, Zone::Battlefield))
        } else if matches!(entry.trigger_context, events::TriggerContext::Damage { .. }) {
            use crate::game::artifacts::{DamageDealtFilter,TriggerEvent};
            let authorized=resolution_ability(catalog,entry)?.is_some_and(|ability|
                matches!(&ability.kind, AbilityKind::Triggered {event:TriggerEvent::DamageDealtFiltered {
                    filter,batch:false,limit:None,intervening:None,
                }} if *filter==DamageDealtFilter::permanent_damage_to_controller())
                && ability.instructions.as_slice()==[Operation::MoveEventCardToOwnerZone {
                    destination:Zone::Hand,position:None,require_zone_change_counter:true,
                }]
            );
            if !authorized || (*destination,*position,*require_zone_change_counter)!=(Zone::Hand,None,true) {
                return Err(invalid_state("damage dealer return lacks the exact owner-hand instruction"));
            }
            let (dealer,_)=player_hit::player_hit(state,entry,false)?;
            Some((dealer,Zone::Battlefield))
        } else {
            resolve_event_card_arrival(state, entry)?
        };
        let Some((arrival, expected_origin)) = arrival else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(arrival) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if card.zone != expected_origin || ((blocked_event
            || matches!(entry.trigger_context,events::TriggerContext::Damage { .. })) && card.phased_out)
        {
            return Ok(Vec::new());
        }
        if *require_zone_change_counter && card.incarnation != arrival.incarnation {
            return Ok(Vec::new());
        }
        if card.zone == *destination {
            return Ok(Vec::new());
        }
        // CR 400.3: always move to the card's owner's destination zone.
        let proposal = ZoneProposal::for_object(state, arrival, *destination, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if matches!(
        operation,
        Operation::GrantCastPermission {
            grant: crate::game::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                phase: crate::game::artifacts::instruction::LinkedDeathCastPhase::Exile,
                ..
            },
        }
    ) {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "linked subtype death exile requires artifact schema 6",
            ));
        }
        let Some((arrival, expected_origin)) = resolve_event_card_arrival(state, entry)? else {
            return Ok(Vec::new());
        };
        let Ok(card) = state.object(arrival) else {
            // CR 400.7: object ceased to exist or changed incarnation.
            return Ok(Vec::new());
        };
        if card.zone != expected_origin
            || card.zone != Zone::Graveyard
            || card.incarnation != arrival.incarnation
        {
            return Ok(Vec::new());
        }
        let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    if let Operation::Haunt { target } = operation
        && bindings::legal_target_object(state, catalog, entry, usize::from(*target))?.is_none()
    {
        return Ok(Vec::new());
    }
    if matches!(operation, Operation::ExileDeathForReflexive { .. } | Operation::Haunt { .. }) {
        let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
            else { return Err(invalid_state("self-death exile requires one subscribed event")); };
        if entry.object.source != Some(subject)
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        {
            return Err(invalid_state("self-death exile requires its exact source receipt"));
        }
        let Some(events::EventKind::ZoneChanged {
            from: Some(prior), origin: Zone::Battlefield, to: Some(arrival),
            destination: Zone::Graveyard, ..
        }) = events::event_at(state, event).map(|event| &event.kind) else {
            return Err(invalid_state("self-death exile lost its graveyard arrival"));
        };
        if *prior != subject {
            return Err(invalid_state("self-death exile names another source"));
        }
        if !state.object(*arrival).is_ok_and(|card| card.zone == Zone::Graveyard) {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(state, *arrival, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::ExileDistinctControllerTargets) {
        let expected = crate::game::artifacts::instruction::DeathExileResult::ExileCreaturePerOpponent.trigger();
        if entry.reflexive_body.as_slice() != std::slice::from_ref(&expected) {
            return Err(invalid_state("per-opponent exile lost its reflexive program"));
        }
        let (_, _, groups) = reflexive_trigger_parts(&entry.reflexive_body);
        let [group] = groups else { return Err(invalid_state("expected one opponent group")); };
        return zone_results::retained_player_moves(state, catalog, entry, group, Zone::Exile);
    }
    if matches!(operation, Operation::ReturnDistinctOpponentPermanentsToHand) {
        let Some(ability) = resolution_ability(catalog, entry)? else {
            return Err(invalid_state("per-opponent return lost its activation"));
        };
        let [group] = ability.target_groups.as_slice() else {
            return Err(invalid_state("per-opponent return lost its group"));
        };
        return zone_results::retained_player_moves(state, catalog, entry, group, Zone::Hand);
    }
    if matches!(operation, Operation::ExileDeathArrivals) {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "exile_death_arrivals requires artifact schema 6",
            ));
        }
        let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context
        else {
            return Err(invalid_state(
                "exile_death_arrivals requires a subscribed-zone trigger context",
            ));
        };
        let mut death_arrivals = Vec::new();
        match events::event_at(state, event).map(|row| &row.kind) {
            Some(events::EventKind::ZoneChanged {
                from,
                origin: Zone::Battlefield,
                to,
                destination: Zone::Graveyard,
                ..
            }) => {
                if *from != Some(subject) && *to != Some(subject) {
                    return Err(invalid_state(
                        "exile_death_arrivals event does not match its bound subject",
                    ));
                }
                if let Some(arrival) = *to {
                    death_arrivals.push(arrival);
                }
            }
            Some(events::EventKind::ZoneCohort { members }) => {
                if !members.iter().any(|member| member.subject == subject) {
                    return Err(invalid_state(
                        "exile_death_arrivals cohort does not contain its bound subject",
                    ));
                }
                for member in members {
                    if let Some(events::EventKind::ZoneChanged {
                        origin: Zone::Battlefield,
                        destination: Zone::Graveyard,
                        to: Some(arrival),
                        ..
                    }) = events::event_at(state, member.event).map(|row| &row.kind)
                    {
                        death_arrivals.push(*arrival);
                    }
                }
            }
            Some(events::EventKind::ZoneChanged { .. }) => {
                return Err(invalid_state(
                    "exile_death_arrivals requires a battlefield-to-graveyard event",
                ));
            }
            _ => {
                return Err(invalid_state(
                    "exile_death_arrivals requires a committed zone-change or cohort event",
                ));
            }
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::new();
        for arrival in death_arrivals {
            if !seen.insert(arrival) {
                continue;
            }
            let Ok(card) = state.object(arrival) else {
                // CR 400.7: object ceased to exist or changed incarnation.
                continue;
            };
            if card.zone != Zone::Graveyard {
                continue;
            }
            let proposal = ZoneProposal::for_object(state, arrival, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::PutExiledCardInOwnerGraveyard { target } = operation {
        let Some(card) = bindings::legal_target_object(state, catalog, entry, usize::from(*target))? else {
            return Ok(Vec::new());
        };
        return Ok(vec![ZoneProposal::for_object(state, card, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?]);
    }
    if matches!(operation, Operation::PutGraveyardTargetsInLibrary {
        scope: crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
    }) {
        return put_graveyard_targets_in_library::announced_player_proposals(state, catalog, entry);
    }
    if let Operation::MovePublicZoneSet { selection } = operation {
        return zone_results::public_moves(state, catalog, entry, selection);
    }
    if let Operation::MovePublicZoneSetWithFollowup {
        selection,
        followup,
    } = operation
    {
        ensure_supported_public_zone_followup(catalog, followup)?;
        return zone_results::public_moves(state, catalog, entry, selection);
    }
    if let Operation::LinkedExileSetup { lifetime, subject } = operation {
        return linked_exile::linked_exile_setup_proposals(
            state, catalog, entry, *lifetime, subject,
        );
    }
    if let Operation::AirbendTargets { subjects } = operation {
        return airbend::proposals(state, catalog, entry, *subjects);
    }
    if matches!(operation, Operation::ExileBelowRevealedManaValue | Operation::ExileTargetUpToRevealedPower) {
        return revealed_exile::proposals(state, catalog, entry,
            matches!(operation, Operation::ExileTargetUpToRevealedPower));
    }
    if matches!(operation, Operation::ExileSourceWithAttacker) {
        let Some(attacker) = bindings::legal_target_object(state, catalog, entry, 0)? else {
            return Ok(Vec::new());
        };
        let source = bindings::live_battlefield_source(state, entry);
        return [source.filter(|&object| object != attacker), Some(attacker)]
            .into_iter()
            .flatten()
            .map(|object| ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error)))
            .collect();
    }
    if let Operation::ExileGraveyardGroupWithLife { outcome } = operation {
        if *outcome == crate::game::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource {
            let Some(object) = bindings::legal_target_object(state, catalog, entry, 0)? else {
                return Ok(Vec::new());
            };
            let proposal = ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state("optional exile lost its public graveyard target"));
            }
            return Ok(vec![proposal]);
        }
        return zone_results::selected_graveyard_exiles(state, catalog, entry, outcome.maximum());
    }
    if let Operation::ExileGraveyardGroupForCopies { copies } = operation {
        use crate::game::artifacts::instruction::GraveyardExileCopies;
        let maximum = match copies {
            GraveyardExileCopies::OneZombie | GraveyardExileCopies::OptionalDemon => 1,
            GraveyardExileCopies::AnnouncedZombies =>
                u16::try_from(bindings::paid_announced_x(state, catalog, entry)?)
                    .map_err(|_| invalid_state("exile copy declaration exceeds its bound"))?,
        };
        return zone_results::selected_graveyard_exiles(state, catalog, entry, maximum);
    }
    if matches!(operation, Operation::ExileGraveyardGroupForClue { .. }) {
        return zone_results::selected_graveyard_exiles(state, catalog, entry, 1);
    }
    let exile_slots: Option<&[u8]> = match operation {
        Operation::ExileTargets { targets } => Some(targets),
        Operation::ExileSameGraveyardThenDrain => Some(&[0, 1]),
        _ => None,
    };
    if let Some(targets) = exile_slots {
        let declared = single_declared_target_group_len(entry)?;
        if matches!(operation, Operation::ExileSameGraveyardThenDrain)
            && declared != Some(entry.object.targets.len())
        {
            return Err(invalid_state("exile drain lost its announced same-graveyard group"));
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            // A ranged group only binds its declared prefix. Keep flat slot checks strict.
            if declared.is_some_and(|count| usize::from(slot) >= count) {
                continue;
            }
            let slot = usize::from(slot);
            let subject = if declared.is_some() {
                let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? else {
                    continue;
                };
                subject
            } else {
                let Some(bound) = bindings::current_bound_target(state, entry, slot)? else {
                    continue;
                };
                object_operand(Some(bound))?
            };
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target exile repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(state, subject, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::MoveAnnouncedTargets { movement } = operation {
        use crate::game::artifacts::instruction::AnnouncedTargetMove;
        let (origin, destination, controller) = match movement {
            AnnouncedTargetMove::BattlefieldToOwnerHand => (Zone::Battlefield, Zone::Hand, None),
            AnnouncedTargetMove::BattlefieldToExile => (Zone::Battlefield, Zone::Exile, None),
            AnnouncedTargetMove::GraveyardToExile => (Zone::Graveyard, Zone::Exile, None),
            AnnouncedTargetMove::OwnGraveyardToBattlefield =>
                (Zone::Graveyard, Zone::Battlefield, Some(entry.object.controller)),
        };
        let count = single_declared_target_group_len(entry)?
            .filter(|&count| count == entry.object.targets.len())
            .ok_or_else(|| invalid_state("Announced move lost its exact target group"))?;
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(count);
        for slot in 0..count {
            let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? else {
                continue;
            };
            let proposal = ZoneProposal::for_object(state, subject, destination, controller)
                .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != origin || !seen.insert(subject) {
                return Err(invalid_state("Announced move lost a distinct target or its origin"));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::ReturnAnnouncedGraveyardTargetsToHand) {
        let count = if resolution_ability(catalog, entry)?.is_some_and(|ability|
            crate::game::artifacts::TargetGroup::own_graveyard_per_color(&ability.target_groups))
        {
            let groups = bindings::declared_target_groups(entry)?;
            if groups.len() != 5 {
                return Err(invalid_state("per-color return lost its five announced groups"));
            }
            let mut len = 0;
            for (index, group) in groups.iter().enumerate() {
                let slots = actions::bound_group(groups, &entry.object.targets, group.group)?;
                if usize::from(group.group.0) != index || slots.len() > 1 {
                    return Err(invalid_state("per-color return changed a declared color role"));
                }
                len += slots.len();
            }
            len
        } else {
            single_declared_target_group_len(entry)?
                .ok_or_else(|| invalid_state("graveyard return lost its declared target set"))?
        };
        if count != entry.object.targets.len() {
            return Err(invalid_state("graveyard return target count differs from its declaration"));
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut moves = Vec::new();
        for slot in 0..count {
            let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? else {
                continue;
            };
            let card = state.object(subject).map_err(invalid_state)?;
            if card.zone != Zone::Graveyard || card.owner != entry.object.controller || !seen.insert(subject) {
                return Err(invalid_state("graveyard return has invalid object or owner"));
            }
            moves.push(ZoneProposal::for_object(state, subject, Zone::Hand, None)
                .map_err(|error| effect_error(entry, error))?);
        }
        return Ok(moves);
    }
    if let Operation::ReturnToHandTargets { targets } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "multi-target return to hand requires artifact schema 6",
            ));
        }
        let single_group_len = single_declared_target_group_len(entry)?;
        // This pair has an obligatory first player and a separate optional object.
        // An absent second group is a legal empty result, never a missing flat slot.
        if targets.as_slice()==[1]
            && let Some(ability)=resolution_ability(catalog,entry)?
            && crate::game::artifacts::action_targets::TargetGroup::ordered_extra_turn_and_return_body(
                &ability.target_groups,
                &ability.instructions,
            )
            && bindings::bound_target_group(entry,1)?.is_empty()
        {
            return Ok(Vec::new());
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let slot_index = usize::from(slot);
            if single_group_len.is_some_and(|len| slot_index >= len) {
                continue;
            }
            let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot_index)?
            else {
                continue;
            };
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target return to hand repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(state, subject, Zone::Hand, None)
                .map_err(|error| effect_error(entry, error))?;
            let suspended = if proposal.origin == Zone::Exile && targets == &[0] {
                let ability = resolution_ability(catalog, entry)?;
                matches!(instruction_target_bindings(catalog, ability, entry)?.as_slice(),
                    [crate::game::artifacts::TargetRequirement::PermanentOrSuspended {
                        battlefield: crate::game::artifacts::action_targets::SuspendedBattlefieldBranch::NonlandPermanent,
                    }])
            } else {
                false
            };
            if !matches!(proposal.origin, Zone::Battlefield | Zone::Graveyard) && !suspended {
                return Err(invalid_state("return to hand lost its declared source zone"));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::ReanimateTargets { targets, .. } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "multi-target reanimation requires artifact schema 6",
            ));
        }
        let declared = single_declared_target_group_len(entry)?;
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let index = usize::from(slot);
            if declared.is_some_and(|count| index >= count) {
                continue;
            }
            let Some(bound) = bindings::current_bound_target(state, entry, index)? else {
                continue;
            };
            if declared.is_some() && !actions::target_is_legal(
                state, catalog, bindings::target_context(entry),
                &crate::game::artifacts::action_targets::TargetGroup::own_recent_graveyard_creatures().requirement,
                &bound,
            )? {
                continue;
            }
            let subject = object_operand(Some(bound))?;
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target reanimation repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(
                state,
                subject,
                Zone::Battlefield,
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state(
                    "multi-target reanimation lost its graveyard binding",
                ));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if matches!(operation, Operation::SacrificeAllBattlefieldCreatures) {
        return linked_exile::cohorts::battlefield_creature_sacrifice_proposals(state, catalog, entry);
    }
    if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed)
    {
        return linked_exile::cohorts::cast_entry_exchange_proposals(state, catalog, entry, operation);
    }
    if matches!(operation, Operation::ReturnDelayedLinkedCohort { .. })
        && !matches!(entry.trigger_context, events::TriggerContext::Delayed { .. })
    {
        return Err(invalid_state("linked cohort return requires its scheduled occurrence"));
    }
    if matches!(operation, Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnDelayedLinkedCohort { .. } | Operation::ReturnLinkedWithFirstStrike
        | Operation::ReturnLinkedWithSubtypeDraw { .. })
    {
        return linked_exile::owner_return_proposals(state, entry);
    }
    if let Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        ..
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "linked exile return requires artifact schema 6",
            ));
        }
        if *tapped && *destination == LinkedReturnDestination::Hand {
            return Err(invalid_artifact(
                "linked exile returned to hand cannot enter tapped",
            ));
        }
        let source = if matches!(lifetime, crate::game::state::ExileLinkLifetime::Champion { .. }) {
            champion::source(state, entry, false)?
        } else {
            entry.object.source.ok_or_else(|| invalid_state("linked exile return lost its source incarnation"))?
        };
        let targets = state
            .linked_exile_return_targets_checked(source, *lifetime)
            .map_err(|error| effect_error(entry, error))?;
        return match destination {
            LinkedReturnDestination::BattlefieldOwner => targets
                .into_iter()
                .map(|(subject, owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
            LinkedReturnDestination::BattlefieldController => {
                if !state
                    .player(entry.object.controller)
                    .map_err(|error| effect_error(entry, error))?
                    .in_game
                {
                    return Ok(Vec::new());
                }
                targets
                    .into_iter()
                    .map(|(subject, _owner)| {
                        ZoneProposal::for_object(
                            state,
                            subject,
                            Zone::Battlefield,
                            Some(entry.object.controller),
                        )
                        .map_err(|error| effect_error(entry, error))
                    })
                    .collect()
            }
            LinkedReturnDestination::Hand => targets
                .into_iter()
                .map(|(subject, _owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Hand, None)
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
        };
    }
    if matches!(operation, Operation::ReanimateDepartedPermanent) {
        let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
            return Err(invalid_state("linked return requires a single committed departure"));
        };
        if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
            || !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == event)
        {
            return Err(invalid_state("linked return lost its triggering event"));
        }
        let Some(events::EventKind::ZoneChanged {
            from: Some(prior), origin: Zone::Battlefield, to, destination, ..
        }) = events::event_at(state, event).map(|row| &row.kind) else {
            return Err(invalid_state("linked return did not observe a battlefield departure"));
        };
        if *prior != subject {
            return Err(invalid_state("linked return refers to the wrong departure"));
        }
        if !matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command) {
            return Ok(Vec::new());
        }
        let Some(arrival) = *to else { return Ok(Vec::new()) };
        if prior.id != arrival.id || prior.incarnation.checked_add(1) != Some(arrival.incarnation) {
            return Err(invalid_state("linked return changed the arrival incarnation"));
        }
        if !state.can_return_departed_permanent(catalog, arrival, *destination)
            || !state.player(entry.object.controller).is_ok_and(|player| player.in_game)
        {
            return Ok(Vec::new());
        }
        return Ok(vec![ZoneProposal::for_object(
            state, arrival, Zone::Battlefield, Some(entry.object.controller),
        ).map_err(|error| effect_error(entry, error))?]);
    }
    if let Operation::DeathReturnWithCounter { entry_counter } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "death_return_with_counter requires artifact schema 6",
            ));
        }
        let Some(source) = entry.object.source else {
            return Ok(Vec::new());
        };
        let Some(receipt) = events::departure(state, source) else {
            return Ok(Vec::new());
        };
        if !receipt.left_battlefield_to_graveyard() {
            return Ok(Vec::new());
        }
        let Some(counters_before) = receipt.counters_before() else {
            return Err(invalid_state(
                "death_return_with_counter missing departure counter snapshot",
            ));
        };
        if counters_before
            .get(entry_counter.name())
            .copied()
            .unwrap_or(0)
            > 0
        {
            return Ok(Vec::new());
        }
        let Ok(card) = state.object(receipt.arrival) else {
            // Card moved, was exiled, or ceased to exist since dying (CR 400.7).
            return Ok(Vec::new());
        };
        if card.zone != Zone::Graveyard
            || card.kind.is_token()
            || !state
                .player(card.owner)
                .is_ok_and(|seat| seat.in_game)
        {
            return Ok(Vec::new());
        }
        let proposal = ZoneProposal::for_object(
            state,
            receipt.arrival,
            Zone::Battlefield,
            Some(card.owner),
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    let destination = match operation {
        Operation::MoveSpellOrPermanent { destination } => destination.zone_and_position().0,
        Operation::ReturnSpellToHand { or_creature: true }
        | Operation::ReturnOpponentSpellOrNonlandToHand
        | Operation::ReturnToHand { .. } | Operation::ReturnSourceToHand
        | Operation::ReturnElfCardAndGainPowerLife { .. } => Zone::Hand,
        Operation::SacrificeSourceUnlessEscaped => {
            let occurrence = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("escape exception lacks its actual entry"))?;
            let source = entry.object.source
                .ok_or_else(|| invalid_state("escape exception lacks its original source"))?;
            if !matches!(events::event_at(state, occurrence.cause).map(|row| &row.kind),
                Some(events::EventKind::ZoneChanged { to: Some(arrived), origin,
                    destination: Zone::Battlefield, .. }) if *arrived == source && *origin != Zone::Battlefield)
            {
                return Err(invalid_state("escape exception changed its original arrival"));
            }
            if events::occurrences::entered_using_escape(state, source, occurrence.cause) {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSourceUnlessCastWith { color } => {
            let occurrence = entry.trigger_occurrence.ok_or_else(||
                invalid_state("entry sacrifice lost its trigger occurrence"))?;
            let source = match entry.trigger_context {
                events::TriggerContext::Entry { permanent } => permanent,
                events::TriggerContext::SubscribedZone { subject, event }
                    if event == occurrence.cause => subject,
                _ => return Err(invalid_state("entry sacrifice lost its source entry")),
            };
            if Some(source) != entry.object.source {
                return Err(invalid_state("entry sacrifice changed its original source"));
            }
            if events::occurrences::entry_spent_color(state, source, occurrence.cause, *color)
                .map_err(|error| effect_error(entry, error))?
            {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::CumulativeUpkeepLife { .. } | Operation::CumulativeUpkeepObjects { .. } | Operation::CumulativeUpkeepAddMana { .. } | Operation::CumulativeUpkeepUnits { .. } => {
            if !cumulative_upkeep::can_sacrifice(state, entry)? {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { minimum } => {
            let Some(attacker) = bindings::event_counter_object(state, entry, crate::game::artifacts::instruction::EventCounterBinding::CounterObject)
                else { return Ok(Vec::new()) };
            let Some(source) = bindings::live_battlefield_source(state, entry)
                else { return Ok(Vec::new()) };
            if state.object(source)?.controller != entry.object.controller
                || state.counter_count(attacker, CounterKind::PlusOnePlusOne.name())? < *minimum
            {
                return Ok(Vec::new());
            }
            Zone::Graveyard
        }
        Operation::SacrificeSource | Operation::SacrificeSourceByCurrentController
        | Operation::SacrificeSourceForLandSearch { .. }
                    | Operation::SacrificeSourceForTokens { .. } => Zone::Graveyard,
        Operation::Exile { .. } | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. } => Zone::Exile,
        Operation::ReanimateAttacking | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource => Zone::Battlefield,
        Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::MoveToOwnerLibrary { .. } => Zone::Library,
        Operation::MoveSourceToOwnerZone { destination, .. } => *destination,
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    let controller = (destination == Zone::Battlefield).then_some(entry.object.controller);
    let subject = if matches!(
        operation,
        Operation::ReanimateSourceTapped
            | Operation::ReanimateSourceUntapped
            | Operation::ReanimateSourceWithCounter { .. }
            | Operation::UnearthSource
            | Operation::CumulativeUpkeepLife { .. }
            | Operation::CumulativeUpkeepAddMana { .. }
            | Operation::CumulativeUpkeepUnits { .. }
            | Operation::CumulativeUpkeepObjects { .. }
            | Operation::SacrificeSource
            | Operation::SacrificeSourceByCurrentController
            | Operation::SacrificeSourceUnlessCastWith { .. }
            | Operation::SacrificeSourceUnlessEscaped
            | Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
            | Operation::SacrificeSourceForLandSearch { .. }
            | Operation::SacrificeSourceForTokens { .. }
            | Operation::ReturnSourceToHand
            | Operation::MoveSourceToOwnerZone { .. }
    ) {
        entry
            .object
            .source
            .ok_or_else(|| invalid_state("self zone move lost its announced source"))?
    } else {
        object_operand(target)?
    };
    let proposal = ZoneProposal::for_object(state, subject, destination, controller)
        .map_err(|error| effect_error(entry, error))?;
    if matches!(
        operation,
        Operation::ReanimateAttacking | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource
    ) && (proposal.origin != Zone::Graveyard || proposal.owner != entry.object.controller)
    {
        return Err(invalid_state(
            "reanimation lost its original own graveyard binding",
        ));
    }
    Ok(vec![proposal])
}

fn ordinary_zone_options(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> Result<events::ZoneOptions, Error> {
    let entry_counters = match operation {
        Operation::ReturnDelayedLinkedCohort { arrival } => {
            use crate::game::artifacts::instruction::LinkedBlinkArrival;
            let settings: &[(Option<CardType>, CounterKind)] = match arrival {
                LinkedBlinkArrival::None | LinkedBlinkArrival::Haste => &[],
                LinkedBlinkArrival::PlusOneCounter => &[(None, CounterKind::PlusOnePlusOne)],
                LinkedBlinkArrival::CreatureCounter => &[(Some(CardType::Creature), CounterKind::PlusOnePlusOne)],
                LinkedBlinkArrival::CreatureAndPlaneswalkerCounters => &[
                    (Some(CardType::Creature), CounterKind::PlusOnePlusOne),
                    (Some(CardType::Planeswalker), CounterKind::Loyalty),
                ],
            };
            proposals.iter().flat_map(|proposal| settings.iter().map(|&(ty, kind)|
                events::ConditionalEntryCounter {
                    object: proposal.object, kind, count:1, required_type:ty, required_subtype:None,
                }
            )).collect()
        }
        Operation::ReanimateWithSubtypeEntryCounter { subtype, count } => proposals.iter().map(|proposal|
            events::ConditionalEntryCounter {
                object: proposal.object, kind: CounterKind::PlusOnePlusOne,
                count: *count, required_type: Some(CardType::Creature), required_subtype: Some(subtype.clone()),
            }).collect(),
        Operation::ReturnControlledDeathWithFlyingCounter => proposals.iter().map(|proposal|
            events::ConditionalEntryCounter {
                object: proposal.object,
                kind: CounterKind::Keyword(super::artifacts::instruction::CounterKeyword::Flying),
                count: 1,
                required_type: None, required_subtype: None,
            }).collect(),
        Operation::Reanimate {
            target,
            entry_counter: Some(counter),
        } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Err(invalid_state(
                    "conditional entry counter lacks its authorized permanent",
                ));
            };
            vec![events::ConditionalEntryCounter {
                object: *object,
                kind: counter.kind,
                count: counter.count,
                required_type: Some(counter.required_type), required_subtype: None,
            }]
        }
        Operation::ReanimateWithFollowup { .. }
        | Operation::ReanimateControllerGraveyardTop { .. } => {
            reanimation::entry_counters(operation, proposals)
        }
        Operation::ReanimateTargets {
            entry_counter: Some(counter),
            ..
        } => proposals
            .iter()
            .map(|proposal| events::ConditionalEntryCounter {
                object: proposal.object,
                kind: counter.kind,
                count: counter.count,
                required_type: Some(counter.required_type), required_subtype: None,
            })
            .collect(),
        Operation::DeathReturnWithCounter { entry_counter } => {
            let required_type = entry
                .object
                .source
                .and_then(|source| events::departure(state, source))
                .and_then(|receipt| catalog.card(&receipt.before.definition))
                .and_then(|def| def.card_types.first().copied())
                .unwrap_or(CardType::Creature);
            proposals
                .iter()
                .map(|proposal| events::ConditionalEntryCounter {
                    object: proposal.object,
                    kind: *entry_counter,
                    count: 1,
                    required_type: Some(required_type), required_subtype: None,
                })
                .collect()
        }
        _ => Vec::new(),
    };
    let enters_tapped = match operation {
        Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner =>
            proposals.iter().map(|proposal| proposal.object).collect(),
        Operation::ReanimateAttacking => {
            let [proposal] = proposals else { return Err(invalid_state("Missing reanimation proposal")); };
            choose_option::chosen_attack(state, catalog, entry, proposal.object)?;
            vec![proposal.object]
        }
        Operation::ReanimateSourceTapped | Operation::ReanimateSourceWithCounter { tapped: true, .. } =>
            entry.object.source.into_iter().collect(),
        Operation::ReanimateContextCardLki { tapped: true, .. }
        | Operation::ReanimateTargets { tapped: true, .. }
        | Operation::ReanimateWithFollowup { tapped: true, .. }
        | Operation::ReanimateControllerGraveyardTop { tapped: true, .. }
        | Operation::ReturnLinkedExiled { tapped: true, .. } => {
            proposals.iter().map(|proposal| proposal.object).collect()
        }
        Operation::MovePublicZoneSet { selection }
        | Operation::MovePublicZoneSetWithFollowup { selection, .. } => {
            zone_results::public_moves_enters_tapped(selection, proposals)
        }
        _ => Vec::new(),
    };
    let enters_transformed = match operation {
        Operation::ReanimateContextCardLki { transformed_entry: true, .. } => proposals.iter().map(|proposal| proposal.object).collect(),
        Operation::ReturnLinkedExiled { transformed: true, .. }
        | Operation::ReanimateAttachmentDeparture { transformed: true, .. } => proposals
            .iter()
            .filter(|proposal| proposal.destination == Zone::Battlefield)
            .map(|proposal| proposal.object)
            .collect(),
        _ => Vec::new(),
    };
    let library_positions = match operation {
        Operation::MoveSpellOrPermanent { destination } => proposals.iter().filter_map(|proposal| {
            destination.zone_and_position().1.map(|position| events::LibraryPlacement {
                object: proposal.object, position,
            })
        }).collect(),
        Operation::MoveToOwnerLibrary { position, .. }
        | Operation::PutGraveyardTargetsInLibrary {
            position,
            scope: crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer,
        } => proposals
            .iter()
            .map(|proposal| events::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
        }
        | Operation::MoveEnchantedCreature {
            destination: Zone::Library,
            position: Some(position),
        }
        | Operation::MoveEventCardToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
            ..
        } => proposals
            .iter()
            .map(|proposal| events::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        _ => Vec::new(),
    };
    Ok(events::ZoneOptions {
        attacking_hand_entry: None,
        enchantment_return: if matches!(operation, Operation::ReanimateContextCardLki { return_as_enchantment: true, .. }) && !proposals.is_empty() {
            Some(entry.trigger_occurrence.ok_or_else(|| invalid_state("enchantment return lost its death"))?.cause)
        } else {
            None
        },
        counterless_stun_return: if matches!(operation, Operation::ReturnCounterlessDeathTapped) {
            Some(entry.trigger_occurrence.ok_or_else(|| invalid_state("stun return lost its event"))?.cause)
        } else {
            None
        },
        distinct_land_entry: None,
        throne_entry: None,
        declared_back_land: None,
        reanimated_form: match (operation, proposals) {
            (Operation::ReanimateWithForm { form, .. }
                | Operation::ReanimateObservedDeathWithForm { form }, [proposal]) => Some((proposal.object, *form)),
            _ => None,
        },
        fixed_entry_counter: match operation {
            Operation::ReanimateContextCardLki { entry_counter: Some(counter), .. } => {
                let [proposal] = proposals else {
                    return Err(invalid_state("death return entry counter needs its exact graveyard proposal"));
                };
                Some((proposal.object, super::artifacts::instruction::LinkedEntryCounter {
                    kind: counter.kind,
                    count: counter.count,
                }))
            }
            Operation::ReanimateOwnCreatureWithRider {
                rider: crate::game::artifacts::instruction::ReanimateCreatureRider::ChosenCreatureTypeFinality,
            } => {
                let [proposal] = proposals else {
                    return Err(invalid_state("chosen-type finality requires its exact graveyard proposal"));
                };
                Some((proposal.object, crate::game::artifacts::instruction::LinkedEntryCounter {
                    kind: CounterKind::Finality, count: 1,
                }))
            }
            Operation::ReanimateSourceWithCounter { counter, .. } => {
                let [proposal] = proposals else { return Err(invalid_state(
                    "fixed self-return counter requires its exact graveyard proposal"
                )); };
                Some((proposal.object, *counter))
            }
            _ => None,
        },
        entry_counters,
        library_positions,
        cause: if matches!(operation, Operation::SacrificeOtherBattlefieldCreatures
            | Operation::ReturnGraveyardCreaturesExceptSacrificed)
        {
            Some(linked_exile::cohorts::cast_entry_exchange_cause(entry)?)
        } else if matches!(operation, Operation::ExileOwnGraveyardPermanentForPlay) {
            Some(events::own_graveyard_play_declaration(state, entry)?)
        } else if matches!(operation, Operation::ReturnLinkedWithSubtypeDraw { .. }) && entry.is_copy {
            entry.public_announcement
        } else if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        enters_tapped,
        enters_transformed,
        milled: false,
    })
}

fn start_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = movement_proposals(state, catalog, entry, operation, target)?;
    if proposals.is_empty() {
        if matches!(operation, Operation::PutGraveyardTargetsInLibrary {
            scope: crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
        }) && let Some(player) = put_graveyard_targets_in_library::valid_announced_player(state, catalog, entry)?
        {
            events::shuffle_library_for_effect(state, player, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        if let Some(source) = entry.object.source {
            let lifetime = match operation {
                Operation::ReturnLinkedExiled { lifetime, .. } => Some(*lifetime),
                Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
                | Operation::ReturnDelayedLinkedCohort { .. }
                | Operation::ReturnLinkedWithFirstStrike
                | Operation::ReturnLinkedWithSubtypeDraw { .. } => {
                    Some(crate::game::state::ExileLinkLifetime::LinkedSourceEffect)
                }
                _ => None,
            };
            if let Some(lifetime) = lifetime {
                state.drain_exile_links_for_source(source, lifetime);
            }
        }
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let options = ordinary_zone_options(state, catalog, entry, operation, &proposals)?;
    if death_returns::needs_aura_entry(state, catalog, operation, &proposals)
        && let Some(progress) = death_returns::start_aura_entry(state, catalog, entry, &proposals)?
    {
        return Ok(progress);
    }
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_zone_change(state, catalog, entry, Some(path), progress)
}

fn finish_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    finish_zone_change_with_attachment(state, catalog, entry, path, progress, None)
}

fn finish_zone_change_with_attachment(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
    attachment: Option<death_returns::AuraAttachment<'_>>,
) -> Result<EffectProgress, Error> {
    match progress {
        ZoneProgress::Complete(mut draft) => {
            let mut expected_reanimation = None;
            if let Some(path) = path {
                let current = if !entry.reflexive_body.is_empty() {
                    reflexive_operation_at(entry,path)?
                } else {
                    path::operation_at(catalog,entry,path)?
                };
                if reanimation::is_followup_return(current) {
                    expected_reanimation = Some(reanimation::expected_arrival(
                        state, catalog, entry, current,
                    )?);
                }
                if let Operation::ReturnGraveyardAuraAttached { minimum_mana_value } = current {
                    return graveyard_aura::commit(state, catalog, entry, *minimum_mana_value, draft);
                }
                if matches!(current, Operation::SacrificeAllBattlefieldCreatures
                    | Operation::SacrificeOtherBattlefieldCreatures
                    | Operation::ApplyDelayedReferredObject {
                        action: crate::game::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
                    }) || (delayed_schedule::is_reanimation_departure(catalog, entry)
                        && matches!(current, Operation::ApplyDelayedReferredObject {
                            action: crate::game::artifacts::instruction::DelayedFixedObjectAction::Sacrifice,
                        }))
                {
                    draft = draft.as_effect_sacrifice().map_err(|error| effect_error(entry, error))?;
                }
                if matches!(current, Operation::SacrificeSource | Operation::SacrificeSourceByCurrentController
                    | Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
                    | Operation::SacrificeSourceUnlessEscaped
                    | Operation::SacrificeSourceForLandSearch { .. }
                    | Operation::SacrificeSourceForTokens { .. } | Operation::CumulativeUpkeepLife { .. } | Operation::CumulativeUpkeepAddMana { .. }
                    | Operation::CumulativeUpkeepObjects { .. } | Operation::CumulativeUpkeepUnits { .. }) {
                    let source = entry.object.source.ok_or_else(|| invalid_state("missing sacrifice source"))?;
                    let controller = if matches!(current, Operation::SacrificeSourceByCurrentController) {
                        state.object(source).map_err(|error| effect_error(entry, error))?.controller
                    } else {
                        entry.object.controller
                    };
                    draft.mark_source_sacrifice(source, controller)
                        .map_err(|error| effect_error(entry,error))?;
                }
            }
            let mut demands = if !entry.reflexive_body.is_empty()
                && matches!(entry.reflexive_body.as_slice(), [Operation::ReflexiveTrigger { body, .. }]
                    if matches!(body.as_slice(), [Operation::ExileDistinctControllerTargets]
                        | [Operation::ReturnToHand { target: 0 }]))
            {
                Default::default()
            } else {
                zone_results::departure_demands(catalog, entry, path)?
            };
            let mut draft = draft;
            if let Some(path) = path {
                let authored = if entry.reflexive_body.is_empty() {
                    path::operation_at(catalog, entry, path)?
                } else {
                    reflexive_operation_at(entry, path)?
                };
                if matches!(authored, Operation::ExileOwnGraveyardPermanentForPlay) {
                    let [Target::Object { object }] = entry.object.targets.as_slice() else {
                        return Err(invalid_state("graveyard play exile lost its declared permanent"));
                    };
                    demands.entry(*object).or_default();
                }
                if matches!(authored, Operation::AirbendTargets { .. }) {
                    for object in draft.physical_battlefield_exile_departures() {
                        demands.entry(object).or_default();
                    }
                }
                if matches!(authored, Operation::SacrificeSourceUnlessCastWith { .. }) {
                    let source = entry.object.source.ok_or_else(|| invalid_state("missing sacrificed source"))?;
                    draft.mark_source_sacrifice(source, entry.object.controller)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            let arrivals = if let Some((enchant, prepared)) = attachment
                && draft.enters_battlefield(prepared.source)
            {
                vec![events::commit_zone_change_attached(state, catalog, draft, enchant, prepared)
                    .map_err(|error| effect_error(entry, error))?]
            } else {
                events::commit_zone_change_with_demands(state, catalog, draft, demands)
                    .map_err(|error| effect_error(entry, error))?
            };
            if let Some(path) = path {
                let resolved_operation = if !entry.reflexive_body.is_empty() {
                    reflexive_operation_at(entry, path)?
                } else {
                    path::operation_at(catalog, entry, path)?
                };
                if let Some(reflexive) = resolved_operation.source_sacrifice_search() {
                    let [arrival] = arrivals.as_slice() else {
                        return Err(invalid_state("land-search reflexive trigger lost its single sacrifice"));
                    };
                    if Some(arrival.previous) != entry.object.source
                        || !events::occurrences::is_source_sacrifice_event(
                            state, arrival.event, arrival.previous, entry.object.controller,
                        )
                    {
                        return Err(invalid_state("land-search reflexive trigger changed its sacrifice receipt"));
                    }
                    return Ok(completed(enqueue_reflexive_after(
                        state, catalog, entry, &reflexive, Some(arrival.event),
                    )?));
                }
                match resolved_operation {
                    Operation::ReanimateOwnCreatureWithRider {
                        rider: crate::game::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
                    } => {
                        return reanimation_riders::choose_returned_creature_counter(state, entry, &arrivals);
                    }
                    Operation::ReanimateOwnCreatureWithRider { rider } => {
                        reanimation_riders::finish(state, catalog, entry, *rider, &arrivals)?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::AirbendTargets { .. } => {
                        airbend::publish_permissions(state, entry, &arrivals)?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::SacrificeSourceForTokens { token, count } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("token result lost its single source sacrifice"));
                        };
                        if Some(arrival.previous) != entry.object.source
                            || !events::occurrences::is_source_sacrifice_event(
                                state, arrival.event, arrival.previous, entry.object.controller,
                            )
                        {
                            return Err(invalid_state("token result changed its source sacrifice receipt"));
                        }
                        return create_token_for(
                            state, catalog, entry, token, *count, None, false, false, None,
                        );
                    }
                    Operation::Haunt { target } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("haunt lost its exact movement"));
                        };
                        let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
                            return Err(invalid_state("haunt lost its original creature target"));
                        };
                        let events::TriggerContext::SubscribedZone { event, .. } = entry.trigger_context else {
                            return Err(invalid_state("haunt lost its original death receipt"));
                        };
                        return Ok(completed(events::haunt::record_link(state, event, arrival, *object)
                            .map_err(|error| effect_error(entry, error))?));
                    }
                    Operation::ExileDeathForReflexive { result } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("self-death exile lost its exact movement"));
                        };
                        if arrival.destination != Zone::Exile {
                            return Ok(completed(false));
                        }
                        let trigger = result.trigger();
                        return Ok(completed(enqueue_reflexive_after(
                            state, catalog, entry, &trigger, Some(arrival.event),
                        )?));
                    }
                    Operation::ReturnElfCardAndGainPowerLife { .. }
                    | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. } => {
                        return Ok(completed(zone_results::apply_movement_life_result(
                            state, catalog, entry, resolved_operation, &arrivals,
                        )?));
                    }
                    Operation::ReanimateSmallGraveyardCreaturesThenCounter => {
                        let legs: Vec<_> = arrivals.iter()
                            .filter(|arrival| arrival.destination == Zone::Battlefield)
                            .map(|arrival| events::ResolvedCounterLeg {
                                object: arrival.object, counter: CounterKind::PlusOnePlusOne,
                                direction: events::CounterDirection::Place, amount: 1,
                                cause: Some(arrival.event),
                            }).collect();
                        if !legs.is_empty() {
                            commit_counter_legs(state, catalog, entry, legs)?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReanimateDeathArrivalAndAttachEquipment => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("death equipment return lost its exact movement"));
                        };
                        if arrival.destination == Zone::Battlefield
                            && let Some(equipment) = bindings::live_battlefield_source(state, entry)
                        {
                            modifiers::attach_equipment(
                                state, catalog, entry, equipment, arrival.object,
                                super::attachments::AttachmentPurpose::Effect,
                            )?;
                        }
                        return Ok(completed(true));
                    }
                    Operation::BounceForPowerCounters => {
                        let (object, power) = choose_option::chosen_creature(state, entry)?;
                        if let [arrival] = arrivals.as_slice()
                            && arrival.previous == object
                            && let Some(source) = bindings::live_battlefield_source(state, entry)
                            && let Some(amount) = power.filter(|value| *value > 0)
                        {
                            place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, amount as u32)?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReanimateAttacking => {
                        let [arrival] = arrivals.as_slice()
                            else { return Err(invalid_state("Expected one attacking entry")); };
                        if arrival.destination == Zone::Battlefield {
                            let (combat, aim) = choose_option::chosen_attack(state, catalog, entry, arrival.previous)?;
                            super::combat::commit_attacking_entry(state, catalog, super::combat::EnteringAttack {
                                controller: entry.object.controller,
                                arrival: arrival.object, arrival_event: arrival.event,
                                combat, aim: super::combat::EntryAim::Chosen(aim),
                            }).map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(true));
                    }
                    Operation::ExileGraveyardGroupForCopies { copies } => {
                        return tokens::copy_committed_graveyard_exiles(state, catalog, entry, &arrivals, *copies);
                    }
                    Operation::ExileGraveyardGroupForClue { token } => {
                        return zone_results::clue_after_graveyard_exile(state, catalog, entry, &arrivals, token);
                    }
                    Operation::ExileGraveyardGroupWithLife { outcome } => {
                        return zone_results::life_after_graveyard_exile(state, catalog, entry, &arrivals, *outcome);
                    }
                    Operation::ExileSameGraveyardThenDrain => {
                        return zone_results::drain_after_creature_exile(state, catalog, entry, &arrivals);
                    }
                    Operation::PutGraveyardTargetsInLibrary {
                        scope: crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer, ..
                    } => {
                        let player = put_graveyard_targets_in_library::announced_player(entry)?;
                        let event = arrivals.first().map(|arrival| arrival.event).or_else(|| cause(entry));
                        events::shuffle_library_for_effect(state, player, event)
                            .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::ShuffleTargetIntoOwnerLibrary { target } => {
                        let has_reveal_followup = path.children().is_empty()
                            && current_instruction(catalog, entry)?.is_some_and(|current| {
                                path.root()
                                    .checked_add(1)
                                    .and_then(|next| current.body.get(next))
                                    .is_some_and(|op| {
                                        matches!(
                                            op,
                                            Operation::RevealLibraryTopFor {
                                                recipient: RecipientRef::TargetOwner { slot },
                                            } if slot == target
                                        )
                                    })
                            });
                        if has_reveal_followup {
                            return Ok(EffectProgress::CompleteWithReceipt {
                                outcome: InstructionOutcome::Applied,
                                receipt: target_reveal::commit_target_shuffle(
                                    state, catalog, entry, path, &arrivals,
                                )?,
                            });
                        }
                        let Some(Target::Object { object }) =
                            entry.object.targets.get(usize::from(*target))
                        else {
                            return Err(invalid_state(
                                "library shuffle has no exact announced target",
                            ));
                        };
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state(
                                "library shuffle expects one committed departure",
                            ));
                        };
                        if arrival.previous != *object || arrival.departure.object != *object {
                            return Err(invalid_state(
                                "library shuffle names a different committed departure",
                            ));
                        }
                        events::shuffle_library_for_effect(
                            state,
                            arrival.departure.owner,
                            Some(arrival.event),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(crate::game::state::LibraryPosition::Shuffle),
                    } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("resumed source shuffle lost its single movement"));
                        };
                        if Some(arrival.previous) != entry.object.source {
                            return Err(invalid_state("resumed shuffle lost its source"));
                        }
                        events::shuffle_library_for_effect(state, arrival.departure.owner, Some(arrival.event))
                            .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveEnchantedCreature {
                        destination: Zone::Library,
                        position: Some(crate::game::state::LibraryPosition::Shuffle),
                    } => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("enchanted shuffle lost its single movement"));
                        };
                        events::shuffle_library_for_effect(
                            state, arrival.departure.owner, Some(arrival.event),
                        ).map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::MoveEventCardToOwnerZone {
                        destination: Zone::Library,
                        position: Some(crate::game::state::LibraryPosition::Shuffle),
                        ..
                    } => {
                        if let [arrival] = arrivals.as_slice()
                            && arrival.destination == Zone::Library
                        {
                            events::shuffle_library_for_effect(
                                state,
                                arrival.departure.owner,
                                Some(arrival.event),
                            )
                            .map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedWithSubtypeDraw { subtypes } => {
                        let source = entry.object.source.ok_or_else(|| invalid_state("subtype return lost its source"))?;
                        state.drain_exile_links_for_source(source, crate::game::state::ExileLinkLifetime::LinkedSourceEffect);
                        if linked_exile::committed_subtype_draw(state, entry, subtypes)? {
                            return draws::start(state, catalog, entry, entry.object.controller, 1);
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedWithFirstStrike => {
                        linked_exile::grant_arrival_keyword(state, catalog, entry, &arrivals, Keyword::FirstStrike)?;
                        let source = entry.object.source
                            .ok_or_else(|| invalid_state("first-strike return lost its source"))?;
                        state.drain_exile_links_for_source(source, crate::game::state::ExileLinkLifetime::LinkedSourceEffect);
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnDelayedLinkedCohort { arrival } => {
                        if *arrival == crate::game::artifacts::instruction::LinkedBlinkArrival::Haste {
                            linked_exile::grant_arrival_keyword(state, catalog, entry, &arrivals, Keyword::Haste)?;
                        }
                        let source = entry.object.source
                            .ok_or_else(|| invalid_state("linked cohort return lost its source"))?;
                        state.drain_exile_links_for_source(source, crate::game::state::ExileLinkLifetime::LinkedSourceEffect);
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedExiledWithSubtypeCounter { subtype, counter } => {
                        linked_exile::finish_subtype_counter_return(
                            state, catalog, entry, &arrivals, subtype, counter,
                        )?;
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ReturnLinkedExiled {
                        lifetime,
                        entry_counters,
                        ..
                    } => {
                        if !entry_counters.is_empty() {
                            linked_exile::place_return_entry_counters(
                                state, catalog,
                                &arrivals,
                                entry_counters,
                                cause(entry),
                            )?;
                        }
                        if let Some(source) = entry.object.source {
                            let _ = state.drain_exile_links_for_source(source, *lifetime);
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::GrantCastPermission {
                        grant: crate::game::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                            phase: crate::game::artifacts::instruction::LinkedDeathCastPhase::Exile,
                            ..
                        },
                    } => {
                        if let Some(source) = entry.object.source
                            && !arrivals.is_empty()
                        {
                            state
                                .bind_card_exile_links(
                                    source,
                                    crate::game::state::ExileLinkLifetime::LinkedSourceEffect,
                                    &arrivals,
                                )
                                .map_err(|error| effect_error(entry, error))?;
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::ExileOwnGraveyardPermanentForPlay => {
                        let [arrival] = arrivals.as_slice() else { return Ok(completed(false)); };
                        if arrival.destination != Zone::Exile {
                            return Ok(completed(false));
                        }
                        let proof = events::publish_own_graveyard_permanent_play(
                            state, entry.object.controller, arrival,
                        ).map_err(|error| effect_error(entry, error))?;
                        state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::LinkedExileSetup { lifetime, .. } => {
                        let applied = linked_exile::commit_linked_exile_setup(
                            state, entry, *lifetime, &arrivals,
                        )?;
                        return Ok(completed(applied));
                    }
                    Operation::UnearthSource => {
                        let [arrival] = arrivals.as_slice() else {
                            return Ok(completed(false));
                        };
                        if arrival.destination == Zone::Battlefield {
                            state
                                .commit_permanent_status_change(
                                    arrival.object,
                                    crate::game::layers::PermanentStatusChange::Unearth,
                                )
                                .map_err(|error| effect_error(entry, error))?;
                            let due_turn = copy_transform::token_cleanup_due_turn(
                                state,
                                crate::game::artifacts::instruction::TokenCleanup::ExileAtEndStep,
                            );
                            let live: Vec<SeatId> = state
                                .players()
                                .iter()
                                .filter(|player| player.in_game)
                                .map(|player| player.id)
                                .collect();
                            state
                                .scheduler
                                .end_cleanups
                                .schedule(
                                    arrival.object,
                                    entry.object.controller,
                                    due_turn,
                                    crate::game::scheduler::DelayedCleanupKind::TokenExileAtEndStep,
                                    None,
                                    |seat| live.contains(&seat),
                                )
                                .map_err(|error| effect_error(entry, error))?;
                            return Ok(completed(true));
                        }
                        return Ok(completed(false));
                    }
                    Operation::ReanimateWithFollowup { .. }
                    | Operation::ReanimateControllerGraveyardTop { .. } => {
                        let expected = expected_reanimation.ok_or_else(|| invalid_state(
                            "reanimation lost its original graveyard proposal",
                        ))?;
                        return reanimation::finish(
                            state, catalog, entry, path, resolved_operation, expected, &arrivals,
                        );
                    }
                    Operation::ReanimateThenGainToughness => {
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state("reanimation requires one exact disposition"));
                        };
                        zone_results::gain_returned_toughness(
                            state, catalog, entry.object.controller, arrival,
                        ).map_err(|error| effect_error(entry, error))?;
                    }
                    Operation::MovePublicZoneSetWithFollowup {
                        selection,
                        followup,
                    } => {
                        return apply_public_zone_followup(
                            state, catalog, entry, selection, followup, &arrivals,
                        );
                    }
                    _ => {}
                }
            }
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

fn adapt_hand_inspection_progress(
    state: &mut State,
    _catalog: &Catalog,
    entry: &StackEntry,
    progress: private_selection::hand_inspection::HandInspectionProgress,
) -> Result<EffectProgress, Error> {
    use private_selection::hand_inspection::{HandDisclosure, HandInspectionProgress};

    let apply_side_effects = |state: &mut State,
                              disclosure: Option<HandDisclosure>,
                              private_knowledge: Option<private_selection::hand_inspection::HandKnowledgeEntry>,
                              exile_grant: Option<private_selection::hand_inspection::PendingExilePlayGrant>|
     -> Result<(), Error> {
        if let Some(disc) = disclosure {
            let kind = match disc {
                HandDisclosure::HandRevealed { owner, contents } => {
                    events::EventKind::HandRevealed { owner, contents }
                }
                HandDisclosure::HandLooked {
                    viewer,
                    owner,
                    count,
                } => events::EventKind::HandLooked {
                    viewer,
                    owner,
                    count,
                },
            };
            events::publish_hand_disclosure(state, None, kind)
                .map_err(|error| effect_error(entry, error))?;
        }
        if let Some(knowledge) = private_knowledge {
            let refs = knowledge.object_refs();
            state
                .record_hand_knowledge(knowledge.viewer, knowledge.owner, &refs)
                .map_err(|error| effect_error(entry, error))?;
        }
        if let Some(grant) = exile_grant {
            let price = crate::game::state::PermittedPlayPrice::PrintedPlusGenericTax {
                generic: grant.additional_generic_tax,
            };
            events::publish_face_up_exile_with_duration(
                state,
                grant.grantee,
                std::slice::from_ref(&grant.arrival),
                grant.cause,
                price,
                crate::game::state::PlayPermissionDuration::WhileExiled,
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        Ok(())
    };

    match progress {
        HandInspectionProgress::Complete {
            applied,
            disclosure,
            private_knowledge,
            exile_grant,
        } => {
            apply_side_effects(state, disclosure, private_knowledge, exile_grant)?;
            Ok(completed(applied))
        }
        HandInspectionProgress::PendingRequest {
            request,
            disclosure,
            private_knowledge,
        } => {
            apply_side_effects(state, disclosure, private_knowledge, None)?;
            Ok(pending_effect(
                entry,
                PendingInstruction::HandInspection { request },
            ))
        }
        HandInspectionProgress::PendingMove {
            request,
            disclosure,
            private_knowledge,
        } => {
            apply_side_effects(state, disclosure, private_knowledge, None)?;
            Ok(pending_effect(
                entry,
                PendingInstruction::HandInspectionMove { request },
            ))
        }
    }
}

fn adapt_target_library_inspection_progress(
    entry: &StackEntry,
    progress: private_selection::target_library_inspection::TargetLibraryInspectionProgress,
) -> Result<EffectProgress, Error> {
    use private_selection::target_library_inspection::TargetLibraryInspectionProgress;
    match progress {
        TargetLibraryInspectionProgress::Complete { applied } => Ok(completed(applied)),
        TargetLibraryInspectionProgress::PendingRequest { request } => Ok(pending_effect(
            entry,
            PendingInstruction::TargetLibraryInspection { request },
        )),
        TargetLibraryInspectionProgress::PendingMove { request } => Ok(pending_effect(
            entry,
            PendingInstruction::TargetLibraryInspectionMove { request },
        )),
    }
}

fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub(super) fn match_context(entry: &StackEntry) -> layers::MatchContext {
    layers::MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

/// Resolve receivers, snapshot the model's Layer 1a copiable values via
/// `CopyValues::from_snapshot`, apply any CR 707.9 exception / nonlegendary
/// override, and validate the resulting patch before Layer 1a registration.
fn execute_copy_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: &TemporaryCopyScope,
    duration: layers::Duration,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "copy_until_end_of_turn requires artifact schema 6",
        ));
    }
    scope.validate()?;
    if duration != layers::Duration::UntilEndOfTurn {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            format!("copy_until_end_of_turn does not support duration {duration:?}"),
        ));
    }

    let (model_slot, require_graveyard_model, copy_exception, remove_legendary) = match scope {
        TemporaryCopyScope::SourceFromTarget {
            model,
            copy_exception,
        } => (*model, false, copy_exception.as_ref(), false),
        TemporaryCopyScope::SourceFromGraveyardTarget {
            model,
            copy_exception,
        } => (*model, true, copy_exception.as_ref(), false),
        TemporaryCopyScope::TargetFromTarget { model, .. } => (*model, false, None, false),
        TemporaryCopyScope::OtherControlledCreaturesNonlegendary { model } => {
            (*model, false, None, true)
        }
        TemporaryCopyScope::AllOtherCreatures { model } => (*model, false, None, false),
        TemporaryCopyScope::AllOtherCreaturesNonlegendary { model } => (*model, false, None, true),
        TemporaryCopyScope::OtherControlledArtifacts { model } => (*model, false, None, false),
    };

    let Some(bound_model) =
        bindings::current_bound_target(state, entry, usize::from(model_slot))?
    else {
        return Ok(completed(false));
    };
    let model_obj = object_operand(Some(bound_model))?;
    let (model_def_id, model_face_down, model_zone, model_phased_out) = match state.object(model_obj)
    {
        Ok(card) => (
            card.definition.clone(),
            card.face_down,
            card.zone,
            card.phased_out,
        ),
        Err(_) => return Ok(completed(false)),
    };
    let model_legal = if require_graveyard_model {
        model_zone == Zone::Graveyard
    } else {
        model_zone == Zone::Battlefield && !model_phased_out
    };
    if !model_legal {
        return Ok(completed(false));
    }
    if model_face_down {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy_until_end_of_turn does not support copying face-down objects",
        ));
    }

    let receivers: Vec<ObjectRef> = match scope {
        TemporaryCopyScope::SourceFromTarget { .. }
        | TemporaryCopyScope::SourceFromGraveyardTarget { .. } => {
            bindings::live_battlefield_source(state, entry)
                .into_iter()
                .collect()
        }
        TemporaryCopyScope::TargetFromTarget { receiver, .. } => {
            let Some(bound_receiver) =
                bindings::current_bound_target(state, entry, usize::from(*receiver))?
            else {
                return Ok(completed(false));
            };
            let receiver_obj = object_operand(Some(bound_receiver))?;
            if state
                .object(receiver_obj)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                vec![receiver_obj]
            } else {
                Vec::new()
            }
        }
        TemporaryCopyScope::OtherControlledCreaturesNonlegendary { .. }
        | TemporaryCopyScope::AllOtherCreatures { .. }
        | TemporaryCopyScope::AllOtherCreaturesNonlegendary { .. }
        | TemporaryCopyScope::OtherControlledArtifacts { .. } => {
            let candidates: Vec<ObjectRef> = state
                .battlefield()
                .filter(|card| !card.phased_out)
                .map(|card| card.reference())
                .collect();
            let mut matched = Vec::new();
            for obj in candidates {
                if obj == model_obj {
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, obj)? else {
                    continue;
                };
                let matches_scope = match scope {
                    TemporaryCopyScope::OtherControlledCreaturesNonlegendary { .. } => {
                        facts.controller == entry.object.controller
                            && facts.has_type(CardType::Creature)
                    }
                    TemporaryCopyScope::AllOtherCreatures { .. }
                    | TemporaryCopyScope::AllOtherCreaturesNonlegendary { .. } => {
                        facts.has_type(CardType::Creature)
                    }
                    TemporaryCopyScope::OtherControlledArtifacts { .. } => {
                        facts.controller == entry.object.controller
                            && facts.has_type(CardType::Artifact)
                    }
                    _ => false,
                };
                if matches_scope {
                    matched.push(obj);
                }
            }
            matched
        }
    };
    if receivers.is_empty() {
        return Ok(completed(false));
    }

    let Some(model_def) = catalog.card(&model_def_id) else {
        return Err(invalid_state(
            "copy_until_end_of_turn model definition is missing",
        ));
    };
    let Some(model_facts) = layers::current_characteristics(state, catalog, model_obj)? else {
        return Ok(completed(false));
    };
    let mut supertypes = Vec::new();
    if model_facts.legendary {
        supertypes.push("Legendary".to_owned());
    }
    if model_facts.basic {
        supertypes.push("Basic".to_owned());
    }
    if model_facts.snow {
        supertypes.push("Snow".to_owned());
    }
    if model_facts.world {
        supertypes.push("World".to_owned());
    }
    let snapshot = layers::TextBoxSnapshot {
        name: model_facts.name,
        additional_rules_names: Vec::new(),
        text: String::new(),
        executable_text: String::new(),
        display_only: false,
        abilities: model_def.abilities.iter().map(|ab| ab.id.clone()).collect(),
        mana_value: model_facts.mana_value.map(i64::from),
        colors: model_facts.colors,
        supertypes,
        card_types: model_facts.types,
        subtypes: model_facts.subtypes,
        power: model_facts.power,
        toughness: model_facts.toughness,
    };
    let mut copy_values = layers::CopyValues::from_snapshot(&snapshot);
    if let Some(exception) = copy_exception {
        copy_values.apply_token_copy_exception(exception)?;
    }
    if remove_legendary {
        if let Some(supertypes) = &mut copy_values.supertypes {
            supertypes.retain(|supertype| !supertype.eq_ignore_ascii_case("legendary"));
        }
    }
    copy_values.validate()?;

    Ok(completed(layers::add_copy_values_for_duration(
        state,
        catalog,
        &receivers,
        copy_values,
        duration,
    )?))
}

fn commit_counter_legs(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    legs: Vec<events::ResolvedCounterLeg>,
) -> Result<bool, Error> {
    if legs.is_empty() {
        return Ok(false);
    }
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!receipts.is_empty())
}

fn place_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
    kind: CounterKind,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    commit_counter_legs(
        state,
        catalog,
        entry,
        vec![events::ResolvedCounterLeg {
            object: subject,
            counter: kind,
            direction: events::CounterDirection::Place,
            amount: count,
            cause: None,
        }],
    )?;
    Ok(())
}

/// Read the exact entrant or source, preserving signed power for comparisons.
/// A later incarnation must never receive the counters or supply its new stats.
fn entry_stats(
    state: &State, catalog: &Catalog, object: ObjectRef,
) -> Result<(i32, i32), Error> {
    let live = layers::current_characteristics(state, catalog, object)?;
    let facts = live.as_ref().filter(|facts| facts.zone == Zone::Battlefield)
        .or_else(|| events::departure(state, object).and_then(|receipt| receipt.effective()))
        .ok_or_else(|| invalid_state("entry statistic lacks a live object or its sealed departure"))?;
    Ok((facts.power.unwrap_or(0), facts.toughness.unwrap_or(0)))
}

fn entrant_power_subject(state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
    let occurrence = entry.trigger_occurrence.ok_or_else(|| invalid_state("entry lacks a receipt"))?;
    let entrant = match entry.trigger_context {
        events::TriggerContext::Entry { permanent } => permanent,
        events::TriggerContext::SubscribedZone { subject, event } if event == occurrence.cause => subject,
        _ => return Err(invalid_state("entry power needs a single entry occurrence")),
    };
    if !matches!(events::event_at(state, occurrence.cause).map(|row| &row.kind),
        Some(events::EventKind::ZoneChanged {
            to: Some(object), destination: Zone::Battlefield, ..
        }) if *object == entrant)
    {
        return Err(invalid_state("entry power receipt names another permanent"));
    }
    Ok(entrant)
}

fn resolve_entrant_power(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    effect: crate::game::artifacts::instruction::EntrantPowerEffect, target: Option<Target>,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::instruction::EntrantPowerEffect;
    let entrant = entrant_power_subject(state, entry)?;
    let live = |object| state.object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
    if effect == EntrantPowerEffect::CountersEqualPower && !live(entrant) {
        return Ok(completed(false));
    }
    let (power, toughness) = entry_stats(state, catalog, entrant)?;
    let (object, amount) = match effect {
        EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters if power >= 3 => {
            return draws::start(state, catalog, entry, entry.object.controller, 1);
        }
        EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters => (entrant, 2),
        EntrantPowerEffect::OpponentLosesStatDifference => {
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("entrant stat difference lost its opponent"));
            };
            if seat == entry.object.controller {
                return Err(invalid_state("entrant stat difference cannot affect the controller"));
            }
            let amount = power.abs_diff(toughness);
            if amount == 0 { return Ok(completed(false)); }
            let source = bindings::source_facts(state, catalog, entry)?;
            let applied = events::lose_life(state, catalog, seat, amount, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?.is_some();
            return Ok(completed(applied));
        }
        EntrantPowerEffect::CountersEqualPower => (entrant, power.max(0) as u32),
        EntrantPowerEffect::CounterOnEntrantIfLessOtherwiseSource => {
            let source = entry.object.source.ok_or_else(|| invalid_state("power comparison lacks a source"))?;
            let (source_power, _) = entry_stats(state, catalog, source)?;
            (if power < source_power { entrant } else { source }, 1)
        }
    };
    if amount == 0 || !live(object) {
        return Ok(completed(false));
    }
    let prepared = events::prepare_resolved_counters_with_actor(
        state, vec![events::ResolvedCounterLeg {
            object, counter: CounterKind::PlusOnePlusOne, direction: events::CounterDirection::Place,
            amount, cause: cause(entry),
        }], Some(entry.object.controller),
    ).map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

fn live_graft_source_has_plus_one_counter(state: &State, source: ObjectRef) -> bool {
    state.object(source).is_ok_and(|card| {
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card
                .counters
                .get(CounterKind::PlusOnePlusOne.name())
                .copied()
                .unwrap_or(0)
                > 0
    })
}

fn is_live_battlefield_object(state: &State, object: ObjectRef) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
}

fn source_departure_counter_receipt<'a>(
    state: &'a State,
    entry: &StackEntry,
    death_only: bool,
) -> Result<&'a events::DepartureReceipt, Error> {
    let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state("death counters require the triggering zone change"));
    };
    events::departure(state, subject)
        .filter(|proof| entry.object.source == Some(subject)
            && proof.event == event
            && proof.before.object == subject
            && proof.before.origin == Zone::Battlefield
            && (!death_only || proof.destination == Zone::Graveyard))
        .ok_or_else(|| invalid_state("death counters lost the original battlefield departure"))
}

fn source_death_counter_amount(state: &State, entry: &StackEntry, counter: CounterKind) -> Result<u32, Error> {
    let receipt = source_departure_counter_receipt(state, entry, true)?;
    if !entry.trigger_occurrence.is_some_and(|trigger| trigger.cause == receipt.event)
        || receipt.before.controller != entry.object.controller
    {
        return Err(invalid_state("death counter draw lost its controller or committed death receipt"));
    }
    Ok(receipt.counters_before().and_then(|counters| counters.get(events::counter_name(counter)))
        .copied().unwrap_or(0))
}

fn place_source_death_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: ObjectRef,
    death_only: bool,
) -> Result<EffectProgress, Error> {
    let receipt = source_departure_counter_receipt(state, entry, death_only)?;
    if !is_live_battlefield_object(state, destination) {
        return Ok(completed(false));
    }
    // Empty counter maps are deliberately omitted by capture_batch.
    let Some(snapshot) = receipt.counters_before() else {
        return Ok(completed(false));
    };
    let mut legs = Vec::new();
    for (name, &amount) in snapshot {
        if amount == 0 {
            continue;
        }
        let counter = CounterKind::for_name(name)
            .ok_or_else(|| invalid_state("unsupported counter in death snapshot"))?;
        legs.push(events::ResolvedCounterLeg {
            object: destination,
            counter,
            direction: events::CounterDirection::Place,
            amount,
            cause: cause(entry),
        });
    }
    if legs.is_empty() {
        return Ok(completed(false));
    }
    let prepared = events::prepare_resolved_counters_with_actor(
        state, legs, Some(entry.object.controller),
    ).map_err(|error| effect_error(entry, error))?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!receipts.is_empty()))
}

fn modular_source_plus_one_counters(state: &State, source: ObjectRef) -> u32 {
    if let Some(counters_before) =
        events::departure(state, source).and_then(|receipt| receipt.counters_before())
    {
        return counters_before
            .get(CounterKind::PlusOnePlusOne.name())
            .copied()
            .unwrap_or(0);
    }
    state
        .object_lki(source)
        .ok()
        .and_then(|lki| lki.counters.get(CounterKind::PlusOnePlusOne.name()).copied())
        .unwrap_or(0)
}

fn is_live_battlefield_artifact_creature(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
) -> Result<bool, Error> {
    if !state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        return Ok(false);
    }
    Ok(layers::current_characteristics(state, catalog, object)
        .map_err(|error| effect_error(entry, error))?
        .is_some_and(|facts| {
            facts.has_type(CardType::Artifact) && facts.has_type(CardType::Creature)
        }))
}

fn committed_cast_has_all_colors(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    let events::TriggerContext::Cast { spell, caster } = entry.trigger_context else {
        return Err(invalid_state("all-colors token lacks a committed cast occurrence"));
    };
    let occurrence = entry.trigger_occurrence.ok_or_else(||
        invalid_state("all-colors token lacks a trigger receipt"))?;
    let Some(EventKind::SpellCast { seat, source, facts: Some(facts), .. }) =
        events::event_at(state, occurrence.cause).map(|event| &event.kind)
    else {
        return Err(invalid_state("all-colors token lacks its cast characteristics"));
    };
    if *seat != caster || caster != entry.object.controller || *source != spell
        || facts.reference != spell || facts.controller != caster
    {
        return Err(invalid_state("all-colors token changed its triggering spell or caster"));
    }
    Ok([ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green]
        .into_iter().all(|color| facts.colors.contains(&color)))
}

fn remove_all_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    counter: Option<CounterKind>,
) -> Result<bool, Error> {
    let targets = layers::select_battlefield(state, catalog, predicate, match_context(entry))?;
    remove_counters_from_objects(state, catalog, entry, targets, counter)
}

fn remove_counters_from_objects(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: impl IntoIterator<Item = ObjectRef>,
    counter: Option<CounterKind>,
) -> Result<bool, Error> {
    let mut legs = Vec::new();
    for obj in targets {
        let Ok(card) = state.object(obj) else {
            continue;
        };
        for (name, &count) in &card.counters {
            if count == 0 {
                continue;
            }
            if let Some(kind) = CounterKind::for_name(name)
                && counter.is_none_or(|only| only == kind)
            {
                legs.push(events::ResolvedCounterLeg {
                    object: obj,
                    counter: kind,
                    direction: events::CounterDirection::Remove,
                    amount: count,
                    cause: None,
                });
            }
        }
    }
    commit_counter_legs(state, catalog, entry, legs)
}

fn create_token_fight_opponents(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
) -> Result<EffectProgress, Error> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_any: vec![CardType::Creature],
        ..Default::default()
    };
    let opponents = layers::select_battlefield(state, catalog, &predicate, match_context(entry))?;
    if opponents.is_empty() {
        return Ok(completed(false));
    }
    let count = u32::try_from(opponents.len())
        .map_err(|_| invalid_state("too many opponent creatures for fight cohort"))?;
    let created = tokens::create(
        state,
        catalog,
        entry,
        token,
        entry.object.controller,
        count,
        false,
    )?;
    let pairs: Vec<(ObjectRef, ObjectRef)> =
        created.into_iter().zip(opponents).collect();
    let proposals =
        crate::game::combat::creature_damage::prepare_fight_cohort(state, catalog, &pairs)?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    finish_damage(state, catalog, entry, progress)
}

fn place_explore_counter(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: ObjectRef,
) -> Result<(), Error> {
    commit_counter_legs(
        state,
        catalog,
        entry,
        vec![events::ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: events::CounterDirection::Place,
            amount: 1,
            cause: cause(entry),
        }],
    )?;
    Ok(())
}

fn explore_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    let actor = state
        .object(source)
        .map_err(|error| effect_error(entry, error))?
        .controller;
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(false);
    }
    let top = state
        .scry_candidates(actor, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        // CR 701.44b: exploring with an empty library puts a +1/+1 counter on the creature.
        place_explore_counter(state, catalog, entry, source)?;
        return Ok(true);
    };
    events::publish_selected_library_reveal(state, actor, &top, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let is_land = {
        let card = state
            .object(top_card)
            .map_err(|error| effect_error(entry, error))?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
        definition.has_type(CardType::Land)
    };
    if is_land {
        // CR 701.44a: put the revealed land into hand as a zone move, not a draw.
        let proposal = ZoneProposal::for_object(state, top_card, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            events::ZoneOptions::default(),
        )
        .map_err(|error| effect_error(entry, error))?
        else {
            return Err(invalid_state(
                "library zone move encountered an unrepresented destination choice",
            ));
        };
        events::commit_zone_change_with_demands(
            state,
            catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .map_err(|error| effect_error(entry, error))?;
    } else {
        // Legacy Operation::Explore cannot suspend for the optional graveyard prompt;
        // use Operation::Library { instruction: LibraryInstruction::Explore { .. } }
        // for full CR 701.44a top-vs-graveyard selection.
        place_explore_counter(state, catalog, entry, source)?;
    }
    Ok(true)
}

fn verified_graveyard_exile_source(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    let source = entry.object.source?;
    let paid = entry.paid_cost.as_ref()?;
    if paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source
    {
        return None;
    }
    let payment = paid.departure_for_source()?;
    if payment.object != source {
        return None;
    }
    let receipt = events::paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        events::PaidDepartureKind::Exile,
    )
    .ok()?;
    let expected_arrival = source.incarnation.checked_add(1)?;
    (receipt.before.object == source
        && receipt.before.origin == Zone::Graveyard
        && receipt.destination == Zone::Exile
        && receipt.arrival.id == source.id
        && receipt.arrival.incarnation == expected_arrival)
        .then_some(source)
}

fn create_token_copy(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    amount: &AmountExpr,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<super::artifacts::instruction::TokenCleanup>,
    origin: CopySpecOrigin,
    copy_exception: Option<&super::artifacts::instruction::TokenCopyException>,
    temporary_keywords: &[Keyword],
    keyword_duration: Option<super::artifacts::instruction::TokenKeywordDuration>,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("token copy requires artifact schema 6"));
    }
    let source = match origin {
        CopySpecOrigin::Source => {
            if let Some(live) = bindings::live_battlefield_source(state, entry) {
                live
            } else if matches!(amount, AmountExpr::Captured(super::artifacts::quantity::BoundAmountRef::PaidEntryCopyCount))
                && entry.object.source.and_then(|prior| events::departure(state, prior))
                    .is_some_and(|receipt| receipt.facts.ordinary_squad_source)
                && recipient.is_none() && !tapped && !attacking && cleanup.is_none()
                && copy_exception.is_none() && temporary_keywords.is_empty() && keyword_duration.is_none()
            {
                let count = amounts::magnitude(state, catalog, entry, amount)?;
                return Ok(completed(!tokens::copy_departed_squad(state, catalog, entry, count)?.is_empty()));
            } else if let Some(departed) = verified_graveyard_exile_source(state, entry) {
                departed
            } else {
                return Ok(completed(false));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(target_slot))?
            else {
                return Ok(completed(false));
            };
            object_operand(Some(bound))?
        }
        CopySpecOrigin::EventObject | CopySpecOrigin::SourceAttachment => {
            // `tokens::plan_token_copy` resolves the concrete source from
            // `entry.trigger_context` or `entry.object.source`'s attachment.
            entry
                .object
                .source
                .ok_or_else(|| invalid_state("copy_spec requires entry.object.source"))?
        }
    };
    let count = amounts::magnitude(state, catalog, entry, amount)?;
    if count == 0 {
        return Ok(completed(false));
    }
    let controllers = batch::token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = tokens::create_token_copy_extended(
            state,
            catalog,
            entry,
            source,
            controller,
            count,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

fn create_token_for(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<super::artifacts::instruction::TokenCleanup>,
) -> Result<EffectProgress, Error> {
    create_token_for_with_base_pt(
        state, catalog, entry, token, count, recipient, tapped, attacking, cleanup, None,
    )
}

#[allow(clippy::too_many_arguments)]
fn create_token_for_with_base_pt(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<super::artifacts::instruction::TokenCleanup>,
    base_pt: Option<(i32, i32)>,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    if base_pt.is_none()
        && catalog.schema_version() >= 5
        && catalog
            .token(token)
            .is_some_and(super::artifacts::token::is_exact_ability_token)
    {
        let created = tokens::create_predefined_ability_tokens_with_flags(
            state, catalog, entry, token, recipient, count, tapped, attacking, cleanup,
        )?;
        return Ok(completed(!created.is_empty()));
    }
    let controllers = batch::token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = tokens::create_with_flags_and_base_pt(
            state, catalog, entry, token, controller, count, tapped, attacking, cleanup, false,
            base_pt,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

/// Execute an instruction with no outstanding decision. A suspended instruction
/// remains on the same scheduler cursor until resumed through `resume_instruction`.
fn has_terminal_source_move(tail: &[Operation]) -> bool {
    matches!(tail,
        [Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(crate::game::state::LibraryPosition::Shuffle | crate::game::state::LibraryPosition::Bottom),
        }] | [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
            | [Operation::EncodeCipher]
    )
}

/// Recover the committed departure for a spell's last self-move instruction.
/// The scheduler calls this only after successful resolution.
pub(crate) fn terminal_source_arrival(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<events::ZoneArrival>, Error> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell
        || entry.is_copy || !entry.targets_checked || entry.instruction == 0
    {
        return Ok(None);
    }
    let Some(source) = entry.object.source else { return Ok(None) };
    if state.object(source).is_ok() { return Ok(None); }
    let mut before = entry.clone();
    before.instruction -= 1;
    let Some(current) = current_instruction(catalog, &before)? else { return Ok(None) };
    let named_fallback = match current.body {
        [root @ Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::NamedHandCastAfterAnother { name },
            ..
        }] if current.path.root() == 0
            && resolution_ability(catalog, entry)?
                .is_some_and(|ability| admission::is_named_hand_cast_win(ability, root)) =>
        {
            !spell_names::named_hand_cast_after_another(state, entry, name)?
        }
        _ => false,
    };
    // The exact named-spell fallback places the source before its life gain.
    // The existing departure receipt still owns retirement of that stack object.
    if !named_fallback && !current.body.get(current.path.root()..).is_some_and(has_terminal_source_move) {
        return Ok(None);
    }
    let receipt = events::departure(state, source)
        .ok_or_else(|| invalid_state("terminal spell movement lost its departure"))?;
    let event = events::event_at(state, receipt.event)
        .ok_or_else(|| invalid_state("terminal spell movement lost its event"))?;
    let cause_matches = if matches!(current.body.get(current.path.root()), Some(Operation::EncodeCipher)) {
        cipher::valid_encode_departure(state, catalog, entry, receipt)
    } else {
        event.cause == cause(entry)
    };
    if receipt.before.object != source || receipt.before.origin != Zone::Stack
        || receipt.before.definition != entry.object.program.card || !cause_matches
        || !matches!(event.kind, events::EventKind::ZoneChanged {
            from: Some(previous), origin: Zone::Stack, destination, ..
        } if previous == source && destination == receipt.destination)
    {
        return Err(invalid_state("terminal spell movement differs from its resolving source"));
    }
    Ok(Some(events::ZoneArrival {
        previous: source, object: receipt.arrival, destination: receipt.destination,
        event: receipt.event, departure: receipt.before.clone(),
    }))
}

pub(super) fn source_sacrifice_search_payload(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
    else { return Ok(false) };
    let [source_effect] = ability.instructions.as_slice() else { return Ok(false) };
    let Some(Operation::ReflexiveTrigger { body, .. }) = source_effect.source_sacrifice_search()
    else {
        return Ok(false);
    };
    if resolution_ability(catalog, entry)? != Some(ability)
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.reflexive_body != body
        || entry.reflexive_paid_x.is_some() || !entry.trigger_context.is_none()
        || !entry.object.targets.is_empty() || !entry.triggered_target_groups.is_empty()
        || !entry.trigger_occurrence.is_some_and(|receipt|
            entry.object.source.is_some_and(|source| events::occurrences::is_source_sacrifice_event(
                state, receipt.cause, source, entry.object.controller,
            )))
    {
        return Err(invalid_state("land-search reflexive resolution lost its exact source sacrifice"));
    }
    Ok(true)
}

pub fn resolve_next_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("effects.execute");
    if !entry.targets_checked {
        return Err(invalid_state("resolution target preflight is required"));
    }
    if !entry.reflexive_body.is_empty() {
        let (body, _, _) = reflexive_trigger_parts(&entry.reflexive_body);
        let Some(operation) = body.get(entry.instruction) else {
            return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
        };
        let path = InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("reflexive instruction has no stable root path"))?;
        if matches!(operation, Operation::Library {
            instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower,
        }) {
            if entry.instruction != 0 || body.len() != 1
                || scheduler::placement::granted_stack_program(catalog, state, entry).is_none()
            {
                return Err(invalid_state("Upkeep impulse lost its granted trigger receipt"));
            }
            return Ok(completed(zone_results::exile_top_grant_play_and_modify_source_power(
                state, catalog, entry,
            )?));
        }
        if source_sacrifice_search_payload(state, catalog, entry)? {
            return match operation {
                Operation::Library { instruction: LibraryInstruction::Selection {
                    selection: crate::game::artifacts::LibrarySelection::SearchLibrary { .. },
                }} => {
                    let request = private_selection::PrivateChoice::begin(state, catalog, entry, path)?;
                    request.expose_look(state, entry)?;
                    if request.needs_choice(state, catalog, entry)? {
                        Ok(pending_effect(entry, PendingInstruction::Private { request }))
                    } else {
                        // The authored shuffle remains mandatory when a rule
                        // prohibits the search itself.
                        request.commit_prohibited_shuffle(state, catalog, entry)
                    }
                }
                Operation::GainLife { amount } => {
                    let source = bindings::source_facts(state, catalog, entry)?;
                    events::apply_life_batch(state, catalog, events::LifeBatch {
                        losses: Vec::new(),
                        gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount: *amount },
                        source,
                        cause: cause(entry),
                    }).map_err(|error| effect_error(entry, error))?;
                    Ok(completed(true))
                }
                _ => Err(invalid_state("land-search reflexive trigger changed its instruction")),
            };
        }
        return execute_instruction(state, catalog, entry, operation, &path);
    }
    if let Some(splice) = splice_step_frame(catalog, entry)? {
        return match splice {
            SpliceStep::Exhausted => Ok(EffectProgress::Complete(InstructionOutcome::Exhausted)),
            SpliceStep::Frame(scoped) => {
                let Some(current) = current_instruction(catalog, &scoped)? else {
                    return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
                };
                let progress = if catalog.schema_version() >= 4 {
                    execute_v4_path(state, catalog, &scoped, current.path)?
                } else {
                    execute_instruction(state, catalog, &scoped, current.operation, &current.path)?
                };
                Ok(rebind_pending_frame(progress, entry))
            }
        };
    }
    let Some(current) = current_instruction(catalog, entry)? else {
        return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
    };
    if let Some(scoped) = modal_occurrence::frame(catalog, entry)? {
        if !modal_occurrence::legal(catalog, state, &scoped)? {
            return Ok(completed(false));
        }
        let progress = execute_v4_path(state, catalog, &scoped, current.path)?;
        return Ok(rebind_pending_frame(progress, entry));
    }
    if catalog.schema_version() >= 4 {
        return execute_v4_path(state, catalog, entry, current.path);
    }
    execute_instruction(state, catalog, entry, current.operation, &current.path)
}

// The original scalar execution function stays the one mutation dispatcher.
// These V4 wrappers only choose and advance an immutable child.
fn execute_v4_path(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    mut current: InstructionPath,
) -> Result<EffectProgress, Error> {
    loop {
        designations::reconcile_static_ascend(catalog, state)?;
        let operation = path::operation_at(catalog, entry, &current)?;
        let progress = match operation {
            Operation::Sequence { .. } | Operation::Conditional { .. } => {
                if let Some(child) =
                    path::select_branch(state, catalog, entry, operation, &current)?
                {
                    current = child;
                    continue;
                }
                completed(false)
            }
            Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw }
                if state.top_of_library(entry.object.controller).is_none() =>
                library::finish_creature_window(state,catalog,entry,0,0,false)?,
            Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            }
            | Operation::SelectFromHand { .. } => {
                let redraw = match operation {
                    Operation::SelectFromHand { instruction: crate::game::artifacts::HandSelection::BottomThenDraw {
                        event_player, draw_offset, ..
                    }} => {
                        let Some(player) = private_selection::hand_redraw_player(state, entry, *event_player)? else {
                            return Ok(completed(false));
                        };
                        Some((player, u32::from(*draw_offset)))
                    }
                    _ => None,
                };
                let request = private_selection::PrivateChoice::begin(
                    state,
                    catalog,
                    entry,
                    current.clone(),
                )?;
                request.expose_look(state, entry)?;
                if request.needs_choice(state, catalog, entry)? {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::Private { request },
                    ));
                }
                if request.requires_prohibited_shuffle() {
                    return request.commit_prohibited_shuffle(state, catalog, entry);
                }
                if request.has_nonempty_variable_window() {
                    return request.commit_empty_remainder(state, catalog, entry);
                }
                if matches!(operation, Operation::SelectFromHand {
                    instruction:crate::game::artifacts::HandSelection::ShuffleSelectedThenDraw,
                }) {
                    events::shuffle_library_for_effect(state,entry.object.controller,cause(entry))
                        .map_err(|error| effect_error(entry,error))?;
                    return Ok(completed(true));
                }
                if let Some((player, draws)) = redraw {
                    return draws::start(state, catalog, entry, player, draws);
                }
                completed(false)
            }
            Operation::Library { instruction: LibraryInstruction::RevealDefendingTopLandToHand } => {
                if let Some(revealed) = target_reveal::begin_defending_reveal(state, catalog, entry)? {
                    target_reveal::prepare_revealed_entry(state, catalog, entry, revealed)?
                } else {
                    completed(false)
                }
            }
            Operation::Library { instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom } =>
                target_reveal::reveal_creature_otherwise_may_bottom(state, catalog, entry, current.clone())?,
            Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw } =>
                target_reveal::reveal_land_tapped_or_draw(state, catalog, entry)?,
            Operation::Library {
                instruction: instruction @ (LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealTopToHandLoseManaValue
                    | LibraryInstruction::RevealTopToHandLife { .. }),
            } => {
                if let Some(revealed) =
                    target_reveal::begin_controller_reveal(state, catalog, entry, instruction)?
                {
                    target_reveal::prepare_revealed_entry(state, catalog, entry, revealed)?
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::ShuffleTargetPlayer,
            } => {
                if let Some(owner) = batch::bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    events::shuffle_library_for_effect(state, owner, cause(entry))
                        .map_err(|error| effect_error(entry, error))?;
                    completed(true)
                } else {
                    completed(false)
                }
            }
            Operation::Library { instruction: LibraryInstruction::PlayOpponentsTopWhileExiled } => {
                completed(zone_results::exile_opponents_top_while_exiled(state, catalog, entry)?)
            }
            Operation::Library { instruction: LibraryInstruction::PlayAttackerTopWhileExiled } => {
                let actor = entry.object.controller;
                let cause = entry.trigger_occurrence.and_then(|receipt| receipt.discovery)
                    .ok_or_else(|| invalid_state("attacker exile lacks discovery"))?;
                let owner = events::occurrences::attacking_opponent_for_exile(state, actor, cause)
                    .ok_or_else(|| invalid_state("attacker exile lost its attack declaration"))?;
                if state.player(owner)?.in_game {
                    completed(zone_results::exile_attacking_opponent_top(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::PlayOpponentTopThreeNextOwnTurn,
            } => {
                if let Some(owner) = batch::bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    completed(zone_results::exile_opponent_prefix_through_next_own_turn(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::PlayOpponentTopThisTurn,
            } => {
                if let Some(owner) = batch::bound_player(
                    state, catalog, entry, &RecipientRef::AnnouncedTarget { slot: 0 },
                )? {
                    completed(zone_results::exile_opponent_top_for_turn(state, catalog, entry, owner)?)
                } else {
                    completed(false)
                }
            }
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            } => {
                events::shuffle_library_for_effect(state, entry.object.controller, cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
                completed(true)
            }
            Operation::Library {
                instruction: LibraryInstruction::ExileTopForCombatImpulse { mode },
            } => completed(zone_results::exile_top_for_combat_impulse(state, catalog, entry, *mode)?),
            Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay } =>
                completed(zone_results::exile_controller_top_for_free_play(state, catalog, entry)?),
            Operation::Library {
                instruction: LibraryInstruction::ExileAmountAndPermit { amount },
            } => {
                let count = amounts::magnitude(state, catalog, entry, amount)?;
                if count > 0 {
                    zone_results::exile_top_and_permit(
                        state,
                        catalog,
                        entry,
                        usize::try_from(count).map_err(|_| invalid_state("impulse count overflow"))?,
                        false,
                        crate::game::artifacts::library::ImpulseDuration::UntilEndOfNextTurn,
                    )?;
                }
                completed(count > 0)
            }
            Operation::Library {
                instruction:
                    LibraryInstruction::ExileTopAndPermit {
                        count,
                        graveyard_free,
                        duration,
                    },
            } => {
                zone_results::exile_top_and_permit(
                    state,
                    catalog,
                    entry,
                    usize::from(*count),
                    *graveyard_free,
                    *duration,
                )?;
                completed(true)
            }
            Operation::Explore if catalog.schema_version() >= 6 => {
                let instruction = LibraryInstruction::Explore { target: None };
                match library::begin(state, catalog, entry, current.clone(), instruction)? {
                    library::LibraryProgress::Complete => completed(true),
                    library::LibraryProgress::Pending(request) => {
                        return Ok(pending_effect(entry, PendingInstruction::Library { request }));
                    }
                }
            }
            Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } } => {
                reveal_until::resolve_prefix(state,catalog,entry,&current,*damaged_player,true)?
            }
            Operation::Library { instruction: LibraryInstruction::Parley { reward } } =>
                parley::resolve(state, catalog, entry, reward)?,
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } } =>
                search_partition::begin(state, catalog, entry, current.clone(), *partition)?,
            Operation::Library { instruction: LibraryInstruction::Clash { .. } } =>
                clash::begin(state, entry, current.clone()),
            Operation::Library { instruction: LibraryInstruction::RevealTopDrawIfCreature } =>
                library::reveal_top_draw_if_creature(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::LookAtEachLibraryTop } =>
                library::look_at_each_library_top(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand } =>
                library::reveal_each_top_lose_mana_value_to_hand(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals } =>
                library::mill_enchanted_player_by_graveyard_arrivals(state, catalog, entry)?,
            Operation::Library { instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower } =>
                completed(zone_results::exile_top_grant_play_and_modify_source_power(state, catalog, entry)?),
            Operation::Library { instruction } => {
                match library::begin(state, catalog, entry, current.clone(), instruction.clone())? {
                    library::LibraryProgress::Complete => completed(true),
                    library::LibraryProgress::Pending(request) => {
                        return Ok(pending_effect(
                            entry,
                            PendingInstruction::Library { request },
                        ));
                    }
                }
            }
            _ => execute_instruction(state, catalog, entry, operation, &current)?,
        };
        if state.result().is_some() {
            return Ok(progress);
        }
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path().is_none()
                    && decision.continuation.instruction_path.is_none()
                {
                    decision.continuation.instruction_path = Some(current);
                }
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => {
                if !current.children().is_empty() {
                    return Err(invalid_state(
                        "receipted result requires its exact top-level adjacency",
                    ));
                }
                return Ok(progress);
            }
            EffectProgress::Complete(outcome) => {
                if let Some(next) = path::after_child_commit(catalog, entry, &current)? {
                    current = next;
                } else {
                    return Ok(EffectProgress::Complete(outcome));
                }
            }
        }
    }
}

pub(super) fn enqueue_reflexive_operation(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<bool, Error> {
    enqueue_reflexive_after(state, catalog, entry, operation, cause(entry))
}

fn enqueue_reflexive_after(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    committed_cause: Option<events::EventId>,
) -> Result<bool, Error> {
    let Operation::ReflexiveTrigger {
        controller,
        target_schema_present: _,
        targets,
        target_groups,
        body,
        paid_x_binding,
        mechanic_ids: _,
    } = operation
    else {
        return Err(invalid_artifact(
            "expected a reflexive_trigger operation",
        ));
    };
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "reflexive_trigger requires artifact schema 6",
        ));
    }
    if body.is_empty() {
        return Err(invalid_artifact(
            "reflexive_trigger body must be non-empty",
        ));
    }
    let seats = bindings::bound_player_set(state, entry, controller)?;
    let seat = match seats.as_slice() {
        [] => return Ok(false),
        [seat] => *seat,
        _ => {
            return Err(invalid_state(
                "reflexive_trigger requires a single live controller seat",
            ));
        }
    };
    let Some(ability) = entry.object.program.ability.clone() else {
        return Err(invalid_state(
            "reflexive_trigger requires an originating ability id",
        ));
    };
    let Some(event_cause) = committed_cause.filter(|id| id.0 > 0) else {
        return Err(invalid_state(
            "reflexive_trigger requires a committed causal event id",
        ));
    };
    let reflexive_paid_x = if *paid_x_binding {
        entry
            .paid_cost
            .as_ref()
            .and_then(|receipt| receipt.declaration.announced_x)
            .or(entry.reflexive_paid_x)
    } else {
        None
    };
    let spec = events::TriggerSpec {
        source: entry.object.source,
        controller: seat,
        card: entry.object.program.card.clone(),
        ability,
    };
    // TriggerState::validate requires `discovery.is_some()` whenever
    // `context` is non-None, and `enqueue_reflexive` stores `discovery: None`,
    // so pass `TriggerContext::None` to preserve state invariants.
    let payload = if !targets.is_empty() || !target_groups.is_empty() {
        vec![operation.clone()]
    } else {
        body.clone()
    };
    events::enqueue_reflexive_trigger(
        state,
        spec,
        event_cause,
        events::TriggerContext::None,
        payload,
        reflexive_paid_x,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn execute_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    // CR 608.2b keeps a multi-target spell on the stack if any target is
    // legal. An exchange still needs both endpoints (CR 701.10a). A
    // targeted destruction cannot use a protected or transferred object.
    if entry.instruction == 0 && path.children().is_empty()
        && entry.reflexive_body.is_empty() && entry.object.targets.len() > 1
    {
        use crate::game::artifacts::instruction::ExchangePermanentRef;
        let legal = |slot: u8| -> Result<bool, Error> {
            Ok(bindings::legal_target_object(state, catalog, entry, usize::from(slot))?.is_some())
        };
        match operation {
            Operation::ExchangePermanentControl { left, right } => {
                for endpoint in [left, right] {
                    if let ExchangePermanentRef::Target { slot } = endpoint && !legal(*slot)? {
                        return Ok(completed(false));
                    }
                }
            }
            Operation::DestructionBatch { batch } => {
                if let crate::game::artifacts::RecipientRef::AnnouncedTarget { slot } = &batch.recipients
                    && !legal(*slot)?
                {
                    return Ok(completed(false));
                }
            }
            Operation::Destroy { target } if !legal(*target)? => return Ok(completed(false)),
            _ => {}
        }
    }
    if entry.reflexive_body.is_empty() && path.children().is_empty()
        && matches!(operation, Operation::ReturnToHand { target: 1 } | Operation::UntapTarget { target: 1 })
        && let Some(scope) = current_instruction(catalog, entry)?
        && crate::game::artifacts::target_plan::counter_then_permanent_clause(scope.body)
        && bindings::legal_bound_object(state, catalog, entry, 1)?.is_none()
    {
        return Ok(completed(false));
    }
    if let Operation::ReturnToHand { target } | Operation::Destroy { target } = operation
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && let Some(body) = crate::game::artifacts::action_targets::TargetGroup::battlefield_then_own_graveyard_return(
            &ability.target_groups,
        ).or_else(|| crate::game::artifacts::action_targets::TargetGroup::creature_destroy_then_optional_return(
            &ability.target_groups,
        ))
        && ability.instructions.as_slice() == body.as_slice()
        && (usize::from(*target) >= entry.object.targets.len()
            || bindings::legal_bound_object(state, catalog, entry, usize::from(*target))?.is_none())
    {
        return Ok(completed(false));
    }
    if entry.instruction == 1
        && matches!(operation, Operation::Destroy { .. } | Operation::Reanimate { .. } | Operation::AddCounters { .. })
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && let Some(body) = crate::game::artifacts::action_targets::TargetGroup::opposing_return_body(
            &ability.target_groups,
        )
        && ability.instructions.as_slice() == body.as_slice()
        && let Some(slot) = operation.target_slot()
        && bindings::legal_target_object(state, catalog, entry, slot)?.is_none()
    {
        return Ok(completed(false));
    }
    if let Some(slot) = operation.target_slot()
        && let Some(ability) = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        && matches!(ability.kind, AbilityKind::AwakenedSpell { .. })
    {
        let requirement = ability.targets.get(slot)
            .ok_or_else(|| invalid_state("Awaken instruction lost its exact target clause"))?;
        let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        if !actions::target_is_legal(state, catalog, bindings::target_context(entry), requirement, &target)? {
            return Ok(completed(false));
        }
    }
    if entry.reflexive_body.is_empty()
        && let Some(ability) = resolution_ability(catalog, entry)?
        && (crate::game::artifacts::target_plan::damage_then_tap_next_untap(&ability.instructions)
            || crate::game::artifacts::target_plan::independent_combat_prevention(&ability.instructions))
        && let Some(slot) = operation.target_slot()
        && bindings::legal_target_object(state, catalog, entry, slot)?.is_none()
    {
        return Ok(completed(false));
    }
    if matches!(operation, Operation::Destroy { target: 0 })
        && let Some(ability) = resolution_ability(catalog, entry)?
        && crate::game::artifacts::target_plan::admits_optional_destroy_player_mill(
            ability, &ability.targets, &ability.target_groups)
        && (bindings::bound_target_group(entry, 0)?.is_empty()
            || bindings::legal_target_object(state, catalog, entry, 0)?.is_none())
    {
        return Ok(completed(false));
    }
    if entry.object.targets.is_empty()
        && let Some(ability) = resolution_ability(catalog, entry)?
        && crate::game::artifacts::target_plan::admits_optional_exile_power_life(
            ability, &ability.targets, &ability.target_groups)
        && ability.instructions.contains(operation)
        && bindings::bound_target_group(entry, 0)?.is_empty()
    {
        return Ok(completed(false));
    }
    let paid_reflexive_damage = matches!(operation, Operation::DamageAmount {
        amount: crate::game::artifacts::quantity::AmountExpr::Captured(
            crate::game::artifacts::quantity::BoundAmountRef::ReflexiveSacrificedCreaturePower { .. },
        ), ..
    });
    if (entry.reflexive_body.is_empty() || paid_reflexive_damage)
        && let Some(progress) = normalized::execute(state, catalog, entry, path)?
    {
        return Ok(progress);
    }
    if matches!(operation, Operation::PlaceSourceDepartureCounters { death_only: true, .. }
        | Operation::ReanimateTargetToOwner { .. })
        && single_declared_target_group_len(entry)? == Some(0)
    {
        return Ok(completed(false));
    }
    if matches!(operation, Operation::RemoveAllTargetCounters { target: 0, counter: None })
        && let Some(declared) = single_declared_target_group_len(entry)?
        && (declared == 0 || bindings::legal_target_object(state, catalog, entry, 0)?.is_none())
    {
        return Ok(completed(false));
    }
    if let Operation::CreateAttachedRoleToken { token, target: 0 } = operation
        && resolution_ability(catalog, entry)?.is_some_and(AbilityDefinition::has_optional_wicked_role_host)
    {
        return Ok(completed(tokens::create_grouped_role(state, catalog, entry, token, 0)?));
    }
    // The tax spell's second clause can have no announced occurrence. Read
    // the committed group before the ordinary mandatory-target binder.
    if matches!(operation, Operation::CounterUnlessPaidAmount { target: 1, result: None, .. })
        && resolution_ability(catalog, entry)?.is_some_and(|ability|
            conditional_counter::is_post_counter_power_tax(ability, &ability.target_groups))
        && bindings::bound_target_group(entry, 1)?.is_empty()
    {
        return Ok(completed(false));
    }
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        operation.target_controller_slot().is_none()
            // Manifest reads the live controller or the committed departure of its announced creature.
            && !matches!(operation, Operation::ManifestForTargetController { .. })
            // The counter has removed the spell by the time this choice starts.
            // The optional actor binds to its committed counter-target snapshot.
            && !matches!(operation, Operation::OptionalControlled { optional }
                if optional.is_counter_controller_draw())
            && !matches!(operation, Operation::CreateToken {
                recipient: Some(RecipientRef::TargetOwner { .. }), ..
            })
            && !matches!(
                operation,
                Operation::RevealLibraryTopFor { .. }
                    | Operation::ExtraTurn { .. }
                    | Operation::ExtraTurnIfOpponentCastColor { .. }
                    | Operation::ScheduleTurnSkip { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::ExileSourceWithAttacker
                    | Operation::AcquireMonarch { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::PlacePlayerCountersAmount { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
                    | Operation::TapPublicSetAndProhibitUntap { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::PutGraveyardTargetsInLibrary { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::GainControlSet { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CreateAttachedRoleToken { target: 1, .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::CopyStackItem { .. }
                    | Operation::Goad { .. }
                    | Operation::GoadCreatures { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTopWithCounters { .. }
                    | Operation::ManifestDreadAttachSource
                    | Operation::ManifestTop
                    | Operation::ManifestTopTwo | Operation::ManifestHand
                    | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
                    | Operation::ManifestDread
                    | Operation::ManifestDreadWithCounters { .. }
                    | Operation::ManifestTopAttachSourceAsAura
                    | Operation::KinshipReveal { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::Discover { .. }
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
                    | Operation::Connive { .. }
                    | Operation::OfferModularCounterTransfer { .. }
                    | Operation::OfferGraftCounterMovement
                    | Operation::ChooseMyriadTokenDestinations { .. }
                    | Operation::EncoreTokens
                    | Operation::Extort { .. }
                    | Operation::RecycleGraveyardsIntoLibraries { .. }
                    | Operation::ReturnRandomGraveyardCards { .. }
                    | Operation::PrepareSource { .. }
                    | Operation::PrepareTarget { .. }
                    | Operation::BecomeSaddled
                    | Operation::GainClassLevel { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::AddCountersToAttached { .. }
                    | Operation::AddCountersToTargets { .. }
                    | Operation::CounterContextStack { .. }
                    | Operation::SuspectSourceAttachment
                    | Operation::SuspectSource
                    | Operation::ClearSuspected { .. }
                    | Operation::Endure { .. }
                    | Operation::ReanimateContextCardLki { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ReanimateAttachmentDeparture { .. }
                    | Operation::ModifyTargets { .. }
                    | Operation::ModifyTargetDynamic { up_to: Some(_), .. }
                    | Operation::ModifyTargetCharacteristics { until_controller_next_turn: true, .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::DestroyAllWithFollowup { .. }
                    | Operation::AttachTargetEquipment { .. }
                    | Operation::AttachTargetAuraOrEquipment
                    | Operation::AttachSourceAura
                    | Operation::TapTargetForManaValue
                    | Operation::AttachTargetToEntry { .. }
                    | Operation::AttachSourceToEntry
                    | Operation::AttachEntryToTarget { .. }
                    | Operation::CreateEmblem(..)
                    | Operation::DamageWithDeathExile { .. }
                    | Operation::CreaturePowerDamageBy { .. }
                    | Operation::ChooseDamageSource { .. }
                    | Operation::RemoveCounters { .. }
                    | Operation::DoubleCountersOnTargets { .. }
                    | Operation::DestroyTargets { .. }
                    | Operation::DestroyCreatureIf { .. }
                    | Operation::MoveCounters { .. }
                    | Operation::CopyUntilEndOfTurn { .. }
                    | Operation::GrantNextSpellCostReduction { .. }
                    | Operation::SwitchPowerToughness { .. }
                    | Operation::RequireBlockingThisCombat { .. }
                    | Operation::RemoveFromCombat { .. }
                    | Operation::ReflexiveTrigger { .. }
                    | Operation::WinGame { .. }
                    | Operation::SetLifeTotal { .. }
                    | Operation::ExchangeLifeTotals { .. }
                    | Operation::ExchangeLifeAndSourceCharacteristic { .. }
            )
    }) {
        let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        Some(target)
    } else {
        None
    };
    match operation {
        Operation::ControllerHexproofUntilEndOfTurn => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("turn player hexproof requires artifact schema 6"));
            }
            let player = state.player_mut(entry.object.controller)
                .map_err(|error| effect_error(entry, error))?;
            if !player.in_game {
                return Ok(completed(false));
            }
            player.hexproof_until_end_of_turn = true;
            return Ok(completed(true));
        }
        Operation::AdditionalLandPlay | Operation::AdditionalLandPlays { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "additional land play requires artifact schema 6",
                ));
            }
            let actor = entry.object.controller;
            let current = crate::game::scheduler::turn(state);
            if current.active != actor || !state.player(actor).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let turn = current.number;
            let count = match operation {
                Operation::AdditionalLandPlays { count } => *count,
                _ => 1,
            };
            // Each native receipt authorizes one additional play and is consumed once.
            for _ in 0..count {
                let kind = events::EventKind::AdditionalLandPlayGranted { seat:actor, turn };
                let grant = match cause(entry) {
                    Some(parent) => events::emit_caused(state, parent, kind),
                    None => events::emit(state, kind),
                }.map_err(|error| effect_error(entry,error))?;
                state.grant_additional_land_play(actor, grant)
                    .map_err(|error| effect_error(entry,error))?;
            }
            return Ok(completed(true));
        }
        Operation::SuppressOccurrenceCombatDamage => {
            let attacker = if let events::TriggerContext::Attack { attacker, .. } = entry.trigger_context
                && let Some(receipt) = entry.trigger_occurrence
                && matches!(events::event_at(state, receipt.cause).map(|row| &row.kind),
                    Some(events::EventKind::Combat(super::combat::CombatEvent::AttackersUnblocked { .. })))
            {
                if entry.object.source != Some(attacker) {
                    return Err(invalid_state("unblocked suppression changed its source attacker"));
                }
                events::attack_recipient_for_trigger(state, &entry.trigger_context)
                    .map_err(|error| effect_error(entry, error))?;
                attacker
            } else {
                bindings::blocked_attacker(state, entry)?
            };
            let cause = cause(entry).ok_or_else(|| invalid_state("combat suppression lacks its cause"))?;
            let changed = super::combat::suppress_combat_damage(state, attacker, cause)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::DestroySource |
        Operation::DestroyBlockingPair |
        Operation::DamageFromBlockedAttacker { .. }
        | Operation::GoadedAttackerDamagesItsController
        | Operation::DamageAttackedPlayerOrPlaneswalker
        | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker |
        Operation::AllocatedDamage { .. }
        | Operation::DamageFromOccurrence { .. }
        | Operation::DamageOpponentsByArrivalCount
        | Operation::RepeatCombatDamageToOtherOpponents | Operation::AttackerDamageEachOpponent { .. }
        | Operation::TappedCreatureDamageEachOpponent { .. }
            | Operation::DamageBlockCounterpart { .. }
        | Operation::DamageEntryObject { .. }
        | Operation::DamageEntrantWithDinosaurPower
        | Operation::DamageCombatParticipant { .. }
        | Operation::DamageSourceAttachment { .. }
        | Operation::DamageSourceAttachmentController { .. }
        | Operation::DamageToCommittedTarget { .. }
        | Operation::DamageToDamagedCreatureController { .. }
        | Operation::DamageEachPlayerHalfLife
        | Operation::TargetedDamageWithExcessPowerAndTrample { .. }
        | Operation::DamageByPlayerCount { .. }
        | Operation::UnpreventableDamage { .. }
        | Operation::Damage { .. }
        | Operation::DamageTo { .. }
        | Operation::DamageToAmount { .. }
        | Operation::DamageAmount { .. }
        | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
        | Operation::TargetedDamageWithLifeGain { .. }
        | Operation::TargetedDamageWithExcessLifeGain { .. }
        | Operation::DamagePlayerAndCreatures { .. }
        | Operation::TargetedDamageWithExcessTreasure { .. }
        | Operation::DamageBatch { .. }
        | Operation::DamageBatchWithFollowup { .. }
        | Operation::AnnouncedXCreatureCohortDamage { .. }
        | Operation::CreaturePowerDamage { .. }
        | Operation::GainLife { .. }
        | Operation::GainLifeAmount { .. }
        | Operation::LoseLifeByPlayerCount { .. }
        | Operation::LifeBatch { .. }
        | Operation::Destroy { .. }
        | Operation::DestructionBatch { .. }
        | Operation::DamageNonbasicDestroyTargetController { .. } => {
            return Err(invalid_state(
                "normalizable instruction has no validated canonical operand",
            ));
        }
        Operation::GainLifeForSliverDamageDealer => {
            let events::TriggerContext::Damage { event } = entry.trigger_context else {
                return Err(invalid_state("Sliver life gain is missing its damage occurrence"));
            };
            if entry.object.kind != StackKind::TriggeredAbility
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("Sliver life gain changed its damage receipt"));
            }
            let Some(events::EventKind::Damage { source, dealt: amount @ 1.., .. }) =
                events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("Sliver life gain has no committed dealt damage")); };
            let seat = source.object.and_then(|object| state.object(object).ok().map(|card| card.controller)
                .or_else(|| events::departure(state, object).map(|receipt| receipt.before.controller)))
                .unwrap_or(source.controller);
            if !state.player(seat).is_ok_and(|player| player.in_game) {
                return Ok(completed(false));
            }
            let observer = bindings::source_facts(state, catalog, entry)?;
            events::apply_life_batch(state, catalog, events::LifeBatch {
                losses: Vec::new(), gain: events::LifeGainPlan::Fixed { seat, amount: *amount },
                source: observer, cause: Some(event),
            }).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::DrawFromResult { result } => {
            return result_draws::execute(state, catalog, entry, *result);
        }
        Operation::OfferSeatDraw { offer } => {
            return seat_draw_offer::advance(state, catalog, entry, offer);
        }
        Operation::DrawByPublicCount { quantity } => {
            return draws::public_count::execute(state, catalog, entry, *quantity);
        }
        Operation::DrawRevealDiscardNonland => {
            return draws::start(state, catalog, entry, entry.object.controller, 1);
        }
        Operation::GainLifeFromDestroyTargetSubtype { subtype } => {
            return zone_results::life_from_destroy_target_subtype(state, catalog, entry, subtype);
        }
        Operation::Draw { .. } | Operation::DrawFor { .. } | Operation::DrawForAmount { .. }
        | Operation::DrawForAttackAvoidingController => {
            return Err(invalid_state(
                "draw instruction lost its canonical recipient",
            ));
        }
        Operation::ReturnToHand { .. }
        | Operation::ReturnElfCardAndGainPowerLife { .. }
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
        | Operation::PutExiledCardInOwnerGraveyard { .. }
        | Operation::ReturnAnnouncedGraveyardTargetsToHand
        | Operation::MoveAnnouncedTargets { .. }
        | Operation::ReturnToHandTargets { .. }
        | Operation::Exile { .. }
        | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileTargets { .. }
        | Operation::ExileSameGraveyardThenDrain
        | Operation::ExileGraveyardGroupWithLife { .. }
        | Operation::ExileGraveyardGroupForClue { .. }
        | Operation::ExileGraveyardGroupForCopies { .. }
        | Operation::ExileSourceWithAttacker
        | Operation::ExileBelowRevealedManaValue
        | Operation::ExileTargetUpToRevealedPower
        | Operation::AirbendTargets { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::Reanimate { .. }
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateTargets { .. }
        | Operation::ReanimateTargetToOwner { .. }
        | Operation::ReanimateOwnCreatureWithRider { .. }
        | Operation::ReanimateWithForm { .. }
        | Operation::ReanimateObservedDeathWithForm { .. }
        | Operation::ReanimateOpposingGraveyardCohort
        | Operation::ReanimateSmallGraveyardCreaturesThenCounter
        | Operation::ReturnLinkedExiled { .. }
        | Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnDelayedLinkedCohort { .. }
        | Operation::ReturnLinkedWithFirstStrike
        | Operation::ReturnLinkedWithSubtypeDraw { .. }
        | Operation::SacrificeAllBattlefieldCreatures
        | Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed
        | Operation::MovePublicZoneSet { .. }
        | Operation::MovePublicZoneSetWithFollowup { .. } => {
            return start_zone_change(state, catalog, entry, operation, target, path);
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { .. } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::SacrificeSourceByCurrentController => {
            if bindings::live_battlefield_source(state, entry).is_none() {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::SacrificeSource | Operation::SacrificeSourceUnlessCastWith { .. }
        | Operation::SacrificeSourceUnlessEscaped
        | Operation::SacrificeSourceForLandSearch { .. }
        | Operation::SacrificeSourceForTokens { .. } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            if state
                .object(source)
                .map_err(|error| effect_error(entry, error))?
                .controller
                != entry.object.controller
            {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReturnSourceToHand => {
            let source_obj = entry.object.source;
            let live_bf = bindings::live_battlefield_source(state, entry).is_some();
            let own_gy = source_obj
                .and_then(|object| state.object(object).ok())
                .is_some_and(|card| {
                    card.zone == Zone::Graveyard && card.owner == entry.object.controller
                });
            if !live_bf && !own_gy {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReturnGraveyardAuraAttached { .. } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReturnCounterlessDeathTapped | Operation::ReturnDeathArrivalTappedToOwner
        | Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::UnearthSource => {
            if !entry
                .object
                .source
                .and_then(|object| state.object(object).ok())
                .is_some_and(|card| {
                    card.zone == Zone::Graveyard && card.owner == entry.object.controller
                })
            {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::RevealLibraryTopFor { .. } => {
            let prior = entry.previous_effect_result.as_ref().ok_or_else(|| {
                invalid_state("library reveal has no authenticated earlier shuffle")
            })?;
            let Some(revealed) =
                target_reveal::begin_top_reveal(state, catalog, entry, path, prior)?
            else {
                return Ok(completed(false));
            };
            return target_reveal::prepare_revealed_entry(state, catalog, entry, revealed);
        }
        Operation::TapAnnouncedPermanentsOfTargetPlayer => {
            return Ok(completed(turn_result::tap_target_player_announced_permanents(state, catalog, entry)?));
        }
        Operation::SkipNextTurn { .. } | Operation::ScheduleTurnSkip { .. } => {
            return Ok(completed(scheduler::schedule_turn_skip(
                catalog, state, entry, path,
            )?));
        }
        Operation::ExtraTurn { .. } | Operation::ExtraTurnIfOpponentCastColor { .. }
        | Operation::ExtraTurnWithEndStepLoss { .. } => {
            return Ok(completed(scheduler::schedule_extra_turn(
                catalog, state, entry, path,
            )?));
        }
        Operation::GrantDeclarationRestriction {
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::SourceBlockPair { required },
            ..
        } => {
            let Some(attacker) = entry.object.source else {
                return Ok(completed(false));
            };
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                object_operand(target)?,
                crate::game::combat::declaration_rules::DeclarationRestriction::BoundBlockPair {
                    attacker, required: *required,
                },
            )?;
        }
        Operation::SetSourceCreatureSubtypeAndLoseKeyword { subtype, keyword } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            layers::set_creature_type_until_end_of_turn(state,catalog,&[source],subtype.clone())?;
            layers::add_until_end_of_turn(state,catalog,source,
                layers::Modifier { remove_keywords:vec![*keyword], ..Default::default() })?;
            return Ok(completed(true));
        }
        Operation::ModifyEquippedPowerByPaidX => {
            let source = entry.object.source.ok_or_else(|| invalid_state("equipped modifier lost its source"))?;
            if !catalog.card(&entry.object.program.card).is_some_and(|card| {
                card.card_types.contains(&CardType::Artifact)
                    && card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
            }) {
                return Err(invalid_state("paid attachment modifier requires its Equipment program"));
            }
            let power = i32::try_from(bindings::paid_announced_x(state, catalog, entry)?)
                .map_err(|_| invalid_state("equipped power exceeds its signed range"))?;
            let Some(host) = attached_permanent::live_or_departed_attached_creature(state,catalog,source)? else {
                return Ok(completed(false));
            };
            if power == 0 {
                return Ok(completed(false));
            }
            return Ok(completed(modifiers::modify_target(
                state,catalog,entry,host,&layers::Modifier { power,..Default::default() },None,
            )?));
        }
        Operation::SetControllerCreatureBasesToHandSize => {
            return Ok(completed(layers::set_controller_creature_bases_to_hand_size(
                state, catalog, entry.object.controller,
            )?));
        }
        Operation::AddCountersAndCreatureSubtype { subtype, placements, .. } => {
            let subject = object_operand(target)?;
            commit_counter_legs(state, catalog, entry, placements.iter().map(|&(counter, amount)|
                events::ResolvedCounterLeg {
                    object: subject, counter, direction: events::CounterDirection::Place,
                    amount, cause: cause(entry),
                }).collect())?;
            return Ok(completed(layers::add_creature_subtype_persistent(state, catalog, subject, subtype.clone())?));
        }
        Operation::SetCreatureSubtypeSet { recipients, set, delta } => {
            use crate::game::artifacts::instruction::SubtypeSetRecipients;
            let subjects = match recipients {
                SubtypeSetRecipients::OneCreature => vec![object_operand(target)?],
                SubtypeSetRecipients::TargetPlayersCreatures => {
                    let Some(Target::Player { seat }) = target else {
                        return Err(invalid_state("subtype set lost its target player"));
                    };
                    layers::select_battlefield(state, catalog, &crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        ..Default::default()
                    }, layers::MatchContext { controller: seat, source: None })?
                }
                SubtypeSetRecipients::UpToTwoCreatures => {
                    if single_declared_target_group_len(entry)? != Some(entry.object.targets.len())
                        || entry.object.targets.len() > 2
                    {
                        return Err(invalid_state("subtype set lost its up-to-two target group"));
                    }
                    let mut valid = Vec::new();
                    for index in 0..entry.object.targets.len() {
                        if let Some(object) = bindings::legal_bound_object(state, catalog, entry, index)? {
                            valid.push(object);
                        }
                    }
                    valid
                }
            };
            return Ok(completed(layers::add_creature_subtype_set_until_end_of_turn(
                state, catalog, &subjects, *set, *delta,
            )?));
        }
        Operation::ModifyTargetThroughNextTurn { target: slot, modifier } => {
            let subject = if slot.is_some() {
                object_operand(target)?
            } else {
                match single_declared_target_group_len(entry)? {
                    Some(0) if entry.object.targets.is_empty() => return Ok(completed(false)),
                    Some(1) if entry.object.targets.len() == 1 => {}
                    _ => return Err(invalid_state("next-turn modifier lost its up-to-one creature group")),
                }
                let Some(subject) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
                    return Ok(completed(false));
                };
                subject
            };
            return Ok(completed(layers::add_modifier_through_next_turn(
                state, catalog, &[subject], entry.object.controller, modifier.clone(),
            )?));
        }
        Operation::ProtectCounteredPermanents => {
            return creature_modifiers::protect_countered(state, catalog, entry);
        }
        Operation::ApplyCreatureModifierPlan { plan } => {
            return creature_modifiers::apply_target(state, catalog, entry, plan);
        }
        Operation::ApplyCreatureCohortModifierPlan { plan } => {
            return creature_modifiers::apply_cohort(state, catalog, entry, *plan);
        }
        Operation::ModifySelectionThroughNextTurn { predicate, modifier } => {
            let recipients = layers::select_battlefield(state, catalog, predicate, layers::MatchContext {
                controller: entry.object.controller, source: entry.object.source,
            })?;
            return Ok(completed(layers::add_modifier_through_next_turn(
                state, catalog, &recipients, entry.object.controller, modifier.clone(),
            )?));
        }
        Operation::ModifyCreatureUntilControllerNextTurn { change, .. } => {
            layers::add_until_controller_next_turn(
                state, catalog, object_operand(target)?, entry.object.controller, *change,
            )?;
        }
        Operation::GrantDeclarationRestriction {
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::AttackResolvingControllerIfAble,
            ..
        } => {
            let rule = crate::game::combat::declaration_rules::DeclarationRestriction::BoundAttackPlayer {
                defender: entry.object.controller,
            };
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state, catalog, object_operand(target)?, rule,
            )?;
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                object_operand(target)?,
                restriction.clone(),
            )?;
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                source,
                restriction.clone(),
            )?;
        }
        Operation::AddSourceTypesUntilEndOfTurn { types } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            crate::game::layers::add_card_types_until_end_of_turn(
                state,
                catalog,
                source,
                types.clone(),
            )?;
        }
        Operation::GrantZoneObjectKeyword { keyword, .. } => {
            let subject = object_operand(target)?;
            layers::add_zone_object_keywords(state, catalog, subject, vec![*keyword])?;
            return Ok(completed(true));
        }
        Operation::ProhibitRegenerationThisTurn { .. } => {
            let subject = object_operand(target)?;
            if !state.regeneration_prohibited.contains(&subject) {
                state.regeneration_prohibited.push(subject);
            }
            return Ok(completed(true));
        }
        Operation::Regenerate { target } => {
            events::grant_regeneration_shield(state, catalog, entry, usize::from(*target))
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::RegenerateControlledCreatures => {
            return events::grant_controlled_regeneration_shields(state, catalog, entry)
                .map(completed).map_err(|error| effect_error(entry, error));
        }
        Operation::RegenerateSource => {
            let applied = events::grant_source_regeneration_shield(state, catalog, entry)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(applied));
        }
        Operation::CounterUnlessPaid { target, price } => {
            return conditional_counter::begin(state, entry, usize::from(*target), price);
        }
        Operation::CounterUnlessPaidAmount { target, amount, result } => {
            let generic = conditional_counter::dynamic_amount(state, catalog, entry, usize::from(*target), amount)?;
            if result.is_some() {
                let price = conditional_counter::generic_price(generic)?;
                return conditional_counter::begin(state, entry, usize::from(*target), &price);
            }
            return conditional_counter::begin_dynamic(state, entry, usize::from(*target), generic);
        }
        Operation::AddOneMana => return Ok(pending_effect(entry, PendingInstruction::EffectMana)),
        Operation::ChooseChampionExile { pair, predicate } => {
            return champion::start(state, catalog, entry, *pair, predicate);
        }
        Operation::SoulbondChoice => {
            return Ok(match soulbond::SoulbondRequest::prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Soulbond { request }),
                None => completed(false),
            });
        }
        Operation::Echo { price } => {
            return echo::begin(state, catalog, entry, price);
        }
        Operation::DistributeCounters { kind } => {
            return counter_placement::distribute_counters(state, catalog, entry, *kind);
        }
        Operation::SetAnnouncedTargetsTapped { .. } | Operation::UntapAndModifyAnnouncedCreatures { .. } => {
            let tapped = matches!(operation, Operation::SetAnnouncedTargetsTapped { tapped: true });
            if single_declared_target_group_len(entry)? != Some(entry.object.targets.len()) {
                return Err(invalid_state("announced tap lost its target group"));
            }
            let ability = resolution_ability(catalog, entry)?;
            let domains = instruction_target_bindings(catalog, ability, entry)?;
            let context = bindings::target_context(entry);
            let mut objects = Vec::new();
            for (requirement, target) in domains.into_iter().zip(&entry.object.targets) {
                if actions::target_is_legal(state, catalog, context, requirement, target)? {
                    objects.push(object_operand(Some(*target))?);
                }
            }
            if objects.is_empty() {
                return Ok(completed(false));
            }
            let changes = events::commit_ordinary_taps(
                state, catalog, &objects, tapped, events::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?;
            if let Operation::UntapAndModifyAnnouncedCreatures { power, toughness } = operation {
                layers::add_until_end_of_turn_set(state, catalog, &objects, layers::Modifier {
                    power: *power, toughness: *toughness, ..Default::default()
                })?;
                return Ok(completed(true));
            }
            return Ok(completed(!changes.is_empty()));
        }
        Operation::TapTarget { .. } | Operation::UntapTarget { .. } => {
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                object_operand(target)?,
                matches!(operation, Operation::TapTarget { .. }),
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::TapWhileSourceControlled { optional } => {
            if *optional {
                match single_declared_target_group_len(entry)? {
                    Some(0) if entry.object.targets.is_empty() => return Ok(completed(false)),
                    Some(1) if entry.object.targets.len() == 1 => {}
                    _ => return Err(invalid_state("restraint lost its up-to-one creature group")),
                }
            } else if entry.object.targets.len() != 1 || !entry.triggered_target_groups.is_empty() {
                return Err(invalid_state("restraint lost its single creature target"));
            }
            let Some(subject) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            // The tap still happens if the source left or changed controllers.
            // A legal, already tapped creature still receives the restraint.
            let mut changed = events::commit_ordinary_tap(
                state, catalog, subject, true, events::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?.is_some();
            if let Some(source) = bindings::live_battlefield_source(state, entry)
                && state.object(source).is_ok_and(|card| card.controller == entry.object.controller)
            {
                changed |= state.lock_untap_while_source_controlled(
                    subject, source, entry.object.controller,
                ).map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(changed));
        }
        Operation::TapTargetForManaValue => {
            return tap_state::tap_target_for_mana_value(state, catalog, entry);
        }
        Operation::TapSelectionWhileSourceRemainsTapped { predicate } =>
            return tap_state::tap_selection_while_source_remains_tapped(state, catalog, entry, predicate),
        Operation::TapTargetWhileSourceRemainsTapped { .. } => {
            let target_obj = object_operand(target)?;
            let mut changed = events::commit_ordinary_tap(
                state,
                catalog,
                target_obj,
                true,
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            if let Some(source) = bindings::live_battlefield_source(state, entry) {
                let source_tapped = state.object(source).is_ok_and(|card| {
                    card.zone == Zone::Battlefield && !card.phased_out && card.tapped
                });
                if source_tapped {
                    let history = state
                        .start_source_continuity(source)
                        .map_err(|error| effect_error(entry, error))?;
                    let locked = state
                        .lock_untap_while_source_tapped(target_obj, source, history.snapshot())
                        .map_err(|error| effect_error(entry, error))?;
                    changed |= locked;
                }
            }
            return Ok(completed(changed));
        }
        Operation::UntapTappedEntrant => {
            let (entrant, controller) = bindings::bound_entry_controller(state, entry)?;
            let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_state("untap lost its entrant receipt"))?;
            if controller != entry.object.controller || !matches!(events::event_at(state, receipt.cause).map(|row| &row.kind),
                Some(EventKind::ZoneChanged { to: Some(arrived), details: Some(details), destination: Zone::Battlefield, .. })
                    if *arrived == entrant && details.entered_tapped == Some(true))
            {
                return Err(invalid_state("untap requires its exact tapped arrival"));
            }
            if !state.object(entrant).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            let changed = events::commit_public_tap_state_snapshot(state, catalog, &[entrant], false)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!changed.is_empty()));
        }
        Operation::UntapSource => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                source,
                false,
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::AddCounters { kind, count, .. } => {
            place_counters(state, catalog, entry, object_operand(target)?, *kind, *count)?;
        }
        Operation::AddSourceCounters { kind, count } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(state, catalog, entry, source, *kind, *count)?;
        }
        Operation::EntrantPower { effect } => {
            return resolve_entrant_power(state, catalog, entry, *effect, target);
        }
        Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. } => {
            let rule = counter_kind_choice::Rule::for_operation(operation);
            let request = counter_kind_choice::CounterKindChoice::read(state,catalog,entry,rule)?;
            return Ok(match request {
                Some(request) => pending_effect(entry, PendingInstruction::AdjustTargetCounterKinds { request }),
                None => completed(false),
            });
        }
        Operation::AddEventPlusOneCounters { amount } => {
            let Some((object, count)) = bindings::event_plus_one_counter_amount(state, catalog, entry, *amount)? else {
                return Ok(completed(false));
            };
            place_counters(state, catalog, entry, object, CounterKind::PlusOnePlusOne, count)?;
            return Ok(completed(true));
        }
        Operation::AddEventObjectCounters {
            binding,
            kind,
            count,
        } => {
            let Some(object) = bindings::event_counter_object(state, entry, *binding) else {
                return Ok(completed(false));
            };
            place_counters(state, catalog, entry, object, *kind, *count)?;
        }
        Operation::AddCountersAmount { kind, amount, .. } => {
            if resolution_ability(catalog, entry)?.is_some_and(|ability|
                conditional_counter::is_post_counter_power_tax(ability, &ability.target_groups))
                && bindings::legal_target_object(state, catalog, entry, 0)?.is_none()
            {
                return Ok(completed(false));
            }
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            place_counters(state, catalog, entry, object_operand(target)?, *kind, count)?;
        }
        Operation::AddSourceCountersAmount { kind, amount } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            place_counters(state, catalog, entry, source, *kind, count)?;
        }
        Operation::ExileTopWithTypeRewards { rewards } => {
            let arrivals = zone_results::exile_top_and_permit(
                state, catalog, entry, 2, false, crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            )?;
            let mut represented = [false; 2];
            for object in &arrivals {
                let card = state.object(*object).map_err(|error| effect_error(entry, error))?;
                if card.owner != entry.object.controller || card.zone != Zone::Exile || card.face_down {
                    return Err(invalid_state("exile reward lacks its public arrival"));
                }
                let facts = layers::current_characteristics(state, catalog, *object)?
                    .ok_or_else(|| invalid_state("exile reward lost its characteristics"))?;
                represented[usize::from(!facts.has_type(CardType::Land))] = true;
            }
            for (reward, earned) in rewards.iter().zip(represented) {
                if earned {
                    let token = reward.token_definition().ok_or_else(|| invalid_state("exile reward lost its token"))?;
                    create_token_for(state, catalog, entry, token, 1, None, false, false, None)?;
                }
            }
            return Ok(completed(!arrivals.is_empty()));
        }
        Operation::CreateToken {
            token,
            count,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            if let Some(RecipientRef::BattlefieldControllers { predicate }) = recipient
                && *count == 1 && !*tapped && !*attacking && cleanup.is_none()
            {
                let controllers = bindings::battlefield_controllers(state, catalog, entry, predicate)?;
                return tokens::create_for_controllers(state, catalog, entry, token, controllers);
            }
            if let Some(recipient @ RecipientRef::AllPlayersExceptTarget { .. }) = recipient {
                operation.validate()?;
                let controllers = bindings::bound_player_set(state, entry, recipient)?;
                return tokens::create_for_controllers(state, catalog, entry, token, controllers);
            }
            return create_token_for(
                state,
                catalog,
                entry,
                token,
                *count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::CreateAttachedRoleToken { token, target: 1 } => {
            return Ok(completed(tokens::create_grouped_role(state, catalog, entry, token, 1)?));
        }
        Operation::CreateAttachedArmorToken { token, .. }
        | Operation::CreateAttachedRoleToken { token, .. } => {
            return Ok(completed(tokens::create_attached_role(
                state, catalog, entry, token, object_operand(target)?,
            )?));
        }
        Operation::CreateRoleOnSource { token } => {
            let Some(host) = entry.object.source else { return Ok(completed(false)); };
            return Ok(completed(tokens::create_attached_role(state, catalog, entry, token, host)?));
        }
        Operation::AddManaForEntryLandSubtype {color,subtype} => {
            return mana_op::execute_entry_land_subtype(state,catalog,entry,*color,subtype)
                .map(|effect| completed(effect.is_some()));
        }
        Operation::CreateTreasureForDamagedPlayersArtifacts { token } => {
            return damage_recipient_tokens::execute(state, catalog, entry, token);
        }
        Operation::CreateTokenThenAttachSource { token } => {
            tokens::create_then_attach(state, catalog, entry, token)?;
        }
        Operation::CreateTokenFightOpponents { token } => {
            return create_token_fight_opponents(state, catalog, entry, token);
        }
        Operation::Explore => {
            return Ok(completed(explore_source(state, catalog, entry)?));
        }
        Operation::RemoveChosenCounters { up_to_three, .. } => {
            let subject = object_operand(target)?;
            let Some(request) = counter_placement::CounterRemovalChoice::prepare(
                state, entry, subject, *up_to_three,
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::RemoveCounters { request }));
        }
        Operation::ClearSourceCountersThenUntap { counter, minimum } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            if state.counter_kind_count(source, *counter)? < *minimum {
                return Ok(completed(false));
            }
            let removed = remove_counters_from_objects(state, catalog, entry, [source], Some(*counter))?;
            let untapped = events::commit_ordinary_tap(state, catalog, source, false, events::CommittedTapCause::Effect)
                .map_err(|error| effect_error(entry, error))?.is_some();
            return Ok(completed(removed || untapped));
        }
        Operation::RemoveAllSourceCounters { counter } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            return Ok(completed(remove_counters_from_objects(
                state, catalog, entry, [source], Some(*counter),
            )?));
        }
        Operation::RemoveAllTargetCounters { counter, .. } => {
            let subject = object_operand(target)?;
            if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            return Ok(completed(remove_counters_from_objects(state, catalog, entry, [subject], *counter)?));
        }
        Operation::RemoveAllOpponentPlayerCounters => {
            return counter_placement::clear_opponent_player_counters(state, catalog, entry)
                .map(completed);
        }
        Operation::RemoveAllCounters { predicate, counter } => {
            return Ok(completed(remove_all_counters(
                state, catalog, entry, predicate, *counter,
            )?));
        }
        Operation::DrawEachPlayer { amount } => {
            if *amount == 0 {
                return Ok(completed(false));
            }
            let seats: Vec<SeatId> = state.live_seats().collect();
            if seats.is_empty() {
                return Ok(completed(false));
            }
            for seat in seats {
                publish_draws_to(state, catalog, entry, seat, *amount)?;
            }
        }
        Operation::DrawControllerAndOpponents {
            controller_amount,
            opponent_amount,
        } => {
            let actor = entry.object.controller;
            let plan: Vec<(SeatId, u32)> = scheduler::apnap_order(state)
                .into_iter()
                .map(|seat| {
                    let amt = if seat == actor {
                        *controller_amount
                    } else {
                        *opponent_amount
                    };
                    (seat, amt)
                })
                .collect();
            if plan.is_empty() {
                return Ok(completed(false));
            }
            return draws::start_many(state, catalog, entry, plan);
        }
        Operation::CreateTokenWithTemporaryHaste { token, count, cleanup } => {
            let created = tokens::create_with_flags(
                state, catalog, entry, token, entry.object.controller, *count,
                false, false, *cleanup, false,
            )?;
            if created.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &created, layers::Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Haste],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            })?;
            return Ok(completed(true));
        }
        Operation::CreateTokenAttackThisCombat { token } => {
            tokens::create(
                state,
                catalog,
                entry,
                token,
                entry.object.controller,
                1,
                true,
            )?;
        }
        Operation::AnnouncedXTokenThreshold { minimum, body } => {
            let x = bindings::paid_announced_x(state, catalog, entry)?;
            if cause(entry).is_none() { return Err(invalid_state("token threshold lacks its paid cast event")); }
            let groups = if x >= *minimum { body.as_slice() } else { &body[..1] };
            return tokens::create_token_cohort(state, catalog, entry, groups, x);
        }
        Operation::EntryXTokenCohort { body } => {
            return tokens::create_entry_x_cohort(state, catalog, entry, body);
        }
        Operation::CreateTokensFromD20 { token, result } => {
            return token_die::execute(state, catalog, entry, token, *result);
        }
        Operation::CreateFoodByPaidToughness { token, amount } => {
            let toughness = amounts::signed_value(state, catalog, entry, amount)?;
            return create_token_for(
                state, catalog, entry, token, if toughness >= 4 { 2 } else { 1 },
                None, false, false, None,
            );
        }
        Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            let count = amounts::token_quantity(state, catalog, entry, amount)?;
            return create_token_for(
                state,
                catalog,
                entry,
                token,
                count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::CreateTokenDynamicPT {
            token,
            amount,
            power_expr,
            toughness_expr,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            let def = catalog
                .token(token)
                .ok_or_else(|| invalid_state("missing token definition for dynamic P/T token"))?;
            let base_power = match power_expr {
                Some(expr) => tokens::token_base_stat(state, catalog, entry, expr)?,
                None => def.power.unwrap_or(0),
            };
            let base_toughness = match toughness_expr {
                Some(expr) => tokens::token_base_stat(state, catalog, entry, expr)?,
                None => def.toughness.unwrap_or(0),
            };
            return create_token_for_with_base_pt(
                state,
                catalog,
                entry,
                token,
                count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
                Some((base_power, base_toughness)),
            );
        }
        Operation::Library { .. }
        | Operation::SelectFromHand { .. }
        | Operation::Sequence { .. }
        | Operation::Conditional { .. } => {
            return Err(invalid_state(
                "ordered operation requires the authenticated V4 path",
            ));
        }
        Operation::OptionalControlled { optional } => {
            if !optional::result_available(state, catalog, entry)? {
                return Ok(completed(false));
            }
            let actor = if optional.is_optional_declared_attacker_token() {
                tokens::declared_attack::actor(state, entry)?
            } else {
                batch::bound_player(state, catalog, entry, &optional.actor)?
            };
            let Some(actor) = actor else {
                return Ok(completed(false));
            };
            if let [child @ Operation::ApplyDelayedReferredObject {
                action: crate::game::artifacts::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent,
            }] = optional.body.as_slice()
                && movement_proposals(state, catalog, entry, child, None)?.is_empty()
            {
                return Ok(completed(false));
            }
            if let [Operation::ReturnGraveyardAuraAttached { minimum_mana_value }] = optional.body.as_slice()
                && graveyard_aura::proposals(state, catalog, entry, *minimum_mana_value)?.is_empty()
            {
                return Ok(completed(false));
            }
            let request = optional::OptionalRequest::prepare(entry, optional, actor)?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::Optional { request },
            ));
        }
        Operation::CounterAbilityAndDestroySource => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("ability counter requires a stack target"));
            };
            return counter_followup::counter_ability_and_destroy_source(state, catalog, entry, stack);
        }
        Operation::MoveSpellOrPermanent { destination } => {
            use crate::game::artifacts::instruction::MixedOwnerDestination;
            let Some(bound) = target else { return Ok(completed(false)); };
            let requirement = match destination {
                MixedOwnerDestination::Hand => TargetRequirement::Object {
                    predicate: ObjectPredicate { zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default() },
                },
                MixedOwnerDestination::LibrarySecondFromTop => TargetRequirement::spell_or_nonland_permanent(),
            };
            if !actions::target_is_legal(state, catalog, bindings::target_context(entry), &requirement, &bound)? {
                return Ok(completed(false));
            }
            match bound {
                Target::Stack { stack } => return Ok(completed(
                    scheduler::move_spell_by_effect(catalog, state, entry, stack, *destination)?
                )),
                Target::Object { .. } => return start_zone_change(state, catalog, entry, operation, target, path),
                _ => return Err(invalid_state("mixed owner move requires a spell or permanent")),
            }
        }
        Operation::ReturnOpponentSpellOrNonlandToHand => {
            let Some(bound) = target else {
                return Err(invalid_state("opponent owner-hand return lacks its announced role"));
            };
            if !actions::target_is_legal(state, catalog, bindings::target_context(entry),
                &TargetRequirement::opponent_spell_or_nonland_permanent(), &bound)?
            {
                return Ok(completed(false));
            }
            match bound {
                Target::Stack { stack } => return Ok(completed(
                    scheduler::return_spell_to_hand(catalog, state, entry, stack)?
                )),
                Target::Object { .. } => return start_zone_change(state, catalog, entry, operation, target, path),
                _ => return Err(invalid_state("opponent owner-hand return requires a spell or permanent")),
            }
        }
        Operation::ReturnSpellToHand { or_creature } => {
            match target {
                Some(Target::Stack { stack }) => return Ok(completed(
                    scheduler::return_spell_to_hand(catalog, state, entry, stack)?
                )),
                Some(creature @ Target::Object { .. }) if *or_creature => {
                    if !actions::target_is_legal(state, catalog, bindings::target_context(entry),
                        &TargetRequirement::Creature, &creature)?
                    {
                        return Ok(completed(false));
                    }
                    return start_zone_change(state, catalog, entry, operation, target, path);
                }
                _ => return Err(invalid_state("spell return has an invalid target binding")),
            }
        }
        Operation::CounterStackTarget { .. }
        | Operation::CounterSpellIfColor { .. }
        | Operation::CounterSpellIf { .. } => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("counter operation requires a stack target"));
            };
            let destination = match operation {
                Operation::CounterStackTarget { destination, .. } => *destination,
                Operation::CounterSpellIf { condition, .. } => {
                    if !counter_followup::spell_condition_met(state, catalog, entry, stack, *condition)? {
                        return Ok(completed(false));
                    }
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard
                }
                Operation::CounterSpellIfColor { color, .. } => {
                    if !counter_followup::target_spell_has_color(state, catalog, entry, stack, *color)? {
                        return Ok(completed(false));
                    }
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard
                }
                _ => unreachable!(),
            };
            let dest = match destination {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    counter_followup::CounterDestination::Graveyard
                }
                crate::game::artifacts::instruction::CounterTargetDestination::Exile => {
                    counter_followup::CounterDestination::Exile
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    counter_followup::CounterDestination::OwnerHand
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    counter_followup::CounterDestination::OwnerLibraryTop
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    counter_followup::CounterDestination::OwnerLibraryBottom
                }
            };
            if dest == counter_followup::CounterDestination::Graveyard {
                let outcome = counter_followup::counter_target_with_destination(
                    catalog, state, entry, stack, dest,
                )?;
                let countered = matches!(outcome, counter_followup::CounterOutcome::Countered { .. });
                match outcome {
                    counter_followup::CounterOutcome::Countered { snapshot, .. }
                    | counter_followup::CounterOutcome::Uncounterable { snapshot } => {
                        counter_followup::record_snapshot(state, entry.id, snapshot)?;
                    }
                    counter_followup::CounterOutcome::Missing => {}
                }
                return Ok(completed(countered));
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "non-graveyard counter destination requires artifact schema 6",
                ));
            }
            let outcome = counter_followup::counter_target_with_destination(
                catalog, state, entry, stack, dest,
            )?;
            let countered = matches!(outcome, counter_followup::CounterOutcome::Countered { .. });
            match outcome {
                counter_followup::CounterOutcome::Countered { snapshot, .. }
                | counter_followup::CounterOutcome::Uncounterable { snapshot } => {
                    counter_followup::record_snapshot(state, entry.id, snapshot)?;
                }
                counter_followup::CounterOutcome::Missing => {}
            }
            return Ok(completed(countered));
        }
        Operation::ControlledAttachmentSet { .. } => {
            let Some(recipient) = target else { return Ok(completed(false)); };
            let request = controlled_attachment_set::ControlledAttachmentChoice::prepare(state, catalog, entry, recipient)?;
            return Ok(match request {
                Some(request) => pending_effect(entry, PendingInstruction::ControlledAttachmentSet { request }),
                None => completed(false),
            });
        }
        Operation::AttachSource { .. } => {
            return Ok(completed(modifiers::attach_source(
                state,
                catalog,
                entry,
                object_operand(target)?,
            )?));
        }
        Operation::UnattachSource => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "source unattachment requires artifact schema 6",
                ));
            }
            return Ok(completed(modifiers::unattach_source(
                state, catalog, entry,
            )?));
        }
        Operation::DoubleTargetPowerAnnouncedX => {
            return Ok(completed(modifiers::double_target_power_by_announced_x(state, catalog, entry)?));
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            return Ok(completed(modifiers::modify_target(
                state,
                catalog,
                entry,
                object_operand(target)?,
                modifier,
                condition.as_ref(),
            )?));
        }
        Operation::SuppressSourceSelfPrevention { ability } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let announcement = entry.public_announcement
                .ok_or_else(|| invalid_state("damage rule suspension lacks its activation announcement"))?;
            return Ok(completed(layers::suppress_source_damage_rule(
                state, catalog, source, ability.clone(), announcement,
            )?));
        }
        Operation::ModifyCreatureSelectionWhileSourceTapped { modifier } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let recipients = layers::select_battlefield(state, catalog, &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }, layers::MatchContext { controller: entry.object.controller, source: Some(source) })?;
            return Ok(completed(layers::add_while_source_tapped_set(
                state, catalog, source, &recipients, modifier.clone(),
            )?));
        }
        Operation::ModifyCreatureWhileSourceTapped { modifier, .. } => {
            let source = bindings::paid_tapped_activation_source(entry)?;
            let subject = object_operand(target)?;
            return Ok(completed(layers::add_while_source_tapped(
                state, catalog, source, subject, modifier.clone(),
            )?));
        }
        Operation::ModifyTargetSubtypes {
            subtypes, modifier, ..
        } => {
            let subject = object_operand(target)?;
            if !state
                .object(subject)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            layers::add_subtypes_and_modifier_until_end_of_turn(
                state,
                catalog,
                subject,
                subtypes.clone(),
                modifier.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySourceSubtypes { subtypes, modifier } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            layers::add_subtypes_and_modifier_until_end_of_turn(
                state, catalog, source, subtypes.clone(), modifier.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySource { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid source modifier"));
            }
            return Ok(completed(modifiers::modify_source(
                state, catalog, entry, modifier,
            )?));
        }
        Operation::ModifyTargetDynamic {
            target: slot,
            power,
            toughness,
            keywords,
            up_to,
            condition,
        } => {
            let resolved_target = if up_to.is_some() {
                let single_group_len = single_declared_target_group_len(entry)?;
                let slot_index = usize::from(*slot);
                if entry.object.targets.get(slot_index).is_none()
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    return Ok(completed(false));
                }
                match bindings::current_bound_target(state, entry, slot_index)? {
                    Some(bound) => Some(bound),
                    None => return Ok(completed(false)),
                }
            } else {
                target
            };
            let modifier = layers::Modifier {
                granted_abilities: Vec::new(),
                power: amounts::signed_value(state, catalog, entry, power)?,
                toughness: amounts::signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic target modifier"));
            }
            return Ok(completed(modifiers::modify_target(
                state,
                catalog,
                entry,
                object_operand(resolved_target)?,
                &modifier,
                condition.as_ref(),
            )?));
        }
        Operation::ModifySourceDynamic {
            power,
            toughness,
            keywords,
        } => {
            let delta = if matches!(power, crate::game::artifacts::quantity::AmountExpr::Captured(
                crate::game::artifacts::quantity::BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                }))
            {
                i32::try_from(amounts::token_quantity(state, catalog, entry, power)?)
                    .map_err(|_| invalid_state("target mana value exceeds signed modifier range"))?
            } else {
                amounts::signed_value(state, catalog, entry, power)?
            };
            let modifier = layers::Modifier {
                granted_abilities: Vec::new(),
                power: delta,
                toughness: amounts::signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic source modifier"));
            }
            return Ok(completed(modifiers::modify_source(
                state, catalog, entry, &modifier,
            )?));
        }
        Operation::ModifyTurnedFaceUpCreature { power, toughness } => {
            return Ok(completed(modifiers::growth_of_turned_face_up_creature(
                state, catalog, entry, *power, *toughness,
            )?));
        }
        Operation::ModifySourceCharacteristics {
            protection_color,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
            persistent,
        } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let duration = if *persistent {
                layers::Duration::ZoneObject
            } else {
                layers::Duration::UntilEndOfTurn
            };
            let changed = layers::set_source_characteristics_with_protection(
                state,
                catalog,
                source,
                *protection_color,
                *base_power,
                *base_toughness,
                card_types.clone(),
                colors.clone(),
                subtypes.clone(),
                keywords.clone(),
                *retain_types,
                *retain_creature_subtypes,
                *remove_all_abilities,
                duration,
            )?;
            return Ok(completed(changed));
        }
        Operation::AnimateAnnouncedLand { base, subtype, keywords } => {
            return land_animation::execute_announced(state, catalog, entry, base, subtype, keywords);
        }
        Operation::AnimateSourceLand { base, color, subtype, keywords } => {
            return land_animation::execute(state, catalog, entry, *base, *color, subtype, keywords);
        }
        Operation::SetControlledCreatureBaseToX { amount, all_creature_types } => {
            let changed = creature_modifiers::set_controller_base_to_x(
                state, catalog, entry, amount, *all_creature_types,
            )?;
            return Ok(completed(changed));
        }
        Operation::ModifySelectionCharacteristics {
            predicate,
            target_player,
            until_controller_next_turn,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
        } => {
            let controller = if target_player.is_some() {
                let Some(Target::Player { seat }) = target else {
                    return Ok(completed(false));
                };
                seat
            } else {
                entry.object.controller
            };
            let duration = if *until_controller_next_turn {
                let player = entry.object.controller;
                let turns_begun = state.player(player).map_err(Error::from)?.turns_begun;
                layers::Duration::UntilPlayersNextTurn { player, turns_begun }
            } else {
                layers::Duration::UntilEndOfTurn
            };
            // Freeze recipients once, before any ability loss can change the set.
            let source = entry.object.source;
            let matches = layers::select_battlefield(
                state,
                catalog,
                predicate,
                layers::MatchContext {
                    controller,
                    source,
                },
            )?;
            let mut changed = false;
            let mut additions = subtypes.clone();
            if target_player.is_some() && let Some(names) = additions.take() {
                let [name] = names.as_slice() else {
                    return Err(invalid_artifact("targeted form needs one creature type"));
                };
                changed = layers::set_creature_type_until_end_of_turn(
                    state, catalog, &matches, name.clone(),
                )?;
            }
            for object in matches {
                if layers::set_source_characteristics_for_duration(
                    state,
                    catalog,
                    object,
                    *base_power,
                    *base_toughness,
                    card_types.clone(),
                    colors.clone(),
                    additions.clone(),
                    keywords.clone(),
                    *retain_types,
                    *retain_creature_subtypes,
                    *remove_all_abilities,
                    duration,
                )? {
                    changed = true;
                }
            }
            return Ok(completed(changed));
        }
        Operation::ModifyTargetCharacteristics {
            until_controller_next_turn,
            derived_base,
            persistent,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
            ..
        } => {
            let subject = if *until_controller_next_turn {
                if entry.object.targets.is_empty() {
                    return Ok(completed(false));
                }
                if entry.object.targets.len() != 1 || single_declared_target_group_len(entry)? != Some(1) {
                    return Err(invalid_state("optional artifact animation has inconsistent targets"));
                }
                let Some(bound) = bindings::current_bound_target(state, entry, 0)? else {
                    return Ok(completed(false));
                };
                let object = object_operand(Some(bound))?;
                if !layers::current_characteristics(state, catalog, object)?.is_some_and(|facts| {
                    facts.has_type(crate::game::artifacts::CardType::Artifact)
                        && !facts.has_type(crate::game::artifacts::CardType::Creature)
                }) {
                    return Ok(completed(false));
                }
                object
            } else {
                object_operand(target)?
            };
            if !state
                .object(subject)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let snapshot = derived_base.as_ref()
                .map(|amount| amounts::signed_value(state, catalog, entry, amount))
                .transpose()?;
            let duration = if *until_controller_next_turn {
                let controller = entry.object.controller;
                layers::Duration::UntilControllerNextTurn {
                    controller, turns_begun: state.player(controller).map_err(invalid_state)?.turns_begun,
                }
            } else if *persistent {
                layers::Duration::ZoneObject
            } else {
                layers::Duration::UntilEndOfTurn
            };
            let changed = layers::set_source_characteristics_for_duration(
                state,
                catalog,
                subject,
                snapshot.or(*base_power),
                snapshot.or(*base_toughness),
                card_types.clone(),
                colors.clone(),
                subtypes.clone(),
                keywords.clone(),
                *retain_types,
                *retain_creature_subtypes,
                *remove_all_abilities,
                duration,
            )?;
            return Ok(completed(changed));
        }
        Operation::ModifySourceAttachment {
            relation: _,
            modifier,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid source attachment modifier"));
            }
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(host) = attached_permanent::resolve_attached_permanent(
                state, catalog, source, &[], None,
            )?
            else {
                return Ok(completed(false));
            };
            let changed = modifiers::modify_target(state, catalog, entry, host, modifier, None)?;
            return Ok(completed(changed));
        }
        Operation::UntapSourceAttachment { relation: _ } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed =
                attached_permanent::untap_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(changed));
        }
        Operation::RegenerateSourceAttachment { relation: _ } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let applied =
                attached_permanent::regenerate_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(applied));
        }
        Operation::AddCountersToAttached {
            target: relation,
            kind,
            amount,
            required_color,
        } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                if matches!(relation, crate::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject)
                    && catalog.schema_version() >= 6
                    && resolution_ability(catalog, entry)?.is_some_and(|ability| {
                        matches!(&ability.kind, crate::game::artifacts::AbilityKind::Activated { activation }
                            if activation.requirements.source_payment == Some(
                                crate::game::artifacts::activation_requirements::ActivationSourcePayment::ReturnToOwnerHand
                            ))
                    })
                {
                    return Ok(completed(attached_permanent::add_counters_after_source_return(
                        state, catalog, entry, *kind, *amount,
                    )?));
                }
                return Ok(completed(false));
            };
            let required_types = if required_color.is_some() { &[CardType::Creature][..] } else { &[] };
            let receipts = attached_permanent::add_counters_attached(
                state, catalog, entry, source, required_types, *required_color, *kind, *amount,
            )?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::GrantSourceAttachmentDeclarationRestriction {
            relation: _,
            restriction,
        } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(host) = attached_permanent::resolve_attached_permanent(
                state, catalog, source, &[], None,
            )?
            else {
                return Ok(completed(false));
            };
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                host,
                restriction.clone(),
            )?;
            return Ok(completed(true));
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid selection modifier"));
            }
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, modifier,
            )?));
        }
        Operation::ModifyControllerCreaturesThenUntap { power, toughness } => {
            return Ok(completed(selection_targets::modify_controller_then_untap(
                state, catalog, entry, *power, *toughness, None,
            )?));
        }
        Operation::ModifyControllerSubtypesThenUntap { subtypes, power, toughness } => {
            return Ok(completed(selection_targets::modify_controller_then_untap(
                state, catalog, entry, *power, *toughness, Some(subtypes),
            )?));
        }
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            untap,
        } => {
            return Ok(completed(
                selection_targets::modify_target_bound_selection(
                    state, catalog, entry, selector, modifier, *untap,
                )?,
            ));
        }
        Operation::ModifySelectionAsymmetric { predicate, power, toughness, keywords } => {
            // Read both operands before changing the first recipient.
            let modifier = layers::Modifier {
                power: amounts::signed_value(state, catalog, entry, power)?,
                toughness: amounts::signed_value(state, catalog, entry, toughness)?,
                keywords: keywords.clone(),
                granted_abilities: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            modifier.validate()?;
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, &modifier,
            )?));
        }
        Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        } => {
            let delta = match amount {
                AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                } if matches!(quantity.reduction, QueryReduction::Maximum(_)) => {
                    amounts::snapshot_maximum_stat(state, catalog, entry, quantity)?.raw
                }
                _ => amounts::signed_value(state, catalog, entry, amount)?,
            };
            let modifier = layers::Modifier {
                granted_abilities: Vec::new(),
                power: delta,
                toughness: delta,
                keywords: keywords.clone(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic selection modifier"));
            }
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, &modifier,
            )?));
        }
        Operation::CreateTokenCopyBatch { subjects } => {
            return tokens::create_controlled_token_copies(state, catalog, entry, *subjects);
        }
        Operation::CreateTokenCopy {
            target,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        } => {
            return create_token_copy(
                state,
                catalog,
                entry,
                *target,
                amount,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
                *origin,
                copy_exception.as_ref(),
                temporary_keywords,
                *keyword_duration,
            );
        }
        Operation::OfferFlexibleManaPayment { cost, .. } => {
            let request = optional::OptionalManaRequest::prepare_flexible(entry, path.clone(), *cost)?;
            return Ok(pending_effect(entry, PendingInstruction::OptionalMana { request }));
        }
        Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional mana payment requires artifact schema 6",
                ));
            }
            let Some(request) = optional::OptionalManaRequest::prepare(
                state,
                entry,
                path.clone(),
                payer,
                price,
                then_body,
                else_body,
            )?
            else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalMana { request },
            ));
        }
        Operation::ChooseCardsApnap { selection } => {
            if let Some(ability) = resolution_ability(catalog, entry)?
                && matches!(ability.instructions.as_slice(),
                    [first, Operation::CreateAttachedRoleToken { target: 1, .. }] if first == operation)
                && crate::game::artifacts::action_targets::TargetGroup::wicked_role_leading_effect(&ability.target_groups)
                    .as_ref() == Some(operation)
            {
                let [target @ Target::Player { .. }] = bindings::bound_target_group(entry, 0)? else {
                    return Err(invalid_state("Wicked Role spell lost its mandatory opponent group"));
                };
                if !actions::target_is_legal(state, catalog, bindings::target_context(entry),
                    &TargetRequirement::OpponentPlayer, target)?
                {
                    return Ok(completed(false));
                }
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "APNAP card selection requires artifact schema 6",
                ));
            }
            selection.validate()?;
            match private_selection::ApnapChoice::begin_with_payments(state, catalog, entry, path.clone())? {
                private_selection::ApnapStep::Draw(progress) => return Ok(*progress),
                private_selection::ApnapStep::Complete(applied) => return Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(request) => {
                    return Ok(pending_effect(entry, PendingInstruction::Apnap { request }));
                }
                private_selection::ApnapStep::AwaitingMove(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request },
                    ));
                }
            }
        }
        Operation::TombChoice { room } => {
            return tomb::begin(state, catalog, entry, path.clone(), *room);
        }
        Operation::CommittedSacrifice { spec } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "committed sacrifice requires artifact schema 6",
                ));
            }
            spec.validate()?;
            match committed_sacrifice::begin(state, catalog, entry, path.clone())? {
                committed_sacrifice::SacrificeStep::Complete(applied) => {
                    return Ok(completed(applied));
                }
                committed_sacrifice::SacrificeStep::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::CommittedSacrifice { request },
                    ));
                }
            }
        }
        Operation::SolveCase => {
            return crate::game::effects::cases::resolve_solve(state, catalog, entry);
        }
        Operation::FlipSourcePermanent => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let applied = state.flip_permanent(catalog, source)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(applied));
        }
        Operation::Transform { target } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("transform requires artifact schema 6"));
            }
            return designations::execute_transform_operation(
                state, catalog, entry, *target, None,
            );
        }
        Operation::TransformSubtypeSet { subtype } => {
            return designations::execute_transform_subtype_set(state, catalog, entry, subtype);
        }
        Operation::MadnessCastChoice { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "madness cast choice requires artifact schema 6",
                ));
            }
            let Some(exiled_object) = entry.object.source else {
                return Ok(completed(false));
            };
            if state
                .validate_madness_exiled_card(entry.object.controller, exiled_object)
                .is_err()
                || !state.has_live_madness(entry.object.controller, exiled_object)
            {
                return Ok(completed(false));
            }
            zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                path,
                exiled_object,
                false,
            )?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::MadnessCast {
                    exiled_object,
                    path: path.clone(),
                },
            ));
        }
        Operation::ModifyBoundAttacker { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid bound attacker modifier"));
            }
            let events::TriggerContext::Attack { attacker, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "bound attacker modifier requires an attack trigger context",
                ));
            };
            if modifier.is_empty()
                || !state
                    .object(attacker)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(state, catalog, attacker, modifier.clone())?;
        }
        Operation::ModifyBoundAttackerDynamic {
            per,
            power,
            toughness,
            keywords,
        } => {
            if let Some(count) = per {
                return Ok(completed(modifiers::modify_counted_attacker(state, catalog, entry, *count)?));
            }
            return Ok(completed(modifiers::modify_bound_attacker_dynamic(
                state,
                catalog,
                entry,
                power,
                toughness,
                keywords,
            )?));
        }
        Operation::ModifyBlockedAttacker { modifier }
        | Operation::ModifyBlockCounterpart { modifier } => {
            let event = entry.trigger_occurrence
                .ok_or_else(|| invalid_state("block occurrence modifier requires its committed receipt"))?
                .cause;
            let blocked_attacker = matches!(operation, Operation::ModifyBlockedAttacker { .. });
            let target = match (entry.trigger_context, events::event_at(state, event).map(|row| &row.kind)) {
                (events::TriggerContext::BlockPair { event: bound, pair },
                    Some(events::EventKind::Combat(combat::CombatEvent::BlockingPairs { pairs, .. })))
                    if bound == event =>
                {
                    let row = pairs.get(pair as usize)
                        .ok_or_else(|| invalid_state("block occurrence modifier pair is out of bounds"))?;
                    if blocked_attacker {
                        row.attacker
                    } else if entry.object.source == Some(row.attacker) {
                        row.blocker
                    } else if entry.object.source == Some(row.blocker) {
                        row.attacker
                    } else {
                        return Err(invalid_state("block counterpart modifier source is outside the pair"));
                    }
                }
                (events::TriggerContext::None,
                    Some(events::EventKind::AttackerBecameBlocked { attacker, controller, .. }))
                    if blocked_attacker && *controller == entry.object.controller => *attacker,
                _ => return Err(invalid_state("block occurrence modifier lacks its exact blocking event")),
            };
            if !state.object(target).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(state, catalog, target, modifier.clone())?;
        }
        Operation::ModifyBoundPowerCostPermanent { modifier } => {
            return Ok(completed(modifiers::modify_power_cost_permanent(state, catalog, entry, modifier)?));
        }
        Operation::GrantBoundEntrantHasteUntilNextTurn => {
            let (object, _) = bindings::bound_entry_controller(state, entry)?;
            if !state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                return Ok(completed(false));
            }
            return Ok(completed(layers::add_modifier_through_next_turn(
                state, catalog, &[object], entry.object.controller, layers::Modifier {
                    keywords: vec![Keyword::Haste], ..layers::Modifier::default()
                },
            )?));
        }
        Operation::ModifyBoundEntryObject { modifier } => {
            return Ok(completed(modifiers::modify_bound_entry_object(
                state,
                catalog,
                entry,
                modifier,
            )?));
        }
        Operation::GrantMenaceToAttackRecipientGroup => {
            let events::TriggerContext::Attack { declaration, member, attacker, recipient } =
                entry.trigger_context
            else {
                return Err(invalid_state("attack recipient group modifier requires a declaration"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration) {
                return Err(invalid_state("attack recipient group modifier lacks its receipt"));
            }
            let Some(events::EventKind::Combat(combat::CombatEvent::AttackersDeclared {
                declaration: Some(decl), ..
            })) = events::event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state("attack recipient group modifier has no saved declaration"));
            };
            let member = member as usize;
            if !decl.members.get(member).is_some_and(|row| {
                row.facts.reference == attacker && row.recipient == recipient
                    && row.facts.has_type(CardType::Creature)
            }) || decl.members[..member].iter().any(|prior| {
                prior.recipient == recipient && prior.facts.has_type(CardType::Creature)
            }) || recipient.defending_player() == entry.object.controller
                || matches!(recipient, combat::AttackRecipient::Object(object)
                    if object.permanent.kind != combat::AttackedPermanentKind::Planeswalker)
            {
                return Err(invalid_state("attack recipient group modifier has the wrong representative"));
            }
            let recipients = decl.members[member..].iter()
                .filter(|row| row.recipient == recipient && row.facts.has_type(CardType::Creature)
                    && state.object(row.facts.reference).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }))
                .map(|row| row.facts.reference)
                .collect::<Vec<_>>();
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients, layers::Modifier {
                keywords: vec![Keyword::Menace],
                ..layers::Modifier::default()
            })?;
        }
        Operation::ShareCombatKeywords { suite } => {
            return keyword_share::execute(state, catalog, entry, *suite);
        }
        Operation::ModifyAttackersWithArtifactEntryBonus { subtype, base, bonus } => {
            return attack_modifiers::modify_attackers_with_artifact_entry_bonus(state, catalog, entry, subtype, base, bonus);
        }
        Operation::ModifyOtherCreaturesAttackingOpponents { modifier } => {
            return attack_modifiers::other_creatures_attacking_opponents(state, catalog, entry, modifier);
        }
        Operation::ModifyOtherDeclaredAttackers { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid other attackers modifier"));
            }
            let events::TriggerContext::Attack {
                declaration,
                attacker,
                ..
            } = entry.trigger_context
            else {
                return Err(invalid_state(
                    "other declared attackers modifier requires an attack trigger context",
                ));
            };
            // Mirrors `events::combat_observers::other_declared_attackers` (private module).
            let Some(events::EventKind::Combat(
                crate::game::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = events::event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            if !decl
                .members
                .iter()
                .any(|member| member.facts.reference == attacker)
            {
                return Err(invalid_state(
                    "attacker is absent from the committed declaration",
                ));
            }
            let recipients: Vec<ObjectRef> = decl
                .members
                .iter()
                .map(|member| member.facts.reference)
                .filter(|&other| {
                    other != attacker
                        && state
                            .object(other)
                            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                })
                .collect();
            if recipients.is_empty() || modifier.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
        }
        Operation::ModifySourcePerDistinctDefendingPlayer => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let events::TriggerContext::Attack { declaration, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "melee modifier requires an attack trigger context",
                ));
            };
            // Mirrors `events::combat_observers::distinct_defending_players_attacked` (private module).
            let Some(events::EventKind::Combat(
                crate::game::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = events::event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            let players: std::collections::BTreeSet<SeatId> = decl
                .members
                .iter()
                .filter_map(|member| match member.recipient {
                    crate::game::combat::AttackRecipient::Player(seat) => Some(seat),
                    crate::game::combat::AttackRecipient::Object(_) => None,
                })
                .collect();
            let delta = i32::try_from(players.len()).map_err(|_| {
                invalid_state("distinct defending player count exceeds i32 range")
            })?;
            if delta == 0 {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(
                state,
                catalog,
                source,
                layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: delta,
                    toughness: delta,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )?;
        }
        Operation::ModifySourcePerExtraBlocker { amount, shrink } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let blocker_count = state
                .combat()
                .blocks()
                .filter(|block| block.attacker == source)
                .count();
            let extra = i32::try_from(blocker_count.saturating_sub(1))
                .map_err(|_| invalid_state("extra blocker count exceeds i32 range"))?;
            if extra == 0 {
                return Ok(completed(false));
            }
            let [power, toughness] = match shrink {
                Some(shrink) => *shrink,
                None => [i32::try_from(*amount)
                    .map_err(|_| invalid_state("extra blocker bonus exceeds i32 range"))?; 2],
            };
            let scale = |delta: i32| extra.checked_mul(delta)
                .ok_or_else(|| invalid_state("extra blocker modifier exceeds i32 range"));
            layers::add_until_end_of_turn(
                state,
                catalog,
                source,
                layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: scale(power)?,
                    toughness: scale(toughness)?,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )?;
        }
        Operation::ProhibitUntapSnapshot { scope } => {
            return tap_state::execute_freeze_snapshot(state, catalog, entry, *scope);
        }
        Operation::ProhibitSourceUntapDuringActorsNextUntap => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            state.prohibit_actor_untap(source, entry.object.controller)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::ProhibitControllerLandsNextUntap => {
            state.player_mut(entry.object.controller)?.lands_prohibited_next_untap = true;
            return Ok(completed(true));
        }
        Operation::ProhibitNextUntap { steps, .. } => {
            state
                .prohibit_next_untap(object_operand(target)?, *steps)
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::Bolster { .. }
        | Operation::BolsterArtifactTokenNames
        | Operation::BolsterTappedCreatures => {
            let (amount, candidates) = bolster_options(state, catalog, entry, operation)?;
            if amount == 0 || candidates.is_empty() { return Ok(completed(false)); }
            if candidates.len() > 1 {
                return Ok(pending_effect(entry, PendingInstruction::BolsterTie {
                    actor: entry.object.controller, candidates, amount, path: path.clone(),
                }));
            }
            place_counters(state, catalog, entry, candidates[0], CounterKind::PlusOnePlusOne, amount)?;
        }
        Operation::AcquireMonarch { recipient } => {
            let Some(player) = batch::bound_player(state, catalog, entry, recipient)? else {
                return Ok(completed(false));
            };
            if !state.player(player).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let mut designations = std::mem::take(state.designations_mut());
            let result = intrinsic::IntrinsicRule::AcquireMonarch { player }.execute_monarch(
                state,
                catalog,
                &mut designations,
                Some(entry),
            );
            *state.designations_mut() = designations;
            return Ok(completed(result?));
        }
        Operation::PlacePlayerCounters {
            recipient,
            counter,
            amount,
        } => {
            return crate::game::effects::counter_placement::execute_place_player_counters(
                state, catalog, entry, recipient, counter, *amount,
            );
        }
        Operation::PlaceCountersOnTargetPlayerSet { target, predicate, kind, count } => {
            return counter_placement::execute_target_player_counters_on_set(
                state, catalog, entry, *target, predicate, *kind, *count,
            );
        }
        Operation::PlaceCountersThenFollowup { followup } => {
            return counter_placement::execute_captured_set(state, catalog, entry, *followup);
        }
        Operation::PlaceCounterGroup { include_source, kind, count } => {
            return counter_placement::execute_counter_group(state, catalog, entry, *include_source, *kind, *count);
        }
        Operation::CounterQualifiedAttackers => {
            return counter_placement::counter_qualified_attackers(state, catalog, entry);
        }
        Operation::CounterControlledCreaturesByPowerAboveBase => {
            return counter_placement::execute_controller_power_above_base_counters(state, catalog, entry);
        }
        Operation::CounterOtherCreaturesByToughness | Operation::CounterCreaturesThatAttacked => {
            return counter_placement::execute_creature_counter_rule(state, catalog, entry, operation);
        }
        Operation::DoubleEnchantedPlusCounters | Operation::CounterEquippedCreatureBySubtype
        | Operation::CounterEnchantedPermanentByEntryX => {
            return Ok(completed(attached_permanent::apply_bound_counter_rule(
                state, catalog, entry, operation,
            )?));
        }
        Operation::CounterSourceByArrivalCount => {
            let count = events::bound_zone_cohort_count(state, entry)
                .map_err(|error| effect_error(entry, error))?;
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, count)?;
        }
        Operation::AddDoublePlusCountersAndGainLife { target } => {
            return counter_placement::add_double_plus_counters_and_gain_life(state, catalog, entry, *target);
        }
        Operation::PlaceCountersOnSet {
            predicate,
            kind,
            count,
        } => {
            return crate::game::effects::counter_placement::execute_place_counters_on_set(
                state, catalog, entry, predicate, *kind, *count,
            );
        }
        Operation::DoubleCountersOnSet { predicate, kind } => {
            return crate::game::effects::counter_placement::execute_double_counters_on_set(
                state, catalog, entry, predicate, *kind,
            );
        }
        Operation::PlacePlayerCountersAmount {
            recipient,
            counter,
            amount,
        } => {
            let resolved = amounts::magnitude(state, catalog, entry, amount)?;
            return crate::game::effects::counter_placement::execute_place_player_counters(
                state, catalog, entry, recipient, counter, resolved,
            );
        }
        Operation::PlaceCountersOnSetAmount {
            predicate,
            kind,
            amount,
        } => {
            let resolved = amounts::magnitude(state, catalog, entry, amount)?;
            return crate::game::effects::counter_placement::execute_place_counters_on_set(
                state, catalog, entry, predicate, *kind, resolved,
            );
        }
        Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
            mandatory,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional payment requires artifact schema 6",
                ));
            }
            if matches!(cost, crate::game::artifacts::instruction::OptionalPaymentCost::PayEnergyForTargetManaValue)
                && !optional_payment::OptionalPaymentRequest::is_payable(state, catalog, entry, payer, cost)?
            {
                return Ok(completed(false));
            }
            let Some(request) = optional_payment::OptionalPaymentRequest::prepare(
                state,
                entry,
                path.clone(),
                payer,
                cost,
                then_body,
                else_body,
                *mandatory,
            )?
            else {
                return Ok(completed(false));
            };
            if *mandatory
                && !optional_payment::OptionalPaymentRequest::is_payable(
                    state, catalog, entry, payer, cost,
                )?
            {
                return optional_payment::OptionalPaymentRequest::resolve_unpayable_mandatory(
                    state, catalog, entry, path,
                );
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalPayment { request },
            ));
        }
        Operation::EncodeCipher => return cipher::start_encode(state, catalog, entry),
        Operation::CastEncodedCopy => return cipher::start_copy(state, catalog, entry),
        Operation::LinkedExileSetup { lifetime, subject } => {
            return linked_exile::start_linked_exile_setup(
                state, catalog, entry, *lifetime, subject, path,
            );
        }
        Operation::TapPublicSetAndProhibitUntap {
            predicate, target_player, use_target_player_untap,
        } => {
            return tap_state::execute_untap_snapshot(
                state, catalog, entry, predicate, *target_player, *use_target_player_untap,
            );
        }
        Operation::TapTargetPlayerLandsAndEmptyMana { target } => {
            return tap_state::execute_tap_lands_and_empty_mana(state, catalog, entry, *target);
        }
        Operation::SetPublicTapState {
            predicate,
            tapped,
            exclude_source,
            target_player,
        } => {
            return tap_state::execute(
                state,
                catalog,
                entry,
                predicate,
                *tapped,
                *exclude_source,
                *target_player,
            );
        }
        Operation::ScheduleExtraCombat { plan } => {
            return extra_combat::execute(state, catalog, entry, path, *plan);
        }
        Operation::MoveToOwnerLibrary { target, position } => {
            return move_library::execute_move_to_owner_library(
                state,
                catalog,
                entry,
                *target,
                *position,
                Some(path),
            );
        }
        Operation::PutGraveyardTargetsInLibrary { position, scope } => {
            if *scope == crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer {
                return start_zone_change(state, catalog, entry, operation, None, path);
            }
            return put_graveyard_targets_in_library::execute(
                state,
                catalog,
                entry,
                *position,
                *scope,
                Some(path),
            );
        }
        Operation::MoveSourceToOwnerZone {
            destination,
            position,
        } => {
            return move_library::execute_move_source_to_owner_zone(
                state,
                catalog,
                entry,
                *destination,
                *position,
                Some(path),
            );
        }
        Operation::DiscardRandomAmount { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 { return Ok(completed(false)); }
            return discard_hands::execute(state, catalog, entry, path,
                &RecipientRef::AnnouncedTarget { slot: 0 }, Some(count));
        }
        Operation::DiscardHands {
            players,
            random_count,
        } => {
            return discard_hands::execute(state, catalog, entry, path, players, random_count.map(u32::from));
        }
        Operation::OptionalWholeHandRedraw { plan } => {
            return discard_hands::optional::begin(state, catalog, entry, path, *plan);
        }
        Operation::DiscardHandsDrawGreatest => {
            return discard_hands::execute_wheel(
                state, catalog, entry, path, &RecipientRef::AllPlayers, 0, true,
            );
        }
        Operation::ShuffleHandThenDraw { all_players } => {
            return discard_hands::execute_shuffle(state, catalog, entry, path, *all_players);
        }
        Operation::DiscardHandsThenDraw {
            players,
            draw_offset,
        } => {
            return discard_hands::execute_then_draw(
                state,
                catalog,
                entry,
                path,
                players,
                *draw_offset,
            );
        }
        Operation::DiscardDrawUpTo {
            maximum,
            draw_offset,
        } => {
            return discard_draw_up_to::execute(state, catalog, entry, *maximum, *draw_offset);
        }
        Operation::InspectHandAndAct {
            target,
            visibility,
            chooser,
            action,
            predicate,
            optional_owner_play_tax,
        } => {
            let progress = private_selection::hand_inspection::begin(
                state,
                catalog,
                entry,
                path.clone(),
                *target,
                *visibility,
                *chooser,
                *action,
                predicate.as_ref(),
                *optional_owner_play_tax,
            )?;
            return adapt_hand_inspection_progress(state, catalog, entry, progress);
        }
        Operation::InspectTargetLibrary {
            target,
            count,
            mode,
            opponent_only,
        } => {
            let progress = private_selection::target_library_inspection::begin(
                state,
                catalog,
                entry,
                path.clone(),
                *target,
                *count,
                *mode,
                *opponent_only,
            )?;
            return adapt_target_library_inspection_progress(entry, progress);
        }
        Operation::SearchDepartedNameAcrossZones { .. } => {
            return search_departed_name::begin(state, catalog, entry, path);
        }
        Operation::SearchNamedLibraryOrGraveyard { name, optional } => {
            match search_named::begin(
                state,
                catalog,
                entry,
                path.clone(),
                name.clone(),
                *optional,
            )? {
                search_named::SearchNamedProgress::Complete => return Ok(completed(false)),
                search_named::SearchNamedProgress::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::SearchNamed { request },
                    ));
                }
            }
        }
        Operation::SearchTargetNamedLibrary {
            slot,
            name,
            optional,
        } => {
            match search_named::begin_target_library(
                state,
                catalog,
                entry,
                path.clone(),
                *slot,
                name.clone(),
                *optional,
            )? {
                search_named::SearchNamedProgress::Complete => return Ok(completed(false)),
                search_named::SearchNamedProgress::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::SearchNamed { request },
                    ));
                }
            }
        }
        Operation::Exploit => {
            return Ok(match exploit::ExploitRequest::prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Exploit { request }),
                None => completed(false),
            });
        }
        Operation::ChooseGraveyardCardToZone { spec } => {
            return choose_graveyard_return::start(state, catalog, entry, spec);
        }
        Operation::SpellAscend => {
            if catalog.schema_version() < 6 || entry.object.kind != StackKind::Spell {
                return Err(invalid_state("ascend needs an admitted resolving spell"));
            }
            let gained = designations::try_grant_citys_blessing(state, entry.object.controller, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(gained));
        }
        Operation::TemptWithTheRing => {
            let controller = entry.object.controller;
            let mut ring_state = state.take_ring_state(controller);
            let result = tempt::begin_tempt_with_ring(&mut ring_state, state, catalog, entry);
            state.set_ring_state(controller, ring_state);
            return Ok(match result? {
                tempt::TemptProgress::Complete(_) => completed(true),
                tempt::TemptProgress::Pending(request) => {
                    pending_effect(entry, PendingInstruction::RingBearerChoice { request })
                }
            });
        }
        Operation::VentureIntoDungeon => {
            let actor = entry.object.controller;
            if !venture_limits::can_venture(state, catalog, actor)? {
                return Ok(completed(false));
            }
            return Ok(match dungeon::rooms::begin(catalog, state, actor)? {
                dungeon::VentureProgress::Complete(_) => completed(true),
                dungeon::VentureProgress::Pending(request) => {
                    pending_effect(entry, PendingInstruction::VentureRoomChoice { request })
                }
            });
        }
        Operation::TakeInitiative => {
            let applied = events::initiative::take_on_resolution(state, catalog, entry, path)?;
            return Ok(completed(applied));
        }
        Operation::VentureIntoUndercity => {
            let actor = events::initiative::beneficiary(state, catalog, entry)?;
            if !state.player(actor)?.in_game || !venture_limits::can_venture(state, catalog, actor)? {
                return Ok(completed(false));
            }
            let authority = events::initiative::venture_cause(state, catalog, entry)?;
            return Ok(match dungeon::rooms::begin_with_mode(
                catalog, state, actor, dungeon::VentureMode::Undercity, Some(authority),
            )? {
                dungeon::VentureProgress::Complete(_) => completed(true),
                dungeon::VentureProgress::Pending(request) =>
                    pending_effect(entry, PendingInstruction::VentureRoomChoice { request }),
            });
        }
        Operation::CumulativeUpkeepUnits { cost } => {
            return cumulative_upkeep::units::begin(state, catalog, entry, *cost);
        }
        Operation::CumulativeUpkeepAddMana {color} => {
            return cumulative_upkeep::begin_add_mana(state,catalog,entry,*color);
        }
        Operation::CumulativeUpkeepLife { life_per_counter } => {
            return cumulative_upkeep::begin_life(state, catalog, entry, path, *life_per_counter);
        }
        Operation::CumulativeUpkeepObjects { cost_per_counter } => {
            return cumulative_upkeep::begin_objects(state, catalog, entry, path, cost_per_counter);
        }
        Operation::CumulativeUpkeepHybrid { colors } => {
            return cumulative_upkeep::begin_hybrid(state, catalog, entry, *colors);
        }
        Operation::CumulativeUpkeep { cost_per_counter } => {
            return cumulative_upkeep::begin(state, catalog, entry, cost_per_counter);
        }
        Operation::UntapControlledCreaturesOnAttack => {
            let events::TriggerContext::Delayed { event } = entry.trigger_context else {
                return Err(invalid_state("attack untap lacks its registered delayed occurrence"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
                || !matches!(events::event_at(state, event).map(|row| &row.kind),
                    Some(events::EventKind::DelayedTriggerFired {
                        clock: events::DelayClock::SameTurnAttack { turn, attacker },
                        controller, boundary: Some(_), ..
                    }) if *controller == entry.object.controller && attacker == controller
                        && *turn == state.turn_sequence())
            {
                return Err(invalid_state("attack untap differs from its bound declaration"));
            }
            let mut tapped = Vec::new();
            for card in state.battlefield().filter(|card| card.tapped && !card.phased_out) {
                if layers::current_characteristics(state, catalog, card.reference())?.is_some_and(|facts|
                    facts.controller == entry.object.controller && facts.has_type(CardType::Creature))
                {
                    tapped.push(card.reference());
                }
            }
            if tapped.is_empty() { return Ok(completed(false)); }
            let emitted = events::commit_ordinary_taps(state, catalog, &tapped, false,
                events::CommittedTapCause::Effect).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!emitted.is_empty()));
        }
        Operation::ScheduleDelayedTrigger {
            timing,
            ability_id,
            bind_source,
            object_binding,
        } => {
            if spell_gift::skip_return(state, catalog, entry, *timing)? {
                return Ok(completed(false));
            }
            return Ok(completed(
                delayed_schedule::execute_schedule_delayed_trigger(
                    state,
                    catalog,
                    entry,
                    *timing,
                    ability_id,
                    *bind_source,
                    *object_binding,
                )?,
            ));
        }
        Operation::ApplyDelayedReferredObject {
            action: crate::game::artifacts::instruction::DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand
                | crate::game::artifacts::instruction::DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield
                | crate::game::artifacts::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent
                | crate::game::artifacts::instruction::DelayedFixedObjectAction::ReturnSacrificeArrivalToOwnerBattlefield
                | crate::game::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
        } => return start_zone_change(state, catalog, entry, operation, None, path),
        Operation::ApplyDelayedReferredObject { .. }
            if delayed_schedule::is_reanimation_departure(catalog, entry) =>
        {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ApplyDelayedReferredObject { action } => {
            return Ok(completed(
                delayed_schedule::execute_delayed_referred_object_action(
                    state,
                    catalog,
                    entry,
                    *action,
                    path,
                )?,
            ));
        }
        Operation::CounterStackFollowup {
            guard,
            follow_if_uncounterable,
            target,
            body,
            destination,
        } => {
            let dest = match destination {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    counter_followup::CounterDestination::Graveyard
                }
                crate::game::artifacts::instruction::CounterTargetDestination::Exile => {
                    counter_followup::CounterDestination::Exile
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    counter_followup::CounterDestination::OwnerHand
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    counter_followup::CounterDestination::OwnerLibraryTop
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    counter_followup::CounterDestination::OwnerLibraryBottom
                }
            };
            return counter_followup::execute_with_options(
                state,
                catalog,
                entry,
                usize::from(*target),
                body,
                path,
                dest,
                *guard,
                if *follow_if_uncounterable {
                    counter_followup::CounterFollowupPolicy::AlwaysIfTargeted
                } else {
                    counter_followup::CounterFollowupPolicy::OnlyIfCountered
                },
            );
        }
        Operation::GainControl {
            target,
            duration,
            source_bound,
        } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = gain_control::apply_gain_control(
                state,
                &mut journal,
                entry,
                *target,
                *duration,
                *source_bound,
                None,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::GiveControl {
            target: crate::game::artifacts::instruction::ControlTarget::Source,
            recipient: RecipientRef::UniquePlayerMaximum { metric },
            duration: layers::Duration::ZoneObject,
        } => {
            return Ok(completed(gain_control::give_source_to_unique_maximum(
                state, catalog, entry, metric,
            )?));
        }
        Operation::GiveControl {
            target,
            recipient,
            duration,
        } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = gain_control::apply_give_control(
                state,
                &mut journal,
                entry,
                *target,
                recipient,
                *duration,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::GiveOtherControlledPermanents => {
            return gain_control_set::give_other_controlled_permanents(state, catalog, entry);
        }
        Operation::RestoreCreatureControlToOwners => {
            return gain_control_set::restore_to_owners(state, catalog, entry, Some(CardType::Creature), false);
        }
        Operation::RestorePermanentControlToOwners => {
            return gain_control_set::restore_to_owners(state, catalog, entry, None, false);
        }
        Operation::RestoreNontokenPermanentControlToOwners => {
            return gain_control_set::restore_to_owners(state, catalog, entry, None, true);
        }
        Operation::GainControlAnnouncedPermanents => {
            let ability = resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("paid control has no authored spell"))?;
            return gain_control_set::execute_paid_x_control(state, catalog, entry, &ability.target_groups);
        }
        Operation::GainControlAnnouncedCreatures => {
            let ability = resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("announced control has no authored group"))?;
            if matches!(ability.instructions.as_slice(),
                [Operation::GainControlAnnouncedCreatures, Operation::CreateAttachedRoleToken { target: 1, .. }])
            {
                return gain_control_set::execute_role_control(state, catalog, entry, &ability.target_groups);
            }
            return gain_control_set::execute_announced(state, catalog, entry, &ability.target_groups);
        }
        Operation::GainControlSet {
            predicate,
            duration,
            untap,
            haste,
            untap_before_control,
        } => {
            return gain_control_set::execute(
                state,
                catalog,
                entry,
                predicate,
                *duration,
                *untap,
                *haste,
                *untap_before_control,
            );
        }
        Operation::ExchangePermanentControl { left, right } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = gain_control::apply_exchange_permanent_control(
                state,
                &mut journal,
                entry,
                *left,
                *right,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::AddMana {
            color,
            amount,
            retain_until,
            spend_restriction,
            recipient,
        } => {
            let mana_recipient = match recipient {
                None | Some(RecipientRef::Controller) => mana_op::ManaRecipient::Controller,
                Some(RecipientRef::ContextPlayer) => mana_op::ManaRecipient::ContextPlayer,
                Some(_) => {
                    return Err(invalid_state(
                        "add_mana recipient must be controller or context_player",
                    ));
                }
            };
            return mana_op::execute_for_recipient(
                state,
                catalog,
                entry,
                *color,
                amount,
                *retain_until,
                spend_restriction.clone(),
                mana_recipient,
            )
            .map(|outcome| completed(outcome.is_some()));
        }
        Operation::PublicLibraryPiles { .. } => {
            return library_piles::begin(state, catalog, entry, path);
        }
        Operation::DrawTargetOpponentHandSurplus =>
            return choose_option::draw_target_opponent_hand_surplus(state, catalog, entry),
        Operation::ChoosePublicObject { choice: crate::game::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }
            if let Some(progress) = public_object_choice::force_sole_least(state, catalog, entry, operation, path)? =>
        {
            return Ok(progress);
        }
        Operation::ReanimateAfterMill | Operation::BounceForPowerCounters | Operation::ReanimateAttacking | Operation::DrawOpponentHandSurplus
        | Operation::OfferLifeToCounterCast { .. } | Operation::SpareBeforeDestruction { .. }
        | Operation::ChooseControlRecipient { .. } |
        Operation::ChoosePublicObject { .. }
        | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. } => {
            if public_object_choice::is_land_return_or_discard(operation)
                && public_object_choice::slot(state, catalog, entry,
                    crate::game::artifacts::instruction::PublicObjectChoice::ControlledLandToHand)?.is_none()
            {
                let child = path::enter_branch(operation, path,
                    crate::game::artifacts::instruction_path::InstructionBranch::OptionBranch { index:0 })?
                    .ok_or_else(|| invalid_state("Land return lost its required discard alternative"))?;
                return execute_v4_path(state, catalog, entry, child);
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state("choose_option requires artifact schema 6"));
            }
            return Ok(
                match choose_option::ChooseOptionRequest::prepare(
                    state,
                    catalog,
                    entry,
                    path.clone(),
                )? {
                    Some(request) => {
                        pending_effect(entry, PendingInstruction::ChooseOption { request })
                    }
                    None if matches!(operation, Operation::ChoosePublicObject {
                        choice: crate::game::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker,
                    }) => lone_blocker::commit(state, catalog, entry, None)?,
                    None => completed(false),
                },
            );
        }
        Operation::PreventCombatDamageFromTargetPlayersCreatures => {
            return Ok(completed(prevention::apply_target_players_creature_combat(
                state, entry,
            )?));
        }
        Operation::CreateDamagePreventionShield {
            subject,
            mode,
            damage_kind,
            application_group,
            scope,
            aftermath,
        } => {
            return Ok(completed(prevention::apply(
                state,
                catalog,
                entry,
                subject,
                mode,
                *damage_kind,
                application_group.as_deref(),
                scope.as_ref(),
                aftermath.as_ref(),
            )?));
        }
        Operation::CreateDamageRedirection {
            scope,
            destination,
            maximum_damage,
            consume_on_application,
        } => {
            return Ok(completed(prevention::apply_redirection(
                state,
                catalog,
                entry,
                *scope,
                *destination,
                *maximum_damage,
                *consume_on_application,
            )?));
        }
        Operation::ChooseTurnMana { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return choose_mana::begin(state, catalog, entry, count, false, [true; 5]);
        }
        Operation::OfferManaForOpponentsIslands => {
            return Ok(match choose_mana::optional_islands_request(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::ChooseMana { request }),
                None => completed(false),
            });
        }
        Operation::ChooseManaAmount { amount, combination, colors, .. } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return choose_mana::begin(state, catalog, entry, count, *combination, *colors);
        }
        Operation::ChooseMana {
            amount,
            combination,
            colors,
        } => {
            return choose_mana::begin(state, catalog, entry, *amount, *combination, *colors);
        }
        Operation::DoubleControllerCounters => {
            return proliferate::double_controller_counters(state, entry);
        }
        Operation::IncrementTargetCounterKinds { .. } => {
            let target = target.ok_or_else(|| invalid_state("counter-kind increment lost its announced target"))?;
            return proliferate::increment_target_counter_kinds(state, catalog, entry, target);
        }
        Operation::AdjustTargetTimeCountersWithX { add } => {
            let Some(subject) = bindings::legal_target_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            let amount = bindings::paid_announced_x(state, catalog, entry)?;
            if amount == 0 { return Ok(completed(false)); }
            return Ok(completed(commit_counter_legs(state, catalog, entry, vec![events::ResolvedCounterLeg {
                object: subject, counter: CounterKind::Time, amount, cause: cause(entry),
                direction: if *add { events::CounterDirection::Place } else { events::CounterDirection::Remove },
            }])?));
        }
        Operation::AdjustTimeCountersAcrossZones { add, amount } => {
            return time_travel::adjust_all(state, catalog, entry, *add, *amount);
        }
        Operation::TimeTravel => {
            return Ok(match time_travel::TimeTravelChoice::prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::TimeTravel { request }),
                None => completed(false),
            });
        }
        Operation::ReflexiveOwnDeathPowerDamage { .. } => {
            let proposals = death_combat::own_death_damage_proposals(state, catalog, entry)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::ProliferateForCreatureArrivals => {
            if proliferate::remaining_for_creature_arrivals(state, catalog, entry)?.1 == 0 {
                return Ok(completed(false));
            }
            return Ok(match proliferate::ProliferateChoice::prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Proliferate { request }),
                None => completed(false),
            });
        }
        Operation::Proliferate | Operation::ProliferateThenPhaseOut => {
            return Ok(match proliferate::ProliferateChoice::prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Proliferate { request }),
                None => completed(false),
            });
        }
        Operation::UntapControlledCreaturesAfterDungeon => {
            return dungeon::untap::resolve(state, catalog, entry);
        }
        Operation::ChooseUntapLands {
            maximum,
            controller_scope,
        } => {
            return Ok(
                match choose_untap_lands::ChooseUntapLandsChoice::prepare(
                    state,
                    catalog,
                    entry,
                    *maximum,
                    *controller_scope,
                )? {
                    Some(request) => {
                        pending_effect(entry, PendingInstruction::ChooseUntapLands { request })
                    }
                    None => completed(false),
                },
            );
        }
        Operation::RevealColoredHandThenEffect { color, followup } => {
            return match reveal_colored_hand::RevealColoredHandChoice::prepare_or_resolve(
                state,
                catalog,
                entry,
                *color,
                followup.clone(),
            )? {
                Some(request) => {
                    Ok(pending_effect(entry, PendingInstruction::RevealColoredHand { request }))
                }
                None => reveal_colored_hand::execute_followup(
                    state,
                    catalog,
                    entry,
                    entry.object.controller,
                    followup,
                    0,
                ),
            };
        }
        Operation::ReceivedCombatLife { controller_gains } => {
            return player_hit::resolve_received_combat_life(state,catalog,entry,*controller_gains);
        }
        Operation::DrawForSourceDeathCounter { counter } => {
            let count = source_death_counter_amount(state, entry, *counter)?;
            return draws::start(state, catalog, entry, entry.object.controller, count);
        }
        Operation::LoseLifeForSourceDeathCounter { counter } => {
            let amount = source_death_counter_amount(state, entry, *counter)?;
            let lost = events::lose_life(state, catalog, entry.object.controller, amount, None, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(lost.is_some()));
        }
        Operation::GrantUnlimitedHandSizeForGame => {
            let player = entry.object.controller;
            if !state.player(player)?.in_game {return Ok(completed(false));}
            let timestamp = state.next_timestamp()?;
            let parent=cause(entry).or_else(|| entry.is_copy.then(||
                events::journal(state).iter().rev().find(|row| matches!(row.kind,
                    EventKind::Scheduler(scheduler::SchedulerEvent::StackAdded {stack,..}) if stack==entry.id
                )).map(|row|row.id)).flatten())
                .ok_or_else(||invalid_state("hand-size grant lost its resolving source"))?;
            events::emit_caused(state,parent,EventKind::UnlimitedHandSizeGranted {player,timestamp})
                .map_err(|error|effect_error(entry,error))?;
            return Ok(completed(true));
        }
        Operation::DrawBySelfCombatD20 => return token_die::start_draw(state,catalog,entry),
        Operation::DrawAmount { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return draws::start(state, catalog, entry, entry.object.controller, count);
        }
        Operation::DrawEachPlayerAmount { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            for seat in scheduler::apnap_order(state) {
                let progress = draws::start(state, catalog, entry, seat, count)?;
                if !matches!(progress, EffectProgress::Complete(_)) {
                    return Ok(progress);
                }
            }
            return Ok(completed(true));
        }
        Operation::ReanimateDepartedPermanent | Operation::DeathReturnWithCounter { .. } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::Amass { amount, subtype } => {
            return tokens::amass(state, catalog, entry, amount, subtype, path);
        }
        Operation::Populate | Operation::PopulateWithHasteAndCleanup => {
            return tokens::populate(state, catalog, entry, operation, path);
        }
        Operation::CreateTokensForPlayerTotals { token, measure } => {
            let count = tokens::player_total_count(state,entry.object.controller,*measure)?;
            return create_token_for(state,catalog,entry,token,count,None,false,false,None);
        }
        Operation::CreateDeclaredAttackerToken { token, attacking } => {
            return tokens::declared_attack::execute(state, catalog, entry, token, *attacking);
        }
        Operation::CreateAttackingOpponentToken { token } => {
            if entry.is_copy && catalog.token(token).is_some_and(|card| card.subtypes == ["gold"]) {
                return Err(invalid_state("predefined attack token requires its original trigger"));
            }
            let owner = events::occurrences::attacking_opponent_for_token(
                state, catalog, entry.object.controller, entry.trigger_context,
            ).map_err(|error| effect_error(entry, error))?;
            let Some(owner) = owner else { return Ok(completed(false)) };
            let created = tokens::create_with_flags(
                state, catalog, entry, token, owner, 1, false, false, None, false,
            )?;
            return Ok(completed(!created.is_empty()));
        }
        Operation::CreateTokenBySourceCounterThreshold { token, counter, minimum } => {
            return tokens::create_by_source_counter_threshold(state, catalog, entry, token, *counter, *minimum);
        }
        Operation::CreateTokenIfCastSpellAllColors { token } => {
            if !committed_cast_has_all_colors(state, entry)? {
                return Ok(completed(false));
            }
            return Ok(completed(!tokens::create_with_flags(
                state, catalog, entry, token, entry.object.controller, 1, false, false, None, false,
            )?.is_empty()));
        }
        Operation::CreateTokensForDepartureCounters { token } => {
            let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("counter token creation requires a departure event"));
            };
            if entry.object.kind != StackKind::TriggeredAbility
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("counter token creation lost its trigger receipt"));
            }
            let receipt = events::departure(state, subject)
                .filter(|receipt| receipt.before.origin == Zone::Battlefield && (
                    receipt.event == event || (receipt.destination == Zone::Outside
                        && matches!(receipt.cause, events::departures::DepartureCause::EliminatedOwner { .. })
                        && events::event_at(state, event).is_some_and(|row|
                            row.cause == Some(receipt.event) && matches!(&row.kind,
                                events::EventKind::ZoneChanged {
                                    from: Some(prior), origin: Zone::Battlefield, destination: Zone::Outside, ..
                                } if *prior == subject)))
                ))
                .ok_or_else(|| invalid_state("counter token creation lost its departure receipt"))?;
            let count = receipt.counters_before()
                .and_then(|counters| counters.get(CounterKind::PlusOnePlusOne.name()))
                .copied().filter(|&n| n > 0)
                .ok_or_else(|| invalid_state("counter token creation lost its +1/+1 count"))?;
            return create_token_for(state, catalog, entry, token, count, None, false, false, None);
        }
        Operation::CreatePromisedToken { token } => {
            if entry.object.kind == StackKind::Spell {
                return spell_gift::deliver(state, catalog, entry, token);
            }
            let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("promised token lacks its entry occurrence"));
            };
            if entry.object.source != Some(subject)
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("promised token changed the entering object"));
            }
            let Some(events::EventKind::ZoneChanged {
                to: Some(entered), origin: Zone::Stack, destination: Zone::Battlefield,
                details: Some(details), ..
            }) = events::event_at(state, event).map(|row| &row.kind) else {
                return Err(invalid_state("promised token lost its committed entry"));
            };
            let Some((_, seat)) = details.promised_gift.filter(|_| *entered == subject) else {
                return Err(invalid_state("promised token lacks the selected opponent"));
            };
            if !state.player(seat).map_err(invalid_state)?.in_game {
                return Ok(completed(false));
            }
            return Ok(completed(!tokens::create(state, catalog, entry, token, seat, 1, false)?.is_empty()));
        }
        Operation::InvestigateSequential { clue_token, count } => {
            return tokens::investigate_sequential(state, catalog, entry, clue_token, count);
        }
        operation @ (Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters) => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 701.31a: if this permanent is already monstrous, nothing happens.
            if state.is_monstrous(source) {
                return Ok(completed(false));
            }
            let amount = match operation {
                Operation::Monstrosity { amount } => *amount,
                _ => counter_placement::controlled_creature_counter_total(state, catalog, entry)?,
            };
            if amount > 0 {
                place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, amount)?;
            }
            state
                .commit_permanent_status_change(
                    source,
                    layers::PermanentStatusChange::BecomeMonstrous(amount),
                )
                .map_err(|error| effect_error(entry, error))?;
            events::publish_became_monstrous(state, catalog, source, amount)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::Renown { amount } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 702.112a: if this permanent is already renowned, nothing happens.
            if state.is_renowned(source) {
                return Ok(completed(false));
            }
            if *amount > 0 {
                place_counters(state, catalog, entry, source, CounterKind::PlusOnePlusOne, *amount)?;
            }
            state
                .commit_permanent_status_change(
                    source,
                    layers::PermanentStatusChange::BecomeRenowned,
                )
                .map_err(|error| effect_error(entry, error))?;
            events::publish_renown(state, catalog, source, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::BecomeSaddled => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            // CR 702.171a / 702.171b: permanent becomes saddled until end of turn.
            state
                .commit_permanent_status_change(
                    source,
                    layers::PermanentStatusChange::BecomeSaddled,
                )
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::PhaseOutEquippedCreature => {
            let (_, captured) = events::occurrences::equipped_phasing_activation(state, entry)
                .ok_or_else(|| invalid_state("equipped phasing lacks its sealed attachment snapshot"))?;
            let source = entry.object.source.ok_or_else(|| invalid_state("equipped phasing lost its source"))?;
            let subject = if state.object(source).is_ok() {
                if !layers::current_characteristics(state, catalog, source)?
                    .is_some_and(|facts| facts.zone == Zone::Battlefield
                        && facts.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case("equipment")))
                {
                    return Ok(completed(false));
                }
                attached_permanent::resolve_attached_permanent(
                    state, catalog, source, &[CardType::Creature], None,
                )?
            } else {
                match captured {
                    Some(object) if state.object(object)
                        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                        && layers::current_characteristics(state, catalog, object)?
                            .is_some_and(|facts| facts.has_type(CardType::Creature)) => Some(object),
                    _ => None,
                }
            };
            let Some(object) = subject else { return Ok(completed(false)); };
            let event = events::commit_effect_phase_out(state, catalog, entry, &[object], layers::PhaseReturn::Untap)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutTargetWhileSourceControlled => {
            let Some(object) = bindings::legal_target_object(state, catalog, entry, 0)? else {
                return Ok(completed(false));
            };
            let source = entry.object.source.ok_or_else(|| invalid_state("Saga phasing lost its source"))?;
            let phase_anchor = if let Some(occurrence) = entry.trigger_occurrence {
                if !events::event_at(state, occurrence.cause).is_some_and(|event| matches!(
                    &event.kind, events::EventKind::CounterPlaced { subject, counter, .. }
                    if *subject == source && counter == "lore"
                )) {
                    return Err(invalid_state("Saga phasing lacks its verified source lore event"));
                }
                occurrence.cause
            } else {
                events::occurrences::copied_phase_trigger_event(state, entry)
                    .ok_or_else(|| invalid_state("Saga phasing lacks its chapter occurrence or copy announcement"))?
            };
            let controller = entry.object.controller;
            let source_control_continued = bindings::live_battlefield_source(state, entry) == Some(source)
                && state.object(source).is_ok_and(|card| card.controller == controller)
                && !events::journal(state).iter().rev().take_while(|event| event.id.0 > phase_anchor.0)
                    .any(|event| match &event.kind {
                        events::EventKind::ControlChanged { permanent, .. } => *permanent == source,
                        events::EventKind::PermanentPhased { phased_out, .. } => phased_out.contains(&source),
                        _ => false,
                    });
            let duration = if source_control_continued {
                let continuity = state.start_source_continuity(source)
                    .map_err(|error| effect_error(entry, error))?.snapshot();
                layers::PhaseReturn::WhileSourceControlled { source, controller, continuity }
            } else {
                layers::PhaseReturn::Untap
            };
            let event = events::commit_effect_phase_out(state, catalog, entry, &[object], duration)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::UntapAndHoldCreaturesWithTimeCounters => {
            let mut creatures = Vec::new();
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let object = card.reference();
                if layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    creatures.push(object);
                }
            }
            let prior_events = events::journal(state).len();
            events::commit_ordinary_taps(
                state, catalog, &creatures, false, events::CommittedTapCause::Effect,
            ).map_err(|error| effect_error(entry, error))?;
            let Some(source) = entry.object.source.filter(|&object| {
                state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield)
            }) else {
                return Ok(completed(events::journal(state).len() != prior_events));
            };
            let Some(phase_event) = events::commit_effect_phase_out(
                state, catalog, entry, &creatures,
                layers::PhaseReturn::UntilSourceLeaves { source, tapped: false },
            ).map_err(|error| effect_error(entry, error))? else {
                return Ok(completed(events::journal(state).len() != prior_events));
            };
            let Some(events::EventKind::PermanentPhased { phased_out, .. }) =
                events::event_at(state, phase_event).map(|event| &event.kind)
            else {
                return Err(invalid_state("counted creature phasing lost its committed event"));
            };
            let counted = creatures.iter().filter(|object| phased_out.contains(object)).count();
            let count = u32::try_from(counted).map_err(|_| invalid_state("creature phase count exceeds counter bounds"))?;
            if count != 0 && bindings::live_battlefield_source(state, entry) == Some(source) {
                place_counters(state, catalog, entry, source, CounterKind::Time, count)?;
            }
            return Ok(completed(true));
        }
        Operation::PhaseOutControlledLands => {
            let mut roots = Vec::new();
            for card in state.battlefield().filter(|card| {
                card.controller == entry.object.controller && !card.phased_out
            }) {
                let object = card.reference();
                if layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Land))
                {
                    roots.push(object);
                }
            }
            let event = events::commit_effect_phase_out(
                state, catalog, entry, &roots, layers::PhaseReturn::Untap,
            ).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutTargets {} => {
            if single_declared_target_group_len(entry)? != Some(entry.object.targets.len()) {
                return Err(invalid_state("phase-out lost its declared target group"));
            }
            let domains = instruction_target_bindings(catalog, resolution_ability(catalog, entry)?, entry)?;
            let context = bindings::target_context(entry);
            let mut roots = Vec::new();
            for (requirement, target) in domains.into_iter().zip(&entry.object.targets) {
                if actions::target_is_legal(state, catalog, context, requirement, target)? {
                    roots.push(object_operand(Some(*target))?);
                }
            }
            if roots.is_empty() {
                return Ok(completed(false));
            }
            let event = events::commit_effect_phase_out(
                state, catalog, entry, &roots, crate::game::layers::PhaseReturn::Untap,
            ).map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::PhaseOutPermanent { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let object = object_operand(Some(bound))?;
            if !state
                .object(object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let event = events::commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[object],
                crate::game::layers::PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::LoseLifeForTargetSpellManaValue => {
            let Some(Target::Stack { stack }) = target else { return Ok(completed(false)); };
            let Some(spell) = scheduler::stack(state).iter().find(|s| s.id == stack && s.object.kind == StackKind::Spell)
                else { return Ok(completed(false)); };
            let source = spell.object.source.ok_or_else(|| invalid_state("Target spell lacks a source"))?;
            let base = layers::current_characteristics(state, catalog, source)?
                .and_then(|facts| facts.mana_value)
                .ok_or_else(|| invalid_state("Target spell lacks a mana value"))?;
            let x = spell.paid_cost.as_ref().and_then(|paid| paid.declaration.announced_x).unwrap_or(0);
            let extra = spell.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .and_then(|a| a.costs.as_ref()).and_then(|c| c.extended_mana.as_ref())
                .map(|cost| cost.checked_total_x_mana(x)).transpose()?.unwrap_or(0);
            let amount = base.checked_add(extra).ok_or_else(|| invalid_state("Stack mana value overflow"))?;
            let event = events::lose_life(state, catalog, entry.object.controller, amount, None, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::CounterOpponentsStackAbilities => {
            return Ok(completed(scheduler::counter_opponents_stack_abilities(state, catalog, entry)?));
        }
        Operation::ExileAnnouncedSpells | Operation::ExileOtherSpellsThenCounterAbilities => {
            return Ok(completed(scheduler::exile_stack_spells(state, catalog, entry, operation)?));
        }
        Operation::RedirectStackTargetToSource { optional } => {
            let Some(Target::Stack { stack }) = bindings::current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            let Some(request) = copy_retarget::CopyRetargetRequest::prepare_source_redirect(
                state, catalog, entry, stack, *optional,
            )? else { return Ok(completed(false)); };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::ChooseNewStackTargets => {
            let Some(Target::Stack { stack }) = bindings::current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            let Some(request) = copy_retarget::CopyRetargetRequest::prepare_original(
                state, catalog, entry, stack,
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::ChangeSingleSpellTarget | Operation::ChangeSingleStackTarget => {
            let Some(Target::Stack { stack }) = target else {
                return Ok(completed(false));
            };
            let Some(request) = copy_retarget::CopyRetargetRequest::mandatory(
                state, catalog, entry, stack, matches!(operation, Operation::ChangeSingleStackTarget),
            )? else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(entry, PendingInstruction::CopyRetarget { request }));
        }
        Operation::CopyStackItem {
            source,
            target_mode,
        } => {
            let Some(original_id) = copy_retarget::original_for_copy(state, entry, source)? else {
                return Ok(completed(false));
            };
            let Some(has_targets) = scheduler::stack(state)
                .iter()
                .find(|e| e.id == original_id)
                .map(|e| !e.object.targets.is_empty())
            else {
                return Ok(completed(false));
            };
            if *target_mode == StackCopyTargetMode::Retarget
                && has_targets
                && let Some(request) =
                    copy_retarget::CopyRetargetRequest::prepare(state, catalog, entry, original_id)?
            {
                return Ok(pending_effect(
                    entry,
                    PendingInstruction::CopyRetarget { request },
                ));
            }
            let copied = scheduler::copy_stack_item_during_resolution(
                catalog, state, entry, original_id, None,
            )?;
            return Ok(completed(copied.is_some()));
        }
        Operation::GoadCreatures { scope } => {
            return goad::execute_creature_set(state, catalog, entry, *scope);
        }
        Operation::GoadAttackTargets => {
            let count = single_declared_target_group_len(entry)?
                .ok_or_else(||invalid_state("goad requires one declared attack group"))?;
            let mut subjects = Vec::new();
            for index in 0..count {
                if let Some(subject) = bindings::legal_target_object(state, catalog, entry, index)? {
                    subjects.push(subject);
                }
            }
            let result = goad::execute_goad_many(state,catalog,entry,&subjects,false)?;
            return Ok(completed(!result.goaded.is_empty()));
        }
        Operation::Goad {
            target,
            rest_of_game,
        } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            return crate::game::effects::goad::execute_goad(
                state,
                catalog,
                entry,
                permanent,
                *rest_of_game,
            );
        }
        Operation::DetainOpponentsNonlands { maximum_mana_value } => {
            return goad::detain_opposing_nonlands(state, catalog, entry, *maximum_mana_value);
        }
        Operation::Detain { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let detainer = entry.object.controller;
            let player = state
                .player(detainer)
                .map_err(|error| effect_error(entry, error))?;
            if !player.in_game {
                return Ok(completed(false));
            }
            let expires_at_turn = player
                .turns_begun
                .checked_add(1)
                .ok_or_else(|| invalid_state("detain expiration turn"))?;
            let created = cause(entry);
            if state.detain_designations.iter().any(|existing| {
                existing.permanent == permanent
                    && existing.detainer == detainer
                    && existing.expires_at_turn == expires_at_turn
            }) {
                return Ok(completed(true));
            }
            state
                .detain_designations
                .push(crate::game::effects::goad::DetainDesignation {
                    permanent,
                    detainer,
                    expires_at_turn,
                    created,
                });
            return Ok(completed(true));
        }
        Operation::Suspect { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            state
                .object_mut(permanent)
                .map_err(|error| effect_error(entry, error))?
                .set_suspected(true);
            return Ok(completed(true));
        }
        Operation::Discover { amount, .. } => {
            return discover::execute_discover(state, catalog, entry, amount, path);
        }
        Operation::ReturnOwnCommanderToHand => {
            return own_commander::execute_return_own_commander_to_hand(
                state, catalog, entry, path,
            );
        }
        Operation::DrawAndLoseLifeByOwnedCommanderManaValue => {
            return own_commander::execute_owned_commander_mv_draw_lose_life(
                state, catalog, entry, path,
            );
        }
        Operation::ManifestTopWithCounters { amount } => {
            let actor = entry.object.controller;
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            let Some(result) = manifest::execute_manifest_top(state, catalog, actor, actor, cause(entry))?
                else { return Ok(completed(false)); };
            if count > 0 {
                let prepared = events::prepare_resolved_counters_with_actor(
                    state, vec![events::ResolvedCounterLeg {
                        object: result.arrival,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Place,
                        amount: count,
                        cause: Some(result.manifest_event),
                    }], Some(actor),
                ).map_err(|error| effect_error(entry, error))?;
                events::commit_counters_with_catalog(state, catalog, prepared)
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ManifestTopTwo | Operation::CloakTop => {
            use crate::game::state::FaceDownForm;
            let actor = entry.object.controller;
            let (count,form) = if matches!(operation,Operation::ManifestTopTwo) {
                (2,FaceDownForm::Manifest)
            } else { (1,FaceDownForm::Cloak) };
            let mut changed=false;
            for _ in 0..count {
                let Some(card) = state.top_of_library(actor) else { break };
                events::enter_face_down(state,catalog,actor,card,form,cause(entry))?;
                changed=true;
            }
            return Ok(completed(changed));
        }
        Operation::ManifestHand | Operation::CloakTopFiveChooseTwo => {
            let actor = entry.object.controller;
            let scope = if matches!(operation,Operation::ManifestHand) {
                PrivateZoneScope::Hand
            } else { PrivateZoneScope::LibraryTop { requested:5 } };
            let domain = state.inspect_private_domain(actor,actor,scope)?;
            if domain.subjects().is_empty() { return Ok(completed(false)); }
            if let PrivateZoneScope::LibraryTop { requested } = scope {
                state.begin_scry_knowledge(actor,requested,domain.subjects())?;
            }
            return Ok(pending_effect(entry,PendingInstruction::FaceDownChoice { actor,path:path.clone(),domain }));
        }
        Operation::ManifestTop => {
            let res = crate::game::effects::manifest::execute_manifest_top(
                state,
                catalog,
                entry.object.controller,
                entry.object.controller,
                cause(entry),
            )?;
            return Ok(completed(res.is_some()));
        }
        Operation::ManifestTopAttachSourceAsAura => {
            let changed = crate::game::effects::manifest::execute_manifest_top_attach_source_as_aura(
                state,
                catalog,
                entry.object.source,
                entry.object.controller,
                cause(entry),
            )?;
            return Ok(completed(changed));
        }
        Operation::ManifestForTargetController { dread: false } => {
            let Some(actor) = manifest::target_controller(state, catalog, entry)? else { return Ok(completed(false)); };
            let result = manifest::execute_manifest_top(state, catalog, actor, actor, cause(entry))?;
            return Ok(completed(result.is_some()));
        }
        Operation::ManifestDread | Operation::ManifestDreadAttachSource
        | Operation::ManifestDreadWithCounters { .. } | Operation::ManifestForTargetController { dread: true } => {
            let actor = if matches!(operation, Operation::ManifestForTargetController { .. }) {
                let Some(actor) = manifest::target_controller(state, catalog, entry)? else { return Ok(completed(false)); };
                actor
            } else { entry.object.controller };
            if !state.player(actor).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let domain = state
                .inspect_private_domain(
                    actor,
                    actor,
                    PrivateZoneScope::LibraryTop { requested: 2 },
                )
                .map_err(|error| effect_error(entry, error))?;
            match domain.subjects().len() {
                0 => return Ok(completed(false)),
                1 => {
                    let res = manifest::execute_manifest_dread(
                        state, catalog, actor, &domain, domain.subjects().first().copied(), cause(entry),
                    )?.manifested;
                    if matches!(operation, Operation::ManifestDreadAttachSource)
                        && let Some(result) = res
                        && bindings::live_battlefield_source(state, entry).is_some()
                    {
                        modifiers::attach_source(state, catalog, entry, result.arrival)?;
                    }
                    if let (Operation::ManifestDreadWithCounters { count }, Some(result)) = (operation, res) {
                        manifest::place_manifest_result_counters(state, catalog, actor, result, *count)?;
                    }
                    return Ok(completed(res.is_some()));
                }
                2 => {
                    state
                        .begin_scry_knowledge(actor, 2, domain.subjects())
                        .map_err(|error| effect_error(entry, error))?;
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::ManifestDread {
                            actor,
                            path: path.clone(),
                            domain,
                        },
                    ));
                }
                _ => {
                    return Err(invalid_state(
                        "manifest dread top-2 library domain exceeded 2 cards",
                    ));
                }
            }
        }
        Operation::KinshipReveal { .. } => {
            return crate::game::effects::kinship::execute_kinship_reveal(
                state,
                catalog,
                entry,
                operation,
                path,
            );
        }
        Operation::Connive {
            card,
            player,
            count,
        } => {
            if *count == 0 {
                return Ok(completed(false));
            }
            let Some((permanent, actor)) = resolve_connive_operands(state, entry, card, player)?
            else {
                return Ok(completed(false));
            };
            let count = if *card == ConniveCardRef::EquippedCombatDealer {
                connive::equipped_subject(state, entry)?.1
            } else { *count };
            let op_cause = cause(entry);
            let mut drew_any = false;
            for _ in 0..count {
                let draft = match events::prepare_draw_one(state, catalog, actor, op_cause)
                    .map_err(|error| effect_error(entry, error))?
                {
                    events::DrawProgress::Prohibited => break,
                    events::DrawProgress::Empty => None,
                    events::DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                    events::DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
                        return Err(invalid_state(
                            "connive draw requires a pending replacement choice",
                        ));
                    }
                };
                match events::commit_draw_one(
                    state,
                    catalog,
                    actor,
                    events::DrawMode::DuringPlay,
                    draft,
                )
                .map_err(|error| effect_error(entry, error))?
                {
                    events::DrawResult::Drawn { .. } => {
                        drew_any = true;
                    }
                    events::DrawResult::Prohibited | events::DrawResult::Empty => break,
                    events::DrawResult::Replaced { .. } | events::DrawResult::ExiledForTurn => {}
                }
            }
            let domain = state
                .inspect_private_domain(actor, actor, PrivateZoneScope::Hand)
                .map_err(|error| effect_error(entry, error))?;
            if domain.subjects().is_empty() {
                connive::publish(state, catalog, entry, permanent, actor)?;
                return Ok(completed(drew_any));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::Connive {
                    actor,
                    permanent,
                    count,
                    path: path.clone(),
                    domain,
                },
            ));
        }
        Operation::PlaceSourceDepartureCounters { death_only, .. } => {
            return place_source_death_counters(state, catalog, entry, object_operand(target)?, *death_only);
        }
        Operation::OfferModularCounterTransfer { target } => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let count = modular_source_plus_one_counters(state, source);
            if count == 0 {
                return Ok(completed(false));
            }
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let destination = object_operand(Some(bound))?;
            if !is_live_battlefield_artifact_creature(state, catalog, entry, destination)? {
                return Ok(completed(false));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::ModularTransfer {
                    actor: entry.object.controller,
                    source,
                    target: *target,
                    count,
                },
            ));
        }
        Operation::OfferGraftCounterMovement => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            if !live_graft_source_has_plus_one_counter(state, source) {
                return Ok(completed(false));
            }
            let Some(destination) = resolve_live_event_object(
                state,
                entry,
                EventObjectRef::EntryObject,
                "offer_graft_counter_movement",
            )?
            else {
                return Ok(completed(false));
            };
            if destination == source || !is_live_battlefield_object(state, destination) {
                return Ok(completed(false));
            }
            return Ok(pending_effect(
                entry,
                PendingInstruction::GraftTransfer {
                    actor: entry.object.controller,
                    source,
                    destination,
                },
            ));
        }
        Operation::ChooseMyriadTokenDestinations { .. } => {
            return tokens::execute_choose_myriad_token_destinations(state, catalog, entry);
        }
        Operation::EncoreTokens => {
            return tokens::encore::execute_encore_tokens(state, catalog, entry);
        }
        Operation::Extort => {
            let controller = entry.object.controller;
            if !state.player(controller).is_ok_and(|player| player.in_game) {
                return Ok(completed(false));
            }
            let price = ManaCost {
                generic: 1,
                colored: [0; 6],
            };
            let request = optional::prepare_optional_hybrid_wb_mana(entry, controller, &price)?;
            return Ok(pending_effect(entry, PendingInstruction::Extort { request }));
        }
        Operation::RecycleGraveyardsIntoLibraries {
            players,
            include_hand,
            include_source,
            nonland_only,
            return_owned_commanders,
            placement,
        } => {
            return zone_results::execute_recycle_graveyards_into_libraries(
                state,
                catalog,
                entry,
                players,
                *include_hand,
                *include_source,
                *nonland_only,
                *return_owned_commanders,
                *placement,
            );
        }
        Operation::ReturnRandomGraveyardCards {
            count,
            subject,
            subtype,
            creature_to_battlefield,
        } => {
            return return_random_gy::execute(
                state,
                catalog,
                entry,
                *count,
                *subject,
                subtype.as_deref(),
                *creature_to_battlefield,
            );
        }
        Operation::PrepareTarget { target } => {
            let Some(object) = bindings::legal_bound_object(state, catalog, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let changed = state.prepare_target_if_eligible(catalog, object)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::PrepareSource => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            if !state
                .object(source)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let changed = state.commit_prepared(catalog, source)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::GainClassLevel { level } => {
            let Some(source) = entry.object.source else {
                return Ok(completed(false));
            };
            let Some(current) = state
                .object(source)
                .ok()
                .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                .map(|card| card.permanent_statuses().class_level)
            else {
                return Ok(completed(false));
            };
            let current_level = current.unwrap_or(1);
            if current_level.checked_add(1) != Some(*level) {
                return Err(invalid_state(
                    "class level must advance by exactly 1 from current level",
                ));
            }
            state
                .commit_permanent_status_change(
                    source,
                    layers::PermanentStatusChange::SetClassLevel {
                        expected: current,
                        level: *level,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            events::publish_class_level_changed(state, catalog, source, *level)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        // A singleton is a fixed setting. Do not issue a choice or priority window.
        Operation::SetTargetBasicLandType { basic, duration, .. } => {
            if matches!(duration, layers::Duration::UntilSourceLeaves | layers::Duration::UntilSourceBattlefieldExit) {
                let Some(source) = entry.object.source else { return Ok(completed(false)); };
                let target = object_operand(target)?;
                return Ok(completed(layers::set_basic_land_type_while_bound(
                    state, catalog, target, source, *basic, *duration == layers::Duration::UntilSourceLeaves,
                )?));
            }
            return Ok(completed(layers::set_basic_land_type_for_duration(
                state,catalog,&[object_operand(target)?],*basic,*duration,
            )?));
        }
        Operation::ChooseBasicLandType {
            choices,
            targets: super::artifacts::instruction::BasicLandTypeTargetSet::Target0,
        } if choices.len() == 1 => {
            let Some(Target::Object { object }) = bindings::current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            if !layers::current_characteristics(state, catalog, object)?
                .is_some_and(|facts| facts.has_type(CardType::Land))
            {
                return Ok(completed(false));
            }
            return Ok(completed(layers::set_basic_land_type_until_end_of_turn(
                state, catalog, &[object], choices[0],
            )?));
        }
        Operation::ChooseBasicLandType { .. } => {
            return match basic_land_type::Request::begin(state, catalog, entry, path.clone())? {
                Some(request) => Ok(pending_effect(
                    entry,
                    PendingInstruction::BasicLandType { request },
                )),
                None => Ok(completed(false)),
            };
        }
        Operation::ChooseCreatureType {
            excluded: _,
            effect,
        } => {
            return match effect {
                super::artifacts::CreatureTypeChoiceEffect::SetSubtypes { .. }
                | super::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { .. } => {
                    match creature_type::Request::begin(state, catalog, entry, path.clone())? {
                        Some(request) => Ok(pending_effect(
                            entry,
                            PendingInstruction::CreatureType { request },
                        )),
                        None => Ok(completed(false)),
                    }
                }
                super::artifacts::CreatureTypeChoiceEffect::ModifyMatching { .. } => {
                    Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "choose_creature_type modify_matching payload executor not yet wired",
                    ))
                }
                super::artifacts::CreatureTypeChoiceEffect::Destroy { .. } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type destroy payload executor requires resumable destruction continuation",
                )),
                super::artifacts::CreatureTypeChoiceEffect::Result {
                    kind: super::artifacts::ChosenCreatureTypeResult::ControlledCreatureTreasure,
                    ..
                } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type controlled_creature_treasure (Orcrist, Goblin-cleaver) is excluded from admission and lacks token-batch executor",
                )),
                super::artifacts::CreatureTypeChoiceEffect::Result { .. } => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type result payload executor not yet wired",
                )),
                super::artifacts::CreatureTypeChoiceEffect::ApnapGraveyardReturn => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "choose_creature_type apnap_graveyard_return requires public choice event journal in events.rs",
                )),
            };
        }
        Operation::AddCountersToTargets {
            targets,
            kind,
            count,
            up_to,
            support_source_context,
            announced_target_count,
        } => {
            let amount = match count {
                crate::game::artifacts::instruction::MultiTargetCounterAmount::Fixed(n) => *n,
                crate::game::artifacts::instruction::MultiTargetCounterAmount::AnnouncedX => {
                    amounts::magnitude(
                        state,
                        catalog,
                        entry,
                        &AmountExpr::Captured(
                            crate::game::artifacts::quantity::BoundAmountRef::AnnouncedX,
                        ),
                    )?
                }
                crate::game::artifacts::instruction::MultiTargetCounterAmount::SplitTwo => {
                    if targets.as_slice() != [0, 1] || *announced_target_count
                        || support_source_context.is_some() || *kind != CounterKind::PlusOnePlusOne
                    {
                        return Err(invalid_state("invalid split-two counter target slots"));
                    }
                    let declared = single_declared_target_group_len(entry)?;
                    let original = declared.unwrap_or(entry.object.targets.len());
                    split_two_counter_share(original, declared.is_some() && *up_to == Some(2))?
                }
            };
            if amount == 0 {
                return Ok(completed(false));
            }
            let exclude_source = *support_source_context
                == Some(crate::game::artifacts::instruction::SupportSourceContext::Permanent);
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let single_group_len = single_declared_target_group_len(entry)?;
            let requirements = if single_group_len.is_some() {
                Some(instruction_target_bindings(catalog, resolution_ability(catalog, entry)?, entry)?)
            } else {
                None
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut legs = Vec::new();
            for slot_index in slots {
                if (up_to.is_some() && entry.object.targets.get(slot_index).is_none())
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    continue;
                }
                let Some(bound) = bindings::current_bound_target(state, entry, slot_index)? else {
                    continue;
                };
                if let Some(domains) = &requirements {
                    let requirement = domains.get(slot_index)
                        .ok_or_else(|| invalid_state("lost counter target requirement"))?;
                    if !actions::target_is_legal(
                        state, catalog, bindings::target_context(entry), requirement, &bound,
                    )? {
                        continue;
                    }
                }
                if *announced_target_count && targets.is_empty()
                    && matches!(count, crate::game::artifacts::instruction::MultiTargetCounterAmount::Fixed(1))
                    && bindings::legal_target_object(state, catalog, entry, slot_index)?.is_none()
                {
                    continue;
                }
                let obj = object_operand(Some(bound))?;
                if exclude_source && entry.object.source == Some(obj) {
                    continue;
                }
                if !state
                    .object(obj)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                {
                    continue;
                }
                if !seen.insert(obj) {
                    continue;
                }
                legs.push(events::ResolvedCounterLeg {
                    object: obj,
                    counter: *kind,
                    direction: events::CounterDirection::Place,
                    amount,
                    cause: None,
                });
            }
            return Ok(completed(commit_counter_legs(state, catalog, entry, legs)?));
        }
        Operation::PlaceCounterKindsOnAnnouncedGroups { kinds } => {
            return counter_placement::place_kinds_on_announced_groups(state, catalog, entry, kinds);
        }
        Operation::ApplyCreatureClause { group, action } => {
            let ability = resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("missing creature clause ability"))?;
            let domain = ability.target_groups.get(usize::from(*group))
                .filter(|domain| domain.id.0 == *group)
                .ok_or_else(|| invalid_state("missing creature clause target group"))?;
            return counter_placement::apply_creature_clause(state, catalog, entry, domain, *action);
        }
        Operation::CounterContextStack { destination } => {
            let events::TriggerContext::Cast { spell, .. } = entry.trigger_context else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "counter_context_stack requires TriggerContext::Cast or StackId binding",
                ));
            };
            let Some(stack_id) = scheduler::stack(state)
                .iter()
                .find(|item| {
                    item.object.kind == StackKind::Spell && item.object.source == Some(spell)
                })
                .map(|item| item.id)
            else {
                return Ok(completed(false));
            };
            let dest = match destination {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    counter_followup::CounterDestination::Graveyard
                }
                crate::game::artifacts::instruction::CounterTargetDestination::Exile => {
                    counter_followup::CounterDestination::Exile
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    counter_followup::CounterDestination::OwnerHand
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    counter_followup::CounterDestination::OwnerLibraryTop
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    counter_followup::CounterDestination::OwnerLibraryBottom
                }
            };
            let outcome = counter_followup::counter_context_target_with_destination(
                catalog, state, entry, stack_id, dest,
            )?;
            let countered = matches!(outcome, counter_followup::CounterOutcome::Countered { .. });
            match outcome {
                counter_followup::CounterOutcome::Countered { snapshot, .. }
                | counter_followup::CounterOutcome::Uncounterable { snapshot } => {
                    counter_followup::record_snapshot(state, entry.id, snapshot)?;
                }
                counter_followup::CounterOutcome::Missing => {}
            }
            return Ok(completed(countered));
        }
        Operation::SuspectSourceAttachment => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(host) =
                attached_permanent::resolve_attached_permanent(state, catalog, source, &[], None)?
            else {
                return Ok(completed(false));
            };
            state
                .object_mut(host)
                .map_err(|error| effect_error(entry, error))?
                .set_suspected(true);
            return Ok(completed(true));
        }
        Operation::SuspectSource => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            state
                .object_mut(source)
                .map_err(|error| effect_error(entry, error))?
                .set_suspected(true);
            return Ok(completed(true));
        }
        Operation::ClearSuspected { predicate } => {
            let targets: Vec<ObjectRef> = match predicate {
                Some(pred) => {
                    layers::select_battlefield(state, catalog, pred, match_context(entry))?
                }
                None => state
                    .battlefield()
                    .filter(|card| !card.phased_out && card.is_suspected())
                    .map(|card| card.reference())
                    .collect(),
            };
            let mut changed = false;
            for permanent in targets {
                if state
                    .object(permanent)
                    .is_ok_and(|card| card.is_suspected())
                {
                    state
                        .object_mut(permanent)
                        .map_err(|error| effect_error(entry, error))?
                        .set_suspected(false);
                    changed = true;
                }
            }
            return Ok(completed(changed));
        }
        Operation::PlaceScaledCountersOnThreeCreatures => {
            return counter_placement::place_scaled_counters(state, catalog, entry);
        }
        Operation::PlaceCounterGroups { placements } => {
            let ability = resolution_ability(catalog,entry)?
                .ok_or_else(|| invalid_state("paired counters lost their ability"))?;
            let [first,second] = ability.target_groups.as_slice() else {
                return Err(invalid_state("paired counters lost a group"));
            };
            let mut bound = Vec::new();
            for (group, &(kind,count)) in [first,second].into_iter().zip(placements) {
                for target in bindings::bound_target_group(entry,group.id.0)? {
                    if actions::target_is_legal(state,catalog,bindings::target_context(entry),&group.requirement,target)? {
                        bound.push((object_operand(Some(*target))?, kind, count));
                    }
                }
            }
            // Lock legality once. Placement instructions are distinct events,
            // including when the same permanent was chosen for both.
            let mut changed = false;
            for (object,kind,count) in bound {
                changed |= commit_counter_legs(state,catalog,entry,vec![events::ResolvedCounterLeg {
                    object, counter:kind, direction:events::CounterDirection::Place, amount:count,cause:cause(entry),
                }])?;
            }
            return Ok(completed(changed));
        }
        Operation::Endure { amount: _ } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "endure requires interactive counter-or-spirit-token choice",
            ));
        }
        Operation::ReanimateWithFollowup { .. }
        | Operation::ReanimateControllerGraveyardTop { .. } => {
            return start_zone_change(state, catalog, entry, operation, target, path);
        }
        Operation::ReanimateContextCardLki { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ReanimateAttachmentDeparture { .. } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ProhibitDamageGroupBlocking => {
            let ability = resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("damage group lost its spell"))?;
            let [group] = ability.target_groups.as_slice() else {
                return Err(invalid_state("damage group lost its target declaration"));
            };
            let mut survivors = Vec::new();
            for target in bindings::bound_target_group(entry, group.id.0)? {
                if actions::target_is_legal(state, catalog, bindings::target_context(entry),
                    &group.requirement, target)?
                {
                    survivors.push(object_operand(Some(*target))?);
                }
            }
            for &object in &survivors {
                layers::add_declaration_restriction_until_end_of_turn(state, catalog, object,
                    crate::game::combat::declaration_rules::DeclarationRestriction::CantBlock)?;
            }
            return Ok(completed(!survivors.is_empty()));
        }
        Operation::LockControllerLifeTotalUntilEndOfTurn => {
            if !state.player(entry.object.controller)?.in_game {
                return Ok(completed(false));
            }
            events::lock_life_total_this_turn(state, entry.object.controller);
            return Ok(completed(true));
        }
        Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only } => {
            events::prohibit_life_gain_this_turn(state, entry.object.controller, *opponents_only);
            return Ok(completed(true));
        }
        Operation::ProhibitPreventionUntilEndOfTurn => {
            events::prohibit_prevention_this_turn(state);
            return Ok(completed(true));
        }
        Operation::AddTargetColorUntilEndOfTurn { color, .. } => {
            layers::add_permanent_color_until_end_of_turn(state,catalog,object_operand(target)?,*color)?;
            return Ok(completed(true));
        }
        Operation::SetTargetZoneColor { colors, .. } => {
            let colors = colors.clone();
            let changed = match target {
                Some(Target::Object { object }) => layers::set_source_characteristics_for_duration(
                    state, catalog, object, None, None, None, Some(colors), None, Vec::new(),
                    false, false, false, layers::Duration::ZoneObject,
                )?,
                Some(Target::Stack { stack }) => {
                    let Some(source) = crate::game::scheduler::stack(state).iter().find(|item| {
                        item.id == stack && item.object.kind == StackKind::Spell
                    }).and_then(|item| item.object.source) else {
                        return Ok(completed(false));
                    };
                    layers::set_stack_spell_color(state, catalog, source, colors)?;
                    true
                }
                None => false,
                _ => return Err(invalid_state("fixed color target is neither a spell nor a permanent")),
            };
            return Ok(completed(changed));
        }
        Operation::SetTargetGroupColorUntilEndOfTurn { color } => {
            let ability = resolution_ability(catalog, entry)?
                .ok_or_else(|| invalid_state("group color spell lacks its ability"))?;
            let [group] = ability.target_groups.as_slice() else {
                return Err(invalid_state("group color spell lacks its creature group"));
            };
            // Resolution starts if any target is legal. Check every member before
            // changing any colors, which can themselves affect targeting legality.
            let mut recipients = Vec::new();
            for binding in bindings::bound_target_group(entry, group.id.0)? {
                if actions::target_is_legal(
                    state, catalog, bindings::target_context(entry), &group.requirement, binding,
                )? {
                    recipients.push(object_operand(Some(*binding))?);
                }
            }
            let mut changed = false;
            for subject in recipients {
                changed |= layers::set_source_characteristics_until_end_of_turn(
                    state, catalog, subject, None, None, None, Some(vec![*color]),
                    None, Vec::new(), false, false, false,
                )?;
            }
            return Ok(completed(changed));
        }
        Operation::GrantTemporaryBounceActivation { .. } => {
            return temporary_activation::publish(state, catalog, entry);
        }
        Operation::GrantTemporaryLandMana { grant } => {
            return modifiers::grant_temporary_land_mana(state, catalog, entry, *grant);
        }
        Operation::ModifyAnnouncedCreatures { modifier } => {
            let count = single_declared_target_group_len(entry)?
                .filter(|&count| count == entry.object.targets.len())
                .ok_or_else(|| invalid_state("Announced modifier lost its exact target group"))?;
            let mut recipients = Vec::with_capacity(count);
            for slot in 0..count {
                if let Some(subject) = bindings::legal_target_object(state, catalog, entry, slot)? {
                    recipients.push(subject);
                }
            }
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
            return Ok(completed(true));
        }
        Operation::GrantFlyingToAnnouncedAttackers => {
            let announced = bindings::bound_target_group(entry, 0)?;
            if announced.len() > 7 || announced.len() != entry.object.targets.len() {
                return Err(invalid_state("attacker flying lost its announced group"));
            }
            let mut recipients = Vec::new();
            for slot in 0..announced.len() {
                if let Some(object) = bindings::legal_bound_object(state, catalog, entry, slot)? {
                    recipients.push(object);
                }
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients,
                layers::Modifier { keywords: vec![Keyword::Flying], ..Default::default() },
            )?;
            return Ok(completed(!recipients.is_empty()));
        }
        Operation::ModifyTargets {
            targets,
            modifier,
            up_to,
            condition,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("modify_targets modifier must be valid"));
            }
            let ctx = match_context(entry);
            let single_group_len = single_declared_target_group_len(entry)?;
            let mut seen = std::collections::BTreeSet::new();
            let mut recipients = Vec::new();
            for &slot in targets {
                let slot_index = usize::from(slot);
                if (up_to.is_some() && entry.object.targets.get(slot_index).is_none())
                    || single_group_len.is_some_and(|len| slot_index >= len)
                {
                    continue;
                }
                let obj = if single_group_len.is_some() {
                    let Some(object) = bindings::legal_bound_object(state, catalog, entry, slot_index)? else {
                        continue;
                    };
                    object
                } else {
                    let Some(bound) = bindings::current_bound_target(state, entry, slot_index)? else {
                        continue;
                    };
                    object_operand(Some(bound))?
                };
                if !state
                    .object(obj)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                {
                    continue;
                }
                if let Some(predicate) = condition {
                    let Some(facts) = layers::current_characteristics(state, catalog, obj)? else {
                        continue;
                    };
                    if !layers::matches(&facts, predicate, ctx) {
                        continue;
                    }
                }
                if seen.insert(obj) {
                    recipients.push(obj);
                }
            }
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
            return Ok(completed(true));
        }
        Operation::ChooseAttackingTokenDestinations { .. } => {
            return tokens::attacking::begin(state, catalog, entry, operation);
        }
        Operation::ExileSourceAttachment { relation: _ } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(host) =
                attached_permanent::resolve_attached_permanent(state, catalog, source, &[], None)?
            else {
                return Ok(completed(false));
            };
            let proposal = ZoneProposal::for_object(state, host, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            let options = events::ZoneOptions {
                cause: if catalog.schema_version() >= 5 {
                    cause(entry)
                } else {
                    None
                },
                ..events::ZoneOptions::default()
            };
            let draft = match events::prepare_zone_with_options(
                state,
                catalog,
                vec![proposal],
                options,
            )
            .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => draft,
                ZoneProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "exile_source_attachment replacement selection requires continuation support",
                    ));
                }
            };
            let demands = zone_results::departure_demands(catalog, entry, Some(path))?;
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!arrivals.is_empty()));
        }
        Operation::DestroySourceAttachment {
            relation: _,
            required_card_type,
        } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let required_types: &[CardType] = match required_card_type {
                Some(card_type) => std::slice::from_ref(card_type),
                None => &[],
            };
            let Some(host) = attached_permanent::resolve_attached_permanent(
                state,
                catalog,
                source,
                required_types,
                None,
            )?
            else {
                return Ok(completed(false));
            };
            let proposal = events::DestructionProposal {
                subject: host,
                cause: events::DestructionCause::Effect {
                    event: cause(entry),
                },
                regeneration: super::artifacts::recipient::RegenerationPolicy::Allowed,
            };
            let draft = match events::prepare_destruction_progress(
                state,
                catalog,
                vec![proposal],
                Vec::new(),
            )
            .map_err(|error| effect_error(entry, error))?
            {
                events::DestructionProgress::Complete(draft) => draft,
                events::DestructionProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "destroy_source_attachment replacement selection requires continuation support",
                    ));
                }
            };
            let demands = zone_results::departure_demands(catalog, entry, Some(path))?;
            let outcome = draft
                .commit_with_demands(state, catalog, demands)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!outcome.arrivals.is_empty()));
        }
        Operation::TapSourceAttachment {
            relation,
            unattach_equipment,
        } => {
            if *unattach_equipment {
                if *relation != crate::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject {
                    return Err(invalid_artifact("unattach rider requires enchanted permanent"));
                }
                return Ok(completed(modifiers::tap_and_unattach_enchanted_equipment(
                    state, catalog, entry,
                )?));
            }
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed =
                attached_permanent::tap_attached(state, catalog, entry, source, &[], None)?;
            return Ok(completed(changed));
        }
        Operation::TapEventObject { source } => {
            let Some(object) =
                resolve_live_event_object(state, entry, *source, "tap_event_object")?
            else {
                return Ok(completed(false));
            };
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                object,
                true,
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::ProhibitNextUntapEventObject { source, steps } => {
            let object = if *source == EventObjectRef::PermanentObject {
                let events::TriggerContext::Tap { event } = &entry.trigger_context else {
                    return Err(invalid_state("land untap prohibition requires a committed mana tap"));
                };
                let Some(events::EventKind::TapChanged {
                    before,
                    tapped: true,
                    cause: events::CommittedTapCause::ManaCost { positive_output: true },
                    ..
                }) = events::event_at(state, *event).map(|row| &row.kind) else {
                    return Err(invalid_state("land untap prohibition lacks a paid mana receipt"));
                };
                if *steps != 1 || !before.has_type(crate::game::artifacts::CardType::Land) {
                    return Err(invalid_state("invalid land untap prohibition"));
                }
                state.object(before.reference).ok()
                    .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    .map(|_| before.reference)
            } else {
                resolve_live_event_object(state, entry, *source, "prohibit_next_untap_event_object")?
            };
            let Some(object) = object else {
                return Ok(completed(false));
            };
            state
                .prohibit_next_untap(object, *steps)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::PhaseOutSource => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let event = events::commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[source],
                crate::game::layers::PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::MoveEnchantedCreature { .. }
        | Operation::MoveEventCardToOwnerZone { .. }
        | Operation::ExileDeathArrivals
        | Operation::Haunt { .. }
        | Operation::ExileDeathForReflexive { .. }
        | Operation::ExileDistinctControllerTargets
        | Operation::ReturnDistinctOpponentPermanentsToHand
        | Operation::GrantCastPermission {
            grant: crate::game::artifacts::instruction::CastPermissionGrant::LinkedSubtypeDeathCast {
                phase: crate::game::artifacts::instruction::LinkedDeathCastPhase::Exile,
                ..
            },
        } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::GrantCastPermission { grant } => {
            return cast_permissions::execute_grant_cast_permission(state, catalog, entry, grant);
        }
        Operation::ExileDeathArrivalsThenReturnTargetToHand { target } => {
            return conditional_zone_moves::execute_exile_death_arrivals_then_return_target_to_hand(
                state, catalog, entry, *target,
            );
        }
        Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } => {
            return conditional_zone_moves::execute_shuffle_target_into_library_then_owner_discovers(
                state, catalog, entry, *target, path,
            );
        }
        Operation::ReanimateGraveyardTargetsWithSelfDamage => {
            return conditional_zone_moves::execute_reanimate_graveyard_targets_with_self_damage(
                state, catalog, entry, path,
            );
        }
        Operation::ExileTopAndChooseForPlay { count, duration } => {
            return exile_top_choose::execute_exile_top_and_choose_for_play(
                state, catalog, entry, *count, *duration, path,
            );
        }
        Operation::CastFromTopLibrary { .. } => {
            return Err(invalid_state("Top library cast requires the native resolution window"));
        }
        Operation::DungeonRunestoneCaverns => {
            return Err(invalid_state("Runestone Caverns requires resolving paid play, land quota and repeated child actions"));
        }
        Operation::DungeonThroneOfTheDeadThree => {
            return throne::start(state, catalog, entry, path.clone());
        }
        Operation::DungeonMadWizardLair => return venture_wizard::start(state, catalog, entry),
        Operation::BoundedHandCast { .. } => {
            return bounded_hand_cast::execute_bounded_hand_cast(state, catalog, entry, path);
        }
        Operation::CastTargetedGraveyardSpell {
            source,
            owner,
            payment,
            exile_on_graveyard,
            mana_value_max,
            types_any,
            subtype,
            allow_land_play,
        } => {
            return cast_targeted_graveyard::execute_cast_targeted_graveyard(
                state,
                catalog,
                entry,
                source,
                *owner,
                *payment,
                *exile_on_graveyard,
                *mana_value_max,
                types_any,
                subtype.as_deref(),
                *allow_land_play,
                path,
            );
        }
        Operation::ExileDiscardedCardForPlay { duration } => {
            let events::TriggerContext::Discard {
                event: discard_event,
            } = entry.trigger_context
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play requires a discard trigger context",
                ));
            };
            let Some(events::EventKind::ZoneChanged {
                origin: Zone::Hand,
                destination,
                to,
                ..
            }) = events::event_at(state, discard_event).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play discard context lacks a hand zone change",
                ));
            };
            let (Some(discarded), Zone::Graveyard) = (*to, *destination) else {
                // Redirected away from graveyard (e.g., Madness or replacement) — fail closed.
                return Ok(completed(false));
            };
            let Ok(card) = state.object(discarded) else {
                return Ok(completed(false));
            };
            if card.zone != Zone::Graveyard {
                // Card already left graveyard (CR 400.7) — fail closed without granting permission.
                return Ok(completed(false));
            }
            let proposals = vec![
                ZoneProposal::for_object(state, discarded, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            ];
            let events::ZoneProgress::Complete(draft) =
                events::prepare_zone_change(state, catalog, proposals)
                    .map_err(|error| effect_error(entry, error))?
            else {
                return Err(invalid_state(
                    "exile_discarded_card_for_play encountered an unrepresented destination choice",
                ));
            };
            let mut demands = std::collections::BTreeMap::new();
            demands.insert(discarded, events::DepartureDemand::default());
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if arrivals.is_empty()
                || arrivals
                    .iter()
                    .all(|arrival| arrival.destination != Zone::Exile)
            {
                // Exile was replaced/redirected — fail closed with no phantom play permission.
                return Ok(completed(false));
            }
            let proof = events::publish_face_up_exile_with_duration(
                state,
                entry.object.controller,
                &arrivals,
                Some(discard_event),
                crate::game::state::PermittedPlayPrice::Printed,
                crate::game::state::PlayPermissionDuration::from_impulse_duration(*duration),
            )
            .map_err(|error| effect_error(entry, error))?;
            if proof.arrivals().is_empty() {
                return Ok(completed(false));
            }
            state
                .bank_play_permissions(&proof)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::GrantSetDeclarationRestriction {
            predicate,
            restriction,
        } => {
            restriction.validate(catalog.schema_version())?;
            let recipients =
                layers::select_battlefield(state, catalog, predicate, match_context(entry))?;
            let mut applied = false;
            for permanent in recipients {
                let is_creature = layers::current_characteristics(state, catalog, permanent)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature));
                if !is_creature {
                    continue;
                }
                layers::add_declaration_restriction_until_end_of_turn(
                    state,
                    catalog,
                    permanent,
                    restriction.clone(),
                )?;
                applied = true;
            }
            return Ok(completed(applied));
        }
        Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::DestroyEventObject { .. } => {
            let proposals = sweep_proposals(state, catalog, entry, operation)?;
            if proposals.is_empty() {
                if let Operation::DestroyForControllerTokens { token, destroyed_only: false, graveyard_only: false } = operation
                    && !entry.object.targets.is_empty()
                    && let Some(object) = bindings::legal_target_object(state, catalog, entry, 0)?
                {
                    let controller = state.object(object)?.controller;
                    return tokens::create_for_controllers(state, catalog, entry, token, vec![controller]);
                }
                return Ok(completed(false));
            }
            let progress = events::prepare_destruction_progress(state, catalog, proposals, Vec::new())
                .map_err(|error| effect_error(entry, error))?;
            return finish_sweep_destruction(state, catalog, entry, path, progress);
        }
        Operation::DestroyAllWithFollowup {
            batch,
            scope,
            followup,
        } => {
            return execute_destroy_all_with_followup(
                state, catalog, entry, path, batch, scope, followup,
            );
        }
        Operation::AttachSourceAura => {
            return controlled_attachment_set::attach_source_aura(state, catalog, entry);
        }
        Operation::AttachTargetAuraOrEquipment => {
            return controlled_attachment_set::attach_announced_pair(state, catalog, entry);
        }
        Operation::AttachTargetEquipment { to_source } => {
            return Ok(completed(modifiers::attach_target_equipment(
                state, catalog, entry, *to_source,
            )?));
        }
        Operation::AttachTargetToEntry { target } => {
            return Ok(completed(modifiers::attach_target_to_entry(
                state, catalog, entry, *target,
            )?));
        }
        Operation::AttachSourceToEntry => {
            return Ok(completed(modifiers::attach_source_to_entry(
                state, catalog, entry,
            )?));
        }
        Operation::AttachEntryToTarget { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let target_obj = object_operand(Some(bound))?;
            return Ok(completed(modifiers::attach_entry_to_target(
                state, catalog, entry, target_obj,
            )?));
        }
        Operation::CreateEmblem(spec) => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("create_emblem requires artifact schema 6"));
            }
            let Some(definition) = catalog.emblem(&spec.emblem_id) else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    format!(
                        "create_emblem emblem '{}' is not registered in catalog",
                        spec.emblem_id
                    ),
                ));
            };
            let recipients = bindings::bound_player_set(state, entry, &spec.recipient)?;
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            let mut created = false;
            for seat in recipients {
                for _ in 0..spec.count {
                    state
                        .create_emblem(
                            seat,
                            definition.id.clone(),
                            definition.ability_ids.clone(),
                            entry.object.source,
                        )
                        .map_err(|error| effect_error(entry, error))?;
                    created = true;
                }
            }
            return Ok(completed(created));
        }
        Operation::DamageWithDeathExile {
            amount,
            target,
            scope,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "damage_with_death_exile requires artifact schema 6",
                ));
            }
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            bindings::validate_targeted_damage_source(entry)?;
            let damage_source = batch::damage_source_or(state, catalog, entry, || {
                invalid_state("damage_with_death_exile requires a bound damage source")
            })?;
            let dmg = amounts::magnitude(state, catalog, entry, amount)?;
            if dmg == 0 {
                return Ok(completed(false));
            }
            let (damage_target, target_object) = match bound {
                Target::Player { seat } => (events::DamageTarget::Player(seat), None),
                Target::Object { object } => (events::DamageTarget::Object(object), Some(object)),
                Target::Stack { .. } => {
                    return Err(invalid_state(
                        "damage_with_death_exile target cannot be a stack item",
                    ));
                }
            };
            let progress = events::prepare_damage_with_catalog(
                state,
                catalog,
                vec![events::DamageProposal {
                    source: damage_source,
                    target: damage_target,
                    amount: dmg,
                    combat: false,
                }],
            )
            .map_err(|error| effect_error(entry, error))?;
            match progress {
                DamageProgress::Complete(draft) => {
                    let before = events::tail(state);
                    events::commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                        .map_err(|error| effect_error(entry, error))?;
                    let dealt_objects: Vec<ObjectRef> = events::events_after(state, before)
                        .iter()
                        .filter_map(|row| match row.kind {
                            events::EventKind::Damage {
                                target: events::DamageTarget::Object(object),
                                dealt,
                                ..
                            } if dealt > 0 => Some(object),
                            _ => None,
                        })
                        .collect();
                    let mut to_mark: Vec<ObjectRef> = Vec::new();
                    match *scope {
                        DeathExileScope::TargetIncarnation => {
                            if let Some(obj) = target_object {
                                to_mark.push(obj);
                            }
                        }
                        DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation => {
                            if let Some(obj) = target_object {
                                if layers::current_characteristics(state, catalog, obj)?.is_some_and(
                                    |facts| {
                                        facts.has_type(CardType::Creature)
                                            || facts.has_type(CardType::Planeswalker)
                                    },
                                ) {
                                    to_mark.push(obj);
                                }
                            }
                        }
                        DeathExileScope::DealtCreatureIncarnations => {
                            for obj in dealt_objects {
                                if layers::current_characteristics(state, catalog, obj)?
                                    .is_some_and(|facts| facts.has_type(CardType::Creature))
                                {
                                    to_mark.push(obj);
                                }
                            }
                        }
                        DeathExileScope::DealtPermanentIncarnations => {
                            to_mark.extend(dealt_objects);
                        }
                    }
                    let turn_seq = state.turn_sequence();
                    for obj in to_mark {
                        events::mark_death_exile(&mut state.death_exile_marks, obj, *scope, turn_seq);
                    }
                    return Ok(completed(true));
                }
                DamageProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "damage_with_death_exile replacement choice requires continuation support",
                    ));
                }
            }
        }
        Operation::FightWithEnchantedCreature { target } => {
            let proposals = attached_permanent::prepare_enchanted_fight(state, catalog, entry, *target)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::TargetPowerToOtherCreaturesAndOpponents { .. }
        | Operation::CreatureCohortDamageToControllers { .. } => {
            let proposals = batch::canonical::prepare_creature_cohort(state, catalog, entry, operation)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry,error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::CreaturePowerDamageBy {
            source,
            recipient,
            mode,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "creature_power_damage_by requires artifact schema 6",
                ));
            }
            let effect = CanonicalEffect::CreaturePowerDamage {
                source: (*source).into(),
                recipient: (*recipient).into(),
                mode: *mode,
            };
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(proposals)) =
                batch::canonical::prepare(state, catalog, entry, &effect, cause(entry))?
            else {
                return Err(invalid_state(
                    "creature_power_damage_by did not prepare damage proposals",
                ));
            };
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::Station => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("station requires artifact schema 6"));
            }
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(paid) = entry.paid_cost.as_ref() else {
                return Err(invalid_state(
                    "station requires a paid cost receipt binding the tapped creature",
                ));
            };
            if paid.announced_source != source {
                return Err(invalid_state(
                    "station paid cost receipt names a different source",
                ));
            }
            let mut tapped = paid.objects.iter().filter(|object| object.tap_paid);
            let Some(paid_tapped) = tapped.next() else {
                return Err(invalid_state(
                    "station requires a paid tapped creature cost",
                ));
            };
            if tapped.next().is_some() {
                return Err(invalid_state(
                    "station expected exactly one paid tapped creature cost",
                ));
            }
            let power = if state
                .object(paid_tapped.object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                layers::current_characteristics(state, catalog, paid_tapped.object)?
                    .and_then(|facts| facts.power)
            } else {
                events::departure(state, paid_tapped.object)
                    .and_then(|receipt| receipt.effective())
                    .and_then(|facts| facts.power)
            };
            let Some(power) = power else {
                return Ok(completed(false));
            };
            let counters = u32::try_from(power).unwrap_or(0);
            if counters == 0 {
                return Ok(completed(false));
            }
            place_counters(state, catalog, entry, source, CounterKind::Charge, counters)?;
            return Ok(completed(true));
        }
        Operation::Incubate {
            amount,
            repetitions,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("incubate requires artifact schema 6"));
            }
            if *repetitions == 0 {
                return Ok(completed(false));
            }
            let Some(source) = entry.object.source else {
                return Err(invalid_state("incubate requires source provenance"));
            };
            let controller = entry.object.controller;
            if !state.player(controller).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let mut created = Vec::with_capacity(usize::try_from(*repetitions).unwrap_or(0));
            for _ in 0..*repetitions {
                let token = state
                    .create_synthetic_incubator_token(catalog, controller, controller, source)
                    .map_err(|error| effect_error(entry, error))?;
                created.push(token);
            }
            events::publish_created_token_entries(state, catalog, controller, &created)
                .map_err(|error| effect_error(entry, error))?;
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count > 0 {
                let legs = created
                    .iter()
                    .copied()
                    .map(|object| events::ResolvedCounterLeg {
                        object,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Place,
                        amount: count,
                        cause: cause(entry),
                    })
                    .collect();
                commit_counter_legs(state, catalog, entry, legs)?;
            }
            return Ok(completed(true));
        }
        Operation::CreateTokenThenCounters { token, amount } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "create_token_then_counters requires artifact schema 6",
                ));
            }
            let Some(registered) = catalog.token(&token.id) else {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "create_token_then_counters requires inline TokenDefinition runtime storage or catalog token registration",
                ));
            };
            if registered.name != token.name
                || registered.card_types != token.card_types
                || registered.legendary != token.legendary
                || registered.subtypes != token.subtypes
                || registered.colors != token.colors
                || registered.power != token.power
                || registered.toughness != token.toughness
                || registered.keywords != token.keywords
                || registered.abilities != token.abilities
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "create_token_then_counters token definition differs from registered catalog token",
                ));
            }
            let created = tokens::create_with_flags(
                state,
                catalog,
                entry,
                &token.id,
                entry.object.controller,
                1,
                false,
                false,
                None,
                false,
            )?;
            if created.is_empty() {
                return Ok(completed(false));
            }
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count > 0 {
                let legs = created
                    .iter()
                    .copied()
                    .map(|object| events::ResolvedCounterLeg {
                        object,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Place,
                        amount: count,
                        cause: None,
                    })
                    .collect();
                commit_counter_legs(state, catalog, entry, legs)?;
            }
            return Ok(completed(true));
        }
        Operation::ChooseDamageSource {
            source_predicate, ..
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "choose_damage_source requires artifact schema 6",
                ));
            }
            if !state
                .player(entry.object.controller)
                .is_ok_and(|seat| seat.in_game)
            {
                return Ok(completed(false));
            }
            let candidates =
                choose_damage_source_candidates(state, catalog, entry, source_predicate)?;
            if candidates.is_empty() {
                return Ok(completed(false));
            }
            let request = ChooseDamageSourceRequest {
                actor: entry.object.controller,
                candidates,
                path: path.clone(),
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::ChooseDamageSource { request },
            ));
        }
        Operation::RemoveCounters {
            target,
            kind,
            count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("remove_counters requires artifact schema 6"));
            }
            let subject = match target {
                Some(slot) => {
                    let Some(bound) =
                        bindings::current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = bindings::live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            if !state.object(subject).is_ok_and(|card|
                card.zone == Zone::Battlefield && !card.phased_out
                    || (target == &Some(0) && *kind == CounterKind::Time
                        && state.counter_subject_is_live(card, *kind)))
            {
                return Ok(completed(false));
            }
            return Ok(completed(commit_counter_legs(
                state, catalog, entry,
                vec![events::ResolvedCounterLeg {
                    object: subject,
                    counter: *kind,
                    direction: events::CounterDirection::Remove,
                    amount: *count,
                    cause: cause(entry),
                }],
            )?));
        }
        Operation::DoubleCountersOnTargets {
            targets,
            kind,
            announced_target_count,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "double_counters_on_targets requires artifact schema 6",
                ));
            }
            let slots: Vec<usize> = if *announced_target_count && targets.is_empty() {
                (0..entry.object.targets.len()).collect()
            } else {
                targets.iter().map(|&slot| usize::from(slot)).collect()
            };
            let mut seen = std::collections::BTreeSet::new();
            let mut legs = Vec::new();
            let op_cause = cause(entry);
            for slot_index in slots {
                let priced_spell = entry.object.kind == StackKind::Spell
                    && resolution_ability(catalog, entry)?.is_some_and(|ability|
                        ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()));
                let obj = if *announced_target_count && targets.is_empty()
                    && (entry.object.kind == StackKind::ActivatedAbility || priced_spell)
                    && entry.reflexive_body.is_empty()
                    && single_declared_target_group_len(entry)? == Some(entry.object.targets.len())
                {
                    let Some(object) = bindings::legal_target_object(state,catalog,entry,slot_index)? else {
                        continue;
                    };
                    object
                } else {
                    let Some(bound) = bindings::current_bound_target(state,entry,slot_index)? else {
                        continue;
                    };
                    object_operand(Some(bound))?
                };
                let Ok(card) = state.object(obj) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out || !seen.insert(obj) {
                    continue;
                }
                match kind {
                    Some(counter_kind) => {
                        let current = card
                            .counters
                            .get(counter_kind.name())
                            .copied()
                            .unwrap_or(0);
                        if current > 0 {
                            legs.push(events::ResolvedCounterLeg {
                                object: obj,
                                counter: *counter_kind,
                                direction: events::CounterDirection::Place,
                                amount: current,
                                cause: op_cause,
                            });
                        }
                    }
                    None => {
                        for (name, &current) in &card.counters {
                            if current == 0 {
                                continue;
                            }
                            let Some(counter_kind) = CounterKind::for_name(name) else {
                                return Err(Error::new(
                                    ErrorCode::UnsupportedCapability,
                                    format!(
                                        "double_counters_on_targets encountered unsupported counter kind '{name}'"
                                    ),
                                ));
                            };
                            legs.push(events::ResolvedCounterLeg {
                                object: obj,
                                counter: counter_kind,
                                direction: events::CounterDirection::Place,
                                amount: current,
                                cause: op_cause,
                            });
                        }
                    }
                }
            }
            if legs.is_empty() {
                return Ok(completed(false));
            }
            let prepared =
                events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
                    .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::MoveCounters {
            from,
            to,
            kind,
            count,
            optional,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("move_counters requires artifact schema 6"));
            }
            if *optional {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "optional move_counters requires an optional choice continuation",
                ));
            }
            if choose_option::chosen_transfer(operation) {
                let kinds = choose_option::transfer_domain(state,catalog,entry)?;
                return match kinds.as_slice() {
                    [] => Ok(completed(false)),
                    [only] => choose_option::transfer_one(state,catalog,entry,*only),
                    _ => {
                        let request = choose_option::ChooseOptionRequest::prepare(state,catalog,entry,path.clone())?
                            .ok_or_else(|| invalid_state("Missing counter transfer prompt"))?;
                        Ok(pending_effect(entry,PendingInstruction::ChooseOption { request }))
                    }
                };
            }
            let from_obj = match from {
                Some(slot) => {
                    let Some(bound) =
                        bindings::current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = bindings::live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            let to_obj = match to {
                Some(slot) => {
                    let Some(bound) =
                        bindings::current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    object_operand(Some(bound))?
                }
                None => {
                    let Some(source) = bindings::live_battlefield_source(state, entry) else {
                        return Ok(completed(false));
                    };
                    source
                }
            };
            if from_obj == to_obj {
                return Ok(completed(false));
            }
            let Ok(from_card) = state.object(from_obj) else {
                return Ok(completed(false));
            };
            if from_card.zone != Zone::Battlefield || from_card.phased_out {
                return Ok(completed(false));
            }
            let to_live = state
                .object(to_obj)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
            if !to_live {
                return Ok(completed(false));
            }
            let op_cause = cause(entry);
            let mut legs = Vec::new();
            match kind {
                Some(counter_kind) => {
                    let available = from_card
                        .counters
                        .get(counter_kind.name())
                        .copied()
                        .unwrap_or(0);
                    let move_amount = count.map_or(available, |n| available.min(n));
                    if move_amount > 0 {
                        legs.push(events::ResolvedCounterLeg {
                            object: from_obj,
                            counter: *counter_kind,
                            direction: events::CounterDirection::Remove,
                            amount: move_amount,
                            cause: op_cause,
                        });
                        legs.push(events::ResolvedCounterLeg {
                            object: to_obj,
                            counter: *counter_kind,
                            direction: events::CounterDirection::Place,
                            amount: move_amount,
                            cause: op_cause,
                        });
                    }
                }
                None => {
                    let nonzero: Vec<(&str, u32)> = from_card
                        .counters
                        .iter()
                        .filter_map(|(name, &amount)| {
                            (amount > 0).then_some((name.as_str(), amount))
                        })
                        .collect();
                    if count.is_some() && nonzero.len() > 1 {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "move_counters with a bounded count across multiple counter kinds requires a player choice continuation",
                        ));
                    }
                    for (name, available) in nonzero {
                        let Some(counter_kind) = CounterKind::for_name(name) else {
                            return Err(Error::new(
                                ErrorCode::UnsupportedCapability,
                                format!(
                                    "move_counters encountered unsupported counter kind '{name}'"
                                ),
                            ));
                        };
                        let move_amount = count.map_or(available, |n| available.min(n));
                        if move_amount > 0 {
                            legs.push(events::ResolvedCounterLeg {
                                object: from_obj,
                                counter: counter_kind,
                                direction: events::CounterDirection::Remove,
                                amount: move_amount,
                                cause: op_cause,
                            });
                            legs.push(events::ResolvedCounterLeg {
                                object: to_obj,
                                counter: counter_kind,
                                direction: events::CounterDirection::Place,
                                amount: move_amount,
                                cause: op_cause,
                            });
                        }
                    }
                }
            }
            if legs.is_empty() {
                return Ok(completed(false));
            }
            let prepared =
                events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
                    .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(!receipts.is_empty()));
        }
        Operation::CopyUntilEndOfTurn { scope, duration } => {
            return execute_copy_until_end_of_turn(state, catalog, entry, scope, *duration);
        }
        Operation::GrantNextUncounterable { scope } => {
            state.grant_next_uncounterable(entry.object.controller,*scope)
                .map_err(|error| effect_error(entry,error))?;
            return Ok(completed(true));
        }
        Operation::GrantCastBenefits { benefits } => {
            spell_grants::publish(state, catalog, entry, path, benefits)?;
            return Ok(completed(true));
        }
        Operation::GrantNextSpellCostReduction { grants } => {
            use crate::game::artifacts::instruction::{
                NextSpellCostAmount, NextSpellCostDuration, SourceCostCharacteristic,
            };
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "grant_next_spell_cost_reduction requires artifact schema 6",
                ));
            }
            let actor = entry.object.controller;
            for grant in grants {
                grant.validate()?;
                let (generic_reduction, opponent_count) = match &grant.amount {
                    NextSpellCostAmount::Fixed { amount } => (Some(u32::from(*amount)), false),
                    NextSpellCostAmount::PublicQuery { query } => {
                        let frame = layers::CharacteristicRead::new(state, catalog);
                        let match_ctx = layers::MatchContext {
                            controller: actor,
                            source: entry.object.source,
                        };
                        let mut count: u32 = 0;
                        for card in state.battlefield() {
                            if card.phased_out {
                                continue;
                            }
                            if let Some(facts) = frame.current(card.reference())?
                                && layers::predicates::matches_with_state(
                                    state, catalog, card, &facts, query, match_ctx,
                                )
                            {
                                count = count.saturating_add(1);
                            }
                        }
                        (Some(count), false)
                    }
                    NextSpellCostAmount::SourceCharacteristic { characteristic } => {
                        use crate::game::artifacts::EffectiveStat;
                        let characteristic = match characteristic {
                            SourceCostCharacteristic::Power => EffectiveStat::Power,
                            SourceCostCharacteristic::Toughness => EffectiveStat::Toughness,
                        };
                        let source = entry.object.source.ok_or_else(||
                            invalid_state("spell cost reduction has no bound source"))?;
                        let raw = if state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield) {
                            layers::read_source_stat(state, catalog, source, characteristic)?.unwrap_or(0)
                        } else {
                            events::departure(state, source)
                                .and_then(|receipt| receipt.quantity(
                                    &events::QuantityDemand::SourceStat(characteristic)))
                                .ok_or_else(|| invalid_state(
                                    "spell cost reduction requires its exact source departure receipt"
                                ))?.value.unwrap_or(0)
                        };
                        (Some(raw.max(0) as u32), false)
                    }
                    NextSpellCostAmount::OpponentCount => (None, true),
                    NextSpellCostAmount::WithoutManaCost => (None, false),
                };
                let until_controller_next_turn =
                    grant.duration == NextSpellCostDuration::UntilNextTurn;
                state
                    .grant_next_spell_cost(
                        actor,
                        grant.predicate.clone(),
                        generic_reduction,
                        opponent_count,
                        grant.face_down_only,
                        grant.recurring,
                        until_controller_next_turn,
                    )
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ReflexiveTrigger { .. } => {
            let applied = enqueue_reflexive_operation(state, catalog, entry, operation)?;
            return Ok(completed(applied));
        }
        Operation::MultiplyStats {
            target: mult_target,
            stat,
            factor,
            keywords,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "multiply_stats requires artifact schema 6",
                ));
            }
            let bound_target = match mult_target {
                crate::game::artifacts::instruction::MultiplyStatsTarget::Target { .. } => {
                    Some(object_operand(target)?)
                }
                _ => None,
            };
            return Ok(completed(modifiers::multiply_stats(
                state,
                catalog,
                entry,
                mult_target,
                *stat,
                *factor,
                keywords,
                bound_target,
            )?));
        }
        Operation::SwitchAnnouncedCreatureStats => {
            let announced = bindings::bound_target_group(entry, 0)?;
            if announced != entry.object.targets.as_slice() {
                return Err(invalid_state("power/toughness switch lost its sole announced creature group"));
            }
            let mut recipients = Vec::with_capacity(announced.len());
            for slot in 0..announced.len() {
                if let Some(creature) = bindings::legal_target_object(state, catalog, entry, slot)? {
                    recipients.push(creature);
                }
            }
            return Ok(completed(layers::add_switch_pt_for_duration(
                state, catalog, &recipients, layers::Duration::UntilEndOfTurn,
            )?));
        }
        Operation::SwitchPowerToughness { target, predicate } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "switch_power_toughness requires artifact schema 6",
                ));
            }
            let recipients: Vec<ObjectRef> = if let Some(slot) = target {
                let Some(bound) = bindings::current_bound_target(state, entry, usize::from(*slot))?
                else {
                    return Ok(completed(false));
                };
                let obj = object_operand(Some(bound))?;
                if state.object(obj).is_ok_and(|card| {
                    card.zone == Zone::Battlefield && !card.phased_out
                }) {
                    vec![obj]
                } else {
                    Vec::new()
                }
            } else if let Some(predicate) = predicate {
                let context = layers::MatchContext {
                    controller: entry.object.controller,
                    source: entry.object.source,
                };
                let mut matched = Vec::new();
                for card in state.battlefield() {
                    if card.phased_out {
                        continue;
                    }
                    let obj = card.reference();
                    let Some(facts) = layers::current_characteristics(state, catalog, obj)
                        .map_err(|error| effect_error(entry, error))?
                    else {
                        continue;
                    };
                    if layers::predicates::matches_with_state(
                        state, catalog, card, &facts, predicate, context,
                    ) {
                        matched.push(obj);
                    }
                }
                matched
            } else {
                match bindings::live_battlefield_source(state, entry) {
                    Some(source) => vec![source],
                    None => Vec::new(),
                }
            };
            return Ok(completed(layers::add_switch_pt_for_duration(
                state,
                catalog,
                &recipients,
                layers::Duration::UntilEndOfTurn,
            )?));
        }
        Operation::RequireBlockingThisCombat {
            blocker,
            untap_blocker,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "require_blocking_this_combat requires artifact schema 6",
                ));
            }
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(*blocker))?
            else {
                return Ok(completed(false));
            };
            let blocker_obj = object_operand(Some(bound))?;
            let Some(attacker) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let event_cause = cause(entry).filter(|id| id.0 > 0).ok_or_else(|| {
                invalid_state("require_blocking_this_combat lacks its authorized effect occurrence")
            })?;
            if events::event_at(state, event_cause).is_none() {
                return Err(invalid_state(
                    "require_blocking_this_combat lacks its authorized effect occurrence",
                ));
            }
            if blocker_obj == attacker {
                return Err(invalid_state(
                    "require_blocking_this_combat repeats or mismatches its exact subject",
                ));
            }
            let mut changed = false;
            if *untap_blocker {
                changed |= events::commit_ordinary_tap(
                    state,
                    catalog,
                    blocker_obj,
                    false,
                    events::CommittedTapCause::Effect,
                )
                .map_err(|error| effect_error(entry, error))?
                .is_some();
            }
            changed |= combat::require_blocking_this_combat(
                state,
                combat::BlockingRequirement {
                    cause: event_cause,
                    member: 0,
                    attacker,
                    blocker: Some(blocker_obj),
                },
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(changed));
        }
        Operation::NinjutsuEntry => {
            let changed = actions::ninjutsu::execute_ninjutsu_entry(state, catalog, entry)?;
            return Ok(completed(changed));
        }
        Operation::BecomeBlocked { .. } => {
            return Ok(completed(crate::game::combat::become_blocked_by_effect(
                state, catalog, object_operand(target)?, cause(entry),
            )?));
        }
        Operation::RemoveFromCombat {
            subject,
            untap_before,
            untap_after,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "remove_from_combat requires artifact schema 6",
                ));
            }
            return remove_from_combat::execute_ordered(state, catalog, entry, *subject, *untap_before, *untap_after);
        }
        Operation::LoseOnUnpaidUpkeep => {
            return Err(invalid_state("upkeep loss requires an authenticated declined mana request"));
        }
        Operation::LoseControllerAtGrantedEndStep => {
            if !events::granted_turn_loss_firing(state, entry) {
                return Err(invalid_state("granted-turn loss lost its exact fired delay"));
            }
            let seat = entry.object.controller;
            let read = layers::CharacteristicRead::new(state, catalog);
            if state.result().is_some() || !state.player(seat)?.in_game
                || layers::match_outcome_prohibited(&read, seat, false)?
            {
                return Ok(completed(false));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::ControllerLoses));
        }
        Operation::LoseTargetPlayer => {
            let Some(Target::Player { seat }) = target else {
                return Err(invalid_state("loss effect requires its announced player"));
            };
            let read = layers::CharacteristicRead::new(state, catalog);
            if state.result().is_some() || !state.player(seat)?.in_game
                || layers::match_outcome_prohibited(&read, seat, false)?
            {
                return Ok(completed(false));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::TargetLoses(seat)));
        }
        Operation::WinGame { .. } | Operation::WinOnAttackTotals => {
            let recipient = match operation {
                Operation::WinGame { recipient } => recipient,
                Operation::WinOnAttackTotals => {
                    if !attack_milestone::threshold_met(state, entry)? {
                        return Ok(completed(false));
                    }
                    &RecipientRef::Controller
                }
                _ => unreachable!(),
            };
            if catalog.schema_version() < 6 {
                return Err(invalid_state("win_game requires artifact schema 6"));
            }
            let recipients = bindings::bound_player_set(state, entry, recipient)?;
            let seat = match recipients.as_slice() {
                [] => return Ok(completed(false)),
                [seat] => *seat,
                _ => {
                    return Err(invalid_state(
                        "win_game requires a single live recipient",
                    ));
                }
            };
            if state.result().is_some() {
                return Ok(completed(false));
            }
            let read = layers::CharacteristicRead::new(state, catalog);
            if layers::match_outcome_prohibited(&read, seat, true)? {
                return Ok(completed(false));
            }
            let result = GameResult::Winner(seat);
            state.set_result(result);
            events::reveal_foretold_cards(state, None).map_err(|error| effect_error(entry, error))?;
            crate::game::actions::disguise::reveal_current(state, None)
                .map_err(|error| effect_error(entry, error))?;
            let kind = events::EventKind::Scheduler(scheduler::SchedulerEvent::GameEnded { result });
            match cause(entry) {
                Some(parent) => events::emit_caused(state, parent, kind),
                None => events::emit(state, kind),
            }
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        Operation::SetLifeTotal { recipient, value } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("set_life_total requires artifact schema 6"));
            }
            let recipients = bindings::bound_player_set(state, entry, recipient)?;
            if recipients.is_empty() {
                return Ok(completed(false));
            }
            let mut losses = Vec::new();
            let mut gains = Vec::new();
            for &seat in &recipients {
                let current = state
                    .player(seat)
                    .map_err(|error| effect_error(entry, error))?
                    .life;
                let target_life =
                    evaluate_set_life_total_value(state, catalog, entry, seat, *value)?;
                i32::try_from(target_life)
                    .map_err(|_| invalid_state("set_life_total target overflow"))?;
                let delta = target_life
                    .checked_sub(i64::from(current))
                    .ok_or_else(|| invalid_state("set_life_total delta overflow"))?;
                i32::try_from(delta)
                    .map_err(|_| invalid_state("set_life_total delta overflow"))?;
                if delta < 0 {
                    let amount = u32::try_from(-delta)
                        .map_err(|_| invalid_state("set_life_total loss overflow"))?;
                    losses.push((seat, amount));
                } else if delta > 0 {
                    let amount = u32::try_from(delta)
                        .map_err(|_| invalid_state("set_life_total gain overflow"))?;
                    gains.push((seat, amount));
                }
            }
            if losses.is_empty() && gains.is_empty() {
                return Ok(completed(false));
            }
            let source = bindings::source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let mut gains_iter = gains.into_iter();
            let first_gain = match gains_iter.next() {
                Some((seat, amount)) => events::LifeGainPlan::Fixed { seat, amount },
                None => events::LifeGainPlan::None,
            };
            if !losses.is_empty() || !matches!(first_gain, events::LifeGainPlan::None) {
                events::apply_life_batch(
                    state,
                    catalog,
                    events::LifeBatch {
                        losses,
                        gain: first_gain,
                        source: source.clone(),
                        cause: event_cause,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            for (seat, amount) in gains_iter {
                events::apply_life_batch(
                    state,
                    catalog,
                    events::LifeBatch {
                        losses: Vec::new(),
                        gain: events::LifeGainPlan::Fixed { seat, amount },
                        source: source.clone(),
                        cause: event_cause,
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        Operation::ExchangeLifeTotals { first, second } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "exchange_life_totals requires artifact schema 6",
                ));
            }
            let first_seats = bindings::bound_player_set(state, entry, first)?;
            let second_seats = bindings::bound_player_set(state, entry, second)?;
            if first_seats.len() != 1 || second_seats.len() != 1 {
                return Ok(completed(false));
            }
            let source = bindings::source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let exchanged = events::exchange_life_totals(
                state,
                catalog,
                first_seats[0],
                second_seats[0],
                source,
                event_cause,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(exchanged));
        }
        Operation::ExchangeLifeAndSourceCharacteristic {
            recipient,
            characteristic,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "exchange_life_and_source_characteristic requires artifact schema 6",
                ));
            }
            let recipients = bindings::bound_player_set(state, entry, recipient)?;
            if recipients.len() != 1 {
                return Ok(completed(false));
            }
            let Some(source_ref) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let Some(facts) = layers::current_characteristics(state, catalog, source_ref)
                .map_err(|error| effect_error(entry, error))?
            else {
                return Ok(completed(false));
            };
            if !facts.types.contains(&CardType::Creature) {
                return Ok(completed(false));
            }
            let char_value = match characteristic {
                SourceLifeExchangeCharacteristic::Power => facts.power,
                SourceLifeExchangeCharacteristic::Toughness => facts.toughness,
            };
            let Some(char_value) = char_value else {
                return Ok(completed(false));
            };
            let source = bindings::source_facts(state, catalog, entry)?;
            let event_cause = cause(entry);
            let Some(old_life) = events::exchange_life_with_value(
                state,
                catalog,
                recipients[0],
                char_value,
                source,
                event_cause,
            )
            .map_err(|error| effect_error(entry, error))?
            else {
                return Ok(completed(false));
            };
            let (base_power, base_toughness) = match characteristic {
                SourceLifeExchangeCharacteristic::Power => (Some(old_life), None),
                SourceLifeExchangeCharacteristic::Toughness => (None, Some(old_life)),
            };
            layers::set_base_characteristic_persistent(
                state,
                catalog,
                source_ref,
                base_power,
                base_toughness,
            )?;
            return Ok(completed(true));
        }
        Operation::Earthbend { target, amount } => {
            return earthbend::execute_earthbend(state, catalog, entry, *target, amount);
        }
        Operation::SiegeDefeatCast => {
            return Err(invalid_state("Siege defeat requires its committed trigger resolution"));
        }
    }
    Ok(completed(true))
}

fn evaluate_set_life_total_value(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    value: SetLifeTotalValue,
) -> Result<i64, Error> {
    match value {
        SetLifeTotalValue::Fixed(n) => Ok(i64::from(n)),
        SetLifeTotalValue::TwiceCurrent => {
            let current = state
                .player(seat)
                .map_err(|error| effect_error(entry, error))?
                .life;
            i64::from(current)
                .checked_mul(2)
                .ok_or_else(|| invalid_state("set_life_total twice_current overflow"))
        }
        SetLifeTotalValue::LowestActiveLife => state
            .live_seats()
            .map(|live| {
                state
                    .player(live)
                    .map(|player| i64::from(player.life))
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<Vec<_>, _>>()?
            .into_iter()
            .min()
            .ok_or_else(|| invalid_state("set_life_total requires at least one live player")),
        SetLifeTotalValue::HighestActiveLife => state
            .live_seats()
            .map(|live| {
                state
                    .player(live)
                    .map(|player| i64::from(player.life))
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<Vec<_>, _>>()?
            .into_iter()
            .max()
            .ok_or_else(|| invalid_state("set_life_total requires at least one live player")),
        SetLifeTotalValue::StartingLife => Ok(i64::from(state.config().starting_life)),
        SetLifeTotalValue::StartingLifeHalfRoundedUp => {
            Ok((i64::from(state.config().starting_life) + 1).div_euclid(2))
        }
        SetLifeTotalValue::ControlledCreaturesCount => {
            let mut count = 0i64;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if layers::current_characteristics(state, catalog, card.reference())?.is_some_and(
                    |facts| facts.controller == seat && facts.has_type(CardType::Creature),
                ) {
                    count += 1;
                }
            }
            Ok(count)
        }
        SetLifeTotalValue::ControlledPermanentsCount => {
            let mut count = 0i64;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if layers::current_characteristics(state, catalog, card.reference())?
                    .is_some_and(|facts| facts.controller == seat)
                {
                    count += 1;
                }
            }
            Ok(count)
        }
        SetLifeTotalValue::LibraryCount => i64::try_from(state.objects_in(seat, Zone::Library).len())
            .map_err(|_| invalid_state("set_life_total library count overflow")),
        SetLifeTotalValue::ControlledCreatureTotalToughness => {
            let mut total = 0i64;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let Some(facts) = layers::current_characteristics(state, catalog, card.reference())?
                else {
                    continue;
                };
                if facts.controller == seat && facts.has_type(CardType::Creature) {
                    let toughness = facts.toughness
                        .ok_or_else(|| invalid_state("controlled creature lacks current toughness"))?;
                    total = total.checked_add(i64::from(toughness))
                        .ok_or_else(|| invalid_state("controlled creature toughness total overflow"))?;
                }
            }
            Ok(total)
        }
        SetLifeTotalValue::ControlledCreatureMaxToughness => {
            let mut max_toughness: Option<i32> = None;
            for card in state.battlefield() {
                if card.phased_out {
                    continue;
                }
                if let Some(facts) =
                    layers::current_characteristics(state, catalog, card.reference())?
                {
                    if facts.controller == seat && facts.has_type(CardType::Creature) {
                        if let Some(toughness) = facts.toughness {
                            max_toughness =
                                Some(max_toughness.map_or(toughness, |best| best.max(toughness)));
                        }
                    }
                }
            }
            Ok(i64::from(max_toughness.unwrap_or(0)))
        }
        SetLifeTotalValue::SourceChargeCounters => {
            let Some(source) = entry.object.source else {
                return Err(invalid_state(
                    "set_life_total source_charge_counters requires source provenance",
                ));
            };
            Ok(i64::from(source_charge_counters(state, source)))
        }
    }
}

fn source_charge_counters(state: &State, source: ObjectRef) -> u32 {
    if let Ok(card) = state.object(source) {
        if card.zone == Zone::Battlefield && !card.phased_out {
            return card
                .counters
                .get(CounterKind::Charge.name())
                .copied()
                .unwrap_or(0);
        }
    }
    if let Some(counters_before) =
        events::departure(state, source).and_then(|receipt| receipt.counters_before())
    {
        return counters_before
            .get(CounterKind::Charge.name())
            .copied()
            .unwrap_or(0);
    }
    state
        .object_lki(source)
        .ok()
        .and_then(|lki| lki.counters.get(CounterKind::Charge.name()).copied())
        .unwrap_or(0)
}

fn resolve_connive_operands(
    state: &State,
    entry: &StackEntry,
    card: &ConniveCardRef,
    player: &ConnivePlayerRef,
) -> Result<Option<(ObjectRef, SeatId)>, Error> {
    let permanent = match card {
        ConniveCardRef::Source => {
            let Some(source) = entry.object.source else {
                return Ok(None);
            };
            source
        }
        ConniveCardRef::EquippedCombatDealer => connive::equipped_subject(state, entry)?.0,
        ConniveCardRef::Target { slot } => {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            object_operand(Some(bound))?
        }
    };
    let actor = match player {
        ConnivePlayerRef::SourceConniveController => {
            let Some(controller) = bindings::bound_object_controller(state, entry, permanent)? else { return Ok(None); };
            controller
        }
        ConnivePlayerRef::TargetCurrentController { slot } => {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            let object = object_operand(Some(bound))?;
            let Some(controller) = bindings::bound_object_controller(state, entry, object)? else {
                return Ok(None);
            };
            controller
        }
    };
    if !state.player(actor).is_ok_and(|seat| seat.in_game) {
        return Ok(None);
    }
    Ok(Some((permanent, actor)))
}

/// Validate a restored decision against its exact active stack frame and event draft.
pub fn validate_continuation(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    validate_continuation_binding(state, catalog, entry, effect)?;
    match &effect.pending {
        PendingInstruction::Damage { continuation }
        | PendingInstruction::DamageThenReanimate { continuation, .. } => {
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::Zone { continuation }
        | PendingInstruction::RevealedEntry { continuation, .. }
        | PendingInstruction::ExploitZone { continuation, .. }
        | PendingInstruction::GraveyardReturnZone { continuation }
        | PendingInstruction::GraveyardReturnDrawZone { continuation, .. } => {
            events::validate_zone_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::RecycleGraveyards { request } => {
            zone_results::validate_recycle_graveyards_continuation(state, catalog, entry, request)
        }
        PendingInstruction::DestroyAllReplacement { continuation, .. } => {
            events::validate_destruction_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        _ => Ok(()),
    }
}

fn optional_parent<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<&'a super::artifacts::recipient::OptionalControlled, Error> {
    match next_operation(catalog, entry)? {
        Some(Operation::OptionalControlled { optional }) => Ok(optional),
        _ => Err(invalid_state(
            "optional continuation lost its parent instruction",
        )),
    }
}

fn continue_optional(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    branch: optional::OptionalBranch,
    progress: EffectProgress,
) -> Result<EffectProgress, Error> {
    let parent = optional_parent(catalog, entry)?;
    if state.result().is_some() {
        return Ok(progress);
    }
    match progress {
        EffectProgress::CompleteWithReceipt { .. } => Err(invalid_state(
            "legacy optional cannot carry a new effect receipt",
        )),
        EffectProgress::Pending(mut decision) => {
            decision.continuation.branch = Some(branch);
            Ok(EffectProgress::Pending(decision))
        }
        EffectProgress::Complete(outcome) => {
            let Some(next) = branch.committed_child(entry, parent, outcome)? else {
                return Ok(EffectProgress::Complete(outcome));
            };
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(
                state,
                catalog,
                entry,
                next.instruction(entry, parent)?,
                &child,
            )?;
            continue_optional(state, catalog, entry, next, progress)
        }
    }
}

fn continuation_operation<'a>(
    catalog: &'a Catalog,
    entry: &'a StackEntry,
    instruction_path: Option<&InstructionPath>,
    branch: Option<optional::OptionalBranch>,
) -> Result<&'a Operation, Error> {
    let active_path = if let Some(path) = instruction_path {
        path.clone()
    } else if let Some(branch) = branch {
        branch.instruction(entry, optional_parent(catalog, entry)?)?;
        legacy_optional_child_path(entry)?
    } else {
        InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?
    };
    if !entry.reflexive_body.is_empty() {
        reflexive_operation_at(entry, &active_path)
    } else {
        path::operation_at(catalog, entry, &active_path)
    }
}

fn legacy_optional_child_path(entry: &StackEntry) -> Result<InstructionPath, Error> {
    // Original V3 admission allowed exactly one fixed child.
    InstructionPath::flat(entry.instruction)
        .and_then(|parent| parent.child(InstructionBranch::Optional, 0))
        .ok_or_else(|| invalid_state("legacy optional branch has no stable authored child"))
}

fn validate_continuation_binding(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    if !entry.targets_checked || !effect.frame.matches_entry(entry) {
        return Err(invalid_state(
            "effect continuation no longer belongs to the active instruction",
        ));
    }
    let scoped = match splice_step_frame(catalog, entry)? {
        Some(SpliceStep::Frame(frame)) => Some(frame),
        Some(SpliceStep::Exhausted) => {
            return Err(invalid_state(
                "effect continuation lies past the end of spliced instructions",
            ));
        }
        None => modal_occurrence::frame(catalog, entry)?,
    };
    let entry = scoped.as_ref().unwrap_or(entry);
    let active_path = if let Some(owned_path) = effect.pending.owned_path() {
        if effect.branch.is_some() || effect.instruction_path.is_some() {
            return Err(invalid_state(
                "library continuation carries a duplicate active path",
            ));
        }
        owned_path.clone()
    } else if let Some(path) = &effect.instruction_path {
        if effect.branch.is_some() || catalog.schema_version() < 4 {
            return Err(invalid_state(
                "checked instruction has two incompatible cursor forms",
            ));
        }
        path.clone()
    } else if let Some(branch) = effect.branch {
        branch.instruction(entry, optional_parent(catalog, entry)?)?;
        legacy_optional_child_path(entry)?
    } else {
        InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?
    };
    let operation = if !entry.reflexive_body.is_empty() {
        reflexive_operation_at(entry, &active_path)?
    } else {
        validate_approved_branch(state, catalog, entry, effect, &active_path)?;
        path::validate_held_conditions(state, catalog, entry, &active_path)?;
        path::operation_at(catalog, entry, &active_path)?
    };
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        // The keyword choice starts after the target has already moved.
        // Its request validates the exact prior target and committed arrival.
        !matches!((&effect.pending, operation),
            (PendingInstruction::ReturnKeywordCounterChoice { .. },
                Operation::ReanimateOwnCreatureWithRider {
                    rider: crate::game::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
                }))
            && operation.target_controller_slot().is_none()
            && !matches!(operation, Operation::ManifestForTargetController { .. })
            && !matches!(operation, Operation::OptionalControlled { optional }
                if optional.is_counter_controller_draw())
            && !matches!(
                operation,
                Operation::DrawFor { recipient: RecipientRef::TargetController { .. }, .. }
                    | Operation::RevealLibraryTopFor { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::ExileSourceWithAttacker
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::OfferFlexibleManaPayment { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
                    | Operation::TapPublicSetAndProhibitUntap { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::ChooseDamageSource { .. }
                    | Operation::Connive { .. }
                    | Operation::CreaturePowerDamageBy { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::Discover { .. }
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
            )
    }) {
        Some(
            bindings::current_bound_target(state, entry, slot)?
                .ok_or_else(|| invalid_state("suspended operation lost its announced target"))?,
        )
    } else {
        None
    };
    match (&effect.pending, operation) {
        (PendingInstruction::Damage { continuation }, Operation::OptionalWholeHandRedraw { plan }) => {
            let expected = discard_hands::optional::damage_proposals(state, catalog, entry, &active_path, *plan)?;
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state("Held redraw damage lost its committed discarding opponents"));
            }
        }
        (PendingInstruction::Damage { continuation }, Operation::ReflexiveOwnDeathPowerDamage { .. }) => {
            let expected = death_combat::own_death_damage_proposals(state, catalog, entry)?;
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state("held reflexive damage changed its death power or target"));
            }
        }
        (PendingInstruction::Damage { continuation }, Operation::CollectiveSourceDamage { .. }) => {
            let expected = choose_option::collective_proposals(state, catalog, entry, &active_path)?;
            if expected.as_slice() != continuation.proposals() {
                return Err(invalid_state("Collective replacement differs from accepted damage"));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::AllocatedDamage { .. }
            | Operation::DamageFromOccurrence { .. }
            | Operation::DamageFromBlockedAttacker { .. }
            | Operation::GoadedAttackerDamagesItsController
            | Operation::DamageAttackedPlayerOrPlaneswalker
            | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker
            | Operation::DamageOpponentsByArrivalCount
            | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
            | Operation::DamageNonbasicDestroyTargetController { .. }
            | Operation::RepeatCombatDamageToOtherOpponents | Operation::AttackerDamageEachOpponent { .. }
        | Operation::TappedCreatureDamageEachOpponent { .. }
            | Operation::DamageBlockCounterpart { .. }
            | Operation::DamageEntryObject { .. }
        | Operation::DamageEntrantWithDinosaurPower
        | Operation::DamageCombatParticipant { .. }
            | Operation::DamageSourceAttachment { .. }
        | Operation::DamageSourceAttachmentController { .. }
        | Operation::DamageToCommittedTarget { .. }
            | Operation::DamageToDamagedCreatureController { .. }
            | Operation::DamageEachPlayerHalfLife
        | Operation::TargetedDamageWithExcessPowerAndTrample { .. }
        | Operation::DamageByPlayerCount { .. }
            | Operation::UnpreventableDamage { .. }
            | Operation::Damage { .. }
            | Operation::DamageTo { .. }
            | Operation::DamageToAmount { .. }
            | Operation::DamageAmount { .. }
            | Operation::TargetedDamageWithLifeGain { .. }
        | Operation::TargetedDamageWithExcessLifeGain { .. }
        | Operation::DamagePlayerAndCreatures { .. }
        | Operation::TargetedDamageWithExcessTreasure { .. }
            | Operation::DamageBatch { .. }
            | Operation::DamageBatchWithFollowup { .. }
            | Operation::AnnouncedXCreatureCohortDamage { .. }
            | Operation::CreaturePowerDamage { .. },
        ) => {
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(expected)) =
                normalized::prepare(state, catalog, entry, &active_path)?
            else {
                return Err(invalid_state(
                    "suspended damage lost its normalized operand",
                ));
            };
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::FightWithEnchantedCreature { target },
        ) => {
            let proposals = attached_permanent::prepare_enchanted_fight(state, catalog, entry, *target)?;
            if proposals.is_empty() || continuation.proposals() != proposals.as_slice() {
                return Err(invalid_state("enchanted fight changed its suspended damage proposals"));
            }
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::TargetPowerToOtherCreaturesAndOpponents { .. }
            | Operation::CreatureCohortDamageToControllers { .. },
        ) => {
            let proposals = batch::canonical::prepare_creature_cohort(state, catalog, entry, operation)?;
            if proposals.is_empty() || continuation.proposals() != proposals.as_slice() {
                return Err(invalid_state("creature cohort changed its suspended damage proposals"));
            }
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::CreaturePowerDamageBy {
                source,
                recipient,
                mode,
            },
        ) => {
            let effect = CanonicalEffect::CreaturePowerDamage {
                source: (*source).into(),
                recipient: (*recipient).into(),
                mode: *mode,
            };
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(expected)) =
                batch::canonical::prepare(state, catalog, entry, &effect, cause(entry))?
            else {
                return Err(invalid_state(
                    "suspended creature_power_damage_by lost its damage proposals",
                ));
            };
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::RevealColoredHandThenEffect {
                color: Some(color),
                followup: crate::game::artifacts::ColoredHandFollowup::DealDamage { target, coefficient },
            },
        ) => {
            let factor = u32::try_from(*coefficient)
                .map_err(|_| invalid_state("invalid revealed-card damage coefficient"))?;
            let amount = reveal_colored_hand::scaled_disclosure_amount(
                state, catalog, entry, *color, factor,
            )?;
            let expected = reveal_colored_hand::damage_proposal(state, catalog, entry, *target, amount)?
                .ok_or_else(|| invalid_state("held revealed-card damage lost its target"))?;
            if continuation.proposals() != [expected] {
                return Err(invalid_state("held damage differs from the committed disclosure"));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::CreateTokenFightOpponents { .. },
        ) => {
            if continuation.proposals().is_empty()
                || continuation.proposals().iter().any(|proposal| {
                    proposal.combat
                        || proposal.source.object.is_none()
                        || !matches!(proposal.target, events::DamageTarget::Object(_))
                })
            {
                return Err(invalid_state(
                    "fight-cohort damage continuation lost its creature-only proposals",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = movement_proposals(state, catalog, entry, operation, target)?;
            if death_returns::needs_aura_entry(state, catalog, operation, &expected) {
                return Err(invalid_state("held Aura zone return lacks its authorized recipient"));
            }
            let options = ordinary_zone_options(state, catalog, entry, operation, &expected)?;
            if expected.is_empty()
                || continuation.proposals() != expected.as_slice()
                || continuation.options() != &options
            {
                return Err(invalid_state(
                    "zone continuation changed the original proposal or cause",
                ));
            }
        }
        (
            PendingInstruction::RecycleGraveyards { request },
            Operation::RecycleGraveyardsIntoLibraries { .. },
        ) => {
            zone_results::validate_recycle_graveyards_continuation(state, catalog, entry, request)?;
        }
        (PendingInstruction::Library { request }, Operation::Library { .. } | Operation::Explore) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::Private { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            },
        ) => request.validate(state, catalog, entry)?,
        (
            PendingInstruction::PrivateMove { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            },
        ) => request.validate(state, catalog, entry)?,
        (PendingInstruction::Throne { request }, Operation::DungeonThroneOfTheDeadThree) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::Tomb { request }, Operation::TombChoice { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::SeatDrawOffer { seat }, Operation::OfferSeatDraw { .. }) => {
            seat_draw_offer::slot(state, catalog, entry, *seat)?;
        }
        (PendingInstruction::Apnap { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::ApnapMove { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::CommittedSacrifice { request },
            Operation::CommittedSacrifice { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::AuraReturn { request }, operation) => {
            request.validate(state, catalog, entry, operation, &active_path)?;
        }
        (
            PendingInstruction::RevealedAura { receipt, choice },
            Operation::RevealLibraryTopFor { .. }
            | Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealCreatureOtherwiseMayBottom,
            },
        ) => {
            target_reveal::validate_aura_choice(
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                choice,
            )?;
        }
        (
            PendingInstruction::RevealedEntry {
                receipt,
                continuation,
                attachment,
            },
            Operation::RevealLibraryTopFor { .. }
            | Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealCreatureOtherwiseMayBottom
                    | LibraryInstruction::RevealLandTappedOtherwiseDraw
                    | LibraryInstruction::RevealTopToHandLoseManaValue
                    | LibraryInstruction::RevealTopToHandLife { .. }
                    | LibraryInstruction::RevealDefendingTopLandToHand,
            },
        ) => {
            target_reveal::validate_revealed_entry(
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                continuation,
            )?;
            if let Some(host) = attachment {
                target_reveal::validate_aura_host(
                    state,
                    catalog,
                    entry,
                    &active_path,
                    receipt,
                    host,
                )?;
            }
        }
        (PendingInstruction::Draw { request }, Operation::DrawByPublicCount { .. }) => {
            request.validate(state, catalog, entry, &active_path)?;
        }
        (PendingInstruction::Draw { request }, Operation::DrawAmount { amount })
            if amounts::uses_target_player_battlefield_count(amount) =>
        {
            request.validate(state, catalog, entry, &active_path)?;
        }
        (PendingInstruction::Draw { request }, Operation::ChooseCardsApnap { selection })
            if selection.action == crate::game::artifacts::ApnapAction::DiscardDrawCount =>
        {
            request.validate(state, catalog, entry, &active_path)?;
        }
        (
            PendingInstruction::Draw { request },
            Operation::DungeonMadWizardLair
            | Operation::Library { instruction: LibraryInstruction::RevealTopDrawIfCreature
                | LibraryInstruction::LookCreatureToHandOrDraw }
            | Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw }
            | Operation::Library { instruction: LibraryInstruction::Parley { .. } }
            | Operation::DiscardHandsDrawGreatest
            | Operation::OptionalWholeHandRedraw { .. }
            | Operation::DrawOpponentHandSurplus | Operation::DrawTargetOpponentHandSurplus
            | Operation::DrawRevealDiscardNonland | Operation::Draw { .. }
            | Operation::OfferSeatDraw { .. }
            | Operation::ApplyCreatureModifierPlan {
                plan: crate::game::artifacts::instruction::CreatureModifierPlan::GrowAndDrawIfToxic,
            }
            | Operation::DrawFor { .. }
            | Operation::DrawForSourceDeathCounter { .. }
            | Operation::PlaceCountersThenFollowup {
                followup: crate::game::artifacts::instruction::CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            }
            | Operation::EntrantPower { effect: crate::game::artifacts::instruction::EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters }
            | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
            | Operation::DrawForAttackAvoidingController
            | Operation::DrawFromResult { .. }
            | Operation::DrawAmount {
                amount: AmountExpr::Captured(super::artifacts::quantity::BoundAmountRef::PaidObject { .. }
                    | crate::game::artifacts::quantity::BoundAmountRef::CastManaColorCount
                    | super::artifacts::quantity::BoundAmountRef::CounterTargetManaValue
                    | crate::game::artifacts::quantity::BoundAmountRef::PaidAddonCount { .. }
                    | crate::game::artifacts::quantity::BoundAmountRef::TargetPlayerHandCount { slot: 0 }),
            }
            | Operation::DrawForAmount { .. }
            | Operation::DrawBySelfCombatD20
            | Operation::DrawControllerAndOpponents { .. }
            | Operation::ReturnLinkedWithSubtypeDraw { .. }
            | Operation::SelectFromHand {
                instruction: crate::game::artifacts::HandSelection::BottomThenDraw { .. }
                    | crate::game::artifacts::HandSelection::ShuffleSelectedThenDraw
            },
        ) => {
            request.validate(state, catalog, entry, &active_path)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::CounterUnlessPaid { target, price },
        ) => {
            conditional_counter::validate(state, entry, request, usize::from(*target), price)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::CounterUnlessPaidAmount { target, amount, result },
        ) => {
            let generic = conditional_counter::dynamic_amount(state, catalog, entry, usize::from(*target), amount)?;
            if result.is_some() {
                let price = conditional_counter::generic_price(generic)?;
                conditional_counter::validate(state, entry, request, usize::from(*target), &price)?;
            } else {
                conditional_counter::validate_dynamic(state, entry, request, usize::from(*target), generic)?;
            }
        }
        (
            PendingInstruction::OptionalMana { request },
            Operation::OfferOptionalManaPayment { .. } | Operation::OfferFlexibleManaPayment { .. },
        ) => {
            request.validate_operation(state, catalog, entry)?;
        }
        (PendingInstruction::ControlledAttachmentSet { request }, Operation::ControlledAttachmentSet { target: 0 }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::PutGraveyardTargetsInLibrary { request },
            Operation::PutGraveyardTargetsInLibrary { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::MadnessCast {
                exiled_object,
                path,
            },
            Operation::MadnessCastChoice { .. },
        ) => {
            if entry.object.source != Some(*exiled_object) {
                return Err(invalid_state(
                    "madness cast choice lost its bound exiled card",
                ));
            }
            state
                .validate_madness_exiled_card(entry.object.controller, *exiled_object)
                .map_err(|error| effect_error(entry, error))?;
            zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                path,
                *exiled_object,
                false,
            )?;
        }
        (
            PendingInstruction::Discover { request },
            Operation::Discover { .. }
            | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscoverMove { request },
            Operation::Discover { .. }
            | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::DamageThenReanimate { continuation, .. },
            Operation::ReanimateGraveyardTargetsWithSelfDamage,
        ) => {
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::ReturnOwnCommanderToHand { request },
            Operation::ReturnOwnCommanderToHand,
        ) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::OwnedCommanderManaValue { request },
            Operation::DrawAndLoseLifeByOwnedCommanderManaValue,
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::EffectMana, Operation::AddOneMana) => {}
        (PendingInstruction::WizardCast { request }, Operation::DungeonMadWizardLair) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::BoundedHandCast { request },
            Operation::BoundedHandCast { .. },
        ) => {
            request.validate_authored(state, catalog, entry)?;
        }
        (
            PendingInstruction::CastTargetedGraveyard { request },
            Operation::CastTargetedGraveyardSpell { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::Soulbond { request }, Operation::SoulbondChoice) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::CipherEncode { request }, Operation::EncodeCipher) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::CipherMove { request }, Operation::EncodeCipher) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::CipherCopy { request }, Operation::CastEncodedCopy) => {
            request.validate_copy(state, catalog, entry)?;
        }
        (PendingInstruction::Champion { request }, Operation::ChooseChampionExile { predicate, .. }) => {
            request.validate(state, catalog, entry, predicate)?;
        }
        (PendingInstruction::ChampionMove { selected, continuation }, Operation::ChooseChampionExile { predicate, .. }) => {
            champion::validate_move(state, catalog, entry, predicate, *selected, continuation)?;
        }
        (
            PendingInstruction::ChooseAttackingTokenDestinations { request },
            Operation::ChooseAttackingTokenDestinations { .. },
        ) => {
            request.validate(state, catalog, entry, operation)?;
        }
        (PendingInstruction::Echo { request }, Operation::Echo { price }) => {
            echo::validate(state, catalog, entry, request, price)?
        }
        (
            PendingInstruction::ChooseMana { request },
            Operation::ChooseManaAmount { amount, combination, colors, .. },
        ) => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            choose_mana::validate(state, catalog, entry, request, count, *combination, *colors)?;
        }
        (PendingInstruction::ChooseMana { request }, Operation::ChooseTurnMana { amount }) => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            choose_mana::validate(state, catalog, entry, request, count, false, [true; 5])?;
        }
        (PendingInstruction::ChooseMana { request }, Operation::OfferManaForOpponentsIslands) => {
            if choose_mana::optional_islands_request(state, catalog, entry)?.as_ref() != Some(request) {
                return Err(invalid_state("held mana differs from the live opponent land count"));
            }
        }
        (
            PendingInstruction::ChooseMana { request },
            Operation::ChooseMana {
                amount,
                combination,
                colors,
            },
        ) => {
            choose_mana::validate(state, catalog, entry, request, *amount, *combination, *colors)?;
        }
        (PendingInstruction::PublicLibraryPiles { request }, Operation::PublicLibraryPiles { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::ChooseOption { request }, Operation::ChooseOption { .. } | Operation::CollectiveSourceDamage { .. }
            | Operation::ReanimateAfterMill | Operation::BounceForPowerCounters | Operation::ReanimateAttacking | Operation::OfferLifeToCounterCast { .. }
            | Operation::MoveCounters { from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false }
            | Operation::DrawOpponentHandSurplus | Operation::ChooseControlRecipient { .. }
            | Operation::SpareBeforeDestruction { .. } | Operation::ChoosePublicObject { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::CopyRetarget { request },
            Operation::ChangeSingleSpellTarget | Operation::ChangeSingleStackTarget
            | Operation::RedirectStackTargetToSource { .. } | Operation::ChooseNewStackTargets | Operation::CopyStackItem {
                target_mode: StackCopyTargetMode::Retarget,
                ..
            },
        ) => {
            if !request.matches_operation(state, entry, operation)? {
                return Err(invalid_state("Retarget request changed its operation"));
            }
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::BasicLandType { request },
            Operation::ChooseBasicLandType { .. },
        ) => {
            let _ = request.slot(state, catalog, entry)?;
        }
        (
            PendingInstruction::CreatureType { request },
            Operation::ChooseCreatureType {
                effect: super::artifacts::CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | super::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { .. },
                ..
            },
        ) => {
            // Validates anchor, schema, target/actor liveness, exclusion, and empty prior
            // public answers until events.rs carries a creature-type choice event.
            let _ = request.slot(state, catalog, entry, &[])?;
        }
        (PendingInstruction::OptionalHandRedraw { request }, Operation::OptionalWholeHandRedraw { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscardHandsMove { request },
            Operation::DiscardRandomAmount { .. } | Operation::DiscardHands { .. } | Operation::DiscardHandsThenDraw { .. }
            | Operation::DiscardHandsDrawGreatest | Operation::ShuffleHandThenDraw { .. }
            | Operation::OptionalWholeHandRedraw { .. }
            | Operation::DrawRevealDiscardNonland,
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscardDrawUpTo { request },
            Operation::DiscardDrawUpTo { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::HandInspection { request }, Operation::InspectHandAndAct { action, .. })
            if request.action() == *action => {
            request.validate_authored(state, catalog, entry)?;
        }
        (
            PendingInstruction::HandInspectionMove { request },
            Operation::InspectHandAndAct { action, .. },
        ) if request.action() == *action => {
            request.validate_authored(state, catalog, entry)?;
        }
        (
            PendingInstruction::TargetLibraryInspection { request },
            Operation::InspectTargetLibrary { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::TargetLibraryInspectionMove { request },
            Operation::InspectTargetLibrary { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::Exploit { request }, Operation::Exploit) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::ChooseGraveyardOpponent { request },
            Operation::ChooseGraveyardCardToZone { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::ChooseGraveyardReturn { request },
            Operation::ChooseGraveyardCardToZone { spec },
        ) => {
            request.validate_spec(state, entry, spec)?;
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::GraveyardReturnZone { continuation },
            Operation::ChooseGraveyardCardToZone { spec },
        ) => {
            choose_graveyard_return::validate_exile_choice_zone(state, entry, spec, continuation)?;
            events::validate_zone_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::GraveyardReturnDrawZone { seat, continuation },
            Operation::ChooseGraveyardCardToZone { .. },
        ) => {
            events::validate_draw_continuation(state, catalog, *seat, cause(entry), continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::ExploitZone {
                sacrificed,
                controller,
                continuation,
                ..
            },
            Operation::Exploit,
        ) => {
            if *controller != entry.object.controller {
                return Err(invalid_state(
                    "exploit zone continuation belongs to a different controller",
                ));
            }
            let expected = ZoneProposal::for_object(state, *sacrificed, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            let options = events::ZoneOptions {
                cause: cause(entry),
                ..events::ZoneOptions::default()
            };
            if expected.origin != Zone::Battlefield
                || continuation.proposals() != [expected]
                || continuation.options() != &options
            {
                return Err(invalid_state(
                    "exploit zone continuation changed its original proposal or cause",
                ));
            }
        }
        (
            PendingInstruction::OptionalPayment { request },
            Operation::OfferOptionalPayment { .. },
        ) => {
            request.validate_operation(state, catalog, entry)?;
        }
        (PendingInstruction::RemoveCounters { request },
            Operation::RemoveChosenCounters { up_to_three, .. }) => {
            let subject = object_operand(target)?;
            if counter_placement::CounterRemovalChoice::prepare(state, entry, subject, *up_to_three)?
                .as_ref() != Some(request)
            {
                return Err(invalid_state("counter removal continuation changed"));
            }
        }
        (PendingInstruction::TimeTravel { request }, Operation::TimeTravel) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::ReturnKeywordCounterChoice { request },
            Operation::ReanimateOwnCreatureWithRider {
                rider: crate::game::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
            }) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::AdjustTargetCounterKinds { request },
            op @ (Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. })) => {
            request.validate(state,catalog,entry,counter_kind_choice::Rule::for_operation(op))?;
        }
        (PendingInstruction::Proliferate { request }, Operation::ProliferateForCreatureArrivals) => {
            if proliferate::remaining_for_creature_arrivals(state, catalog, entry)?.1 == 0 {
                return Err(invalid_state("Repeated proliferate no longer has a remaining choice"));
            }
            request.validate_stage(state, entry, false)?;
            request.validate(state, entry)?;
        }
        (PendingInstruction::Proliferate { request }, Operation::Proliferate | Operation::ProliferateThenPhaseOut) => {
            request.validate_stage(state, entry, matches!(operation, Operation::ProliferateThenPhaseOut))?;
            request.validate(state, entry)?;
        }
        (PendingInstruction::DungeonCreatureUntap { request }, Operation::UntapControlledCreaturesAfterDungeon) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::ChooseUntapLands { request },
            Operation::ChooseUntapLands {
                maximum,
                controller_scope,
            },
        ) => {
            if request.maximum() != *maximum || request.controller_scope() != *controller_scope {
                return Err(invalid_state(
                    "choose_untap_lands continuation differs from its active instruction",
                ));
            }
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::RevealColoredHand { request },
            Operation::RevealColoredHandThenEffect { color, followup },
        ) => {
            if request.color() != *color || request.followup() != followup {
                return Err(invalid_state(
                    "reveal_colored_hand continuation differs from its active instruction",
                ));
            }
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::RevealColoredHandThenEffect {
                color: Some(color),
                followup:
                    crate::game::artifacts::ColoredHandFollowup::CounterUnlessPay {
                        target,
                        generic_coefficient,
                    },
            },
        ) => {
            let generic = reveal_colored_hand::scaled_disclosure_amount(
                state, catalog, entry, *color, *generic_coefficient,
            )?;
            conditional_counter::validate_dynamic(
                state,
                entry,
                request,
                usize::from(*target),
                generic,
            )?;
        }
        (PendingInstruction::SearchDepartedName { request }, Operation::SearchDepartedNameAcrossZones { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::SearchNamed { request },
            Operation::SearchNamedLibraryOrGraveyard { .. }
            | Operation::SearchTargetNamedLibrary { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::SearchPartition { request },
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { .. } },
        ) => request.validate(state, catalog, entry)?,
        (PendingInstruction::Clash { request },
            Operation::Library { instruction: LibraryInstruction::Clash { .. } }) =>
            request.validate(state, catalog, entry)?,
        (PendingInstruction::CumulativeUpkeep { request }, Operation::CumulativeUpkeepHybrid { colors }) =>
            cumulative_upkeep::validate_hybrid(state, entry, request, *colors)?,
        (
            PendingInstruction::CumulativeUpkeep { request },
            Operation::CumulativeUpkeep { cost_per_counter },
        ) => {
            cumulative_upkeep::validate(state, catalog, entry, request, cost_per_counter)?;
        }
        (
            PendingInstruction::CumulativeUpkeepLife { request },
            Operation::CumulativeUpkeepLife { life_per_counter },
        ) => request.validate(state, entry, *life_per_counter)?,
        (PendingInstruction::CumulativeUpkeepUnits { request }, Operation::CumulativeUpkeepUnits { cost }) =>
            request.validate(state, entry, *cost)?,
        (PendingInstruction::CumulativeUpkeepAddMana {request},Operation::CumulativeUpkeepAddMana {color}) =>
            request.validate(state,entry,*color)?,
        (
            PendingInstruction::CumulativeUpkeepObjects { request },
            Operation::CumulativeUpkeepObjects { .. },
        ) => request.validate(state, catalog, entry)?,
        (PendingInstruction::Extort { request }, Operation::Extort) => {
            optional::validate_optional_hybrid_wb_mana(
                entry,
                request,
                entry.object.controller,
                &ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                "extort payment lost its exact anchor, controller, or {W/B} price",
            )?;
        }
        (
            PendingInstruction::ModularTransfer {
                actor,
                source,
                target,
                count,
            },
            Operation::OfferModularCounterTransfer { target: op_target },
        ) => {
            if *actor != entry.object.controller
                || entry.object.source != Some(*source)
                || target != op_target
                || *count == 0
                || modular_source_plus_one_counters(state, *source) != *count
            {
                return Err(invalid_state(
                    "modular counter transfer continuation lost its source, target, actor, or +1/+1 counter count",
                ));
            }
        }
        (
            PendingInstruction::GraftTransfer {
                actor,
                source,
                destination,
            },
            Operation::OfferGraftCounterMovement,
        ) => {
            let event_object = resolve_live_event_object(
                state,
                entry,
                EventObjectRef::EntryObject,
                "offer_graft_counter_movement",
            )?;
            if *actor != entry.object.controller
                || entry.object.source != Some(*source)
                || event_object != Some(*destination)
                || *source == *destination
                || !live_graft_source_has_plus_one_counter(state, *source)
                || !is_live_battlefield_object(state, *destination)
            {
                return Err(invalid_state(
                    "graft counter transfer continuation lost its source, entering permanent, actor, or +1/+1 counter",
                ));
            }
        }
        (PendingInstruction::RingBearerChoice { request }, Operation::TemptWithTheRing) => {
            request.validate(state, catalog, entry.object.controller)?;
        }
        (
            PendingInstruction::VentureRoomChoice { request },
            Operation::VentureIntoDungeon | Operation::VentureIntoUndercity,
        ) => {
            let (mode, actor) = if matches!(operation, Operation::VentureIntoUndercity) {
                (dungeon::VentureMode::Undercity, events::initiative::beneficiary(state, catalog, entry)?)
            } else {
                (dungeon::VentureMode::Ordinary, entry.object.controller)
            };
            if request.mode() != mode {
                return Err(invalid_state("dungeon continuation changed its venture mode"));
            }
            dungeon::rooms::validate_choice(catalog, state, request, actor)?;
        }
        (
            PendingInstruction::Connive {
                actor,
                permanent,
                count,
                path: _,
                domain,
            },
            Operation::Connive {
                card,
                player,
                count: op_count,
            },
        ) => {
            let expected = if *card == ConniveCardRef::EquippedCombatDealer {
                connive::equipped_subject(state, entry)?.1
            } else { *op_count };
            if *count == 0 || *count != expected {
                return Err(invalid_state("connive continuation lost its committed count"));
            }
            if !state.player(*actor).is_ok_and(|seat| seat.in_game)
                || domain.actor() != *actor
                || domain.owner() != *actor
                || domain.scope() != PrivateZoneScope::Hand
                || domain.subjects().is_empty()
            {
                return Err(invalid_state(
                    "connive continuation lost its authorized hand domain",
                ));
            }
            let current = state.inspect_private_domain(*actor, *actor, PrivateZoneScope::Hand)
                .map_err(|error| effect_error(entry, error))?;
            if current != *domain {
                return Err(invalid_state("Connive continuation changed the committed hand domain"));
            }
            match card {
                ConniveCardRef::Source => {
                    if entry.object.source != Some(*permanent) {
                        return Err(invalid_state(
                            "connive continuation lost its source permanent",
                        ));
                    }
                }
                ConniveCardRef::EquippedCombatDealer => {
                    if connive::equipped_subject(state, entry)?.0 != *permanent {
                        return Err(invalid_state("Connive continuation changed the original wearer"));
                    }
                }
                ConniveCardRef::Target { slot } => {
                    if entry.object.targets.get(usize::from(*slot))
                        != Some(&Target::Object { object: *permanent })
                    {
                        return Err(invalid_state("connive continuation lost its original target permanent"));
                    }
                }
            }
            match player {
                ConnivePlayerRef::SourceConniveController => {
                    if bindings::bound_object_controller(state, entry, *permanent)? != Some(*actor) {
                        return Err(invalid_state(
                            "connive continuation changed its controlling seat",
                        ));
                    }
                }
                ConnivePlayerRef::TargetCurrentController { slot } => {
                    let object = object_operand(entry.object.targets.get(usize::from(*slot)).copied())?;
                    if bindings::bound_object_controller(state, entry, object)? != Some(*actor) {
                        return Err(invalid_state("connive continuation changed its target controller"));
                    }
                }
            }
            state
                .validate_private_selection(domain, &[])
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::FaceDownChoice {actor,domain,..}, Operation::ManifestHand | Operation::CloakTopFiveChooseTwo) => {
            let allowed = match operation {
                Operation::ManifestHand => domain.scope() == PrivateZoneScope::Hand,
                _ => domain.scope() == (PrivateZoneScope::LibraryTop { requested:5 })
                    && domain.subjects().iter().all(|&object| state.library_known_to(*actor,object)),
            };
            if !allowed || *actor != entry.object.controller || domain.owner()!=*actor || domain.actor()!=*actor
                || domain.subjects().is_empty() || !state.player(*actor)?.in_game
            { return Err(invalid_state("face-down selection lacks its bound controller or private domain")); }
            state.validate_private_selection(domain,&[])?;
        }
        (
            PendingInstruction::ManifestDread {
                actor,
                path: _,
                domain,
            },
            op @ (Operation::ManifestDread | Operation::ManifestDreadAttachSource
                | Operation::ManifestDreadWithCounters { .. } | Operation::ManifestForTargetController { dread: true }),
        ) => {
            let expected = if matches!(op, Operation::ManifestForTargetController { .. }) {
                manifest::target_controller(state, catalog, entry)?
            } else { Some(entry.object.controller) };
            if Some(*actor) != expected
                || !state.player(*actor).is_ok_and(|seat| seat.in_game)
                || domain.actor() != *actor
                || domain.owner() != *actor
                || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 })
                || domain.subjects().len() != 2
            {
                return Err(invalid_state(
                    "manifest dread continuation lost its authorized top-2 library domain",
                ));
            }
            if !domain
                .subjects()
                .iter()
                .all(|&reference| state.library_known_to(*actor, reference))
            {
                return Err(invalid_state(
                    "manifest dread continuation lost its private look knowledge",
                ));
            }
            state
                .validate_private_selection(domain, &[])
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::AmassArmy { actor, candidates, .. }, Operation::Amass { amount, .. }) => {
            let expected = tokens::amass_options(state, catalog, entry.object.controller)?;
            if *actor != entry.object.controller || expected.len() < 2 || *candidates != expected {
                return Err(invalid_state("amass lost its exact controlled Army cohort"));
            }
            amounts::magnitude(state, catalog, entry, amount)?;
        }
        (
            PendingInstruction::PopulateChoice { actor, candidates, .. },
            Operation::Populate | Operation::PopulateWithHasteAndCleanup,
        ) => {
            let expected = tokens::populate_candidates(state, catalog, entry.object.controller)?;
            if *actor != entry.object.controller || expected.len() < 2 || *candidates != expected {
                return Err(invalid_state("populate continuation lost its exact controlled creature tokens"));
            }
        }
        (
            PendingInstruction::BolsterTie { actor, candidates, amount, .. },
            op @ (Operation::Bolster { .. }
            | Operation::BolsterArtifactTokenNames
            | Operation::BolsterTappedCreatures),
        ) => {
            let (count, expected) = bolster_options(state, catalog, entry, op)?;
            if *actor != entry.object.controller || count == 0 || *amount != count
                || expected.len() < 2 || *candidates != expected
            {
                return Err(invalid_state("bolster tie lost its minimum toughness cohort"));
            }
        }
        (
            PendingInstruction::ChooseDamageSource { request },
            Operation::ChooseDamageSource {
                source_predicate, ..
            },
        ) => {
            if request.actor != entry.object.controller {
                return Err(invalid_state(
                    "choose_damage_source continuation belongs to a different controller",
                ));
            }
            if request.candidates.is_empty() {
                return Err(invalid_state(
                    "choose_damage_source continuation has no offered candidates",
                ));
            }
            let distinct: std::collections::BTreeSet<_> =
                request.candidates.iter().copied().collect();
            if distinct.len() != request.candidates.len() {
                return Err(invalid_state(
                    "choose_damage_source continuation repeats a candidate incarnation",
                ));
            }
            let expected =
                choose_damage_source_candidates(state, catalog, entry, source_predicate)?;
            if expected != request.candidates {
                return Err(invalid_state(
                    "choose_damage_source candidate set changed before selection",
                ));
            }
        }
        (
            PendingInstruction::ChooseExiledForPlay { request },
            Operation::ExileTopAndChooseForPlay { duration, .. },
        ) => {
            if request.duration != *duration {
                return Err(invalid_state(
                    "exile-top chosen-play continuation lost its authored duration",
                ));
            }
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::DestroyAllReplacement { continuation, .. },
            op @ (Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::SpareBeforeDestruction { .. } | Operation::DestroyEventObject { .. } | Operation::ChoosePublicObject { choice: crate::game::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | crate::game::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }),
        ) => {
            let expected = sweep_proposals(state, catalog, entry, op)?;
            if expected.is_empty() || continuation.proposals() != expected.as_slice()
                || !continuation.companions().is_empty()
            {
                return Err(invalid_state("destruction changed its original proposals"));
            }
            events::validate_destruction_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::DestroyAllReplacement { continuation, .. },
            Operation::DestroyAllWithFollowup {
                batch,
                scope: _,
                followup,
            },
        ) => {
            followup.validate()?;
            ensure_supported_destroy_all_followup(catalog, followup)?;
            let expected =
                batch::destruction_event_proposals(state, catalog, entry, batch, cause(entry))?;
            if expected.is_empty()
                || continuation.proposals() != expected.as_slice()
                || !continuation.companions().is_empty()
            {
                return Err(invalid_state(
                    "destroy-all replacement continuation changed its original proposals",
                ));
            }
            events::validate_destruction_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::Optional { request }, Operation::OptionalControlled { optional })
            if effect.branch.is_none() =>
        {
            request.validate(entry, optional)?;
            if !optional::result_available(state, catalog, entry)? {
                return Err(invalid_state("optional reply was already consumed this turn"));
            }
            let actor = if optional.is_optional_declared_attacker_token() {
                tokens::declared_attack::actor(state, entry)?
            } else {
                batch::bound_player(state, catalog, entry, &optional.actor)?
            };
            if actor != Some(request.actor()) {
                return Err(invalid_state(
                    "optional reply belongs to a different affected player",
                ));
            }
        }
        _ => {
            return Err(invalid_state(
                "effect continuation does not match the active operation",
            ));
        }
    }
    Ok(())
}

fn creature_type_set_subtypes_recipients(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: super::artifacts::CreatureTypeTargetSet,
) -> Result<Vec<ObjectRef>, Error> {
    use super::artifacts::CreatureTypeTargetSet;
    match targets {
        CreatureTypeTargetSet::SourceZoneObject => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            let Ok(card) = state.object(source) else {
                return Ok(Vec::new());
            };
            if card.zone == Zone::Battlefield && !card.phased_out {
                Ok(vec![source])
            } else {
                Ok(Vec::new())
            }
        }
        CreatureTypeTargetSet::Target0 => {
            let Some(Target::Object { object }) = bindings::current_bound_target(state, entry, 0)?
            else {
                return Ok(Vec::new());
            };
            let Ok(card) = state.object(object) else {
                return Ok(Vec::new());
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(Vec::new());
            }
            let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
                return Ok(Vec::new());
            };
            if facts.has_type(CardType::Creature) {
                Ok(vec![object])
            } else {
                Ok(Vec::new())
            }
        }
        CreatureTypeTargetSet::SourceEnchantedPermanent => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            // Note: Aura LKI after source departure (CR 608.2h) is a known remaining gap.
            Ok(attached_permanent::resolve_attached_permanent(
                state,
                catalog,
                source,
                &[CardType::Creature],
                None,
            )?
            .into_iter()
            .collect())
        }
        CreatureTypeTargetSet::BattlefieldCreatures { controller_only } => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: if controller_only {
                    ControllerRelation::ContextController
                } else {
                    ControllerRelation::Any
                },
                types_any: vec![CardType::Creature],
                ..Default::default()
            };
            layers::select_battlefield(state, catalog, &predicate, match_context(entry))
        }
    }
}

pub(crate) fn resume_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
    grant: scheduler::NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("effects.resume");
    validate_continuation_binding(state, catalog, entry, &effect)?;
    let scoped = match splice_step_frame(catalog, entry)? {
        Some(SpliceStep::Frame(frame)) => Some(frame),
        Some(SpliceStep::Exhausted) => {
            return Err(invalid_state(
                "effect continuation lies past the end of spliced instructions",
            ));
        }
        None => modal_occurrence::frame(catalog, entry)?,
    };
    if let Some(scoped_entry) = scoped.as_ref() {
        let mut inner = effect;
        inner.frame = InstructionFrame::from(scoped_entry);
        let progress = resume_instruction_inner(state, catalog, scoped_entry, inner, selection, grant)?;
        return Ok(rebind_pending_frame(progress, entry));
    }
    resume_instruction_inner(state, catalog, entry, effect, selection, grant)
}

fn resume_instruction_inner(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
    grant: scheduler::NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    let ordered = effect
        .pending
        .owned_path()
        .cloned()
        .or_else(|| effect.instruction_path.clone());
    let approved = effect.approved;
    let branch = effect.branch;
    let progress = match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            if let Some(path) = ordered.as_ref()
                && entry.reflexive_body.is_empty()
                && matches!(path::operation_at(catalog, entry, path)?, Operation::CollectiveSourceDamage { .. })
            {
                return choose_option::finish_collective(state, catalog, entry, path, progress);
            }
            if let Some(path) = ordered.as_ref() && entry.reflexive_body.is_empty() {
                let operation = path::operation_at(catalog, entry, path)?;
                normalized::finish_damage_for_operation(state, catalog, entry, progress, operation)
            } else {
                finish_damage(state, catalog, entry, progress)
            }
        }
        PendingInstruction::Throne { request } => request.resume(state, catalog, entry, selection),
        PendingInstruction::Zone { continuation } => {
            let recovered;
            let zone_path = if ordered.is_none()
                && reanimation::is_followup_return(continuation_operation(catalog, entry, None, branch)?)
            {
                recovered = match branch {
                    Some(_) => legacy_optional_child_path(entry)?,
                    None => InstructionPath::flat(entry.instruction)
                        .ok_or_else(|| invalid_state("reanimation has no stable root path"))?,
                };
                Some(&recovered)
            } else {
                ordered.as_ref()
            };
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_zone_change(state, catalog, entry, zone_path, progress)
        }
        PendingInstruction::RecycleGraveyards { request } => {
            let selected = scheduler::decode_zone_choice(request.continuation.choice(), selection)?;
            match zone_results::resume_recycle_graveyards_into_libraries(
                state, catalog, entry, request, selected,
            )? {
                zone_results::RecycleGraveyardsStep::Complete(effect) => Ok(effect),
                zone_results::RecycleGraveyardsStep::Awaiting(request) => Ok(pending_effect(
                    entry,
                    PendingInstruction::RecycleGraveyards { request },
                )),
            }
        }
        PendingInstruction::Library { request } if request.prefix_kind().is_some() => {
            request.resume_prefix(state, catalog, entry, selection, grant)
        }
        PendingInstruction::Library { request } => {
            request.resume(state, catalog, entry, selection)?;
            Ok(completed(true))
        }
        PendingInstruction::Private { request } => {
            request.commit_reply(state, catalog, entry, selection, grant)
        }
        PendingInstruction::PrivateMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            request.resume(state, catalog, entry, answer)
        }
        PendingInstruction::Apnap { request } => {
            match request.commit_reply(state, catalog, entry, selection, grant)? {
                private_selection::ApnapStep::Draw(progress) => Ok(*progress),
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::ApnapMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            match request.resume(state, catalog, entry, answer)? {
                private_selection::ApnapStep::Draw(progress) => Ok(*progress),
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::Tomb { request } => request.resume(state, catalog, entry, selection, grant),
        PendingInstruction::CommittedSacrifice { request } => {
            match request.resume(state, catalog, entry, selection, grant)? {
                committed_sacrifice::SacrificeStep::Complete(applied) => Ok(completed(applied)),
                committed_sacrifice::SacrificeStep::Pending(next) => Ok(pending_effect(
                    entry,
                    PendingInstruction::CommittedSacrifice { request: next },
                )),
            }
        }
        PendingInstruction::Draw { request } => {
            request.resume(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::SeatDrawOffer { seat } => {
            seat_draw_offer::resume(state, catalog, entry, seat, grant.actor(), selection)
        }
        PendingInstruction::AuraReturn { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("Aura return has no authored path"))?;
            request.resume(state, catalog, entry, path, selection, grant)
        }
        PendingInstruction::RevealedAura { receipt, choice } => {
            let selected =
                scheduler::replies::decode_selection_cards(selection, &choice.candidates, 1, 1)?;
            let authored = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("Aura host reply has no authored path"))?;
            target_reveal::accepted_aura_host(
                state,
                catalog,
                entry,
                receipt,
                choice,
                selected[0],
                authored,
                grant,
            )
        }
        PendingInstruction::RevealedEntry {
            receipt,
            continuation,
            attachment,
        } => {
            let answer = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, continuation, answer)
                .map_err(|error| effect_error(entry, error))?;
            target_reveal::finish_revealed_entry(
                state, catalog, entry, receipt, attachment, progress,
            )
        }
        PendingInstruction::CounterPayment { request } => {
            if let Operation::CounterUnlessPaidAmount { result: Some(result), .. } =
                continuation_operation(catalog, entry, ordered.as_ref(), branch)?
            {
                return conditional_counter::resume_result(state, catalog, entry, request, selection, result);
            }
            conditional_counter::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::OptionalMana { request } => {
            let mut progress = request.resume(state, catalog, entry, selection)?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::Soulbond { request } => {
            let paired = request.resume(state, catalog, entry, selection, grant.actor())?;
            Ok(completed(paired))
        }
        PendingInstruction::CipherEncode { request } => {
            request.resume(state, catalog, entry, selection, grant)
        }
        PendingInstruction::CipherMove { request } => request.resume(state, catalog, entry, selection),
        PendingInstruction::CipherCopy { request } => request.resume_copy(state, catalog, entry, selection, &grant),
        PendingInstruction::Champion { request } => {
            let Operation::ChooseChampionExile { pair, .. } =
                continuation_operation(catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("champion choice lost its authored effect")); };
            let selected = request.selected(selection, grant.actor())?;
            champion::start_move(state, catalog, entry, *pair, &request, selected)
        }
        PendingInstruction::ChampionMove { selected, continuation } => {
            let Operation::ChooseChampionExile { pair, .. } =
                continuation_operation(catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("champion movement lost its authored effect")); };
            champion::resume_move(state, catalog, entry, *pair, selected, continuation, selection)
        }
        PendingInstruction::ChooseAttackingTokenDestinations { request } => {
            let operation = continuation_operation(catalog, entry, ordered.as_ref(), branch)?;
            let applied = request.resume(state, catalog, entry, operation, selection, grant.actor())?;
            Ok(completed(applied))
        }
        PendingInstruction::ControlledAttachmentSet { request } => request.resolve(state, catalog, entry, selection),
        PendingInstruction::PutGraveyardTargetsInLibrary { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor(), ordered.as_ref())
        }
        PendingInstruction::WizardCast { request } => {
            request.resume(state, catalog, entry, &grant, selection)
        }
        PendingInstruction::BoundedHandCast { request } => {
            request.resume(state, catalog, entry, selection, &grant)
        }
        PendingInstruction::CastTargetedGraveyard { request } => {
            cast_targeted_graveyard::resume_cast_targeted_graveyard(
                state, catalog, entry, request, selection,
            )
        }
        PendingInstruction::MadnessCast {
            exiled_object,
            path,
        } => {
            let cast_instead = scheduler::replies::decode_binary_choice(
                selection,
                scheduler::replies::MADNESS_CAST,
                "cast",
                "decline",
            )?;
            let redirect = zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                &path,
                exiled_object,
                cast_instead,
            )?;
            if redirect.is_some() {
                if !state.has_live_madness(entry.object.controller, exiled_object) {
                    return Err(invalid_state(
                        "madness cast selection lost its live exile designation",
                    ));
                }
                Ok(completed(true))
            } else {
                let proposal =
                    zone_results::decline_madness_to_graveyard(state, entry, exiled_object)?;
                let options = events::ZoneOptions {
                    cause: cause(entry),
                    ..events::ZoneOptions::default()
                };
                let progress =
                    events::prepare_zone_with_options(state, catalog, vec![proposal], options)
                        .map_err(|error| effect_error(entry, error))?;
                let events::ZoneProgress::Complete(draft) = progress else {
                    return Err(effect_error(
                        entry,
                        events::EventError::Unsupported(
                            "madness decline encountered an unresolved zone replacement choice",
                        ),
                    ));
                };
                let arrivals = events::commit_zone_change_with_demands(
                    state,
                    catalog,
                    draft,
                    std::collections::BTreeMap::new(),
                )
                .map_err(|error| effect_error(entry, error))?;
                Ok(completed(!arrivals.is_empty()))
            }
        }
        PendingInstruction::DiscoverMove { request } => {
            if request.zone.choice().actor != grant.actor() {
                return Err(invalid_state("Discover replacement changed owner"));
            }
            request.resume(state, catalog, entry, selection)
        }
        PendingInstruction::Discover { request } => {
            if request.actor() != grant.actor() {
                return Err(invalid_state("Discover changed chooser"));
            }
            request.resume_declared(state, catalog, entry, selection, &grant)
        }
        PendingInstruction::DamageThenReanimate {
            continuation,
            targets,
            path,
        } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            conditional_zone_moves::finish_reanimate_damage(
                state, catalog, entry, progress, targets, path,
            )
        }
        PendingInstruction::ReturnOwnCommanderToHand { request } => {
            own_commander::resume_return_own_commander_to_hand(
                state, catalog, entry, request, selection,
            )
        }
        PendingInstruction::OwnedCommanderManaValue { request } => {
            own_commander::resume_owned_commander_mv_draw_lose_life(
                state, catalog, entry, request, selection,
            )
        }
        PendingInstruction::EffectMana => {
            let bundle = effect_mana_selection(selection)?;
            events::produce_effect_mana(state, catalog, entry, bundle)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        PendingInstruction::Echo { request } => {
            echo::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::ChooseMana { request } => {
            if let Operation::ChooseManaAmount { restriction: Some(restriction), .. } =
                continuation_operation(catalog, entry, ordered.as_ref(), branch)?
            {
                let bundle = request.decode_selection(selection)?;
                events::produce_fixed_effect_mana(
                    state, catalog, entry, entry.object.controller, bundle,
                    crate::game::artifacts::ManaRetention::EndOfStep, Some(restriction.clone()),
                ).map_err(|error| effect_error(entry, error))?;
                Ok(completed(true))
            } else {
                choose_mana::resume(state, catalog, entry, request, selection)
            }
        }
        PendingInstruction::PublicLibraryPiles { request } => {
            return request.resume(state, catalog, entry, selection, grant.actor());
        }
        PendingInstruction::ChooseOption { request } => {
            let mut progress = request.resume(state, catalog, entry, selection, grant.actor())?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::CopyRetarget { request } => {
            let copied = request.resume(state, catalog, entry, selection, grant.actor())?;
            Ok(completed(copied))
        }
        PendingInstruction::BasicLandType { request } => {
            let active_path = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("basic land type reply lost its authored path"))?;
            let chosen = request.answer(state, catalog, entry, grant.actor(), selection)?;
            let Operation::ChooseBasicLandType { targets, .. } =
                path::operation_at(catalog, entry, active_path)?
            else {
                return Err(invalid_state(
                    "basic land type reply lost its authored parent",
                ));
            };
            let recipients = match targets {
                super::artifacts::instruction::BasicLandTypeTargetSet::Target0 => {
                    match bindings::current_bound_target(state, entry, 0)? {
                        Some(Target::Object { object }) => vec![object],
                        _ => return Ok(completed(false)),
                    }
                }
                super::artifacts::instruction::BasicLandTypeTargetSet::ControlledLands => {
                    let controller = entry.object.controller;
                    let mut out = Vec::new();
                    for card in state.battlefield() {
                        if card.controller != controller || card.phased_out {
                            continue;
                        }
                        if layers::current_characteristics(state, catalog, card.reference())?
                            .is_some_and(|facts| facts.has_type(CardType::Land))
                        {
                            out.push(card.reference());
                        }
                    }
                    out
                }
            };
            let applied = layers::set_basic_land_type_until_end_of_turn(
                state, catalog, &recipients, chosen,
            )?;
            Ok(completed(applied))
        }
        PendingInstruction::CreatureType { request } => {
            let active_path = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("creature type reply lost its authored path"))?;
            match request.answer(state, catalog, entry, &[], grant.actor(), selection)? {
                creature_type::Step::Next(_) => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "multi-seat creature type choice requires public choice event journal in events.rs",
                )),
                creature_type::Step::Apply(answers) => {
                    let [(_, chosen)] = answers.as_slice() else {
                        return Err(invalid_state(
                            "single-seat creature type reply must contain one answer",
                        ));
                    };
                    let Operation::ChooseCreatureType { effect, .. } =
                        path::operation_at(catalog, entry, active_path)?
                    else {
                        return Err(invalid_state(
                            "creature type reply lost its authored parent",
                        ));
                    };
                    if let super::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } = effect {
                        let actor = entry.object.controller;
                        let count = creature_type::controlled_creatures_of_type(state,catalog,actor,chosen)?;
                        events::emit_caused(state,cause(entry).ok_or_else(|| invalid_state("Creature type choice lost its announcement"))?,EventKind::Scheduler(
                            scheduler::SchedulerEvent::CreatureSubtypeChosen {
                                actor, stack:entry.id, path:active_path.clone(), subtype:chosen.clone(),
                            },
                        )).map_err(|error| effect_error(entry,error))?;
                        return create_token_for(state,catalog,entry,token,count,None,false,false,None);
                    }
                    let super::artifacts::CreatureTypeChoiceEffect::SetSubtypes { targets } =
                        effect
                    else {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "creature type payload requires dedicated executor and secondary continuation",
                        ));
                    };
                    let recipients = creature_type_set_subtypes_recipients(
                        state, catalog, entry, *targets,
                    )?;
                    // TODO(events): publish authoritative public choice event once events.rs
                    // adds a creature-type choice occurrence.
                    let applied = layers::set_creature_type_until_end_of_turn(
                        state,
                        catalog,
                        &recipients,
                        chosen.clone(),
                    )?;
                    Ok(completed(applied))
                }
            }
        }
        PendingInstruction::OptionalHandRedraw { request } => {
            request.resume(state, catalog, entry, grant.actor(), selection)
        }
        PendingInstruction::DiscardHandsMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            request.resume(state, catalog, entry, answer)
        }
        PendingInstruction::DiscardDrawUpTo { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::HandInspection { request } => {
            let progress = request.resume_step(state, catalog, entry, grant.actor(), selection)?;
            adapt_hand_inspection_progress(state, catalog, entry, progress)
        }
        PendingInstruction::HandInspectionMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            let progress = request.resume_step(state, catalog, entry, answer)?;
            adapt_hand_inspection_progress(state, catalog, entry, progress)
        }
        PendingInstruction::TargetLibraryInspection { request } => {
            let progress = request.resume_step(state, catalog, entry, grant.actor(), selection)?;
            adapt_target_library_inspection_progress(entry, progress)
        }
        PendingInstruction::TargetLibraryInspectionMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            let progress = request.resume_step(state, catalog, entry, answer)?;
            adapt_target_library_inspection_progress(entry, progress)
        }
        PendingInstruction::ChooseGraveyardOpponent { request } => {
            request.resume(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::ChooseGraveyardReturn { request } => {
            match request.resume(state, catalog, entry, selection, grant.actor())? {
                choose_graveyard_return::ChooseGraveyardReturnStep::Complete { applied } => {
                    Ok(completed(applied))
                }
                choose_graveyard_return::ChooseGraveyardReturnStep::AwaitingZone {
                    continuation,
                } => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnZone { continuation },
                )),
            }
        }
        PendingInstruction::GraveyardReturnZone { continuation } => {
            let Operation::ChooseGraveyardCardToZone { spec } =
                continuation_operation(catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("graveyard zone continuation lost its instruction")) };
            let exile_subject = choose_graveyard_return::validate_exile_choice_zone(
                state, entry, spec, &continuation,
            )?;
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            match events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    Ok(completed(choose_graveyard_return::commit_selected_zone(
                        state, catalog, entry, spec, draft, exile_subject,
                    )?))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnZone { continuation },
                )),
            }
        }
        PendingInstruction::GraveyardReturnDrawZone { seat, continuation } => {
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            match events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    let result = events::commit_draw_one(
                        state,
                        catalog,
                        seat,
                        events::DrawMode::DuringPlay,
                        Some(draft),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    Ok(completed(!matches!(result, events::DrawResult::Empty | events::DrawResult::Prohibited)))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnDrawZone { seat, continuation },
                )),
            }
        }
        PendingInstruction::Exploit { request } => {
            match request.resume(state, catalog, entry, selection, grant.actor())? {
                exploit::ExploitStep::Complete(outcome) => {
                    exploit::publish_outcome(state, catalog, entry, &outcome)?;
                    Ok(completed(outcome.applied()))
                }
                exploit::ExploitStep::AwaitingZone {
                    source,
                    sacrificed,
                    controller,
                    continuation,
                } => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::ExploitZone {
            source,
            sacrificed,
            controller,
            continuation,
        } => {
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            match events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    let arrivals = events::commit_zone_change_with_demands(
                        state,
                        catalog,
                        draft,
                        std::collections::BTreeMap::new(),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    let outcome =
                        exploit::finish_sacrifice(source, sacrificed, controller, &arrivals);
                    exploit::publish_outcome(state, catalog, entry, &outcome)?;
                    Ok(completed(outcome.applied()))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::OptionalPayment { request } => {
            let mut progress = request.resume(state, catalog, entry, grant.actor(), selection)?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::RemoveCounters { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::TimeTravel { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::ReturnKeywordCounterChoice { request } => {
            request.commit(state, catalog, entry, grant.actor(), selection)
        }
        PendingInstruction::AdjustTargetCounterKinds { request } => {
            request.resolve(state, catalog, entry, grant.actor(), selection)
        }
        PendingInstruction::Proliferate { request } => {
            let operation = continuation_operation(catalog, entry, ordered.as_ref(), branch)?;
            if matches!(operation, Operation::ProliferateForCreatureArrivals) {
                let (path, remaining) = proliferate::remaining_for_creature_arrivals(state, catalog, entry)?;
                if remaining == 0 {
                    return Err(invalid_state("Repeated proliferate already finished"));
                }
                let slot = request.slot(state, entry)?;
                grant.seal_repeated_effect_choice(state, entry, &path, slot, selection)?;
                let progress = request.resolve_stage(state, catalog, entry, selection, grant.actor(), false)?;
                if remaining > 1 && let Some(request) = proliferate::ProliferateChoice::prepare(state, entry)? {
                    return Ok(pending_effect(entry, PendingInstruction::Proliferate { request }));
                }
                return Ok(progress);
            }
            request.resolve_stage(state, catalog, entry, selection, grant.actor(),
                matches!(operation, Operation::ProliferateThenPhaseOut))
        }
        PendingInstruction::ChooseUntapLands { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::DungeonCreatureUntap { request } => {
            request.resume(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::RevealColoredHand { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::SearchDepartedName { request } => {
            return request.resume(state, catalog, entry, selection, grant);
        }
        PendingInstruction::SearchNamed { request } => {
            let applied = request.resume(state, catalog, entry, selection)?;
            Ok(completed(applied))
        }
        PendingInstruction::SearchPartition { request } => {
            request.resume(state, catalog, entry, selection, grant)
        }
        PendingInstruction::Clash { request } => {
            request.resume(state, catalog, entry, selection, grant)
        }
        PendingInstruction::CumulativeUpkeepUnits { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("Unit upkeep lost its authored path"))?;
            request.resume(state, catalog, entry, path, selection)
        }
        PendingInstruction::CumulativeUpkeepAddMana {request} => {
            let path=ordered.as_ref().ok_or_else(|| invalid_state("mana upkeep lost its authored path"))?;
            request.resume(state,catalog,entry,path,selection)
        }
        PendingInstruction::CumulativeUpkeepLife { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("life upkeep lost its instruction path"))?;
            request.resume(state, catalog, entry, path, selection)
        }
        PendingInstruction::CumulativeUpkeepObjects { request } => {
            request.resume(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::CumulativeUpkeep { request } => {
            cumulative_upkeep::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::Extort { request } => {
            if request.resolving != entry.id || request.payer != entry.object.controller {
                return Err(invalid_state(
                    "extort reply does not match the active frame or controller",
                ));
            }
            let price = ManaCost {
                generic: 1,
                colored: [0; 6],
            };
            optional::validate_optional_hybrid_wb_mana(
                entry,
                &request,
                entry.object.controller,
                &price,
                "extort payment lost its exact anchor, controller, or {W/B} price",
            )?;
            match actions::commit_resolution_mana(state, catalog, &request, selection)? {
                actions::ResolutionPaymentAnswer::Paid(spent) => {
                    let white = spent[ManaColor::White.index()];
                    let black = spent[ManaColor::Black.index()];
                    let total_spent: u64 = spent.iter().map(|&amount| u64::from(amount)).sum();
                    if total_spent != 1
                        || !((white == 1 && black == 0) || (white == 0 && black == 1))
                    {
                        return Err(invalid_state(
                            "extort payment must spend exactly one white or black mana",
                        ));
                    }
                    events::publish_resolution_mana_paid_with_catalog(
                        state,
                        catalog,
                        entry.id,
                        request.payer,
                        spent,
                        cause(entry),
                        None,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    let controller = entry.object.controller;
                    let losses: Vec<(SeatId, u32)> = state
                        .live_seats()
                        .filter(|&seat| seat != controller)
                        .map(|seat| (seat, 1u32))
                        .collect();
                    if !losses.is_empty() {
                        let source = bindings::source_facts(state, catalog, entry)?;
                        events::apply_life_batch(
                            state,
                            catalog,
                            events::LifeBatch {
                                losses,
                                gain: events::LifeGainPlan::ActualLossSum { seat: controller },
                                source,
                                cause: cause(entry),
                            },
                        )
                        .map_err(|error| effect_error(entry, error))?;
                    }
                    Ok(completed(true))
                }
                actions::ResolutionPaymentAnswer::Declined => Ok(completed(false)),
            }
        }
        PendingInstruction::ModularTransfer {
            actor,
            source: _,
            target,
            count,
        } => {
            if grant.actor() != actor || actor != entry.object.controller {
                return Err(invalid_state(
                    "modular counter transfer reply actor differs from controller",
                ));
            }
            let reply = scheduler::decode_optional_effect(selection)?;
            if reply != optional::OptionalAnswer::Apply {
                return Ok(completed(false));
            }
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))?
            else {
                return Ok(completed(false));
            };
            let destination = object_operand(Some(bound))?;
            if !is_live_battlefield_artifact_creature(state, catalog, entry, destination)? {
                return Ok(completed(false));
            }
            let prepared = events::prepare_resolved_counters_with_actor(
                state,
                vec![events::ResolvedCounterLeg {
                    object: destination,
                    counter: CounterKind::PlusOnePlusOne,
                    direction: events::CounterDirection::Place,
                    amount: count,
                    cause: cause(entry),
                }],
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!receipts.is_empty()))
        }
        PendingInstruction::GraftTransfer {
            actor,
            source,
            destination,
        } => {
            if grant.actor() != actor || actor != entry.object.controller {
                return Err(invalid_state(
                    "graft counter transfer reply actor differs from controller",
                ));
            }
            let reply = scheduler::decode_optional_effect(selection)?;
            if reply != optional::OptionalAnswer::Apply {
                return Ok(completed(false));
            }
            if source == destination
                || !live_graft_source_has_plus_one_counter(state, source)
                || !is_live_battlefield_object(state, destination)
            {
                return Ok(completed(false));
            }
            let op_cause = cause(entry);
            let prepared = events::prepare_resolved_counters_with_actor(
                state,
                vec![
                    events::ResolvedCounterLeg {
                        object: source,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Remove,
                        amount: 1,
                        cause: op_cause,
                    },
                    events::ResolvedCounterLeg {
                        object: destination,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Place,
                        amount: 1,
                        cause: op_cause,
                    },
                ],
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!receipts.is_empty()))
        }
        PendingInstruction::RingBearerChoice { request } => {
            let actor = grant.actor();
            let mut ring_state = state.take_ring_state(actor);
            let result = request.resume(&mut ring_state, state, catalog, selection, actor);
            state.set_ring_state(actor, ring_state);
            let _outcome = result?;
            Ok(completed(true))
        }
        PendingInstruction::VentureRoomChoice { request } => {
            let actor = grant.actor();
            let authority = if request.mode() == dungeon::VentureMode::Undercity {
                Some(events::initiative::venture_cause(state, catalog, entry)?)
            } else {
                None
            };
            dungeon::rooms::resume_with_authority(catalog, state, request, selection, actor, authority)?;
            Ok(completed(true))
        }
        PendingInstruction::Connive {
            actor,
            permanent,
            count,
            path: _,
            domain,
        } => {
            if grant.actor() != actor {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "connive discard reply belongs to another pilot",
                ));
            }
            let offered = domain.subjects();
            let required = offered.len().min(count as usize);
            let selected =
                scheduler::replies::decode_selection_cards(selection, offered, required, required)?;
            state
                .validate_private_selection(&domain, &selected)
                .map_err(|error| effect_error(entry, error))?;
            let mut nonland_by_id = std::collections::BTreeSet::new();
            let mut proposals = Vec::with_capacity(selected.len());
            let op_cause = cause(entry);
            for &chosen in &selected {
                let is_land = state
                    .object(chosen)
                    .ok()
                    .and_then(|card| catalog.card(&card.definition))
                    .is_some_and(|def| def.has_type(CardType::Land));
                if !is_land {
                    nonland_by_id.insert(chosen.id);
                }
                let proposal = ZoneProposal::for_object(state, chosen, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?
                    .with_discard_actor(actor)
                    .map_err(|error| effect_error(entry, error))?;
                proposals.push(proposal);
            }
            let mut nonland_discarded = 0u32;
            if !proposals.is_empty() {
                let draft = match events::prepare_zone_with_options(
                    state,
                    catalog,
                    proposals,
                    events::ZoneOptions {
                        cause: op_cause,
                        ..events::ZoneOptions::default()
                    },
                )
                .map_err(|error| effect_error(entry, error))?
                {
                    ZoneProgress::Complete(draft) => draft,
                    ZoneProgress::Awaiting(_) => {
                        return Err(invalid_state(
                            "connive discard requires a pending replacement choice",
                        ));
                    }
                };
                let arrivals = events::commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                events::publish_effect_discard(state, catalog, actor, actor, &arrivals, op_cause)
                    .map_err(|error| effect_error(entry, error))?;
                nonland_discarded = arrivals
                    .iter()
                    .filter(|arrival| nonland_by_id.contains(&arrival.object.id))
                    .count() as u32;
            }
            if nonland_discarded > 0
                && state
                    .object(permanent)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                let prepared = events::prepare_resolved_counters_with_actor(
                    state,
                    vec![events::ResolvedCounterLeg {
                        object: permanent,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: events::CounterDirection::Place,
                        amount: nonland_discarded,
                        cause: op_cause,
                    }],
                    Some(actor),
                )
                .map_err(|error| effect_error(entry, error))?;
                events::commit_counters_with_catalog(state, catalog, prepared)
                    .map_err(|error| effect_error(entry, error))?;
            }
            connive::publish(state, catalog, entry, permanent, actor)?;
            Ok(completed(true))
        }
        PendingInstruction::FaceDownChoice {actor,domain,..} => {
            if grant.actor()!=actor || entry.object.controller!=actor {
                return Err(Error::new(ErrorCode::ForeignPilot,"foreign face-down reply"));
            }
            let count=if domain.scope()==PrivateZoneScope::Hand {1} else {domain.subjects().len().min(2)};
            let selected=scheduler::replies::decode_selection_cards(selection,domain.subjects(),count,count)?;
            manifest::put_private_cards_face_down(state,catalog,actor,&domain,&selected,cause(entry))?;
            Ok(completed(true))
        }
        PendingInstruction::ManifestDread {
            actor,
            path,
            domain,
        } => {
            if grant.actor() != actor || actor != domain.actor() {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "manifest dread reply belongs to another pilot",
                ));
            }
            let offered = domain.subjects();
            if offered.len() != 2 {
                return Err(invalid_state(
                    "manifest dread continuation lost its top-2 library domain",
                ));
            }
            let selected =
                scheduler::replies::decode_selection_cards(selection, offered, 1, 1)?;
            let res = manifest::execute_manifest_dread(
                state, catalog, actor, &domain, Some(selected[0]), cause(entry),
            )?;
            let operation = path::operation_at(catalog, entry, &path)?;
            if let (Operation::ManifestDreadWithCounters { count }, Some(result)) = (operation, res.manifested) {
                manifest::place_manifest_result_counters(state, catalog, actor, result, *count)?;
            }
            if matches!(operation, Operation::ManifestDreadAttachSource)
                && let Some(result) = res.manifested
                && bindings::live_battlefield_source(state, entry).is_some()
            {
                modifiers::attach_source(state, catalog, entry, result.arrival)?;
            }
            Ok(completed(res.manifested.is_some()))
        }
        PendingInstruction::AmassArmy { actor, candidates, path } => {
            if grant.actor() != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for amass"));
            }
            let selected = scheduler::replies::decode_selection_cards(selection, &candidates, 1, 1)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, &path)?
            } else {
                path::operation_at(catalog, entry, &path)?
            };
            let Operation::Amass { amount, subtype } = operation else {
                return Err(invalid_state("amass choice lost its authored operation"));
            };
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            tokens::apply_amass_to_army(state, catalog, entry, selected[0], count, subtype)
        }
        PendingInstruction::PopulateChoice { actor, candidates, path } => {
            if grant.actor() != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for populate"));
            }
            let selected = scheduler::replies::decode_selection_cards(selection, &candidates, 1, 1)?;
            let operation = if entry.reflexive_body.is_empty() {
                path::operation_at(catalog, entry, &path)?
            } else {
                reflexive_operation_at(entry, &path)?
            };
            tokens::copy_populate_choice(state, catalog, entry, operation, selected[0])
        }
        PendingInstruction::BolsterTie { actor, candidates, amount, .. } => {
            if grant.actor() != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for bolster"));
            }
            let selected = scheduler::replies::decode_selection_cards(selection, &candidates, 1, 1)?;
            place_counters(state, catalog, entry, selected[0], CounterKind::PlusOnePlusOne, amount)?;
            Ok(completed(true))
        }
        PendingInstruction::ChooseDamageSource { request } => {
            if grant.actor() != request.actor() {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "choose_damage_source reply belongs to another pilot",
                ));
            }
            let chosen_source =
                scheduler::decode_damage_source_choice(&request.candidates, selection)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, request.path())?
            } else {
                path::operation_at(catalog, entry, request.path())?
            };
            let Operation::ChooseDamageSource { outcome, .. } = operation else {
                return Err(invalid_state(
                    "choose_damage_source continuation lost its authored operation",
                ));
            };
            let registered = match outcome {
                ChooseDamageSourceOutcome::ReflectNextToSourceController =>
                    prevention::apply_chosen_source_controller_reflection(state, catalog, entry, chosen_source)?,
                ChooseDamageSourceOutcome::Shield {
                    subject,
                    mode,
                    duration,
                } => prevention::apply_chosen_source_shield(
                    state,
                    catalog,
                    entry,
                    chosen_source,
                    subject,
                    mode,
                    *duration,
                )?,
                ChooseDamageSourceOutcome::Redirection {
                    subject,
                    destination,
                    duration,
                    chosen_source_redirection_version,
                } => prevention::apply_chosen_source_redirection(
                    state,
                    catalog,
                    entry,
                    chosen_source,
                    subject,
                    destination,
                    *duration,
                    *chosen_source_redirection_version,
                )?,
            };
            Ok(completed(registered))
        }
        PendingInstruction::ChooseExiledForPlay { request } => {
            exile_top_choose::resume_exile_top_and_choose_for_play(
                state,
                catalog,
                entry,
                request,
                selection,
                grant.actor(),
            )
        }
        PendingInstruction::DestroyAllReplacement { continuation, path } => {
            let selected =
                scheduler::decode_destruction_replacement(continuation.choice(), selection)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, &path)?
            } else {
                path::operation_at(catalog, entry, &path)?
            };
            if matches!(operation, Operation::SpareBeforeDestruction { .. } | Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::DestroyEventObject { .. } | Operation::ChoosePublicObject { choice: crate::game::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | crate::game::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }) {
                let progress = events::resume_destruction(state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
                finish_sweep_destruction(state, catalog, entry, &path, progress)
            } else {
            let Operation::DestroyAllWithFollowup {
                batch,
                scope,
                followup,
            } = operation
            else {
                return Err(invalid_state(
                    "destroy-all replacement continuation lost its parent instruction",
                ));
            };
            followup.validate()?;
            ensure_supported_destroy_all_followup(catalog, followup)?;
            let proposals =
                batch::destruction_event_proposals(state, catalog, entry, batch, cause(entry))?;
            let scoped = scoped_destroy_all_subjects(state, catalog, entry, &proposals, scope)?;
            let progress = events::resume_destruction(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_destroy_all_with_followup(
                state, catalog, entry, &path, proposals, scoped, followup, progress,
            )
            }
        }
        PendingInstruction::Optional { request } => {
            if let Some(active_path) = &ordered {
                let actual = path::operation_at(catalog, entry, active_path)?;
                let Operation::OptionalControlled { optional } = actual else {
                    return Err(invalid_state("optional reply lost its authored parent"));
                };
                let reply = scheduler::decode_optional_effect(selection)?;
                if request.choose(entry, optional, reply)?.is_some() {
                    optional::commit_result(state, catalog, entry)?;
                    let child =
                        path::enter_branch(actual, active_path, InstructionBranch::Optional)?
                            .ok_or_else(|| invalid_state("accepted optional body has no child"))?;
                    // The Discover scan issues cast offers synchronously. Its
                    // optional authority must exist before that scan begins.
                    let terminal_discover = resolution_ability(catalog, entry)?
                        .and_then(|ability| ability.terminal_optional_death_discover(active_path.root()))
                        .is_some() && active_path.children().is_empty();
                    let preapproved = if terminal_discover {
                        if grant.actor() != request.actor() {
                            return Err(invalid_state("optional Discover actor differs from bound offer"));
                        }
                        Some(grant.clone().seal_optional_effect(state, entry, active_path)?)
                    } else { None };
                    let mut progress = execute_v4_path(state, catalog, entry, child)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        if grant.actor() != request.actor() {
                            return Err(invalid_state(
                                "optional reply actor differs from bound offer",
                            ));
                        }
                        let grant = match preapproved {
                            Some(receipt) => receipt,
                            None => grant.seal_optional_effect(state, entry, active_path)?,
                        };
                        decision.continuation.approved = Some(ApprovedOptional {
                            parent: active_path.clone(),
                            grant,
                        });
                    }
                    return Ok(progress);
                }
                if let Some(next) = path::after_child_commit(catalog, entry, active_path)? {
                    return execute_v4_path(state, catalog, entry, next);
                }
                return Ok(completed(false));
            }
            let parent = optional_parent(catalog, entry)?;
            let reply = scheduler::decode_optional_effect(selection)?;
            let Some(branch) = request.choose(entry, parent, reply)? else {
                return Ok(completed(false));
            };
            optional::commit_result(state, catalog, entry)?;
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(
                state,
                catalog,
                entry,
                branch.instruction(entry, parent)?,
                &child,
            )?;
            return continue_optional(state, catalog, entry, branch, progress);
        }
    }?;
    if state.result().is_some() {
        return Ok(progress);
    }
    if let Some(active_path) = ordered {
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path().is_none() {
                    decision.continuation.instruction_path = Some(active_path);
                }
                decision.continuation.approved = approved;
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => return Ok(progress),
            EffectProgress::Complete(outcome) => {
                if !entry.reflexive_body.is_empty() {
                    return Ok(EffectProgress::Complete(outcome));
                }
                if let Some(next) = path::after_child_commit(catalog, entry, &active_path)? {
                    let mut progress = execute_v4_path(state, catalog, entry, next)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        decision.continuation.approved = approved;
                    }
                    return Ok(progress);
                }
                return Ok(EffectProgress::Complete(outcome));
            }
        }
    }
    if let Some(branch) = effect.branch {
        continue_optional(state, catalog, entry, branch, progress)
    } else {
        Ok(progress)
    }
}

fn validate_approved_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
    active: &InstructionPath,
) -> Result<(), Error> {
    let first = active
        .children()
        .iter()
        .position(|child| child.branch == InstructionBranch::Optional);
    if effect.branch.is_some() {
        return if effect.approved.is_none() {
            Ok(())
        } else {
            Err(invalid_state("legacy optional has a new approval receipt"))
        };
    }
    match (&effect.approved, first) {
        (None, None) => Ok(()),
        (Some(approval), Some(index))
            if approval.parent.root() == active.root()
                && approval.parent.children() == &active.children()[..index] =>
        {
            let Operation::OptionalControlled { optional } =
                path::operation_at(catalog, entry, &approval.parent)?
            else {
                return Err(invalid_state(
                    "private acceptance no longer identifies a real may",
                ));
            };
            if batch::bound_player(state, catalog, entry, &optional.actor)?
                != Some(approval.grant.actor())
            {
                return Err(invalid_state(
                    "private acceptance changed its exact chooser",
                ));
            }
            approval
                .grant
                .validate_optional_effect(state, entry, &approval.parent)
        }
        _ => Err(invalid_state(
            "held optional child lacks its exact accepted parent grant",
        )),
    }
}

const EFFECT_MANA_COLORS: [&str; 5] = ["W", "U", "B", "R", "G"];

fn effect_mana_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: "effect_mana_color".into(),
        min: 1,
        max: 1,
        options: EFFECT_MANA_COLORS
            .iter()
            .map(|id| super::wire::ChoiceValue::Option { id: (*id).into() })
            .collect(),
    }
}

fn effect_mana_selection(selection: &Selection) -> Result<[u32; 6], Error> {
    let error = || {
        Error::new(
            ErrorCode::InvalidSelection,
            "Select one offered color of mana",
        )
    };
    let [choice] = selection.choices.as_slice() else {
        return Err(error());
    };
    let [super::wire::ChoiceValue::Option { id }] = choice.values.as_slice() else {
        return Err(error());
    };
    if choice.slot != "effect_mana_color" {
        return Err(error());
    }
    let color = EFFECT_MANA_COLORS
        .iter()
        .position(|symbol| *symbol == id)
        .ok_or_else(error)?;
    let mut bundle = [0; 6];
    bundle[color] = 1;
    Ok(bundle)
}

/// Matches `scheduler::choices::madness_cast_slot()` (`scheduler::choices` is
/// currently private to `scheduler`).
fn madness_cast_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: scheduler::replies::MADNESS_CAST.into(),
        min: 1,
        max: 1,
        options: vec![
            super::wire::ChoiceValue::Option { id: "cast".into() },
            super::wire::ChoiceValue::Option {
                id: "decline".into(),
            },
        ],
    }
}

#[cfg(test)]
mod modify_selection_dynamic_tests {
    use super::*;
    use crate::game::artifacts::quantity::{AmountArithmetic, QueryDomain, QueryQuantity};
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(id: &str, card_type: CardType, instructions: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature {
                "Fixture creature"
            } else {
                "Fixture sweeper"
            }
            .into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(3),
            toughness: is_creature.then_some(3),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn run_dynamic_modifier(amount: AmountExpr) -> Vec<(Option<i32>, Option<i32>)> {
        run_selection_modifier(amount, false)
    }

    fn run_selection_modifier(amount: AmountExpr, power_only: bool) -> Vec<(Option<i32>, Option<i32>)> {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let spell = card_def(
            SPELL_ID,
            CardType::Sorcery,
            vec![if power_only {
                Operation::ModifySelectionAsymmetric {
                    predicate: creatures,
                    power: amount,
                    toughness: AmountExpr::Fixed(0),
                    keywords: Vec::new(),
                }
            } else {
                Operation::ModifySelectionDynamic {
                    predicate: creatures,
                    amount,
                    keywords: Vec::new(),
                }
            }],
        );
        let creature = card_def(CREATURE_ID, CardType::Creature, Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "modify-selection-dynamic-signed".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        state
            .battlefield()
            .map(|card| {
                let facts = layers::current_characteristics(&state, &catalog, card.reference())
                    .unwrap()
                    .unwrap();
                (facts.power, facts.toughness)
            })
            .collect()
    }

    #[test]
    fn asymmetric_selection_rejects_hidden_zone_count() {
        let amount = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::ControllerHandCount,
                predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        assert!(amount.validate().is_ok());
        let operation = Operation::ModifySelectionAsymmetric {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            power: amount,
            toughness: AmountExpr::Fixed(0),
            keywords: Vec::new(),
        };
        assert!(operation.validate().is_err());
    }

    #[test]
    fn dynamic_selection_modifier_preserves_signed_negative_and_positive_deltas() {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let count_expr = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: creatures,
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let negative_expr = AmountExpr::Adjusted {
            expr: Box::new(count_expr.clone()),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                ..AmountArithmetic::default()
            },
        };
        // Two 3/3 creatures on the battlefield: -X/-X gives 1/1, +X/+X gives 5/5.
        assert_eq!(
            run_dynamic_modifier(negative_expr),
            vec![(Some(1), Some(1)), (Some(1), Some(1))]
        );
        assert_eq!(
            run_selection_modifier(count_expr.clone(), true),
            vec![(Some(5), Some(3)), (Some(5), Some(3))]
        );
        assert_eq!(
            run_dynamic_modifier(count_expr),
            vec![(Some(5), Some(5)), (Some(5), Some(5))]
        );
    }
}

#[cfg(test)]
mod p1_f_effect_tests {
    use super::*;
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const OPPONENT: SeatId = SeatId(1);
    const CASTER: SeatId = SeatId(0);
    const SPELL_ID: &str = "21000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "21000000-0000-0000-0000-000000000002";
    const LAND_ID: &str = "21000000-0000-0000-0000-000000000003";

    fn rider_target() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        }
    }

    fn rider_game(cards: Vec<CardDefinition>, fixtures: Vec<FixtureCard>) -> (std::sync::Arc<Catalog>, crate::game::Game) {
        let catalog = std::sync::Arc::new(fixture_catalog_v6(cards).unwrap());
        let game = crate::game::Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "closed-reanimation-rider".into(),
            seed: 23,
            first_player: CASTER,
            config: GameConfig { auto_draw: false, ..GameConfig::default() },
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: fixtures,
        }).unwrap();
        (catalog, game)
    }

    fn rider_command(
        game: &crate::game::Game,
        action: impl Fn(&crate::game::wire::Action) -> bool,
        target: Option<ObjectRef>,
    ) -> crate::game::Command {
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        let actor = game.decision_owner().unwrap();
        let decision = game.observe(crate::game::Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| action(&offer.action)).unwrap();
        crate::game::Command {
            pilot: actor, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices: target.into_iter().map(|object| ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Object { object } }],
            }).collect() },
        }
    }

    fn rider_fixture(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard { definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false }
    }

    #[test]
    fn reanimation_subtype_rider_checks_the_arrival_and_preserves_foreign_graveyard() {
        use crate::game::artifacts::instruction::ReanimateCreatureRider;
        use crate::game::wire::Action;

        let subtype_counters = Operation::ReanimateWithSubtypeEntryCounter { subtype: "hero".into(), count: 2 };
        for (operation, spell_type, subtype, expected) in [
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::AngelCounters },
                CardType::Sorcery, "angel", 2),
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::DragonCounters },
                CardType::Sorcery, "dragon", 2),
            (Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::DragonCounters },
                CardType::Sorcery, "bear", 0),
            (subtype_counters.clone(), CardType::Instant, "hero", 2),
            (subtype_counters.clone(), CardType::Instant, "bear", 0),
        ] {
            let mut spell = card_def(SPELL_ID, "Creature Return", spell_type,
                vec![rider_target()], vec![operation]);
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            let mut creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            creature.subtypes = vec![subtype.into()];
            let (catalog, mut game) = rider_game(vec![spell, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Hand),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
                rider_fixture(CREATURE_ID, OPPONENT, Zone::Graveyard),
            ]);
            let state = game.trusted_state();
            let original = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            let foreign = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
            let cast = |action: &Action| matches!(action, Action::Cast { .. });
            let bad = rider_command(&game, cast, Some(foreign));
            let before = game.snapshot();
            assert!(game.submit(&bad).is_err());
            assert_eq!(before, game.snapshot());
            let good = rider_command(&game, cast, Some(original));
            game.submit(&good).unwrap();
            let held = game.snapshot();
            let mut restored = crate::game::Game::restore(catalog, held).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let command = rider_command(&game, |action| *action == Action::Pass, None);
                assert_eq!(game.submit(&command).unwrap().events, restored.submit(&command).unwrap().events);
            }
            let state = game.trusted_state();
            let returned = state.card(original.id).unwrap();
            assert_eq!(returned.zone, Zone::Battlefield);
            assert_ne!(returned.reference(), original);
            assert_eq!(state.counter_count(returned.reference(), "+1/+1").unwrap(), expected);
            assert_eq!(state.object(foreign).unwrap().zone, Zone::Graveyard);
            assert_eq!(game.snapshot(), restored.snapshot());
        }
    }

    #[test]
    fn reanimation_experience_threshold_uses_the_current_controllers_end_step() {
        use crate::game::artifacts::instruction::ReanimateCreatureRider;
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::{self, Step};
        use crate::game::wire::Action;

        for (mana_value, expected_zone) in [(0, Zone::Battlefield), (1, Zone::Hand)] {
            let mut root = card_def(SPELL_ID, "Experience Returner", CardType::Creature, vec![], vec![]);
            let mut trigger = root.abilities[0].clone();
            trigger.id = format!("{SPELL_ID}:trigger");
            trigger.kind = AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            };
            trigger.targets = vec![rider_target()];
            trigger.instructions = vec![Operation::ReanimateOwnCreatureWithRider {
                rider: ReanimateCreatureRider::ExperienceThreshold,
            }];
            root.abilities.push(trigger);
            let mut creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            creature.mana_cost = Some(ManaCost { generic: mana_value, colored: [0; 6] });
            let (_, mut game) = rider_game(vec![root, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Battlefield),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
            ]);
            let state = game.trusted_state();
            assert_eq!(state.player_experience(CASTER).unwrap(), 0);
            let original = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            for _ in 0..24 {
                let actor = game.decision_owner().unwrap();
                let decision = game.observe(crate::game::Viewer::Seat(actor)).unwrap().decision.unwrap();
                if decision.offers.iter().any(|offer| matches!(offer.action, Action::ChooseTriggerTargets { .. })) {
                    break;
                }
                let command = rider_command(&game, |action| matches!(
                    action, Action::Pass | Action::DeclareAttackers | Action::DeclareBlockers), None);
                game.submit(&command).unwrap();
            }
            assert_eq!(scheduler::turn(game.trusted_state()).step, Step::End);
            assert_eq!(game.decision_owner(), Some(CASTER));
            let command = rider_command(&game,
                |action| matches!(action, Action::ChooseTriggerTargets { .. }), Some(original));
            game.submit(&command).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let pass = rider_command(&game, |action| *action == Action::Pass, None);
                game.submit(&pass).unwrap();
            }
            let returned = game.trusted_state().card(original.id).unwrap();
            assert_ne!(returned.reference(), original);
            assert_eq!(returned.zone, expected_zone);
        }
    }

    fn card_def(
        id: &str,
        name: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_land = card_type == CardType::Land;
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Green]
            },
            color_identity: if is_land {
                vec![]
            } else {
                vec![ManaColor::Green]
            },
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: if instructions.is_empty() && is_land {
                Vec::new()
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets,
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn stack_entry(source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
        }
    }

    fn fixture_state(catalog: &Catalog, game_id: &str, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: game_id.into(),
                seed: 11,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    #[test]
    fn controller_life_setting_sums_current_toughness_without_counting_opponents() {
        let creature = card_def(CREATURE_ID, "Fixture", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let permanent = |controller| FixtureCard {
            definition: CREATURE_ID.into(),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = fixture_state(
            &catalog,
            "controlled-creature-toughness",
            vec![permanent(CASTER), permanent(CASTER), permanent(SeatId(1))],
        );
        let source = state.battlefield().next().unwrap().reference();
        let entry = stack_entry(source, vec![]);
        let read = |value| evaluate_set_life_total_value(&state, &catalog, &entry, CASTER, value).unwrap();
        assert_eq!(read(SetLifeTotalValue::ControlledCreatureTotalToughness), 4);
        assert_eq!(read(SetLifeTotalValue::ControlledCreatureMaxToughness), 2);
        assert!(Operation::SetLifeTotal {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            value: SetLifeTotalValue::ControlledCreatureTotalToughness,
        }.validate().is_err());
    }

    #[test]
    fn manifest_result_counters_bind_the_new_occurrence_and_replay() {
        let spell = card_def(SPELL_ID, "Test Manifest", CardType::Sorcery, Vec::new(), vec![
            Operation::ManifestTopWithCounters { amount: AmountExpr::Fixed(2) }
        ]);
        let creature = card_def(CREATURE_ID, "Hidden", CardType::Creature, Vec::new(), vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let make = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER,
            zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "manifest-rider", vec![
            make(SPELL_ID, Zone::Hand), make(CREATURE_ID, Zone::Library),
        ]);
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let stack_source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(stack_source, vec![]);
        let run = |state: &mut State| {
            let progress = resolve_next_instruction(state, &catalog, &entry).unwrap();
            assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)));
            let actual = state.battlefield().next().unwrap();
            assert!(actual.face_down);
            assert_eq!(state.counter_count(actual.reference(), "+1/+1").unwrap(), 2);
            assert!(state.object(stack_source).unwrap().counters.is_empty());
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap()
        };
        let mut replay = state.clone();
        assert_eq!(run(&mut state), run(&mut replay));
    }

    #[test]
    fn controller_hexproof_grants_only_the_spell_controller_until_cleanup() {
        let spell = card_def(
            SPELL_ID,
            "Controller Protection Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ControllerHexproofUntilEndOfTurn],
        );
        let catalog = fixture_catalog_v6(vec![spell]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "controller-hexproof",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(stack_source, Vec::new());

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        for player in state.players() {
            assert_eq!(player.hexproof_until_end_of_turn, player.id == CASTER);
        }
        state.expire_player_hexproof();
        assert!(state.players().iter().all(|player| !player.hexproof_until_end_of_turn));
    }

    #[test]
    fn additional_land_play_grants_allowance_and_event() {
        let spell = card_def(
            SPELL_ID,
            "Explore Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::AdditionalLandPlay],
        );
        let catalog = fixture_catalog_v6(vec![spell]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "additional-land-play",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(stack_source, Vec::new());

        assert_eq!(state.player(CASTER).unwrap().land_plays_remaining, 1);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player(CASTER).unwrap().land_plays_remaining, 2);
        let expected_turn = state.turn_sequence();
        assert!(events::journal(&state).iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::AdditionalLandPlayGranted { seat, turn }
                    if seat == CASTER && turn == expected_turn
            )
        }));
    }

    #[test]
    fn extra_turn_and_nonland_return_recheck_each_paid_group_separately() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup,TargetCount,TargetGroup,TargetGroupId};
        use crate::game::artifacts::cost::{CostDeclaration,PaidCostReceipt};
        let opponent=SeatId(1);
        let groups=vec![
            TargetGroup::new(TargetGroupId(0),TargetRequirement::Player,TargetCount::Fixed(1)),
            TargetGroup::new(TargetGroupId(1),TargetRequirement::Object {
                predicate:ObjectPredicate{zones:vec![Zone::Battlefield],types_none:vec![CardType::Land],..Default::default()},
            },TargetCount::Range{minimum:0,maximum:1}),
        ];
        let mut body = TargetGroup::extra_turn_and_nonland_return(&groups).unwrap().to_vec();
        body.push(Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None });
        let mut spell=card_def(SPELL_ID,"Grouped Turn Fixture",CardType::Sorcery,vec![],body);
        spell.abilities[0].target_groups=groups;
        let creature=card_def(CREATURE_ID,"Return Fixture",CardType::Creature,vec![],vec![]);
        let catalog=fixture_catalog_v6(vec![spell,creature]).unwrap();
        let setup=|bounce:bool| {
            let mut state=fixture_state(&catalog,"grouped-turn",vec![
                FixtureCard{definition:SPELL_ID.into(),owner:CASTER,controller:CASTER,zone:Zone::Hand,tapped:false,commander:false},
                FixtureCard{definition:CREATURE_ID.into(),owner:opponent,controller:opponent,zone:Zone::Battlefield,tapped:false,commander:false},
            ]);
            let number=state.turn_sequence().max(1);
            state.scheduler.turn.number=number;
            events::emit(&mut state,EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan{
                active:CASTER,number,
            })).unwrap();
            let subject=state.card(state.objects_in(opponent,Zone::Battlefield)[0]).unwrap().reference();
            let hand=state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
            let source=state.move_object(hand,Zone::Stack,Some(CASTER)).unwrap();
            let mut targets=vec![Target::Player { seat:opponent }];
            if bounce { targets.push(Target::Object { object:subject }); }
            let mut entry=stack_entry(source,targets);
            entry.paid_cost=Some(PaidCostReceipt{
                payer:CASTER,announced_source:hand,ability:format!("{SPELL_ID}:spell"),
                declaration:CostDeclaration{target_groups:vec![
                    DeclaredTargetGroup{group:TargetGroupId(0),count:1,controllers:vec![]},
                    DeclaredTargetGroup{group:TargetGroupId(1),count:bounce as u16,controllers:vec![]},
                ],..Default::default()},
                mana_spent:[0;6],spent_sources:vec![],default_destination:Some(Zone::Exile),
                intrinsic_counter_prohibition:false,objects:vec![],source_damage:None,source_payment:None,
                counter:None,activation_price:None,granted_play:None,
            });
            state.scheduler.stack.push(entry.clone());
            (state,entry)
        };
        for bounce in [false,true] {
            let (mut state,mut entry)=setup(bounce);
            if bounce { state.player_mut(opponent).unwrap().hexproof_until_end_of_turn=true; }
            assert!(validate_resolution_targets(&state,&catalog,&entry).unwrap());
            resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
            assert_eq!(scheduler::extra_turns(&state).count(),(!bounce) as usize);
            entry.instruction=1;
            *state.scheduler.stack.last_mut().unwrap()=entry.clone();
            resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
            assert_eq!(state.objects_in(opponent,Zone::Hand).len(),bounce as usize);
            entry.instruction = 2;
            *state.scheduler.stack.last_mut().unwrap() = entry.clone();
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert_eq!(state.card(entry.object.source.unwrap().id).unwrap().zone, Zone::Exile);
        }
    }

    #[test]
    fn repeatable_mode_cast_quotes_independent_targets_and_seals_printed_order() {
        use std::sync::Arc;
        use crate::game::{Game, Viewer};
        use crate::game::artifacts::{ModeDefinition, cost::ModeId};
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Command, PaymentQuoteRequest};

        let mut spell = card_def(SPELL_ID, "Repeated Mode Fixture", CardType::Sorcery, vec![], vec![]);
        spell.mana_cost = Some(crate::game::artifacts::ManaCost { generic: 0, colored: [0; 6] });
        let ability = &mut spell.abilities[0];
        ability.mode_count = Some(3);
        ability.allow_repeat_modes = true;
        let branch = |id, targets, instructions| ModeDefinition {
            id: ModeId(id), targets, instructions, target_groups: vec![], distinct_this_turn: false,
        };
        ability.modes = vec![
            branch(0, vec![], vec![Operation::GainLife { amount: 5 }]),
            branch(1, vec![TargetRequirement::Creature], vec![Operation::Exile { target: 0 }]),
            branch(2, vec![], vec![Operation::GainLife { amount: 1 }]),
        ];
        let creature = card_def(CREATURE_ID, "Creature Fixture", CardType::Creature, vec![], vec![]);
        let catalog = Arc::new(fixture_catalog_v6(vec![spell, creature]).unwrap());
        let object = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut game = Game::from_checked_fixture(catalog.clone(), Fixture {
            game_id: "modal-offer-replay".into(), seed: 173, first_player: CASTER,
            config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![object(SPELL_ID, CASTER, Zone::Hand),
                object(CREATURE_ID, OPPONENT, Zone::Battlefield),
                object(CREATURE_ID, OPPONENT, Zone::Battlefield)],
        }).unwrap();
        let targets: Vec<_> = game.trusted_state().objects_in(OPPONENT, Zone::Battlefield).iter()
            .map(|&id| Target::Object { object: game.trusted_state().card(id).unwrap().reference() })
            .collect();
        let decision = game.observe(Viewer::Seat(CASTER)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| matches!(offer.action, Action::Cast { .. })).unwrap();
        let mode = ChoiceInput {
            slot: "mode".into(),
            values: [1, 0, 1].into_iter().map(|ordinal|
                ChoiceValue::Option { id: format!("mode_{ordinal}") }).collect(),
        };
        let target = |ordinal, target| ChoiceInput {
            slot: format!("mode_1_occurrence_{ordinal}_target_0"),
            values: vec![ChoiceValue::Target { target }],
        };
        let quote = game.quote_payment(Viewer::Seat(CASTER), &PaymentQuoteRequest {
            expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            prefix: Selection { choices: vec![mode.clone(), target(0, targets[0])] },
        }).unwrap();
        assert!(!quote.can_finish);
        assert!(quote.next.iter().any(|slot| slot.id == "mode_1_occurrence_1_target_0"));
        assert!(!quote.next.iter().any(|slot| slot.id == "mode_1_occurrence_2_target_0"));
        let cast = |choices| Command {
            pilot: CASTER, expected_revision: decision.revision, decision_id: decision.id, offer_id: offer.id,
            selection: Selection { choices },
        };
        let before_denials = serde_json::to_vec(&game.snapshot()).unwrap();
        let mut unknown_mode = mode.clone();
        unknown_mode.values[1] = ChoiceValue::Option { id: "mode_3".into() };
        assert!(game.submit(&cast(vec![unknown_mode, target(0, targets[0]), target(1, targets[1])])).is_err());
        assert!(game.submit(&cast(vec![mode.clone(), target(0, targets[0]), target(2, targets[1])])).is_err());
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before_denials);
        game.submit(&cast(vec![mode, target(0, targets[0]), target(1, targets[1])])).unwrap();
        let held = game.snapshot();
        let entry = &scheduler::stack(held.state())[0];
        assert_eq!(entry.object.targets, targets);
        assert_eq!(entry.paid_cost.as_ref().unwrap().declaration.declared_modes,
            vec![ModeId(0), ModeId(1), ModeId(1)]);
        let mut replay = Game::restore(catalog, held).unwrap();
        for actor in [CASTER, OPPONENT] {
            let pass = rider_command(&game, |action| *action == Action::Pass, None);
            assert_eq!(pass.pilot, actor);
            game.submit(&pass).unwrap();
            replay.submit(&pass).unwrap();
        }
        assert_eq!(game.trusted_state().objects_in(OPPONENT, Zone::Exile).len(), 2);
        assert_eq!(game.trusted_state().player(CASTER).unwrap().life, 45);
        assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), serde_json::to_vec(&replay.snapshot()).unwrap());
    }

    #[test]
    fn exact_repeatable_modes_consume_distinct_graveyard_occurrences() {
        use crate::game::artifacts::{ModeDefinition, object_predicate::TargetPredicateFilter};
        use crate::game::artifacts::cost::{CostDeclaration, ModeId, PaidCostReceipt};
        use crate::game::artifacts::instruction::GoadCreatureScope;
        let mut spell = card_def(SPELL_ID, "Modal Fixture", CardType::Sorcery, vec![], vec![]);
        let ability = &mut spell.abilities[0];
        ability.mode_count = Some(3);
        ability.allow_repeat_modes = true;
        let branch = |id, target, instruction| ModeDefinition {
            id: ModeId(id), targets: vec![target], instructions: vec![instruction],
            target_groups: vec![], distinct_this_turn: false,
        };
        ability.modes = vec![
            branch(0, TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    target_predicate: Some(TargetPredicateFilter::Monocolored),
                    ..Default::default()
                },
                maximum_mana_value: None,
            }, Operation::ReturnToHand { target: 0 }),
            branch(1, TargetRequirement::Creature, Operation::ModifyTarget {
                target: 0, modifier: layers::Modifier { power: -3, toughness: -3, ..Default::default() },
                condition: None,
            }),
            branch(2, TargetRequirement::Player, Operation::GoadCreatures {
                scope: GoadCreatureScope::TargetPlayer,
            }),
        ];
        let other = card_def(CREATURE_ID, "Monocolored Fixture", CardType::Instant, vec![],
            vec![Operation::GainLife { amount: 1 }]);
        let mut bad = spell.clone();
        bad.abilities[0].modes[0].instructions = vec![Operation::Draw { amount: 1 }];
        assert!(fixture_catalog_v6(vec![bad, other.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, other]).unwrap();
        let object = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "modal-occurrences", vec![
                object(SPELL_ID, Zone::Hand),
                object(CREATURE_ID, Zone::Graveyard),
                object(CREATURE_ID, Zone::Graveyard),
                object(CREATURE_ID, Zone::Graveyard),
            ]);
            let graveyard: Vec<_> = state.objects_in(CASTER, Zone::Graveyard).iter()
                .map(|&id| state.card(id).unwrap().reference()).collect();
            let hand = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(hand, Zone::Stack, Some(CASTER)).unwrap();
            let targets = graveyard.iter().map(|&object| Target::Object { object }).collect();
            let mut entry = stack_entry(source, targets);
            entry.paid_cost = Some(PaidCostReceipt {
                payer: CASTER, announced_source: hand, ability: format!("{SPELL_ID}:spell"),
                declaration: CostDeclaration { declared_modes: vec![ModeId(0); 3], ..Default::default() },
                mana_spent: [0; 6], spent_sources: vec![], default_destination: None,
                intrinsic_counter_prohibition: false, objects: vec![], source_damage: None,
                source_payment: None, counter: None, activation_price: None, granted_play: None,
            });
            if stale {
                let gone = state.move_object(graveyard[1], Zone::Exile, None).unwrap();
                state.move_object(gone, Zone::Graveyard, None).unwrap();
            }
            state.scheduler.stack.push(entry.clone());
            assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
            for position in 0..3 {
                entry.instruction = position;
                *state.scheduler.stack.last_mut().unwrap() = entry.clone();
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            }
            assert_eq!(state.card(graveyard[0].id).unwrap().zone, Zone::Hand);
            assert_eq!(state.card(graveyard[1].id).unwrap().zone, if stale { Zone::Graveyard } else { Zone::Hand });
            assert_eq!(state.card(graveyard[2].id).unwrap().zone, Zone::Hand);
        }
    }

    #[test]
    fn conditional_extra_turn_reads_committed_opponent_color_and_replays_order() {
        let opponent=SeatId(1);
        let spell = card_def(SPELL_ID, "Conditional Turn Fixture", CardType::Instant, vec![],
            vec![Operation::ExtraTurnIfOpponentCastColor { color: ManaColor::Blue }]);
        let mut blue_spell = card_def(CREATURE_ID, "Blue Spell Fixture", CardType::Instant, vec![],
            vec![Operation::Draw { amount: 1 }]);
        blue_spell.colors = vec![ManaColor::Blue];
        blue_spell.color_identity = vec![ManaColor::Blue];
        blue_spell.mana_cost = Some(ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] });
        let catalog = fixture_catalog_v6(vec![spell, blue_spell]).unwrap();
        let hand = |definition: &str, seat| FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone: Zone::Hand,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "opponent-cast-extra-turn", vec![
            hand(SPELL_ID, CASTER), hand(CREATURE_ID, CASTER), hand(CREATURE_ID, opponent),
        ]);
        events::enable_event_time(&mut state).unwrap();
        let start_turn = |state: &mut State, active| {
            let number = state.turn_sequence() + 1;
            state.scheduler.turn.active = active;
            state.scheduler.turn.number = number;
            state.begin_player_turn(active).unwrap();
            events::emit(state, EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan {
                active, number,
            })).unwrap();
            state.scheduler.turn.step = scheduler::Step::PrecombatMain;
            events::publish_step(state, &catalog, number, active, scheduler::Step::PrecombatMain)
                .unwrap();
        };
        start_turn(&mut state, CASTER);
        let commit_cast = |state: &mut State, seat, id: &str, spent| {
            let hand = state.objects_in(seat, Zone::Hand).iter()
                .filter_map(|&object| state.card(object))
                .find(|card| card.definition == id).unwrap().reference();
            let source = state.move_object(hand, Zone::Stack, Some(seat)).unwrap();
            let facts = layers::current_characteristics(state, &catalog, source).unwrap().unwrap();
            events::emit(state, EventKind::SpellCast {
                seat, source, origin: Zone::Hand, ability: format!("{id}:spell"), targets: vec![],
                spent, spent_sources: vec![], kicker_paid: false, warped: false, evoked: false,
                offering: None, announced_x: None, addons: vec![], default_destination: None, facts: Some(facts),
            }).unwrap();
            source
        };
        let own_blue = commit_cast(&mut state, CASTER, CREATURE_ID, [0, 1, 0, 0, 0, 0]);
        state.move_object(own_blue, Zone::Graveyard, None).unwrap();
        let source = commit_cast(&mut state, CASTER, SPELL_ID, [0, 0, 0, 0, 1, 1]);
        let entry=stack_entry(source,vec![]);
        state.scheduler.stack.push(entry.clone());
        assert!(matches!(resolve_next_instruction(&mut state,&catalog,&entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let opposed = commit_cast(&mut state, opponent, CREATURE_ID, [0, 1, 0, 0, 0, 0]);
        state.move_object(opposed,Zone::Graveyard,None).unwrap();
        let mut replay=state.clone();
        let mut later=state.clone();
        start_turn(&mut later, opponent);
        assert!(matches!(resolve_next_instruction(&mut later,&catalog,&entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        for state in [&mut state,&mut replay] {
            assert!(matches!(resolve_next_instruction(state,&catalog,&entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            let granted:Vec<_>=scheduler::extra_turns(state).collect();
            assert_eq!(granted.len(),1);
            assert_eq!(granted[0].player,CASTER);
        }
        assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn three_extra_land_plays_commit_exact_distinct_current_turn_grants() {
        let spell=card_def(SPELL_ID,"Land Fixture",CardType::Sorcery,vec![],
            vec![Operation::AdditionalLandPlays { count:3 }]);
        let catalog=fixture_catalog_v6(vec![spell]).unwrap();
        let mut state=fixture_state(&catalog,"three-land-grants",vec![FixtureCard {
            definition:SPELL_ID.into(), owner:CASTER, controller:CASTER, zone:Zone::Hand,
            tapped:false, commander:false,
        }]);
        let card=state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let source=state.move_object(card,Zone::Stack,Some(CASTER)).unwrap();
        let entry=stack_entry(source,vec![]);
        let mut replay=state.clone();
        let apply=|state:&mut State| {
            let turn=state.turn_sequence();
            assert!(matches!(resolve_next_instruction(state,&catalog,&entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.player(CASTER).unwrap().land_plays_remaining,4);
            let grants:Vec<_>=events::journal(state).iter().filter(|row| matches!(row.kind,
                EventKind::AdditionalLandPlayGranted { seat,turn:t } if seat==CASTER && t==turn
            )).map(|row|row.id).collect();
            assert_eq!(grants.len(),3);
            assert!(state.grant_additional_land_play(CASTER,grants[2]).is_err());
        };
        apply(&mut state);
        apply(&mut replay);
        assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn reveal_creature_or_graveyard_moves_only_the_revealed_top() {
        let spell = card_def(
            SPELL_ID,
            "Reveal Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::RevealCreatureOrGraveyard,
            }],
        );
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let other = card_def(
            LAND_ID, "Other", CardType::Instant, vec![], vec![Operation::Draw { amount: 1 }],
        );
        let catalog = fixture_catalog_v6(vec![spell, creature, other]).unwrap();
        for (top, enters) in [(CREATURE_ID, true), (LAND_ID, false)] {
            let fixture = |id: &str, zone| FixtureCard {
                definition: id.into(),
                owner: CASTER,
                controller: CASTER,
                zone,
                tapped: false,
                commander: false,
            };
            let mut state = fixture_state(
                &catalog,
                "reveal-creature-or-graveyard",
                vec![fixture(SPELL_ID, Zone::Hand), fixture(top, Zone::Library)],
            );
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let entry = stack_entry(source, Vec::new());
            assert!(matches!(
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert_eq!(state.battlefield().count(), usize::from(enters));
            assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), usize::from(!enters));
            assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
            assert!(state.objects_in(CASTER, Zone::Library).is_empty());
            assert_eq!(events::journal(&state).iter().filter(|event| {
                matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
            }).count(), 1);
        }
    }

    #[test]
    fn reveal_land_or_hand_handles_empty_land_and_nonland() {
        let spell = card_def(
            SPELL_ID,
            "Oracle Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand,
            }],
        );
        let creature = card_def(CREATURE_ID, "Elf Fixture", CardType::Creature, Vec::new(), Vec::new());
        let mut land = card_def(LAND_ID, "Forest Fixture", CardType::Land, Vec::new(), Vec::new());
        land.basic = true;
        land.subtypes = vec!["forest".into()];
        land.abilities = vec![AbilityDefinition {
            id: format!("{LAND_ID}:mana"),
            kind: AbilityKind::Activated {
                activation: crate::game::artifacts::ActivationSpec {
                    access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                    timing: crate::game::artifacts::ActivationTiming::Priority,
                    cost: crate::game::artifacts::ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: crate::game::artifacts::ActivationResult::Mana(
                        crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]),
                    ),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        let catalog = fixture_catalog_v6(vec![spell, creature, land]).unwrap();

        // Empty library skips without emitting a reveal event.
        let mut empty_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-empty",
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        );
        let empty_spell = empty_state
            .card(empty_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let empty_source = empty_state
            .move_object(empty_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let empty_entry = stack_entry(empty_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut empty_state, &catalog, &empty_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(!events::journal(&empty_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { .. })
        }));

        // Land on top enters the battlefield.
        let mut land_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-land",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: LAND_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let land_spell = land_state
            .card(land_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let land_source = land_state
            .move_object(land_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let land_entry = stack_entry(land_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut land_state, &catalog, &land_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(land_state.battlefield().count(), 1);
        assert!(land_state.objects_in(CASTER, Zone::Library).is_empty());
        assert!(land_state.objects_in(CASTER, Zone::Hand).is_empty());
        assert!(events::journal(&land_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
        }));

        // Nonland on top goes to owner's hand.
        let mut nonland_state = fixture_state(
            &catalog,
            "reveal-land-or-hand-nonland",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let nonland_spell = nonland_state
            .card(nonland_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let nonland_source = nonland_state
            .move_object(nonland_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let nonland_entry = stack_entry(nonland_source, Vec::new());
        assert!(matches!(
            resolve_next_instruction(&mut nonland_state, &catalog, &nonland_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(nonland_state.battlefield().count(), 0);
        assert!(nonland_state.objects_in(CASTER, Zone::Library).is_empty());
        assert_eq!(nonland_state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert!(events::journal(&nonland_state).iter().any(|event| {
            matches!(event.kind, events::EventKind::LibraryTopRevealed { owner, .. } if owner == CASTER)
        }));
    }

    #[test]
    fn exchange_skips_protected_endpoint_when_the_other_remains_legal() {
        use crate::game::artifacts::instruction::ExchangePermanentRef;
        let spell = card_def(SPELL_ID, "Exchange", CardType::Sorcery,
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::Target { slot: 0 },
                right: ExchangePermanentRef::Target { slot: 1 },
            }]);
        let mut creature = card_def(CREATURE_ID, "Protected", CardType::Creature, vec![], vec![]);
        creature.keywords.push(Keyword::Hexproof);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "exchange-protection", vec![
            fixture(SPELL_ID, CASTER, Zone::Hand),
            fixture(CREATURE_ID, CASTER, Zone::Battlefield),
            fixture(CREATURE_ID, opponent, Zone::Battlefield),
        ]);
        let object = |seat, zone| state.card(state.objects_in(seat, zone)[0]).unwrap().reference();
        let left = object(CASTER, Zone::Battlefield);
        let right = object(opponent, Zone::Battlefield);
        let source = object(CASTER, Zone::Hand);
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(spell, vec![
            Target::Object { object: left }, Target::Object { object: right },
        ]);
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert_eq!(state.object(left).unwrap().controller, CASTER);
        assert_eq!(state.object(right).unwrap().controller, opponent);
    }

    #[test]
    fn bolster_ties_require_the_controller_to_choose_among_current_minima() {
        let spell = card_def(SPELL_ID, "Bolster", CardType::Sorcery, vec![],
            vec![Operation::Bolster { amount: 2 }]);
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let row = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "bolster-tie", vec![
            row(SPELL_ID, CASTER, Zone::Hand),
            row(CREATURE_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, SeatId(1), Zone::Battlefield),
        ]);
        let source = state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let entry = stack_entry(spell, vec![]);
        let EffectProgress::Pending(decision) = resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
            else { panic!("a tie requires a choice") };
        assert_eq!(decision.continuation.actor(), CASTER);
        let slots = decision.continuation.choice_slots(&state, &catalog, &entry).unwrap();
        assert_eq!((slots[0].min, slots[0].max, slots[0].options.len()), (1,1,2));
        let a = state.card(state.objects_in(CASTER,Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(a, "+1/+1", 1).unwrap();
        assert!(validate_continuation_binding(&state,&catalog,&entry,&decision.continuation).is_err());
        let (count, eligible) = bolster_options(&state,&catalog,&entry,&Operation::BolsterArtifactTokenNames).unwrap();
        assert_eq!(count,0);
        assert_eq!(eligible.len(),1);
        assert_ne!(eligible[0],a);
    }

    #[test]
    fn greatest_toughness_draw_uses_current_toughness_and_accepts_a_tie() {
        use crate::game::artifacts::instruction_path::EffectCondition;
        use crate::game::artifacts::quantity::{EffectiveStat, PublicCondition};
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::Step;

        let body = vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerControlsGreatestCreatureStat {
                        stat: EffectiveStat::Toughness,
                    },
                ),
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }];
        let mut source = card_def(SPELL_ID, "Upkeep Beast", CardType::Creature, vec![], vec![]);
        source.power = Some(5);
        source.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{SPELL_ID}:upkeep"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], body));
        let mut creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        creature.toughness = Some(3);
        let land = crate::game::artifacts::fixture_forest(LAND_ID);
        let catalog = fixture_catalog_v6(vec![source, creature, land]).unwrap();
        let row = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "greatest-toughness-upkeep", vec![
            row(SPELL_ID, CASTER, Zone::Battlefield),
            row(CREATURE_ID, SeatId(1), Zone::Battlefield),
            row(LAND_ID, CASTER, Zone::Library),
        ]);
        let source = state.cards().find(|card| card.definition == SPELL_ID).unwrap().reference();
        let mut entry = stack_entry(source, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:upkeep"));
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        state.add_counters(source, "+1/+1", 1).unwrap();
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    }

    #[test]
    fn tapped_creature_bolster_binds_live_amount_and_minimum_toughness_choices() {
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::Step;

        let mut source = card_def(SPELL_ID, "General", CardType::Creature, vec![], vec![]);
        source.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{SPELL_ID}:end"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::End,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::BolsterTappedCreatures]));
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, creature]).unwrap();
        let row = |id: &str, owner, tapped| FixtureCard {
            definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
            tapped, commander: false,
        };
        let mut state = fixture_state(&catalog, "tapped-bolster", vec![
            row(SPELL_ID, CASTER, true),
            row(CREATURE_ID, CASTER, false),
            row(CREATURE_ID, CASTER, true),
            row(CREATURE_ID, SeatId(1), true),
        ]);
        let source = state.cards().find(|card| card.definition == SPELL_ID).unwrap().reference();
        state.add_counters(source, "+1/+1", 1).unwrap();
        let mut entry = stack_entry(source, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:end"));
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else { panic!("the two least-tough creatures must require a choice") };
        let PendingInstruction::BolsterTie { amount, candidates, .. } = &decision.continuation.pending
        else { panic!("expected the bolster tie continuation") };
        assert_eq!(*amount, 2);
        assert_eq!(candidates.len(), 2);
        assert!(!candidates.contains(&source));
        validate_continuation_binding(&state, &catalog, &entry, &decision.continuation).unwrap();
        state.set_tapped(source, false).unwrap();
        assert!(validate_continuation_binding(&state, &catalog, &entry, &decision.continuation).is_err());
    }

    #[test]
    fn bounded_destroy_skips_protected_targets_and_accepts_an_empty_group() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let mut spell = card_def(SPELL_ID, "Destroy group", CardType::Sorcery, vec![],
            vec![Operation::DestroyTargets {
                targets: vec![], announced_target_count: true, regeneration: RegenerationPolicy::Allowed,
            }]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2),
        )];
        let mut creature = card_def(CREATURE_ID, "Protected", CardType::Creature, vec![], vec![]);
        creature.keywords.push(Keyword::Hexproof);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "destroy-group", vec![
            fixture(SPELL_ID, CASTER, Zone::Hand),
            fixture(CREATURE_ID, CASTER, Zone::Battlefield),
            fixture(CREATURE_ID, opponent, Zone::Battlefield),
        ]);
        let object = |seat, zone| state.card(state.objects_in(seat, zone)[0]).unwrap().reference();
        let own = object(CASTER, Zone::Battlefield);
        let protected = object(opponent, Zone::Battlefield);
        let source = object(CASTER, Zone::Hand);
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(spell, vec![]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 0, controllers: vec![],
        }];
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        entry.triggered_target_groups[0].count = 2;
        entry.object.targets = vec![Target::Object { object: own }, Target::Object { object: protected }];
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);
        assert_eq!(state.object(protected).unwrap().zone, Zone::Battlefield);
    }

    #[test]
    fn linked_destruction_rechecks_the_creature_controller_and_incarnation() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
        let mut spell = card_def(SPELL_ID, "Linked destruction", CardType::Sorcery, vec![],
            vec![Operation::DestructionBatch { batch: DestructionBatch {
                recipients: crate::game::artifacts::RecipientRef::AnnouncedTarget { slot: 1 },
                regeneration: RegenerationPolicy::Allowed,
            }}]);
        spell.abilities[0].target_groups = vec![
            TargetGroup::new(TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::Fixed(1)),
            TargetGroup {
                same_player_group: Some(TargetGroupId(0)),
                ..TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::Fixed(1))
            },
        ];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let opponent = SeatId(1);
        let mut state = fixture_state(&catalog, "linked-destruction", vec![
            FixtureCard { definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Hand, tapped: false, commander: false },
            FixtureCard { definition: CREATURE_ID.into(), owner: opponent, controller: opponent,
                zone: Zone::Battlefield, tapped: false, commander: false },
        ]);
        let creature = state.battlefield().next().unwrap().reference();
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let spell = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(spell, vec![Target::Player { seat: opponent }, Target::Object { object: creature }]);
        entry.triggered_target_groups = [0, 1].map(|id| DeclaredTargetGroup {
            group: TargetGroupId(id), count: 1, controllers: vec![],
        }).to_vec();
        assert_eq!(bindings::legal_target_object(&state, &catalog, &entry, 1).unwrap(), Some(creature));
        events::change_permanent_control(&mut state, creature, CASTER).unwrap();
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let left = state.move_object(creature, Zone::Exile, None).unwrap();
        let returned = state.move_object(left, Zone::Battlefield, Some(opponent)).unwrap();
        assert_ne!(returned, creature);
        assert!(bindings::legal_target_object(&state, &catalog, &entry, 1).unwrap().is_none());
    }

    #[test]
    fn entry_restraint_resolves_zero_or_one_and_separates_the_tap_from_control() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut source_card = card_def(SPELL_ID, "Source", CardType::Creature, vec![], vec![]);
        let mut trigger = source_card.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:entry");
        trigger.kind = AbilityKind::Triggered {
            event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
        };
        trigger.target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(1),
        )];
        trigger.instructions = vec![Operation::TapWhileSourceControlled { optional: true }];
        source_card.abilities.push(trigger);
        let host = card_def(CREATURE_ID, "Target", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source_card, host]).unwrap();
        let seat = SeatId(1);
        for (source_lost, already_tapped) in [(false, false), (false, true), (true, false)] {
            let mut state = fixture_state(&catalog, "entry-restraint", vec![
                FixtureCard {
                    definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                    zone: Zone::Battlefield, tapped: false, commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(), owner: seat, controller: seat,
                    zone: Zone::Battlefield, tapped: already_tapped, commander: false,
                },
            ]);
            let source = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
            let target = state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference();
            let mut entry = stack_entry(source, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.ability = Some(format!("{SPELL_ID}:entry"));
            entry.triggered_target_groups.push(DeclaredTargetGroup {
                group: TargetGroupId(0), count: 0, controllers: vec![],
            });
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Skipped)));
            assert_eq!(state.object(target).unwrap().tapped, already_tapped);
            assert!(state.object(target).unwrap().untap_locks_while_source_tapped.is_empty());
            if source_lost {
                state.change_control(source, seat).unwrap();
            }
            entry.triggered_target_groups[0].count = 1;
            entry.object.targets.push(Target::Object { object: target });
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert!(state.object(target).unwrap().tapped);
            assert_eq!(state.retain_and_check_untap_source_locks(target).unwrap(), !source_lost);
        }
    }

    #[test]
    fn grouped_recent_graveyard_return_rechecks_exact_arrival_and_declared_prefix() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        let mut spell = card_def(SPELL_ID, "Recent Return", CardType::Sorcery, vec![],
            vec![Operation::ReanimateTargets { targets:vec![0,1,2,3], tapped:false, entry_counter:None }]);
        spell.abilities[0].target_groups = vec![TargetGroup::own_recent_graveyard_creatures()];
        let creature = card_def(CREATURE_ID, "Bear", CardType::Creature, vec![], vec![]);
        let mut malformed = spell.clone();
        malformed.abilities[0].instructions[0] = Operation::ReanimateTargets {
            targets:vec![0,1], tapped:false, entry_counter:None
        };
        assert!(fixture_catalog_v6(vec![malformed]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "recent-graveyard-return", vec![
            fixture(SPELL_ID, Zone::Hand), fixture(CREATURE_ID, Zone::Battlefield),
            fixture(CREATURE_ID, Zone::Graveyard), fixture(CREATURE_ID, Zone::Battlefield),
        ]);
        if !events::has_event_time(&state) { events::enable_event_time(&mut state).unwrap(); }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let old = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let depart = |state: &mut State| {
            let subject = state.battlefield().next().unwrap().reference();
            let proposal = events::ZoneProposal::for_object(state, subject, Zone::Graveyard, None).unwrap();
            events::move_zone(state, &catalog, proposal).unwrap().object
        };
        let prior = depart(&mut state);
        state.scheduler.turn.number += 1;
        let current = depart(&mut state);
        let mut entry = stack_entry(source, Vec::new());
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group:TargetGroupId(0), count:0, controllers:vec![],
        }];
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        let legal = |object| actions::target_is_legal(
            &state, &catalog, bindings::target_context(&entry),
            &TargetGroup::own_recent_graveyard_creatures().requirement, &Target::Object {object},
        ).unwrap();
        assert!(!legal(old));
        assert!(!legal(prior));
        assert!(legal(current));
        entry.object.targets.push(Target::Object { object:current });
        entry.triggered_target_groups[0].count = 1;
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.battlefield().count(), 1);
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 2);
    }

    #[test]
    fn same_owner_graveyard_exile_binds_only_declared_cards() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(
            SPELL_ID,
            "Graveyard Exile Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ExileTargets { targets: vec![0, 1, 2, 3] }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::same_owner_graveyard_cards(4)];
        let creature = card_def(CREATURE_ID, "Bear", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(),
            owner: CASTER,
            controller: CASTER,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "same-owner-graveyard-exile",
            vec![
                fixture(SPELL_ID, Zone::Hand),
                fixture(CREATURE_ID, Zone::Graveyard),
                fixture(CREATURE_ID, Zone::Graveyard),
            ],
        );
        let spell_ref = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let mut entry = stack_entry(source, Vec::new());
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let cards: Vec<_> = state.objects_in(CASTER, Zone::Graveyard).iter()
            .map(|id| state.card(*id).unwrap().reference()).collect();
        let mut entry = stack_entry(source, vec![
            Target::Object { object: cards[0] },
            Target::Object { object: cards[1] },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        state.move_object(cards[0], Zone::Hand, None).unwrap();
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(CASTER, Zone::Exile).len(), 1);
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
    }

    #[test]
    fn per_opponent_return_skips_a_target_that_changed_to_another_opponents_control() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::activation::{ActivationCost, ActivationSpec, ActivationTiming};

        let group = TargetGroup::opposing_artifacts_and_creatures_per_controller();
        let mut walker = card_def(SPELL_ID, "Return source", CardType::Planeswalker, vec![], vec![]);
        let mut activation = walker.abilities[0].clone();
        activation.id = format!("{SPELL_ID}:return");
        activation.target_groups = vec![group.clone()];
        activation.kind = AbilityKind::Activated {
            activation: ActivationSpec {
                access: Default::default(),
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost { generic: 0, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0,
                    energy_payment: 0, loyalty_delta: Some(-2), crew_power: None,
                    selected_cost: None, station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: Default::default(),
            },
        };
        activation.instructions = vec![Operation::ReturnDistinctOpponentPermanentsToHand];
        walker.abilities.push(activation);
        let artifact = card_def(CREATURE_ID, "Artifact", CardType::Artifact, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![walker, artifact]).unwrap();
        let fixture = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let first = SeatId(1);
        let second = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "retained-opponent-controllers".into(), seed: 11, first_player: CASTER,
            config: GameConfig::default(),
            players: (0..3).map(|index| FixturePlayer { label: format!("P{index}"), life: 40 }).collect(),
            cards: vec![fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, first), fixture(CREATURE_ID, second)],
        }).unwrap();
        let object = |state: &State, seat| {
            state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference()
        };
        let source = object(&state, CASTER);
        let changed = object(&state, first);
        let unchanged = object(&state, second);
        let mut entry = stack_entry(source, vec![
            Target::Object { object: changed }, Target::Object { object: unchanged },
        ]);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:return"));
        entry.triggered_target_groups = vec![
            DeclaredTargetGroup { group: TargetGroupId(0), count: 2, controllers: vec![first, second] },
        ];
        state.change_control(changed, second).unwrap();
        assert!(actions::target_is_legal(&state, &catalog, bindings::target_context(&entry),
            &group.requirement, &Target::Object { object: changed }).unwrap());
        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.object(changed).unwrap().controller, second);
        assert!(state.objects_in(second, Zone::Hand).contains(&unchanged.id));
        assert!(state.objects_in(first, Zone::Hand).is_empty());
    }

    #[test]
    fn same_graveyard_drain_counts_committed_creature_exiles_once() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::TriggerEvent;

        let mut source = card_def(SPELL_ID, "Entry exile", CardType::Creature, vec![], vec![]);
        let mut trigger = source.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:drain");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.target_groups = vec![TargetGroup::same_owner_graveyard_cards(2)];
        trigger.instructions = vec![Operation::ExileSameGraveyardThenDrain];
        source.abilities.push(trigger);
        let card = card_def(CREATURE_ID, "Creature card", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![source, card]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "exile-creature-drain", vec![
                fixture(SPELL_ID, Zone::Battlefield, CASTER),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
            ]);
            let source = state.battlefield().next().unwrap().reference();
            let subjects: Vec<_> = state.objects_in(owner, Zone::Graveyard).iter()
                .map(|id| state.card(*id).unwrap().reference()).collect();
            let mut entry = stack_entry(source, subjects.iter().copied()
                .map(|object| Target::Object { object }).collect());
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.ability = Some(format!("{SPELL_ID}:drain"));
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count: 2, controllers: vec![] },
            ];
            if stale {
                for subject in &subjects {
                    state.move_object(*subject, Zone::Hand, None).unwrap();
                }
            }
            let actor_before = state.player(CASTER).unwrap().life;
            let opponent_before = state.player(owner).unwrap().life;
            let result = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!((stale, result),
                (true, EffectProgress::Complete(InstructionOutcome::Skipped))
                    | (false, EffectProgress::Complete(InstructionOutcome::Applied))));
            let shift = if stale { 0 } else { 2 };
            assert_eq!(state.player(CASTER).unwrap().life, actor_before + shift);
            assert_eq!(state.player(owner).unwrap().life, opponent_before - shift);
        }
    }

    #[test]
    fn opponent_nonland_return_uses_its_owner_and_skips_changed_controller() {
        let spell = card_def(
            SPELL_ID, "Return opposing spell or permanent", CardType::Instant,
            vec![TargetRequirement::opponent_spell_or_nonland_permanent()],
            vec![Operation::ReturnOpponentSpellOrNonlandToHand],
        );
        let artifact = card_def(CREATURE_ID, "Artifact", CardType::Artifact, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].targets[0] = TargetRequirement::Creature;
        assert!(fixture_catalog_v6(vec![wrong]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, artifact]).unwrap();
        let opponent = SeatId(1);
        let fixture = |definition: &str, zone, controller| FixtureCard {
            definition: definition.into(), owner: CASTER, controller, zone,
            tapped: false, commander: false,
        };
        for changed in [false, true] {
            let mut state = fixture_state(&catalog, "return-opponent-nonland", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Battlefield, opponent),
            ]);
            let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
            let target = state.battlefield().next().unwrap().reference();
            let entry = stack_entry(source, vec![Target::Object { object: target }]);
            if changed {
                state.change_control(target, CASTER).unwrap();
            }
            let progress = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!((changed, progress),
                (true, EffectProgress::Complete(InstructionOutcome::Skipped))
                    | (false, EffectProgress::Complete(InstructionOutcome::Applied))));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).contains(&target.id), !changed);
            assert!(state.objects_in(opponent, Zone::Hand).is_empty());
        }
    }

    #[test]
    fn targeted_player_shuffles_once_with_zero_or_some_surviving_graveyard_targets() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::instruction::GraveyardTargetScope;
        use crate::game::state::LibraryPosition;

        let mut spell = card_def(
            SPELL_ID, "Player graveyard shuffle", CardType::Instant, vec![],
            vec![Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Shuffle,
                scope: GraveyardTargetScope::AnnouncedPlayer,
            }],
        );
        spell.abilities[0].target_groups = TargetGroup::player_and_graveyard_cards(3).to_vec();
        let card = card_def(CREATURE_ID, "Card", CardType::Creature, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[1].same_player_group = None;
        assert!(fixture_catalog_v6(vec![wrong, card.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, card]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        for select_cards in [false, true] {
            let mut state = fixture_state(&catalog, "selected-target-player-shuffle", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, owner),
                fixture(CREATURE_ID, Zone::Graveyard, CASTER),
                fixture(CREATURE_ID, Zone::Library, owner),
            ]);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let cards = state.objects_in(owner, Zone::Graveyard);
            let departing = state.card(cards[0]).unwrap().reference();
            let surviving = state.card(cards[1]).unwrap().reference();
            let other_owner = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
            let mut entry = stack_entry(source, vec![Target::Player { seat: owner }]);
            entry.triggered_target_groups = vec![
                DeclaredTargetGroup { group: TargetGroupId(0), count: 1, controllers: vec![] },
                DeclaredTargetGroup { group: TargetGroupId(1), count: 0, controllers: vec![] },
            ];
            if select_cards {
                entry.triggered_target_groups[1].count = 2;
                entry.object.targets.extend([
                    Target::Object { object: departing },
                    Target::Object { object: surviving },
                ]);
                let mut foreign = entry.clone();
                foreign.object.targets[2] = Target::Object { object: other_owner };
                assert!(resolve_next_instruction(&mut state, &catalog, &foreign).is_err());
                state.move_object(departing, Zone::Hand, None).unwrap();
            }
            let shuffled = |state: &State| events::journal(state).iter()
                .filter(|event| matches!(event.kind, events::EventKind::LibraryShuffled { .. }))
                .count();
            let before = shuffled(&state);
            assert!(matches!(
                resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied),
            ));
            assert_eq!(shuffled(&state), before + 1);
            assert!(matches!(events::journal(&state).last().unwrap().kind,
                events::EventKind::LibraryShuffled { owner: seat } if seat == owner));
            assert_eq!(state.objects_in(owner, Zone::Library).contains(&surviving.id), select_cards);
            assert!(state.object(other_owner).is_ok());
        }
    }

    #[test]
    fn exile_to_graveyard_uses_the_existing_face_up_incarnation_and_its_owner() {
        let spell = card_def(
            SPELL_ID, "Exiled card return", CardType::Instant,
            vec![TargetRequirement::face_up_exiled_card()],
            vec![Operation::PutExiledCardInOwnerGraveyard { target: 0 }],
        );
        let creature = card_def(CREATURE_ID, "Exiled card", CardType::Creature, vec![], vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].targets[0] = TargetRequirement::Creature;
        assert!(fixture_catalog_v6(vec![wrong, creature.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let owner = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        for stale in [false, true] {
            let mut state = fixture_state(&catalog, "exile-to-owner-graveyard", vec![
                fixture(SPELL_ID, Zone::Hand, CASTER),
                fixture(CREATURE_ID, Zone::Exile, owner),
            ]);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let target = state.card(state.objects_in(owner, Zone::Exile)[0]).unwrap().reference();
            let entry = stack_entry(source, vec![Target::Object { object: target }]);
            if stale {
                let previous = state.move_object(target, Zone::Hand, None).unwrap();
                state.move_object(previous, Zone::Exile, None).unwrap();
            }
            let progress = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!(
                (stale, progress),
                (false, EffectProgress::Complete(InstructionOutcome::Applied))
                    | (true, EffectProgress::Complete(InstructionOutcome::Skipped)),
            ));
            assert_eq!(state.objects_in(owner, Zone::Graveyard).contains(&target.id), !stale);
            assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        }
    }

    #[test]
    fn entry_shuffle_moves_only_the_announced_exiled_card_to_its_owners_library() {
        use crate::game::artifacts::TriggerEvent;

        let mut entrant = card_def(
            SPELL_ID,
            "Exile shuffle entrant",
            CardType::Creature,
            vec![],
            vec![],
        );
        let mut trigger = entrant.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:entry-shuffle");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        trigger.targets = vec![TargetRequirement::face_up_exiled_card()];
        trigger.instructions = vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }];
        trigger.costs = None;
        entrant.abilities.push(trigger);
        let card = card_def(CREATURE_ID, "Exiled card", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![entrant, card]).unwrap();
        let other = SeatId(1);
        let fixture = |definition: &str, zone, owner| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "face-up-exile-shuffle",
            vec![
                fixture(SPELL_ID, Zone::Battlefield, CASTER),
                fixture(CREATURE_ID, Zone::Exile, other),
                fixture(CREATURE_ID, Zone::Exile, other),
                fixture(CREATURE_ID, Zone::Library, other),
            ],
        );
        let source = state.battlefield().next().unwrap().reference();
        let exiled = state.objects_in(other, Zone::Exile);
        let subject = state.card(exiled[0]).unwrap().reference();
        let untouched = state.card(exiled[1]).unwrap().reference();
        let mut entry = stack_entry(source, vec![Target::Object { object: subject }]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.ability = Some(format!("{SPELL_ID}:entry-shuffle"));
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied),
        ));
        assert!(state.objects_in(other, Zone::Library).contains(&subject.id));
        assert_eq!(state.object(untouched).unwrap().zone, Zone::Exile);
        assert!(state.objects_in(CASTER, Zone::Library).is_empty());
    }

    #[test]
    fn tap_and_stun_targets_include_already_tapped_and_skip_a_departed_target() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        use crate::game::artifacts::instruction::MultiTargetCounterAmount;

        let mut spell = card_def(
            SPELL_ID,
            "Tap and stun",
            CardType::Sorcery,
            Vec::new(),
            vec![
                Operation::SetAnnouncedTargetsTapped { tapped: true },
                Operation::AddCountersToTargets {
                    targets: vec![0, 1],
                    kind: CounterKind::Stun,
                    count: MultiTargetCounterAmount::Fixed(2),
                    up_to: Some(2),
                    support_source_context: None,
                    announced_target_count: false,
                },
            ],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::up_to(2),
        )];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, zone, tapped| FixtureCard {
            definition: definition.into(),
            owner: CASTER,
            controller: CASTER,
            zone,
            tapped,
            commander: false,
        };
        let mut state = fixture_state(
            &catalog,
            "tap-and-stun-targets",
            vec![
                fixture(SPELL_ID, Zone::Hand, false),
                fixture(CREATURE_ID, Zone::Battlefield, true),
                fixture(CREATURE_ID, Zone::Battlefield, false),
            ],
        );
        let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
        let target_by_tap = |state: &State, tapped| {
            state.battlefield().find(|card| card.tapped == tapped).unwrap().reference()
        };
        let already_tapped = target_by_tap(&state, true);
        let departing = target_by_tap(&state, false);
        let mut entry = stack_entry(source, vec![
            Target::Object { object: already_tapped },
            Target::Object { object: departing },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        let returned = state.move_object(departing, Zone::Hand, None).unwrap();
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped),
        ));
        entry.instruction = 1;
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied),
        ));
        assert_eq!(state.object(already_tapped).unwrap().counters.get("stun"), Some(&2));
        assert!(!state.object(returned).unwrap().counters.contains_key("stun"));
    }

    #[test]
    fn split_two_counter_share_uses_original_declaration() {
        assert_eq!(split_two_counter_share(0, true).unwrap(), 0);
        assert_eq!(split_two_counter_share(1, true).unwrap(), 2);
        assert_eq!(split_two_counter_share(2, true).unwrap(), 1);
        assert!(split_two_counter_share(0, false).is_err());
        assert!(split_two_counter_share(3, true).is_err());
    }

    #[test]
    fn two_independent_groups_can_place_counters_twice_on_one_creature() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup,TargetCount,TargetGroup,TargetGroupId};
        let mut spell = card_def(SPELL_ID,"Two placements",CardType::Instant,vec![],vec![
            Operation::PlaceCounterGroups { placements:[(CounterKind::PlusOnePlusOne,1);2] }
        ]);
        spell.abilities[0].target_groups = (0..2).map(|id| TargetGroup::new(
            TargetGroupId(id),TargetRequirement::Creature,TargetCount::Range { minimum:1,maximum:1 }
        )).collect();
        let creature = card_def(CREATURE_ID,"Bear",CardType::Creature,vec![],vec![]);
        let mut wrong = spell.clone();
        wrong.abilities[0].target_groups[0].count = TargetCount::up_to(1);
        assert!(fixture_catalog_v6(vec![wrong,creature.clone()]).is_err());
        let catalog = fixture_catalog_v6(vec![spell,creature]).unwrap();
        let mut state = fixture_state(&catalog,"two-placements",vec![
            FixtureCard { definition:SPELL_ID.into(), owner:CASTER,controller:CASTER,zone:Zone::Hand,tapped:false,commander:false },
            FixtureCard { definition:CREATURE_ID.into(), owner:CASTER,controller:CASTER,zone:Zone::Battlefield,tapped:false,commander:false },
        ]);
        let source = state.card(state.objects_in(CASTER,Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source,Zone::Stack,Some(CASTER)).unwrap();
        let object = state.card(state.objects_in(CASTER,Zone::Battlefield)[0]).unwrap().reference();
        let mut entry = stack_entry(source,vec![Target::Object { object };2]);
        entry.triggered_target_groups = (0..2).map(|id| DeclaredTargetGroup {
            group:TargetGroupId(id),count:1,controllers:vec![],
        }).collect();
        assert!(validate_resolution_targets(&state,&catalog,&entry).unwrap());
        resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
        assert_eq!(state.counter_count(object,"+1/+1").unwrap(),2);
        assert_eq!(events::journal(&state).iter().filter(|e|matches!(e.kind,
            events::EventKind::CounterPlaced { .. })).count(),2);
    }

    #[test]
    fn return_to_hand_targets_resolves_remaining_legal_target() {
        let gy_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let spell = card_def(
            SPELL_ID,
            "Duet Fixture",
            CardType::Sorcery,
            vec![gy_target.clone(), gy_target],
            vec![Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "return-to-hand-targets-partial",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let gy_refs: Vec<ObjectRef> = state
            .objects_in(CASTER, Zone::Graveyard)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        // Exile target 0 before resolution so only target 1 remains legal.
        state.move_object(gy_refs[0], Zone::Exile, None).unwrap();
        let entry = stack_entry(
            stack_source,
            vec![
                Target::Object { object: gy_refs[0] },
                Target::Object { object: gy_refs[1] },
            ],
        );

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.objects_in(CASTER, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    }

    #[test]
    fn block_restriction_requires_the_identical_announced_damage_group() {
        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};
        let mut spell = card_def(SPELL_ID, "Damage group", CardType::Instant, vec![], vec![
            Operation::AllocatedDamage { allocation: AllocatedDamage::FixedTargetRoles {
                roles: vec![RoleDamage { group: TargetGroupId(0), amount: 1 }]
            }},
            Operation::ProhibitDamageGroupBlocking,
        ]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(TargetGroupId(0),
            TargetRequirement::Creature, TargetCount::Range { minimum: 0, maximum: 3 })];
        assert!(fixture_catalog_v6(vec![spell.clone()]).is_ok());
        spell.abilities[0].target_groups[0].requirement = TargetRequirement::AnyTarget;
        assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
        spell.abilities[0].target_groups[0].requirement = TargetRequirement::Creature;
        spell.abilities[0].instructions.remove(0);
        assert!(fixture_catalog_v6(vec![spell]).is_err());
    }

    #[test]
    fn color_group_skips_creature_that_gained_shroud() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(
            SPELL_ID, "Color Fixture", CardType::Instant, Vec::new(),
            vec![Operation::SetTargetGroupColorUntilEndOfTurn { color: ManaColor::Blue }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 1 },
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let card = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "group-color-partial", vec![
            card(SPELL_ID, Zone::Hand),
            card(CREATURE_ID, Zone::Battlefield),
            card(CREATURE_ID, Zone::Battlefield),
        ]);
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let bears = state.objects_in(CASTER, Zone::Battlefield);
        let first = state.card(bears[0]).unwrap().reference();
        let second = state.card(bears[1]).unwrap().reference();
        let mut entry = stack_entry(source, vec![
            Target::Object { object: first }, Target::Object { object: second },
        ]);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 2, controllers: Vec::new(),
        }];
        layers::add_until_end_of_turn(&mut state, &catalog, first, layers::Modifier {
            power: 0, toughness: 0, keywords: vec![Keyword::Shroud],
            granted_abilities: Vec::new(), remove_keywords: Vec::new(), protection: Vec::new(),
        }).unwrap();
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let colors = |object| layers::current_characteristics(&state, &catalog, object)
            .unwrap().unwrap().colors.to_vec();
        assert_eq!(colors(first), vec![ManaColor::Green]);
        assert_eq!(colors(second), vec![ManaColor::Blue]);
    }

    #[test]
    fn announced_untap_and_bonus_share_legal_creatures_at_resolution() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        let mut spell = card_def(SPELL_ID, "Group bonus", CardType::Instant, vec![],
            vec![Operation::UntapAndModifyAnnouncedCreatures { power: 2, toughness: 2 }]);
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(2),
        )];
        let creature = card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        for (n, stale) in [(0, false), (1, false), (2, false), (2, true)] {
            let fixture = |definition: &str, zone, tapped| FixtureCard {
                definition: definition.into(), owner: CASTER, controller: CASTER,
                zone, tapped, commander: false,
            };
            let mut state = fixture_state(&catalog, "announced-untap", vec![
                fixture(SPELL_ID, Zone::Hand, false),
                fixture(CREATURE_ID, Zone::Battlefield, true),
                fixture(CREATURE_ID, Zone::Battlefield, false),
            ]);
            let host = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(host, Zone::Stack, Some(CASTER)).unwrap();
            let creatures: Vec<_> = state.battlefield().map(|c| c.reference()).collect();
            let mut entry = stack_entry(source, creatures.iter().take(n)
                .map(|&object| Target::Object { object }).collect());
            entry.triggered_target_groups = vec![DeclaredTargetGroup {
                group: TargetGroupId(0), count: n as u16, controllers: vec![],
            }];
            if stale {
                state.move_object(creatures[0], Zone::Hand, None).unwrap();
            }
            assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
            let result = resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            if n == 0 {
                assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Skipped)));
            }
            for (index, object) in creatures.into_iter().enumerate() {
                if stale && index == 0 { continue; }
                let facts = layers::current_characteristics(&state, &catalog, object).unwrap().unwrap();
                if index < n {
                    assert!(!state.object(object).unwrap().tapped);
                    assert_eq!((facts.power, facts.toughness), (Some(4),Some(4)));
                } else {
                    assert_eq!((facts.power, facts.toughness), (Some(2),Some(2)));
                }
            }
        }
    }

    #[test]
    fn up_to_single_target_modify_targets_zero_skips_and_one_applies() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };

        let mut spell = card_def(
            SPELL_ID,
            "Optional Pump Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ModifyTargets {
                targets: vec![0],
                modifier: layers::Modifier {
                    granted_abilities: Vec::new(),
                    power: -1,
                    toughness: -1,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                up_to: Some(1),
                condition: None,
            }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::UpTo(1),
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "up-to-single-target-modify-targets",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bear_ref = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();

        // Zero targets declared: legal under CR 608.2b and cleanly skips modifier.
        let mut zero_entry = stack_entry(stack_source, Vec::new());
        zero_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &zero_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let unchanged = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((unchanged.power, unchanged.toughness), (Some(2), Some(2)));
        assert!(!unchanged.keywords.contains(&Keyword::FirstStrike));

        // One legal target declared: applies modifier until end of turn.
        let mut one_entry = stack_entry(stack_source, vec![Target::Object { object: bear_ref }]);
        one_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &one_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &one_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let buffed = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((buffed.power, buffed.toughness), (Some(1), Some(1)));
        assert!(buffed.keywords.contains(&Keyword::FirstStrike));
    }

    #[test]
    fn up_to_single_target_modify_target_dynamic_zero_skips_and_one_applies() {
        use crate::game::artifacts::action_targets::{
            DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
        };
        use crate::game::artifacts::quantity::{
            AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
            TurnMetric, ZoneScope,
        };

        let neg_life_gained = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                ..AmountArithmetic::default()
            },
        };
        let mut spell = card_def(
            SPELL_ID,
            "Gumdrop Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ModifyTargetDynamic {
                target: 0,
                power: neg_life_gained.clone(),
                toughness: neg_life_gained,
                keywords: Vec::new(),
                up_to: Some(1),
                condition: None,
            }],
        );
        spell.abilities[0].target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::UpTo(1),
        )];
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "up-to-single-target-modify-target-dynamic",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        events::emit(
            &mut state,
            events::EventKind::LifeChanged {
                seat: CASTER,
                delta: 1,
            },
        )
        .unwrap();
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bear_ref = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();

        // Zero targets declared: cleanly skips without failing.
        let mut zero_entry = stack_entry(stack_source, Vec::new());
        zero_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &zero_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        let unchanged = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((unchanged.power, unchanged.toughness), (Some(2), Some(2)));

        // One legal target declared with 1 life gained this turn: gets -1/-1.
        let mut one_entry = stack_entry(stack_source, vec![Target::Object { object: bear_ref }]);
        one_entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 1,
            controllers: Vec::new(),
        }];
        assert!(validate_resolution_targets(&state, &catalog, &one_entry).unwrap());
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &one_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let shrunk = layers::current_characteristics(&state, &catalog, bear_ref)
            .unwrap()
            .unwrap();
        assert_eq!((shrunk.power, shrunk.toughness), (Some(1), Some(1)));
    }

    #[test]
    fn return_to_hand_targets_bounces_battlefield_permanents_to_owners() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Double Bounce Fixture",
            CardType::Sorcery,
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "return-to-hand-targets-battlefield",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bf_refs: Vec<ObjectRef> = state
            .battlefield()
            .map(|card| card.reference())
            .collect();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = stack_entry(
            stack_source,
            vec![
                Target::Object { object: bf_refs[0] },
                Target::Object { object: bf_refs[1] },
            ],
        );

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.battlefield().count(), 0);
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(opponent, Zone::Hand).len(), 1);
    }

    fn emit_damage_event_to_object(
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
        affected: SeatId,
    ) -> events::EventId {
        events::emit(
            state,
            events::EventKind::Damage {
                source: events::DamageSource {
                    object: Some(source),
                    controller: CASTER,
                    keywords: events::DamageKeywords::default(),
                    colors: events::SourceColors::default(),
                    protection_creature: None,
                },
                target: events::DamageTarget::Object(target),
                attempted: 1,
                dealt: 1,
                combat: true,
                assigned_target: Some(events::DamageTarget::Object(target)),
                combat_source: None,
                affected: Some(affected),
                equipment: Vec::new(),
            },
        )
        .unwrap()
    }

    #[test]
    fn destroy_event_object_destroys_damaged_permanent_and_noops_after_zone_change() {
        use crate::game::artifacts::recipient::RegenerationPolicy;

        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Toxin Sliver Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamagedPermanent,
                regeneration: RegenerationPolicy::Allowed,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // Positive: destroys the damaged permanent.
        let mut state = fixture_state(
            &catalog,
            "destroy-event-object-positive",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let victim_ref = state.battlefield().next().unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let damage_event = emit_damage_event_to_object(&mut state, stack_source, victim_ref, opponent);
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::Damage { event: damage_event };

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.battlefield().count(), 0);
        assert_eq!(state.objects_in(opponent, Zone::Graveyard).len(), 1);

        // Departed/stale (CR 400.7): no-ops when the damaged object left the battlefield.
        let mut departed_state = fixture_state(
            &catalog,
            "destroy-event-object-departed",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let departed_spell = departed_state
            .card(departed_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let old_victim_ref = departed_state.battlefield().next().unwrap().reference();
        let departed_source = departed_state
            .move_object(departed_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let departed_damage =
            emit_damage_event_to_object(&mut departed_state, departed_source, old_victim_ref, opponent);
        departed_state
            .move_object(old_victim_ref, Zone::Hand, Some(opponent))
            .unwrap();
        let mut departed_entry = stack_entry(departed_source, Vec::new());
        departed_entry.trigger_context = events::TriggerContext::Damage {
            event: departed_damage,
        };

        assert!(matches!(
            resolve_next_instruction(&mut departed_state, &catalog, &departed_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(departed_state.objects_in(opponent, Zone::Hand).len(), 1);
        assert!(departed_state.objects_in(opponent, Zone::Graveyard).is_empty());
    }

    #[test]
    fn prohibit_next_untap_event_object_marks_damaged_permanent_and_noops_after_zone_change() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Kashi-Tribe Warriors Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps: 1,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // Positive: marks the damaged permanent with next_untap_skip_steps = 1.
        let mut state = fixture_state(
            &catalog,
            "prohibit-next-untap-event-object-positive",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let spell_ref = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let victim_ref = state.battlefield().next().unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let damage_event = emit_damage_event_to_object(&mut state, stack_source, victim_ref, opponent);
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::Damage { event: damage_event };

        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(victim_ref).unwrap().next_untap_skip_steps, 1);

        // Departed/stale (CR 400.7): no-ops when the damaged object left the battlefield.
        let mut departed_state = fixture_state(
            &catalog,
            "prohibit-next-untap-event-object-departed",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let departed_spell = departed_state
            .card(departed_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let old_victim_ref = departed_state.battlefield().next().unwrap().reference();
        let departed_source = departed_state
            .move_object(departed_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let departed_damage =
            emit_damage_event_to_object(&mut departed_state, departed_source, old_victim_ref, opponent);
        departed_state
            .move_object(old_victim_ref, Zone::Hand, Some(opponent))
            .unwrap();
        let mut departed_entry = stack_entry(departed_source, Vec::new());
        departed_entry.trigger_context = events::TriggerContext::Damage {
            event: departed_damage,
        };

        assert!(matches!(
            resolve_next_instruction(&mut departed_state, &catalog, &departed_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn attached_sweep_includes_attachments_of_indestructible_creatures() {
        use crate::game::artifacts::instruction::AttachedDestructionScope;
        use crate::game::state::AttachmentTarget;
        let scope = AttachedDestructionScope::CreaturesAndAttached;
        let spell = card_def(SPELL_ID, "Sweep", CardType::Sorcery, Vec::new(),
            vec![Operation::DestroyAttachedSet { scope }]);
        let mut creature = card_def(CREATURE_ID, "Host", CardType::Creature, Vec::new(), Vec::new());
        creature.keywords.push(Keyword::Indestructible);
        let equipment_id = "21000000-0000-0000-0000-000000000084";
        let mut equipment = card_def(equipment_id, "Gear", CardType::Artifact, Vec::new(), Vec::new());
        equipment.subtypes.push("equipment".into());
        let catalog = fixture_catalog_v6(vec![spell, creature, equipment]).unwrap();
        let fixture = |id: &str, zone| FixtureCard {
            definition: id.into(), owner: CASTER, controller: CASTER,
            zone, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "attached-sweep", vec![
            fixture(SPELL_ID, Zone::Hand), fixture(CREATURE_ID, Zone::Battlefield),
            fixture(equipment_id, Zone::Battlefield), fixture(equipment_id, Zone::Battlefield),
        ]);
        let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
        let host = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
        let objects: Vec<_> = state.battlefield().filter(|card| card.definition == equipment_id)
            .map(|card| card.reference()).collect();
        let gear = objects[0];
        state.object_mut(gear).unwrap().attached_to = Some(AttachmentTarget::Object(host));
        let entry = stack_entry(source, Vec::new());
        assert_eq!(public_group_destruction(&state, &catalog, &entry).unwrap(), vec![gear]);
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert!(state.object(host).is_ok());
        assert!(state.object(objects[1]).is_ok());
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);
    }

    #[test]
    fn destroy_event_object_respects_indestructible_and_shield_counter() {
        use crate::game::artifacts::recipient::RegenerationPolicy;

        const INDESTRUCTIBLE_ID: &str = "21000000-0000-0000-0000-000000000004";
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Toxin Sliver Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamagedPermanent,
                regeneration: RegenerationPolicy::Allowed,
            }],
        );
        let creature = card_def(
            CREATURE_ID,
            "Shielded Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let mut indestructible = card_def(
            INDESTRUCTIBLE_ID,
            "Indestructible Bear Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        indestructible.keywords.push(Keyword::Indestructible);
        let catalog = fixture_catalog_v6(vec![spell, creature, indestructible]).unwrap();

        // Indestructible prevents destruction.
        let mut ind_state = fixture_state(
            &catalog,
            "destroy-event-object-indestructible",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: INDESTRUCTIBLE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let ind_spell = ind_state
            .card(ind_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let ind_ref = ind_state.battlefield().next().unwrap().reference();
        let ind_source = ind_state
            .move_object(ind_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let ind_damage = emit_damage_event_to_object(&mut ind_state, ind_source, ind_ref, opponent);
        let mut ind_entry = stack_entry(ind_source, Vec::new());
        ind_entry.trigger_context = events::TriggerContext::Damage { event: ind_damage };

        assert!(matches!(
            resolve_next_instruction(&mut ind_state, &catalog, &ind_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(ind_state.battlefield().count(), 1);
        assert!(ind_state.objects_in(opponent, Zone::Graveyard).is_empty());

        // Shield counter replaces destruction and is consumed.
        let mut shield_state = fixture_state(
            &catalog,
            "destroy-event-object-shield",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let shield_spell = shield_state
            .card(shield_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let shield_ref = shield_state.battlefield().next().unwrap().reference();
        let shield_source = shield_state
            .move_object(shield_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let shield_damage =
            emit_damage_event_to_object(&mut shield_state, shield_source, shield_ref, opponent);
        let mut shield_entry = stack_entry(shield_source, Vec::new());
        shield_entry.trigger_context = events::TriggerContext::Damage {
            event: shield_damage,
        };
        place_counters(&mut shield_state, &catalog, &shield_entry, shield_ref, CounterKind::Shield, 1)
            .unwrap();

        assert!(matches!(
            resolve_next_instruction(&mut shield_state, &catalog, &shield_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(shield_state.battlefield().count(), 1);
        assert!(shield_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(
            shield_state
                .object(shield_ref)
                .unwrap()
                .counters
                .get(CounterKind::Shield.name())
                .copied()
                .unwrap_or(0),
            0
        );
    }

    fn commit_fixture_zone_moves(
        state: &mut State,
        catalog: &Catalog,
        proposals: Vec<events::ZoneProposal>,
    ) -> Vec<events::ZoneArrival> {
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            state,
            catalog,
            proposals,
            events::ZoneOptions::default(),
        )
        .unwrap() else {
            panic!("unexpected replacement choice in fixture move");
        };
        events::commit_zone_change_with_demands(
            state,
            catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap()
    }

    #[test]
    fn artifact_return_haste_changes_only_the_committed_arrival() {
        use crate::game::artifacts::instruction::{PublicZoneRelationAxis, PublicZoneSeatScope};
        let artifact = card_def(CREATURE_ID, "Returning Artifact", CardType::Artifact, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![artifact]).unwrap();
        let mut state = fixture_state(&catalog, "artifact-haste-arrival", vec![
            FixtureCard { definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Battlefield, tapped: false, commander: false },
            FixtureCard { definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false },
        ]);
        let old = state.battlefield().next().unwrap().reference();
        let dead = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, dead, Zone::Battlefield, Some(CASTER)).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
        let entry = stack_entry(old, vec![]);
        let selection = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard, destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner, scope: PublicZoneSeatScope::Actor, exclude_source: false,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard], types_all: vec![CardType::Artifact],
                token: Some(false), ..Default::default()
            },
            battlefield_controller: Some(RecipientRef::Controller), battlefield_tapped: false,
        };
        let followup = PublicZoneFollowup {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            action: PublicZoneFollowupAction::GrantHasteToArrivals,
        };
        apply_public_zone_followup(&mut state, &catalog, &entry, &selection, &followup,
            std::slice::from_ref(&arrival)).unwrap();
        assert!(layers::current_characteristics(&state, &catalog, arrival.object).unwrap().unwrap().has_keyword(Keyword::Haste));
        assert!(!layers::current_characteristics(&state, &catalog, old).unwrap().unwrap().has_keyword(Keyword::Haste));
    }

    #[test]
    fn bounded_detain_tracks_only_current_opposing_nonlands() {
        let catalog = fixture_catalog_v6(vec![
            card_def(CREATURE_ID, "Creature", CardType::Creature, vec![], vec![]),
            crate::game::artifacts::fixture_forest(LAND_ID),
        ]).unwrap();
        let other = SeatId(1);
        let mut state = fixture_state(&catalog, "bounded-detain", vec![
            FixtureCard { definition:CREATURE_ID.into(), owner:CASTER, controller:CASTER,
                zone:Zone::Battlefield, tapped:false, commander:false },
            FixtureCard { definition:CREATURE_ID.into(), owner:other, controller:other,
                zone:Zone::Battlefield, tapped:false, commander:false },
            FixtureCard { definition:LAND_ID.into(), owner:other, controller:other,
                zone:Zone::Battlefield, tapped:false, commander:false },
        ]);
        let source = state.battlefield().find(|card| card.controller == CASTER).unwrap().reference();
        let opposite = state.battlefield().find(|card| card.controller == other
            && card.definition == CREATURE_ID).unwrap().reference();
        let mv = layers::current_characteristics(&state, &catalog, opposite).unwrap().unwrap()
            .mana_value.unwrap();
        let entry = stack_entry(source, vec![]);
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv - 1).unwrap()).unwrap();
        assert!(state.detain_designations.is_empty());
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv).unwrap()).unwrap();
        assert_eq!(state.detain_designations.len(), 1);
        assert_eq!(state.detain_designations[0].permanent, opposite);
        goad::detain_opposing_nonlands(&mut state,&catalog,&entry,u16::try_from(mv).unwrap()).unwrap();
        assert_eq!(state.detain_designations.len(), 1);
    }

    #[test]
    fn source_counter_sweep_keeps_departure_count_and_regeneration_policy() {
        use crate::game::artifacts::instruction::SweepManaValue;
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let catalog = fixture_catalog_v6(vec![
            card_def(SPELL_ID, "Sweep Source", CardType::Enchantment, vec![], vec![]),
            card_def(CREATURE_ID, "Creature to Sweep", CardType::Creature, vec![], vec![]),
        ]).unwrap();
        let fixture = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "counter-sweep", vec![
            fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, SeatId(1)),
        ]);
        let source = state.battlefield().find(|card| card.definition == SPELL_ID).unwrap().reference();
        let creature = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
        state.add_counters(source, "age", 2).unwrap();
        let entry = stack_entry(source, vec![]);
        let operation = Operation::DestroyByManaValue {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            },
            bound: SweepManaValue::SourceCounter {
                counter: CounterKind::Age, regeneration: RegenerationPolicy::Prohibited,
            },
        };
        let expected = sweep_proposals(&state, &catalog, &entry, &operation).unwrap();
        assert_eq!(expected.len(), 1);
        assert_eq!(expected[0].subject, creature);
        assert_eq!(expected[0].regeneration, RegenerationPolicy::Prohibited);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &state, &catalog, vec![proposal], events::ZoneOptions::default(),
        ).unwrap() else {
            panic!("ordinary source departure should commit immediately");
        };
        events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, std::collections::BTreeMap::from([(
                source, events::DepartureDemand { counters: true, ..Default::default() },
            )]),
        ).unwrap();
        assert_eq!(sweep_proposals(&state, &catalog, &entry, &operation).unwrap(), expected);
    }

    #[test]
    fn reanimation_life_uses_committed_battlefield_toughness_and_skips_replacement_destination() {
        let creature = card_def(CREATURE_ID, "Returned Creature", CardType::Creature, vec![], vec![]);
        let printed_toughness = creature.toughness.unwrap();
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = fixture_state(&catalog, "reanimation-toughness", vec![
            FixtureCard {
                definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false,
            },
            FixtureCard {
                definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Graveyard, tapped: false, commander: false,
            },
        ]);
        let subjects = state.objects_in(CASTER, Zone::Graveyard).iter()
            .map(|&id| state.card(id).unwrap().reference()).collect::<Vec<_>>();
        let initial_life = state.player(CASTER).unwrap().life;
        let commit = |state: &mut State, source, destination| {
            let proposal = ZoneProposal::for_object(state, source, destination,
                (destination == Zone::Battlefield).then_some(CASTER)).unwrap();
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                state, &catalog, vec![proposal], events::ZoneOptions::default(),
            ).unwrap() else { panic!("fixture needs fixed zone proposals"); };
            events::commit_zone_change(state, &catalog, draft).unwrap().remove(0)
        };
        let entered = commit(&mut state, subjects[0], Zone::Battlefield);
        state.add_counters(entered.object, "+1/+1", 2).unwrap();
        zone_results::gain_returned_toughness(&mut state, &catalog, CASTER, &entered).unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, initial_life + printed_toughness + 2);
        let exiled = commit(&mut state, subjects[1], Zone::Exile);
        zone_results::gain_returned_toughness(&mut state, &catalog, CASTER, &exiled).unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, initial_life + printed_toughness + 2);
        assert!(events::journal(&state).iter().any(|event|
            event.cause == Some(entered.event) && matches!(event.kind,
                EventKind::LifeGained { seat: CASTER, .. })));
    }

    #[test]
    fn controlled_creature_death_uses_sealed_attack_status_to_draw_or_damage() {
        use crate::game::artifacts::{TriggerEvent, fixture_ability};
        use crate::game::events::death_observers::{DiesObserverFilter, DiesControllerRelation};

        let mut observer = card_def(SPELL_ID, "Death Combat Observer", CardType::Creature, vec![], vec![]);
        observer.abilities.push(fixture_ability(
            format!("{SPELL_ID}:death"), AbilityKind::Triggered {
                event: TriggerEvent::DiesObserverFiltered {
                    source: events::SourceRoster::Battlefield,
                    filter: DiesObserverFilter { require_creature: true,
                        controller: DiesControllerRelation::SourceController, exclude_self: true,
                        ..Default::default() },
                    intervening: None,
                },
            },
            vec![], vec![Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage: 1 }],
        ));
        let mut subject_definition = card_def(CREATURE_ID, "Departing Creature", CardType::Creature, vec![], vec![]);
        subject_definition.keywords.push(Keyword::Haste);
        let catalog = fixture_catalog_v6(vec![observer, subject_definition]).unwrap();
        let other = SeatId(1);
        let fixture = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: CASTER, controller: CASTER, zone,
            tapped: false, commander: false,
        };
        for attacking in [false, true] {
            let mut state = fixture_state(&catalog, "death-combat-branch", vec![
                fixture(SPELL_ID, Zone::Battlefield), fixture(CREATURE_ID, Zone::Battlefield),
                fixture(CREATURE_ID, Zone::Library),
            ]);
            let source = state.battlefield().find(|card| card.definition == SPELL_ID).unwrap().reference();
            let subject = state.battlefield().find(|card| card.definition == CREATURE_ID).unwrap().reference();
            state.scheduler.turn.number = 1;
            if attacking {
                state.scheduler.turn.step = crate::game::scheduler::Step::DeclareAttackers;
                crate::game::combat::begin_combat(&mut state);
                crate::game::combat::declare_attackers(&catalog, &mut state, CASTER, &[
                    crate::game::combat::AttackAssignment { attacker: subject, defender: other, permanent: None },
                ]).unwrap();
            }
            let proposal = ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
            events::move_zone(&mut state, &catalog, proposal).unwrap();
            let receipt = events::departure(&state, subject).unwrap();
            assert_eq!(receipt.attacking_before(), Some(attacking));
            let trigger = events::waiting_triggers_for_source(&state, source).pop().unwrap();
            let mut frame = stack_entry(source, vec![]);
            frame.object.kind = StackKind::TriggeredAbility;
            frame.object.program.ability = Some(trigger.ability.clone());
            frame.trigger_context = trigger.context;
            frame.trigger_occurrence = Some(events::TriggerReceiptId {
                id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
            });
            let mut wrong = frame.clone();
            wrong.object.source = Some(subject);
            assert!(resolve_next_instruction(&mut state, &catalog, &wrong).is_err());
            assert!(matches!(resolve_next_instruction(&mut state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), usize::from(attacking));
            assert_eq!(state.player(other).unwrap().life, if attacking { 40 } else { 39 });
        }
    }

    #[test]
    fn death_return_moves_the_exact_arrival_to_its_owner_tapped() {
        let creature = card_def(CREATURE_ID, "Death Return", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let owner = SeatId(1);
        let mut state = fixture_state(&catalog, "death-owner-return", vec![FixtureCard {
            definition: CREATURE_ID.into(), owner, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let subject = state.battlefield().next().unwrap().reference();
        state.add_counters(subject, "+1/+1", 1).unwrap();
        let death = ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![death]).remove(0);
        let mut entry = stack_entry(subject, vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        entry.trigger_context = events::TriggerContext::SubscribedZone { subject, event: arrival.event };
        let operation = Operation::ReturnDeathArrivalTappedToOwner;
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: arrival.event, discovery: None,
        });
        let proposals = movement_proposals(&state, &catalog, &entry, &operation, None).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, arrival.object);
        assert_eq!(proposals[0].controller, Some(owner));
        let options = ordinary_zone_options(&state, &catalog, &entry, &operation, &proposals).unwrap();
        assert_eq!(options.enters_tapped, vec![arrival.object]);
        let moved = ZoneProposal::for_object(&state, arrival.object, Zone::Exile, None).unwrap();
        let exiled = commit_fixture_zone_moves(&mut state, &catalog, vec![moved]).remove(0);
        let back = ZoneProposal::for_object(&state, exiled.object, Zone::Graveyard, None).unwrap();
        commit_fixture_zone_moves(&mut state, &catalog, vec![back]);
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).unwrap().is_empty());
    }

    #[test]
    fn linked_return_respects_incarnation_destination_and_trigger_controller() {
        let creature = card_def(CREATURE_ID, "Linked permanent", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        for destination in [Zone::Graveyard, Zone::Exile] {
            let mut state = fixture_state(&catalog, "linked-departure", vec![FixtureCard {
                definition: CREATURE_ID.into(), owner: SeatId(1), controller: SeatId(1),
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let subject = state.battlefield().next().unwrap().reference();
            let proposal = ZoneProposal::for_object(&state, subject, destination, None).unwrap();
            let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
            let mut entry = stack_entry(subject, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.trigger_context = events::TriggerContext::SubscribedZone { subject, event: arrival.event };
            let op = Operation::ReanimateDepartedPermanent;
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).is_err());
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: arrival.event, discovery: None,
            });
            let proposals = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            assert_eq!(proposals.len(), 1);
            assert_eq!(proposals[0].object, arrival.object);
            assert_eq!(proposals[0].controller, Some(CASTER));
            let returned = commit_fixture_zone_moves(&mut state, &catalog, proposals).remove(0);
            assert_eq!(state.object(returned.object).unwrap().controller, CASTER);
            let again = ZoneProposal::for_object(&state, returned.object, destination, None).unwrap();
            commit_fixture_zone_moves(&mut state, &catalog, vec![again]);
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap().is_empty());
        }
    }

    #[test]
    fn move_event_card_from_private_origin_exiles_only_the_original_arrival() {
        let opponent = SeatId(1);
        let spell = card_def(SPELL_ID, "Event Exile Fixture", CardType::Sorcery, vec![],
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Exile, position: None, require_zone_change_counter: true,
            }]);
        let creature = card_def(CREATURE_ID, "Creature Fixture", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let fixture = |definition: &str, seat| FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone: Zone::Hand,
            tapped: false, commander: false,
        };
        let mut state = fixture_state(&catalog, "exact-event-exile", vec![
            fixture(SPELL_ID, CASTER), fixture(CREATURE_ID, opponent),
        ]);
        let held = state.card(state.objects_in(opponent, Zone::Hand)[0]).unwrap().reference();
        let source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
        let proposal = events::ZoneProposal::for_object(&state, held, Zone::Graveyard, None).unwrap();
        let [arrival] = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal])
            .try_into().unwrap();
        assert!(matches!(events::event_at(&state, arrival.event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged { from: None, origin: Zone::Hand, .. })));
        let mut entry = stack_entry(source, vec![]);
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: arrival.object, event: arrival.event,
        };

        let mut changed = state.clone();
        let hand = changed.move_object(arrival.object, Zone::Hand, None).unwrap();
        let returned = changed.move_object(hand, Zone::Graveyard, None).unwrap();
        assert_ne!(returned, arrival.object);
        assert!(matches!(resolve_next_instruction(&mut changed, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert_eq!(changed.object(returned).unwrap().zone, Zone::Graveyard);

        assert!(matches!(resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.objects_in(opponent, Zone::Exile), &[arrival.object.id]);
    }

    #[test]
    fn move_event_card_to_owner_zone_moves_to_owner_library_hand_and_shuffles() {
        use crate::game::state::LibraryPosition;

        let opponent = SeatId(1);
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());

        // 1. Move to owner's library bottom (owner != controller) and respect CR 400.7.
        let bottom_spell = card_def(
            SPELL_ID,
            "Event Library Bottom Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Bottom),
                require_zone_change_counter: true,
            }],
        );
        let bottom_catalog = fixture_catalog_v6(vec![bottom_spell, creature.clone()]).unwrap();
        let mut bottom_state = fixture_state(
            &bottom_catalog,
            "move-event-card-bottom",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let existing_lib = bottom_state.objects_in(opponent, Zone::Library)[0];
        let spell_ref = bottom_state
            .card(bottom_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let perm_ref = bottom_state.battlefield().next().unwrap().reference();
        let stack_source = bottom_state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let proposal = events::ZoneProposal::for_object(&bottom_state, perm_ref, Zone::Graveyard, None)
            .unwrap();
        let [arrival] = commit_fixture_zone_moves(&mut bottom_state, &bottom_catalog, vec![proposal])
            .try_into()
            .unwrap();
        let mut entry = stack_entry(stack_source, Vec::new());
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: arrival.previous,
            event: arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut bottom_state, &bottom_catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let owner_lib = bottom_state.objects_in(opponent, Zone::Library);
        assert_eq!(owner_lib.len(), 2);
        assert_eq!(owner_lib[0], arrival.object.id);
        assert_eq!(owner_lib[1], existing_lib);
        assert!(bottom_state.objects_in(CASTER, Zone::Library).is_empty());

        // Stale / departed (CR 400.7): second resolution skips without moving.
        assert!(matches!(
            resolve_next_instruction(&mut bottom_state, &bottom_catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        // 2. Move to owner's library with shuffle emits LibraryShuffled.
        let shuffle_spell = card_def(
            SPELL_ID,
            "Event Library Shuffle Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
                require_zone_change_counter: true,
            }],
        );
        let shuffle_catalog = fixture_catalog_v6(vec![shuffle_spell, creature.clone()]).unwrap();
        let mut shuffle_state = fixture_state(
            &shuffle_catalog,
            "move-event-card-shuffle",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let s_spell = shuffle_state
            .card(shuffle_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let s_perm = shuffle_state.battlefield().next().unwrap().reference();
        let s_source = shuffle_state
            .move_object(s_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let s_proposal =
            events::ZoneProposal::for_object(&shuffle_state, s_perm, Zone::Graveyard, None).unwrap();
        let [s_arrival] =
            commit_fixture_zone_moves(&mut shuffle_state, &shuffle_catalog, vec![s_proposal])
                .try_into()
                .unwrap();
        let mut s_entry = stack_entry(s_source, Vec::new());
        s_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: s_arrival.previous,
            event: s_arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut shuffle_state, &shuffle_catalog, &s_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(shuffle_state.objects_in(opponent, Zone::Library).len(), 1);
        assert!(events::journal(&shuffle_state).iter().any(|row| {
            matches!(row.kind, events::EventKind::LibraryShuffled { owner } if owner == opponent)
        }));

        // 3. Move to owner's hand returns to owner, not controller.
        let hand_spell = card_def(
            SPELL_ID,
            "Event Hand Return Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }],
        );
        let hand_catalog = fixture_catalog_v6(vec![hand_spell, creature]).unwrap();
        let mut hand_state = fixture_state(
            &hand_catalog,
            "move-event-card-hand",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let h_spell = hand_state
            .card(hand_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let h_perm = hand_state.battlefield().next().unwrap().reference();
        let h_source = hand_state
            .move_object(h_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let h_proposal =
            events::ZoneProposal::for_object(&hand_state, h_perm, Zone::Graveyard, None).unwrap();
        let [h_arrival] =
            commit_fixture_zone_moves(&mut hand_state, &hand_catalog, vec![h_proposal])
                .try_into()
                .unwrap();
        let mut h_entry = stack_entry(h_source, Vec::new());
        h_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: h_arrival.previous,
            event: h_arrival.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut hand_state, &hand_catalog, &h_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(hand_state.objects_in(opponent, Zone::Hand).len(), 1);
        assert!(hand_state.objects_in(CASTER, Zone::Hand).is_empty());
    }

    #[test]
    fn reanimate_with_followup_uses_announced_graveyard_scope_after_restore() {
        use crate::game::artifacts::instruction::{EntryCounterOperand, ReanimateFollowup, ReanimateHasteDuration};
        use crate::game::artifacts::object_predicate::SeatRelation;
        use crate::game::wire::Action;

        let predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        for (requirement, owner, forbidden) in [
            (rider_target(), CASTER, Some(OPPONENT)),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate { owner: Some(SeatRelation::Opponent), ..predicate.clone() },
                    maximum_mana_value: Some(2),
                },
                OPPONENT,
                Some(CASTER),
            ),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: predicate.clone(),
                    maximum_mana_value: None,
                },
                CASTER,
                None,
            ),
            (
                TargetRequirement::AnyGraveyard {
                    predicate: predicate.clone(),
                    maximum_mana_value: None,
                },
                OPPONENT,
                None,
            ),
        ] {
            let mut spell = card_def(
                SPELL_ID, "Return Witness", CardType::Sorcery, vec![requirement],
                vec![Operation::ReanimateWithFollowup {
                    target: 0,
                    tapped: true,
                    entry_counter: None,
                    followup: Box::new(ReanimateFollowup {
                        haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                        power_boost: 2,
                        entry_counter: Some(EntryCounterOperand {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                            required_type: CardType::Creature,
                        }),
                        ..Default::default()
                    }),
                }],
            );
            spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            let creature = card_def(CREATURE_ID, "Creature Witness", CardType::Creature, vec![], vec![]);
            let (catalog, mut game) = rider_game(vec![spell, creature], vec![
                rider_fixture(SPELL_ID, CASTER, Zone::Hand),
                rider_fixture(CREATURE_ID, CASTER, Zone::Graveyard),
                rider_fixture(CREATURE_ID, OPPONENT, Zone::Graveyard),
            ]);
            let graveyard_card = |game: &crate::game::Game, seat| {
                let state = game.trusted_state();
                state.card(state.objects_in(seat, Zone::Graveyard)[0]).unwrap().reference()
            };
            let original = graveyard_card(&game, owner);
            let other = graveyard_card(&game, if owner == CASTER { OPPONENT } else { CASTER });
            let cast = |action: &Action| matches!(action, Action::Cast { .. });
            if let Some(forbidden) = forbidden {
                let bad = rider_command(&game, cast, Some(graveyard_card(&game, forbidden)));
                let before = game.snapshot();
                assert!(game.submit(&bad).is_err());
                assert_eq!(game.snapshot(), before);
            }
            let good = rider_command(&game, cast, Some(original));
            game.submit(&good).unwrap();
            let mut restored = crate::game::Game::restore(catalog.clone(), game.snapshot()).unwrap();
            for actor in [CASTER, OPPONENT] {
                assert_eq!(game.decision_owner(), Some(actor));
                let pass = rider_command(&game, |action| *action == Action::Pass, None);
                assert_eq!(game.submit(&pass).unwrap().events, restored.submit(&pass).unwrap().events);
            }
            let state = game.trusted_state();
            let returned = state.card(original.id).unwrap();
            assert_eq!((returned.zone, returned.owner, returned.controller), (Zone::Battlefield, owner, CASTER));
            assert_ne!(returned.reference(), original);
            assert!(returned.tapped);
            assert_eq!(state.counter_count(returned.reference(), "+1/+1").unwrap(), 1);
            let facts = layers::current_characteristics(state, &catalog, returned.reference()).unwrap().unwrap();
            assert!(facts.has_keyword(Keyword::Haste));
            assert_eq!((facts.power, facts.toughness), (Some(5), Some(3)));
            assert_eq!(state.object(other).unwrap().zone, Zone::Graveyard);
            assert_eq!(game.snapshot(), restored.snapshot());
        }
    }

    #[test]
    fn reanimate_top_creature_is_read_at_resolution_from_the_correct_graveyard() {
        use crate::game::artifacts::{
            ReanimateDelayedDeparture, ReanimateDeparture, ReanimateEndStep,
            ReanimateFollowup, ReanimateHasteDuration,
        };
        let op = Operation::ReanimateControllerGraveyardTop {
            tapped: false,
            followup: Some(Box::new(ReanimateFollowup {
                haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                delayed_departure: Some(ReanimateDelayedDeparture {
                    departure: ReanimateDeparture::Exile,
                    end_step: ReanimateEndStep::Next,
                    exile_on_leave: false,
                }),
                ..ReanimateFollowup::default()
            })),
        };
        let catalog = fixture_catalog_v6(vec![
            card_def(SPELL_ID, "Top Creature", CardType::Instant, vec![], vec![op.clone()]),
            card_def(CREATURE_ID, "Bear", CardType::Creature, vec![], vec![]),
        ]).unwrap();
        let dead = |id: &str, owner| FixtureCard {
            definition: id.into(), owner, controller: owner, zone: Zone::Graveyard,
            tapped: false, commander: false,
        };
        for mask in 0_u32..16 {
            let mut cards = vec![FixtureCard {
                definition: SPELL_ID.into(), owner: CASTER, controller: CASTER,
                zone: Zone::Hand, tapped: false, commander: false,
            }];
            for position in 0..4 {
                cards.push(dead(if mask & (1_u32 << position) != 0 {
                    CREATURE_ID
                } else {
                    SPELL_ID
                }, CASTER));
            }
            cards.push(dead(CREATURE_ID, SeatId(1)));
            let mut state = fixture_state(&catalog, "top-creature-mask", cards);
            let spell = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(spell, Zone::Stack, Some(CASTER)).unwrap();
            let entry = stack_entry(source, Vec::new());
            let grave = state.objects_in(CASTER, Zone::Graveyard).to_vec();
            let result = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            if mask == 0 {
                assert!(result.is_empty());
            } else {
                let expected = grave[mask.ilog2() as usize];
                assert_eq!(result.len(), 1);
                assert_eq!(result[0].object, state.card(expected).unwrap().reference());
                assert_eq!(result[0].origin, Zone::Graveyard);
                assert_eq!(result[0].destination, Zone::Battlefield);
                assert_eq!(result[0].controller, Some(CASTER));
            }
            assert_eq!(state.objects_in(CASTER, Zone::Graveyard), grave.as_slice());

            // Removing the other seat’s newest creature cannot alter the result.
            let newest = state.card(state.objects_in(SeatId(1), Zone::Graveyard)[0]).unwrap().reference();
            let shift = ZoneProposal::for_object(&state, newest, Zone::Exile, None).unwrap();
            let moved = commit_fixture_zone_moves(&mut state, &catalog, vec![shift]);
            assert_eq!(moved.len(), 1);
            assert_eq!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap(), result);

            if let Some(candidate) = result.first() {
                let leave = ZoneProposal::for_object(&state, candidate.object, Zone::Exile, None).unwrap();
                let removed = commit_fixture_zone_moves(&mut state, &catalog, vec![leave]);
                assert_eq!(removed.len(), 1);
                let remaining = mask ^ (1_u32 << mask.ilog2());
                let again = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
                if remaining == 0 {
                    assert!(again.is_empty());
                } else {
                    assert_eq!(again.len(), 1);
                    assert_eq!(again[0].object.id, grave[remaining.ilog2() as usize]);
                }
            }
        }
    }

    #[test]
    fn source_death_counter_snapshot_survives_return_and_checks_source() {
        use crate::game::artifacts::TriggerEvent;
        let mut creature = card_def(CREATURE_ID, "Counter Fixture", CardType::Creature, vec![], vec![]);
        let mut trigger = creature.abilities[0].clone();
        trigger.id = format!("{CREATURE_ID}:death");
        trigger.kind = AbilityKind::Triggered {
            event: TriggerEvent::Subscription(events::Subscription {
                source: events::SourceRoster::Battlefield,
                timing: events::Timing::Zone {
                    transition: events::ZoneTiming::Dies,
                    subject: events::SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: events::Cardinality::EachMember,
                limit: None, intervening: None,
            }),
        };
        trigger.targets = vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            },
        }];
        trigger.instructions = vec![Operation::PlaceSourceDepartureCounters { target: 0, death_only: true }];
        let mut draw_and_lose = trigger.clone();
        draw_and_lose.id = format!("{CREATURE_ID}:death-draw-loss");
        draw_and_lose.targets.clear();
        draw_and_lose.instructions = vec![
            Operation::DrawForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne },
            Operation::LoseLifeForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne },
        ];
        creature.abilities.push(trigger);
        creature.abilities.push(draw_and_lose);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = fixture_state(&catalog, "death-counter-transfer",
            [Zone::Battlefield, Zone::Battlefield, Zone::Library, Zone::Library].into_iter()
                .map(|zone| FixtureCard {
                    definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
                    zone, tapped: false, commander: false,
                }).collect());
        let objects: Vec<_> = state.battlefield().map(|card| card.reference()).collect();
        let (source, recipient) = (objects[0], objects[1]);
        let mut entry = stack_entry(source, vec![Target::Object { object: recipient }]);
        place_counters(&mut state, &catalog, &entry, source, CounterKind::PlusOnePlusOne, 2).unwrap();
        place_counters(&mut state, &catalog, &entry, source, CounterKind::Stun, 1).unwrap();
        place_counters(&mut state, &catalog, &entry, source, CounterKind::Age, 3).unwrap();
        let proposal = events::ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let arrival = commit_fixture_zone_moves(&mut state, &catalog, vec![proposal]).remove(0);
        entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: source, event: arrival.event,
        };
        let grave = state.card(source.id).unwrap().reference();
        let returned = state.move_object(grave, Zone::Battlefield, Some(CASTER)).unwrap();
        entry.object.source = Some(returned);
        assert!(place_source_death_counters(&mut state, &catalog, &entry, recipient, true).is_err());
        entry.object.source = Some(source);
        assert!(source_death_counter_amount(&state, &entry, CounterKind::Age).is_err());
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: arrival.event, discovery: None,
        });
        assert_eq!(source_death_counter_amount(&state, &entry, CounterKind::Age).unwrap(), 3);
        let restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        assert_eq!(source_death_counter_amount(&state, &restored, CounterKind::Age).unwrap(), 3);
        let mut forged = restored;
        forged.object.controller = SeatId(1);
        assert!(source_death_counter_amount(&state, &forged, CounterKind::Age).is_err());
        place_source_death_counters(&mut state, &catalog, &entry, recipient, true).unwrap();
        assert_eq!(state.counter_count(recipient, CounterKind::PlusOnePlusOne.name()).unwrap(), 2);
        assert_eq!(state.counter_count(recipient, CounterKind::Stun.name()).unwrap(), 1);

        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program = ProgramRef {
            card: CREATURE_ID.into(), ability: Some(format!("{CREATURE_ID}:death-draw-loss")),
        };
        entry.object.targets.clear();
        entry.instruction = 0;
        state.scheduler.stack.push(entry.clone());
        let mut replay = state.clone();
        let run = |state: &mut State, mut frame: StackEntry| {
            assert!(matches!(resolve_next_instruction(state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(_) | EffectProgress::CompleteWithReceipt { .. }));
            assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 2);
            assert_eq!(state.player(CASTER).unwrap().life, 40);
            frame.instruction = 1;
            *state.scheduler.stack.last_mut().unwrap() = frame.clone();
            assert!(matches!(resolve_next_instruction(state, &catalog, &frame).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)));
            assert_eq!(state.player(CASTER).unwrap().life, 38);
        };
        let restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        run(&mut state, entry);
        run(&mut replay, restored);
        assert_eq!(serde_json::to_vec(&state).unwrap(), serde_json::to_vec(&replay).unwrap());
    }

    #[test]
    fn exile_death_arrivals_handles_single_cohort_and_rejects_non_death() {
        let opponent = SeatId(1);
        let spell = card_def(
            SPELL_ID,
            "Exile Death Arrivals Fixture",
            CardType::Sorcery,
            Vec::new(),
            vec![Operation::ExileDeathArrivals],
        );
        let creature = card_def(CREATURE_ID, "Bear Fixture", CardType::Creature, Vec::new(), Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

        // 1. Single death arrival is exiled from graveyard.
        let mut single_state = fixture_state(
            &catalog,
            "exile-death-arrivals-single",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let s_spell = single_state
            .card(single_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let s_perm = single_state.battlefield().next().unwrap().reference();
        let s_source = single_state
            .move_object(s_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let s_prop =
            events::ZoneProposal::for_object(&single_state, s_perm, Zone::Graveyard, None).unwrap();
        let [s_arr] = commit_fixture_zone_moves(&mut single_state, &catalog, vec![s_prop])
            .try_into()
            .unwrap();
        let mut s_entry = stack_entry(s_source, Vec::new());
        s_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: s_arr.previous,
            event: s_arr.event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut single_state, &catalog, &s_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(single_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(single_state.objects_in(opponent, Zone::Exile).len(), 1);

        // 2. Cohort of two deaths where one already left graveyard exiles only the survivor.
        let mut cohort_state = fixture_state(
            &catalog,
            "exile-death-arrivals-cohort",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let c_spell = cohort_state
            .card(cohort_state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let c_perms: Vec<ObjectRef> = cohort_state
            .battlefield()
            .map(|card| card.reference())
            .collect();
        let c_source = cohort_state
            .move_object(c_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let c_props: Vec<events::ZoneProposal> = c_perms
            .iter()
            .map(|&perm| {
                events::ZoneProposal::for_object(&cohort_state, perm, Zone::Graveyard, None)
                    .unwrap()
            })
            .collect();
        let c_arrs = commit_fixture_zone_moves(&mut cohort_state, &catalog, c_props);
        let cohort_event = events::emit_caused(
            &mut cohort_state,
            c_arrs[0].event,
            events::EventKind::ZoneCohort {
                members: c_arrs
                    .iter()
                    .map(|arr| events::BoundMember {
                        event: arr.event,
                        subject: arr.previous,
                    })
                    .collect(),
            },
        )
        .unwrap();
        // Move the second card to hand before resolution so only the first remains in graveyard.
        cohort_state
            .move_object(c_arrs[1].object, Zone::Hand, Some(opponent))
            .unwrap();
        let mut c_entry = stack_entry(c_source, Vec::new());
        c_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: c_arrs[0].previous,
            event: cohort_event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut cohort_state, &catalog, &c_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(cohort_state.objects_in(opponent, Zone::Graveyard).is_empty());
        assert_eq!(cohort_state.objects_in(opponent, Zone::Exile).len(), 1);
        assert_eq!(cohort_state.objects_in(opponent, Zone::Hand).len(), 1);

        // 3. Non-death event (hand -> graveyard) fails closed.
        let mut non_death = fixture_state(
            &catalog,
            "exile-death-arrivals-non-death",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let n_spell = non_death
            .card(non_death.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let n_card = non_death
            .card(non_death.objects_in(opponent, Zone::Hand)[0])
            .unwrap()
            .reference();
        let n_source = non_death
            .move_object(n_spell, Zone::Stack, Some(CASTER))
            .unwrap();
        let n_prop =
            events::ZoneProposal::for_object(&non_death, n_card, Zone::Graveyard, None).unwrap();
        let [n_arr] = commit_fixture_zone_moves(&mut non_death, &catalog, vec![n_prop])
            .try_into()
            .unwrap();
        let mut n_entry = stack_entry(n_source, Vec::new());
        n_entry.trigger_context = events::TriggerContext::SubscribedZone {
            subject: n_arr.previous,
            event: n_arr.event,
        };
        assert_eq!(
            resolve_next_instruction(&mut non_death, &catalog, &n_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
    }

    #[test]
    fn fixed_counter_graveyard_return_enters_with_counter_and_rejects_reentered_source() {
        use crate::game::artifacts::instruction::LinkedEntryCounter;
        use crate::game::artifacts::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, fixture_ability};
        let operation = Operation::ReanimateSourceWithCounter { tapped: true,
            counter: LinkedEntryCounter { kind: CounterKind::Finality, count: 1 } };
        let mut definition = card_def(CREATURE_ID, "Returning creature",
            CardType::Creature, vec![], vec![]);
        let ability = format!("{CREATURE_ID}:return");
        definition.abilities.push(fixture_ability(
            ability.clone(), AbilityKind::Activated { activation: ActivationSpec {
                access: ActivationAccess::OwnGraveyard, timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 1, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                    loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
                },
                result: ActivationResult::Stack, spend_restriction: None, requirements: Default::default(),
            } },
            vec![], vec![operation.clone()],
        ));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = fixture_state(&catalog, "fixed-counter-return", vec![FixtureCard {
            definition: CREATURE_ID.into(), owner: CASTER, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let before = state.battlefield().next().unwrap().reference();
        let departure = ZoneProposal::for_object(&state, before, Zone::Graveyard, None).unwrap();
        let grave = commit_fixture_zone_moves(&mut state, &catalog, vec![departure]).remove(0);
        let mut entry = stack_entry(grave.object, vec![]);
        entry.action_announcement = Some(grave.event);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.program = ProgramRef { card: CREATURE_ID.into(), ability: Some(ability) };
        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(
            start_zone_change(&mut state, &catalog, &entry, &operation, None, &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let arrived = state.battlefield().next().unwrap();
        assert!(!state.object(grave.object).is_ok());
        assert!(arrived.tapped);
        assert_eq!(arrived.counters.get("finality"), Some(&1));
        let proposed = ZoneProposal::for_object(&state, arrived.reference(), Zone::Graveyard, None).unwrap();
        let exile = commit_fixture_zone_moves(&mut state, &catalog, vec![proposed]).remove(0);
        assert_eq!(exile.destination, Zone::Exile);
        assert!(movement_proposals(&state, &catalog, &entry, &operation, None).is_err());
        assert!(Operation::ReanimateSourceWithCounter { tapped: false, counter: LinkedEntryCounter {
            kind: CounterKind::Finality, count: 2,
        }}.validate().is_err());
    }

    #[test]
    fn counterless_return_uses_death_incarnation_owner_and_two_stun_counters() {
        let creature = card_def(CREATURE_ID, "Stun return", CardType::Creature, vec![], vec![]);
        let catalog = fixture_catalog_v6(vec![creature]).unwrap();
        for had_counter in [false, true] {
            let mut state = fixture_state(&catalog, "counterless-return", vec![FixtureCard {
                definition: CREATURE_ID.into(), owner: SeatId(1), controller: CASTER,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let source = state.battlefield().next().unwrap().reference();
            if had_counter {
                state.object_mut(source).unwrap().counters.insert("charge".into(), 1);
            }
            let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, vec![proposal], events::ZoneOptions::default(),
            ).unwrap() else { panic!("unexpected death replacement") };
            let demand = events::DepartureDemand { counters: true, ..Default::default() };
            let death = events::commit_zone_change_with_demands(
                &mut state, &catalog, draft, std::collections::BTreeMap::from([(source, demand)]),
            ).unwrap().remove(0);
            let mut entry = stack_entry(source, vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.trigger_context = events::TriggerContext::SubscribedZone { subject: source, event: death.event };
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: death.event, discovery: None,
            });
            let op = Operation::ReturnCounterlessDeathTapped;
            let proposals = movement_proposals(&state, &catalog, &entry, &op, None).unwrap();
            if had_counter {
                assert!(proposals.is_empty());
                continue;
            }
            let options = ordinary_zone_options(&state, &catalog, &entry, &op, &proposals).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, proposals, options,
            ).unwrap() else { panic!("unexpected return replacement") };
            let returned = events::commit_zone_change_with_demands(
                &mut state, &catalog, draft, Default::default(),
            ).unwrap().remove(0);
            let card = state.object(returned.object).unwrap();
            assert_eq!(card.controller, SeatId(1));
            assert!(card.tapped);
            assert_eq!(card.counters.get("stun"), Some(&2));
            assert!(movement_proposals(&state, &catalog, &entry, &op, None).unwrap().is_empty());
        }
    }

    #[test]
    fn require_blocking_this_combat_fails_closed_before_untap_and_records_requirement() {
        let opponent = SeatId(1);
        let mut attacker_def = card_def(
            SPELL_ID,
            "Provoke Attacker Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        attacker_def.keywords.push(Keyword::Haste);
        attacker_def.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:provoke"),
            kind: AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::SelfAttacked,
            },
            targets: vec![TargetRequirement::Creature],
            instructions: vec![Operation::RequireBlockingThisCombat {
                blocker: 0,
                untap_blocker: true,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let blocker_def = card_def(
            CREATURE_ID,
            "Tapped Blocker Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![attacker_def, blocker_def]).unwrap();
        let mut state = fixture_state(
            &catalog,
            "provoke-fail-closed-cause",
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: opponent,
                    controller: opponent,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let attacker_ref = state
            .battlefield()
            .find(|card| card.controller == CASTER)
            .unwrap()
            .reference();
        let blocker_ref = state
            .battlefield()
            .find(|card| card.controller == opponent)
            .unwrap()
            .reference();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            CASTER,
            &[combat::AttackAssignment {
                attacker: attacker_ref,
                defender: opponent,
                permanent: None,
            }],
        )
        .unwrap();

        // Missing cause fails closed BEFORE untapping blocker.
        let mut missing_entry =
            stack_entry(attacker_ref, vec![Target::Object { object: blocker_ref }]);
        missing_entry.object.kind = StackKind::TriggeredAbility;
        missing_entry.object.program = ProgramRef {
            card: SPELL_ID.into(),
            ability: Some(format!("{SPELL_ID}:provoke")),
        };
        assert_eq!(
            resolve_next_instruction(&mut state, &catalog, &missing_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
        assert!(state.object(blocker_ref).unwrap().tapped);
        assert!(state.combat.blocking_requirements().is_empty());

        // Zero EventId fails closed BEFORE untapping blocker.
        let mut zero_entry = missing_entry.clone();
        zero_entry.action_announcement = Some(events::EventId(0));
        assert_eq!(
            resolve_next_instruction(&mut state, &catalog, &zero_entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
        assert!(state.object(blocker_ref).unwrap().tapped);
        assert!(state.combat.blocking_requirements().is_empty());

        // Valid cause untaps blocker AND records the blocking requirement.
        let cause_event = events::emit(
            &mut state,
            events::EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan {
                active: CASTER,
                number: 1,
            }),
        )
        .unwrap();
        let mut valid_entry = missing_entry;
        valid_entry.action_announcement = Some(cause_event);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &valid_entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!state.object(blocker_ref).unwrap().tapped);
        assert_eq!(
            state.combat.blocking_requirements(),
            &[combat::BlockingRequirement {
                cause: cause_event,
                member: 0,
                attacker: attacker_ref,
                blocker: Some(blocker_ref),
            }]
        );
    }

    fn discard_exile_play_setup(
        card_owner: SeatId,
        controller: SeatId,
        duration: crate::game::artifacts::library::ImpulseDuration,
        name: &str,
    ) -> (Catalog, State, ObjectRef, ObjectRef, events::EventId, StackEntry) {
        let mut source_def = card_def(
            SPELL_ID,
            "Discard Exile Play Fixture",
            CardType::Enchantment,
            Vec::new(),
            Vec::new(),
        );
        assert!(matches!(source_def.abilities.as_slice(), [spell] if matches!(spell.kind, AbilityKind::Spell)));
        source_def.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:on-discard"),
            kind: AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::CardDiscarded {
                    player: crate::game::artifacts::trigger::PlayerRelation::Any,
                    predicate: None,
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::ExileDiscardedCardForPlay { duration }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let card_def_item = card_def(
            CREATURE_ID,
            "Discarded Card Fixture",
            CardType::Creature,
            Vec::new(),
            Vec::new(),
        );
        let catalog = fixture_catalog_v6(vec![source_def, card_def_item]).unwrap();
        let mut state = fixture_state(
            &catalog,
            name,
            vec![
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: controller,
                    controller,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: card_owner,
                    controller: card_owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = scheduler::Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let source_ref = state
            .battlefield()
            .find(|card| card.definition == SPELL_ID)
            .unwrap()
            .reference();
        let hand_ref = state
            .objects_in(card_owner, Zone::Hand)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .unwrap();
        let proposal =
            events::ZoneProposal::for_object(&state, hand_ref, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&mut state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected complete discard zone draft");
        };
        let arrivals = events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap();
        assert_eq!(arrivals.len(), 1);
        let gy_ref = arrivals[0].object;
        let discard_event = arrivals[0].event;
        let mut entry = stack_entry(source_ref, Vec::new());
        entry.object.controller = controller;
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program = ProgramRef {
            card: SPELL_ID.into(),
            ability: Some(format!("{SPELL_ID}:on-discard")),
        };
        entry.trigger_context = events::TriggerContext::Discard {
            event: discard_event,
        };
        (catalog, state, source_ref, gy_ref, discard_event, entry)
    }

    #[test]
    fn exile_discarded_card_for_play_grants_permission_for_owner_and_opponent() {
        // Same seat (owner == controller) with ThisTurn.
        let (catalog, mut state, _source, gy_ref, _ev, entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-self-this-turn",
        );
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let exiled = state
            .objects_in(CASTER, Zone::Exile)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .expect("discarded card should be exiled");
        assert_ne!(exiled, gy_ref);
        assert!(state.play_permission(CASTER, exiled).is_some());

        // Opponent discarded, controller gets UntilEndOfNextTurn permission.
        let opponent = SeatId(1);
        let (catalog, mut state, _source, _gy_ref, _ev, entry) = discard_exile_play_setup(
            opponent,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::UntilEndOfNextTurn,
            "exile-discarded-play-opponent-next-turn",
        );
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let exiled = state
            .objects_in(opponent, Zone::Exile)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .expect("opponent discarded card should be exiled");
        assert!(state.play_permission(CASTER, exiled).is_some());
        assert!(state.play_permission(opponent, exiled).is_none());
    }

    #[test]
    fn exile_discarded_card_for_play_fails_closed_when_redirected_or_stale() {
        // Stale incarnation: card already moved out of graveyard before trigger resolves.
        let (catalog, mut state, _source, gy_ref, _ev, entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-stale",
        );
        let proposal =
            events::ZoneProposal::for_object(&state, gy_ref, Zone::Exile, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&mut state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected complete exile draft");
        };
        let moved = events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .unwrap();
        let already_exiled = moved[0].object;
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.play_permission(CASTER, already_exiled).is_none());

        // Redirected discard (e.g., Hand -> Exile instead of Hand -> Graveyard).
        let (catalog, mut state, source_ref, _gy_ref, _ev, mut entry) = discard_exile_play_setup(
            CASTER,
            CASTER,
            crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            "exile-discarded-play-redirected",
        );
        let redirected_event = events::emit(
            &mut state,
            events::EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(source_ref),
                destination: Zone::Exile,
                entry: None,
                details: None,
            },
        )
        .unwrap();
        entry.trigger_context = events::TriggerContext::Discard {
            event: redirected_event,
        };
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.play_permission(CASTER, source_ref).is_none());
    }
}
