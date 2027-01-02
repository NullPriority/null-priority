//! Object-safe host trait bridging `np-rules-effects-permanents` to unextracted `rules-runtime` modules.

use std::any::Any;
use std::collections::BTreeSet;
use std::sync::Arc;
use np_card_program::artifacts::action_targets::DeclaredTargetGroup;
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::{AbilityId, CardId, CardType, CounterKind, Keyword, ObjectPredicate, Operation, TargetGroup, TargetRequirement, TokenCreationReplacementRule, TokenReplacementSpec};
use np_card_program::artifacts::protection::ProtectionQuality;
pub use np_card_program::layer_spec::{Duration, Modifier};
use np_card_program::vocabulary::attachment_events::AttachedPlayerAttackReward;
use np_game_catalog::artifacts::Catalog;
use np_game_state::object_forms::FaceDownForm;
use np_rules_state_data::combat::AttackRecipient;
use np_card_program::artifacts::instruction::{DeathExileScope, TokenCleanup};
use np_card_program::artifacts::quantity::{AmountExpr, PublicCondition, QueryQuantity};
use np_rules_state_data::scheduler::DelayedCleanupKind;
use np_rules_state_data::events::damage::{DamageSource, ModifierId, NewDamageModifier};
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind};
use np_rules_state_data::events::destruction_regeneration::DeathExileMark;
use np_rules_state_data::events::replacement_order::Application;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{Event, EventError, EventId, EventKind, TriggerContext};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues, SoulbondPair, TimedModifier};
use np_rules_state_data::scheduler::{ExtraCombatScheduleKind, StackEntry, Step};
use np_rules_state_data::state::{AttachmentEffect, Card, ManaPool, ObjectRef, SeatId, StackId, State, StateError};
use np_rules_state_data::wire::{ChoiceValue, Error, Target};

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct MatchContext { pub controller: SeatId, pub source: Option<ObjectRef> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage { Printed, Base, Complete, StablePublic }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink { pub source: ObjectRef, pub recipient: ObjectRef, pub timestamp: Option<u64>, pub effect: Option<AttachmentEffect> }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BoundAbilityBody<'a> { pub targets: &'a [TargetRequirement], pub target_groups: &'a [TargetGroup], pub instructions: &'a [Operation], pub mode: Option<np_card_program::artifacts::cost::ModeId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachmentPurpose<'a> {
    Effect,
    Equip { activator: SeatId, requirement: &'a TargetRequirement },
    OpponentCreature { activator: SeatId, requirement: &'a TargetRequirement },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetContext { pub controller: SeatId, pub source: Option<ObjectRef>, pub source_stack: Option<StackId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LayerDuration { UntilEndOfTurn, Persistent, ThroughNextTurn(SeatId) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CombatError(pub &'static str);
impl std::fmt::Display for CombatError { fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.write_str(self.0) } }
impl From<CombatError> for Error { fn from(e: CombatError) -> Self { crate::invalid_state(e.0) } }

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, serde::Deserialize, serde::Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LayerStep { Copy, FaceDown, Control, Text, Type, Color, Ability, PowerToughnessCda, PowerToughnessSet, PowerToughnessModify, PowerToughnessSwitch }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ReplacementOffer { pub actor: SeatId, pub choices: Vec<np_rules_state_data::wire::Selection> }

#[derive(Clone, Copy, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventTimeStamp { pub revision: u64, pub turn_sequence: u64, pub active_player: Option<SeatId>, pub phase: np_card_program::event_spec::EventTimePhase, pub step: Step, pub step_occurrence: u64 }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection { Place, Remove, PayRemoval }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg { pub object: ObjectRef, pub counter: CounterKind, pub direction: CounterDirection, pub amount: u32, pub cause: Option<EventId> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate { pub object: ObjectRef, pub counter: CounterKind, pub before: u32, pub after: u32 }

#[derive(Clone)]
pub struct PreparedCounters(pub Arc<dyn Any + Send + Sync>);

impl PreparedCounters {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self { Self(Arc::new(value)) }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> { self.0.downcast_ref::<T>() }
}

impl std::fmt::Debug for PreparedCounters {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PreparedCounters").finish_non_exhaustive()
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterReceipt { pub event: EventId, pub update: CounterAmountUpdate }

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct LifeBatch { pub losses: Vec<(SeatId, u32)>, pub source: Option<DamageSource>, pub cause: Option<EventId> }

#[derive(Clone)]
pub struct ZoneDraft(pub Arc<dyn Any + Send + Sync>);

impl ZoneDraft {
    pub fn new<T: Any + Send + Sync>(value: T) -> Self { Self(Arc::new(value)) }
    pub fn downcast_ref<T: Any + Send + Sync>(&self) -> Option<&T> { self.0.downcast_ref::<T>() }
}

impl std::fmt::Debug for ZoneDraft {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ZoneDraft").finish_non_exhaustive()
    }
}

#[derive(Clone, Debug)]
pub enum ZoneProgress { Complete(ZoneDraft), Awaiting(ZoneContinuation) }

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TokenDescriptor { Original(usize), Replaced(TokenReplacementSpec) }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenBatchEntry { pub controller: SeatId, pub descriptor: TokenDescriptor, pub count: u32, pub card_types: Vec<CardType>, pub subtypes: Vec<String> }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenReplacementRuleRef { pub provider: ObjectRef, pub provider_controller: SeatId, pub ability: AbilityId, pub rule: TokenCreationReplacementRule }

#[derive(Clone, Copy, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCreatureChoice { Cat, Dog }

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TokenBatchOutcome {
    Applied { entries: Vec<TokenBatchEntry>, applied: BTreeSet<Application> },
    NeedsCreatureChoice { offer: ReplacementOffer, entries: Vec<TokenBatchEntry>, applied: BTreeSet<Application> },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FaceDownArrival { pub event: EventId, pub permanent: ObjectRef }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntry { SpellTarget(ObjectRef), SpellTargetPlayer(SeatId), EffectRecipient(ObjectRef), EffectPlayer(SeatId), Unspecified }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraEntryFailure { RemainInOrigin, StackToOwnersGraveyard }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuraPlacement { Spell, Effect }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedAuraAttachment { pub source: ObjectRef, pub origin: np_rules_state_data::state::Zone, pub controller: SeatId, pub recipient: np_rules_state_data::state::AttachmentTarget, pub placement: AuraPlacement }

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AuraEntryProgress { Attach(PreparedAuraAttachment), Choose(np_rules_state_data::attachments::AuraEntryChoice), NoEntry(AuraEntryFailure) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedControlledAttachment { pub source: ObjectRef, pub recipient: np_rules_state_data::state::AttachmentTarget, pub previous: Option<np_rules_state_data::state::AttachmentTarget>, pub effect: Option<AttachmentEffect> }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ManifestArrival { pub event: EventId, pub object: ObjectRef, pub manifest_event: Option<EventId> }

/// Object-safe host interface supplying unextracted `rules-runtime` callbacks.
pub trait EffectsPermanentsHost {
    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event>;
    fn events_after<'a>(&self, state: &'a State, cursor: EventId) -> &'a [Event];
    fn journal<'a>(&self, state: &'a State) -> &'a [Event];
    fn tail(&self, state: &State) -> EventId;
    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;
    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError>;
    fn departure<'a>(&self, state: &'a State, subject: ObjectRef) -> Option<&'a DepartureReceipt>;
    fn paid_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Option<&'a DepartureReceipt>;
    fn commit_ordinary_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause) -> Result<Option<EventId>, EventError>;
    fn commit_ordinary_taps(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError>;
    fn commit_public_tap_state_snapshot(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool) -> Result<Vec<EventId>, EventError>;
    fn prepare_resolved_counters(&self, state: &State, legs: Vec<ResolvedCounterLeg>) -> Result<PreparedCounters, EventError>;
    fn prepare_resolved_counters_with_actor(&self, state: &State, legs: Vec<ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<PreparedCounters, EventError>;
    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: PreparedCounters) -> Result<Vec<CounterReceipt>, EventError>;
    fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, EventError>;
    fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError>;
    fn commit_zone_change_attached(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &np_card_program::artifacts::attachment::AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError>;
    fn prepare_aura_entry(&self, state: &State, catalog: &Catalog, spec: &np_card_program::artifacts::attachment::AuraEnchant, source: ObjectRef, controller: SeatId, entry: AuraEntry) -> Result<AuraEntryProgress, Error>;
    fn enter_face_down(&self, state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: FaceDownForm, cause: Option<EventId>) -> Result<ManifestArrival, EventError>;
    fn commit_goad(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool) -> Result<Option<EventId>, EventError>;
    fn grant_regeneration_shield(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<EventId, EventError>;
    fn grant_attached_regeneration_shield(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, host: ObjectRef) -> Result<bool, EventError>;
    fn publish_distributed_token_entries(&self, state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError>;
    fn publish_created_token_entries(&self, state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError>;
    fn publish_token_entries(&self, state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError>;
    fn committed_tokens_publish(&self, state: &mut State, catalog: &Catalog, roll: EventId) -> Result<(), EventError>;
    fn change_permanent_control_caused(&self, state: &mut State, permanent: ObjectRef, controller: SeatId, cause: Option<EventId>) -> Result<Option<EventId>, EventError>;
    fn discover_attachment_changed(&self, state: &mut State, catalog: &Catalog, event: EventId, attachment: ObjectRef, target_is_player: bool) -> Result<(), EventError>;
    fn apply_life_gain(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>) -> Result<(), EventError>;
    fn apply_life_batch(&self, state: &mut State, catalog: &Catalog, batch: LifeBatch) -> Result<(), EventError>;
    fn mark_death_exile(&self, marks: &mut Vec<DeathExileMark>, subject: ObjectRef, scope: DeathExileScope, expires_in_turn: u64) -> bool;
    fn register_damage_modifier(&self, state: &mut State, spec: NewDamageModifier) -> Result<ModifierId, EventError>;
    fn publish_investigation(&self, state: &mut State, catalog: &Catalog, actor: SeatId, cause: Option<EventId>) -> Result<Vec<ObjectRef>, EventError>;
    fn direct_attack_seats(&self, state: &State, context: TriggerContext) -> Result<(EventId, SeatId, SeatId), EventError>;
    fn attack_recipient_for_trigger(&self, state: &State, context: TriggerContext) -> Option<AttackRecipient>;
    fn entry_attached_player_attack_reward(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<AttachedPlayerAttackReward>, Error>;
    fn opponent_attacking_attached_player(&self, state: &State, catalog: &Catalog, entry: &StackEntry, reward: AttachedPlayerAttackReward) -> Result<bool, Error>;
    fn bound_soulbond_entry(&self, state: &State, entry: &StackEntry) -> Result<Option<ObjectRef>, EventError>;
    fn commit_soulbond(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, partner: ObjectRef, controller: SeatId) -> Result<SoulbondPair, Error>;
    fn publish_soulbond(&self, state: &mut State, pair: SoulbondPair, cause: EventId) -> Result<(), EventError>;
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    fn select_battlefield(&self, state: &State, catalog: &Catalog, predicate: &ObjectPredicate, context: MatchContext) -> Result<Vec<ObjectRef>, Error>;
    fn matches(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, predicate: &ObjectPredicate, context: MatchContext) -> bool;
    fn read_quantity(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error>;
    fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error>;
    fn copy_values_from_object(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CopyValues>, Error>;
    fn add_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: Modifier) -> Result<bool, Error>;
    fn add_until_end_of_turn_set(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: Modifier) -> Result<bool, Error>;
    fn add_modifier_through_next_turn(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, seat: SeatId, modifier: Modifier) -> Result<bool, Error>;
    fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError>;
    fn prepare_controlled_attachment(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, recipient: np_rules_state_data::state::AttachmentTarget) -> Result<Option<PreparedControlledAttachment>, Error>;
    fn prepare_controlled_attachments(&self, state: &State, catalog: &Catalog, actor: SeatId, recipient: np_rules_state_data::state::AttachmentTarget) -> Result<std::collections::BTreeMap<ObjectRef, PreparedControlledAttachment>, Error>;
    fn attach_to_object(&self, state: &mut State, source: ObjectRef, target: ObjectRef) -> Result<(), StateError>;
    fn attach_to_object_with_effect(&self, state: &mut State, source: ObjectRef, target: ObjectRef, effect: Option<AttachmentEffect>) -> Result<(), StateError>;
    fn attach_to_player(&self, state: &mut State, catalog: &Catalog, source: ObjectRef, target: SeatId) -> Result<(), StateError>;
    fn turn_face_down_face_up(&self, state: &mut State, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError>;
    fn protected_from(&self, target: &[ProtectionQuality], source: &CharacteristicFacts) -> Result<bool, Error>;
    fn prior_zone_target_in<'a>(&self, state: &'a State, entry: &StackEntry, slot: usize, zone: np_rules_state_data::state::Zone) -> Result<&'a DepartureReceipt, Error>;
    fn decode_selection_cards(&self, selection: &np_rules_state_data::wire::Selection, candidates: &[ObjectRef], min: usize, max: usize) -> Result<Vec<ObjectRef>, Error>;
    fn validate_private_selection(&self, state: &State, domain: &np_rules_state_data::state::PrivateDomain, selected: &[ObjectRef]) -> Result<(), StateError>;
    fn library_known_to(&self, state: &State, actor: SeatId, object: ObjectRef) -> bool;
    fn earthbend_target_is_live_land(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error>;
    fn resolve_earthbend_counter_amount(&self, state: &State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr) -> Result<u32, Error>;
    fn place_earthbend_counters(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, object: ObjectRef, count: u32) -> Result<bool, Error>;
    fn add_land_creature_animation_persistent_default(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error>;
    fn set_base_pt_persistent(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, power: i32, toughness: i32) -> Result<bool, Error>;
    fn set_base_pt_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, power: i32, toughness: i32) -> Result<bool, Error>;
    fn add_creature_subtype_persistent(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, subtype: String) -> Result<bool, Error>;
    fn add_creature_subtype_set_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, objects: &[ObjectRef], set: np_card_program::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>) -> Result<bool, Error>;
    fn add_zone_object_keywords(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, keywords: Vec<Keyword>) -> Result<(), Error>;
    fn add_declaration_restriction_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, restriction: np_card_program::combat_spec::DeclarationRestriction) -> Result<bool, Error>;
    fn set_source_characteristics_for_duration(&self, state: &mut State, catalog: &Catalog, target: ObjectRef, power: Option<i32>, toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<np_card_program::artifacts::ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, keep_types: bool, keep_colors: bool, keep_subtypes: bool, duration: LayerDuration) -> Result<bool, Error>;
    fn become_aura_enchant_creature_persistent(&self, state: &mut State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error>;
    fn apply_citizen_bonus_until_end_of_turn(&self, state: &mut State, catalog: &Catalog, citizens: &[ObjectRef]) -> Result<(), Error>;
    fn soulbond_candidates(&self, state: &State, catalog: &Catalog, source: ObjectRef, controller: SeatId, entered: Option<ObjectRef>) -> Result<Vec<ObjectRef>, Error>;
    fn unique_player_maximum(&self, state: &State, catalog: &Catalog, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric) -> Result<Option<SeatId>, Error>;
    fn printed_mana_value_for_face(&self, definition: &np_card_program::artifacts::CardDefinition, face: np_rules_state_data::state::FaceState, zone: np_rules_state_data::state::Zone) -> u32;
    fn is_non_creature_subtype(&self, subtype: &str) -> bool;
    fn validate_layer_journal(&self, state: &State, catalog: &Catalog) -> Result<(), Error>;
    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId>;
    fn defending_players(&self, state: &State) -> Vec<SeatId>;
    fn remove_from_combat(&self, state: &mut State, object: ObjectRef) -> Result<bool, CombatError>;
    fn current_attackers(&self, state: &State) -> Vec<ObjectRef>;
    fn attack_choice_values(&self, aims: &[AttackRecipient]) -> Vec<ChoiceValue>;
    fn install_created_attack_grants(&self, state: &mut State, catalog: &Catalog, beginning: EventId, controller: SeatId, recipients: &[ObjectRef]) -> Result<(), CombatError>;
    fn attacking_entry_candidates(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<Vec<AttackRecipient>, CombatError>;
    fn declaration_id(&self, state: &State) -> Option<EventId>;
    fn attack_recipient(&self, state: &State, attacker: ObjectRef) -> Option<AttackRecipient>;
    fn target_is_legal(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error>;
    fn legal_target_candidates(&self, state: &State, catalog: &Catalog, context: TargetContext, requirement: &TargetRequirement) -> Result<Vec<Target>, Error>;
    fn bound_group<'a>(&self, declared: &[DeclaredTargetGroup], targets: &'a [Target], group: u16) -> Result<&'a [Target], Error>;
    fn validate_stack_declaration_with_x(&self, catalog: &Catalog, entry: &StackEntry, ability: &np_card_program::artifacts::AbilityDefinition, x: Option<u32>) -> Result<usize, Error>;
    fn bound_mode_parts_for_entry<'a>(&self, ability: &'a np_card_program::artifacts::AbilityDefinition, entry: &StackEntry) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn bind_copy_announced_target(&self, requirement: &TargetRequirement, x: u32) -> TargetRequirement;
    fn rebind_copy_groups(&self, state: &State, catalog: &Catalog, actor: SeatId, authored: &[TargetGroup], declared: &mut [DeclaredTargetGroup], original: &[Target], copied: &[Target]) -> Result<(), Error>;
    fn spell_mana_spent(&self, entry: &StackEntry) -> Option<(ObjectRef, ManaPool)>;
    fn sealed_counter_prohibition(&self, entry: &StackEntry) -> bool;
    fn paid_mana_counter_prohibition(&self, state: &State, entry: &StackEntry) -> bool;
    fn current_object_attachment(&self, state: &State, source: ObjectRef) -> Result<Option<AttachmentLink>, Error>;
    fn prepare_reconfigure_detach(&self, state: &State, source: ObjectRef) -> Result<Option<AttachmentLink>, Error>;
    fn apnap_order(&self, state: &State) -> Vec<SeatId>;
    fn original_trigger_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error>;
    fn change_stack_targets(&self, state: &mut State, catalog: &Catalog, resolver: &StackEntry, original: StackId, replacements: Vec<Target>) -> Result<bool, Error>;
    fn change_single_target(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, original: StackId, previous: Target, replacement: Target, any_stack_item: bool) -> Result<(), Error>;
    fn counter_stack(&self, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error>;
    fn counter_context_stack(&self, catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error>;
    fn is_first_combat_phase_of_turn(&self, state: &State, turn_num: u64, active: SeatId) -> bool;
    fn copy_stack_item_during_resolution(&self, catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>) -> Result<Option<StackId>, Error>;
    fn schedule_extra_combat(&self, catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, kind: ExtraCombatScheduleKind) -> Result<(), Error>;
    fn delayed_cleanup_for_token(&self, cleanup: TokenCleanup) -> DelayedCleanupKind;
    fn copied_announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32>;
    fn operation_at<'a>(&self, catalog: &'a Catalog, entry: &StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<&'a Operation, Error>;
    fn resolution_ability<'a>(&self, catalog: &'a Catalog, entry: &StackEntry) -> Result<Option<&'a np_card_program::artifacts::AbilityDefinition>, Error>;
    fn target_bindings<'a>(&self, catalog: &'a Catalog, ability: Option<&'a np_card_program::artifacts::AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error>;
    fn live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef>;
    fn current_bound_target(&self, state: &State, entry: &StackEntry, slot: usize) -> Result<Option<Target>, Error>;
    fn bound_target_group<'a>(&self, entry: &'a StackEntry, group: u16) -> Result<&'a [Target], Error>;
    fn effective_target_groups<'a>(&self, state: &'a State, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error>;
    fn bound_entry_controller(&self, state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error>;
    fn legal_target_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error>;
    fn legal_bound_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error>;
    fn target_context(&self, entry: &StackEntry) -> TargetContext;
    fn paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error>;
    fn signed_amount(&self, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<i32, Error>;
    fn magnitude_amount(&self, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<u32, Error>;
    fn start_draws(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, count: u32) -> Result<crate::EffectProgress, Error>;
    fn schedule_token_cleanup(&self, state: &mut State, catalog: &Catalog, actor: SeatId, created: &[ObjectRef], cleanup: TokenCleanup, cause: Option<EventId>) -> Result<(), Error>;
    fn retarget_declined(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn execute_child_instruction(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation) -> Result<crate::EffectProgress, Error>;
    fn create_token(&self, state: &mut State, token: CardId, controller: SeatId) -> Result<ObjectRef, StateError>;
    fn time_counter_cohort(&self, state: &State, actor: Option<SeatId>) -> Vec<ObjectRef>;
    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, StateError>;
    fn change_control(&self, state: &mut State, permanent: ObjectRef, controller: SeatId) -> Result<(), StateError>;
    fn event_time(&self, state: &State, event: EventId) -> Option<EventTimeStamp>;
    fn source_facts(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<DamageSource>, Error>;
    fn cast_during_own_main_phase(&self, state: &State, entry: &StackEntry) -> Result<bool, Error>;
    fn defending_creature_selection(&self, state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate) -> Result<Vec<ObjectRef>, Error>;
    fn mana_value_of(&self, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<u32>, Error>;
    fn grouped_player_hit(&self, state: &State, entry: &StackEntry) -> Result<SeatId, Error>;
    fn produce_fixed_effect_mana(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: SeatId, bundle: [u32; 6]) -> Result<(), EventError>;
    fn empty_mana_pool(&self, state: &mut State, seat: SeatId) -> Result<(), StateError>;
    fn prohibit_actor_untap(&self, state: &mut State, object: ObjectRef, seat: SeatId) -> Result<(), StateError>;
    fn prohibit_next_untap(&self, state: &mut State, object: ObjectRef, count: u32) -> Result<(), StateError>;
    fn lock_untap_while_source_tapped(&self, state: &mut State, object: ObjectRef, source: ObjectRef) -> Result<bool, StateError>;
    fn has_any_counter(&self, state: &State, object: ObjectRef) -> bool;
    fn is_goaded(&self, state: &State, permanent: ObjectRef) -> bool;
    fn active_goaders(&self, state: &State, permanent: ObjectRef) -> Vec<SeatId>;
    fn clear_goad_designations(&self, state: &mut State, permanent: ObjectRef) -> Result<(), StateError>;
    fn attached_goaders_count(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<usize, Error>;
    fn player_hit(&self, state: &State, entry: &StackEntry, self_combat: bool) -> Result<(ObjectRef, SeatId), Error>;
    fn prepare_enchanted_fight(&self, state: &State, catalog: &Catalog, entry: &StackEntry, enchanted: Option<ObjectRef>, opponent: Option<ObjectRef>) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error>;
    fn single_declared_target_group_len(&self, entry: &StackEntry) -> Result<Option<usize>, Error>;
    fn counter_kind_count(&self, state: &State, object: ObjectRef, kind: CounterKind) -> Result<u32, StateError>;
    fn schedule_copy_token_cleanup(&self, state: &mut State, token: ObjectRef, controller: SeatId, due_turn: u64, kind: DelayedCleanupKind, source: Option<np_rules_state_data::scheduler::TurnGrantSource>) -> Result<u64, Error>;
    fn install_transformed_entry(&self, state: &mut State, catalog: &Catalog, occurrence: ObjectRef) -> Result<(), StateError>;
    fn create_token_copy_extended(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, copy_exception: Option<&np_card_program::artifacts::instruction::TokenCopyException>) -> Result<Vec<ObjectRef>, Error>;
    fn bestow_resolution_target(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<TargetRequirement>, Error>;
    fn validate_resolution_targets(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn validate_stack_declaration(&self, catalog: &Catalog, entry: &StackEntry, ability: &np_card_program::artifacts::AbilityDefinition) -> Result<usize, Error>;
    fn declared_target_groups<'a>(&self, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error>;
    fn select_controlled_by_target_player_recipients(&self, state: &State, catalog: &Catalog, entry: &StackEntry, target_slot: u8, predicate: &ObjectPredicate) -> Result<Vec<ObjectRef>, Error>;
    fn power_above_base(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<u32, Error>;
    fn bind_players(&self, state: &State, catalog: &Catalog, entry: &StackEntry, recipient: &np_card_program::artifacts::RecipientRef, msg: &'static str) -> Result<Vec<SeatId>, Error>;
    fn validate_distinct_targets_in(&self, group: &TargetGroup, declared: &[DeclaredTargetGroup], announced: &[Target]) -> Result<(), Error>;
    fn validate_split_shares(&self, group: np_card_program::artifacts::action_targets::TargetGroupId, count: u16, expected_total: u32, shares: &[np_card_program::artifacts::action_targets::DamageShare]) -> Result<Vec<u32>, Error>;
    fn instruction_target_bindings<'a>(&self, catalog: &'a Catalog, ability: Option<&'a np_card_program::artifacts::AbilityDefinition>, entry: &'a StackEntry) -> Result<Vec<&'a TargetRequirement>, Error>;
    fn player_counter(&self, state: &State, seat: SeatId, counter: &np_rules_state_data::state::PlayerCounterName) -> Result<u32, StateError>;
    fn player_poison(&self, state: &State, seat: SeatId) -> Result<u32, StateError>;
    fn stack_spell_mana_value(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<u32>, Error>;
    fn next_cast_is_uncounterable(&self, state: &State, entry: &StackEntry) -> bool;
    fn static_uncounterable(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error>;
    fn commit_destruction_batch(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, proposals: Vec<np_rules_state_data::events::DestructionProposal>) -> Result<(), Error>;
    fn commit_stack_spell_zone(&self, state: &mut State, catalog: &Catalog, target_entry: &StackEntry, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError>;
    fn execute_child_path(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::EffectProgress, Error>;
    fn add_modifier_through_next_turn_set(&self, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], seat: SeatId, modifier: Modifier) -> Result<bool, Error>;
    fn snapshot_maximum_stat(&self, state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity) -> Result<u32, Error>;
    fn quantity_stat_deltas(&self, state: &State, catalog: &Catalog, quantity: &np_card_program::artifacts::quantity::QuantityModifier, context: MatchContext) -> Result<Option<(i32, i32)>, Error>;
    fn prepare_equipment_attachment(&self, state: &State, catalog: &Catalog, source: ObjectRef, target: ObjectRef, entry: &StackEntry, purpose: AttachmentPurpose<'_>) -> Result<Option<PreparedControlledAttachment>, Error>;
    fn detach_object(&self, state: &mut State, source: ObjectRef) -> Result<Option<np_rules_state_data::state::AttachmentTarget>, StateError>;
    fn release_control_effects(&self, state: &mut State, departing: &[SeatId]) -> Result<(), Error>;
    fn is_attacking(&self, state: &State, object: ObjectRef) -> bool;
    fn start_source_continuity(&self, state: &mut State, source: ObjectRef) -> Result<np_rules_state_data::layers::SourceContinuityHistory, StateError>;
    fn source_continuity_holds(&self, duration: Duration, history: np_rules_state_data::layers::SourceContinuityHistory, snapshot: np_rules_state_data::layers::SourceContinuitySnapshot) -> Result<bool, Error>;
    fn active_attached_control_modifiers(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Vec<(ObjectPredicate, Option<ObjectPredicate>)>, Error>;
    fn resolve_token_creation_batch(&self, state: &State, catalog: &Catalog, root: EventId, entries: Vec<TokenBatchEntry>) -> Result<Vec<TokenBatchEntry>, Error>;
    fn token_controllers(&self, state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Option<&np_card_program::artifacts::RecipientRef>) -> Result<Vec<SeatId>, Error>;
    fn create_token_copy_of_permanent_with_exception(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, permanent: ObjectRef, tapped: bool, additional_type: Option<CardType>, exception: Option<np_card_program::artifacts::instruction::TokenCopyException>) -> Result<ObjectRef, StateError>;
    fn create_copied_token(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, form: np_rules_state_data::state::CopiedTokenForm) -> Result<ObjectRef, StateError>;
    fn copy_departed_squad_source(&self, state: &mut State, catalog: &Catalog, controller: SeatId, subject: ObjectRef, event: EventId) -> Result<ObjectRef, StateError>;
    fn create_synthetic_army_token(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, subtype: String) -> Result<ObjectRef, StateError>;
    fn mark_arrival_tapped(&self, state: &mut State, token: ObjectRef) -> Result<(), StateError>;
    fn commit_entering_attack(&self, state: &mut State, catalog: &Catalog, controller: SeatId, arrival: ObjectRef, arrival_event: EventId, combat: EventId, aim: AttackRecipient, require_tapped: bool) -> Result<(), Error>;
    fn schedule_token_group_cleanup(&self, state: &mut State, catalog: &Catalog, actor: SeatId, created: &[ObjectRef], cleanup: TokenCleanup, cause: EventId, spec: Option<np_rules_state_data::events::TriggerSpec>) -> Result<(), Error>;
    fn ongoing_attachment_is_legal(&self, state: &State, catalog: &Catalog, token: ObjectRef) -> Result<bool, Error>;
    fn magnitude_with_source_counter_lki(&self, state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr) -> Result<u32, Error>;
    fn object_lki_copy_info(&self, state: &State, source: ObjectRef) -> Result<(CardId, bool, bool), StateError>;
    fn continuous_effect_overrides_copiable(&self, state: &State, source: ObjectRef) -> bool;
    fn all_player_counters(&self, state: &State, seat: SeatId) -> Result<Vec<(np_rules_state_data::state::PlayerCounterName, u32)>, StateError>;
    fn player_counter_total(&self, state: &State, seat: SeatId) -> Result<u32, StateError>;
    fn commit_player_counter_transitions(&self, state: &mut State, transitions: &[np_rules_state_data::state::PlayerCounterTransition]) -> Result<(), StateError>;
    fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i64>, Error>;
    fn commit_effect_phase_out(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, objects: &[ObjectRef], return_at: np_rules_state_data::layers::PhaseReturn) -> Result<(), EventError>;
    fn is_first_postcombat_main_of_turn(&self, state: &State, event_id: EventId, turn_num: u64, active: SeatId) -> bool;
    fn original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Result<EventId, Error>;
    fn is_bound_aura_death(&self, state: &State, departure: &DepartureReceipt, host: ObjectRef, cause: EventId) -> bool;
    fn prepare_library_parcel(&self, state: &State, domain: &np_rules_state_data::state::PrivateDomain, removals: &[ObjectRef], keep_top: &[ObjectRef], put_bottom: &[ObjectRef]) -> Result<np_game_state::private_domains::PreparedLibraryParcel, StateError>;
    fn finish_library_parcel(&self, state: &mut State, parcel: np_game_state::private_domains::PreparedLibraryParcel, actual_arrivals: &[ObjectRef]) -> Result<(), StateError>;
    fn zone_draft_single_battlefield_arrival_controller(&self, draft: &ZoneDraft, source: ObjectRef, owner: SeatId) -> Option<SeatId>;
    fn forget_random_bottom(&self, state: &mut State, cards: &[ObjectRef]);
    fn set_battle_protector(&self, state: &mut State, catalog: &Catalog, battle: ObjectRef, protector: SeatId) -> Result<(), StateError>;
    fn bind_card_exile_links(&self, state: &mut State, source: ObjectRef, lifetime: np_rules_state_data::state::ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError>;
    fn publish_library_result(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, action: np_rules_state_data::events::LibraryActionKind, cause: Option<EventId>) -> Result<EventId, EventError>;
    fn draw_and_publish(&self, state: &mut State, catalog: &Catalog, seat: SeatId) -> Result<bool, Error>;
    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<Option<EventId>, EventError>;
    fn commit_zone_change_proposals(&self, state: &mut State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<Vec<ZoneArrival>, Error>;
    fn commit_resolved_counters(&self, state: &mut State, catalog: &Catalog, legs: Vec<ResolvedCounterLeg>) -> Result<Vec<CounterReceipt>, Error>;
    fn profile_scope(&self, _name: &'static str) {}
}
