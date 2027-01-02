//! Object-safe host trait bridging `np-rules-effects-dispatch` to unextracted
//! `rules-runtime` modules (layers, events, scheduler, combat, actions, and
//! sibling `effects::*` handlers).
#![allow(unused_imports)]

use std::any::Any;
use std::collections::BTreeMap;
use std::ops::Range;
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::cost::{CostSlotId, ModeId};
use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::instruction::*;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::*;
use np_card_program::artifacts::quantity::*;
use np_card_program::artifacts::recipient::*;
use np_card_program::artifacts::*;
use np_card_program::layer_spec::{Duration, Modifier};
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
use np_rules_state_data::effects::counter_kind_choice::Rule;
use np_rules_state_data::effects::*;

use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind, QuantityDemand};
use np_rules_state_data::events::destruction_regeneration::{DestructionCause, DestructionContinuation, DestructionProposal};
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind,
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues, PhaseReturn};
use np_rules_state_data::scheduler::StackEntry;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::token_die::D20TokenResult;
use np_card_program::combat_spec::DeclarationRestriction;
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VentureMode { Ordinary, Undercity }
use np_card_program::layer_spec::SourceContinuitySnapshot;
use serde::{Deserialize, Serialize};
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::attack_obligations::BlockingRequirement;
use np_rules_state_data::effects::choose_mana::ChooseManaRequest;
use np_rules_state_data::effects::private_selection::hand_inspection::{HandInspectionMove, HandInspectionRequest};
use np_rules_state_data::effects::private_selection::target_library_inspection::{TargetLibraryInspectionMove, TargetLibraryInspectionRequest};
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::events::damage::ReplacementChoice;
use np_rules_state_data::events::destruction_regeneration::{DeathExileMark, DestructionChoice};
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::scheduler::types::{CounterTargetSnapshot, TurnState};
use np_rules_state_data::state::{
    Card, ChampionPairKey, ExileLinkLifetime, LibraryPosition, ObjectRef, PermittedPlayPrice,
    PlayPermissionDuration, PlayerCounterName, SeatId, StackId, State, StateError, Zone,
};
type CounterObject = ObjectRef;
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection, Target};

use crate::types::{EffectDecision, EffectProgress, InstructionOutcome};

#[derive(Clone)]
pub struct ZoneDraft(pub Arc<dyn Any + Send + Sync>);
impl std::fmt::Debug for ZoneDraft { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.debug_struct("ZoneDraft").finish_non_exhaustive() } }

#[derive(Clone)]
pub struct DamageDraft(pub Arc<dyn Any + Send + Sync>);
impl std::fmt::Debug for DamageDraft { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.debug_struct("DamageDraft").finish_non_exhaustive() } }

#[derive(Clone)]
pub struct CounterDraft(pub Arc<dyn Any + Send + Sync>);
impl std::fmt::Debug for CounterDraft { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.debug_struct("CounterDraft").finish_non_exhaustive() } }

#[derive(Clone)]
pub struct DestructionDraft(pub Arc<dyn Any + Send + Sync>);
impl std::fmt::Debug for DestructionDraft { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.debug_struct("DestructionDraft").finish_non_exhaustive() } }

#[derive(Clone)]
pub struct FaceUpExileProof(pub Arc<dyn Any + Send + Sync>, pub Vec<ZoneArrival>);
impl FaceUpExileProof { pub fn arrivals(&self) -> &[ZoneArrival] { &self.1 } }
impl std::fmt::Debug for FaceUpExileProof { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.debug_struct("FaceUpExileProof").field("arrivals", &self.1.len()).finish() } }

#[derive(Clone, Debug)]
pub struct OpaqueValue(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext { pub controller: SeatId, pub source: Option<ObjectRef> }

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct TargetContext { pub actor: SeatId, pub source: Option<ObjectRef>, pub source_stack: Option<StackId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PermanentStatusChange {
    BecomeMonstrous(u32), BecomeRenowned, Harness,
    SetClassLevel { expected: Option<u8>, level: u8 }, Unearth, BecomeSaddled, SolveCase,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate { pub object: ObjectRef, pub counter: CounterKind, pub before: u32, pub after: u32 }

#[derive(Clone, Debug)]
pub enum ZoneProgress { Complete(ZoneDraft), Awaiting(ZoneContinuation) }

#[derive(Clone, Debug)]
pub enum DamageProgress { Complete(DamageDraft), Awaiting(DamageContinuation) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntry { SpellTarget(ObjectRef), SpellTargetPlayer(SeatId), EffectRecipient(ObjectRef), EffectPlayer(SeatId), Unspecified }

#[derive(Clone, Debug)]
pub enum AuraEntryProgress { Complete(Option<PreparedAuraAttachment>), Awaiting(ZoneContinuation) }

pub type CombatError = Error;


#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection { Place, Remove, PayRemoval }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg { pub object: ObjectRef, pub counter: CounterKind, pub direction: CounterDirection, pub amount: u32, pub cause: Option<EventId> }

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DepartureDemand {
    pub effective: bool, pub offering_cost: bool, pub damage: bool, pub attachments: bool,
    pub attack_declaration: Option<EventId>, pub quantities: Vec<QuantityDemand>,
    pub counters: bool, pub modified: bool, pub attacking: bool,
}

#[derive(Clone, Debug)]
pub struct CounterReceipt { pub event: EventId, pub update: CounterAmountUpdate }

#[derive(Clone, Debug)]
pub struct PreparedCounters(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Debug)]
pub enum DestructionProgress { Complete(DestructionDraft), Awaiting(DestructionContinuation) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawMode { Opening, DuringPlay }

#[derive(Clone, Debug)]
pub enum DrawProgress { Prohibited, Empty, Zone(ZoneProgress) }

#[derive(Clone, Debug)]
pub enum DrawResult {
    Prohibited, ExiledForTurn, Empty,
    Drawn { card: ObjectRef, event: EventId, arrival: ZoneArrival },
    Replaced { arrival: ZoneArrival },
}

#[derive(Clone, Debug)]
pub struct FaceDownArrival { pub arrival: ZoneArrival, pub manifest_event: Option<EventId> }

#[derive(Clone, Debug)]
pub enum LifeGainPlan { None, Fixed { seat: SeatId, amount: u32 }, FixedMany { seats: Vec<SeatId>, amount: u32 }, ActualLossSum { seat: SeatId } }

#[derive(Clone, Debug)]
pub struct LifeBatch { pub losses: Vec<(SeatId, u32)>, pub gain: LifeGainPlan, pub source: Option<DamageSource>, pub cause: Option<EventId> }

#[derive(Clone, Debug)]
pub struct AdmittedModeBody<'a> { pub mode: Option<ModeId>, pub instructions: &'a [Operation] }

#[derive(Clone, Debug)]
pub struct AdmittedInstruction<'a> { pub operation: &'a Operation, pub body: &'a [Operation], pub path: InstructionPath }

#[derive(Clone, Debug)]
pub struct BoundAbilityBody<'a> { pub targets: &'a [TargetRequirement], pub target_groups: &'a [TargetGroup], pub instructions: &'a [Operation], pub mode: Option<ModeId> }

#[derive(Clone, Debug)]
pub struct Occurrence<'a> { pub requirements: &'a [TargetRequirement], pub range: Range<usize> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachmentPurpose<'a> {
    Equip { activator: SeatId, requirement: &'a TargetRequirement },
    OpponentCreature { activator: SeatId, requirement: &'a TargetRequirement },
    ReconfigureAttach { activator: SeatId, requirement: &'a TargetRequirement },
    Effect,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryAim { Chosen(AttackRecipient) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EnteringAttack { pub controller: SeatId, pub arrival: ObjectRef, pub arrival_event: EventId, pub combat: EventId, pub aim: EntryAim }

#[derive(Clone, Debug)]
pub struct GoadBatchResult { pub goaded: Vec<(ObjectRef, EventId)>, pub skipped: Vec<ObjectRef> }

#[derive(Clone, Debug)]
pub enum ApnapStep {
    Draw(Box<EffectProgress>), Complete(bool),
    AwaitingSeat(np_rules_state_data::effects::private_selection::ApnapChoice),
    AwaitingMove(np_rules_state_data::effects::private_selection::ApnapMove),
}

#[derive(Clone, Debug)]
pub enum SacrificeStep { Complete(bool), Pending(np_rules_state_data::effects::committed_sacrifice::CommittedSacrificePending) }

#[derive(Clone, Debug)]
pub enum LibraryProgress { Complete, Pending(np_rules_state_data::effects::library::LibraryRequest) }

#[derive(Clone, Debug)]
pub enum SearchNamedProgress { Complete, Pending(np_rules_state_data::effects::search_named::SearchNamedRequest) }

#[derive(Clone, Debug)]
pub enum TemptProgress { Complete(u32), Pending(np_rules_state_data::effects::tempt::RingBearerRequest) }

#[derive(Clone, Debug)]
pub enum VentureProgress { Complete, Pending(np_rules_state_data::effects::dungeon::VentureRoomRequest) }

#[derive(Clone, Debug)]
pub enum HandInspectionProgress {
    Complete { applied: bool, disclosure: Option<OpaqueValue>, private_knowledge: Option<OpaqueValue>, exile_grant: Option<OpaqueValue> },
    PendingRequest { request: HandInspectionRequest, disclosure: Option<OpaqueValue>, private_knowledge: Option<OpaqueValue> },
    PendingMove { request: HandInspectionMove, disclosure: Option<OpaqueValue>, private_knowledge: Option<OpaqueValue> },
}

#[derive(Clone, Debug)]
pub enum TargetLibraryInspectionProgress {
    Complete { applied: bool },
    PendingRequest { request: TargetLibraryInspectionRequest },
    PendingMove { request: TargetLibraryInspectionMove },
}

#[derive(Clone, Debug)]
pub enum PrefixPlan { Order(SeatId, Vec<ObjectRef>), Ready(Vec<ZoneProposal>) }

#[derive(Clone, Debug)]
pub enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>), Life(LifeBatch),
    Draw { seat: SeatId, amount: u32 }, DrawMany { plan: Vec<(SeatId, u32)> },
    Destruction(Vec<DestructionProposal>),
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum CounterDestination { #[default] Graveyard, Exile, OwnerHand, OwnerLibraryTop, OwnerLibraryBottom }

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum CounterFollowupPolicy { #[default] OnlyIfCountered, AlwaysIfTargeted }

#[derive(Clone, Debug)]
pub enum CounterOutcome {
    Missing,
    Uncounterable { snapshot: CounterTargetSnapshot },
    Countered { snapshot: CounterTargetSnapshot, destination: CounterDestination, owner: Option<SeatId>, arrival: Option<ZoneArrival> },
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ManaRecipient { #[default] Controller, ContextPlayer }

#[derive(Clone, Debug)]
pub struct ManaEffectOutcome(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Debug)]
pub struct ManifestResult { pub arrival: ObjectRef, pub zone_event: EventId, pub manifest_event: EventId }

#[derive(Clone, Debug)]
pub struct ManifestDreadResult { pub manifested: Option<ManifestResult>, pub graveyarded: Vec<ObjectRef> }

#[derive(Clone, Debug)]
pub struct QuantitySnapshot { pub raw: i32, pub magnitude: u32, pub from_departure: bool }

#[derive(Clone, Debug)]
pub struct RevealedTop { pub receipt: LibraryRevealReceipt, pub proposal: Option<ZoneProposal> }

#[derive(Clone, Debug)]
pub struct PreparedAuraAttachment(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Debug, Default)]
pub struct TextBoxSnapshot {
    pub name: String, pub additional_rules_names: Vec<String>, pub text: String, pub executable_text: String,
    pub display_only: bool, pub abilities: Vec<String>, pub mana_value: Option<i64>, pub colors: Vec<ManaColor>,
    pub supertypes: Vec<String>, pub card_types: Vec<CardType>, pub subtypes: Vec<String>,
    pub power: Option<i32>, pub toughness: Option<i32>,
}

#[derive(Clone, Debug)]
pub struct PredicateFacts(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Debug)]
pub struct CharacteristicRead(pub Arc<dyn Any + Send + Sync>);

pub use np_card_program::artifacts::instruction::AirbendSubjects;

#[derive(Clone, Debug)]
pub struct PaymentQuote(pub Arc<dyn Any + Send + Sync>);

#[derive(Clone, Debug)]
pub struct AuthorizedLibraryPrompt<'a> { pub instruction: LibraryInstruction, pub owner: SeatId, pub observed: &'a [ObjectRef] }

#[derive(Clone, Debug)]
pub struct AuthorizedPrivatePrompt { pub owner: SeatId, pub ordered: bool, pub observed: Vec<ObjectRef> }

#[derive(Clone, Debug)]
pub struct TombPrompt(pub Arc<dyn Any + Send + Sync>);

/// Object-safe host trait bridging `np-rules-effects-dispatch` to `rules-runtime`.
pub trait EffectsDispatchHost {
    fn actions_bound_ability_body<'a>(&self,  ability: &'a AbilityDefinition, paid: Option<&np_rules_state_data::actions::PaidCostReceipt>, ) -> Result<BoundAbilityBody<'a>, Error>;
    fn actions_bound_group<'a>(&self,  groups: &[DeclaredTargetGroup], targets: &'a [Target], wanted: TargetGroupId, ) -> Result<&'a [Target], Error>;
    fn actions_bound_mode_parts_for_entry<'a>(&self,  ability: &'a AbilityDefinition, entry: &StackEntry, ) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn actions_count_legal_targets(&self,  state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, ) -> Result<usize, Error>;
    fn actions_disguise_reveal_current(&self,  state: &mut State, departing: Option<&[SeatId]>, ) -> Result<(), Error>;
    fn actions_disguise_spell_program(&self) -> &'static AbilityDefinition;
    fn actions_ninjutsu_execute_ninjutsu_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn actions_resolution_mana_slots(&self,  state: &State, catalog: &Catalog, request: &ResolutionManaRequest, ) -> Result<Vec<ChoiceSlot>, Error>;
    fn actions_target_is_legal(&self,  state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target, ) -> Result<bool, Error>;
    fn actions_validate_resolution_shared_types(&self,  state: &State, catalog: &Catalog, authored: &[TargetGroup], declared: &[DeclaredTargetGroup], targets: &[Target], ) -> Result<bool, Error>;
    fn admission_is_fixed_discard_x_activation(&self, ability: &AbilityDefinition, min_x: u16, color: ManaColor) -> bool;
    fn admission_is_named_hand_cast_win(&self, ability: &AbilityDefinition, operation: &Operation) -> bool;
    fn airbend_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, subjects: AirbendSubjects, ) -> Result<Vec<ZoneProposal>, Error>;
    fn airbend_publish_permissions(&self,  state: &mut State, entry: &StackEntry, arrivals: &[ZoneArrival], ) -> Result<(), Error>;
    fn amounts_committed_cast_mana_value(&self, state: &State, entry: &StackEntry) -> Result<u32, Error>;
    fn amounts_magnitude(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr, ) -> Result<u32, Error>;
    fn amounts_signed_value(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr, ) -> Result<i32, Error>;
    fn amounts_snapshot_maximum_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity, ) -> Result<QuantitySnapshot, Error>;
    fn amounts_token_quantity(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr, ) -> Result<u32, Error>;
    fn attached_permanent_add_counters_after_source_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, counter: CounterKind, amount: u32, ) -> Result<bool, Error>;
    fn attached_permanent_add_counters_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, counter: CounterKind, amount: u32, ) -> Result<Vec<CounterReceipt>, Error>;
    fn attached_permanent_apply_bound_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation, ) -> Result<bool, Error>;
    fn attached_permanent_enchanted_creature_for_move(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<ObjectRef>, Error>;
    fn attached_permanent_live_or_departed_attached_creature(&self,  state: &State, catalog: &Catalog, source: ObjectRef, ) -> Result<Option<ObjectRef>, Error>;
    fn attached_permanent_prepare_enchanted_fight(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: Option<u8>, ) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error>;
    fn attached_permanent_regenerate_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, ) -> Result<bool, Error>;
    fn attached_permanent_resolve_attached_permanent(&self,  state: &State, catalog: &Catalog, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, ) -> Result<Option<ObjectRef>, Error>;
    fn attached_permanent_tap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, ) -> Result<bool, Error>;
    fn attached_permanent_transformed_aura_return_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn attached_permanent_untap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, ) -> Result<bool, Error>;
    fn attack_milestone_threshold_met(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn attack_modifiers_modify_attackers_with_artifact_entry_bonus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, base: &Modifier, bonus: &Modifier, ) -> Result<EffectProgress, Error>;
    fn attack_modifiers_other_creatures_attacking_opponents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier, ) -> Result<EffectProgress, Error>;
    fn basic_land_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath, ) -> Result<Option<np_rules_state_data::effects::basic_land_type::Request>, Error>;
    fn batch_bound_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, ) -> Result<Option<SeatId>, Error>;
    fn batch_canonical_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, effect: &CanonicalEffect, cause: Option<EventId>, ) -> Result<Option<PreparedCanonicalEffect>, Error>;
    fn batch_canonical_prepare_creature_cohort(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, ) -> Result<Vec<DamageProposal>, Error>;
    fn batch_damage_source_or(&self, state: &State, catalog: &Catalog, entry: &StackEntry, missing: &str) -> Result<DamageSource, Error>;
    fn batch_destruction_event_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch, cause: Option<EventId>, ) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, Error>;
    fn batch_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch, ) -> Result<Vec<ZoneProposal>, Error>;
    fn batch_token_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Option<&RecipientRef>, ) -> Result<Vec<SeatId>, Error>;
    fn bindings_battlefield_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, ) -> Result<Vec<SeatId>, Error>;
    fn bindings_blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn bindings_bound_entry_controller(&self, state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error>;
    fn bindings_bound_object_controller(&self,  state: &State, entry: &StackEntry, object: ObjectRef, ) -> Result<Option<SeatId>, Error>;
    fn bindings_bound_player_set(&self,  state: &State, entry: &StackEntry, recipient: &RecipientRef, ) -> Result<Vec<SeatId>, Error>;
    fn bindings_bound_target_group<'a>(&self, entry: &'a StackEntry, group: u16) -> Result<&'a [Target], Error>;
    fn bindings_current_bound_target(&self,  state: &State, entry: &StackEntry, slot: usize, ) -> Result<Option<Target>, Error>;
    fn bindings_declared_target_groups<'a>(&self, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error>;
    fn bindings_event_counter_object(&self,  state: &State, entry: &StackEntry, binding: EventCounterBinding, ) -> Option<ObjectRef>;
    fn bindings_event_plus_one_counter_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, amount: np_card_program::artifacts::instruction::EventPlusOneCounterAmount, ) -> Result<Option<(ObjectRef, u32)>, Error>;
    fn bindings_legal_bound_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error>;
    fn bindings_legal_target_object(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, ) -> Result<Option<ObjectRef>, Error>;
    fn bindings_live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef>;
    fn bindings_paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn bindings_paid_tapped_activation_source(&self, entry: &StackEntry) -> Result<ObjectRef, Error>;
    fn bindings_source_facts(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<DamageSource>, Error>;
    fn bindings_target_context(&self, entry: &StackEntry) -> TargetContext;
    fn bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error>;
    fn bounded_hand_cast_execute_bounded_hand_cast(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn cases_resolve_solve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn cast_permissions_execute_grant_cast_permission(&self,  state: &mut np_rules_state_data::state::State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, grant: &np_card_program::artifacts::instruction::CastPermissionGrant, ) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error>;
    fn cast_targeted_graveyard_execute_cast_targeted_graveyard(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: &GraveyardSpellSource, owner: GraveyardSpellOwner, payment: GraveyardSpellPayment, exile_on_graveyard: GraveyardSpellExile, mana_value_max: Option<u32>, types_any: &[CardType], subtype: Option<&str>, allow_land_play: bool, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn champion_source(&self,  state: &State, entry: &StackEntry, entering: bool, ) -> Result<ObjectRef, Error>;
    fn champion_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, pair: ChampionPairKey, predicate: &ObjectPredicate, ) -> Result<EffectProgress, Error>;
    fn choose_graveyard_return_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, spec: &ChooseGraveyardReturnSpec, ) -> Result<EffectProgress, Error>;
    fn choose_mana_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, amount: u32, combination: bool, colors: [bool; 5], ) -> Result<EffectProgress, Error>;
    fn choose_mana_optional_islands_request(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<ChooseManaRequest>, Error>;
    fn choose_option_chooseoptionrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, ) -> Result<Option<np_rules_state_data::effects::choose_option::ChooseOptionRequest>, Error>;
    fn choose_option_chosen_attack(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, object: np_rules_state_data::state::ObjectRef, ) -> Result< ( np_rules_state_data::events::EventId, np_rules_state_data::combat::AttackRecipient, ), Error, >;
    fn choose_option_chosen_creature(&self,  state: &State, entry: &StackEntry, ) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), Error>;
    fn choose_option_chosen_movement(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, returning: bool, ) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn choose_option_chosen_transfer(&self, op: &Operation) -> bool;
    fn choose_option_draw_target_opponent_hand_surplus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn choose_option_transfer_domain(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Vec<np_card_program::artifacts::CounterKind>,Error>;
    fn choose_option_transfer_one(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: np_card_program::artifacts::CounterKind, ) -> Result<EffectProgress,Error>;
    fn choose_untap_lands_chooseuntaplandschoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope, ) -> Result<Option<np_rules_state_data::effects::choose_untap_lands::ChooseUntapLandsChoice>, Error>;
    fn cipher_decline_slot(&self) -> ChoiceSlot;
    fn cipher_start_copy(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn cipher_start_encode(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn cipher_valid_encode_departure(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, departure: &DepartureReceipt, ) -> bool;
    fn clash_begin(&self, state: &State, entry: &StackEntry, path: InstructionPath) -> EffectProgress;
    fn combat_become_blocked_by_effect(&self,  state: &mut State, catalog: &Catalog, attacker: ObjectRef, cause: Option<np_rules_state_data::events::EventId>, ) -> Result<bool, CombatError>;
    fn combat_commit_attacking_entry(&self,  state: &mut State, catalog: &Catalog, input: EnteringAttack, ) -> Result<Option<EventId>, CombatError>;
    fn combat_creature_damage_prepare_fight_cohort(&self,  state: &State, catalog: &Catalog, pairs: &[(ObjectRef, ObjectRef)], ) -> Result<Vec<DamageProposal>, Error>;
    fn combat_require_blocking_this_combat(&self,  state: &mut State, requirement: BlockingRequirement, ) -> Result<bool, CombatError>;
    fn combat_suppress_combat_damage(&self,  state: &mut State, source: ObjectRef, cause: np_rules_state_data::events::EventId, ) -> Result<bool, CombatError>;
    fn committed_sacrifice_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, ) -> Result<SacrificeStep, Error>;
    fn conditional_counter_begin(&self,  state: &State, entry: &StackEntry, slot: usize, price: &ManaCost, ) -> Result<EffectProgress, Error>;
    fn conditional_counter_begin_dynamic(&self,  state: &State, entry: &StackEntry, slot: usize, generic_amount: u32, ) -> Result<EffectProgress, Error>;
    fn conditional_counter_dynamic_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr, ) -> Result<u32, Error>;
    fn conditional_counter_generic_price(&self, generic_amount: u32) -> Result<ManaCost, Error>;
    fn conditional_counter_is_post_counter_power_tax(&self, ability: &AbilityDefinition, groups: &[TargetGroup]) -> bool;
    fn conditional_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, target: u8, condition: CreatureDestructionCondition, ) -> Result<Vec<DestructionProposal>, Error>;
    fn conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, ) -> Result<EffectProgress, Error>;
    fn conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn connive_equipped_subject(&self,  state: &State, entry: &StackEntry, ) -> Result<(ObjectRef, u32), Error>;
    fn connive_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef, actor: SeatId, ) -> Result<(), Error>;
    fn controlled_attachment_set_controlledattachmentchoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target, ) -> Result<Option<np_rules_state_data::effects::controlled_attachment_set::ControlledAttachmentChoice>, Error>;
    fn controlled_attachment_set_attach_announced_pair(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn controlled_attachment_set_attach_source_aura(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn copy_retarget_copyretargetrequest_mandatory(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool, ) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn copy_retarget_copyretargetrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, ) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn copy_retarget_copyretargetrequest_prepare_original(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, ) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn copy_retarget_copyretargetrequest_prepare_source_redirect(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool, ) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error>;
    fn copy_retarget_original_for_copy(&self,  state: &State, entry: &StackEntry, source: &StackCopySource, ) -> Result<Option<StackId>, Error>;
    fn copy_transform_token_cleanup_due_turn(&self, state: &State, cleanup: TokenCleanup) -> u64;
    fn counter_followup_counter_ability_and_destroy_source(&self,  state: &mut State, catalog: &Catalog, resolving: &StackEntry, target: StackId, ) -> Result<EffectProgress, Error>;
    fn counter_followup_counter_context_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination, ) -> Result<CounterOutcome, Error>;
    fn counter_followup_counter_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: CounterDestination, ) -> Result<CounterOutcome, Error>;
    fn counter_followup_execute_with_options(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath, destination: CounterDestination, guard: Option<np_card_program::artifacts::instruction::CounterSpellGuard>, policy: CounterFollowupPolicy, ) -> Result<EffectProgress, Error>;
    fn counter_followup_record_snapshot(&self,  state: &mut State, resolving_id: StackId, snapshot: CounterTargetSnapshot, ) -> Result<(), Error>;
    fn counter_followup_spell_condition_met(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, condition: np_card_program::artifacts::instruction::CounterSpellCondition, ) -> Result<bool, Error>;
    fn counter_followup_target_spell_has_color(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, color: np_card_program::artifacts::ManaColor, ) -> Result<bool, Error>;
    fn counter_kind_choice_counterkindchoice_read(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rule: Rule, ) -> Result<Option<np_rules_state_data::effects::counter_kind_choice::CounterKindChoice>, Error>;
    fn counter_kind_choice_rule_for_operation(&self, operation: &np_card_program::artifacts::Operation) -> np_rules_state_data::effects::counter_kind_choice::Rule;
    fn counter_placement_counterremovalchoice_prepare(&self,  state: &State, entry: &StackEntry, subject: CounterObject, up_to_three: bool, ) -> Result<Option<np_rules_state_data::effects::counter_placement::CounterRemovalChoice>, Error>;
    fn counter_placement_add_double_plus_counters_and_gain_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, ) -> Result<EffectProgress, Error>;
    fn counter_placement_apply_creature_clause(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, domain: &np_card_program::artifacts::action_targets::TargetGroup, action: np_card_program::artifacts::instruction::CreatureClauseAction, ) -> Result<EffectProgress, Error>;
    fn counter_placement_clear_opponent_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn counter_placement_controlled_creature_counter_total(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn counter_placement_counter_qualified_attackers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn counter_placement_distribute_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: CounterKind, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_captured_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, followup: np_card_program::artifacts::instruction::CounterSetFollowup, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_controller_power_above_base_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_counter_group(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, include_source: bool, kind: CounterKind, count: u32, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_creature_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_double_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_place_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, count: u32, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_place_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, counter: &PlayerCounterName, amount: u32, ) -> Result<EffectProgress, Error>;
    fn counter_placement_execute_target_player_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, predicate: &ObjectPredicate, kind: CounterKind, count: u32, ) -> Result<EffectProgress, Error>;
    fn counter_placement_place_kinds_on_announced_groups(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2], ) -> Result<EffectProgress, Error>;
    fn counter_placement_place_scaled_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn creature_modifiers_apply_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: CreatureCohortModifierPlan, ) -> Result<EffectProgress, Error>;
    fn creature_modifiers_apply_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: &CreatureModifierPlan, ) -> Result<EffectProgress, Error>;
    fn creature_modifiers_protect_countered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn creature_modifiers_set_controller_base_to_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, all_creature_types: bool, ) -> Result<bool, Error>;
    fn creature_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath, ) -> Result<Option<np_rules_state_data::effects::creature_type::Request>, Error>;
    fn cumulative_upkeep_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost_per_counter: &ManaCost, ) -> Result<EffectProgress, Error>;
    fn cumulative_upkeep_begin_add_mana(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:np_card_program::artifacts::ManaColor, ) -> Result<EffectProgress,Error>;
    fn cumulative_upkeep_begin_hybrid(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, colors: [ManaColor; 2], ) -> Result<EffectProgress, Error>;
    fn cumulative_upkeep_begin_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, life_per_counter: u16, ) -> Result<EffectProgress, Error>;
    fn cumulative_upkeep_begin_objects(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, unit: &OptionalPaymentCost, ) -> Result<EffectProgress, Error>;
    fn cumulative_upkeep_can_sacrifice(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn cumulative_upkeep_units_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost: UpkeepUnitCost, ) -> Result<EffectProgress, Error>;
    fn damage_recipient_tokens_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId, ) -> Result<EffectProgress, Error>;
    fn death_combat_observed_death_return(&self,  state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, ) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::wire::Error>;
    fn death_combat_own_death_damage_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error>;
    fn death_returns_needs_aura_entry(&self,  state: &State, catalog: &Catalog, operation: &Operation, proposals: &[ZoneProposal], ) -> bool;
    fn death_returns_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, ) -> Result<Vec<ZoneProposal>, Error>;
    fn death_returns_start_aura_entry(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, proposals: &[ZoneProposal], ) -> Result<Option<EffectProgress>, Error>;
    fn delayed_schedule_execute_delayed_referred_object_action(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction, path: &InstructionPath, ) -> Result<bool, Error>;
    fn delayed_schedule_execute_schedule_delayed_trigger(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming, ability_id: &AbilityId, bind_source: bool, object_binding: Option<DelayedObjectBinding>, ) -> Result<bool, Error>;
    fn delayed_schedule_is_reanimation_departure(&self, catalog: &Catalog, entry: &StackEntry) -> bool;
    fn delayed_schedule_reanimation_departure_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction, ) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error>;
    fn designations_execute_transform_operation(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>, ) -> Result<EffectProgress, Error>;
    fn designations_execute_transform_subtype_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, ) -> Result<EffectProgress, Error>;
    fn designations_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error>;
    fn designations_try_grant_citys_blessing(&self,  state: &mut State, seat: SeatId, has_active_ascend: bool, ) -> Result<bool, StateError>;
    fn discard_draw_up_to_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum: Option<u32>, draw_offset: u8, ) -> Result<EffectProgress, Error>;
    fn discard_hands_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, random_count: Option<u32>, ) -> Result<EffectProgress, Error>;
    fn discard_hands_execute_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, all_players: bool, ) -> Result<EffectProgress, Error>;
    fn discard_hands_execute_then_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32, ) -> Result<EffectProgress, Error>;
    fn discard_hands_execute_wheel(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32, greatest: bool, ) -> Result<EffectProgress, Error>;
    fn discard_hands_optional_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: OptionalHandRedrawPlan, ) -> Result<EffectProgress, Error>;
    fn discover_execute_discover(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn draws_public_count_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount, ) -> Result<EffectProgress, Error>;
    fn draws_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32, ) -> Result<EffectProgress, Error>;
    fn draws_start_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>, ) -> Result<EffectProgress, Error>;
    fn dungeon_rooms_begin(&self,  catalog: &Catalog, state: &mut State, owner: SeatId, ) -> Result<VentureProgress, Error>;
    fn dungeon_rooms_begin_with_mode(&self,  catalog: &Catalog, state: &mut State, owner: SeatId, mode: VentureMode, authority: Option<np_rules_state_data::events::EventId>, ) -> Result<VentureProgress, Error>;
    fn dungeon_untap_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn earthbend_execute_earthbend(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: &AmountExpr, ) -> Result<EffectProgress, Error>;
    fn echo_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, price: &ManaCost, ) -> Result<EffectProgress, Error>;
    fn events_apply_life_batch(&self,  state: &mut State, catalog: &Catalog, batch: LifeBatch, ) -> Result<(), EventError>;
    fn events_attack_recipient_for_trigger(&self,  state: &State, context: &TriggerContext, ) -> Result<Option<AttackRecipient>, EventError>;
    fn events_bound_zone_cohort_count(&self, state:&State,entry:&np_rules_state_data::scheduler::StackEntry)->Result<u32,EventError>;
    fn events_commit_counters_with_catalog(&self,  state: &mut State, catalog: &Catalog, prepared: PreparedCounters, ) -> Result<Vec<CounterReceipt>, EventError>;
    fn events_commit_damage_with_catalog_cause(&self,  state: &mut State, catalog: &Catalog, draft: DamageDraft, cause: Option<EventId>, ) -> Result<(), EventError>;
    fn events_commit_draw_one(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, draft: Option<ZoneDraft>, ) -> Result<DrawResult, EventError>;
    fn events_commit_effect_phase_out(&self,  state: &mut State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, roots: &[ObjectRef], requested: np_rules_state_data::layers::PhaseReturn, ) -> Result<Option<EventId>, EventError>;
    fn events_commit_ordinary_tap(&self,  state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause, ) -> Result<Option<EventId>, EventError>;
    fn events_commit_ordinary_taps(&self,  state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause, ) -> Result<Vec<EventId>, EventError>;
    fn events_commit_public_tap_state_snapshot(&self,  state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, ) -> Result<Vec<EventId>, EventError>;
    fn events_commit_zone_change_attached(&self,  state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &AuraEnchant, prepared: PreparedAuraAttachment, ) -> Result<ZoneArrival, EventError>;
    fn events_commit_zone_change_with_demands(&self,  state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>, ) -> Result<Vec<ZoneArrival>, EventError>;
    fn events_counter_name(&self, kind: CounterKind) -> &'static str;
    fn events_created_token_group_firing<'a>(&self, state: &'a State, entry: &np_rules_state_data::scheduler::StackEntry) -> Option<&'a [ObjectRef]>;
    fn events_departure<'a>(&self, state: &'a State, reference: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn events_discard_receipt(&self,  state: &State, event: EventId, ) -> Option<(SeatId, Vec<ObjectRef>)>;
    fn events_emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn events_emit_caused(&self,  state: &mut State, cause: EventId, kind: EventKind, ) -> Result<EventId, EventError>;
    fn events_enqueue_reflexive_trigger(&self,  state: &mut State, spec: TriggerSpec, cause: EventId, context: TriggerContext, reflexive_body: Vec<np_card_program::artifacts::instruction::Operation>, reflexive_paid_x: Option<u32>, ) -> Result<Trigger, EventError>;
    fn events_enter_face_down(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: np_rules_state_data::state::FaceDownForm, cause: Option<EventId>, ) -> Result<FaceDownArrival, EventError>;
    fn events_event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;
    fn events_events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn events_exchange_life_totals(&self,  state: &mut State, catalog: &Catalog, first: SeatId, second: SeatId, source: Option<DamageSource>, cause: Option<EventId>, ) -> Result<bool, EventError>;
    fn events_exchange_life_with_value(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, characteristic_value: i32, source: Option<DamageSource>, cause: Option<EventId>, ) -> Result<Option<i32>, EventError>;
    fn events_grant_controlled_regeneration_shields(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, EventError>;
    fn events_grant_regeneration_shield(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, slot: usize, ) -> Result<EventId, EventError>;
    fn events_grant_source_regeneration_shield(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, EventError>;
    fn events_granted_turn_loss_firing(&self, state: &State, entry: &np_rules_state_data::scheduler::StackEntry) -> bool;
    fn events_haunt_record_link(&self,  state: &mut State, death: EventId, movement: &ZoneArrival, haunted: ObjectRef, ) -> Result<bool, EventError>;
    fn events_initiative_beneficiary(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<SeatId, Error>;
    fn events_initiative_take_on_resolution(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<bool, Error>;
    fn events_initiative_venture_cause(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EventId, Error>;
    fn events_journal<'a>(&self, state: &'a State) -> &'a [Event];
    fn events_lock_life_total_this_turn(&self, state: &mut State, seat: SeatId);
    fn events_lose_life(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>, ) -> Result<Option<EventId>, EventError>;
    fn events_lose_life_batch(&self,  state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>, ) -> Result<Vec<EventId>, EventError>;
    fn events_mark_death_exile(&self,  marks: &mut Vec<DeathExileMark>, subject: ObjectRef, scope: DeathExileScope, expires_in_turn: u64, ) -> bool;
    fn events_occurrences_attacking_opponent_for_exile(&self,  state: &State, actor: SeatId, discovery: EventId, ) -> Option<SeatId>;
    fn events_occurrences_attacking_opponent_for_token(&self,  state: &State, catalog: &Catalog, controller: SeatId, context: TriggerContext, ) -> Result<Option<SeatId>, EventError>;
    fn events_occurrences_copied_phase_trigger_event(&self,  state: &State, entry: &np_rules_state_data::scheduler::StackEntry, ) -> Option<EventId>;
    fn events_occurrences_entered_using_escape(&self, state: &State, subject: ObjectRef, event: EventId) -> bool;
    fn events_occurrences_entry_spent_color(&self,  state: &State, subject: ObjectRef, event: EventId, color: np_card_program::artifacts::ManaColor, ) -> Result<bool, EventError>;
    fn events_occurrences_equipped_phasing_activation<'a>(&self,  state: &'a State, entry: &np_rules_state_data::scheduler::StackEntry, ) -> Option<(&'a Event, Option<ObjectRef>)>;
    fn events_occurrences_is_source_sacrifice_event(&self,  state: &State, event: EventId, source: ObjectRef, actor: SeatId, ) -> bool;
    fn events_own_graveyard_play_declaration(&self,  state: &State, entry: &np_rules_state_data::scheduler::StackEntry, ) -> Result<EventId, np_rules_state_data::wire::Error>;
    fn events_paid_departure<'a>(&self,  state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind, ) -> Result<&'a DepartureReceipt, EventError>;
    fn events_prepare_damage_with_catalog(&self,  state: &State, catalog: &Catalog, proposals: Vec<DamageProposal>, ) -> Result<DamageProgress, EventError>;
    fn events_prepare_destruction_progress(&self,  state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>, companions: Vec<ZoneProposal>, ) -> Result<DestructionProgress, EventError>;
    fn events_prepare_draw_one(&self,  state: &State, catalog: &Catalog, seat: SeatId, cause: Option<EventId>, ) -> Result<DrawProgress, EventError>;
    fn events_prepare_resolved_counters_with_actor(&self,  state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>, ) -> Result<PreparedCounters, EventError>;
    fn events_prepare_zone_change(&self,  state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, ) -> Result<ZoneProgress, EventError>;
    fn events_prepare_zone_with_options(&self,  state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions, ) -> Result<ZoneProgress, EventError>;
    fn events_prohibit_life_gain_this_turn(&self, state: &mut State, actor: SeatId, opponents_only: bool);
    fn events_prohibit_prevention_this_turn(&self, state: &mut State);
    fn events_publish_became_monstrous(&self,  state: &mut State, catalog: &Catalog, permanent: ObjectRef, amount: u32, ) -> Result<Option<EventId>, EventError>;
    fn events_publish_class_level_changed(&self,  state: &mut State, catalog: &Catalog, permanent: ObjectRef, level: u8, ) -> Result<Option<EventId>, EventError>;
    fn events_publish_committed_draw(&self,  state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode, ) -> Result<EventId, EventError>;
    fn events_publish_created_token_entries(&self,  state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef], ) -> Result<Vec<EventId>, EventError>;
    fn events_publish_face_up_exile_with_duration(&self,  state: &mut State, actor: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>, price: PermittedPlayPrice, duration: PlayPermissionDuration, ) -> Result<FaceUpExileProof, EventError>;
    fn events_publish_hand_disclosure(&self,  state: &mut State, cause: Option<EventId>, kind: EventKind, ) -> Result<EventId, EventError>;
    fn events_publish_own_graveyard_permanent_play(&self,  state: &mut State, actor: SeatId, arrival: &ZoneArrival, ) -> Result<FaceUpExileProof, EventError>;
    fn events_publish_renown(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, cause: Option<EventId>) -> Result<(), EventError>;
    fn events_publish_selected_library_reveal(&self,  state: &mut State, owner: SeatId, selected: &[ObjectRef], cause: Option<EventId>, ) -> Result<Option<EventId>, EventError>;
    fn events_reveal_foretold_cards(&self,  state: &mut State, departing: Option<&[SeatId]>, ) -> Result<(), EventError>;
    fn events_shuffle_library_for_effect(&self,  state: &mut State, owner: SeatId, cause: Option<EventId>, ) -> Result<EventId, EventError>;
    fn events_tail(&self, state: &State) -> EventId;
    fn exile_top_choose_execute_exile_top_and_choose_for_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u16, duration: ImpulseDuration, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn exploit_exploitrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<np_rules_state_data::effects::exploit::ExploitRequest>, Error>;
    fn extra_combat_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: ExtraCombatPlan, ) -> Result<EffectProgress, Error>;
    fn gain_control_apply_exchange_permanent_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef, ) -> Result<bool, Error>;
    fn gain_control_apply_gain_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target_slot: u8, duration: Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>, ) -> Result<bool, Error>;
    fn gain_control_apply_give_control(&self,  state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ControlTarget, recipient: &RecipientRef, duration: Duration, ) -> Result<bool, Error>;
    fn gain_control_give_source_to_unique_maximum(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric, ) -> Result<bool, Error>;
    fn gain_control_set_announced_creatures(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup], ) -> Result<Vec<ObjectRef>, Error>;
    fn gain_control_set_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool, ) -> Result<EffectProgress, Error>;
    fn gain_control_set_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup], ) -> Result<EffectProgress, Error>;
    fn gain_control_set_execute_paid_x_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup], ) -> Result<EffectProgress, Error>;
    fn gain_control_set_execute_role_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup], ) -> Result<EffectProgress, Error>;
    fn gain_control_set_give_other_controlled_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn gain_control_set_restore_to_owners(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, required_type: Option<np_card_program::artifacts::CardType>, nontoken_only: bool, ) -> Result<EffectProgress, Error>;
    fn goad_detain_opposing_nonlands(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum_mana_value: u16, ) -> Result<crate::types::EffectProgress, np_rules_state_data::wire::Error>;
    fn goad_execute_creature_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::GoadCreatureScope, ) -> Result<EffectProgress, Error>;
    fn goad_execute_goad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool, ) -> Result<EffectProgress, Error>;
    fn goad_execute_goad_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanents: &[ObjectRef], rest_of_game: bool, ) -> Result<GoadBatchResult, Error>;
    fn graveyard_aura_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: ZoneDraft, ) -> Result<EffectProgress, Error>;
    fn graveyard_aura_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32, ) -> Result<Vec<ZoneProposal>, Error>;
    fn keyword_share_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, suite: CombatKeywordSuite, ) -> Result<EffectProgress, Error>;
    fn kinship_execute_kinship_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, current_path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn land_animation_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, base: LandAnimationBase, color: ManaColor, subtype: &str, keywords: &[Keyword], ) -> Result<EffectProgress, Error>;
    fn land_animation_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[Keyword], ) -> Result<EffectProgress, Error>;
    fn layers_copyvalues_from_snapshot(&self, snapshot: &TextBoxSnapshot) -> np_rules_state_data::layers::CopyValues;
    fn layers_add_card_types_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, types: Vec<CardType>, ) -> Result<bool, Error>;
    fn layers_add_copy_values_for_duration(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], values: CopyValues, duration: Duration, ) -> Result<bool, Error>;
    fn layers_add_creature_subtype_persistent(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, subtype: String, ) -> Result<bool, Error>;
    fn layers_add_creature_subtype_set_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], set: np_card_program::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>, ) -> Result<bool, Error>;
    fn layers_add_declaration_restriction_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, rule: DeclarationRestriction, ) -> Result<(), Error>;
    fn layers_add_modifier_through_next_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], controller: SeatId, modifier: Modifier, ) -> Result<bool, Error>;
    fn layers_add_permanent_color_until_end_of_turn(&self,  state:&mut State, catalog:&Catalog, target:ObjectRef, color:ManaColor, ) -> Result<(),Error>;
    fn layers_add_subtypes_and_modifier_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, added_subtypes: Vec<String>, modifier: Option<Modifier>, ) -> Result<(), Error>;
    fn layers_add_switch_pt_for_duration(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], duration: Duration, ) -> Result<bool, Error>;
    fn layers_add_until_controller_next_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, controller: SeatId, change: np_card_program::artifacts::instruction::NextTurnCreatureChange, ) -> Result<(), Error>;
    fn layers_add_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: Modifier, ) -> Result<(), Error>;
    fn layers_add_until_end_of_turn_set(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: Modifier, ) -> Result<(), Error>;
    fn layers_add_while_source_tapped(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, target: ObjectRef, modifier: Modifier, ) -> Result<bool, Error>;
    fn layers_add_while_source_tapped_set(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, recipients: &[ObjectRef], modifier: Modifier, ) -> Result<bool, Error>;
    fn layers_add_zone_object_keywords(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, keywords: Vec<Keyword>, ) -> Result<(), Error>;
    fn layers_current_characteristics(&self,  state: &State, catalog: &Catalog, target: ObjectRef, ) -> Result<Option<CharacteristicFacts>, Error>;
    fn layers_match_outcome_prohibited(&self, state: &State, catalog: &Catalog, seat: SeatId, winning: bool) -> Result<bool, Error>;
    fn layers_matches(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn layers_predicates_matches_with_state(&self,  state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: MatchContext, ) -> bool;
    fn layers_read_source_stat(&self,  state: &State, catalog: &Catalog, source: ObjectRef, characteristic: EffectiveStat, ) -> Result<Option<i32>, Error>;
    fn layers_select_battlefield(&self,  state: &State, catalog: &Catalog, query: &ObjectPredicate, context: MatchContext, ) -> Result<Vec<ObjectRef>, Error>;
    fn layers_set_base_characteristic_persistent(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, ) -> Result<bool, Error>;
    fn layers_set_basic_land_type_for_duration(&self,  state:&mut State, catalog:&Catalog, recipients:&[ObjectRef], basic_land_type:BasicLandType, duration:Duration, ) -> Result<bool,Error>;
    fn layers_set_basic_land_type_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], basic_land_type: BasicLandType, ) -> Result<bool, Error>;
    fn layers_set_basic_land_type_while_bound(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, source: ObjectRef, basic: BasicLandType, requires_presence: bool, ) -> Result<bool, Error>;
    fn layers_set_controller_creature_bases_to_hand_size(&self,  state: &mut State, catalog: &Catalog, controller: np_rules_state_data::state::SeatId, ) -> Result<bool, Error>;
    fn layers_set_creature_type_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], creature_type: String, ) -> Result<bool, Error>;
    fn layers_set_source_characteristics_for_duration(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration, ) -> Result<bool, Error>;
    fn layers_set_source_characteristics_until_end_of_turn(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, ) -> Result<bool, Error>;
    fn layers_set_source_characteristics_with_protection(&self,  state: &mut State, catalog: &Catalog, target: ObjectRef, protection_color: Option<ManaColor>, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration, ) -> Result<bool, Error>;
    fn layers_set_stack_spell_color(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, colors: Vec<ManaColor>, ) -> Result<(), Error>;
    fn layers_suppress_source_damage_rule(&self,  state: &mut State, catalog: &Catalog, source: ObjectRef, id: String, announcement: np_rules_state_data::events::EventId, ) -> Result<bool, Error>;
    fn library_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, instruction: LibraryInstruction, ) -> Result<LibraryProgress, Error>;
    fn library_finish_creature_window(&self,  state:&mut State, catalog:&Catalog, entry:&StackEntry, looked:usize, bottom:usize, into_hand:bool, ) -> Result<crate::types::EffectProgress,Error>;
    fn library_look_at_each_library_top(&self,  state: &mut State, _catalog: &Catalog, entry: &StackEntry, ) -> Result<crate::types::EffectProgress, Error>;
    fn library_mill_enchanted_player_by_graveyard_arrivals(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<crate::types::EffectProgress, Error>;
    fn library_reveal_each_top_lose_mana_value_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<crate::types::EffectProgress, Error>;
    fn library_reveal_top_draw_if_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<crate::types::EffectProgress, Error>;
    fn library_piles_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn linked_exile_cohorts_battlefield_creature_sacrifice_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Vec<ZoneProposal>, Error>;
    fn linked_exile_cohorts_cast_entry_exchange_cause(&self,  entry: &StackEntry, ) -> Result<np_rules_state_data::events::EventId, Error>;
    fn linked_exile_cohorts_cast_entry_exchange_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, ) -> Result<Vec<ZoneProposal>, Error>;
    fn linked_exile_commit_linked_exile_setup(&self,  state: &mut State, entry: &StackEntry, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival], ) -> Result<bool, Error>;
    fn linked_exile_committed_subtype_draw(&self, state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error>;
    fn linked_exile_finish_subtype_counter_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], subtype: &str, counter: &LinkedEntryCounter, ) -> Result<(), Error>;
    fn linked_exile_grant_arrival_keyword(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], keyword: np_card_program::artifacts::Keyword, ) -> Result<(), Error>;
    fn linked_exile_linked_exile_setup_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject, ) -> Result<Vec<ZoneProposal>, Error>;
    fn linked_exile_owner_return_proposals(&self,  state: &State, entry: &StackEntry, ) -> Result<Vec<ZoneProposal>, Error>;
    fn linked_exile_place_return_entry_counters(&self,  state: &mut State, catalog: &Catalog, arrivals: &[ZoneArrival], entry_counters: &[LinkedEntryCounter], cause: Option<EventId>, ) -> Result<(), Error>;
    fn linked_exile_start_linked_exile_setup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn lone_blocker_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, except: Option<ObjectRef>, ) -> Result<EffectProgress, Error>;
    fn mana_op_execute_entry_land_subtype(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:ManaColor,subtype:&str, ) -> Result<Option<ManaEffectOutcome>, Error>;
    fn mana_op_execute_for_recipient(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: ManaColor, amount: &AmountExpr, retain_until: ManaRetention, spend_restriction: Option<ManaSpendRestriction>, recipient: ManaRecipient, ) -> Result<Option<ManaEffectOutcome>, Error>;
    fn manifest_execute_manifest_dread(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<ObjectRef>, cause: Option<EventId>, ) -> Result<ManifestDreadResult, Error>;
    fn manifest_execute_manifest_top(&self,  state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, cause: Option<EventId>, ) -> Result<Option<ManifestResult>, Error>;
    fn manifest_execute_manifest_top_attach_source_as_aura(&self,  state: &mut State, catalog: &Catalog, source: Option<ObjectRef>, controller: SeatId, cause: Option<EventId>, ) -> Result<bool, Error>;
    fn manifest_place_manifest_result_counters(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, result: ManifestResult, count: u32, ) -> Result<(), Error>;
    fn manifest_target_controller(&self, state: &State, catalog:&Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<SeatId>, Error>;
    fn modal_occurrence_active<'a>(&self,  catalog: &'a Catalog, ability: &'a AbilityDefinition, entry: &StackEntry, ) -> Result<Option<Occurrence<'a>>, Error>;
    fn modal_occurrence_frame(&self, catalog: &Catalog, entry: &StackEntry) -> Result<Option<StackEntry>, Error>;
    fn modal_occurrence_legal(&self, catalog: &Catalog, state: &State, scoped: &StackEntry) -> Result<bool, Error>;
    fn mode_body_at<'body>(&self,  bodies: &[AdmittedModeBody<'body>], stack_instruction: usize, ) -> Result<Option<AdmittedInstruction<'body>>, Error>;
    fn mode_body_at_checked_occurrence<'body>(&self,  bodies: &[AdmittedModeBody<'body>], stack_instruction: usize, ) -> Result<Option<AdmittedInstruction<'body>>, Error>;
    fn modifiers_attach_entry_to_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, ) -> Result<bool, Error>;
    fn modifiers_attach_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, target: ObjectRef, purpose: AttachmentPurpose<'_>, ) -> Result<bool, Error>;
    fn modifiers_attach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, ) -> Result<bool, Error>;
    fn modifiers_attach_source_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn modifiers_attach_target_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, to_source: bool, ) -> Result<bool, Error>;
    fn modifiers_attach_target_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, ) -> Result<bool, Error>;
    fn modifiers_double_target_power_by_announced_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn modifiers_grant_temporary_land_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: np_card_program::artifacts::continuous::TemporaryLandMana, ) -> Result<crate::types::EffectProgress, Error>;
    fn modifiers_growth_of_turned_face_up_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32, ) -> Result<bool, Error>;
    fn modifiers_modify_bound_attacker_dynamic(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword], ) -> Result<bool, Error>;
    fn modifiers_modify_bound_entry_object(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier, ) -> Result<bool, Error>;
    fn modifiers_modify_counted_attacker(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: np_card_program::artifacts::instruction::AttackerCount, ) -> Result<bool, Error>;
    fn modifiers_modify_power_cost_permanent(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier, ) -> Result<bool, Error>;
    fn modifiers_modify_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier, ) -> Result<bool, Error>;
    fn modifiers_modify_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier, ) -> Result<bool, Error>;
    fn modifiers_modify_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, modifier: &Modifier, condition: Option<&ObjectPredicate>, ) -> Result<bool, Error>;
    fn modifiers_multiply_stats(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: &np_card_program::artifacts::instruction::MultiplyStatsTarget, stat: np_card_program::artifacts::instruction::MultipliedStat, factor: u32, keywords: &[Keyword], bound_target: Option<ObjectRef>, ) -> Result<bool, Error>;
    fn modifiers_tap_and_unattach_enchanted_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn modifiers_unattach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn move_library_execute_move_source_to_owner_zone(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, destination: Zone, position: Option<LibraryPosition>, path: Option<&InstructionPath>, ) -> Result<EffectProgress, Error>;
    fn move_library_execute_move_to_owner_library(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, position: LibraryPosition, path: Option<&InstructionPath>, ) -> Result<EffectProgress, Error>;
    fn normalized_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<Option<EffectProgress>, Error>;
    fn optional_optionalmanarequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, price: &ManaCost, then_body: &[Operation], else_body: &[Operation], ) -> Result<Option<np_rules_state_data::effects::optional::OptionalManaRequest>, Error>;
    fn optional_optionalmanarequest_prepare_flexible(&self,  entry: &StackEntry, path: InstructionPath, cost: np_card_program::artifacts::instruction::FlexibleManaPrice, ) -> Result<np_rules_state_data::effects::optional::OptionalManaRequest, Error>;
    fn optional_prepare_optional_hybrid_wb_mana(&self,  entry: &StackEntry, payer: SeatId, price: &ManaCost, ) -> Result<ResolutionManaRequest, Error>;
    fn optional_result_available(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn optional_payment_optionalpaymentrequest_is_payable(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, ) -> Result<bool, Error>;
    fn optional_payment_optionalpaymentrequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, then_body: &[Operation], else_body: &[Operation], mandatory: bool, ) -> Result<Option<np_rules_state_data::effects::optional_payment::OptionalPaymentRequest>, Error>;
    fn optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn own_commander_execute_owned_commander_mv_draw_lose_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn own_commander_execute_return_own_commander_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn parley_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, reward: &ParleyReward, ) -> Result<EffectProgress, Error>;
    fn path_after_child_commit(&self,  catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<Option<InstructionPath>, Error>;
    fn path_enter_branch(&self,  operation: &Operation, path: &InstructionPath, branch: InstructionBranch, ) -> Result<Option<InstructionPath>, Error>;
    fn path_operation_at<'a>(&self,  catalog: &'a Catalog, entry: &StackEntry, path: &InstructionPath, ) -> Result<&'a Operation, Error>;
    fn path_select_branch(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath, ) -> Result<Option<InstructionPath>, Error>;
    fn player_hit_player_hit(&self,  state: &State, entry: &StackEntry, self_combat: bool, ) -> Result<(ObjectRef, SeatId), Error>;
    fn player_hit_resolve_received_combat_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, controller_gains: bool, ) -> Result<crate::types::EffectProgress, Error>;
    fn prevention_apply(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, damage_kind: DamagePreventionKind, application_group: Option<&str>, scope: Option<&DamagePreventionScope>, aftermath: Option<&ShieldAftermath>, ) -> Result<bool, Error>;
    fn prevention_apply_redirection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: DamageRedirectionScope, destination: DamageRedirectionDestination, maximum_damage: Option<u32>, consume_on_application: bool, ) -> Result<bool, Error>;
    fn prevention_apply_target_players_creature_combat(&self,  state: &mut State, entry: &StackEntry, ) -> Result<bool, Error>;
    fn private_selection_apnapchoice_begin_with_payments(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, ) -> Result<ApnapStep, Error>;
    fn private_selection_privatechoice_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, ) -> Result<np_rules_state_data::effects::private_selection::PrivateChoice, Error>;
    fn private_selection_hand_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target: HandInspectionTarget, visibility: HandVisibility, chooser: HandChooser, action: HandInspectionAction, predicate: Option<&ObjectPredicate>, optional_owner_play_tax: Option<ManaCost>, ) -> Result<HandInspectionProgress, Error>;
    fn private_selection_hand_redraw_player(&self,  state: &State, entry: &StackEntry, event_player: bool, ) -> Result<Option<SeatId>, Error>;
    fn private_selection_target_library_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target_slot: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool, ) -> Result<TargetLibraryInspectionProgress, Error>;
    fn proliferate_proliferatechoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::proliferate::ProliferateChoice>, Error>;
    fn proliferate_double_controller_counters(&self, state: &mut State, entry: &StackEntry) -> Result<EffectProgress, Error>;
    fn proliferate_increment_target_counter_kinds(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: Target, ) -> Result<EffectProgress, Error>;
    fn proliferate_remaining_for_creature_arrivals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<(np_card_program::artifacts::InstructionPath, usize), Error>;
    fn public_object_choice_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice, ) -> Result<Vec<DestructionProposal>, Error>;
    fn public_object_choice_force_sole_least(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath, ) -> Result<Option<EffectProgress>, Error>;
    fn public_object_choice_is_land_return_or_discard(&self, operation: &Operation) -> bool;
    fn public_object_choice_slot(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice, ) -> Result<Option<ChoiceSlot>, Error>;
    fn public_object_choice_zone_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice, ) -> Result<Vec<ZoneProposal>, Error>;
    fn put_graveyard_targets_in_library_announced_player(&self, entry: &StackEntry) -> Result<SeatId, Error>;
    fn put_graveyard_targets_in_library_announced_player_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Vec<ZoneProposal>, Error>;
    fn put_graveyard_targets_in_library_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, position: LibraryPosition, scope: GraveyardTargetScope, path: Option<&InstructionPath>, ) -> Result<EffectProgress, Error>;
    fn put_graveyard_targets_in_library_valid_announced_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<SeatId>, Error>;
    fn reanimation_entry_counters(&self,  operation: &Operation, proposals: &[ZoneProposal], ) -> Vec<np_rules_state_data::events::ConditionalEntryCounter>;
    fn reanimation_expected_arrival(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, ) -> Result<ObjectRef, Error>;
    fn reanimation_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, operation: &Operation, expected: ObjectRef, arrivals: &[np_rules_state_data::events::ZoneArrival], ) -> Result<EffectProgress, Error>;
    fn reanimation_is_followup_return(&self, operation: &Operation) -> bool;
    fn reanimation_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, ) -> Result<Vec<ZoneProposal>, Error>;
    fn reanimation_riders_choose_returned_creature_counter(&self,  state: &State, entry: &StackEntry, arrivals: &[ZoneArrival], ) -> Result<crate::types::EffectProgress, Error>;
    fn reanimation_riders_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider, arrivals: &[ZoneArrival], ) -> Result<(), Error>;
    fn reanimation_riders_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider, ) -> Result<Vec<ZoneProposal>, Error>;
    fn remove_from_combat_execute_ordered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool, ) -> Result<EffectProgress, Error>;
    fn result_draws_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, result: DrawResultSource, ) -> Result<EffectProgress, Error>;
    fn return_random_gy_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: RandomGraveyardCount, subject: RandomGraveyardSubject, subtype: Option<&str>, creature_to_battlefield: bool, ) -> Result<EffectProgress, Error>;
    fn reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: Option<ManaColor>, followup: ColoredHandFollowup, ) -> Result<Option<np_rules_state_data::effects::reveal_colored_hand::RevealColoredHandChoice>, Error>;
    fn reveal_colored_hand_execute_followup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, followup: &ColoredHandFollowup, count: usize, ) -> Result<EffectProgress, Error>;
    fn reveal_until_prefix_plan(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool, ) -> Result<PrefixPlan, Error>;
    fn reveal_until_resolve_prefix(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, damaged_player: bool, first: bool, ) -> Result<crate::types::EffectProgress, Error>;
    fn revealed_exile_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, targeted: bool, ) -> Result<Vec<ZoneProposal>, Error>;
    fn scheduler_apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn scheduler_copy_stack_item_during_resolution(&self,  catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>, ) -> Result<Option<StackId>, Error>;
    fn scheduler_counter_opponents_stack_abilities(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot;
    fn scheduler_damage_source_choice_slot(&self, candidates: &[ObjectRef]) -> Result<ChoiceSlot, Error>;
    fn scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot;
    fn scheduler_exile_stack_spells(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, ) -> Result<bool, Error>;
    fn scheduler_move_spell_by_effect(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_card_program::artifacts::instruction::MixedOwnerDestination, ) -> Result<bool, Error>;
    fn scheduler_optional_effect_slot(&self) -> ChoiceSlot;
    fn scheduler_placement_granted_stack_program(&self,  catalog: &Catalog, state: &State, entry: &StackEntry, ) -> Option<AbilityDefinition>;
    fn scheduler_return_spell_to_hand(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, ) -> Result<bool, Error>;
    fn scheduler_schedule_extra_turn(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath, ) -> Result<bool, Error>;
    fn scheduler_schedule_turn_skip(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath, ) -> Result<bool, Error>;
    fn scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry];
    fn scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState;
    fn scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error>;
    fn search_departed_name_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, at: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn search_named_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, name: String, optional: bool, ) -> Result<SearchNamedProgress, Error>;
    fn search_named_begin_target_library(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, slot: u8, name: String, optional: bool, ) -> Result<SearchNamedProgress, Error>;
    fn search_partition_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, partition: RevealedSearchPartition, ) -> Result<EffectProgress, Error>;
    fn seat_draw_offer_advance(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, offer: &DrawOffer) -> Result<EffectProgress, Error>;
    fn seat_draw_offer_slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId) -> Result<ChoiceSlot, Error>;
    fn selection_targets_modify_controller_then_untap(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32, subtypes: Option<&[String]>, ) -> Result<bool, Error>;
    fn selection_targets_modify_target_bound_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, selector: &TargetBoundSelection, modifier: &Modifier, untap: bool, ) -> Result<bool, Error>;
    fn soulbond_soulbondrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<np_rules_state_data::effects::soulbond::SoulbondRequest>, Error>;
    fn spell_gift_deliver(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId, ) -> Result<EffectProgress, Error>;
    fn spell_gift_skip_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming, ) -> Result<bool, Error>;
    fn spell_grants_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &np_card_program::artifacts::InstructionPath, benefits: &[CastBenefit], ) -> Result<(), Error>;
    fn spell_names_named_hand_cast_after_another(&self,  state: &State, entry: &StackEntry, name: &str, ) -> Result<bool, Error>;
    fn tap_state_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>, ) -> Result<EffectProgress, Error>;
    fn tap_state_execute_freeze_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::UntapSnapshotScope, ) -> Result<EffectProgress, Error>;
    fn tap_state_execute_tap_lands_and_empty_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, ) -> Result<EffectProgress, Error>;
    fn tap_state_execute_untap_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool, ) -> Result<EffectProgress, Error>;
    fn tap_state_tap_selection_while_source_remains_tapped(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, ) -> Result<EffectProgress, Error>;
    fn tap_state_tap_target_for_mana_value(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn target_reveal_aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot;
    fn target_reveal_begin_controller_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction, ) -> Result<Option<RevealedTop>, Error>;
    fn target_reveal_begin_defending_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<Option<RevealedTop>, Error>;
    fn target_reveal_begin_top_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, prior: &EffectResultReceipt, ) -> Result<Option<RevealedTop>, Error>;
    fn target_reveal_commit_target_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, arrivals: &[ZoneArrival], ) -> Result<EffectResultReceipt, Error>;
    fn target_reveal_prepare_revealed_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, revealed: RevealedTop, ) -> Result<EffectProgress, Error>;
    fn target_reveal_reveal_creature_otherwise_may_bottom(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, ) -> Result<EffectProgress, Error>;
    fn target_reveal_reveal_land_tapped_or_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn temporary_activation_definition<'a>(&self, catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition>;
    fn temporary_activation_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn tempt_begin_tempt_with_ring(&self,  ring_state: &mut RingState, state: &State, catalog: &Catalog, entry: &StackEntry, ) -> Result<TemptProgress, Error>;
    fn throne_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, ) -> Result<EffectProgress, Error>;
    fn time_travel_timetravelchoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::time_travel::TimeTravelChoice>, Error>;
    fn time_travel_adjust_all(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, add: bool, amount: u16, ) -> Result<EffectProgress, Error>;
    fn token_die_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult, ) -> Result<EffectProgress, Error>;
    fn token_die_start_draw(&self, state:&mut State,catalog:&Catalog,entry:&StackEntry) -> Result<EffectProgress,Error>;
    fn tokens_amass(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, subtype: &str, path: &np_card_program::artifacts::InstructionPath, ) -> Result<EffectProgress, Error>;
    fn tokens_attacking_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, ) -> Result<EffectProgress, Error>;
    fn tokens_copy_committed_graveyard_exiles(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], copies: np_card_program::artifacts::instruction::GraveyardExileCopies, ) -> Result<crate::types::EffectProgress, Error>;
    fn tokens_copy_departed_squad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, attack_this_combat: bool, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create_attached_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, host: ObjectRef, ) -> Result<bool, Error>;
    fn tokens_create_by_source_counter_threshold(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, counter: np_card_program::artifacts::CounterKind, minimum: u32, ) -> Result<EffectProgress, Error>;
    fn tokens_create_controlled_token_copies(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subjects: TokenCopyBatchSubjects, ) -> Result<EffectProgress, Error>;
    fn tokens_create_entry_x_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], ) -> Result<EffectProgress, Error>;
    fn tokens_create_for_controllers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, controllers: Vec<SeatId>, ) -> Result<EffectProgress, Error>;
    fn tokens_create_grouped_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16, ) -> Result<bool, Error>;
    fn tokens_create_predefined_ability_tokens_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create_then_attach(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, ) -> Result<(), Error>;
    fn tokens_create_token_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], count: u32, ) -> Result<EffectProgress, Error>;
    fn tokens_create_token_copy_extended(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, origin: CopySpecOrigin, copy_exception: Option<&TokenCopyException>, temporary_keywords: &[Keyword], keyword_duration: Option<TokenKeywordDuration>, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_create_with_flags_and_base_pt(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>, ) -> Result<Vec<ObjectRef>, Error>;
    fn tokens_declared_attack_actor(&self,  state: &State, entry: &StackEntry, ) -> Result<Option<SeatId>, Error>;
    fn tokens_declared_attack_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, attacking: bool, ) -> Result<EffectProgress, Error>;
    fn tokens_encore_execute_encore_tokens(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn tokens_execute_choose_myriad_token_destinations(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn tokens_investigate_sequential(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, clue_token: &CardId, count: &InvestigateCount, ) -> Result<EffectProgress, Error>;
    fn tokens_player_total_count(&self,  state: &State, actor: SeatId, measure: np_card_program::artifacts::instruction::TokenPlayerMeasure, ) -> Result<u32, Error>;
    fn tokens_populate(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, path: &InstructionPath, ) -> Result<EffectProgress, Error>;
    fn tokens_token_base_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expression: &AmountExpr, ) -> Result<i32, Error>;
    fn tomb_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, room: TombChoiceRoom, ) -> Result<EffectProgress, Error>;
    fn turn_result_tap_target_player_announced_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn venture_limits_can_venture(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error>;
    fn venture_wizard_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<EffectProgress, Error>;
    fn zone_results_apply_movement_life_result(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, arrivals: &[ZoneArrival], ) -> Result<bool, Error>;
    fn zone_results_clue_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], token: &np_card_program::artifacts::CardId, ) -> Result<EffectProgress, Error>;
    fn zone_results_departure_demands(&self,  catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>, ) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error>;
    fn zone_results_drain_after_creature_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], ) -> Result<crate::types::EffectProgress, Error>;
    fn zone_results_execute_recycle_graveyards_into_libraries(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, players: &RecipientRef, include_hand: bool, include_source: bool, nonland_only: bool, return_owned_commanders: bool, placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement, ) -> Result<crate::types::EffectProgress, Error>;
    fn zone_results_exile_attacking_opponent_top(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId, ) -> Result<bool, Error>;
    fn zone_results_exile_controller_top_for_free_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn zone_results_exile_opponent_prefix_through_next_own_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId, ) -> Result<bool, Error>;
    fn zone_results_exile_opponent_top_for_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId, ) -> Result<bool, Error>;
    fn zone_results_exile_opponents_top_while_exiled(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn zone_results_exile_top_and_permit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: usize, graveyard_free: bool, duration: np_card_program::artifacts::library::ImpulseDuration, ) -> Result<Vec<ObjectRef>, Error>;
    fn zone_results_exile_top_for_combat_impulse(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, mode: np_card_program::artifacts::library::CombatImpulse, ) -> Result<bool, Error>;
    fn zone_results_exile_top_grant_play_and_modify_source_power(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, ) -> Result<bool, Error>;
    fn zone_results_gain_returned_toughness(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, arrival: &np_rules_state_data::events::ZoneArrival, ) -> Result<(), Error>;
    fn zone_results_life_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], outcome: GraveyardExileLife, ) -> Result<EffectProgress, Error>;
    fn zone_results_life_from_destroy_target_subtype(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, ) -> Result<crate::types::EffectProgress, Error>;
    fn zone_results_public_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, selection: &np_card_program::artifacts::instruction::PublicZoneSelection, ) -> Result<Vec<ZoneProposal>, Error>;
    fn zone_results_public_moves_enters_tapped(&self,  selection: &np_card_program::artifacts::instruction::PublicZoneSelection, proposals: &[ZoneProposal], ) -> Vec<ObjectRef>;
    fn zone_results_retained_player_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, group: &np_card_program::artifacts::action_targets::TargetGroup, destination: Zone, ) -> Result<Vec<ZoneProposal>, Error>;
    fn zone_results_selected_graveyard_exiles(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u16, ) -> Result<Vec<ZoneProposal>, Error>;
    fn zone_results_validate_madness_cast_choice(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, exiled_object: ObjectRef, cast_instead: bool, ) -> Result<Option<np_rules_state_data::events::MadnessRedirect>, Error>;
    fn continuation_operation<'a>(&self, catalog: &'a Catalog, entry: &'a StackEntry, instruction_path: Option<&InstructionPath>, branch: Option<np_rules_state_data::effects::optional::OptionalBranch>) -> Result<&'a Operation, Error>;
    fn validate_continuation_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, effect: &EffectContinuation) -> Result<(), Error>;
    fn private_choice_expose_look(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, entry: &StackEntry) -> Result<(), Error>;
    fn private_choice_needs_choice(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn private_choice_commit_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error>;
    fn private_choice_requires_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool;
    fn private_choice_has_nonempty_variable_window(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool;
    fn private_choice_commit_empty_remainder(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error>;
    fn attachments_prepare_aura_entry(&self, state: &State, catalog: &Catalog, source: ObjectRef, entry: AuraEntry) -> Result<AuraEntryProgress, Error>;
    fn attachments_bestowed_enchant(&self, catalog: &Catalog, card: &Card) -> Option<np_card_program::artifacts::AuraEnchant>;
    fn card_has_bestow_enchant(&self, definition: &np_card_program::artifacts::CardDefinition) -> bool;
    fn state_inspect_private_domain(&self, state: &State, actor: SeatId, owner: SeatId, scope: np_rules_state_data::state::PrivateZoneScope) -> Result<np_rules_state_data::state::PrivateDomain, StateError>;
    fn state_commit_permanent_status_change(&self, state: &mut State, object: ObjectRef, change: PermanentStatusChange) -> Result<(), StateError>;
    fn state_validate_reanimate_target(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<(), StateError>;
    fn pending_owned_path<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a InstructionPath>;
    fn pending_actor(&self, pending: &PendingInstruction) -> SeatId;
    fn pending_held_zone_choice<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ZoneChoice>;
    fn pending_resolution_mana_request<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ResolutionManaRequest>;
    fn continuation_optional_effect_body<'a>(&self, cont: &EffectContinuation, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]>;
    fn continuation_child_cast_offers(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<np_rules_state_data::wire::Offer>, Error>;
    fn continuation_quote_child_cast(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &np_rules_state_data::wire::Offer, prefix: &Selection) -> Result<PaymentQuote, Error>;
    fn continuation_miracle_reveal_source(&self, cont: &EffectContinuation) -> Option<ObjectRef>;
    fn continuation_choice_slots(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error>;
    fn continuation_authorized_library_prompt<'a>(&self, cont: &'a EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error>;
    fn continuation_authorized_private_prompt(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn continuation_tomb_prompt(&self, cont: &EffectContinuation) -> Option<TombPrompt>;
    fn draft_commit_zone_with_demands(&self, draft: ZoneDraft, state: &mut State, catalog: &Catalog, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError>;
    fn draft_commit_destruction_with_demands(&self, draft: DestructionDraft, state: &mut State, catalog: &Catalog, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<(Vec<ZoneArrival>, OpaqueValue), EventError>;
    fn draft_as_effect_sacrifice(&self, draft: ZoneDraft) -> Result<ZoneDraft, EventError>;
    fn draft_mark_source_sacrifice(&self, draft: &mut ZoneDraft, source: ObjectRef, controller: SeatId) -> Result<(), EventError>;
    fn draft_physical_battlefield_exile_departures(&self, draft: &ZoneDraft) -> Vec<ObjectRef>;
    fn draft_enters_battlefield(&self, draft: &ZoneDraft, object: ObjectRef) -> bool;
    fn state_bank_play_permissions(&self, state: &mut State, proof: &FaceUpExileProof) -> Result<(), StateError>;
    fn state_bind_card_exile_links(&self, state: &mut State, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError>;
    fn state_record_hand_knowledge(&self, state: &mut State, viewer: SeatId, owner: SeatId, refs: &[ObjectRef]) -> Result<(), StateError>;
    fn state_scry_candidates(&self, state: &State, actor: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
    fn state_can_return_departed_permanent(&self, state: &State, catalog: &Catalog, object: ObjectRef, from: Zone) -> bool;
    fn state_draw(&self, state: &mut State, actor: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
    fn state_grant_additional_land_play(&self, state: &mut State, seat: SeatId, event: EventId) -> Result<(), StateError>;
    fn state_lock_untap_while_source_controlled(&self, state: &mut State, target: ObjectRef, source: ObjectRef, controller: SeatId) -> Result<bool, StateError>;
    fn state_lock_untap_while_source_tapped(&self, state: &mut State, target: ObjectRef, source: ObjectRef, snapshot: SourceContinuitySnapshot) -> Result<bool, StateError>;
    fn state_start_source_continuity(&self, state: &mut State, source: ObjectRef) -> Result<SourceContinuitySnapshot, StateError>;
    fn state_flip_permanent(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError>;
    fn state_validate_madness_exiled_card(&self, state: &State, controller: SeatId, object: ObjectRef) -> Result<(), StateError>;
    fn state_has_live_madness(&self, state: &State, controller: SeatId, object: ObjectRef) -> bool;
    fn state_prohibit_actor_untap(&self, state: &mut State, source: ObjectRef, actor: SeatId) -> Result<(), StateError>;
    fn state_prohibit_next_untap(&self, state: &mut State, object: ObjectRef, steps: u8) -> Result<(), StateError>;
    fn state_take_ring_state(&self, state: &mut State, seat: SeatId) -> Option<RingState>;
    fn state_set_ring_state(&self, state: &mut State, seat: SeatId, ring: RingState);
    fn state_begin_scry_knowledge(&self, state: &mut State, actor: SeatId, count: usize, subjects: &[ObjectRef]) -> Result<(), StateError>;
    fn state_create_emblem(&self, state: &mut State, seat: SeatId, card: CardId, abilities: Vec<AbilityId>, source: Option<ObjectRef>) -> Result<(), StateError>;
    fn state_create_synthetic_incubator_token(&self, state: &mut State, catalog: &Catalog, controller: SeatId, owner: SeatId, source: ObjectRef) -> Result<ObjectRef, StateError>;
    fn state_grant_next_uncounterable(&self, state: &mut State, seat: SeatId, scope: np_card_program::artifacts::instruction::NextUncounterableScope) -> Result<(), StateError>;
    fn state_grant_next_spell_cost(&self, state: &mut State, actor: SeatId, predicate: ObjectPredicate, generic_reduction: Option<u32>, opponent_count: bool, face_down_only: bool, recurring: bool, until_controller_next_turn: bool) -> Result<(), StateError>;
    fn state_set_result(&self, state: &mut State, result: np_rules_state_data::state::GameResult);
    fn state_prepare_target_if_eligible(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, StateError>;
    fn state_commit_prepared(&self, state: &mut State, catalog: &Catalog, source: ObjectRef) -> Result<bool, StateError>;
    fn hand_inspection_apply_side_effects(&self, state: &mut State, entry: &StackEntry, progress: &HandInspectionProgress) -> Result<(), Error>;
    fn copy_values_apply_exception(&self, values: &mut CopyValues, exception: &TokenCopyException) -> Result<(), Error>;
    fn copy_values_validate(&self, values: &CopyValues) -> Result<(), Error>;
    fn state_counter_subject_is_live(&self, state: &State, card: &Card, kind: CounterKind) -> bool;
    fn state_linked_exile_return_targets_checked(&self, state: &State, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ObjectRef, SeatId)>, StateError>;
    fn state_is_suspected(&self, state: &State, object: ObjectRef) -> bool;
    fn state_set_suspected(&self, state: &mut State, object: ObjectRef, suspected: bool) -> Result<(), StateError>;
    fn state_permanent_class_level(&self, state: &State, object: ObjectRef) -> Option<u8>;
    fn state_execute_monarch(&self, state: &mut State, catalog: &Catalog, designations: &mut np_rules_state_data::effects::designations::DesignationState, player: SeatId, entry: Option<&StackEntry>) -> Result<bool, Error>;
    fn draft_destroyed_matching_proposals(&self, outcome: &OpaqueValue, proposals: &[np_rules_state_data::events::destruction_regeneration::DestructionProposal]) -> Vec<ZoneArrival>;
    fn events_departure_is_physical_card(&self, receipt: &DepartureReceipt) -> bool;
    fn paid_cost_departure_for_source(&self, paid: &PaidCostReceipt) -> Option<PaidSourceDeparture>;
    fn operation_validate(&self, op: &Operation) -> Result<(), Error>;
    fn optional_request_prepare_simple(&self, entry: &StackEntry, optional: &np_card_program::artifacts::recipient::OptionalControlled, actor: SeatId) -> Result<np_rules_state_data::effects::optional::OptionalRequest, Error>;
    fn tempt_begin_with_ring_state(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, ring_state: &mut RingState) -> Result<TemptProgress, Error>;
    fn layers_match_outcome_prohibited_live(&self, state: &State, catalog: &Catalog, seat: SeatId, winning: bool) -> Result<bool, Error>;
    fn events_departure_quantity(&self, receipt: &DepartureReceipt, demand: &QuantityDemand) -> Option<i32>;
    fn scheduler_schedule_end_cleanup(&self, state: &mut State, object: ObjectRef, controller: SeatId, due_turn: u64, kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind, live: &[SeatId]) -> Result<(), StateError>;
    fn combat_blocker_count(&self, state: &State, attacker: ObjectRef) -> usize;
    fn draft_enters_battlefield_attached(&self, draft: &ZoneDraft, attachment: &OpaqueValue) -> bool;
    fn events_commit_zone_change_attached_opaque(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, attachment: OpaqueValue) -> Result<ZoneArrival, EventError>;
    fn state_source_continuity_snapshot(&self, state: &State, source: ObjectRef) -> Result<SourceContinuitySnapshot, StateError>;
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PaidSourceDeparture {
    pub object: ObjectRef,
    pub departure_event: EventId,
    pub slot: CostSlotId,
}
